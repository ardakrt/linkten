"""Stealth administrator console routes and protected APIs for Linkten."""
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
from pathlib import Path

from flask import Response, g, jsonify, redirect, request, send_file

from . import avatar_media
from . import i18n
from . import profile_view
from . import spotify_media
from .accounts import parse_ban_duration

_HEX32_RE = re.compile(r'^[a-f0-9]{32}$')
_SESS_PREFIX_RE = re.compile(r'^[a-f0-9]{10,16}$')
_SHARE_TOKEN_RE = re.compile(r'^[A-Za-z0-9_-]{16,64}$')
_ALLOWED_ADMIN_ACTIONS = frozenset({
    'approve', 'grant', 'revoke', 'grant_vip', 'revoke_vip',
    'ban', 'unban', 'delete', 'revoke_sessions', 'reset_password',
})

_TOOLS_CACHE = {'ts': 0.0, 'data': None}


def _cached_tool_versions(ctx):
    now = time.monotonic()
    if _TOOLS_CACHE['data'] is not None and (now - _TOOLS_CACHE['ts']) < 120.0:
        return dict(_TOOLS_CACHE['data'])
    ytdlp_path = str(getattr(ctx, 'YTDLP', '') or '')
    ffmpeg_dir = str(getattr(ctx, 'FFMPEG', '') or '')
    deno_path = str(getattr(ctx, 'DENO', '') or '')
    ytdlp_ver = ''
    if ytdlp_path and Path(ytdlp_path).is_file():
        try:
            proc = subprocess.run([ytdlp_path, '--version'], capture_output=True, text=True, timeout=2.5, check=False)
            if proc.returncode == 0:
                ytdlp_ver = (proc.stdout or '').strip().splitlines()[0][:32]
        except (OSError, subprocess.SubprocessError):
            ytdlp_ver = ''
    ffmpeg_bin = (Path(ffmpeg_dir) / ('ffmpeg.exe' if os.name == 'nt' else 'ffmpeg')) if ffmpeg_dir else None
    data = {
        'ytdlp': ytdlp_ver or None,
        'ffmpeg': bool(ffmpeg_bin and ffmpeg_bin.is_file()) or bool(shutil.which('ffmpeg')),
        'deno': (bool(deno_path and Path(deno_path).is_file()) or bool(shutil.which('deno'))),
        'python': f'{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}',
    }
    _TOOLS_CACHE['ts'] = now
    _TOOLS_CACHE['data'] = data
    return dict(data)


def _read_system_metrics(ctx):
    info = {
        'cpu_count': os.cpu_count() or 1,
        'load_1m': None,
        'load_5m': None,
        'load_15m': None,
        'mem_total': None,
        'mem_available': None,
        'mem_used_pct': None,
        'uptime_seconds': None,
        'tools': _cached_tool_versions(ctx),
    }
    if hasattr(os, 'getloadavg'):
        try:
            l1, l5, l15 = os.getloadavg()
            info['load_1m'] = round(l1, 2)
            info['load_5m'] = round(l5, 2)
            info['load_15m'] = round(l15, 2)
        except OSError:
            pass
    meminfo = Path('/proc/meminfo')
    if meminfo.is_file():
        try:
            parsed = {}
            for line in meminfo.read_text(encoding='utf-8', errors='ignore').splitlines():
                if ':' not in line:
                    continue
                k, val = line.split(':', 1)
                num = val.strip().split()[0]
                if num.isdigit():
                    parsed[k.strip()] = int(num) * 1024
            total = parsed.get('MemTotal')
            avail = parsed.get('MemAvailable')
            if total and avail is not None:
                info['mem_total'] = total
                info['mem_available'] = avail
                info['mem_used_pct'] = round((100.0 * max(0, total - avail)) / total, 1)
        except OSError:
            pass
    uptime = Path('/proc/uptime')
    if uptime.is_file():
        try:
            raw = uptime.read_text(encoding='utf-8', errors='ignore').split()[0]
            info['uptime_seconds'] = int(float(raw))
        except (OSError, ValueError, IndexError):
            pass
    return info


