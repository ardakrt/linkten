"""Apple Shortcuts API key, job orchestration, and item delivery routes for Linkten."""

import base64
import threading

from flask import Blueprint, g, jsonify, request

from .accounts import LATEST_SHORTCUT_VERSION
from .media import prepack_photos_zip
from .shortcut_details import (
    AUDIO_CHOICE_LABEL,
    WATERMARK_CHOICE_LABEL,
    alternatives,
    clean_download_filename,
    instant_menu_choices,
    parse_short_edge_choice,
    quality_options,
    resolve_shortcut_choice,
    shortcut_menu_options,
    shortcut_menu_prompt,
    stage_details,
)


def _build_shortcut_job_dict(ctx, job_id, job):
    """Build canonical Shortcut state payload (used by GET /jobs/<id> and v14+ inline_state responses)."""
    client_ver = int(job.get('_client_version') or 13)
    update_available = client_ver < LATEST_SHORTCUT_VERSION
    if (job.get('_instant_menu') and not job.get('_deferred_choice')
            and not job.get('auto_prepare')
            and job['status'] in ('queued', 'inspecting')):
        fast_choices = instant_menu_choices(job.get('platform'), client_version=client_ver)
        return dict(
            id=job_id,
            status='ready',
            title=job.get('title', ''),
            choices=fast_choices,
            progress=0,
            error='',
            menu_choices=fast_choices,
            menu_prompt=shortcut_menu_prompt(job),
            quality_options=[
                dict(
                    label=c,
                    value='best' if c in ('En yüksek kalite', WATERMARK_CHOICE_LABEL) else (320 if c == AUDIO_CHOICE_LABEL else int(c[:-1])),
                    display=c,
                    estimated_bytes=None,
                    over_limit=False,
                )
                for i, c in enumerate(fast_choices)
            ],
            stage_key='ready',
            stage_message='Kalite seçimi bekleniyor',
            recovery_choices=[],
            error_kind=None,
            error_code=None,
            retryable=False,
            retry_count=0,
            downloaded_bytes=None,
            total_bytes=None,
            eta=None,
            media_type='video',
            download_filename=clean_download_filename(job, 'mp4'),
            items=[],
            image_count=0,
            latest_client_version=LATEST_SHORTCUT_VERSION,
            update_available=update_available,
        )
    choices = [
        str(q) + 'p'
        for q in sorted((q for q in job.get('qualities', []) if type(q) is int), reverse=True)
    ]
    if job.get('quality_labels'):
        choices = sorted(job['quality_labels'], key=lambda label: int(label[:-1]), reverse=True)
    if job['status'] == 'ready':
        choices = ['En yüksek kalite'] + choices
    options = quality_options(job, ctx.MAX_BYTES)
    menu_opts = shortcut_menu_options(job, ctx.MAX_BYTES)
    if job.get('photo_post'):
        choices = [o['display'] for o in menu_opts]
    stage_key, stage_message = stage_details(job)
    recovery = []
    if job['status'] == 'error' and not job.get('_action') and job.get('manual_retries', 0) < 2:
        if job.get('error_kind') == 'transient':
            recovery = ['Tekrar dene']
        elif job.get('error_kind') == 'size_limit':
            recovery = alternatives(job, ctx.MAX_BYTES, job.get('quality'))
    if recovery:
        recovery.append('Vazgeç')
    ext = 'mp3' if job.get('mode') == 'audio' else 'mp4'
    media_type = job.get('media_type', 'video')
    if media_type != 'image' and client_ver >= 14 and job.get('mode') == 'audio':
        media_type = 'audio'
    return dict(
        id=job_id,
        status=job['status'],
        title=job.get('title', ''),
        choices=choices,
        progress=job.get('progress', 0),
        error=job.get('error', ''),
        menu_choices=[o['display'] for o in menu_opts],
        menu_prompt=shortcut_menu_prompt(job),
        quality_options=options,
        stage_key=stage_key,
        stage_message=stage_message,
        recovery_choices=recovery,
        error_kind=job.get('error_kind'),
        error_code=job.get('error_code'),
        retryable=job.get('retryable', False),
        retry_count=job.get('retry_count', 0),
        downloaded_bytes=job.get('downloaded_bytes'),
        total_bytes=job.get('total_bytes'),
        eta=job.get('eta'),
        media_type=media_type,
        download_filename=clean_download_filename(job, ext),
        items=job.get('items', []),
        image_count=job.get('image_count', 0),
        latest_client_version=LATEST_SHORTCUT_VERSION,
        update_available=update_available,
    )


