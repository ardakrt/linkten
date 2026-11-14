import contextlib
import hmac
import html
import ipaddress
import json
import os
import queue
import re
import secrets
import select
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from datetime import timedelta
from pathlib import Path
from urllib.parse import parse_qs, urljoin, urlsplit

from flask import Flask, Response, jsonify, redirect, request, send_file, session, g
from werkzeug.middleware.proxy_fix import ProxyFix
from accounts import Accounts, COOKIE, COOKIE_DAYS, email_address
from media import extension, output_options, shortcut_quality_labels, summarize_video_formats
from download_settings import settings as download_settings
from job_state import JobState, JobQueue
from progress_info import update_progress
from ios_media import efg_duration, native_format, native_format_for_height, prepare_photos
from instagram_photos import photo_entries, prepare_images
from network_guard import validate_destination
from shortcut_details import best_source_size
from download_errors import DownloadError, TransientError, classify_download_error
from reuse import reuse_images, reuse_metadata, reuse_output
from mailer import send_verification_email
from legal import register_legal
from auth_routes import register_auth
from job_routes import register_jobs
from shortcut_routes import register_shortcuts

ROOT = Path(__file__).resolve().parent
DATA = Path(os.environ.get('DATA_DIR', ROOT / 'data'))
DATA.mkdir(parents=True, exist_ok=True)
BASE = '/indir'
app = Flask(__name__, static_folder='static', static_url_path=BASE + '/static')
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1)
app.secret_key = os.environ['SESSION_SECRET']
app.config.update(MAX_CONTENT_LENGTH=65536, SESSION_COOKIE_NAME='video_panel',
                  SESSION_COOKIE_SECURE=True, SESSION_COOKIE_HTTPONLY=True,
                  SESSION_COOKIE_SAMESITE='Strict', SESSION_COOKIE_PATH=BASE,
                  PERMANENT_SESSION_LIFETIME=timedelta(hours=12))
MEMBERS_ADMIN_KEY = os.environ.get('MEMBERS_ADMIN_KEY', '')
accounts = Accounts(DATA / 'members.sqlite3')
register_legal(app, BASE)
register_auth(sys.modules[__name__])
register_jobs(sys.modules[__name__])
register_shortcuts(sys.modules[__name__])
YTDLP = os.environ.get('YTDLP', '/opt/video-downloader/bin/yt-dlp')
FFMPEG = os.environ.get('FFMPEG_DIR', '/opt/video-downloader/bin')
DENO = os.environ.get('DENO', '/opt/video-downloader/bin/deno')
YOUTUBE_COOKIES = Path(os.environ.get('YOUTUBE_COOKIES_FILE', '/var/lib/video-downloader/youtube-cookies.txt'))
YOUTUBE_PROXY = os.environ.get('YOUTUBE_PROXY', '').strip()
GOOGLE_CLIENT_ID = os.environ.get('GOOGLE_CLIENT_ID', '455219079331-pb9upn4nqi3ucbltvecnrrjd9nv6970r.apps.googleusercontent.com').strip()
NGINX_ACCEL = os.environ.get('NGINX_ACCEL', '0') == '1'
DOWNLOAD_RATE = os.environ.get('DOWNLOAD_RATE', '64M')
EXTENSION_IDS = frozenset(
    item.strip() for item in os.environ.get('EXTENSION_IDS', '').split(',')
    if re.fullmatch(r'[a-p]{32}', item.strip())
)
YTDLP_WORKER_PYTHON = os.environ.get('YTDLP_WORKER_PYTHON', '')
EXTRACTOR_POOL_SIZE = max(1, min(4, int(os.environ.get('EXTRACTOR_POOL_SIZE', '4'))))
extractor_worker = None
extractor_lock = threading.Lock()
_extractor_pool = []
_extractor_pool_lock = threading.Lock()
jobs = {}
lock = threading.RLock()
state = JobState(DATA / 'jobs.sqlite3')
work = JobQueue(jobs, state)
ACTIVE = ('queued', 'inspecting', 'downloading', 'cancelling')
_prewarms = {}
_ephemeral_cookies = {}
MAX_EPHEMERAL_COOKIE_BYTES = 48 * 1024
PREWARM_MAX_SECONDS = 60
PREWARM_MAX_BYTES = 25 * 1024 * 1024

PLATFORM_COOKIE_DOMAINS = {
    'YouTube': ('youtube.com',),
    'X': ('x.com', 'twitter.com'),
    'Instagram': ('instagram.com',),
    'Facebook': ('facebook.com', 'fb.com'),
    'TikTok': ('tiktok.com',),
}


def sanitize_ephemeral_cookies(raw, platform):
    """Filter Netscape cookie lines to the job's platform hosts and enforce strict size/format caps."""
    allowed = PLATFORM_COOKIE_DOMAINS.get(platform)
    if not allowed or not isinstance(raw, str) or not raw or len(raw.encode('utf-8')) > MAX_EPHEMERAL_COOKIE_BYTES:
        raise ValueError('Geçersiz geçici çerez verisi.')
    if '\x00' in raw:
        raise ValueError('Geçersiz geçici çerez verisi.')
    cleaned = []
    for line in raw.replace('\r\n', '\n').replace('\r', '\n').split('\n'):
        stripped = line.strip()
        if not stripped or stripped.startswith('#'):
            continue
        parts = stripped.split('\t')
        if len(parts) != 7:
            continue
        domain, flag, cookie_path, secure, expires, name, value = parts
        dom = domain.lstrip('.').lower()
        if not any(dom == root or dom.endswith('.' + root) for root in allowed):
            continue
        if flag not in ('TRUE', 'FALSE') or secure not in ('TRUE', 'FALSE') or not expires.isdigit():
            continue
        if not name or not cookie_path.startswith('/') or any(ord(c) < 32 for c in stripped.replace('\t', '')):
            continue
        cleaned.append('\t'.join((domain, flag, cookie_path, secure, expires, name, value)))
    if not cleaned:
        raise ValueError('Bu platform için kullanılabilir tarayıcı çerezi bulunamadı.')
    return '# Netscape HTTP Cookie File\n' + '\n'.join(cleaned) + '\n'


def store_ephemeral_cookies(job_id, cookie_text):
    """Keep single-use platform cookies in RAM only, isolated from persisted job state."""
    with lock:
        _ephemeral_cookies[job_id] = cookie_text


def clear_ephemeral_cookies(job_id):
    """Immediately drop in-memory ephemeral cookies and any temp cookie jar file for job_id."""
    with lock:
        _ephemeral_cookies.pop(job_id, None)
    (DATA / job_id / '.cookies.txt').unlink(missing_ok=True)


