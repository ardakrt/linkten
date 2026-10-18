"""Reuse only the current member's verified files; never extend source deadlines."""
import os
import shutil
import time


def candidates(job, jobs):
    key = job.get('_cache_key')
    if not key:
        return []
    return [other for other in jobs.values() if other['id'] != job['id']
            and other['owner'] == job['owner'] and other.get('_cache_key') == key
            and not other.get('cancel_requested') and not other.get('dismiss_requested')]


def reuse_metadata(job, jobs, data, expired):
    for other in candidates(job, jobs):
        source = data / other['id'] / 'source.info.json'
        if other['status'] not in ('ready', 'complete') or expired(other):
            continue
        try:
            if not source.is_file() or not 0 <= time.time() - source.stat().st_mtime < 300:
                continue
            target = data / job['id'] / 'source.info.json'
            shutil.copy2(source, target)
            target.chmod(0o600)
            return target.read_text(encoding='utf-8')
        except FileNotFoundError:
            continue
    return None


def reuse_output(job, jobs, data, expired, extension, ttl):
    for other in candidates(job, jobs):
        if other['status'] != 'complete' or other.get('media_type', 'video') != 'video' or expired(other):
            continue
        if any(job.get(field, default) != other.get(field, default) for field, default in
               [('quality', None), ('mode', 'video'), ('ios_compatible', False),
                ('clip_start', None), ('clip_end', None)]):
            continue
        source = data / other['id'] / ('video.' + extension(other))
        target = data / job['id'] / ('video.' + extension(job))
        try:
            if not source.is_file() or source.stat().st_size <= 0:
                continue
            os.link(source, target)
            return dict(size=target.stat().st_size,
                        _expires_at=other.get('_expires_at', other['updated'] + ttl))
        except OSError:
            continue
    return None
