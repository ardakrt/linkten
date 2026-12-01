"""Queue, inspection, download, preview, history, statistics, and media delivery routes for Linkten."""

import hmac
import json
import os
import re
import secrets
import shutil
import tempfile
import threading
from urllib.parse import quote, urlsplit
import urllib.request
import zipfile

from flask import Blueprint, Response, g, jsonify, redirect, request, send_file, session, stream_with_context

from download_settings import settings as download_settings
from media import AUDIO_RATES, download_details, extension
from shortcut_details import alternatives, resolve_quality
from spotify_media import parse_spotify_url


def send_media_file(ctx, accel_path, target_path, mimetype, inline, download_name, *,
                    disposition=None, cache_control=None):
    """Send a completed media artifact via Nginx X-Accel-Redirect or Flask send_file."""
    if ctx.NGINX_ACCEL:
        if not disposition:
            disposition = f'{"inline" if inline else "attachment"}; filename="{download_name}"'
        return Response(headers={
            'X-Accel-Redirect': accel_path,
            'Content-Type': mimetype,
            'Content-Disposition': disposition,
            'Cache-Control': 'private, no-store',
        })
    response = send_file(
        target_path,
        as_attachment=not inline,
        download_name=download_name,
        mimetype=mimetype,
        conditional=True,
    )
    if cache_control:
        response.headers['Cache-Control'] = cache_control
    return response


def _parse_video_index(raw, maximum=8):
    if raw is None:
        return 1
    if type(raw) is not int or not 1 <= raw <= maximum:
        raise ValueError('Geçerli bir video seç.')
    return raw


def _selected_x_video(url, requested_index=None):
    if requested_index is not None:
        return _parse_video_index(requested_index)
    matched = re.search(r'/video/(\d+)$', urlsplit(url).path.rstrip('/'))
    return int(matched.group(1)) if matched else 1


def _find_reusable_job(ctx, owned, key, requested_quality, mode, ios_compatible,
                       include_photos, select_opt, options, selected_video=1,
                       client_version=None, photo_choice=False):
    """Return a JSON response tuple if an existing job satisfies this inspection request."""
    if requested_quality is not None:
        for previous in owned:
            if (previous.get('_no_reuse')
                    or previous.get('_cache_key') != key
                    or previous.get('selected_video', 1) != selected_video
                    or previous.get('requested_quality') != requested_quality
                    or previous.get('mode', 'video') != mode
                    or (previous.get('media_type') != 'image' and bool(previous.get('ios_compatible')) != ios_compatible)
                    or bool(previous.get('include_photos')) != include_photos
                    or previous.get('clip_start') is not None
                    or previous.get('clip_end') is not None
                    or bool(previous.get('watermark')) != bool(options.get('watermark'))
                    or any(previous.get(field, '' if field == 'download_name' else (False if field == 'watermark' else None)) != value
                           for field, value in options.items())
                    or ctx.job_expired(previous)):
                continue
            if previous['status'] == 'complete' and ctx.job_output_exists(previous, ctx.DATA / previous['id']):
                if client_version:
                    previous['_client_version'] = client_version
                previous['cache_hits'] = previous.get('cache_hits', 0) + 1
                ctx.state.save(previous)
                return jsonify(id=previous['id'], cached=True), 202
            if previous['status'] in ctx.ACTIVE:
                if client_version:
                    previous['_client_version'] = client_version
                return jsonify(id=previous['id'], reused=True), 202
        return None

    for previous in owned:
        if (previous.get('_no_reuse')
                or previous.get('_cache_key') != key
                or previous.get('selected_video', 1) != selected_video
                or previous.get('status') != 'ready'
                or previous.get('auto_prepare')
                or bool(previous.get('include_photos')) != include_photos
                or bool(previous.get('select_quality')) != select_opt
                or bool(previous.get('_photo_choice')) != photo_choice
                or ctx.job_expired(previous)):
            continue
        meta_path = ctx.DATA / previous['id'] / 'source.info.json'
        photos_path = ctx.DATA / previous['id'] / 'source-photos.json'
        fresh_meta = (meta_path.is_file() and ctx.time.time() - meta_path.stat().st_mtime < 300) or (
            photos_path.is_file() and ctx.time.time() - photos_path.stat().st_mtime < 300
        )
        if fresh_meta:
            if client_version:
                previous['_client_version'] = client_version
            previous['cache_hits'] = previous.get('cache_hits', 0) + 1
            ctx.state.save(previous)
            return jsonify(id=previous['id'], cached=True), 202
    return None


def _create_inspection_job(ctx, url, platform, *, key=None, requested_quality=None, mode='video',
                           ios_compatible=False, include_photos=False, select_quality=False,
                           selected_video=1, shortcut_auto_mode=None, client_version=None, options=None,
                           photo_choice=False, exact_menu=False):
    """Create and enqueue an inspection job while the caller holds ctx.lock."""
    job_id = secrets.token_hex(16)
    owner = session['owner']
    ctx.jobs[job_id] = dict(
        id=job_id,
        url=url,
        platform=platform,
        owner=owner,
        status='queued',
        updated=ctx.time.time(),
        progress=0,
        auto_prepare=requested_quality is not None,
        requested_quality=requested_quality,
        timings={},
        _started=ctx.time.monotonic(),
        _cache_key=key or ctx.video_key(url, platform, selected_video if platform == 'X' else None),
        mode=mode,
        ios_compatible=ios_compatible,
        include_photos=include_photos,
        select_quality=select_quality,
        selected_video=selected_video,
        **({'_photo_choice': True} if photo_choice else {}),
        **({'_shortcut_auto_mode': shortcut_auto_mode} if shortcut_auto_mode else {}),
        **({'_exact_menu': True} if exact_menu else {}),
        **({'_client_version': client_version} if client_version else {}),
        **(options or {}),
    )
    if owner.startswith('guest:'):
        ctx.jobs[job_id]['_guest_network'] = ctx.guest_network()
    if g.video_user:
        ctx.accounts.add_job(job_id, g.video_user['id'], platform)
    ctx.work.put_nowait((job_id, 'inspect'))
    return job_id


def mark_history_available(ctx, member_id, rows):
    owner = 'member:' + member_id
    with ctx.lock:
        for row in rows:
            job = ctx.jobs.get(row['job_id'])
            if job and job['owner'] != owner:
                job = None
            is_image = row.get('media_type') == 'image' or (job is not None and job.get('media_type') == 'image')
            if is_image:
                row['media_type'] = 'image'
            available = job and job['status'] == 'complete' and not ctx.job_expired(job)
            folder = ctx.DATA / row['job_id']
            row['available'] = bool(available and (
                ctx.job_output_exists(job, folder) if is_image
                else (folder / ('video.' + extension(row))).is_file()
            ))
    return rows


