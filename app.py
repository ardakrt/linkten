import base64
import hmac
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
import threading
import time
import urllib.request
from datetime import timedelta
from pathlib import Path
from urllib.parse import parse_qs, quote, urlsplit

from flask import Flask, Response, jsonify, redirect, request, send_file, session, g
from werkzeug.middleware.proxy_fix import ProxyFix
from accounts import Accounts, COOKIE, COOKIE_DAYS, email_address
from media import AUDIO_RATES, estimate_sizes, extension, output_options, shortcut_quality_labels
from download_settings import settings as download_settings
from job_state import JobState, JobQueue
from progress_info import update_progress
from ios_media import native_format, native_format_for_height, prepare_photos
from instagram_photos import photo_entries, prepare_images
from shortcut_details import best_source_size, quality_options, resolve_quality, alternatives, stage_details
from download_errors import DownloadError, TransientError, classify_download_error
from reuse import reuse_metadata, reuse_output
from mailer import send_verification_email
import member_data
from legal import register_legal

ROOT = Path(__file__).resolve().parent
DATA = Path(os.environ.get('DATA_DIR', ROOT / 'data'))
DATA.mkdir(parents=True, exist_ok=True)
BASE = '/indir'
app = Flask(__name__, static_folder='static', static_url_path=BASE + '/static')
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1)
app.secret_key = os.environ['SESSION_SECRET']
app.config.update(MAX_CONTENT_LENGTH=4096, SESSION_COOKIE_NAME='video_panel',
                  SESSION_COOKIE_SECURE=True, SESSION_COOKIE_HTTPONLY=True,
                  SESSION_COOKIE_SAMESITE='Strict', SESSION_COOKIE_PATH=BASE,
                  PERMANENT_SESSION_LIFETIME=timedelta(hours=12))
MEMBERS_ADMIN_KEY = os.environ.get('MEMBERS_ADMIN_KEY', '')
accounts = Accounts(DATA / 'members.sqlite3')
register_legal(app, BASE)
YTDLP = os.environ.get('YTDLP', '/opt/video-downloader/bin/yt-dlp')
FFMPEG = os.environ.get('FFMPEG_DIR', '/opt/video-downloader/bin')
DENO = os.environ.get('DENO', '/opt/video-downloader/bin/deno')
YOUTUBE_COOKIES = Path(os.environ.get('YOUTUBE_COOKIES_FILE', '/var/lib/video-downloader/youtube-cookies.txt'))
YOUTUBE_PROXY = os.environ.get('YOUTUBE_PROXY', '').strip()
GOOGLE_CLIENT_ID = os.environ.get('GOOGLE_CLIENT_ID', '455219079331-pb9upn4nqi3ucbltvecnrrjd9nv6970r.apps.googleusercontent.com').strip()
NGINX_ACCEL = os.environ.get('NGINX_ACCEL', '0') == '1'
DOWNLOAD_RATE = os.environ.get('DOWNLOAD_RATE', '64M')
YTDLP_WORKER_PYTHON = os.environ.get('YTDLP_WORKER_PYTHON', '')
extractor_worker = None
extractor_lock = threading.Lock()
jobs = {}
lock = threading.RLock()
state = JobState(DATA / 'jobs.sqlite3')
work = JobQueue(jobs, state)
ACTIVE = ('queued', 'inspecting', 'downloading', 'cancelling')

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
           'twitter.com': 'X', 'tiktok.com': 'TikTok', 'instagram.com': 'Instagram'}
HOSTS = {'youtube.com', 'www.youtube.com', 'm.youtube.com', 'music.youtube.com', 'youtu.be',
         'x.com', 'www.x.com', 'twitter.com', 'www.twitter.com', 'mobile.twitter.com',
         'tiktok.com', 'www.tiktok.com', 'm.tiktok.com', 'vm.tiktok.com', 'vt.tiktok.com',
         'instagram.com', 'www.instagram.com'}
_REAL_GETADDRINFO = socket.getaddrinfo
_host_dns_cache = {}
_host_dns_lock = threading.Lock()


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
        raise ValueError('YouTube, X, TikTok veya Instagram bağlantısı kullan.')
    path = u.path.rstrip('/')
    if platform == 'YouTube':
        valid = bool(re.fullmatch(r'/[A-Za-z0-9_-]{11}', path)) if host == 'youtu.be' else (
            (path == '/watch' and bool(re.fullmatch(r'[A-Za-z0-9_-]{11}', parse_qs(u.query).get('v', [''])[0])))
            or bool(re.fullmatch(r'/(shorts|embed)/[A-Za-z0-9_-]{11}', path)))
    elif platform == 'X':
        valid = bool(re.fullmatch(r'/(?:[^/]+/status|i/(?:web/)?status)/\d+(?:/video/\d+)?', path))
    elif platform == 'Instagram':
        valid = bool(re.fullmatch(r'/(p|reel|reels|tv)/[A-Za-z0-9_-]+', path))
    else:
        valid = bool(re.fullmatch(r'/[A-Za-z0-9_-]+', path)) if host in ('vm.tiktok.com', 'vt.tiktok.com') else bool(
            re.fullmatch(r'/@[^/]+/(?:video|photo)/\d+|/t/[A-Za-z0-9_-]+', path))
    if not valid:
        raise ValueError('Profil veya yönlendirme yerine tek bir videonun bağlantısını kullan.')
    use_cache = socket.getaddrinfo is _REAL_GETADDRINFO
    now = time.monotonic()
    if not (use_cache and _host_dns_cache.get(host, 0.0) > now):
        addresses = socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM)
        if not addresses or any(not ipaddress.ip_address(a[4][0]).is_global for a in addresses):
            raise ValueError('Bu bağlantıya erişilemiyor.')
        if use_cache:
            with _host_dns_lock:
                _host_dns_cache[host] = now + 60.0
    return value.strip(), platform


def command(url):
    args = [YTDLP, '--ignore-config', '--no-playlist', '--no-warnings',
            '--use-extractors', 'youtube.*,twitter.*,tiktok.*,vm.tiktok,instagram.*,end',
            '--socket-timeout', '20', '--retries', '2', '--fragment-retries', '2',
            '--js-runtimes', 'deno:' + DENO, '--ffmpeg-location', FFMPEG,
            '--max-filesize', str(MAX_BYTES), '--match-filter', '!is_live & duration <=? 1800',
            '--', url]
    host = (urlsplit(url).hostname or '').lower()
    # A status can include both its own and a quoted video's media. Keep one
    # entry even during a fresh download, without breaking card-only videos.
    if host in ('x.com', 'www.x.com', 'twitter.com', 'www.twitter.com', 'mobile.twitter.com'):
        args = args[:-2] + ['--playlist-items', '1'] + args[-2:]
    if host == 'youtu.be' or host == 'youtube.com' or host.endswith('.youtube.com'):
        if YOUTUBE_PROXY:
            args = args[:-2] + ['--proxy', YOUTUBE_PROXY] + args[-2:]
        if YOUTUBE_COOKIES.is_file():
            args = args[:-2] + ['--cookies', str(YOUTUBE_COOKIES)] + args[-2:]
    return args


WARP_CLI = os.environ.get('WARP_CLI', '/usr/bin/warp-cli')
BAD_WARP_PREFIXES = ('2a09:bac1:',)


