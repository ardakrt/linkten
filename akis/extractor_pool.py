"""yt-dlp command construction, persistent extractor worker pool, and WARP proxy rotation."""

from pathlib import Path
from urllib.parse import urlsplit


def build_command(ctx, url, *, playlist_items='1', cookies_file=None, skip_site_cookies=False):
    """Construct bounded yt-dlp CLI arguments for a validated platform URL."""
    args = [
        ctx.YTDLP, '--ignore-config', '--no-playlist', '--no-warnings',
        '--use-extractors', 'youtube.*,twitter.*,tiktok.*,vm.tiktok,instagram.*,facebook.*,end',
        '--socket-timeout', '20', '--retries', '2', '--fragment-retries', '2',
        '--js-runtimes', 'deno:' + ctx.DENO, '--ffmpeg-location', ctx.FFMPEG,
        '--max-filesize', str(ctx.MAX_BYTES), '--match-filter', '!is_live & duration <=? 1800',
        '--', url,
    ]
    host = (urlsplit(url).hostname or '').lower()
    # A status can include both its own and a quoted video's media. Keep one
    # entry even during a fresh download, without breaking card-only videos.
    if host in ('x.com', 'www.x.com', 'twitter.com', 'www.twitter.com', 'mobile.twitter.com'):
        args = args[:-2] + ['--playlist-items', str(playlist_items)] + args[-2:]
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


def start_extractor_proc(ctx):
    """Spawn a persistent yt-dlp worker subprocess."""
    return ctx.subprocess.Popen(
        [ctx.YTDLP_WORKER_PYTHON, '-u', str(ctx.ROOT / 'extractor_worker.py')],
        stdin=ctx.subprocess.PIPE, stdout=ctx.subprocess.PIPE, stderr=ctx.subprocess.DEVNULL,
        start_new_session=True,
    )


def kill_proc(ctx, proc, close_pipes=True):
    """Force-terminate a subprocess group and close its pipes."""
    if proc is None:
        return
    try:
        ctx.os.killpg(proc.pid, ctx.signal.SIGKILL)
    except ProcessLookupError:
        pass
    proc.wait()
    if close_pipes:
        for stream in (proc.stdin, proc.stdout):
            if stream:
                stream.close()


def acquire_secondary_extractor(ctx):
    """Pop a live pooled extractor worker or start a fresh one."""
    with ctx._extractor_pool_lock:
        while ctx._extractor_pool:
            proc = ctx._extractor_pool.pop()
            if proc.poll() is None:
                return proc
            for stream in (proc.stdin, proc.stdout):
                if stream:
                    stream.close()
    return ctx._start_extractor_proc()


def release_secondary_extractor(ctx, proc, retire):
    """Return a healthy extractor worker to the pool or kill it on retirement."""
    if not retire and proc.poll() is None:
        with ctx._extractor_pool_lock:
            if len(ctx._extractor_pool) < ctx.EXTRACTOR_POOL_SIZE - 1:
                ctx._extractor_pool.append(proc)
                return
    kill_proc(ctx, proc, close_pipes=True)


def stop_extractor(ctx):
    """Terminate the primary and all pooled secondary extractor workers."""
    if ctx.extractor_worker is not None:
        kill_proc(ctx, ctx.extractor_worker, close_pipes=True)
        ctx.extractor_worker = None
    with ctx._extractor_pool_lock:
        pooled = list(ctx._extractor_pool)
        ctx._extractor_pool.clear()
    for proc in pooled:
        kill_proc(ctx, proc, close_pipes=True)


def warm_extractor(ctx):
    """Pre-warm the primary persistent extractor worker when configured."""
    if not ctx.YTDLP_WORKER_PYTHON or not Path(ctx.YTDLP_WORKER_PYTHON).is_file():
        return
    if not ctx.extractor_lock.acquire(blocking=False):
        return
    try:
        if ctx.extractor_worker is None or ctx.extractor_worker.poll() is not None:
            ctx.stop_extractor()
            ctx.extractor_worker = ctx._start_extractor_proc()
    finally:
        ctx.extractor_lock.release()


def warp_exit_ip(ctx, proxy_host, proxy_port):
    """Query Cloudflare trace through the local SOCKS proxy to read exit IP."""
    try:
        result = ctx.subprocess.run(
            ['/usr/bin/curl', '-s', '--max-time', '4', '--proxy', f'socks5h://{proxy_host}:{proxy_port}',
             'https://www.cloudflare.com/cdn-cgi/trace'],
            capture_output=True, text=True, timeout=6, check=False,
        )
    except (OSError, ctx.subprocess.SubprocessError):
        return ''
    if result.returncode != 0:
        return ''
    return next((line.split('=', 1)[1].strip() for line in result.stdout.splitlines() if line.startswith('ip=')), '')


def rotate_youtube_proxy(ctx, directory=None, job_id=None):
    """Reconnect local WARP client to rotate exit IP on YouTube anti-bot rejections."""
    u = urlsplit(ctx.YOUTUBE_PROXY)
    if u.hostname not in ('127.0.0.1', 'localhost', '::1') or not u.port or not Path(ctx.WARP_CLI).is_file():
        return False
    ctx.stop_extractor()
    if directory is not None:
        (directory / 'source.info.json').unlink(missing_ok=True)
    previous_ip = ctx.warp_exit_ip(u.hostname, u.port)
    connected = False
    chosen_ip = ''
    for _ in range(4):
        if job_id and ctx.jobs.get(job_id, {}).get('cancel_requested'):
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
        except (OSError, ctx.subprocess.SubprocessError):
            continue
        if not connected:
            continue
        ctx.time.sleep(0.4)
        current_ip = ctx.warp_exit_ip(u.hostname, u.port)
        chosen_ip = current_ip or chosen_ip
        if current_ip and current_ip != previous_ip and not current_ip.startswith(ctx.BAD_WARP_PREFIXES):
            break
    if connected:
        ctx.app.logger.warning('WARP rotated for YouTube (%s -> %s)', previous_ip or 'unknown', chosen_ip or 'connected')
    return connected