def register_jobs(ctx):
    """Register queue, job, download, preview, history, and stats endpoints on ctx.app."""
    base = ctx.BASE
    bp = Blueprint('jobs', __name__)

    def owned_job(job_id):
        if not isinstance(job_id, str):
            return None
        job = ctx.jobs.get(job_id)
        return job if job and job['owner'] == session.get('owner') else None

    def public_job(job, include_url=False):
        return {
            k: v for k, v in job.items()
            if k != 'owner' and (include_url or k != 'url') and not k.startswith('_')
        }

    def enqueue_inspection(body):
        requested_quality = body.get('quality')
        shortcut_req = bool(getattr(g, 'shortcut_request', False))
        ios_compatible = bool(shortcut_req and body.get('ios_compatible') is True)
        include_photos = body.get('include_photos') is True
        mode = body.get('mode', 'video')
        if mode not in ('video', 'audio') or (mode == 'audio' and requested_quality not in AUDIO_RATES):
            return jsonify(error='Geçerli bir dosya türü ve kalite seç.'), 400
        try:
            options = download_settings(body)
        except ValueError as error:
            return jsonify(error=str(error)), 400
        if requested_quality is not None and requested_quality != 'best' and not (
                type(requested_quality) is int and 1 <= requested_quality <= 8640):
            return jsonify(error='Geçerli bir video kalitesi seç.'), 400
        try:
            url, platform = ctx.validate_url(body.get('url'))
        except (ValueError, OSError):
            return jsonify(error='Geçerli, herkese açık bir YouTube, Spotify, X, TikTok, Instagram veya Facebook HTTPS bağlantısı gir.'), 400
        try:
            selected_video = _selected_x_video(url, body.get('video_index')) if platform == 'X' else 1
        except ValueError as error:
            return jsonify(error=str(error)), 400

        select_opt = bool(shortcut_req and body.get('select_quality') is True)
        photo_choice = bool(not shortcut_req and body.get('photo_choice') is True and requested_quality is None and include_photos)
        shortcut_auto = body.get('_shortcut_auto_mode') if shortcut_req else None
        exact_menu = bool(shortcut_req and body.get('_shortcut_exact_menu'))
        client_version = body.get('_client_version') if shortcut_req else None
        with ctx.lock:
            owned = [j for j in ctx.jobs.values() if j['owner'] == session['owner']]
            key = ctx.video_key(url, platform, selected_video if platform == 'X' else None)
            reused = None if shortcut_auto else _find_reusable_job(
                ctx, owned, key, requested_quality, mode, ios_compatible,
                include_photos, select_opt, options, selected_video=selected_video,
                client_version=client_version, photo_choice=photo_choice,
            )
            if reused is not None:
                return reused
            ent = ctx.owner_entitlements(session['owner'])
            unlimited = bool(ent and ent.get('unlimited'))
            is_plus = bool(ent and ent.get('is_plus'))
            owned_cap = (ent['quotas']['max_owned_jobs'] if is_plus else 140) if ent else 140
            non_sp_cap = (ent['quotas']['max_owned_non_spotify'] if is_plus else 24) if ent else 24
            owned_non_spotify = sum(1 for j in owned if j.get('platform') != 'Spotify')
            if (not unlimited and (len(owned) >= owned_cap or (platform != 'Spotify' and owned_non_spotify >= non_sp_cap))) or len(ctx.jobs) >= 400 or ctx.work.full():
                if not is_plus and session['owner'].startswith('member:') and len(ctx.jobs) < 400 and not ctx.work.full():
                    return ctx.plus_upgrade_response('Free plan işlem sınırına ulaştın. Ücretsiz Linkten+ ile daha geniş kota kullanabilirsin.')
                return jsonify(error='İşlem sınırına ulaşıldı. Daha sonra tekrar dene.'), 429
            try:
                ctx.admit_work(session['owner'], spotify_audio=(platform == 'Spotify'))
            except ctx.JoinPrompt as error:
                return ctx.join_response(error)
            except ctx.PlusUpgradePrompt as error:
                return ctx.plus_upgrade_response(error)
            except ValueError as error:
                return jsonify(error=str(error)), 429
            job_id = _create_inspection_job(
                ctx, url, platform, key=key, requested_quality=requested_quality, mode=mode,
                ios_compatible=ios_compatible, include_photos=include_photos,
                select_quality=select_opt, selected_video=selected_video,
                shortcut_auto_mode=shortcut_auto, client_version=client_version, options=options,
                photo_choice=photo_choice, exact_menu=exact_menu,
            )
            if select_opt and not shortcut_auto and not exact_menu and requested_quality is None and hasattr(ctx, 'setup_instant_menu'):
                ctx.setup_instant_menu(ctx.jobs[job_id])
        return jsonify(id=job_id), 202

    def download(job_id, payload=None):
        payload = request.get_json() if payload is None else payload
        quality = payload.get('quality')
        mode = payload.get('mode', 'video')
        req_video = payload.get('video_index')
        if mode == 'photos':
            return start_mixed_photos_download(job_id)
        if mode not in ('video', 'audio'):
            return jsonify(error='Geçerli bir dosya türü seç.'), 400
        if req_video is not None and (type(req_video) is not int or req_video < 1):
            return jsonify(error='Geçerli bir video seç.'), 400
        with ctx.lock:
            job = owned_job(job_id)
            if not job:
                return jsonify(error='İşlem bulunamadı.'), 404
            if job.get('_action') == 'preview':
                return jsonify(error='Önizleme hazırlanıyor. Biraz sonra kalite seçebilirsin.'), 409
            if job['status'] != 'ready':
                return jsonify(error='Listeden bir kalite seç.'), 400
            if job.get('spotify_kind') in ('playlist', 'album'):
                return jsonify(error='Çalma listesinden veya albümden indirmek istediğin içerikleri seç.'), 400
            if job.get('platform') == 'Spotify' and mode != 'audio':
                return jsonify(error='Spotify şarkıları yalnızca MP3 ses olarak indirilebilir.'), 400
            if req_video is not None and req_video != job.get('selected_video', 1):
                entries = job.get('video_entries') or []
                if not entries or req_video > len(entries):
                    return jsonify(error='Listeden geçerli bir video seç.'), 400
                entries_path = ctx.DATA / job_id / 'source-entries.json'
                info_path = ctx.DATA / job_id / 'source.info.json'
                if not entries_path.is_file():
                    return jsonify(error='Video listesi yenilenmeli. Tekrar incele.'), 409
                raw_entries = json.loads(entries_path.read_text(encoding='utf-8'))
                if req_video > len(raw_entries):
                    return jsonify(error='Listeden geçerli bir video seç.'), 400
                ctx.cancel_prewarm(job_id)
                selected_info = raw_entries[req_video - 1]
                info_path.write_text(json.dumps(selected_info), encoding='utf-8')
                info_path.chmod(0o600)
                summary = entries[req_video - 1]
                job.update(
                    selected_video=req_video,
                    _cache_key=ctx.video_key(job['url'], job['platform'], req_video),
                    title=summary['title'],
                    duration=summary['duration'],
                    thumbnail=summary['thumbnail'],
                    qualities=summary['qualities'],
                    max_height=summary['max_height'],
                    estimates=summary['estimates'],
                    audio_available=summary['audio_available'],
                )
                if 'quality_labels' in summary:
                    job['quality_labels'] = summary['quality_labels']
                if 'best_source_bytes' in summary:
                    job['best_source_bytes'] = summary['best_source_bytes']
                if 'instant_qualities' in summary:
                    job['instant_qualities'] = summary['instant_qualities']
            allowed = (
                (type(quality) is int and quality in AUDIO_RATES and job.get('audio_available', True))
                if mode == 'audio'
                else (type(quality) is int or quality == 'best') and quality in job.get('qualities', [])
            )
            if not allowed:
                return jsonify(error='Listeden bir kalite seç.'), 400
            try:
                options = download_settings(payload, job.get('duration') or 0)
            except ValueError as error:
                return jsonify(error=str(error)), 400
            try:
                ctx.admit_work(session['owner'], spotify_audio=(job.get('platform') == 'Spotify'))
            except ctx.JoinPrompt as error:
                return ctx.join_response(error)
            except ctx.PlusUpgradePrompt as error:
                return ctx.plus_upgrade_response(error)
            except ValueError as error:
                return jsonify(error=str(error)), 429
            job.update({
                **options,
                'status': 'queued',
                'quality': quality,
                'mode': mode,
                'watermark': bool(payload.get('watermark')),
                'updated': ctx.time.time(),
                'progress': 0,
                'phase': 'queued',
            })
            if job.get('photo_post'):
                job['_photo_retry_target'] = mode
            else:
                job.pop('_photo_retry_target', None)
            ctx.work.put_nowait((job_id, 'download'))
        return jsonify(ok=True), 202

    def serve_job_file(job_id, inline=False):
        with ctx.lock:
            job = owned_job(job_id)
            if not job or job['status'] != 'complete' or ctx.job_expired(job):
                return jsonify(error='Dosya bulunamadı veya henüz hazır değil.'), 404
            ext = extension(job)
            target = ctx.DATA / job_id / ('video.' + ext)
            expires = job.get('_expires_at')
            oci_job_id = job.get('_oci_source_job_id') or job_id
            has_local = target.is_file()
            has_oci = bool(ctx.oci_downloads is not None and expires and (job.get('_oci_ready') or has_local))
            if not has_local and not has_oci:
                return jsonify(error='Dosyanın süresi doldu. Videoyu yeniden hazırla.'), 404
            if request.method == 'GET' and not inline and g.video_user:
                ctx.accounts.record_download(g.video_user['id'], job_id, job)
            mime, filename, disposition = download_details(job, inline)
            if request.method == 'HEAD' and has_oci and not has_local:
                return Response(
                    b'',
                    mimetype=mime,
                    headers={
                        'Content-Disposition': disposition,
                        'Content-Length': str(job.get('size') or 0),
                        'Cache-Control': 'private, no-store',
                    },
                )
            if not has_oci or (has_local and inline) or (has_local and request.method != 'GET'):
                return send_media_file(
                    ctx, f'/_video_files/{job_id}/video.{ext}', target, mime, inline, filename,
                    disposition=disposition,
                )
        location = ctx.oci_downloads.download_url(oci_job_id, expires)
        with ctx.lock:
            current = owned_job(job_id)
            if current is not job or current['status'] != 'complete' or ctx.job_expired(current):
                return jsonify(error='Dosya bulunamadı veya henüz hazır değil.'), 404
            if location:
                return redirect(location)
            if target.is_file():
                return send_media_file(
                    ctx, f'/_video_files/{job_id}/video.{ext}', target, mime, inline, filename,
                    disposition=disposition,
                )
            return jsonify(error='Dosyanın süresi doldu. Videoyu yeniden hazırla.'), 404

    @bp.post(base + '/api/inspect')
    def inspect():
        body = request.get_json(silent=True) or {}
        return enqueue_inspection(body)

    @bp.post(base + '/api/history/<history_id>/prepare')
    def prepare_history(history_id):
        row = ctx.accounts.history_item(g.video_user['id'], history_id)
        if not row:
            return jsonify(error='Geçmiş kaydı bulunamadı.'), 404
        quality = row.get('quality') or 'best'
        if quality != 'best':
            try:
                quality = int(quality)
            except ValueError:
                return jsonify(error='Kayıtlı kalite geçerli değil. Bağlantıyı yeniden ekle.'), 400
        return enqueue_inspection(dict(
            url=row['url'], quality=quality, mode=row['mode'],
            include_photos=(row.get('media_type') == 'image' or row['mode'] != 'audio'),
            download_name=row.get('download_name', ''),
        ))

    @bp.get(base + '/api/jobs')
    def list_jobs():
        with ctx.lock:
            pending = [key for key, _action in ctx.work.pending()]
            owned = [
                j for j in ctx.jobs.values()
                if j['owner'] == session.get('owner') and not j.get('dismiss_requested')
            ]
            items = []
            for job in sorted(owned, key=lambda j: j.get('_order', j['updated'] * 1e9)):
                item = public_job(job, True)
                item['position'] = pending.index(job['id']) + 1 if job['id'] in pending else None
                items.append(item)
        return jsonify(items=items, authenticated=bool(g.video_user))

    @bp.post(base + '/api/queue/move')
    def move_job():
        body = request.get_json()
        if type(body.get('direction')) is not int or body['direction'] not in (-1, 1):
            return jsonify(error='Geçerli bir sıra yönü seç.'), 400
        with ctx.lock:
            job = owned_job(body.get('id'))
            if not job:
                return jsonify(error='İşlem bulunamadı.'), 404
            if job['status'] != 'queued':
                return jsonify(error='Yalnızca bekleyen işlemleri taşıyabilirsin.'), 409
            try:
                ctx.work.move(job['id'], session['owner'], body['direction'])
            except ValueError as error:
                return jsonify(error=str(error)), 409
        return jsonify(ok=True)

    @bp.post(base + '/api/queue/cancel')
    def cancel_waiting():
        cancelled_keys = []
        with ctx.lock:
            # Snapshot only items still in the queue; never stop the running process.
            for key, _action in ctx.work.pending():
                job = owned_job(key)
                if job and job['status'] == 'queued':
                    job.update(status='cancelled', cancel_requested=True, updated=ctx.time.time(), _action=None)
                    ctx.work.discard(key)
                    ctx.state.save(job)
                    ctx.accounts.finish_job(key, 'cancelled', job)
                    cancelled_keys.append(key)
        for key in cancelled_keys:
            ctx.cancel_prewarm(key)
            shutil.rmtree(ctx.DATA / key, ignore_errors=True)
        return jsonify(ok=True, count=len(cancelled_keys))

    @bp.post(base + '/api/jobs/<job_id>/retry')
    @bp.post(base + '/api/shortcut/jobs/<job_id>/retry')
    def retry_job(job_id):
        body = request.get_json(silent=True) or {}
        raw_cookies = body.get('ephemeral_cookies')
        if raw_cookies is not None:
            if getattr(g, 'shortcut_request', False) or not ctx.is_extension_request():
                return jsonify(error='Geçici tarayıcı çerezleri yalnızca Linkten Chrome eklentisinden kabul edilir.'), 403
            if body.get('ephemeral_confirm') is not True:
                return jsonify(error='Geçici tarayıcı çerezi kullanımı için kullanıcı onayı gerekir.'), 400
        with ctx.lock:
            job = owned_job(job_id)
            if not job:
                return jsonify(error='İşlem bulunamadı.'), 404
            if job['status'] not in ('error', 'cancelled'):
                return jsonify(error='Yalnızca başarısız veya iptal edilen işlemler yeniden denenebilir.'), 409
            sanitized_cookies = None
            if raw_cookies is not None:
                try:
                    sanitized_cookies = ctx.sanitize_ephemeral_cookies(raw_cookies, job['platform'])
                except ValueError as error:
                    return jsonify(error=str(error)), 400
            selected = job.get('quality')
            if getattr(g, 'shortcut_request', False):
                if (ctx.job_expired(job) or job.get('_action')
                        or job.get('manual_retries', 0) >= 2
                        or job.get('error_kind') not in ('transient', 'size_limit')):
                    return jsonify(error='Bu işlem kestirmeden yeniden denenemiyor. Bağlantıyı tekrar paylaş.'), 409
                requested = body.get('quality')
                if requested not in (None, 'Tekrar dene'):
                    try:
                        selected = resolve_quality(job, requested, ctx.MAX_BYTES)
                    except ValueError as error:
                        return jsonify(error=str(error)), 400
                if (job.get('error_kind') == 'size_limit'
                        and requested not in alternatives(job, ctx.MAX_BYTES, job.get('quality'))):
                    return jsonify(error='Önerilen daha düşük bir kalite seç.'), 400
            if ctx.work.full():
                return jsonify(error='İndirme sırası dolu. Daha sonra tekrar dene.'), 429
            try:
                ctx.admit_work(session['owner'], spotify_audio=(job.get('platform') == 'Spotify'))
            except ctx.JoinPrompt as error:
                return ctx.join_response(error)
            except ctx.PlusUpgradePrompt as error:
                return ctx.plus_upgrade_response(error)
            except ValueError as error:
                return jsonify(error=str(error)), 429
            if sanitized_cookies:
                ctx.store_ephemeral_cookies(job_id, sanitized_cookies)
                job['_no_reuse'] = True
                job['used_ephemeral_cookies'] = True
            else:
                ctx.clear_ephemeral_cookies(job_id)
            job.update(
                status='queued', phase='queued', progress=0, error=None,
                cancel_requested=False, retry_count=0,
                auto_prepare=(selected is not None or job.get('_photo_retry_target') == 'photos'),
                requested_quality=selected,
                timings={}, updated=ctx.time.time(), error_kind=None,
                error_code=None, retryable=False,
            )
            if getattr(g, 'shortcut_request', False):
                job['manual_retries'] = job.get('manual_retries', 0) + 1
            for field in ('_parts', 'downloaded_bytes', 'total_bytes', 'speed', 'eta',
                          '_instant_menu', '_deferred_choice', '_deferred_mode',
                          '_deferred_shortcut_short', '_deferred_watermark'):
                job.pop(field, None)
            ctx.accounts.finish_job(job_id, 'queued', job)
            ctx.work.put_nowait((job_id, 'inspect'))
        if getattr(g, 'shortcut_request', False) and body.get('inline_state') is True and hasattr(ctx, 'wait_for_shortcut_job'):
            ctx.wait_for_shortcut_job(job_id, timeout=getattr(ctx, 'SHORTCUT_INLINE_WAIT', 12.0))
            with ctx.lock:
                cur = owned_job(job_id)
                if cur and not ctx.job_expired(cur) and hasattr(ctx, 'build_shortcut_job_dict'):
                    return jsonify(ok=True, accepted='yes', **ctx.build_shortcut_job_dict(job_id, cur)), 202
        return jsonify(id=job_id, ok=True, accepted='yes'), 202

    @bp.get(base + '/api/jobs/<job_id>')
    def job_status(job_id):
        with ctx.lock:
            job = owned_job(job_id)
            if not job:
                return jsonify(error='İşlem bulunamadı veya süresi doldu. Linki yeniden gönder.'), 404
            return jsonify(public_job(job))

    def _preview_video_target(job, raw_index):
        entries = job.get('video_entries') or []
        if raw_index is None or raw_index == '':
            return int(job.get('selected_video') or 1)
        if isinstance(raw_index, str):
            if not raw_index.isdigit():
                raise ValueError('Geçerli bir video seç.')
            raw_index = int(raw_index)
        idx = _parse_video_index(raw_index, maximum=max(len(entries), 1) if entries else 8)
        if entries and idx > len(entries):
            raise ValueError('Listeden geçerli bir video seç.')
        return idx

    def _preview_sample_path(job_id, target_video):
        filename = f'sample-{target_video}.mp3' if target_video > 1 else 'sample.mp3'
        return ctx.DATA / job_id / 'preview' / filename

    @bp.route(base + '/api/jobs/<job_id>/preview', methods=['GET', 'POST'])
    def audio_preview(job_id):
        payload = request.get_json(silent=True) or {} if request.method == 'POST' else {}
        raw_video = payload.get('video_index') if request.method == 'POST' else request.args.get('video_index')
        with ctx.lock:
            job = owned_job(job_id)
            if not job or ctx.job_expired(job):
                return jsonify(error='İşlem bulunamadı.'), 404
            try:
                target_video = _preview_video_target(job, raw_video)
            except ValueError as error:
                return jsonify(error=str(error)), 400
            entries = job.get('video_entries') or []
            entry_audio = entries[target_video - 1].get('audio_available', True) if entries and target_video <= len(entries) else job.get('audio_available', True)
            if job['status'] not in ('ready', 'complete') or not entry_audio:
                return jsonify(error='Önce video bilgilerini al ve ses içeren bir video seç.'), 409
            sample = _preview_sample_path(job_id, target_video)
            active_video = int(job.get('_preview_video') or job.get('selected_video') or 1)
            ready_list = job.get('_ready_previews') or []
            if sample.is_file() and (target_video in ready_list or (job.get('preview_status') == 'ready' and active_video == target_video)):
                status = 'ready'
            elif active_video == target_video and job.get('preview_status') in ('queued', 'preparing') and job.get('_action') == 'preview':
                status = job['preview_status']
            elif active_video == target_video and job.get('preview_status') == 'error':
                status = 'error'
            else:
                status = 'idle'
            if request.method == 'POST' and status not in ('queued', 'preparing', 'ready'):
                if job.get('_action') or ctx.work.full():
                    return jsonify(error='Başka bir işlem sürüyor. Biraz sonra tekrar dene.'), 409
                try:
                    ctx.admit_work(session['owner'], spotify_audio=(job.get('platform') == 'Spotify'))
                except ctx.JoinPrompt as error:
                    return ctx.join_response(error)
                except ctx.PlusUpgradePrompt as error:
                    return ctx.plus_upgrade_response(error)
                except ValueError as error:
                    return jsonify(error=str(error)), 429
                job.update(preview_status='queued', preview_error=None, _preview_video=target_video)
                ctx.work.put_nowait((job_id, 'preview'))
                status = 'queued'
            return jsonify(status=status, error=job.get('preview_error') if status == 'error' else None)

    @bp.get(base + '/api/jobs/<job_id>/preview/file')
    def audio_preview_file(job_id):
        raw_video = request.args.get('video_index')
        with ctx.lock:
            job = owned_job(job_id)
            if not job or ctx.job_expired(job):
                return jsonify(error='Önizleme bulunamadı.'), 404
            try:
                target_video = _preview_video_target(job, raw_video) if raw_video is not None else int(job.get('_preview_video') or job.get('selected_video') or 1)
            except ValueError:
                return jsonify(error='Önizleme bulunamadı.'), 404
            ready_list = job.get('_ready_previews') or []
            active_video = int(job.get('_preview_video') or job.get('selected_video') or 1)
            is_ready = target_video in ready_list or (job.get('preview_status') == 'ready' and active_video == target_video)
            if not is_ready:
                return jsonify(error='Önizleme bulunamadı.'), 404
            sample = _preview_sample_path(job_id, target_video)
            if not sample.is_file():
                return jsonify(error='Önizleme bulunamadı.'), 404
        return send_file(sample, mimetype='audio/mpeg', conditional=True)

    bp.post(base + '/api/jobs/<job_id>/download')(download)

    @bp.post(base + '/api/batch')
    def batch_inspect():
        body = request.get_json() or {}
        values = body.get('urls')
        batch_mode = body.get('mode')
        batch_quality = body.get('quality')
        if batch_mode is not None and batch_mode not in ('video', 'audio'):
            return jsonify(error='Geçerli bir dosya türü seç.'), 400
        if batch_quality is not None:
            if batch_mode == 'audio':
                if type(batch_quality) is not int or batch_quality not in AUDIO_RATES:
                    return jsonify(error='Geçerli bir ses kalitesi seç.'), 400
            elif batch_mode == 'video':
                if batch_quality != 'best' and (type(batch_quality) is not int or batch_quality not in (360, 480, 720, 1080, 1440, 2160)):
                    return jsonify(error='Geçerli bir video kalitesi seç.'), 400
            else:
                return jsonify(error='Geçerli bir dosya türü seç.'), 400
        if not isinstance(values, list) or not 1 <= len(values) <= 100:
            return jsonify(error='Bir defada en fazla 100 bağlantı ekle.'), 400
        entries = []
        seen = set()
        try:
            for item in values:
                if isinstance(item, dict):
                    raw_url = item.get('url')
                    v_idx = _parse_video_index(item.get('video_index')) if item.get('video_index') is not None else None
                else:
                    raw_url = item
                    v_idx = None
                url, platform = ctx.validate_url(raw_url)
                if platform == 'Spotify':
                    parsed = parse_spotify_url(url)
                    if not parsed or parsed[0] != 'track':
                        raise ValueError('Toplu kuyruğa yalnızca Spotify şarkı bağlantıları eklenebilir.')
                    if batch_mode == 'video':
                        raise ValueError('Spotify şarkıları yalnızca MP3 ses olarak indirilebilir.')
                selected_video = _selected_x_video(url, v_idx) if platform == 'X' else 1
                dedupe_key = (url, selected_video)
                if dedupe_key in seen:
                    continue
                seen.add(dedupe_key)
                entries.append((url, platform, selected_video))
        except (ValueError, TypeError, OSError):
            return jsonify(error='Listedeki tüm bağlantılar geçerli ve desteklenen bağlantılar olmalı.'), 400
        all_spotify = bool(entries) and all(p == 'Spotify' for _, p, _ in entries)
        col_tracks_by_url = {}
        from_collection = False
        raw_col_id = body.get('collection_id')
        if raw_col_id is not None:
            if not isinstance(raw_col_id, str) or not re.fullmatch(r'[a-f0-9]{32}', raw_col_id):
                return jsonify(error='Geçersiz koleksiyon kimliği.'), 400
            with ctx.lock:
                col_job = owned_job(raw_col_id)
            col_file = ctx.DATA / raw_col_id / 'spotify-collection.json'
            if not col_job or not col_file.is_file():
                return jsonify(error='Liste bulunamadı.'), 404
            try:
                col_meta = json.loads(col_file.read_text(encoding='utf-8'))
            except (OSError, json.JSONDecodeError):
                return jsonify(error='Liste bilgileri okunamadı.'), 400
            col_kind = col_job.get('spotify_kind') or col_meta.get('kind')
            if col_kind in ('playlist', 'album') or isinstance(col_meta.get('tracks'), list):
                col_thumb = col_meta.get('thumbnail')
                for tr in (col_meta.get('tracks') or []):
                    if isinstance(tr, dict) and tr.get('url'):
                        col_tracks_by_url[tr['url']] = dict(
                            kind='track',
                            id=tr.get('id') or '',
                            url=tr['url'],
                            title=tr.get('title') or 'Parça',
                            artists=tr.get('artists') or [],
                            artist=tr.get('artist') or '',
                            album=tr.get('album') or '',
                            release_year='',
                            duration=tr.get('duration'),
                            thumbnail=tr.get('thumbnail') or col_thumb,
                            isrc='',
                        )
            if not col_tracks_by_url or not all(u in col_tracks_by_url for u, _, _ in entries):
                return jsonify(error='Listedeki tüm bağlantılar seçilen koleksiyona ait olmalı.'), 400
            from_collection = True
        playlist_audio = bool(entries) and (all_spotify or (from_collection and batch_mode == 'audio'))
        if len(values) > 10 and not (all_spotify or from_collection):
            return jsonify(error='Bir defada 1–10 video bağlantısı ekle.'), 400
        with ctx.lock:
            ent = ctx.owner_entitlements(session['owner'])
            unlimited = bool(ent and ent.get('unlimited'))
            is_plus = bool(ent and ent.get('is_plus'))
            owned_cap = (ent['quotas']['max_owned_jobs'] if is_plus else 140) if ent else 140
            non_sp_cap = (ent['quotas']['max_owned_non_spotify'] if is_plus else 24) if ent else 24
            owned = [j for j in ctx.jobs.values() if j['owner'] == session['owner']]
            owned_non_spotify = sum(1 for j in owned if j.get('platform') != 'Spotify')
            queue_over = ctx.work.maxsize > 0 and ctx.work.qsize() + len(entries) > ctx.work.maxsize
            if (not unlimited and (
                    len(owned) + len(entries) > owned_cap
                    or (not playlist_audio and owned_non_spotify + len(entries) > non_sp_cap))) or len(ctx.jobs) + len(entries) > 400 or queue_over:
                if not is_plus and session['owner'].startswith('member:') and len(ctx.jobs) + len(entries) <= 400 and not queue_over:
                    return ctx.plus_upgrade_response('Free plan işlem sınırı dolu. Ücretsiz Linkten+ ile daha geniş kota kullanabilirsin.')
                return jsonify(error='İşlem sınırı dolu. Devam eden işlemlerden sonra yeniden dene.'), 429
            try:
                ctx.admit_work(session['owner'], len(entries), spotify_audio=playlist_audio)
            except ctx.JoinPrompt as error:
                return ctx.join_response(error)
            except ctx.PlusUpgradePrompt as error:
                return ctx.plus_upgrade_response(error)
            except ValueError as error:
                return jsonify(error=str(error)), 429
            result = []
            for url, platform, selected_video in entries:
                jid = _create_inspection_job(
                    ctx, url, platform,
                    key=ctx.video_key(url, platform, selected_video if platform == 'X' else None),
                    requested_quality=batch_quality if batch_mode in ('audio', 'video') else None,
                    mode='audio' if (batch_mode == 'audio' or platform == 'Spotify') else 'video',
                    selected_video=selected_video,
                )
                if from_collection and batch_mode == 'audio' and platform != 'Spotify':
                    ctx.jobs[jid]['_collection_audio'] = True
                pre_track = col_tracks_by_url.get(url)
                if pre_track:
                    if platform == 'Spotify':
                        jdir = ctx.DATA / jid
                        jdir.mkdir(exist_ok=True)
                        tpath = jdir / 'spotify-track.json'
                        tpath.write_text(json.dumps(pre_track, ensure_ascii=False), encoding='utf-8')
                        tpath.chmod(0o600)
                    artist = (pre_track.get('artist') or '').strip()
                    raw_t = (pre_track.get('title') or 'Parça').strip()
                    use_artist_prefix = (platform == 'Spotify') or url.startswith('https://music.youtube.com/')
                    display = f'{artist} - {raw_t}' if use_artist_prefix and artist and artist.lower() != 'spotify' and artist.lower() not in raw_t.lower() else raw_t
                    ctx.jobs[jid].update(
                        title=display,
                        duration=pre_track.get('duration'),
                        thumbnail=pre_track.get('thumbnail'),
                    )
                    ctx.state.save(ctx.jobs[jid])
                result.append(dict(id=jid, url=url, video_index=selected_video))
        return jsonify(items=result), 202

    @bp.post(base + '/api/jobs/<job_id>/cancel')
    def cancel_job(job_id):
        rmtree_dir = False
        with ctx.lock:
            job = owned_job(job_id)
            if not job:
                return jsonify(error='İşlem bulunamadı.'), 404
            if job['status'] in ('complete', 'error', 'cancelled'):
                return jsonify(error='Bu işlem zaten tamamlandı.'), 409
            job['cancel_requested'] = True
            job['status'] = 'cancelling' if job['status'] in ('inspecting', 'downloading', 'cancelling') else 'cancelled'
            job['updated'] = ctx.time.time()
            if job['status'] == 'cancelled':
                ctx.work.discard(job_id)
                ctx.accounts.finish_job(job_id, 'cancelled', job)
                rmtree_dir = True
            ctx.state.save(job)
        ctx.clear_ephemeral_cookies(job_id)
        ctx.cancel_prewarm(job_id)
        if rmtree_dir:
            shutil.rmtree(ctx.DATA / job_id, ignore_errors=True)
        if getattr(ctx, 'remote_worker', None) and ctx.remote_worker.enabled():
            ctx.remote_worker.cancel_job(job_id)
        return jsonify(ok=True), 202

    @bp.post(base + '/api/jobs/<job_id>/dismiss')
    def dismiss_job(job_id):
        rmtree_dir = False
        cancel_prewarm_now = False
        with ctx.lock:
            job = owned_job(job_id)
            if not job:
                return jsonify(error='İşlem bulunamadı.'), 404
            if job['status'] in ('inspecting', 'downloading', 'cancelling'):
                job['cancel_requested'] = True
                job['dismiss_requested'] = True
                job['status'] = 'cancelling'
                job['updated'] = ctx.time.time()
                ctx.state.save(job)
            else:
                cancel_prewarm_now = True
                ctx.work.discard(job_id)
                ctx.jobs.pop(job_id, None)
                ctx.state.delete(job_id)
                if job['status'] not in ('complete', 'error'):
                    ctx.accounts.finish_job(job_id, 'cancelled', job)
                rmtree_dir = True
        ctx.clear_ephemeral_cookies(job_id)
        if cancel_prewarm_now:
            ctx.cancel_prewarm(job_id)
        if rmtree_dir:
            shutil.rmtree(ctx.DATA / job_id, ignore_errors=True)
        if getattr(ctx, 'remote_worker', None) and ctx.remote_worker.enabled():
            ctx.remote_worker.cleanup_job(job_id)
        return jsonify(ok=True)

    @bp.post(base + '/api/queue/clear')
    def clear_finished():
        body = request.get_json(silent=True) or {}
        include_ready = body.get('include_ready') is True
        exclude_id = body.get('exclude_id') if isinstance(body.get('exclude_id'), str) else ''
        removable = ('complete', 'error', 'cancelled', 'ready') if include_ready else ('complete', 'error', 'cancelled')
        cleared_keys = []
        with ctx.lock:
            for key, job in list(ctx.jobs.items()):
                if key == exclude_id:
                    continue
                if job['owner'] == session.get('owner') and job['status'] in removable:
                    if job['status'] == 'ready' and job.get('_action'):
                        continue
                    ctx.work.discard(key)
                    ctx.jobs.pop(key, None)
                    ctx.state.delete(key)
                    cleared_keys.append(key)
        for key in cleared_keys:
            ctx.clear_ephemeral_cookies(key)
            ctx.cancel_prewarm(key)
            shutil.rmtree(ctx.DATA / key, ignore_errors=True)
        return jsonify(ok=True, count=len(cleared_keys))

    @bp.post(base + '/api/queue/retry-failed')
    def retry_failed_queue():
        count = 0
        with ctx.lock:
            owner = session.get('owner')
            failed = sorted(
                (j for j in ctx.jobs.values() if j.get('owner') == owner and j.get('status') == 'error'),
                key=lambda j: j.get('_order', j.get('updated', 0)),
            )
            if not failed:
                return jsonify(ok=True, count=0), 200
            free_slots = max(0, ctx.work.maxsize - ctx.work.qsize()) if ctx.work.maxsize > 0 else len(failed)
            to_retry = failed[:min(len(failed), free_slots, 100)]
            if not to_retry:
                return jsonify(error='İndirme sırası dolu. Biraz sonra tekrar dene.'), 429
            all_spotify = all(j.get('platform') == 'Spotify' or j.get('_collection_audio') for j in to_retry)
            try:
                ctx.admit_work(owner, len(to_retry), spotify_audio=all_spotify)
            except ctx.JoinPrompt as error:
                return ctx.join_response(error)
            except ctx.PlusUpgradePrompt as error:
                return ctx.plus_upgrade_response(error)
            except ValueError as error:
                return jsonify(error=str(error)), 429
            for job in to_retry:
                jid = job['id']
                selected = job.get('quality') or job.get('requested_quality')
                if job.get('platform') == 'Spotify' and selected not in AUDIO_RATES:
                    selected = 320
                job.update(
                    status='queued', phase='queued', progress=0, error=None,
                    cancel_requested=False, retry_count=0,
                    auto_prepare=(selected is not None or job.get('_photo_retry_target') == 'photos'),
                    requested_quality=selected,
                    timings={}, updated=ctx.time.time(), error_kind=None,
                    error_code=None, retryable=False,
                )
                for field in ('_parts', 'downloaded_bytes', 'total_bytes', 'speed', 'eta',
                              '_resolved_youtube_url', '_matched_youtube_id'):
                    job.pop(field, None)
                ctx.accounts.finish_job(jid, 'queued', job)
                ctx.work.put_nowait((jid, 'inspect'))
                count += 1
        return jsonify(ok=True, count=count), 202

    _archive_sem = threading.Semaphore(2)

    @bp.get(base + '/api/queue/archive')
    def queue_archive():
        raw_ids = (request.args.get('ids') or '').strip()
        wanted_ids = None
        if raw_ids:
            parts = [p.strip() for p in raw_ids.split(',') if p.strip()]
            if not 1 <= len(parts) <= 100 or not all(re.fullmatch(r'[a-f0-9]{32}', p) for p in parts):
                return jsonify(error='Geçerli dosya listesi belirtilmedi.'), 400
            wanted_ids = list(dict.fromkeys(parts))
        exclude_id = (request.args.get('exclude_id') or '').strip()
        raw_name = (request.args.get('name') or '').strip()
        archive_stem = re.sub(r'[^\w .-]', '', raw_name)[:80].strip() or 'Linkten-Indirme-Listesi'
        archive_fallback = re.sub(r'[^A-Za-z0-9 ._-]', '', archive_stem).strip() or 'Linkten-Indirme-Listesi'

        files_to_pack = []
        with ctx.lock:
            owner = session.get('owner')
            if wanted_ids is not None:
                candidates = [ctx.jobs.get(jid) for jid in wanted_ids]
            else:
                candidates = sorted(
                    (j for j in ctx.jobs.values() if j.get('owner') == owner),
                    key=lambda j: j.get('_order', j.get('updated', 0)),
                )
            for job in candidates:
                if not job or job.get('owner') != owner or job.get('id') == exclude_id:
                    continue
                if job.get('status') != 'complete' or ctx.job_expired(job) or job.get('media_type') == 'image':
                    continue
                ext = extension(job)
                target = ctx.DATA / job['id'] / ('video.' + ext)
                if target.is_file():
                    files_to_pack.append((job, target, None))
                elif job.get('_oci_ready') and ctx.oci_downloads is not None and job.get('_expires_at'):
                    files_to_pack.append((job, None, job.get('_oci_source_job_id') or job['id']))

        if not files_to_pack:
            return jsonify(error='İndirilecek hazır dosya bulunamadı.'), 404
        if len(files_to_pack) == 1:
            return serve_job_file(files_to_pack[0][0]['id'])

        total_bytes = sum(
            (target.stat().st_size if target and target.is_file() else int(job.get('size') or 0))
            for job, target, _ in files_to_pack
        )
        if total_bytes > 5 * 1024 ** 3:
            return jsonify(error='Toplu ZIP arşivi bir defada en fazla 5 GB olabilir.'), 413
        try:
            free_bytes = shutil.disk_usage(ctx.DATA).free
        except OSError:
            free_bytes = total_bytes + getattr(ctx, 'MIN_FREE_BYTES', 0)
        if free_bytes - total_bytes < getattr(ctx, 'MIN_FREE_BYTES', 0):
            return jsonify(error='Sunucu geçici alanı şu an dolu. Biraz sonra tekrar dene.'), 507
        disposition = (
            f'attachment; filename="{archive_fallback}.zip"; '
            f"filename*=UTF-8''{quote(archive_stem + '.zip')}"
        )
        if request.method == 'HEAD':
            return Response(
                b'',
                mimetype='application/zip',
                headers={
                    'Content-Disposition': disposition,
                    'Cache-Control': 'private, no-store',
                },
            )

        if not _archive_sem.acquire(blocking=False):
            return jsonify(error='Başka bir toplu ZIP hazırlanıyor. Biraz sonra tekrar dene.'), 429

        try:
            tmp_fd, tmp_path = tempfile.mkstemp(prefix='akis-queue-', suffix='.zip', dir=str(ctx.DATA))
            os.close(tmp_fd)
        except Exception:
            _archive_sem.release()
            raise
        cleaned = False
        sem_released = False

        def cleanup_tmp():
            nonlocal cleaned, sem_released
            if not cleaned:
                cleaned = True
                try:
                    os.unlink(tmp_path)
                except OSError:
                    pass
            if not sem_released:
                sem_released = True
                _archive_sem.release()

        try:
            used_names = {}
            with zipfile.ZipFile(tmp_path, 'w', compression=zipfile.ZIP_STORED, allowZip64=True) as zf:
                for job, target, oci_id in files_to_pack:
                    _, filename, _ = download_details(job)
                    stem, dot, ext = filename.rpartition('.')
                    if not dot:
                        stem, ext = filename, 'mp3'
                    key_lower = filename.lower()
                    seen_count = used_names.get(key_lower, 0) + 1
                    used_names[key_lower] = seen_count
                    arcname = filename if seen_count == 1 else f'{stem} ({seen_count}).{ext}'
                    if target is not None:
                        try:
                            zf.write(target, arcname=arcname)
                        except FileNotFoundError:
                            continue
                    elif oci_id:
                        dl_url = ctx.oci_downloads.download_url(oci_id, job.get('_expires_at'))
                        if not dl_url:
                            continue
                        part_fd, part_path = tempfile.mkstemp(prefix='akis-oci-part-', dir=str(ctx.DATA))
                        os.close(part_fd)
                        try:
                            with urllib.request.urlopen(dl_url, timeout=180) as resp, open(part_path, 'wb') as out_f:
                                shutil.copyfileobj(resp, out_f, length=256 * 1024)
                            zf.write(part_path, arcname=arcname)
                        except Exception:
                            continue
                        finally:
                            try:
                                os.unlink(part_path)
                            except OSError:
                                pass
                    if g.video_user:
                        ctx.accounts.record_download(g.video_user['id'], job['id'], job)
            zip_size = os.path.getsize(tmp_path)
        except Exception:
            cleanup_tmp()
            raise

        def generate():
            try:
                with open(tmp_path, 'rb') as fh:
                    while True:
                        chunk = fh.read(262144)
                        if not chunk:
                            break
                        yield chunk
            finally:
                cleanup_tmp()

        response = Response(
            stream_with_context(generate()),
            mimetype='application/zip',
            headers={
                'Content-Disposition': disposition,
                'Content-Length': str(zip_size),
                'Cache-Control': 'private, no-store',
            },
        )
        response.call_on_close(cleanup_tmp)
        return response

    @bp.post(base + '/api/history/delete')
    def delete_history():
        job_id = request.get_json().get('id')
        if not isinstance(job_id, str) or not re.fullmatch('[a-f0-9]{32}', job_id):
            return jsonify(error='Geçerli bir geçmiş kaydı seç.'), 400
        ctx.accounts.delete_history(g.video_user['id'], job_id)
        return jsonify(ok=True)

    @bp.get('/internal/video-statistics')
    def video_statistics():
        if (request.remote_addr not in ('127.0.0.1', '::1')
                or not ctx.MEMBERS_ADMIN_KEY
                or not hmac.compare_digest(request.headers.get('X-Members-Key', ''), ctx.MEMBERS_ADMIN_KEY)):
            return jsonify(error='Forbidden'), 403
        result = ctx.accounts.statistics()
        disk = shutil.disk_usage(ctx.DATA)
        with ctx.lock:
            statuses = {
                name: sum(j['status'] == name for j in ctx.jobs.values())
                for name in ('queued', 'inspecting', 'downloading', 'ready')
            }
        result['health'] = dict(
            status='ok' if disk.free >= 3 * 1024**3 else 'low_disk',
            disk_total=disk.total,
            disk_used=disk.used,
            disk_free=disk.free,
            queue=ctx.work.qsize(),
            capacity=ctx.work.maxsize,
            active=statuses['inspecting'] + statuses['downloading'],
            ready=statuses['ready'],
            worker_alive=ctx.worker_thread.is_alive(),
            checked=ctx.time.time(),
        )
        return jsonify(result)

    @bp.get(base + '/api/history')
    def download_history():
        try:
            offset = int(request.args.get('offset', '0'))
            if offset < 0 or offset > 1000000:
                raise ValueError()
        except ValueError:
            return jsonify(error='Geçerli bir sayfa seç.'), 400
        period = request.args.get('period', 'all')
        kind = request.args.get('kind', 'all')
        if period not in ('all', 'today', '7', '30') or kind not in ('all', 'video', 'audio'):
            return jsonify(error='Geçerli bir tarih ve dosya türü seç.'), 400
        since = 0
        if period == 'today':
            # Use the member's configured browser offset for their calendar day.
            try:
                zone = int(request.args.get('tz', '0'))
                if not -840 <= zone <= 840:
                    raise ValueError()
            except ValueError:
                return jsonify(error='Geçerli bir saat dilimi seç.'), 400
            now = ctx.time.time()
            since = ((now - zone * 60) // 86400) * 86400 + zone * 60
        elif period != 'all':
            since = ctx.time.time() - int(period) * 86400
        rows, has_more = ctx.accounts.download_history(
            g.video_user['id'],
            offset,
            request.args.get('q', ''),
            request.args.get('platform', 'all'),
            since,
            kind,
        )
        return jsonify(items=mark_history_available(ctx, g.video_user['id'], rows), has_more=has_more)

    @bp.get(base + '/api/jobs/<job_id>/file')
    def file(job_id):
        return serve_job_file(job_id)

    @bp.get(base + '/api/jobs/<job_id>/watch')
    def watch_file(job_id):
        return serve_job_file(job_id, inline=True)

    ctx.send_media_file = send_media_file
    ctx.owned_job = owned_job
    ctx.public_job = public_job
    def start_mixed_photos_download(job_id):
        with ctx.lock:
            job = owned_job(job_id)
            if not job or ctx.job_expired(job):
                return jsonify(error='İşlem bulunamadı veya süresi doldu.'), 404
            if job['status'] != 'ready' or not job.get('mixed_photo_count'):
                return jsonify(error='Fotoğraf listesi hazır değil.'), 400
            if not (ctx.DATA / job_id / 'source-photos.json').is_file():
                return jsonify(error='Fotoğraf listesi yenilenmeli. Tekrar paylaş.'), 409
            try:
                ctx.admit_work(session['owner'])
            except ctx.JoinPrompt as error:
                return ctx.join_response(error)
            except ctx.PlusUpgradePrompt as error:
                return ctx.plus_upgrade_response(error)
            except ValueError as error:
                return jsonify(error=str(error)), 429
            ctx.cancel_prewarm(job_id)
            job.update(status='queued', phase='queued', progress=0, updated=ctx.time.time(), _photo_retry_target='photos')
            ctx.work.put_nowait((job_id, 'photos'))
        return jsonify(ok=True, accepted='yes'), 202

    ctx.enqueue_inspection = enqueue_inspection
    ctx.download_job = download
    ctx.start_mixed_photos_download = start_mixed_photos_download
    ctx.serve_job_file = serve_job_file
    ctx.app.register_blueprint(bp)
