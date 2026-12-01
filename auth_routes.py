"""Authentication, session, profile, and internal member routes for Linkten."""

import hmac
import json
import re
import time
from urllib.parse import quote

from flask import Blueprint, Response, g, jsonify, request, session

import avatar_media
import member_data


def _set_auth_cookie(ctx, token, max_age, response=None):
    """Clear Flask session, issue an auth cookie on /, and include extension token when requested."""
    session.clear()
    if response is None:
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
        path='/',
    )
    response.delete_cookie(ctx.COOKIE, path=ctx.BASE, secure=True, httponly=True, samesite='Strict')
    response.delete_cookie('video_member', path='/', secure=True, httponly=True, samesite='Strict')
    response.delete_cookie('video_member', path=ctx.BASE, secure=True, httponly=True, samesite='Strict')
    return response


def _clear_auth_cookie(ctx, response):
    """Clear Flask session and expire current/legacy auth cookies on the given response."""
    session.clear()
    for cookie_name in (ctx.COOKIE, 'video_member'):
        for cookie_path in ('/', ctx.BASE):
            response.delete_cookie(
                cookie_name,
                path=cookie_path,
                secure=True,
                httponly=True,
                samesite='Strict',
            )
    return response


def _profile_for_client(ctx, member_id):
    profile = ctx.accounts.profile(member_id)
    if profile.get('avatar_version') and not avatar_media.avatar_exists(ctx.DATA, member_id):
        profile['avatar_version'] = 0
        profile['avatar_url'] = None
    return profile


def session_payload(ctx, user):
    if not user:
        return dict(
            authenticated=False, email=None, is_vip=False,
            plan='free', subscription_status='none', google_client_id=ctx.GOOGLE_CLIENT_ID,
        )
    try:
        profile = _profile_for_client(ctx, user['id'])
    except ValueError:
        profile = None
    is_vip = bool(profile['is_vip']) if profile else bool(user.get('is_vip'))
    return dict(
        authenticated=True,
        email=user['email'],
        display_name=profile['display_name'] if profile else user.get('display_name', ''),
        is_vip=is_vip,
        plan=profile.get('plan', 'plus' if is_vip else 'free') if profile else ('plus' if is_vip else 'free'),
        subscription_status=profile.get('subscription_status', 'active') if profile else 'active',
        avatar_url=profile['avatar_url'] if profile else None,
        avatar_version=profile['avatar_version'] if profile else 0,
        preferences=profile['preferences'] if profile else None,
        google_client_id=ctx.GOOGLE_CLIENT_ID,
    )


