"""Job admission, media inspection/download pipeline, and background workers."""

import json
import re
import shutil
from pathlib import Path
from urllib.parse import urlsplit

from akis.download_settings import settings as download_settings
from akis.instagram_photos import photo_entries
from akis.ios_media import native_format, native_format_for_height
from akis.media import extension, output_options, shortcut_quality_labels, summarize_video_formats
from akis.process_runner import grant_nginx_access
from akis.shortcut_details import best_source_size


def check_job_access(ctx, job):
    """Abort the running job if cancelled or if its member was revoked."""
    owner = job.get('owner', '')
    if job.get('cancel_requested'):
        raise ctx.Cancelled()
    if owner.startswith('member:'):
        if not ctx.accounts.authorized(owner.removeprefix('member:')):
            raise ctx.Cancelled()
    elif not owner.startswith('guest:'):
        raise ctx.Cancelled()


def job_expired(ctx, job, now=None):
    return (now or ctx.time.time()) >= job.get('_expires_at', job.get('updated', 0) + ctx.TTL)


def job_output_exists(job, directory):
    """Return True when all completed output artifact(s) for job exist on disk."""
    if job.get('media_type') == 'image':
        items = job.get('items') or []
        return bool(items) and all((directory / f"photo-{item['index']}.jpg").is_file() for item in items)
    return (directory / ('video.' + extension(job))).is_file()


def owner_bytes(ctx, owner):
    """Sum active and completed output bytes owned by owner."""
    total = 0
    for job in ctx.jobs.values():
        if job['owner'] != owner:
            continue
        job_dir = ctx.DATA / job['id']
        if job.get('status') == 'complete' and isinstance(job.get('size'), int) and job['size'] > 0 and job_dir.is_dir():
            total += job['size']
            continue
        if not job_dir.is_dir():
            continue
        for path in job_dir.rglob('*'):
            try:
                if path.is_file():
                    total += path.stat().st_size
            except FileNotFoundError:
                pass  # A finished cancellation can remove files during a scan.
    return total


def admit_work(ctx, owner, amount=1):
    """Caller holds lock; all routes and retries share this reservation check."""
    if ctx.work.full() or ctx.work.qsize() + amount > ctx.work.maxsize:
        raise ValueError('Sıra dolu. Biraz sonra tekrar dene.')
    is_guest = owner.startswith('guest:')
    max_pending = ctx.GUEST_PENDING if is_guest else ctx.MEMBER_PENDING
    disk_limit = ctx.GUEST_DISK_BYTES if is_guest else ctx.MEMBER_DISK_BYTES
    budget_max = 10 if is_guest else 60
    if sum(j['owner'] == owner and (j['status'] in ctx.ACTIVE or j.get('_action') == 'preview')
           for j in ctx.jobs.values()) + amount > max_pending:
        if is_guest:
            raise ctx.JoinPrompt(
                'Şu an misafir olarak tek seferde bir işlem hazırlayabilirsin. Ücretsiz kayıt olursan aynı anda 4 indirmeye kadar sıraya ekleyebilirsin.'
            )
        raise ValueError('Şu an en fazla 4 işlem hazırlanıyor. Hazırlananları indirdikten sonra yeni işlem ekleyebilirsin.')
    if ctx.owner_bytes(owner) >= disk_limit:
        if is_guest:
            raise ctx.JoinPrompt(
                'Misafir kotan (300 MB) doldu. Ücretsiz kayıt olursan 8 GB kotayla daha fazla dosyayı saklayabilirsin.'
            )
        raise ValueError('Dosya kotan doldu. Süresi dolan dosyalar temizlendiğinde tekrar deneyebilirsin.')
    budget_owner = owner
    if is_guest:
        network = ctx.guest_network()
        guest_jobs = [j for j in ctx.jobs.values() if j['owner'].startswith('guest:')]
        pending = [j for j in guest_jobs if j['status'] in ctx.ACTIVE or j.get('_action') == 'preview']
        if (len(pending) + amount > ctx.GUEST_GLOBAL_PENDING or
                sum(j.get('_guest_network') == network for j in pending) + amount > ctx.GUEST_IP_PENDING):
            raise ctx.JoinPrompt('Misafir işlem sınırına ulaşıldı. Hazırlanan işlemlerin bitmesini bekle veya ücretsiz kayıt ol.')
        owners = {j['owner'] for j in guest_jobs if j.get('_guest_network') == network}
        if sum(ctx.owner_bytes(item) for item in owners) >= ctx.GUEST_DISK_BYTES:
            raise ctx.JoinPrompt('Bu ağın misafir dosya kotası doldu. Dosyaların süresi dolunca tekrar dene veya ücretsiz kayıt ol.')
        budget_owner = 'guest-network:' + network
    if ctx.accounts.limited('job-budget', budget_owner, budget_max, 3600, amount):
        if is_guest:
            raise ctx.JoinPrompt('Misafir olarak saatte 10 işlem hazırlayabilirsin. Bu sınıra ulaştın; ücretsiz kayıt olursan saatte 60 işleme çıkabilirsin.')
        raise ValueError('Saatlik işlem sınırına ulaştın. Kısa bir aradan sonra tekrar deneyebilirsin.')


