"""Queue, inspection, download, preview, history, statistics, and media delivery routes for Linkten."""

import hmac
import html as _html
import json
import os
import re
import secrets
import select
import shutil
import socket
import tempfile
import threading
from urllib.parse import quote, urlsplit
import urllib.request
import zipfile

from flask import Blueprint, Response, g, jsonify, redirect, request, send_file, session, stream_with_context

from . import i18n
from .download_settings import settings as download_settings
from .media import (
    AUDIO_FORMATS, AUDIO_QUALITIES, AUDIO_RATES,
    branded_stem, build_content_disposition, download_details, extension,
    extract_chapters, extract_subtitles,
)
from . import profile_view
from .shortcut_details import alternatives, resolve_quality
from .spotify_media import MUSIC_COVER_HOSTS, canonical_spotify_url, parse_spotify_url, search_music_tracks


def send_media_file(ctx, accel_path, target_path, mimetype, inline, download_name, *,
                    disposition=None, cache_control=None):
    """Send a completed media artifact via Nginx X-Accel-Redirect or Flask send_file."""
    if ctx.NGINX_ACCEL:
        if not disposition:
            disposition = f'{"inline" if inline else "attachment"}; filename="{download_name}"'
        return Response(headers={
            'X-Accel-Redirect': accel_path,
            'Content-Type': mimetype,
            'Content-Disposition': disposition,
            'Cache-Control': cache_control or 'private, no-store',
        })
    response = send_file(
        target_path,
        as_attachment=not inline,
        download_name=download_name,
        mimetype=mimetype,
        conditional=True,
    )
    if cache_control:
        response.headers['Cache-Control'] = cache_control
    return response


def _parse_video_index(raw, maximum=8):
    if raw is None:
        return 1
    if type(raw) is not int or not 1 <= raw <= maximum:
        raise ValueError('Geçerli bir video seç.')
    return raw


def _selected_x_video(url, requested_index=None):
    if requested_index is not None:
        return _parse_video_index(requested_index)
    matched = re.search(r'/video/(\d+)$', urlsplit(url).path.rstrip('/'))
    return int(matched.group(1)) if matched else 1


_OPTION_DEFAULTS = (
    ('download_name', ''),
    ('watermark', False),
    ('clip_start', None),
    ('clip_end', None),
    ('subtitle_mode', 'none'),
    ('subtitle_lang', None),
    ('sponsorblock', False),
    ('audio_format', 'mp3'),
    ('loudnorm', False),
    ('embed_cover', False),
)


def _json_dict(*, allow_empty=True):
    """Parse the request JSON body and ensure it is a JSON object (dict)."""
    parsed = request.get_json(silent=True)
    if isinstance(parsed, dict):
        return parsed
    if allow_empty and parsed is None and not (request.get_data() or b'').strip():
        return {}
    return None


def _strip_control_chars(value):
    return re.sub(r'[\x00-\x1f\x7f]+', ' ', str(value or '')).strip()


def _find_reusable_job(ctx, owned, key, requested_quality, mode, ios_compatible,
                       include_photos, select_opt, options, selected_video=1,
                       client_version=None, photo_choice=False, shortcut_auto=None):
    """Return a JSON response tuple if an existing job satisfies this inspection request."""
    if shortcut_auto in ('smart', '720', 'fast'):
        for previous in owned:
            if (previous.get('_no_reuse')
                    or previous.get('_cache_key') != key
                    or previous.get('_shortcut_auto_mode') != shortcut_auto
                    or previous.get('selected_video', 1) != selected_video
                    or previous.get('mode', 'video') != mode
                    or (previous.get('media_type') != 'image' and bool(previous.get('ios_compatible')) != ios_compatible)
                    or bool(previous.get('include_photos')) != include_photos
                    or any(previous.get(field, default) != options.get(field, default)
                           for field, default in _OPTION_DEFAULTS)
                    or ctx.job_expired(previous)):
                continue
            if previous['status'] == 'complete' and ctx.job_output_exists(previous, ctx.DATA / previous['id']):
                if client_version:
                    previous['_client_version'] = client_version
                previous['cache_hits'] = previous.get('cache_hits', 0) + 1
                ctx.state.save(previous)
                return jsonify(id=previous['id'], cached=True), 202
            if previous['status'] in ctx.ACTIVE:
                if client_version:
                    previous['_client_version'] = client_version
                return jsonify(id=previous['id'], reused=True), 202
        return None
    if requested_quality is not None:
        for previous in owned:
            if (previous.get('_no_reuse')
                    or previous.get('_cache_key') != key
                    or previous.get('selected_video', 1) != selected_video
                    or previous.get('requested_quality') != requested_quality
                    or previous.get('mode', 'video') != mode
                    or (previous.get('media_type') != 'image' and bool(previous.get('ios_compatible')) != ios_compatible)
                    or bool(previous.get('include_photos')) != include_photos
                    or any(previous.get(field, default) != options.get(field, default)
                           for field, default in _OPTION_DEFAULTS)
                    or ctx.job_expired(previous)):
                continue
            if previous['status'] == 'complete' and ctx.job_output_exists(previous, ctx.DATA / previous['id']):
                if client_version:
                    previous['_client_version'] = client_version
                previous['cache_hits'] = previous.get('cache_hits', 0) + 1
                ctx.state.save(previous)
                return jsonify(id=previous['id'], cached=True), 202
            if previous['status'] in ctx.ACTIVE:
                if client_version:
                    previous['_client_version'] = client_version
                return jsonify(id=previous['id'], reused=True), 202
        return None

    for previous in owned:
        if (previous.get('_no_reuse')
                or previous.get('_cache_key') != key
                or previous.get('selected_video', 1) != selected_video
                or previous.get('status') != 'ready'
                or previous.get('auto_prepare')
                or bool(previous.get('include_photos')) != include_photos
                or bool(previous.get('select_quality')) != select_opt
                or bool(previous.get('_photo_choice')) != photo_choice
                or ctx.job_expired(previous)):
            continue
        now_t = ctx.time.time()
        meta_path = ctx.DATA / previous['id'] / 'source.info.json'
        photos_path = ctx.DATA / previous['id'] / 'source-photos.json'
        remote_ready = (
            bool((previous.get('timings') or {}).get('remote_worker'))
            and getattr(ctx, 'remote_worker', None) is not None
            and ctx.remote_worker.enabled()
            and now_t - float(previous.get('updated') or 0) < 300
        )
        fresh_meta = remote_ready or (meta_path.is_file() and now_t - meta_path.stat().st_mtime < 300) or (
            photos_path.is_file() and now_t - photos_path.stat().st_mtime < 300
        )
        if fresh_meta:
            if client_version:
                previous['_client_version'] = client_version
            previous['cache_hits'] = previous.get('cache_hits', 0) + 1
            ctx.state.save(previous)
            return jsonify(id=previous['id'], cached=True), 202
    return None


def _sanitize_search_track(raw_track, url, platform):
    """Validate optional track metadata passed from music search or playlist UI."""
    if not isinstance(raw_track, dict):
        return None
    title = _strip_control_chars(raw_track.get('title'))[:200]
    artist = _strip_control_chars(raw_track.get('artist'))[:160]
    album = _strip_control_chars(raw_track.get('album'))[:160]
    if not title:
        return None
    dur_raw = raw_track.get('duration')
    dur = None
    if isinstance(dur_raw, (int, float)) and not isinstance(dur_raw, bool) and 0 < float(dur_raw) <= 7200:
        dur = round(float(dur_raw), 3)
    thumb = raw_track.get('thumbnail')
    if isinstance(thumb, str) and thumb.startswith('https://') and len(thumb) <= 500:
        host = (urlsplit(thumb).hostname or '').lower()
        if host not in MUSIC_COVER_HOSTS:
            thumb = None
    else:
        thumb = None
    artists = [
        cleaned[:80]
        for a in (raw_track.get('artists') or [])
        if isinstance(a, str) and (cleaned := _strip_control_chars(a))
    ][:8]
    if not artists and artist:
        artists = [artist]
    if platform == 'Spotify':
        parsed = parse_spotify_url(url)
        if not parsed or parsed[0] != 'track':
            return None
        tid = parsed[1]
        return dict(
            kind='track', id=tid, url=canonical_spotify_url('track', tid),
            title=title, artists=artists, artist=artist, album=album,
            release_year='', duration=dur, thumbnail=thumb, isrc='',
        )
    if platform == 'YouTube':
        return dict(
            kind='track', id=_strip_control_chars(raw_track.get('id'))[:32], url=url,
            title=title, artists=artists, artist=artist, album=album,
            release_year='', duration=dur, thumbnail=thumb,
        )
    return None


def _create_inspection_job(ctx, url, platform, *, key=None, requested_quality=None, mode='video',
                           ios_compatible=False, include_photos=False, select_quality=False,
                           selected_video=1, shortcut_auto_mode=None, client_version=None, options=None,
                           photo_choice=False, exact_menu=False):
    """Create and enqueue an inspection job while the caller holds ctx.lock."""
    job_id = secrets.token_hex(16)
    owner = session['owner']
    ctx.jobs[job_id] = dict(
        id=job_id,
        url=url,
        platform=platform,
        owner=owner,
        status='queued',
        updated=ctx.time.time(),
        progress=0,
        auto_prepare=requested_quality is not None,
        requested_quality=requested_quality,
        timings={},
        _started=ctx.time.monotonic(),
        _cache_key=key or ctx.video_key(url, platform, selected_video if platform == 'X' else None),
        mode=mode,
        ios_compatible=ios_compatible,
        include_photos=include_photos,
        select_quality=select_quality,
        selected_video=selected_video,
        **({'_photo_choice': True} if photo_choice else {}),
        **({'_shortcut_auto_mode': shortcut_auto_mode} if shortcut_auto_mode else {}),
        **({'_exact_menu': True} if exact_menu else {}),
        **({'_client_version': client_version} if client_version else {}),
        **(options or {}),
    )
    if owner.startswith('guest:'):
        ctx.jobs[job_id]['_guest_network'] = ctx.guest_network()
    if g.video_user:
        ctx.accounts.add_job(job_id, g.video_user['id'], platform)
    ctx.work.put_nowait((job_id, 'inspect'))
    return job_id


def mark_history_available(ctx, member_id, rows):
    owner = 'member:' + member_id
    with ctx.lock:
        for row in rows:
            job = ctx.jobs.get(row['job_id'])
            if job and job['owner'] != owner:
                job = None
            is_image = row.get('media_type') == 'image' or (job is not None and job.get('media_type') == 'image')
            if is_image:
                row['media_type'] = 'image'
            available = job and job['status'] == 'complete' and not ctx.job_expired(job)
            folder = ctx.DATA / row['job_id']
            row['available'] = bool(available and ctx.job_output_exists(job, folder))
            row['file_state'] = 'ready' if row['available'] else 'expired'
            row['file_expires_at'] = (job.get('_expires_at') or job['updated'] + ctx.TTL
                                      if row['available'] else None)
    return rows


