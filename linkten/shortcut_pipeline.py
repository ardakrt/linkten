"""Apple Shortcuts fast-path pipeline: instant menu, long-polling, and speculative prewarm."""
import json
import os
import re
import shutil
import threading
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit

from flask import g, request

from .ios_media import efg_duration, native_format, native_format_for_height
from .media import extension, output_options

SHORTCUT_WAIT_GLOBAL_MAX = 8
SHORTCUT_WAIT_MEMBER_MAX = 2


def probe_tiktok_video_redirect(ctx, job_id, url):
    """Resolve TikTok short link Location header (~150ms) to detect video vs photo posts early."""
    is_video = False
    is_photo = False
    try:
        ctx.validate_destination(url)
        opener = urllib.request.build_opener(ctx._NoRedirectHandler())
        req = urllib.request.Request(url, method='HEAD', headers={'User-Agent': 'Mozilla/5.0'})
        location = ''
        try:
            with opener.open(req, timeout=1.5) as resp:
                location = resp.headers.get('Location') or ''
        except urllib.error.HTTPError as exc:
            location = exc.headers.get('Location') or ''
        if '/video/' in location and '/photo/' not in location:
            is_video = True
        elif '/photo/' in location:
            is_photo = True
    except Exception:
        pass
    with ctx.lock:
        job = ctx.jobs.get(job_id)
        if job:
            job['_tiktok_probing'] = False
            if is_video and not job.get('_exact_menu'):
                job['_instant_menu'] = True
            elif is_photo:
                job['_tiktok_is_photo'] = True
        if hasattr(ctx, 'notify_job_waiters'):
            ctx.notify_job_waiters()
        else:
            if hasattr(ctx, 'job_seq'):
                ctx.job_seq += 1
            ctx.job_cv.notify_all()


def setup_instant_menu(ctx, job):
    """Enable 0ms Shortcut quality prompt for guaranteed short-form video URLs while inspect runs.

    YouTube intentionally waits for real metadata so users see actual 1440p/4K resolutions,
    'Anında' native H.264 hints, the video title, and upfront 2 GB size feedback.
    """
    if not ctx.worker_thread.is_alive() or os.environ.get('AKIS_INSTANT_MENU', '1') != '1':
        return
    if job.get('_exact_menu'):
        return
    platform = job.get('platform')
    u = urlsplit(job.get('url', ''))
    path = u.path.rstrip('/')
    host = (u.hostname or '').lower()
    if platform == 'Instagram' and path.startswith(('/reel/', '/reels/', '/tv/')):
        job['_instant_menu'] = True
    elif platform == 'X' and re.search(r'/video/\d+$', path):
        job['_instant_menu'] = True
    elif platform == 'Facebook' and (host == 'fb.watch' or path.startswith(('/watch', '/reel/', '/share/v/')) or '/videos/' in path):
        job['_instant_menu'] = True
    elif platform == 'TikTok':
        if '/video/' in path:
            job['_instant_menu'] = True
        elif host in ('vm.tiktok.com', 'vt.tiktok.com') or path.startswith('/t/'):
            job['_tiktok_probing'] = True
            threading.Thread(
                target=ctx._probe_tiktok_video_redirect, args=(job['id'], job['url']), daemon=True,
            ).start()


def wait_for_shortcut_job(ctx, job_id, timeout=None):
    """Hold active Shortcut status polls briefly so state transitions return with zero delay."""
    if request.args.get('wait') == '0' or not ctx.worker_thread.is_alive():
        return
    wait_s = ctx.SHORTCUT_POLL_WAIT if timeout is None else float(timeout)
    if wait_s <= 0:
        return
    global_max = max(1, int(getattr(ctx, 'SHORTCUT_WAIT_GLOBAL_MAX', SHORTCUT_WAIT_GLOBAL_MAX)))
    member_max = max(1, int(getattr(ctx, 'SHORTCUT_WAIT_MEMBER_MAX', SHORTCUT_WAIT_MEMBER_MAX)))
    deadline = time.monotonic() + wait_s
    with ctx.lock:
        job = ctx.owned_job(job_id)
        if not job or ctx.job_expired(job):
            return
        if job.get('status') not in ctx.ACTIVE:
            return
        if (job.get('_instant_menu') and not job.get('_deferred_choice')
                and not job.get('auto_prepare')
                and job.get('status') in ('queued', 'inspecting')):
            return
        waiters = getattr(ctx, '_shortcut_waiters', None)
        if waiters is None:
            waiters = {}
            ctx._shortcut_waiters = waiters
        user = getattr(g, 'video_user', None)
        member_key = (user.get('id') if isinstance(user, dict) and user.get('id') else None) or str(job.get('owner') or '')
        total_waiters = sum(waiters.values())
        member_waiters = waiters.get(member_key, 0)
        if total_waiters >= global_max or member_waiters >= member_max:
            return
        waiters[member_key] = member_waiters + 1
        try:
            while True:
                job = ctx.owned_job(job_id)
                if not job or ctx.job_expired(job):
                    return
                if job.get('status') not in ctx.ACTIVE:
                    return
                if (job.get('_instant_menu') and not job.get('_deferred_choice')
                        and not job.get('auto_prepare')
                        and job.get('status') in ('queued', 'inspecting')):
                    return
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return
                ctx.job_cv.wait(remaining)
        finally:
            left = waiters.get(member_key, 0) - 1
            if left <= 0:
                waiters.pop(member_key, None)
            else:
                waiters[member_key] = left