def invalidate_member_jobs(ctx, member_id, delete=False):
    """Cancel queued and running work without racing a worker holding a job reference."""
    pending = {key for key, action in ctx.work.pending()}
    for key, job in list(ctx.jobs.items()):
        if job['owner'] != 'member:' + member_id:
            continue
        ctx.clear_ephemeral_cookies(key)
        job['cancel_requested'] = True
        if delete:
            job['_purge'] = True
        ctx.cancel_prewarm(key)
        running = job['status'] in ctx.ACTIVE and key not in pending
        if key in pending:
            ctx.work.discard(key)
        job.update(status='cancelling' if running else 'cancelled', _action=None)
        ctx.accounts.finish_job(key, 'cancelled', job)
        ctx.state.save(job)
        if not running:
            shutil.rmtree(ctx.DATA / key, ignore_errors=True)
            if delete:
                ctx.jobs.pop(key, None)


def complete_image_job(ctx, job, job_id, directory, items, *, title=None, cache_hit=False, expires_at=None):
    """Publish verified carousel photo outputs after enforcing guest quota and nginx ACLs."""
    total_size = sum(i.get('size', 0) for i in items)
    if job.get('owner', '').startswith('guest:') and total_size > ctx.GUEST_DISK_BYTES:
        raise ctx.JoinPrompt('Bu fotoğraf gönderisi misafir indirme sınırı olan 300 MB’ı aşıyor. Ücretsiz kayıt olursan 8 GB kotayla tüm fotoğrafları indirebilirsin.')
    if items:
        grant_nginx_access(ctx, directory, *(directory / f"photo-{i['index']}.jpg" for i in items))
    with ctx.lock:
        ctx.check_job_access(job)
        if cache_hit:
            job['timings']['output_cache_hit'] = True
        job['timings']['total'] = round(ctx.time.monotonic() - job['_started'], 3)
        job.update(
            status='complete', phase='complete', progress=100, media_type='image',
            items=items, image_count=len(items), quality='best',
            size=total_size, updated=ctx.time.time(),
            _expires_at=expires_at if expires_at is not None else ctx.time.time() + ctx.TTL,
            **({'title': title} if title else {}),
        )
        ctx.state.save(job)
    ctx.accounts.finish_job(job_id, 'complete', job)
    ctx.clear_ephemeral_cookies(job_id)


def finalize_image_inspection(ctx, job, job_id, directory, info, images, args):
    """Download, verify, and publish carousel photo items for an inspected post."""
    with ctx.lock:
        job.update(status='downloading', phase='photos', title=info.get('title') or 'Fotoğraflar', progress=10)
        ctx.state.save(job)
    items = ctx.prepare_images(images, directory, args, ctx.FFMPEG,
                               lambda argv: ctx.run_process(argv, directory, 180, job_id))
    complete_image_job(ctx, job, job_id, directory, items)


