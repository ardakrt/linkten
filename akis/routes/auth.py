"""Authentication, session, profile, and internal member routes for Akış."""

import hmac
import json
import re
import time
from urllib.parse import quote

from flask import Blueprint, Response, g, jsonify, request, session

from akis import member_data


def _set_auth_cookie(ctx, token, max_age):
    """Clear Flask session, issue an auth cookie, and include extension token when requested."""
    session.clear()
    body = dict(ok=True)
    if ctx.is_extension_request():
        body['session_token'] = token
    response = jsonify(**body)
    response.set_cookie(
        ctx.COOKIE,
        token,
        max_age=max_age,
        secure=True,
        httponly=True,
        samesite='Strict',
        path=ctx.BASE,
    )
    return response


def _clear_auth_cookie(ctx, response):
    """Clear Flask session and expire the auth cookie on the given response."""
    session.clear()
    response.delete_cookie(
        ctx.COOKIE,
        path=ctx.BASE,
        secure=True,
        httponly=True,
        samesite='Strict',
    )
    return response


def register_auth(ctx):
    """Register authentication, profile, account, and internal member endpoints on ctx.app."""
    base = ctx.BASE
    bp = Blueprint('auth', __name__)

    @bp.get(base + '/api/session')
    def session_info():
        user = getattr(g, 'video_user', None)
        return jsonify(
            authenticated=bool(user),
            email=user['email'] if user else None,
            google_client_id=ctx.GOOGLE_CLIENT_ID,
        )

    @bp.post(base + '/api/auth/google')
    def auth_google():
        payload = request.get_json() or {}
        credential = payload.get('credential')
        if not credential or not isinstance(credential, str) or len(credential) > 4096:
            return jsonify(error='Geçersiz Google kimlik bilgisi.'), 400
        if ctx.accounts.limited('oauth-ip', request.remote_addr or '', 20, 300):
            return jsonify(error='Çok fazla giriş denemesi. 5 dakika sonra tekrar dene.'), 429
        try:
            req = ctx.urllib.request.Request(
                'https://oauth2.googleapis.com/tokeninfo?id_token=' + quote(credential),
                headers={'User-Agent': 'Akis-OAuth/1.0'},
            )
            with ctx.urllib.request.urlopen(req, timeout=10) as resp:
                info = json.loads(resp.read().decode('utf-8'))
        except Exception:
            return jsonify(error='Google kimliği doğrulanamadı. Tekrar dene.'), 400

        if info.get('aud') != ctx.GOOGLE_CLIENT_ID:
            return jsonify(error='Google istemci kimliği eşleşmedi.'), 400
        if str(info.get('email_verified')).lower() != 'true':
            return jsonify(error='Google e-posta adresi doğrulanmamış.'), 400

        email = info.get('email')
        subject = info.get('sub')
        if not isinstance(subject, str) or not subject or len(subject) > 255:
            return jsonify(error='Geçersiz Google kullanıcı kimliği.'), 400
        name = info.get('name') or info.get('given_name') or ''
        try:
            token = ctx.accounts.login_oauth(
                email=email,
                subject=subject,
                display_name=name,
                remember=True,
                device=request.user_agent.string,
                ip=request.remote_addr or '',
            )
        except (ValueError, PermissionError) as error:
            return jsonify(error=str(error)), 400

        return _set_auth_cookie(ctx, token, ctx.COOKIE_DAYS * 86400)

    @bp.post(base + '/api/login')
    def login():
        payload = request.get_json()
        if ctx.accounts.limited('login-ip', request.remote_addr or '', 20, 300):
            return jsonify(error='Çok fazla giriş denemesi. 5 dakika sonra tekrar dene.'), 429
        try:
            email = ctx.email_address(payload.get('email'))
            identity = (request.remote_addr or '') + '|' + email
            if ctx.accounts.limited('login-pair', identity, 10, 300):
                return jsonify(error='Çok fazla giriş denemesi. 5 dakika sonra tekrar dene.'), 429
            if not isinstance(payload.get('remember', False), bool):
                raise ValueError('Geçersiz giriş tercihi.')
            if not ctx.login_slots.acquire(blocking=False):
                return jsonify(error='Giriş servisi meşgul. Biraz sonra tekrar dene.'), 429
            try:
                token = ctx.accounts.login(
                    email,
                    payload.get('password'),
                    payload.get('remember', False),
                    request.user_agent.string,
                )
            finally:
                ctx.login_slots.release()
            ctx.accounts.clear_limit('login-pair', identity)
        except ValueError as error:
            return jsonify(error=str(error)), 401
        except PermissionError as error:
            return jsonify(error=str(error)), 403
        ctx.accounts.logout(ctx.request_cookie_token())
        max_age = ctx.COOKIE_DAYS * 86400 if payload.get('remember') else None
        return _set_auth_cookie(ctx, token, max_age)

    @bp.post(base + '/api/auth/send-code')
    def send_code():
        if ctx.accounts.limited('send-code-ip', request.remote_addr or '', 15, 3600):
            return jsonify(error='Çok fazla kod isteği gönderildi. Lütfen biraz sonra tekrar dene.'), 429
        payload = request.get_json() or {}
        email = payload.get('email', '')
        purpose = payload.get('purpose', 'register')
        member_id = None
        if purpose == 'change-email':
            if not g.video_user:
                return jsonify(error='E-posta değiştirmek için giriş yap.'), 401
            member_id = g.video_user['id']
            if ctx.accounts.limited('change-email-code', member_id, 5, 3600):
                return jsonify(error='Çok fazla kod isteği. Bir süre sonra tekrar dene.'), 429
        try:
            code = ctx.accounts.create_email_code(email, purpose, member_id=member_id)
            ok, _reason = ctx.send_verification_email(email, code, purpose)
            if not ok:
                return jsonify(error='E-posta gönderilemedi. Lütfen sistem yöneticisi ile iletişime geç.'), 500
        except ValueError as error:
            return jsonify(error=str(error)), 400
        return jsonify(ok=True, message='Doğrulama kodu e-posta adresine gönderildi.')

    @bp.post(base + '/api/auth/reset-password')
    def reset_password():
        if ctx.accounts.limited('reset-password-ip', request.remote_addr or '', 10, 3600):
            return jsonify(error='Çok fazla deneme yapıldı. Daha sonra tekrar dene.'), 429
        payload = request.get_json() or {}
        email = payload.get('email')
        code = payload.get('code')
        new_password = payload.get('new_password')
        if not email or not code or not new_password:
            return jsonify(error='Tüm alanları doldurmalısın.'), 400
        try:
            ctx.accounts.reset_password(email, code, new_password)
        except ValueError as error:
            return jsonify(error=str(error)), 400
        return jsonify(ok=True, message='Şifren başarıyla yenilendi. Yeni şifrenle giriş yapabilirsin.')

    @bp.post(base + '/api/register')
    def register():
        if ctx.accounts.limited('register', request.remote_addr or '', 5, 3600):
            return jsonify(error='Çok fazla kayıt isteği. Daha sonra tekrar dene.'), 429
        payload = request.get_json() or {}
        code = payload.get('code')
        if not code:
            return jsonify(error='E-posta doğrulama kodu gerekli.'), 400
        try:
            ctx.accounts.create(
                payload.get('email'),
                payload.get('password'),
                approved=True,
                ip=request.remote_addr or '',
                code=code,
            )
        except ValueError as error:
            return jsonify(error=str(error)), 400
        return jsonify(ok=True, message='Hesabın başarıyla oluşturuldu ve doğrulandı. Şimdi giriş yapabilirsin.'), 201

    @bp.post(base + '/api/logout')
    def logout():
        ctx.accounts.logout(ctx.request_cookie_token())
        return _clear_auth_cookie(ctx, jsonify(ok=True))

    @bp.get(base + '/api/sessions')
    def sessions():
        return jsonify(items=ctx.accounts.sessions(g.video_user['id'], ctx.request_cookie_token()))

    @bp.route(base + '/api/profile', methods=['GET', 'POST'])
    def profile_settings():
        member_id = g.video_user['id']
        if request.method == 'GET':
            return jsonify(profile=ctx.accounts.profile(member_id))
        if ctx.accounts.limited('profile-update', member_id, 15, 300):
            return jsonify(error='Çok fazla ayar değişikliği. 5 dakika sonra tekrar dene.'), 429
        if not ctx.login_slots.acquire(blocking=False):
            return jsonify(error='Hesap servisi meşgul. Biraz sonra tekrar dene.'), 429
        try:
            profile = ctx.accounts.update_profile(member_id, ctx.request_cookie_token(), request.get_json())
        except ValueError as error:
            return jsonify(error=str(error)), 400
        finally:
            ctx.login_slots.release()
        return jsonify(ok=True, profile=profile)

    @bp.post(base + '/api/sessions/revoke')
    def revoke_session():
        selected = request.get_json().get('id')
        if selected != 'all' and (not isinstance(selected, str) or not re.fullmatch('[a-f0-9]{64}', selected)):
            return jsonify(error='Geçerli bir oturum seç.'), 400
        current = ctx.accounts.digest(ctx.request_cookie_token())
        ctx.accounts.revoke_session(g.video_user['id'], None if selected == 'all' else selected)
        logged_out = selected in ('all', current)
        response = jsonify(ok=True, logged_out=logged_out)
        if logged_out:
            _clear_auth_cookie(ctx, response)
        return response

    @bp.get(base + '/api/account/export')
    def account_export():
        member_id = g.video_user['id']
        if ctx.accounts.limited('account-export', member_id, 10, 3600):
            return jsonify(error='Çok fazla veri indirme isteği. Bir süre sonra tekrar dene.'), 429
        payload = member_data.export_json(ctx.accounts, member_id)
        filename = 'akis-verilerim-' + time.strftime('%Y%m%d') + '.json'
        return Response(
            payload,
            mimetype='application/json',
            headers={'Content-Disposition': 'attachment; filename="' + filename + '"'},
        )

    @bp.post(base + '/api/account/delete')
    def account_delete():
        member_id = g.video_user['id']
        if ctx.accounts.limited('account-delete', member_id, 5, 3600):
            return jsonify(error='Çok fazla silme denemesi. Bir süre sonra tekrar dene.'), 429
        payload = request.get_json() or {}
        if str(payload.get('confirm', '')).strip().upper() != 'SIL':
            return jsonify(error='Silmek için onay alanına SIL yazmalısın.'), 400
        try:
            ctx.accounts.delete_self(member_id, payload.get('password'))
        except ValueError as error:
            return jsonify(error=str(error)), 400
        with ctx.lock:
            ctx.invalidate_member_jobs(member_id, True)
        return _clear_auth_cookie(ctx, jsonify(ok=True))

    @bp.route('/internal/video-members', methods=['GET', 'POST'])
    def manage_members():
        # This path is not published by Nginx. Dashboard additionally authenticates its administrator.
        supplied = request.headers.get('X-Members-Key', '')
        if (
            request.remote_addr not in ('127.0.0.1', '::1')
            or not ctx.MEMBERS_ADMIN_KEY
            or not hmac.compare_digest(supplied, ctx.MEMBERS_ADMIN_KEY)
        ):
            return jsonify(error='Yetkisiz işlem.'), 403
        if request.method == 'GET':
            return jsonify(members=ctx.accounts.listing())
        payload = request.get_json()
        try:
            if payload.get('action') == 'create':
                member_id = ctx.accounts.create(payload.get('email'), payload.get('password'), approved=True)
                return jsonify(ok=True, id=member_id), 201
            with ctx.lock:
                ctx.accounts.manage(payload.get('id'), payload.get('action'))
                if payload.get('action') in ('revoke', 'delete'):
                    ctx.invalidate_member_jobs(payload['id'], payload['action'] == 'delete')
        except ValueError as error:
            return jsonify(error=str(error)), 400
        return jsonify(ok=True)

    ctx.app.register_blueprint(bp)