def stop_extractor():
    global extractor_worker
    if extractor_worker is not None:
        try:
            os.killpg(extractor_worker.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        extractor_worker.wait()
        for stream in (extractor_worker.stdin, extractor_worker.stdout):
            stream.close()
        extractor_worker = None


def warm_extractor():
    global extractor_worker
    if not YTDLP_WORKER_PYTHON or not Path(YTDLP_WORKER_PYTHON).is_file():
        return
    if not extractor_lock.acquire(blocking=False):
        return
    try:
        if extractor_worker is None or extractor_worker.poll() is not None:
            stop_extractor()
            extractor_worker = subprocess.Popen(
                [YTDLP_WORKER_PYTHON, '-u', str(ROOT / 'extractor_worker.py')],
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                start_new_session=True)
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
        job['cancel_requested']=True
        if delete:job['_purge']=True
        running=job['status'] in ACTIVE and key not in pending
        if key in pending:work.discard(key)
        job.update(status='cancelling' if running else 'cancelled',_action=None)
        accounts.finish_job(key,'cancelled',job)
        state.save(job)
        if not running:
            shutil.rmtree(DATA/key,ignore_errors=True)
            if delete:jobs.pop(key,None)


def run_process(args, directory, timeout, job_id):
    global extractor_worker
    logfile = directory / 'process.log'
    persistent = bool(YTDLP_WORKER_PYTHON) and args[0] == YTDLP
    primary_persistent = persistent and extractor_lock.acquire(blocking=False)
    with logfile.open('wb') as out:
        try:
            if persistent:
                if primary_persistent:
                    if extractor_worker is None or extractor_worker.poll() is not None:
                        stop_extractor()
                        extractor_worker = subprocess.Popen(
                            [YTDLP_WORKER_PYTHON, '-u', str(ROOT / 'extractor_worker.py')],
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                            start_new_session=True)
                    proc = extractor_worker
                else:
                    proc = subprocess.Popen(
                        [YTDLP_WORKER_PYTHON, '-u', str(ROOT / 'extractor_worker.py')],
                        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                        start_new_session=True)
                proc.stdin.write((json.dumps(dict(args=args[1:], log=str(logfile))) + '\n').encode())
                proc.stdin.flush()
            else:
                proc = subprocess.Popen(args, stdout=out, stderr=subprocess.STDOUT,
                                        cwd=directory, start_new_session=True)
            returncode = None
            retire = False
            start = time.monotonic()
            security_check = 0
            disk_check = 0
            progress_check = 0
            last_log_size = -1
            try:
                while True:
                    if jobs[job_id].get('cancel_requested'):
                        raise Cancelled()
                    if time.monotonic() >= security_check:
                        check_job_access(jobs[job_id])
                        with lock:
                            if owner_bytes(jobs[job_id]['owner'])>MEMBER_DISK_BYTES:
                                raise ValueError('Dosya kotan doldu. Daha düşük kaliteyle yeniden dene.')
                        if directory.name=='preview' and sum(p.stat().st_size for p in directory.glob('*') if p.is_file())>10*1024*1024:
                            raise ValueError('Ses örneği için kaynak dosya çok büyük.')
                        security_check=time.monotonic()+1
                    if persistent and select.select([proc.stdout], [], [], 0)[0]:
                        reply = proc.stdout.readline()
                        if not reply:
                            raise ValueError('İndirici yeniden başlatılıyor. Bağlantıyı tekrar gönder.')
                        response = json.loads(reply)
                        returncode = response['returncode']
                        retire = response.get('retire', False)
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
                    if jobs[job_id]['status'] == 'downloading' and now >= progress_check and log_size != last_log_size:
                        with logfile.open('rb') as stream:
                            stream.seek(max(0, log_size - 3000))
                            tail = stream.read().decode('utf-8', 'replace')
                        with lock:
                            update_progress(jobs[job_id], tail)
                    if now >= progress_check:
                        last_log_size = log_size
                        progress_check = now + 0.3
                    if persistent:
                        try:
                            select.select([proc.stdout], [], [], 0.1)
                        except (OSError, ValueError, TypeError):
                            time.sleep(0.1)
                    else:
                        time.sleep(0.1)
            finally:
                if persistent:
                    if primary_persistent:
                        if returncode is None or retire:
                            stop_extractor()
                    else:
                        try:
                            os.killpg(proc.pid, signal.SIGKILL)
                        except ProcessLookupError:
                            pass
                        proc.wait()
                        for stream in (proc.stdin, proc.stdout):
                            if stream:
                                stream.close()
                else:
                    try:
                        os.killpg(proc.pid, signal.SIGKILL)
                    except ProcessLookupError:
                        pass
                    proc.wait()
        finally:
            if primary_persistent:
                extractor_lock.release()
                if retire:
                    threading.Thread(target=warm_extractor, daemon=True).start()
    text = logfile.read_text(errors='replace')
    if returncode:
        details = next((line for line in reversed(text.splitlines()) if 'ERROR:' in line), 'Downloader failed')
        app.logger.warning('Downloader: %s', re.sub(r'https?://\S+', '[URL]', details)[:600])
        error=classify_download_error('\n'.join(line for line in text.splitlines() if 'ERROR:' in line or line.startswith('AKIS_ERROR ')) or text[-4000:])
        if '[youtube]' in text.lower() and error.code in ('platform_blocked','login_required','rate_limit'):
            if '--load-info-json' not in args and rotate_youtube_proxy(directory, job_id):
                jobs[job_id]['timings']['warp_rotations'] = jobs[job_id]['timings'].get('warp_rotations', 0) + 1
                raise TransientError(str(error),error.code)
        raise error
    return text


def process(job_id, action):
    job = jobs[job_id]
    check_job_access(job)
    phase_start = time.monotonic()
    directory = DATA / job_id
    directory.mkdir(exist_ok=True)
    if shutil.disk_usage(DATA).free < MIN_FREE_BYTES:
        raise ValueError('Sunucuda yeterli boş alan yok. Daha sonra tekrar dene.')
    if action == 'inspect':
        with lock:
            job.update(status='inspecting',phase='inspect')
            state.save(job)
        args = command(job['url'])
        photo_mode = job.get('include_photos') and job['platform'] in ('Instagram','TikTok','X')
        inspect_options = ['--dump-single-json', '--skip-download']
        if photo_mode:inspect_options.append('--ignore-no-formats-error')
        gallery_used=False
        with lock:
            cached_metadata = reuse_metadata(job, jobs, DATA, job_expired)
        try:
            text = cached_metadata if cached_metadata is not None else run_process(args[:-2] + inspect_options + args[-2:], directory, 100, job_id)
            if cached_metadata is not None:
                job['timings']['metadata_cache_hit'] = True
        except TransientError:
            raise
        except ValueError as error:
            if not photo_mode or job['platform'] not in ('TikTok','X'):raise
            if isinstance(error,DownloadError) and error.code not in ('unknown','no_media','unsupported'):raise
            python=os.environ.get('PHOTO_EXTRACT_PYTHON',str(ROOT/'photo-runtime/bin/python'))
            if not Path(python).is_file():raise
            text=run_process([python,str(ROOT/'photo_extract.py'),job['url']],directory,100,job_id)
            gallery_used=True
        info = next((json.loads(line) for line in text.splitlines() if line.startswith('{')), None)
        # --no-playlist alone does not flatten Twitter multi-video results.
        # Select only a playable entry; photo playlists retain their own path.
        if job.get('platform') == 'X' and info and info.get('_type') in ('playlist','multi_video'):
            entries = info.get('entries') or []
            first = entries[0] if entries else None
            if isinstance(first,dict) and any(f.get('vcodec') not in (None,'none') for f in first.get('formats',[])):
                info = first
        # X can return success with metadata but no playable formats for photos.
        if photo_mode and job['platform'] in ('TikTok','X') and not gallery_used and not any(
                f.get('vcodec') not in (None,'none') for f in (info or {}).get('formats',[])):
            python=os.environ.get('PHOTO_EXTRACT_PYTHON',str(ROOT/'photo-runtime/bin/python'))
            text=run_process([python,str(ROOT/'photo_extract.py'),job['url']],directory,100,job_id)
            info=next((json.loads(line) for line in text.splitlines() if line.startswith('{')),None)
        images = photo_entries(info) if photo_mode and info else None
        if images:
            with lock:
                job.update(status='downloading',phase='photos',title=info.get('title') or 'Fotoğraflar',progress=10)
                state.save(job)
            items = prepare_images(images,directory,args,FFMPEG,
                lambda argv:run_process(argv,directory,180,job_id))
            if job.get('owner','').startswith('guest:') and sum(i['size'] for i in items)>GUEST_DISK_BYTES:
                raise JoinPrompt('Bu fotoğraf gönderisi misafir indirme sınırı olan 300 MB’ı aşıyor. Ücretsiz kayıt olursan 8 GB kotayla tüm fotoğrafları indirebilirsin.')
            if NGINX_ACCEL and items:
                subprocess.run(['/usr/bin/setfacl', '-m', 'u:nginx:--x', str(directory)],
                               check=True, timeout=10)
                subprocess.run(['/usr/bin/setfacl', '-m', 'u:nginx:r--'] +
                               [str(directory / f"photo-{i['index']}.jpg") for i in items],
                               check=True, timeout=10)
            with lock:
                check_job_access(job)
                job['timings']['total'] = round(time.monotonic()-job['_started'],3)
                job.update(status='complete',phase='complete',progress=100,media_type='image',
                    items=items,image_count=len(items),quality='best',size=sum(i['size'] for i in items),
                    updated=time.time(),_expires_at=time.time()+TTL)
                state.save(job)
            accounts.finish_job(job_id,'complete',job)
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
        if cached_metadata is None:
            metadata.write_text(json.dumps(info), encoding='utf-8')
        metadata.chmod(0o600)
        formats = info.get('formats') or []
        heights = sorted({int(f['height']) for f in formats if f.get('height') and f.get('vcodec') != 'none'})
        maximum = max(heights) if heights else None
        qualities = [h for h in (360, 480, 720, 1080, 1440, 2160) if maximum and maximum >= h]
        if maximum and maximum not in qualities:
            qualities.append(maximum)
        if job.get('select_quality'):
            qualities=sorted(h for h in heights if 1<=h<=8640)
        with lock:
            check_job_access(job)
            job.update(status='ready', title=info.get('title') or 'Video',
                       duration=info.get('duration'), thumbnail=info.get('thumbnail'),
                       qualities=['best'] + sorted(qualities), max_height=maximum, updated=time.time(),
                       estimates=estimate_sizes(info,qualities),best_source_bytes=best_source_size(info),
                       audio_available=any(f.get('acodec') not in (None,'none') for f in formats))
            if job.get('select_quality'):
                job['quality_labels']=shortcut_quality_labels(formats)
                job['best_source_bytes']=best_source_size(info)
            job['timings']['inspect'] = round(time.monotonic() - phase_start, 3)
            state.save(job)
            if job['auto_prepare']:
                job.update(download_settings(job, job.get('duration') or 0))
                if job.get('mode')=='audio' and not job['audio_available']:
                    raise ValueError('Bu videoda indirilebilen bir ses kanalı bulunamadı.')
                requested = job['requested_quality']
                job['quality'] = (requested if job.get('mode')=='audio' else 'best' if requested == 'best' else
                                  max((h for h in qualities if h <= requested), default=min(qualities) if qualities else 'best'))
                job['status'] = 'downloading'
        if job['auto_prepare']:
            process(job_id, 'download')
    else:
        with lock:
            job.update(status='downloading',phase='download')
            state.save(job)
            cached_output = reuse_output(job, jobs, DATA, job_expired, extension, TTL)
            if cached_output:
                check_job_access(job)
                job['timings'].update(output_cache_hit=True, total=round(time.monotonic()-job['_started'],3))
                job.update(status='complete',phase='complete',progress=100,updated=time.time(),**cached_output)
                if NGINX_ACCEL:
                    subprocess.run(['/usr/bin/setfacl','-m','u:nginx:--x',str(directory)],check=True,timeout=10)
                state.save(job)
                accounts.finish_job(job_id,'complete',job)
                return
        height = job['quality']
        args = command(job['url'])
        options = output_options(directory,height,job.get('mode','video'),DOWNLOAD_RATE,job.get('platform'))
        metadata = directory / 'source.info.json'
        reuse = metadata.is_file() and time.time() - metadata.stat().st_mtime < 300
        if job.get('ios_compatible') and height == 'best' and reuse:
            source_info=json.loads(metadata.read_text(encoding='utf-8'))
            preferred = native_format(source_info)
            if preferred:
                options[options.index('-f')+1] = preferred + '/bv*+ba/b'
            selected=source_info.get('requested_formats') or [source_info]
            if preferred:
                by_id={str(f.get('format_id')):f for f in source_info.get('formats',[])}
                selected=[by_id.get(identifier,{}) for identifier in preferred.split('+')]
            known_bytes=sum(f.get('filesize') or 0 for f in selected)
            if known_bytes > MAX_BYTES:
                raise SizeLimitError('Seçilen kalite 2 GB sınırını aşıyor. Daha düşük bir kalite seç.')
        elif job.get('ios_compatible') and isinstance(height, int) and job.get('mode','video')=='video' and reuse:
            # Same resolution in H264 avoids a CPU-bound libx264 transcode on 2 ARM cores.
            preferred = native_format_for_height(json.loads(metadata.read_text(encoding='utf-8')), height)
            if preferred:
                options[options.index('-f')+1] = preferred + '/' + options[options.index('-f')+1]
        source = ['--load-info-json', str(metadata)] if reuse else args[-2:]
        try:
            run_process(args[:-2] + options + source, directory, 900, job_id)
        except ValueError:
            # Signed URLs may expire or be invalidated by the platform. Refresh once.
            log = (directory / 'process.log').read_text(errors='replace')
            if not reuse or not any(marker in log for marker in ('HTTP Error 403', 'HTTP Error 410', 'HTTP Error 404')):
                raise
            job['timings']['refreshed_source'] = True
            # A refreshed extraction can change IDs and available resolutions.
            options = output_options(directory,height,job.get('mode','video'),DOWNLOAD_RATE,job.get('platform'))
            run_process(args[:-2] + options + args[-2:], directory, 900, job_id)
        job['timings']['transfer_merge'] = round(time.monotonic() - phase_start, 3)
        file = directory / ('video.'+extension(job))
        if not file.exists() or file.stat().st_size == 0:
            download_log=(directory/'process.log').read_text(errors='replace')
            if any(message in download_log.lower() for message in ('larger than max-filesize','larger than the max-filesize')):
                raise SizeLimitError('Seçilen kalite 2 GB sınırını aşıyor. Daha düşük bir kalite seç.')
            raise ValueError('Video bu kalitede hazırlanamadı. Başka bir kalite veya bağlantı dene.')
        if file.stat().st_size > MAX_BYTES:
            raise SizeLimitError('Video 2 GB sınırını aşıyor. Daha düşük kalite seç.')
        if job.get('owner','').startswith('guest:') and file.stat().st_size > GUEST_DISK_BYTES:
            raise GuestSizeLimit('Bu video misafir indirme sınırı olan 300 MB’ı aşıyor. Ücretsiz kayıt olursan 2 GB’a kadar indirebilirsin.')
        if job.get('ios_compatible'):
            with lock:
                job.update(phase='iphone', progress=98, speed=None, eta=None)
                state.save(job)
            iphone_started = time.monotonic()
            job['iphone_transcoded'] = prepare_photos(file, FFMPEG,
                lambda args: run_process(args, directory, 900, job_id), platform=job.get('platform'))
            job['timings']['iphone_prepare'] = round(time.monotonic() - iphone_started, 3)
            if file.stat().st_size > MAX_BYTES:
                raise SizeLimitError('iPhone için hazırlanan video 2 GB sınırını aşıyor. Daha düşük kalite seç.')
        with lock:
            job.update(phase='verify',progress=max(98,job.get('progress',0)),speed=None,eta=None)
        if not (0 < (job.get('duration') or 0) <= 1800) or job.get('iphone_transcoded'):
            probe = subprocess.run([str(Path(FFMPEG) / 'ffprobe'), '-v', 'error', '-show_entries',
                                    'format=duration', '-of', 'default=nw=1:nk=1', str(file)],
                                   capture_output=True, text=True, timeout=15, check=True)
            if float(probe.stdout.strip()) > 1800:
                raise ValueError('En fazla 30 dakikalık bir video seç.')
        if NGINX_ACCEL:
            # Grant traversal and read access only to the finished video.
            subprocess.run(['/usr/bin/setfacl', '-m', 'u:nginx:--x', str(directory)],
                           check=True, timeout=10)
            subprocess.run(['/usr/bin/setfacl', '-m', 'u:nginx:r--', str(file)],
                           check=True, timeout=10)
        with lock:
            check_job_access(job)
            job['timings']['total'] = round(time.monotonic() - job['_started'], 3)
            job.update(status='complete', phase='complete', progress=100, size=file.stat().st_size, updated=time.time(),_expires_at=time.time()+TTL)
            state.save(job)
        accounts.finish_job(job_id,'complete',job)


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
        args=command(job['url'])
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
            with lock:
                if job_id in jobs:
                    jobs[job_id].update(status='error', error=str(error) if isinstance(error, ValueError)
                                        else 'İşlem tamamlanamadı. Başka bir bağlantı dene.', updated=time.time(),
                                        error_kind='transient' if isinstance(error,TransientError) else 'size_limit' if isinstance(error,SizeLimitError) else 'permanent',
                                        error_code=getattr(error,'code','size_limit' if isinstance(error,SizeLimitError) else 'processing_failed'),
                                        retryable=isinstance(error,TransientError),
                                        upgrade=isinstance(error, JoinPrompt))
                    accounts.finish_job(job_id,'error',jobs[job_id])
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
                if job['status'] not in ACTIVE and job_expired(job):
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


def is_extension_request():
    origin = request.headers.get('Origin', '')
    if origin:
        return bool(re.fullmatch(r'chrome-extension://[a-p]{32}', origin))
    return request.headers.get('X-Akis-Client') == 'chrome-extension'


def request_cookie_token():
    token = request.cookies.get(COOKIE, '')
    if not token and is_extension_request():
        token = request.headers.get('X-Akis-Session', '')
    return token


@app.before_request
def access():
    if request.method in ('POST', 'PUT', 'PATCH', 'DELETE'):
        origin = request.headers.get('Origin')
        ext_req = is_extension_request()
        if origin and not ext_req and urlsplit(origin).netloc != request.host:
            return jsonify(error='Geçersiz istek kaynağı.'), 403
        if not ext_req and request.headers.get('Sec-Fetch-Site') not in (None, 'same-origin', 'none'):
            return jsonify(error='Geçersiz istek kaynağı.'), 403
        if request.mimetype != 'application/json':
            return jsonify(error='JSON isteği gerekli.'), 415
        if not isinstance(request.get_json(silent=True), dict):
            return jsonify(error='Geçersiz istek.'), 400
    if request.path.startswith(BASE + '/api/'):
        g.shortcut_request = request.path.startswith(BASE + '/api/shortcut/')
        if g.shortcut_request:
            authorization = request.headers.get('Authorization','')
            g.video_user = accounts.authenticate_shortcut(authorization[7:] if authorization.startswith('Bearer ') else '')
        else:
            g.video_user = accounts.authenticate(request_cookie_token())
        # Never accept the old shared-password session as membership authorization.
        if session.get('owner') and not str(session.get('owner')).startswith(('member:', 'guest:')):
            session.clear()
        session['authenticated'] = bool(g.video_user)
        if g.video_user:
            session['owner'] = 'member:' + g.video_user['id']
        elif request.cookies.get(COOKIE):
            # A present but invalid/revoked member cookie is treated as unauthenticated member attempt
            session.pop('owner', None)
        else:
            if not session.get('guest_id'):
                session['guest_id'] = secrets.token_hex(16)
            session['owner'] = 'guest:' + session['guest_id']
    if request.path.startswith(BASE + '/api/') and request.path not in (BASE + '/api/login', BASE + '/api/register', BASE + '/api/logout', BASE + '/api/session', BASE + '/api/auth/google', BASE + '/api/auth/send-code', BASE + '/api/auth/reset-password'):
        if not session.get('authenticated'):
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
            if g.shortcut_request:
                return jsonify(error='Kestirme için bir API anahtarı gerekiyor. Ücretsiz kayıt olup ayarlardan anahtarını alabilirsin.', upgrade=True), 401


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


@app.get(BASE + '/gecmis')
@app.get(BASE + '/gecmis/')
def history_page():
    if not accounts.authenticate(request.cookies.get(COOKIE)):
        return redirect(BASE + '/')
    return send_file(ROOT / 'static' / 'history.html')


@app.get(BASE + '/ayarlar')
@app.get(BASE + '/ayarlar/')
def settings_page():
    if not accounts.authenticate(request.cookies.get(COOKIE)):
        return redirect(BASE + '/')
    return send_file(ROOT / 'static' / 'settings.html')


@app.get('/robots.txt')
@app.get(BASE + '/robots.txt')
def robots():
    return Response("User-agent: *\nDisallow: /\n", mimetype='text/plain')


@app.get(BASE + '/sw.js')
def service_worker():
    return send_file(ROOT/'static'/'sw.js',mimetype='application/javascript')


@app.get(BASE + '/api/session')
def session_info():
    user = getattr(g, 'video_user', None)
    return jsonify(authenticated=bool(user), email=user['email'] if user else None, google_client_id=GOOGLE_CLIENT_ID)


@app.post(BASE + '/api/auth/google')
def auth_google():
    payload = request.get_json() or {}
    credential = payload.get('credential')
    if not credential or not isinstance(credential, str) or len(credential) > 4096:
        return jsonify(error='Geçersiz Google kimlik bilgisi.'), 400
    if accounts.limited('oauth-ip', request.remote_addr or '', 20, 300):
        return jsonify(error='Çok fazla giriş denemesi. 5 dakika sonra tekrar dene.'), 429
    try:
        req = urllib.request.Request(
            'https://oauth2.googleapis.com/tokeninfo?id_token=' + quote(credential),
            headers={'User-Agent': 'Akis-OAuth/1.0'}
        )
        with urllib.request.urlopen(req, timeout=10) as resp:
            info = json.loads(resp.read().decode('utf-8'))
    except Exception:
        return jsonify(error='Google kimliği doğrulanamadı. Tekrar dene.'), 400

    aud = info.get('aud')
    if aud != GOOGLE_CLIENT_ID:
        return jsonify(error='Google istemci kimliği eşleşmedi.'), 400
    if str(info.get('email_verified')).lower() != 'true':
        return jsonify(error='Google e-posta adresi doğrulanmamış.'), 400

    email = info.get('email')
    subject = info.get('sub')
    if not isinstance(subject, str) or not subject or len(subject) > 255:
        return jsonify(error='Geçersiz Google kullanıcı kimliği.'), 400
    name = info.get('name') or info.get('given_name') or ''
    try:
        token = accounts.login_oauth(
            email=email,
            subject=subject,
            display_name=name,
            remember=True,
            device=request.user_agent.string,
            ip=request.remote_addr or ''
        )
    except (ValueError, PermissionError) as error:
        return jsonify(error=str(error)), 400

    session.clear()
    body = dict(ok=True)
    if is_extension_request():
        body['session_token'] = token
    response = jsonify(**body)
    response.set_cookie(COOKIE, token, max_age=COOKIE_DAYS * 86400,
                        secure=True, httponly=True, samesite='Strict', path=BASE)
    return response


@app.post(BASE + '/api/login')
def login():
    payload = request.get_json()
    if accounts.limited('login-ip', request.remote_addr or '', 20, 300):
        return jsonify(error='Çok fazla giriş denemesi. 5 dakika sonra tekrar dene.'), 429
    try:
        email = email_address(payload.get('email'))
        identity=(request.remote_addr or '')+'|'+email
        if accounts.limited('login-pair', identity, 10, 300):
            return jsonify(error='Çok fazla giriş denemesi. 5 dakika sonra tekrar dene.'), 429
        if not isinstance(payload.get('remember', False), bool):
            raise ValueError('Geçersiz giriş tercihi.')
        if not login_slots.acquire(blocking=False):
            return jsonify(error='Giriş servisi meşgul. Biraz sonra tekrar dene.'),429
        try:
            token = accounts.login(email, payload.get('password'), payload.get('remember', False),request.user_agent.string)
        finally:
            login_slots.release()
        accounts.clear_limit('login-pair',identity)
    except ValueError as error:
        return jsonify(error=str(error)), 401
    except PermissionError as error:
        return jsonify(error=str(error)), 403
    accounts.logout(request_cookie_token())
    session.clear()
    body = dict(ok=True)
    if is_extension_request():
        body['session_token'] = token
    response = jsonify(**body)
    response.set_cookie(COOKIE, token, max_age=COOKIE_DAYS * 86400 if payload.get('remember') else None,
                        secure=True, httponly=True, samesite='Strict', path=BASE)
    return response


@app.post(BASE + '/api/auth/send-code')
def send_code():
    if accounts.limited('send-code-ip', request.remote_addr or '', 15, 3600):
        return jsonify(error='Çok fazla kod isteği gönderildi. Lütfen biraz sonra tekrar dene.'), 429
    payload = request.get_json() or {}
    email = payload.get('email', '')
    purpose = payload.get('purpose', 'register')
    member_id = None
    if purpose == 'change-email':
        if not g.video_user:
            return jsonify(error='E-posta değiştirmek için giriş yap.'), 401
        member_id = g.video_user['id']
        if accounts.limited('change-email-code', member_id, 5, 3600):
            return jsonify(error='Çok fazla kod isteği. Bir süre sonra tekrar dene.'), 429
    try:
        code = accounts.create_email_code(email, purpose, member_id=member_id)
        ok, reason = send_verification_email(email, code, purpose)
        if not ok:
            return jsonify(error='E-posta gönderilemedi. Lütfen sistem yöneticisi ile iletişime geç.'), 500
    except ValueError as error:
        return jsonify(error=str(error)), 400
    return jsonify(ok=True, message='Doğrulama kodu e-posta adresine gönderildi.')


@app.post(BASE + '/api/auth/reset-password')
def reset_password():
    if accounts.limited('reset-password-ip', request.remote_addr or '', 10, 3600):
        return jsonify(error='Çok fazla deneme yapıldı. Daha sonra tekrar dene.'), 429
    payload = request.get_json() or {}
    email = payload.get('email')
    code = payload.get('code')
    new_password = payload.get('new_password')
    if not email or not code or not new_password:
        return jsonify(error='Tüm alanları doldurmalısın.'), 400
    try:
        accounts.reset_password(email, code, new_password)
    except ValueError as error:
        return jsonify(error=str(error)), 400
    return jsonify(ok=True, message='Şifren başarıyla yenilendi. Yeni şifrenle giriş yapabilirsin.')


@app.post(BASE + '/api/register')
def register():
    if accounts.limited('register', request.remote_addr or '', 5, 3600):
        return jsonify(error='Çok fazla kayıt isteği. Daha sonra tekrar dene.'), 429
    payload = request.get_json() or {}
    code = payload.get('code')
    if not code:
        return jsonify(error='E-posta doğrulama kodu gerekli.'), 400
    try:
        accounts.create(payload.get('email'), payload.get('password'), approved=True, ip=request.remote_addr or '', code=code)
    except ValueError as error:
        return jsonify(error=str(error)), 400
    return jsonify(ok=True, message='Hesabın başarıyla oluşturuldu ve doğrulandı. Şimdi giriş yapabilirsin.'), 201


@app.post(BASE + '/api/logout')
def logout():
    accounts.logout(request_cookie_token())
    session.clear()
    response = jsonify(ok=True)
    response.delete_cookie(COOKIE, path=BASE, secure=True, httponly=True, samesite='Strict')
    return response


@app.get(BASE + '/api/sessions')
def sessions():
    return jsonify(items=accounts.sessions(g.video_user['id'],request_cookie_token()))


@app.route(BASE + '/api/profile', methods=['GET','POST'])
def profile_settings():
    member_id = g.video_user['id']
    if request.method == 'GET':
        return jsonify(profile=accounts.profile(member_id))
    if accounts.limited('profile-update', member_id, 15, 300):
        return jsonify(error='Çok fazla ayar değişikliği. 5 dakika sonra tekrar dene.'),429
    if not login_slots.acquire(blocking=False):
        return jsonify(error='Hesap servisi meşgul. Biraz sonra tekrar dene.'),429
    try:
        profile = accounts.update_profile(member_id,request_cookie_token(),request.get_json())
    except ValueError as error:
        return jsonify(error=str(error)),400
    finally:
        login_slots.release()
    return jsonify(ok=True,profile=profile)


@app.post(BASE + '/api/sessions/revoke')
def revoke_session():
    selected=request.get_json().get('id')
    if selected!='all' and (not isinstance(selected,str) or not re.fullmatch('[a-f0-9]{64}',selected)):
        return jsonify(error='Geçerli bir oturum seç.'),400
    current=accounts.digest(request_cookie_token())
    accounts.revoke_session(g.video_user['id'],None if selected=='all' else selected)
    response=jsonify(ok=True,logged_out=selected in ('all',current))
    if selected in ('all',current):
        session.clear()
        response.delete_cookie(COOKIE,path=BASE,secure=True,httponly=True,samesite='Strict')
    return response


@app.get(BASE + '/api/account/export')
def account_export():
    member_id = g.video_user['id']
    if accounts.limited('account-export', member_id, 10, 3600):
        return jsonify(error='Çok fazla veri indirme isteği. Bir süre sonra tekrar dene.'), 429
    payload = member_data.export_json(accounts, member_id)
    filename = 'akis-verilerim-' + time.strftime('%Y%m%d') + '.json'
    return Response(payload, mimetype='application/json',
                    headers={'Content-Disposition': 'attachment; filename="' + filename + '"'})


@app.post(BASE + '/api/account/delete')
def account_delete():
    member_id = g.video_user['id']
    if accounts.limited('account-delete', member_id, 5, 3600):
        return jsonify(error='Çok fazla silme denemesi. Bir süre sonra tekrar dene.'), 429
    payload = request.get_json() or {}
    if str(payload.get('confirm', '')).strip().upper() != 'SIL':
        return jsonify(error='Silmek için onay alanına SIL yazmalısın.'), 400
    try:
        accounts.delete_self(member_id, payload.get('password'))
    except ValueError as error:
        return jsonify(error=str(error)), 400
    with lock:
        invalidate_member_jobs(member_id, True)
    session.clear()
    response = jsonify(ok=True)
    response.delete_cookie(COOKIE, path=BASE, secure=True, httponly=True, samesite='Strict')
    return response


@app.route('/internal/video-members', methods=['GET', 'POST'])
def manage_members():
    # This path is not published by Nginx. Dashboard additionally authenticates its administrator.
    supplied = request.headers.get('X-Members-Key', '')
    if request.remote_addr not in ('127.0.0.1', '::1') or not MEMBERS_ADMIN_KEY or not hmac.compare_digest(supplied, MEMBERS_ADMIN_KEY):
        return jsonify(error='Yetkisiz işlem.'), 403
    if request.method == 'GET':
        return jsonify(members=accounts.listing())
    payload = request.get_json()
    try:
        if payload.get('action') == 'create':
            member_id = accounts.create(payload.get('email'), payload.get('password'), approved=True)
            return jsonify(ok=True, id=member_id), 201
        with lock:
            accounts.manage(payload.get('id'), payload.get('action'))
            if payload.get('action') in ('revoke','delete'):
                invalidate_member_jobs(payload['id'],payload['action']=='delete')
    except ValueError as error:
        return jsonify(error=str(error)), 400
    return jsonify(ok=True)


def video_key(url, platform):
    u = urlsplit(url)
    path = u.path.rstrip('/')
    if platform == 'YouTube':
        identity = parse_qs(u.query).get('v', [''])[0] if path == '/watch' else path.split('/')[-1]
    elif platform == 'X':
        identity = re.search(r'/status/(\d+)', path).group(1)
        video = re.search(r'/video/(\d+)$', path)
        identity += ':video:' + str(int(video.group(1)) if video else 1)
    else:
        identity = u.hostname.lower() + path
    return platform + ':' + identity


@app.post(BASE + '/api/inspect')
def inspect():
    body = request.get_json(silent=True) or {}
    return enqueue_inspection(body)


@app.post(BASE + '/api/history/<history_id>/prepare')
def prepare_history(history_id):
    row=accounts.history_item(g.video_user['id'],history_id)
    if not row:return jsonify(error='Geçmiş kaydı bulunamadı.'),404
    quality=row.get('quality') or 'best'
    if quality!='best':
        try:quality=int(quality)
        except ValueError:return jsonify(error='Kayıtlı kalite geçerli değil. Bağlantıyı yeniden ekle.'),400
    return enqueue_inspection(dict(url=row['url'],quality=quality,mode=row['mode'],
        download_name=row.get('download_name','')))


def enqueue_inspection(body):
    requested_quality = body.get('quality')
    ios_compatible = bool(getattr(g, 'shortcut_request', False) and body.get('ios_compatible') is True)
    include_photos = body.get('include_photos') is True
    mode=body.get('mode','video')
    if mode not in ('video','audio') or (mode=='audio' and requested_quality not in AUDIO_RATES):
        return jsonify(error='Geçerli bir dosya türü ve kalite seç.'),400
    try:options=download_settings(body)
    except ValueError as error:return jsonify(error=str(error)),400
    if requested_quality is not None and requested_quality != 'best' and not (
            type(requested_quality) is int and 1 <= requested_quality <= 8640):
        return jsonify(error='Geçerli bir video kalitesi seç.'), 400
    try:
        url, platform = validate_url(body.get('url'))
    except (ValueError, OSError):
        return jsonify(error='Geçerli, herkese açık bir YouTube, X, TikTok veya Instagram HTTPS bağlantısı gir.'), 400
    with lock:
        owned = [j for j in jobs.values() if j['owner'] == session['owner']]
        key = video_key(url, platform)
        if requested_quality is not None:
            for previous in owned:
                if (previous.get('_cache_key') != key or
                        previous.get('requested_quality') != requested_quality or
                        previous.get('mode','video') != mode or
                        bool(previous.get('ios_compatible')) != ios_compatible or
                        bool(previous.get('include_photos')) != include_photos or
                        previous.get('clip_start') is not None or previous.get('clip_end') is not None or
                        any(previous.get(field, '' if field=='download_name' else None)!=value for field,value in options.items()) or
                        job_expired(previous)):
                    continue
                cached_files = ([DATA/previous['id']/('photo-'+str(i['index'])+'.jpg') for i in previous.get('items',[])]
                    if previous.get('media_type')=='image' else [DATA/previous['id']/('video.'+extension(previous))])
                if previous['status'] == 'complete' and cached_files and all(p.is_file() for p in cached_files):
                    previous['cache_hits'] = previous.get('cache_hits', 0) + 1
                    state.save(previous)
                    return jsonify(id=previous['id'], cached=True), 202
                if previous['status'] in ACTIVE:
                    return jsonify(id=previous['id'], reused=True), 202
        else:
            select_opt = bool(getattr(g, 'shortcut_request', False) and body.get('select_quality') is True)
            for previous in owned:
                if (previous.get('_cache_key') != key or
                        previous.get('status') != 'ready' or
                        previous.get('auto_prepare') or
                        bool(previous.get('include_photos')) != include_photos or
                        bool(previous.get('select_quality')) != select_opt or
                        job_expired(previous)):
                    continue
                meta_path = DATA / previous['id'] / 'source.info.json'
                if meta_path.is_file() and time.time() - meta_path.stat().st_mtime < 300:
                    previous['cache_hits'] = previous.get('cache_hits', 0) + 1
                    state.save(previous)
                    return jsonify(id=previous['id'], cached=True), 202
        if len(owned) >= 24 or len(jobs) >= 96 or work.full():
            return jsonify(error='İşlem sınırına ulaşıldı. Daha sonra tekrar dene.'), 429
        try:admit_work(session['owner'])
        except JoinPrompt as error:return join_response(error)
        except ValueError as error:return jsonify(error=str(error)),429
        job_id = secrets.token_hex(16)
        jobs[job_id] = dict(id=job_id, url=url, platform=platform, owner=session['owner'],
                            status='queued', updated=time.time(), progress=0,
                            auto_prepare=requested_quality is not None, requested_quality=requested_quality,
                            timings={}, _started=time.monotonic(), _cache_key=key,mode=mode,
                            ios_compatible=ios_compatible,include_photos=include_photos,
                            select_quality=bool(getattr(g,'shortcut_request',False) and body.get('select_quality') is True),**options)
        if session['owner'].startswith('guest:'):
            jobs[job_id]['_guest_network'] = guest_network()
        if g.video_user:
            accounts.add_job(job_id,g.video_user['id'],platform)
        work.put_nowait((job_id, 'inspect'))
    return jsonify(id=job_id), 202


def owned_job(job_id):
    if not isinstance(job_id,str):return None
    job = jobs.get(job_id)
    return job if job and job['owner'] == session.get('owner') else None


def public_job(job, include_url=False):
    result={k:v for k,v in job.items() if k!='owner' and (include_url or k!='url') and not k.startswith('_')}
    return result


@app.get(BASE + '/api/jobs')
def list_jobs():
    with lock:
        pending=[key for key,action in work.pending()]
        owned=[j for j in jobs.values() if j['owner']==session.get('owner') and not j.get('dismiss_requested')]
        items=[]
        for job in sorted(owned,key=lambda j:j.get('_order',j['updated']*1e9)):
            item=public_job(job,True)
            item['position']=pending.index(job['id'])+1 if job['id'] in pending else None
            items.append(item)
    return jsonify(items=items)


@app.post(BASE + '/api/queue/move')
def move_job():
    body=request.get_json()
    if type(body.get('direction')) is not int or body['direction'] not in (-1,1):
        return jsonify(error='Geçerli bir sıra yönü seç.'),400
    with lock:
        job=owned_job(body.get('id'))
        if not job:return jsonify(error='İşlem bulunamadı.'),404
        if job['status']!='queued':return jsonify(error='Yalnızca bekleyen işlemleri taşıyabilirsin.'),409
        try:work.move(job['id'],session['owner'],body['direction'])
        except ValueError as error:return jsonify(error=str(error)),409
    return jsonify(ok=True)


@app.post(BASE + '/api/queue/cancel')
def cancel_waiting():
    count=0
    with lock:
        # Snapshot only items still in the queue; never stop the running process.
        for key,action in work.pending():
            job=owned_job(key)
            if job and job['status']=='queued':
                job.update(status='cancelled',cancel_requested=True,updated=time.time(),_action=None)
                work.discard(key);state.save(job)
                accounts.finish_job(key,'cancelled',job)
                shutil.rmtree(DATA/key,ignore_errors=True)
                count+=1
    return jsonify(ok=True,count=count)


@app.post(BASE + '/api/jobs/<job_id>/retry')
@app.post(BASE + '/api/shortcut/jobs/<job_id>/retry')
def retry_job(job_id):
    with lock:
        job=owned_job(job_id)
        if not job:return jsonify(error='İşlem bulunamadı.'),404
        if job['status'] not in ('error','cancelled'):
            return jsonify(error='Yalnızca başarısız veya iptal edilen işlemler yeniden denenebilir.'),409
        selected=job.get('quality')
        if getattr(g,'shortcut_request',False):
            if job_expired(job) or job.get('_action') or job.get('manual_retries',0)>=2 or job.get('error_kind') not in ('transient','size_limit'):
                return jsonify(error='Bu işlem kestirmeden yeniden denenemiyor. Bağlantıyı tekrar paylaş.'),409
            requested=request.get_json().get('quality')
            if requested not in (None,'Tekrar dene'):
                try:selected=resolve_quality(job,requested,MAX_BYTES)
                except ValueError as error:return jsonify(error=str(error)),400
            if job.get('error_kind')=='size_limit' and requested not in alternatives(job,MAX_BYTES,job.get('quality')):
                return jsonify(error='Önerilen daha düşük bir kalite seç.'),400
        if work.full():return jsonify(error='İndirme sırası dolu. Daha sonra tekrar dene.'),429
        try:admit_work(session['owner'])
        except JoinPrompt as error:return join_response(error)
        except ValueError as error:return jsonify(error=str(error)),429
        job.update(status='queued',phase='queued',progress=0,error=None,cancel_requested=False,retry_count=0,
                   auto_prepare=selected is not None,requested_quality=selected,timings={},updated=time.time(),error_kind=None,error_code=None,retryable=False)
        if getattr(g,'shortcut_request',False):job['manual_retries']=job.get('manual_retries',0)+1
        for field in ('_parts','downloaded_bytes','total_bytes','speed','eta'):job.pop(field,None)
        accounts.finish_job(job_id,'queued',job)
        work.put_nowait((job_id,'inspect'))
    return jsonify(id=job_id,ok=True,accepted='yes'),202


@app.get(BASE + '/api/jobs/<job_id>')
def job_status(job_id):
    with lock:
        job = owned_job(job_id)
        if not job:
            return jsonify(error='İşlem bulunamadı veya süresi doldu. Linki yeniden gönder.'), 404
        return jsonify(public_job(job))


@app.route(BASE + '/api/jobs/<job_id>/preview',methods=['GET','POST'])
def audio_preview(job_id):
    with lock:
        job=owned_job(job_id)
        if not job or job_expired(job):return jsonify(error='İşlem bulunamadı.'),404
        if job['status'] not in ('ready','complete') or not job.get('audio_available',True):
            return jsonify(error='Önce video bilgilerini al ve ses içeren bir video seç.'),409
        sample=DATA/job_id/'preview'/'sample.mp3'
        status=job.get('preview_status','idle')
        if status in ('queued','preparing') and job.get('_action')!='preview':status='idle'
        if status=='ready' and not sample.is_file():status='idle'
        if request.method=='POST' and status not in ('queued','preparing','ready'):
            if job.get('_action') or work.full():return jsonify(error='Başka bir işlem sürüyor. Biraz sonra tekrar dene.'),409
            try:admit_work(session['owner'])
            except JoinPrompt as error:return join_response(error)
            except ValueError as error:return jsonify(error=str(error)),429
            job.update(preview_status='queued',preview_error=None)
            work.put_nowait((job_id,'preview'))
            status='queued'
        return jsonify(status=status,error=job.get('preview_error') if status=='error' else None)


@app.get(BASE + '/api/jobs/<job_id>/preview/file')
def audio_preview_file(job_id):
    with lock:
        job=owned_job(job_id)
        if not job or job_expired(job) or job.get('preview_status')!='ready':return jsonify(error='Önizleme bulunamadı.'),404
        sample=DATA/job_id/'preview'/'sample.mp3'
        if not sample.is_file():return jsonify(error='Önizleme bulunamadı.'),404
    return send_file(sample,mimetype='audio/mpeg',conditional=True)


@app.post(BASE + '/api/jobs/<job_id>/download')
def download(job_id):
    payload=request.get_json()
    quality=payload.get('quality');mode=payload.get('mode','video')
    if mode not in ('video','audio'):return jsonify(error='Geçerli bir dosya türü seç.'),400
    with lock:
        job = owned_job(job_id)
        if not job:
            return jsonify(error='İşlem bulunamadı.'), 404
        if job.get('_action') == 'preview':return jsonify(error='Önizleme hazırlanıyor. Biraz sonra kalite seçebilirsin.'),409
        allowed=(type(quality) is int and quality in AUDIO_RATES and job.get('audio_available',True)) if mode=='audio' else (type(quality) is int or quality=='best') and quality in job.get('qualities',[])
        if job['status'] != 'ready' or not allowed:
            return jsonify(error='Listeden bir kalite seç.'), 400
        try:options=download_settings(payload, job.get('duration') or 0)
        except ValueError as error:return jsonify(error=str(error)),400
        try:admit_work(session['owner'])
        except JoinPrompt as error:return join_response(error)
        except ValueError as error:return jsonify(error=str(error)),429
        job.update(status='queued', quality=quality, mode=mode, updated=time.time(),progress=0,phase='queued',**options)
        work.put_nowait((job_id, 'download'))
    return jsonify(ok=True), 202


@app.post(BASE + '/api/batch')
def batch_inspect():
    values=request.get_json().get('urls')
    if not isinstance(values,list) or not 1<=len(values)<=10:
        return jsonify(error='Bir defada 1–10 bağlantı ekle.'),400
    try:
        validated=list(dict.fromkeys(validate_url(value) for value in values))
    except (ValueError,TypeError,OSError):return jsonify(error='Listedeki tüm bağlantılar geçerli ve desteklenen video bağlantıları olmalı.'),400
    with lock:
        owned=[j for j in jobs.values() if j['owner']==session['owner']]
        if len(owned)+len(validated)>24 or len(jobs)+len(validated)>96 or work.qsize()+len(validated)>work.maxsize:
            return jsonify(error='İşlem sınırı dolu. Devam eden işlemlerden sonra yeniden dene.'),429
        try:admit_work(session['owner'],len(validated))
        except JoinPrompt as error:return join_response(error)
        except ValueError as error:return jsonify(error=str(error)),429
        result=[]
        for url,platform in validated:
            job_id=secrets.token_hex(16)
            jobs[job_id]=dict(id=job_id,url=url,platform=platform,owner=session['owner'],status='queued',
                auto_prepare=False,requested_quality=None,timings={},_started=time.monotonic(),_cache_key=video_key(url,platform),updated=time.time(),progress=0)
            if session['owner'].startswith('guest:'):
                jobs[job_id]['_guest_network'] = guest_network()
            if g.video_user:
                accounts.add_job(job_id,g.video_user['id'],platform)
            work.put_nowait((job_id,'inspect'));result.append(dict(id=job_id,url=url))
    return jsonify(items=result),202


@app.post(BASE + '/api/jobs/<job_id>/cancel')
def cancel_job(job_id):
    with lock:
        job=owned_job(job_id)
        if not job:return jsonify(error='İşlem bulunamadı.'),404
        if job['status'] in ('complete','error','cancelled'):
            return jsonify(error='Bu işlem zaten tamamlandı.'),409
        job['cancel_requested']=True
        job['status']='cancelling' if job['status'] in ('inspecting','downloading','cancelling') else 'cancelled'
        job['updated']=time.time()
        if job['status']=='cancelled':
            work.discard(job_id)
            accounts.finish_job(job_id,'cancelled',job)
            shutil.rmtree(DATA/job_id,ignore_errors=True)
        state.save(job)
    return jsonify(ok=True),202


@app.post(BASE + '/api/jobs/<job_id>/dismiss')
def dismiss_job(job_id):
    with lock:
        job=owned_job(job_id)
        if not job:return jsonify(error='İşlem bulunamadı.'),404
        if job['status'] in ('inspecting','downloading','cancelling'):
            job['cancel_requested']=True
            job['dismiss_requested']=True
            job['status']='cancelling'
            job['updated']=time.time()
            state.save(job)
        else:
            work.discard(job_id)
            jobs.pop(job_id,None)
            state.delete(job_id)
            if job['status'] not in ('complete','error'):
                accounts.finish_job(job_id,'cancelled',job)
            shutil.rmtree(DATA/job_id,ignore_errors=True)
    return jsonify(ok=True)


@app.post(BASE + '/api/queue/clear')
def clear_finished():
    count=0
    with lock:
        for key,job in list(jobs.items()):
            if job['owner']==session.get('owner') and job['status'] in ('complete','error','cancelled'):
                work.discard(key)
                jobs.pop(key,None)
                state.delete(key)
                shutil.rmtree(DATA/key,ignore_errors=True)
                count+=1
    return jsonify(ok=True,count=count)


@app.post(BASE + '/api/history/delete')
def delete_history():
    job_id=request.get_json().get('id')
    if not isinstance(job_id,str) or not re.fullmatch('[a-f0-9]{32}',job_id):
        return jsonify(error='Geçerli bir geçmiş kaydı seç.'),400
    accounts.delete_history(g.video_user['id'],job_id)
    return jsonify(ok=True)


@app.get('/internal/video-statistics')
def video_statistics():
    if request.remote_addr not in ('127.0.0.1','::1') or not MEMBERS_ADMIN_KEY or not hmac.compare_digest(request.headers.get('X-Members-Key',''),MEMBERS_ADMIN_KEY):
        return jsonify(error='Forbidden'),403
    result=accounts.statistics()
    disk=shutil.disk_usage(DATA)
    with lock:
        statuses={name:sum(j['status']==name for j in jobs.values()) for name in ('queued','inspecting','downloading','ready')}
    result['health']=dict(status='ok' if disk.free>=3*1024**3 else 'low_disk',disk_total=disk.total,
                          disk_used=disk.used,disk_free=disk.free,queue=work.qsize(),capacity=work.maxsize,
                          active=statuses['inspecting']+statuses['downloading'],ready=statuses['ready'],
                          worker_alive=worker_thread.is_alive(),checked=time.time())
    return jsonify(result)


@app.get(BASE + '/api/history')
def download_history():
    try:
        offset=int(request.args.get('offset','0'))
        if offset<0 or offset>1000000:
            raise ValueError()
    except ValueError:
        return jsonify(error='Geçerli bir sayfa seç.'),400
    period=request.args.get('period','all');kind=request.args.get('kind','all')
    if period not in ('all','today','7','30') or kind not in ('all','video','audio'):
        return jsonify(error='Geçerli bir tarih ve dosya türü seç.'),400
    since=0
    if period=='today':
        # Use the member's configured browser offset for their calendar day.
        try:
            zone=int(request.args.get('tz','0'))
            if not -840<=zone<=840:raise ValueError()
        except ValueError:return jsonify(error='Geçerli bir saat dilimi seç.'),400
        now=time.time();since=((now-zone*60)//86400)*86400+zone*60
    elif period!='all':since=time.time()-int(period)*86400
    rows,has_more=accounts.download_history(g.video_user['id'],offset,request.args.get('q',''),request.args.get('platform','all'),since,kind)
    with lock:
        for row in rows:
            job=owned_job(row['job_id'])
            row['available']=bool(job and job['status']=='complete' and not job_expired(job) and (DATA/row['job_id']/('video.'+extension(row))).is_file())
    return jsonify(items=rows,has_more=has_more)


@app.get(BASE + '/api/jobs/<job_id>/file')
def file(job_id):
    return serve_job_file(job_id)


@app.get(BASE + '/api/jobs/<job_id>/watch')
def watch_file(job_id):
    return serve_job_file(job_id,inline=True)


def serve_job_file(job_id,inline=False):
    with lock:
        job = owned_job(job_id)
        if not job or job['status'] != 'complete' or job_expired(job):
            return jsonify(error='Dosya bulunamadı veya henüz hazır değil.'), 404
        ext=extension(job);mime='audio/mpeg' if ext=='mp3' else 'video/mp4'
        if not (DATA / job_id / ('video.'+ext)).is_file():
            return jsonify(error='Dosyanın süresi doldu. Videoyu yeniden hazırla.'),404
        if request.method=='GET' and not inline:
            if g.video_user:
                accounts.record_download(g.video_user['id'],job_id,job)
        title = re.sub(r'[^\w .-]', '', job.get('download_name') or job['title'])[:100].strip() or 'video'
        if NGINX_ACCEL:
            filename = title + '.'+ext
            fallback = re.sub(r'[^A-Za-z0-9 ._-]', '', title).strip() or 'video'
            return Response(headers={
                'X-Accel-Redirect': f'/_video_files/{job_id}/video.{ext}',
                'Content-Type': mime,
                'Content-Disposition': f'{"inline" if inline else "attachment"}; filename="{fallback}.{ext}"; filename*=UTF-8\'\'{quote(filename)}',
                'Cache-Control': 'private, no-store',
            })
        return send_file(DATA / job_id / ('video.'+ext), as_attachment=not inline,
                         download_name=title + '.'+ext, mimetype=mime, conditional=True)


@app.route(BASE + '/api/shortcut-key', methods=['GET','POST'])
def shortcut_key():
    member_id = g.video_user['id']
    if request.method == 'GET':
        return jsonify(accounts.shortcut_status(member_id))
    action = request.get_json().get('action')
    if action not in ('create','revoke'):
        return jsonify(error='Geçerli bir kestirme işlemi seç.'),400
    if accounts.limited('shortcut-key',member_id,10,300):
        return jsonify(error='Çok fazla değişiklik. 5 dakika sonra tekrar dene.'),429
    if action == 'revoke':
        accounts.revoke_shortcut(member_id)
        return jsonify(ok=True,enabled=False)
    token = accounts.rotate_shortcut(member_id)
    return jsonify(ok=True,enabled=True,token=token)


@app.post(BASE + '/api/shortcut/inspect')
def shortcut_inspect():
    body=dict(request.get_json())
    # Explicit opt-in keeps older shortcuts on automatic best quality.
    body.update(quality=None if body.get('select_quality') is True else 'best',mode='video')
    return enqueue_inspection(body)


@app.get(BASE + '/api/shortcut/jobs/<job_id>')
def shortcut_job(job_id):
    with lock:
        job = owned_job(job_id)
        if not job or job_expired(job):
            return jsonify(error='İşlem bulunamadı veya süresi doldu.'),404
        choices = [str(q)+'p' for q in sorted((q for q in job.get('qualities',[]) if type(q) is int),reverse=True)]
        if job.get('quality_labels'):
            choices=sorted(job['quality_labels'],key=lambda label:int(label[:-1]),reverse=True)
        if job['status']=='ready':
            choices=['En yüksek kalite']+choices
        options=quality_options(job,MAX_BYTES)
        stage_key,stage_message=stage_details(job)
        recovery=[]
        if job['status']=='error' and not job.get('_action') and job.get('manual_retries',0)<2:
            if job.get('error_kind')=='transient':recovery=['Tekrar dene']
            elif job.get('error_kind')=='size_limit':recovery=alternatives(job,MAX_BYTES,job.get('quality'))
        if recovery:recovery.append('Vazgeç')
        return jsonify(id=job_id,status=job['status'],title=job.get('title',''),
                       choices=choices,progress=job.get('progress',0),error=job.get('error',''),
                       menu_choices=[o['display'] for o in options],quality_options=options,
                       stage_key=stage_key,stage_message=stage_message,recovery_choices=recovery,
                       error_kind=job.get('error_kind'),error_code=job.get('error_code'),retryable=job.get('retryable',False),retry_count=job.get('retry_count',0),
                       downloaded_bytes=job.get('downloaded_bytes'),total_bytes=job.get('total_bytes'),eta=job.get('eta'),
                       media_type=job.get('media_type','video'),items=job.get('items',[]),image_count=job.get('image_count',0))


@app.get(BASE + '/api/jobs/<job_id>/items/<int:index>/file')
@app.get(BASE + '/api/shortcut/jobs/<job_id>/items/<int:index>/file')
def shortcut_image(job_id,index):
    with lock:
        job = owned_job(job_id)
        if not job or job_expired(job) or job['status']!='complete' or job.get('media_type')!='image':
            return jsonify(error='Fotoğraf bulunamadı veya henüz hazır değil.'),404
        if not 0 <= index < len(job.get('items',[])):
            return jsonify(error='Fotoğraf bulunamadı.'),404
        target=DATA/job_id/('photo-'+str(index)+'.jpg')
        if not target.is_file():return jsonify(error='Fotoğrafın süresi doldu.'),404
        inline=request.args.get('inline')=='1'
        if request.method=='GET' and not inline and g.video_user:
            accounts.record_download(g.video_user['id'],job_id,job)
        if request.args.get('encoding')=='base64':
            # Opt-in text transport avoids native Shortcuts HTTP image coercion.
            # Keep the existing authenticated JPEG download unchanged.
            return jsonify(content_base64=base64.b64encode(target.read_bytes()).decode('ascii'),
                           filename='AKIS-'+str(index+1)+'.jpg',mime_type='image/jpeg')
        filename = 'AKIS-' + str(index + 1) + '.jpg'
        if NGINX_ACCEL:
            return Response(headers={
                'X-Accel-Redirect': f'/_video_files/{job_id}/photo-{index}.jpg',
                'Content-Type': 'image/jpeg',
                'Content-Disposition': f'{"inline" if inline else "attachment"}; filename="{filename}"',
                'Cache-Control': 'private, no-store',
            })
        response=send_file(target,mimetype='image/jpeg',as_attachment=not inline,
            download_name=filename,conditional=True)
        response.headers['Cache-Control']='private, no-store'
        return response


@app.post(BASE + '/api/shortcut/jobs/<job_id>/download')
def shortcut_download(job_id):
    body = request.get_json()
    quality = body.get('quality')
    with lock:
        job=owned_job(job_id)
        if not job or job_expired(job):return jsonify(error='İşlem bulunamadı veya süresi doldu.'),404
        try:body['quality']=resolve_quality(job,quality,MAX_BYTES)
        except ValueError as error:return jsonify(error=str(error)),400
        chosen=next(o for o in quality_options(job,MAX_BYTES) if o['value']==body['quality'])
        if body.get('quality_feedback') is True and chosen['over_limit']:
            return jsonify(ok=False,accepted='no',needs_quality=True,error='Tahmini kaynak boyutu 2 GB sınırını aşıyor. Daha düşük bir kalite seç.',
                           suggested_choices=alternatives(job,MAX_BYTES,body['quality']))
    body['mode']='video'
    response=app.make_response(download(job_id))
    if response.status_code==202:
        return jsonify(ok=True,accepted='yes'),202
    return response


@app.get(BASE + '/api/shortcut/jobs/<job_id>/file')
def shortcut_file(job_id):
    return file(job_id)


def restore_jobs():
    work.maxsize=96  # A running job plus a full waiting queue may survive a restart.
    with accounts.db() as db:
        members={row[0] for row in db.execute('SELECT id FROM members')}
    for job in sorted(state.load(),key=lambda j:j.get('_order',0)):
        key=job['id']
        if not re.fullmatch('[a-f0-9]{32}',key):
            state.delete(key);continue
        if job.get('owner','').removeprefix('member:') not in members:
            state.delete(key);shutil.rmtree(DATA/key,ignore_errors=True);continue
        if job['status'] not in ACTIVE and job_expired(job):
            state.delete(key);continue
        job['_started']=time.monotonic()
        if job['status']=='cancelling':job.update(status='cancelled',_action=None)
        elif job['status'] in ACTIVE:
            job.update(status='queued',progress=0,phase='queued',speed=None,eta=None,recovered=True)
            job.pop('_parts',None)
        if job['status']=='complete' and not (DATA/key/('video.'+extension(job))).is_file():
            job.update(status='error',error='Dosyanın süresi doldu. Yeniden hazırla.')
        jobs[key]=job
        if not accounts.authorized(job['owner'].removeprefix('member:')):
            job.update(status='cancelled',cancel_requested=True,_action=None)
            shutil.rmtree(DATA/key,ignore_errors=True)
            state.save(job)
            continue
        if job['status']=='queued':
            work.put_nowait((key,job.get('_action') or ('download' if job.get('quality') is not None else 'inspect')))
        else:state.save(job)
    work.maxsize=12


restore_jobs()
threading.Thread(target=warm_extractor, daemon=True).start()
worker_thread=threading.Thread(target=worker, daemon=True)
worker_thread.start()
worker_thread_2=threading.Thread(target=worker, daemon=True)
worker_thread_2.start()
inspection_thread=threading.Thread(target=worker, kwargs={'inspect_only':True}, daemon=True)
inspection_thread.start()
threading.Thread(target=cleaner, daemon=True).start()

