"""Queue, inspection, download, preview, history, statistics, and media delivery routes for Linkten."""

import hmac
import html as _html
import json
import math
import os
import re
import secrets
import select
import shutil
import socket
import struct
import tempfile
import threading
import time
from urllib.parse import quote, urlsplit
import urllib.request
import zipfile

from flask import Blueprint, Response, g, jsonify, redirect, request, send_file, session, stream_with_context

from . import i18n
from . import subscriptions
from .download_settings import settings as download_settings
from .media import (
    AUDIO_FORMATS, AUDIO_QUALITIES, AUDIO_RATES,
    branded_stem, build_content_disposition, download_details, extension,
    extract_audio_tracks, extract_chapters, extract_subtitles,
)
from . import profile_view
from . import seo
from .shortcut_details import alternatives, resolve_quality
from .spotify_media import (
    MUSIC_COVER_HOSTS, USER_AGENT as _COVER_USER_AGENT,
    _safe_urlopen as _safe_cover_urlopen,
    canonical_spotify_url, parse_spotify_url, search_music_tracks,
)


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
    response.headers['Cache-Control'] = cache_control or 'private, no-store'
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
    ('mute_audio', False),
    ('clip_format', 'mp4'),
    ('audio_lang', None),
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


_GLOBAL_JOB_LIMIT = 400
_COMPLETE_EVICT_AGE = 300.0
_READY_EVICT_AGE = 600.0
_SEARCH_TRACK_TTL = 1800
_SHARE_MAX_ACTIVE = 20
_SHARE_MAX_DOWNLOADS = 100
_LOOPBACK_PEERS = frozenset(('127.0.0.1', '::1', '::ffff:127.0.0.1'))


def _normalize_search_track_fields(item, *, url_override=None, platform=None):
    """Canonicalize every client-round-tripped music-search track field identically for signing and verification."""
    raw_url = str(url_override if url_override is not None else (item.get('url') or '')).strip()
    sp = parse_spotify_url(raw_url)
    if sp and sp[0] == 'track':
        url = canonical_spotify_url('track', sp[1])
        tid = sp[1]
    else:
        url = raw_url
        tid = _strip_control_chars(item.get('id'))[:32]
    title = _strip_control_chars(item.get('title'))[:200]
    artist = _strip_control_chars(item.get('artist'))[:160]
    album = _strip_control_chars(item.get('album'))[:160]
    dur_raw = item.get('duration')
    dur = None
    if isinstance(dur_raw, (int, float)) and not isinstance(dur_raw, bool) and math.isfinite(float(dur_raw)) and 0 < float(dur_raw) <= 7200:
        dur = round(float(dur_raw), 3)
    thumb = item.get('thumbnail')
    if isinstance(thumb, str) and thumb.startswith('https://') and len(thumb) <= 500:
        host = (urlsplit(thumb).hostname or '').lower()
        if host not in MUSIC_COVER_HOSTS:
            thumb = None
    else:
        thumb = None
    artists = [
        cleaned[:80]
        for a in (item.get('artists') or [])
        if isinstance(a, str) and (cleaned := _strip_control_chars(a))
    ][:8]
    if not artists and artist:
        artists = [artist]
    return url, tid, title, artist, artists, album, dur, thumb


def _search_track_canonical(url, title, artist, duration, exp, *, artists=None, album='', thumbnail=None, tid=''):
    dur_str = '' if duration is None else f'{round(float(duration), 3):.3f}'
    payload = [
        str(url or ''),
        str(tid or ''),
        str(title or ''),
        str(artist or ''),
        list(artists or []),
        str(album or ''),
        dur_str,
        str(thumbnail or ''),
        int(exp),
    ]
    return json.dumps(payload, separators=(',', ':'), ensure_ascii=False)


def _sign_search_track(item, secret_key, *, now=None):
    """Return a copy of a music-search result dict signed with HMAC-SHA256 (30-min TTL)."""
    if not isinstance(item, dict) or not secret_key:
        return dict(item) if isinstance(item, dict) else item
    now_ts = time.time() if now is None else float(now)
    exp = int(now_ts + _SEARCH_TRACK_TTL)
    url, tid, title, artist, artists, album, dur, thumb = _normalize_search_track_fields(item)
    msg = _search_track_canonical(
        url, title, artist, dur, exp,
        artists=artists, album=album, thumbnail=thumb, tid=tid,
    ).encode('utf-8')
    key = secret_key.encode('utf-8') if isinstance(secret_key, str) else bytes(secret_key)
    sig = hmac.new(key, msg, 'sha256').hexdigest()
    signed = dict(item)
    signed['sig'] = sig
    signed['sig_exp'] = exp
    return signed


def _evict_finished_jobs(ctx, needed, *, limit=_GLOBAL_JOB_LIMIT):
    """Evict expired/terminal/stale finished jobs under ctx.lock so they cannot trigger a 400-job global lockout.

    Returns a list of (job_id, owner, oci_source_id) tuples whose disk/OCI/remote cleanup must run outside ctx.lock.
    """
    excess = len(ctx.jobs) + int(needed) - int(limit)
    if excess <= 0:
        return []
    now = ctx.time.time()
    shared = ctx.state.shared_job_ids(now)
    tier_expired = []
    tier_terminal = []
    tier_complete = []
    tier_ready = []
    for jid, job in ctx.jobs.items():
        status = job.get('status')
        if jid in shared or status in ctx.ACTIVE or job.get('_action'):
            continue
        updated = float(job.get('updated') or 0)
        if ctx.job_expired(job, now):
            tier_expired.append((updated, jid))
        elif status in ('error', 'cancelled'):
            tier_terminal.append((updated, jid))
        elif status == 'complete' and now - updated > _COMPLETE_EVICT_AGE:
            tier_complete.append((updated, jid))
        elif status == 'ready' and now - updated > _READY_EVICT_AGE:
            tier_ready.append((updated, jid))
    evicted = []
    for bucket in (tier_expired, tier_terminal, tier_complete, tier_ready):
        if len(evicted) >= excess:
            break
        bucket.sort(key=lambda pair: pair[0])
        for _ts, jid in bucket:
            if len(evicted) >= excess:
                break
            job = ctx.jobs.pop(jid, None)
            if job is None:
                continue
            ctx.work.discard(jid)
            ctx.state.delete(jid)
            owner = job.get('owner') or ''
            if hasattr(ctx, 'invalidate_owner_bytes') and owner:
                ctx.invalidate_owner_bytes(owner)
            evicted.append((jid, owner, job.get('_oci_source_job_id') or jid))
    return evicted


def _cleanup_evicted_jobs(ctx, evicted):
    """Best-effort cleanup for evicted jobs after releasing ctx.lock."""
    if not evicted:
        return
    remote_enabled = bool(getattr(ctx, 'remote_worker', None) and ctx.remote_worker.enabled())
    oci = getattr(ctx, 'oci_downloads', None)
    for jid, _owner, _oci_src in evicted:
        ctx.clear_ephemeral_cookies(jid)
        ctx.cancel_prewarm(jid)
        if hasattr(ctx.state, 'revoke_job_shares'):
            try:
                ctx.state.revoke_job_shares(jid)
            except Exception:
                pass
        if oci is not None and hasattr(oci, 'revoke_read_par'):
            try:
                oci.revoke_read_par(jid)
                if _oci_src and _oci_src != jid:
                    oci.revoke_read_par(_oci_src)
            except Exception:
                pass
        shutil.rmtree(ctx.DATA / jid, ignore_errors=True)
        if remote_enabled:
            ctx.remote_worker.cleanup_job(jid)


