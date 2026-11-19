"""Flask web application assembly, security hooks, and lifecycle coordination for Akış."""

import hmac
import ipaddress
import os
import re
import secrets
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from datetime import timedelta
from pathlib import Path
from urllib.parse import urlsplit

from flask import Flask, Response, g, jsonify, redirect, request, send_file, session
from werkzeug.middleware.proxy_fix import ProxyFix

from akis.accounts import Accounts, COOKIE, COOKIE_DAYS, email_address
from akis.config import (
    ACTIVE,
    BAD_WARP_PREFIXES,
    BASE,
    DOMAINS,
    GUEST_DISK_BYTES,
    GUEST_GLOBAL_PENDING,
    GUEST_IP_PENDING,
    GUEST_MAX_DURATION,
    GUEST_PENDING,
    HOSTS,
    MAX_BYTES,
    MAX_EPHEMERAL_COOKIE_BYTES,
    MEMBER_DISK_BYTES,
    MEMBER_PENDING,
    MIN_FREE_BYTES,
    PLATFORM_COOKIE_DOMAINS,
    PREWARM_MAX_BYTES,
    PREWARM_MAX_SECONDS,
    TTL,
    load_runtime_env,
)
from akis.download_errors import DownloadError, TransientError
from akis.ephemeral_cookies import (
    clear_ephemeral_cookies as _clear_ephemeral_cookies,
    sanitize_ephemeral_cookies,
    store_ephemeral_cookies as _store_ephemeral_cookies,
    strip_cookie_secrets as _strip_cookie_secrets,
    with_ephemeral_cookie_file as _with_ephemeral_cookie_file,
)
from akis.extractor_pool import (
    acquire_secondary_extractor as _acquire_secondary_extractor_impl,
    build_command,
    kill_proc as _kill_proc_impl,
    release_secondary_extractor as _release_secondary_extractor_impl,
    rotate_youtube_proxy as _rotate_youtube_proxy_impl,
    start_extractor_proc as _start_extractor_proc_impl,
    stop_extractor as _stop_extractor_impl,
    warm_extractor as _warm_extractor_impl,
    warp_exit_ip as _warp_exit_ip_impl,
)
from akis.instagram_photos import prepare_images
from akis.ios_media import prepare_photos
from akis.job_state import JobQueue, JobState
from akis.legal import register_legal
from akis.mailer import send_verification_email
from akis.media import extension, output_options
from akis.network_guard import validate_destination
from akis.pipeline import (
    admit_work as _admit_work_impl,
    check_job_access as _check_job_access_impl,
    cleaner_loop,
    invalidate_member_jobs as _invalidate_member_jobs_impl,
    job_error_fields as _job_error_fields,
    job_expired as _job_expired_impl,
    job_output_exists,
    owner_bytes as _owner_bytes_impl,
    prepare_audio_preview as _prepare_audio_preview_impl,
    process_job as _process_job_impl,
    restore_jobs as _restore_jobs_impl,
    worker_loop,
)
from akis.process_runner import exec_managed_process, run_managed_process
from akis.prewarm import (
    cancel_prewarm as _cancel_prewarm_impl,
    maybe_prewarm as _maybe_prewarm_impl,
    prewarm_matches as _prewarm_matches,
    run_prewarm as _run_prewarm_impl,
    try_adopt_prewarm as _try_adopt_prewarm_impl,
)
from akis.progress_info import update_progress
from akis.reuse import reuse_images, reuse_metadata, reuse_output
from akis.routes.auth import register_auth
from akis.routes.jobs import register_jobs
from akis.routes.shortcuts import register_shortcuts
from akis.url_validation import resolve_facebook_share_url as _resolve_facebook_share_url_impl, validate_url, video_key


class Cancelled(Exception):
    pass


class SizeLimitError(ValueError):
    pass


class JoinPrompt(ValueError):
    """A guest reached a membership limit; the UI offers a friendly sign-up shortcut."""


class GuestSizeLimit(SizeLimitError, JoinPrompt):
    """Guest file-size cap: still retryable with a lower quality, but nudges sign-up."""


def join_response(error, code=429):
    return jsonify(error=str(error), upgrade=True), code


ROOT = Path(__file__).resolve().parent.parent
_runtime = load_runtime_env(ROOT)
DATA = _runtime['DATA']
MEMBERS_ADMIN_KEY = _runtime['MEMBERS_ADMIN_KEY']
YTDLP = _runtime['YTDLP']
FFMPEG = _runtime['FFMPEG']
DENO = _runtime['DENO']
YOUTUBE_COOKIES = _runtime['YOUTUBE_COOKIES']
YOUTUBE_PROXY = _runtime['YOUTUBE_PROXY']
GOOGLE_CLIENT_ID = _runtime['GOOGLE_CLIENT_ID']
NGINX_ACCEL = _runtime['NGINX_ACCEL']
DOWNLOAD_RATE = _runtime['DOWNLOAD_RATE']
EXTENSION_IDS = _runtime['EXTENSION_IDS']
YTDLP_WORKER_PYTHON = _runtime['YTDLP_WORKER_PYTHON']
EXTRACTOR_POOL_SIZE = _runtime['EXTRACTOR_POOL_SIZE']
WARP_CLI = _runtime['WARP_CLI']