def _scan_storage(ctx):
    data_dir = Path(ctx.DATA)
    now = time.time()
    job_dirs = 0
    job_bytes = 0
    expired_dirs = 0
    expired_bytes = 0
    if data_dir.is_dir():
        with ctx.lock:
            jobs_ref = dict(ctx.jobs)
        for entry in data_dir.iterdir():
            if not entry.is_dir() or not _HEX32_RE.fullmatch(entry.name):
                continue
            job_dirs += 1
            dir_bytes = 0
            try:
                for root_p, _, files in os.walk(entry):
                    for fn in files:
                        try:
                            dir_bytes += (Path(root_p) / fn).stat().st_size
                        except OSError:
                            pass
            except OSError:
                pass
            job_bytes += dir_bytes
            j = jobs_ref.get(entry.name)
            active_states = getattr(ctx, 'ACTIVE', ('queued', 'inspecting', 'downloading', 'cancelling'))
            if j is None:
                try:
                    is_exp = entry.stat().st_mtime < now - 120
                except OSError:
                    is_exp = False
            else:
                is_exp = (
                    j.get('status') not in active_states
                    and not j.get('_action')
                    and callable(getattr(ctx, 'job_expired', None))
                    and ctx.job_expired(j, now)
                )
            if is_exp:
                expired_dirs += 1
                expired_bytes += dir_bytes
    avatars_dir = data_dir / 'avatars'
    avatars_bytes = 0
    if avatars_dir.is_dir():
        try:
            for item in avatars_dir.iterdir():
                if item.is_file():
                    avatars_bytes += item.stat().st_size
        except OSError:
            pass
    return {
        'job_dirs': job_dirs,
        'job_bytes': job_bytes,
        'expired_dirs': expired_dirs,
        'expired_bytes': expired_bytes,
        'avatars_bytes': avatars_bytes,
        'oci_enabled': bool(getattr(ctx, 'oci_downloads', None)),
    }


