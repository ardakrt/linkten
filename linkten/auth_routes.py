"""Authentication, session, profile, and internal member routes for Linkten."""

import base64
import hashlib
import hmac
import json
import re
import threading
import time
from urllib.parse import quote

from flask import Blueprint, Response, g, jsonify, request, session

from . import avatar_media
from . import i18n
from . import mailer as mailer_mod
from . import maintenance as maintenance_mod
from . import member_data
from . import seo
from . import totp
from .accounts import client_ip_bucket, parse_ban_duration

_RESET_CODE_GENERIC_MSG = 'Eğer bu adrese ait aktif bir hesap varsa doğrulama kodu gönderildi.'
_RESET_LINK_GENERIC_MSG = 'Eğer bu adrese ait aktif bir hesap varsa şifre sıfırlama bağlantısı gönderildi.'
_SEND_CODE_GLOBAL_LIMIT = 100
_SEND_CODE_GLOBAL_WINDOW = 3600


def _set_auth_cookie(ctx, token, max_age, response=None):
    """Clear Flask session, issue an auth cookie on /, and include extension token when requested."""
    session.clear()
    g.auth_cookie_mutated = True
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
    response.delete_cookie('video_member', path='/', secure=True, httponly=True, samesite='Strict')
    return response


def _clear_auth_cookie(ctx, response):
    """Clear Flask session and expire current/legacy auth cookies on the given response."""
    session.clear()
    g.auth_cookie_mutated = True
    g.video_user = None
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


def _dispatch_ban_email(ctx, target_email, **kwargs):
    """Send ban/unban email on a daemon thread with a brief join so slow SMTP never blocks workers."""
    sender = getattr(ctx, 'send_ban_email', None)
    if not callable(sender) or not target_email:
        return False
    mail_lang = kwargs.pop('lang', None) or i18n.get_request_lang()
    result = {'done': False, 'ok': False}

    def _run():
        try:
            ok, _ = sender(target_email, lang=mail_lang, **kwargs)
            result['ok'] = bool(ok)
        except Exception:
            if getattr(ctx, 'app', None) is not None:
                ctx.app.logger.exception('Ban notification email failed')
            result['ok'] = False
        finally:
            result['done'] = True

    worker = threading.Thread(target=_run, daemon=True, name='akis-ban-mail')
    worker.start()
    worker.join(timeout=0.15)
    return result['ok'] if result['done'] else True


def _profile_for_client(ctx, member_id):
    profile = ctx.accounts.profile(member_id)
    if profile.get('avatar_version') and not avatar_media.avatar_exists(ctx.DATA, member_id):
        profile['avatar_version'] = 0
        profile['avatar_url'] = None
    if profile.get('cover_version') and not avatar_media.cover_exists(ctx.DATA, member_id):
        profile['cover_version'] = 0
        profile['cover_url'] = None
    return profile


def _2fa_secret_bytes(ctx):
    raw = getattr(ctx.app, 'secret_key', '') or ''
    raw_bytes = raw.encode('utf-8') if isinstance(raw, str) else bytes(raw)
    return hashlib.sha256(b'linkten-2fa-v1:' + raw_bytes).digest()


def _member_2fa_state_tag(ctx, member_id):
    fn = getattr(ctx.accounts, 'twofa_state_material', None)
    if not callable(fn):
        return ''
    material = fn(member_id)
    if not material:
        return None
    return hmac.new(_2fa_secret_bytes(ctx), str(material).encode('utf-8'), hashlib.sha256).hexdigest()[:16]


def _sign_2fa_challenge(ctx, member_id, email, remember, *, ip='', need_email=False, need_totp=False, oauth_google_sub=''):
    state_tag = _member_2fa_state_tag(ctx, member_id)
    jti, exp = ctx.accounts.create_2fa_challenge(
        member_id,
        email,
        remember,
        ip=ip,
        need_email=need_email,
        need_totp=need_totp,
        oauth_google_sub=oauth_google_sub,
    )
    payload = {
        'jti': jti,
        'mid': member_id,
        'em': email,
        'rem': bool(remember),
        'ip': str(ip or '').strip()[:64],
        'ne': bool(need_email),
        'nt': bool(need_totp),
        'st': state_tag or '',
        'exp': int(exp),
    }
    if oauth_google_sub:
        payload['gs'] = str(oauth_google_sub)[:255]
    body = base64.urlsafe_b64encode(json.dumps(payload, separators=(',', ':')).encode('utf-8')).decode('ascii').rstrip('=')
    sig = base64.urlsafe_b64encode(hmac.new(_2fa_secret_bytes(ctx), body.encode('ascii'), hashlib.sha256).digest()).decode('ascii').rstrip('=')
    return f'{body}.{sig}'


def _verify_2fa_challenge(ctx, token, current_ip=''):
    if not isinstance(token, str) or len(token) > 1024 or '.' not in token:
        raise ValueError('Doğrulama oturumu geçersiz veya süresi doldu. Lütfen yeniden giriş yap.')
    body, sig = token.split('.', 1)
    expected = base64.urlsafe_b64encode(
        hmac.new(_2fa_secret_bytes(ctx), body.encode('ascii'), hashlib.sha256).digest()
    ).decode('ascii').rstrip('=')
    if not hmac.compare_digest(sig, expected):
        raise ValueError('Doğrulama oturumu geçersiz veya süresi doldu. Lütfen yeniden giriş yap.')
    try:
        padded = body + '=' * (-len(body) % 4)
        data = json.loads(base64.urlsafe_b64decode(padded.encode('ascii')).decode('utf-8'))
        jti = str(data.get('jti') or '')
        member_id = str(data['mid'])
        email = ctx.email_address(data['em'])
        remember = bool(data.get('rem', False))
        token_ip = str(data.get('ip') or '').strip()[:64]
        need_email = bool(data.get('ne', False))
        need_totp = bool(data.get('nt', False))
        token_st = str(data.get('st') or '')
        oauth_google_sub = str(data.get('gs') or '')
        exp = int(data['exp'])
    except Exception:
        raise ValueError('Doğrulama oturumu geçersiz veya süresi doldu. Lütfen yeniden giriş yap.')
    if not re.fullmatch(r'[a-f0-9]{32}', jti) or not re.fullmatch(r'[a-f0-9]{32}', member_id) or exp < int(time.time()) or len(oauth_google_sub) > 255:
        raise ValueError('Doğrulama oturumunun süresi doldu. Lütfen yeniden giriş yap.')
    cur_st = _member_2fa_state_tag(ctx, member_id)
    if cur_st is None or (cur_st != '' and not hmac.compare_digest(token_st, cur_st)):
        raise ValueError('Doğrulama oturumu geçersiz veya süresi doldu. Lütfen yeniden giriş yap.')
    live = ctx.accounts.inspect_2fa_challenge(jti, member_id)
    clean_cur_ip = str(current_ip or '').strip()[:64]
    if token_ip and clean_cur_ip and token_ip != clean_cur_ip:
        raise ValueError('Giriş yaptığın IP adresi değişti. Güvenlik için yeniden giriş yap.')
    eff_need_email = bool(live['need_email'])
    eff_need_totp = bool(live['need_totp']) or bool(need_totp)
    if not eff_need_email and not eff_need_totp:
        raise ValueError('Doğrulama oturumu geçersiz. Lütfen yeniden giriş yap.')
    return dict(
        jti=jti,
        member_id=member_id,
        email=email,
        remember=remember,
        ip=token_ip,
        need_email=eff_need_email,
        need_totp=eff_need_totp,
        oauth_google_sub=live.get('oauth_google_sub') or oauth_google_sub,
    )


