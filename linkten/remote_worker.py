"""Standalone remote media worker daemon for Linkten (runs on AWS worker node).

Listens only on loopback (127.0.0.1:18200 by default) over an SSH tunnel from Oracle,
executes yt-dlp / ffmpeg / photo tasks using Linkten's shared media modules, uploads
finished video/audio directly to OCI Object Storage via pre-authenticated PUT URLs,
and immediately purges completed working directories so no user data persists on disk.
"""
import hmac
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import os
from pathlib import Path
import queue
import re
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import traceback
import urllib.parse
import urllib.request

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from .download_errors import DownloadError, TransientError
from .ephemeral_cookies import sanitize_ephemeral_cookies
from .instagram_photos import prepare_images
from .ios_media import prepare_photos
from .media import download_details, extension
from .media_pipeline import register_media_pipeline
from . import network_guard
from .network_guard import validate_destination
from .process_runner import register_process_runner, sanitized_child_env
from . import subscriptions
from .quota_policy import (
    ACTIVE,
    Cancelled,
    GUEST_DISK_BYTES,
    GUEST_MAX_DURATION,
    GuestSizeLimit,
    JoinPrompt,
    MAX_BYTES,
    MEMBER_DISK_BYTES,
    MEMBER_MAX_DURATION,
    MIN_FREE_BYTES,
    PlusUpgradePrompt,
    SizeLimitError,
)
from .reuse import reuse_images, reuse_metadata, reuse_output
from .url_rules import register_url_rules

JOB_ID_RE = re.compile(r'^[a-f0-9]{32}$')
SAFE_ARTIFACT_RE = re.compile(r'^(video\.(?:mp4|mp3|m4a|opus|flac|wav)|subtitle\.(?:srt|vtt)|photo-[0-9]+\.jpg|sample(?:-[0-9]+)?\.mp3)$')
_OCI_OBJECT_STORAGE_HOST_RE = re.compile(
    r'^(?:[a-z0-9-]+\.)?objectstorage\.[a-z0-9-]+\.(?:oraclecloud\.com|oci\.oraclecloud\.com|oci\.customer-oci\.com)$'
)
MAX_JSON_BODY_BYTES = 8 * 1024 * 1024


class _MemoryState:
    def __init__(self, on_change):
        self.on_change = on_change

    def save(self, _job):
        if self.on_change:
            self.on_change()

    def delete(self, _job_id):
        if self.on_change:
            self.on_change()


class _NullAccounts:
    def authorized(self, _member_id):
        return True

    def is_vip(self, _member_id):
        return True

    def exists(self, _member_id):
        return True

    def add_job(self, *_args, **_kwargs):
        pass

    def finish_job(self, *_args, **_kwargs):
        pass

    def maintenance(self):
        pass

    def reconcile_due_subscriptions(self):
        pass


class _WorkerQueue:
    """Bounded dual-lane queue compatible with media_pipeline.worker()."""

    def __init__(self, inspect_slots=3, download_slots=2):
        self.maxsize = max(2, inspect_slots + download_slots) * 4
        self._inspect = queue.Queue()
        self._download = queue.Queue()

    def put_nowait(self, item):
        _job_id, action = item
        if action == 'inspect':
            self._inspect.put_nowait(item)
        else:
            self._download.put_nowait(item)

    def get(self):
        return self._download.get()

    def get_inspection(self):
        return self._inspect.get()

    def task_done(self):
        pass

    def qsize(self):
        return self._inspect.qsize() + self._download.qsize()

    def full(self):
        return self.qsize() >= self.maxsize

    def pending(self):
        with self._inspect.mutex:
            ins = list(self._inspect.queue)
        with self._download.mutex:
            dl = list(self._download.queue)
        return ins + dl

    def discard(self, job_id):
        removed = 0
        for q in (self._inspect, self._download):
            with q.mutex:
                kept = [item for item in q.queue if item[0] != job_id]
                diff = len(q.queue) - len(kept)
                if diff:
                    q.queue.clear()
                    q.queue.extend(kept)
                    q.unfinished_tasks = max(0, q.unfinished_tasks - diff)
                    q.not_full.notify_all()
                    if not q.unfinished_tasks:
                        q.all_tasks_done.notify_all()
                    removed += diff
        return removed


class _WorkerLogger:
    def info(self, msg, *args):
        print('[INFO]', msg % args if args else msg, flush=True)

    def warning(self, msg, *args):
        print('[WARN]', msg % args if args else msg, flush=True)

    def exception(self, msg, *args):
        print('[ERR]', msg % args if args else msg, flush=True)
        if sys.exc_info()[0] is not None:
            print(traceback.format_exc(), flush=True)


class _DummyApp:
    logger = _WorkerLogger()
    secret_key = 'remote-worker-ephemeral'