def register_jobs(ctx):
    """Register queue, job, download, preview, history, and stats endpoints on ctx.app."""
    base = ctx.BASE
    bp = Blueprint('jobs', __name__)

    def owned_job(job_id):
        if not isinstance(job_id, str):
            return None
        job = ctx.jobs.get(job_id)
        return job if job and job['owner'] == session.get('owner') else None

    def public_job(job, include_url=False):
        result = {
            k: v for k, v in job.items()
            if k != 'owner' and (include_url or k != 'url') and not k.startswith('_')
        }
        if job['status'] == 'complete':
            result['file_expires_at'] = job.get('_expires_at') or job['updated'] + ctx.TTL
        return result

    def enqueue_inspection(body):
        if not isinstance(body, dict):
            return jsonify(error='Geçerli bir JSON gövdesi gönder.'), 400
        requested_quality = body.get('quality')
        shortcut_req = bool(getattr(g, 'shortcut_request', False))
        ios_compatible = bool(shortcut_req and body.get('ios_compatible') is True)
        include_photos = body.get('include_photos') is True
        mode = body.get('mode', 'video')
        if mode not in ('video', 'audio') or (
                mode == 'audio' and (type(requested_quality) is bool or requested_quality not in AUDIO_QUALITIES)):
            return jsonify(error='Geçerli bir dosya türü ve kalite seç.'), 400
        if requested_quality is not None and requested_quality != 'best' and mode != 'audio' and not (
                type(requested_quality) is int and 1 <= requested_quality <= 8640):
            return jsonify(error='Geçerli bir video kalitesi seç.'), 400
        try:
            url, platform = ctx.validate_url(body.get('url'))
        except (ValueError, OSError):
            return jsonify(error='Geçerli, herkese açık bir desteklenen platform HTTPS bağlantısı gir.'), 400
        try:
            options = download_settings(body, mode=mode, platform=platform)
        except ValueError as error:
            return jsonify(error=str(error)), 400
        try:
            selected_video = _selected_x_video(url, body.get('video_index')) if platform == 'X' else 1
        except ValueError as error:
            return jsonify(error=str(error)), 400

        select_opt = bool(shortcut_req and body.get('select_quality') is True)
        photo_choice = bool(not shortcut_req and body.get('photo_choice') is True and requested_quality is None and include_photos)
        shortcut_auto = body.get('_shortcut_auto_mode') if shortcut_req else None
        exact_menu = bool(shortcut_req and body.get('_shortcut_exact_menu'))
        client_version = body.get('_client_version') if shortcut_req else None
        pre_track = None if shortcut_req else _sanitize_search_track(body.get('track'), url, platform)
        with ctx.lock:
            owned = [j for j in ctx.jobs.values() if j['owner'] == session['owner']]
            key = ctx.video_key(url, platform, selected_video if platform == 'X' else None)
            reused = _find_reusable_job(
                ctx, owned, key, requested_quality, mode, ios_compatible,
                include_photos, select_opt, options, selected_video=selected_video,
                client_version=client_version, photo_choice=photo_choice, shortcut_auto=shortcut_auto,
            )
            if reused is not None:
                return reused
            ent = ctx.owner_entitlements(session['owner'])
            unlimited = bool(ent and ent.get('unlimited'))
            is_plus = bool(ent and ent.get('is_plus'))
            owned_cap = (ent['quotas']['max_owned_jobs'] if is_plus else 140) if ent else 140
            non_sp_cap = (ent['quotas']['max_owned_non_spotify'] if is_plus else 24) if ent else 24
            owned_non_spotify = sum(1 for j in owned if j.get('platform') != 'Spotify')
            if (not unlimited and (len(owned) >= owned_cap or (platform != 'Spotify' and owned_non_spotify >= non_sp_cap))) or len(ctx.jobs) >= 400 or ctx.work.full():
                if not is_plus and session['owner'].startswith('member:') and len(ctx.jobs) < 400 and not ctx.work.full():
                    return ctx.plus_upgrade_response('Free plan işlem sınırına ulaştın. Ücretsiz Linkten+ ile daha geniş kota kullanabilirsin.')
                return jsonify(error='İşlem sınırına ulaşıldı. Daha sonra tekrar dene.'), 429
            try:
                ctx.admit_work(session['owner'], spotify_audio=(platform == 'Spotify'))
            except ctx.JoinPrompt as error:
                return ctx.join_response(error)
            except ctx.PlusUpgradePrompt as error:
                return ctx.plus_upgrade_response(error)
            except ValueError as error:
                return jsonify(error=str(error)), 429
            job_id = _create_inspection_job(
                ctx, url, platform, key=key, requested_quality=requested_quality, mode=mode,
                ios_compatible=ios_compatible, include_photos=include_photos,
                select_quality=select_opt, selected_video=selected_video,
                shortcut_auto_mode=shortcut_auto, client_version=client_version, options=options,
                photo_choice=photo_choice, exact_menu=exact_menu,
            )
            if pre_track:
                if platform == 'Spotify':
                    jdir = ctx.DATA / job_id
                    jdir.mkdir(exist_ok=True)
                    tpath = jdir / 'spotify-track.json'
                    tpath.write_text(json.dumps(pre_track, ensure_ascii=False), encoding='utf-8')
                    tpath.chmod(0o600)
                elif platform == 'YouTube' and mode == 'audio':
                    ctx.jobs[job_id]['_music_search_track'] = pre_track
                artist = (pre_track.get('artist') or '').strip()
                raw_t = (pre_track.get('title') or 'Parça').strip()
                use_artist_prefix = (platform == 'Spotify') or url.startswith('https://music.youtube.com/')
                display = f'{artist} - {raw_t}' if use_artist_prefix and artist and artist.lower() != 'spotify' and artist.lower() not in raw_t.lower() else raw_t
                ctx.jobs[job_id].update(
                    title=display,
                    duration=pre_track.get('duration'),
                    thumbnail=pre_track.get('thumbnail'),
                )
                ctx.state.save(ctx.jobs[job_id])
            if select_opt and not shortcut_auto and not exact_menu and requested_quality is None and hasattr(ctx, 'setup_instant_menu'):
                ctx.setup_instant_menu(ctx.jobs[job_id])
        return jsonify(id=job_id), 202

    def download(job_id, payload=None):
        payload = _json_dict(allow_empty=False) if payload is None else payload
        if not isinstance(payload, dict):
            return jsonify(error='Geçerli bir JSON gövdesi gönder.'), 400
        quality = payload.get('quality')
        mode = payload.get('mode', 'video')
        req_video = payload.get('video_index')
        if mode == 'photos':
            return start_mixed_photos_download(job_id)
        if mode not in ('video', 'audio'):
            return jsonify(error='Geçerli bir dosya türü seç.'), 400
        if req_video is not None and (type(req_video) is not int or req_video < 1):
            return jsonify(error='Geçerli bir video seç.'), 400
        with ctx.lock:
            job = owned_job(job_id)
            if not job:
                return jsonify(error='İşlem bulunamadı.'), 404
            if job.get('_action') == 'preview':
                return jsonify(error='Önizleme hazırlanıyor. Biraz sonra kalite seçebilirsin.'), 409
            if job['status'] != 'ready':
                return jsonify(error='Listeden bir kalite seç.'), 400
            if job.get('spotify_kind') in ('playlist', 'album'):
                return jsonify(error='Çalma listesinden veya albümden indirmek istediğin içerikleri seç.'), 400
            if job.get('platform') == 'Spotify' and mode != 'audio':
                return jsonify(error='Spotify şarkıları yalnızca MP3 ses olarak indirilebilir.'), 400
            if req_video is not None and req_video != job.get('selected_video', 1):
                entries = job.get('video_entries') or []
                if not entries or req_video > len(entries):
                    return jsonify(error='Listeden geçerli bir video seç.'), 400
                entries_path = ctx.DATA / job_id / 'source-entries.json'
                info_path = ctx.DATA / job_id / 'source.info.json'
                if not entries_path.is_file():
                    return jsonify(error='Video listesi yenilenmeli. Tekrar incele.'), 409
                raw_entries = json.loads(entries_path.read_text(encoding='utf-8'))
                if req_video > len(raw_entries):
                    return jsonify(error='Listeden geçerli bir video seç.'), 400
                ctx.cancel_prewarm(job_id)
                selected_info = raw_entries[req_video - 1]
                info_path.write_text(json.dumps(selected_info), encoding='utf-8')
                info_path.chmod(0o600)
                summary = entries[req_video - 1]
                job.update(
                    selected_video=req_video,
                    _cache_key=ctx.video_key(job['url'], job['platform'], req_video),
                    title=summary['title'],
                    duration=summary['duration'],
                    thumbnail=summary['thumbnail'],
                    qualities=summary['qualities'],
                    max_height=summary['max_height'],
                    estimates=summary['estimates'],
                    audio_available=summary['audio_available'],
                    chapters=summary.get('chapters') if 'chapters' in summary else extract_chapters(selected_info),
                    subtitles=summary.get('subtitles') if 'subtitles' in summary else extract_subtitles(selected_info),
                    audio_only=bool(summary.get('audio_only', False)),
                )
                if 'quality_labels' in summary:
                    job['quality_labels'] = summary['quality_labels']
                if 'best_source_bytes' in summary:
                    job['best_source_bytes'] = summary['best_source_bytes']
                if 'instant_qualities' in summary:
                    job['instant_qualities'] = summary['instant_qualities']
            allowed = (
                ((type(quality) is int or quality == 'lossless') and quality in AUDIO_QUALITIES and job.get('audio_available', True))
                if mode == 'audio'
                else (type(quality) is int or quality == 'best') and quality in job.get('qualities', [])
            )
            if not allowed:
                return jsonify(error='Listeden bir kalite seç.'), 400
            try:
                options = download_settings(payload, job.get('duration') or 0, mode=mode, platform=job.get('platform'))
            except ValueError as error:
                return jsonify(error=str(error)), 400
            try:
                ctx.admit_work(
                    session['owner'],
                    spotify_audio=(job.get('platform') == 'Spotify' or bool(job.get('_collection_audio'))),
                    count_budget=False,
                )
            except ctx.JoinPrompt as error:
                return ctx.join_response(error)
            except ctx.PlusUpgradePrompt as error:
                return ctx.plus_upgrade_response(error)
            except ValueError as error:
                return jsonify(error=str(error)), 429
            for stale_key in ('clip_start', 'clip_end', 'subtitle_file',
                              'sponsorblock_segments', 'sponsorblock_removed_seconds'):
                job.pop(stale_key, None)
            job.update({
                **options,
                'status': 'queued',
                'quality': quality,
                'mode': mode,
                'watermark': bool(payload.get('watermark')),
                'updated': ctx.time.time(),
                'progress': 0,
                'phase': 'queued',
            })
            if job.get('photo_post'):
                job['_photo_retry_target'] = mode
            else:
                job.pop('_photo_retry_target', None)
            ctx.work.put_nowait((job_id, 'download'))
        return jsonify(ok=True), 202

    def serve_job_file(job_id, inline=False):
        record_uid = None
        record_snap = None
        with ctx.lock:
            job = owned_job(job_id)
            if not job or job['status'] != 'complete' or ctx.job_expired(job):
                return jsonify(error='Dosya bulunamadı veya henüz hazır değil.'), 404
            ext = extension(job)
            target = ctx.DATA / job_id / ('video.' + ext)
            expires = job.get('_expires_at')
            oci_job_id = job.get('_oci_source_job_id') or job_id
            has_local = target.is_file()
            has_oci = bool(ctx.oci_downloads is not None and expires and (job.get('_oci_ready') or has_local))
            if not has_local and not has_oci:
                return jsonify(error='Dosyanın süresi doldu. Videoyu yeniden hazırla.'), 404
            if request.method == 'GET' and not inline and g.video_user:
                record_uid = g.video_user['id']
                record_snap = dict(job)
            mime, filename, disposition = download_details(job, inline)
            job_size = str(job.get('size') or 0)
            send_local_now = not has_oci or (has_local and inline) or (has_local and request.method != 'GET')
        if record_uid and record_snap is not None:
            ctx.accounts.record_download(record_uid, job_id, record_snap)
        if request.method == 'HEAD' and has_oci and not has_local:
            return Response(
                b'',
                mimetype=mime,
                headers={
                    'Content-Disposition': disposition,
                    'Content-Length': job_size,
                    'Cache-Control': 'private, no-store',
                },
            )
        if send_local_now:
            return send_media_file(
                ctx, f'/_video_files/{job_id}/video.{ext}', target, mime, inline, filename,
                disposition=disposition,
            )
        location = ctx.oci_downloads.download_url(oci_job_id, expires)
        with ctx.lock:
            current = owned_job(job_id)
            if current is not job or current['status'] != 'complete' or ctx.job_expired(current):
                return jsonify(error='Dosya bulunamadı veya henüz hazır değil.'), 404
        if location:
            return redirect(location)
        if target.is_file():
            return send_media_file(
                ctx, f'/_video_files/{job_id}/video.{ext}', target, mime, inline, filename,
                disposition=disposition,
            )
        return jsonify(error='Dosyanın süresi doldu. Videoyu yeniden hazırla.'), 404

    @bp.route(base + '/api/jobs/<job_id>/subtitles', methods=['GET', 'HEAD'])
    def download_job_subtitles(job_id):
        with ctx.lock:
            job = owned_job(job_id)
            if not job or job.get('status') != 'complete' or ctx.job_expired(job):
                return jsonify(error='Altyazı dosyası bulunamadı veya işlem henüz tamamlanmadı.'), 404
            sub_mode = job.get('subtitle_mode') or 'none'
            if sub_mode not in ('srt', 'vtt'):
                return jsonify(error='Bu işlem için indirilebilir ayrı altyazı dosyası seçilmedi.'), 409
            sub_name = job.get('subtitle_file') or f'subtitle.{sub_mode}'
            job_title = job.get('title') or 'altyazi'
            custom_name = job.get('download_name') or ''
        if not re.fullmatch(r'[A-Za-z0-9._-]+\.(?:srt|vtt)', str(sub_name)):
            return jsonify(error='Altyazı dosyası bulunamadı.'), 404
        folder = ctx.DATA / job_id
        target = folder / sub_name
        if not target.is_file():
            found = sorted(folder.glob(f'*.{sub_mode}'))
            target = found[0] if found else None
        if not target or not target.is_file():
            return jsonify(error='Altyazı dosyası bulunamadı.'), 404
        stem = branded_stem(
            job_title,
            custom_name=custom_name,
            include_brand=True,
            default_stem='altyazi',
            max_len=100,
        )
        filename, disposition = build_content_disposition(stem, sub_mode, inline=False, default_stem='altyazi')
        mimetype = 'text/vtt; charset=utf-8' if sub_mode == 'vtt' else 'application/x-subrip; charset=utf-8'
        return send_media_file(
            ctx, f'/_video_files/{job_id}/{target.name}', target, mimetype, False, filename,
            disposition=disposition,
        )

    @bp.post(base + '/api/inspect')
    def inspect():
        body = _json_dict(allow_empty=True)
        if body is None:
            return jsonify(error='Geçerli bir JSON gövdesi gönder.'), 400
        return enqueue_inspection(body)

    @bp.post(base + '/api/history/<history_id>/prepare')
    def prepare_history(history_id):
        row = ctx.accounts.history_item(g.video_user['id'], history_id)
        if not row:
            return jsonify(error='Geçmiş kaydı bulunamadı.'), 404
        quality = row.get('quality') or 'best'
        if quality not in ('best', 'lossless'):
            try:
                quality = int(quality)
            except ValueError:
                return jsonify(error='Kayıtlı kalite geçerli değil. Bağlantıyı yeniden ekle.'), 400
        try:
            stored = json.loads(row.get('prepare_options') or '{}')
        except (TypeError, ValueError):
            stored = {}
        options = {
            key: stored[key] for key in (
                'clip_start', 'clip_end', 'subtitle_mode', 'subtitle_lang', 'sponsorblock',
                'audio_format', 'loudnorm', 'embed_cover', 'video_index',
            ) if isinstance(stored, dict) and key in stored
        }
        if quality == 'lossless':
            options['audio_format'] = 'flac'
        return enqueue_inspection(dict(
            url=row['url'], quality=quality, mode=row['mode'],
            include_photos=(row.get('media_type') == 'image' or row['mode'] != 'audio'),
            download_name=row.get('download_name', ''),
            **options,
        ))

    def _build_jobs_snapshot(owner, is_authed=None):
        with ctx.lock:
            pending_pos = {key: idx + 1 for idx, (key, _action) in enumerate(ctx.work.pending())}
            owned = [
                j for j in ctx.jobs.values()
                if j['owner'] == owner and not j.get('dismiss_requested')
            ]
            items = []
            for job in sorted(owned, key=lambda j: j.get('_order', j['updated'] * 1e9)):
                item = public_job(job, True)
                item.setdefault('chapters', [])
                item.setdefault('subtitles', [])
                item['position'] = pending_pos.get(job['id'])
                items.append(item)
            seq = getattr(ctx, 'job_seq', 0)
        return dict(items=items, authenticated=(bool(g.video_user) if is_authed is None else bool(is_authed))), seq

    @bp.get(base + '/api/jobs')
    def list_jobs():
        snap, _ = _build_jobs_snapshot(session.get('owner'))
        return jsonify(snap)

    _sse_lock = threading.Lock()
    _sse_streams = {}  # stream_id -> (owner, sock, stop_event, client_ip)
    _SSE_OWNER_MAX = 2
    _SSE_IP_MAX = 4
    _SSE_GLOBAL_MAX = 12

    def _is_sock_closed(sock):
        if sock is None:
            return False
        try:
            if sock.fileno() < 0:
                return True
            r, _, _ = select.select([sock], [], [], 0)
            if not r:
                return False
            was_blocking = sock.getblocking()
            sock.setblocking(False)
            try:
                return sock.recv(1, socket.MSG_PEEK) == b''
            except BlockingIOError:
                return False
            except OSError:
                return True
            finally:
                try:
                    sock.setblocking(was_blocking)
                except OSError:
                    pass
        except Exception:
            return False

    @bp.get(base + '/api/jobs/stream')
    def stream_jobs():
        if not g.video_user:
            return jsonify(error='Oturum gerekli.'), 401
        owner = session.get('owner')
        if not owner:
            return jsonify(error='Oturum gerekli.'), 401
        client_ip = ctx.guest_network()
        is_authed = True
        auth_cookie = ctx.request_cookie_token() if not getattr(g, 'shortcut_request', False) else ''
        raw_input = request.environ.get('wsgi.input')
        sock = (
            request.environ.get('werkzeug.socket')
            or request.environ.get('gunicorn.socket')
            or getattr(getattr(getattr(raw_input, 'reader', None), 'unreader', None), 'sock', None)
            or getattr(getattr(raw_input, 'raw', None), '_sock', None)
            or getattr(raw_input, '_sock', None)
        )
        stream_id = secrets.token_hex(8)
        stop_ev = threading.Event()
        with _sse_lock:
            for sid, (s_owner, s_sock, s_stop, _s_ip) in list(_sse_streams.items()):
                if _is_sock_closed(s_sock):
                    s_stop.set()
                    _sse_streams.pop(sid, None)
            cur_owner = sum(1 for (s_owner, _, _, _) in _sse_streams.values() if s_owner == owner)
            cur_ip = sum(1 for (_, _, _, s_ip) in _sse_streams.values() if s_ip == client_ip)
            if len(_sse_streams) >= _SSE_GLOBAL_MAX or cur_owner >= _SSE_OWNER_MAX or cur_ip >= _SSE_IP_MAX:
                return jsonify(error='Çok fazla canlı bağlantı açık.'), 429
            _sse_streams[stream_id] = (owner, sock, stop_ev, client_ip)

        def release_slot():
            stop_ev.set()
            with _sse_lock:
                _sse_streams.pop(stream_id, None)

        stream_lang = i18n.get_request_lang()

        def _snapshot_json():
            snap, seq = _build_jobs_snapshot(owner, is_authed=is_authed)
            if stream_lang != i18n.DEFAULT_LANG:
                snap = i18n.translate_api_payload(snap, stream_lang)
            return json.dumps(snap, separators=(',', ':')), seq

        def generate():
            last_payload = None
            last_seq = -1
            started_at = ctx.time.monotonic()
            last_beat = started_at
            has_seq = hasattr(ctx, 'job_seq')
            try:
                payload, last_seq = _snapshot_json()
                last_payload = payload
                yield f'event: jobs\ndata: {payload}\n\n'
                while not stop_ev.is_set():
                    remaining_life = 55.0 - (ctx.time.monotonic() - started_at)
                    if remaining_life <= 0:
                        break
                    with ctx.job_cv:
                        if has_seq:
                            ctx.job_cv.wait_for(
                                lambda: stop_ev.is_set() or ctx.job_seq != last_seq,
                                timeout=min(15.0, remaining_life),
                            )
                            last_seq = ctx.job_seq
                        else:
                            ctx.job_cv.wait(timeout=min(1.0, remaining_life))
                    if stop_ev.is_set() or _is_sock_closed(sock) or (ctx.time.monotonic() - started_at >= 55.0):
                        break
                    if is_authed and auth_cookie and not ctx.accounts.authenticate(auth_cookie):
                        break
                    payload, last_seq = _snapshot_json()
                    if payload != last_payload:
                        last_payload = payload
                        last_beat = ctx.time.monotonic()
                        yield f'event: jobs\ndata: {payload}\n\n'
                    elif ctx.time.monotonic() - last_beat >= 15.0:
                        last_beat = ctx.time.monotonic()
                        yield ': keepalive\n\n'
            except GeneratorExit:
                return
            finally:
                release_slot()

        resp = Response(
            stream_with_context(generate()),
            mimetype='text/event-stream',
            headers={
                'Content-Type': 'text/event-stream; charset=utf-8',
                'Cache-Control': 'no-cache, no-transform',
                'X-Accel-Buffering': 'no',
            },
        )
        return resp

    @bp.post(base + '/api/queue/move')
    def move_job():
        body = _json_dict(allow_empty=False)
        if body is None:
            return jsonify(error='Geçerli bir JSON gövdesi gönder.'), 400
        if type(body.get('direction')) is not int or body['direction'] not in (-1, 1):
            return jsonify(error='Geçerli bir sıra yönü seç.'), 400
        with ctx.lock:
            job = owned_job(body.get('id'))
            if not job:
                return jsonify(error='İşlem bulunamadı.'), 404
            if job['status'] != 'queued':
                return jsonify(error='Yalnızca bekleyen işlemleri taşıyabilirsin.'), 409
            try:
                ctx.work.move(job['id'], session['owner'], body['direction'])
            except ValueError as error:
                return jsonify(error=str(error)), 409
        return jsonify(ok=True)

    @bp.post(base + '/api/queue/cancel')
    def cancel_waiting():
        cancelled_keys = []
        with ctx.lock:
            # Snapshot only items still in the queue; never stop the running process.
            for key, _action in ctx.work.pending():
                job = owned_job(key)
                if job and job['status'] == 'queued':
                    job.update(status='cancelled', cancel_requested=True, updated=ctx.time.time(), _action=None)
                    ctx.work.discard(key)
                    ctx.state.save(job)
                    ctx.accounts.finish_job(key, 'cancelled', job)
                    cancelled_keys.append(key)
        for key in cancelled_keys:
            ctx.clear_ephemeral_cookies(key)
            ctx.cancel_prewarm(key)
            shutil.rmtree(ctx.DATA / key, ignore_errors=True)
        return jsonify(ok=True, count=len(cancelled_keys))

    @bp.post(base + '/api/jobs/<job_id>/retry')
    @bp.post(base + '/api/shortcut/jobs/<job_id>/retry')
    def retry_job(job_id):
        body = _json_dict(allow_empty=True)
        if body is None:
            return jsonify(error='Geçerli bir JSON gövdesi gönder.'), 400
        raw_cookies = body.get('ephemeral_cookies')
        if raw_cookies is not None:
            if getattr(g, 'shortcut_request', False) or not ctx.is_extension_request():
                return jsonify(error='Geçici tarayıcı çerezleri yalnızca Linkten Chrome eklentisinden kabul edilir.'), 403
            if body.get('ephemeral_confirm') is not True:
                return jsonify(error='Geçici tarayıcı çerezi kullanımı için kullanıcı onayı gerekir.'), 400
        with ctx.lock:
            job = owned_job(job_id)
            if not job:
                return jsonify(error='İşlem bulunamadı.'), 404
            if job['status'] not in ('error', 'cancelled'):
                return jsonify(error='Yalnızca başarısız veya iptal edilen işlemler yeniden denenebilir.'), 409
            sanitized_cookies = None
            if raw_cookies is not None:
                try:
                    sanitized_cookies = ctx.sanitize_ephemeral_cookies(raw_cookies, job['platform'])
                except ValueError as error:
                    return jsonify(error=str(error)), 400
            selected = job.get('quality') or job.get('requested_quality')
            if getattr(g, 'shortcut_request', False):
                if (ctx.job_expired(job) or job.get('_action')
                        or job.get('manual_retries', 0) >= 2
                        or job.get('error_kind') not in ('transient', 'size_limit')):
                    return jsonify(error='Bu işlem kestirmeden yeniden denenemiyor. Bağlantıyı tekrar paylaş.'), 409
                requested = body.get('quality')
                if requested not in (None, 'Tekrar dene'):
                    try:
                        selected = resolve_quality(job, requested, ctx.MAX_BYTES)
                    except ValueError as error:
                        return jsonify(error=str(error)), 400
                if (job.get('error_kind') == 'size_limit'
                        and requested not in alternatives(job, ctx.MAX_BYTES, job.get('quality'))):
                    return jsonify(error='Önerilen daha düşük bir kalite seç.'), 400
            if ctx.work.full():
                return jsonify(error='İndirme sırası dolu. Daha sonra tekrar dene.'), 429
            try:
                ctx.admit_work(
                    session['owner'],
                    spotify_audio=(job.get('platform') == 'Spotify' or bool(job.get('_collection_audio'))),
                )
            except ctx.JoinPrompt as error:
                return ctx.join_response(error)
            except ctx.PlusUpgradePrompt as error:
                return ctx.plus_upgrade_response(error)
            except ValueError as error:
                return jsonify(error=str(error)), 429
            if sanitized_cookies:
                ctx.store_ephemeral_cookies(job_id, sanitized_cookies)
                job['_no_reuse'] = True
                job['used_ephemeral_cookies'] = True
            else:
                ctx.clear_ephemeral_cookies(job_id)
            job.update(
                status='queued', phase='queued', progress=0, error=None,
                cancel_requested=False, retry_count=0,
                auto_prepare=(selected is not None or job.get('_photo_retry_target') == 'photos'),
                requested_quality=selected,
                timings={}, updated=ctx.time.time(), error_kind=None,
                error_code=None, retryable=False,
            )
            if getattr(g, 'shortcut_request', False):
                job['manual_retries'] = job.get('manual_retries', 0) + 1
            for field in ('_parts', 'downloaded_bytes', 'total_bytes', 'speed', 'eta',
                          '_instant_menu', '_deferred_choice', '_deferred_mode',
                          '_deferred_shortcut_short', '_deferred_watermark', 'subtitle_file',
                          'sponsorblock_segments', 'sponsorblock_removed_seconds'):
                job.pop(field, None)
            ctx.accounts.finish_job(job_id, 'queued', job)
            ctx.work.put_nowait((job_id, 'inspect'))
        if getattr(g, 'shortcut_request', False) and body.get('inline_state') is True and hasattr(ctx, 'wait_for_shortcut_job'):
            ctx.wait_for_shortcut_job(job_id, timeout=getattr(ctx, 'SHORTCUT_INLINE_WAIT', 12.0))
            with ctx.lock:
                cur = owned_job(job_id)
                if cur and not ctx.job_expired(cur) and hasattr(ctx, 'build_shortcut_job_dict'):
                    return jsonify(ok=True, accepted='yes', **ctx.build_shortcut_job_dict(job_id, cur)), 202
        return jsonify(id=job_id, ok=True, accepted='yes'), 202

    @bp.get(base + '/api/jobs/<job_id>')
    def job_status(job_id):
        with ctx.lock:
            job = owned_job(job_id)
            if not job:
                return jsonify(error='İşlem bulunamadı veya süresi doldu. Linki yeniden gönder.'), 404
            return jsonify(public_job(job))

    def _preview_video_target(job, raw_index):
        entries = job.get('video_entries') or []
        if raw_index is None or raw_index == '':
            return int(job.get('selected_video') or 1)
        if isinstance(raw_index, str):
            if not raw_index.isdigit():
                raise ValueError('Geçerli bir video seç.')
            raw_index = int(raw_index)
        idx = _parse_video_index(raw_index, maximum=max(len(entries), 1) if entries else 8)
        if entries and idx > len(entries):
            raise ValueError('Listeden geçerli bir video seç.')
        return idx

    def _preview_sample_path(job_id, target_video):
        filename = f'sample-{target_video}.mp3' if target_video > 1 else 'sample.mp3'
        return ctx.DATA / job_id / 'preview' / filename

    @bp.route(base + '/api/jobs/<job_id>/preview', methods=['GET', 'POST'])
    def audio_preview(job_id):
        if request.method == 'POST':
            payload = _json_dict(allow_empty=True)
            if payload is None:
                return jsonify(error='Geçerli bir JSON gövdesi gönder.'), 400
        else:
            payload = {}
        raw_video = payload.get('video_index') if request.method == 'POST' else request.args.get('video_index')
        with ctx.lock:
            job = owned_job(job_id)
            if not job or ctx.job_expired(job):
                return jsonify(error='İşlem bulunamadı.'), 404
            try:
                target_video = _preview_video_target(job, raw_video)
            except ValueError as error:
                return jsonify(error=str(error)), 400
            entries = job.get('video_entries') or []
            entry_audio = entries[target_video - 1].get('audio_available', True) if entries and target_video <= len(entries) else job.get('audio_available', True)
            if job['status'] not in ('ready', 'complete') or not entry_audio:
                return jsonify(error='Önce video bilgilerini al ve ses içeren bir video seç.'), 409
            sample = _preview_sample_path(job_id, target_video)
            active_video = int(job.get('_preview_video') or job.get('selected_video') or 1)
            ready_list = job.get('_ready_previews') or []
            if sample.is_file() and (target_video in ready_list or (job.get('preview_status') == 'ready' and active_video == target_video)):
                status = 'ready'
            elif active_video == target_video and job.get('preview_status') in ('queued', 'preparing') and job.get('_action') == 'preview':
                status = job['preview_status']
            elif active_video == target_video and job.get('preview_status') == 'error':
                status = 'error'
            else:
                status = 'idle'
            if request.method == 'POST' and status not in ('queued', 'preparing', 'ready'):
                if job.get('_action') or ctx.work.full():
                    return jsonify(error='Başka bir işlem sürüyor. Biraz sonra tekrar dene.'), 409
                try:
                    ctx.admit_work(session['owner'], spotify_audio=(job.get('platform') == 'Spotify'), count_budget=False)
                except ctx.JoinPrompt as error:
                    return ctx.join_response(error)
                except ctx.PlusUpgradePrompt as error:
                    return ctx.plus_upgrade_response(error)
                except ValueError as error:
                    return jsonify(error=str(error)), 429
                job.update(preview_status='queued', preview_error=None, _preview_video=target_video)
                ctx.work.put_nowait((job_id, 'preview'))
                status = 'queued'
            return jsonify(status=status, error=job.get('preview_error') if status == 'error' else None)

    @bp.get(base + '/api/jobs/<job_id>/preview/file')
    def audio_preview_file(job_id):
        raw_video = request.args.get('video_index')
        with ctx.lock:
            job = owned_job(job_id)
            if not job or ctx.job_expired(job):
                return jsonify(error='Önizleme bulunamadı.'), 404
            try:
                target_video = _preview_video_target(job, raw_video) if raw_video is not None else int(job.get('_preview_video') or job.get('selected_video') or 1)
            except ValueError:
                return jsonify(error='Önizleme bulunamadı.'), 404
            ready_list = job.get('_ready_previews') or []
            active_video = int(job.get('_preview_video') or job.get('selected_video') or 1)
            is_ready = target_video in ready_list or (job.get('preview_status') == 'ready' and active_video == target_video)
            if not is_ready:
                return jsonify(error='Önizleme bulunamadı.'), 404
            sample = _preview_sample_path(job_id, target_video)
            if not sample.is_file():
                return jsonify(error='Önizleme bulunamadı.'), 404
        return send_file(sample, mimetype='audio/mpeg', conditional=True)

    bp.post(base + '/api/jobs/<job_id>/download')(download)

    @bp.post(base + '/api/links/check')
    def check_links():
        body = _json_dict(allow_empty=True)
        if body is None:
            return jsonify(error='Geçerli bir JSON gövdesi gönder.'), 400
        values = body.get('urls')
        if not isinstance(values, list) or not 1 <= len(values) <= 25:
            return jsonify(error='En fazla 25 bağlantı kontrol edilebilir.'), 400
        owner = session['owner']
        valid_urls = []
        seen = set()
        for raw_url in values:
            if not isinstance(raw_url, str):
                continue
            try:
                norm_url, _platform = ctx.validate_url(raw_url)
            except (ValueError, TypeError, OSError):
                continue
            if norm_url not in seen:
                seen.add(norm_url)
                valid_urls.append(norm_url)
        hist = {}
        if g.video_user and valid_urls:
            hist = ctx.accounts.history_matches(g.video_user['id'], valid_urls)
        queue_map = {}
        if valid_urls:
            target_set = set(valid_urls)
            with ctx.lock:
                for job in ctx.jobs.values():
                    if job.get('owner') != owner or ctx.job_expired(job):
                        continue
                    j_url = job.get('url')
                    if j_url in target_set and job.get('status') in (*ctx.ACTIVE, 'ready', 'complete'):
                        queue_map[j_url] = dict(
                            status=job.get('status') or '',
                            title=job.get('title') or '',
                        )
        matches = {}
        for u in valid_urls:
            h = hist.get(u)
            q = queue_map.get(u)
            if h or q:
                matches[u] = {
                    'in_history': bool(h),
                    'in_queue': bool(q),
                    'queue_status': q['status'] if q else '',
                    'title': (q['title'] if q and q['title'] else (h['title'] if h else '')),
                    'quality': h['quality'] if h else '',
                    'mode': h['mode'] if h else '',
                    'downloaded': h['downloaded'] if h else None,
                    'previous_size': h['size'] if h else None,
                }
        remaining_storage = None
        if g.video_user:
            limit = ctx.member_disk_limit(owner)
            if limit is not None:
                with ctx.lock:
                    remaining_storage = max(0, limit - ctx.owner_bytes(owner))
        return jsonify(matches=matches, remaining_storage=remaining_storage)

    @bp.post(base + '/api/batch')
    def batch_inspect():
        body = _json_dict(allow_empty=True)
        if body is None:
            return jsonify(error='Geçerli bir JSON gövdesi gönder.'), 400
        values = body.get('urls')
        batch_mode = body.get('mode')
        batch_quality = body.get('quality')
        raw_audio_fmt = body.get('audio_format')
        if batch_mode is not None and batch_mode not in ('video', 'audio'):
            return jsonify(error='Geçerli bir dosya türü seç.'), 400
        if raw_audio_fmt is not None and raw_audio_fmt not in AUDIO_FORMATS:
            return jsonify(error='Geçerli bir ses formatı seç.'), 400
        if batch_quality is not None:
            if batch_mode == 'audio':
                if type(batch_quality) is bool or batch_quality not in AUDIO_QUALITIES:
                    return jsonify(error='Geçerli bir ses kalitesi seç.'), 400
            elif batch_mode == 'video':
                if batch_quality != 'best' and (type(batch_quality) is not int or batch_quality not in (360, 480, 720, 1080, 1440, 2160)):
                    return jsonify(error='Geçerli bir video kalitesi seç.'), 400
            else:
                return jsonify(error='Geçerli bir dosya türü seç.'), 400
        if not isinstance(values, list) or not 1 <= len(values) <= 100:
            return jsonify(error='Bir defada en fazla 100 bağlantı ekle.'), 400
        entries = []
        item_tracks_by_url = {}
        seen = set()
        try:
            for item in values:
                if isinstance(item, dict):
                    raw_url = item.get('url')
                    v_idx = _parse_video_index(item.get('video_index')) if item.get('video_index') is not None else None
                    raw_track = item.get('track')
                else:
                    raw_url = item
                    v_idx = None
                    raw_track = None
                url, platform = ctx.validate_url(raw_url)
                if platform == 'Spotify':
                    parsed = parse_spotify_url(url)
                    if not parsed or parsed[0] != 'track':
                        raise ValueError('Toplu kuyruğa yalnızca Spotify şarkı bağlantıları eklenebilir.')
                    if batch_mode == 'video':
                        raise ValueError('Spotify şarkıları yalnızca MP3 ses olarak indirilebilir.')
                selected_video = _selected_x_video(url, v_idx) if platform == 'X' else 1
                dedupe_key = (url, selected_video)
                if dedupe_key in seen:
                    continue
                seen.add(dedupe_key)
                entries.append((url, platform, selected_video))
                sanitized = _sanitize_search_track(raw_track, url, platform)
                if sanitized:
                    item_tracks_by_url[url] = sanitized
        except (ValueError, TypeError, OSError):
            return jsonify(error='Listedeki tüm bağlantılar geçerli ve desteklenen bağlantılar olmalı.'), 400
        all_spotify = bool(entries) and all(p == 'Spotify' for _, p, _ in entries)
        audio_search_batch = (
            bool(entries)
            and batch_mode == 'audio'
            and all(p in ('Spotify', 'YouTube') for _, p, _ in entries)
            and bool(item_tracks_by_url)
            and all(u in item_tracks_by_url for u, p, _ in entries if p == 'YouTube')
        )
        col_tracks_by_url = {}
        from_collection = False
        raw_col_id = body.get('collection_id')
        if raw_col_id is not None:
            if not isinstance(raw_col_id, str) or not re.fullmatch(r'[a-f0-9]{32}', raw_col_id):
                return jsonify(error='Geçersiz koleksiyon kimliği.'), 400
            with ctx.lock:
                col_job = owned_job(raw_col_id)
            col_file = ctx.DATA / raw_col_id / 'spotify-collection.json'
            if not col_job or not col_file.is_file():
                return jsonify(error='Liste bulunamadı.'), 404
            try:
                col_meta = json.loads(col_file.read_text(encoding='utf-8'))
            except (OSError, json.JSONDecodeError):
                return jsonify(error='Liste bilgileri okunamadı.'), 400
            col_kind = col_job.get('spotify_kind') or col_meta.get('kind')
            if col_kind in ('playlist', 'album') or isinstance(col_meta.get('tracks'), list):
                col_thumb = col_meta.get('thumbnail')
                for tr in (col_meta.get('tracks') or []):
                    if isinstance(tr, dict) and tr.get('url'):
                        col_tracks_by_url[tr['url']] = dict(
                            kind='track',
                            id=tr.get('id') or '',
                            url=tr['url'],
                            title=tr.get('title') or 'Parça',
                            artists=tr.get('artists') or [],
                            artist=tr.get('artist') or '',
                            album=tr.get('album') or '',
                            release_year='',
                            duration=tr.get('duration'),
                            thumbnail=tr.get('thumbnail') or col_thumb,
                            isrc='',
                        )
            if not col_tracks_by_url or not all(u in col_tracks_by_url for u, _, _ in entries):
                return jsonify(error='Listedeki tüm bağlantılar seçilen koleksiyona ait olmalı.'), 400
            from_collection = True
        playlist_audio = bool(entries) and (all_spotify or audio_search_batch or (from_collection and batch_mode == 'audio'))
        if len(values) > 10 and not (all_spotify or from_collection):
            if audio_search_batch and len(values) <= 40:
                pass
            else:
                return jsonify(error='Bir defada 1–10 video bağlantısı ekle.'), 400
        with ctx.lock:
            ent = ctx.owner_entitlements(session['owner'])
            unlimited = bool(ent and ent.get('unlimited'))
            is_plus = bool(ent and ent.get('is_plus'))
            owned_cap = (ent['quotas']['max_owned_jobs'] if is_plus else 140) if ent else 140
            non_sp_cap = (ent['quotas']['max_owned_non_spotify'] if is_plus else 24) if ent else 24
            owned = [j for j in ctx.jobs.values() if j['owner'] == session['owner']]
            owned_non_spotify = sum(1 for j in owned if j.get('platform') != 'Spotify')
            queue_over = ctx.work.maxsize > 0 and ctx.work.qsize() + len(entries) > ctx.work.maxsize
            if (not unlimited and (
                    len(owned) + len(entries) > owned_cap
                    or (not playlist_audio and owned_non_spotify + len(entries) > non_sp_cap))) or len(ctx.jobs) + len(entries) > 400 or queue_over:
                if not is_plus and session['owner'].startswith('member:') and len(ctx.jobs) + len(entries) <= 400 and not queue_over:
                    return ctx.plus_upgrade_response('Free plan işlem sınırı dolu. Ücretsiz Linkten+ ile daha geniş kota kullanabilirsin.')
                return jsonify(error='İşlem sınırı dolu. Devam eden işlemlerden sonra yeniden dene.'), 429
            try:
                ctx.admit_work(session['owner'], len(entries), spotify_audio=playlist_audio)
            except ctx.JoinPrompt as error:
                return ctx.join_response(error)
            except ctx.PlusUpgradePrompt as error:
                return ctx.plus_upgrade_response(error)
            except ValueError as error:
                return jsonify(error=str(error)), 429
            result = []
            for url, platform, selected_video in entries:
                batch_options = None
                if raw_audio_fmt and batch_mode == 'audio' and platform != 'Spotify':
                    batch_options = download_settings({'audio_format': raw_audio_fmt}, mode='audio', platform=platform)
                jid = _create_inspection_job(
                    ctx, url, platform,
                    key=ctx.video_key(url, platform, selected_video if platform == 'X' else None),
                    requested_quality=batch_quality if batch_mode in ('audio', 'video') else None,
                    mode='audio' if (batch_mode == 'audio' or platform == 'Spotify') else 'video',
                    selected_video=selected_video,
                    options=batch_options,
                )
                if playlist_audio and platform != 'Spotify':
                    ctx.jobs[jid]['_collection_audio'] = True
                pre_track = col_tracks_by_url.get(url) or item_tracks_by_url.get(url)
                if pre_track:
                    if platform == 'Spotify':
                        jdir = ctx.DATA / jid
                        jdir.mkdir(exist_ok=True)
                        tpath = jdir / 'spotify-track.json'
                        tpath.write_text(json.dumps(pre_track, ensure_ascii=False), encoding='utf-8')
                        tpath.chmod(0o600)
                    elif platform == 'YouTube' and batch_mode == 'audio':
                        ctx.jobs[jid]['_music_search_track'] = pre_track
                    artist = (pre_track.get('artist') or '').strip()
                    raw_t = (pre_track.get('title') or 'Parça').strip()
                    use_artist_prefix = (platform == 'Spotify') or url.startswith('https://music.youtube.com/')
                    display = f'{artist} - {raw_t}' if use_artist_prefix and artist and artist.lower() != 'spotify' and artist.lower() not in raw_t.lower() else raw_t
                    ctx.jobs[jid].update(
                        title=display,
                        duration=pre_track.get('duration'),
                        thumbnail=pre_track.get('thumbnail'),
                    )
                    ctx.state.save(ctx.jobs[jid])
                result.append(dict(id=jid, url=url, video_index=selected_video))
        return jsonify(items=result), 202

    _search_rate_lock = threading.Lock()
    _search_rate_buckets = {}

    @bp.post(base + '/api/music/search')
    def music_search():
        body = _json_dict(allow_empty=True)
        if body is None:
            return jsonify(error='Geçerli bir JSON gövdesi gönder.'), 400
        query = str(body.get('query') or '').strip()[:140]
        source = str(body.get('source') or 'all').strip().lower()
        if source not in ('all', 'ytm', 'spotify'):
            source = 'all'
        if len(query) < 2:
            return jsonify(error='En az 2 karakterlik şarkı veya sanatçı adı yaz.'), 400
        ip_key = f"ip:{ctx.guest_network()}"
        user_key = f"member:{g.video_user['id']}" if g.video_user else ip_key
        now = ctx.time.monotonic()
        with _search_rate_lock:
            for k in [k for k, v in _search_rate_buckets.items() if not v or now - v[-1] >= 15.0]:
                _search_rate_buckets.pop(k, None)
            ip_hits = [t for t in _search_rate_buckets.get(ip_key, ()) if now - t < 15.0]
            user_hits = ip_hits if user_key == ip_key else [t for t in _search_rate_buckets.get(user_key, ()) if now - t < 15.0]
            if len(ip_hits) >= 20 or len(user_hits) >= 16:
                return jsonify(error='Çok hızlı arama yapıldı. Birkaç saniye bekleyip tekrar dene.'), 429
            ip_hits.append(now)
            _search_rate_buckets[ip_key] = ip_hits
            if user_key != ip_key:
                user_hits.append(now)
                _search_rate_buckets[user_key] = user_hits
            if len(_search_rate_buckets) > 1024:
                oldest = sorted(_search_rate_buckets, key=lambda k: _search_rate_buckets[k][-1])[:256]
                for k in oldest:
                    _search_rate_buckets.pop(k, None)
        res = search_music_tracks(query, source=source, limit=12)
        return jsonify(items=res['items'], spotify_configured=res['spotify_configured'])

    @bp.post(base + '/api/jobs/<job_id>/cancel')
    def cancel_job(job_id):
        rmtree_dir = False
        with ctx.lock:
            job = owned_job(job_id)
            if not job:
                return jsonify(error='İşlem bulunamadı.'), 404
            if job['status'] in ('complete', 'error', 'cancelled') and job.get('_action') != 'preview':
                return jsonify(error='Bu işlem zaten tamamlandı.'), 409
            job['cancel_requested'] = True
            in_worker_state = job['status'] in ('inspecting', 'downloading', 'cancelling')
            discarded = 0 if in_worker_state else ctx.work.discard(job_id)
            active_now = in_worker_state or (job.get('_action') == 'preview' and not discarded)
            job['status'] = 'cancelling' if active_now else 'cancelled'
            job['updated'] = ctx.time.time()
            if job['status'] == 'cancelled':
                job['_action'] = None
                ctx.accounts.finish_job(job_id, 'cancelled', job)
                rmtree_dir = True
            ctx.state.save(job)
        ctx.clear_ephemeral_cookies(job_id)
        ctx.cancel_prewarm(job_id)
        if rmtree_dir:
            shutil.rmtree(ctx.DATA / job_id, ignore_errors=True)
        if getattr(ctx, 'remote_worker', None) and ctx.remote_worker.enabled():
            ctx.remote_worker.cancel_job(job_id)
        return jsonify(ok=True), 202

    @bp.post(base + '/api/jobs/<job_id>/dismiss')
    def dismiss_job(job_id):
        rmtree_dir = False
        cancel_prewarm_now = False
        was_active = False
        with ctx.lock:
            job = owned_job(job_id)
            if not job:
                return jsonify(error='İşlem bulunamadı.'), 404
            in_worker_state = job['status'] in ('inspecting', 'downloading', 'cancelling')
            discarded = 0 if in_worker_state else ctx.work.discard(job_id)
            if in_worker_state or (job.get('_action') == 'preview' and not discarded):
                was_active = True
                job['cancel_requested'] = True
                job['dismiss_requested'] = True
                job['status'] = 'cancelling'
                job['updated'] = ctx.time.time()
                ctx.state.save(job)
            else:
                cancel_prewarm_now = True
                ctx.jobs.pop(job_id, None)
                ctx.state.delete(job_id)
                if job['status'] not in ('complete', 'error'):
                    ctx.accounts.finish_job(job_id, 'cancelled', job)
                rmtree_dir = True
        ctx.clear_ephemeral_cookies(job_id)
        if cancel_prewarm_now:
            ctx.cancel_prewarm(job_id)
        if rmtree_dir:
            shutil.rmtree(ctx.DATA / job_id, ignore_errors=True)
        if getattr(ctx, 'remote_worker', None) and ctx.remote_worker.enabled():
            if was_active:
                ctx.remote_worker.cancel_job(job_id)
            else:
                ctx.remote_worker.cleanup_job(job_id)
        return jsonify(ok=True)

    @bp.post(base + '/api/queue/clear')
    def clear_finished():
        body = _json_dict(allow_empty=True)
        if body is None:
            return jsonify(error='Geçerli bir JSON gövdesi gönder.'), 400
        include_ready = body.get('include_ready') is True
        exclude_id = body.get('exclude_id') if isinstance(body.get('exclude_id'), str) else ''
        removable = ('complete', 'error', 'cancelled', 'ready') if include_ready else ('complete', 'error', 'cancelled')
        cleared_keys = []
        with ctx.lock:
            for key, job in list(ctx.jobs.items()):
                if key == exclude_id:
                    continue
                if job['owner'] == session.get('owner') and job['status'] in removable:
                    if job.get('_action'):
                        continue
                    ctx.work.discard(key)
                    ctx.jobs.pop(key, None)
                    ctx.state.delete(key)
                    cleared_keys.append(key)
        remote_enabled = bool(getattr(ctx, 'remote_worker', None) and ctx.remote_worker.enabled())
        for key in cleared_keys:
            ctx.clear_ephemeral_cookies(key)
            ctx.cancel_prewarm(key)
            shutil.rmtree(ctx.DATA / key, ignore_errors=True)
            if remote_enabled:
                ctx.remote_worker.cleanup_job(key)
        return jsonify(ok=True, count=len(cleared_keys))

    @bp.post(base + '/api/queue/retry-failed')
    def retry_failed_queue():
        count = 0
        with ctx.lock:
            owner = session.get('owner')
            failed = sorted(
                (j for j in ctx.jobs.values()
                 if j.get('owner') == owner and j.get('status') == 'error'
                 and not ctx.job_expired(j)),
                key=lambda j: j.get('_order', j.get('updated', 0)),
            )
            if not failed:
                return jsonify(ok=True, count=0), 200
            free_slots = max(0, ctx.work.maxsize - ctx.work.qsize()) if ctx.work.maxsize > 0 else len(failed)
            to_retry = failed[:min(len(failed), free_slots, 100)]
            if not to_retry:
                return jsonify(error='İndirme sırası dolu. Biraz sonra tekrar dene.'), 429
            all_spotify = all(j.get('platform') == 'Spotify' or j.get('_collection_audio') for j in to_retry)
            try:
                ctx.admit_work(owner, len(to_retry), spotify_audio=all_spotify)
            except ctx.JoinPrompt as error:
                return ctx.join_response(error)
            except ctx.PlusUpgradePrompt as error:
                return ctx.plus_upgrade_response(error)
            except ValueError as error:
                return jsonify(error=str(error)), 429
            for job in to_retry:
                jid = job['id']
                selected = job.get('quality') or job.get('requested_quality')
                if job.get('platform') == 'Spotify' and selected not in AUDIO_RATES:
                    selected = 320
                job.update(
                    status='queued', phase='queued', progress=0, error=None,
                    cancel_requested=False, retry_count=0,
                    auto_prepare=(selected is not None or job.get('_photo_retry_target') == 'photos'),
                    requested_quality=selected,
                    timings={}, updated=ctx.time.time(), error_kind=None,
                    error_code=None, retryable=False,
                )
                for field in ('_parts', 'downloaded_bytes', 'total_bytes', 'speed', 'eta',
                              '_resolved_youtube_url', '_matched_youtube_id', 'subtitle_file',
                              'sponsorblock_segments', 'sponsorblock_removed_seconds'):
                    job.pop(field, None)
                ctx.accounts.finish_job(jid, 'queued', job)
                ctx.work.put_nowait((jid, 'inspect'))
                count += 1
        return jsonify(ok=True, count=count), 202

    _archive_build_sem = threading.Semaphore(2)
    _archive_stream_sem = threading.Semaphore(4)
    _archive_state_lock = threading.Lock()
    _archive_active_by_owner = {}
    _archive_active_guests = 0
    _archive_reserved_bytes = 0
    _ARCHIVE_MAX_PER_OWNER = 1
    _ARCHIVE_MAX_GUESTS = 1

    @bp.get(base + '/api/queue/archive')
    def queue_archive():
        nonlocal _archive_active_guests, _archive_reserved_bytes
        raw_ids = (request.args.get('ids') or '').strip()
        wanted_ids = None
        if raw_ids:
            parts = [p.strip() for p in raw_ids.split(',') if p.strip()]
            if not 1 <= len(parts) <= 100 or not all(re.fullmatch(r'[a-f0-9]{32}', p) for p in parts):
                return jsonify(error='Geçerli dosya listesi belirtilmedi.'), 400
            wanted_ids = list(dict.fromkeys(parts))
        exclude_id = (request.args.get('exclude_id') or '').strip()
        raw_name = (request.args.get('name') or '').strip()
        cleaned_name = re.sub(r'[^\w .\[\]-]', '', raw_name)[:80].strip() if raw_name else ''
        archive_stem = (
            branded_stem(cleaned_name, include_brand=True, max_len=80)
            if cleaned_name else 'Linkten-Indirme-Listesi'
        )
        archive_fallback = re.sub(r'[^A-Za-z0-9 ._\[\]-]', '', archive_stem).strip() or 'Linkten-Indirme-Listesi'

        files_to_pack = []
        with ctx.lock:
            owner = session.get('owner')
            if wanted_ids is not None:
                candidates = [ctx.jobs.get(jid) for jid in wanted_ids]
            else:
                candidates = sorted(
                    (j for j in ctx.jobs.values() if j.get('owner') == owner),
                    key=lambda j: j.get('_order', j.get('updated', 0)),
                )
            for job in candidates:
                if not job or job.get('owner') != owner or job.get('id') == exclude_id:
                    continue
                if job.get('status') != 'complete' or ctx.job_expired(job) or job.get('media_type') == 'image':
                    continue
                ext = extension(job)
                target = ctx.DATA / job['id'] / ('video.' + ext)
                if target.is_file():
                    files_to_pack.append((job, target, None))
                elif job.get('_oci_ready') and ctx.oci_downloads is not None and job.get('_expires_at'):
                    files_to_pack.append((job, None, job.get('_oci_source_job_id') or job['id']))

        if not files_to_pack:
            return jsonify(error='İndirilecek hazır dosya bulunamadı.'), 404
        if len(files_to_pack) == 1:
            return serve_job_file(files_to_pack[0][0]['id'])

        total_bytes = 0
        max_oci_part = 0
        for job, target, oci_id in files_to_pack:
            if target and target.is_file():
                try:
                    part_size = target.stat().st_size
                except OSError:
                    part_size = int(job.get('size') or 0)
            else:
                part_size = max(0, int(job.get('size') or 0))
                if oci_id:
                    max_oci_part = max(max_oci_part, part_size)
            total_bytes += part_size
        if total_bytes > 5 * 1024 ** 3:
            return jsonify(error='Toplu ZIP arşivi bir defada en fazla 5 GB olabilir.'), 413
        reserve_total = total_bytes + max_oci_part
        disposition = (
            f'attachment; filename="{archive_fallback}.zip"; '
            f"filename*=UTF-8''{quote(archive_stem + '.zip')}"
        )
        if request.method == 'HEAD':
            try:
                free_bytes = shutil.disk_usage(ctx.DATA).free
            except OSError:
                free_bytes = reserve_total + getattr(ctx, 'MIN_FREE_BYTES', 0)
            with _archive_state_lock:
                pending_reserved = _archive_reserved_bytes
            if free_bytes - (pending_reserved + reserve_total) < getattr(ctx, 'MIN_FREE_BYTES', 0):
                return jsonify(error='Sunucu geçici alanı şu an dolu. Biraz sonra tekrar dene.'), 507
            return Response(
                b'',
                mimetype='application/zip',
                headers={
                    'Content-Disposition': disposition,
                    'Cache-Control': 'private, no-store',
                },
            )

        owner_key = str(owner or '')
        is_guest = (not g.video_user) or owner_key.startswith('guest:')
        if not _archive_stream_sem.acquire(blocking=False):
            return jsonify(error='Başka bir toplu ZIP hazırlanıyor. Biraz sonra tekrar dene.'), 429
        if not _archive_build_sem.acquire(blocking=False):
            _archive_stream_sem.release()
            return jsonify(error='Başka bir toplu ZIP hazırlanıyor. Biraz sonra tekrar dene.'), 429

        with _archive_state_lock:
            if _archive_active_by_owner.get(owner_key, 0) >= _ARCHIVE_MAX_PER_OWNER:
                _archive_build_sem.release()
                _archive_stream_sem.release()
                return jsonify(error='Aynı anda yalnızca bir toplu ZIP indirebilirsin.'), 429
            if is_guest and _archive_active_guests >= _ARCHIVE_MAX_GUESTS:
                _archive_build_sem.release()
                _archive_stream_sem.release()
                return jsonify(error='Başka bir toplu ZIP hazırlanıyor. Biraz sonra tekrar dene.'), 429
            try:
                cur_free = shutil.disk_usage(ctx.DATA).free
            except OSError:
                cur_free = _archive_reserved_bytes + reserve_total + getattr(ctx, 'MIN_FREE_BYTES', 0)
            if cur_free - (_archive_reserved_bytes + reserve_total) < getattr(ctx, 'MIN_FREE_BYTES', 0):
                _archive_build_sem.release()
                _archive_stream_sem.release()
                return jsonify(error='Sunucu geçici alanı şu an dolu. Biraz sonra tekrar dene.'), 507
            _archive_active_by_owner[owner_key] = _archive_active_by_owner.get(owner_key, 0) + 1
            if is_guest:
                _archive_active_guests += 1
            _archive_reserved_bytes += reserve_total

        tmp_path = None
        cleaned = False
        build_released = False
        stream_released = False
        reserved_held = reserve_total

        def release_build(actual_zip_size=None):
            nonlocal build_released, reserved_held, _archive_reserved_bytes
            if not build_released:
                build_released = True
                _archive_build_sem.release()
            if actual_zip_size is not None:
                with _archive_state_lock:
                    delta = actual_zip_size - reserved_held
                    _archive_reserved_bytes = max(0, _archive_reserved_bytes + delta)
                    reserved_held = actual_zip_size

        def cleanup_tmp():
            nonlocal cleaned, stream_released, reserved_held, _archive_active_guests, _archive_reserved_bytes
            if not cleaned:
                cleaned = True
                if tmp_path:
                    try:
                        os.unlink(tmp_path)
                    except OSError:
                        pass
            release_build()
            if not stream_released:
                stream_released = True
                with _archive_state_lock:
                    left = _archive_active_by_owner.get(owner_key, 0) - 1
                    if left <= 0:
                        _archive_active_by_owner.pop(owner_key, None)
                    else:
                        _archive_active_by_owner[owner_key] = left
                    if is_guest:
                        _archive_active_guests = max(0, _archive_active_guests - 1)
                    _archive_reserved_bytes = max(0, _archive_reserved_bytes - reserved_held)
                    reserved_held = 0
                _archive_stream_sem.release()

        try:
            tmp_fd, tmp_path = tempfile.mkstemp(prefix='akis-queue-', suffix='.zip', dir=str(ctx.DATA))
            os.close(tmp_fd)
        except Exception:
            cleanup_tmp()
            raise

        try:
            used_arcnames = set()
            packed_count = 0
            with zipfile.ZipFile(tmp_path, 'w', compression=zipfile.ZIP_STORED, allowZip64=True) as zf:
                for job, target, oci_id in files_to_pack:
                    _, filename, _ = download_details(job)
                    stem, dot, ext = filename.rpartition('.')
                    if not dot:
                        stem, ext = filename, 'mp3'
                    candidate = filename
                    suffix = 2
                    while candidate.lower() in used_arcnames:
                        candidate = f'{stem} ({suffix}).{ext}'
                        suffix += 1
                    arcname = candidate
                    wrote = False
                    if target is not None:
                        try:
                            zf.write(target, arcname=arcname)
                            wrote = True
                        except FileNotFoundError:
                            continue
                    elif oci_id:
                        dl_url = ctx.oci_downloads.download_url(oci_id, job.get('_expires_at'))
                        if not dl_url:
                            continue
                        part_fd, part_path = tempfile.mkstemp(prefix='akis-oci-part-', dir=str(ctx.DATA))
                        os.close(part_fd)
                        try:
                            with urllib.request.urlopen(dl_url, timeout=180) as resp, open(part_path, 'wb') as out_f:
                                shutil.copyfileobj(resp, out_f, length=256 * 1024)
                            zf.write(part_path, arcname=arcname)
                            wrote = True
                        except Exception:
                            continue
                        finally:
                            try:
                                os.unlink(part_path)
                            except OSError:
                                pass
                    if wrote:
                        used_arcnames.add(arcname.lower())
                        packed_count += 1
                        if g.video_user:
                            ctx.accounts.record_download(g.video_user['id'], job['id'], job)
            zip_size = os.path.getsize(tmp_path)
        except Exception:
            cleanup_tmp()
            raise
        if packed_count == 0 or zip_size == 0:
            cleanup_tmp()
            return jsonify(error='İndirilecek hazır dosya bulunamadı.'), 404

        release_build(actual_zip_size=zip_size)
        started_stream = ctx.time.monotonic()
        max_stream_s = max(120.0, min(1800.0, float(zip_size) / (64 * 1024)))

        def generate():
            try:
                with open(tmp_path, 'rb') as fh:
                    while True:
                        if ctx.time.monotonic() - started_stream > max_stream_s:
                            break
                        chunk = fh.read(262144)
                        if not chunk:
                            break
                        yield chunk
            finally:
                cleanup_tmp()

        response = Response(
            stream_with_context(generate()),
            mimetype='application/zip',
            headers={
                'Content-Disposition': disposition,
                'Content-Length': str(zip_size),
                'Cache-Control': 'private, no-store',
            },
        )
        response.call_on_close(cleanup_tmp)
        return response

    @bp.post(base + '/api/history/delete')
    def delete_history():
        body = _json_dict(allow_empty=False)
        if body is None:
            return jsonify(error='Geçerli bir JSON gövdesi gönder.'), 400
        job_id = body.get('id')
        if not isinstance(job_id, str) or not re.fullmatch('[a-f0-9]{32}', job_id):
            return jsonify(error='Geçerli bir geçmiş kaydı seç.'), 400
        ctx.accounts.delete_history(g.video_user['id'], job_id)
        return jsonify(ok=True)

    @bp.get('/internal/video-statistics')
    def video_statistics():
        if (request.remote_addr not in ('127.0.0.1', '::1')
                or not ctx.MEMBERS_ADMIN_KEY
                or not hmac.compare_digest(request.headers.get('X-Members-Key', ''), ctx.MEMBERS_ADMIN_KEY)):
            return jsonify(error='Forbidden'), 403
        result = ctx.accounts.statistics()
        disk = shutil.disk_usage(ctx.DATA)
        with ctx.lock:
            statuses = {
                name: sum(j['status'] == name for j in ctx.jobs.values())
                for name in ('queued', 'inspecting', 'downloading', 'ready')
            }
        result['health'] = dict(
            status='ok' if disk.free >= 3 * 1024**3 else 'low_disk',
            disk_total=disk.total,
            disk_used=disk.used,
            disk_free=disk.free,
            queue=ctx.work.qsize(),
            capacity=ctx.work.maxsize,
            active=statuses['inspecting'] + statuses['downloading'],
            ready=statuses['ready'],
            worker_alive=ctx.worker_thread.is_alive(),
            checked=ctx.time.time(),
        )
        return jsonify(result)

    @bp.get(base + '/api/history')
    def download_history():
        try:
            offset = int(request.args.get('offset', '0'))
            if offset < 0 or offset > 1000000:
                raise ValueError()
        except ValueError:
            return jsonify(error='Geçerli bir sayfa seç.'), 400
        period = request.args.get('period', 'all')
        kind = request.args.get('kind', 'all')
        if period not in ('all', 'today', '7', '30') or kind not in ('all', 'video', 'audio', 'image'):
            return jsonify(error='Geçerli bir tarih ve dosya türü seç.'), 400
        since = 0
        if period == 'today':
            # Use the member's configured browser offset for their calendar day.
            try:
                zone = int(request.args.get('tz', '0'))
                if not -840 <= zone <= 840:
                    raise ValueError()
            except ValueError:
                return jsonify(error='Geçerli bir saat dilimi seç.'), 400
            now = ctx.time.time()
            since = ((now - zone * 60) // 86400) * 86400 + zone * 60
        elif period != 'all':
            since = ctx.time.time() - int(period) * 86400
        rows, has_more = ctx.accounts.download_history(
            g.video_user['id'],
            offset,
            request.args.get('q', ''),
            request.args.get('platform', 'all'),
            since,
            kind,
        )
        return jsonify(items=mark_history_available(ctx, g.video_user['id'], rows), has_more=has_more)

    _SHARE_TOKEN_RE = re.compile(r'^[A-Za-z0-9_-]{12,80}$')

    @bp.post(base + '/api/jobs/<job_id>/share')
    def create_job_share(job_id):
        if not g.video_user:
            return jsonify(error='Paylaşım bağlantısı oluşturmak için giriş yapmalısın.'), 401
        with ctx.lock:
            job = owned_job(job_id)
            if not job:
                return jsonify(error='İşlem bulunamadı.'), 404
            if job.get('status') != 'complete' or ctx.job_expired(job):
                return jsonify(error='Yalnızca tamamlanmış ve geçerli dosyalar paylaşılabilir.'), 409
            if job.get('media_type') == 'image':
                return jsonify(error='Fotoğraf galerileri için doğrudan ZIP indirmeyi kullan.'), 409
            ext = extension(job)
            now = ctx.time.time()
            raw_exp = float(job.get('_expires_at') or 0)
            expires_at = min(now + 86400, raw_exp) if raw_exp > now else (now + 86400)
            token = secrets.token_urlsafe(24)
            ctx.state.create_share(
                token,
                job_id,
                session['owner'],
                title=job.get('download_name') or job.get('title') or 'Dosya',
                platform=job.get('platform') or 'Medya',
                media_type=job.get('media_type') or 'video',
                mode=job.get('mode') or 'video',
                ext=ext,
                size=job.get('size') or 0,
                expires_at=expires_at,
            )
        return jsonify(ok=True, token=token, url=f'{base}/s/{token}', expires_at=expires_at), 201

    @bp.delete(base + '/api/shares/<token>')
    def revoke_job_share(token):
        if not g.video_user:
            return jsonify(error='Paylaşımı iptal etmek için giriş yapmalısın.'), 401
        if not _SHARE_TOKEN_RE.fullmatch(str(token or '')):
            return jsonify(error='Paylaşım bağlantısı bulunamadı.'), 404
        outcome = ctx.state.revoke_share(token, session['owner'])
        if outcome == 'forbidden':
            return jsonify(error='Bu paylaşım bağlantısını iptal etme yetkin yok.'), 403
        if outcome != 'ok':
            return jsonify(error='Paylaşım bağlantısı bulunamadı.'), 404
        return jsonify(ok=True), 200

    def _resolve_share_target(token):
        if not _SHARE_TOKEN_RE.fullmatch(str(token or '')):
            return None, None, None
        share = ctx.state.get_share(token)
        if not share:
            return None, None, None
        job_id = share['job_id']
        ext = share['ext'] or 'mp4'
        with ctx.lock:
            job = ctx.jobs.get(job_id)
        if job and (job.get('status') != 'complete' or job.get('cancel_requested')):
            return None, None, None
        target = ctx.DATA / job_id / ('video.' + ext)
        has_local = target.is_file() and target.stat().st_size > 0
        has_oci = bool(job and ctx.oci_downloads is not None and job.get('_expires_at') and (job.get('_oci_ready') or has_local))
        if not has_local and not has_oci:
            return None, None, None
        return share, target if has_local else None, job

    def _share_not_found():
        if getattr(g, 'video_user', None) is None:
            viewer = ctx.accounts.authenticate(ctx.request_cookie_token())
            if viewer:
                g.video_user = viewer
        base_href = (base.rstrip('/') + '/') if base else '/'
        return Response(
            profile_view.render_not_found(
                title='Paylaşım bulunamadı · Linkten',
                heading='Bu paylaşım bağlantısı artık geçerli değil',
                description='Bağlantının 24 saatlik süresi dolmuş veya sahibi tarafından iptal edilmiş olabilir.',
                base_href=base_href,
                lang=i18n.get_request_lang(),
            ),
            status=404,
            mimetype='text/html',
            headers={'X-Robots-Tag': 'noindex, nofollow', 'Vary': 'Cookie, Accept-Language'},
        )

    @bp.get(base + '/s/<token>')
    def share_page(token):
        if getattr(g, 'video_user', None) is None:
            viewer = ctx.accounts.authenticate(ctx.request_cookie_token())
            if viewer:
                g.video_user = viewer
        share, _target, job = _resolve_share_target(token)
        if not share:
            return _share_not_found()
        title_esc = _html.escape(share['title'])
        platform_esc = _html.escape(share['platform'])
        ext_esc = _html.escape(share['ext'].upper())
        is_audio = share.get('mode') == 'audio'
        size_val = int(share['size'] or 0)
        if size_val >= 1024 * 1024:
            size_text = f'{size_val / (1024 * 1024):.1f}'.replace('.', ',') + ' MB'
        elif size_val > 0:
            size_text = f'{max(1, size_val // 1024)} KB'
        else:
            size_text = ''
        size_esc = _html.escape(size_text)

        rem_s = max(0, int(float(share.get('expires_at') or 0) - ctx.time.time()))
        share_lang = i18n.get_request_lang()
        if rem_s >= 7200:
            expiry_text = i18n.t('share.hours_left', share_lang, default='{hours} sa kaldı', hours=rem_s // 3600)
        elif rem_s >= 3600:
            mins = (rem_s % 3600) // 60
            expiry_text = (
                i18n.t('share.one_hour_mins_left', share_lang, default='1 sa {mins} dk kaldı', mins=mins)
                if mins else
                i18n.t('share.one_hour_left', share_lang, default='1 sa kaldı')
            )
        elif rem_s >= 60:
            expiry_text = i18n.t('share.mins_left', share_lang, default='{mins} dk kaldı', mins=rem_s // 60)
        else:
            expiry_text = i18n.t('share.expiring_soon', share_lang, default='Az süre kaldı')
        expiry_esc = _html.escape(expiry_text)

        raw_thumb = (job or {}).get('thumbnail') or ''
        thumb_esc = _html.escape(raw_thumb) if isinstance(raw_thumb, str) and raw_thumb.startswith('https://') else ''
        raw_dur = (job or {}).get('duration')
        dur_text = ''
        if isinstance(raw_dur, (int, float)) and raw_dur > 0:
            total_s = int(round(raw_dur))
            h, rem = divmod(total_s, 3600)
            m, s = divmod(rem, 60)
            dur_text = f'{h}:{m:02d}:{s:02d}' if h else f'{m}:{s:02d}'
        raw_q = (job or {}).get('quality')
        q_text = ''
        if raw_q == 'best':
            q_text = i18n.t('share.quality_source', share_lang, default='Kaynak')
        elif raw_q == 'lossless':
            q_text = i18n.t('share.quality_lossless', share_lang, default='Kayıpsız')
        elif isinstance(raw_q, int):
            q_text = f'{raw_q} kbps' if is_audio else f'{raw_q}p'

        fact_items = [ext_esc]
        if q_text:
            fact_items.insert(0, _html.escape(q_text))
        if dur_text:
            fact_items.append(_html.escape(dur_text))
        if size_esc:
            fact_items.append(size_esc)
        if (job or {}).get('sponsorblock'):
            fact_items.append('SponsorBlock')
        facts_html = ''.join(f'<span class="share-fact">{item}</span>' for item in fact_items)

        file_url = _html.escape(f'{base}/s/{token}/file')
        inline_url = _html.escape(f'{base}/s/{token}/file?inline=1')
        base_href = (base.rstrip('/') + '/') if base else '/'
        page_ambient = (
            f'<img class="ambient-scene is-ready" src="{thumb_esc}" alt="" referrerpolicy="no-referrer">'
            if thumb_esc else ''
        )
        card_ambient = (
            f'<div class="share-ambient-stage" aria-hidden="true"><img class="share-ambient-img" src="{thumb_esc}" alt="" referrerpolicy="no-referrer"></div>'
            if thumb_esc else ''
        )
        if is_audio:
            cover_html = (
                f'<img class="share-audio-cover" src="{thumb_esc}" alt="" referrerpolicy="no-referrer">'
                if thumb_esc
                else '<div class="share-audio-cover share-audio-cover-fallback" aria-hidden="true"><svg viewBox="0 0 24 24" width="28" height="28"><path d="M9 18V5l12-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="18" cy="16" r="3"/></svg></div>'
            )
            media_stage = (
                f'<div class="share-media-stage share-audio-stage">'
                f'<div class="share-audio-head">{cover_html}'
                f'<div class="share-audio-info"><span class="share-audio-kicker">{platform_esc} · {ext_esc}</span>'
                f'<strong>{title_esc}</strong></div></div>'
                f'<audio class="share-audio-player" controls preload="metadata" src="{inline_url}"></audio>'
                f'</div>'
            )
        else:
            poster_attr = f' poster="{thumb_esc}"' if thumb_esc else ''
            media_stage = (
                f'<div class="share-media-stage share-video-stage">'
                f'<video class="share-video-player" controls playsinline preload="metadata"{poster_attr} src="{inline_url}"></video>'
                f'</div>'
            )

        body_classes = 'share-page has-scene-ambient' if thumb_esc else 'share-page'
        card_classes = 'auth-surface glass share-card has-ambient' if thumb_esc else 'auth-surface glass share-card'
        size_badge = f'<span class="share-cta-size">{size_esc}</span>' if size_esc else ''
        s_share = i18n.t('share.title_badge', share_lang, default='Paylaşım')
        s_home_aria = i18n.t('share.home_aria', share_lang, default='Linkten ana sayfa')
        s_theme_aria = i18n.t('theme.to_light', share_lang, default='Açık temaya geç')
        s_dl = i18n.t('share.download_file', share_lang, default='Dosyayı indir')
        s_go = i18n.t('share.go_home', share_lang, default='Linkten’e git')
        s_foot = i18n.t('share.footer_note', share_lang, default='Geçici paylaşım bağlantısı · Süre dolduğunda dosya otomatik silinir.')
        body = f"""<!doctype html>
<html lang="{_html.escape(share_lang)}">
<head>
  <meta charset="utf-8">
  <base href="{_html.escape(base_href)}">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="robots" content="noindex, nofollow">
  <meta name="theme-color" content="#08090b">
  <title>{title_esc} · {s_share} · Linkten</title>
  <link rel="icon" type="image/svg+xml" href="static/linkten.svg?v=1442673">
  <script src="static/i18n.js?v=2626874"></script>
  <script src="static/theme.js?v=7419219"></script>
  <link rel="stylesheet" href="static/style.css?v=5280011">
</head>
<body class="{body_classes}">
  <div class="ambient" aria-hidden="true">
    {page_ambient}
    <div class="ambient-halo"></div>
    <div class="ambient-arc"></div>
  </div>
  <header>
    <a class="brand" href="./" aria-label="{s_home_aria}">
      <img src="static/linkten.svg?v=1442673" width="36" height="36" alt="">Linkten
    </a>
    <div class="header-right">
      <button class="quiet theme-toggle" type="button" data-theme-toggle aria-label="{s_theme_aria}" title="{s_theme_aria}">
        <svg class="icon-sun" viewBox="0 0 24 24" width="17" height="17" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M4.93 4.93l1.41 1.41m11.32 11.32 1.41 1.41M2 12h2m16 0h2M4.93 19.07l1.41-1.41m11.32-11.32 1.41-1.41"/></svg>
        <svg class="icon-moon" viewBox="0 0 24 24" width="17" height="17" aria-hidden="true"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8Z"/></svg>
      </button>
    </div>
  </header>
  <main id="main" class="share-main">
    <section class="{card_classes}" aria-labelledby="shareTitle">
      {card_ambient}
      <div class="share-content">
        <div class="share-top-bar">
          <span class="share-platform-pill">{platform_esc}</span>
          <span class="share-expiry-pill">
            <svg viewBox="0 0 24 24" width="13" height="13" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></svg>
            {expiry_esc}
          </span>
        </div>
        {media_stage}
        <div class="share-details">
          <h1 id="shareTitle" class="share-title">{title_esc}</h1>
          <div class="share-facts">{facts_html}</div>
          <div class="share-actions">
            <a class="button share-download-cta" href="{file_url}" download>
              <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path d="M12 3v12m-5-5 5 5 5-5M5 20h14" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round"/></svg>
              <span>{s_dl}</span>
              {size_badge}
            </a>
            <a class="quiet share-home-cta" href="./">
              <span>{s_go}</span>
              <svg viewBox="0 0 24 24" width="14" height="14" aria-hidden="true"><path d="M5 12h14m-5-5 5 5-5 5" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>
            </a>
          </div>
          <p class="share-footnote">{s_foot}</p>
        </div>
      </div>
    </section>
  </main>
</body>
</html>"""
        body = i18n.inject_html_bundle(body, share_lang)
        return Response(body, mimetype='text/html', headers={'X-Robots-Tag': 'noindex, nofollow', 'Vary': 'Cookie, Accept-Language'})

    @bp.route(base + '/s/<token>/file', methods=['GET', 'HEAD'])
    def share_file(token):
        share, target, job = _resolve_share_target(token)
        if not share:
            return jsonify(error='Paylaşım bağlantısı geçersiz veya süresi dolmuş.'), 404
        inline = request.args.get('inline') == '1'
        fake_job = {
            'id': share['job_id'],
            'title': share['title'],
            'download_name': '',
            'mode': share['mode'],
            'audio_format': share['ext'] if share['mode'] == 'audio' else 'mp3',
        }
        mime, filename, disposition = download_details(fake_job, inline=inline)
        has_oci = bool(job and ctx.oci_downloads is not None and job.get('_oci_ready'))
        if target is not None and (inline or not has_oci or request.method != 'GET'):
            return send_media_file(
                ctx, f'/_video_files/{share["job_id"]}/video.{share["ext"]}', target, mime, inline, filename,
                disposition=disposition,
            )
        oci_id = (job.get('_oci_source_job_id') or share['job_id']) if job else share['job_id']
        expires = (job.get('_expires_at') if job else None) or share['expires_at']
        location = ctx.oci_downloads.download_url(oci_id, expires) if ctx.oci_downloads else None
        if location:
            return redirect(location)
        if target is not None:
            return send_media_file(
                ctx, f'/_video_files/{share["job_id"]}/video.{share["ext"]}', target, mime, inline, filename,
                disposition=disposition,
            )
        return jsonify(error='Dosya artık mevcut değil.'), 404

    @bp.get(base + '/api/jobs/<job_id>/file')
    def file(job_id):
        return serve_job_file(job_id)

    @bp.get(base + '/api/jobs/<job_id>/watch')
    def watch_file(job_id):
        return serve_job_file(job_id, inline=True)

    ctx.send_media_file = send_media_file
    ctx.owned_job = owned_job
    ctx.public_job = public_job
    def start_mixed_photos_download(job_id):
        with ctx.lock:
            job = owned_job(job_id)
            if not job or ctx.job_expired(job):
                return jsonify(error='İşlem bulunamadı veya süresi doldu.'), 404
            if job['status'] != 'ready' or not job.get('mixed_photo_count'):
                return jsonify(error='Fotoğraf listesi hazır değil.'), 400
            if not (ctx.DATA / job_id / 'source-photos.json').is_file():
                return jsonify(error='Fotoğraf listesi yenilenmeli. Tekrar paylaş.'), 409
            try:
                ctx.admit_work(session['owner'], count_budget=False)
            except ctx.JoinPrompt as error:
                return ctx.join_response(error)
            except ctx.PlusUpgradePrompt as error:
                return ctx.plus_upgrade_response(error)
            except ValueError as error:
                return jsonify(error=str(error)), 429
            ctx.cancel_prewarm(job_id)
            job.update(status='queued', phase='queued', progress=0, updated=ctx.time.time(), _photo_retry_target='photos')
            ctx.work.put_nowait((job_id, 'photos'))
        return jsonify(ok=True, accepted='yes'), 202

    ctx.enqueue_inspection = enqueue_inspection
    ctx.download_job = download
    ctx.start_mixed_photos_download = start_mixed_photos_download
    ctx.serve_job_file = serve_job_file
    ctx.app.register_blueprint(bp)