def register_auth(ctx):
    """Register authentication, profile, account, and internal member endpoints on ctx.app."""
    base = ctx.BASE
    bp = Blueprint('auth', __name__)

    @bp.get(base + '/api/session')
    def session_info():
        response = jsonify(session_payload(ctx, getattr(g, 'video_user', None)))
        response.headers['Cache-Control'] = 'no-store'
        return response

    def _verify_google_oauth_info(payload):
        credential = payload.get('credential')
        access_token = payload.get('access_token')
        has_cred = isinstance(credential, str) and 0 < len(credential) <= 4096
        has_access = (
            isinstance(access_token, str)
            and 0 < len(access_token) <= 4096
            and all(33 <= ord(ch) <= 126 for ch in access_token)
        )
        if not has_cred and not has_access:
            return None, (jsonify(error='Geçersiz Google kimlik bilgisi.'), 400)
        if has_cred:
            try:
                req = ctx.urllib.request.Request(
                    'https://oauth2.googleapis.com/tokeninfo?id_token=' + quote(credential),
                    headers={'User-Agent': 'Linkten-OAuth/1.0'},
                )
                with ctx.urllib.request.urlopen(req, timeout=10) as resp:
                    info = json.loads(resp.read().decode('utf-8'))
            except Exception:
                return None, (jsonify(error='Google kimliği doğrulanamadı. Tekrar dene.'), 400)
            if 'iss' in info and info.get('iss') not in ('accounts.google.com', 'https://accounts.google.com'):
                return None, (jsonify(error='Google kimlik sağlayıcısı doğrulanamadı.'), 400)
        else:
            try:
                t_req = ctx.urllib.request.Request(
                    'https://oauth2.googleapis.com/tokeninfo?access_token=' + quote(access_token),
                    headers={'User-Agent': 'Linkten-OAuth/1.0'},
                )
                with ctx.urllib.request.urlopen(t_req, timeout=10) as resp:
                    t_info = json.loads(resp.read().decode('utf-8'))
                u_req = ctx.urllib.request.Request(
                    'https://openidconnect.googleapis.com/v1/userinfo',
                    headers={
                        'User-Agent': 'Linkten-OAuth/1.0',
                        'Authorization': 'Bearer ' + access_token,
                    },
                )
                with ctx.urllib.request.urlopen(u_req, timeout=10) as resp:
                    u_info = json.loads(resp.read().decode('utf-8'))
            except Exception:
                return None, (jsonify(error='Google kimliği doğrulanamadı. Tekrar dene.'), 400)
            if t_info.get('sub') and u_info.get('sub') and t_info.get('sub') != u_info.get('sub'):
                return None, (jsonify(error='Google kullanıcı kimliği doğrulanamadı.'), 400)
            info = {
                'aud': t_info.get('aud') or t_info.get('audience'),
                'sub': u_info.get('sub') or t_info.get('sub'),
                'email': u_info.get('email') or t_info.get('email'),
                'email_verified': u_info.get('email_verified', t_info.get('email_verified')),
                'name': u_info.get('name') or u_info.get('given_name') or '',
            }
        if info.get('aud') != ctx.GOOGLE_CLIENT_ID:
            return None, (jsonify(error='Google istemci kimliği eşleşmedi.'), 400)
        if str(info.get('email_verified')).lower() != 'true':
            return None, (jsonify(error='Google e-posta adresi doğrulanmamış.'), 400)
        subject = info.get('sub')
        if not isinstance(subject, str) or not subject or len(subject) > 255:
            return None, (jsonify(error='Geçersiz Google kullanıcı kimliği.'), 400)
        return info, None

    @bp.post(base + '/api/auth/google')
    def auth_google():
        payload = request.get_json() or {}
        if ctx.accounts.limited('oauth-ip', request.remote_addr or '', 20, 300):
            return jsonify(error='Çok fazla giriş denemesi. 5 dakika sonra tekrar dene.'), 429
        info, err_resp = _verify_google_oauth_info(payload)
        if err_resp is not None:
            return err_resp

        email = info.get('email')
        subject = info.get('sub')
        name = info.get('name') or info.get('given_name') or ''
        if not ctx.login_slots.acquire(blocking=False):
            return jsonify(error='Giriş servisi meşgul. Biraz sonra tekrar dene.'), 429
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
        finally:
            ctx.login_slots.release()

        ctx.accounts.logout(ctx.request_cookie_token())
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
        if purpose in ('change-email', 'delete-account'):
            if not g.video_user:
                return jsonify(error='Bu işlem için giriş yapmalısın.'), 401
            member_id = g.video_user['id']
            if purpose == 'delete-account':
                email = g.video_user['email']
            limit_key = 'change-email-code' if purpose == 'change-email' else 'delete-account-code'
            if ctx.accounts.limited(limit_key, member_id, 5, 3600):
                return jsonify(error='Çok fazla kod isteği. Bir süre sonra tekrar dene.'), 429
        try:
            code = ctx.accounts.create_email_code(email, purpose, member_id=member_id)
            ok, _reason = ctx.send_verification_email(email, code, purpose)
            if not ok:
                ctx.accounts.rollback_email_code(email, purpose, member_id=member_id)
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
        if not ctx.login_slots.acquire(blocking=False):
            return jsonify(error='Servis meşgul. Biraz sonra tekrar dene.'), 429
        try:
            ctx.accounts.reset_password(email, code, new_password)
        except ValueError as error:
            return jsonify(error=str(error)), 400
        finally:
            ctx.login_slots.release()
        return jsonify(ok=True, message='Şifren başarıyla yenilendi. Yeni şifrenle giriş yapabilirsin.')

    @bp.post(base + '/api/register')
    def register():
        if ctx.accounts.limited('register', request.remote_addr or '', 5, 3600):
            return jsonify(error='Çok fazla kayıt isteği. Daha sonra tekrar dene.'), 429
        payload = request.get_json() or {}
        code = payload.get('code')
        if not code:
            return jsonify(error='E-posta doğrulama kodu gerekli.'), 400
        if not ctx.login_slots.acquire(blocking=False):
            return jsonify(error='Kayıt servisi meşgul. Biraz sonra tekrar dene.'), 429
        try:
            member_id = ctx.accounts.create(
                payload.get('email'),
                payload.get('password'),
                approved=True,
                ip=request.remote_addr or '',
                code=code,
            )
        except ValueError as error:
            return jsonify(error=str(error)), 400
        finally:
            ctx.login_slots.release()
        remember = payload.get('remember', True)
        remember = True if not isinstance(remember, bool) else remember
        ctx.accounts.logout(ctx.request_cookie_token())
        token = ctx.accounts.issue_session(member_id, remember=remember, device=request.user_agent.string)
        max_age = ctx.COOKIE_DAYS * 86400 if remember else None
        session.clear()
        body = dict(ok=True, authenticated=True, message='Hesabın oluşturuldu ve giriş yapıldı.')
        if ctx.is_extension_request():
            body['session_token'] = token
        return _set_auth_cookie(ctx, token, max_age, response=jsonify(**body)), 201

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
            return jsonify(profile=_profile_for_client(ctx, member_id))
        payload = request.get_json() or {}
        action = payload.get('action')
        if action == 'preferences':
            if ctx.accounts.limited('preferences-update', member_id, 60, 300):
                return jsonify(error='Çok fazla tercih değişikliği. Biraz sonra tekrar dene.'), 429
            try:
                profile = ctx.accounts.update_preferences(member_id, payload)
            except ValueError as error:
                return jsonify(error=str(error)), 400
            return jsonify(ok=True, profile=profile)
        if action == 'avatar_delete':
            if ctx.accounts.limited('avatar-update', member_id, 15, 300):
                return jsonify(error='Çok fazla fotoğraf değişikliği. Biraz sonra tekrar dene.'), 429
            avatar_media.delete_avatar(ctx.DATA, member_id)
            try:
                profile = ctx.accounts.set_avatar_version(member_id, False)
            except ValueError as error:
                return jsonify(error=str(error)), 400
            return jsonify(ok=True, profile=profile)
        if ctx.accounts.limited('profile-update', member_id, 15, 300):
            return jsonify(error='Çok fazla ayar değişikliği. 5 dakika sonra tekrar dene.'), 429
        if not ctx.login_slots.acquire(blocking=False):
            return jsonify(error='Hesap servisi meşgul. Biraz sonra tekrar dene.'), 429
        try:
            profile = ctx.accounts.update_profile(member_id, ctx.request_cookie_token(), payload)
        except ValueError as error:
            return jsonify(error=str(error)), 400
        finally:
            ctx.login_slots.release()
        return jsonify(ok=True, profile=profile)

    @bp.get(base + '/api/profile/summary')
    def profile_summary():
        member_id = g.video_user['id']
        try:
            tz = int(request.args.get('tz', '-180'))
        except (TypeError, ValueError):
            tz = -180
        tz = max(-840, min(840, tz))
        try:
            summary = ctx.accounts.profile_summary(member_id, tz_offset=tz)
        except ValueError as error:
            return jsonify(error=str(error)), 400
        if summary['profile'].get('avatar_version') and not avatar_media.avatar_exists(ctx.DATA, member_id):
            summary['profile']['avatar_version'] = 0
            summary['profile']['avatar_url'] = None
        return jsonify(ok=True, **summary)

    @bp.route(base + '/api/profile/avatar', methods=['GET', 'POST', 'DELETE'])
    def profile_avatar():
        member_id = g.video_user['id']
        if request.method == 'GET':
            try:
                path = avatar_media.avatar_path(ctx.DATA, member_id)
            except ValueError:
                return jsonify(error='Profil fotoğrafı bulunamadı.'), 404
            if not path.is_file():
                return jsonify(error='Profil fotoğrafı bulunamadı.'), 404
            try:
                data = path.read_bytes()
            except OSError:
                return jsonify(error='Profil fotoğrafı bulunamadı.'), 404
            return Response(data, mimetype='image/webp')
        if ctx.accounts.limited('avatar-update', member_id, 15, 300):
            return jsonify(error='Çok fazla fotoğraf değişikliği. Biraz sonra tekrar dene.'), 429
        if request.method == 'DELETE':
            avatar_media.delete_avatar(ctx.DATA, member_id)
            try:
                profile = ctx.accounts.set_avatar_version(member_id, False)
            except ValueError as error:
                return jsonify(error=str(error)), 400
            return jsonify(ok=True, profile=profile)
        uploaded = request.files.get('avatar') or request.files.get('file')
        if not uploaded:
            return jsonify(error='Bir görsel dosyası seç.'), 400
        raw = uploaded.stream.read(avatar_media.AVATAR_MAX_BYTES + 1)
        if len(raw) > avatar_media.AVATAR_MAX_BYTES:
            return jsonify(error='Profil fotoğrafı en fazla 5 MB olabilir.'), 413
        try:
            avatar_media.save_avatar(ctx.DATA, member_id, raw, ffmpeg_dir=ctx.FFMPEG)
            profile = ctx.accounts.set_avatar_version(member_id, True)
        except ValueError as error:
            return jsonify(error=str(error)), 400
        except RuntimeError as error:
            return jsonify(error=str(error)), 503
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
        filename = 'linkten-verilerim-' + time.strftime('%Y%m%d') + '.json'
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
        oauth_verified = False
        if payload.get('credential') is not None or payload.get('access_token') is not None:
            info, err_resp = _verify_google_oauth_info(payload)
            if err_resp is not None:
                return err_resp
            if not ctx.accounts.verify_oauth_member(member_id, 'google', info.get('sub')):
                return jsonify(error='Google kimliği mevcut hesapla eşleşmiyor.'), 403
            oauth_verified = True
        if not ctx.login_slots.acquire(blocking=False):
            return jsonify(error='Servis meşgul. Biraz sonra tekrar dene.'), 429
        try:
            ctx.accounts.delete_self(
                member_id,
                payload.get('password'),
                code=payload.get('code'),
                oauth_verified=oauth_verified,
            )
        except ValueError as error:
            return jsonify(error=str(error)), 400
        finally:
            ctx.login_slots.release()
        avatar_media.delete_avatar(ctx.DATA, member_id)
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
            ctx.accounts.manage(payload.get('id'), payload.get('action'))
            if payload.get('action') == 'delete':
                avatar_media.delete_avatar(ctx.DATA, payload['id'])
            if payload.get('action') in ('revoke', 'delete'):
                ctx.invalidate_member_jobs(payload['id'], payload['action'] == 'delete')
        except ValueError as error:
            return jsonify(error=str(error)), 400
        return jsonify(ok=True)

    ctx.app.register_blueprint(bp)
