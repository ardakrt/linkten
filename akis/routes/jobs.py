"""Queue, inspection, download, preview, history, statistics, and media delivery routes for Akış."""

import hmac
import json
import re
import secrets
import shutil
from urllib.parse import quote, urlsplit

from flask import Blueprint, Response, g, jsonify, request, send_file, session

from akis.download_settings import settings as download_settings
from akis.media import AUDIO_RATES, extension
from akis.shortcut_details import alternatives, resolve_quality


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
                       include_photos, select_opt, options, selected_video=1):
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
                    or any(previous.get(field, '' if field == 'download_name' else None) != value
                           for field, value in options.items())
                    or ctx.job_expired(previous)):
                continue
            if previous['status'] == 'complete' and ctx.job_output_exists(previous, ctx.DATA / previous['id']):
                previous['cache_hits'] = previous.get('cache_hits', 0) + 1
                ctx.state.save(previous)
                return jsonify(id=previous['id'], cached=True), 202
            if previous['status'] in ctx.ACTIVE:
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
                or ctx.job_expired(previous)):
            continue
        meta_path = ctx.DATA / previous['id'] / 'source.info.json'
        if meta_path.is_file() and ctx.time.time() - meta_path.stat().st_mtime < 300:
            previous['cache_hits'] = previous.get('cache_hits', 0) + 1
            ctx.state.save(previous)
            return jsonify(id=previous['id'], cached=True), 202
    return None