class RemoteWorkerContext:
    """Minimal ctx namespace compatible with register_process_runner and register_media_pipeline."""

    IS_REMOTE_WORKER = True
    ACTIVE = ACTIVE
    MAX_BYTES = MAX_BYTES
    TTL = int(os.environ.get('AKIS_WORKER_JOB_TTL', '900'))
    MEMBER_PENDING = 12
    SPOTIFY_MEMBER_PENDING = 100
    GUEST_PENDING = 1
    GUEST_IP_PENDING = 2
    GUEST_GLOBAL_PENDING = 4
    MEMBER_DISK_BYTES = MEMBER_DISK_BYTES
    MEMBER_MAX_DURATION = MEMBER_MAX_DURATION
    GUEST_DISK_BYTES = GUEST_DISK_BYTES
    GUEST_MAX_DURATION = GUEST_MAX_DURATION
    MIN_FREE_BYTES = int(os.environ.get('AKIS_WORKER_MIN_FREE_BYTES', str(3 * 1024 ** 3)))

    Cancelled = Cancelled
    SizeLimitError = SizeLimitError
    JoinPrompt = JoinPrompt
    PlusUpgradePrompt = PlusUpgradePrompt
    GuestSizeLimit = GuestSizeLimit

    def __init__(self):
        self.os = os
        self.signal = signal
        self.socket = socket
        self.subprocess = subprocess
        self.threading = threading
        self.time = time
        self.urllib = urllib
        self.app = _DummyApp()
        self.ROOT = ROOT
        self.DATA = Path(os.environ.get('AKIS_WORKER_DATA_DIR', '/opt/akis-worker/tmp/jobs'))
        self.DATA.mkdir(parents=True, exist_ok=True)
        self.YTDLP = os.environ.get('YTDLP', '/opt/akis-worker/venv/bin/yt-dlp')
        self.FFMPEG = os.environ.get('FFMPEG_DIR', '/usr/bin')
        self.DENO = os.environ.get('DENO', '/usr/local/bin/deno')
        self.YOUTUBE_COOKIES = Path(os.environ.get('YOUTUBE_COOKIES_FILE', '/opt/akis-worker/data/youtube-cookies.txt'))
        cache_env = os.environ.get('SPOTIFY_CACHE_DIR', '').strip()
        if cache_env:
            self.SPOTIFY_CACHE_DIR = Path(cache_env)
            self.SPOTIFY_CACHE_DIR.mkdir(parents=True, exist_ok=True)
        elif self.YOUTUBE_COOKIES.parent.is_dir():
            self.SPOTIFY_CACHE_DIR = self.YOUTUBE_COOKIES.parent
        else:
            self.SPOTIFY_CACHE_DIR = self.DATA
        self.YOUTUBE_PROXY = os.environ.get('YOUTUBE_PROXY', 'socks5h://127.0.0.1:40000').strip()
        if self.YOUTUBE_PROXY:
            network_guard.allow_local_proxy(self.YOUTUBE_PROXY)
        self.YTDLP_WORKER_PYTHON = os.environ.get('YTDLP_WORKER_PYTHON', '/opt/akis-worker/venv/bin/python')
        self.DOWNLOAD_RATE = os.environ.get('DOWNLOAD_RATE', '256M').strip()
        self.NGINX_ACCEL = False
        self.WARP_CLI = os.environ.get('WARP_CLI', '/usr/bin/warp-cli')
        self.WORKER_COUNT = max(1, min(6, int(os.environ.get('AKIS_WORKER_DOWNLOAD_SLOTS', '2'))))
        self.INSPECT_COUNT = max(1, min(6, int(os.environ.get('AKIS_WORKER_INSPECT_SLOTS', '2'))))
        self.EXTRACTOR_POOL_SIZE = max(1, min(6, int(os.environ.get('EXTRACTOR_POOL_SIZE', '3'))))
        self.PREWARM_MAX_SECONDS = max(0, int(os.environ.get('PREWARM_MAX_SECONDS', '90')))
        self.PREWARM_MAX_BYTES = max(0, int(os.environ.get('PREWARM_MAX_BYTES', str(50 * 1024 * 1024))))
        self.GLOBAL_QUEUE_MAX = 24
        self.oci_downloads = None

        self.DownloadError = DownloadError
        self.TransientError = TransientError
        self.validate_destination = validate_destination
        self.reuse_images = reuse_images
        self.reuse_metadata = reuse_metadata
        self.reuse_output = reuse_output
        self.prepare_images = prepare_images
        self.prepare_photos = prepare_photos

        self.jobs = {}
        self.lock = threading.RLock()
        self.job_cv = threading.Condition(self.lock)
        self.state = _MemoryState(self._notify)
        self.accounts = _NullAccounts()
        self.work = _WorkerQueue(inspect_slots=self.INSPECT_COUNT, download_slots=self.WORKER_COUNT)
        self.extractor_worker = None
        self.extractor_lock = threading.RLock()
        self._extractor_pool = []
        self._extractor_pool_lock = threading.Lock()
        self._retire_primary_extractor = False
        self._extractor_gen = 0
        self.warp_lock = threading.Lock()
        self._last_warp_rotation = None
        self._warp_health_cache = (0.0, {'ok': True, 'detail': 'unknown'})
        self._ephemeral_cookies = {}
        self._owner_quotas = {}
        self._prewarms = {}
        self.last_maintenance = time.time()
        self.last_sub_reconcile = time.time()

        register_url_rules(self)
        register_process_runner(self)
        register_media_pipeline(self)

    def health_warp_status(self):
        now = time.monotonic()
        ts, cached = self._warp_health_cache
        if now - ts < 30.0:
            return cached
        if not Path(self.WARP_CLI).is_file():
            res = {'ok': False, 'detail': 'warp-cli yok'}
        else:
            try:
                proc = subprocess.run([self.WARP_CLI, '--accept-tos', 'status'], capture_output=True, text=True, timeout=3, check=False, env=sanitized_child_env())
                out = (proc.stdout or '').strip()
                ok = 'Connected' in out
                detail = next((line.strip() for line in out.splitlines() if 'Status' in line), out[:80] or 'bilinmiyor')
                res = {'ok': ok, 'detail': detail}
            except (OSError, subprocess.SubprocessError) as exc:
                res = {'ok': False, 'detail': type(exc).__name__}
        self._warp_health_cache = (now, res)
        return res

    def _notify(self):
        with self.lock:
            self.job_cv.notify_all()

    def check_job_access(self, job):
        if not job or job.get('cancel_requested'):
            raise Cancelled()

    def job_expired(self, job, now=None):
        return (now or time.time()) >= job.get('_expires_at', job.get('updated', 0) + self.TTL)

    def job_output_exists(self, job, directory):
        if job.get('media_type') == 'image':
            items = job.get('items') or []
            return bool(items) and all((directory / f"photo-{item['index']}.jpg").is_file() for item in items)
        return (directory / ('video.' + extension(job))).is_file() or bool(job.get('_oci_uploaded'))

    def _dir_file_bytes(self, path):
        total = 0
        try:
            with os.scandir(path) as entries:
                for entry in entries:
                    try:
                        if entry.is_file(follow_symlinks=False):
                            total += entry.stat(follow_symlinks=False).st_size
                        elif entry.is_dir(follow_symlinks=False):
                            total += self._dir_file_bytes(entry.path)
                    except OSError:
                        pass
        except OSError:
            pass
        return total

    def owner_bytes(self, owner):
        if not owner:
            return 0
        with self.lock:
            matched_ids = [
                jid for jid, job in self.jobs.items()
                if job.get('owner') == owner and job.get('status') not in ('cancelled', 'error')
            ]
        total = 0
        for jid in matched_ids:
            job_dir = self.DATA / jid
            if job_dir.is_dir():
                total += self._dir_file_bytes(job_dir)
        return total

    def set_owner_quotas(self, owner, raw_quotas):
        if not owner or not isinstance(raw_quotas, dict):
            return
        is_guest = str(owner).startswith('guest:')
        plus_q = subscriptions.PLANS['plus']['quotas']
        free_q = subscriptions.PLANS['free']['quotas']
        max_disk = self.GUEST_DISK_BYTES if is_guest else max(self.MEMBER_DISK_BYTES, plus_q['disk_bytes'])
        max_file = self.GUEST_DISK_BYTES if is_guest else max(self.MAX_BYTES, plus_q['max_file_bytes'])
        max_dur = self.GUEST_MAX_DURATION if is_guest else max(self.MEMBER_MAX_DURATION, plus_q['max_duration_seconds'])

        def _bound_int(key, default_val, ceiling):
            val = raw_quotas.get(key)
            if type(val) is int and val > 0:
                return min(val, ceiling)
            return min(default_val, ceiling)

        self._owner_quotas[owner] = {
            'is_plus': (False if is_guest else bool(raw_quotas.get('is_plus'))),
            'disk_limit': _bound_int('disk_limit', self.GUEST_DISK_BYTES if is_guest else free_q['disk_bytes'], max_disk),
            'max_file_bytes': _bound_int('max_file_bytes', self.GUEST_DISK_BYTES if is_guest else free_q['max_file_bytes'], max_file),
            'max_duration': _bound_int('max_duration', self.GUEST_MAX_DURATION if is_guest else free_q['max_duration_seconds'], max_dur),
        }

    def is_vip_owner(self, owner):
        if str(owner or '').startswith('guest:'):
            return False
        q = self._owner_quotas.get(owner)
        return bool(q and q.get('is_plus'))

    def member_disk_limit(self, owner):
        if str(owner or '').startswith('guest:'):
            return self.GUEST_DISK_BYTES
        q = self._owner_quotas.get(owner)
        if q and q.get('disk_limit'):
            return int(q['disk_limit'])
        return subscriptions.PLANS['free']['quotas']['disk_bytes']

    def owner_max_file_bytes(self, owner):
        if str(owner or '').startswith('guest:'):
            return self.GUEST_DISK_BYTES
        q = self._owner_quotas.get(owner)
        if q and q.get('max_file_bytes'):
            return int(q['max_file_bytes'])
        return subscriptions.PLANS['free']['quotas']['max_file_bytes']

    def owner_max_duration(self, owner):
        if str(owner or '').startswith('guest:'):
            return self.GUEST_MAX_DURATION
        q = self._owner_quotas.get(owner)
        if q and q.get('max_duration'):
            return int(q['max_duration'])
        return subscriptions.PLANS['free']['quotas']['max_duration_seconds']

    def _valid_write_url(self, write_url):
        if not isinstance(write_url, str) or not write_url or len(write_url) > 2048:
            return False
        if any(ord(c) < 32 or ord(c) == 127 or c.isspace() or c in ('"', '\\') for c in write_url):
            return False
        parsed = urllib.parse.urlsplit(write_url)
        if parsed.username or parsed.password:
            return False
        host = (parsed.hostname or '').lower()
        if (
            parsed.scheme == 'https'
            and parsed.port in (None, 443)
            and _OCI_OBJECT_STORAGE_HOST_RE.fullmatch(host)
            and parsed.path.startswith('/p/')
        ):
            return True
        if (
            os.environ.get('AKIS_ALLOW_LOOPBACK_WRITE_URL') == '1'
            and parsed.scheme in ('http', 'https')
            and host in ('127.0.0.1', '::1')
            and parsed.port
        ):
            return True
        return False

    def _terminate_upload_proc(self, proc):
        if proc is None:
            return
        try:
            pid = getattr(proc, 'pid', None)
            if os.name != 'nt' and type(pid) is int and pid > 1:
                os.killpg(pid, signal.SIGKILL)
            else:
                proc.kill()
        except OSError:
            try:
                proc.kill()
            except OSError:
                pass
        try:
            proc.wait(timeout=5)
        except Exception:
            pass
        for stream in (proc.stdin, proc.stdout, proc.stderr):
            if stream:
                try:
                    stream.close()
                except OSError:
                    pass

    def remote_upload_file(self, job, file_path):
        """Upload finished media file directly to OCI Object Storage write PAR if provided."""
        write_url = job.get('_remote_write_url')
        if not write_url or not file_path.is_file():
            return False
        if not self._valid_write_url(write_url):
            self.app.logger.warning('Rejected invalid OCI write URL for %s', job.get('id'))
            return False
        t0 = time.monotonic()
        mimetype, _, disposition = download_details(job)
        size = file_path.stat().st_size
        safe_type = re.sub(r'[\r\n\x00"]', '', str(mimetype))
        safe_disp = re.sub(r'[\r\n\x00]', '', str(disposition))
        curl_cfg = f'url = "{write_url.replace(chr(34), "%22")}"\n'
        curl_cmd = [
            'curl', '-sS', '--tcp-nodelay',
            '--connect-timeout', '5', '--expect100-timeout', '0.5',
            '-X', 'PUT',
            '-H', f'Content-Type: {safe_type}',
            '-H', f'Content-Disposition: {safe_disp}',
            '-H', 'Expect:',
            '-T', str(file_path),
            '-w', '%{http_code}',
            '-o', os.devnull,
            '--max-time', '300',
            '-K', '-',
        ]
        if write_url.startswith('https://') and sys.platform != 'win32':
            curl_cmd.insert(2, '--http2')
        proc = None
        try:
            proc = subprocess.Popen(
                curl_cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                start_new_session=(os.name != 'nt'),
                env=sanitized_child_env(),
            )
            if proc.stdin is not None:
                proc.stdin.write(curl_cfg.encode('utf-8'))
                proc.stdin.close()
                proc.stdin = None
            deadline = t0 + 315.0
            while proc.poll() is None:
                with self.lock:
                    cancelled = bool(job.get('cancel_requested'))
                if cancelled:
                    self._terminate_upload_proc(proc)
                    proc = None
                    raise Cancelled()
                if time.monotonic() > deadline:
                    self._terminate_upload_proc(proc)
                    proc = None
                    self.app.logger.warning('OCI direct PUT timed out for %s', job.get('id'))
                    return False
                try:
                    proc.wait(timeout=0.15)
                except subprocess.TimeoutExpired:
                    continue
            out_bytes, err_bytes = proc.communicate(timeout=5)
            rc = proc.returncode
            proc = None
        except Cancelled:
            raise
        except (OSError, subprocess.SubprocessError, ValueError) as exc:
            self._terminate_upload_proc(proc)
            self.app.logger.warning('OCI direct PUT failed for %s: %s', job.get('id'), type(exc).__name__)
            return False
        code = (out_bytes.decode('utf-8', 'replace') if out_bytes else '').strip()
        err_text = (err_bytes.decode('utf-8', 'replace') if err_bytes else '')[:200]
        if rc == 0 and code in ('200', '201', '204'):
            with self.lock:
                job['_oci_uploaded'] = True
                job['_oci_size'] = size
                job.setdefault('timings', {})['oci_upload'] = round(time.monotonic() - t0, 3)
            # Free local disk immediately now that OCI holds the file.
            try:
                file_path.unlink(missing_ok=True)
            except OSError:
                pass
            return True
        self.app.logger.warning('OCI direct PUT failed for %s: rc=%s http=%s err=%s', job.get('id'), rc, code, err_text)
        return False

    def start(self):
        network_guard.install()
        threading.Thread(target=self.warm_extractor, daemon=True, name='akis-warm').start()
        for t in self.worker_threads[:self.WORKER_COUNT]:
            t.start()
        for i in range(self.INSPECT_COUNT):
            threading.Thread(
                target=self.worker, kwargs={'inspect_only': True},
                daemon=True, name=f'akis-remote-inspect-{i + 1}',
            ).start()
        threading.Thread(target=self._cleaner_loop, daemon=True, name='akis-remote-cleaner').start()

    def sweep_expired_once(self):
        now = time.time()
        expired_ids = []
        with self.lock:
            for jid, job in list(self.jobs.items()):
                if job.get('status') not in ACTIVE and now - float(job.get('updated') or now) > self.TTL:
                    self.jobs.pop(jid, None)
                    expired_ids.append(jid)
            known_ids = set(self.jobs.keys())
        for jid in expired_ids:
            self.cancel_prewarm(jid)
            self.clear_ephemeral_cookies(jid)
            shutil.rmtree(self.DATA / jid, ignore_errors=True)
        with self.lock:
            orphan_cookie_ids = [
                cid for cid in self._ephemeral_cookies
                if cid not in self.jobs
                or (
                    self.jobs[cid].get('status') not in ACTIVE
                    and now - float(self.jobs[cid].get('updated') or now) > 300
                )
            ]
            active_owners = {job.get('owner') for job in self.jobs.values() if job.get('owner')}
            for stale_owner in [ow for ow in self._owner_quotas if ow not in active_owners]:
                self._owner_quotas.pop(stale_owner, None)
        for cid in orphan_cookie_ids:
            self.clear_ephemeral_cookies(cid)
        if self.DATA.is_dir():
            for path in self.DATA.iterdir():
                try:
                    if path.is_dir() and JOB_ID_RE.fullmatch(path.name) and path.name not in known_ids:
                        if now - path.stat().st_mtime > self.TTL:
                            with self.lock:
                                still_unknown = path.name not in self.jobs
                            if still_unknown:
                                self.cancel_prewarm(path.name)
                                self.clear_ephemeral_cookies(path.name)
                                shutil.rmtree(path, ignore_errors=True)
                except OSError:
                    continue

    def _cleaner_loop(self):
        while True:
            try:
                self.sweep_expired_once()
            except Exception:
                self.app.logger.exception('Remote worker cleaner failed')
            time.sleep(60)