def process_inspect(ctx, job, job_id, directory, phase_start):
    """Inspect metadata and available qualities (or photos) for a queued job."""
    with ctx.lock:
        job.update(status='inspecting', phase='inspect')
        has_ephemeral = job_id in ctx._ephemeral_cookies
        no_reuse = has_ephemeral or bool(job.get('_no_reuse'))
        ctx.state.save(job)
    source_url = ctx._resolve_job_url(job)
    explicit_x_video = job.get('platform') == 'X' and bool(re.search(r'/video/\d+$', urlsplit(source_url).path.rstrip('/')))
    inspect_playlist = '1:8' if (job.get('platform') == 'X' and not explicit_x_video) else '1'
    args = ctx.command(source_url, playlist_items=inspect_playlist, skip_site_cookies=has_ephemeral)
    strip_cookies = bool(no_reuse or '--cookies' in args)
    photo_mode = job.get('include_photos') and job['platform'] in ('Instagram', 'TikTok', 'X')
    if photo_mode:
        with ctx.lock:
            cached_images = ctx.reuse_images(job, ctx.jobs, ctx.DATA, ctx.job_expired)
        if cached_images:
            complete_image_job(
                ctx, job, job_id, directory, cached_images['items'],
                title=cached_images['title'], cache_hit=True, expires_at=cached_images['_expires_at'],
            )
            return
    inspect_options = ['--dump-single-json', '--skip-download']
    if photo_mode:
        inspect_options.append('--ignore-no-formats-error')
    gallery_used = False
    with ctx.lock:
        cached_metadata = ctx.reuse_metadata(job, ctx.jobs, ctx.DATA, ctx.job_expired)
    try:
        if cached_metadata is not None:
            text = cached_metadata
            job['timings']['metadata_cache_hit'] = True
        else:
            text = ctx.run_process(args[:-2] + inspect_options + args[-2:], directory, 100, job_id)
    except ctx.TransientError:
        raise
    except ValueError as error:
        if not photo_mode or job['platform'] not in ('TikTok', 'X'):
            raise
        if isinstance(error, ctx.DownloadError) and error.code not in ('unknown', 'no_media', 'unsupported'):
            raise
        photo_cmd = ctx._photo_extract_command(source_url, require_binary=True)
        if not photo_cmd:
            raise
        text = ctx.run_process(photo_cmd, directory, 100, job_id)
        gallery_used = True
    info = next((json.loads(line) for line in text.splitlines() if line.startswith('{')), None)
    video_entries = None
    selected_video = int(job.get('selected_video') or 1)
    # --no-playlist alone does not flatten Twitter multi-video results.
    # Collect playable video entries so multi-video statuses can switch clips; photo playlists keep their own path.
    if job.get('platform') == 'X' and info and info.get('_type') in ('playlist', 'multi_video'):
        entries = [
            item for item in (info.get('entries') or [])
            if isinstance(item, dict) and any(f.get('vcodec') not in (None, 'none') for f in item.get('formats', []))
        ]
        if entries:
            if selected_video > len(entries):
                raise ValueError(f'Bu gönderide {len(entries)} video bulundu.')
            if len(entries) > 1:
                entries_clean = [ctx._strip_cookie_secrets(item) for item in entries] if strip_cookies else entries
                entries_file = directory / 'source-entries.json'
                entries_file.write_text(json.dumps(entries_clean), encoding='utf-8')
                entries_file.chmod(0o600)
                video_entries = [
                    dict(index=i + 1, **summarize_video_formats(item, select_quality=bool(job.get('select_quality'))))
                    for i, item in enumerate(entries_clean)
                ]
            info = entries[selected_video - 1]
    elif job.get('platform') == 'X' and info and (directory / 'source-entries.json').is_file():
        entries_clean = json.loads((directory / 'source-entries.json').read_text(encoding='utf-8'))
        if len(entries_clean) > 1:
            video_entries = [
                dict(index=i + 1, **summarize_video_formats(item, select_quality=bool(job.get('select_quality'))))
                for i, item in enumerate(entries_clean)
            ]
    # X can return success with metadata but no playable formats for photos.
    if photo_mode and job['platform'] in ('TikTok', 'X') and not gallery_used and not any(
            f.get('vcodec') not in (None, 'none') for f in (info or {}).get('formats', [])):
        text = ctx.run_process(ctx._photo_extract_command(source_url), directory, 100, job_id)
        info = next((json.loads(line) for line in text.splitlines() if line.startswith('{')), None)
    images = photo_entries(info) if photo_mode and info else None
    if images:
        finalize_image_inspection(ctx, job, job_id, directory, info, images, args)
        return
    if not info or info.get('_type') in ('playlist', 'multi_video'):
        raise ValueError('Tek bir videonun bağlantısını kullan. Albüm ve oynatma listeleri desteklenmiyor.')
    is_guest = job.get('owner', '').startswith('guest:')
    max_dur = ctx.GUEST_MAX_DURATION if is_guest else 1800
    if info.get('is_live') or (info.get('duration') or 0) > max_dur:
        if is_guest and (info.get('duration') or 0) > ctx.GUEST_MAX_DURATION:
            raise ctx.JoinPrompt('Misafir olarak 15 dakikaya kadar videolar hazırlayabilirsin. Ücretsiz kayıt olursan 30 dakikaya kadar videoları indirebilirsin.')
        raise ValueError('En fazla 30 dakikalık, canlı yayın olmayan bir video seç.')
    # Keep extraction results private to this job and reuse the signed media URLs.
    metadata = directory / 'source.info.json'
    if strip_cookies:
        ctx._strip_cookie_secrets(info)
    if cached_metadata is None:
        metadata.write_text(json.dumps(info), encoding='utf-8')
    metadata.chmod(0o600)
    summary = summarize_video_formats(info, select_quality=bool(job.get('select_quality')))
    formats = info.get('formats') or []
    qualities = [q for q in summary['qualities'] if isinstance(q, int)]
    maximum = summary['max_height']
    with ctx.lock:
        ctx.check_job_access(job)
        job.update(
            status='ready', title=summary['title'],
            duration=summary['duration'], thumbnail=summary['thumbnail'],
            qualities=summary['qualities'], max_height=maximum, updated=ctx.time.time(),
            estimates=summary['estimates'], best_source_bytes=best_source_size(info),
            audio_available=summary['audio_available'], selected_video=selected_video,
        )
        if video_entries:
            job['video_entries'] = video_entries
        else:
            job.pop('video_entries', None)
        if job.get('select_quality'):
            job['quality_labels'] = shortcut_quality_labels(formats)
            job['best_source_bytes'] = best_source_size(info)
        job['timings']['inspect'] = round(ctx.time.monotonic() - phase_start, 3)
        ctx.state.save(job)
        if job['auto_prepare']:
            job.update(download_settings(job, job.get('duration') or 0))
            if job.get('mode') == 'audio' and not job['audio_available']:
                raise ValueError('Bu videoda indirilebilen bir ses kanalı bulunamadı.')
            requested = job['requested_quality']
            job['quality'] = (
                requested if job.get('mode') == 'audio' else 'best' if requested == 'best' else
                max((h for h in qualities if h <= requested), default=min(qualities) if qualities else 'best')
            )
            job['status'] = 'downloading'
    if job['auto_prepare']:
        ctx.process(job_id, 'download')
    else:
        ctx._maybe_prewarm(job, job_id, directory, info)


