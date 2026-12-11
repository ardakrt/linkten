"""Flask security middleware, extension origin guards, and static/member page routes."""
import base64
import json
import mimetypes
import re
import secrets
import time
from urllib.parse import quote, urlsplit

mimetypes.add_type('application/manifest+json', '.webmanifest')

from flask import Response, g, jsonify, redirect, request, send_file, session
from werkzeug.exceptions import NotFound

from . import guides
from . import avatar_media
from . import i18n
from . import landing_pages
from . import maintenance as maintenance_mod
from . import profile_view
from . import seo
from .auth_routes import session_payload
from .job_routes import mark_history_available


def _public_queue_job(ctx, job):
    result = {
        k: v for k, v in job.items()
        if k != 'owner' and not k.startswith('_')
    }
    if job.get('status') == 'complete':
        result['file_expires_at'] = job.get('_expires_at') or job['updated'] + ctx.TTL
    result.setdefault('chapters', [])
    result.setdefault('subtitles', [])
    result.setdefault('audio_tracks', [])
    return result


def initial_home(ctx, user):
    account = session_payload(ctx, user)
    rows, _ = ctx.accounts.download_history(user['id'], limit=3)
    recent_items = mark_history_available(ctx, user['id'], rows[:3])
    owner = 'member:' + user['id']
    with ctx.lock:
        pending_pos = {key: idx + 1 for idx, (key, _action) in enumerate(ctx.work.pending())}
        owned = [
            j for j in ctx.jobs.values()
            if j.get('owner') == owner and not j.get('dismiss_requested') and not j.get('_queue_hidden')
        ]
        queue_items = []
        for job in sorted(owned, key=lambda j: j.get('_order', j.get('updated', 0) * 1e9)):
            item = _public_queue_job(ctx, job)
            item['position'] = pending_pos.get(job['id'])
            queue_items.append(item)
    if account.get('avatar_url'):
        try:
            with avatar_media.avatar_path(ctx.DATA, user['id']).open('rb') as avatar:
                photo = avatar.read(96 * 1024 + 1)
            if 0 < len(photo) <= 96 * 1024:
                account['avatar_url'] = 'data:image/webp;base64,' + base64.b64encode(photo).decode('ascii')
        except (OSError, ValueError):
            pass
    return dict(account=account, recent_items=recent_items, queue_items=queue_items, items=recent_items)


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

    def is_non_browser_session_request():
        """Return True when the request uses extension, shortcut, or header session auth instead of a browser cookie."""
        raw_origin = request.headers.get('Origin', '')
        has_header_session = bool(request.headers.get('X-Linkten-Session') or request.headers.get('X-Akis-Session'))
        user = getattr(g, 'video_user', None) or {}
        token_client = user.get('client_type') if isinstance(user, dict) else None
        return bool(
            getattr(g, 'shortcut_request', False)
            or is_extension_request()
            or raw_origin.startswith('chrome-extension://')
            or has_header_session
            or token_client in ('extension', 'shortcut')
        )

    def _generic_html_404():
        base_href = (base.rstrip('/') + '/') if base else '/'
        req_lang = i18n.get_request_lang()
        return Response(
            profile_view.render_not_found(
                title=i18n.t('errors.not_found_title', req_lang, default='Sayfa bulunamadı · Linkten'),
                heading=i18n.t('errors.not_found_heading', req_lang, default='Aradığın sayfa bulunamadı'),
                description=i18n.t('errors.not_found_desc', req_lang, default='Bağlantı hatalı olabilir ya da sayfa taşınmış olabilir.'),
                base_href=base_href,
                lang=req_lang,
            ),
            status=404,
            mimetype='text/html',
        )

    _MAINT_EXACT_EXEMPT = frozenset({
        '/favicon.ico', f'{base}/favicon.ico',
        '/robots.txt', f'{base}/robots.txt',
        '/sw.js', f'{base}/sw.js',
        '/offline', f'{base}/offline',
        '/gizlilik', '/gizlilik/', f'{base}/gizlilik', f'{base}/gizlilik/',
        '/kullanim', '/kullanim/', f'{base}/kullanim', f'{base}/kullanim/',
        '/kullanim-sartlari', '/kullanim-sartlari/', f'{base}/kullanim-sartlari', f'{base}/kullanim-sartlari/',
        '/destek', '/destek/', f'{base}/destek', f'{base}/destek/',
        '/api/session', f'{base}/api/session',
        '/api/login', f'{base}/api/login',
        '/api/logout', f'{base}/api/logout',
        '/api/auth/google', f'{base}/api/auth/google',
        '/api/auth/2fa/verify', f'{base}/api/auth/2fa/verify',
        '/api/auth/2fa/resend', f'{base}/api/auth/2fa/resend',
        '/api/language', f'{base}/api/language',
        '/api/support', f'{base}/api/support',
    })

    def _is_maintenance_exempt(req_path):
        if req_path in _MAINT_EXACT_EXEMPT:
            return True
        if req_path.startswith((f'{base}/static/', '/static/', f'{base}/internal/', '/internal/')):
            return True
        # Allow ?auth=1 on home so a signed-out admin can re-authenticate without SSH.
        if request.method == 'GET' and request.args.get('auth') == '1' and req_path in ('/', base, f'{base}/'):
            return True
        return False

    def _maintenance_response(req_path, state):
        req_lang = i18n.get_request_lang()
        retry_after = str(state.get('retry_after') or maintenance_mod.DEFAULT_RETRY_AFTER)
        custom_msg = (state.get('message') or '').strip()
        eta = (state.get('eta') or '').strip()
        is_api = (
            req_path.startswith((f'{base}/api/', '/api/'))
            or req_path.endswith('/file')
            or request.method not in ('GET', 'HEAD')
        )
        if is_api:
            err_msg = custom_msg or i18n.t(
                'maintenance.api_error',
                req_lang,
                default='Linkten şu an kısa bir bakımda. Biraz sonra tekrar dene.',
            )
            resp = jsonify(error=err_msg, maintenance=True, eta=eta)
            resp.status_code = 503
            resp.headers['Retry-After'] = retry_after
            return resp
        base_href = (base.rstrip('/') + '/') if base else '/'
        html_doc = profile_view.render_maintenance(
            message=custom_msg,
            eta=eta,
            base_href=base_href,
            lang=req_lang,
        )
        return Response(
            html_doc,
            status=503,
            mimetype='text/html',
            headers={'Retry-After': retry_after, 'Vary': 'Cookie, Accept-Language'},
        )

    def _authenticate_browser_admin():
        if is_non_browser_session_request():
            return None
        auth_hdr = str(request.headers.get('Authorization') or '').strip()
        if auth_hdr.lower().startswith(('bearer akis_', 'bearer lnk_')):
            return None
        token = request.cookies.get(ctx.COOKIE, '')
        user = ctx.accounts.authenticate(token)
        if not user or not user.get('is_admin') or user.get('client_type') in ('extension', 'shortcut'):
            return None
        return user

    def request_cookie_token():
        token = request.cookies.get(ctx.COOKIE, '')
        if not token and is_extension_request():
            token = request.headers.get('X-Linkten-Session') or request.headers.get('X-Akis-Session', '')
        return token

    @flask_app.before_request
    def access():
        req_path = request.path or ''
        # 1. Cross-site request forgery checks run uniformly before stealth/maintenance
        # checks so attackers cannot distinguish /admin or /api/admin/* from nonexistent paths.
        if request.method in ('POST', 'PUT', 'PATCH', 'DELETE'):
            origin = request.headers.get('Origin')
            ext_origin = is_allowed_extension_origin(origin)
            if origin and not ext_origin:
                parsed_origin = urlsplit(origin)
                if (
                    parsed_origin.scheme not in ('http', 'https')
                    or parsed_origin.netloc != request.host
                    or parsed_origin.scheme != request.scheme
                ):
                    return jsonify(error='Geçersiz istek kaynağı.'), 403
            elif not origin and not ext_origin:
                referer = request.headers.get('Referer', '').strip()
                if referer:
                    parsed_ref = urlsplit(referer)
                    if (
                        parsed_ref.scheme not in ('http', 'https')
                        or parsed_ref.netloc != request.host
                        or parsed_ref.scheme != request.scheme
                    ):
                        return jsonify(error='Geçersiz istek kaynağı.'), 403
            if not ext_origin and request.headers.get('Sec-Fetch-Site') not in (None, '', 'same-origin', 'none'):
                return jsonify(error='Geçersiz istek kaynağı.'), 403
        elif request.method in ('GET', 'HEAD'):
            if (
                req_path in (base + '/api/account/export', '/api/account/export')
                and not is_allowed_extension_origin(request.headers.get('Origin', ''))
                and request.headers.get('Sec-Fetch-Site') not in (None, '', 'same-origin', 'none')
            ):
                return jsonify(error='Geçersiz istek kaynağı.'), 403
        # 2. Maintenance gate runs before stealth /admin 404 so non-admins receive identical
        # 503 responses on /admin and arbitrary nonexistent paths during maintenance.
        maint_state = maintenance_mod.read_state(ctx.DATA)
        if maint_state['enabled'] and not _is_maintenance_exempt(req_path):
            admin_user = _authenticate_browser_admin()
            if admin_user:
                g.video_user = admin_user
            else:
                return _maintenance_response(req_path, maint_state)
        # 3. Stealth pre-guard for /admin and /api/admin/* before method/content-type checks.
        if req_path in (base + '/admin', '/admin') or req_path.startswith((base + '/admin/', '/admin/')):
            admin_user = getattr(g, 'video_user', None)
            if not (isinstance(admin_user, dict) and admin_user.get('is_admin')):
                admin_user = _authenticate_browser_admin()
            if not admin_user:
                return _generic_html_404()
            g.video_user = admin_user
        elif req_path.startswith((base + '/api/admin/', '/api/admin/')):
            admin_user = getattr(g, 'video_user', None)
            if not (isinstance(admin_user, dict) and admin_user.get('is_admin')):
                admin_user = _authenticate_browser_admin()
            if not admin_user:
                return jsonify(error='Aradığın uç nokta bulunamadı.'), 404
            g.video_user = admin_user
            if (
                request.method in ('GET', 'HEAD')
                and request.headers.get('Sec-Fetch-Site') not in (None, '', 'same-origin', 'none')
            ):
                return jsonify(error='Geçersiz istek kaynağı.'), 403
        # 4. Write-method body validation: return 404 first for genuinely unknown routes
        # so nonexistent paths match stealth /admin and /api/admin/* 404 behavior.
        if request.method in ('POST', 'PUT', 'PATCH', 'DELETE'):
            if request.url_rule is None and isinstance(request.routing_exception, NotFound):
                api_prefixes = tuple(p for p in (f'{base}/api/', '/api/', f'{base}/internal/', '/internal/') if p)
                if req_path.startswith(api_prefixes):
                    return jsonify(error='Aradığın uç nokta bulunamadı.'), 404
                return _generic_html_404()
            is_avatar_upload = request.method == 'POST' and request.path in (base + '/api/profile/avatar', base + '/api/profile/cover')
            is_avatar_delete = request.method == 'DELETE' and request.path in (base + '/api/profile/avatar', base + '/api/profile/cover')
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
                starts_guest_flow = request.path in (base + '/api/session', base + '/api/inspect', base + '/api/music/search')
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
            base + '/api/auth/request-password-reset',
            base + '/api/auth/verify-reset-token',
            base + '/api/auth/reset-password',
            base + '/api/auth/2fa/verify',
            base + '/api/auth/2fa/resend',
            base + '/api/support',
        )
        if request.path.startswith(base + '/api/') and request.path not in public_auth:
            if request.path.startswith(base + '/api/admin/'):
                if g.shortcut_request or is_non_browser_session_request() or not (g.video_user and g.video_user.get('is_admin')):
                    return jsonify(error='Aradığın uç nokta bulunamadı.'), 404
            is_browser_only_endpoint = (
                request.path.startswith(base + '/api/security/')
                or request.path == base + '/api/shortcut-key'
                or request.path.startswith(base + '/api/account/')
                or request.path == base + '/api/sessions'
                or request.path.startswith(base + '/api/sessions/')
                or request.path == base + '/api/subscription'
                or request.path.startswith(base + '/api/subscription/')
                or (
                    request.method in ('POST', 'PUT', 'PATCH', 'DELETE')
                    and (request.path == base + '/api/profile' or request.path.startswith(base + '/api/profile/'))
                )
            )
            if is_browser_only_endpoint and is_non_browser_session_request():
                return jsonify(error='Bu güvenlik işlemi yalnızca tarayıcı oturumuyla yapılabilir.'), 403
            if not session.get('authenticated'):
                if g.shortcut_request:
                    if shortcut_token or authorization:
                        return jsonify(error='Kestirme anahtarın geçersiz veya iptal edilmiş. Hesabına girip Ayarlar → Bağlantılar bölümünden yeni anahtar oluştur.', upgrade=True), 401
                    return jsonify(error='Kestirme için bir API anahtarı gerekiyor. Ücretsiz kayıt olup ayarlardan anahtarını alabilirsin.', upgrade=True), 401
                if not session.get('owner'):
                    return jsonify(error='Oturumun sonlandı veya geçersiz. Tekrar giriş yap.'), 401
                guest_allowed = (
                    base + '/api/language',
                    base + '/api/inspect',
                    base + '/api/music/search',
                    base + '/api/jobs',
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
        if (
            user
            and user['remember']
            and ctx.COOKIE in request.cookies
            and not getattr(g, 'auth_cookie_mutated', False)
            and request.path not in (base + '/api/logout', base + '/api/login', base + '/api/sessions/revoke')
        ):
            # Browsers cap cookie lifetimes. Renew at most once per day instead of every poll.
            now_ts = int(time.time())
            if now_ts - int(session.get('_cookie_renewed') or 0) >= 86400:
                session['_cookie_renewed'] = now_ts
                response.set_cookie(
                    ctx.COOKIE, request.cookies[ctx.COOKIE], max_age=ctx.COOKIE_DAYS * 86400,
                    secure=True, httponly=True, samesite='Strict', path='/',
                )
        p_path = request.path or ''
        public_brand_asset_paths = {
            '/favicon.ico', '/static/favicon.ico', '/static/linkten.svg',
            '/static/icon-192.png', '/static/icon-512.png',
        }
        if base:
            public_brand_asset_paths.update({
                f'{base}/favicon.ico', f'{base}/static/favicon.ico', f'{base}/static/linkten.svg',
                f'{base}/static/icon-192.png', f'{base}/static/icon-512.png',
            })
        og_prefixes = ('/static/og-', '/static/og/')
        if base:
            og_prefixes += (f'{base}/static/og-', f'{base}/static/og/')
        cacheable_og = p_path.startswith(og_prefixes) and response.status_code == 200
        cacheable_brand_asset = p_path in public_brand_asset_paths and response.status_code == 200
        cacheable_static = p_path.startswith((base + '/static/', '/static/')) and request.args.get('v') and response.status_code == 200
        cacheable_admin_static = p_path.startswith(base + '/admin/assets/') and request.args.get('v') and response.status_code == 200
        cacheable_avatar = p_path in (base + '/api/profile/avatar', base + '/api/profile/cover') and request.method == 'GET' and request.args.get('v') and response.status_code == 200
        cacheable_public_avatar = bool(getattr(g, 'public_profile_avatar', False)) and request.method == 'GET' and request.args.get('v') and response.status_code == 200
        response.headers['Cache-Control'] = (
            'public, max-age=86400' if (cacheable_og or cacheable_brand_asset) else
            'public, max-age=31536000, immutable' if cacheable_static else
            'public, max-age=3600' if cacheable_public_avatar else
            'private, max-age=86400' if (cacheable_admin_static or cacheable_avatar) else 'no-store'
        )
        response.headers['X-Content-Type-Options'] = 'nosniff'
        response.headers['Referrer-Policy'] = 'no-referrer'
        response.headers['X-Frame-Options'] = 'DENY'
        legal_paths = {
            '/gizlilik', '/kullanim', '/kullanim-sartlari', '/destek',
            f'{base}/gizlilik', f'{base}/kullanim', f'{base}/kullanim-sartlari', f'{base}/destek',
        }
        indexable_paths = {
            '/', f'{base}/' if base else '/',
            *legal_paths,
        }
        en_paths = set()
        for _sub_lang in landing_pages.SUBFOLDER_LANGS:
            indexable_paths.add(f'/{_sub_lang}/')
            en_paths.add(f'/{_sub_lang}/')
            if base:
                indexable_paths.add(f'{base}/{_sub_lang}/')
                en_paths.add(f'{base}/{_sub_lang}/')
        for _lslug in landing_pages.landing_slugs():
            indexable_paths.add(f'/{_lslug}')
            if base:
                indexable_paths.add(f'{base}/{_lslug}')
            for _sub_lang in landing_pages.SUBFOLDER_LANGS:
                _loc_slug = landing_pages.slug_for_lang(_lslug, _sub_lang)
                if _loc_slug:
                    indexable_paths.add(f'/{_sub_lang}/{_loc_slug}')
                    en_paths.add(f'/{_sub_lang}/{_loc_slug}')
                    if base:
                        indexable_paths.add(f'{base}/{_sub_lang}/{_loc_slug}')
                        en_paths.add(f'{base}/{_sub_lang}/{_loc_slug}')
        indexnow_file = f'{seo.INDEXNOW_KEY}.txt'
        crawler_meta_paths = {
            '/robots.txt', '/sitemap.xml', '/sitemap-main.xml', '/llms.txt', '/google9b2f092985eae17c.html', '/BingSiteAuth.xml', f'/{indexnow_file}',
            f'{base}/robots.txt', f'{base}/sitemap.xml', f'{base}/sitemap-main.xml', f'{base}/llms.txt', f'{base}/google9b2f092985eae17c.html', f'{base}/BingSiteAuth.xml', f'{base}/{indexnow_file}',
        }
        if p_path in crawler_meta_paths and response.status_code == 200:
            response.headers['Cache-Control'] = 'public, max-age=3600'
            response.headers.pop('X-Robots-Tag', None)
        elif cacheable_og or cacheable_brand_asset:
            response.headers.pop('X-Robots-Tag', None)
        elif response.status_code == 200 and (p_path in indexable_paths or bool(getattr(g, 'indexable_public_page', False))):
            allow_en = p_path not in legal_paths and p_path not in en_paths and not bool(getattr(g, 'indexable_public_page', False))
            if seo.is_indexable_query(request.args, allow_en=allow_en):
                response.headers['X-Robots-Tag'] = 'index, follow'
                if (
                    request.method in ('GET', 'HEAD')
                    and not user
                    and ctx.COOKIE not in request.cookies
                    and 'Set-Cookie' not in response.headers
                ):
                    if i18n.LANG_COOKIE in request.cookies:
                        response.headers['Cache-Control'] = 'private, max-age=60'
                    else:
                        response.headers['Cache-Control'] = 'public, max-age=300, stale-while-revalidate=600'
            else:
                if 'reset' in request.args:
                    response.headers['X-Robots-Tag'] = 'noindex, nofollow'
                    response.headers['Cache-Control'] = 'private, no-store'
                else:
                    response.headers['X-Robots-Tag'] = 'noindex, follow'
        elif response.status_code in (301, 308):
            response.headers.pop('X-Robots-Tag', None)
        else:
            response.headers['X-Robots-Tag'] = 'noindex, nofollow'
        response.headers['Permissions-Policy'] = 'camera=(), microphone=(), geolocation=(), payment=(), clipboard-write=(self)'
        avatar_data = ' data:' if getattr(g, 'inline_home_avatar', False) else ''
        req_lang = i18n.get_request_lang()
        is_attachment = str(response.headers.get('Content-Disposition') or '').lower().startswith('attachment')
        if (
            req_lang != i18n.DEFAULT_LANG
            and not response.direct_passthrough
            and response.is_json
            and not is_attachment
            and p_path.startswith(base + '/api/')
            and not p_path.endswith(('/export', '/file'))
        ):
            data = response.get_json(silent=True)
            if data is not None:
                translated = i18n.translate_api_payload(data, req_lang)
                if translated != data:
                    response.set_data(json.dumps(translated, ensure_ascii=False))
        if (
            response.status_code != 404
            and isinstance(user, dict)
            and user.get('is_admin')
            and (p_path in (base + '/admin', '/admin') or p_path.startswith((base + '/admin/', '/admin/', base + '/api/admin/', '/api/admin/')))
        ):
            response.headers['Content-Security-Policy'] = (
                "default-src 'self'; "
                "script-src 'self'; "
                "style-src 'self'; "
                "img-src 'self'; "
                "font-src 'self'; "
                "connect-src 'self'; "
                "object-src 'none'; "
                "base-uri 'self'; "
                "frame-ancestors 'none'; "
                "form-action 'self'"
            )
            return response
        response.headers['Content-Security-Policy'] = (
            f"default-src 'self'; img-src 'self' https:{avatar_data}; media-src 'self' https:; "
            "style-src 'self' 'unsafe-inline' https://accounts.google.com; "
            "script-src 'self' https://accounts.google.com/gsi/client https://static.cloudflareinsights.com; "
            "frame-src https://accounts.google.com/gsi/; "
            "connect-src 'self' https://accounts.google.com/gsi/ https://cloudflareinsights.com; "
            "object-src 'none'; frame-ancestors 'none'; "
            "base-uri 'self'; form-action 'self'"
        )
        return response

    def _lang_pref_for_request(user=None):
        if isinstance(user, dict):
            return i18n.normalize_lang_choice(
                request.cookies.get(i18n.LANG_COOKIE)
                or user.get('lang')
                or (user.get('preferences') or {}).get('lang')
            )
        return i18n.normalize_lang_choice(request.cookies.get(i18n.LANG_COOKIE))

    def _serve_html(filename, *, user=None, transform=None, post_transform=None, slim_payload=False, static_vary=False):
        raw_html = (ctx.ROOT / 'static' / filename).read_text(encoding='utf-8')
        if transform:
            raw_html = transform(raw_html)
        if isinstance(user, dict):
            g.video_user = user
        lang = i18n.get_request_lang()
        pref = _lang_pref_for_request(user)
        rendered = i18n.translate_html_document(raw_html, lang, preference=pref, slim_payload=slim_payload)
        if post_transform:
            rendered = post_transform(rendered)
        response = Response(rendered, mimetype='text/html')
        if static_vary:
            response.vary.update(('Accept-Encoding', 'Cookie'))
        else:
            response.vary.update(('Cookie', 'Accept', 'Accept-Language', 'CF-IPCountry', 'Sec-Fetch-Mode'))
        return response

    @flask_app.post(base + '/api/language')
    def set_language():
        payload = request.get_json() or {}
        raw_lang = str(payload.get('lang') if payload.get('lang') is not None else '').strip().lower()
        allowed = ('auto',) + i18n.supported_codes()
        if raw_lang not in allowed:
            return jsonify(error='Geçerli bir dil seç.'), 400
        user = getattr(g, 'video_user', None)
        if user:
            try:
                ctx.accounts.update_preferences(user['id'], {'lang': raw_lang})
            except ValueError as error:
                return jsonify(error=str(error)), 400
        effective = i18n.resolve_lang(
            cookie_val=raw_lang if raw_lang != 'auto' else None,
            user_pref=raw_lang,
            accept_lang=request.headers.get('Accept-Language'),
            country=request.headers.get('CF-IPCountry'),
        )
        g.lang = effective
        resp = jsonify(ok=True, lang=effective, preference=raw_lang, lang_preference=raw_lang)
        cookie_secure = bool(request.is_secure)
        if raw_lang != 'auto':
            resp.set_cookie(
                i18n.LANG_COOKIE, raw_lang, max_age=ctx.COOKIE_DAYS * 86400,
                secure=cookie_secure, httponly=False, samesite='Lax', path='/',
            )
        else:
            resp.delete_cookie(i18n.LANG_COOKIE, path='/', secure=cookie_secure, samesite='Lax')
        return resp

    def _public_home_prefix():
        host_only = (request.host or '').lower().split(':', 1)[0]
        is_root_domain = (
            host_only in ('linkten.app', 'www.linkten.app')
            and bool(request.is_secure)
        )
        if not base or is_root_domain:
            return '/'
        if (request.path or '').startswith(base + '/'):
            return base.rstrip('/') + '/'
        return '/'

    def _render_home_or_landing(landing_slug=None, *, forced_lang=None):
        home_prefix = _public_home_prefix()
        req_query_lang = i18n.normalize_lang(request.args.get('lang'))
        if (
            forced_lang is None
            and request.method in ('GET', 'HEAD')
            and req_query_lang in landing_pages.SUBFOLDER_LANGS
            and seo.is_indexable_query(request.args, allow_en=True)
        ):
            if landing_slug:
                loc_slug = landing_pages.slug_for_lang(landing_slug, req_query_lang)
                if loc_slug:
                    return redirect(f'{home_prefix}{req_query_lang}/{loc_slug}', code=301)
            else:
                return redirect(f'{home_prefix}{req_query_lang}/', code=301)

        page_indexable = seo.is_indexable_query(request.args, allow_en=forced_lang is None)
        canonical_lang = forced_lang or (i18n.DEFAULT_LANG if page_indexable and not req_query_lang else None)
        if canonical_lang:
            g.forced_lang = canonical_lang
            g.lang = canonical_lang

        user = None
        is_navigation = request.headers.get('Sec-Fetch-Mode') == 'navigate'
        wants_html = any(mime == 'text/html' and weight > 0 for mime, weight in request.accept_mimetypes)
        # The offline cache requests an explicit public shell. Older workers
        # precached the root with Accept: */*, so they also receive the shell.
        if request.method == 'GET' and request.args.get('shell') != '1' and (is_navigation or wants_html):
            user = ctx.accounts.authenticate(request.cookies.get(ctx.COOKIE))
        explicit_lang = forced_lang or request.args.get('lang')
        if forced_lang in landing_pages.SUBFOLDER_LANGS:
            loc_slug = landing_pages.slug_for_lang(landing_slug, forced_lang) if landing_slug else None
            current_lang_path = f'{home_prefix}{forced_lang}/{loc_slug}' if loc_slug else f'{home_prefix}{forced_lang}/'
        else:
            current_lang_path = None

        def _apply_seo(html, lang):
            if canonical_lang:
                html = html.replace('class="home-page"', 'class="home-page" data-canonical-lang', 1)
            if landing_slug:
                html = seo.apply_landing_seo(
                    html,
                    slug=landing_slug,
                    lang=lang,
                    explicit_lang=explicit_lang,
                    indexable=page_indexable,
                )
            else:
                html = seo.apply_home_seo(
                    html,
                    lang=lang,
                    explicit_lang=explicit_lang,
                    indexable=page_indexable,
                )
            if 'reset' in request.args:
                html = html.replace('<meta name="robots" content="noindex, follow">',
                                    '<meta name="robots" content="noindex, nofollow">', 1)
            if forced_lang in landing_pages.SUBFOLDER_LANGS and current_lang_path:
                html = seo.apply_lang_route_base(
                    html,
                    base_href=home_prefix,
                    current_path=current_lang_path,
                    lang_home_href=f'{forced_lang}/',
                    lang=forced_lang,
                )
            return html

        if user:
            g.video_user = user
            lang = i18n.get_request_lang()
            payload = i18n.translate_api_payload(initial_home(ctx, user), lang)
            account = payload['account']
            g.inline_home_avatar = (account.get('avatar_url') or '').startswith('data:image/webp;base64,')
            preferences = account.get('preferences') or {}
            theme = preferences.get('theme') if preferences.get('configured') else None
            attrs = ' data-home-initial'
            if theme in ('light', 'dark', 'system'):
                attrs += f' data-account-theme="{theme}"'
            bootstrap = json.dumps(payload, separators=(',', ':')).replace('<', r'\u003c')

            def _apply_home(html):
                html = _apply_seo(html, lang)
                html = html.replace('class="home-page"', 'class="home-page"' + attrs, 1)
                if account.get('is_vip'):
                    html = re.sub(
                        r'(<a class="brand)(" href="(?:\./|(?:en|de|es|fr|pt)/)"[^>]*>\s*<img src="static/linkten\.svg\?v=\d+" width="36" height="36" alt="">Linkten)',
                        r'\1 is-plus\2<span class="brand-plus" aria-hidden="true">+</span>',
                        html,
                        count=1,
                    )
                return html.replace('<!-- akis-home-data -->', f'<script id="akisHomeData" type="application/json">{bootstrap}</script>', 1)

            return _serve_html('index.html', user=user, post_transform=_apply_home)

        def _apply_guest_home(html):
            return _apply_seo(html, i18n.get_request_lang())

        return _serve_html(
            'index.html',
            post_transform=_apply_guest_home,
            slim_payload=bool(canonical_lang),
            static_vary=bool(canonical_lang and i18n.LANG_COOKIE not in request.cookies),
        )

    @flask_app.get(base + '/')
    def index():
        return _render_home_or_landing()

    for _sub_lang in landing_pages.SUBFOLDER_LANGS:
        def _make_lang_home(_l=_sub_lang):
            def _view():
                return _render_home_or_landing(forced_lang=_l)
            return _view

        def _make_lang_home_noslash(_l=_sub_lang):
            def _view():
                return redirect(f'{_public_home_prefix()}{_l}/', code=301)
            return _view

        flask_app.add_url_rule(f'/{_sub_lang}', f'{_sub_lang}_home_root_noslash', _make_lang_home_noslash(), methods=['GET'])
        flask_app.add_url_rule(f'/{_sub_lang}/', f'{_sub_lang}_home_root', _make_lang_home(), methods=['GET'])
        if base:
            flask_app.add_url_rule(f'{base}/{_sub_lang}', f'{_sub_lang}_home_base_noslash', _make_lang_home_noslash(), methods=['GET'])
            flask_app.add_url_rule(f'{base}/{_sub_lang}/', f'{_sub_lang}_home_base', _make_lang_home(), methods=['GET'])

    for _landing_slug in landing_pages.landing_slugs():
        def _make_landing_view(_s=_landing_slug):
            def _view():
                return _render_home_or_landing(landing_slug=_s)
            return _view

        def _make_landing_slash(_s=_landing_slug):
            def _slash():
                return redirect(f'{_public_home_prefix()}{_s}', code=301)
            return _slash

        flask_app.add_url_rule(f'/{_landing_slug}', f'landing_root_{_landing_slug}', _make_landing_view(), methods=['GET'])
        flask_app.add_url_rule(f'/{_landing_slug}/', f'landing_root_slash_{_landing_slug}', _make_landing_slash(), methods=['GET'])
        if base:
            flask_app.add_url_rule(f'{base}/{_landing_slug}', f'landing_base_{_landing_slug}', _make_landing_view(), methods=['GET'])
            flask_app.add_url_rule(f'{base}/{_landing_slug}/', f'landing_base_slash_{_landing_slug}', _make_landing_slash(), methods=['GET'])

        for _sub_lang in landing_pages.SUBFOLDER_LANGS:
            _loc_slug = landing_pages.slug_for_lang(_landing_slug, _sub_lang)
            if not _loc_slug:
                continue

            def _make_loc_landing_view(_s=_landing_slug, _l=_sub_lang):
                def _view():
                    return _render_home_or_landing(landing_slug=_s, forced_lang=_l)
                return _view

            def _make_loc_landing_slash(_ls=_loc_slug, _l=_sub_lang):
                def _slash():
                    return redirect(f'{_public_home_prefix()}{_l}/{_ls}', code=301)
                return _slash

            flask_app.add_url_rule(f'/{_sub_lang}/{_loc_slug}', f'{_sub_lang}_landing_root_{_loc_slug}', _make_loc_landing_view(), methods=['GET'])
            flask_app.add_url_rule(f'/{_sub_lang}/{_loc_slug}/', f'{_sub_lang}_landing_root_slash_{_loc_slug}', _make_loc_landing_slash(), methods=['GET'])
            if base:
                flask_app.add_url_rule(f'{base}/{_sub_lang}/{_loc_slug}', f'{_sub_lang}_landing_base_{_loc_slug}', _make_loc_landing_view(), methods=['GET'])
                flask_app.add_url_rule(f'{base}/{_sub_lang}/{_loc_slug}/', f'{_sub_lang}_landing_base_slash_{_loc_slug}', _make_loc_landing_slash(), methods=['GET'])

    guides.register_guide_routes(flask_app, base=base)

    def _member_page(filename):
        """Serve an authenticated static page or redirect guests back to the main page."""
        user = ctx.accounts.authenticate(request.cookies.get(ctx.COOKIE))
        if not user:
            target = (request.path or '').rstrip('/').rsplit('/', 1)[-1]
            if target in ('gecmis', 'ayarlar', 'profil'):
                return redirect(f'./?auth=1&next={target}')
            return redirect('./?auth=1')
        return _serve_html(filename, user=user)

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
        viewer = ctx.accounts.authenticate(request_cookie_token())
        if viewer:
            g.video_user = viewer
        data = ctx.accounts.public_profile(username, viewer_id=(viewer['id'] if viewer else None))
        is_owner = bool(viewer and data and viewer['id'] == data['id'])
        if not data or (not data['profile_public'] and not is_owner):
            base_href = (base.rstrip('/') + '/') if base else '/'
            resp = Response(
                profile_view.render_not_found(base_href=base_href, lang=i18n.get_request_lang(), kind='profile'),
                status=404,
                mimetype='text/html',
            )
            resp.vary.update(('Cookie', 'Accept-Language'))
            return resp
        if data['avatar_version'] and not avatar_media.avatar_exists(ctx.DATA, data['id']):
            data['avatar_version'] = 0
        if data.get('cover_version') and not avatar_media.cover_exists(ctx.DATA, data['id']):
            data['cover_version'] = 0
        if data['profile_public']:
            g.indexable_public_page = True
        resp = Response(
            profile_view.render_public_profile(
                data,
                is_owner=is_owner,
                is_public=data['profile_public'],
                is_authenticated=bool(viewer),
                lang=i18n.get_request_lang(),
            ),
            mimetype='text/html',
        )
        resp.vary.update(('Cookie', 'Accept-Language'))
        return resp

    @flask_app.get(base + '/@<username>/')
    def public_profile_page_slash(username):
        clean = username.strip().lower()
        if not re.fullmatch(r'[a-z0-9][a-z0-9._-]{1,28}[a-z0-9]', clean):
            viewer = ctx.accounts.authenticate(request_cookie_token())
            if viewer:
                g.video_user = viewer
            base_href = (base.rstrip('/') + '/') if base else '/'
            resp = Response(
                profile_view.render_not_found(base_href=base_href, lang=i18n.get_request_lang(), kind='profile'),
                status=404,
                mimetype='text/html',
            )
            resp.vary.update(('Cookie', 'Accept-Language'))
            return resp
        return redirect(f'../@{clean}', code=301)

    @flask_app.get(base + '/@<username>/avatar')
    def public_profile_avatar(username):
        data = ctx.accounts.public_avatar_info(username)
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

    @flask_app.get(base + '/@<username>/cover')
    def public_profile_cover(username):
        data = ctx.accounts.public_avatar_info(username)
        viewer = ctx.accounts.authenticate(request_cookie_token())
        is_owner = bool(viewer and data and viewer['id'] == data['id'])
        if not data or (not data['profile_public'] and not is_owner) or not data.get('cover_version'):
            return ('', 404)
        try:
            path = avatar_media.cover_path(ctx.DATA, data['id'])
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
            "User-agent: *\n"
            "Allow: /\n"
            "Disallow: /api/\n"
            "Disallow: /indir/\n"
            "Disallow: /s/\n"
            "Disallow: /profil\n"
            "Disallow: /ayarlar\n"
            "Disallow: /gecmis\n"
            "Disallow: /offline\n"
            "Sitemap: https://linkten.app/sitemap.xml\n"
        )
        return Response(policy, mimetype='text/plain')

    @flask_app.get('/sitemap.xml')
    @flask_app.get('/sitemap-main.xml')
    @flask_app.get(base + '/sitemap.xml')
    @flask_app.get(base + '/sitemap-main.xml')
    def sitemap():
        return Response(seo.build_sitemap_xml(), mimetype='application/xml')

    @flask_app.get('/google9b2f092985eae17c.html')
    @flask_app.get(base + '/google9b2f092985eae17c.html')
    def google_site_verification():
        return Response('google-site-verification: google9b2f092985eae17c.html', mimetype='text/html')

    @flask_app.get('/BingSiteAuth.xml')
    @flask_app.get(base + '/BingSiteAuth.xml')
    def bing_site_auth():
        return send_file(ctx.ROOT / 'static' / 'BingSiteAuth.xml', mimetype='application/xml')

    @flask_app.get(f'/{seo.INDEXNOW_KEY}.txt')
    @flask_app.get(f'{base}/{seo.INDEXNOW_KEY}.txt')
    def indexnow_key_file():
        return Response(seo.INDEXNOW_KEY, mimetype='text/plain')

    @flask_app.get('/llms.txt')
    @flask_app.get(base + '/llms.txt')
    def llms_txt():
        return Response(seo.build_llms_txt(), mimetype='text/plain')

    @flask_app.get('/favicon.ico')
    @flask_app.get(base + '/favicon.ico')
    def favicon():
        ico_path = ctx.ROOT / 'static' / 'favicon.ico'
        if ico_path.is_file():
            return send_file(ico_path, mimetype='image/x-icon')
        return send_file(ctx.ROOT / 'static' / 'icon-192.png', mimetype='image/png')

    @flask_app.get(base + '/offline')
    def offline_page():
        return _serve_html('offline.html')

    @flask_app.get(base + '/sw.js')
    def service_worker():
        return send_file(ctx.ROOT / 'static' / 'sw.js', mimetype='application/javascript')

    _PREFIX_BLOCKED_FIRST_SEGMENTS = frozenset({
        'api', 'admin', 'static', 's', 'internal', 'indir', 'en', 'de', 'es', 'fr', 'pt',
        'rehber', 'llms.txt',
        'gecmis', 'ayarlar', 'profil', 'gizlilik', 'kullanim',
        'kullanim-sartlari', 'destek', 'offline', 'sw.js',
        'robots.txt', 'sitemap.xml', 'sitemap-main.xml', 'favicon.ico',
    })

    def _resolve_prefix_shortcut_url(raw_target, raw_query=''):
        """Safely reconstruct and validate a media URL from a prefix-shortcut path like /https://youtu.be/..."""
        cleaned = str(raw_target or '').strip().lstrip('/')
        if not cleaned or len(cleaned) > 2048:
            return None
        first_seg = cleaned.split('/', 1)[0].lower()
        if not first_seg or first_seg.startswith('@') or first_seg in _PREFIX_BLOCKED_FIRST_SEGMENTS:
            return None
        low = cleaned.lower()
        if low.startswith('https://'):
            candidate = 'https://' + cleaned[8:]
        elif low.startswith('http://'):
            candidate = 'https://' + cleaned[7:]
        elif low.startswith('https:/'):
            candidate = 'https://' + cleaned[7:].lstrip('/')
        elif low.startswith('http:/'):
            candidate = 'https://' + cleaned[6:].lstrip('/')
        elif first_seg in getattr(ctx, 'HOSTS', ()):
            candidate = 'https://' + cleaned
        else:
            return None
        query_str = str(raw_query or '').strip()
        if query_str and '?' not in candidate:
            candidate = f'{candidate}?{query_str}'
        try:
            canonical_url, _platform = ctx.validate_url(candidate)
        except (ValueError, TypeError, OSError):
            return None
        return canonical_url

    def _prefix_shortcut_redirect(req_path):
        raw_target = req_path or ''
        if base and raw_target.startswith(base + '/'):
            raw_target = raw_target[len(base) + 1:]
        raw_query = (request.query_string or b'').decode('utf-8', 'ignore')
        canonical_url = _resolve_prefix_shortcut_url(raw_target, raw_query)
        if not canonical_url:
            return None
        host_only = (request.host or '').lower().split(':', 1)[0]
        is_root_domain = (
            host_only in ('linkten.app', 'www.linkten.app')
            and bool(request.is_secure)
        )
        home_prefix = '/' if (not base or is_root_domain) else (base.rstrip('/') + '/')
        resp = redirect(f'{home_prefix}?url={quote(canonical_url, safe="")}', code=302)
        resp.headers['Cache-Control'] = 'no-store'
        resp.headers['X-Robots-Tag'] = 'noindex, nofollow'
        return resp

    @flask_app.errorhandler(404)
    def not_found_error(_error):
        path = request.path or ''
        api_prefixes = tuple(p for p in (f'{base}/api/', '/api/', f'{base}/internal/', '/internal/') if p)
        if path.startswith(api_prefixes):
            return jsonify(error='Aradığın uç nokta bulunamadı.'), 404
        if request.method in ('GET', 'HEAD'):
            shortcut_resp = _prefix_shortcut_redirect(path)
            if shortcut_resp is not None:
                return shortcut_resp
        return _generic_html_404()

    ctx.is_allowed_extension_origin = is_allowed_extension_origin
    ctx.is_extension_request = is_extension_request
    ctx.is_non_browser_session_request = is_non_browser_session_request
    ctx.generic_html_404 = _generic_html_404
    ctx.request_cookie_token = request_cookie_token
