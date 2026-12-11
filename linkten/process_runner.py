"""Subprocess execution, persistent yt-dlp extractor pool, WARP rotation, and ACL helpers."""
import io
import json
import os
from pathlib import Path
import re
import select
import selectors
import subprocess
import sys
import threading
import time
from urllib.parse import urlsplit

from .download_errors import classify_download_error
from .progress_info import observe_process_phase, update_progress

BAD_WARP_PREFIXES = ('2a09:bac1:',)
_REAL_POPEN = subprocess.Popen


def _dir_size_bytes(directory, glob_pattern=None):
    total = 0
    try:
        entries = directory.glob(glob_pattern) if glob_pattern else directory.iterdir()
        for p in entries:
            try:
                if p.is_file():
                    total += p.stat().st_size
            except FileNotFoundError:
                continue
    except FileNotFoundError:
        pass
    return total


_SENSITIVE_ENV_KEYS = frozenset({
    'SESSION_SECRET', 'TOTP_ENCRYPTION_KEY', 'AKIS_REMOTE_WORKER_TOKEN',
    'AKIS_WORKER_TOKEN', 'MEMBERS_ADMIN_KEY', 'SPOTIFY_CLIENT_SECRET',
    'ODESLI_API_KEY', 'SMTP_PASSWORD', 'SMTP_PASS', 'PANEL_PASSWORD_SHA256',
})
_SENSITIVE_ENV_MARKERS = ('SECRET', 'TOKEN', 'PASSWORD', 'API_KEY', 'PRIVATE_KEY', 'COOKIE')


def _is_sensitive_env_key(key):
    upper = str(key or '').upper()
    if upper in _SENSITIVE_ENV_KEYS or upper.startswith('SMTP_'):
        return True
    if upper.endswith('_PASS') or upper.endswith('_KEY'):
        return True
    return any(marker in upper for marker in _SENSITIVE_ENV_MARKERS)


def sanitized_child_env(extra=None):
    """Return a copy of os.environ with sensitive application secrets removed."""
    env = {k: v for k, v in os.environ.items() if not _is_sensitive_env_key(k)}
    if isinstance(extra, dict):
        for k, v in extra.items():
            if not _is_sensitive_env_key(k):
                env[k] = v
    return env