def process_download(ctx, job, job_id, directory, phase_start):
    """Download, optionally transcode for iOS, verify limits, and publish finished media."""
    with ctx.lock:
        job.update(status='downloading', phase='download')
        ctx.state.save(job)
        cached_output = ctx.reuse_output(job, ctx.jobs, ctx.DATA, ctx.job_expired, extension, ctx.TTL)
        if cached_output:
            ctx.cancel_prewarm(job_id)
            ctx.check_job_access(job)
            job['timings'].update(output_cache_hit=True, total=round(ctx.time.monotonic() - job['_started'], 3))
            job.update(status='complete', phase='complete', progress=100, updated=ctx.time.time(), **cached_output)
            grant_nginx_access(ctx, directory)
            ctx.state.save(job)
            ctx.accounts.finish_job(job_id, 'complete', job)
            return
    adopted = ctx._try_adopt_prewarm(job, job_id, directory)
    file = directory / ('video.' + extension(job))
    if not adopted:
        height = job['quality']
        with ctx.lock:
            has_ephemeral = job_id in ctx._ephemeral_cookies
        source_url = ctx._resolve_job_url(job)
        explicit_x_video = job.get('platform') == 'X' and bool(re.search(r'/video/\d+$', urlsplit(source_url).path.rstrip('/')))
        playlist_item = str(job.get('selected_video') or 1) if (job.get('platform') == 'X' and not explicit_x_video) else '1'
        args = ctx.command(source_url, playlist_items=playlist_item, skip_site_cookies=has_ephemeral)
        options = output_options(directory, height, job.get('mode', 'video'), ctx.DOWNLOAD_RATE, job.get('platform'))
        metadata = directory / 'source.info.json'
        reuse = metadata.is_file() and ctx.time.time() - metadata.stat().st_mtime < 300
        if job.get('ios_compatible') and height == 'best' and reuse:
            source_info = json.loads(metadata.read_text(encoding='utf-8'))
            preferred = native_format(source_info)
            if preferred:
                options[options.index('-f') + 1] = preferred + '/bv*+ba/b'
            selected = source_info.get('requested_formats') or [source_info]
            if preferred:
                by_id = {str(f.get('format_id')): f for f in source_info.get('formats', [])}
                selected = [by_id.get(identifier, {}) for identifier in preferred.split('+')]
            known_bytes = sum(f.get('filesize') or 0 for f in selected)
            if known_bytes > ctx.MAX_BYTES:
                raise ctx.SizeLimitError('Seçilen kalite 2 GB sınırını aşıyor. Daha düşük bir kalite seç.')
        elif job.get('ios_compatible') and isinstance(height, int) and job.get('mode', 'video') == 'video' and reuse:
            # Same resolution in H264 avoids a CPU-bound libx264 transcode on 2 ARM cores.
            preferred = native_format_for_height(json.loads(metadata.read_text(encoding='utf-8')), height)
            if preferred:
                options[options.index('-f') + 1] = preferred + '/' + options[options.index('-f') + 1]
        platform = job.get('platform')
        max_attempts = 4 if platform == 'TikTok' else (2 if reuse else 1)
        source = ['--load-info-json', str(metadata)] if reuse else args[-2:]
        for attempt in range(max_attempts):
            try:
                ctx.run_process(args[:-2] + options + source, directory, 900, job_id)
                break
            except ValueError:
                # Signed URLs/session tokens may expire or be rejected transiently by CDNs.
                log = (directory / 'process.log').read_text(errors='replace')
                http_blocked = any(marker in log for marker in ('HTTP Error 403', 'HTTP Error 410', 'HTTP Error 404'))
                if attempt + 1 >= max_attempts or not http_blocked:
                    raise
                with ctx.lock:
                    ctx.check_job_access(job)
                for pattern in ('*.part', '*.ytdl'):
                    for stale in directory.glob(pattern):
                        stale.unlink(missing_ok=True)
                if platform == 'TikTok':
                    ctx.time.sleep(0.35)
                job['timings']['refreshed_source'] = True
                source = args[-2:]
                # A refreshed extraction can change IDs and available resolutions.
                options = output_options(directory, height, job.get('mode', 'video'), ctx.DOWNLOAD_RATE, platform)
        job['timings']['transfer_merge'] = round(ctx.time.monotonic() - phase_start, 3)
        if not file.exists() or file.stat().st_size == 0:
            download_log = (directory / 'process.log').read_text(errors='replace')
            if any(message in download_log.lower() for message in ('larger than max-filesize', 'larger than the max-filesize')):
                raise ctx.SizeLimitError('Seçilen kalite 2 GB sınırını aşıyor. Daha düşük bir kalite seç.')
            raise ValueError('Video bu kalitede hazırlanamadı. Başka bir kalite veya bağlantı dene.')
    if file.stat().st_size > ctx.MAX_BYTES:
        raise ctx.SizeLimitError('Video 2 GB sınırını aşıyor. Daha düşük kalite seç.')
    if job.get('owner', '').startswith('guest:') and file.stat().st_size > ctx.GUEST_DISK_BYTES:
        raise ctx.GuestSizeLimit('Bu video misafir indirme sınırı olan 300 MB’ı aşıyor. Ücretsiz kayıt olursan 2 GB’a kadar indirebilirsin.')
    if job.get('ios_compatible') and not adopted:
        with ctx.lock:
            job.update(phase='iphone', progress=98, speed=None, eta=None)
            ctx.state.save(job)
        iphone_started = ctx.time.monotonic()
        job['iphone_transcoded'] = ctx.prepare_photos(
            file, ctx.FFMPEG, lambda cmd: ctx.run_process(cmd, directory, 900, job_id), platform=job.get('platform'))
        job['timings']['iphone_prepare'] = round(ctx.time.monotonic() - iphone_started, 3)
        if file.stat().st_size > ctx.MAX_BYTES:
            raise ctx.SizeLimitError('iPhone için hazırlanan video 2 GB sınırını aşıyor. Daha düşük kalite seç.')
    with ctx.lock:
        job.update(phase='verify', progress=max(98, job.get('progress', 0)), speed=None, eta=None)
    if not (0 < (job.get('duration') or 0) <= 1800) or job.get('iphone_transcoded'):
        probe = ctx.subprocess.run(
            [str(Path(ctx.FFMPEG) / 'ffprobe'), '-v', 'error', '-show_entries',
             'format=duration', '-of', 'default=nw=1:nk=1', str(file)],
            capture_output=True, text=True, timeout=15, check=True,
        )
        if float(probe.stdout.strip()) > 1800:
            raise ValueError('En fazla 30 dakikalık bir video seç.')
    grant_nginx_access(ctx, directory, file)
    with ctx.lock:
        ctx.check_job_access(job)
        job['timings']['total'] = round(ctx.time.monotonic() - job['_started'], 3)
        job.update(
            status='complete', phase='complete', progress=100, size=file.stat().st_size,
            updated=ctx.time.time(), _expires_at=ctx.time.time() + ctx.TTL,
        )
        ctx.state.save(job)
    ctx.accounts.finish_job(job_id, 'complete', job)
    ctx.clear_ephemeral_cookies(job_id)


