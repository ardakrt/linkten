"""Reuse only the current member's verified files; never extend source deadlines."""
import copy
import os
import shutil
import time


def candidates(job, jobs):
    key = job.get('_cache_key')
    if not key or job.get('_no_reuse'):
        return []
    return [other for other in jobs.values() if other['id'] != job['id']
            and other['owner'] == job['owner'] and other.get('_cache_key') == key
            and not other.get('_no_reuse')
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
            entries_src = data / other['id'] / 'source-entries.json'
            if entries_src.is_file():
                entries_dst = data / job['id'] / 'source-entries.json'
                shutil.copy2(entries_src, entries_dst)
                entries_dst.chmod(0o600)
            return target.read_text(encoding='utf-8')
        except FileNotFoundError:
            continue
    return None


def _safe_sub_name(value):
    return (
        isinstance(value, str)
        and value.startswith('subtitle.')
        and '/' not in value
        and '\\' not in value
        and '..' not in value
    )


def reuse_output(job, jobs, data, expired, extension, ttl, *, oci_downloads=None):
    for other in candidates(job, jobs):
        if other['status'] != 'complete' or other.get('media_type', 'video') != 'video' or expired(other):
            continue
        if any(job.get(field, default) != other.get(field, default) for field, default in
               [('quality', None), ('mode', 'video'), ('ios_compatible', False), ('watermark', False),
                ('select_quality', False),
                ('clip_start', None), ('clip_end', None), ('subtitle_lang', None), ('subtitle_mode', 'none'),
                ('sponsorblock', False), ('audio_format', 'mp3'), ('loudnorm', False), ('embed_cover', False),
                ('mute_audio', False), ('clip_format', 'mp4'), ('audio_lang', None),
                ('selected_video', 1)]):
            continue
        source = data / other['id'] / ('video.' + extension(other))
        target = data / job['id'] / ('video.' + extension(job))
        needs_sub = (job.get('subtitle_mode') or 'none') in ('srt', 'vtt')
        sub_name = other.get('subtitle_file')
        sub_src = (data / other['id'] / sub_name) if _safe_sub_name(sub_name) else None
        sub_dst = (data / job['id'] / sub_name) if _safe_sub_name(sub_name) else None
        oci_source_id = other.get('_oci_source_job_id') or other['id']
        has_oci_object = bool(
            other.get('_oci_ready')
            or (oci_downloads is not None and hasattr(oci_downloads, 'has_object') and oci_downloads.has_object(oci_source_id))
        )
        linked_paths = []
        try:
            if source.is_file() and source.stat().st_size > 0:
                if needs_sub and (sub_src is None or not sub_src.is_file()):
                    continue
                os.link(source, target)
                linked_paths.append(target)
                result = dict(size=target.stat().st_size,
                              _expires_at=other.get('_expires_at', other['updated'] + ttl))
                if has_oci_object:
                    result['_oci_ready'] = True
                    result['_oci_source_job_id'] = oci_source_id
                    if oci_downloads is not None and hasattr(oci_downloads, 'register_ref'):
                        oci_downloads.register_ref(job['id'], oci_source_id)
                if sub_src is not None and sub_src.is_file() and sub_dst is not None:
                    os.link(sub_src, sub_dst)
                    linked_paths.append(sub_dst)
                    result['subtitle_file'] = sub_name
                if job.get('platform') == 'Spotify':
                    result['spotify_source'] = other.get('spotify_source')
                for sb_key in ('sponsorblock_segments', 'sponsorblock_removed_seconds'):
                    if other.get(sb_key) is not None:
                        result[sb_key] = other[sb_key]
                return result
            if has_oci_object and isinstance(other.get('size'), int) and other['size'] > 0:
                if needs_sub and (sub_src is None or not sub_src.is_file()):
                    continue
                result = dict(
                    size=other['size'],
                    _expires_at=other.get('_expires_at', other['updated'] + ttl),
                    _oci_ready=True,
                    _oci_source_job_id=oci_source_id,
                )
                if oci_downloads is not None and hasattr(oci_downloads, 'register_ref'):
                    oci_downloads.register_ref(job['id'], oci_source_id)
                if sub_src is not None and sub_src.is_file() and sub_dst is not None:
                    os.link(sub_src, sub_dst)
                    linked_paths.append(sub_dst)
                    result['subtitle_file'] = sub_name
                if job.get('platform') == 'Spotify':
                    result['spotify_source'] = other.get('spotify_source')
                for sb_key in ('sponsorblock_segments', 'sponsorblock_removed_seconds'):
                    if other.get(sb_key) is not None:
                        result[sb_key] = other[sb_key]
                return result
        except OSError:
            for p in linked_paths:
                p.unlink(missing_ok=True)
            continue
    return None


def reuse_images(job, jobs, data, expired):
    """Hardlink verified still-image outputs for the same owner without re-downloading."""
    if not job.get('include_photos'):
        return None
    for other in candidates(job, jobs):
        if other['status'] != 'complete' or other.get('media_type') != 'image' or expired(other):
            continue
        items = other.get('items') or []
        if not items:
            continue
        source_dir = data / other['id']
        target_dir = data / job['id']
        linked = []
        try:
            for item in items:
                name = f"photo-{item['index']}.jpg"
                src = source_dir / name
                if not src.is_file() or src.stat().st_size <= 0:
                    raise FileNotFoundError(name)
                dst = target_dir / name
                if not dst.exists():
                    os.link(src, dst)
                linked.append(dst)
            return dict(
                items=copy.deepcopy(items),
                image_count=len(items),
                size=sum(item.get('size', 0) for item in items) or sum(p.stat().st_size for p in linked),
                title=other.get('title') or 'Fotoğraflar',
                _expires_at=other.get('_expires_at', other['updated'] + 3600),
            )
        except OSError:
            for path in linked:
                path.unlink(missing_ok=True)
            continue
    return None
