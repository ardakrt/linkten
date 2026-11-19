"""Apple Shortcuts API key, job orchestration, and item delivery routes for Akış."""

import base64

from flask import Blueprint, g, jsonify, request, send_file

from akis.shortcut_details import alternatives, quality_options, resolve_quality, stage_details


def register_shortcuts(ctx):
    """Register shortcut API key and Shortcuts-compatible job endpoints on ctx.app."""
    base = ctx.BASE
    bp = Blueprint('shortcuts', __name__)

    @bp.route(base + '/api/shortcut-key', methods=['GET', 'POST'])
    def shortcut_key():
        member_id = g.video_user['id']
        if request.method == 'GET':
            return jsonify(ctx.accounts.shortcut_status(member_id))
        action = request.get_json().get('action')
        if action not in ('create', 'revoke'):
            return jsonify(error='Geçerli bir kestirme işlemi seç.'), 400
        if ctx.accounts.limited('shortcut-key', member_id, 10, 300):
            return jsonify(error='Çok fazla değişiklik. 5 dakika sonra tekrar dene.'), 429
        if action == 'revoke':
            ctx.accounts.revoke_shortcut(member_id)
            return jsonify(ok=True, enabled=False)
        token = ctx.accounts.rotate_shortcut(member_id)
        return jsonify(ok=True, enabled=True, token=token)

    @bp.post(base + '/api/shortcut/inspect')
    def shortcut_inspect():
        body = dict(request.get_json())
        # Explicit opt-in keeps older shortcuts on automatic best quality.
        body.update(quality=None if body.get('select_quality') is True else 'best', mode='video')
        return ctx.enqueue_inspection(body)

    @bp.get(base + '/api/shortcut/jobs/<job_id>')
    def shortcut_job(job_id):
        with ctx.lock:
            job = ctx.owned_job(job_id)
            if not job or ctx.job_expired(job):
                return jsonify(error='İşlem bulunamadı veya süresi doldu.'), 404
            choices = [
                str(q) + 'p'
                for q in sorted((q for q in job.get('qualities', []) if type(q) is int), reverse=True)
            ]
            if job.get('quality_labels'):
                choices = sorted(job['quality_labels'], key=lambda label: int(label[:-1]), reverse=True)
            if job['status'] == 'ready':
                choices = ['En yüksek kalite'] + choices
            options = quality_options(job, ctx.MAX_BYTES)
            stage_key, stage_message = stage_details(job)
            recovery = []
            if job['status'] == 'error' and not job.get('_action') and job.get('manual_retries', 0) < 2:
                if job.get('error_kind') == 'transient':
                    recovery = ['Tekrar dene']
                elif job.get('error_kind') == 'size_limit':
                    recovery = alternatives(job, ctx.MAX_BYTES, job.get('quality'))
            if recovery:
                recovery.append('Vazgeç')
            return jsonify(
                id=job_id,
                status=job['status'],
                title=job.get('title', ''),
                choices=choices,
                progress=job.get('progress', 0),
                error=job.get('error', ''),
                menu_choices=[o['display'] for o in options],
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
                media_type=job.get('media_type', 'video'),
                items=job.get('items', []),
                image_count=job.get('image_count', 0),
            )

    @bp.get(base + '/api/jobs/<job_id>/items/<int:index>/file')
    @bp.get(base + '/api/shortcut/jobs/<job_id>/items/<int:index>/file')
    def shortcut_image(job_id, index):
        with ctx.lock:
            job = ctx.owned_job(job_id)
            if not job or ctx.job_expired(job) or job['status'] != 'complete' or job.get('media_type') != 'image':
                return jsonify(error='Fotoğraf bulunamadı veya henüz hazır değil.'), 404
            if not 0 <= index < len(job.get('items', [])):
                return jsonify(error='Fotoğraf bulunamadı.'), 404
            target = ctx.DATA / job_id / ('photo-' + str(index) + '.jpg')
            if not target.is_file():
                return jsonify(error='Fotoğrafın süresi doldu.'), 404
            inline = request.args.get('inline') == '1'
            if request.method == 'GET' and not inline and g.video_user:
                ctx.accounts.record_download(g.video_user['id'], job_id, job)
            if request.args.get('encoding') == 'base64':
                # Opt-in text transport avoids native Shortcuts HTTP image coercion.
                # Keep the existing authenticated JPEG download unchanged.
                return jsonify(
                    content_base64=base64.b64encode(target.read_bytes()).decode('ascii'),
                    filename='AKIS-' + str(index + 1) + '.jpg',
                    mime_type='image/jpeg',
                )
            filename = 'AKIS-' + str(index + 1) + '.jpg'
            return ctx.send_media_file(
                ctx,
                f'/_video_files/{job_id}/photo-{index}.jpg',
                target,
                'image/jpeg',
                inline,
                filename,
                cache_control='private, no-store',
            )

    @bp.post(base + '/api/shortcut/jobs/<job_id>/download')
    def shortcut_download(job_id):
        body = dict(request.get_json())
        quality = body.get('quality')
        with ctx.lock:
            job = ctx.owned_job(job_id)
            if not job or ctx.job_expired(job):
                return jsonify(error='İşlem bulunamadı veya süresi doldu.'), 404
            try:
                body['quality'] = resolve_quality(job, quality, ctx.MAX_BYTES)
            except ValueError as error:
                return jsonify(error=str(error)), 400
            chosen = next(o for o in quality_options(job, ctx.MAX_BYTES) if o['value'] == body['quality'])
            if body.get('quality_feedback') is True and chosen['over_limit']:
                return jsonify(
                    ok=False,
                    accepted='no',
                    needs_quality=True,
                    error='Tahmini kaynak boyutu 2 GB sınırını aşıyor. Daha düşük bir kalite seç.',
                    suggested_choices=alternatives(job, ctx.MAX_BYTES, body['quality']),
                )
        body['mode'] = 'video'
        response = ctx.app.make_response(ctx.download_job(job_id, payload=body))
        if response.status_code == 202:
            return jsonify(ok=True, accepted='yes'), 202
        return response

    @bp.get(base + '/api/shortcut/jobs/<job_id>/file')
    def shortcut_file(job_id):
        return ctx.serve_job_file(job_id)

    @bp.get(base + '/static/ios/AKIS-v13.shortcut')
    def shortcut_template_download():
        """Serve the staged shortcut file or fall back to the bundled signed shortcut."""
        staged = ctx.ROOT / 'static' / 'ios' / 'AKIS-v13.shortcut'
        if staged.is_file():
            return send_file(staged, as_attachment=True, download_name='AKIS-v13.shortcut')
        bundled = ctx.ROOT / 'ios-shortcut' / 'AKIŞ ile İndir.shortcut'
        if bundled.is_file():
            return send_file(bundled, as_attachment=True, download_name='AKIS-v13.shortcut')
        return jsonify(error='Kestirme dosyası bulunamadı.'), 404

    ctx.app.register_blueprint(bp)
