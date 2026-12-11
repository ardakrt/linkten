"""Media inspection, download, photo/audio rendering, worker/cleaner loops, and startup restoration."""
from contextlib import contextmanager
import inspect
import json
import math
import os
from pathlib import Path
import queue
import re
import shutil
import threading
import time
from urllib.parse import urlsplit
import zlib

from .download_settings import settings as download_settings
from . import ephemeral_cookies as _ephemeral_mod
from .instagram_photos import download_photo_music, photo_entries, render_photo_video
from .process_runner import sanitized_child_env
from .ios_media import fast_native_quality, instant_qualities, native_format, native_format_for_height
from .media import (
    AUDIO_QUALITIES,
    AUDIO_RATES,
    download_details,
    extract_audio_tracks,
    extract_chapters,
    extract_subtitles,
    extension,
    output_options,
    prepack_photos_zip,
    shortcut_quality_labels,
    summarize_video_formats,
    tiktok_video_format,
)
from .shortcut_details import best_source_size
from . import shortcut_pipeline as _shortcut_pipe
from . import spotify_media
from .url_rules import is_youtube_playlist_url


def _parse_sponsorblock_segments(log_path):
    """Parse SponsorBlock segment count reported by yt-dlp in process.log."""
    if not log_path.is_file():
        return None
    try:
        log_text = log_path.read_text(errors='replace')
    except OSError:
        return None
    matches = re.findall(r'\[SponsorBlock\] Found (\d+) segment', log_text)
    if matches:
        return int(matches[-1])
    if '[SponsorBlock] No matching segments were found' in log_text:
        return 0
    return None


_INTERNAL_VALUE_ERROR_MARKERS = (
    'could not convert string to float',
    'invalid literal for int()',
    'substring not found',
    'is not in list',
    'values to unpack',
    'math domain error',
    'expecting value:',
    'extra data: line',
    'unterminated string starting at',
    'time data ',
    'out of range',
    'closed file',
)


def _supports_kwarg(fn, name):
    target = getattr(fn, 'side_effect', None)
    if callable(target):
        fn = target
    try:
        params = inspect.signature(fn).parameters
        return name in params or any(
            p.kind == inspect.Parameter.VAR_KEYWORD for p in params.values()
        )
    except (TypeError, ValueError):
        return True


def _parse_probe_duration(raw_stdout):
    raw = str(raw_stdout or '').strip()
    if not raw or raw.upper() == 'N/A':
        return None
    try:
        val = float(raw)
    except ValueError:
        return None
    return val if math.isfinite(val) and val > 0 else None


def _is_internal_value_error(error):
    if isinstance(error, (json.JSONDecodeError, UnicodeError)):
        return True
    msg = str(error or '').strip().lower()
    if not msg:
        return True
    return any(marker in msg for marker in _INTERNAL_VALUE_ERROR_MARKERS)