def process_job(ctx, job_id, action):
    """Execute inspect or download workflow for job_id after checking disk headroom."""
    job = ctx.jobs[job_id]
    ctx.check_job_access(job)
    phase_start = ctx.time.monotonic()
    directory = ctx.DATA / job_id
    directory.mkdir(exist_ok=True)
    if shutil.disk_usage(ctx.DATA).free < ctx.MIN_FREE_BYTES:
        raise ValueError('Sunucuda yeterli boş alan yok. Daha sonra tekrar dene.')
    if action == 'inspect':
        process_inspect(ctx, job, job_id, directory, phase_start)
    else:
        process_download(ctx, job, job_id, directory, phase_start)


def prepare_audio_preview(ctx, job_id):
    """Prepare a short 15s MP3 sample for audio preview without recording a download."""
    job = ctx.jobs[job_id]
    directory = ctx.DATA / job_id
    preview = directory / 'preview'
    preview.mkdir(exist_ok=True)
    with ctx.lock:
        job['preview_status'] = 'preparing'
        ctx.state.save(job)
    try:
        ctx.check_job_access(job)
        source_url = ctx._resolve_job_url(job)
        with ctx.lock:
            has_ephemeral = job_id in ctx._ephemeral_cookies
        explicit_x_video = job.get('platform') == 'X' and bool(re.search(r'/video/\d+$', urlsplit(source_url).path.rstrip('/')))
        playlist_item = str(job.get('selected_video') or 1) if (job.get('platform') == 'X' and not explicit_x_video) else '1'
        args = ctx.command(source_url, playlist_items=playlist_item, skip_site_cookies=has_ephemeral)
        metadata = directory / 'source.info.json'
        source = ['--load-info-json', str(metadata)] if metadata.is_file() and ctx.time.time() - metadata.stat().st_mtime < 300 else args[-2:]
        options = [
            '-f', 'worstaudio/worst', '--hls-prefer-native', '--max-filesize', '8M',
            '--limit-rate', '2M', '--no-progress', '-o', str(preview / 'source.%(ext)s'),
        ]
        ctx.run_process(args[:-2] + options + source, preview, 75, job_id)
        sources = [p for p in preview.glob('source.*') if p.suffix not in ('.part', '.ytdl')]
        if len(sources) != 1 or not 0 < sources[0].stat().st_size <= 10 * 1024 * 1024:
            raise ValueError('Ses kaynağı alınamadı.')
        ctx.subprocess.run(
            [str(Path(ctx.FFMPEG) / 'ffmpeg'), '-nostdin', '-v', 'error', '-protocol_whitelist', 'file,pipe',
             '-i', str(sources[0]), '-t', '15', '-vn', '-ac', '2', '-ar', '44100', '-b:a', '96k',
             '-y', str(preview / 'sample.mp3')],
            capture_output=True, timeout=20, check=True,
        )
        sources[0].unlink(missing_ok=True)
        ctx.check_job_access(job)
        sample = preview / 'sample.mp3'
        if not sample.is_file() or not 0 < sample.stat().st_size <= 1024 * 1024:
            raise ValueError('Önizleme hazırlanamadı.')
        result = ctx.subprocess.run(
            [str(Path(ctx.FFMPEG) / 'ffprobe'), '-v', 'error', '-show_entries', 'format=duration',
             '-of', 'default=nw=1:nk=1', str(sample)],
            capture_output=True, text=True, timeout=10, check=True,
        )
        if not 0 < float(result.stdout.strip()) <= 17:
            raise ValueError('Önizleme süresi geçersiz.')
        with ctx.lock:
            job.update(preview_status='ready', preview_error=None)
    except ctx.Cancelled:
        raise
    except Exception:
        if (preview / 'process.log').is_file():
            shutil.copy2(preview / 'process.log', directory / 'preview-error.log')
        shutil.rmtree(preview, ignore_errors=True)
        with ctx.lock:
            job.update(preview_status='error', preview_error='Ses örneği hazırlanamadı. Tekrar deneyebilir veya MP3 indirebilirsin.')