def prewarm_active(ctx):
    """Start speculative preparation on primary executor (AWS remote worker when enabled, else Oracle)."""
    if getattr(ctx, 'IS_REMOTE_WORKER', False):
        return (
            int(getattr(ctx, 'PREWARM_MAX_SECONDS', 0) or 0) > 0
            and int(getattr(ctx, 'PREWARM_MAX_BYTES', 0) or 0) > 0
            and ctx.worker_thread.is_alive()
        )
    rw = getattr(ctx, 'remote_worker', None)
    if rw is not None and rw.enabled():
        return False
    return ctx.worker_thread.is_alive()


def cancel_prewarm(ctx, job_id, wait=False):
    """Signal any speculative pre-preparation for job_id to abort."""
    with ctx.lock:
        entry = ctx._prewarms.pop(job_id, None)
    if entry:
        entry['cancel'].set()
        if wait:
            entry['done'].wait(timeout=2.0)


def prewarm_matches(job, entry, source_info):
    if job.get('watermark'):
        return False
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


def run_prewarm(ctx, job_id, directory, entry):
    """Speculatively transfer and normalize best quality into an isolated folder during menu selection."""
    prewarm_dir = directory / '_prewarm'

    def cancelled():
        current = ctx.jobs.get(job_id)
        return entry['cancel'].is_set() or not current or bool(current.get('cancel_requested'))

    try:
        if cancelled():
            return
        prewarm_dir.mkdir(exist_ok=True)
        started = time.monotonic()
        args = ctx.command(entry['url'])
        options = output_options(prewarm_dir, 'best', 'video', ctx.DOWNLOAD_RATE, entry['platform'], raw_height=True)
        if entry['preferred']:
            if entry['platform'] == 'TikTok':
                source_json = directory / 'source.info.json'
                source_info = json.loads(source_json.read_text(encoding='utf-8')) if source_json.is_file() else {}
                options[options.index('-f') + 1] = ctx._tiktok_format_selector(source_info, entry['preferred'], 'best', '-0')
            else:
                options[options.index('-f') + 1] = entry['preferred'] + '/bv*+ba/b'
        source = ['--load-info-json', str(directory / 'source.info.json')]
        ctx._run_managed_process(
            args[:-2] + options + source, prewarm_dir, 120, job_id,
            cancel_check=cancelled, track_progress=False,
        )
        entry['transfer_merge'] = round(time.monotonic() - started, 3)
        target = prewarm_dir / 'video.mp4'
        if not target.is_file() or not target.stat().st_size or cancelled():
            raise ctx.Cancelled()
        prep_started = time.monotonic()
        entry['transcoded'] = ctx.prepare_photos(
            target,
            ctx.FFMPEG,
            lambda cmd: ctx._run_managed_process(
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
            if job_id not in ctx.jobs:
                shutil.rmtree(directory, ignore_errors=True)
        entry['done'].set()


def maybe_prewarm(ctx, job, job_id, directory, source_info):
    """Overlap short iOS Shortcut best-quality preparation with user quality menu selection."""
    if not ctx._prewarm_active() or os.environ.get('AKIS_PREWARM', '1') != '1':
        return
    if job.get('_no_reuse') or job_id in ctx._ephemeral_cookies:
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
    if sum(f.get('filesize') or 0 for f in selected) > ctx.MAX_BYTES:
        return
    known_bytes = sum(f.get('filesize') or f.get('filesize_approx') or 0 for f in selected)
    est_bytes = int(sum((f.get('tbr') or 0) * 125 for f in selected) * duration)
    best_bytes = job.get('best_source_bytes') or known_bytes or est_bytes
    if not (0 < duration <= ctx.PREWARM_MAX_SECONDS and 0 < best_bytes <= ctx.PREWARM_MAX_BYTES):
        return
    entry = dict(
        cancel=threading.Event(),
        done=threading.Event(),
        file=None,
        transcoded=False,
        preferred=preferred,
        max_height=job.get('max_height'),
        url=ctx._resolve_job_url(job),
        platform=job.get('platform'),
        transfer_merge=0.0,
        iphone_prepare=0.0,
    )
    with ctx.lock:
        if job.get('status') != 'ready' or job.get('cancel_requested'):
            return
        if ctx.work.qsize() > 0 or any(not existing['done'].is_set() for existing in ctx._prewarms.values()):
            return
        ctx._prewarms[job_id] = entry
    threading.Thread(target=ctx._run_prewarm, args=(job_id, directory, entry), daemon=True).start()


def try_adopt_prewarm(ctx, job, job_id, directory):
    """Attach to a matching pre-warm result or abort a mismatched prewarm cleanly."""
    with ctx.lock:
        entry = ctx._prewarms.pop(job_id, None)
    if not entry:
        return False
    metadata = directory / 'source.info.json'
    source_info = json.loads(metadata.read_text(encoding='utf-8')) if metadata.is_file() else {}
    if not prewarm_matches(job, entry, source_info):
        entry['cancel'].set()
        entry['done'].wait(timeout=2.0)
        shutil.rmtree(directory / '_prewarm', ignore_errors=True)
        return False
    while not entry['done'].wait(0.1):
        with ctx.lock:
            ctx.check_job_access(job)
            if entry['transfer_merge'] and job.get('phase') != 'iphone':
                job.update(phase='iphone', progress=98, speed=None, eta=None)
    with ctx.lock:
        ctx.check_job_access(job)
    prewarm_file = entry.get('file')
    if prewarm_file and prewarm_file.is_file() and prewarm_file.stat().st_size > 0:
        prewarm_file.replace(directory / ('video.' + extension(job)))
        shutil.rmtree(directory / '_prewarm', ignore_errors=True)
        with ctx.lock:
            timings = job.setdefault('timings', {})
            timings['transfer_merge'] = entry['transfer_merge']
            timings['iphone_prepare'] = entry['iphone_prepare']
            timings['prewarm_hit'] = True
            job['iphone_transcoded'] = entry['transcoded']
        return True
    shutil.rmtree(directory / '_prewarm', ignore_errors=True)
    return False