def _sanitize_search_track(raw_track, url, platform, secret_key=None, *, now=None):
    """Validate optional track metadata passed from music search or playlist UI.

    HTTP routes MUST pass secret_key=(ctx.app.secret_key or '') so unsigned or tampered client payloads return None.
    """
    if not isinstance(raw_track, dict):
        return None
    if platform == 'Spotify':
        parsed = parse_spotify_url(url)
        if not parsed or parsed[0] != 'track':
            return None
        target_url = canonical_spotify_url('track', parsed[1])
    elif platform == 'YouTube':
        target_url = url
    else:
        return None
    canonical_url, tid, title, artist, artists, album, dur, thumb = _normalize_search_track_fields(
        raw_track, url_override=target_url, platform=platform,
    )
    if not title:
        return None

    verified = False
    if secret_key is not None:
        if not secret_key:
            return None
        sig = raw_track.get('sig')
        raw_exp = raw_track.get('sig_exp') if raw_track.get('sig_exp') is not None else raw_track.get('exp')
        if not isinstance(sig, str) or not sig or not isinstance(raw_exp, (int, float)) or isinstance(raw_exp, bool):
            return None
        if not math.isfinite(float(raw_exp)):
            return None
        exp = int(raw_exp)
        now_ts = time.time() if now is None else float(now)
        if exp <= now_ts or exp > now_ts + _SEARCH_TRACK_TTL + 60:
            return None
        key = secret_key.encode('utf-8') if isinstance(secret_key, str) else bytes(secret_key)
        expected = hmac.new(
            key,
            _search_track_canonical(
                canonical_url, title, artist, dur, exp,
                artists=artists, album=album, thumbnail=thumb, tid=tid,
            ).encode('utf-8'),
            'sha256',
        ).hexdigest()
        if not hmac.compare_digest(sig, expected):
            return None
        verified = True

    if platform == 'Spotify':
        return dict(
            kind='track', id=tid, url=canonical_url,
            title=title, artists=artists, artist=artist, album=album,
            release_year='', duration=dur, thumbnail=thumb, isrc='',
            verified=verified,
        )
    return dict(
        kind='track', id=tid, url=canonical_url,
        title=title, artists=artists, artist=artist, album=album,
        release_year='', duration=dur, thumbnail=thumb,
        verified=verified,
    )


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
        allow_watermark = bool(shortcut_req and g.video_user)
        if body.get('watermark') is True and not allow_watermark:
            return jsonify(error='Filigran seçeneği yalnızca oturum açmış Kestirme isteklerinde kullanılabilir.'), 403
        if not allow_watermark:
            options.pop('watermark', None)
        try:
            selected_video = _selected_x_video(url, body.get('video_index')) if platform == 'X' else 1
        except ValueError as error:
            return jsonify(error=str(error)), 400

        select_opt = bool(shortcut_req and body.get('select_quality') is True)
        photo_choice = bool(not shortcut_req and body.get('photo_choice') is True and requested_quality is None and include_photos)
        shortcut_auto = body.get('_shortcut_auto_mode') if shortcut_req else None
        exact_menu = bool(shortcut_req and body.get('_shortcut_exact_menu'))
        client_version = body.get('_client_version') if shortcut_req else None
        pre_track = None if shortcut_req else _sanitize_search_track(
            body.get('track'), url, platform, secret_key=(ctx.app.secret_key or ''), now=ctx.time.time(),
        )
        evicted = []
        try:
            with ctx.lock:
                owned = [j for j in ctx.jobs.values() if j['owner'] == session['owner'] and not j.get('_queue_hidden')]
                key = ctx.video_key(url, platform, selected_video if platform == 'X' else None)
                reused = _find_reusable_job(
                    ctx, owned, key, requested_quality, mode, ios_compatible,
                    include_photos, select_opt, options, selected_video=selected_video,
                    client_version=client_version, photo_choice=photo_choice, shortcut_auto=shortcut_auto,
                )
                if reused is not None:
                    return reused
                if len(ctx.jobs) >= _GLOBAL_JOB_LIMIT:
                    evicted = _evict_finished_jobs(ctx, 1)
                    if evicted:
                        owned = [j for j in ctx.jobs.values() if j['owner'] == session['owner'] and not j.get('_queue_hidden')]
                ent = ctx.owner_entitlements(session['owner'])
                unlimited = bool(ent and ent.get('unlimited'))
                is_plus = bool(ent and ent.get('is_plus'))
                free_q = subscriptions.PLANS['free']['quotas']
                owned_cap = (ent['quotas'].get('max_owned_jobs', free_q['max_owned_jobs'])) if ent else free_q['max_owned_jobs']
                non_sp_cap = (ent['quotas'].get('max_owned_non_spotify', free_q['max_owned_non_spotify'])) if ent else free_q['max_owned_non_spotify']
                owned_non_spotify = sum(1 for j in owned if j.get('platform') != 'Spotify')
                if (not unlimited and (len(owned) >= owned_cap or (platform != 'Spotify' and owned_non_spotify >= non_sp_cap))) or len(ctx.jobs) >= _GLOBAL_JOB_LIMIT or ctx.work.full():
                    if not is_plus and session['owner'].startswith('member:') and len(ctx.jobs) < _GLOBAL_JOB_LIMIT and not ctx.work.full():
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
                if 'embed_cover' in body:
                    ctx.jobs[job_id]['_embed_cover_set'] = True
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
        finally:
            if evicted:
                _cleanup_evicted_jobs(ctx, evicted)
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
                return jsonify(error='Spotify şarkıları yalnızca ses olarak indirilebilir.'), 400
            if job.get('_collection_audio') and mode != 'audio':
                return jsonify(error='Toplu ses listesindeki içerikler yalnızca ses olarak indirilebilir.'), 400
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
                    audio_tracks=summary.get('audio_tracks') if 'audio_tracks' in summary else extract_audio_tracks(selected_info),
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
            allow_watermark = bool(getattr(g, 'shortcut_request', False) and g.video_user)
            if payload.get('watermark') is True and not allow_watermark:
                return jsonify(error='Filigran seçeneği yalnızca oturum açmış Kestirme isteklerinde kullanılabilir.'), 403
            if not allow_watermark:
                options.pop('watermark', None)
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
                'watermark': bool(allow_watermark and payload.get('watermark') is True),
                'updated': ctx.time.time(),
                'progress': 0,
                'phase': 'queued',
            })
            if 'embed_cover' in payload:
                job['_embed_cover_set'] = True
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

    _MAX_COVER_DOWNLOAD_BYTES = 10 * 1024 * 1024
    _COVER_FETCH_SEM = threading.BoundedSemaphore(4)
    _YT_THUMB_RE = re.compile(r'^/vi(?:_webp)?/([A-Za-z0-9_-]{11})/')
    _COVER_HOST_SUFFIXES = (
        'ytimg.com', 'img.youtube.com', 'googleusercontent.com', 'ggpht.com',
        'scdn.co', 'spotifycdn.com', 'sndcdn.com',
        'twimg.com', 'cdninstagram.com', 'fbcdn.net', 'fbsbx.com',
        'tiktokcdn.com', 'tiktokcdn-us.com', 'tiktokcdn-eu.com', 'tiktokv.com', 'muscdn.com', 'ibytedtos.com', 'byteoversea.com',
        'redd.it', 'redditmedia.com', 'redditstatic.com',
        'jtvnw.net', 'ttvnw.net',
        'pinimg.com', 'bsky.app', 'bsky.network',
        'vimeocdn.com', 'vimeo.com',
    )

    def _is_allowed_cover_url(url):
        if not isinstance(url, str) or not url.startswith('https://') or len(url) > 2048:
            return False
        parts = urlsplit(url)
        host = (parts.hostname or '').lower().rstrip('.')
        if not host or parts.username or parts.password or parts.port not in (None, 443):
            return False
        if host in MUSIC_COVER_HOSTS:
            return True
        return any(host == suf or host.endswith('.' + suf) for suf in _COVER_HOST_SUFFIXES)

    def _highres_cover_candidates(url):
        if not _is_allowed_cover_url(url):
            return []
        candidates = []
        parts = urlsplit(url)
        host = (parts.hostname or '').lower()
        if host in ('i.ytimg.com', 'i9.ytimg.com', 'img.youtube.com'):
            m = _YT_THUMB_RE.match(parts.path or '')
            if m:
                vid = m.group(1)
                candidates.append(f'https://i.ytimg.com/vi/{vid}/maxresdefault.jpg')
                candidates.append(f'https://i.ytimg.com/vi/{vid}/sddefault.jpg')
        elif 'ab67616d00001e02' in url:
            candidates.append(url.replace('ab67616d00001e02', 'ab67616d0000b273'))
        elif host in ('lh3.googleusercontent.com', 'yt3.googleusercontent.com') and re.search(r'=w\d+-h\d+', url):
            candidates.append(re.sub(r'=w\d+-h\d+[^/?#]*', '=w1200-h1200-l90-rj', url, count=1))
        if url not in candidates:
            candidates.append(url)
        return [c for c in candidates if _is_allowed_cover_url(c)]

    def _fetch_cover_bytes(url, *, total_timeout=8.0):
        deadline = time.monotonic() + total_timeout
        current_url = url
        if not _is_allowed_cover_url(current_url):
            return None
        remaining = deadline - time.monotonic()
        if remaining <= 0.2:
            return None
        req = urllib.request.Request(current_url, headers={'User-Agent': _COVER_USER_AGENT})
        with _safe_cover_urlopen(req, timeout=min(5.0, remaining)) as resp:
            final_url = getattr(resp, 'geturl', lambda: current_url)()
            if final_url and not _is_allowed_cover_url(final_url):
                return None
            buf = bytearray()
            while True:
                if time.monotonic() > deadline:
                    return None
                piece = resp.read(65536)
                if not piece:
                    break
                if len(buf) + len(piece) > _MAX_COVER_DOWNLOAD_BYTES:
                    return None
                buf.extend(piece)
            return bytes(buf)

    def _sniff_image_bytes(raw):
        if not raw:
            return None, None
        if raw.startswith(b'\xff\xd8\xff'):
            return 'image/jpeg', 'jpg'
        if raw.startswith(b'\x89PNG\r\n\x1a\n'):
            return 'image/png', 'png'
        if len(raw) >= 12 and raw[:4] == b'RIFF' and raw[8:12] == b'WEBP':
            return 'image/webp', 'webp'
        return None, None

    @bp.get(base + '/api/jobs/<job_id>/cover')
    def download_job_cover(job_id):
        owner_key = f"member:{g.video_user['id']}" if g.video_user else f"guest-network:{ctx.guest_network()}"
        if ctx.accounts.limited('cover-download', owner_key, 40, 600):
            return jsonify(error='Çok fazla kapak indirme isteği yapıldı. Biraz sonra tekrar dene.'), 429
        raw_vidx = request.args.get('video_index')
        with ctx.lock:
            job = owned_job(job_id)
            if not job or ctx.job_expired(job):
                return jsonify(error='Kapak görseli bulunamadı.'), 404
            thumb_url = job.get('thumbnail')
            job_title = job.get('title') or 'kapak'
            custom_name = job.get('download_name') or ''
            if raw_vidx is not None and raw_vidx.isdigit():
                entries = job.get('video_entries') or []
                idx = int(raw_vidx)
                if 1 <= idx <= len(entries):
                    thumb_url = entries[idx - 1].get('thumbnail') or thumb_url
                    job_title = entries[idx - 1].get('title') or job_title
        candidates = _highres_cover_candidates(thumb_url)
        if not candidates:
            return jsonify(error='Bu içerik için indirilebilir kapak görseli bulunamadı.'), 404
        if not _COVER_FETCH_SEM.acquire(blocking=False):
            return jsonify(error='Kapak görseli şu an yoğun. Biraz sonra tekrar dene.'), 429
        raw_bytes = None
        mime, ext = None, None
        try:
            for cand in candidates:
                try:
                    chunk = _fetch_cover_bytes(cand, total_timeout=8.0)
                except Exception:
                    continue
                if not chunk or len(chunk) > _MAX_COVER_DOWNLOAD_BYTES:
                    continue
                det_mime, det_ext = _sniff_image_bytes(chunk)
                if det_mime and det_ext:
                    raw_bytes, mime, ext = chunk, det_mime, det_ext
                    break
        finally:
            _COVER_FETCH_SEM.release()
        if not raw_bytes or not mime or not ext:
            return jsonify(error='Kapak görseli alınamadı. Daha sonra tekrar dene.'), 502
        stem = branded_stem(
            job_title,
            custom_name=custom_name,
            include_brand=False,
            default_stem='kapak',
            max_len=90,
        ) + '-cover'
        _filename, disposition = build_content_disposition(stem, ext, inline=False, default_stem='kapak-cover')
        return Response(
            raw_bytes,
            mimetype=mime,
            headers={
                'Content-Disposition': disposition,
                'Cache-Control': 'private, no-store',
                'X-Content-Type-Options': 'nosniff',
            },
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
                'audio_format', 'loudnorm', 'embed_cover', 'mute_audio', 'clip_format',
                'audio_lang', 'video_index',
            ) if isinstance(stored, dict) and key in stored
        }
        if quality == 'lossless' and options.get('audio_format') not in ('flac', 'wav'):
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
                if j['owner'] == owner and not j.get('dismiss_requested') and not j.get('_queue_hidden')
            ]
            items = []
            for job in sorted(owned, key=lambda j: j.get('_order', j['updated'] * 1e9)):
                item = public_job(job, True)
                item.setdefault('chapters', [])
                item.setdefault('subtitles', [])
                item.setdefault('audio_tracks', [])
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
    _SSE_GLOBAL_MAX = 16

    def sse_stats():
        with _sse_lock:
            for sid, (_s_owner, s_sock, s_stop, _s_ip) in list(_sse_streams.items()):
                if _is_sock_closed(s_sock):
                    s_stop.set()
                    _sse_streams.pop(sid, None)
            active = len(_sse_streams)
        return {'active': active, 'max': _SSE_GLOBAL_MAX}

    def _is_sock_closed(sock):
        if sock is None:
            return False
        try:
            if sock.fileno() < 0:
                return True
            r, _, _ = select.select([sock], [], [], 0)
            if not r:
                return False
            # Windows has no MSG_DONTWAIT. select() already confirmed readability
            # and no other reader consumes the stream request's socket.
            try:
                return sock.recv(1, socket.MSG_PEEK | getattr(socket, 'MSG_DONTWAIT', 0)) == b''
            except BlockingIOError:
                return False
            except (ConnectionResetError, ConnectionAbortedError):
                return True
            except OSError:
                return False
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
            if not getattr(g, 'video_user', None):
                return jsonify(error='Geçici tarayıcı çerezi kullanımı için giriş yapmalısın.'), 401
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
                file_cap = (
                    ctx.owner_max_file_bytes(job.get('owner'))
                    if callable(getattr(ctx, 'owner_max_file_bytes', None))
                    else ctx.MAX_BYTES
                )
                if requested not in (None, 'Tekrar dene'):
                    try:
                        selected = resolve_quality(job, requested, file_cap)
                    except ValueError as error:
                        return jsonify(error=str(error)), 400
                if (job.get('error_kind') == 'size_limit'
                        and requested not in alternatives(job, file_cap, job.get('quality'))):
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
        idx = _parse_video_index(raw_index, maximum=len(entries) if entries else 1)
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
                attempts_map = job.get('_preview_attempts')
                if not isinstance(attempts_map, dict):
                    attempts_map = {}
                target_key = str(target_video)
                if int(attempts_map.get(target_key, 0)) >= 2:
                    return jsonify(error='Bu video için önizleme deneme sınırına ulaşıldı.'), 429
                try:
                    ctx.admit_work(session['owner'], spotify_audio=(job.get('platform') == 'Spotify'), count_budget=False)
                except ctx.JoinPrompt as error:
                    return ctx.join_response(error)
                except ctx.PlusUpgradePrompt as error:
                    return ctx.plus_upgrade_response(error)
                except ValueError as error:
                    return jsonify(error=str(error)), 429
                owner_key = str(session.get('owner') or '')
                if owner_key.startswith('guest:'):
                    owner_key = 'guest-network:' + ctx.guest_network()
                if ctx.accounts.limited('preview', owner_key, 12, 600):
                    return jsonify(error='Çok fazla önizleme isteği yapıldı. Biraz sonra tekrar dene.'), 429
                attempts_map[target_key] = int(attempts_map.get(target_key, 0)) + 1
                job['_preview_attempts'] = attempts_map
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
        resp = send_file(sample, mimetype='audio/mpeg', conditional=True)
        resp.headers['Cache-Control'] = 'private, no-store'
        return resp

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
                    if job.get('owner') != owner or job.get('_queue_hidden') or ctx.job_expired(job):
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
        raw_embed_cover = body.get('embed_cover')
        raw_loudnorm = body.get('loudnorm')
        if batch_mode is not None and batch_mode not in ('video', 'audio'):
            return jsonify(error='Geçerli bir dosya türü seç.'), 400
        if raw_audio_fmt is not None and raw_audio_fmt not in AUDIO_FORMATS:
            return jsonify(error='Geçerli bir ses formatı seç.'), 400
        if raw_embed_cover is not None and type(raw_embed_cover) is not bool:
            return jsonify(error='Kapak görseli seçeneği geçersiz.'), 400
        if raw_loudnorm is not None and type(raw_loudnorm) is not bool:
            return jsonify(error='Ses seviyesi eşitleme seçeneği geçersiz.'), 400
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
                        raise ValueError('Spotify şarkıları yalnızca ses olarak indirilebilir.')
                selected_video = _selected_x_video(url, v_idx) if platform == 'X' else 1
                dedupe_key = (url, selected_video)
                if dedupe_key in seen:
                    continue
                seen.add(dedupe_key)
                entries.append((url, platform, selected_video))
                sanitized = _sanitize_search_track(
                    raw_track, url, platform, secret_key=(ctx.app.secret_key or ''), now=ctx.time.time(),
                )
                if sanitized:
                    item_tracks_by_url[url] = sanitized
        except (ValueError, TypeError, OSError):
            return jsonify(error='Listedeki tüm bağlantılar geçerli ve desteklenen bağlantılar olmalı.'), 400
        is_lossless = (raw_audio_fmt in ('flac', 'wav')) or (batch_quality == 'lossless')
        all_spotify = bool(entries) and all(p == 'Spotify' for _, p, _ in entries)
        audio_search_batch = (
            bool(entries)
            and batch_mode == 'audio'
            and not is_lossless
            and all(p in ('Spotify', 'YouTube') for _, p, _ in entries)
            and all(u in item_tracks_by_url for u, _, _ in entries)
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
                            verified=True,
                        )
            if not col_tracks_by_url or not all(u in col_tracks_by_url for u, _, _ in entries):
                return jsonify(error='Listedeki tüm bağlantılar seçilen koleksiyona ait olmalı.'), 400
            from_collection = True
        playlist_audio = bool(entries) and not is_lossless and (
            all_spotify or audio_search_batch or (from_collection and batch_mode == 'audio')
        )
        if len(values) > 10 and (is_lossless or not (all_spotify or from_collection)):
            if not is_lossless and audio_search_batch and len(values) <= 40:
                pass
            elif is_lossless:
                return jsonify(error='Kayıpsız FLAC toplu indirmede tek seferde en fazla 10 parça seçebilirsin.'), 400
            else:
                return jsonify(error='Bir defada 1–10 video bağlantısı ekle.'), 400
        evicted = []
        try:
            with ctx.lock:
                if len(ctx.jobs) + len(entries) > _GLOBAL_JOB_LIMIT:
                    evicted = _evict_finished_jobs(ctx, len(entries))
                ent = ctx.owner_entitlements(session['owner'])
                unlimited = bool(ent and ent.get('unlimited'))
                is_plus = bool(ent and ent.get('is_plus'))
                free_q = subscriptions.PLANS['free']['quotas']
                owned_cap = (ent['quotas'].get('max_owned_jobs', free_q['max_owned_jobs'])) if ent else free_q['max_owned_jobs']
                non_sp_cap = (ent['quotas'].get('max_owned_non_spotify', free_q['max_owned_non_spotify'])) if ent else free_q['max_owned_non_spotify']
                owned = [j for j in ctx.jobs.values() if j['owner'] == session['owner'] and not j.get('_queue_hidden')]
                owned_non_spotify = sum(1 for j in owned if j.get('platform') != 'Spotify')
                queue_over = ctx.work.maxsize > 0 and ctx.work.qsize() + len(entries) > ctx.work.maxsize
                if (not unlimited and (
                        len(owned) + len(entries) > owned_cap
                        or (not playlist_audio and owned_non_spotify + len(entries) > non_sp_cap))) or len(ctx.jobs) + len(entries) > _GLOBAL_JOB_LIMIT or queue_over:
                    if not is_plus and session['owner'].startswith('member:') and len(ctx.jobs) + len(entries) <= _GLOBAL_JOB_LIMIT and not queue_over:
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
                    eff_mode = 'audio' if (batch_mode == 'audio' or platform == 'Spotify') else 'video'
                    batch_options = None
                    if eff_mode == 'audio' and (raw_audio_fmt is not None or raw_embed_cover is not None or raw_loudnorm is not None):
                        opt_payload = {}
                        if raw_audio_fmt is not None:
                            opt_payload['audio_format'] = raw_audio_fmt
                        if raw_embed_cover is not None:
                            opt_payload['embed_cover'] = raw_embed_cover
                        if raw_loudnorm is not None:
                            opt_payload['loudnorm'] = raw_loudnorm
                        batch_options = download_settings(opt_payload, mode='audio', platform=platform)
                    eff_quality = batch_quality if batch_mode in ('audio', 'video') else None
                    if eff_mode == 'audio' and raw_audio_fmt in ('flac', 'wav'):
                        eff_quality = 'lossless'
                    jid = _create_inspection_job(
                        ctx, url, platform,
                        key=ctx.video_key(url, platform, selected_video if platform == 'X' else None),
                        requested_quality=eff_quality,
                        mode=eff_mode,
                        selected_video=selected_video,
                        options=batch_options,
                    )
                    if raw_embed_cover is not None:
                        ctx.jobs[jid]['_embed_cover_set'] = True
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
        finally:
            if evicted:
                _cleanup_evicted_jobs(ctx, evicted)
        return jsonify(items=result), 202

    _search_rate_lock = threading.Lock()
    _search_rate_buckets = {}
    _music_search_sem = threading.BoundedSemaphore(4)
    ctx._music_search_sem = _music_search_sem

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
        is_member = bool(g.video_user)
        ip_key = f"ip:{ctx.guest_network()}"
        now = ctx.time.monotonic()
        with _search_rate_lock:
            if not is_member:
                guest_key = f"guest:{ip_key}"
                guest_hits = [t for t in _search_rate_buckets.get(guest_key, ()) if now - t < 60.0]
                if len(guest_hits) >= 8:
                    return jsonify(error='Çok hızlı arama yapıldı. Bir dakika sonra tekrar dene veya ücretsiz kayıt ol.'), 429
                guest_hits.append(now)
                _search_rate_buckets[guest_key] = guest_hits
            else:
                user_key = f"member:{g.video_user['id']}"
                ip_hits = [t for t in _search_rate_buckets.get(ip_key, ()) if now - t < 15.0]
                user_hits = [t for t in _search_rate_buckets.get(user_key, ()) if now - t < 15.0]
                if len(ip_hits) >= 24 or len(user_hits) >= 16:
                    return jsonify(error='Çok hızlı arama yapıldı. Birkaç saniye bekleyip tekrar dene.'), 429
                ip_hits.append(now)
                user_hits.append(now)
                _search_rate_buckets[ip_key] = ip_hits
                _search_rate_buckets[user_key] = user_hits
            if len(_search_rate_buckets) > 1024:
                for k in [k for k, v in _search_rate_buckets.items() if not v or now - v[-1] >= 60.0]:
                    _search_rate_buckets.pop(k, None)
                if len(_search_rate_buckets) > 1024:
                    oldest = sorted(_search_rate_buckets, key=lambda k: _search_rate_buckets[k][-1])[:256]
                    for k in oldest:
                        _search_rate_buckets.pop(k, None)
        if not _music_search_sem.acquire(blocking=False):
            return jsonify(error='Arama servisi şu an yoğun. Birkaç saniye sonra tekrar dene.'), 429
        try:
            res = search_music_tracks(query, source=source, limit=12)
        finally:
            _music_search_sem.release()
        now_wall = ctx.time.time()
        secret = ctx.app.secret_key or ''
        signed_items = [_sign_search_track(it, secret, now=now_wall) for it in (res.get('items') or [])]
        return jsonify(items=signed_items, spotify_configured=res['spotify_configured'])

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
            if rmtree_dir:
                ctx.remote_worker.cleanup_job(job_id)
            else:
                ctx.remote_worker.cancel_job(job_id)
        return jsonify(ok=True), 202

    @bp.post(base + '/api/jobs/<job_id>/dismiss')
    def dismiss_job(job_id):
        rmtree_dir = False
        cancel_prewarm_now = False
        was_active = False
        oci_src_id = None
        with ctx.lock:
            job = owned_job(job_id)
            if not job:
                return jsonify(error='İşlem bulunamadı.'), 404
            if job['status'] == 'complete' and ctx.state.find_active_share(job['owner'], job_id):
                job['_queue_hidden'] = True
                ctx.state.save(job)
                return jsonify(ok=True)
            oci_src_id = job.get('_oci_source_job_id')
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
        if hasattr(ctx.state, 'revoke_job_shares'):
            try:
                ctx.state.revoke_job_shares(job_id)
            except Exception:
                pass
        if getattr(ctx, 'oci_downloads', None) is not None and hasattr(ctx.oci_downloads, 'revoke_read_par'):
            try:
                ctx.oci_downloads.revoke_read_par(job_id)
                if oci_src_id and oci_src_id != job_id:
                    ctx.oci_downloads.revoke_read_par(oci_src_id)
            except Exception:
                pass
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
        cleared_oci_sources = {}
        hidden = 0
        with ctx.lock:
            shared = ctx.state.shared_job_ids()
            for key, job in list(ctx.jobs.items()):
                if key == exclude_id:
                    continue
                if job['owner'] == session.get('owner') and job['status'] in removable:
                    if job.get('_action'):
                        continue
                    if key in shared:
                        if not job.get('_queue_hidden'):
                            job['_queue_hidden'] = True
                            ctx.state.save(job)
                            hidden += 1
                        continue
                    if job.get('_oci_source_job_id'):
                        cleared_oci_sources[key] = job.get('_oci_source_job_id')
                    ctx.work.discard(key)
                    ctx.jobs.pop(key, None)
                    ctx.state.delete(key)
                    cleared_keys.append(key)
        remote_enabled = bool(getattr(ctx, 'remote_worker', None) and ctx.remote_worker.enabled())
        oci = getattr(ctx, 'oci_downloads', None)
        for key in cleared_keys:
            ctx.clear_ephemeral_cookies(key)
            ctx.cancel_prewarm(key)
            if hasattr(ctx.state, 'revoke_job_shares'):
                try:
                    ctx.state.revoke_job_shares(key)
                except Exception:
                    pass
            if oci is not None and hasattr(oci, 'revoke_read_par'):
                try:
                    oci.revoke_read_par(key)
                    src_id = cleared_oci_sources.get(key)
                    if src_id and src_id != key:
                        oci.revoke_read_par(src_id)
                except Exception:
                    pass
            shutil.rmtree(ctx.DATA / key, ignore_errors=True)
            if remote_enabled:
                ctx.remote_worker.cleanup_job(key)
        return jsonify(ok=True, count=len(cleared_keys) + hidden)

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
    _archive_stream_sem = threading.Semaphore(3)
    _archive_state_lock = threading.Lock()
    _archive_active_by_owner = {}
    _archive_active_by_guest_net = {}
    _archive_active_guests = 0
    _archive_reserved_bytes = 0
    _ARCHIVE_MAX_PER_OWNER = 1
    _ARCHIVE_MAX_GUESTS = 2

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
                    (j for j in ctx.jobs.values() if j.get('owner') == owner and not j.get('_queue_hidden')),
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
        guest_net = ctx.guest_network() if is_guest else ''
        archive_limit_key = f"member:{g.video_user['id']}" if g.video_user else f"guest-network:{guest_net}"
        if ctx.accounts.limited('queue-archive', archive_limit_key, 10, 600):
            return jsonify(error='Çok fazla toplu ZIP isteği yapıldı. Birkaç dakika sonra tekrar dene.'), 429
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
            if is_guest and (
                _archive_active_guests >= _ARCHIVE_MAX_GUESTS
                or _archive_active_by_guest_net.get(guest_net, 0) >= 1
            ):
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
                _archive_active_by_guest_net[guest_net] = _archive_active_by_guest_net.get(guest_net, 0) + 1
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
                        g_left = _archive_active_by_guest_net.get(guest_net, 0) - 1
                        if g_left <= 0:
                            _archive_active_by_guest_net.pop(guest_net, None)
                        else:
                            _archive_active_by_guest_net[guest_net] = g_left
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
            packed_bytes = 0
            max_archive_bytes = 5 * 1024 ** 3
            file_cap = ctx.owner_max_file_bytes(owner)
            build_deadline = ctx.time.monotonic() + 240.0
            with zipfile.ZipFile(tmp_path, 'w', compression=zipfile.ZIP_STORED, allowZip64=True) as zf:
                for job, target, oci_id in files_to_pack:
                    if ctx.time.monotonic() > build_deadline:
                        break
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
                            part_len = target.stat().st_size
                            if packed_bytes + part_len > max_archive_bytes:
                                continue
                            zf.write(target, arcname=arcname)
                            packed_bytes += part_len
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
                            remaining_bytes = max_archive_bytes - packed_bytes
                            part_cap = min(remaining_bytes, file_cap)
                            if part_cap <= 0:
                                continue
                            part_written = 0
                            with urllib.request.urlopen(dl_url, timeout=30) as resp, open(part_path, 'wb') as out_f:
                                while True:
                                    if ctx.time.monotonic() > build_deadline:
                                        raise TimeoutError('archive build deadline')
                                    chunk = resp.read(256 * 1024)
                                    if not chunk:
                                        break
                                    part_written += len(chunk)
                                    if part_written > part_cap:
                                        raise ValueError('archive part exceeded limit')
                                    out_f.write(chunk)
                            zf.write(part_path, arcname=arcname)
                            packed_bytes += part_written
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
        stream_cap = 120.0 if is_guest else 600.0
        max_stream_s = min(stream_cap, max(60.0, float(zip_size) / (64 * 1024)))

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
        peer_addr = (request.environ.get('linkten.peer_addr', request.remote_addr) or '').strip()
        remote_addr = (request.remote_addr or '').strip()
        if (peer_addr not in _LOOPBACK_PEERS
                or remote_addr not in _LOOPBACK_PEERS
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
        if ctx.accounts.limited('share-create', g.video_user['id'], 30, 3600):
            return jsonify(error='Çok fazla paylaşım bağlantısı oluşturuldu. Biraz sonra tekrar dene.'), 429
        with ctx.lock:
            job = owned_job(job_id)
            if not job:
                return jsonify(error='İşlem bulunamadı.'), 404
            if job.get('status') != 'complete' or ctx.job_expired(job):
                return jsonify(error='Yalnızca tamamlanmış ve geçerli dosyalar paylaşılabilir.'), 409
            if job.get('media_type') == 'image':
                return jsonify(error='Fotoğraf galerileri için doğrudan ZIP indirmeyi kullan.'), 409
            owner = session['owner']
            if hasattr(ctx.state, 'find_active_share'):
                existing = ctx.state.find_active_share(owner, job_id)
                if existing:
                    return jsonify(
                        ok=True,
                        token=existing['token'],
                        url=f"{base}/s/{existing['token']}",
                        expires_at=existing['expires_at'],
                        reused=True,
                    ), 200
            if hasattr(ctx.state, 'count_active_shares') and ctx.state.count_active_shares(owner) >= _SHARE_MAX_ACTIVE:
                return jsonify(error='En fazla 20 aktif paylaşım bağlantın olabilir. Eski bağlantıları iptal edip tekrar dene.'), 429
            ext = extension(job)
            now = ctx.time.time()
            expires_at = now + 86400
            token = secrets.token_urlsafe(24)
            ctx.state.create_share(
                token,
                job_id,
                owner,
                title=job.get('download_name') or job.get('title') or 'Dosya',
                platform=job.get('platform') or 'Medya',
                media_type=job.get('media_type') or 'video',
                mode=job.get('mode') or 'video',
                ext=ext,
                size=job.get('size') or 0,
                expires_at=expires_at,
                thumbnail=job.get('thumbnail') or '',
                duration=job.get('duration'),
                quality='' if job.get('quality') is None else str(job.get('quality')),
            )
        return jsonify(ok=True, token=token, url=f'{base}/s/{token}', expires_at=expires_at), 201

    @bp.get(base + '/api/shares')
    def my_shares():
        if not g.video_user:
            return jsonify(items=[]), 401
        return jsonify(items=ctx.state.owner_shares(session['owner']))

    @bp.delete(base + '/api/shares/<token>')
    def revoke_job_share(token):
        if not g.video_user:
            return jsonify(error='Paylaşımı iptal etmek için giriş yapmalısın.'), 401
        if not _SHARE_TOKEN_RE.fullmatch(str(token or '')):
            return jsonify(error='Paylaşım bağlantısı bulunamadı.'), 404
        existing = ctx.state.get_share(token)
        outcome = ctx.state.revoke_share(token, session['owner'])
        if outcome == 'forbidden':
            return jsonify(error='Bu paylaşım bağlantısını iptal etme yetkin yok.'), 403
        if outcome != 'ok':
            return jsonify(error='Paylaşım bağlantısı bulunamadı.'), 404
        if existing and getattr(ctx, 'oci_downloads', None) is not None and hasattr(ctx.oci_downloads, 'revoke_read_par'):
            with ctx.lock:
                job = ctx.jobs.get(existing['job_id'])
                oci_id = (job.get('_oci_source_job_id') or existing['job_id']) if job else existing['job_id']
            try:
                ctx.oci_downloads.revoke_read_par(oci_id)
                if oci_id != existing['job_id']:
                    ctx.oci_downloads.revoke_read_par(existing['job_id'])
            except Exception:
                pass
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
        share_lang = i18n.get_request_lang()
        return Response(
            profile_view.render_not_found(
                title=i18n.t('profile_view.share_not_found_title', share_lang, default='Paylaşım bulunamadı · Linkten'),
                heading=i18n.t('profile_view.share_not_found_heading', share_lang, default='Bu paylaşım bağlantısı artık geçerli değil'),
                description=i18n.t(
                    'profile_view.share_not_found_desc',
                    share_lang,
                    default='Bağlantının 24 saatlik süresi dolmuş veya sahibi tarafından iptal edilmiş olabilir.',
                ),
                base_href=base_href,
                lang=share_lang,
                kind='share',
            ),
            status=404,
            mimetype='text/html',
            headers={'X-Robots-Tag': 'noindex, nofollow', 'Vary': 'Cookie, Accept-Language'},
        )

    _SHARE_PLATFORM_ICONS = {
        'YouTube': (True, '<path d="M23.5 6.2a3 3 0 0 0-2.1-2.1C19.5 3.6 12 3.6 12 3.6s-7.5 0-9.4.5A3 3 0 0 0 .5 6.2 31 31 0 0 0 0 12a31 31 0 0 0 .5 5.8 3 3 0 0 0 2.1 2.1c1.9.5 9.4.5 9.4.5s7.5 0 9.4-.5a3 3 0 0 0 2.1-2.1A31 31 0 0 0 24 12a31 31 0 0 0-.5-5.8ZM9.6 15.6V8.4l6.3 3.6Z"/>'),
        'YouTube Music': (True, '<path fill-rule="evenodd" d="M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20Zm0 2.9a7.1 7.1 0 1 0 0 14.2 7.1 7.1 0 0 0 0-14.2Zm0 1.5a5.6 5.6 0 1 0 0 11.2 5.6 5.6 0 0 0 0-11.2Zm-1.8 2.7L15.1 12l-4.9 2.9Z"/>'),
        'X': (True, '<path fill-rule="evenodd" d="M18.244 2.25h3.308l-7.227 8.26 8.502 11.24H16.17l-5.214-6.817L4.99 21.75H1.68l7.73-8.835L1.254 2.25H8.08l4.713 6.231zm-1.161 17.52h1.833L7.084 4.126H5.117z"/>'),
        'Instagram': (False, '<rect x="3" y="3" width="18" height="18" rx="5"/><circle cx="12" cy="12" r="4"/><circle cx="17.5" cy="6.5" r="1.1" fill="currentColor" stroke="none"/>'),
        'TikTok': (True, '<path d="M16.6 1c.4 3.2 2.2 5.1 5.4 5.3v4.1a10 10 0 0 1-5.3-1.6v7.7a7.5 7.5 0 1 1-6.4-7.4v4.2a3.4 3.4 0 1 0 2.3 3.2V1Z"/>'),
        'Facebook': (True, '<path d="M22 12a10 10 0 1 0-11.6 9.9v-7h-2.5V12h2.5V9.8c0-2.5 1.5-3.9 3.8-3.9 1.1 0 2.2.2 2.2.2v2.4H15c-1.2 0-1.6.8-1.6 1.6V12h2.8l-.4 2.9h-2.4v7A10 10 0 0 0 22 12Z"/>'),
        'Spotify': (True, '<path d="M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20Zm4.59 14.42a.62.62 0 0 1-.86.21c-2.35-1.44-5.31-1.76-8.8-.96a.62.62 0 1 1-.28-1.22c3.81-.87 7.09-.5 9.73 1.11a.62.62 0 0 1 .21.86Zm1.22-2.72a.78.78 0 0 1-1.07.26c-2.69-1.65-6.79-2.13-9.97-1.17a.78.78 0 1 1-.45-1.49c3.64-1.1 8.15-.57 11.24 1.33a.78.78 0 0 1 .25 1.07Zm.11-2.84c-3.22-1.91-8.54-2.09-11.62-1.15a.94.94 0 1 1-.54-1.8c3.53-1.07 9.41-.86 13.12 1.34a.94.94 0 0 1-.96 1.61Z"/>'),
        'Reddit': (False, '<circle cx="12" cy="14" r="6"/><circle cx="9.5" cy="13.5" r=".8" fill="currentColor"/><circle cx="14.5" cy="13.5" r=".8" fill="currentColor"/><path d="M12 8V4l4 1m0 0a1.5 1.5 0 1 0 3 0 1.5 1.5 0 1 0-3 0"/>'),
        'SoundCloud': (True, '<path d="M11 8.5a4.5 4.5 0 0 1 8.2 2.2A3 3 0 0 1 19 17h-8V8.5Zm-2 1.5H7.5v7H9v-7Zm-3 2H4.5v5H6v-5Zm-3 1.5H1.5v3.5H3v-3.5Z"/>'),
        'Twitch': (False, '<path d="M4 3h16v11l-4 4h-4l-3 3H7v-3H4V3Zm11 4v4m-4-4v4"/>'),
        'Pinterest': (False, '<circle cx="12" cy="12" r="9"/><path d="M9.5 19 11 12.5m-1.2-2.2a3.2 3.2 0 1 1 5.5 2.2c0 2-1.4 3.2-3 3.2-1 0-1.7-.5-1.9-1.2"/>'),
        'Threads': (False, '<path d="M16.5 12a4.5 4.5 0 1 1-4.5-4.5c2.2 0 3.7 1.3 3.7 3.2 0 1.5-.8 2.6-2 2.6-1 0-1.7-.7-1.7-1.7 0-1.1.8-1.9 1.9-1.9"/><path d="M19.8 10.2A8 8 0 1 0 17.5 18"/>'),
        'Bluesky': (True, '<path d="M12 10.8C9.8 6.6 5 3.6 3.2 5c-1.5 1.1-.8 5.9.1 7.6.8 1.5 3.1 2.2 5.4 1.9-2.8.5-5.3 2-3.4 4.9 1.8 2.8 5.2-.3 6.7-3.4 1.5 3.1 4.9 6.2 6.7 3.4 1.9-2.9-.6-4.4-3.4-4.9 2.3.3 4.6-.4 5.4-1.9.9-1.7 1.6-6.5.1-7.6-1.8-1.4-6.6 1.6-8.8 5.8Z"/>'),
        'Vimeo': (True, '<path d="M21.5 7.4c-.1 2.2-1.6 5.2-4.6 9-3 3.9-5.6 5.8-7.7 5.8-1.3 0-2.4-1.2-3.3-3.6l-1.8-6.6c-.7-2.4-1.4-3.6-2.2-3.6-.2 0-.8.3-1.8 1L0 8.1c1.2-1 2.3-2 3.4-3C5 3.8 6.2 3.1 7 3c1.8-.2 2.9 1.1 3.3 3.8.5 3 .8 4.9 1 5.6.5 2.4 1.1 3.6 1.8 3.6.5 0 1.3-.8 2.4-2.5 1.1-1.7 1.6-3 1.7-3.9.2-1.5-.4-2.2-1.7-2.2-.6 0-1.2.1-1.9.4 1.3-4.1 3.7-6.1 7.3-6 2.6.1 3.9 1.8 3.6 5.6Z"/>'),
    }

    def _share_platform_svg(platform_name):
        spec = _SHARE_PLATFORM_ICONS.get(platform_name)
        if not spec:
            return '<svg viewBox="0 0 24 24" width="13" height="13" aria-hidden="true"><rect x="3" y="5" width="18" height="14" rx="3"/><path d="m10 9.5 5 2.5-5 2.5Z"/></svg>'
        is_fill, path_markup = spec
        cls = ' class="is-fill"' if is_fill else ''
        return f'<svg{cls} viewBox="0 0 24 24" width="13" height="13" aria-hidden="true">{path_markup}</svg>'

    def _probe_mp4_dimensions(path):
        """Read visual track (width, height) from ISO BMFF moov/trak/tkhd without decoding media."""
        try:
            file_size = path.stat().st_size
            if file_size < 32:
                return 0, 0
            with path.open('rb') as fh:
                def _iter_boxes(start, end, max_boxes=64):
                    pos = start
                    seen = 0
                    while pos + 8 <= end and seen < max_boxes:
                        seen += 1
                        fh.seek(pos)
                        hdr = fh.read(8)
                        if len(hdr) < 8:
                            break
                        size, btype = struct.unpack('>I4s', hdr)
                        hdr_len = 8
                        if size == 1:
                            ext_hdr = fh.read(8)
                            if len(ext_hdr) < 8:
                                break
                            size = struct.unpack('>Q', ext_hdr)[0]
                            hdr_len = 16
                        elif size == 0:
                            size = end - pos
                        if size < hdr_len or pos + size > end:
                            break
                        yield btype, pos + hdr_len, pos + size
                        pos += size

                for btype, m_start, m_end in _iter_boxes(0, file_size):
                    if btype != b'moov':
                        continue
                    for ttype, t_start, t_end in _iter_boxes(m_start, m_end):
                        if ttype != b'trak':
                            continue
                        for ktype, k_start, k_end in _iter_boxes(t_start, t_end):
                            if ktype != b'tkhd':
                                continue
                            fh.seek(k_start)
                            payload = fh.read(min(104, k_end - k_start))
                            if len(payload) < 84:
                                continue
                            ver = payload[0]
                            if ver == 0:
                                mat_off, dim_off = 40, 76
                            elif ver == 1 and len(payload) >= 96:
                                mat_off, dim_off = 52, 88
                            else:
                                continue
                            w_fp, h_fp = struct.unpack_from('>II', payload, dim_off)
                            w, h = w_fp >> 16, h_fp >> 16
                            if w > 0 and h > 0:
                                a, b, _u, c, d = struct.unpack_from('>iiiii', payload, mat_off)
                                if a == 0 and d == 0 and b != 0 and c != 0:
                                    w, h = h, w
                                return int(w), int(h)
        except Exception:
            pass
        return 0, 0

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
        platform_raw = share['platform'] or 'Medya'
        platform_esc = _html.escape(platform_raw)
        platform_svg = _share_platform_svg(platform_raw)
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

        expires_epoch = int(float(share.get('expires_at') or 0))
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
        urgent_cls = ' is-urgent' if rem_s <= 600 else ''

        raw_thumb = (job or {}).get('thumbnail') or share.get('thumbnail') or ''
        thumb_esc = _html.escape(raw_thumb) if isinstance(raw_thumb, str) and raw_thumb.startswith('https://') else ''
        raw_dur = (job or {}).get('duration')
        if not (isinstance(raw_dur, (int, float)) and raw_dur > 0):
            raw_dur = share.get('duration')
        dur_seconds = int(round(raw_dur)) if isinstance(raw_dur, (int, float)) and raw_dur > 0 else 0
        dur_text = ''
        if dur_seconds > 0:
            h, rem = divmod(dur_seconds, 3600)
            m, s = divmod(rem, 60)
            dur_text = f'{h}:{m:02d}:{s:02d}' if h else f'{m}:{s:02d}'
        raw_q = (job or {}).get('quality')
        if raw_q is None or raw_q == '':
            raw_q = share.get('quality')
        q_text = ''
        if raw_q == 'best':
            q_text = i18n.t('share.quality_source', share_lang, default='Kaynak')
        elif raw_q == 'lossless':
            q_text = i18n.t('share.quality_lossless', share_lang, default='Kayıpsız')
        elif isinstance(raw_q, int) or (isinstance(raw_q, str) and raw_q.isdigit()):
            q_num = int(raw_q)
            q_text = f'{q_num} kbps' if is_audio else f'{q_num}p'

        vid_w, vid_h = (0, 0)
        if not is_audio and _target is not None and share['ext'].lower() in ('mp4', 'm4v', 'mov'):
            vid_w, vid_h = _probe_mp4_dimensions(_target)

        if is_audio:
            aspect_class = 'is-audio'
        elif vid_w > 0 and vid_h > 0:
            if vid_h > vid_w * 1.06:
                aspect_class = 'is-portrait'
            elif abs(vid_w - vid_h) <= max(vid_w, vid_h) * 0.08:
                aspect_class = 'is-square'
            else:
                aspect_class = 'is-landscape'
        else:
            raw_job_url = str((job or {}).get('url') or '').lower()
            if platform_raw == 'TikTok' or any(seg in raw_job_url for seg in ('/shorts/', '/reel/', '/reels/')):
                aspect_class = 'is-portrait'
            else:
                aspect_class = 'is-landscape'

        spec_entries = []
        if q_text:
            spec_entries.append((_html.escape(q_text), ''))
        if vid_w > 0 and vid_h > 0:
            spec_entries.append((f'{vid_w}×{vid_h}', ' data-spec-res="true"'))
        spec_entries.append((ext_esc, ''))
        if dur_text:
            spec_entries.append((_html.escape(dur_text), ''))
        if size_esc:
            spec_entries.append((size_esc, ''))
        if (job or {}).get('sponsorblock'):
            spec_entries.append(('SponsorBlock', ''))
        specs_html = ''.join(f'<span class="share-spec-item"{attr}>{val}</span>' for val, attr in spec_entries)

        is_animated_img = (not is_audio) and share['ext'].lower() in ('gif', 'webp')
        og_parts = [platform_esc] + [val for val, _attr in spec_entries]
        og_desc_esc = ' · '.join(og_parts)
        share_meta = i18n.lang_meta(share_lang)
        og_locale_esc = _html.escape(share_meta['og_locale'])
        og_url_esc = _html.escape(f'{seo.PUBLIC_ORIGIN}/s/{token}')
        og_type = 'music.song' if is_audio else ('website' if is_animated_img else 'video.other')
        og_alt_esc = _html.escape(f"{share['title']} · Linkten")
        if thumb_esc:
            og_img_url_esc = thumb_esc
            og_img_dims = ''
        else:
            og_img_url_esc = _html.escape(seo.share_og_image(share_lang))
            og_img_dims = (
                '\n  <meta property="og:image:type" content="image/jpeg">'
                '\n  <meta property="og:image:width" content="1200">'
                '\n  <meta property="og:image:height" content="630">'
            )

        file_url = _html.escape(f'{base}/s/{token}/file')
        inline_url = _html.escape(f'{base}/s/{token}/file?inline=1')
        video_src_url = inline_url if thumb_esc else f'{inline_url}#t=0.001'
        base_href = (base.rstrip('/') + '/') if base else '/'
        page_ambient_img = (
            f'<img id="pageAmbientImg" class="ambient-scene is-ready" src="{thumb_esc}" alt="" referrerpolicy="no-referrer">'
            if thumb_esc else ''
        )
        if is_audio:
            cover_inner = (
                f'<img src="{thumb_esc}" alt="" referrerpolicy="no-referrer">'
                if thumb_esc
                else '<svg viewBox="0 0 24 24" width="32" height="32" aria-hidden="true"><path d="M9 18V5l12-2v13"/><circle cx="6" cy="18" r="3"/><circle cx="18" cy="16" r="3"/></svg>'
            )
            media_stage = (
                f'<div class="share-audio-deck">'
                f'<div class="share-audio-top">'
                f'<div class="share-audio-art">{cover_inner}'
                f'<span class="share-audio-eq" aria-hidden="true"><i></i><i></i><i></i><i></i></span></div>'
                f'</div>'
                f'<audio class="share-audio-player" controls preload="metadata" src="{inline_url}"></audio>'
                f'</div>'
            )
        elif is_animated_img:
            media_stage = (
                f'<div class="share-video-stage">'
                f'<img class="share-animated-img" src="{inline_url}" alt="{title_esc}">'
                f'</div>'
            )
        else:
            poster_attr = f' poster="{thumb_esc}"' if thumb_esc else ''
            stage_backdrop = (
                f'<img class="share-stage-backdrop" src="{thumb_esc}" alt="" referrerpolicy="no-referrer">'
                if thumb_esc else ''
            )
            media_stage = (
                f'<div class="share-video-stage">'
                f'{stage_backdrop}'
                f'<canvas class="share-stage-canvas" width="48" height="48" aria-hidden="true" hidden></canvas>'
                f'<video class="share-video-player" controls playsinline preload="metadata"{poster_attr} src="{video_src_url}"></video>'
                f'</div>'
            )

        body_classes = 'share-page has-scene-ambient' if thumb_esc else 'share-page'
        shell_classes = f'share-cinema {aspect_class}' + (' has-ambient' if thumb_esc else '')
        size_badge = f'<span class="share-cta-size">{size_esc}</span>' if size_esc else ''
        s_share = _html.escape(i18n.t('share.title_badge', share_lang, default='Paylaşım'), quote=True)
        s_home_aria = _html.escape(i18n.t('share.home_aria', share_lang, default='Linkten ana sayfa'), quote=True)
        s_theme_aria = _html.escape(i18n.t('theme.to_light', share_lang, default='Açık temaya geç'), quote=True)
        s_dl = _html.escape(i18n.t('share.download_file', share_lang, default='Dosyayı indir'), quote=True)
        s_copy = _html.escape(i18n.t('share.copy_link', share_lang, default='Bağlantıyı kopyala'), quote=True)
        s_go = _html.escape(i18n.t('share.go_home', share_lang, default='Linkten’e git'), quote=True)
        s_foot = _html.escape(i18n.t('share.footer_note', share_lang, default='Geçici paylaşım bağlantısı · Süre dolduğunda dosya otomatik silinir.'), quote=True)
        s_kbd = _html.escape(i18n.t('share.shortcuts_hint', share_lang, default='Boşluk: Oynat · M: Ses · F: Tam ekran'), quote=True)
        body = f"""<!doctype html>
<html lang="{_html.escape(share_lang)}">
<head>
  <meta charset="utf-8">
  <base href="{_html.escape(base_href)}">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="robots" content="noindex, nofollow">
  <meta name="theme-color" content="#08090b">
  <meta property="og:site_name" content="Linkten">
  <meta property="og:locale" content="{og_locale_esc}">
  <meta property="og:url" content="{og_url_esc}">
  <meta property="og:type" content="{og_type}">
  <meta property="og:title" content="{title_esc}">
  <meta property="og:description" content="{og_desc_esc}">
  <meta property="og:image" content="{og_img_url_esc}">
  <meta property="og:image:secure_url" content="{og_img_url_esc}">{og_img_dims}
  <meta property="og:image:alt" content="{og_alt_esc}">
  <meta name="twitter:card" content="summary_large_image">
  <meta name="twitter:title" content="{title_esc}">
  <meta name="twitter:description" content="{og_desc_esc}">
  <meta name="twitter:image" content="{og_img_url_esc}">
  <meta name="twitter:image:alt" content="{og_alt_esc}">
  <title>{title_esc} · {s_share} · Linkten</title>
  <link rel="icon" type="image/svg+xml" href="static/linkten.svg?v=1442673">
  <script src="static/i18n.js?v=4631434"></script>
  <script src="static/theme.js?v=6229472"></script>
  <link rel="stylesheet" href="static/style.css?v=1873762">
  <link rel="stylesheet" href="static/share.css?v=8790385">
  <script src="static/share.js?v=6673298" defer></script>
</head>
<body class="{body_classes}">
  <div class="ambient" aria-hidden="true">
    {page_ambient_img}
    <canvas id="pageAmbientCanvas" class="ambient-scene" width="48" height="48" hidden></canvas>
    <div class="ambient-halo"></div>
    <div class="ambient-arc"></div>
  </div>
  <header class="share-header">
    <a class="brand" href="./" aria-label="{s_home_aria}">
      <img src="static/linkten.svg?v=1442673" width="36" height="36" alt="">Linkten
    </a>
    <div class="header-right">
      <a class="quiet share-header-home" href="./">
        <span>{s_go}</span>
        <svg viewBox="0 0 24 24" width="14" height="14" aria-hidden="true"><path d="M5 12h14m-5-5 5 5-5 5" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/></svg>
      </a>
      <button class="quiet theme-toggle" type="button" data-theme-toggle aria-label="{s_theme_aria}" title="{s_theme_aria}">
        <svg class="icon-sun" viewBox="0 0 24 24" width="17" height="17" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M4.93 4.93l1.41 1.41m11.32 11.32 1.41 1.41M2 12h2m16 0h2M4.93 19.07l1.41-1.41m11.32-11.32 1.41-1.41"/></svg>
        <svg class="icon-moon" viewBox="0 0 24 24" width="17" height="17" aria-hidden="true"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8Z"/></svg>
      </button>
    </div>
  </header>
  <main id="main" class="share-main">
    <article class="{shell_classes}" aria-labelledby="shareTitle" data-share-shell data-mode="{'audio' if is_audio else 'video'}" data-expires-at="{expires_epoch}" data-duration="{dur_seconds}">
      <div class="share-stage-col">
        {media_stage}
      </div>
      <div class="share-deck">
        <div class="share-deck-main">
          <div class="share-primary-info">
            <h1 id="shareTitle" class="share-title">{title_esc}</h1>
            <div class="share-meta-row">
              <span class="share-platform-pill">{platform_svg}<span>{platform_esc}</span></span>
              <div class="share-specs" data-share-specs>{specs_html}</div>
              <span class="share-expiry-pill{urgent_cls}" data-share-expiry>
                <svg viewBox="0 0 24 24" width="13" height="13" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/></svg>
                <span data-share-expiry-text>{expiry_esc}</span>
              </span>
            </div>
          </div>
          <div class="share-actions">
            <a class="button share-download-cta" href="{file_url}" download>
              <svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path d="M12 3v12m-5-5 5 5 5-5M5 20h14" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round"/></svg>
              <span>{s_dl}</span>
              {size_badge}
            </a>
            <button class="quiet share-copy-btn" type="button" data-share-copy aria-label="{s_copy}">
              <svg class="icon-copy" viewBox="0 0 24 24" width="15" height="15" aria-hidden="true"><rect x="9" y="9" width="11" height="11" rx="2.2"/><path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/></svg>
              <svg class="icon-check" viewBox="0 0 24 24" width="15" height="15" aria-hidden="true"><path d="m5 12.5 4.2 4.2L19 7"/></svg>
              <span data-share-copy-label>{s_copy}</span>
            </button>
          </div>
        </div>
        <div class="share-foot-row">
          <p class="share-footnote">{s_foot}</p>
          <p class="share-kbd-hint" aria-hidden="true">{s_kbd}</p>
        </div>
      </div>
    </article>
  </main>
</body>
</html>"""
        body = i18n.inject_html_bundle(body, share_lang)
        return Response(body, mimetype='text/html', headers={'X-Robots-Tag': 'noindex, nofollow', 'Vary': 'Cookie, Accept-Language'})

    @bp.route(base + '/s/<token>/file', methods=['GET', 'HEAD'])
    def share_file(token):
        if ctx.accounts.limited('share-file-ip', ctx.guest_network(), 30, 600):
            return jsonify(error='Çok fazla indirme isteği yapıldı. Biraz sonra tekrar dene.'), 429
        share, target, job = _resolve_share_target(token)
        if not share:
            return jsonify(error='Paylaşım bağlantısı geçersiz veya süresi dolmuş.'), 404
        if request.method == 'HEAD':
            if int(share.get('downloads') or 0) >= _SHARE_MAX_DOWNLOADS:
                return jsonify(error='Bu paylaşım bağlantısının indirme sınırına ulaşıldı.'), 429
        elif hasattr(ctx.state, 'increment_share_downloads'):
            if ctx.state.increment_share_downloads(token, limit=_SHARE_MAX_DOWNLOADS) is None:
                return jsonify(error='Bu paylaşım bağlantısının indirme sınırına ulaşıldı.'), 429
        inline = request.args.get('inline') == '1'
        fake_job = {
            'id': share['job_id'],
            'title': share['title'],
            'download_name': '',
            'mode': share['mode'],
            'audio_format': share['ext'] if share['mode'] == 'audio' else 'mp3',
            'clip_format': share['ext'] if share['mode'] != 'audio' else 'mp4',
        }
        mime, filename, disposition = download_details(fake_job, inline=inline)
        has_oci = bool(job and ctx.oci_downloads is not None and job.get('_oci_ready'))
        if target is not None and (inline or not has_oci or request.method != 'GET'):
            resp = send_media_file(
                ctx, f'/_video_files/{share["job_id"]}/video.{share["ext"]}', target, mime, inline, filename,
                disposition=disposition,
            )
            resp.headers['Cross-Origin-Resource-Policy'] = 'same-origin'
            return resp
        oci_id = (job.get('_oci_source_job_id') or share['job_id']) if job else share['job_id']
        expires = share['expires_at']
        location = None
        if ctx.oci_downloads is not None:
            if hasattr(ctx.oci_downloads, 'share_download_url'):
                location = ctx.oci_downloads.share_download_url(oci_id, expires, ttl_s=300)
            else:
                location = ctx.oci_downloads.download_url(oci_id, expires)
        if location:
            resp = redirect(location)
            resp.headers['Cross-Origin-Resource-Policy'] = 'same-origin'
            return resp
        if target is not None:
            resp = send_media_file(
                ctx, f'/_video_files/{share["job_id"]}/video.{share["ext"]}', target, mime, inline, filename,
                disposition=disposition,
            )
            resp.headers['Cross-Origin-Resource-Policy'] = 'same-origin'
            return resp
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
    ctx.sse_stats = sse_stats
    ctx.app.register_blueprint(bp)
