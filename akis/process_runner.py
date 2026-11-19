"""Managed subprocess and persistent extractor worker execution for Akış."""

import json
import re
import select
import threading
from pathlib import Path

from akis.download_errors import classify_download_error


def _spawn_process(ctx, args, directory, logfile, out, persistent, primary_persistent):
    """Start or reuse a persistent extractor worker or spawn a direct subprocess."""
    if not persistent:
        return ctx.subprocess.Popen(
            args, stdout=out, stderr=ctx.subprocess.STDOUT,
            cwd=directory, start_new_session=True,
        )
    if primary_persistent:
        if ctx.extractor_worker is None or ctx.extractor_worker.poll() is not None:
            if ctx.extractor_worker is not None:
                ctx._kill_proc(ctx.extractor_worker, close_pipes=True)
                ctx.extractor_worker = None
            ctx.extractor_worker = ctx._start_extractor_proc()
        proc = ctx.extractor_worker
    else:
        proc = ctx._acquire_secondary_extractor()
    ephemeral = any(Path(str(arg)).name == '.cookies.txt' for arg in args)
    proc.stdin.write((json.dumps(dict(args=args[1:], log=str(logfile), ephemeral=ephemeral)) + '\n').encode())
    proc.stdin.flush()
    return proc


def _cleanup_process(ctx, proc, persistent, primary_persistent, returncode, retire):
    """Stop or detach the subprocess/worker after completion, timeout, or cancellation."""
    if persistent and primary_persistent:
        if returncode is None or retire:
            ctx.stop_extractor()
        return
    if persistent:
        ctx._release_secondary_extractor(proc, retire or returncode is None)
        return
    ctx._kill_proc(proc, close_pipes=False)


def run_managed_process(ctx, args, directory, timeout, job_id, *, cancel_check=None, track_progress=True):
    """Run an extractor or ffmpeg child with cancellation, size caps, and optional progress updates."""
    if args and args[0] == ctx.YTDLP and '--cookies' not in args:
        with ctx.with_ephemeral_cookie_file(job_id, directory) as cookie_path:
            if cookie_path:
                split_at = args.index('--') if '--' in args else len(args)
                args = args[:split_at] + ['--cookies', str(cookie_path)] + args[split_at:]
            return ctx._exec_managed_process(
                args, directory, timeout, job_id,
                cancel_check=cancel_check, track_progress=track_progress,
            )
    return ctx._exec_managed_process(
        args, directory, timeout, job_id,
        cancel_check=cancel_check, track_progress=track_progress,
    )


def exec_managed_process(ctx, args, directory, timeout, job_id, *, cancel_check=None, track_progress=True):
    """Execute an extractor or ffmpeg subprocess/worker with bounded logs and progress tracking."""
    logfile = directory / 'process.log'
    persistent = bool(ctx.YTDLP_WORKER_PYTHON) and args[0] == ctx.YTDLP
    primary_persistent = persistent and ctx.extractor_lock.acquire(blocking=False)
    poll_wait = 0.05 if cancel_check else 0.1
    ephemeral_run = any(Path(str(arg)).name == '.cookies.txt' for arg in args)
    with logfile.open('wb') as out:
        try:
            proc = _spawn_process(ctx, args, directory, logfile, out, persistent, primary_persistent)
            returncode = None
            retire = False
            start = ctx.time.monotonic()
            security_check = 0
            disk_check = 0
            progress_check = 0
            last_log_size = -1
            try:
                while True:
                    job = ctx.jobs.get(job_id)
                    if not job or job.get('cancel_requested') or (cancel_check and cancel_check()):
                        raise ctx.Cancelled()
                    if ctx.time.monotonic() >= security_check:
                        ctx.check_job_access(job)
                        with ctx.lock:
                            if ctx.owner_bytes(job['owner']) > ctx.MEMBER_DISK_BYTES:
                                raise ValueError('Dosya kotan doldu. Daha düşük kaliteyle yeniden dene.')
                        if directory.name == 'preview' and sum(p.stat().st_size for p in directory.glob('*') if p.is_file()) > 10 * 1024 * 1024:
                            raise ValueError('Ses örneği için kaynak dosya çok büyük.')
                        security_check = ctx.time.monotonic() + 3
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
                    if ctx.time.monotonic() - start > timeout:
                        raise ctx.TransientError('Bağlantı zaman aşımına uğradı. Yeniden deneyebilirsin.')
                    now = ctx.time.monotonic()
                    if now >= disk_check:
                        if sum(p.stat().st_size for p in directory.iterdir() if p.is_file()) > 2 * ctx.MAX_BYTES + 32 * 1024 * 1024:
                            raise ValueError('Video 2 GB sınırını aşıyor. Daha düşük kalite seç.')
                        if logfile.stat().st_size > 8 * 1024 * 1024:
                            raise ValueError('Platform beklenmeyen bir yanıt verdi. Daha sonra tekrar dene.')
                        disk_check = now + 0.5
                    log_size = logfile.stat().st_size if now >= progress_check else last_log_size
                    if track_progress and job['status'] == 'downloading' and now >= progress_check and log_size != last_log_size:
                        with logfile.open('rb') as stream:
                            stream.seek(max(0, log_size - 3000))
                            tail = stream.read().decode('utf-8', 'replace')
                        with ctx.lock:
                            ctx.update_progress(job, tail)
                    if now >= progress_check:
                        last_log_size = log_size
                        progress_check = now + 0.3
                    if persistent:
                        try:
                            select.select([proc.stdout], [], [], poll_wait)
                        except (OSError, ValueError, TypeError):
                            ctx.time.sleep(poll_wait)
                    else:
                        ctx.time.sleep(poll_wait)
            finally:
                _cleanup_process(ctx, proc, persistent, primary_persistent, returncode, retire or ephemeral_run)
        finally:
            if primary_persistent:
                ctx.extractor_lock.release()
                if retire or ephemeral_run:
                    threading.Thread(target=ctx.warm_extractor, daemon=True).start()
    text = logfile.read_text(errors='replace')
    if returncode:
        details = next((line for line in reversed(text.splitlines()) if 'ERROR:' in line), 'Downloader failed')
        ctx.app.logger.warning('Downloader: %s', re.sub(r'https?://\S+', '[URL]', details)[:600])
        error = classify_download_error('\n'.join(line for line in text.splitlines() if 'ERROR:' in line or line.startswith('AKIS_ERROR ')) or text[-4000:])
        if track_progress and not ephemeral_run and '[youtube]' in text.lower() and error.code in ('platform_blocked', 'login_required', 'rate_limit'):
            if '--load-info-json' not in args and ctx.rotate_youtube_proxy(directory, job_id):
                ctx.jobs[job_id]['timings']['warp_rotations'] = ctx.jobs[job_id]['timings'].get('warp_rotations', 0) + 1
                raise ctx.TransientError(str(error), error.code)
        raise error
    return text


def grant_nginx_access(ctx, directory, *files):
    """Grant nginx traversal on directory and read access on finished output files."""
    if not ctx.NGINX_ACCEL:
        return
    ctx.subprocess.run(['/usr/bin/setfacl', '-m', 'u:nginx:--x', str(directory)], check=True, timeout=10)
    if files:
        ctx.subprocess.run(['/usr/bin/setfacl', '-m', 'u:nginx:r--'] + [str(path) for path in files], check=True, timeout=10)