def _read_optional_json(path):
    if not path.is_file():
        return None
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, json.JSONDecodeError):
        return None


def _serialize_job(ctx, job):
    """Build JSON-serializable state snapshot returned to Oracle."""
    jid = job['id']
    folder = ctx.DATA / jid
    out = {
        'id': jid,
        'status': job.get('status'),
        'phase': job.get('phase'),
        'progress': job.get('progress', 0),
        'speed': job.get('speed'),
        'eta': job.get('eta'),
        'downloaded_bytes': job.get('downloaded_bytes'),
        'total_bytes': job.get('total_bytes'),
        'title': job.get('title'),
        'duration': job.get('duration'),
        'chapters': job.get('chapters'),
        'subtitles': job.get('subtitles'),
        'audio_tracks': job.get('audio_tracks'),
        'clip_start': job.get('clip_start'),
        'clip_end': job.get('clip_end'),
        'subtitle_lang': job.get('subtitle_lang'),
        'subtitle_mode': job.get('subtitle_mode'),
        'subtitle_file': job.get('subtitle_file'),
        'sponsorblock': job.get('sponsorblock'),
        'sponsorblock_segments': job.get('sponsorblock_segments'),
        'sponsorblock_removed_seconds': job.get('sponsorblock_removed_seconds'),
        'audio_format': job.get('audio_format'),
        'loudnorm': job.get('loudnorm'),
        'embed_cover': job.get('embed_cover'),
        'mute_audio': job.get('mute_audio'),
        'clip_format': job.get('clip_format'),
        'audio_lang': job.get('audio_lang'),
        'thumbnail': job.get('thumbnail'),
        'qualities': job.get('qualities'),
        'quality_labels': job.get('quality_labels'),
        'max_height': job.get('max_height'),
        'estimates': job.get('estimates'),
        'best_source_bytes': job.get('best_source_bytes'),
        'audio_available': job.get('audio_available'),
        'audio_only': job.get('audio_only'),
        'mode': job.get('mode'),
        'quality': job.get('quality'),
        'requested_quality': job.get('requested_quality'),
        'auto_prepare': job.get('auto_prepare'),
        'selected_video': job.get('selected_video'),
        'video_entries': job.get('video_entries'),
        'photo_post': job.get('photo_post'),
        'mixed_photo_count': job.get('mixed_photo_count'),
        'photo_music': job.get('photo_music'),
        'media_type': job.get('media_type'),
        'items': job.get('items'),
        'image_count': job.get('image_count'),
        'instant_qualities': job.get('instant_qualities'),
        'iphone_transcoded': job.get('iphone_transcoded'),
        'collection_video_allowed': job.get('collection_video_allowed'),
        'collection_platform': job.get('collection_platform'),
        'spotify_kind': job.get('spotify_kind'),
        'spotify_owner': job.get('spotify_owner'),
        'spotify_total': job.get('spotify_total'),
        'spotify_tracks': job.get('spotify_tracks'),
        'spotify_track': job.get('spotify_track'),
        'spotify_artist': job.get('spotify_artist'),
        'spotify_album': job.get('spotify_album'),
        'spotify_source': job.get('spotify_source'),
        '_resolved_youtube_url': job.get('_resolved_youtube_url'),
        '_matched_youtube_id': job.get('_matched_youtube_id'),
        '_spotify_candidates': job.get('_spotify_candidates'),
        'size': job.get('size'),
        'timings': job.get('timings', {}),
        'error': job.get('error'),
        'error_kind': job.get('error_kind'),
        'error_code': job.get('error_code'),
        'retryable': job.get('retryable'),
        'upgrade': job.get('upgrade'),
        'preview_status': job.get('preview_status'),
        'preview_error': job.get('preview_error'),
        '_ready_previews': job.get('_ready_previews'),
        '_oci_uploaded': bool(job.get('_oci_uploaded')),
    }

    action = job.get('_submitted_action')
    if job.get('status') not in ACTIVE and not job.get('_result_finalized'):
        if action == 'inspect' and job.get('status') == 'ready':
            sidecars = {}
            for key, fname in (
                ('source_entries', 'source-entries.json'),
                ('source_photos', 'source-photos.json'),
                ('source_photo_music', 'source-photo-music.json'),
                ('spotify_track', 'spotify-track.json'),
                ('spotify_collection', 'spotify-collection.json'),
            ):
                val = _read_optional_json(folder / fname)
                if val is not None:
                    sidecars[key] = val
            if sidecars:
                out['sidecars'] = sidecars
        elif action in ('download', 'inspect') and job.get('status') == 'complete' and job.get('media_type', 'video') != 'image':
            arts = []
            if not job.get('_oci_uploaded'):
                fname = 'video.' + extension(job)
                if (folder / fname).is_file():
                    arts.append(fname)
            sub_fname = job.get('subtitle_file')
            if isinstance(sub_fname, str) and SAFE_ARTIFACT_RE.fullmatch(sub_fname) and (folder / sub_fname).is_file():
                arts.append(sub_fname)
            if arts:
                out['artifacts'] = arts
        elif action in ('inspect', 'photos') and job.get('status') == 'complete' and job.get('media_type') == 'image':
            names = [f"photo-{it['index']}.jpg" for it in (job.get('items') or []) if (folder / f"photo-{it['index']}.jpg").is_file()]
            if names:
                out['artifacts'] = names
        elif action == 'preview' and job.get('preview_status') == 'ready':
            target_video = int(job.get('_preview_video') or job.get('selected_video') or 1)
            sname = f'sample-{target_video}.mp3' if target_video > 1 else 'sample.mp3'
            if (folder / 'preview' / sname).is_file():
                out['artifacts'] = [sname]
    return out


