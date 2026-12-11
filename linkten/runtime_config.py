"""Flask app factory, environment configuration, and shared runtime primitives for Linkten."""
from datetime import timedelta
import os
from pathlib import Path
import re
import signal
import socket
import subprocess
import threading
import time
import urllib.request

from flask import Flask
from werkzeug.middleware.proxy_fix import ProxyFix

from .accounts import Accounts, COOKIE, COOKIE_DAYS, email_address
from .download_errors import DownloadError, TransientError
from .instagram_photos import prepare_images
from .ios_media import prepare_photos
from .job_state import JobQueue, JobState
from .mailer import send_ban_email, send_password_reset_email, send_security_alert_email, send_subscription_email, send_verification_email
from . import network_guard
from .network_guard import validate_destination
from .oci_downloads import OciDownloads
from .remote_client import RemoteWorkerClient, RemoteWorkerUnavailable
from .reuse import reuse_images, reuse_metadata, reuse_output

_LOOPBACK_PEERS = frozenset(('127.0.0.1', '::1', '::ffff:127.0.0.1'))


class _LoopbackProxyFix:
    """Record raw TCP peer in environ['linkten.peer_addr'] and trust X-Forwarded-* only from loopback."""

    def __init__(self, wsgi_app, **proxy_kwargs):
        self.app = wsgi_app
        self.proxied = ProxyFix(wsgi_app, **proxy_kwargs)

    def __call__(self, environ, start_response):
        peer = (environ.get('REMOTE_ADDR') or '').strip()
        environ['linkten.peer_addr'] = peer
        if peer in _LOOPBACK_PEERS:
            return self.proxied(environ, start_response)
        return self.app(environ, start_response)