def _mask_email(email):
    local, _, domain = str(email or '').partition('@')
    if not domain:
        return email
    prefix = local[:2] if len(local) > 2 else local[:1]
    return f'{prefix}***@{domain}'


def _begin_2fa_challenge(ctx, challenge):
    email = challenge['email']
    member_id = challenge['member_id']
    client_ip = str(challenge.get('ip') or '').strip()[:64]
    need_email = bool(challenge.get('need_email'))
    need_totp = bool(challenge.get('need_totp'))
    masked = _mask_email(email)
    wait_sec = 0
    if need_email:
        if ctx.accounts.hourly_budget_used('send-code-global', 'global', _SEND_CODE_GLOBAL_WINDOW) >= _SEND_CODE_GLOBAL_LIMIT:
            return jsonify(error='Çok fazla kod isteği gönderildi. Lütfen biraz sonra tekrar dene.'), 429
        try:
            code = ctx.accounts.create_email_code(email, 'login-ip', member_id=member_id)
        except ValueError as err:
            wait_sec = ctx.accounts.pending_email_code_wait(email, 'login-ip', member_id=member_id)
            if not wait_sec:
                return jsonify(error=str(err)), 429
        else:
            if ctx.accounts.limited('send-code-global', 'global', _SEND_CODE_GLOBAL_LIMIT, _SEND_CODE_GLOBAL_WINDOW):
                ctx.accounts.rollback_email_code(email, 'login-ip', member_id=member_id)
                return jsonify(error='Çok fazla kod isteği gönderildi. Lütfen biraz sonra tekrar dene.'), 429
            ok, _reason = ctx.send_verification_email(email, code, 'login-ip', ip_address=client_ip)
            if not ok:
                ctx.accounts.rollback_email_code(email, 'login-ip', member_id=member_id)
                return jsonify(error='Doğrulama kodu e-postaya gönderilemedi. Lütfen daha sonra tekrar dene.'), 500
    token = _sign_2fa_challenge(
        ctx, member_id, email, challenge.get('remember', False),
        ip=client_ip, need_email=need_email, need_totp=need_totp,
        oauth_google_sub=challenge.get('oauth_google_sub', ''),
    )
    step = 'email' if need_email else 'totp'
    if need_email:
        msg = (
            f'Yeni IP doğrulama kodu {masked} adresine yakın zamanda gönderildi. Mevcut kodu gir veya {wait_sec} sn sonra yeniden iste.'
            if wait_sec else
            f'Farklı bir IP adresinden giriş algılandı. {masked} adresine gönderilen 6 haneli kodu gir.'
        )
    else:
        msg = 'Authenticator uygulamasındaki 6 haneli doğrulama kodunu gir.'
    return jsonify(
        ok=True,
        authenticated=False,
        requires_2fa=True,
        step=step,
        need_email=need_email,
        need_totp=need_totp,
        challenge_token=token,
        masked_email=masked,
        retry_after=wait_sec,
        message=msg,
    )


def _client_type_for_request(ctx):
    if ctx.is_extension_request():
        return 'extension'
    ua = (request.user_agent.string or '').lower()
    if 'linktendesktop' in ua or request.headers.get('X-Linkten-Desktop'):
        return 'desktop'
    return 'web'


def _maybe_send_security_alert(
    ctx,
    member_id,
    kind,
    title,
    description,
    ip_address='',
    *,
    extra_emails=(),
    force_emails=(),
):
    fn = getattr(ctx, 'send_security_alert_email', None)
    if not callable(fn):
        return
    try:
        prefs = ctx.accounts.notification_prefs(member_id)
        if not prefs:
            return
        allowed = True
        if kind == 'change' and not prefs.get('notify_security_changes', True):
            allowed = False
        if kind == 'login' and not prefs.get('notify_new_login', False):
            allowed = False
        recipients = []
        seen = set()

        def _add(addr):
            clean = str(addr or '').strip()
            low = clean.lower()
            if clean and low not in seen:
                seen.add(low)
                recipients.append(clean)

        if allowed:
            _add(prefs.get('email'))
            for addr in extra_emails or ():
                _add(addr)
        for addr in force_emails or ():
            _add(addr)
        if not recipients:
            return
        if not force_emails:
            if kind == 'login' and ctx.accounts.limited('sec-alert-login', member_id, 5, 3600):
                return
            if ctx.accounts.limited('sec-alert-global', 'global', 200, 3600):
                return
        mail_lang = i18n.normalize_lang(prefs.get('lang')) or i18n.get_request_lang()
        translated_title = i18n.translate_backend_text(title, mail_lang)
        translated_desc = i18n.translate_backend_text(description, mail_lang)
    except Exception:
        return

    def _run():
        for to_email in recipients:
            try:
                fn(to_email, translated_title, translated_desc, ip_address=ip_address, lang=mail_lang)
            except Exception:
                if getattr(ctx, 'app', None) is not None:
                    ctx.app.logger.exception('Security alert email failed')

    threading.Thread(target=_run, daemon=True, name='akis-sec-mail').start()