def make_handler(ctx, token):
    _wait_sem = threading.BoundedSemaphore(16)

    class Handler(BaseHTTPRequestHandler):
        protocol_version = 'HTTP/1.1'

        def setup(self):
            super().setup()
            try:
                self.request.settimeout(30.0)
            except OSError:
                pass

        def log_message(self, _fmt, *_args):
            pass

        def _authorized(self):
            if not token:
                return False
            auth = self.headers.get('Authorization', '')
            if not auth.startswith('Bearer '):
                return False
            return hmac.compare_digest(auth[7:].strip(), token)

        def _send_json(self, status, payload):
            raw = json.dumps(payload, ensure_ascii=False).encode('utf-8')
            self.send_response(status)
            self.send_header('Content-Type', 'application/json; charset=utf-8')
            self.send_header('Content-Length', str(len(raw)))
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            self.wfile.write(raw)

        def _read_json(self):
            try:
                length = int(self.headers.get('Content-Length') or '0')
            except ValueError:
                return None, HTTPStatus.BAD_REQUEST, 'Invalid Content-Length'
            if length <= 0:
                return None, HTTPStatus.BAD_REQUEST, 'Invalid JSON'
            if length > MAX_JSON_BODY_BYTES:
                return None, HTTPStatus.REQUEST_ENTITY_TOO_LARGE, 'Payload too large'
            try:
                raw = self.rfile.read(length)
                return json.loads(raw.decode('utf-8')), None, None
            except (UnicodeDecodeError, json.JSONDecodeError, ValueError, OSError):
                return None, HTTPStatus.BAD_REQUEST, 'Invalid JSON'

        def do_GET(self):
            if not self._authorized():
                self._send_json(HTTPStatus.UNAUTHORIZED, {'error': 'Unauthorized'})
                return
            parsed = urllib.parse.urlsplit(self.path)
            path = parsed.path
            if path == '/health':
                with ctx.lock:
                    active = sum(1 for j in ctx.jobs.values() if j.get('status') in ACTIVE)
                free_bytes = shutil.disk_usage(ctx.DATA).free
                warp_info = ctx.health_warp_status()
                self._send_json(HTTPStatus.OK, {
                    'ok': True,
                    'active': active,
                    'queue': ctx.work.qsize(),
                    'free_bytes': free_bytes,
                    'warp_ok': warp_info['ok'],
                    'warp_detail': warp_info['detail'],
                })
                return
            m = re.fullmatch(r'/worker/jobs/([a-f0-9]{32})', path)
            if m:
                jid = m.group(1)
                qs = urllib.parse.parse_qs(parsed.query)
                try:
                    raw_wait = float((qs.get('wait') or ['0'])[0] or 0)
                    wait_s = min(15.0, max(0.0, raw_wait)) if math.isfinite(raw_wait) else 0.0
                except (ValueError, TypeError):
                    wait_s = 0.0
                with ctx.lock:
                    job = ctx.jobs.get(jid)
                    if not job:
                        self._send_json(HTTPStatus.NOT_FOUND, {'error': 'Job not found'})
                        return
                    def _poll_sig(cur):
                        return (
                            cur.get('status'),
                            cur.get('progress'),
                            cur.get('phase'),
                            cur.get('preview_status'),
                            cur.get('preview_error'),
                            cur.get('error'),
                            cur.get('updated'),
                        )

                    if wait_s > 0 and (
                        job.get('status') in ACTIVE
                        or (
                            job.get('_submitted_action') == 'preview'
                            and job.get('preview_status') in ('queued', 'preparing')
                        )
                    ):
                        if _wait_sem.acquire(blocking=False):
                            try:
                                before_sig = _poll_sig(job)
                                deadline = time.monotonic() + wait_s
                                while True:
                                    rem = deadline - time.monotonic()
                                    if rem <= 0:
                                        break
                                    ctx.job_cv.wait(timeout=rem)
                                    job = ctx.jobs.get(jid)
                                    if not job or _poll_sig(job) != before_sig:
                                        break
                            finally:
                                _wait_sem.release()
                        job = ctx.jobs.get(jid)
                    if not job:
                        self._send_json(HTTPStatus.NOT_FOUND, {'error': 'Job not found'})
                        return
                    snapshot = _serialize_job(ctx, job)
                self._send_json(HTTPStatus.OK, snapshot)
                return
            m_art = re.fullmatch(r'/worker/jobs/([a-f0-9]{32})/artifact/([^/]+)', path)
            if m_art:
                jid, fname = m_art.group(1), m_art.group(2)
                if not SAFE_ARTIFACT_RE.fullmatch(fname):
                    self._send_json(HTTPStatus.BAD_REQUEST, {'error': 'Invalid artifact name'})
                    return
                folder = ctx.DATA / jid
                fpath = (folder / 'preview' / fname) if fname.startswith('sample') else (folder / fname)
                if not fpath.is_file():
                    self._send_json(HTTPStatus.NOT_FOUND, {'error': 'Artifact not found'})
                    return
                size = fpath.stat().st_size
                self.send_response(HTTPStatus.OK)
                self.send_header('Content-Type', 'application/octet-stream')
                self.send_header('Content-Length', str(size))
                self.end_headers()
                with fpath.open('rb') as fh:
                    while True:
                        chunk = fh.read(256 * 1024)
                        if not chunk:
                            break
                        self.wfile.write(chunk)
                return
            self._send_json(HTTPStatus.NOT_FOUND, {'error': 'Not found'})

        def do_POST(self):
            if not self._authorized():
                self._send_json(HTTPStatus.UNAUTHORIZED, {'error': 'Unauthorized'})
                return
            path = urllib.parse.urlsplit(self.path).path
            if path == '/worker/jobs':
                body, err_status, err_msg = self._read_json()
                if err_status is not None or not isinstance(body, dict):
                    self._send_json(err_status or HTTPStatus.BAD_REQUEST, {'error': err_msg or 'Invalid JSON'})
                    return
                jid = str(body.get('job_id') or '')
                action = str(body.get('action') or '')
                if not JOB_ID_RE.fullmatch(jid) or action not in ('inspect', 'download', 'photos', 'preview'):
                    self._send_json(HTTPStatus.BAD_REQUEST, {'error': 'Invalid job payload'})
                    return
                job_data = body.get('job')
                if not isinstance(job_data, dict):
                    self._send_json(HTTPStatus.BAD_REQUEST, {'error': 'Missing job state'})
                    return
                sidecars = body.get('sidecars')
                if sidecars is not None and not isinstance(sidecars, dict):
                    self._send_json(HTTPStatus.BAD_REQUEST, {'error': 'Invalid sidecars'})
                    return
                sidecars = sidecars or {}

                _ALLOWED_INTERNAL_KEYS = frozenset((
                    '_cache_key', '_no_reuse', '_photo_choice', '_shortcut_auto_mode',
                    '_exact_menu', '_deferred_choice', '_deferred_mode',
                    '_deferred_shortcut_short', '_deferred_watermark',
                    '_photo_retry_target', '_tiktok_is_photo', '_tiktok_probing',
                    '_resolved_youtube_url', '_matched_youtube_id', '_spotify_candidates',
                    '_music_search_track', '_collection_audio', '_preview_video', '_started',
                    '_oracle_auto_prepare', '_remote_auto_chain',
                ))
                safe_job_data = {
                    k: v for k, v in job_data.items()
                    if isinstance(k, str) and (not k.startswith('_') or k in _ALLOWED_INTERNAL_KEYS)
                }
                raw_url = safe_job_data.get('url')
                if isinstance(raw_url, str) and raw_url.strip():
                    try:
                        norm_url, norm_plat = ctx.validate_url(raw_url)
                    except (ValueError, TypeError, OSError) as exc:
                        self._send_json(HTTPStatus.BAD_REQUEST, {'error': str(exc) or 'Invalid URL'})
                        return
                    safe_job_data['url'] = norm_url
                    safe_job_data['platform'] = norm_plat
                cookies = body.get('ephemeral_cookies')
                clean_cookies = None
                if isinstance(cookies, str) and cookies.strip():
                    cookie_platform = safe_job_data.get('platform') or (ctx.jobs.get(jid) or {}).get('platform') or ''
                    try:
                        clean_cookies = sanitize_ephemeral_cookies(cookies, cookie_platform)
                    except ValueError as exc:
                        self._send_json(HTTPStatus.BAD_REQUEST, {'error': str(exc) or 'Invalid cookies'})
                        return

                with ctx.lock:
                    if ctx.work.full():
                        self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {'error': 'Worker queue full'})
                        return
                    prev = ctx.jobs.get(jid)
                    if prev is not None:
                        prev_active = (
                            prev.get('status') in ACTIVE
                            or (
                                prev.get('_submitted_action') == 'preview'
                                and prev.get('preview_status') in ('queued', 'preparing')
                            )
                        )
                        if prev_active and not prev.get('cancel_requested'):
                            self._send_json(HTTPStatus.CONFLICT, {'error': 'Job is already active on worker'})
                            return
                    folder = ctx.DATA / jid
                    folder.mkdir(parents=True, exist_ok=True)
                    for key, fname in (
                        ('source_info', 'source.info.json'),
                        ('source_entries', 'source-entries.json'),
                        ('source_photos', 'source-photos.json'),
                        ('source_photo_music', 'source-photo-music.json'),
                        ('spotify_track', 'spotify-track.json'),
                        ('spotify_collection', 'spotify-collection.json'),
                    ):
                        if key in sidecars and sidecars[key] is not None:
                            p = folder / fname
                            p.write_text(json.dumps(sidecars[key], ensure_ascii=False), encoding='utf-8')
                            p.chmod(0o600)
                    if 'source_info' not in sidecars and action == 'download':
                        # Prevent stale source.info.json when user switched selected_video on Oracle.
                        try:
                            sel_v = int(safe_job_data.get('selected_video') or 1)
                        except (ValueError, TypeError):
                            sel_v = 1
                        if sel_v > 1:
                            entries_val = _read_optional_json(folder / 'source-entries.json')
                            if isinstance(entries_val, list) and 0 < sel_v <= len(entries_val):
                                sp = folder / 'source.info.json'
                                sp.write_text(json.dumps(entries_val[sel_v - 1], ensure_ascii=False), encoding='utf-8')
                                sp.chmod(0o600)
                            else:
                                (folder / 'source.info.json').unlink(missing_ok=True)
                    if clean_cookies:
                        ctx.store_ephemeral_cookies(jid, clean_cookies)
                    else:
                        ctx.clear_ephemeral_cookies(jid)

                    merged = dict(prev or {})
                    merged.update(safe_job_data)
                    merged['id'] = jid
                    merged.setdefault('timings', {})
                    expected_prefix = 'guest:' if body.get('is_guest') else 'member:'
                    raw_owner_tag = body.get('owner_tag')
                    if isinstance(raw_owner_tag, str) and re.fullmatch(r'(?:guest|member):[a-f0-9]{16,64}', raw_owner_tag):
                        merged['owner'] = expected_prefix + raw_owner_tag.split(':', 1)[1]
                    else:
                        merged['owner'] = expected_prefix + jid
                    if isinstance(body.get('quotas'), dict):
                        ctx.set_owner_quotas(merged['owner'], body['quotas'])
                    merged['cancel_requested'] = False
                    merged['dismiss_requested'] = False
                    merged['_submitted_action'] = action
                    merged['_oci_uploaded'] = False
                    merged.pop('_oci_size', None)
                    if body.get('write_url'):
                        merged['_remote_write_url'] = body['write_url']
                    else:
                        merged.pop('_remote_write_url', None)
                    if action == 'inspect':
                        # Auto-chain into download in one turn only when Oracle already supplied write_url.
                        merged['status'] = 'queued'
                        merged['phase'] = 'queued'
                        if not (merged.get('auto_prepare') and merged.get('_remote_auto_chain') and merged.get('_remote_write_url')):
                            merged.pop('_remote_auto_chain', None)
                    elif action == 'preview':
                        merged['preview_status'] = 'queued'
                        merged['preview_error'] = None
                    else:
                        merged['status'] = 'queued'
                        merged['phase'] = 'queued'
                        merged['progress'] = 0
                        merged['speed'] = None
                        merged['eta'] = None
                    merged['_action'] = action
                    ctx.jobs[jid] = merged
                    ctx.work.put_nowait((jid, action))
                self._send_json(HTTPStatus.ACCEPTED, {'ok': True, 'id': jid})
                return

            m_cancel = re.fullmatch(r'/worker/jobs/([a-f0-9]{32})/cancel', path)
            if m_cancel:
                jid = m_cancel.group(1)
                with ctx.lock:
                    ctx.work.discard(jid)
                    job = ctx.jobs.get(jid)
                    if job:
                        job['cancel_requested'] = True
                        ctx.job_cv.notify_all()
                ctx.cancel_prewarm(jid)
                ctx.clear_ephemeral_cookies(jid)
                self._send_json(HTTPStatus.OK, {'ok': True})
                return

            self._send_json(HTTPStatus.NOT_FOUND, {'error': 'Not found'})

        def do_DELETE(self):
            if not self._authorized():
                self._send_json(HTTPStatus.UNAUTHORIZED, {'error': 'Unauthorized'})
                return
            m = re.fullmatch(r'/worker/jobs/([a-f0-9]{32})', urllib.parse.urlsplit(self.path).path)
            if not m:
                self._send_json(HTTPStatus.NOT_FOUND, {'error': 'Not found'})
                return
            jid = m.group(1)
            with ctx.lock:
                ctx.work.discard(jid)
                job = ctx.jobs.pop(jid, None)
                if job:
                    job['cancel_requested'] = True
                    ctx.job_cv.notify_all()
            ctx.cancel_prewarm(jid)
            ctx.clear_ephemeral_cookies(jid)
            shutil.rmtree(ctx.DATA / jid, ignore_errors=True)
            self._send_json(HTTPStatus.OK, {'ok': True})

    return Handler


def main():
    network_guard.install()
    host = os.environ.get('AKIS_WORKER_HOST', '127.0.0.1').strip() or '127.0.0.1'
    if host not in ('127.0.0.1', '::1', 'localhost') and os.environ.get('AKIS_WORKER_ALLOW_NONLOCAL') != '1':
        raise SystemExit(f'Refusing to bind remote worker on non-loopback host {host!r} without AKIS_WORKER_ALLOW_NONLOCAL=1')
    port = int(os.environ.get('AKIS_WORKER_PORT', '18200'))
    token = os.environ.get('AKIS_WORKER_TOKEN', '').strip()
    if not token:
        raise SystemExit('AKIS_WORKER_TOKEN is required')

    ctx = RemoteWorkerContext()
    ctx.start()
    server = ThreadingHTTPServer((host, port), make_handler(ctx, token))
    server.daemon_threads = True
    print(f'Linkten remote worker listening on {host}:{port}', flush=True)
    try:
        server.serve_forever()
    finally:
        ctx.stop_extractor()


if __name__ == '__main__':
    main()
