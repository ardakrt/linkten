"""Flask security middleware, extension origin guards, and static/member page routes."""
import base64
import json
import mimetypes
import re
import secrets
import time
from urllib.parse import urlsplit

mimetypes.add_type('application/manifest+json', '.webmanifest')

from flask import Response, g, jsonify, redirect, request, send_file, session

import avatar_media
import profile_view
from auth_routes import session_payload
from job_routes import mark_history_available


def initial_home(ctx, user):
    account = session_payload(ctx, user)
    rows, _ = ctx.accounts.download_history(user['id'])
    items = mark_history_available(ctx, user['id'], rows[:3])
    if account.get('avatar_url'):
        try:
            with avatar_media.avatar_path(ctx.DATA, user['id']).open('rb') as avatar:
                photo = avatar.read(96 * 1024 + 1)
            if 0 < len(photo) <= 96 * 1024:
                account['avatar_url'] = 'data:image/webp;base64,' + base64.b64encode(photo).decode('ascii')
        except (OSError, ValueError):
            pass
    return dict(account=account, items=items)


def register_web(ctx):
    """Register request guards, security headers, and HTML/PWA routes on ctx.app."""
    flask_app = ctx.app
    base = ctx.BASE

    def is_allowed_extension_origin(origin):
        """Return True when Origin belongs to an allowlisted Chromium extension."""
        if not origin or not ctx.EXTENSION_IDS:
            return False
        matched = re.fullmatch(r'chrome-extension://([a-p]{32})', origin)
        return bool(matched and matched.group(1) in ctx.EXTENSION_IDS)

    def is_extension_request():
        return is_allowed_extension_origin(request.headers.get('Origin', ''))

    def request_cookie_token():
        token = request.cookies.get(ctx.COOKIE, '')
        if not token and is_extension_request():
            token = request.headers.get('X-Linkten-Session') or request.headers.get('X-Akis-Session', '')
        return token

    @flask_app.before_request
    def access():
        if request.method in ('POST', 'PUT', 'PATCH', 'DELETE'):
            origin = request.headers.get('Origin')
            ext_origin = is_allowed_extension_origin(origin)
            if origin and not ext_origin and urlsplit(origin).netloc != request.host:
                return jsonify(error='Geçersiz istek kaynağı.'), 403
            if not ext_origin and request.headers.get('Sec-Fetch-Site') not in (None, 'same-origin', 'none'):
                return jsonify(error='Geçersiz istek kaynağı.'), 403
            is_avatar_upload = request.method == 'POST' and request.path == base + '/api/profile/avatar'
            is_avatar_delete = request.method == 'DELETE' and request.path == base + '/api/profile/avatar'
            is_empty_delete = request.method == 'DELETE' and (request.content_length or 0) == 0
            if is_avatar_upload:
                if request.mimetype != 'multipart/form-data':
                    return jsonify(error='Görsel dosyası yüklenmeli.'), 415
                body_len = request.content_length
                if body_len is not None and body_len > 5 * 1024 * 1024 + 65536:
                    return jsonify(error='Profil fotoğrafı en fazla 5 MB olabilir.'), 413
            elif is_avatar_delete or is_empty_delete:
                body_len = request.content_length or 0
                if body_len > 1024:
                    return jsonify(error='İstek boyutu çok büyük.'), 413
            else:
                if request.mimetype != 'application/json':
                    return jsonify(error='JSON isteği gerekli.'), 415
                body_len = request.content_length if request.content_length is not None else len(request.get_data(cache=True))
                ext_retry = is_extension_request() and bool(re.match(r'^' + re.escape(base) + r'/api/jobs/[a-f0-9]{32}/retry$', request.path))
                is_batch = request.method == 'POST' and request.path == base + '/api/batch'
                max_json_bytes = 65536 if ext_retry else (32768 if is_batch else 4096)
                if body_len > max_json_bytes:
                    return jsonify(error='İstek boyutu çok büyük.'), 413
                if not isinstance(request.get_json(silent=True), dict):
                    return jsonify(error='Geçersiz istek.'), 400
        if request.path.startswith(base + '/api/'):
            g.shortcut_request = request.path.startswith(base + '/api/shortcut/')
            authorization = request.headers.get('Authorization', '').strip() if g.shortcut_request else ''
            shortcut_token = authorization[7:].strip() if authorization[:7].lower() == 'bearer ' else ''
            if g.shortcut_request:
                g.video_user = ctx.accounts.authenticate_shortcut(shortcut_token)
            else:
                member_token = request_cookie_token()
                g.video_user = ctx.accounts.authenticate(member_token)
                g.expired_member_session = bool(member_token and not g.video_user)
            # Never accept the old shared-password session as membership authorization.
            if session.get('owner') and not str(session.get('owner')).startswith(('member:', 'guest:')):
                session.clear()
            session['authenticated'] = bool(g.video_user)
            if g.video_user:
                session['owner'] = 'member:' + g.video_user['id']
            elif not g.shortcut_request:
                guest_session = str(session.get('owner', '')).startswith('guest:')
                starts_guest_flow = request.path in (base + '/api/session', base + '/api/inspect')
                if g.expired_member_session and (is_extension_request() or not (guest_session or starts_guest_flow)):
                    session.pop('owner', None)
                else:
                    if not session.get('guest_id'):
                        session['guest_id'] = secrets.token_hex(16)
                    session['owner'] = 'guest:' + session['guest_id']
        public_auth = (
            base + '/api/login',
            base + '/api/register',
            base + '/api/logout',
            base + '/api/session',
            base + '/api/auth/google',
            base + '/api/auth/send-code',
            base + '/api/auth/reset-password',
        )
        if request.path.startswith(base + '/api/') and request.path not in public_auth:
            if not session.get('authenticated'):
                if g.shortcut_request:
                    if shortcut_token or authorization:
                        return jsonify(error='Kestirme anahtarın geçersiz veya iptal edilmiş. Hesabına girip Ayarlar → Bağlantılar bölümünden yeni anahtar oluştur.', upgrade=True), 401
                    return jsonify(error='Kestirme için bir API anahtarı gerekiyor. Ücretsiz kayıt olup ayarlardan anahtarını alabilirsin.', upgrade=True), 401
                if not session.get('owner'):
                    return jsonify(error='Oturumun sonlandı veya geçersiz. Tekrar giriş yap.'), 401
                guest_allowed = (
                    base + '/api/inspect',
                    base + '/api/jobs',
                    base + '/api/jobs/stream',
                    base + '/api/batch',
                    base + '/api/queue/move',
                    base + '/api/queue/cancel',
                    base + '/api/queue/clear',
                    base + '/api/queue/retry-failed',
                    base + '/api/queue/archive',
                )
                is_job_item = (
                    bool(re.match(r'^' + re.escape(base) + r'/api/jobs/[a-f0-9]{32}(?:/|$)', request.path))
                    and not request.path.endswith('/share')
                )
                if not (request.path in guest_allowed or is_job_item):
                    if g.expired_member_session:
                        return jsonify(error='Oturumun sonlandı veya geçersiz. Tekrar giriş yap.'), 401
                    return jsonify(error='Bu bölüm üyelere özel. Ücretsiz kayıt olup tüm özellikleri açabilirsin.', upgrade=True), 401

    @flask_app.after_request
    def headers(response):
        user = getattr(g, 'video_user', None)
        if user and user['remember'] and ctx.COOKIE in request.cookies and request.path not in (base + '/api/logout', base + '/api/login', base + '/api/sessions/revoke'):
            # Browsers cap cookie lifetimes. Renew at most once per day instead of every poll.
            now_ts = int(time.time())
            if now_ts - int(session.get('_cookie_renewed') or 0) >= 86400:
                session['_cookie_renewed'] = now_ts
                response.set_cookie(
                    ctx.COOKIE, request.cookies[ctx.COOKIE], max_age=ctx.COOKIE_DAYS * 86400,
                    secure=True, httponly=True, samesite='Strict', path='/',
                )
        cacheable_og = request.path.startswith(base + '/static/og-') and response.status_code == 200
        cacheable_static = request.path.startswith(base + '/static/') and request.args.get('v') and response.status_code == 200
        cacheable_avatar = request.path == base + '/api/profile/avatar' and request.method == 'GET' and request.args.get('v') and response.status_code == 200
        cacheable_public_avatar = bool(getattr(g, 'public_profile_avatar', False)) and request.method == 'GET' and request.args.get('v') and response.status_code == 200
        response.headers['Cache-Control'] = (
            'public, max-age=86400' if cacheable_og else
            'public, max-age=3600' if cacheable_public_avatar else
            'private, max-age=86400' if (cacheable_static or cacheable_avatar) else 'no-store'
        )
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['Referrer-Policy'] = 'no-referrer'
        response.headers['X-Frame-Options'] = 'DENY'
        response.headers['X-Robots-Tag'] = 'noindex, nofollow'
        response.headers['Permissions-Policy'] = 'camera=(), microphone=(), geolocation=(), payment=(), clipboard-write=(self)'
        avatar_data = ' data:' if getattr(g, 'inline_home_avatar', False) else ''
        response.headers['Content-Security-Policy'] = (
            f"default-src 'self'; img-src 'self' https:{avatar_data}; style-src 'self' 'unsafe-inline' https://accounts.google.com; "
            "script-src 'self' https://accounts.google.com/gsi/client; frame-src https://accounts.google.com/gsi/; connect-src 'self' https://accounts.google.com/gsi/; object-src 'none'; frame-ancestors 'none'; "
            "base-uri 'self'; form-action 'self'"
        )
        return response

    @flask_app.get(base + '/')
    def index():
        path = ctx.ROOT / 'static' / 'index.html'
        user = None
        is_navigation = request.headers.get('Sec-Fetch-Mode') == 'navigate'
        wants_html = any(mime == 'text/html' and weight > 0 for mime, weight in request.accept_mimetypes)
        # The offline cache requests an explicit public shell. Older workers
        # precached the root with Accept: */*, so they also receive the shell.
        if request.method == 'GET' and request.args.get('shell') != '1' and (is_navigation or wants_html):
            user = ctx.accounts.authenticate(request.cookies.get(ctx.COOKIE))
        if user:
            g.video_user = user
            payload = initial_home(ctx, user)
            account = payload['account']
            g.inline_home_avatar = (account.get('avatar_url') or '').startswith('data:image/webp;base64,')
            preferences = account.get('preferences') or {}
            theme = preferences.get('theme') if preferences.get('configured') else None
            attrs = ' data-home-initial'
            if theme in ('light', 'dark', 'system'):
                attrs += f' data-account-theme="{theme}"'
            bootstrap = json.dumps(payload, separators=(',', ':')).replace('<', r'\u003c')
            html = path.read_text(encoding='utf-8').replace('class="home-page"', 'class="home-page"' + attrs, 1)
            if account.get('is_vip'):
                html = html.replace(
                    '<a class="brand" href="./" aria-label="Linkten ana sayfa">\n      <img src="static/linkten.svg?v=1" width="36" height="36" alt="">Linkten',
                    '<a class="brand is-plus" href="./" aria-label="Linkten+ ana sayfa">\n      <img src="static/linkten.svg?v=1" width="36" height="36" alt="">Linkten<span class="brand-plus" aria-hidden="true">+</span>',
                    1,
                )
            html = html.replace('<!-- akis-home-data -->', f'<script id="akisHomeData" type="application/json">{bootstrap}</script>', 1)
            response = Response(html, mimetype='text/html')
        else:
            response = send_file(path)
        response.vary.update(('Cookie', 'Accept', 'Sec-Fetch-Mode'))
        return response

    @flask_app.get(base + '/desktop-auth')
    def desktop_auth_page():
        return send_file(ctx.ROOT / 'static' / 'desktop-auth.html')

    @flask_app.get(base + '/desktop-auth/')
    def desktop_auth_page_slash():
        qs = request.query_string.decode('ascii', 'ignore').replace('\r', '').replace('\n', '')
        return redirect('../desktop-auth' + (('?' + qs) if qs else ''), code=301)

    def _member_page(filename):
        """Serve an authenticated static page or redirect guests back to the main page."""
        if not ctx.accounts.authenticate(request.cookies.get(ctx.COOKIE)):
            target = (request.path or '').rstrip('/').rsplit('/', 1)[-1]
            if target in ('gecmis', 'ayarlar', 'profil'):
                return redirect(f'./?auth=1&next={target}')
            return redirect('./?auth=1')
        return send_file(ctx.ROOT / 'static' / filename)

    @flask_app.get(base + '/gecmis')
    def history_page():
        return _member_page('history.html')

    @flask_app.get(base + '/gecmis/')
    def history_page_slash():
        return redirect('../gecmis', code=301)

    @flask_app.get(base + '/ayarlar')
    def settings_page():
        return _member_page('settings.html')

    @flask_app.get(base + '/ayarlar/')
    def settings_page_slash():
        return redirect('../ayarlar', code=301)

    @flask_app.get(base + '/profil')
    def profile_page():
        return _member_page('profile.html')

    @flask_app.get(base + '/profil/')
    def profile_page_slash():
        return redirect('../profil', code=301)

    @flask_app.get(base + '/@<username>')
    def public_profile_page(username):
        data = ctx.accounts.public_profile(username)
        viewer = ctx.accounts.authenticate(request_cookie_token())
        is_owner = bool(viewer and data and viewer['id'] == data['id'])
        if not data or (not data['profile_public'] and not is_owner):
            base_href = (base.rstrip('/') + '/') if base else '/'
            return Response(profile_view.render_not_found(base_href=base_href), status=404, mimetype='text/html')
        if data['avatar_version'] and not avatar_media.avatar_exists(ctx.DATA, data['id']):
            data['avatar_version'] = 0
        return Response(
            profile_view.render_public_profile(data, is_owner=is_owner, is_public=data['profile_public']),
            mimetype='text/html',
        )

    @flask_app.get(base + '/@<username>/')
    def public_profile_page_slash(username):
        clean = username.strip().lower()
        if not re.fullmatch(r'[a-z0-9][a-z0-9._-]{1,28}[a-z0-9]', clean):
            return Response(profile_view.render_not_found(), status=404, mimetype='text/html')
        return redirect(f'../@{clean}', code=301)

    @flask_app.get(base + '/@<username>/avatar')
    def public_profile_avatar(username):
        data = ctx.accounts.public_profile(username)
        viewer = ctx.accounts.authenticate(request_cookie_token())
        is_owner = bool(viewer and data and viewer['id'] == data['id'])
        if not data or (not data['profile_public'] and not is_owner) or not data['avatar_version']:
            return ('', 404)
        try:
            path = avatar_media.avatar_path(ctx.DATA, data['id'])
            if not path.is_file():
                return ('', 404)
            raw = path.read_bytes()
        except (ValueError, OSError):
            return ('', 404)
        if data['profile_public']:
            g.public_profile_avatar = True
        return Response(raw, mimetype='image/webp')

    @flask_app.get('/robots.txt')
    @flask_app.get(base + '/robots.txt')
    def robots():
        policy = (
            "User-agent: WhatsApp\nAllow: /\n\n"
            "User-agent: Discordbot\nAllow: /\n\n"
            "User-agent: TelegramBot\nAllow: /\n\n"
            "User-agent: Twitterbot\nAllow: /\n\n"
            "User-agent: facebookexternalhit\nAllow: /\n\n"
            "User-agent: Slackbot\nAllow: /\n\n"
            "User-agent: *\nDisallow: /\n"
        )
        return Response(policy, mimetype='text/plain')

    @flask_app.get('/favicon.ico')
    @flask_app.get(base + '/favicon.ico')
    def favicon():
        return send_file(ctx.ROOT / 'static' / 'icon-192.png', mimetype='image/png')

    @flask_app.get(base + '/offline')
    def offline_page():
        return send_file(ctx.ROOT / 'static' / 'offline.html')

    @flask_app.get(base + '/sw.js')
    def service_worker():
        return send_file(ctx.ROOT / 'static' / 'sw.js', mimetype='application/javascript')

    @flask_app.errorhandler(404)
    def not_found_error(_error):
        path = request.path or ''
        api_prefixes = tuple(p for p in (f'{base}/api/', '/api/', f'{base}/internal/', '/internal/') if p)
        if path.startswith(api_prefixes):
            return jsonify(error='Aradığın uç nokta bulunamadı.'), 404
        base_href = (base.rstrip('/') + '/') if base else '/'
        return Response(
            profile_view.render_not_found(
                title='Sayfa bulunamadı · Linkten',
                heading='Aradığın sayfa bulunamadı',
                description='Bağlantı hatalı olabilir ya da sayfa taşınmış olabilir.',
                base_href=base_href,
            ),
            status=404,
            mimetype='text/html',
        )

    ctx.is_allowed_extension_origin = is_allowed_extension_origin
    ctx.is_extension_request = is_extension_request
    ctx.request_cookie_token = request_cookie_token