app = Flask(__name__, static_folder=str(ROOT / 'static'), static_url_path=BASE + '/static')
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1)
app.secret_key = os.environ['SESSION_SECRET']
app.config.update(
    MAX_CONTENT_LENGTH=65536,
    SESSION_COOKIE_NAME='video_panel',
    SESSION_COOKIE_SECURE=True,
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SAMESITE='Strict',
    SESSION_COOKIE_PATH=BASE,
    PERMANENT_SESSION_LIFETIME=timedelta(hours=12),
)

accounts = Accounts(DATA / 'members.sqlite3')
login_slots = threading.BoundedSemaphore(2)
extractor_worker = None
extractor_lock = threading.Lock()
_extractor_pool = []
_extractor_pool_lock = threading.Lock()
jobs = {}
lock = threading.RLock()
state = JobState(DATA / 'jobs.sqlite3')
work = JobQueue(jobs, state)
_prewarms = {}
_ephemeral_cookies = {}
last_maintenance = 0

_CTX = sys.modules[__name__]
# Keep stdlib submodules on module scope for test patching compatibility.
_ = (signal, socket, urllib)


def store_ephemeral_cookies(job_id, cookie_text):
    return _store_ephemeral_cookies(_CTX, job_id, cookie_text)


def clear_ephemeral_cookies(job_id):
    return _clear_ephemeral_cookies(_CTX, job_id)


def with_ephemeral_cookie_file(job_id, directory):
    return _with_ephemeral_cookie_file(_CTX, job_id, directory)


def resolve_facebook_share_url(url):
    return _resolve_facebook_share_url_impl(
        url,
        validate_destination_fn=_CTX.validate_destination,
        validate_url_fn=_CTX.validate_url,
    )


def _resolve_job_url(job):
    """Return the extractor-ready URL for a job, resolving Facebook share redirects once."""
    if job.get('platform') != 'Facebook':
        return job['url']
    resolved = job.get('_resolved_url')
    if resolved:
        return resolved
    resolved = resolve_facebook_share_url(job['url'])
    job['_resolved_url'] = resolved
    return resolved


def command(url, *, playlist_items='1', cookies_file=None, skip_site_cookies=False):
    return build_command(
        _CTX, url, playlist_items=playlist_items,
        cookies_file=cookies_file, skip_site_cookies=skip_site_cookies,
    )


def _start_extractor_proc():
    return _start_extractor_proc_impl(_CTX)


def _kill_proc(proc, close_pipes=True):
    return _kill_proc_impl(_CTX, proc, close_pipes=close_pipes)


def _acquire_secondary_extractor():
    return _acquire_secondary_extractor_impl(_CTX)


def _release_secondary_extractor(proc, retire):
    return _release_secondary_extractor_impl(_CTX, proc, retire)


def stop_extractor():
    return _stop_extractor_impl(_CTX)


def warm_extractor():
    return _warm_extractor_impl(_CTX)


def warp_exit_ip(proxy_host, proxy_port):
    return _warp_exit_ip_impl(_CTX, proxy_host, proxy_port)


def rotate_youtube_proxy(directory=None, job_id=None):
    return _rotate_youtube_proxy_impl(_CTX, directory=directory, job_id=job_id)


def check_job_access(job):
    return _check_job_access_impl(_CTX, job)


def job_expired(job, now=None):
    return _job_expired_impl(_CTX, job, now=now)


def owner_bytes(owner):
    return _owner_bytes_impl(_CTX, owner)


def guest_network():
    address = ipaddress.ip_address(request.remote_addr or '127.0.0.1')
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
        address = address.ipv4_mapped
    network = str(ipaddress.ip_network(str(address) + '/64', strict=False)) if address.version == 6 else str(address)
    return hmac.new(app.secret_key.encode(), network.encode(), 'sha256').hexdigest()


def admit_work(owner, amount=1):
    return _admit_work_impl(_CTX, owner, amount=amount)


def invalidate_member_jobs(member_id, delete=False):
    return _invalidate_member_jobs_impl(_CTX, member_id, delete=delete)


def _run_managed_process(args, directory, timeout, job_id, *, cancel_check=None, track_progress=True):
    return run_managed_process(
        _CTX, args, directory, timeout, job_id,
        cancel_check=cancel_check, track_progress=track_progress,
    )