def job_error_fields(ctx, error):
    """Classify worker exception into persisted job error fields."""
    is_transient = isinstance(error, ctx.TransientError)
    is_size_limit = isinstance(error, ctx.SizeLimitError)
    error_kind = 'transient' if is_transient else 'size_limit' if is_size_limit else 'permanent'
    default_code = 'size_limit' if is_size_limit else 'processing_failed'
    return dict(
        status='error',
        error=str(error) if isinstance(error, ValueError) else 'İşlem tamamlanamadı. Başka bir bağlantı dene.',
        updated=ctx.time.time(),
        error_kind=error_kind,
        error_code=getattr(error, 'code', default_code),
        retryable=is_transient,
        upgrade=isinstance(error, ctx.JoinPrompt),
    )


def worker_loop(ctx, inspect_only=False):
    """Consume queued jobs with bounded retries for transient errors."""
    while True:
        job_id, action = ctx.work.get_inspection() if inspect_only else ctx.work.get()
        try:
            with ctx.lock:
                job = ctx.jobs[job_id]
                ctx.check_job_access(job)
                if job['status'] == 'cancelled':
                    continue
            if action == 'preview':
                ctx.prepare_audio_preview(job_id)
                continue
            job['_started'] = ctx.time.monotonic()
            for attempt in range(3):
                try:
                    ctx.check_job_access(job)
                    ctx.process(job_id, action)
                    break
                except ctx.TransientError as error:
                    if attempt == 2:
                        raise
                    with ctx.lock:
                        job.update(phase='retry', retry_count=attempt + 1, speed=None, eta=None)
                        ctx.state.save(job)
                    delay = (10 if error.code == 'rate_limit' else 2) * (attempt + 1)
                    for _ in range(delay * 10):
                        if job.get('cancel_requested'):
                            raise ctx.Cancelled()
                        ctx.time.sleep(0.1)
        except ctx.Cancelled:
            ctx.cancel_prewarm(job_id)
            ctx.clear_ephemeral_cookies(job_id)
            with ctx.lock:
                if job_id in ctx.jobs:
                    if ctx.jobs[job_id].get('dismiss_requested'):
                        ctx.accounts.finish_job(job_id, 'cancelled', ctx.jobs[job_id])
                        ctx.state.delete(job_id)
                        del ctx.jobs[job_id]
                    else:
                        ctx.jobs[job_id].update(status='cancelled', updated=ctx.time.time())
                        ctx.accounts.finish_job(job_id, 'cancelled', ctx.jobs[job_id])
            shutil.rmtree(ctx.DATA / job_id, ignore_errors=True)
        except Exception as error:
            ctx.app.logger.warning('Job %s failed: %s', job_id, type(error).__name__)
            ctx.clear_ephemeral_cookies(job_id)
            with ctx.lock:
                if job_id in ctx.jobs:
                    ctx.jobs[job_id].update(job_error_fields(ctx, error))
                    ctx.accounts.finish_job(job_id, 'error', ctx.jobs[job_id])
            shutil.rmtree(ctx.DATA / job_id, ignore_errors=True)
        finally:
            with ctx.lock:
                if job_id in ctx.jobs:
                    ctx.jobs[job_id]['_action'] = None
                    if ctx.jobs[job_id].get('dismiss_requested') or ctx.jobs[job_id].get('_purge'):
                        shutil.rmtree(ctx.DATA / job_id, ignore_errors=True)
                        ctx.state.delete(job_id)
                        del ctx.jobs[job_id]
                    else:
                        ctx.state.save(ctx.jobs[job_id])
            ctx.work.task_done()