def init_runtime(ctx):
    """Initialize Flask app, env settings, runtime locks/queues, and shared refs on ctx."""
    root = Path(__file__).resolve().parent.parent
    data = Path(os.environ.get('DATA_DIR', root / 'data'))
    data.mkdir(parents=True, exist_ok=True)
    base = '/indir'

    flask_app = Flask(__name__, static_folder=str(root / 'static'), static_url_path=base + '/static')
    flask_app.wsgi_app = _LoopbackProxyFix(flask_app.wsgi_app, x_for=1, x_proto=1)
    raw_secret = os.environ['SESSION_SECRET']
    if not raw_secret or not raw_secret.strip():
        raise RuntimeError('SESSION_SECRET boş olamaz.')
    flask_app.secret_key = raw_secret
    flask_app.config.update(
        MAX_CONTENT_LENGTH=6 * 1024 * 1024,
        SESSION_COOKIE_NAME='video_panel',
        SESSION_COOKIE_SECURE=True,
        SESSION_COOKIE_HTTPONLY=True,
        SESSION_COOKIE_SAMESITE='Strict',
        SESSION_COOKIE_PATH=base,
        PERMANENT_SESSION_LIFETIME=timedelta(hours=12),
    )

    jobs = {}
    lock = threading.RLock()
    job_cv = threading.Condition(lock)
    state = JobState(data / 'jobs.sqlite3')
    global_queue_max = max(120, min(500, int(os.environ.get('AKIS_GLOBAL_QUEUE_MAX', '160'))))
    work = JobQueue(jobs, state, maximum=global_queue_max)
    bucket = os.environ.get('AKIS_OCI_BUCKET', '').strip()
    oci_downloads = OciDownloads(
        state, bucket, int(os.environ.get('AKIS_OCI_MAX_BYTES', '18000000000')), flask_app.logger,
    ) if bucket else None
    remote_worker_url = os.environ.get('AKIS_REMOTE_WORKER_URL', '').strip()
    remote_worker_token = os.environ.get('AKIS_REMOTE_WORKER_TOKEN', '').strip()
    if remote_worker_url:
        network_guard.allow_local_proxy(remote_worker_url)
    youtube_proxy = os.environ.get('YOUTUBE_PROXY', '').strip()
    if youtube_proxy:
        network_guard.allow_local_proxy(youtube_proxy)
    remote_worker = RemoteWorkerClient(remote_worker_url, remote_worker_token, flask_app.logger) if (remote_worker_url and remote_worker_token) else None

    def notify_job_waiters():
        if hasattr(ctx, 'invalidate_owner_bytes'):
            ctx.invalidate_owner_bytes()
        with ctx.lock:
            ctx.job_seq += 1
            ctx.job_cv.notify_all()

    state.on_change = notify_job_waiters

    attrs = dict(
        os=os,
        signal=signal,
        socket=socket,
        subprocess=subprocess,
        threading=threading,
        time=time,
        urllib=urllib,
        ROOT=root,
        DATA=data,
        BASE=base,
        app=flask_app,
        COOKIE=COOKIE,
        COOKIE_DAYS=COOKIE_DAYS,
        email_address=email_address,
        DownloadError=DownloadError,
        TransientError=TransientError,
        prepare_images=prepare_images,
        prepare_photos=prepare_photos,
        validate_destination=validate_destination,
        reuse_images=reuse_images,
        reuse_metadata=reuse_metadata,
        reuse_output=reuse_output,
        send_verification_email=send_verification_email,
        send_password_reset_email=send_password_reset_email,
        send_subscription_email=send_subscription_email,
        send_ban_email=send_ban_email,
        send_security_alert_email=send_security_alert_email,
        last_sub_reconcile=0.0,
        MEMBERS_ADMIN_KEY=os.environ.get('MEMBERS_ADMIN_KEY', ''),
        accounts=Accounts(data / 'members.sqlite3'),
        YTDLP=os.environ.get('YTDLP', '/opt/video-downloader/bin/yt-dlp'),
        FFMPEG=os.environ.get('FFMPEG_DIR', '/opt/video-downloader/bin'),
        DENO=os.environ.get('DENO', '/opt/video-downloader/bin/deno'),
        YOUTUBE_COOKIES=Path(os.environ.get('YOUTUBE_COOKIES_FILE', '/var/lib/video-downloader/youtube-cookies.txt')),
        YOUTUBE_PROXY=os.environ.get('YOUTUBE_PROXY', '').strip(),
        GOOGLE_CLIENT_ID=os.environ.get(
            'GOOGLE_CLIENT_ID',
            '455219079331-pb9upn4nqi3ucbltvecnrrjd9nv6970r.apps.googleusercontent.com',
        ).strip(),
        NGINX_ACCEL=os.environ.get('NGINX_ACCEL', '0') == '1',
        GLOBAL_QUEUE_MAX=global_queue_max,
        UNLIMITED_MEMBER_QUOTAS=False,
        DOWNLOAD_RATE=os.environ.get('DOWNLOAD_RATE', '64M'),
        EXTENSION_IDS=frozenset(
            item.strip() for item in os.environ.get('EXTENSION_IDS', '').split(',')
            if re.fullmatch(r'[a-p]{32}', item.strip())
        ),
        YTDLP_WORKER_PYTHON=os.environ.get('YTDLP_WORKER_PYTHON', ''),
        WORKER_COUNT=max(2, min(6, int(os.environ.get('AKIS_WORKER_COUNT', '3')))),
        EXTRACTOR_POOL_SIZE=max(1, min(6, int(os.environ.get('EXTRACTOR_POOL_SIZE', '4')))),
        WARP_CLI=os.environ.get('WARP_CLI', '/usr/bin/warp-cli'),
        PREWARM_MAX_SECONDS=int(os.environ.get('PREWARM_MAX_SECONDS', '90')),
        PREWARM_MAX_BYTES=int(os.environ.get('PREWARM_MAX_BYTES', str(50 * 1024 * 1024))),
        SHORTCUT_POLL_WAIT=float(os.environ.get('SHORTCUT_POLL_WAIT', '10.0')),
        SHORTCUT_INLINE_WAIT=float(os.environ.get('SHORTCUT_INLINE_WAIT', '15.0')),
        extractor_worker=None,
        extractor_lock=threading.RLock(),
        _extractor_pool=[],
        _extractor_pool_lock=threading.Lock(),
        _retire_primary_extractor=False,
        _extractor_gen=0,
        warp_lock=threading.Lock(),
        _last_warp_rotation=None,
        jobs=jobs,
        lock=lock,
        job_cv=job_cv,
        job_seq=0,
        state=state,
        oci_downloads=oci_downloads,
        remote_worker=remote_worker,
        RemoteWorkerUnavailable=RemoteWorkerUnavailable,
        REMOTE_WORKER_FALLBACK=os.environ.get('AKIS_REMOTE_WORKER_FALLBACK', '1') == '1',
        work=work,
        login_slots=threading.BoundedSemaphore(4),
        _prewarms={},
        _ephemeral_cookies={},
        last_maintenance=0,
        notify_job_waiters=notify_job_waiters,
    )
    for key, value in attrs.items():
        setattr(ctx, key, value)