def session_payload(ctx, user):
    active_lang = i18n.get_request_lang()
    maint = maintenance_mod.read_state(ctx.DATA)
    maint_enabled = bool(maint.get('enabled'))
    if not user:
        payload = dict(
            authenticated=False, email=None, is_vip=False,
            plan='free', subscription_status='none', two_factor_enabled=False, google_client_id=ctx.GOOGLE_CLIENT_ID,
            lang=active_lang,
            lang_preference=i18n.normalize_lang_choice(request.cookies.get(i18n.LANG_COOKIE)),
            supported_languages=i18n.supported_languages(),
            maintenance=maint_enabled,
        )
        if maint_enabled:
            payload['maintenance_eta'] = maint.get('eta', '')
        return payload
    try:
        profile = _profile_for_client(ctx, user['id'])
    except ValueError:
        profile = None
    is_vip = bool(profile['is_vip']) if profile else bool(user.get('is_vip'))
    payload = dict(
        authenticated=True,
        email=user['email'],
        display_name=profile['display_name'] if profile else user.get('display_name', ''),
        is_vip=is_vip,
        plan=profile.get('plan', 'plus' if is_vip else 'free') if profile else ('plus' if is_vip else 'free'),
        subscription_status=profile.get('subscription_status', 'active') if profile else 'active',
        two_factor_enabled=bool(profile.get('two_factor_enabled')) if profile else bool(user.get('two_factor_enabled')),
        avatar_url=profile['avatar_url'] if profile else None,
        avatar_version=profile['avatar_version'] if profile else 0,
        preferences=profile['preferences'] if profile else None,
        lang=active_lang,
        lang_preference=(profile.get('preferences') or {}).get('lang', 'auto') if profile else 'auto',
        supported_languages=i18n.supported_languages(),
        google_client_id=ctx.GOOGLE_CLIENT_ID,
        maintenance=maint_enabled,
    )
    if maint_enabled:
        payload['maintenance_eta'] = maint.get('eta', '')
    if user.get('is_admin'):
        payload['is_admin'] = True
    return payload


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
        if not ctx.GOOGLE_CLIENT_ID:
            return None, (jsonify(error='Google ile giriş şu an yapılandırılmamış.'), 503)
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
            if info.get('iss') not in ('accounts.google.com', 'https://accounts.google.com'):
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
        if ctx.accounts.limited('oauth-ip', client_ip_bucket(request.remote_addr or ''), 20, 300):
            return jsonify(error='Çok fazla giriş denemesi. 5 dakika sonra tekrar dene.'), 429
        info, err_resp = _verify_google_oauth_info(payload)
        if err_resp is not None:
            return err_resp

        email = info.get('email')
        subject = info.get('sub')
        name = info.get('name') or info.get('given_name') or ''
        client_ip = request.remote_addr or ''
        client_type = _client_type_for_request(ctx)
        if not ctx.login_slots.acquire(timeout=1.5):
            return jsonify(error='Giriş servisi meşgul. Biraz sonra tekrar dene.'), 429
        try:
            result = ctx.accounts.login_oauth(
                email=email,
                subject=subject,
                display_name=name,
                remember=True,
                device=request.user_agent.string,
                ip=client_ip,
                defer_2fa=True,
                client_type=client_type,
            )
        except ValueError as error:
            return jsonify(error=str(error)), 400
        except PermissionError as error:
            return jsonify(error=str(error)), 403
        finally:
            ctx.login_slots.release()

        if isinstance(result, dict) and result.get('requires_2fa'):
            return _begin_2fa_challenge(ctx, result)

        user_hit = ctx.accounts.authenticate(result)
        if user_hit:
            _maybe_send_security_alert(
                ctx, user_hit['id'], 'login',
                'Google ile yeni giriş yapıldı',
                'Linkten hesabına Google ile yeni bir oturum açıldı.',
                ip_address=client_ip,
            )
        ctx.accounts.logout(ctx.request_cookie_token())
        return _set_auth_cookie(ctx, result, ctx.COOKIE_DAYS * 86400)

    @bp.post(base + '/api/login')
    def login():
        payload = request.get_json()
        client_ip = request.remote_addr or ''
        ip_bucket = client_ip_bucket(client_ip)
        if ctx.accounts.limited('login-ip', ip_bucket, 20, 300):
            return jsonify(error='Çok fazla giriş denemesi. 5 dakika sonra tekrar dene.'), 429
        try:
            email = ctx.email_address(payload.get('email'))
            identity = ip_bucket + '|' + email
            if ctx.accounts.limited('login-pair', identity, 10, 300):
                return jsonify(error='Çok fazla giriş denemesi. 5 dakika sonra tekrar dene.'), 429
            if ctx.accounts.limited('login-email', email, 25, 900):
                return jsonify(error='Çok fazla giriş denemesi. 15 dakika sonra tekrar dene.'), 429
            if not isinstance(payload.get('remember', False), bool):
                raise ValueError('Geçersiz giriş tercihi.')
            client_type = _client_type_for_request(ctx)
            if not ctx.login_slots.acquire(blocking=False):
                return jsonify(error='Giriş servisi meşgul. Biraz sonra tekrar dene.'), 429
            try:
                result = ctx.accounts.login(
                    email,
                    payload.get('password'),
                    payload.get('remember', False),
                    request.user_agent.string,
                    ip=client_ip,
                    defer_2fa=True,
                    client_type=client_type,
                )
            finally:
                ctx.login_slots.release()
            ctx.accounts.clear_limit('login-pair', identity)
            ctx.accounts.clear_limit('login-email', email)
        except ValueError as error:
            return jsonify(error=str(error)), 401
        except PermissionError as error:
            return jsonify(error=str(error)), 403
        if isinstance(result, dict) and result.get('requires_2fa'):
            return _begin_2fa_challenge(ctx, result)
        user_hit = ctx.accounts.authenticate(result)
        if user_hit:
            _maybe_send_security_alert(
                ctx, user_hit['id'], 'login',
                'Hesabına yeni giriş yapıldı',
                'Linkten hesabında yeni bir oturum açıldı.',
                ip_address=client_ip,
            )
        ctx.accounts.logout(ctx.request_cookie_token())
        max_age = ctx.COOKIE_DAYS * 86400 if payload.get('remember') else None
        return _set_auth_cookie(ctx, result, max_age)

    @bp.post(base + '/api/auth/2fa/verify')
    def verify_2fa():
        payload = request.get_json() or {}
        cur_ip = request.remote_addr or ''
        if ctx.accounts.limited('twofa-verify-ip', client_ip_bucket(cur_ip), 25, 300):
            return jsonify(error='Çok fazla doğrulama denemesi. 5 dakika sonra tekrar dene.'), 429
        try:
            st = _verify_2fa_challenge(ctx, payload.get('challenge_token'), current_ip=cur_ip)
            member_id = st['member_id']
            email = st['email']
            remember = st['remember']

            def _alert_repeated_2fa_failures():
                if not ctx.accounts.limited('twofa-alert-mail', member_id, 1, 1800):
                    _maybe_send_security_alert(
                        ctx, member_id, 'change',
                        'Çok fazla başarısız 2FA denemesi',
                        'Hesabında kısa sürede çok sayıda hatalı iki aşamalı doğrulama kodu denendi. Bu işlem sana ait değilse şifreni değiştir.',
                        ip_address=cur_ip,
                    )

            if ctx.accounts.limited('twofa-verify-member', member_id, 10, 300):
                _alert_repeated_2fa_failures()
                return jsonify(error='Çok fazla doğrulama denemesi. 5 dakika sonra tekrar dene.'), 429
            if ctx.accounts.hourly_budget_used('twofa-verify-member-hr', member_id, 3600) >= 20:
                _alert_repeated_2fa_failures()
                return jsonify(error='Çok fazla doğrulama denemesi. Lütfen daha sonra tekrar dene.'), 429
            code = payload.get('code', '')
            client_type = _client_type_for_request(ctx)
            verified_new_ip = False
            reserved_attempt = ctx.accounts.reserve_2fa_challenge_attempt(st['jti'], member_id, max_attempts=5)
            if st['need_email']:
                try:
                    ctx.accounts.verify_email_code(email, code, 'login-ip', consume=True, member_id=member_id)
                except ValueError:
                    attempts = ctx.accounts.lock_2fa_challenge_if_exhausted(st['jti'], member_id, max_attempts=5)
                    hr_exceeded = ctx.accounts.limited('twofa-verify-member-hr', member_id, 20, 3600)
                    if hr_exceeded or ctx.accounts.hourly_budget_used('twofa-verify-member-hr', member_id, 3600) >= 20:
                        _alert_repeated_2fa_failures()
                    if attempts >= 5 or reserved_attempt >= 5:
                        raise ValueError('Çok fazla hatalı doğrulama denemesi yapıldı. Güvenlik için yeniden giriş yap.')
                    raise
                if st['need_totp']:
                    ctx.accounts.consume_2fa_challenge(st['jti'], member_id)
                    next_token = _sign_2fa_challenge(
                        ctx, member_id, email, remember,
                        ip=st['ip'] or cur_ip, need_email=False, need_totp=True,
                        oauth_google_sub=st.get('oauth_google_sub', ''),
                    )
                    ctx.accounts.clear_limit('twofa-verify-member', member_id)
                    return jsonify(
                        ok=True,
                        authenticated=False,
                        requires_2fa=True,
                        step='totp',
                        need_email=False,
                        need_totp=True,
                        challenge_token=next_token,
                        masked_email=_mask_email(email),
                        retry_after=0,
                        message='E-posta doğrulandı. Şimdi Authenticator uygulamasındaki 6 haneli kodu veya kurtarma kodunu gir.',
                    )
                verified_new_ip = True
            elif st['need_totp']:
                try:
                    ctx.accounts.verify_member_totp_or_recovery(member_id, code, ip=st['ip'] or cur_ip)
                except ValueError:
                    attempts = ctx.accounts.lock_2fa_challenge_if_exhausted(st['jti'], member_id, max_attempts=5)
                    hr_exceeded = ctx.accounts.limited('twofa-verify-member-hr', member_id, 20, 3600)
                    if hr_exceeded or ctx.accounts.hourly_budget_used('twofa-verify-member-hr', member_id, 3600) >= 20:
                        _alert_repeated_2fa_failures()
                    if attempts >= 5 or reserved_attempt >= 5:
                        raise ValueError('Çok fazla hatalı doğrulama denemesi yapıldı. Güvenlik için yeniden giriş yap.')
                    raise
            extra_session_kwargs = {'oauth_google_sub': st['oauth_google_sub']} if st.get('oauth_google_sub') else {}
            token = ctx.accounts.issue_session(
                member_id,
                remember=bool(remember),
                device=request.user_agent.string,
                trust_ip_addr=st['ip'] or cur_ip,
                ip=st['ip'] or cur_ip,
                client_type=client_type,
                challenge_jti=st['jti'],
                **extra_session_kwargs,
            )
            if verified_new_ip:
                ctx.accounts.record_audit(member_id, 'login-ip-verified', st['ip'] or cur_ip)
            ctx.accounts.clear_limit('twofa-verify-member', member_id)
        except PermissionError as error:
            return jsonify(error=str(error)), 403
        except ValueError as error:
            return jsonify(error=str(error)), 400
        _maybe_send_security_alert(
            ctx, member_id, 'login',
            'Yeni konumdan giriş tamamlandı' if verified_new_ip else 'Hesabına yeni giriş yapıldı',
            'Hesabına doğrulama adımı tamamlanarak yeni bir oturum açıldı.',
            ip_address=st['ip'] or cur_ip,
        )
        ctx.accounts.logout(ctx.request_cookie_token())
        max_age = ctx.COOKIE_DAYS * 86400 if remember else None
        return _set_auth_cookie(ctx, token, max_age)

    @bp.post(base + '/api/auth/2fa/resend')
    def resend_2fa():
        payload = request.get_json() or {}
        cur_ip = request.remote_addr or ''
        if ctx.accounts.limited('twofa-resend-ip', client_ip_bucket(cur_ip), 15, 3600):
            return jsonify(error='Çok fazla kod isteği. Lütfen biraz sonra tekrar dene.'), 429
        try:
            st = _verify_2fa_challenge(ctx, payload.get('challenge_token'), current_ip=cur_ip)
            if not st['need_email']:
                return jsonify(error='Bu adımda Authenticator kodu gerekiyor; e-posta kodu gönderilmez.'), 400
            member_id = st['member_id']
            email = st['email']
            if ctx.accounts.limited('twofa-resend-member', member_id, 5, 3600):
                return jsonify(error='Çok fazla kod isteği. Lütfen biraz sonra tekrar dene.'), 429
            if ctx.accounts.hourly_budget_used('send-code-global', 'global', _SEND_CODE_GLOBAL_WINDOW) >= _SEND_CODE_GLOBAL_LIMIT:
                return jsonify(error='Çok fazla kod isteği. Lütfen biraz sonra tekrar dene.'), 429
            code = ctx.accounts.create_email_code(email, 'login-ip', member_id=member_id)
            if ctx.accounts.limited('send-code-global', 'global', _SEND_CODE_GLOBAL_LIMIT, _SEND_CODE_GLOBAL_WINDOW):
                ctx.accounts.rollback_email_code(email, 'login-ip', member_id=member_id)
                return jsonify(error='Çok fazla kod isteği. Lütfen biraz sonra tekrar dene.'), 429
            ok, _reason = ctx.send_verification_email(email, code, 'login-ip', ip_address=st['ip'] or cur_ip)
            if not ok:
                ctx.accounts.rollback_email_code(email, 'login-ip', member_id=member_id)
                return jsonify(error='E-posta gönderilemedi. Lütfen daha sonra tekrar dene.'), 500
            ctx.accounts.consume_2fa_challenge(st['jti'], member_id)
        except PermissionError as error:
            return jsonify(error=str(error)), 403
        except ValueError as error:
            return jsonify(error=str(error)), 400
        new_token = _sign_2fa_challenge(
            ctx, member_id, email, st['remember'],
            ip=st['ip'] or cur_ip, need_email=True, need_totp=st['need_totp'],
            oauth_google_sub=st.get('oauth_google_sub', ''),
        )
        masked = _mask_email(email)
        return jsonify(
            ok=True,
            step='email',
            challenge_token=new_token,
            masked_email=masked,
            message=f'Yeni IP doğrulama kodu {masked} adresine gönderildi.',
        )

    @bp.post(base + '/api/security/2fa/setup')
    def security_two_factor_setup():
        if not g.video_user:
            return jsonify(error='Bu işlem için giriş yapmalısın.'), 401
        member_id = g.video_user['id']
        if ctx.accounts.limited('totp-setup', member_id, 10, 300):
            return jsonify(error='Çok fazla kurulum isteği. Biraz sonra tekrar dene.'), 429
        try:
            setup = ctx.accounts.begin_totp_setup(member_id)
        except PermissionError as error:
            return jsonify(error=str(error)), 403
        except ValueError as error:
            return jsonify(error=str(error)), 400
        return jsonify(ok=True, **setup)

    @bp.post(base + '/api/security/2fa')
    def security_two_factor():
        if not g.video_user:
            return jsonify(error='Bu işlem için giriş yapmalısın.'), 401
        payload = request.get_json() or {}
        action = str(payload.get('action') or '').strip()
        if action not in ('enable', 'disable'):
            return jsonify(error='Geçerli bir işlem seç.'), 400
        member_id = g.video_user['id']
        if ctx.accounts.limited('twofa-toggle', member_id, 15, 300):
            return jsonify(error='Çok fazla güvenlik değişikliği. Biraz sonra tekrar dene.'), 429
        recovery_codes = None
        current_tok = ctx.request_cookie_token()
        supplied_pw = payload.get('password') if payload.get('password') is not None else payload.get('current_password')
        uses_pbkdf2 = action == 'disable' and supplied_pw is not None
        if uses_pbkdf2 and not ctx.login_slots.acquire(timeout=1.5):
            return jsonify(error='Hesap servisi meşgul. Biraz sonra tekrar dene.'), 429
        try:
            if action == 'enable':
                profile, recovery_codes = ctx.accounts.confirm_totp_setup(
                    member_id, payload.get('code'), current_token=current_tok,
                )
            else:
                profile = ctx.accounts.disable_totp(
                    member_id,
                    code=payload.get('code'),
                    email_code=payload.get('email_code'),
                    password=supplied_pw,
                    current_token=current_tok,
                )
        except PermissionError as error:
            return jsonify(error=str(error)), 403
        except ValueError as error:
            return jsonify(error=str(error)), 400
        finally:
            if uses_pbkdf2:
                ctx.login_slots.release()
        _maybe_send_security_alert(
            ctx, member_id, 'change',
            'İki aşamalı doğrulama etkinleştirildi' if action == 'enable' else 'İki aşamalı doğrulama kapatıldı',
            'Hesabındaki Authenticator iki aşamalı doğrulama ayarı değiştirildi.',
            ip_address=request.remote_addr or '',
        )
        body = dict(
            ok=True,
            profile=profile,
            two_factor_enabled=bool(profile.get('two_factor_enabled')),
            message=(
                'Authenticator iki aşamalı doğrulaması etkinleştirildi.'
                if action == 'enable' else
                'Authenticator iki aşamalı doğrulaması devre dışı bırakıldı.'
            ),
        )
        if recovery_codes is not None:
            body['recovery_codes'] = recovery_codes
        return jsonify(**body)

    @bp.get(base + '/api/security/overview')
    def security_overview():
        if not g.video_user:
            return jsonify(error='Bu işlem için giriş yapmalısın.'), 401
        try:
            data = ctx.accounts.security_overview(g.video_user['id'], current_ip=request.remote_addr or '')
            data['google_client_id'] = ctx.GOOGLE_CLIENT_ID
        except ValueError as error:
            return jsonify(error=str(error)), 400
        return jsonify(ok=True, **data)

    @bp.post(base + '/api/security/2fa/recovery')
    def security_recovery_regenerate():
        if not g.video_user:
            return jsonify(error='Bu işlem için giriş yapmalısın.'), 401
        payload = request.get_json() or {}
        member_id = g.video_user['id']
        if ctx.accounts.limited('twofa-recovery', member_id, 10, 300):
            return jsonify(error='Çok fazla kurtarma kodu isteği. Biraz sonra tekrar dene.'), 429
        try:
            profile, codes = ctx.accounts.regenerate_recovery_codes(member_id, payload.get('code'))
        except PermissionError as error:
            return jsonify(error=str(error)), 403
        except ValueError as error:
            return jsonify(error=str(error)), 400
        _maybe_send_security_alert(
            ctx, member_id, 'change',
            'Kurtarma kodların yenilendi',
            'Authenticator iki aşamalı doğrulama kurtarma kodların yeniden oluşturuldu.',
            ip_address=request.remote_addr or '',
        )
        return jsonify(ok=True, profile=profile, recovery_codes=codes, message='8 yeni tek kullanımlık kurtarma kodu oluşturuldu.')

    @bp.post(base + '/api/security/trusted-ips/revoke')
    def security_revoke_trusted_ip():
        if not g.video_user:
            return jsonify(error='Bu işlem için giriş yapmalısın.'), 401
        payload = request.get_json() or {}
        member_id = g.video_user['id']
        if ctx.accounts.limited('trusted-ip-revoke', member_id, 25, 300):
            return jsonify(error='Çok fazla işlem denemesi. Biraz sonra tekrar dene.'), 429
        try:
            ctx.accounts.revoke_trusted_ip(member_id, payload.get('ip'))
            overview = ctx.accounts.security_overview(member_id, current_ip=request.remote_addr or '')
        except ValueError as error:
            return jsonify(error=str(error)), 400
        return jsonify(ok=True, **overview, message='Güvenilen IP listesi güncellendi.')

    @bp.post(base + '/api/security/notifications')
    def security_notifications_update():
        if not g.video_user:
            return jsonify(error='Bu işlem için giriş yapmalısın.'), 401
        payload = request.get_json() or {}
        member_id = g.video_user['id']
        if ctx.accounts.limited('security-prefs', member_id, 30, 300):
            return jsonify(error='Çok fazla tercih değişikliği. Biraz sonra tekrar dene.'), 429
        try:
            profile = ctx.accounts.update_security_notifications(
                member_id,
                notify_security_changes=payload.get('notify_security_changes'),
                notify_new_login=payload.get('notify_new_login'),
            )
        except ValueError as error:
            return jsonify(error=str(error)), 400
        return jsonify(ok=True, profile=profile, message='Güvenlik bildirim tercihlerin kaydedildi.')

    @bp.post(base + '/api/security/password')
    def security_set_initial_password():
        if not g.video_user:
            return jsonify(error='Bu işlem için giriş yapmalısın.'), 401
        payload = request.get_json() or {}
        member_id = g.video_user['id']
        if ctx.accounts.limited('security-password', member_id, 10, 300):
            return jsonify(error='Çok fazla şifre denemesi. Biraz sonra tekrar dene.'), 429
        if not ctx.login_slots.acquire(timeout=1.5):
            return jsonify(error='Hesap servisi meşgul. Biraz sonra tekrar dene.'), 429
        supplied_totp = payload.get('totp_code') if payload.get('totp_code') is not None else payload.get('code')
        try:
            profile = ctx.accounts.set_initial_password(
                member_id, payload.get('new_password'),
                current_token=ctx.request_cookie_token(),
                totp_code=supplied_totp,
            )
        except PermissionError as error:
            return jsonify(error=str(error)), 403
        except ValueError as error:
            return jsonify(error=str(error)), 400
        finally:
            ctx.login_slots.release()
        _maybe_send_security_alert(
            ctx, member_id, 'change',
            'Hesap şifren tanımlandı',
            'Linkten hesabın için yeni bir giriş şifresi belirlendi.',
            ip_address=request.remote_addr or '',
        )
        return jsonify(ok=True, profile=profile, message='Şifren tanımlandı. Artık e-posta ve şifreyle de giriş yapabilirsin.')

    @bp.post(base + '/api/security/google/link')
    def security_google_link():
        if not g.video_user:
            return jsonify(error='Bu işlem için giriş yapmalısın.'), 401
        member_id = g.video_user['id']
        if ctx.accounts.limited('google-link', member_id, 10, 300):
            return jsonify(error='Çok fazla Google bağlama denemesi. Biraz sonra tekrar dene.'), 429
        payload = request.get_json() or {}
        info, err_resp = _verify_google_oauth_info(payload)
        if err_resp is not None:
            return err_resp
        supplied_pw = payload.get('password') if payload.get('password') is not None else payload.get('current_password')
        supplied_code = payload.get('code') if payload.get('code') is not None else payload.get('totp_code')
        uses_pbkdf2 = isinstance(supplied_pw, str) and bool(supplied_pw)
        if uses_pbkdf2 and not ctx.login_slots.acquire(timeout=1.5):
            return jsonify(error='Hesap servisi meşgul. Biraz sonra tekrar dene.'), 429
        try:
            profile = ctx.accounts.link_google(
                member_id, info.get('email'), info.get('sub'),
                password=supplied_pw, totp_code=supplied_code,
                current_token=ctx.request_cookie_token(),
            )
        except PermissionError as error:
            return jsonify(error=str(error)), 403
        except ValueError as error:
            return jsonify(error=str(error)), 400
        finally:
            if uses_pbkdf2:
                ctx.login_slots.release()
        _maybe_send_security_alert(
            ctx, member_id, 'change',
            'Google hesabı bağlandı',
            'Linkten hesabına Google giriş yöntemi eklendi.',
            ip_address=request.remote_addr or '',
        )
        return jsonify(ok=True, profile=profile, message='Google hesabın başarıyla bağlandı.')

    @bp.post(base + '/api/security/google/unlink')
    def security_google_unlink():
        if not g.video_user:
            return jsonify(error='Bu işlem için giriş yapmalısın.'), 401
        member_id = g.video_user['id']
        if ctx.accounts.limited('google-unlink', member_id, 10, 300):
            return jsonify(error='Çok fazla işlem denemesi. Biraz sonra tekrar dene.'), 429
        payload = request.get_json() or {}
        supplied_pw = payload.get('password') if payload.get('password') is not None else payload.get('current_password')
        supplied_code = payload.get('code') if payload.get('code') is not None else payload.get('totp_code')
        uses_pbkdf2 = isinstance(supplied_pw, str) and bool(supplied_pw)
        if uses_pbkdf2 and not ctx.login_slots.acquire(timeout=1.5):
            return jsonify(error='Hesap servisi meşgul. Biraz sonra tekrar dene.'), 429
        try:
            profile = ctx.accounts.unlink_google(
                member_id, password=supplied_pw, totp_code=supplied_code,
                current_token=ctx.request_cookie_token(),
            )
        except PermissionError as error:
            return jsonify(error=str(error)), 403
        except ValueError as error:
            return jsonify(error=str(error)), 400
        finally:
            if uses_pbkdf2:
                ctx.login_slots.release()
        _maybe_send_security_alert(
            ctx, member_id, 'change',
            'Google hesap bağlantısı kaldırıldı',
            'Linkten hesabındaki Google giriş bağlantısı kaldırıldı.',
            ip_address=request.remote_addr or '',
        )
        return jsonify(ok=True, profile=profile, message='Google hesap bağlantısı kaldırıldı.')

    @bp.post(base + '/api/security/lockdown')
    def security_lockdown():
        if not g.video_user:
            return jsonify(error='Bu işlem için giriş yapmalısın.'), 401
        member_id = g.video_user['id']
        if ctx.accounts.limited('security-lockdown', member_id, 5, 300):
            return jsonify(error='Çok fazla acil sıfırlama isteği. Biraz sonra tekrar dene.'), 429
        try:
            ctx.accounts.security_lockdown(member_id, detail=request.remote_addr or '')
        except ValueError as error:
            return jsonify(error=str(error)), 400
        _maybe_send_security_alert(
            ctx, member_id, 'change',
            'Acil durum erişim sıfırlaması yapıldı',
            'Tüm açık oturumlar, güvenilen IP kayıtları ve iOS Kestirme anahtarları iptal edildi.',
            ip_address=request.remote_addr or '',
        )
        return _clear_auth_cookie(ctx, jsonify(ok=True, message='Tüm oturumlar, güvenilen IP kayıtları ve kestirme anahtarları iptal edildi.'))

    @bp.post(base + '/api/auth/send-code')
    def send_code():
        if ctx.accounts.limited('send-code-ip', client_ip_bucket(request.remote_addr or ''), 15, 3600):
            return jsonify(error='Çok fazla kod isteği gönderildi. Lütfen biraz sonra tekrar dene.'), 429
        payload = request.get_json() or {}
        email = payload.get('email', '')
        purpose = payload.get('purpose', 'register')
        member_id = None
        if purpose in ('change-email', 'delete-account', '2fa-disable'):
            non_browser_fn = getattr(ctx, 'is_non_browser_session_request', None)
            if callable(non_browser_fn) and non_browser_fn():
                return jsonify(error='Bu güvenlik işlemi yalnızca tarayıcı oturumuyla yapılabilir.'), 403
            if not g.video_user:
                return jsonify(error='Bu işlem için giriş yapmalısın.'), 401
            member_id = g.video_user['id']
            if purpose in ('delete-account', '2fa-disable'):
                email = g.video_user['email']
            limit_key = {
                'change-email': 'change-email-code',
                'delete-account': 'delete-account-code',
                '2fa-disable': 'twofa-disable-code',
            }[purpose]
            if ctx.accounts.limited(limit_key, member_id, 5, 3600):
                return jsonify(error='Çok fazla kod isteği. Bir süre sonra tekrar dene.'), 429
        if ctx.accounts.hourly_budget_used('send-code-global', 'global', _SEND_CODE_GLOBAL_WINDOW) >= _SEND_CODE_GLOBAL_LIMIT:
            return jsonify(error='Çok fazla kod isteği gönderildi. Lütfen biraz sonra tekrar dene.'), 429
        if purpose == 'reset':
            try:
                clean_email = ctx.email_address(email)
            except ValueError as error:
                return jsonify(error=str(error)), 400
            if ctx.accounts.limited('reset-code-cooldown', clean_email, 1, 60):
                return jsonify(ok=True, message=_RESET_CODE_GENERIC_MSG)
            try:
                code = ctx.accounts.create_email_code(clean_email, 'reset')
            except ValueError:
                return jsonify(ok=True, message=_RESET_CODE_GENERIC_MSG)
            if ctx.accounts.limited('send-code-global', 'global', _SEND_CODE_GLOBAL_LIMIT, _SEND_CODE_GLOBAL_WINDOW):
                ctx.accounts.rollback_email_code(clean_email, 'reset')
                ctx.accounts.clear_limit('reset-code-cooldown', clean_email)
                return jsonify(error='Çok fazla kod isteği gönderildi. Lütfen biraz sonra tekrar dene.'), 429

            def _send_reset_otp():
                try:
                    ok, _reason = ctx.send_verification_email(clean_email, code, 'reset')
                except Exception:
                    ok = False
                if not ok:
                    ctx.accounts.rollback_email_code(clean_email, 'reset')
                    ctx.accounts.clear_limit('reset-code-cooldown', clean_email)

            t_otp = threading.Thread(target=_send_reset_otp, daemon=True, name='akis-reset-otp')
            t_otp.start()
            t_otp.join(timeout=0.05)
            return jsonify(ok=True, message=_RESET_CODE_GENERIC_MSG)
        try:
            clean_email = ctx.email_address(email)
            code = ctx.accounts.create_email_code(clean_email, purpose, member_id=member_id)
            if ctx.accounts.limited('send-code-global', 'global', _SEND_CODE_GLOBAL_LIMIT, _SEND_CODE_GLOBAL_WINDOW):
                ctx.accounts.rollback_email_code(clean_email, purpose, member_id=member_id)
                return jsonify(error='Çok fazla kod isteği gönderildi. Lütfen biraz sonra tekrar dene.'), 429
            ok, _reason = ctx.send_verification_email(clean_email, code, purpose)
            if not ok:
                ctx.accounts.rollback_email_code(clean_email, purpose, member_id=member_id)
                return jsonify(error='E-posta gönderilemedi. Lütfen sistem yöneticisi ile iletişime geç.'), 500
        except ValueError as error:
            return jsonify(error=str(error)), 400
        return jsonify(ok=True, message='Doğrulama kodu e-posta adresine gönderildi.')

    @bp.post(base + '/api/auth/request-password-reset')
    def request_password_reset():
        client_ip = request.remote_addr or ''
        if ctx.accounts.limited('reset-link-ip', client_ip_bucket(client_ip), 15, 3600):
            return jsonify(error='Çok fazla şifre sıfırlama isteği gönderildi. Lütfen biraz sonra tekrar dene.'), 429
        payload = request.get_json() or {}
        try:
            clean_email = ctx.email_address(payload.get('email', ''))
        except ValueError as error:
            return jsonify(error=str(error)), 400
        if ctx.accounts.hourly_budget_used('send-code-global', 'global', _SEND_CODE_GLOBAL_WINDOW) >= _SEND_CODE_GLOBAL_LIMIT:
            return jsonify(error='Çok fazla kod isteği gönderildi. Lütfen biraz sonra tekrar dene.'), 429
        if ctx.accounts.limited('reset-link-cooldown', clean_email, 1, 60):
            return jsonify(ok=True, message=_RESET_LINK_GENERIC_MSG)
        try:
            raw_token = ctx.accounts.create_password_reset_token(clean_email)
        except ValueError:
            return jsonify(ok=True, message=_RESET_LINK_GENERIC_MSG)
        if ctx.accounts.limited('send-code-global', 'global', _SEND_CODE_GLOBAL_LIMIT, _SEND_CODE_GLOBAL_WINDOW):
            ctx.accounts.rollback_password_reset_token(clean_email, raw_token)
            ctx.accounts.clear_limit('reset-link-cooldown', clean_email)
            return jsonify(error='Çok fazla kod isteği gönderildi. Lütfen biraz sonra tekrar dene.'), 429
        reset_url = f"{mailer_mod.EMAIL_ORIGIN}/?reset={quote(raw_token, safe='')}"

        def _send_reset_link():
            try:
                ok, _reason = ctx.send_password_reset_email(clean_email, reset_url, ip_address=client_ip)
            except Exception:
                ok = False
            if not ok:
                ctx.accounts.rollback_password_reset_token(clean_email, raw_token)
                ctx.accounts.clear_limit('reset-link-cooldown', clean_email)

        t_link = threading.Thread(target=_send_reset_link, daemon=True, name='akis-reset-link')
        t_link.start()
        t_link.join(timeout=0.05)
        return jsonify(ok=True, message=_RESET_LINK_GENERIC_MSG)

    @bp.post(base + '/api/auth/verify-reset-token')
    def verify_reset_token():
        if ctx.accounts.limited('reset-verify-ip', client_ip_bucket(request.remote_addr or ''), 30, 3600):
            return jsonify(error='Çok fazla deneme yapıldı. Daha sonra tekrar dene.'), 429
        payload = request.get_json() or {}
        token = payload.get('token')
        if not token or not isinstance(token, str):
            return jsonify(error='Şifre sıfırlama bağlantısı geçersiz veya süresi dolmuş. Yeni bir bağlantı iste.'), 400
        try:
            info = ctx.accounts.verify_password_reset_token(token)
        except ValueError as error:
            return jsonify(error=str(error)), 400
        return jsonify(ok=True, masked_email=_mask_email(info['email']))

    @bp.post(base + '/api/auth/reset-password')
    def reset_password():
        if ctx.accounts.limited('reset-password-ip', client_ip_bucket(request.remote_addr or ''), 10, 3600):
            return jsonify(error='Çok fazla deneme yapıldı. Daha sonra tekrar dene.'), 429
        payload = request.get_json() or {}
        reset_token = payload.get('token')
        new_password = payload.get('new_password')
        if reset_token is not None:
            if not reset_token or not new_password:
                return jsonify(error='Tüm alanları doldurmalısın.'), 400
            if not ctx.login_slots.acquire(timeout=1.5):
                return jsonify(error='Servis meşgul. Biraz sonra tekrar dene.'), 429
            try:
                reset_mid = ctx.accounts.reset_password_with_token(reset_token, new_password)
            except ValueError as error:
                return jsonify(error=str(error)), 400
            finally:
                ctx.login_slots.release()
            if reset_mid:
                _maybe_send_security_alert(
                    ctx, reset_mid, 'change',
                    'Şifren sıfırlandı',
                    'Linkten hesabının şifresi sıfırlama bağlantısıyla yenilendi ve açık oturumların kapatıldı.',
                    ip_address=request.remote_addr or '',
                )
            return _clear_auth_cookie(
                ctx,
                jsonify(ok=True, message='Şifren başarıyla yenilendi. Yeni şifrenle giriş yapabilirsin.'),
            )
        email = payload.get('email')
        code = payload.get('code')
        if not email or not code or not new_password:
            return jsonify(error='Tüm alanları doldurmalısın.'), 400
        if not ctx.login_slots.acquire(timeout=1.5):
            return jsonify(error='Servis meşgul. Biraz sonra tekrar dene.'), 429
        try:
            ctx.accounts.reset_password(email, code, new_password)
        except ValueError as error:
            return jsonify(error=str(error)), 400
        finally:
            ctx.login_slots.release()
        try:
            reset_mid = ctx.accounts.member_id(email)
        except ValueError:
            reset_mid = None
        if reset_mid:
            _maybe_send_security_alert(
                ctx, reset_mid, 'change',
                'Şifren sıfırlandı',
                'Linkten hesabının şifresi e-posta doğrulama koduyla yenilendi ve açık oturumların kapatıldı.',
                ip_address=request.remote_addr or '',
            )
        return _clear_auth_cookie(
            ctx,
            jsonify(ok=True, message='Şifren başarıyla yenilendi. Yeni şifrenle giriş yapabilirsin.'),
        )

    @bp.post(base + '/api/register')
    def register():
        if ctx.accounts.limited('register', client_ip_bucket(request.remote_addr or ''), 5, 3600):
            return jsonify(error='Çok fazla kayıt isteği. Daha sonra tekrar dene.'), 429
        payload = request.get_json() or {}
        code = payload.get('code')
        if not code:
            return jsonify(error='E-posta doğrulama kodu gerekli.'), 400
        if not ctx.login_slots.acquire(timeout=1.5):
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
        token = ctx.accounts.issue_session(
            member_id,
            remember=remember,
            device=request.user_agent.string,
            ip=request.remote_addr or '',
            client_type=_client_type_for_request(ctx),
        )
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
            resp = jsonify(ok=True, profile=profile)
            if 'lang' in payload:
                choice = (profile.get('preferences') or {}).get('lang', 'auto')
                if choice != 'auto' and i18n.normalize_lang(choice):
                    resp.set_cookie(
                        i18n.LANG_COOKIE, choice, max_age=ctx.COOKIE_DAYS * 86400,
                        secure=bool(request.is_secure),
                        httponly=False, samesite='Strict', path='/',
                    )
                else:
                    resp.delete_cookie(i18n.LANG_COOKIE, path='/')
            return resp
        if action == 'avatar_delete':
            if ctx.accounts.limited('avatar-update', member_id, 15, 300):
                return jsonify(error='Çok fazla fotoğraf değişikliği. Biraz sonra tekrar dene.'), 429
            avatar_media.delete_avatar(ctx.DATA, member_id)
            try:
                profile = ctx.accounts.set_avatar_version(member_id, False)
            except ValueError as error:
                return jsonify(error=str(error)), 400
            return jsonify(ok=True, profile=profile)
        if action == 'cover_delete':
            if ctx.accounts.limited('cover-update', member_id, 15, 300):
                return jsonify(error='Çok fazla kapak değişikliği. Biraz sonra tekrar dene.'), 429
            avatar_media.delete_cover(ctx.DATA, member_id)
            try:
                profile = ctx.accounts.set_cover_version(member_id, False)
            except ValueError as error:
                return jsonify(error=str(error)), 400
            return jsonify(ok=True, profile=profile)
        if ctx.accounts.limited('profile-update', member_id, 15, 300):
            return jsonify(error='Çok fazla ayar değişikliği. 5 dakika sonra tekrar dene.'), 429
        uses_pbkdf2 = action in ('email', 'password')
        old_email = (g.video_user.get('email') or '').strip() if action == 'email' else ''
        if uses_pbkdf2 and not ctx.login_slots.acquire(timeout=1.5):
            return jsonify(error='Hesap servisi meşgul. Biraz sonra tekrar dene.'), 429
        try:
            profile = ctx.accounts.update_profile(member_id, ctx.request_cookie_token(), payload)
        except ValueError as error:
            return jsonify(error=str(error)), 400
        finally:
            if uses_pbkdf2:
                ctx.login_slots.release()
        if action in ('password', 'email'):
            _maybe_send_security_alert(
                ctx, member_id, 'change',
                'Şifren değiştirildi' if action == 'password' else 'E-posta adresin değiştirildi',
                'Hesap güvenlik bilgilerin güncellendi ve diğer cihazlardaki oturumların kapatıldı.',
                ip_address=request.remote_addr or '',
                force_emails=(old_email,) if (action == 'email' and old_email) else (),
            )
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
        if summary['profile'].get('cover_version') and not avatar_media.cover_exists(ctx.DATA, member_id):
            summary['profile']['cover_version'] = 0
            summary['profile']['cover_url'] = None
        uname = (summary['profile'].get('username') or '').strip()
        if uname:
            try:
                summary['profile']['public_qr'] = totp.qr_matrix(f"{seo.PUBLIC_ORIGIN.rstrip('/')}/@{uname}")
            except Exception:
                summary['profile']['public_qr'] = None
        else:
            summary['profile']['public_qr'] = None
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

    @bp.route(base + '/api/profile/cover', methods=['GET', 'POST', 'DELETE'])
    def profile_cover():
        member_id = g.video_user['id']
        if request.method == 'GET':
            try:
                path = avatar_media.cover_path(ctx.DATA, member_id)
            except ValueError:
                return jsonify(error='Kapak görseli bulunamadı.'), 404
            if not path.is_file():
                return jsonify(error='Kapak görseli bulunamadı.'), 404
            try:
                data = path.read_bytes()
            except OSError:
                return jsonify(error='Kapak görseli bulunamadı.'), 404
            return Response(data, mimetype='image/webp')
        if ctx.accounts.limited('cover-update', member_id, 15, 300):
            return jsonify(error='Çok fazla kapak değişikliği. Biraz sonra tekrar dene.'), 429
        if request.method == 'DELETE':
            avatar_media.delete_cover(ctx.DATA, member_id)
            try:
                profile = ctx.accounts.set_cover_version(member_id, False)
            except ValueError as error:
                return jsonify(error=str(error)), 400
            return jsonify(ok=True, profile=profile)
        cur_profile = ctx.accounts.profile(member_id)
        if not cur_profile.get('is_vip'):
            return jsonify(error='Özel kapak görseli Linkten+ üyelerine özeldir.'), 403
        uploaded = request.files.get('cover') or request.files.get('file')
        if not uploaded:
            return jsonify(error='Bir görsel dosyası seç.'), 400
        raw = uploaded.stream.read(avatar_media.AVATAR_MAX_BYTES + 1)
        if len(raw) > avatar_media.AVATAR_MAX_BYTES:
            return jsonify(error='Kapak görseli en fazla 5 MB olabilir.'), 413
        try:
            avatar_media.save_cover(ctx.DATA, member_id, raw, ffmpeg_dir=ctx.FFMPEG)
            profile = ctx.accounts.set_cover_version(member_id, True)
        except ValueError as error:
            return jsonify(error=str(error)), 400
        except RuntimeError as error:
            return jsonify(error=str(error)), 503
        return jsonify(ok=True, profile=profile)

    @bp.post(base + '/api/sessions/revoke')
    def revoke_session():
        payload = request.get_json() or {}
        selected = payload.get('id')
        ids = payload.get('ids')
        current = ctx.accounts.digest(ctx.request_cookie_token())
        if isinstance(ids, list) and ids and len(ids) <= 100 and all(isinstance(i, str) and re.fullmatch('[a-f0-9]{64}', i) for i in ids):
            ctx.accounts.revoke_session(g.video_user['id'], ids)
            logged_out = current in ids
        elif selected == 'all' or (isinstance(selected, str) and re.fullmatch('[a-f0-9]{64}', selected)):
            ctx.accounts.revoke_session(g.video_user['id'], None if selected == 'all' else selected)
            logged_out = selected in ('all', current)
        else:
            return jsonify(error='Geçerli bir oturum seç.'), 400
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
        ip_bucket = client_ip_bucket(request.remote_addr or '')
        if ctx.accounts.limited('account-delete', member_id, 5, 3600):
            return jsonify(error='Çok fazla silme denemesi. Bir süre sonra tekrar dene.'), 429
        if ip_bucket and ctx.accounts.limited('account-delete-ip', ip_bucket, 5, 86400):
            return jsonify(error='Bu ağdan çok fazla hesap silme işlemi yapıldı. Lütfen daha sonra tekrar dene.'), 429
        payload = request.get_json() or {}
        if str(payload.get('confirm', '')).strip().upper() not in ('SIL', 'SİL', 'DELETE', 'LÖSCHEN', 'ELIMINAR', 'SUPPRIMER', 'EXCLUIR'):
            return jsonify(error='Silmek için onay alanına SIL yazmalısın.'), 400
        oauth_verified = False
        if payload.get('credential') is not None or payload.get('access_token') is not None:
            info, err_resp = _verify_google_oauth_info(payload)
            if err_resp is not None:
                return err_resp
            if not ctx.accounts.verify_oauth_member(member_id, 'google', info.get('sub')):
                return jsonify(error='Google kimliği mevcut hesapla eşleşmiyor.'), 403
            oauth_verified = True
        uses_pbkdf2 = not oauth_verified and not (payload.get('code') is not None and str(payload.get('code')).strip())
        if uses_pbkdf2 and not ctx.login_slots.acquire(timeout=1.5):
            return jsonify(error='Servis meşgul. Biraz sonra tekrar dene.'), 429
        try:
            ctx.accounts.delete_self(
                member_id,
                payload.get('password'),
                code=payload.get('code'),
                oauth_verified=oauth_verified,
                current_token=ctx.request_cookie_token(),
            )
        except ValueError as error:
            return jsonify(error=str(error)), 400
        finally:
            if uses_pbkdf2:
                ctx.login_slots.release()
        avatar_media.delete_avatar(ctx.DATA, member_id)
        avatar_media.delete_cover(ctx.DATA, member_id)
        ctx.invalidate_member_jobs(member_id, True)
        return _clear_auth_cookie(ctx, jsonify(ok=True))

    @bp.route('/internal/video-members', methods=['GET', 'POST'])
    def manage_members():
        # This path is not published by Nginx. Dashboard additionally authenticates its administrator.
        supplied = request.headers.get('X-Members-Key', '')
        loopback = ('127.0.0.1', '::1', '::ffff:127.0.0.1')
        peer_addr = (request.environ.get('linkten.peer_addr', request.remote_addr) or '').strip()
        remote_addr = (request.remote_addr or '').strip()
        if (
            peer_addr not in loopback
            or remote_addr not in loopback
            or not ctx.MEMBERS_ADMIN_KEY
            or not hmac.compare_digest(supplied, ctx.MEMBERS_ADMIN_KEY)
        ):
            return jsonify(error='Yetkisiz işlem.'), 403
        if request.method == 'GET':
            return jsonify(members=ctx.accounts.listing())
        payload = request.get_json()
        action = payload.get('action')
        try:
            if action == 'create':
                member_id = ctx.accounts.create(payload.get('email'), payload.get('password'), approved=True)
                return jsonify(ok=True, id=member_id), 201
            member_id = payload.get('id')
            reason = str(payload.get('reason') or '').strip()[:240]
            duration_seconds = parse_ban_duration(payload) if action == 'ban' else 0
            now = time.time()
            ban_expires = (now + duration_seconds) if (action == 'ban' and duration_seconds > 0) else 0
            target_email = None
            if action in ('ban', 'unban'):
                target_email = ctx.accounts.member_email(member_id)
            ctx.accounts.manage(member_id, action, reason=reason, duration_seconds=duration_seconds, actor_id='internal-dashboard')
            if action == 'delete':
                avatar_media.delete_avatar(ctx.DATA, member_id)
                avatar_media.delete_cover(ctx.DATA, member_id)
            if action in ('revoke', 'delete', 'ban'):
                ctx.invalidate_member_jobs(member_id, action in ('delete', 'ban'))
            if action == 'ban' and target_email and hasattr(ctx, 'send_ban_email'):
                ok = _dispatch_ban_email(ctx, target_email, reason=reason, banned_at=now, ban_expires=ban_expires, unban=False)
                return jsonify(ok=True, email_sent=ok, ban_expires=ban_expires)
            if action == 'unban' and target_email and hasattr(ctx, 'send_ban_email'):
                ok = _dispatch_ban_email(ctx, target_email, banned_at=now, unban=True)
                return jsonify(ok=True, email_sent=ok)
        except ValueError as error:
            return jsonify(error=str(error)), 400
        return jsonify(ok=True)

    ctx.app.register_blueprint(bp)