@contextlib.contextmanager
def with_ephemeral_cookie_file(job_id, directory):
    """Materialize ephemeral cookies to a 0600 temp file only for the active child call."""
    with lock:
        cookie_text = _ephemeral_cookies.get(job_id)
    if not cookie_text:
        yield None
        return
    cookie_path = directory / '.cookies.txt'
    fd = os.open(cookie_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as handle:
            handle.write(cookie_text)
        cookie_path.chmod(0o600)
        yield cookie_path
    finally:
        cookie_path.unlink(missing_ok=True)


def _strip_cookie_secrets(info):
    """Strip any cookie values or Cookie headers before persisting metadata to disk."""
    if isinstance(info, dict):
        info.pop('cookies', None)
        headers = info.get('http_headers')
        if isinstance(headers, dict):
            for name in list(headers):
                if name.lower() == 'cookie':
                    headers.pop(name, None)
        for key in ('entries', 'formats', 'requested_formats'):
            items = info.get(key)
            if isinstance(items, list):
                for item in items:
                    _strip_cookie_secrets(item)
    elif isinstance(info, list):
        for item in info:
            _strip_cookie_secrets(item)
    return info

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

MAX_BYTES = 2 * 1024 ** 3
TTL = 3600
MEMBER_PENDING = 4
GUEST_PENDING = 1
GUEST_IP_PENDING = 2
GUEST_GLOBAL_PENDING = 4
MEMBER_DISK_BYTES = 4 * MAX_BYTES
GUEST_DISK_BYTES = 300 * 1024 * 1024
GUEST_MAX_DURATION = 900
MIN_FREE_BYTES = 4 * MAX_BYTES + 1024 ** 3  # Two transfers with merge space and a 1 GiB reserve.
login_slots = threading.BoundedSemaphore(2)
DOMAINS = {'youtube.com': 'YouTube', 'youtu.be': 'YouTube', 'x.com': 'X',
           'twitter.com': 'X', 'tiktok.com': 'TikTok', 'instagram.com': 'Instagram',
           'facebook.com': 'Facebook', 'fb.watch': 'Facebook'}
HOSTS = {'youtube.com', 'www.youtube.com', 'm.youtube.com', 'music.youtube.com', 'youtu.be',
         'x.com', 'www.x.com', 'twitter.com', 'www.twitter.com', 'mobile.twitter.com',
         'tiktok.com', 'www.tiktok.com', 'm.tiktok.com', 'vm.tiktok.com', 'vt.tiktok.com',
         'instagram.com', 'www.instagram.com',
         'facebook.com', 'www.facebook.com', 'm.facebook.com', 'web.facebook.com', 'mbasic.facebook.com',
         'fb.watch', 'www.fb.watch'}
_REAL_GETADDRINFO = socket.getaddrinfo
_host_dns_cache = {}
_host_dns_lock = threading.Lock()


def _valid_facebook_url(host, path, query):
    if host in ('fb.watch', 'www.fb.watch'):
        return bool(re.fullmatch(r'/[A-Za-z0-9._-]+', path))
    qs = parse_qs(query)
    if path in ('/watch', '/watch/live', '/video.php', '/video/video.php'):
        return bool(re.fullmatch(r'[A-Za-z0-9._-]+', (qs.get('v') or qs.get('video_id') or [''])[0]))
    if path == '/video/embed':
        return bool(re.fullmatch(r'[A-Za-z0-9._-]+', qs.get('video_id', [''])[0]))
    if path in ('/permalink.php', '/story.php'):
        return bool(re.fullmatch(r'[A-Za-z0-9._-]+', (qs.get('story_fbid') or qs.get('v') or [''])[0]))
    return bool(re.fullmatch(
        r'/(?:reel|reels)/[A-Za-z0-9._-]+'
        r'|/share/(?:[rvp]/)?[A-Za-z0-9._-]+'
        r'|/[^/]+/videos/(?:[^/]+/)?[A-Za-z0-9._-]+'
        r'|/[^/]+/posts/[A-Za-z0-9._-]+'
        r'|/groups/[^/]+/(?:permalink|posts)/[A-Za-z0-9._-]+(?:/[A-Za-z0-9._-]+)?'
        r'|/events/[A-Za-z0-9._-]+(?:/posts/[A-Za-z0-9._-]+)?',
        path,
    ))


def validate_url(value):
    if not isinstance(value, str) or len(value) > 2048:
        raise ValueError('Geçerli bir video bağlantısı gir.')
    u = urlsplit(value.strip())
    host = (u.hostname or '').lower()
    if u.scheme != 'https' or u.username or u.password or u.port not in (None, 443):
        raise ValueError('https:// ile başlayan bir video bağlantısı gir.')
    platform = next((name for domain, name in DOMAINS.items()
                     if host == domain or host.endswith('.' + domain)), None)
    if not platform or host not in HOSTS:
        raise ValueError('YouTube, X, TikTok, Instagram veya Facebook bağlantısı kullan.')
    path = u.path.rstrip('/')
    if platform == 'YouTube':
        valid = bool(re.fullmatch(r'/[A-Za-z0-9_-]{11}', path)) if host == 'youtu.be' else (
            (path == '/watch' and bool(re.fullmatch(r'[A-Za-z0-9_-]{11}', parse_qs(u.query).get('v', [''])[0])))
            or bool(re.fullmatch(r'/(shorts|embed)/[A-Za-z0-9_-]{11}', path)))
    elif platform == 'X':
        valid = bool(re.fullmatch(r'/(?:[^/]+/status|i/(?:web/)?status)/\d+(?:/video/\d+)?', path))
    elif platform == 'Instagram':
        valid = bool(re.fullmatch(r'/(p|reel|reels|tv)/[A-Za-z0-9_-]+', path))
    elif platform == 'Facebook':
        valid = _valid_facebook_url(host, path, u.query)
    else:
        valid = bool(re.fullmatch(r'/[A-Za-z0-9_-]+', path)) if host in ('vm.tiktok.com', 'vt.tiktok.com') else bool(
            re.fullmatch(r'/@[^/]+/(?:video|photo)/\d+|/t/[A-Za-z0-9_-]+', path))
    if not valid:
        raise ValueError('Profil veya yönlendirme yerine tek bir videonun bağlantısını kullan.')
    use_cache = socket.getaddrinfo is _REAL_GETADDRINFO
    now = time.monotonic()
    if not (use_cache and _host_dns_cache.get(host, 0.0) > now):
        addresses = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
        if not addresses or any(not ipaddress.ip_address(a[4][0].split('%', 1)[0]).is_global for a in addresses):
            raise ValueError('Bu bağlantıya erişilemiyor.')
        if use_cache:
            with _host_dns_lock:
                _host_dns_cache[host] = now + 60.0
    return value.strip(), platform


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _canonical_facebook_url(url):
    u = urlsplit(url)
    if u.path.startswith('/reels/'):
        return u._replace(path='/reel/' + u.path[len('/reels/'):]).geturl()
    return url


def _facebook_share_target(html_text):
    for pattern in (
        r'<meta[^>]+property=["\']og:url["\'][^>]+content=["\']([^"\']+)["\']',
        r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:url["\']',
        r'<link[^>]+rel=["\']canonical["\'][^>]+href=["\']([^"\']+)["\']',
    ):
        matched = re.search(pattern, html_text, re.IGNORECASE)
        if matched:
            return html.unescape(matched.group(1)).strip()
    return None


def _unwrap_facebook_redirect(nxt):
    """Unwrap Facebook /login/?next=... redirects when valid, or report login_required."""
    parts = urlsplit(nxt)
    host = (parts.hostname or '').lower()
    path = parts.path.rstrip('/')
    if host in HOSTS and host.endswith('facebook.com'):
        if path in ('/login', '/login.php'):
            next_target = parse_qs(parts.query).get('next', [''])[0]
            if next_target:
                return next_target
            raise DownloadError('Facebook bu gönderi için oturum doğrulaması istiyor.', 'login_required')
        if path.startswith('/checkpoint'):
            raise DownloadError('Facebook bu gönderi için oturum doğrulaması istiyor.', 'login_required')
    return nxt


def resolve_facebook_share_url(url):
    """Safely follow SSRF-checked HTTPS redirects for fb.watch and facebook.com/share/ links."""
    current = url
    opener = urllib.request.build_opener(_NoRedirectHandler())
    headers = {'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36'}
    for _ in range(5):
        u = urlsplit(current)
        host = (u.hostname or '').lower()
        needs_resolve = host in ('fb.watch', 'www.fb.watch') or u.path.startswith('/share/')
        if not needs_resolve:
            return _canonical_facebook_url(current)
        validate_destination(current)
        req = urllib.request.Request(current, headers=headers, method='HEAD')
        location = None
        try:
            with opener.open(req, timeout=10) as resp:
                location = resp.headers.get('Location')
        except urllib.error.HTTPError as exc:
            if exc.code in (301, 302, 303, 307, 308):
                location = exc.headers.get('Location')
            elif exc.code in (405, 403):
                location = ''
            else:
                break
        except urllib.error.URLError as exc:
            raise TransientError('Facebook bağlantısı şu an açılamadı. Kısa bir aradan sonra tekrar dene.', 'network') from exc
        if not location:
            req_get = urllib.request.Request(current, headers=headers, method='GET')
            try:
                with opener.open(req_get, timeout=10) as resp:
                    location = resp.headers.get('Location')
                    if not location and resp.status == 200:
                        snippet = resp.read(65536).decode('utf-8', 'replace')
                        location = _facebook_share_target(snippet)
            except urllib.error.HTTPError as inner:
                if inner.code in (301, 302, 303, 307, 308):
                    location = inner.headers.get('Location')
                else:
                    break
            except urllib.error.URLError as exc:
                raise TransientError('Facebook bağlantısı şu an açılamadı. Kısa bir aradan sonra tekrar dene.', 'network') from exc
        if not location:
            break
        raw_next = _unwrap_facebook_redirect(urljoin(current, location))
        nxt = urljoin(current, raw_next)
        validate_destination(nxt)
        canonical, platform = validate_url(nxt)
        if platform != 'Facebook':
            raise ValueError('Paylaşılan Facebook bağlantısı farklı bir adrese yönlendiriyor.')
        if canonical == current:
            break
        current = canonical
    u = urlsplit(current)
    host = (u.hostname or '').lower()
    if host in ('fb.watch', 'www.fb.watch') or u.path.startswith('/share/'):
        raise DownloadError(
            'Paylaşılan Facebook bağlantısı doğrudan video adresine çözülemedi. Videoyu açıp tam bağlantıyı yapıştır veya eklentiyi kullan.',
            'platform_blocked',
        )
    return _canonical_facebook_url(current)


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
    args = [YTDLP, '--ignore-config', '--no-playlist', '--no-warnings',
            '--use-extractors', 'youtube.*,twitter.*,tiktok.*,vm.tiktok,instagram.*,facebook.*,end',
            '--socket-timeout', '20', '--retries', '2', '--fragment-retries', '2',
            '--js-runtimes', 'deno:' + DENO, '--ffmpeg-location', FFMPEG,
            '--max-filesize', str(MAX_BYTES), '--match-filter', '!is_live & duration <=? 1800',
            '--', url]
    host = (urlsplit(url).hostname or '').lower()
    # A status can include both its own and a quoted video's media. Keep one
    # entry even during a fresh download, without breaking card-only videos.
    if host in ('x.com', 'www.x.com', 'twitter.com', 'www.twitter.com', 'mobile.twitter.com'):
        args = args[:-2] + ['--playlist-items', str(playlist_items)] + args[-2:]
    if host == 'tiktok.com' or host.endswith('.tiktok.com'):
        args = args[:-2] + ['--force-ipv4'] + args[-2:]
    if host == 'youtu.be' or host == 'youtube.com' or host.endswith('.youtube.com'):
        if YOUTUBE_PROXY:
            args = args[:-2] + ['--proxy', YOUTUBE_PROXY] + args[-2:]
        if not cookies_file and not skip_site_cookies and YOUTUBE_COOKIES.is_file():
            args = args[:-2] + ['--cookies', str(YOUTUBE_COOKIES)] + args[-2:]
    if cookies_file:
        args = args[:-2] + ['--cookies', str(cookies_file)] + args[-2:]
    return args


WARP_CLI = os.environ.get('WARP_CLI', '/usr/bin/warp-cli')
BAD_WARP_PREFIXES = ('2a09:bac1:',)


def _start_extractor_proc():
    return subprocess.Popen(
        [YTDLP_WORKER_PYTHON, '-u', str(ROOT / 'extractor_worker.py')],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        start_new_session=True,
    )


def _kill_proc(proc, close_pipes=True):
    if proc is None:
        return
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
    proc.wait()
    if close_pipes:
        for stream in (proc.stdin, proc.stdout):
            if stream:
                stream.close()


def _acquire_secondary_extractor():
    with _extractor_pool_lock:
        while _extractor_pool:
            proc = _extractor_pool.pop()
            if proc.poll() is None:
                return proc
            for stream in (proc.stdin, proc.stdout):
                if stream:
                    stream.close()
    return _start_extractor_proc()


def _release_secondary_extractor(proc, retire):
    if not retire and proc.poll() is None:
        with _extractor_pool_lock:
            if len(_extractor_pool) < EXTRACTOR_POOL_SIZE - 1:
                _extractor_pool.append(proc)
                return
    _kill_proc(proc, close_pipes=True)


def stop_extractor():
    global extractor_worker
    if extractor_worker is not None:
        _kill_proc(extractor_worker, close_pipes=True)
        extractor_worker = None
    with _extractor_pool_lock:
        pooled = list(_extractor_pool)
        _extractor_pool.clear()
    for proc in pooled:
        _kill_proc(proc, close_pipes=True)


def warm_extractor():
    global extractor_worker
    if not YTDLP_WORKER_PYTHON or not Path(YTDLP_WORKER_PYTHON).is_file():
        return
    if not extractor_lock.acquire(blocking=False):
        return
    try:
        if extractor_worker is None or extractor_worker.poll() is not None:
            stop_extractor()
            extractor_worker = _start_extractor_proc()
    finally:
        extractor_lock.release()


def warp_exit_ip(proxy_host, proxy_port):
    try:
        result = subprocess.run(
            ['/usr/bin/curl', '-s', '--max-time', '4', '--proxy', f'socks5h://{proxy_host}:{proxy_port}',
             'https://www.cloudflare.com/cdn-cgi/trace'],
            capture_output=True, text=True, timeout=6, check=False)
    except (OSError, subprocess.SubprocessError):
        return ''
    if result.returncode != 0:
        return ''
    return next((line.split('=', 1)[1].strip() for line in result.stdout.splitlines() if line.startswith('ip=')), '')


def rotate_youtube_proxy(directory=None, job_id=None):
    u = urlsplit(YOUTUBE_PROXY)
    if u.hostname not in ('127.0.0.1', 'localhost', '::1') or not u.port or not Path(WARP_CLI).is_file():
        return False
    stop_extractor()
    if directory is not None:
        (directory / 'source.info.json').unlink(missing_ok=True)
    previous_ip = warp_exit_ip(u.hostname, u.port)
    connected = False
    chosen_ip = ''
    for _ in range(4):
        if job_id and jobs.get(job_id, {}).get('cancel_requested'):
            raise Cancelled()
        try:
            subprocess.run([WARP_CLI, '--accept-tos', 'disconnect'], capture_output=True, timeout=10, check=False)
            time.sleep(0.4)
            subprocess.run([WARP_CLI, '--accept-tos', 'connect'], capture_output=True, timeout=10, check=False)
            connected = False
            for _ in range(24):
                status = subprocess.run([WARP_CLI, '--accept-tos', 'status'], capture_output=True, text=True, timeout=5, check=False)
                if 'Connected' in status.stdout:
                    connected = True
                    break
                time.sleep(0.25)
        except (OSError, subprocess.SubprocessError):
            continue
        if not connected:
            continue
        time.sleep(0.4)
        current_ip = warp_exit_ip(u.hostname, u.port)
        chosen_ip = current_ip or chosen_ip
        if current_ip and current_ip != previous_ip and not current_ip.startswith(BAD_WARP_PREFIXES):
            break
    if connected:
        app.logger.warning('WARP rotated for YouTube (%s -> %s)', previous_ip or 'unknown', chosen_ip or 'connected')
    return connected


def check_job_access(job):
    owner = job.get('owner', '')
    if job.get('cancel_requested'):
        raise Cancelled()
    if owner.startswith('member:'):
        if not accounts.authorized(owner.removeprefix('member:')):
            raise Cancelled()
    elif not owner.startswith('guest:'):
        raise Cancelled()


def job_expired(job, now=None):
    return (now or time.time()) >= job.get('_expires_at',job.get('updated',0)+TTL)


def job_output_exists(job, directory):
    """Return True when all completed output artifact(s) for job exist on disk."""
    if job.get('media_type') == 'image':
        items = job.get('items') or []
        return bool(items) and all((directory / f"photo-{item['index']}.jpg").is_file() for item in items)
    return (directory / ('video.' + extension(job))).is_file()


def owner_bytes(owner):
    total=0
    for job in jobs.values():
        if job['owner']!=owner:continue
        job_dir = DATA / job['id']
        if job.get('status')=='complete' and isinstance(job.get('size'),int) and job['size']>0 and job_dir.is_dir():
            total += job['size']
            continue
        if not job_dir.is_dir():
            continue
        for path in job_dir.rglob('*'):
            try:
                if path.is_file():total+=path.stat().st_size
            except FileNotFoundError:
                pass  # A finished cancellation can remove files during a scan.
    return total


def guest_network():
    address = ipaddress.ip_address(request.remote_addr or '127.0.0.1')
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped:
        address = address.ipv4_mapped
    network = str(ipaddress.ip_network(str(address) + '/64', strict=False)) if address.version == 6 else str(address)
    return hmac.new(app.secret_key.encode(), network.encode(), 'sha256').hexdigest()


def admit_work(owner, amount=1):
    """Caller holds lock; all routes and retries share this reservation check."""
    if work.full() or work.qsize()+amount>work.maxsize:
        raise ValueError('Sıra dolu. Biraz sonra tekrar dene.')
    is_guest = owner.startswith('guest:')
    max_pending = GUEST_PENDING if is_guest else MEMBER_PENDING
    disk_limit = GUEST_DISK_BYTES if is_guest else MEMBER_DISK_BYTES
    budget_max = 10 if is_guest else 60
    if sum(j['owner']==owner and (j['status'] in ACTIVE or j.get('_action') == 'preview') for j in jobs.values())+amount>max_pending:
        if is_guest:
            raise JoinPrompt('Şu an misafir olarak tek seferde bir işlem hazırlayabilirsin. Ücretsiz kayıt olursan aynı anda 4 indirmeye kadar sıraya ekleyebilirsin.')
        raise ValueError('Şu an en fazla 4 işlem hazırlanıyor. Hazırlananları indirdikten sonra yeni işlem ekleyebilirsin.')
    if owner_bytes(owner)>=disk_limit:
        if is_guest:
            raise JoinPrompt('Misafir kotan (300 MB) doldu. Ücretsiz kayıt olursan 8 GB kotayla daha fazla dosyayı saklayabilirsin.')
        raise ValueError('Dosya kotan doldu. Süresi dolan dosyalar temizlendiğinde tekrar deneyebilirsin.')
    budget_owner = owner
    if is_guest:
        network = guest_network()
        guest_jobs = [j for j in jobs.values() if j['owner'].startswith('guest:')]
        pending = [j for j in guest_jobs if j['status'] in ACTIVE or j.get('_action') == 'preview']
        if (len(pending) + amount > GUEST_GLOBAL_PENDING or
                sum(j.get('_guest_network') == network for j in pending) + amount > GUEST_IP_PENDING):
            raise JoinPrompt('Misafir işlem sınırına ulaşıldı. Hazırlanan işlemlerin bitmesini bekle veya ücretsiz kayıt ol.')
        owners = {j['owner'] for j in guest_jobs if j.get('_guest_network') == network}
        if sum(owner_bytes(item) for item in owners) >= GUEST_DISK_BYTES:
            raise JoinPrompt('Bu ağın misafir dosya kotası doldu. Dosyaların süresi dolunca tekrar dene veya ücretsiz kayıt ol.')
        budget_owner = 'guest-network:' + network
    if accounts.limited('job-budget',budget_owner,budget_max,3600,amount):
        if is_guest:
            raise JoinPrompt('Misafir olarak saatte 10 işlem hazırlayabilirsin. Bu sınıra ulaştın; ücretsiz kayıt olursan saatte 60 işleme çıkabilirsin.')
        raise ValueError('Saatlik işlem sınırına ulaştın. Kısa bir aradan sonra tekrar deneyebilirsin.')


def invalidate_member_jobs(member_id, delete=False):
    """Cancel queued and running work without racing a worker holding a job reference."""
    pending={key for key,action in work.pending()}
    for key,job in list(jobs.items()):
        if job['owner']!='member:'+member_id:continue
        clear_ephemeral_cookies(key)
        job['cancel_requested']=True
        if delete:job['_purge']=True
        cancel_prewarm(key)
        running=job['status'] in ACTIVE and key not in pending
        if key in pending:work.discard(key)
        job.update(status='cancelling' if running else 'cancelled',_action=None)
        accounts.finish_job(key,'cancelled',job)
        state.save(job)
        if not running:
            shutil.rmtree(DATA/key,ignore_errors=True)
            if delete:jobs.pop(key,None)


def _spawn_process(args, directory, logfile, out, persistent, primary_persistent):
    """Start or reuse a persistent extractor worker or spawn a direct subprocess."""
    global extractor_worker
    if not persistent:
        return subprocess.Popen(
            args, stdout=out, stderr=subprocess.STDOUT,
            cwd=directory, start_new_session=True,
        )
    if primary_persistent:
        if extractor_worker is None or extractor_worker.poll() is not None:
            if extractor_worker is not None:
                _kill_proc(extractor_worker, close_pipes=True)
                extractor_worker = None
            extractor_worker = _start_extractor_proc()
        proc = extractor_worker
    else:
        proc = _acquire_secondary_extractor()
    ephemeral = any(Path(str(arg)).name == '.cookies.txt' for arg in args)
    proc.stdin.write((json.dumps(dict(args=args[1:], log=str(logfile), ephemeral=ephemeral)) + '\n').encode())
    proc.stdin.flush()
    return proc


def _cleanup_process(proc, persistent, primary_persistent, returncode, retire):
    """Stop or detach the subprocess/worker after completion, timeout, or cancellation."""
    if persistent and primary_persistent:
        if returncode is None or retire:
            stop_extractor()
        return
    if persistent:
        _release_secondary_extractor(proc, retire or returncode is None)
        return
    _kill_proc(proc, close_pipes=False)


def _run_managed_process(args, directory, timeout, job_id, *, cancel_check=None, track_progress=True):
    """Run an extractor or ffmpeg child with cancellation, size caps, and optional progress updates."""
    if args and args[0] == YTDLP and '--cookies' not in args:
        with with_ephemeral_cookie_file(job_id, directory) as cookie_path:
            if cookie_path:
                split_at = args.index('--') if '--' in args else len(args)
                args = args[:split_at] + ['--cookies', str(cookie_path)] + args[split_at:]
            return _exec_managed_process(
                args, directory, timeout, job_id,
                cancel_check=cancel_check, track_progress=track_progress,
            )
    return _exec_managed_process(
        args, directory, timeout, job_id,
        cancel_check=cancel_check, track_progress=track_progress,
    )


def _exec_managed_process(args, directory, timeout, job_id, *, cancel_check=None, track_progress=True):
    """Execute an extractor or ffmpeg subprocess/worker with bounded logs and progress tracking."""
    logfile = directory / 'process.log'
    persistent = bool(YTDLP_WORKER_PYTHON) and args[0] == YTDLP
    primary_persistent = persistent and extractor_lock.acquire(blocking=False)
    poll_wait = 0.05 if cancel_check else 0.1
    ephemeral_run = any(Path(str(arg)).name == '.cookies.txt' for arg in args)
    with logfile.open('wb') as out:
        try:
            proc = _spawn_process(args, directory, logfile, out, persistent, primary_persistent)
            returncode = None
            retire = False
            start = time.monotonic()
            security_check = 0
            disk_check = 0
            progress_check = 0
            last_log_size = -1
            try:
                while True:
                    job = jobs.get(job_id)
                    if not job or job.get('cancel_requested') or (cancel_check and cancel_check()):
                        raise Cancelled()
                    if time.monotonic() >= security_check:
                        check_job_access(job)
                        with lock:
                            if owner_bytes(job['owner']) > MEMBER_DISK_BYTES:
                                raise ValueError('Dosya kotan doldu. Daha düşük kaliteyle yeniden dene.')
                        if directory.name == 'preview' and sum(p.stat().st_size for p in directory.glob('*') if p.is_file()) > 10 * 1024 * 1024:
                            raise ValueError('Ses örneği için kaynak dosya çok büyük.')
                        security_check = time.monotonic() + 3
                    if persistent and select.select([proc.stdout], [], [], 0)[0]:
                        reply = proc.stdout.readline()
                        if not reply:
                            raise ValueError('İndirici yeniden başlatılıyor. Bağlantıyı tekrar gönder.')
                        response = json.loads(reply)
                        returncode = response['returncode']
                        retire = response.get('retire', False) or ephemeral_run
                        break
                    if proc.poll() is not None:
                        if persistent:
                            raise ValueError('İndirici yeniden başlatılıyor. Bağlantıyı tekrar gönder.')
                        returncode = proc.returncode
                        break
                    if time.monotonic() - start > timeout:
                        raise TransientError('Bağlantı zaman aşımına uğradı. Yeniden deneyebilirsin.')
                    now = time.monotonic()
                    if now >= disk_check:
                        if sum(p.stat().st_size for p in directory.iterdir() if p.is_file()) > 2 * MAX_BYTES + 32 * 1024 * 1024:
                            raise ValueError('Video 2 GB sınırını aşıyor. Daha düşük kalite seç.')
                        if logfile.stat().st_size > 8 * 1024 * 1024:
                            raise ValueError('Platform beklenmeyen bir yanıt verdi. Daha sonra tekrar dene.')
                        disk_check = now + 0.5
                    log_size = logfile.stat().st_size if now >= progress_check else last_log_size
                    if track_progress and job['status'] == 'downloading' and now >= progress_check and log_size != last_log_size:
                        with logfile.open('rb') as stream:
                            stream.seek(max(0, log_size - 3000))
                            tail = stream.read().decode('utf-8', 'replace')
                        with lock:
                            update_progress(job, tail)
                    if now >= progress_check:
                        last_log_size = log_size
                        progress_check = now + 0.3
                    if persistent:
                        try:
                            select.select([proc.stdout], [], [], poll_wait)
                        except (OSError, ValueError, TypeError):
                            time.sleep(poll_wait)
                    else:
                        time.sleep(poll_wait)
            finally:
                _cleanup_process(proc, persistent, primary_persistent, returncode, retire or ephemeral_run)
        finally:
            if primary_persistent:
                extractor_lock.release()
                if retire or ephemeral_run:
                    threading.Thread(target=warm_extractor, daemon=True).start()
    text = logfile.read_text(errors='replace')
    if returncode:
        details = next((line for line in reversed(text.splitlines()) if 'ERROR:' in line), 'Downloader failed')
        app.logger.warning('Downloader: %s', re.sub(r'https?://\S+', '[URL]', details)[:600])
        error = classify_download_error('\n'.join(line for line in text.splitlines() if 'ERROR:' in line or line.startswith('AKIS_ERROR ')) or text[-4000:])
        if track_progress and not ephemeral_run and '[youtube]' in text.lower() and error.code in ('platform_blocked', 'login_required', 'rate_limit'):
            if '--load-info-json' not in args and rotate_youtube_proxy(directory, job_id):
                jobs[job_id]['timings']['warp_rotations'] = jobs[job_id]['timings'].get('warp_rotations', 0) + 1
                raise TransientError(str(error), error.code)
        raise error
    return text


def run_process(args, directory, timeout, job_id):
    return _run_managed_process(args, directory, timeout, job_id)


def _grant_nginx_access(directory, *files):
    """Grant nginx traversal on directory and read access on finished output files."""
    if not NGINX_ACCEL:
        return
    subprocess.run(['/usr/bin/setfacl', '-m', 'u:nginx:--x', str(directory)],
                   check=True, timeout=10)
    if files:
        subprocess.run(['/usr/bin/setfacl', '-m', 'u:nginx:r--'] + [str(path) for path in files],
                       check=True, timeout=10)


def _photo_extract_command(url, require_binary=False):
    python = os.environ.get('PHOTO_EXTRACT_PYTHON', str(ROOT / 'photo-runtime/bin/python'))
    if require_binary and not Path(python).is_file():
        return None
    return [python, str(ROOT / 'photo_extract.py'), url]


def _complete_image_job(job, job_id, directory, items, *, title=None, cache_hit=False, expires_at=None):
    """Publish verified carousel photo outputs after enforcing guest quota and nginx ACLs."""
    total_size = sum(i.get('size', 0) for i in items)
    if job.get('owner', '').startswith('guest:') and total_size > GUEST_DISK_BYTES:
        raise JoinPrompt('Bu fotoğraf gönderisi misafir indirme sınırı olan 300 MB’ı aşıyor. Ücretsiz kayıt olursan 8 GB kotayla tüm fotoğrafları indirebilirsin.')
    if items:
        _grant_nginx_access(directory, *(directory / f"photo-{i['index']}.jpg" for i in items))
    with lock:
        check_job_access(job)
        if cache_hit:
            job['timings']['output_cache_hit'] = True
        job['timings']['total'] = round(time.monotonic() - job['_started'], 3)
        job.update(
            status='complete', phase='complete', progress=100, media_type='image',
            items=items, image_count=len(items), quality='best',
            size=total_size, updated=time.time(),
            _expires_at=expires_at if expires_at is not None else time.time() + TTL,
            **({'title': title} if title else {}),
        )
        state.save(job)
    accounts.finish_job(job_id, 'complete', job)
    clear_ephemeral_cookies(job_id)


def _finalize_image_inspection(job, job_id, directory, info, images, args):
    """Download, verify, and publish carousel photo items for an inspected post."""
    with lock:
        job.update(status='downloading', phase='photos', title=info.get('title') or 'Fotoğraflar', progress=10)
        state.save(job)
    items = prepare_images(images, directory, args, FFMPEG,
                           lambda argv: run_process(argv, directory, 180, job_id))
    _complete_image_job(job, job_id, directory, items)


def _process_inspect(job, job_id, directory, phase_start):
    with lock:
        job.update(status='inspecting', phase='inspect')
        has_ephemeral = job_id in _ephemeral_cookies
        no_reuse = has_ephemeral or bool(job.get('_no_reuse'))
        state.save(job)
    source_url = _resolve_job_url(job)
    explicit_x_video = job.get('platform') == 'X' and bool(re.search(r'/video/\d+$', urlsplit(source_url).path.rstrip('/')))
    inspect_playlist = '1:8' if (job.get('platform') == 'X' and not explicit_x_video) else '1'
    args = command(source_url, playlist_items=inspect_playlist, skip_site_cookies=has_ephemeral)
    strip_cookies = bool(no_reuse or '--cookies' in args)
    photo_mode = job.get('include_photos') and job['platform'] in ('Instagram', 'TikTok', 'X')
    if photo_mode:
        with lock:
            cached_images = reuse_images(job, jobs, DATA, job_expired)
        if cached_images:
            _complete_image_job(
                job, job_id, directory, cached_images['items'],
                title=cached_images['title'], cache_hit=True, expires_at=cached_images['_expires_at'],
            )
            return
    inspect_options = ['--dump-single-json', '--skip-download']
    if photo_mode:
        inspect_options.append('--ignore-no-formats-error')
    gallery_used = False
    with lock:
        cached_metadata = reuse_metadata(job, jobs, DATA, job_expired)
    try:
        if cached_metadata is not None:
            text = cached_metadata
            job['timings']['metadata_cache_hit'] = True
        else:
            text = run_process(args[:-2] + inspect_options + args[-2:], directory, 100, job_id)
    except TransientError:
        raise
    except ValueError as error:
        if not photo_mode or job['platform'] not in ('TikTok', 'X'):
            raise
        if isinstance(error, DownloadError) and error.code not in ('unknown', 'no_media', 'unsupported'):
            raise
        photo_cmd = _photo_extract_command(source_url, require_binary=True)
        if not photo_cmd:
            raise
        text = run_process(photo_cmd, directory, 100, job_id)
        gallery_used = True
    info = next((json.loads(line) for line in text.splitlines() if line.startswith('{')), None)
    video_entries = None
    selected_video = int(job.get('selected_video') or 1)
    # --no-playlist alone does not flatten Twitter multi-video results.
    # Collect playable video entries so multi-video statuses can switch clips; photo playlists keep their own path.
    if job.get('platform') == 'X' and info and info.get('_type') in ('playlist', 'multi_video'):
        entries = [
            item for item in (info.get('entries') or [])
            if isinstance(item, dict) and any(f.get('vcodec') not in (None, 'none') for f in item.get('formats', []))
        ]
        if entries:
            if selected_video > len(entries):
                raise ValueError(f'Bu gönderide {len(entries)} video bulundu.')
            if len(entries) > 1:
                entries_clean = [_strip_cookie_secrets(item) for item in entries] if strip_cookies else entries
                entries_file = directory / 'source-entries.json'
                entries_file.write_text(json.dumps(entries_clean), encoding='utf-8')
                entries_file.chmod(0o600)
                video_entries = [
                    dict(index=i + 1, **summarize_video_formats(item, select_quality=bool(job.get('select_quality'))))
                    for i, item in enumerate(entries_clean)
                ]
            info = entries[selected_video - 1]
    elif job.get('platform') == 'X' and info and (directory / 'source-entries.json').is_file():
        entries_clean = json.loads((directory / 'source-entries.json').read_text(encoding='utf-8'))
        if len(entries_clean) > 1:
            video_entries = [
                dict(index=i + 1, **summarize_video_formats(item, select_quality=bool(job.get('select_quality'))))
                for i, item in enumerate(entries_clean)
            ]
    # X can return success with metadata but no playable formats for photos.
    if photo_mode and job['platform'] in ('TikTok', 'X') and not gallery_used and not any(
            f.get('vcodec') not in (None, 'none') for f in (info or {}).get('formats', [])):
        text = run_process(_photo_extract_command(source_url), directory, 100, job_id)
        info = next((json.loads(line) for line in text.splitlines() if line.startswith('{')), None)
    images = photo_entries(info) if photo_mode and info else None
    if images:
        _finalize_image_inspection(job, job_id, directory, info, images, args)
        return
    if not info or info.get('_type') in ('playlist', 'multi_video'):
        raise ValueError('Tek bir videonun bağlantısını kullan. Albüm ve oynatma listeleri desteklenmiyor.')
    is_guest = job.get('owner', '').startswith('guest:')
    max_dur = GUEST_MAX_DURATION if is_guest else 1800
    if info.get('is_live') or (info.get('duration') or 0) > max_dur:
        if is_guest and (info.get('duration') or 0) > GUEST_MAX_DURATION:
            raise JoinPrompt('Misafir olarak 15 dakikaya kadar videolar hazırlayabilirsin. Ücretsiz kayıt olursan 30 dakikaya kadar videoları indirebilirsin.')
        raise ValueError('En fazla 30 dakikalık, canlı yayın olmayan bir video seç.')
    # Keep extraction results private to this job and reuse the signed media URLs.
    metadata = directory / 'source.info.json'
    if strip_cookies:
        _strip_cookie_secrets(info)
    if cached_metadata is None:
        metadata.write_text(json.dumps(info), encoding='utf-8')
    metadata.chmod(0o600)
    summary = summarize_video_formats(info, select_quality=bool(job.get('select_quality')))
    formats = info.get('formats') or []
    qualities = [q for q in summary['qualities'] if isinstance(q, int)]
    maximum = summary['max_height']
    with lock:
        check_job_access(job)
        job.update(status='ready', title=summary['title'],
                   duration=summary['duration'], thumbnail=summary['thumbnail'],
                   qualities=summary['qualities'], max_height=maximum, updated=time.time(),
                   estimates=summary['estimates'], best_source_bytes=best_source_size(info),
                   audio_available=summary['audio_available'], selected_video=selected_video)
        if video_entries:
            job['video_entries'] = video_entries
        else:
            job.pop('video_entries', None)
        if job.get('select_quality'):
            job['quality_labels'] = shortcut_quality_labels(formats)
            job['best_source_bytes'] = best_source_size(info)
        job['timings']['inspect'] = round(time.monotonic() - phase_start, 3)
        state.save(job)
        if job['auto_prepare']:
            job.update(download_settings(job, job.get('duration') or 0))
            if job.get('mode') == 'audio' and not job['audio_available']:
                raise ValueError('Bu videoda indirilebilen bir ses kanalı bulunamadı.')
            requested = job['requested_quality']
            job['quality'] = (requested if job.get('mode') == 'audio' else 'best' if requested == 'best' else
                              max((h for h in qualities if h <= requested), default=min(qualities) if qualities else 'best'))
            job['status'] = 'downloading'
    if job['auto_prepare']:
        process(job_id, 'download')
    else:
        _maybe_prewarm(job, job_id, directory, info)


def _prewarm_active():
    """Start speculative preparation only when background worker threads are running."""
    return worker_thread.is_alive()


def cancel_prewarm(job_id, wait=False):
    """Signal any speculative pre-preparation for job_id to abort."""
    with lock:
        entry = _prewarms.pop(job_id, None)
    if entry:
        entry['cancel'].set()
        if wait:
            entry['done'].wait(timeout=2.0)


def _prewarm_matches(job, entry, source_info):
    if not (job.get('ios_compatible') and job.get('mode', 'video') == 'video'):
        return False
    if job.get('clip_start') is not None or job.get('clip_end') is not None:
        return False
    height = job.get('quality')
    if height == 'best':
        return True
    if not (isinstance(height, int) and entry.get('max_height') and height == entry['max_height']):
        return False
    return (native_format_for_height(source_info, height) or '') == (entry.get('preferred') or '')


def _run_prewarm(job_id, directory, entry):
    """Speculatively transfer and normalize best quality into an isolated folder during menu selection."""
    prewarm_dir = directory / '_prewarm'

    def cancelled():
        current = jobs.get(job_id)
        return entry['cancel'].is_set() or not current or bool(current.get('cancel_requested'))

    try:
        if cancelled():
            return
        prewarm_dir.mkdir(exist_ok=True)
        started = time.monotonic()
        args = command(entry['url'])
        options = output_options(prewarm_dir, 'best', 'video', DOWNLOAD_RATE, entry['platform'])
        if entry['preferred']:
            options[options.index('-f') + 1] = entry['preferred'] + '/bv*+ba/b'
        source = ['--load-info-json', str(directory / 'source.info.json')]
        _run_managed_process(
            args[:-2] + options + source, prewarm_dir, 120, job_id,
            cancel_check=cancelled, track_progress=False,
        )
        entry['transfer_merge'] = round(time.monotonic() - started, 3)
        target = prewarm_dir / 'video.mp4'
        if not target.is_file() or not target.stat().st_size or cancelled():
            raise Cancelled()
        prep_started = time.monotonic()
        entry['transcoded'] = prepare_photos(
            target,
            FFMPEG,
            lambda cmd: _run_managed_process(
                cmd, prewarm_dir, 180, job_id,
                cancel_check=cancelled, track_progress=False,
            ),
            platform=entry['platform'],
        )
        entry['iphone_prepare'] = round(time.monotonic() - prep_started, 3)
        if target.is_file() and target.stat().st_size and not cancelled():
            entry['file'] = target
    except Exception:
        entry['file'] = None
    finally:
        if cancelled() or entry['file'] is None:
            shutil.rmtree(prewarm_dir, ignore_errors=True)
            if job_id not in jobs:
                shutil.rmtree(directory, ignore_errors=True)
        entry['done'].set()


def _maybe_prewarm(job, job_id, directory, source_info):
    """Overlap short iOS Shortcut best-quality preparation with user quality menu selection."""
    if not _prewarm_active() or os.environ.get('AKIS_PREWARM', '1') != '1':
        return
    if job.get('_no_reuse') or job_id in _ephemeral_cookies:
        return
    if not (job.get('ios_compatible') and job.get('select_quality')
            and job.get('mode', 'video') == 'video' and job.get('media_type', 'video') == 'video'):
        return
    duration = job.get('duration') or efg_duration(source_info) or 0
    preferred = native_format(source_info)
    if preferred:
        by_id = {str(f.get('format_id')): f for f in source_info.get('formats', [])}
        selected = [by_id.get(identifier, {}) for identifier in preferred.split('+')]
    else:
        selected = source_info.get('requested_formats') or [source_info]
    if sum(f.get('filesize') or 0 for f in selected) > MAX_BYTES:
        return
    known_bytes = sum(f.get('filesize') or f.get('filesize_approx') or 0 for f in selected)
    est_bytes = int(sum((f.get('tbr') or 0) * 125 for f in selected) * duration)
    best_bytes = job.get('best_source_bytes') or known_bytes or est_bytes
    if not (0 < duration <= PREWARM_MAX_SECONDS and 0 < best_bytes <= PREWARM_MAX_BYTES):
        return
    entry = dict(
        cancel=threading.Event(),
        done=threading.Event(),
        file=None,
        transcoded=False,
        preferred=preferred,
        max_height=job.get('max_height'),
        url=_resolve_job_url(job),
        platform=job.get('platform'),
        transfer_merge=0.0,
        iphone_prepare=0.0,
    )
    with lock:
        if job.get('status') != 'ready' or job.get('cancel_requested'):
            return
        if work.qsize() > 0 or any(not existing['done'].is_set() for existing in _prewarms.values()):
            return
        _prewarms[job_id] = entry
    threading.Thread(target=_run_prewarm, args=(job_id, directory, entry), daemon=True).start()


def _try_adopt_prewarm(job, job_id, directory):
    """Attach to a matching pre-warm result or abort a mismatched prewarm cleanly."""
    with lock:
        entry = _prewarms.pop(job_id, None)
    if not entry:
        return False
    metadata = directory / 'source.info.json'
    source_info = json.loads(metadata.read_text(encoding='utf-8')) if metadata.is_file() else {}
    if not _prewarm_matches(job, entry, source_info):
        entry['cancel'].set()
        entry['done'].wait(timeout=2.0)
        shutil.rmtree(directory / '_prewarm', ignore_errors=True)
        return False
    while not entry['done'].wait(0.1):
        check_job_access(job)
        if entry['transfer_merge'] and job.get('phase') != 'iphone':
            with lock:
                job.update(phase='iphone', progress=98, speed=None, eta=None)
    check_job_access(job)
    prewarm_file = entry.get('file')
    if prewarm_file and prewarm_file.is_file() and prewarm_file.stat().st_size > 0:
        prewarm_file.replace(directory / ('video.' + extension(job)))
        shutil.rmtree(directory / '_prewarm', ignore_errors=True)
        job['timings']['transfer_merge'] = entry['transfer_merge']
        job['timings']['iphone_prepare'] = entry['iphone_prepare']
        job['timings']['prewarm_hit'] = True
        job['iphone_transcoded'] = entry['transcoded']
        return True
    shutil.rmtree(directory / '_prewarm', ignore_errors=True)
    return False


def _process_download(job, job_id, directory, phase_start):
    with lock:
        job.update(status='downloading', phase='download')
        state.save(job)
        cached_output = reuse_output(job, jobs, DATA, job_expired, extension, TTL)
        if cached_output:
            cancel_prewarm(job_id)
            check_job_access(job)
            job['timings'].update(output_cache_hit=True, total=round(time.monotonic() - job['_started'], 3))
            job.update(status='complete', phase='complete', progress=100, updated=time.time(), **cached_output)
            _grant_nginx_access(directory)
            state.save(job)
            accounts.finish_job(job_id, 'complete', job)
            return
    adopted = _try_adopt_prewarm(job, job_id, directory)
    file = directory / ('video.' + extension(job))
    if not adopted:
        height = job['quality']
        with lock:
            has_ephemeral = job_id in _ephemeral_cookies
        source_url = _resolve_job_url(job)
        explicit_x_video = job.get('platform') == 'X' and bool(re.search(r'/video/\d+$', urlsplit(source_url).path.rstrip('/')))
        playlist_item = str(job.get('selected_video') or 1) if (job.get('platform') == 'X' and not explicit_x_video) else '1'
        args = command(source_url, playlist_items=playlist_item, skip_site_cookies=has_ephemeral)
        options = output_options(directory, height, job.get('mode', 'video'), DOWNLOAD_RATE, job.get('platform'))
        metadata = directory / 'source.info.json'
        reuse = metadata.is_file() and time.time() - metadata.stat().st_mtime < 300
        if job.get('ios_compatible') and height == 'best' and reuse:
            source_info = json.loads(metadata.read_text(encoding='utf-8'))
            preferred = native_format(source_info)
            if preferred:
                options[options.index('-f') + 1] = preferred + '/bv*+ba/b'
            selected = source_info.get('requested_formats') or [source_info]
            if preferred:
                by_id = {str(f.get('format_id')): f for f in source_info.get('formats', [])}
                selected = [by_id.get(identifier, {}) for identifier in preferred.split('+')]
            known_bytes = sum(f.get('filesize') or 0 for f in selected)
            if known_bytes > MAX_BYTES:
                raise SizeLimitError('Seçilen kalite 2 GB sınırını aşıyor. Daha düşük bir kalite seç.')
        elif job.get('ios_compatible') and isinstance(height, int) and job.get('mode', 'video') == 'video' and reuse:
            # Same resolution in H264 avoids a CPU-bound libx264 transcode on 2 ARM cores.
            preferred = native_format_for_height(json.loads(metadata.read_text(encoding='utf-8')), height)
            if preferred:
                options[options.index('-f') + 1] = preferred + '/' + options[options.index('-f') + 1]
        platform = job.get('platform')
        max_attempts = 4 if platform == 'TikTok' else (2 if reuse else 1)
        source = ['--load-info-json', str(metadata)] if reuse else args[-2:]
        for attempt in range(max_attempts):
            try:
                run_process(args[:-2] + options + source, directory, 900, job_id)
                break
            except ValueError:
                # Signed URLs/session tokens may expire or be rejected transiently by CDNs.
                log = (directory / 'process.log').read_text(errors='replace')
                http_blocked = any(marker in log for marker in ('HTTP Error 403', 'HTTP Error 410', 'HTTP Error 404'))
                if attempt + 1 >= max_attempts or not http_blocked:
                    raise
                with lock:
                    check_job_access(job)
                for pattern in ('*.part', '*.ytdl'):
                    for stale in directory.glob(pattern):
                        stale.unlink(missing_ok=True)
                if platform == 'TikTok':
                    time.sleep(0.35)
                job['timings']['refreshed_source'] = True
                source = args[-2:]
                # A refreshed extraction can change IDs and available resolutions.
                options = output_options(directory, height, job.get('mode', 'video'), DOWNLOAD_RATE, platform)
        job['timings']['transfer_merge'] = round(time.monotonic() - phase_start, 3)
        if not file.exists() or file.stat().st_size == 0:
            download_log = (directory / 'process.log').read_text(errors='replace')
            if any(message in download_log.lower() for message in ('larger than max-filesize', 'larger than the max-filesize')):
                raise SizeLimitError('Seçilen kalite 2 GB sınırını aşıyor. Daha düşük bir kalite seç.')
            raise ValueError('Video bu kalitede hazırlanamadı. Başka bir kalite veya bağlantı dene.')
    if file.stat().st_size > MAX_BYTES:
        raise SizeLimitError('Video 2 GB sınırını aşıyor. Daha düşük kalite seç.')
    if job.get('owner', '').startswith('guest:') and file.stat().st_size > GUEST_DISK_BYTES:
        raise GuestSizeLimit('Bu video misafir indirme sınırı olan 300 MB’ı aşıyor. Ücretsiz kayıt olursan 2 GB’a kadar indirebilirsin.')
    if job.get('ios_compatible') and not adopted:
        with lock:
            job.update(phase='iphone', progress=98, speed=None, eta=None)
            state.save(job)
        iphone_started = time.monotonic()
        job['iphone_transcoded'] = prepare_photos(
            file, FFMPEG, lambda args: run_process(args, directory, 900, job_id), platform=job.get('platform'))
        job['timings']['iphone_prepare'] = round(time.monotonic() - iphone_started, 3)
        if file.stat().st_size > MAX_BYTES:
            raise SizeLimitError('iPhone için hazırlanan video 2 GB sınırını aşıyor. Daha düşük kalite seç.')
    with lock:
        job.update(phase='verify', progress=max(98, job.get('progress', 0)), speed=None, eta=None)
    if not (0 < (job.get('duration') or 0) <= 1800) or job.get('iphone_transcoded'):
        probe = subprocess.run([str(Path(FFMPEG) / 'ffprobe'), '-v', 'error', '-show_entries',
                                'format=duration', '-of', 'default=nw=1:nk=1', str(file)],
                               capture_output=True, text=True, timeout=15, check=True)
        if float(probe.stdout.strip()) > 1800:
            raise ValueError('En fazla 30 dakikalık bir video seç.')
    _grant_nginx_access(directory, file)
    with lock:
        check_job_access(job)
        job['timings']['total'] = round(time.monotonic() - job['_started'], 3)
        job.update(status='complete', phase='complete', progress=100, size=file.stat().st_size,
                   updated=time.time(), _expires_at=time.time() + TTL)
        state.save(job)
    accounts.finish_job(job_id, 'complete', job)
    clear_ephemeral_cookies(job_id)


def process(job_id, action):
    job = jobs[job_id]
    check_job_access(job)
    phase_start = time.monotonic()
    directory = DATA / job_id
    directory.mkdir(exist_ok=True)
    if shutil.disk_usage(DATA).free < MIN_FREE_BYTES:
        raise ValueError('Sunucuda yeterli boş alan yok. Daha sonra tekrar dene.')
    if action == 'inspect':
        _process_inspect(job, job_id, directory, phase_start)
    else:
        _process_download(job, job_id, directory, phase_start)


def prepare_audio_preview(job_id):
    job=jobs[job_id]
    directory=DATA/job_id
    preview=directory/'preview'
    preview.mkdir(exist_ok=True)
    with lock:
        job['preview_status']='preparing'
        state.save(job)
    try:
        check_job_access(job)
        source_url = _resolve_job_url(job)
        with lock:
            has_ephemeral = job_id in _ephemeral_cookies
        explicit_x_video = job.get('platform') == 'X' and bool(re.search(r'/video/\d+$', urlsplit(source_url).path.rstrip('/')))
        playlist_item = str(job.get('selected_video') or 1) if (job.get('platform') == 'X' and not explicit_x_video) else '1'
        args = command(source_url, playlist_items=playlist_item, skip_site_cookies=has_ephemeral)
        metadata=directory/'source.info.json'
        source=['--load-info-json',str(metadata)] if metadata.is_file() and time.time()-metadata.stat().st_mtime<300 else args[-2:]
        options=['-f','worstaudio/worst','--hls-prefer-native','--max-filesize','8M',
                 '--limit-rate','2M','--no-progress','-o',str(preview/'source.%(ext)s')]
        run_process(args[:-2]+options+source,preview,75,job_id)
        sources=[p for p in preview.glob('source.*') if p.suffix not in ('.part','.ytdl')]
        if len(sources)!=1 or not 0<sources[0].stat().st_size<=10*1024*1024:
            raise ValueError('Ses kaynağı alınamadı.')
        subprocess.run([str(Path(FFMPEG)/'ffmpeg'),'-nostdin','-v','error','-protocol_whitelist','file,pipe',
                        '-i',str(sources[0]),'-t','15','-vn','-ac','2','-ar','44100','-b:a','96k',
                        '-y',str(preview/'sample.mp3')],capture_output=True,timeout=20,check=True)
        sources[0].unlink(missing_ok=True)
        check_job_access(job)
        sample=preview/'sample.mp3'
        if not sample.is_file() or not 0<sample.stat().st_size<=1024*1024:
            raise ValueError('Önizleme hazırlanamadı.')
        result=subprocess.run([str(Path(FFMPEG)/'ffprobe'),'-v','error','-show_entries','format=duration',
                               '-of','default=nw=1:nk=1',str(sample)],capture_output=True,text=True,timeout=10,check=True)
        if not 0<float(result.stdout.strip())<=17:raise ValueError('Önizleme süresi geçersiz.')
        with lock:job.update(preview_status='ready',preview_error=None)
    except Cancelled:
        raise
    except Exception:
        if (preview/'process.log').is_file():shutil.copy2(preview/'process.log',directory/'preview-error.log')
        shutil.rmtree(preview,ignore_errors=True)
        with lock:job.update(preview_status='error',preview_error='Ses örneği hazırlanamadı. Tekrar deneyebilir veya MP3 indirebilirsin.')


def _job_error_fields(error):
    """Classify worker exception into persisted job error fields."""
    is_transient = isinstance(error, TransientError)
    is_size_limit = isinstance(error, SizeLimitError)
    error_kind = 'transient' if is_transient else 'size_limit' if is_size_limit else 'permanent'
    default_code = 'size_limit' if is_size_limit else 'processing_failed'
    return dict(
        status='error',
        error=str(error) if isinstance(error, ValueError) else 'İşlem tamamlanamadı. Başka bir bağlantı dene.',
        updated=time.time(),
        error_kind=error_kind,
        error_code=getattr(error, 'code', default_code),
        retryable=is_transient,
        upgrade=isinstance(error, JoinPrompt),
    )


def worker(inspect_only=False):
    while True:
        job_id, action = work.get_inspection() if inspect_only else work.get()
        try:
            with lock:
                job=jobs[job_id]
                check_job_access(job)
                if job['status']=='cancelled':continue
            if action=='preview':
                prepare_audio_preview(job_id)
                continue
            job['_started']=time.monotonic()
            for attempt in range(3):
                try:
                    check_job_access(job)
                    process(job_id, action)
                    break
                except TransientError as error:
                    if attempt==2:raise
                    with lock:
                        job.update(phase='retry',retry_count=attempt+1,speed=None,eta=None)
                        state.save(job)
                    delay=(10 if error.code=='rate_limit' else 2)*(attempt+1)
                    for _ in range(delay*10):
                        if job.get('cancel_requested'):raise Cancelled()
                        time.sleep(.1)
        except Cancelled:
            cancel_prewarm(job_id)
            clear_ephemeral_cookies(job_id)
            with lock:
                if job_id in jobs:
                    if jobs[job_id].get('dismiss_requested'):
                        accounts.finish_job(job_id,'cancelled',jobs[job_id])
                        state.delete(job_id)
                        del jobs[job_id]
                    else:
                        jobs[job_id].update(status='cancelled',updated=time.time())
                        accounts.finish_job(job_id,'cancelled',jobs[job_id])
            shutil.rmtree(DATA/job_id,ignore_errors=True)
        except Exception as error:
            app.logger.warning('Job %s failed: %s', job_id, type(error).__name__)
            clear_ephemeral_cookies(job_id)
            with lock:
                if job_id in jobs:
                    jobs[job_id].update(_job_error_fields(error))
                    accounts.finish_job(job_id, 'error', jobs[job_id])
            shutil.rmtree(DATA / job_id, ignore_errors=True)
        finally:
            with lock:
                if job_id in jobs:
                    jobs[job_id]['_action']=None
                    if jobs[job_id].get('dismiss_requested') or jobs[job_id].get('_purge'):
                        shutil.rmtree(DATA/job_id,ignore_errors=True)
                        state.delete(job_id)
                        del jobs[job_id]
                    else:
                        state.save(jobs[job_id])
            work.task_done()


last_maintenance = 0


def cleaner():
    global last_maintenance
    while True:
        with lock:
            for job_id, job in list(jobs.items()):
                owner=job.get('owner','')
                if owner.startswith('member:'):
                    member_id=owner.removeprefix('member:')
                    if not accounts.exists(member_id):
                        invalidate_member_jobs(member_id,True)
                        continue
                if job_id in _ephemeral_cookies and job['status'] not in ACTIVE and time.time() - job.get('updated', 0) > 600:
                    clear_ephemeral_cookies(job_id)
                if job['status'] not in ACTIVE and job_expired(job):
                    cancel_prewarm(job_id)
                    clear_ephemeral_cookies(job_id)
                    shutil.rmtree(DATA / job_id, ignore_errors=True)
                    del jobs[job_id]
                    state.delete(job_id)
            for path in DATA.iterdir():
                if path.is_dir() and path.name not in jobs and time.time() - path.stat().st_mtime > TTL:
                    shutil.rmtree(path, ignore_errors=True)
        if time.time() - last_maintenance > 6 * 3600:
            try:
                accounts.maintenance()
            except Exception:
                app.logger.exception('Account maintenance failed')
            last_maintenance = time.time()
        time.sleep(60)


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
    if request.path.startswith(BASE + '/api/') and request.path not in (BASE + '/api/login', BASE + '/api/register', BASE + '/api/logout', BASE + '/api/session', BASE + '/api/auth/google', BASE + '/api/auth/send-code', BASE + '/api/auth/reset-password'):
        if not session.get('authenticated'):
            if g.shortcut_request:
                if shortcut_token or authorization:
                    return jsonify(error='Kestirme anahtarın geçersiz veya iptal edilmiş. Hesabına girip Ayarlar → Bağlantılar bölümünden yeni anahtar oluştur.', upgrade=True), 401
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
        response.set_cookie(COOKIE, request.cookies[COOKIE], max_age=COOKIE_DAYS * 86400,
                            secure=True, httponly=True, samesite='Strict', path=BASE)
    response.headers['Cache-Control'] = (
        'private, max-age=86400' if request.path.startswith(BASE + '/static/')
        and request.args.get('v') and response.status_code == 200 else 'no-store')
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['Referrer-Policy'] = 'no-referrer'
    response.headers['X-Frame-Options'] = 'DENY'
    response.headers['X-Robots-Tag'] = 'noindex, nofollow'
    response.headers['Permissions-Policy'] = 'camera=(), microphone=(), geolocation=(), payment=()'
    response.headers['Content-Security-Policy'] = (
        "default-src 'self'; img-src 'self' https:; style-src 'self' 'unsafe-inline' https://accounts.google.com; "
        "script-src 'self' https://accounts.google.com/gsi/client; frame-src https://accounts.google.com/gsi/; connect-src 'self' https://accounts.google.com/gsi/; object-src 'none'; frame-ancestors 'none'; "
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
    return send_file(ROOT/'static'/'sw.js',mimetype='application/javascript')


def video_key(url, platform, video_index=None):
    u = urlsplit(url)
    path = u.path.rstrip('/')
    if platform == 'YouTube':
        identity = parse_qs(u.query).get('v', [''])[0] if path == '/watch' else path.split('/')[-1]
    elif platform == 'X':
        identity = re.search(r'/status/(\d+)', path).group(1)
        video = re.search(r'/video/(\d+)$', path)
        idx = int(video_index) if video_index is not None else (int(video.group(1)) if video else 1)
        identity += ':video:' + str(idx)
    elif platform == 'Facebook':
        qs = parse_qs(u.query)
        host = u.hostname.lower()
        fb_host = 'facebook.com' if (host == 'facebook.com' or host.endswith('.facebook.com')) else host
        if path in ('/watch', '/watch/live', '/video.php', '/video/video.php', '/video/embed'):
            vid = (qs.get('v') or qs.get('video_id') or [''])[0]
            identity = 'v:' + vid
        elif path in ('/permalink.php', '/story.php'):
            story = (qs.get('story_fbid') or qs.get('v') or [''])[0]
            page_id = qs.get('id', [''])[0]
            identity = 'story:' + story + (':' + page_id if page_id else '')
        else:
            norm_path = '/reel/' + path[len('/reels/'):] if path.startswith('/reels/') else path
            identity = fb_host + norm_path
    else:
        identity = u.hostname.lower() + path
    return platform + ':' + identity


def restore_jobs():
    work.maxsize = 96  # A running job plus a full waiting queue may survive a restart.
    with accounts.db() as db:
        members = {row[0] for row in db.execute('SELECT id FROM members')}
    for job in sorted(state.load(), key=lambda j: j.get('_order', 0)):
        key = job['id']
        if not re.fullmatch('[a-f0-9]{32}', key):
            state.delete(key)
            continue
        if job.get('owner', '').removeprefix('member:') not in members:
            state.delete(key)
            shutil.rmtree(DATA / key, ignore_errors=True)
            continue
        if job['status'] not in ACTIVE and job_expired(job):
            state.delete(key)
            continue
        job['_started'] = time.monotonic()
        if job['status'] == 'cancelling':
            job.update(status='cancelled', _action=None)
        elif job['status'] in ACTIVE:
            job.update(status='queued', progress=0, phase='queued', speed=None, eta=None, recovered=True)
            job.pop('_parts', None)
        if job['status'] == 'complete' and not job_output_exists(job, DATA / key):
            job.update(status='error', error='Dosyanın süresi doldu. Yeniden hazırla.')
        jobs[key] = job
        if not accounts.authorized(job['owner'].removeprefix('member:')):
            job.update(status='cancelled', cancel_requested=True, _action=None)
            shutil.rmtree(DATA / key, ignore_errors=True)
            state.save(job)
            continue
        if job['status'] == 'queued':
            work.put_nowait((key, job.get('_action') or ('download' if job.get('quality') is not None else 'inspect')))
        else:
            state.save(job)
    work.maxsize = 12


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