def register_admin(ctx):
    """Register stealth /admin UI and /api/admin/* endpoints on ctx.app."""
    flask_app = ctx.app
    base = ctx.BASE
    assets_dir = Path(ctx.ROOT) / 'admin_assets'

    def _require_admin():
        origin = request.headers.get('Origin', '')
        if origin.startswith('chrome-extension://'):
            return None
        if request.path.startswith(base + '/api/shortcut/'):
            return None
        token = request.cookies.get(ctx.COOKIE, '')
        user = ctx.accounts.authenticate(token)
        if not user or not user.get('is_admin'):
            return None
        return user

    def _page_404():
        base_href = (base.rstrip('/') + '/') if base else '/'
        return Response(
            profile_view.render_not_found(base_href=base_href, lang=i18n.get_request_lang()),
            status=404,
            mimetype='text/html',
        )

    def _api_404():
        return jsonify(error='Sayfa veya kaynak bulunamadı.'), 404

    @flask_app.get(base + '/admin')
    def admin_page():
        admin_user = _require_admin()
        if not admin_user:
            return _page_404()
        target = assets_dir / 'admin.html'
        if not target.is_file():
            return _page_404()
        g.video_user = admin_user
        lang = i18n.get_request_lang()
        pref = i18n.normalize_lang_choice(
            request.cookies.get(i18n.LANG_COOKIE)
            or admin_user.get('lang')
            or (admin_user.get('preferences') or {}).get('lang')
        )
        rendered = i18n.translate_html_document(target.read_text(encoding='utf-8'), lang, preference=pref)
        response = Response(rendered, mimetype='text/html')
        response.vary.update(('Cookie', 'Accept-Language'))
        return response

    @flask_app.get(base + '/admin/')
    def admin_page_slash():
        if not _require_admin():
            return _page_404()
        return redirect('../admin', code=301)

    @flask_app.get(base + '/admin/assets/<name>')
    def admin_asset(name):
        if not _require_admin():
            return _page_404()
        mime_map = {
            'admin.css': 'text/css; charset=utf-8',
            'admin.js': 'application/javascript; charset=utf-8',
        }
        mime = mime_map.get(name)
        if not mime:
            return _page_404()
        target = assets_dir / name
        if not target.is_file():
            return _page_404()
        return send_file(target, mimetype=mime)

    @flask_app.get(base + '/api/admin/overview')
    def admin_overview():
        if not _require_admin():
            return _api_404()
        try:
            tz_offset = int(request.args.get('tz', '-180'))
        except ValueError:
            tz_offset = -180
        stats = ctx.accounts.statistics()
        extras = ctx.accounts.admin_overview_extras(tz_offset=tz_offset)
        disk = shutil.disk_usage(ctx.DATA)
        with ctx.lock:
            all_jobs = list(ctx.jobs.values())
            statuses = {
                name: sum(1 for j in all_jobs if j.get('status') == name)
                for name in ('queued', 'inspecting', 'downloading', 'ready', 'complete', 'error')
            }
        rw = getattr(ctx, 'remote_worker', None)
        remote_enabled = bool(rw and rw.enabled())
        remote_ok = False
        remote_info = None
        if remote_enabled:
            try:
                remote_ok, remote_info = rw.health()
            except Exception:
                remote_ok, remote_info = False, None

        active_shares = len(ctx.state.list_active_shares(limit=500))
        sp_cache_dir = getattr(ctx, 'SPOTIFY_CACHE_DIR', None) or Path(ctx.DATA)
        sp_db = spotify_media.cache_db_path(sp_cache_dir)
        sp_cache_count = 0
        if sp_db.is_file():
            try:
                with sqlite3.connect(sp_db, timeout=2) as conn:
                    sp_cache_count = int(conn.execute('SELECT COUNT(*) FROM spotify_matches').fetchone()[0] or 0)
            except Exception:
                sp_cache_count = 0

        return jsonify({
            **stats,
            **extras,
            'system': _read_system_metrics(ctx),
            'storage': _scan_storage(ctx),
            'health': {
                'status': 'ok' if disk.free >= 3 * 1024 ** 3 else 'low_disk',
                'disk_total': disk.total,
                'disk_used': disk.used,
                'disk_free': disk.free,
                'queue': ctx.work.qsize(),
                'capacity': ctx.work.maxsize,
                'active': statuses['inspecting'] + statuses['downloading'],
                'ready': statuses['ready'],
                'jobs_in_memory': len(all_jobs),
                'statuses': statuses,
                'worker_alive': ctx.worker_thread.is_alive(),
                'remote_enabled': remote_enabled,
                'remote_ok': remote_ok,
                'remote_active': (remote_info or {}).get('active') if remote_info else None,
                'remote_queue': (remote_info or {}).get('queue') if remote_info else None,
                'remote_info': remote_info if isinstance(remote_info, dict) else None,
                'active_shares': active_shares,
                'spotify_cache_count': sp_cache_count,
                'checked': ctx.time.time(),
            },
        })

    @flask_app.get(base + '/api/admin/members')
    def admin_members():
        if not _require_admin():
            return _api_404()
        return jsonify(members=ctx.accounts.listing())

    @flask_app.get(base + '/api/admin/members/<member_id>')
    def admin_member_detail(member_id):
        if not _require_admin():
            return _api_404()
        if not _HEX32_RE.fullmatch(str(member_id or '')):
            return jsonify(error='Geçersiz üye kimliği.'), 400
        detail = ctx.accounts.admin_member_detail(member_id)
        if not detail:
            return jsonify(error='Üyelik bulunamadı.'), 404
        owner = 'member:' + member_id
        disk_used = 0
        if callable(getattr(ctx, 'owner_bytes', None)):
            try:
                disk_used = int(ctx.owner_bytes(owner) or 0)
            except Exception:
                disk_used = 0
        detail['usage']['disk_used_bytes'] = disk_used
        with ctx.lock:
            live_jobs = [
                {
                    'id': j.get('id'),
                    'title': j.get('title') or '(Hazırlanıyor)',
                    'platform': j.get('platform') or '-',
                    'status': j.get('status'),
                    'progress': j.get('progress', 0),
                    'mode': j.get('mode') or 'video',
                    'quality': j.get('quality'),
                    'size': j.get('size') or 0,
                    'updated': j.get('updated') or j.get('created'),
                }
                for j in ctx.jobs.values()
                if j.get('owner') == owner
            ]
        live_jobs.sort(key=lambda x: -(x.get('updated') or 0))
        detail['live_jobs'] = live_jobs[:20]
        return jsonify(detail)

    def _dispatch_ban_email(target_email, **kwargs):
        sender = getattr(ctx, 'send_ban_email', None)
        if not callable(sender) or not target_email:
            return False
        mail_lang = kwargs.pop('lang', None) or i18n.get_request_lang()
        result = {'done': False, 'ok': False}

        def _run():
            try:
                ok, _ = sender(target_email, lang=mail_lang, **kwargs)
                result['ok'] = bool(ok)
            except Exception:
                ctx.app.logger.exception('Admin ban email delivery failed')
                result['ok'] = False
            finally:
                result['done'] = True

        worker = threading.Thread(target=_run, daemon=True, name='akis-admin-ban-mail')
        worker.start()
        worker.join(timeout=0.15)
        return result['ok'] if result['done'] else True

    @flask_app.post(base + '/api/admin/members/<member_id>/security')
    def admin_member_security(member_id):
        admin_user = _require_admin()
        if not admin_user:
            return _api_404()
        if ctx.accounts.limited('admin-member-security', admin_user['id'], 60, 300):
            return jsonify(error='Çok fazla yönetici işlemi yapıldı. Biraz sonra tekrar dene.'), 429
        if not _HEX32_RE.fullmatch(str(member_id or '')):
            return jsonify(error='Geçersiz üye kimliği.'), 400
        if member_id != admin_user['id'] and ctx.accounts.is_admin_member(member_id):
            return jsonify(error='Yönetici hesapları yalnızca admin.example.com üzerinden yönetilebilir.'), 403
        payload = request.get_json(silent=True) or {}
        action = str(payload.get('action') or '').strip()
        try:
            if action == 'revoke_session':
                session_id = str(payload.get('session_id') or '').strip()
                if not _SESS_PREFIX_RE.fullmatch(session_id):
                    return jsonify(error='Geçersiz oturum kimliği.'), 400
                closed = ctx.accounts.revoke_single_session(member_id, session_id, actor_id=admin_user['id'])
                return jsonify(ok=True, closed=closed)
            if action == 'untrust_ip':
                ip = str(payload.get('ip') or '').strip()
                removed = ctx.accounts.remove_trusted_ip(member_id, ip, actor_id=admin_user['id'])
                return jsonify(ok=True, removed=removed)
            if action == 'revoke_shortcut':
                removed = ctx.accounts.revoke_shortcut_key(member_id, actor_id=admin_user['id'])
                return jsonify(ok=True, removed=removed)
        except ValueError as err:
            return jsonify(error=str(err)), 400
        return jsonify(error='Geçersiz güvenlik işlemi.'), 400

    @flask_app.post(base + '/api/admin/members/action')
    def admin_member_action():
        admin_user = _require_admin()
        if not admin_user:
            return _api_404()
        if ctx.accounts.limited('admin-member-action', admin_user['id'], 60, 300):
            return jsonify(error='Çok fazla yönetici işlemi yapıldı. Biraz sonra tekrar dene.'), 429
        payload = request.get_json(silent=True) or {}
        member_id = str(payload.get('id') or '').strip()
        action = str(payload.get('action') or '').strip()
        if not _HEX32_RE.fullmatch(member_id):
            return jsonify(error='Geçerli bir üye seç.'), 400
        if action in ('grant_admin', 'revoke_admin'):
            return jsonify(error='Admin yetkisi yalnızca admin.example.com üzerinden değiştirilebilir.'), 403
        if action not in _ALLOWED_ADMIN_ACTIONS:
            return jsonify(error='Geçersiz üyelik işlemi.'), 400
        if member_id == admin_user['id'] and action in ('revoke', 'delete', 'ban'):
            return jsonify(error='Kendi yönetici hesabının erişimini kapatamaz, yasaklayamaz veya silemezsin.'), 400
        if action in ('ban', 'revoke', 'delete', 'reset_password', 'revoke_sessions') and ctx.accounts.is_admin_member(member_id):
            return jsonify(error='Yönetici hesapları yalnızca admin.example.com üzerinden yönetilebilir.'), 403
        reason = str(payload.get('reason') or '').strip()[:240]
        try:
            if action == 'revoke_sessions':
                closed = ctx.accounts.revoke_member_sessions(member_id, actor_id=admin_user['id'])
                return jsonify(ok=True, closed=closed)
            if action == 'reset_password':
                new_password = payload.get('password') or ''
                target_email = ctx.accounts.member_email(member_id)
                if not target_email:
                    return jsonify(error='Üyelik bulunamadı.'), 404
                if not ctx.login_slots.acquire(blocking=False):
                    return jsonify(error='Hesap servisi meşgul. Biraz sonra tekrar dene.'), 429
                try:
                    ctx.accounts.set_password(target_email, new_password, actor_id=admin_user['id'])
                finally:
                    ctx.login_slots.release()
                return jsonify(ok=True)
            target_email = None
            duration_seconds = parse_ban_duration(payload) if action == 'ban' else 0
            now = ctx.time.time()
            ban_expires = (now + duration_seconds) if (action == 'ban' and duration_seconds > 0) else 0
            if action in ('ban', 'unban'):
                target_email = ctx.accounts.member_email(member_id)
            ctx.accounts.manage(member_id, action, reason=reason, duration_seconds=duration_seconds, actor_id=admin_user['id'])
            if action == 'delete':
                avatar_media.delete_avatar(ctx.DATA, member_id)
            if action in ('revoke', 'delete', 'ban'):
                ctx.invalidate_member_jobs(member_id, action in ('delete', 'ban'))
            if action == 'ban' and target_email and hasattr(ctx, 'send_ban_email'):
                ok = _dispatch_ban_email(target_email, reason=reason, banned_at=now, ban_expires=ban_expires, unban=False)
                return jsonify(ok=True, email_sent=ok, ban_expires=ban_expires)
            if action == 'unban' and target_email and hasattr(ctx, 'send_ban_email'):
                ok = _dispatch_ban_email(target_email, banned_at=now, unban=True)
                return jsonify(ok=True, email_sent=ok)
        except ValueError as err:
            return jsonify(error=str(err)), 400
        return jsonify(ok=True)

    @flask_app.get(base + '/api/admin/jobs')
    def admin_jobs():
        if not _require_admin():
            return _api_404()
        members_by_id = {m['id']: m['email'] for m in ctx.accounts.listing()}
        with ctx.lock:
            snapshot = list(ctx.jobs.values())
        active_order = {'downloading': 0, 'inspecting': 1, 'queued': 2, 'ready': 3, 'cancelling': 4, 'error': 5, 'complete': 6, 'cancelled': 7}
        snapshot.sort(key=lambda j: (active_order.get(j.get('status'), 9), -(j.get('updated') or j.get('created') or 0)))
        items = []
        for j in snapshot[:120]:
            owner = str(j.get('owner') or '')
            if owner.startswith('member:'):
                owner_label = members_by_id.get(owner[7:], owner)
            elif owner.startswith('guest:'):
                owner_label = 'Misafir (' + owner[6:12] + ')'
            else:
                owner_label = owner or '-'
            items.append({
                'id': j.get('id'),
                'owner': owner_label,
                'owner_id': owner[7:] if owner.startswith('member:') else None,
                'platform': j.get('platform') or '-',
                'title': j.get('title') or '(Hazırlanıyor)',
                'url': j.get('url') or '',
                'status': j.get('status'),
                'phase': j.get('phase'),
                'progress': j.get('progress', 0),
                'mode': j.get('mode') or 'video',
                'media_type': j.get('media_type') or 'video',
                'quality': j.get('quality'),
                'size': j.get('size') or 0,
                'worker': 'aws' if j.get('_remote_worker') else 'oracle',
                'timings': j.get('timings') or {},
                'options': {
                    k: j.get(k) for k in ('clip_start', 'clip_end', 'sponsorblock', 'audio_format', 'subtitle_lang', 'subtitle_mode')
                    if j.get(k) not in (None, '', False)
                },
                'error': j.get('error'),
                'created': j.get('created'),
                'updated': j.get('updated') or j.get('created'),
            })
        return jsonify(jobs=items)

    @flask_app.post(base + '/api/admin/jobs/<job_id>/cancel')
    def admin_cancel_job(job_id):
        if not _require_admin():
            return _api_404()
        if not _HEX32_RE.fullmatch(str(job_id or '')):
            return jsonify(error='Geçersiz işlem kimliği.'), 400
        with ctx.lock:
            job = ctx.jobs.get(job_id)
            if not job:
                return jsonify(error='İşlem bulunamadı.'), 404
            job['cancel_requested'] = True
            pending = {key for key, _action in ctx.work.pending()}
            if job_id in pending:
                ctx.work.discard(job_id)
                job['status'] = 'cancelled'
                job['_action'] = None
                ctx.accounts.finish_job(job_id, 'cancelled', job)
            elif job.get('status') in ('queued', 'inspecting', 'downloading', 'cancelling') or job.get('_action') == 'preview':
                job['status'] = 'cancelling'
            ctx.state.save(job)
        if callable(getattr(ctx, 'clear_ephemeral_cookies', None)):
            ctx.clear_ephemeral_cookies(job_id)
        if callable(getattr(ctx, 'cancel_prewarm', None)):
            ctx.cancel_prewarm(job_id)
        rw = getattr(ctx, 'remote_worker', None)
        if rw and rw.enabled():
            try:
                rw.cancel_job(job_id)
            except Exception:
                pass
        return jsonify(ok=True)

    @flask_app.get(base + '/api/admin/shares')
    def admin_shares():
        if not _require_admin():
            return _api_404()
        members_by_id = {m['id']: m['email'] for m in ctx.accounts.listing()}
        shares = ctx.state.list_active_shares(limit=100)
        for s in shares:
            owner = str(s.get('owner') or '')
            s['owner_label'] = members_by_id.get(owner[7:], owner) if owner.startswith('member:') else owner
        return jsonify(shares=shares)

    @flask_app.delete(base + '/api/admin/shares/<token>')
    def admin_revoke_share(token):
        if not _require_admin():
            return _api_404()
        if not _SHARE_TOKEN_RE.fullmatch(str(token or '')):
            return jsonify(error='Geçersiz paylaşım bağlantısı.'), 400
        if not ctx.state.revoke_share_admin(token):
            return jsonify(error='Paylaşım bağlantısı bulunamadı.'), 404
        return jsonify(ok=True)

    @flask_app.post(base + '/api/admin/maintenance')
    def admin_maintenance():
        if not _require_admin():
            return _api_404()
        payload = request.get_json(silent=True) or {}
        action = str(payload.get('action') or '').strip()
        if action == 'purge_shares':
            removed = int(ctx.state.purge_expired_shares() or 0)
            return jsonify(ok=True, message=f'{removed} süresi dolmuş/iptal edilmiş paylaşım kaydı temizlendi.')
        if action == 'clear_spotify_cache':
            sp_cache_dir = getattr(ctx, 'SPOTIFY_CACHE_DIR', None) or Path(ctx.DATA)
            removed = spotify_media.clear_match_cache(sp_cache_dir)
            if not removed and not spotify_media.cache_db_path(sp_cache_dir).is_file():
                return jsonify(ok=True, message='Spotify eşleşme önbelleği zaten boş.')
            return jsonify(ok=True, message=f'{removed} Spotify eşleşme önbellek kaydı temizlendi.')
        if action == 'purge_expired_auth':
            removed = int(ctx.accounts.purge_expired_auth_artifacts() or 0)
            return jsonify(ok=True, message=f'{removed} süresi dolmuş güvenlik kodu ve hız limiti kaydı temizlendi.')
        if action == 'purge_expired_jobs':
            data_dir = Path(ctx.DATA)
            now = ctx.time.time()
            removed_dirs = 0
            freed_bytes = 0
            to_delete = []
            active_states = getattr(ctx, 'ACTIVE', ('queued', 'inspecting', 'downloading', 'cancelling'))
            with ctx.lock:
                for jid, j in list(ctx.jobs.items()):
                    if j.get('status') in active_states or j.get('_action'):
                        continue
                    if callable(getattr(ctx, 'job_expired', None)) and ctx.job_expired(j, now):
                        to_delete.append(jid)
                for jid in to_delete:
                    ctx.work.discard(jid)
                    ctx.jobs.pop(jid, None)
                    ctx.state.delete(jid)
            for jid in to_delete:
                if callable(getattr(ctx, 'clear_ephemeral_cookies', None)):
                    ctx.clear_ephemeral_cookies(jid)
                if callable(getattr(ctx, 'cancel_prewarm', None)):
                    ctx.cancel_prewarm(jid)
            deleted_set = set(to_delete)
            if data_dir.is_dir():
                for entry in data_dir.iterdir():
                    if not entry.is_dir() or not _HEX32_RE.fullmatch(entry.name):
                        continue
                    with ctx.lock:
                        if entry.name in ctx.jobs:
                            continue
                    size = 0
                    try:
                        if entry.name not in deleted_set and entry.stat().st_mtime >= now - 120:
                            continue
                        for root_p, _, files in os.walk(entry):
                            for fn in files:
                                try:
                                    size += (Path(root_p) / fn).stat().st_size
                                except OSError:
                                    pass
                        with ctx.lock:
                            if entry.name in ctx.jobs:
                                continue
                        shutil.rmtree(entry, ignore_errors=True)
                        removed_dirs += 1
                        freed_bytes += size
                    except OSError:
                        pass
            freed_mb = round(freed_bytes / (1024 * 1024), 1)
            return jsonify(ok=True, removed=removed_dirs, freed_bytes=freed_bytes,
                           message=f'{removed_dirs} süresi dolmuş iş klasörü temizlendi ({freed_mb} MB boşaltıldı).')
        return jsonify(error='Geçersiz bakım işlemi.'), 400

    @flask_app.get(base + '/api/admin/export')
    def admin_export():
        if not _require_admin():
            return _api_404()
        try:
            tz_offset = int(request.args.get('tz', '-180'))
        except ValueError:
            tz_offset = -180
        payload = {
            'exported_at': ctx.time.time(),
            'stats': ctx.accounts.statistics(),
            'overview_extras': ctx.accounts.admin_overview_extras(tz_offset=tz_offset),
            'system': _read_system_metrics(ctx),
            'storage': _scan_storage(ctx),
            'members': ctx.accounts.listing(),
        }
        body = json.dumps(payload, ensure_ascii=False, indent=2)
        return Response(
            body,
            mimetype='application/json',
            headers={
                'Content-Disposition': 'attachment; filename="linkten-admin-report.json"',
                'Cache-Control': 'no-store',
            },
        )