def register_shortcuts(ctx):
    """Register shortcut API key and Shortcuts-compatible job endpoints on ctx.app."""
    base = ctx.BASE
    bp = Blueprint('shortcuts', __name__)
    _base64_sem = threading.BoundedSemaphore(2)
    ctx._base64_sem = _base64_sem
    ctx.build_shortcut_job_dict = lambda job_id, job: _build_shortcut_job_dict(ctx, job_id, job)

    @bp.route(base + '/api/shortcut-key', methods=['GET', 'POST'])
    def shortcut_key():
        member_id = g.video_user['id']
        if request.method == 'GET':
            return jsonify(ctx.accounts.shortcut_status(member_id))
        payload = request.get_json() or {}
        action = payload.get('action')
        if action == 'mode':
            if ctx.accounts.limited('shortcut-mode', member_id, 30, 300):
                return jsonify(error='Çok fazla değişiklik. Biraz sonra tekrar dene.'), 429
            try:
                ctx.accounts.set_shortcut_mode(member_id, payload.get('quality_mode'))
            except ValueError as error:
                return jsonify(error=str(error)), 400
            return jsonify(ok=True, **ctx.accounts.shortcut_status(member_id))
        if action not in ('create', 'revoke'):
            return jsonify(error='Geçerli bir kestirme işlemi seç.'), 400
        if ctx.accounts.limited('shortcut-key', member_id, 10, 300):
            return jsonify(error='Çok fazla değişiklik. 5 dakika sonra tekrar dene.'), 429
        if action == 'revoke':
            ctx.accounts.revoke_shortcut(member_id)
            return jsonify(ok=True, **ctx.accounts.shortcut_status(member_id))
        token = ctx.accounts.rotate_shortcut(member_id)
        return jsonify(ok=True, token=token, **ctx.accounts.shortcut_status(member_id))

    @bp.post(base + '/api/shortcut/inspect')
    def shortcut_inspect():
        raw_body = request.get_json() or {}
        body = {k: v for k, v in raw_body.items() if isinstance(k, str) and not k.startswith('_')}
        inline_state = body.pop('inline_state', None) is True
        raw_ver = body.pop('client_version', None)
        try:
            parsed_ver = int(raw_ver) if raw_ver is not None and not isinstance(raw_ver, bool) else 0
        except (ValueError, TypeError):
            parsed_ver = 0
        if 14 <= parsed_ver <= 99:
            body['_client_version'] = parsed_ver
        select_req = body.get('select_quality') is True
        pref = (g.video_user or {}).get('shortcut_mode', 'ask') if select_req else 'ask'
        if select_req and pref == 'best':
            body.update(quality='best', select_quality=False, mode='video')
        else:
            # Explicit opt-in keeps older shortcuts on automatic best quality.
            body.update(quality=None if select_req else 'best', mode='video')
            if select_req and pref in ('smart', '720', 'fast'):
                body['_shortcut_auto_mode'] = pref
            elif select_req and pref == 'exact':
                body['_shortcut_exact_menu'] = True
        resp = ctx.app.make_response(ctx.enqueue_inspection(body))
        if not inline_state or resp.status_code != 202:
            return resp
        payload = resp.get_json(silent=True) or {}
        job_id = payload.get('id')
        if not job_id:
            return resp
        if hasattr(ctx, 'wait_for_shortcut_job'):
            ctx.wait_for_shortcut_job(job_id, timeout=getattr(ctx, 'SHORTCUT_INLINE_WAIT', 12.0))
        with ctx.lock:
            job = ctx.owned_job(job_id)
            if not job or ctx.job_expired(job):
                return resp
            state_dict = _build_shortcut_job_dict(ctx, job_id, job)
            for k in ('cached', 'reused'):
                if k in payload:
                    state_dict[k] = payload[k]
            return jsonify(state_dict), 202

    @bp.get(base + '/api/shortcut/jobs/<job_id>')
    def shortcut_job(job_id):
        if g.video_user and ctx.accounts.limited('shortcut-poll', g.video_user['id'], 120, 60):
            return jsonify(error='Çok fazla durum sorgusu yapıldı. Birkaç saniye sonra tekrar dene.'), 429
        with ctx.lock:
            cur = ctx.owned_job(job_id)
            if not cur or ctx.job_expired(cur):
                return jsonify(error='İşlem bulunamadı veya süresi doldu.'), 404
            client_v = int(cur.get('_client_version') or 0)
        if hasattr(ctx, 'wait_for_shortcut_job'):
            try:
                req_v = int(request.args.get('v') or 0)
            except ValueError:
                req_v = 0
            wait_t = getattr(ctx, 'SHORTCUT_INLINE_WAIT', 12.0) if max(req_v, client_v) >= 14 else None
            ctx.wait_for_shortcut_job(job_id, timeout=wait_t)
        with ctx.lock:
            job = ctx.owned_job(job_id)
            if not job or ctx.job_expired(job):
                return jsonify(error='İşlem bulunamadı veya süresi doldu.'), 404
            return jsonify(_build_shortcut_job_dict(ctx, job_id, job))

    @bp.get(base + '/api/jobs/<job_id>/archive')
    @bp.get(base + '/api/shortcut/jobs/<job_id>/archive')
    def shortcut_archive(job_id):
        with ctx.lock:
            job = ctx.owned_job(job_id)
            if not job or ctx.job_expired(job) or job['status'] != 'complete' or job.get('media_type') != 'image':
                return jsonify(error='Fotoğraflar bulunamadı veya henüz hazır değil.'), 404
            items = job.get('items') or []
            count = len(items)
            if not 1 <= count <= 20:
                return jsonify(error='Fotoğraf listesi geçersiz.'), 404
            job_dir = ctx.DATA / job_id
            download_name = f'LINKTEN-{job_id}.zip'
        if not all((job_dir / f'photo-{idx}.jpg').is_file() for idx in range(count)):
            return jsonify(error='Fotoğrafların süresi doldu.'), 404
        try:
            zip_path = prepack_photos_zip(
                job_dir, count,
                grant_acl=getattr(ctx, '_grant_nginx_access', None),
            )
            zip_size = zip_path.stat().st_size if zip_path else 0
        except OSError:
            return jsonify(error='Fotoğrafların süresi doldu.'), 404
        if not zip_path or zip_size <= 0:
            return jsonify(error='Fotoğrafların süresi doldu.'), 404
        record_uid = None
        record_snap = None
        with ctx.lock:
            job = ctx.owned_job(job_id)
            if not job or ctx.job_expired(job):
                return jsonify(error='Fotoğraflar bulunamadı veya henüz hazır değil.'), 404
            if request.method == 'GET' and g.video_user and not job.get('_history_recorded'):
                job['_history_recorded'] = True
                job.setdefault('size', zip_size)
                record_uid = g.video_user['id']
                record_snap = dict(job)
        if record_uid and record_snap is not None:
            ctx.accounts.record_download(record_uid, job_id, record_snap)
        return ctx.send_media_file(
            ctx,
            f'/_video_files/{job_id}/photos.zip',
            zip_path,
            'application/zip',
            False,
            download_name,
            cache_control='private, no-store',
        )

    @bp.get(base + '/api/jobs/<job_id>/items/<int:index>/file')
    @bp.get(base + '/api/shortcut/jobs/<job_id>/items/<int:index>/file')
    def shortcut_image(job_id, index):
        inline = request.args.get('inline') == '1'
        want_base64 = request.args.get('encoding') == 'base64'
        if want_base64 and not getattr(g, 'shortcut_request', False):
            return jsonify(error='Base64 kodlama yalnızca Kestirme isteklerinde kullanılabilir.'), 403
        with ctx.lock:
            job = ctx.owned_job(job_id)
            if not job or ctx.job_expired(job) or job['status'] != 'complete' or job.get('media_type') != 'image':
                return jsonify(error='Fotoğraf bulunamadı veya henüz hazır değil.'), 404
            if not 0 <= index < len(job.get('items', [])):
                return jsonify(error='Fotoğraf bulunamadı.'), 404
            target = ctx.DATA / job_id / ('photo-' + str(index) + '.jpg')
        if not target.is_file():
            return jsonify(error='Fotoğrafın süresi doldu.'), 404
        encoded_b64 = None
        if want_base64:
            if not _base64_sem.acquire(blocking=False):
                return jsonify(error='Çok fazla görsel işleniyor. Birkaç saniye sonra tekrar dene.'), 429
            try:
                try:
                    raw_bytes = target.read_bytes()
                except OSError:
                    return jsonify(error='Fotoğrafın süresi doldu.'), 404
                img_size = len(raw_bytes)
                encoded_b64 = base64.b64encode(raw_bytes).decode('ascii')
                raw_bytes = None
            finally:
                _base64_sem.release()
        else:
            try:
                img_size = target.stat().st_size
            except OSError:
                return jsonify(error='Fotoğrafın süresi doldu.'), 404
        if request.method == 'GET' and not inline and g.video_user:
            record_uid = None
            record_snap = None
            with ctx.lock:
                job = ctx.owned_job(job_id)
                if not job or ctx.job_expired(job):
                    return jsonify(error='Fotoğraf bulunamadı veya henüz hazır değil.'), 404
                if not job.get('_history_recorded'):
                    job['_history_recorded'] = True
                    job.setdefault('size', img_size)
                    record_uid = g.video_user['id']
                    record_snap = dict(job)
            if record_uid and record_snap is not None:
                ctx.accounts.record_download(record_uid, job_id, record_snap)
        filename = 'LINKTEN-' + str(index + 1) + '.jpg'
        if want_base64:
            # Opt-in text transport avoids native Shortcuts HTTP image coercion.
            # Keep the existing authenticated JPEG download unchanged.
            return jsonify(
                content_base64=encoded_b64,
                filename=filename,
                mime_type='image/jpeg',
            )
        return ctx.send_media_file(
            ctx,
            f'/_video_files/{job_id}/photo-{index}.jpg',
            target,
            'image/jpeg',
            inline,
            filename,
            cache_control='private, no-store',
        )

    def _finish_download_response(job_id, inline_state):
        if inline_state and hasattr(ctx, 'wait_for_shortcut_job'):
            ctx.wait_for_shortcut_job(job_id, timeout=getattr(ctx, 'SHORTCUT_INLINE_WAIT', 12.0))
            with ctx.lock:
                job = ctx.owned_job(job_id)
                if job and not ctx.job_expired(job):
                    return jsonify(ok=True, accepted='yes', **_build_shortcut_job_dict(ctx, job_id, job)), 202
        return jsonify(ok=True, accepted='yes'), 202

    @bp.post(base + '/api/shortcut/jobs/<job_id>/download')
    def shortcut_download(job_id):
        body = dict(request.get_json() or {})
        inline_state = body.pop('inline_state', None) is True
        quality = body.get('quality')
        deferred_ack = False
        error_ack = False
        start_mixed_photos = False
        with ctx.lock:
            job = ctx.owned_job(job_id)
            if not job or ctx.job_expired(job):
                return jsonify(error='İşlem bulunamadı veya süresi doldu.'), 404
            if job.get('_instant_menu') and job['status'] in ('queued', 'inspecting'):
                try:
                    short_val = parse_short_edge_choice(quality)
                except ValueError as error:
                    return jsonify(error=str(error)), 400
                job['_deferred_choice'] = True
                if short_val == 'audio':
                    job['_deferred_mode'] = 'audio'
                    job['_deferred_shortcut_short'] = 320
                    job['_deferred_watermark'] = False
                elif short_val == 'best_watermarked':
                    job['_deferred_mode'] = 'video'
                    job['_deferred_shortcut_short'] = 'best'
                    job['_deferred_watermark'] = True
                else:
                    job['_deferred_mode'] = 'video'
                    job['_deferred_shortcut_short'] = short_val
                    job['_deferred_watermark'] = False
                job['updated'] = ctx.time.time()
                ctx.state.save(job)
                deferred_ack = True
            elif job.get('_instant_menu') and job['status'] == 'error':
                error_ack = True
            else:
                try:
                    choice = resolve_shortcut_choice(job, quality, ctx.MAX_BYTES)
                except ValueError as error:
                    return jsonify(error=str(error)), 400
                if choice['kind'] == 'photos':
                    start_mixed_photos = True
                else:
                    chosen = choice['option']
                    target_entry = choice['entry']
                    body['quality'] = choice['quality']
                    body['mode'] = 'audio' if choice['kind'] == 'audio' else 'video'
                    body['watermark'] = bool(choice.get('watermark'))
                    if choice['video_index'] is not None:
                        body['video_index'] = choice['video_index']
                    if body['mode'] == 'video' and body.get('quality_feedback') is True and chosen['over_limit']:
                        sug = alternatives(target_entry, ctx.MAX_BYTES, body['quality'])
                        if choice['video_index'] is not None:
                            sug = [f"{choice['video_index']}. Video · {item}" for item in sug]
                        return jsonify(
                            ok=False,
                            accepted='no',
                            needs_quality=True,
                            status=job['status'],
                            error='Tahmini kaynak boyutu 2 GB sınırını aşıyor. Daha düşük bir kalite seç.',
                            suggested_choices=sug,
                        )
        if deferred_ack or error_ack:
            return _finish_download_response(job_id, inline_state)
        if start_mixed_photos:
            mixed_photos_resp = ctx.app.make_response(ctx.start_mixed_photos_download(job_id))
            if mixed_photos_resp.status_code == 202:
                return _finish_download_response(job_id, inline_state)
            return mixed_photos_resp
        response = ctx.app.make_response(ctx.download_job(job_id, payload=body))
        if response.status_code == 202:
            return _finish_download_response(job_id, inline_state)
        return response

    @bp.get(base + '/api/shortcut/jobs/<job_id>/file')
    def shortcut_file(job_id):
        return ctx.serve_job_file(job_id)

    ctx.app.register_blueprint(bp)