def _exec_managed_process(args, directory, timeout, job_id, *, cancel_check=None, track_progress=True):
    return exec_managed_process(
        _CTX, args, directory, timeout, job_id,
        cancel_check=cancel_check, track_progress=track_progress,
    )


def run_process(args, directory, timeout, job_id):
    return _run_managed_process(args, directory, timeout, job_id)


def _photo_extract_command(url, require_binary=False):
    python = os.environ.get('PHOTO_EXTRACT_PYTHON', str(ROOT / 'photo-runtime/bin/python'))
    if require_binary and not Path(python).is_file():
        return None
    return [python, str(ROOT / 'photo_extract.py'), url]


def _prewarm_active():
    """Start speculative preparation only when background worker threads are running."""
    return worker_thread.is_alive()


def cancel_prewarm(job_id, wait=False):
    return _cancel_prewarm_impl(_CTX, job_id, wait=wait)


def _run_prewarm(job_id, directory, entry):
    return _run_prewarm_impl(_CTX, job_id, directory, entry)


def _maybe_prewarm(job, job_id, directory, source_info):
    return _maybe_prewarm_impl(_CTX, job, job_id, directory, source_info)


def _try_adopt_prewarm(job, job_id, directory):
    return _try_adopt_prewarm_impl(_CTX, job, job_id, directory)


def process(job_id, action):
    return _process_job_impl(_CTX, job_id, action)


def prepare_audio_preview(job_id):
    return _prepare_audio_preview_impl(_CTX, job_id)


def worker(inspect_only=False):
    return worker_loop(_CTX, inspect_only=inspect_only)


def cleaner():
    return cleaner_loop(_CTX)


def restore_jobs():
    return _restore_jobs_impl(_CTX)


def is_allowed_extension_origin(origin):
    """Return True when Origin belongs to an allowed Chromium extension."""
    if not origin:
        return False
    matched = re.fullmatch(r'chrome-extension://([a-p]{32})', origin)
    if not matched:
        return False
    return not EXTENSION_IDS or matched.group(1) in EXTENSION_IDS


def is_extension_request():
    origin = request.headers.get('Origin', '')
    if origin:
        return is_allowed_extension_origin(origin)
    return (
        request.headers.get('X-Akis-Client') == 'chrome-extension'
        and request.headers.get('Sec-Fetch-Site') in (None, 'same-origin', 'none')
    )


def request_cookie_token():
    token = request.cookies.get(COOKIE, '')
    if not token and is_extension_request():
        token = request.headers.get('X-Akis-Session', '')
    return token


@app.before_request
def access():
    if request.method in ('POST', 'PUT', 'PATCH', 'DELETE'):
        origin = request.headers.get('Origin')
        ext_origin = is_allowed_extension_origin(origin)
        if origin and not ext_origin and urlsplit(origin).netloc != request.host:
            return jsonify(error='Geçersiz istek kaynağı.'), 403
        if not ext_origin and request.headers.get('Sec-Fetch-Site') not in (None, 'same-origin', 'none'):
            return jsonify(error='Geçersiz istek kaynağı.'), 403
        if request.mimetype != 'application/json':
            return jsonify(error='JSON isteği gerekli.'), 415
        body_len = request.content_length if request.content_length is not None else len(request.get_data(cache=True))
        ext_retry = is_extension_request() and bool(re.match(r'^' + re.escape(BASE) + r'/api/jobs/[a-f0-9]{32}/retry$', request.path))
        if body_len > 4096 and not ext_retry:
            return jsonify(error='İstek boyutu çok büyük.'), 413
        if not isinstance(request.get_json(silent=True), dict):
            return jsonify(error='Geçersiz istek.'), 400
    if request.path.startswith(BASE + '/api/'):
        g.shortcut_request = request.path.startswith(BASE + '/api/shortcut/')
        authorization = request.headers.get('Authorization', '').strip() if g.shortcut_request else ''
        shortcut_token = authorization[7:].strip() if authorization[:7].lower() == 'bearer ' else ''
        if g.shortcut_request:
            g.video_user = accounts.authenticate_shortcut(shortcut_token)
        else:
            g.video_user = accounts.authenticate(request_cookie_token())
        # Never accept the old shared-password session as membership authorization.
        if session.get('owner') and not str(session.get('owner')).startswith(('member:', 'guest:')):
            session.clear()
        session['authenticated'] = bool(g.video_user)
        if g.video_user:
            session['owner'] = 'member:' + g.video_user['id']
        elif not g.shortcut_request and request.cookies.get(COOKIE):
            # A present but invalid/revoked member cookie is treated as unauthenticated member attempt
            session.pop('owner', None)
        elif not g.shortcut_request:
            if not session.get('guest_id'):
                session['guest_id'] = secrets.token_hex(16)
            session['owner'] = 'guest:' + session['guest_id']
    if request.path.startswith(BASE + '/api/') and request.path not in (
        BASE + '/api/login',
        BASE + '/api/register',
        BASE + '/api/logout',
        BASE + '/api/session',
        BASE + '/api/auth/google',
        BASE + '/api/auth/send-code',
        BASE + '/api/auth/reset-password',
    ):
        if not session.get('authenticated'):
            if g.shortcut_request:
                if shortcut_token or authorization:
                    return jsonify(
                        error='Kestirme anahtarın geçersiz veya iptal edilmiş. Hesabına girip Ayarlar → Bağlantılar bölümünden yeni anahtar oluştur.',
                        upgrade=True,
                    ), 401
                return jsonify(error='Kestirme için bir API anahtarı gerekiyor. Ücretsiz kayıt olup ayarlardan anahtarını alabilirsin.', upgrade=True), 401
            if not session.get('owner'):
                return jsonify(error='Oturumun sonlandı veya geçersiz. Tekrar giriş yap.'), 401
            guest_allowed = (
                BASE + '/api/inspect',
                BASE + '/api/jobs',
                BASE + '/api/batch',
                BASE + '/api/queue/move',
                BASE + '/api/queue/cancel',
                BASE + '/api/queue/clear',
            )
            is_job_item = bool(re.match(r'^' + re.escape(BASE) + r'/api/jobs/[a-f0-9]{32}(?:/|$)', request.path))
            if not (request.path in guest_allowed or is_job_item):
                return jsonify(error='Bu bölüm üyelere özel. Ücretsiz kayıt olup tüm özellikleri açabilirsin.', upgrade=True), 401