def _create_inspection_job(ctx, url, platform, *, key=None, requested_quality=None, mode='video',
                           ios_compatible=False, include_photos=False, select_quality=False,
                           selected_video=1, options=None):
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
        **(options or {}),
    )
    if owner.startswith('guest:'):
        ctx.jobs[job_id]['_guest_network'] = ctx.guest_network()
    if g.video_user:
        ctx.accounts.add_job(job_id, g.video_user['id'], platform)
    ctx.work.put_nowait((job_id, 'inspect'))
    return job_id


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
            return jsonify(error='Geçerli, herkese açık bir YouTube, X, TikTok, Instagram veya Facebook HTTPS bağlantısı gir.'), 400
        try:
            selected_video = _selected_x_video(url, body.get('video_index')) if platform == 'X' else 1
        except ValueError as error:
            return jsonify(error=str(error)), 400

        select_opt = bool(shortcut_req and body.get('select_quality') is True)
        with ctx.lock:
            owned = [j for j in ctx.jobs.values() if j['owner'] == session['owner']]
            key = ctx.video_key(url, platform, selected_video if platform == 'X' else None)
            reused = _find_reusable_job(
                ctx, owned, key, requested_quality, mode, ios_compatible,
                include_photos, select_opt, options, selected_video=selected_video,
            )
            if reused is not None:
                return reused
            if len(owned) >= 24 or len(ctx.jobs) >= 96 or ctx.work.full():
                return jsonify(error='İşlem sınırına ulaşıldı. Daha sonra tekrar dene.'), 429
            try:
                ctx.admit_work(session['owner'])
            except ctx.JoinPrompt as error:
                return ctx.join_response(error)
            except ValueError as error:
                return jsonify(error=str(error)), 429
            job_id = _create_inspection_job(
                ctx, url, platform, key=key, requested_quality=requested_quality, mode=mode,
                ios_compatible=ios_compatible, include_photos=include_photos,
                select_quality=select_opt, selected_video=selected_video, options=options,
            )
        return jsonify(id=job_id), 202

    def download(job_id, payload=None):
        payload = request.get_json() if payload is None else payload
        quality = payload.get('quality')
        mode = payload.get('mode', 'video')
        req_video = payload.get('video_index')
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
                ctx.admit_work(session['owner'])
            except ctx.JoinPrompt as error:
                return ctx.join_response(error)
            except ValueError as error:
                return jsonify(error=str(error)), 429
            job.update(
                status='queued', quality=quality, mode=mode,
                updated=ctx.time.time(), progress=0, phase='queued', **options,
            )
            ctx.work.put_nowait((job_id, 'download'))
        return jsonify(ok=True), 202

    def serve_job_file(job_id, inline=False):
        with ctx.lock:
            job = owned_job(job_id)
            if not job or job['status'] != 'complete' or ctx.job_expired(job):
                return jsonify(error='Dosya bulunamadı veya henüz hazır değil.'), 404
            ext = extension(job)
            mime = 'audio/mpeg' if ext == 'mp3' else 'video/mp4'
            target = ctx.DATA / job_id / ('video.' + ext)
            if not target.is_file():
                return jsonify(error='Dosyanın süresi doldu. Videoyu yeniden hazırla.'), 404
            if request.method == 'GET' and not inline and g.video_user:
                ctx.accounts.record_download(g.video_user['id'], job_id, job)
            title = re.sub(r'[^\w .-]', '', job.get('download_name') or job['title'])[:100].strip() or 'video'
            filename = title + '.' + ext
            fallback = re.sub(r'[^A-Za-z0-9 ._-]', '', title).strip() or 'video'
            disposition = (
                f'{"inline" if inline else "attachment"}; '
                f'filename="{fallback}.{ext}"; filename*=UTF-8\'\'{quote(filename)}'
            )
            return send_media_file(
                ctx,
                f'/_video_files/{job_id}/video.{ext}',
                target,
                mime,
                inline,
                filename,
                disposition=disposition,
            )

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
        return jsonify(items=items)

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
        count = 0
        with ctx.lock:
            # Snapshot only items still in the queue; never stop the running process.
            for key, _action in ctx.work.pending():
                job = owned_job(key)
                if job and job['status'] == 'queued':
                    ctx.cancel_prewarm(key)
                    job.update(status='cancelled', cancel_requested=True, updated=ctx.time.time(), _action=None)
                    ctx.work.discard(key)
                    ctx.state.save(job)
                    ctx.accounts.finish_job(key, 'cancelled', job)
                    shutil.rmtree(ctx.DATA / key, ignore_errors=True)
                    count += 1
        return jsonify(ok=True, count=count)

    @bp.post(base + '/api/jobs/<job_id>/retry')
    @bp.post(base + '/api/shortcut/jobs/<job_id>/retry')
    def retry_job(job_id):
        body = request.get_json(silent=True) or {}
        raw_cookies = body.get('ephemeral_cookies')
        if raw_cookies is not None:
            if getattr(g, 'shortcut_request', False) or not ctx.is_extension_request():
                return jsonify(error='Geçici tarayıcı çerezleri yalnızca Akış Chrome eklentisinden kabul edilir.'), 403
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
                ctx.admit_work(session['owner'])
            except ctx.JoinPrompt as error:
                return ctx.join_response(error)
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
                auto_prepare=selected is not None, requested_quality=selected,
                timings={}, updated=ctx.time.time(), error_kind=None,
                error_code=None, retryable=False,
            )
            if getattr(g, 'shortcut_request', False):
                job['manual_retries'] = job.get('manual_retries', 0) + 1
            for field in ('_parts', 'downloaded_bytes', 'total_bytes', 'speed', 'eta'):
                job.pop(field, None)
            ctx.accounts.finish_job(job_id, 'queued', job)
            ctx.work.put_nowait((job_id, 'inspect'))
        return jsonify(id=job_id, ok=True, accepted='yes'), 202

    @bp.get(base + '/api/jobs/<job_id>')
    def job_status(job_id):
        with ctx.lock:
            job = owned_job(job_id)
            if not job:
                return jsonify(error='İşlem bulunamadı veya süresi doldu. Linki yeniden gönder.'), 404
            return jsonify(public_job(job))

    @bp.route(base + '/api/jobs/<job_id>/preview', methods=['GET', 'POST'])
    def audio_preview(job_id):
        with ctx.lock:
            job = owned_job(job_id)
            if not job or ctx.job_expired(job):
                return jsonify(error='İşlem bulunamadı.'), 404
            if job['status'] not in ('ready', 'complete') or not job.get('audio_available', True):
                return jsonify(error='Önce video bilgilerini al ve ses içeren bir video seç.'), 409
            sample = ctx.DATA / job_id / 'preview' / 'sample.mp3'
            status = job.get('preview_status', 'idle')
            if status in ('queued', 'preparing') and job.get('_action') != 'preview':
                status = 'idle'
            if status == 'ready' and not sample.is_file():
                status = 'idle'
            if request.method == 'POST' and status not in ('queued', 'preparing', 'ready'):
                if job.get('_action') or ctx.work.full():
                    return jsonify(error='Başka bir işlem sürüyor. Biraz sonra tekrar dene.'), 409
                try:
                    ctx.admit_work(session['owner'])
                except ctx.JoinPrompt as error:
                    return ctx.join_response(error)
                except ValueError as error:
                    return jsonify(error=str(error)), 429
                job.update(preview_status='queued', preview_error=None)
                ctx.work.put_nowait((job_id, 'preview'))
                status = 'queued'
            return jsonify(status=status, error=job.get('preview_error') if status == 'error' else None)

    @bp.get(base + '/api/jobs/<job_id>/preview/file')
    def audio_preview_file(job_id):
        with ctx.lock:
            job = owned_job(job_id)
            if not job or ctx.job_expired(job) or job.get('preview_status') != 'ready':
                return jsonify(error='Önizleme bulunamadı.'), 404
            sample = ctx.DATA / job_id / 'preview' / 'sample.mp3'
            if not sample.is_file():
                return jsonify(error='Önizleme bulunamadı.'), 404
        return send_file(sample, mimetype='audio/mpeg', conditional=True)

    bp.post(base + '/api/jobs/<job_id>/download')(download)

    @bp.post(base + '/api/batch')
    def batch_inspect():
        values = request.get_json().get('urls')
        if not isinstance(values, list) or not 1 <= len(values) <= 10:
            return jsonify(error='Bir defada 1–10 bağlantı ekle.'), 400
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
                selected_video = _selected_x_video(url, v_idx) if platform == 'X' else 1
                dedupe_key = (url, selected_video)
                if dedupe_key in seen:
                    continue
                seen.add(dedupe_key)
                entries.append((url, platform, selected_video))
        except (ValueError, TypeError, OSError):
            return jsonify(error='Listedeki tüm bağlantılar geçerli ve desteklenen video bağlantıları olmalı.'), 400
        with ctx.lock:
            owned = [j for j in ctx.jobs.values() if j['owner'] == session['owner']]
            if (len(owned) + len(entries) > 24
                    or len(ctx.jobs) + len(entries) > 96
                    or ctx.work.qsize() + len(entries) > ctx.work.maxsize):
                return jsonify(error='İşlem sınırı dolu. Devam eden işlemlerden sonra yeniden dene.'), 429
            try:
                ctx.admit_work(session['owner'], len(entries))
            except ctx.JoinPrompt as error:
                return ctx.join_response(error)
            except ValueError as error:
                return jsonify(error=str(error)), 429
            result = [
                dict(
                    id=_create_inspection_job(
                        ctx, url, platform,
                        key=ctx.video_key(url, platform, selected_video if platform == 'X' else None),
                        selected_video=selected_video,
                    ),
                    url=url,
                    video_index=selected_video,
                )
                for url, platform, selected_video in entries
            ]
        return jsonify(items=result), 202

    @bp.post(base + '/api/jobs/<job_id>/cancel')
    def cancel_job(job_id):
        with ctx.lock:
            job = owned_job(job_id)
            if not job:
                return jsonify(error='İşlem bulunamadı.'), 404
            if job['status'] in ('complete', 'error', 'cancelled'):
                return jsonify(error='Bu işlem zaten tamamlandı.'), 409
            ctx.clear_ephemeral_cookies(job_id)
            job['cancel_requested'] = True
            ctx.cancel_prewarm(job_id)
            job['status'] = 'cancelling' if job['status'] in ('inspecting', 'downloading', 'cancelling') else 'cancelled'
            job['updated'] = ctx.time.time()
            if job['status'] == 'cancelled':
                ctx.work.discard(job_id)
                ctx.accounts.finish_job(job_id, 'cancelled', job)
                shutil.rmtree(ctx.DATA / job_id, ignore_errors=True)
            ctx.state.save(job)
        return jsonify(ok=True), 202

    @bp.post(base + '/api/jobs/<job_id>/dismiss')
    def dismiss_job(job_id):
        with ctx.lock:
            job = owned_job(job_id)
            if not job:
                return jsonify(error='İşlem bulunamadı.'), 404
            ctx.clear_ephemeral_cookies(job_id)
            if job['status'] in ('inspecting', 'downloading', 'cancelling'):
                job['cancel_requested'] = True
                job['dismiss_requested'] = True
                job['status'] = 'cancelling'
                job['updated'] = ctx.time.time()
                ctx.state.save(job)
            else:
                ctx.cancel_prewarm(job_id)
                ctx.work.discard(job_id)
                ctx.jobs.pop(job_id, None)
                ctx.state.delete(job_id)
                if job['status'] not in ('complete', 'error'):
                    ctx.accounts.finish_job(job_id, 'cancelled', job)
                shutil.rmtree(ctx.DATA / job_id, ignore_errors=True)
        return jsonify(ok=True)

    @bp.post(base + '/api/queue/clear')
    def clear_finished():
        count = 0
        with ctx.lock:
            for key, job in list(ctx.jobs.items()):
                if job['owner'] == session.get('owner') and job['status'] in ('complete', 'error', 'cancelled'):
                    ctx.clear_ephemeral_cookies(key)
                    ctx.work.discard(key)
                    ctx.jobs.pop(key, None)
                    ctx.state.delete(key)
                    shutil.rmtree(ctx.DATA / key, ignore_errors=True)
                    count += 1
        return jsonify(ok=True, count=count)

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
        with ctx.lock:
            for row in rows:
                job = owned_job(row['job_id'])
                row['available'] = bool(
                    job and job['status'] == 'complete' and not ctx.job_expired(job)
                    and (ctx.DATA / row['job_id'] / ('video.' + extension(row))).is_file()
                )
        return jsonify(items=rows, has_more=has_more)

    @bp.get(base + '/api/jobs/<job_id>/file')
    def file(job_id):
        return serve_job_file(job_id)

    @bp.get(base + '/api/jobs/<job_id>/watch')
    def watch_file(job_id):
        return serve_job_file(job_id, inline=True)

    ctx.send_media_file = send_media_file
    ctx.owned_job = owned_job
    ctx.public_job = public_job
    ctx.enqueue_inspection = enqueue_inspection
    ctx.download_job = download
    ctx.serve_job_file = serve_job_file
    ctx.app.register_blueprint(bp)