def register_process_runner(ctx):
    """Register extractor pool, managed subprocess runner, WARP rotation, and ACL helpers on ctx."""
    if not hasattr(ctx, 'extractor_lock'):
        ctx.extractor_lock = threading.RLock()
    if not hasattr(ctx, '_extractor_pool_lock'):
        ctx._extractor_pool_lock = threading.Lock()
    if not hasattr(ctx, 'warp_lock'):
        ctx.warp_lock = threading.Lock()
    if not hasattr(ctx, '_last_warp_rotation'):
        ctx._last_warp_rotation = None
    if not hasattr(ctx, '_retire_primary_extractor'):
        ctx._retire_primary_extractor = False
    if not hasattr(ctx, '_extractor_gen'):
        ctx._extractor_gen = 0
    if not hasattr(ctx, '_warp_fail_jobs'):
        ctx._warp_fail_jobs = {}
    if not getattr(ctx, 'YTDLP_WORKER_PYTHON', ''):
        ctx.YTDLP_WORKER_PYTHON = sys.executable

    def _resolve_worker_python():
        configured = str(getattr(ctx, 'YTDLP_WORKER_PYTHON', '') or '').strip()
        if configured:
            return configured
        if getattr(ctx.subprocess, 'Popen', _REAL_POPEN) is not _REAL_POPEN:
            return ''
        return sys.executable

    def command(url, *, playlist_items=None, cookies_file=None, skip_site_cookies=False, is_guest=False, owner=None):
        guest = bool(is_guest or (isinstance(owner, str) and owner.startswith('guest:')))
        if guest:
            max_bytes = getattr(ctx, 'GUEST_DISK_BYTES', ctx.MAX_BYTES)
            max_duration = getattr(ctx, 'GUEST_MAX_DURATION', 900)
        elif owner and callable(getattr(ctx, 'owner_max_file_bytes', None)) and callable(getattr(ctx, 'owner_max_duration', None)):
            max_bytes = ctx.owner_max_file_bytes(owner)
            max_duration = ctx.owner_max_duration(owner)
        else:
            max_bytes = ctx.MAX_BYTES
            max_duration = getattr(ctx, 'MEMBER_MAX_DURATION', 2700)
        args = [
            ctx.YTDLP, '--ignore-config', '--no-playlist', '--no-warnings',
            '--hls-prefer-native',
            '--use-extractors',
            'youtube.*,twitter.*,tiktok.*,vm.tiktok,instagram.*,facebook.*,reddit.*,soundcloud.*,twitch.*,pinterest.*,threads.*,bluesky.*,vimeo.*,end',
            '--socket-timeout', '20', '--retries', '2', '--fragment-retries', '2',
            '--js-runtimes', 'deno:' + ctx.DENO, '--ffmpeg-location', ctx.FFMPEG,
            '--max-filesize', str(max_bytes), '--match-filter', f'!is_live & duration <=? {max_duration}',
            '--', url,
        ]
        host = (urlsplit(url).hostname or '').lower()
        # A status can include both its own and a quoted video's media. Keep one
        # entry even during a fresh download, without breaking card-only videos.
        if host in ('x.com', 'www.x.com', 'twitter.com', 'www.twitter.com', 'mobile.twitter.com'):
            x_items = str(playlist_items) if playlist_items is not None else '1'
            args = args[:-2] + ['--playlist-items', x_items] + args[-2:]
        elif host == 'instagram.com' or host.endswith('.instagram.com'):
            ig_items = str(playlist_items) if playlist_items is not None else '1:21'
            args = args[:-2] + ['--playlist-items', ig_items] + args[-2:]
        else:
            args = args[:-2] + ['--playlist-end', '1'] + args[-2:]
        if host == 'tiktok.com' or host.endswith('.tiktok.com'):
            args = args[:-2] + ['--force-ipv4'] + args[-2:]
        if host == 'youtu.be' or host == 'youtube.com' or host.endswith('.youtube.com'):
            if ctx.YOUTUBE_PROXY:
                args = args[:-2] + ['--proxy', ctx.YOUTUBE_PROXY] + args[-2:]
            if not cookies_file and not skip_site_cookies and ctx.YOUTUBE_COOKIES.is_file():
                args = args[:-2] + ['--cookies', str(ctx.YOUTUBE_COOKIES)] + args[-2:]
        if cookies_file:
            args = args[:-2] + ['--cookies', str(cookies_file)] + args[-2:]
        return args

    def playlist_command(list_id, *, max_items=100, skip_site_cookies=False):
        target = f'https://www.youtube.com/playlist?list={list_id}'
        args = [
            ctx.YTDLP, '--ignore-config', '--yes-playlist', '--flat-playlist',
            '--dump-single-json', '--no-warnings', '--playlist-end', str(max_items),
            '--use-extractors', 'youtube.*,end',
            '--socket-timeout', '20', '--retries', '2',
            '--js-runtimes', 'deno:' + ctx.DENO,
            '--', target,
        ]
        if ctx.YOUTUBE_PROXY:
            args = args[:-2] + ['--proxy', ctx.YOUTUBE_PROXY] + args[-2:]
        if not skip_site_cookies and ctx.YOUTUBE_COOKIES.is_file():
            args = args[:-2] + ['--cookies', str(ctx.YOUTUBE_COOKIES)] + args[-2:]
        return args

    def _child_env():
        return sanitized_child_env()

    def _start_extractor_proc():
        worker_py = _resolve_worker_python() or sys.executable
        return ctx.subprocess.Popen(
            [worker_py, '-u', str(ctx.ROOT / 'extractor_worker.py')],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            start_new_session=True, env=_child_env(),
        )

    def _kill_proc(proc, close_pipes=True):
        if proc is None:
            return
        pid = getattr(proc, 'pid', None)
        if hasattr(ctx.os, 'killpg') and type(pid) is int and pid > 1:
            try:
                ctx.os.killpg(pid, ctx.signal.SIGKILL)
            except ProcessLookupError:
                pass
            except (PermissionError, OSError):
                if proc.poll() is None:
                    try:
                        proc.kill()
                    except OSError:
                        pass
        elif proc.poll() is None:
            try:
                proc.kill()
            except OSError:
                pass
        try:
            proc.wait()
        except OSError:
            pass
        if close_pipes:
            for stream in (proc.stdin, proc.stdout):
                if stream:
                    try:
                        stream.close()
                    except OSError:
                        pass

    def _worker_gen(worker, default):
        gen = getattr(worker, '_akis_gen', default)
        return gen if type(gen) is int else default

    def _stdout_ready(stream, timeout=0.0):
        if stream is None:
            return None
        if isinstance(stream, io.BytesIO):
            return (not stream.closed) and (stream.tell() < len(stream.getbuffer()))
        if hasattr(select, 'poll'):
            try:
                poller = select.poll()
                poller.register(stream, select.POLLIN | select.POLLHUP | select.POLLERR)
                return bool(poller.poll(max(0, int(timeout * 1000))))
            except (AttributeError, io.UnsupportedOperation, OSError, ValueError, TypeError):
                return None
        try:
            with selectors.DefaultSelector() as sel:
                sel.register(stream, selectors.EVENT_READ)
                return bool(sel.select(timeout=timeout))
        except (AttributeError, io.UnsupportedOperation, OSError, ValueError, TypeError):
            return None

    def _acquire_secondary_extractor():
        with ctx._extractor_pool_lock:
            gen = getattr(ctx, '_extractor_gen', 0)
            while ctx._extractor_pool:
                proc = ctx._extractor_pool.pop()
                if proc.poll() is None and _worker_gen(proc, gen) == gen:
                    proc._akis_gen = gen
                    return proc
                _kill_proc(proc, close_pipes=True)
            spawn_gen = gen
        proc = ctx._start_extractor_proc()
        proc._akis_gen = spawn_gen
        return proc

    def _release_secondary_extractor(proc, retire):
        if proc is None:
            return
        if not retire and proc.poll() is None:
            with ctx._extractor_pool_lock:
                cur_gen = getattr(ctx, '_extractor_gen', 0)
                stale_gen = _worker_gen(proc, cur_gen) != cur_gen
                if not stale_gen and len(ctx._extractor_pool) < ctx.EXTRACTOR_POOL_SIZE - 1:
                    ctx._extractor_pool.append(proc)
                    return
        _kill_proc(proc, close_pipes=True)
        if ctx.worker_thread.is_alive():
            threading.Thread(target=ctx.warm_extractor, daemon=True).start()

    def _retire_stale_primary_after_release():
        while True:
            with ctx._extractor_pool_lock:
                cur_gen = getattr(ctx, '_extractor_gen', 0)
                retire_pending = bool(getattr(ctx, '_retire_primary_extractor', False))
                worker = ctx.extractor_worker
                needs_check = retire_pending or (
                    worker is not None and _worker_gen(worker, cur_gen) != cur_gen
                )
            if not needs_check:
                return
            if not ctx.extractor_lock.acquire(blocking=False):
                return
            try:
                worker = ctx.extractor_worker
                with ctx._extractor_pool_lock:
                    cur_gen = getattr(ctx, '_extractor_gen', 0)
                    retire_pending = bool(getattr(ctx, '_retire_primary_extractor', False))
                    stale_worker = worker is not None and (
                        retire_pending or _worker_gen(worker, cur_gen) != cur_gen
                    )
                    if worker is None:
                        ctx._retire_primary_extractor = False
                if stale_worker:
                    _kill_proc(worker, close_pipes=True)
                    ctx.extractor_worker = None
                    with ctx._extractor_pool_lock:
                        if ctx.extractor_worker is None:
                            ctx._retire_primary_extractor = False
                elif worker is not None:
                    # Active/fresh worker for current generation without retire flag: leave intact.
                    return
            finally:
                ctx.extractor_lock.release()

    def stop_extractor():
        with ctx._extractor_pool_lock:
            ctx._extractor_gen = getattr(ctx, '_extractor_gen', 0) + 1
            ctx._retire_primary_extractor = True
            pooled = list(ctx._extractor_pool)
            ctx._extractor_pool.clear()
        if ctx.extractor_lock.acquire(blocking=False):
            try:
                if ctx.extractor_worker is not None:
                    _kill_proc(ctx.extractor_worker, close_pipes=True)
                    ctx.extractor_worker = None
                with ctx._extractor_pool_lock:
                    if ctx.extractor_worker is None:
                        ctx._retire_primary_extractor = False
            finally:
                ctx.extractor_lock.release()
        for proc in pooled:
            _kill_proc(proc, close_pipes=True)

    def warm_extractor():
        worker_py = _resolve_worker_python()
        if not worker_py or not Path(worker_py).is_file():
            return
        if ctx.extractor_lock.acquire(blocking=False):
            try:
                with ctx._extractor_pool_lock:
                    cur_gen = getattr(ctx, '_extractor_gen', 0)
                    retire_pending = bool(getattr(ctx, '_retire_primary_extractor', False))
                worker = ctx.extractor_worker
                stale_gen = worker is not None and (
                    retire_pending or _worker_gen(worker, cur_gen) != cur_gen
                )
                if worker is None or stale_gen or worker.poll() is not None:
                    if worker is not None:
                        _kill_proc(worker, close_pipes=True)
                        ctx.extractor_worker = None
                    with ctx._extractor_pool_lock:
                        spawn_gen = getattr(ctx, '_extractor_gen', 0)
                        ctx._retire_primary_extractor = False
                    proc = ctx._start_extractor_proc()
                    proc._akis_gen = spawn_gen
                    ctx.extractor_worker = proc
            finally:
                ctx.extractor_lock.release()
                _retire_stale_primary_after_release()
        if ctx.EXTRACTOR_POOL_SIZE > 1:
            with ctx._extractor_pool_lock:
                cur_gen = getattr(ctx, '_extractor_gen', 0)
                alive = [p for p in ctx._extractor_pool if p.poll() is None and _worker_gen(p, cur_gen) == cur_gen]
                dead = [p for p in ctx._extractor_pool if p not in alive]
                ctx._extractor_pool[:] = alive
                target_secondary = min(ctx.EXTRACTOR_POOL_SIZE - 1, max(1, getattr(ctx, 'WORKER_COUNT', 3) - 1))
                need_secondary = max(0, target_secondary - len(alive))
            for p in dead:
                _kill_proc(p, close_pipes=True)
            for _ in range(need_secondary):
                with ctx._extractor_pool_lock:
                    spawn_gen = getattr(ctx, '_extractor_gen', 0)
                proc = ctx._start_extractor_proc()
                proc._akis_gen = spawn_gen
                kill_stale = False
                with ctx._extractor_pool_lock:
                    cur_gen = getattr(ctx, '_extractor_gen', 0)
                    if cur_gen == spawn_gen and len(ctx._extractor_pool) < ctx.EXTRACTOR_POOL_SIZE - 1:
                        ctx._extractor_pool.append(proc)
                    else:
                        kill_stale = True
                if kill_stale:
                    _kill_proc(proc, close_pipes=True)

    def warp_exit_ip(proxy_host, proxy_port):
        try:
            result = ctx.subprocess.run(
                ['/usr/bin/curl', '-s', '--max-time', '4', '--proxy', f'socks5h://{proxy_host}:{proxy_port}',
                 'https://www.cloudflare.com/cdn-cgi/trace'],
                capture_output=True, text=True, timeout=6, check=False,
            )
        except (OSError, subprocess.SubprocessError):
            return ''
        if result.returncode != 0:
            return ''
        return next((line.split('=', 1)[1].strip() for line in result.stdout.splitlines() if line.startswith('ip=')), '')

    def rotate_youtube_proxy(directory=None, job_id=None):
        u = urlsplit(ctx.YOUTUBE_PROXY)
        if u.hostname not in ('127.0.0.1', 'localhost', '::1') or not u.port or not Path(ctx.WARP_CLI).is_file():
            return False
        with ctx.warp_lock:
            now = time.monotonic()
            active_statuses = getattr(ctx, 'ACTIVE', ('queued', 'inspecting', 'downloading', 'cancelling'))
            is_guest_job = False
            other_non_guest_active = False
            if job_id:
                with ctx.lock:
                    job_ref = ctx.jobs.get(job_id)
                    if job_ref and job_ref.get('cancel_requested'):
                        raise ctx.Cancelled()
                    warp_rotations = int((job_ref or {}).get('timings', {}).get('warp_rotations', 0) or 0)
                    is_guest_job = bool(job_ref and str(job_ref.get('owner') or '').startswith('guest:'))
                    if is_guest_job:
                        other_non_guest_active = any(
                            jid != job_id
                            and j.get('status') in active_statuses
                            and not str(j.get('owner') or '').startswith('guest:')
                            for jid, j in ctx.jobs.items()
                        )
                if warp_rotations >= 1:
                    return False
                fail_jobs = getattr(ctx, '_warp_fail_jobs', None)
                if not isinstance(fail_jobs, dict):
                    fail_jobs = {}
                    ctx._warp_fail_jobs = fail_jobs
                for stale_id in [k for k, ts in fail_jobs.items() if (now - ts) > 120.0]:
                    fail_jobs.pop(stale_id, None)
                fail_jobs[job_id] = now
                last_rot = getattr(ctx, '_last_warp_rotation', None)
                if is_guest_job:
                    if other_non_guest_active:
                        return False
                    # Allow a single guest (or periodic download probe) to self-heal a
                    # bot-flagged exit when no member is active and WARP has not rotated
                    # in the last 5 minutes; inside that window require 2 failing jobs.
                    recent_rotation = last_rot is not None and (now - last_rot) < 300.0
                    if recent_rotation and len(fail_jobs) < 2:
                        return False
            last_rot = getattr(ctx, '_last_warp_rotation', None)
            if last_rot is not None and (now - last_rot) < 60.0:
                return False
            ctx._last_warp_rotation = now
            if isinstance(getattr(ctx, '_warp_fail_jobs', None), dict):
                ctx._warp_fail_jobs.clear()
            ctx.stop_extractor()
            clear_yt_meta = getattr(ctx, '_clear_youtube_meta_cache', None)
            if callable(clear_yt_meta):
                clear_yt_meta()
            elif hasattr(ctx, '_meta_cache') and hasattr(ctx, '_meta_cache_lock'):
                with ctx._meta_cache_lock:
                    ctx._meta_cache.clear()
            if directory is not None:
                (directory / 'source.info.json').unlink(missing_ok=True)
            previous_ip = ctx.warp_exit_ip(u.hostname, u.port)
            connected = False
            chosen_ip = ''
            for _ in range(4):
                if job_id:
                    with ctx.lock:
                        if (ctx.jobs.get(job_id) or {}).get('cancel_requested'):
                            raise ctx.Cancelled()
                try:
                    ctx.subprocess.run([ctx.WARP_CLI, '--accept-tos', 'disconnect'], capture_output=True, timeout=10, check=False)
                    ctx.time.sleep(0.4)
                    ctx.subprocess.run([ctx.WARP_CLI, '--accept-tos', 'connect'], capture_output=True, timeout=10, check=False)
                    connected = False
                    for _ in range(24):
                        status = ctx.subprocess.run([ctx.WARP_CLI, '--accept-tos', 'status'], capture_output=True, text=True, timeout=5, check=False)
                        if 'Connected' in status.stdout:
                            connected = True
                            break
                        ctx.time.sleep(0.25)
                except (OSError, subprocess.SubprocessError):
                    continue
                if not connected:
                    continue
                ctx.time.sleep(0.4)
                current_ip = ctx.warp_exit_ip(u.hostname, u.port)
                chosen_ip = current_ip or chosen_ip
                same_v6_host = (
                    '::' in previous_ip
                    and '::' in current_ip
                    and previous_ip.rsplit('::', 1)[-1] == current_ip.rsplit('::', 1)[-1]
                )
                if current_ip and current_ip != previous_ip and not same_v6_host and not current_ip.startswith(BAD_WARP_PREFIXES):
                    break
            if connected:
                ctx.app.logger.warning('WARP rotated for YouTube (%s -> %s)', previous_ip or 'unknown', chosen_ip or 'connected')
            return connected

    def _spawn_process(args, directory, logfile, out, persistent, primary_persistent, *, capture_output=False):
        """Start or reuse a persistent extractor worker or spawn a direct subprocess."""
        if not persistent:
            return ctx.subprocess.Popen(
                args, stdout=out, stderr=subprocess.STDOUT,
                cwd=directory, start_new_session=True, env=_child_env(),
            )
        reused_proc = False
        if primary_persistent:
            with ctx._extractor_pool_lock:
                cur_gen = getattr(ctx, '_extractor_gen', 0)
                retire_pending = bool(getattr(ctx, '_retire_primary_extractor', False))
            worker = ctx.extractor_worker
            stale_gen = worker is not None and (
                retire_pending or _worker_gen(worker, cur_gen) != cur_gen
            )
            if worker is None or stale_gen or worker.poll() is not None:
                if worker is not None:
                    _kill_proc(worker, close_pipes=True)
                    ctx.extractor_worker = None
                with ctx._extractor_pool_lock:
                    spawn_gen = getattr(ctx, '_extractor_gen', 0)
                    ctx._retire_primary_extractor = False
                proc = ctx._start_extractor_proc()
                proc._akis_gen = spawn_gen
                ctx.extractor_worker = proc
            else:
                reused_proc = True
                if type(getattr(worker, '_akis_gen', None)) is not int:
                    worker._akis_gen = cur_gen
            proc = ctx.extractor_worker
        else:
            with ctx._extractor_pool_lock:
                had_pooled = bool(ctx._extractor_pool)
            proc = ctx._acquire_secondary_extractor()
            reused_proc = had_pooled
        ephemeral = any(
            Path(str(arg)).name.startswith('.cookies') and Path(str(arg)).name.endswith('.txt')
            for arg in args
        )
        req_payload = dict(args=args[1:], log=None if capture_output else str(logfile), ephemeral=ephemeral)
        if capture_output:
            req_payload['capture'] = True
        payload = (json.dumps(req_payload) + '\n').encode()
        try:
            proc.stdin.write(payload)
            proc.stdin.flush()
        except (BrokenPipeError, OSError, ValueError):
            _kill_proc(proc, close_pipes=True)
            if primary_persistent and ctx.extractor_worker is proc:
                ctx.extractor_worker = None
            if not reused_proc:
                raise ValueError('İndirici yeniden başlatılıyor. Bağlantıyı tekrar gönder.')
            with ctx._extractor_pool_lock:
                spawn_gen = getattr(ctx, '_extractor_gen', 0)
                if primary_persistent:
                    ctx._retire_primary_extractor = False
            proc = ctx._start_extractor_proc()
            proc._akis_gen = spawn_gen
            if primary_persistent:
                ctx.extractor_worker = proc
            try:
                proc.stdin.write(payload)
                proc.stdin.flush()
            except (BrokenPipeError, OSError, ValueError):
                _kill_proc(proc, close_pipes=True)
                if primary_persistent and ctx.extractor_worker is proc:
                    ctx.extractor_worker = None
                raise ValueError('İndirici yeniden başlatılıyor. Bağlantıyı tekrar gönder.')
        return proc

    def _cleanup_process(proc, persistent, primary_persistent, returncode, retire):
        """Stop or detach the subprocess/worker after completion, timeout, or cancellation."""
        if persistent and primary_persistent:
            if returncode is None or retire:
                ctx.stop_extractor()
            return
        if persistent:
            if proc is not None:
                ctx._release_secondary_extractor(proc, retire or returncode is None)
            return
        _kill_proc(proc, close_pipes=False)

    def _run_managed_process(args, directory, timeout, job_id, *, cancel_check=None, track_progress=True, log_name='process.log'):
        """Run an extractor or ffmpeg child with cancellation, size caps, and optional progress updates."""
        if args and args[0] == ctx.YTDLP and '--cookies' not in args:
            with ctx.with_ephemeral_cookie_file(job_id, directory) as cookie_path:
                if cookie_path:
                    split_at = args.index('--') if '--' in args else len(args)
                    args = args[:split_at] + ['--cookies', str(cookie_path)] + args[split_at:]
                return ctx._exec_managed_process(
                    args, directory, timeout, job_id,
                    cancel_check=cancel_check, track_progress=track_progress, log_name=log_name,
                )
        return ctx._exec_managed_process(
            args, directory, timeout, job_id,
            cancel_check=cancel_check, track_progress=track_progress, log_name=log_name,
        )

    def _exec_managed_process(args, directory, timeout, job_id, *, cancel_check=None, track_progress=True, log_name='process.log'):
        """Execute an extractor or ffmpeg subprocess/worker with bounded logs and progress tracking."""
        logfile = directory / log_name
        worker_py = _resolve_worker_python()
        persistent = bool(worker_py) and bool(args) and args[0] == ctx.YTDLP
        primary_persistent = persistent and ctx.extractor_lock.acquire(blocking=False)
        poll_wait = 0.05 if cancel_check else 0.08
        ephemeral_run = any(
            Path(str(arg)).name.startswith('.cookies') and Path(str(arg)).name.endswith('.txt')
            for arg in args
        )
        dump_json_run = '--dump-single-json' in args
        sensitive_log = bool(ephemeral_run or dump_json_run)
        capture_in_memory = bool(persistent and dump_json_run)
        captured_output = None
        captured_overflow = False
        should_retire = False
        proc = None
        returncode = None
        retire = False
        primary_gen = None
        try:
            out = None
            try:
                if not capture_in_memory:
                    out = logfile.open('wb')
                    if sensitive_log and os.name != 'nt':
                        try:
                            os.chmod(logfile, 0o600)
                        except OSError:
                            pass
                try:
                    proc = _spawn_process(
                        args, directory, logfile, out, persistent, primary_persistent,
                        capture_output=capture_in_memory,
                    )
                    if primary_persistent and proc is not None:
                        primary_gen = getattr(proc, '_akis_gen', None)
                    start = time.monotonic()
                    security_check = 0
                    quota_check = start + 2.0
                    disk_check = 0
                    progress_check = 0
                    last_log_size = -1
                    try:
                        while True:
                            with ctx.lock:
                                job = ctx.jobs.get(job_id)
                                cancel_req = bool(not job or job.get('cancel_requested'))
                                job_status = job.get('status') if job else None
                            if cancel_req or (cancel_check and cancel_check()):
                                raise ctx.Cancelled()
                            now_sec = time.monotonic()
                            if now_sec >= security_check:
                                with ctx.lock:
                                    job_cur = ctx.jobs.get(job_id)
                                    if not job_cur:
                                        raise ctx.Cancelled()
                                    job_snap = dict(job_cur)
                                ctx.check_job_access(job_snap)
                                if now_sec >= quota_check:
                                    with ctx.lock:
                                        job_cur = ctx.jobs.get(job_id)
                                        if not job_cur:
                                            raise ctx.Cancelled()
                                        disk_limit = ctx.member_disk_limit(job_cur['owner'])
                                        if disk_limit is not None and ctx.owner_bytes(job_cur['owner']) > disk_limit:
                                            raise ValueError('Dosya kotan doldu. Daha düşük kaliteyle yeniden dene.')
                                    quota_check = now_sec + 3.0
                                if directory.name == 'preview' and _dir_size_bytes(directory, '*') > 10 * 1024 * 1024:
                                    raise ValueError('Ses örneği için kaynak dosya çok büyük.')
                                security_check = now_sec + 3.0
                            if persistent and _stdout_ready(proc.stdout, 0.0):
                                reply = proc.stdout.readline()
                                if not reply:
                                    raise ValueError('İndirici yeniden başlatılıyor. Bağlantıyı tekrar gönder.')
                                response = json.loads(reply)
                                returncode = response['returncode']
                                retire = response.get('retire', False) or ephemeral_run
                                if 'output' in response:
                                    captured_output = response.get('output')
                                captured_overflow = bool(response.get('overflow'))
                                break
                            if proc.poll() is not None:
                                if persistent:
                                    raise ValueError('İndirici yeniden başlatılıyor. Bağlantıyı tekrar gönder.')
                                returncode = proc.returncode
                                break
                            if time.monotonic() - start > timeout:
                                raise ctx.TransientError('Bağlantı zaman aşımına uğradı. Yeniden deneyebilirsin.')
                            now = time.monotonic()
                            if now >= disk_check:
                                job_file_cap = ctx.MAX_BYTES
                                if job_id and callable(getattr(ctx, 'owner_max_file_bytes', None)):
                                    with ctx.lock:
                                        job_owner = (ctx.jobs.get(job_id) or {}).get('owner')
                                    if job_owner:
                                        job_file_cap = ctx.owner_max_file_bytes(job_owner)
                                if _dir_size_bytes(directory) > 2 * job_file_cap + 32 * 1024 * 1024:
                                    cap_gb = max(1, round(job_file_cap / (1024 ** 3)))
                                    raise ValueError(f'Video {cap_gb} GB sınırını aşıyor. Daha düşük kalite seç.')
                                if not capture_in_memory and logfile.is_file() and logfile.stat().st_size > 8 * 1024 * 1024:
                                    raise ValueError('Platform beklenmeyen bir yanıt verdi. Daha sonra tekrar dene.')
                                disk_check = now + 0.5
                            if not capture_in_memory:
                                log_size = logfile.stat().st_size if (now >= progress_check and logfile.is_file()) else last_log_size
                                if track_progress and job_status == 'downloading' and now >= progress_check and log_size != last_log_size:
                                    with logfile.open('rb') as stream:
                                        stream.seek(max(0, log_size - 3000))
                                        tail = stream.read().decode('utf-8', 'replace')
                                    with ctx.lock:
                                        job_cur = ctx.jobs.get(job_id)
                                        if job_cur:
                                            prev_prog = (
                                                job_cur.get('progress'),
                                                job_cur.get('phase'),
                                                job_cur.get('speed'),
                                                job_cur.get('eta'),
                                            )
                                            update_progress(job_cur, tail)
                                            observe_process_phase(job_cur, now)
                                            cur_prog = (
                                                job_cur.get('progress'),
                                                job_cur.get('phase'),
                                                job_cur.get('speed'),
                                                job_cur.get('eta'),
                                            )
                                            if cur_prog != prev_prog:
                                                if hasattr(ctx, 'job_seq'):
                                                    ctx.job_seq += 1
                                                ctx.job_cv.notify_all()
                                if now >= progress_check:
                                    last_log_size = log_size
                                    progress_check = now + 0.3
                            if persistent:
                                if _stdout_ready(proc.stdout, poll_wait) is None:
                                    ctx.time.sleep(poll_wait)
                            else:
                                try:
                                    proc.wait(timeout=poll_wait)
                                except subprocess.TimeoutExpired:
                                    pass
                                except TypeError:
                                    ctx.time.sleep(poll_wait)
                    finally:
                        if track_progress:
                            with ctx.lock:
                                job_cur = ctx.jobs.get(job_id)
                                if job_cur:
                                    observe_process_phase(job_cur, time.monotonic(), finished=True)
                        with ctx._extractor_pool_lock:
                            cur_gen = getattr(ctx, '_extractor_gen', 0)
                            retire_flag = bool(getattr(ctx, '_retire_primary_extractor', False))
                            gen_mismatch = (
                                primary_persistent
                                and primary_gen is not None
                                and primary_gen != cur_gen
                            )
                            should_retire = retire or ephemeral_run or (primary_persistent and (retire_flag or gen_mismatch))
                            if primary_persistent and should_retire:
                                ctx._retire_primary_extractor = False
                        _cleanup_process(proc, persistent, primary_persistent, returncode, should_retire)
                finally:
                    if primary_persistent:
                        ctx.extractor_lock.release()
                        _retire_stale_primary_after_release()
                        if should_retire:
                            threading.Thread(target=ctx.warm_extractor, daemon=True).start()
            finally:
                if out is not None:
                    out.close()
            if captured_overflow:
                raise ValueError('Platform beklenmeyen bir yanıt verdi. Daha sonra tekrar dene.')
            if captured_output is not None:
                text = captured_output
            elif logfile.is_file():
                if logfile.stat().st_size > 16 * 1024 * 1024:
                    raise ValueError('Platform beklenmeyen bir yanıt verdi. Daha sonra tekrar dene.')
                text = logfile.read_text(errors='replace')
            else:
                text = ''
        finally:
            if sensitive_log:
                try:
                    logfile.unlink(missing_ok=True)
                except OSError:
                    pass
        if returncode:
            details = next((line for line in reversed(text.splitlines()) if 'ERROR:' in line), 'Downloader failed')
            ctx.app.logger.warning('Downloader: %s', re.sub(r'https?://\S+', '[URL]', details)[:600])
            error = classify_download_error(
                '\n'.join(line for line in text.splitlines() if 'ERROR:' in line or line.startswith('AKIS_ERROR ')) or text[-4000:]
            )
            low_text = text.lower()
            with ctx.lock:
                job_ref = ctx.jobs.get(job_id)
                if job_ref is None:
                    raise ctx.Cancelled()
                timings = job_ref.setdefault('timings', {})
                warp_rotations = int(timings.get('warp_rotations', 0) or 0)
            is_yt_error = ('[youtube]' in low_text or '[youtube:tab]' in low_text)
            non_ip_block = any(
                phrase in low_text
                for phrase in (
                    'claimed content', 'copyright', 'has been removed', 'was removed',
                    'has been deleted', 'was deleted', 'private video', 'video is private',
                    'members-only', 'join this channel', 'confirm your age', 'age-restricted',
                    'not available in your country', 'not available in your region',
                    'premiere', 'live event will begin',
                )
            )
            should_rotate = (
                not non_ip_block
                and (
                    error.code in ('platform_blocked', 'rate_limit')
                    or (error.code == 'login_required' and 'not a bot' in low_text)
                )
                and warp_rotations < 1
            )
            if track_progress and not ephemeral_run and is_yt_error and should_rotate:
                if '--load-info-json' not in args and rotate_youtube_proxy(directory, job_id):
                    with ctx.lock:
                        job_ref = ctx.jobs.get(job_id)
                        if job_ref is not None:
                            job_ref.setdefault('timings', {})['warp_rotations'] = warp_rotations + 1
                    raise ctx.TransientError(str(error), error.code)
            raise error
        return text

    def run_process(args, directory, timeout, job_id):
        return ctx._run_managed_process(args, directory, timeout, job_id)

    def _grant_nginx_access(directory, *files):
        """Grant nginx traversal on directory and read access on finished output files."""
        if not ctx.NGINX_ACCEL:
            return
        ctx.subprocess.run(['/usr/bin/setfacl', '-m', 'u:nginx:--x', str(directory)], check=True, timeout=10)
        if files:
            ctx.subprocess.run(['/usr/bin/setfacl', '-m', 'u:nginx:r--'] + [str(path) for path in files], check=True, timeout=10)

    def _photo_extract_command(url, require_binary=False):
        python = os.environ.get('PHOTO_EXTRACT_PYTHON', str(ctx.ROOT / 'photo-runtime/bin/python'))
        if require_binary and not Path(python).is_file():
            return None
        return [python, str(ctx.ROOT / 'photo_extract.py'), url]

    for name, value in dict(
        BAD_WARP_PREFIXES=BAD_WARP_PREFIXES,
        command=command,
        playlist_command=playlist_command,
        _start_extractor_proc=_start_extractor_proc,
        _kill_proc=_kill_proc,
        _acquire_secondary_extractor=_acquire_secondary_extractor,
        _release_secondary_extractor=_release_secondary_extractor,
        stop_extractor=stop_extractor,
        warm_extractor=warm_extractor,
        warp_exit_ip=warp_exit_ip,
        rotate_youtube_proxy=rotate_youtube_proxy,
        _spawn_process=_spawn_process,
        _cleanup_process=_cleanup_process,
        _run_managed_process=_run_managed_process,
        _exec_managed_process=_exec_managed_process,
        run_process=run_process,
        _grant_nginx_access=_grant_nginx_access,
        _photo_extract_command=_photo_extract_command,
    ).items():
        setattr(ctx, name, value)