@app.after_request
def headers(response):
    user = getattr(g, 'video_user', None)
    if user and user['remember'] and COOKIE in request.cookies and request.path not in (BASE + '/api/logout', BASE + '/api/login', BASE + '/api/sessions/revoke'):
        # Browsers cap cookie lifetimes. Renew on use; the database session has no idle/absolute timeout.
        response.set_cookie(
            COOKIE, request.cookies[COOKIE], max_age=COOKIE_DAYS * 86400,
            secure=True, httponly=True, samesite='Strict', path=BASE,
        )
    response.headers['Cache-Control'] = (
        'private, max-age=86400' if request.path.startswith(BASE + '/static/')
        and request.args.get('v') and response.status_code == 200 else 'no-store'
    )
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['Referrer-Policy'] = 'no-referrer'
    response.headers['X-Frame-Options'] = 'DENY'
    response.headers['X-Robots-Tag'] = 'noindex, nofollow'
    response.headers['Permissions-Policy'] = 'camera=(), microphone=(), geolocation=(), payment=()'
    response.headers['Content-Security-Policy'] = (
        "default-src 'self'; img-src 'self' https:; style-src 'self' 'unsafe-inline' https://accounts.google.com; "
        "script-src 'self' https://accounts.google.com/gsi/client; frame-src https://accounts.google.com/gsi/; "
        "connect-src 'self' https://accounts.google.com/gsi/; object-src 'none'; frame-ancestors 'none'; "
        "base-uri 'self'; form-action 'self'"
    )
    return response


@app.get(BASE + '/')
def index():
    return send_file(ROOT / 'static' / 'index.html')


def _member_page(filename):
    """Serve an authenticated static page or redirect guests back to the main page."""
    if not accounts.authenticate(request.cookies.get(COOKIE)):
        return redirect(BASE + '/')
    return send_file(ROOT / 'static' / filename)


@app.get(BASE + '/gecmis')
@app.get(BASE + '/gecmis/')
def history_page():
    return _member_page('history.html')


@app.get(BASE + '/ayarlar')
@app.get(BASE + '/ayarlar/')
def settings_page():
    return _member_page('settings.html')


@app.get('/robots.txt')
@app.get(BASE + '/robots.txt')
def robots():
    return Response("User-agent: *\nDisallow: /\n", mimetype='text/plain')


@app.get(BASE + '/sw.js')
def service_worker():
    return send_file(ROOT / 'static' / 'sw.js', mimetype='application/javascript')


register_legal(app, BASE)
register_auth(_CTX)
register_jobs(_CTX)
register_shortcuts(_CTX)

worker_thread = threading.Thread(target=worker, daemon=True)
worker_thread_2 = threading.Thread(target=worker, daemon=True)
inspection_thread = threading.Thread(target=worker, kwargs={'inspect_only': True}, daemon=True)


def start_background_services():
    restore_jobs()
    threading.Thread(target=warm_extractor, daemon=True).start()
    worker_thread.start()
    worker_thread_2.start()
    inspection_thread.start()
    threading.Thread(target=cleaner, daemon=True).start()


if os.environ.get('AKIS_SKIP_WORKERS') != '1':
    start_background_services()