def cleaner_loop(ctx):
    """Periodically evict expired artifacts/jobs and run account database maintenance."""
    while True:
        with ctx.lock:
            for job_id, job in list(ctx.jobs.items()):
                owner = job.get('owner', '')
                if owner.startswith('member:'):
                    member_id = owner.removeprefix('member:')
                    if not ctx.accounts.exists(member_id):
                        ctx.invalidate_member_jobs(member_id, True)
                        continue
                if job_id in ctx._ephemeral_cookies and job['status'] not in ctx.ACTIVE and ctx.time.time() - job.get('updated', 0) > 600:
                    ctx.clear_ephemeral_cookies(job_id)
                if job['status'] not in ctx.ACTIVE and ctx.job_expired(job):
                    ctx.cancel_prewarm(job_id)
                    ctx.clear_ephemeral_cookies(job_id)
                    shutil.rmtree(ctx.DATA / job_id, ignore_errors=True)
                    del ctx.jobs[job_id]
                    ctx.state.delete(job_id)
            for path in ctx.DATA.iterdir():
                if path.is_dir() and path.name not in ctx.jobs and ctx.time.time() - path.stat().st_mtime > ctx.TTL:
                    shutil.rmtree(path, ignore_errors=True)
        if ctx.time.time() - ctx.last_maintenance > 6 * 3600:
            try:
                ctx.accounts.maintenance()
            except Exception:
                ctx.app.logger.exception('Account maintenance failed')
            ctx.last_maintenance = ctx.time.time()
        ctx.time.sleep(60)