def register_media_pipeline(ctx):
    """Bind media processing pipeline, ephemeral/shortcut helpers, and background workers onto ctx."""
    if not hasattr(ctx, 'ffmpeg_semaphore'):
        try:
            ffmpeg_slots = max(1, int(os.environ.get('AKIS_FFMPEG_SLOTS') or min(4, max(2, os.cpu_count() or 2))))
        except ValueError:
            ffmpeg_slots = max(2, min(4, os.cpu_count() or 2))
        ctx.ffmpeg_semaphore = threading.Semaphore(ffmpeg_slots)
    if not hasattr(ctx, '_meta_cache'):
        ctx._meta_cache = {}
    if not hasattr(ctx, '_meta_cache_lock'):
        ctx._meta_cache_lock = threading.Lock()

    _PUBLIC_META_PLATFORMS = frozenset((
        'YouTube', 'TikTok', 'X', 'SoundCloud', 'Twitch',
        'Vimeo', 'Reddit', 'Bluesky', 'Pinterest', 'Threads',
    ))
    _PRIVATE_QUERY_PARAMS = frozenset(('h', 'secret_token', 'token', 'key', 'hash', 'sig', 'auth', 'password', 'pass', 'access_token'))
    _VIMEO_UNLISTED_PATH_RE = re.compile(r'^/\d+/[A-Za-z0-9]{6,}/?$')

    def _is_public_cacheable_url(raw_url, platform):
        if platform not in _PUBLIC_META_PLATFORMS:
            return False
        parsed = urlsplit(str(raw_url or ''))
        if platform == 'Vimeo' and _VIMEO_UNLISTED_PATH_RE.fullmatch(parsed.path or ''):
            return False
        if parsed.query:
            if platform not in ('YouTube', 'Facebook'):
                return False
            for pair in parsed.query.split('&'):
                k = pair.split('=', 1)[0].strip().lower()
                if k in _PRIVATE_QUERY_PARAMS:
                    return False
        return True

    def _meta_cache_enabled():
        return bool(getattr(ctx, 'ENABLE_META_CACHE', getattr(ctx, 'IS_REMOTE_WORKER', False)))

    def _parse_json_line(text):
        for line in (text or '').splitlines():
            if not line.startswith('{'):
                continue
            try:
                parsed = json.loads(line)
            except ValueError:
                continue
            if isinstance(parsed, dict):
                return parsed
        return None

    def _meta_cache_get(cache_key, selected_video, photo_mode, client_profile='std'):
        if not _meta_cache_enabled() or not cache_key:
            return None
        key = (cache_key, int(selected_video or 1), bool(photo_mode), str(client_profile or 'std'))
        now = time.monotonic()
        with ctx._meta_cache_lock:
            entry = ctx._meta_cache.get(key)
            if not entry:
                return None
            exp, blob = entry[0], entry[1]
            if now >= exp:
                ctx._meta_cache.pop(key, None)
                return None
        try:
            return zlib.decompress(blob).decode('utf-8')
        except Exception:
            return None

    def _meta_cache_put(cache_key, selected_video, photo_mode, text, *, platform='', client_profile='std'):
        if not _meta_cache_enabled() or not cache_key or not text or len(text) > 2 * 1024 * 1024:
            return
        try:
            blob = zlib.compress(text.encode('utf-8'), level=1)
        except Exception:
            return
        key = (cache_key, int(selected_video or 1), bool(photo_mode), str(client_profile or 'std'))
        now = time.monotonic()
        with ctx._meta_cache_lock:
            for k in [k for k, v in ctx._meta_cache.items() if now >= v[0]]:
                ctx._meta_cache.pop(k, None)
            if len(ctx._meta_cache) >= 64:
                oldest = sorted(ctx._meta_cache, key=lambda k: ctx._meta_cache[k][0])[:16]
                for k in oldest:
                    ctx._meta_cache.pop(k, None)
            ctx._meta_cache[key] = (now + 180.0, blob, platform)

    def _job_command(url, job, *, playlist_items=None, skip_site_cookies=False):
        kw = {'skip_site_cookies': skip_site_cookies}
        if playlist_items is not None:
            kw['playlist_items'] = playlist_items
        is_guest = str((job or {}).get('owner') or '').startswith('guest:')
        if is_guest and _supports_kwarg(ctx.command, 'is_guest'):
            kw['is_guest'] = True
        return ctx.command(url, **kw)

    def _clear_youtube_meta_cache():
        with ctx._meta_cache_lock:
            stale = [
                k for k, v in ctx._meta_cache.items()
                if (len(v) < 3 or v[2] in ('YouTube', 'Spotify', ''))
                or str(k[0]).startswith(('yt:', 'youtube:', 'https://www.youtube.com/', 'https://youtu.be/', 'https://music.youtube.com/'))
            ]
            for k in stale:
                ctx._meta_cache.pop(k, None)

    def _with_youtube_fast_client(args):
        if '--extractor-args' in args:
            return args
        split_at = args.index('--') if '--' in args else len(args)
        return args[:split_at] + ['--extractor-args', 'youtube:player_client=visionos'] + args[split_at:]

    def _spotify_cache_dir():
        cache_dir = getattr(ctx, 'SPOTIFY_CACHE_DIR', None)
        return cache_dir if isinstance(cache_dir, (str, Path)) and cache_dir else ctx.DATA

    def _find_raw_audio(directory):
        return next(
            (
                p for p in directory.glob('raw.*')
                if p.suffix not in ('.part', '.ytdl') and p.is_file() and p.stat().st_size > 0
            ),
            None,
        )

    def _cleanup_partial_audio(directory):
        for stale in (*directory.glob('video.*'), *directory.glob('raw.*')):
            stale.unlink(missing_ok=True)

    def _run_youtube_audio_command(args, options, directory, job_id, *, single_pass_mp3, out_file, allow_fast=True):
        # Prefer the JS-less visionos client first to avoid tv_samsung's JS solve and 4s pre-roll ad sleep.
        std_cmd = args[:-2] + options + args[-2:]
        if allow_fast:
            fast_cmd = args[:-2] + ['--extractor-args', 'youtube:player_client=visionos'] + options + args[-2:]
            try:
                ctx.run_process(fast_cmd, directory, 900, job_id)
                if single_pass_mp3:
                    if _find_raw_audio(directory) is not None:
                        return
                elif out_file.exists() and out_file.stat().st_size > 0:
                    return
            except (ctx.DownloadError, ctx.TransientError) as err:
                if isinstance(err, ctx.TransientError):
                    ctx.time.sleep(1.0)
            _cleanup_partial_audio(directory)
        ctx.run_process(std_cmd, directory, 900, job_id)

    def _owner_max_duration(owner):
        if str(owner or '').startswith('guest:'):
            val = getattr(ctx, 'GUEST_MAX_DURATION', 900)
            return val if isinstance(val, (int, float)) else 900
        if callable(getattr(ctx, 'owner_max_duration', None)):
            val = ctx.owner_max_duration(owner)
            if isinstance(val, (int, float)):
                return val
        val = getattr(ctx, 'MEMBER_MAX_DURATION', 2700)
        return val if isinstance(val, (int, float)) else 2700

    def _owner_max_file_bytes(owner):
        if str(owner or '').startswith('guest:'):
            val = getattr(ctx, 'GUEST_DISK_BYTES', getattr(ctx, 'MAX_BYTES', 2 * 1024 ** 3))
            return val if isinstance(val, (int, float)) else 2 * 1024 ** 3
        if callable(getattr(ctx, 'owner_max_file_bytes', None)):
            val = ctx.owner_max_file_bytes(owner)
            if isinstance(val, (int, float)):
                return val
        val = getattr(ctx, 'MAX_BYTES', 2 * 1024 ** 3)
        return val if isinstance(val, (int, float)) else 2 * 1024 ** 3

    def _raise_duration_limit(owner, *, item='video', live_note=False):
        if str(owner or '').startswith('guest:'):
            if item == 'track':
                raise ctx.JoinPrompt('Misafir olarak 15 dakikaya kadar parçalar hazırlayabilirsin. Ücretsiz kayıt olursan 45 dakikaya kadar indirebilirsin.')
            raise ctx.JoinPrompt('Misafir olarak 15 dakikaya kadar videolar hazırlayabilirsin. Ücretsiz kayıt olursan 45 dakikaya kadar videoları indirebilirsin.')
        max_dur = _owner_max_duration(owner)
        mins = max(1, round(max_dur / 60))
        is_plus = callable(getattr(ctx, 'is_vip_owner', None)) and bool(ctx.is_vip_owner(owner))
        if not is_plus and mins < 120 and hasattr(ctx, 'PlusUpgradePrompt'):
            if item == 'track':
                raise ctx.PlusUpgradePrompt(f'Free planda en fazla {mins} dakikalık parçalar hazırlanabilir. Ücretsiz Linkten+ ile 120 dakikaya çıkabilirsin.')
            raise ctx.PlusUpgradePrompt(f'Free planda en fazla {mins} dakikalık videolar hazırlanabilir. Ücretsiz Linkten+ ile 120 dakikaya çıkabilirsin.')
        if item == 'track':
            raise ValueError(f'En fazla {mins} dakikalık bir parça seç.')
        if live_note:
            raise ValueError(f'En fazla {mins} dakikalık, canlı yayın olmayan bir video seç.')
        raise ValueError(f'En fazla {mins} dakikalık bir video seç.')

    def _raise_file_size_limit(owner, *, prefix='Seçilen kalite'):
        if str(owner or '').startswith('guest:'):
            guest_mb = max(1, round(getattr(ctx, 'GUEST_DISK_BYTES', 500 * 1024 * 1024) / (1024 ** 2)))
            raise ctx.GuestSizeLimit(f'Bu video misafir indirme sınırı olan {guest_mb} MB’ı aşıyor. Ücretsiz kayıt olursan 2 GB’a kadar indirebilirsin.')
        limit_bytes = _owner_max_file_bytes(owner)
        limit_gb = max(1, round(limit_bytes / (1024 ** 3)))
        is_plus = callable(getattr(ctx, 'is_vip_owner', None)) and bool(ctx.is_vip_owner(owner))
        if not is_plus and limit_gb < 4:
            raise ctx.SizeLimitError(f'{prefix} {limit_gb} GB sınırını aşıyor. Daha düşük bir kalite seç veya ücretsiz Linkten+ ile 4 GB sınırını aç.')
        raise ctx.SizeLimitError(f'{prefix} {limit_gb} GB sınırını aşıyor. Daha düşük bir kalite seç.')

    def _process_preseeded_ytm_inspect(job, job_id, phase_start):
        track = job.get('_music_search_track') or {}
        dur = track.get('duration') or 0
        owner = job.get('owner', '')
        max_dur = _owner_max_duration(owner)
        if dur > max_dur:
            _raise_duration_limit(owner, item='track')
        audio_est = {str(rate): round(dur * rate * 1000 / 8) if dur else None for rate in AUDIO_RATES}
        use_remote_dl = False
        with ctx.lock:
            ctx.check_job_access(job)
            req_q = job.get('requested_quality')
            is_lossless_fmt = (job.get('audio_format') in ('flac', 'wav')) or (req_q == 'lossless')
            job.update(
                qualities=[],
                max_height=None,
                estimates={'video': {}, 'audio': audio_est},
                best_source_bytes=None,
                audio_available=True,
                audio_only=True,
                mode='audio',
                quality='lossless' if is_lossless_fmt else (req_q if req_q in AUDIO_RATES else 320),
                _preseeded_inspect=True,
                updated=time.time(),
            )
            if is_lossless_fmt and job.get('audio_format') not in ('flac', 'wav'):
                job['audio_format'] = 'flac'
            job.update(download_settings(job, dur, mode='audio', platform='YouTube'))
            job['timings']['inspect'] = round(time.monotonic() - phase_start, 3)
            rw = getattr(ctx, 'remote_worker', None)
            use_remote_dl = bool(rw is not None and rw.enabled() and not getattr(ctx, 'IS_REMOTE_WORKER', False))
            if use_remote_dl:
                job['status'] = 'queued'
                job['phase'] = 'queued'
                try:
                    ctx.work.put_nowait((job_id, 'download'))
                    ctx.state.save(job)
                except queue.Full:
                    use_remote_dl = False
                    job['status'] = 'downloading'
                    ctx.state.save(job)
            else:
                job['status'] = 'downloading'
                ctx.state.save(job)
        if not use_remote_dl and not getattr(ctx, 'IS_REMOTE_WORKER', False):
            ctx.process(job_id, 'download')

    @contextmanager
    def _ffmpeg_slot(job):
        # Yield promptly if a queued job is cancelled while waiting for a CPU transcode slot.
        while not ctx.ffmpeg_semaphore.acquire(timeout=0.25):
            with ctx.lock:
                ctx.check_job_access(job)
        try:
            with ctx.lock:
                ctx.check_job_access(job)
            yield
        finally:
            ctx.ffmpeg_semaphore.release()

    # --- Ephemeral cookie bindings ---
    def store_ephemeral_cookies(job_id, cookie_text):
        _ephemeral_mod.store_ephemeral_cookies(ctx._ephemeral_cookies, ctx.lock, job_id, cookie_text)

    def clear_ephemeral_cookies(job_id):
        _ephemeral_mod.clear_ephemeral_cookies(ctx._ephemeral_cookies, ctx.lock, ctx.DATA, job_id)

    def with_ephemeral_cookie_file(job_id, directory):
        return _ephemeral_mod.with_ephemeral_cookie_file(ctx._ephemeral_cookies, ctx.lock, job_id, directory)

    # --- Shortcut fast-path bindings ---
    def _probe_tiktok_video_redirect(job_id, url):
        return _shortcut_pipe.probe_tiktok_video_redirect(ctx, job_id, url)

    def setup_instant_menu(job):
        return _shortcut_pipe.setup_instant_menu(ctx, job)

    def wait_for_shortcut_job(job_id, timeout=None):
        return _shortcut_pipe.wait_for_shortcut_job(ctx, job_id, timeout=timeout)

    def _prewarm_active():
        return _shortcut_pipe.prewarm_active(ctx)

    def cancel_prewarm(job_id, wait=False):
        return _shortcut_pipe.cancel_prewarm(ctx, job_id, wait=wait)

    def _prewarm_matches(job, entry, source_info):
        return _shortcut_pipe.prewarm_matches(job, entry, source_info)

    def _run_prewarm(job_id, directory, entry):
        return _shortcut_pipe.run_prewarm(ctx, job_id, directory, entry)

    def _maybe_prewarm(job, job_id, directory, source_info):
        return _shortcut_pipe.maybe_prewarm(ctx, job, job_id, directory, source_info)

    def _try_adopt_prewarm(job, job_id, directory):
        return _shortcut_pipe.try_adopt_prewarm(ctx, job, job_id, directory)

    # --- Photo, carousel, and format helpers ---
    def _complete_image_job(job, job_id, directory, items, *, title=None, cache_hit=False, expires_at=None):
        """Publish verified carousel photo outputs after enforcing guest quota and nginx ACLs."""
        total_size = sum(i.get('size', 0) for i in items)
        if job.get('owner', '').startswith('guest:') and total_size > ctx.GUEST_DISK_BYTES:
            guest_mb = max(1, round(ctx.GUEST_DISK_BYTES / (1024 ** 2)))
            free_gb = max(1, round(getattr(ctx, 'MEMBER_DISK_BYTES', 4 * 1024 ** 3) / (1024 ** 3)))
            raise ctx.JoinPrompt(f'Bu fotoğraf gönderisi misafir indirme sınırı olan {guest_mb} MB’ı aşıyor. Ücretsiz kayıt olursan {free_gb} GB kotayla tüm fotoğrafları indirebilirsin.')
        if items:
            ctx._grant_nginx_access(directory, *(directory / f"photo-{i['index']}.jpg" for i in items))
        with ctx.lock:
            ctx.check_job_access(job)
            if cache_hit:
                job['timings']['output_cache_hit'] = True
            job['timings']['total'] = round(time.monotonic() - job['_started'], 3)
            job.update(
                status='complete', phase='complete', progress=100, media_type='image',
                items=items, image_count=len(items), quality='best',
                size=total_size, updated=time.time(),
                _expires_at=expires_at if expires_at is not None else time.time() + ctx.TTL,
                **({'title': title} if title else {}),
            )
            ctx.state.save(job)
        if job.get('_client_version') and not getattr(ctx, 'IS_REMOTE_WORKER', False) and items:
            threading.Thread(
                target=prepack_photos_zip,
                args=(directory, len(items)),
                kwargs={
                    'grant_acl': getattr(ctx, '_grant_nginx_access', None),
                    'min_free_bytes': getattr(ctx, 'MIN_FREE_BYTES', None),
                },
                daemon=True,
            ).start()
        ctx.accounts.finish_job(job_id, 'complete', job)
        ctx.clear_ephemeral_cookies(job_id)

    def _image_runner(directory, job_id, count, job=None):
        def _run_image_cmd(argv):
            is_ffmpeg = bool(argv) and Path(str(argv[0])).name.lower().startswith('ffmpeg')
            if is_ffmpeg:
                if job is not None:
                    with _ffmpeg_slot(job):
                        if count <= 1:
                            return ctx.run_process(argv, directory, 180, job_id)
                        return ctx._run_managed_process(
                            argv, directory, 180, job_id,
                            track_progress=False, log_name=f'photo-{threading.get_ident()}.log',
                        )
                sem = getattr(ctx, 'ffmpeg_semaphore', None)
                if sem is not None:
                    with sem:
                        if count <= 1:
                            return ctx.run_process(argv, directory, 180, job_id)
                        return ctx._run_managed_process(
                            argv, directory, 180, job_id,
                            track_progress=False, log_name=f'photo-{threading.get_ident()}.log',
                        )
            if count <= 1:
                return ctx.run_process(argv, directory, 180, job_id)
            return ctx._run_managed_process(
                argv, directory, 180, job_id,
                track_progress=False, log_name=f'photo-{threading.get_ident()}.log',
            )

        return _run_image_cmd

    def _finalize_image_inspection(job, job_id, directory, info, images, args):
        """Download, verify, and publish carousel photo items for an inspected post."""
        with ctx.lock:
            job.update(status='downloading', phase='photos', title=info.get('title') or 'Fotoğraflar', progress=10)
            ctx.state.save(job)
        items = ctx.prepare_images(images, directory, args, ctx.FFMPEG, _image_runner(directory, job_id, len(images), job))
        _complete_image_job(job, job_id, directory, items)

    def _process_mixed_photos(job, job_id, directory):
        """Download and publish still-image items chosen from a mixed Shortcut carousel."""
        with ctx.lock:
            cached_images = ctx.reuse_images(job, ctx.jobs, ctx.DATA, ctx.job_expired)
        if cached_images:
            _complete_image_job(
                job, job_id, directory, cached_images['items'],
                title=cached_images['title'], cache_hit=True, expires_at=cached_images['_expires_at'],
            )
            return
        photos_file = directory / 'source-photos.json'
        if not photos_file.is_file():
            raise ValueError('Fotoğraf listesi bulunamadı. Bağlantıyı tekrar paylaş.')
        images = json.loads(photos_file.read_text(encoding='utf-8'))
        with ctx.lock:
            has_ephemeral = job_id in ctx._ephemeral_cookies
            job.update(status='downloading', phase='photos', progress=10)
            ctx.state.save(job)
        args = _job_command(ctx._resolve_job_url(job), job, skip_site_cookies=has_ephemeral)
        items = ctx.prepare_images(images, directory, args, ctx.FFMPEG, _image_runner(directory, job_id, len(images), job))
        _complete_image_job(job, job_id, directory, items, title=job.get('title') or 'Fotoğraflar')

    def _process_photo_post_media(job, job_id, directory, file, mode):
        """Render photo(s) + optional background music as video.mp4, or extract background audio as video.mp3."""
        photos_file = directory / 'source-photos.json'
        if not photos_file.is_file():
            raise ValueError('Fotoğraf listesi bulunamadı. Bağlantıyı tekrar paylaş.')
        images = json.loads(photos_file.read_text(encoding='utf-8'))
        music_file = directory / 'source-photo-music.json'
        music = json.loads(music_file.read_text(encoding='utf-8')) if music_file.is_file() else None
        with ctx.lock:
            has_ephemeral = job_id in ctx._ephemeral_cookies
        args = _job_command(ctx._resolve_job_url(job), job, skip_site_cookies=has_ephemeral)
        if mode == 'audio':
            if not music:
                raise ValueError('Bu gönderide indirilebilen bir ses kanalı bulunamadı.')
            downloaded = download_photo_music(
                music, directory, args, lambda cmd: ctx.run_process(cmd, directory, 180, job_id),
                tools=ctx.FFMPEG,
            )
            bitrate = str(int(job.get('quality') or 320)) + 'k'
            tmp = file.with_name('photo-audio.tmp.mp3')
            try:
                with _ffmpeg_slot(job):
                    ctx.run_process([
                        str(Path(ctx.FFMPEG) / 'ffmpeg'), '-nostdin', '-y', '-protocol_whitelist', 'file,pipe', '-i', str(downloaded),
                        '-vn', '-acodec', 'libmp3lame', '-b:a', bitrate, '-map_metadata', '-1', str(tmp),
                    ], directory, 180, job_id)
                if not tmp.is_file() or tmp.stat().st_size == 0:
                    raise ValueError('Ses dosyası hazırlanamadı.')
                tmp.replace(file)
                return {}
            finally:
                tmp.unlink(missing_ok=True)
        with ctx.lock:
            job.update(phase='merge', progress=75, speed=None, eta=None)
            ctx.state.save(job)

        def _photo_video_runner(cmd):
            is_ffmpeg = bool(cmd) and Path(str(cmd[0])).name.lower().startswith('ffmpeg')
            log_name = f'photo-{threading.get_ident()}.log' if (len(images) > 1 and not is_ffmpeg) else 'process.log'
            if is_ffmpeg:
                with _ffmpeg_slot(job):
                    return ctx._run_managed_process(cmd, directory, 300, job_id, track_progress=False, log_name=log_name)
            return ctx._run_managed_process(cmd, directory, 300, job_id, track_progress=False, log_name=log_name)

        return render_photo_video(images, music, directory, args, ctx.FFMPEG, _photo_video_runner)

    def _summarize_entry(item, select_quality, ios_compatible):
        summary = dict(summarize_video_formats(item, select_quality=select_quality))
        fmts = item.get('formats') or []
        summary['chapters'] = extract_chapters(item)
        summary['subtitles'] = extract_subtitles(item)
        summary['audio_tracks'] = extract_audio_tracks(item)
        summary['audio_only'] = bool(
            not any(f.get('vcodec') not in (None, 'none') for f in fmts)
            and summary.get('audio_available')
        )
        if select_quality:
            summary['quality_labels'] = shortcut_quality_labels(fmts)
            summary['best_source_bytes'] = best_source_size(item)
            if ios_compatible:
                summary['instant_qualities'] = instant_qualities(item, summary['qualities'])
        return summary

    def _tiktok_format_selector(source_info, preferred, quality, mirror='-0', *, raw_height=False):
        """Prefer the requested TikTok CDN mirror suffix first while retaining native/generic fallback."""
        base = tiktok_video_format(quality, mirror, raw_height=raw_height)
        if not preferred:
            return base
        by_id = {str(f.get('format_id')) for f in ((source_info or {}).get('formats') or [])}
        alt = (preferred[:-2] + mirror) if len(preferred) > 2 and preferred[-2:] in ('-0', '-1') else None
        if alt and alt != preferred and alt in by_id:
            return f'{alt}/{preferred}/{base}'
        return f'{preferred}/{base}'

    def _resolve_spotify_youtube_url(job, directory, track, job_id):
        resolved = job.get('_resolved_youtube_url')
        if resolved:
            return resolved
        candidates = job.get('_spotify_candidates') or []
        if candidates:
            yt_url, yt_id = candidates[0]['url'], candidates[0]['youtube_id']
        elif isinstance(track, dict) and track.get('verified') is True:
            yt_url, yt_id = spotify_media.match_spotify_track(
                track, data_dir=_spotify_cache_dir(), ytdlp_search_fn=_spotify_search_runner(directory, job_id),
            )
        else:
            found = spotify_media.match_spotify_candidates(
                track, data_dir=_spotify_cache_dir(), ytdlp_search_fn=_spotify_search_runner(directory, job_id), limit=1,
            )
            if not found:
                raise ctx.DownloadError('Bu Spotify şarkısı için eşleşen bir ses kaynağı bulunamadı.', 'no_media')
            yt_url, yt_id = found[0]['url'], found[0]['youtube_id']
        job['_resolved_youtube_url'] = yt_url
        job['_matched_youtube_id'] = yt_id
        return yt_url

    def _spotify_search_runner(directory, job_id):
        def ytdlp_search(query):
            cmd = [
                ctx.YTDLP, '--ignore-config', '--flat-playlist', '--dump-single-json',
                '--no-warnings', '--socket-timeout', '15',
            ]
            if ctx.YOUTUBE_PROXY:
                cmd.extend(['--proxy', ctx.YOUTUBE_PROXY])
            cmd.extend(['--', 'ytsearch6:' + query])
            out = ctx.run_process(cmd, directory, 45, job_id)
            parsed = _parse_json_line(out)
            return (parsed or {}).get('entries') or []
        return ytdlp_search

    def _process_spotify_inspect(job, job_id, directory, phase_start):
        preseeded = directory / 'spotify-track.json'
        authoritative_meta = False
        if preseeded.is_file():
            try:
                meta = json.loads(preseeded.read_text(encoding='utf-8'))
                authoritative_meta = bool(isinstance(meta, dict) and meta.get('verified') is True)
            except (OSError, json.JSONDecodeError):
                meta = spotify_media.fetch_spotify_metadata(job['url'])
                authoritative_meta = True
        else:
            meta = spotify_media.fetch_spotify_metadata(job['url'])
            authoritative_meta = True
        if meta['kind'] in ('playlist', 'album'):
            if authoritative_meta and isinstance(meta.get('tracks'), list):
                meta = dict(meta)
                meta['tracks'] = [
                    dict(t, verified=True) if isinstance(t, dict) else t
                    for t in meta['tracks']
                ]
            col_path = directory / 'spotify-collection.json'
            col_path.write_text(json.dumps(meta, ensure_ascii=False), encoding='utf-8')
            col_path.chmod(0o600)
            with ctx.lock:
                ctx.check_job_access(job)
                job.update(
                    title=meta['title'],
                    duration=None,
                    thumbnail=meta.get('thumbnail'),
                    qualities=[],
                    max_height=None,
                    estimates={'video': {}, 'audio': {}},
                    best_source_bytes=None,
                    audio_available=True,
                    audio_only=True,
                    mode='audio',
                    spotify_kind=meta['kind'],
                    spotify_owner=meta.get('owner') or '',
                    spotify_total=meta.get('total_tracks') or len(meta.get('tracks') or []),
                    spotify_tracks=meta.get('tracks') or [],
                    status='ready',
                    updated=time.time(),
                )
                job['timings']['inspect'] = round(time.monotonic() - phase_start, 3)
                ctx.state.save(job)
            return

        owner = job.get('owner', '')
        max_dur = _owner_max_duration(owner)
        dur = meta.get('duration') or 0
        if dur > max_dur:
            _raise_duration_limit(owner, item='track')
        meta_to_save = dict(meta)
        if authoritative_meta:
            meta_to_save['verified'] = True
        else:
            meta_to_save.pop('verified', None)
        track_path = directory / 'spotify-track.json'
        track_path.write_text(json.dumps(meta_to_save, ensure_ascii=False), encoding='utf-8')
        track_path.chmod(0o600)
        with ctx.lock:
            job['_preseeded_inspect'] = True
        artist = (meta.get('artist') or '').strip()
        raw_title = (meta.get('title') or 'Şarkı').strip()
        display_title = f'{artist} - {raw_title}' if artist and artist.lower() != 'spotify' and artist.lower() not in raw_title.lower() else raw_title
        audio_est = {str(rate): round(dur * rate * 1000 / 8) if dur else None for rate in AUDIO_RATES}
        candidates = []
        source = None
        if not job.get('auto_prepare'):
            try:
                candidates = spotify_media.match_spotify_candidates(
                    meta, data_dir=_spotify_cache_dir(), ytdlp_search_fn=_spotify_search_runner(directory, job_id), limit=3,
                )
                if candidates:
                    source = spotify_media.spotify_source(candidates[0])
            except (ctx.DownloadError, OSError):
                # Keep Spotify metadata available when a source lookup has to wait for preparation.
                pass
        with ctx.lock:
            ctx.check_job_access(job)
            job.update(
                title=display_title,
                duration=meta.get('duration'),
                thumbnail=meta.get('thumbnail'),
                qualities=[],
                max_height=None,
                estimates={'video': {}, 'audio': audio_est},
                best_source_bytes=None,
                audio_available=True,
                audio_only=True,
                mode='audio',
                spotify_kind='track',
                spotify_track=raw_title,
                spotify_artist=artist,
                spotify_album=meta.get('album') or '',
                spotify_source=source,
                _spotify_candidates=candidates,
                updated=time.time(),
            )
            job.pop('spotify_tracks', None)
            job['timings']['inspect'] = round(time.monotonic() - phase_start, 3)
            remote_chain = False
            if job.get('auto_prepare'):
                job.update(download_settings(job, job.get('duration') or 0, mode='audio', platform='Spotify'))
                req_q = job.get('requested_quality')
                is_lossless_fmt = (job.get('audio_format') in ('flac', 'wav')) or (req_q == 'lossless')
                job['mode'] = 'audio'
                job['quality'] = 'lossless' if is_lossless_fmt else (req_q if req_q in AUDIO_RATES else 320)
                if is_lossless_fmt and job.get('audio_format') not in ('flac', 'wav'):
                    job['audio_format'] = 'flac'
                rw = getattr(ctx, 'remote_worker', None)
                use_remote_dl = bool(rw is not None and rw.enabled() and not getattr(ctx, 'IS_REMOTE_WORKER', False))
                remote_chain = bool(getattr(ctx, 'IS_REMOTE_WORKER', False) and job.get('_remote_auto_chain') and job.get('_remote_write_url'))
                if use_remote_dl:
                    job['status'] = 'queued'
                    job['phase'] = 'queued'
                else:
                    job['status'] = 'ready' if (getattr(ctx, 'IS_REMOTE_WORKER', False) and not remote_chain) else 'downloading'
            else:
                use_remote_dl = False
                job['status'] = 'ready'
            ctx.state.save(job)
            if job.get('auto_prepare') and use_remote_dl:
                try:
                    ctx.work.put_nowait((job_id, 'download'))
                except queue.Full:
                    use_remote_dl = False
                    job['status'] = 'ready' if getattr(ctx, 'IS_REMOTE_WORKER', False) else 'downloading'
                    ctx.state.save(job)
        if job.get('auto_prepare') and not use_remote_dl and (not getattr(ctx, 'IS_REMOTE_WORKER', False) or remote_chain):
            ctx.process(job_id, 'download')

    def _process_youtube_playlist_inspect(job, job_id, directory, phase_start, yt_pl):
        list_id, is_yt_music = yt_pl
        has_ephemeral = job_id in ctx._ephemeral_cookies
        args = ctx.playlist_command(list_id, max_items=100, skip_site_cookies=has_ephemeral)
        try:
            text = ctx.run_process(args, directory, 90, job_id)
        except ValueError as error:
            if '--cookies' not in args or (isinstance(error, ctx.DownloadError) and error.code not in ('login_required', 'unknown', 'unavailable')):
                raise
            args = ctx.playlist_command(list_id, max_items=100, skip_site_cookies=True)
            text = ctx.run_process(args, directory, 90, job_id)
        info = _parse_json_line(text)
        if not info or not isinstance(info, dict):
            raise ValueError('Oynatma listesi bilgileri alınamadı.')
        tracks = []
        for entry in (info.get('entries') or []):
            if not isinstance(entry, dict):
                continue
            vid = str(entry.get('id') or '').strip()
            if not re.fullmatch(r'[A-Za-z0-9_-]{11}', vid):
                continue
            raw_title = (entry.get('title') or '').strip()
            if not raw_title or raw_title in ('[Private video]', '[Deleted video]'):
                continue
            if entry.get('availability') in ('private', 'needs_auth', 'subscriber_only', 'premium_only'):
                continue
            if entry.get('live_status') in ('is_live', 'is_upcoming'):
                continue
            dur = entry.get('duration')
            if isinstance(dur, (int, float)) and dur > max(getattr(ctx, 'MEMBER_MAX_DURATION', 2700), 7200):
                continue
            artist = (entry.get('uploader') or entry.get('channel') or '').strip()
            if artist.endswith(' - Topic'):
                artist = artist[:-8].strip()
            thumbs = entry.get('thumbnails') or []
            thumb = next((t.get('url') for t in reversed(thumbs) if isinstance(t, dict) and (t.get('url') or '').startswith('https://')), None)
            if not thumb:
                thumb = f'https://i.ytimg.com/vi/{vid}/hqdefault.jpg'
            track_url = f'https://music.youtube.com/watch?v={vid}' if is_yt_music else f'https://www.youtube.com/watch?v={vid}'
            tracks.append(dict(
                index=len(tracks) + 1,
                id=vid,
                url=track_url,
                title=raw_title,
                artist=artist,
                duration=int(round(dur)) if isinstance(dur, (int, float)) and dur > 0 else None,
                thumbnail=thumb,
            ))
            if len(tracks) >= 100:
                break
        if not tracks:
            raise ValueError('Bu oynatma listesinde indirilebilir parça veya video bulunamadı.')
        pl_thumbs = info.get('thumbnails') or []
        pl_thumb = next((t.get('url') for t in reversed(pl_thumbs) if isinstance(t, dict) and (t.get('url') or '').startswith('https://')), None) or tracks[0]['thumbnail']
        pl_title = (info.get('title') or ('YouTube Music Listesi' if is_yt_music else 'YouTube Oynatma Listesi')).strip()
        pl_owner = (info.get('uploader') or info.get('channel') or '').strip()
        col_meta = dict(
            kind='playlist',
            title=pl_title,
            owner=pl_owner,
            thumbnail=pl_thumb,
            total_tracks=int(info.get('playlist_count') or len(tracks)),
            tracks=tracks,
            platform='YouTube Music' if is_yt_music else 'YouTube',
        )
        col_path = directory / 'spotify-collection.json'
        col_path.write_text(json.dumps(col_meta, ensure_ascii=False), encoding='utf-8')
        col_path.chmod(0o600)
        with ctx.lock:
            ctx.check_job_access(job)
            job.update(
                title=pl_title,
                duration=None,
                thumbnail=pl_thumb,
                qualities=['best', 360, 480, 720, 1080],
                max_height=None,
                estimates={'video': {}, 'audio': {}},
                best_source_bytes=None,
                audio_available=True,
                audio_only=False,
                mode='audio' if is_yt_music else 'video',
                collection_video_allowed=True,
                collection_platform='YouTube Music' if is_yt_music else 'YouTube',
                spotify_kind='playlist',
                spotify_owner=pl_owner,
                spotify_total=col_meta['total_tracks'],
                spotify_tracks=tracks,
                status='ready',
                updated=time.time(),
            )
            job['timings']['inspect'] = round(time.monotonic() - phase_start, 3)
            ctx.state.save(job)

    # --- Core inspect and download phases ---
    def _process_inspect(job, job_id, directory, phase_start):
        with ctx.lock:
            job.update(status='inspecting', phase='inspect')
            has_ephemeral = job_id in ctx._ephemeral_cookies
            no_reuse = has_ephemeral or bool(job.get('_no_reuse'))
            ctx.state.save(job)
        if job.get('platform') == 'Spotify':
            _process_spotify_inspect(job, job_id, directory, phase_start)
            return
        yt_pl = is_youtube_playlist_url(job.get('url'))
        if job.get('platform') == 'YouTube' and yt_pl:
            _process_youtube_playlist_inspect(job, job_id, directory, phase_start, yt_pl)
            return
        source_url = ctx._resolve_job_url(job)
        explicit_x_video = job.get('platform') == 'X' and bool(re.search(r'/video/\d+$', urlsplit(source_url).path.rstrip('/')))
        inspect_playlist = (
            '1:8' if (job.get('platform') == 'X' and not explicit_x_video)
            else '1:21' if job.get('platform') == 'Instagram'
            else '1'
        )
        args = _job_command(source_url, job, playlist_items=inspect_playlist, skip_site_cookies=has_ephemeral)
        strip_cookies = bool(no_reuse or '--cookies' in args)
        photo_mode = job.get('include_photos') and job['platform'] in ('Instagram', 'TikTok', 'X')
        photo_retry_target = job.get('_photo_retry_target')
        interactive_photo = bool(job.get('select_quality') or job.get('_photo_choice')) and not job.get('auto_prepare') and not job.get('_deferred_choice')
        if photo_mode and not interactive_photo and photo_retry_target not in ('video', 'audio'):
            with ctx.lock:
                cached_images = ctx.reuse_images(job, ctx.jobs, ctx.DATA, ctx.job_expired)
            if cached_images:
                _complete_image_job(
                    job, job_id, directory, cached_images['items'],
                    title=cached_images['title'], cache_hit=True, expires_at=cached_images['_expires_at'],
                )
                return
        if photo_mode and job['platform'] == 'TikTok' and job.get('_tiktok_probing'):
            probe_deadline = time.monotonic() + 0.5
            with ctx.lock:
                while job.get('_tiktok_probing'):
                    rem = probe_deadline - time.monotonic()
                    if rem <= 0:
                        break
                    ctx.job_cv.wait(rem)
        inspect_options = ['--dump-single-json', '--skip-download']
        if photo_mode:
            inspect_options.append('--ignore-no-formats-error')
        gallery_used = False
        yt_fast_inspect = (
            job.get('platform') == 'YouTube'
            and not has_ephemeral
            and not job.get('_youtube_std_client')
            and (job.get('subtitle_mode') or 'none') == 'none'
            and bool(job.get('auto_prepare') or job.get('_deferred_choice') or job.get('mode') == 'audio')
        )
        meta_client_profile = 'fast' if yt_fast_inspect else 'std'
        used_client_profile = meta_client_profile
        with ctx.lock:
            cached_metadata = ctx.reuse_metadata(job, ctx.jobs, ctx.DATA, ctx.job_expired)
        allow_public_cache = (
            not no_reuse
            and not strip_cookies
            and _is_public_cacheable_url(source_url, job.get('platform'))
            and int(job.get('selected_video') or 1) == 1
        )
        if cached_metadata is None and allow_public_cache:
            cached_metadata = _meta_cache_get(job.get('_cache_key'), 1, photo_mode, meta_client_profile)
        direct_tiktok_photo = (
            photo_mode
            and job['platform'] == 'TikTok'
            and ('/photo/' in urlsplit(source_url).path or bool(job.get('_tiktok_is_photo')))
        )
        direct_photo_cmd = ctx._photo_extract_command(source_url, require_binary=True) if direct_tiktok_photo else None
        try:
            if cached_metadata is not None:
                text = cached_metadata
                with ctx.lock:
                    job.setdefault('timings', {})['metadata_cache_hit'] = True
            elif direct_photo_cmd:
                text = ctx.run_process(direct_photo_cmd, directory, 100, job_id)
                gallery_used = True
            elif yt_fast_inspect:
                fast_args = _with_youtube_fast_client(args)
                try:
                    text = ctx.run_process(fast_args[:-2] + inspect_options + fast_args[-2:], directory, 100, job_id)
                    fast_info = _parse_json_line(text)
                    if not fast_info or not (fast_info.get('formats') or []):
                        raise ctx.DownloadError('İçerik alınamadı.', 'no_media')
                except (ctx.DownloadError, ctx.TransientError):
                    with ctx.lock:
                        job['_youtube_std_client'] = True
                    used_client_profile = 'std'
                    text = ctx.run_process(args[:-2] + inspect_options + args[-2:], directory, 100, job_id)
            else:
                text = ctx.run_process(args[:-2] + inspect_options + args[-2:], directory, 100, job_id)
        except ctx.TransientError:
            raise
        except ValueError as error:
            if gallery_used or not photo_mode or job['platform'] not in ('TikTok', 'X'):
                raise
            if isinstance(error, ctx.DownloadError) and error.code not in ('unknown', 'no_media', 'unsupported'):
                raise
            photo_cmd = ctx._photo_extract_command(source_url, require_binary=True)
            if not photo_cmd:
                raise
            text = ctx.run_process(photo_cmd, directory, 100, job_id)
            gallery_used = True
        info = _parse_json_line(text)
        video_entries = None
        mixed_photo_count = 0
        selected_video = int(job.get('selected_video') or 1)
        select_q = bool(job.get('select_quality'))
        ios_opt = bool(job.get('ios_compatible'))
        # Multi-video X posts and Instagram carousels (including Shortcut mixed photo+video carousels).
        if job.get('platform') in ('X', 'Instagram') and info and info.get('_type') in ('playlist', 'multi_video'):
            raw_items = [item for item in (info.get('entries') or []) if isinstance(item, dict)]
            entries = [
                item for item in raw_items
                if any(f.get('vcodec') not in (None, 'none') for f in (item.get('formats') or []))
            ]
            still_items = [
                item for item in raw_items
                if not item.get('formats') and not item.get('duration')
                and any((t.get('url') or '').startswith('https://') for t in (item.get('thumbnails') or []))
            ]
            can_use_videos = bool(entries) and (
                job.get('platform') == 'X' or not still_items or not photo_mode or select_q
            )
            if can_use_videos:
                if selected_video > len(entries):
                    raise ValueError(f'Bu gönderide {len(entries)} video bulundu.')
                if photo_mode and select_q and still_items:
                    capped_photos = ([ctx._strip_cookie_secrets(item) for item in still_items[:20]]
                                     if strip_cookies else still_items[:20])
                    photos_file = directory / 'source-photos.json'
                    photos_file.write_text(json.dumps(capped_photos), encoding='utf-8')
                    photos_file.chmod(0o600)
                    mixed_photo_count = len(capped_photos)
                    if photo_retry_target == 'photos' and job.get('auto_prepare'):
                        with ctx.lock:
                            job.update(mixed_photo_count=mixed_photo_count, title=info.get('title') or job.get('title') or 'Fotoğraflar')
                            ctx.state.save(job)
                        _process_mixed_photos(job, job_id, directory)
                        return
                if len(entries) > 1:
                    entries_clean = [ctx._strip_cookie_secrets(item) for item in entries] if strip_cookies else entries
                    entries_file = directory / 'source-entries.json'
                    entries_file.write_text(json.dumps(entries_clean), encoding='utf-8')
                    entries_file.chmod(0o600)
                    video_entries = [
                        dict(index=i + 1, **_summarize_entry(item, select_q, ios_opt))
                        for i, item in enumerate(entries_clean)
                    ]
                info = entries[selected_video - 1]
        elif job.get('platform') in ('X', 'Instagram') and info and (directory / 'source-entries.json').is_file():
            entries_clean = json.loads((directory / 'source-entries.json').read_text(encoding='utf-8'))
            if len(entries_clean) > 1:
                video_entries = [
                    dict(index=i + 1, **_summarize_entry(item, select_q, ios_opt))
                    for i, item in enumerate(entries_clean)
                ]
        # X can return success with metadata but no playable formats for photos.
        if photo_mode and job['platform'] in ('TikTok', 'X') and not gallery_used and not any(
                f.get('vcodec') not in (None, 'none') for f in (info or {}).get('formats', [])):
            fallback_photo_cmd = ctx._photo_extract_command(source_url)
            if fallback_photo_cmd:
                try:
                    text = ctx.run_process(fallback_photo_cmd, directory, 100, job_id)
                except FileNotFoundError:
                    pass
                else:
                    info = _parse_json_line(text)
        images = photo_entries(info) if (photo_mode and info and not mixed_photo_count) else None
        if images:
            music = info.get('_akis_music') or info.get('music')
            valid_music = isinstance(music, dict) and isinstance(music.get('url'), str) and music['url'].startswith('https://')
            interactive_photo = bool(job.get('select_quality') or job.get('_photo_choice'))
            retry_photo_media = bool(job.get('auto_prepare') and photo_retry_target in ('video', 'audio'))
            if (interactive_photo and not job.get('auto_prepare') and not job.get('_deferred_choice')) or retry_photo_media:
                capped_photos = ([ctx._strip_cookie_secrets(item) for item in images[:20]]
                                 if strip_cookies else images[:20])
                photos_file = directory / 'source-photos.json'
                photos_file.write_text(json.dumps(capped_photos), encoding='utf-8')
                photos_file.chmod(0o600)
                music_path = directory / 'source-photo-music.json'
                if valid_music:
                    music_clean = dict(music)
                    if strip_cookies:
                        music_clean.pop('http_headers', None)
                    music_path.write_text(json.dumps(music_clean), encoding='utf-8')
                    music_path.chmod(0o600)
                else:
                    music_path.unlink(missing_ok=True)
                thumbs = capped_photos[0].get('thumbnails') or []
                thumb_url = next((t.get('url') for t in reversed(thumbs) if (t.get('url') or '').startswith('https://')), None)
                dur = (music.get('duration') or ((music.get('duration_ms') or 0) / 1000.0)) if valid_music else None
                with ctx.lock:
                    ctx.check_job_access(job)
                    if retry_photo_media and photo_retry_target == 'audio' and not valid_music:
                        raise ValueError('Bu gönderide indirilebilen bir ses kanalı bulunamadı.')
                    job.update(
                        title=info.get('title') or 'Fotoğraflar',
                        duration=round(dur, 3) if dur else None,
                        thumbnail=thumb_url,
                        qualities=['best'],
                        max_height=None,
                        estimates={'video': {}, 'audio': {}},
                        best_source_bytes=None,
                        audio_available=valid_music,
                        photo_post=True,
                        mixed_photo_count=len(capped_photos),
                        photo_music=valid_music,
                        quality_labels={},
                        status='downloading' if (retry_photo_media and not getattr(ctx, 'IS_REMOTE_WORKER', False)) else 'ready',
                        updated=time.time(),
                    )
                    if retry_photo_media:
                        job['mode'] = photo_retry_target
                        job['quality'] = (job.get('requested_quality') or (320 if photo_retry_target == 'audio' else 'best'))
                    job['timings']['inspect'] = round(time.monotonic() - phase_start, 3)
                    ctx.state.save(job)
                if retry_photo_media and not getattr(ctx, 'IS_REMOTE_WORKER', False):
                    ctx.process(job_id, 'download')
                return
            ctx._finalize_image_inspection(job, job_id, directory, info, images, args)
            return
        if not info or info.get('_type') in ('playlist', 'multi_video'):
            raise ValueError('Tek bir videonun bağlantısını kullan. Albüm ve oynatma listeleri desteklenmiyor.')
        owner = job.get('owner', '')
        max_dur = _owner_max_duration(owner)
        if info.get('is_live') or (info.get('duration') or 0) > max_dur:
            if info.get('is_live'):
                mins = max(1, round(max_dur / 60))
                raise ValueError(f'En fazla {mins} dakikalık, canlı yayın olmayan bir video seç.')
            _raise_duration_limit(owner, item='video', live_note=True)
        # Keep extraction results private to this job and reuse the signed media URLs.
        metadata = directory / 'source.info.json'
        if strip_cookies:
            ctx._strip_cookie_secrets(info)
        if cached_metadata is None or video_entries or mixed_photo_count:
            cleaned_json = json.dumps(info)
            metadata.write_text(cleaned_json, encoding='utf-8')
            if cached_metadata is None and allow_public_cache and not video_entries and not mixed_photo_count:
                _meta_cache_put(
                    job.get('_cache_key'), 1, photo_mode, cleaned_json,
                    platform=job.get('platform', ''), client_profile=used_client_profile,
                )
        elif not metadata.is_file():
            metadata.write_text(json.dumps(info), encoding='utf-8')
        metadata.chmod(0o600)
        summary = summarize_video_formats(info, select_quality=select_q)
        formats = info.get('formats') or []
        qualities = [q for q in summary['qualities'] if isinstance(q, int)]
        maximum = summary['max_height']
        labels_map = shortcut_quality_labels(formats) if select_q else {}
        auto_mode = job.get('_shortcut_auto_mode')
        auto_override = None
        if auto_mode in ('smart', '720', 'fast') and not video_entries and not mixed_photo_count:
            if auto_mode == 'smart' and len(labels_map or qualities) <= 1:
                auto_override = 'best'
            elif auto_mode == '720':
                below_720 = [labels_map[k] for k in labels_map if int(k[:-1]) <= 720]
                auto_override = max(below_720) if below_720 else 'best'
            elif auto_mode == 'fast':
                auto_override = fast_native_quality(info, qualities, labels_map)
        with ctx.lock:
            ctx.check_job_access(job)
            if auto_override is not None:
                job['auto_prepare'] = True
                job['requested_quality'] = auto_override
            has_video_stream = any(f.get('vcodec') not in (None, 'none') for f in formats)
            chapters = extract_chapters(info)
            subtitles = extract_subtitles(info)
            audio_tracks = extract_audio_tracks(info)
            job.update(
                title=summary['title'],
                duration=summary['duration'],
                thumbnail=summary['thumbnail'],
                qualities=summary['qualities'],
                max_height=maximum,
                updated=time.time(),
                estimates=summary['estimates'],
                best_source_bytes=best_source_size(info),
                audio_available=summary['audio_available'],
                audio_only=bool((not has_video_stream) and summary['audio_available']),
                chapters=chapters,
                subtitles=subtitles,
                audio_tracks=audio_tracks,
                selected_video=selected_video,
            )
            if mixed_photo_count:
                job['mixed_photo_count'] = mixed_photo_count
            else:
                job.pop('mixed_photo_count', None)
            if video_entries:
                job['video_entries'] = video_entries
            else:
                job.pop('video_entries', None)
            if select_q:
                job['quality_labels'] = labels_map
                job['best_source_bytes'] = best_source_size(info)
                if ios_opt:
                    job['instant_qualities'] = instant_qualities(info, summary['qualities'])
            job['timings']['inspect'] = round(time.monotonic() - phase_start, 3)
            deferred_enqueue = False
            remote_chain = False
            if job.get('_deferred_choice') and not job.get('auto_prepare'):
                def_mode = job.get('_deferred_mode', 'video')
                if def_mode == 'audio':
                    if not summary['audio_available']:
                        raise ValueError('Bu videoda indirilebilen bir ses kanalı bulunamadı.')
                    target_h = 320
                else:
                    short_val = job.get('_deferred_shortcut_short', 'best')
                    if short_val == 'best' or not labels_map:
                        target_h = 'best'
                    else:
                        below = [labels_map[k] for k in labels_map if int(k[:-1]) <= short_val]
                        target_h = max(below) if below else min(labels_map.values())
                    est_bytes = job.get('best_source_bytes') if target_h == 'best' else job.get('estimates', {}).get('video', {}).get(str(target_h))
                    if est_bytes and est_bytes > _owner_max_file_bytes(owner):
                        job['quality'] = target_h
                        job['mode'] = 'video'
                        ctx.state.save(job)
                        _raise_file_size_limit(owner)
                job.update(download_settings(job, job.get('duration') or 0))
                job['quality'] = target_h
                job['mode'] = def_mode
                job['watermark'] = bool(job.get('_deferred_watermark'))
                if not getattr(ctx, 'IS_REMOTE_WORKER', False) and not ctx.work.full():
                    job['status'] = 'queued'
                    job['phase'] = 'queued'
                    ctx.work.put_nowait((job_id, 'download'))
                    deferred_enqueue = True
                else:
                    job['auto_prepare'] = True
                    job['requested_quality'] = target_h
            if deferred_enqueue:
                pass
            elif job.get('auto_prepare'):
                job.update(download_settings(job, job.get('duration') or 0, mode=job.get('mode'), platform=job.get('platform')))
                if job.get('mode') == 'audio' and not job['audio_available']:
                    raise ValueError('Bu videoda indirilebilen bir ses kanalı bulunamadı.')
                requested = job['requested_quality']
                job['quality'] = (
                    requested if job.get('mode') == 'audio'
                    else 'best' if requested == 'best'
                    else max((h for h in qualities if h <= requested), default=min(qualities) if qualities else 'best')
                )
                remote_chain = bool(
                    getattr(ctx, 'IS_REMOTE_WORKER', False)
                    and job.get('_remote_auto_chain')
                    and job.get('_remote_write_url')
                )
                job['status'] = 'ready' if (getattr(ctx, 'IS_REMOTE_WORKER', False) and not remote_chain) else 'downloading'
            else:
                job['status'] = 'ready'
            ctx.state.save(job)
        if deferred_enqueue:
            return
        if job['auto_prepare'] and (not getattr(ctx, 'IS_REMOTE_WORKER', False) or remote_chain):
            ctx.process(job_id, 'download')
        elif not job.get('auto_prepare') and not job.get('_oracle_auto_prepare') and not job.get('_deferred_choice'):
            ctx._maybe_prewarm(job, job_id, directory, info)

    def _upload_download(job, file, expires):
        if getattr(ctx, 'IS_REMOTE_WORKER', False) and job.get('_remote_write_url'):
            if ctx.remote_upload_file(job, file):
                return
        if ctx.oci_downloads is not None:
            mimetype, _, disposition = download_details(job)
            if ctx.oci_downloads.upload(job['id'], file, expires, mimetype, disposition):
                with ctx.lock:
                    job['_oci_ready'] = True
                    job['_oci_source_job_id'] = job['id']

    def _complete_reused_download(job, job_id, directory, cached_output):
        ctx.cancel_prewarm(job_id)
        ctx.check_job_access(job)
        oci_source_id = cached_output.get('_oci_source_job_id') or job.get('_oci_source_job_id')
        if oci_source_id and getattr(ctx.oci_downloads, 'register_ref', None):
            ctx.oci_downloads.register_ref(job_id, oci_source_id)
        if not (cached_output.get('_oci_ready') or job.get('_oci_ready')):
            _upload_download(job, directory / ('video.' + extension(job)), cached_output['_expires_at'])
        acl_files = []
        sub_name = cached_output.get('subtitle_file')
        if isinstance(sub_name, str) and (directory / sub_name).is_file():
            acl_files.append(directory / sub_name)
        if (directory / ('video.' + extension(job))).is_file() or acl_files:
            ctx._grant_nginx_access(directory, *acl_files)
        with ctx.lock:
            ctx.check_job_access(job)
            job['timings'].update(output_cache_hit=True, total=round(time.monotonic() - job['_started'], 3))
            job.update(status='complete', phase='complete', progress=100, updated=time.time(), **cached_output)
            ctx.state.save(job)
            ctx.accounts.finish_job(job_id, 'complete', job)

    def _process_download(job, job_id, directory, phase_start):
        with ctx.lock:
            job.update(status='downloading', phase='download')
            ctx.state.save(job)
            reuse_kw = {'oci_downloads': ctx.oci_downloads} if _supports_kwarg(ctx.reuse_output, 'oci_downloads') else {}
            cached_output = ctx.reuse_output(job, ctx.jobs, ctx.DATA, ctx.job_expired, extension, ctx.TTL, **reuse_kw)
            if cached_output and cached_output.get('_oci_source_job_id') and getattr(ctx.oci_downloads, 'register_ref', None):
                ctx.oci_downloads.register_ref(job_id, cached_output['_oci_source_job_id'])
        if cached_output:
            _complete_reused_download(job, job_id, directory, cached_output)
            return
        custom_opts = (
            job.get('clip_start') is not None
            or job.get('clip_end') is not None
            or (job.get('subtitle_mode') or 'none') != 'none'
            or bool(job.get('sponsorblock'))
            or (job.get('audio_format') or 'mp3') != 'mp3'
            or bool(job.get('loudnorm'))
            or bool(job.get('embed_cover'))
            or bool(job.get('mute_audio'))
            or (job.get('clip_format') or 'mp4') != 'mp4'
            or bool(job.get('audio_lang'))
            or job.get('quality') == 'lossless'
        )
        adopted = False if (job.get('photo_post') or custom_opts) else ctx._try_adopt_prewarm(job, job_id, directory)
        file = directory / ('video.' + extension(job))
        clip_fmt = (job.get('clip_format') or 'mp4') if job.get('mode', 'video') == 'video' else 'mp4'
        dl_file = (directory / 'video.mp4') if clip_fmt in ('gif', 'webp') else file

        def _ffmpeg_bin():
            cand = Path(ctx.FFMPEG) / ('ffmpeg.exe' if os.name == 'nt' else 'ffmpeg')
            return str(cand) if cand.is_file() else str(Path(ctx.FFMPEG) / 'ffmpeg')

        def _job_output_options(target_height, *, raw_h=False, opt_mode=None, opt_platform=None, extract_audio=True):
            return output_options(
                directory,
                target_height,
                opt_mode or job.get('mode', 'video'),
                ctx.DOWNLOAD_RATE,
                opt_platform or job.get('platform'),
                raw_height=raw_h,
                clip_start=job.get('clip_start'),
                clip_end=job.get('clip_end'),
                subtitle_lang=job.get('subtitle_lang'),
                subtitle_mode=job.get('subtitle_mode', 'none'),
                sponsorblock=bool(job.get('sponsorblock')),
                audio_format=job.get('audio_format', 'mp3'),
                loudnorm=bool(job.get('loudnorm')),
                embed_cover=bool(job.get('embed_cover')),
                extract_audio=extract_audio,
                mute_audio=bool(job.get('mute_audio')),
                audio_lang=job.get('audio_lang'),
                clip_format=clip_fmt,
            )
        photo_probed = {}
        if job.get('photo_post'):
            photo_probed = ctx._process_photo_post_media(job, job_id, directory, dl_file, job.get('mode', 'video'))
            with ctx.lock:
                job['timings']['transfer_merge'] = round(time.monotonic() - phase_start, 3)
        elif job.get('platform') == 'Spotify':
            sp_fmt = job.get('audio_format') or 'mp3'
            if sp_fmt not in ('mp3', 'm4a', 'opus', 'flac', 'wav'):
                sp_fmt = 'mp3'
            height = 'lossless' if (sp_fmt in ('flac', 'wav') or job.get('quality') == 'lossless') else (job['quality'] if job.get('quality') in AUDIO_RATES else 320)
            want_sp_cover = bool(job.get('embed_cover', True)) if job.get('_embed_cover_set') else True
            track_path = directory / 'spotify-track.json'
            authoritative_track = False
            if track_path.is_file():
                track = json.loads(track_path.read_text(encoding='utf-8'))
                authoritative_track = bool(isinstance(track, dict) and track.get('verified') is True)
            else:
                track = spotify_media.fetch_spotify_metadata(job['url'])
                if track.get('kind') != 'track':
                    raise ValueError('Çalma listesinden indirmek istediğin şarkıları seç.')
                track = dict(track, verified=True)
                authoritative_track = True
                track_path.write_text(json.dumps(track, ensure_ascii=False), encoding='utf-8')
                track_path.chmod(0o600)
            with ctx.lock:
                has_ephemeral = job_id in ctx._ephemeral_cookies
                job.update(phase='match', progress=8, speed=None, eta=None)
                ctx.state.save(job)
            # Prefetch Spotify cover art in parallel while matching & downloading audio.
            cover_dest = directory / 'spotify-cover-bg.img'
            cover_holder = [None]
            cover_thread = None
            if want_sp_cover and sp_fmt not in ('opus', 'wav'):
                def _fetch_cover_bg():
                    cover_holder[0] = spotify_media.download_spotify_cover(track.get('thumbnail'), cover_dest)
                cover_thread = threading.Thread(target=_fetch_cover_bg, daemon=True)
                cover_thread.start()
            search_fn = _spotify_search_runner(directory, job_id)
            spotify_id = track.get('id') or ''
            tried_ids = set()
            candidates = list(job.get('_spotify_candidates') or [])
            if job.get('_resolved_youtube_url') and job.get('_matched_youtube_id'):
                if not candidates or candidates[0]['youtube_id'] != job['_matched_youtube_id']:
                    candidates.insert(0, dict(
                        youtube_id=job['_matched_youtube_id'],
                        url=job['_resolved_youtube_url'],
                        title=(job.get('spotify_source') or {}).get('title', ''),
                        duration=None,
                    ))
            cache_dir = _spotify_cache_dir()
            if not candidates:
                candidates = spotify_media.match_spotify_candidates(
                    track, data_dir=cache_dir, ytdlp_search_fn=search_fn, limit=3,
                )
            if not candidates:
                raise ctx.DownloadError('Bu Spotify şarkısı için eşleşen bir ses kaynağı bulunamadı.', 'no_media')

            single_pass_mp3 = (
                sp_fmt in ('mp3', 'm4a', 'opus', 'flac', 'wav')
                and not bool(job.get('loudnorm'))
                and job.get('clip_start') is None
                and job.get('clip_end') is None
                and (job.get('subtitle_mode') or 'none') == 'none'
            )

            def _download_spotify_youtube_audio(yt_url):
                args = _job_command(yt_url, job, playlist_items='1', skip_site_cookies=has_ephemeral)
                options = _job_output_options(
                    height, opt_mode='audio', opt_platform='YouTube',
                    extract_audio=not single_pass_mp3,
                )
                _run_youtube_audio_command(args, options, directory, job_id, single_pass_mp3=single_pass_mp3, out_file=file)

            fallback_loaded = False
            last_error = None
            matched_cand = None
            raw_audio = None
            attempts = 0
            while candidates and attempts < 3:
                cand = candidates.pop(0)
                vid = cand['youtube_id']
                if vid in tried_ids:
                    continue
                tried_ids.add(vid)
                attempts += 1
                yt_url = cand['url']
                source = job.get('spotify_source')
                if not source or source.get('url') != yt_url:
                    source = spotify_media.spotify_source(cand)
                with ctx.lock:
                    ctx.check_job_access(job)
                    job['_resolved_youtube_url'] = yt_url
                    job['_matched_youtube_id'] = vid
                    job.update(spotify_source=source, phase='download', progress=14)
                    ctx.state.save(job)
                try:
                    _download_spotify_youtube_audio(yt_url)
                except ctx.DownloadError as exc:
                    last_error = exc
                    if exc.code not in ('unavailable', 'region', 'platform_blocked', 'no_media'):
                        raise
                    spotify_media.invalidate_cached_match(cache_dir, spotify_id)
                    with ctx.lock:
                        job.pop('_resolved_youtube_url', None)
                        job.pop('_matched_youtube_id', None)
                        job.pop('_spotify_candidates', None)
                        job['spotify_source'] = None
                        ctx.state.save(job)
                    _cleanup_partial_audio(directory)
                    if not candidates and not fallback_loaded and attempts < 3:
                        fallback_loaded = True
                        with ctx.lock:
                            ctx.check_job_access(job)
                            job.update(phase='match', progress=10, speed=None, eta=None)
                            ctx.state.save(job)
                        candidates = spotify_media.match_spotify_candidates(
                            track, data_dir=cache_dir, ytdlp_search_fn=search_fn,
                            exclude_ids=tried_ids, include_fallback=True, limit=3,
                        )
                    continue
                if single_pass_mp3:
                    raw_candidates = _find_raw_audio(directory)
                    if raw_candidates is not None:
                        raw_audio = raw_candidates
                        matched_cand = cand
                        break
                    if file.exists() and file.stat().st_size > 0:
                        matched_cand = cand
                        break
                elif file.exists() and file.stat().st_size > 0:
                    matched_cand = cand
                    break
            if not matched_cand:
                if last_error is not None:
                    raise last_error
                raise ValueError('Spotify şarkısı hazırlanamadı. Başka bir kalite veya bağlantı dene.')
            if authoritative_track:
                spotify_media.save_cached_match(
                    cache_dir, spotify_id, matched_cand['youtube_id'],
                    matched_cand.get('title') or (job.get('spotify_source') or {}).get('title', ''), matched_cand.get('duration'),
                )
            with ctx.lock:
                ctx.check_job_access(job)
                job['timings']['transfer_merge'] = round(time.monotonic() - phase_start, 3)
                job.update(phase='convert', progress=95, speed=None, eta=None)
                ctx.state.save(job)
            if cover_thread is not None:
                cover_thread.join(timeout=6.0)
            if single_pass_mp3 and raw_audio is not None:
                try:
                    with _ffmpeg_slot(job):
                        ok = spotify_media.transcode_and_tag_spotify_audio(
                            raw_audio, file, track, directory, ctx.FFMPEG,
                            lambda cmd: ctx.run_process(cmd, directory, 180 if sp_fmt in ('flac', 'wav') else 120, job_id),
                            audio_format=sp_fmt, bitrate=height, embed_cover=want_sp_cover,
                            prefetched_cover=cover_holder[0],
                        )
                finally:
                    for stale in directory.glob('raw.*'):
                        stale.unlink(missing_ok=True)
                if not ok or not file.exists() or file.stat().st_size == 0:
                    raise ValueError(f'Spotify şarkısı {sp_fmt.upper()} olarak hazırlanamadı.')
            else:
                with _ffmpeg_slot(job):
                    spotify_media.tag_spotify_audio(
                        file, track, directory, ctx.FFMPEG,
                        lambda cmd: ctx.run_process(cmd, directory, 60, job_id),
                        audio_format=sp_fmt, embed_cover=want_sp_cover,
                        prefetched_cover=cover_holder[0],
                    )
        elif not adopted:
            height = job['quality']
            with ctx.lock:
                has_ephemeral = job_id in ctx._ephemeral_cookies
            source_url = ctx._resolve_job_url(job)
            explicit_x_video = job.get('platform') == 'X' and bool(re.search(r'/video/\d+$', urlsplit(source_url).path.rstrip('/')))
            playlist_item = (
                str(job.get('selected_video') or 1)
                if ((job.get('platform') == 'X' and not explicit_x_video) or job.get('platform') == 'Instagram')
                else '1'
            )
            raw_q = bool(job.get('select_quality'))
            args = _job_command(source_url, job, playlist_items=playlist_item, skip_site_cookies=has_ephemeral)
            options = _job_output_options(height, raw_h=raw_q)
            metadata = directory / 'source.info.json'
            reuse = metadata.is_file() and time.time() - metadata.stat().st_mtime < 300
            if job.get('ios_compatible') and height == 'best' and reuse and not job.get('mute_audio') and not job.get('audio_lang') and clip_fmt == 'mp4':
                source_info = json.loads(metadata.read_text(encoding='utf-8'))
                preferred = native_format(source_info)
                if preferred:
                    options[options.index('-f') + 1] = (
                        _tiktok_format_selector(source_info, preferred, 'best', '-0', raw_height=raw_q)
                        if job.get('platform') == 'TikTok'
                        else preferred + '/bv*+ba/b'
                    )
                selected = source_info.get('requested_formats') or [source_info]
                if preferred:
                    by_id = {str(f.get('format_id')): f for f in source_info.get('formats', [])}
                    selected = [by_id.get(identifier, {}) for identifier in preferred.split('+')]
                known_bytes = sum(f.get('filesize') or 0 for f in selected)
                if known_bytes > _owner_max_file_bytes(job.get('owner')):
                    _raise_file_size_limit(job.get('owner'))
            elif job.get('ios_compatible') and isinstance(height, int) and job.get('mode', 'video') == 'video' and reuse and not job.get('mute_audio') and not job.get('audio_lang') and clip_fmt == 'mp4':
                # Same resolution in H264 avoids a CPU-bound libx264 transcode on 2 ARM cores.
                source_info = json.loads(metadata.read_text(encoding='utf-8'))
                preferred = native_format_for_height(source_info, height)
                if preferred:
                    options[options.index('-f') + 1] = (
                        _tiktok_format_selector(source_info, preferred, height, '-0', raw_height=raw_q)
                        if job.get('platform') == 'TikTok'
                        else preferred + '/' + options[options.index('-f') + 1]
                    )
            platform = job.get('platform')
            search_track = job.get('_music_search_track') if (platform == 'YouTube' and job.get('mode') == 'audio') else None
            yt_aud_fmt = job.get('audio_format') or 'mp3'
            if yt_aud_fmt not in ('mp3', 'm4a', 'opus', 'flac', 'wav'):
                yt_aud_fmt = 'mp3'
            want_yt_cover = bool(job.get('embed_cover', True)) if job.get('_embed_cover_set') else True
            yt_single_pass_mp3 = bool(
                isinstance(search_track, dict)
                and yt_aud_fmt in ('mp3', 'm4a', 'opus', 'flac', 'wav')
                and not bool(job.get('loudnorm'))
                and job.get('clip_start') is None
                and job.get('clip_end') is None
                and (job.get('subtitle_mode') or 'none') == 'none'
            )
            if yt_single_pass_mp3 and not reuse:
                yt_cover_holder = [None]
                yt_cover_thread = None
                if want_yt_cover and yt_aud_fmt not in ('opus', 'wav'):
                    def _fetch_yt_cover():
                        yt_cover_holder[0] = spotify_media.download_spotify_cover(search_track.get('thumbnail'), directory / 'ytm-cover-bg.img')
                    yt_cover_thread = threading.Thread(target=_fetch_yt_cover, daemon=True)
                    yt_cover_thread.start()
                raw_opts = _job_output_options(height, opt_mode='audio', opt_platform='YouTube', extract_audio=False)
                _run_youtube_audio_command(
                    args, raw_opts, directory, job_id,
                    single_pass_mp3=True, out_file=file, allow_fast=not bool(job.get('audio_lang')),
                )
                raw_src = _find_raw_audio(directory)
                if raw_src is None:
                    raise ValueError('Müzik dosyası hazırlanamadı.')
                job['timings']['transfer_merge'] = round(time.monotonic() - phase_start, 3)
                with ctx.lock:
                    ctx.check_job_access(job)
                    job.update(phase='convert', progress=95, speed=None, eta=None)
                    ctx.state.save(job)
                if yt_cover_thread is not None:
                    yt_cover_thread.join(timeout=6.0)
                try:
                    with _ffmpeg_slot(job):
                        ok = spotify_media.transcode_and_tag_spotify_audio(
                            raw_src, file, search_track, directory, ctx.FFMPEG,
                            lambda cmd: ctx.run_process(cmd, directory, 180 if yt_aud_fmt in ('flac', 'wav') else 120, job_id),
                            audio_format=yt_aud_fmt, bitrate=height, embed_cover=want_yt_cover,
                            prefetched_cover=yt_cover_holder[0],
                        )
                finally:
                    for stale in directory.glob('raw.*'):
                        stale.unlink(missing_ok=True)
                if not ok or not file.exists() or file.stat().st_size == 0:
                    raise ValueError(f'Müzik dosyası {yt_aud_fmt.upper()} olarak hazırlanamadı.')
            elif platform == 'YouTube' and job.get('mode') == 'audio' and not reuse and not has_ephemeral:
                _run_youtube_audio_command(
                    args, options, directory, job_id,
                    single_pass_mp3=False, out_file=file, allow_fast=not bool(job.get('audio_lang')),
                )
                with ctx.lock:
                    job['timings']['transfer_merge'] = round(time.monotonic() - phase_start, 3)
                if isinstance(search_track, dict) and file.exists() and file.stat().st_size > 0:
                    with _ffmpeg_slot(job):
                        spotify_media.tag_spotify_audio(
                            file, search_track, directory, ctx.FFMPEG,
                            lambda cmd: ctx.run_process(cmd, directory, 60, job_id),
                            audio_format=yt_aud_fmt, embed_cover=want_yt_cover,
                        )
            else:
                max_attempts = 4 if platform == 'TikTok' else (2 if reuse else 1)
                source = ['--load-info-json', str(metadata)] if reuse else args[-2:]
                use_yt_fast_video = (
                    platform == 'YouTube'
                    and not reuse
                    and not has_ephemeral
                    and not job.get('_youtube_std_client')
                    and not job.get('audio_lang')
                    and (job.get('subtitle_mode') or 'none') == 'none'
                )
                for attempt in range(max_attempts):
                    try:
                        sort_pref = (
                            ['-S', 'res,fps,vcodec:h264,vcodec:h265,acodec:m4a']
                            if (job.get('ios_compatible') and job.get('mode', 'video') == 'video'
                                and '--load-info-json' not in source)
                            else []
                        )
                        run_args = _with_youtube_fast_client(args[:-2] + sort_pref + options + source) if use_yt_fast_video else (args[:-2] + sort_pref + options + source)
                        try:
                            ctx.run_process(run_args, directory, 900, job_id)
                        except (ctx.DownloadError, ctx.TransientError) as fast_err:
                            if not use_yt_fast_video:
                                raise
                            if isinstance(fast_err, ctx.TransientError):
                                ctx.time.sleep(0.5)
                            for pattern in ('video.*', '*.part', '*.ytdl'):
                                for stale in directory.glob(pattern):
                                    stale.unlink(missing_ok=True)
                            with ctx.lock:
                                job['_youtube_std_client'] = True
                            use_yt_fast_video = False
                            ctx.run_process(args[:-2] + sort_pref + options + source, directory, 900, job_id)
                        break
                    except ValueError:
                        # Signed URLs/session tokens may expire or be rejected transiently by CDNs.
                        log_path = directory / 'process.log'
                        log = log_path.read_text(errors='replace') if log_path.is_file() else ''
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
                        with ctx.lock:
                            job['timings']['refreshed_source'] = True
                        source = args[-2:]
                        # A refreshed extraction can change IDs and available resolutions.
                        options = _job_output_options(height, raw_h=raw_q)
                        if platform == 'TikTok' and job.get('mode', 'video') == 'video':
                            mirror = '-1' if (attempt + 1) % 2 == 1 else '-0'
                            options[options.index('-f') + 1] = tiktok_video_format(height, mirror, raw_height=raw_q)
                with ctx.lock:
                    job['timings']['transfer_merge'] = round(time.monotonic() - phase_start, 3)
                if isinstance(search_track, dict) and file.exists() and file.stat().st_size > 0:
                    with _ffmpeg_slot(job):
                        spotify_media.tag_spotify_audio(
                            file, search_track, directory, ctx.FFMPEG,
                            lambda cmd: ctx.run_process(cmd, directory, 60, job_id),
                            audio_format=yt_aud_fmt, embed_cover=want_yt_cover,
                        )
            if not dl_file.exists() or dl_file.stat().st_size == 0:
                log_path = directory / 'process.log'
                download_log = log_path.read_text(errors='replace') if log_path.is_file() else ''
                if any(message in download_log.lower() for message in ('larger than max-filesize', 'larger than the max-filesize')):
                    _raise_file_size_limit(job.get('owner'))
                raise ValueError('Video bu kalitede hazırlanamadı. Başka bir kalite veya bağlantı dene.')
            has_video_clip = (
                job.get('mode', 'video') == 'video'
                and job.get('clip_start') is not None
                and job.get('clip_end') is not None
            )
            clip_start_s = clip_dur_s = None
            if has_video_clip:
                s_val = float(job['clip_start'])
                e_val = float(job['clip_end'])
                clip_start_s = f'{s_val:.3f}'.rstrip('0').rstrip('.') or '0'
                clip_dur_s = f'{max(0.1, e_val - s_val):.3f}'.rstrip('0').rstrip('.') or '0.1'
            if clip_fmt == 'mp4' and has_video_clip:
                tmp_clipped = dl_file.with_name('video.clipped.mp4')
                try:
                    with ctx.lock:
                        job.update(phase='convert', progress=94, speed=None, eta=None)
                        ctx.state.save(job)
                    clip_threads = str(max(1, min(4, int(os.environ.get('IOS_FFMPEG_THREADS', '2') or '2'))))
                    clip_cmd = [
                        _ffmpeg_bin(), '-nostdin', '-y', '-v', 'error',
                        '-protocol_whitelist', 'file,pipe',
                        '-ss', clip_start_s,
                        '-i', str(dl_file),
                        '-t', clip_dur_s,
                        '-threads', clip_threads,
                        '-c:v', 'libx264', '-preset', 'veryfast', '-crf', '22', '-pix_fmt', 'yuv420p',
                    ]
                    if bool(job.get('mute_audio')):
                        clip_cmd.append('-an')
                    else:
                        clip_cmd.extend(['-c:a', 'aac', '-b:a', '128k'])
                    clip_cmd.extend(['-movflags', '+faststart', '-map_metadata', '-1', str(tmp_clipped)])
                    with _ffmpeg_slot(job):
                        ctx.run_process(clip_cmd, directory, 600, job_id)
                    if not tmp_clipped.is_file() or tmp_clipped.stat().st_size == 0:
                        raise ValueError('Video kesiti hazırlanamadı.')
                    tmp_clipped.replace(dl_file)
                finally:
                    tmp_clipped.unlink(missing_ok=True)
            elif clip_fmt == 'mp4' and job.get('mode', 'video') == 'video' and bool(job.get('mute_audio')):
                tmp_muted = dl_file.with_name('video.muted.mp4')
                try:
                    with ctx.lock:
                        job.update(phase='convert', progress=95, speed=None, eta=None)
                        ctx.state.save(job)
                    with _ffmpeg_slot(job):
                        ctx.run_process([
                            _ffmpeg_bin(), '-nostdin', '-y', '-v', 'error',
                            '-protocol_whitelist', 'file,pipe',
                            '-i', str(dl_file),
                            '-c:v', 'copy', '-an', '-movflags', '+faststart', '-map_metadata', '-1',
                            str(tmp_muted),
                        ], directory, 300, job_id)
                    if not tmp_muted.is_file() or tmp_muted.stat().st_size == 0:
                        raise ValueError('Sessiz video dosyası hazırlanamadı.')
                    tmp_muted.replace(dl_file)
                finally:
                    tmp_muted.unlink(missing_ok=True)
            elif clip_fmt in ('gif', 'webp') and job.get('mode', 'video') == 'video':
                try:
                    probe = ctx.subprocess.run(
                        [str(Path(ctx.FFMPEG) / 'ffprobe'), '-v', 'error',
                         '-protocol_whitelist', 'file,pipe',
                         '-show_entries', 'format=duration', '-of', 'default=nw=1:nk=1', str(dl_file)],
                        capture_output=True, text=True, timeout=15, check=True, env=sanitized_child_env(),
                    )
                    src_dur = _parse_probe_duration(probe.stdout)
                except (OSError, ctx.subprocess.SubprocessError):
                    src_dur = job.get('duration')
                anim_t = '20'
                if has_video_clip:
                    clip_len = min(20.0, max(0.1, float(job['clip_end']) - float(job['clip_start'])))
                    anim_t = f'{clip_len:.3f}'.rstrip('0').rstrip('.') or '0.1'
                    photo_probed['duration'] = clip_len
                elif src_dur is not None:
                    photo_probed['duration'] = min(float(src_dur), 20.0)
                with ctx.lock:
                    ctx.check_job_access(job)
                    job.update(phase='convert', progress=92, speed=None, eta=None)
                    ctx.state.save(job)
                tmp_anim = directory / f'video.encoding.{clip_fmt}'
                try:
                    anim_in = (['-ss', clip_start_s] if has_video_clip and clip_start_s else []) + ['-i', str(dl_file), '-t', anim_t, '-an']
                    if clip_fmt == 'gif':
                        anim_cmd = [
                            _ffmpeg_bin(), '-nostdin', '-y', '-v', 'error',
                            '-protocol_whitelist', 'file,pipe',
                            *anim_in,
                            '-vf', "fps=15,scale='min(640,iw)':-2:flags=lanczos,split[s0][s1];[s0]palettegen=stats_mode=diff[p];[s1][p]paletteuse=dither=bayer:bayer_scale=5",
                            '-loop', '0',
                            str(tmp_anim),
                        ]
                    else:
                        anim_cmd = [
                            _ffmpeg_bin(), '-nostdin', '-y', '-v', 'error',
                            '-protocol_whitelist', 'file,pipe',
                            *anim_in,
                            '-vf', "fps=15,scale='min(512,iw)':-2:flags=lanczos",
                            '-c:v', 'libwebp_anim', '-loop', '0', '-q:v', '78',
                            '-compression_level', '4', '-preset', 'picture',
                            str(tmp_anim),
                        ]
                    with _ffmpeg_slot(job):
                        ctx.run_process(anim_cmd, directory, 300, job_id)
                    if not tmp_anim.is_file() or tmp_anim.stat().st_size == 0:
                        raise ValueError(f'{clip_fmt.upper()} dosyası hazırlanamadı.')
                    tmp_anim.replace(file)
                finally:
                    tmp_anim.unlink(missing_ok=True)
                    if dl_file != file:
                        dl_file.unlink(missing_ok=True)
            sub_mode = job.get('subtitle_mode') or 'none'
            if sub_mode in ('srt', 'vtt'):
                sub_candidates = sorted(
                    p for p in directory.glob(f'*.{sub_mode}')
                    if p.is_file() and p.stat().st_size > 0
                )
                if sub_candidates:
                    sub_dest = directory / f'subtitle.{sub_mode}'
                    if sub_candidates[0] != sub_dest:
                        sub_candidates[0].replace(sub_dest)
                    ctx._grant_nginx_access(directory, sub_dest)
                    with ctx.lock:
                        job['subtitle_file'] = sub_dest.name
        dl_owner = job.get('owner', '')
        max_file_lim = _owner_max_file_bytes(dl_owner)
        if isinstance(max_file_lim, (int, float)) and file.stat().st_size > max_file_lim:
            _raise_file_size_limit(dl_owner, prefix='Video')
        probed_info = dict(photo_probed)
        want_wm = bool(job.get('watermark'))
        skip_photo_prep = bool(job.get('photo_post') and not want_wm) or clip_fmt in ('gif', 'webp')
        if not skip_photo_prep and (job.get('ios_compatible') or want_wm) and job.get('mode', 'video') == 'video' and (not adopted or want_wm):
            with ctx.lock:
                job.update(phase='iphone', progress=98, speed=None, eta=None)
                ctx.state.save(job)
            iphone_started = time.monotonic()

            def _run_iphone_ffmpeg(cmd):
                with _ffmpeg_slot(job):
                    return ctx.run_process(cmd, directory, 900, job_id)

            if want_wm or _supports_kwarg(ctx.prepare_photos, 'watermark'):
                transcoded = ctx.prepare_photos(
                    file, ctx.FFMPEG, _run_iphone_ffmpeg,
                    platform=job.get('platform'), probed_out=probed_info, watermark=want_wm,
                )
            elif _supports_kwarg(ctx.prepare_photos, 'probed_out'):
                transcoded = ctx.prepare_photos(
                    file, ctx.FFMPEG, _run_iphone_ffmpeg,
                    platform=job.get('platform'), probed_out=probed_info,
                )
            else:
                transcoded = ctx.prepare_photos(
                    file, ctx.FFMPEG, _run_iphone_ffmpeg,
                    platform=job.get('platform'),
                )
            with ctx.lock:
                job['iphone_transcoded'] = transcoded
                job['timings']['iphone_prepare'] = round(time.monotonic() - iphone_started, 3)
            if file.stat().st_size > _owner_max_file_bytes(dl_owner):
                _raise_file_size_limit(dl_owner, prefix='iPhone için hazırlanan video')
        with ctx.lock:
            job.update(phase='verify', progress=max(98, job.get('progress', 0)), speed=None, eta=None)
        is_guest_dl = str(dl_owner or '').startswith('guest:')
        max_dur = _owner_max_duration(dl_owner)
        probed_dur = probed_info.get('duration')
        if probed_dur and probed_dur > max_dur:
            _raise_duration_limit(dl_owner, item='video')
        if probed_dur and not job.get('duration'):
            with ctx.lock:
                job['duration'] = probed_dur
        sb_segments = None
        if job.get('sponsorblock') and job.get('platform') == 'YouTube' and not adopted:
            sb_segments = _parse_sponsorblock_segments(directory / 'process.log')
            if sb_segments is not None:
                with ctx.lock:
                    job['sponsorblock_segments'] = sb_segments
        skipped_direct_extract = bool(
            job.get('platform') == 'Spotify'
            or job.get('_music_search_track')
            or job.get('_preseeded_inspect')
            or (directory / 'spotify-track.json').is_file()
            or job.get('photo_post')
        )
        guard_probe = not probed_dur and (
            is_guest_dl
            or skipped_direct_extract
            or not (0 < (job.get('duration') or 0) <= max_dur)
            or bool(job.get('iphone_transcoded'))
        )
        sb_probe = (
            not probed_dur and not guard_probe
            and bool(sb_segments and sb_segments > 0 and job.get('duration')
                     and job.get('clip_start') is None and job.get('clip_end') is None)
        )
        final_dur = probed_dur
        if guard_probe:
            try:
                probe = ctx.subprocess.run(
                    [str(Path(ctx.FFMPEG) / 'ffprobe'), '-v', 'error',
                     '-protocol_whitelist', 'file,pipe',
                     '-show_entries', 'format=duration', '-of', 'default=nw=1:nk=1', str(file)],
                    capture_output=True, text=True, timeout=15, check=True, env=sanitized_child_env(),
                )
            except (OSError, ctx.subprocess.SubprocessError) as exc:
                raise ValueError('Video süresi doğrulanamadı.') from exc
            final_dur = _parse_probe_duration(probe.stdout)
            if final_dur is None:
                raise ValueError('Video süresi doğrulanamadı.')
            if isinstance(max_dur, (int, float)) and final_dur > max_dur:
                _raise_duration_limit(dl_owner, item='video')
        elif sb_probe:
            try:
                probe = ctx.subprocess.run(
                    [str(Path(ctx.FFMPEG) / 'ffprobe'), '-v', 'error',
                     '-protocol_whitelist', 'file,pipe',
                     '-show_entries', 'format=duration', '-of', 'default=nw=1:nk=1', str(file)],
                    capture_output=True, text=True, timeout=15, check=True, env=sanitized_child_env(),
                )
                final_dur = _parse_probe_duration(probe.stdout)
            except (OSError, ValueError, ctx.subprocess.SubprocessError):
                final_dur = None
        if (
            sb_segments and sb_segments > 0 and final_dur
            and job.get('duration')
            and job.get('clip_start') is None and job.get('clip_end') is None
        ):
            removed_s = round(float(job['duration']) - float(final_dur))
            if removed_s > 0:
                with ctx.lock:
                    job['sponsorblock_removed_seconds'] = removed_s
        ctx._grant_nginx_access(directory, file)
        ctx.check_job_access(job)
        expires = time.time() + ctx.TTL
        file_size = file.stat().st_size
        _upload_download(job, file, expires)
        with ctx.lock:
            ctx.check_job_access(job)
            job['timings']['total'] = round(time.monotonic() - job['_started'], 3)
            job.update(
                status='complete', phase='complete', progress=100, size=file_size,
                updated=time.time(), _expires_at=expires,
            )
            ctx.state.save(job)
        if job.get('_client_version') and not getattr(ctx, 'IS_REMOTE_WORKER', False) and getattr(ctx.oci_downloads, 'presign_download_async', None):
            ctx.oci_downloads.presign_download_async(job_id, expires)
        ctx.accounts.finish_job(job_id, 'complete', job)
        ctx.clear_ephemeral_cookies(job_id)

    def process(job_id, action):
        job = ctx.jobs[job_id]
        ctx.check_job_access(job)
        phase_start = time.monotonic()
        directory = ctx.DATA / job_id
        directory.mkdir(exist_ok=True)
        if shutil.disk_usage(ctx.DATA).free < ctx.MIN_FREE_BYTES:
            raise ValueError('Sunucuda yeterli boş alan yok. Daha sonra tekrar dene.')
        rw = getattr(ctx, 'remote_worker', None)
        if (
            action == 'inspect'
            and job.get('platform') == 'Spotify'
            and job.get('auto_prepare')
            and (directory / 'spotify-track.json').is_file()
            and not getattr(ctx, 'IS_REMOTE_WORKER', False)
        ):
            _process_spotify_inspect(job, job_id, directory, phase_start)
            return
        if (
            action == 'inspect'
            and job.get('platform') == 'YouTube'
            and job.get('mode') == 'audio'
            and job.get('auto_prepare')
            and isinstance(job.get('_music_search_track'), dict)
            and job.get('requested_quality') in AUDIO_QUALITIES
            and not getattr(ctx, 'IS_REMOTE_WORKER', False)
        ):
            _process_preseeded_ytm_inspect(job, job_id, phase_start)
            return
        if rw is not None and rw.enabled() and not getattr(ctx, 'IS_REMOTE_WORKER', False):
            if action == 'download':
                with ctx.lock:
                    reuse_kw = {'oci_downloads': ctx.oci_downloads} if _supports_kwarg(ctx.reuse_output, 'oci_downloads') else {}
                    cached_output = ctx.reuse_output(job, ctx.jobs, ctx.DATA, ctx.job_expired, extension, ctx.TTL, **reuse_kw)
                    if cached_output and cached_output.get('_oci_source_job_id') and getattr(ctx.oci_downloads, 'register_ref', None):
                        ctx.oci_downloads.register_ref(job_id, cached_output['_oci_source_job_id'])
                if cached_output:
                    _complete_reused_download(job, job_id, directory, cached_output)
                    return
            elif action == 'inspect' and job.get('include_photos') and job.get('platform') in ('Instagram', 'TikTok', 'X'):
                interactive_p = bool(job.get('select_quality') or job.get('_photo_choice')) and not job.get('auto_prepare') and not job.get('_deferred_choice')
                if not interactive_p and job.get('_photo_retry_target') not in ('video', 'audio'):
                    with ctx.lock:
                        cached_images = ctx.reuse_images(job, ctx.jobs, ctx.DATA, ctx.job_expired)
                    if cached_images:
                        _complete_image_job(
                            job, job_id, directory, cached_images['items'],
                            title=cached_images['title'], cache_hit=True, expires_at=cached_images['_expires_at'],
                        )
                        return
            try:
                rw.run_job(ctx, job, job_id, directory, action)
                return
            except ctx.RemoteWorkerUnavailable as exc:
                if not getattr(ctx, 'REMOTE_WORKER_FALLBACK', True):
                    raise ctx.TransientError('İndirme sunucusu şu an meşgul. Biraz sonra tekrar dene.') from exc
                ctx.app.logger.warning('Remote worker unavailable for %s (%s); falling back to local execution', job_id, exc)
        if action == 'inspect':
            _process_inspect(job, job_id, directory, phase_start)
        elif action == 'photos':
            _process_mixed_photos(job, job_id, directory)
        else:
            _process_download(job, job_id, directory, phase_start)

    def prepare_audio_preview(job_id):
        job = ctx.jobs[job_id]
        directory = ctx.DATA / job_id
        preview = directory / 'preview'
        preview.mkdir(exist_ok=True)
        rw = getattr(ctx, 'remote_worker', None)
        if rw is not None and rw.enabled() and not getattr(ctx, 'IS_REMOTE_WORKER', False):
            try:
                rw.run_job(ctx, job, job_id, directory, 'preview')
                return
            except ctx.Cancelled:
                raise
            except (ValueError, ctx.DownloadError, ctx.TransientError) as exc:
                err_msg = (
                    str(exc)
                    if (isinstance(exc, (ctx.DownloadError, ctx.TransientError)) or not _is_internal_value_error(exc))
                    else 'Ses örneği hazırlanamadı. Tekrar deneyebilir veya MP3 indirebilirsin.'
                )
                with ctx.lock:
                    job.update(preview_status='error', preview_error=err_msg)
                    ctx.state.save(job)
                return
            except ctx.RemoteWorkerUnavailable as exc:
                if not getattr(ctx, 'REMOTE_WORKER_FALLBACK', True):
                    with ctx.lock:
                        job.update(preview_status='error', preview_error='Ses örneği sunucusu şu an erişilemiyor.')
                        ctx.state.save(job)
                    return
                ctx.app.logger.warning('Remote worker preview fallback for %s (%s)', job_id, exc)
            except Exception:
                ctx.app.logger.exception('Remote worker preview failed unexpectedly for %s', job_id)
                with ctx.lock:
                    job.update(preview_status='error', preview_error='Ses örneği hazırlanamadı. Tekrar deneyebilir veya MP3 indirebilirsin.')
                    ctx.state.save(job)
                return
        with ctx.lock:
            target_video = int(job.get('_preview_video') or job.get('selected_video') or 1)
            job['preview_status'] = 'preparing'
            ctx.state.save(job)
        sample_name = f'sample-{target_video}.mp3' if target_video > 1 else 'sample.mp3'
        sample = preview / sample_name
        entry_meta = preview / 'entry.info.json'
        has_ephemeral = False
        try:
            ctx.check_job_access(job)
            for stale in preview.glob('source.*'):
                stale.unlink(missing_ok=True)
            entry_meta.unlink(missing_ok=True)
            if job.get('platform') == 'Spotify':
                track_path = directory / 'spotify-track.json'
                if track_path.is_file():
                    track = json.loads(track_path.read_text(encoding='utf-8'))
                else:
                    track = dict(spotify_media.fetch_spotify_metadata(job['url']), verified=True)
                if track.get('kind') != 'track':
                    raise ValueError('Önizleme yalnızca tek şarkılar için kullanılabilir.')
                source_url = _resolve_spotify_youtube_url(job, directory, track, job_id)
            else:
                source_url = ctx._resolve_job_url(job)
            with ctx.lock:
                has_ephemeral = job_id in ctx._ephemeral_cookies
                selected_video = int(job.get('selected_video') or 1)
            explicit_x_video = job.get('platform') == 'X' and bool(re.search(r'/video/\d+$', urlsplit(source_url).path.rstrip('/')))
            playlist_item = (
                str(target_video)
                if ((job.get('platform') == 'X' and not explicit_x_video) or job.get('platform') == 'Instagram')
                else '1'
            )
            args = _job_command(source_url, job, playlist_items=playlist_item, skip_site_cookies=has_ephemeral)
            metadata = directory / 'source.info.json'
            entries_path = directory / 'source-entries.json'
            source = args[-2:]
            if target_video != selected_video and entries_path.is_file() and time.time() - entries_path.stat().st_mtime < 300:
                raw_entries = json.loads(entries_path.read_text(encoding='utf-8'))
                if 1 <= target_video <= len(raw_entries):
                    entry_meta.write_text(json.dumps(raw_entries[target_video - 1]), encoding='utf-8')
                    entry_meta.chmod(0o600)
                    source = ['--load-info-json', str(entry_meta)]
            elif target_video == selected_video and metadata.is_file() and time.time() - metadata.stat().st_mtime < 300:
                source = ['--load-info-json', str(metadata)]
            options = ['-f', 'worstaudio/worst', '--hls-prefer-native', '--max-filesize', '8M',
                       '--limit-rate', '2M', '--no-progress', '-o', str(preview / 'source.%(ext)s')]
            ctx.run_process(args[:-2] + options + source, preview, 75, job_id)
            sources = [p for p in preview.glob('source.*') if p.suffix not in ('.part', '.ytdl')]
            if len(sources) != 1 or not 0 < sources[0].stat().st_size <= 10 * 1024 * 1024:
                raise ValueError('Ses kaynağı alınamadı.')
            with _ffmpeg_slot(job):
                ctx.subprocess.run(
                    [str(Path(ctx.FFMPEG) / 'ffmpeg'), '-nostdin', '-v', 'error', '-protocol_whitelist', 'file,pipe',
                     '-i', str(sources[0]), '-t', '15', '-vn', '-ac', '2', '-ar', '44100', '-b:a', '96k',
                     '-y', str(sample)],
                    capture_output=True, timeout=20, check=True, env=sanitized_child_env(),
                )
            sources[0].unlink(missing_ok=True)
            entry_meta.unlink(missing_ok=True)
            ctx.check_job_access(job)
            if not sample.is_file() or not 0 < sample.stat().st_size <= 1024 * 1024:
                raise ValueError('Önizleme hazırlanamadı.')
            result = ctx.subprocess.run(
                [str(Path(ctx.FFMPEG) / 'ffprobe'), '-v', 'error',
                 '-protocol_whitelist', 'file,pipe',
                 '-show_entries', 'format=duration',
                 '-of', 'default=nw=1:nk=1', str(sample)],
                capture_output=True, text=True, timeout=10, check=True, env=sanitized_child_env(),
            )
            sample_dur = _parse_probe_duration(result.stdout)
            if sample_dur is None or not 0 < sample_dur <= 17:
                raise ValueError('Önizleme süresi geçersiz.')
            with ctx.lock:
                ready_list = list(job.get('_ready_previews') or [])
                if target_video not in ready_list:
                    ready_list.append(target_video)
                job.update(preview_status='ready', preview_error=None, _ready_previews=ready_list)
                ctx.state.save(job)
        except ctx.Cancelled:
            raise
        except Exception:
            if not has_ephemeral and (preview / 'process.log').is_file():
                shutil.copy2(preview / 'process.log', directory / 'preview-error.log')
            sample.unlink(missing_ok=True)
            entry_meta.unlink(missing_ok=True)
            for stale in preview.glob('source.*'):
                stale.unlink(missing_ok=True)
            if not any(preview.glob('sample*.mp3')):
                shutil.rmtree(preview, ignore_errors=True)
            with ctx.lock:
                job.update(preview_status='error', preview_error='Ses örneği hazırlanamadı. Tekrar deneyebilir veya MP3 indirebilirsin.')
                ctx.state.save(job)

    def _job_error_fields(error):
        """Classify worker exception into persisted job error fields."""
        is_transient = isinstance(error, ctx.TransientError)
        is_size_limit = isinstance(error, ctx.SizeLimitError)
        error_kind = 'transient' if is_transient else 'size_limit' if is_size_limit else 'permanent'
        default_code = 'size_limit' if is_size_limit else 'processing_failed'
        is_domain_error = isinstance(
            error,
            (ctx.DownloadError, ctx.TransientError, ctx.SizeLimitError, ctx.JoinPrompt, ctx.PlusUpgradePrompt),
        )
        show_msg = is_domain_error or (isinstance(error, ValueError) and not _is_internal_value_error(error))
        return dict(
            status='error',
            error=str(error) if show_msg else 'İşlem tamamlanamadı. Başka bir bağlantı dene.',
            updated=time.time(),
            error_kind=error_kind,
            error_code=getattr(error, 'code', default_code),
            retryable=is_transient,
            upgrade=isinstance(error, ctx.JoinPrompt),
        )

    def worker(inspect_only=False):
        while True:
            try:
                job_id, action = ctx.work.get_inspection() if inspect_only else ctx.work.get()
            except queue.Empty:
                continue
            except Exception:
                ctx.app.logger.exception('Worker queue fetch failed')
                ctx.time.sleep(0.05)
                continue
            try:
                with ctx.lock:
                    job = ctx.jobs.get(job_id)
                    if job is None:
                        continue
                    ctx.check_job_access(job)
                    if job['status'] == 'cancelled':
                        continue
                if action == 'preview':
                    ctx.prepare_audio_preview(job_id)
                    continue
                with ctx.lock:
                    job['_started'] = time.monotonic()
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
                shutil.rmtree(ctx.DATA / job_id, ignore_errors=True)
                with ctx.lock:
                    if job_id in ctx.jobs:
                        if ctx.jobs[job_id].get('dismiss_requested'):
                            ctx.accounts.finish_job(job_id, 'cancelled', ctx.jobs[job_id])
                            ctx.state.delete(job_id)
                            del ctx.jobs[job_id]
                        else:
                            ctx.jobs[job_id].update(status='cancelled', updated=time.time())
                            ctx.accounts.finish_job(job_id, 'cancelled', ctx.jobs[job_id])
            except Exception as error:
                if isinstance(error, (ctx.DownloadError, ValueError)):
                    ctx.app.logger.warning('Job %s failed: %s', job_id, type(error).__name__)
                else:
                    ctx.app.logger.exception('Job %s failed unexpectedly: %s', job_id, type(error).__name__)
                ctx.cancel_prewarm(job_id)
                ctx.clear_ephemeral_cookies(job_id)
                shutil.rmtree(ctx.DATA / job_id, ignore_errors=True)
                with ctx.lock:
                    if job_id in ctx.jobs:
                        ctx.jobs[job_id].update(_job_error_fields(error))
                        ctx.accounts.finish_job(job_id, 'error', ctx.jobs[job_id])
            finally:
                purge_dir = False
                with ctx.lock:
                    if job_id in ctx.jobs:
                        ctx.jobs[job_id]['_action'] = None
                        if ctx.jobs[job_id].get('dismiss_requested') or ctx.jobs[job_id].get('_purge'):
                            purge_dir = True
                            ctx.state.delete(job_id)
                            del ctx.jobs[job_id]
                        else:
                            ctx.state.save(ctx.jobs[job_id])
                if purge_dir:
                    shutil.rmtree(ctx.DATA / job_id, ignore_errors=True)
                ctx.work.task_done()

    def sweep_expired_data():
        member_ids = set()
        stale_cookie_ids = []
        expired_ids = []
        with ctx.lock:
            now = ctx.time.time()
            shared = ctx.state.shared_job_ids(now)
            terminal_ttl = min(300, int(getattr(ctx, 'TTL', 3600) or 3600))
            for job_id, job in list(ctx.jobs.items()):
                owner = job.get('owner', '')
                if owner.startswith('member:'):
                    member_ids.add(owner.removeprefix('member:'))
                if job_id in ctx._ephemeral_cookies and job['status'] not in ctx.ACTIVE and now - job.get('updated', 0) > 600:
                    stale_cookie_ids.append(job_id)
                is_terminal_failed = (
                    job['status'] in ('error', 'cancelled')
                    and (now - float(job.get('updated') or 0)) >= terminal_ttl
                )
                cleared = job.get('_queue_hidden') and job_id not in shared
                if job['status'] not in ctx.ACTIVE and not job.get('_action') and (
                    ctx.job_expired(job) or is_terminal_failed or cleared
                ):
                    if job_id in shared and job['status'] == 'complete':
                        if not job.get('_queue_hidden'):
                            job['_queue_hidden'] = True
                            ctx.state.save(job)
                        continue
                    expired_ids.append(job_id)
                    del ctx.jobs[job_id]
                    ctx.state.delete(job_id)
        for member_id in member_ids:
            if not ctx.accounts.exists(member_id):
                ctx.invalidate_member_jobs(member_id, True)
        for job_id in stale_cookie_ids:
            ctx.clear_ephemeral_cookies(job_id)
        try:
            ctx.state.purge_expired_shares()
        except Exception:
            pass
        has_remote = bool(getattr(ctx, 'remote_worker', None) and ctx.remote_worker.enabled())
        for job_id in expired_ids:
            ctx.cancel_prewarm(job_id)
            ctx.clear_ephemeral_cookies(job_id)
            if has_remote:
                ctx.remote_worker.cleanup_job(job_id)
            shutil.rmtree(ctx.DATA / job_id, ignore_errors=True)
        now = ctx.time.time()
        for path in ctx.DATA.iterdir():
            # Only remove orphan 32-hex job directories and stale temporary queue ZIPs.
            try:
                if path.is_dir() and re.fullmatch('[a-f0-9]{32}', path.name):
                    with ctx.lock:
                        known = path.name in ctx.jobs
                    if not known:
                        age = now - path.stat().st_mtime
                        is_empty = not any(path.iterdir())
                        if age > ctx.TTL or (is_empty and age > 120):
                            shutil.rmtree(path, ignore_errors=True)
                elif (
                    path.is_file()
                    and (
                        (path.name.startswith('akis-queue-') and path.name.endswith('.zip'))
                        or path.name.startswith('akis-oci-part-')
                    )
                    and now - path.stat().st_mtime > 900
                ):
                    path.unlink(missing_ok=True)
            except OSError:
                pass
        if time.time() - getattr(ctx, 'last_sub_reconcile', 0) > 600:
            try:
                ctx.accounts.reconcile_due_subscriptions()
            except Exception:
                ctx.app.logger.exception('Subscription reconciliation failed')
            ctx.last_sub_reconcile = time.time()
        if time.time() - ctx.last_maintenance > 6 * 3600:
            try:
                ctx.accounts.maintenance()
            except Exception:
                ctx.app.logger.exception('Account maintenance failed')
            ctx.last_maintenance = time.time()

    def cleaner():
        while True:
            sweep_expired_data()
            ctx.time.sleep(60)

    def restore_jobs():
        global_max = max(120, int(getattr(ctx, 'GLOBAL_QUEUE_MAX', 160) or 160))
        ctx.work.maxsize = max(240, global_max)  # Running jobs plus full waiting queues may survive a restart.
        _ephemeral_mod.sweep_orphaned_ephemeral_cookies(ctx.DATA)
        for zip_path in ctx.DATA.glob('akis-queue-*.zip'):
            zip_path.unlink(missing_ok=True)
        for part_path in ctx.DATA.glob('akis-oci-part-*'):
            part_path.unlink(missing_ok=True)
        with ctx.accounts.db(invalidate_cache=False) as db:
            members = {row[0] for row in db.execute('SELECT id FROM members')}
        shared = ctx.state.shared_job_ids()
        for job in sorted(ctx.state.load(), key=lambda j: j.get('_order', 0)):
            key = job['id']
            if not re.fullmatch('[a-f0-9]{32}', key):
                ctx.state.delete(key)
                continue
            owner = str(job.get('owner') or '')
            is_guest_owner = owner.startswith('guest:')
            if not owner or (not is_guest_owner and owner.removeprefix('member:') not in members):
                ctx.state.delete(key)
                shutil.rmtree(ctx.DATA / key, ignore_errors=True)
                continue
            if job['status'] not in ctx.ACTIVE and ctx.job_expired(job) and key not in shared:
                ctx.state.delete(key)
                shutil.rmtree(ctx.DATA / key, ignore_errors=True)
                continue
            if key in shared and ctx.job_expired(job):
                job['_queue_hidden'] = True
            job['_started'] = time.monotonic()
            job.pop('_observed_process_phase', None)
            if job['status'] == 'cancelling':
                job.update(status='cancelled', _action=None)
            elif job['status'] in ctx.ACTIVE:
                job.update(status='queued', progress=0, phase='queued', speed=None, eta=None, recovered=True)
                job.pop('_parts', None)
            if job['status'] not in ctx.ACTIVE:
                job.pop('_action', None)
                if job.get('preview_status') in ('queued', 'preparing'):
                    job['preview_status'] = None
            if job['status'] == 'complete' and not ctx.job_output_exists(job, ctx.DATA / key):
                job.update(status='error', error='Dosyanın süresi doldu. Yeniden hazırla.')
            ctx.jobs[key] = job
            if not is_guest_owner and not ctx.accounts.authorized(owner.removeprefix('member:')):
                job.update(status='cancelled', cancel_requested=True, _action=None)
                shutil.rmtree(ctx.DATA / key, ignore_errors=True)
                ctx.state.save(job)
                continue
            if job['status'] == 'queued':
                try:
                    ctx.work.put_nowait((key, job.get('_action') or ('download' if job.get('quality') is not None else 'inspect')))
                except queue.Full:
                    job.update(status='error', error='Sıra yeniden başlatma sırasında doldu. Tekrar dene.', updated=time.time())
                    ctx.state.save(job)
            else:
                ctx.state.save(job)
        ctx.work.maxsize = global_max

    worker_threads = [
        threading.Thread(target=worker, daemon=True, name=f'akis-worker-{i + 1}')
        for i in range(max(2, getattr(ctx, 'WORKER_COUNT', 3)))
    ]
    worker_thread = worker_threads[0]
    worker_thread_2 = worker_threads[1]
    inspection_thread = threading.Thread(target=worker, kwargs={'inspect_only': True}, daemon=True, name='akis-inspect')

    def start_background_services():
        ctx.restore_jobs()
        rw = getattr(ctx, 'remote_worker', None)
        remote_only = bool(rw is not None and rw.enabled() and not getattr(ctx, 'REMOTE_WORKER_FALLBACK', True) and not getattr(ctx, 'IS_REMOTE_WORKER', False))
        if not remote_only:
            threading.Thread(target=ctx.warm_extractor, daemon=True).start()
        for t in ctx.worker_threads:
            t.start()
        ctx.inspection_thread.start()
        threading.Thread(target=ctx.cleaner, daemon=True).start()
        if ctx.oci_downloads is not None:
            threading.Thread(target=ctx.oci_downloads.cleaner, daemon=True).start()

    for name, value in dict(
        MAX_EPHEMERAL_COOKIE_BYTES=_ephemeral_mod.MAX_EPHEMERAL_COOKIE_BYTES,
        PLATFORM_COOKIE_DOMAINS=_ephemeral_mod.PLATFORM_COOKIE_DOMAINS,
        sanitize_ephemeral_cookies=_ephemeral_mod.sanitize_ephemeral_cookies,
        _strip_cookie_secrets=_ephemeral_mod.strip_cookie_secrets,
        store_ephemeral_cookies=store_ephemeral_cookies,
        clear_ephemeral_cookies=clear_ephemeral_cookies,
        with_ephemeral_cookie_file=with_ephemeral_cookie_file,
        _probe_tiktok_video_redirect=_probe_tiktok_video_redirect,
        setup_instant_menu=setup_instant_menu,
        wait_for_shortcut_job=wait_for_shortcut_job,
        _prewarm_active=_prewarm_active,
        cancel_prewarm=cancel_prewarm,
        _prewarm_matches=_prewarm_matches,
        _run_prewarm=_run_prewarm,
        _maybe_prewarm=_maybe_prewarm,
        _try_adopt_prewarm=_try_adopt_prewarm,
        _complete_image_job=_complete_image_job,
        _clear_youtube_meta_cache=_clear_youtube_meta_cache,
        _image_runner=_image_runner,
        _finalize_image_inspection=_finalize_image_inspection,
        _process_mixed_photos=_process_mixed_photos,
        _process_photo_post_media=_process_photo_post_media,
        _summarize_entry=_summarize_entry,
        _tiktok_format_selector=_tiktok_format_selector,
        _process_inspect=_process_inspect,
        _process_download=_process_download,
        _upload_download=_upload_download,
        _complete_reused_download=_complete_reused_download,
        process=process,
        prepare_audio_preview=prepare_audio_preview,
        _job_error_fields=_job_error_fields,
        worker=worker,
        sweep_expired_data=sweep_expired_data,
        cleaner=cleaner,
        restore_jobs=restore_jobs,
        worker_threads=worker_threads,
        worker_thread=worker_thread,
        worker_thread_2=worker_thread_2,
        inspection_thread=inspection_thread,
        start_background_services=start_background_services,
    ).items():
        setattr(ctx, name, value)
