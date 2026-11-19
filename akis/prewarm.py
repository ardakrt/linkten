"""Speculative iOS best-quality pre-preparation during Shortcuts quality selection."""

import json
import os
import shutil
import threading

from akis.ios_media import efg_duration, native_format, native_format_for_height
from akis.media import extension, output_options


def cancel_prewarm(ctx, job_id, wait=False):
    """Signal any speculative pre-preparation for job_id to abort."""
    with ctx.lock:
        entry = ctx._prewarms.pop(job_id, None)
    if entry:
        entry['cancel'].set()
        if wait:
            entry['done'].wait(timeout=2.0)


def prewarm_matches(job, entry, source_info):
    """Return True when a user's selected download parameters match the prewarmed output."""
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
        started = ctx.time.monotonic()
        args = ctx.command(entry['url'])
        options = output_options(prewarm_dir, 'best', 'video', ctx.DOWNLOAD_RATE, entry['platform'])
        if entry['preferred']:
            options[options.index('-f') + 1] = entry['preferred'] + '/bv*+ba/b'
        source = ['--load-info-json', str(directory / 'source.info.json')]
        ctx._run_managed_process(
            args[:-2] + options + source, prewarm_dir, 120, job_id,
            cancel_check=cancelled, track_progress=False,
        )
        entry['transfer_merge'] = round(ctx.time.monotonic() - started, 3)
        target = prewarm_dir / 'video.mp4'
        if not target.is_file() or not target.stat().st_size or cancelled():
            raise ctx.Cancelled()
        prep_started = ctx.time.monotonic()
        entry['transcoded'] = ctx.prepare_photos(
            target,
            ctx.FFMPEG,
            lambda cmd: ctx._run_managed_process(
                cmd, prewarm_dir, 180, job_id,
                cancel_check=cancelled, track_progress=False,
            ),
            platform=entry['platform'],
        )
        entry['iphone_prepare'] = round(ctx.time.monotonic() - prep_started, 3)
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
        ctx.check_job_access(job)
        if entry['transfer_merge'] and job.get('phase') != 'iphone':
            with ctx.lock:
                job.update(phase='iphone', progress=98, speed=None, eta=None)
    ctx.check_job_access(job)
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