def restore_jobs(ctx):
    """Rehydrate persisted non-expired jobs from SQLite on process startup."""
    ctx.work.maxsize = 96  # A running job plus a full waiting queue may survive a restart.
    with ctx.accounts.db() as db:
        members = {row[0] for row in db.execute('SELECT id FROM members')}
    for job in sorted(ctx.state.load(), key=lambda j: j.get('_order', 0)):
        key = job['id']
        if not re.fullmatch('[a-f0-9]{32}', key):
            ctx.state.delete(key)
            continue
        if job.get('owner', '').removeprefix('member:') not in members:
            ctx.state.delete(key)
            shutil.rmtree(ctx.DATA / key, ignore_errors=True)
            continue
        if job['status'] not in ctx.ACTIVE and ctx.job_expired(job):
            ctx.state.delete(key)
            continue
        job['_started'] = ctx.time.monotonic()
        if job['status'] == 'cancelling':
            job.update(status='cancelled', _action=None)
        elif job['status'] in ctx.ACTIVE:
            job.update(status='queued', progress=0, phase='queued', speed=None, eta=None, recovered=True)
            job.pop('_parts', None)
        if job['status'] == 'complete' and not job_output_exists(job, ctx.DATA / key):
            job.update(status='error', error='Dosyanın süresi doldu. Yeniden hazırla.')
        ctx.jobs[key] = job
        if not ctx.accounts.authorized(job['owner'].removeprefix('member:')):
            job.update(status='cancelled', cancel_requested=True, _action=None)
            shutil.rmtree(ctx.DATA / key, ignore_errors=True)
            ctx.state.save(job)
            continue
        if job['status'] == 'queued':
            ctx.work.put_nowait((key, job.get('_action') or ('download' if job.get('quality') is not None else 'inspect')))
        else:
            ctx.state.save(job)
    ctx.work.maxsize = 12
