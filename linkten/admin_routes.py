"""Stealth administrator console routes and protected APIs for Linkten."""
import json
import os
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

from flask import Response, g, jsonify, redirect, request, send_file

from . import avatar_media
from . import i18n
from . import maintenance as maintenance_mod
from . import profile_view
from . import spotify_media
from . import subscriptions
from .accounts import _search_fold, parse_ban_duration

_HEX32_RE = re.compile(r'^[a-f0-9]{32}$')
_SESS_PREFIX_RE = re.compile(r'^[a-f0-9]{10,16}$')
_SHARE_TOKEN_RE = re.compile(r'^[A-Za-z0-9_-]{16,64}$')
_ALLOWED_ADMIN_ACTIONS = frozenset({
    'approve', 'grant', 'revoke', 'grant_vip', 'revoke_vip',
    'ban', 'unban', 'delete', 'revoke_sessions', 'reset_password',
})

_TOOLS_CACHE_LOCK = threading.Lock()
_TOOLS_CACHE = {'ts': 0.0, 'key': None, 'data': None}
_WARP_CACHE_LOCK = threading.Lock()
_WARP_CACHE = {'ts': 0.0, 'key': None, 'data': None}
_STORAGE_CACHE_LOCK = threading.Lock()
_STORAGE_CACHE = {'ts': 0.0, 'key': None, 'data': None}

_FFMPEG_VER_RE = re.compile(r'ffmpeg\s+version\s+(\S+)', re.IGNORECASE)
_LOG_SCRUB_RULES = (
    (re.compile(r'(?i)(\b(?:set-cookie|cookie|authorization|proxy-authorization)\s*:\s*)[^\r\n]+'), r'\1[REDACTED]'),
    (re.compile(r'(?i)(\b(?:bearer|basic)\s+)[A-Za-z0-9._~+/=-]{6,}'), r'\1[REDACTED]'),
    (re.compile(r'(?i)(["\'](?:cookies|cookie|authorization|proxy-authorization|x-csrf-token|x-guest-token|x-ig-www-claim|password|passwd|secret|token|access_token|refresh_token|id_token|api_key|apikey)["\']\s*:\s*)(?:"(?:[^"\\]|\\.)*"|\'(?:[^\'\\]|\\.)*\')'), r'\1"[REDACTED]"'),
    (re.compile(r'(?i)\b((?:https?|socks5h?)://)[^:@/\s]+:[^@/\s]+@'), r'\1[REDACTED]@'),
    (re.compile(r'(/p/)[^/\s]+(/n/)'), r'\1[REDACTED]\2'),
    (re.compile(r'(?i)(--cookies(?:=|\s+))(?:"[^"]+"|\'[^\']+\'|\S+)'), r'\1[REDACTED_PATH]'),
    (re.compile(r'(?i)(--proxy(?:=|\s+))(?:"[^"]+"|\'[^\']+\'|\S+)'), r'\1[REDACTED_PROXY]'),
    (re.compile(r'(?i)((?:^|[\s?&;,\[\(\{"\'])[A-Za-z0-9_.-]*(?:token|secret|passwd|password|apikey|api_key|session_?id|signature|csrftoken|sapisid|sid_tt)\s*=\s*)([^\s&\'";,\])\}]+)'), r'\1[REDACTED]'),
    (re.compile(r'(?i)((?:^|[\s?&;,\[\(\{"\'])(?:[A-Za-z0-9.-]+_)?_*(?:sig|lsig|auth|pwd|key|client_secret|ct0|xs|c_user|ds_user_id)\s*=\s*)([^\s&\'";,\])\}]+)'), r'\1[REDACTED]'),
    (re.compile(r'(?i)(?:[A-Za-z]:\\|/)?[^\s\'"]*cookies[^\s\'"]*\.(?:txt|sqlite3?|db|json)\b'), '[REDACTED_COOKIES_PATH]'),
    (re.compile(r'(?i)\.cookies[A-Za-z0-9._-]*'), '[REDACTED_COOKIES_PATH]'),
    (re.compile(r'\b(?:akis|lnk)_[A-Za-z0-9_-]{12,}\b'), '[REDACTED_TOKEN]'),
    (re.compile(r'\bbot\d+:[A-Za-z0-9_-]{10,}\b'), 'bot[REDACTED]'),
)
_ALERT_SECRET_RE = re.compile(r'\bbot\d+:[A-Za-z0-9_-]{10,}\b')


def _run_first_line(cmd, timeout=2.5):
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, check=False)
        if proc.returncode == 0:
            lines = [ln.strip() for ln in (proc.stdout or '').splitlines() if ln.strip()]
            return lines[0] if lines else ''
    except (OSError, subprocess.SubprocessError):
        pass
    return ''


def _probe_gallery_dl_version(ctx):
    root = Path(getattr(ctx, 'ROOT', '.') or '.')
    candidates = [
        root / 'photo-runtime' / 'bin' / 'gallery-dl',
        root / 'photo-runtime' / 'Scripts' / 'gallery-dl.exe',
    ]
    for cand in candidates:
        if cand.is_file():
            ver = _run_first_line([str(cand), '--version'])
            if ver:
                return ver[:32]
    photo_py = os.environ.get('PHOTO_EXTRACT_PYTHON') or str(root / 'photo-runtime' / 'bin' / 'python')
    if photo_py and Path(photo_py).is_file():
        ver = _run_first_line([photo_py, '-c', 'import gallery_dl.version as v; print(getattr(v, "__version__", ""))'])
        if ver:
            return ver[:32]
    which_gdl = shutil.which('gallery-dl')
    if which_gdl:
        ver = _run_first_line([which_gdl, '--version'])
        if ver:
            return ver[:32]
    try:
        import gallery_dl.version as _gdl_ver
        v = str(getattr(_gdl_ver, '__version__', '') or '').strip()
        if v:
            return v[:32]
    except Exception:
        pass
    return None


def _probe_curl_cffi_version(ctx):
    worker_py = str(getattr(ctx, 'YTDLP_WORKER_PYTHON', '') or '')
    if worker_py and Path(worker_py).is_file():
        ver = _run_first_line([worker_py, '-c', 'import curl_cffi; print(getattr(curl_cffi, "__version__", ""))'])
        if ver:
            return ver[:32]
    try:
        import curl_cffi as _cc
        v = str(getattr(_cc, '__version__', '') or '').strip()
        if v:
            return v[:32]
    except Exception:
        pass
    return None


def _cached_tool_versions(ctx):
    ytdlp_path = str(getattr(ctx, 'YTDLP', '') or '')
    ffmpeg_dir = str(getattr(ctx, 'FFMPEG', '') or '')
    deno_path = str(getattr(ctx, 'DENO', '') or '')
    worker_py = str(getattr(ctx, 'YTDLP_WORKER_PYTHON', '') or '')
    cache_key = (ytdlp_path, ffmpeg_dir, deno_path, worker_py)
    now = time.monotonic()
    with _TOOLS_CACHE_LOCK:
        if _TOOLS_CACHE['data'] is not None and _TOOLS_CACHE['key'] == cache_key and (now - _TOOLS_CACHE['ts']) < 120.0:
            return dict(_TOOLS_CACHE['data'])

    ytdlp_ver = ''
    if ytdlp_path and Path(ytdlp_path).is_file():
        ytdlp_ver = _run_first_line([ytdlp_path, '--version'])[:32]

    ffmpeg_bin = (Path(ffmpeg_dir) / ('ffmpeg.exe' if os.name == 'nt' else 'ffmpeg')) if ffmpeg_dir else None
    ffmpeg_exec = str(ffmpeg_bin) if (ffmpeg_bin and ffmpeg_bin.is_file()) else shutil.which('ffmpeg')
    ffmpeg_ver = None
    if ffmpeg_exec:
        ff_line = _run_first_line([ffmpeg_exec, '-version'])
        if ff_line:
            m = _FFMPEG_VER_RE.search(ff_line)
            ffmpeg_ver = (m.group(1) if m else ff_line)[:48]

    deno_exec = deno_path if (deno_path and Path(deno_path).is_file()) else shutil.which('deno')
    deno_ver = None
    if deno_exec:
        d_line = _run_first_line([deno_exec, '--version'])
        if d_line:
            deno_ver = d_line[:48]

    data = {
        'ytdlp': ytdlp_ver or None,
        'ffmpeg': bool(ffmpeg_exec),
        'ffmpeg_version': ffmpeg_ver,
        'deno': bool(deno_exec),
        'deno_version': deno_ver,
        'gallery_dl': _probe_gallery_dl_version(ctx),
        'curl_cffi': _probe_curl_cffi_version(ctx),
        'python': f'{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}',
    }
    with _TOOLS_CACHE_LOCK:
        _TOOLS_CACHE['ts'] = now
        _TOOLS_CACHE['key'] = cache_key
        _TOOLS_CACHE['data'] = data
    return dict(data)


def _read_process_metrics(proc_root=Path('/proc'), cgroup_root=Path('/sys/fs/cgroup')):
    rss_bytes = None
    peak_rss_bytes = None
    memory_limit_bytes = None
    threads = None
    open_fds = None

    status_path = proc_root / 'self' / 'status'
    if status_path.is_file():
        try:
            for line in status_path.read_text(encoding='utf-8', errors='ignore').splitlines():
                if ':' not in line:
                    continue
                k, val = line.split(':', 1)
                parts = val.strip().split()
                if not parts or not parts[0].isdigit():
                    continue
                k = k.strip()
                if k == 'VmRSS':
                    rss_bytes = int(parts[0]) * 1024
                elif k == 'VmHWM':
                    peak_rss_bytes = int(parts[0]) * 1024
                elif k == 'Threads':
                    threads = int(parts[0])
        except OSError:
            pass

    for cg_path in (cgroup_root / 'memory.max', cgroup_root / 'memory' / 'memory.limit_in_bytes'):
        if cg_path.is_file():
            try:
                raw = cg_path.read_text(encoding='utf-8', errors='ignore').strip()
                if raw.isdigit():
                    val = int(raw)
                    if 0 < val < (1 << 60):
                        memory_limit_bytes = val
                        break
            except OSError:
                pass

    fd_dir = proc_root / 'self' / 'fd'
    if fd_dir.is_dir():
        try:
            open_fds = len(os.listdir(fd_dir))
        except OSError:
            pass

    return {
        'rss_bytes': rss_bytes,
        'peak_rss_bytes': peak_rss_bytes,
        'memory_limit_bytes': memory_limit_bytes,
        'threads': threads,
        'open_fds': open_fds,
    }


def _read_runtime_metrics(ctx, *, remote_enabled=False):
    worker_count = int(getattr(ctx, 'WORKER_COUNT', len(getattr(ctx, 'worker_threads', ())) or 1))
    pool_max = int(getattr(ctx, 'EXTRACTOR_POOL_SIZE', 1))
    pool_warm = 0
    try:
        primary = getattr(ctx, 'extractor_worker', None)
        if primary is not None and callable(getattr(primary, 'poll', None)) and primary.poll() is None:
            pool_warm += 1
    except Exception:
        pass
    try:
        pool_lock = getattr(ctx, '_extractor_pool_lock', None)
        pool_list = getattr(ctx, '_extractor_pool', None)
        if pool_list is not None:
            if pool_lock is not None:
                with pool_lock:
                    snapshot = list(pool_list)
            else:
                snapshot = list(pool_list)
            pool_warm += sum(
                1 for p in snapshot
                if p is not None and callable(getattr(p, 'poll', None)) and p.poll() is None
            )
    except Exception:
        pass

    try:
        ffmpeg_total = max(1, int(os.environ.get('AKIS_FFMPEG_SLOTS') or min(4, max(2, os.cpu_count() or 2))))
    except ValueError:
        ffmpeg_total = max(2, min(4, os.cpu_count() or 2))
    ffmpeg_in_use = 0
    sem = getattr(ctx, 'ffmpeg_semaphore', None)
    if sem is not None and isinstance(getattr(sem, '_value', None), int):
        avail = max(0, int(sem._value))
        if avail > ffmpeg_total:
            ffmpeg_total = avail
        ffmpeg_in_use = max(0, ffmpeg_total - avail)

    sse_info = {'active': 0, 'max': 12}
    sse_fn = getattr(ctx, 'sse_stats', None)
    if callable(sse_fn):
        try:
            res = sse_fn()
            if isinstance(res, dict):
                sse_info = {
                    'active': int(res.get('active', 0) or 0),
                    'max': int(res.get('max', 12) or 12),
                }
        except Exception:
            pass

    return {
        'mode': 'remote_worker' if remote_enabled else 'local_oracle',
        'worker_count': worker_count,
        'extractor_pool_warm': pool_warm,
        'extractor_pool_max': pool_max,
        'ffmpeg_slots_total': ffmpeg_total,
        'ffmpeg_slots_in_use': ffmpeg_in_use,
        'sse_active': sse_info['active'],
        'sse_max': sse_info['max'],
        'download_rate': str(getattr(ctx, 'DOWNLOAD_RATE', '') or ''),
        'youtube_proxy_configured': bool(str(getattr(ctx, 'YOUTUBE_PROXY', '') or '').strip()),
    }


def _read_system_metrics(ctx, *, remote_enabled=False):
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
        'process': _read_process_metrics(),
        'runtime': _read_runtime_metrics(ctx, remote_enabled=remote_enabled),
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


def _last_warp_rotation_epoch(ctx):
    raw = getattr(ctx, '_last_warp_rotation', None)
    if raw is None:
        return None
    try:
        val = float(raw)
    except (TypeError, ValueError):
        return None
    if val > 1_500_000_000:
        return round(val, 3)
    age = max(0.0, time.monotonic() - val)
    return round(time.time() - age, 3)


def _read_warp_status(ctx, *, force=False):
    warp_cli = str(getattr(ctx, 'WARP_CLI', '/usr/bin/warp-cli') or '')
    yt_proxy = str(getattr(ctx, 'YOUTUBE_PROXY', '') or '').strip()
    cache_key = (warp_cli, yt_proxy)
    now = time.monotonic()
    if not force:
        with _WARP_CACHE_LOCK:
            if _WARP_CACHE['data'] is not None and _WARP_CACHE['key'] == cache_key and (now - _WARP_CACHE['ts']) < 30.0:
                cached = dict(_WARP_CACHE['data'])
                cached['last_rotation'] = _last_warp_rotation_epoch(ctx)
                return cached

    installed = bool(warp_cli and Path(warp_cli).is_file())
    connected = False
    status_text = 'not_installed'
    if installed:
        try:
            proc = subprocess.run(
                [warp_cli, '--accept-tos', 'status'],
                capture_output=True, text=True, timeout=3.0, check=False,
            )
            out_lines = [ln.strip() for ln in (proc.stdout or '').splitlines() if ln.strip()]
            raw_line = next((ln for ln in out_lines if ln.startswith('Status update:')), out_lines[0] if out_lines else '')
            clean_line = raw_line.replace('Status update:', '', 1).strip() if raw_line else ''
            connected = (proc.returncode == 0 and 'Connected' in (proc.stdout or ''))
            status_text = clean_line[:80] if clean_line else ('Connected' if connected else 'Disconnected')
        except (OSError, subprocess.SubprocessError):
            connected = False
            status_text = 'error'

    proxy_ok = None
    if yt_proxy:
        try:
            u = urlsplit(yt_proxy)
            if u.hostname in ('127.0.0.1', 'localhost', '::1') and u.port:
                try:
                    from . import network_guard as _ng
                    _conn_fn = getattr(_ng, '_ORIG_CREATE_CONNECTION', None) or socket.create_connection
                    with _conn_fn((u.hostname, int(u.port)), timeout=1.0):
                        proxy_ok = True
                except OSError:
                    proxy_ok = False
        except ValueError:
            proxy_ok = False

    data = {
        'installed': installed,
        'connected': connected,
        'status': status_text,
        'proxy_ok': proxy_ok,
        'last_rotation': _last_warp_rotation_epoch(ctx),
    }
    with _WARP_CACHE_LOCK:
        _WARP_CACHE['ts'] = now
        _WARP_CACHE['key'] = cache_key
        _WARP_CACHE['data'] = dict(data)
    return data


def _load_ops_json(path):
    try:
        if not path.is_file():
            return None
        data = json.loads(path.read_text(encoding='utf-8'))
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def _clean_alert_text(value):
    cleaned = re.sub(r'[\x00-\x08\x0b-\x1f\x7f]+', '', str(value or '').strip())
    for pattern, repl in _LOG_SCRUB_RULES:
        cleaned = pattern.sub(repl, cleaned)
    cleaned = _ALERT_SECRET_RE.sub('bot[REDACTED]', cleaned)
    return cleaned[:240]


def _read_ops_state():
    state_dir = Path(os.environ.get('AKIS_OPS_STATE_DIR', '/var/lib/akis-ops'))

    health_raw = _load_ops_json(state_dir / 'health-state.json')
    health_state = None
    if health_raw is not None:
        fc = health_raw.get('failed_checks')
        health_state = {
            'failing': bool(health_raw.get('failing')),
            'last_status': health_raw.get('last_status'),
            'last_run_utc': health_raw.get('last_run_utc'),
            'last_alert_utc': health_raw.get('last_alert_utc'),
            'failed_checks': [str(c)[:64] for c in fc[:32]] if isinstance(fc, list) else [],
        }

    backup_raw = _load_ops_json(state_dir / 'backup-status.json')
    backup_status = None
    if backup_raw is not None:
        aws_raw = backup_raw.get('aws_backup')
        aws_safe = None
        if isinstance(aws_raw, dict):
            aws_safe = {
                k: aws_raw.get(k)
                for k in ('ok', 'skipped', 'reason', 'bytes', 'error')
                if k in aws_raw
            }
            if 'error' in aws_safe and aws_safe['error'] is not None:
                aws_safe['error'] = _clean_alert_text(aws_safe['error'])
        srv = backup_raw.get('sample_restore_verified')
        backup_status = {
            'state': backup_raw.get('state'),
            'started_utc': backup_raw.get('started_utc'),
            'completed_utc': backup_raw.get('completed_utc'),
            'duration_seconds': backup_raw.get('duration_seconds'),
            'sample_restore_verified': bool(srv) if srv is not None else None,
            'aws_backup': aws_safe,
            'error': _clean_alert_text(backup_raw.get('error')) if backup_raw.get('error') else None,
        }

    probe_raw = _load_ops_json(state_dir / 'download-probe.json')
    download_probe = None
    if probe_raw is not None:
        def _clean_sample(s):
            return {
                'at': s.get('at'),
                'ok': bool(s.get('ok')),
                'prepare_ms': s.get('prepare_ms'),
                'total_ms': s.get('total_ms'),
                'error': _clean_alert_text(s.get('error')) if s.get('error') else None,
            }

        platforms_out = {}
        raw_plats = probe_raw.get('platforms')
        if isinstance(raw_plats, dict):
            for pname, pinfo in raw_plats.items():
                if not isinstance(pinfo, dict):
                    continue
                samples = pinfo.get('samples') if isinstance(pinfo.get('samples'), list) else []
                recent = [_clean_sample(s) for s in samples[-12:] if isinstance(s, dict)]
                latest_raw = pinfo.get('latest')
                if isinstance(latest_raw, dict):
                    latest = _clean_sample(latest_raw)
                elif recent:
                    latest = dict(recent[-1])
                else:
                    latest = None
                platforms_out[str(pname)[:64]] = {
                    'latest': latest,
                    'success_pct': pinfo.get('success_pct'),
                    'median_prepare_ms': pinfo.get('median_prepare_ms'),
                    'sample_count': len(samples),
                    'recent_samples': recent,
                }
        download_probe = {
            'at': probe_raw.get('at'),
            'platforms': platforms_out,
        }

    alerts_raw = _load_ops_json(state_dir / 'alerts-v2.json')
    alerts = None
    if alerts_raw is not None:
        active_incidents = []
        recent_sent = []
        checks = alerts_raw.get('checks')
        if isinstance(checks, dict):
            for cname, item in checks.items():
                if not isinstance(item, dict):
                    continue
                st = str(item.get('level') or item.get('state') or item.get('status') or item.get('severity') or '').strip().lower()
                is_active = bool(item.get('failing') or item.get('active')) or (st not in ('', 'ok', 'resolved', 'healthy'))
                detail_txt = _clean_alert_text(item.get('detail') or item.get('message') or '')
                if is_active:
                    active_incidents.append({
                        'check': str(cname)[:64],
                        'severity': st or 'error',
                        'detail': detail_txt,
                        'since': item.get('since') or item.get('started') or item.get('first_seen') or item.get('opened_at'),
                        'last_sent': item.get('last_sent'),
                    })
                if item.get('last_sent'):
                    recent_sent.append({
                        'check': str(cname)[:64],
                        'severity': st or 'info',
                        'detail': detail_txt,
                        'sent_at': item.get('last_sent'),
                    })
        if not active_incidents and isinstance(alerts_raw.get('active_incidents'), list):
            for item in alerts_raw['active_incidents'][:50]:
                if not isinstance(item, dict):
                    continue
                active_incidents.append({
                    'check': str(item.get('check') or item.get('name') or '')[:64],
                    'severity': str(item.get('level') or item.get('severity') or item.get('state') or 'error')[:32],
                    'detail': _clean_alert_text(item.get('detail') or item.get('message') or ''),
                    'since': item.get('since') or item.get('started') or item.get('first_seen'),
                    'last_sent': item.get('last_sent'),
                })
        raw_sent = alerts_raw.get('recent_sent') if isinstance(alerts_raw.get('recent_sent'), list) else (
            alerts_raw.get('history') if isinstance(alerts_raw.get('history'), list) else None
        )
        if raw_sent:
            seen_sent = {(r['check'], r['sent_at']) for r in recent_sent}
            for item in raw_sent[:50]:
                if not isinstance(item, dict):
                    continue
                chk = str(item.get('check') or item.get('name') or '')[:64]
                sent_at = item.get('sent_at') or item.get('last_sent') or item.get('at')
                if (chk, sent_at) in seen_sent:
                    continue
                seen_sent.add((chk, sent_at))
                recent_sent.append({
                    'check': chk,
                    'severity': str(item.get('level') or item.get('severity') or item.get('state') or 'info')[:32],
                    'detail': _clean_alert_text(item.get('detail') or item.get('message') or ''),
                    'sent_at': sent_at,
                })
        recent_sent.sort(key=lambda x: float(x.get('sent_at') or 0) if isinstance(x.get('sent_at'), (int, float)) else 0.0, reverse=True)
        alerts = {
            'active_incidents': active_incidents[:50],
            'recent_sent': recent_sent[:20],
        }

    return {
        'health_state': health_state,
        'backup_status': backup_status,
        'download_probe': download_probe,
        'alerts': alerts,
    }


def _read_oci_stats(ctx, all_jobs):
    oci = getattr(ctx, 'oci_downloads', None)
    if oci is not None and callable(getattr(oci, 'stats', None)):
        base_stats = dict(oci.stats())
    else:
        base_stats = {
            'enabled': False,
            'bucket': None,
            'used_bytes': 0,
            'max_bytes': 0,
            'used_pct': 0.0,
            'object_count': 0,
            'inflight_count': 0,
            'active_refs': 0,
            'pending_par_deletes': 0,
        }
    completed = [j for j in all_jobs if j.get('status') == 'complete']
    oci_live = sum(1 for j in completed if j.get('_oci_ready'))
    local_live = len(completed) - oci_live
    base_stats['delivery_live'] = {'oci': oci_live, 'local': local_live}
    return base_stats


def _file_size_or_zero(path):
    try:
        return int(os.path.getsize(path))
    except OSError:
        return 0


def _read_database_metrics(ctx, sp_db, sp_cache_count):
    members_p = str(ctx.accounts.path)
    jobs_p = str(ctx.state.path)
    sp_p = str(sp_db)
    return {
        'members': {
            'bytes': _file_size_or_zero(members_p),
            'wal_bytes': _file_size_or_zero(members_p + '-wal'),
            'shm_bytes': _file_size_or_zero(members_p + '-shm'),
        },
        'jobs': {
            'bytes': _file_size_or_zero(jobs_p),
            'wal_bytes': _file_size_or_zero(jobs_p + '-wal'),
            'shm_bytes': _file_size_or_zero(jobs_p + '-shm'),
        },
        'spotify_cache': {
            'bytes': _file_size_or_zero(sp_p),
            'wal_bytes': _file_size_or_zero(sp_p + '-wal'),
            'count': int(sp_cache_count or 0),
        },
    }


def _is_job_cached(j):
    timings = j.get('timings')
    return bool(
        j.get('cached')
        or j.get('reused')
        or int(j.get('cache_hits') or 0) > 0
        or (isinstance(timings, dict) and (timings.get('output_cache_hit') or timings.get('metadata_cache_hit')))
    )


def _job_client_kind(j):
    owner = str(j.get('owner') or '')
    if owner.startswith('guest:'):
        return 'guest'
    explicit = str(j.get('client') or j.get('_client') or '').strip().lower()
    if explicit in ('shortcut', 'guest', 'extension', 'web'):
        return explicit
    if (
        j.get('_client_version') is not None
        or j.get('_shortcut_auto_mode')
        or j.get('select_quality')
        or j.get('ios_compatible')
        or j.get('_instant_menu')
    ):
        return 'shortcut'
    if j.get('used_ephemeral_cookies'):
        return 'extension'
    return 'web'


def _find_job_log(data_dir, job_id):
    if not _HEX32_RE.fullmatch(str(job_id or '')):
        return None
    base_dir = Path(data_dir).resolve()
    job_dir = base_dir / job_id
    if not job_dir.is_dir():
        return None
    primary = job_dir / 'process.log'
    chosen = None
    if primary.is_file():
        chosen = primary
    else:
        candidates = []
        try:
            for item in job_dir.glob('process*.log'):
                if item.is_file():
                    try:
                        candidates.append((item.stat().st_mtime, item))
                    except OSError:
                        pass
        except OSError:
            return None
        if candidates:
            candidates.sort(key=lambda pair: pair[0], reverse=True)
            chosen = candidates[0][1]
    if chosen is None:
        return None
    try:
        resolved = chosen.resolve()
        resolved.relative_to(base_dir)
    except (OSError, ValueError):
        return None
    return resolved


def _scrub_log_line(line):
    cleaned = re.sub(r'[\x00-\x08\x0b-\x1f\x7f]+', '', str(line or ''))
    for pattern, repl in _LOG_SCRUB_RULES:
        cleaned = pattern.sub(repl, cleaned)
    return cleaned[:500]


def _read_job_log_tail(log_path, max_lines=40, max_bytes=65536):
    truncated = False
    size = log_path.stat().st_size
    with log_path.open('rb') as stream:
        if size > max_bytes:
            truncated = True
            stream.seek(size - max_bytes)
        raw = stream.read()
    text = raw.decode('utf-8', errors='replace')
    lines = text.splitlines()
    if truncated and lines:
        lines = lines[1:]
    if len(lines) > max_lines:
        truncated = True
        lines = lines[-max_lines:]
    return [_scrub_log_line(ln) for ln in lines], truncated


def _scan_storage(ctx, *, force=False):
    data_dir = Path(ctx.DATA)
    now = time.time()
    cache_key = str(data_dir)
    if not force:
        with _STORAGE_CACHE_LOCK:
            if _STORAGE_CACHE['key'] == cache_key and _STORAGE_CACHE['data'] is not None and (now - _STORAGE_CACHE['ts']) < 15.0:
                return dict(_STORAGE_CACHE['data'])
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
    result = {
        'job_dirs': job_dirs,
        'job_bytes': job_bytes,
        'expired_dirs': expired_dirs,
        'expired_bytes': expired_bytes,
        'avatars_bytes': avatars_bytes,
        'oci_enabled': bool(getattr(ctx, 'oci_downloads', None)),
    }
    with _STORAGE_CACHE_LOCK:
        _STORAGE_CACHE.update(ts=now, key=cache_key, data=dict(result))
    return result


def register_admin(ctx):
    """Register stealth /admin UI and /api/admin/* endpoints on ctx.app."""
    flask_app = ctx.app
    base = ctx.BASE
    assets_dir = Path(ctx.ROOT) / 'admin_assets'

    def _require_admin():
        origin = request.headers.get('Origin', '')
        if origin.startswith('chrome-extension://'):
            return None
        if request.headers.get('X-Linkten-Session') or request.headers.get('X-Akis-Session'):
            return None
        if request.path.startswith(base + '/api/shortcut/') or getattr(g, 'shortcut_request', False):
            return None
        auth_hdr = str(request.headers.get('Authorization') or '').strip()
        if auth_hdr.lower().startswith(('bearer akis_', 'bearer lnk_')):
            return None
        token = request.cookies.get(ctx.COOKIE, '')
        user = ctx.accounts.authenticate(token)
        if not user or not user.get('is_admin') or user.get('client_type') in ('extension', 'shortcut'):
            return None
        return user

    def _page_404():
        generic_fn = getattr(ctx, 'generic_html_404', None)
        if callable(generic_fn):
            return generic_fn()
        base_href = (base.rstrip('/') + '/') if base else '/'
        req_lang = i18n.get_request_lang()
        return Response(
            profile_view.render_not_found(
                title=i18n.t('errors.not_found_title', req_lang, default='Sayfa bulunamadı · Linkten'),
                heading=i18n.t('errors.not_found_heading', req_lang, default='Aradığın sayfa bulunamadı'),
                description=i18n.t('errors.not_found_desc', req_lang, default='Bağlantı hatalı olabilir ya da sayfa taşınmış olabilir.'),
                base_href=base_href,
                lang=req_lang,
            ),
            status=404,
            mimetype='text/html',
        )

    def _api_404():
        return jsonify(error='Aradığın uç nokta bulunamadı.'), 404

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
        now_ts = ctx.time.time()
        active_states = getattr(ctx, 'ACTIVE', ('queued', 'inspecting', 'downloading', 'cancelling'))
        with ctx.lock:
            all_jobs = list(ctx.jobs.values())
            statuses = {
                name: sum(1 for j in all_jobs if j.get('status') == name)
                for name in ('queued', 'inspecting', 'downloading', 'ready', 'complete', 'error')
            }
        guest_jobs = [j for j in all_jobs if str(j.get('owner') or '').startswith('guest:')]
        active_guest_jobs = sum(1 for j in guest_jobs if j.get('status') in active_states)
        guest_jobs_24h = sum(
            1 for j in guest_jobs
            if float(j.get('created') or j.get('updated') or 0) >= now_ts - 86400
        )
        cached_live = sum(1 for j in all_jobs if _is_job_cached(j))
        cold_live = len(all_jobs) - cached_live

        extras['breakdowns']['clients']['guest'] = len(guest_jobs)
        extras['breakdowns']['cache_hits'] = {'cached': cached_live, 'cold': cold_live}
        extras['guests_and_limits']['active_guest_jobs'] = active_guest_jobs
        extras['guests_and_limits']['guest_jobs_24h'] = guest_jobs_24h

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
            'system': _read_system_metrics(ctx, remote_enabled=remote_enabled),
            'warp': _read_warp_status(ctx),
            'ops': _read_ops_state(),
            'maintenance': maintenance_mod.read_state(ctx.DATA),
            'oci': _read_oci_stats(ctx, all_jobs),
            'databases': _read_database_metrics(ctx, sp_db, sp_cache_count),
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
                'checked': now_ts,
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
                with ctx.lock:
                    disk_used = int(ctx.owner_bytes(owner) or 0)
            except Exception:
                disk_used = 0
        detail['usage']['disk_used_bytes'] = disk_used
        active_states = getattr(ctx, 'ACTIVE', ('queued', 'inspecting', 'downloading', 'cancelling'))
        with ctx.lock:
            member_raw_jobs = [j for j in ctx.jobs.values() if j.get('owner') == owner]
        member_raw_jobs.sort(key=lambda x: -(float(x.get('updated') or x.get('created') or 0)))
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
            for j in member_raw_jobs[:20]
        ]
        detail['live_jobs'] = live_jobs

        last_client_ver = next(
            (j.get('_client_version') for j in member_raw_jobs if j.get('_client_version') is not None),
            None,
        )
        detail['shortcut']['last_client_version'] = last_client_ver

        ent = ctx.accounts.entitlements(member_id)
        plan = ent.get('plan', 'free')
        unlimited = bool(ent.get('unlimited'))
        plan_quotas = ent.get('quotas') or subscriptions.PLANS.get(plan, subscriptions.PLANS['free'])['quotas']
        hourly_used = ctx.accounts.hourly_budget_used('job-budget', owner, 3600)
        hourly_limit = None if unlimited else int(plan_quotas.get('hourly_jobs', subscriptions.PLANS['free']['quotas']['hourly_jobs']))
        if callable(getattr(ctx, 'member_disk_limit', None)):
            disk_limit = ctx.member_disk_limit(owner)
        else:
            disk_limit = None if unlimited else int(plan_quotas.get('disk_bytes', getattr(ctx, 'MEMBER_DISK_BYTES', 4 * 1024 ** 3)))
        pending_jobs = sum(
            1 for j in member_raw_jobs
            if j.get('status') in active_states or j.get('_action') == 'preview'
        )
        pending_limit = None if unlimited else int(plan_quotas.get('pending', getattr(ctx, 'MEMBER_PENDING', 3)))
        detail['quotas'] = {
            'plan': plan,
            'unlimited': unlimited,
            'hourly_used': hourly_used,
            'hourly_limit': hourly_limit,
            'disk_used_bytes': disk_used,
            'disk_limit_bytes': disk_limit,
            'pending_jobs': pending_jobs,
            'pending_limit': pending_limit,
        }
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
        if member_id != admin_user['id'] and ctx.accounts.is_admin_member(member_id):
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
                if not ctx.login_slots.acquire(timeout=1.5):
                    return jsonify(error='Hesap servisi meşgul. Biraz sonra tekrar dene.'), 429
                try:
                    ctx.accounts.set_password(target_email, new_password, actor_id=admin_user['id'])
                finally:
                    ctx.login_slots.release()
                alert_sender = getattr(ctx, 'send_security_alert_email', None)
                prefs = ctx.accounts.notification_prefs(member_id)
                if callable(alert_sender) and prefs and prefs.get('notify_security_changes'):
                    threading.Thread(
                        target=lambda: alert_sender(
                            target_email,
                            'Şifren yönetici tarafından yenilendi',
                            'Linkten hesabının giriş şifresi yönetici tarafından güncellendi ve açık oturumların kapatıldı.',
                            ip_address=request.remote_addr or '',
                            lang=prefs.get('lang') or 'tr',
                        ),
                        daemon=True,
                        name='akis-admin-pw-alert',
                    ).start()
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
                avatar_media.delete_cover(ctx.DATA, member_id)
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
            jid = j.get('id')
            items.append({
                'id': jid,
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
                'client': _job_client_kind(j),
                'client_version': j.get('_client_version'),
                'cached': _is_job_cached(j),
                'delivery': 'oci' if j.get('_oci_ready') else 'local',
                'timings': j.get('timings') or {},
                'options': {
                    k: j.get(k) for k in ('clip_start', 'clip_end', 'sponsorblock', 'audio_format', 'subtitle_lang', 'subtitle_mode')
                    if j.get(k) not in (None, '', False)
                },
                'error': j.get('error'),
                'error_code': j.get('error_code'),
                'error_kind': j.get('error_kind'),
                'has_log': _find_job_log(ctx.DATA, jid) is not None,
                'created': j.get('created'),
                'updated': j.get('updated') or j.get('created'),
            })
        return jsonify(jobs=items)

    @flask_app.get(base + '/api/admin/jobs/<job_id>/log')
    def admin_job_log(job_id):
        if not _require_admin():
            return _api_404()
        if not _HEX32_RE.fullmatch(str(job_id or '')):
            return jsonify(error='Geçersiz işlem kimliği.'), 400
        log_path = _find_job_log(ctx.DATA, job_id)
        if not log_path:
            return jsonify(error='İşlem logu bulunamadı.'), 404
        try:
            lines, truncated = _read_job_log_tail(log_path, max_lines=40)
        except OSError:
            return jsonify(error='İşlem logu okunamadı.'), 404
        return jsonify(ok=True, job_id=job_id, lines=lines, truncated=truncated)

    @flask_app.get(base + '/api/admin/search')
    def admin_search():
        if not _require_admin():
            return _api_404()
        query = str(request.args.get('q') or '').strip()[:120]
        if not query:
            return jsonify(query='', members=[], jobs=[], audit=[], shares=[])
        q_fold = _search_fold(query)
        db_hits = ctx.accounts.admin_search(query)
        members_by_id = {m['id']: m['email'] for m in ctx.accounts.listing()}

        with ctx.lock:
            snapshot = list(ctx.jobs.values())
        snapshot.sort(key=lambda j: -(float(j.get('updated') or j.get('created') or 0)))
        matched_jobs = []
        for j in snapshot:
            owner = str(j.get('owner') or '')
            if owner.startswith('member:'):
                owner_label = members_by_id.get(owner[7:], owner)
            elif owner.startswith('guest:'):
                owner_label = 'Misafir (' + owner[6:12] + ')'
            else:
                owner_label = owner or '-'
            haystack = ' '.join(str(v or '') for v in (
                j.get('id'), j.get('title'), j.get('platform'),
                j.get('status'), owner_label, j.get('url'), j.get('error'), j.get('mode'),
            ))
            if q_fold in _search_fold(haystack):
                matched_jobs.append({
                    'id': j.get('id'),
                    'title': j.get('title') or '(Hazırlanıyor)',
                    'platform': j.get('platform') or '-',
                    'status': j.get('status'),
                    'owner': owner_label,
                    'mode': j.get('mode') or 'video',
                    'error': j.get('error'),
                    'updated': j.get('updated') or j.get('created'),
                })
                if len(matched_jobs) >= 8:
                    break

        active_shares = ctx.state.list_active_shares(limit=200)
        matched_shares = []
        for s in active_shares:
            owner = str(s.get('owner') or '')
            owner_label = members_by_id.get(owner[7:], owner) if owner.startswith('member:') else owner
            haystack = ' '.join(str(v or '') for v in (
                s.get('token'), s.get('title'), s.get('platform'), owner_label, s.get('job_id'),
            ))
            if q_fold in _search_fold(haystack):
                matched_shares.append({
                    'token': s.get('token'),
                    'title': s.get('title'),
                    'platform': s.get('platform'),
                    'owner_label': owner_label,
                    'expires': s.get('expires_at'),
                })
                if len(matched_shares) >= 4:
                    break

        return jsonify(
            query=query,
            members=db_hits['members'],
            jobs=matched_jobs,
            audit=db_hits['audit'],
            shares=matched_shares,
        )

    @flask_app.post(base + '/api/admin/jobs/<job_id>/cancel')
    def admin_cancel_job(job_id):
        admin_user = _require_admin()
        if not admin_user:
            return _api_404()
        if ctx.accounts.limited('admin-job-cancel', admin_user['id'], 60, 300):
            return jsonify(error='Çok fazla işlem iptal edildi. Biraz sonra tekrar dene.'), 429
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
        ctx.accounts.record_audit(None, 'admin-cancel-job', f"actor:{admin_user['id']} | job:{job_id}")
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
        admin_user = _require_admin()
        if not admin_user:
            return _api_404()
        if ctx.accounts.limited('admin-share-revoke', admin_user['id'], 60, 300):
            return jsonify(error='Çok fazla paylaşım iptal edildi. Biraz sonra tekrar dene.'), 429
        if not _SHARE_TOKEN_RE.fullmatch(str(token or '')):
            return jsonify(error='Geçersiz paylaşım bağlantısı.'), 400
        existing = ctx.state.get_share(token)
        if not ctx.state.revoke_share_admin(token):
            return jsonify(error='Paylaşım bağlantısı bulunamadı.'), 404
        if existing and getattr(ctx, 'oci_downloads', None) is not None and hasattr(ctx.oci_downloads, 'revoke_read_par'):
            try:
                ctx.oci_downloads.revoke_read_par(existing['job_id'])
            except Exception:
                pass
        ctx.accounts.record_audit(None, 'admin-revoke-share', f"actor:{admin_user['id']} | token:{token[:8]}")
        return jsonify(ok=True)

    @flask_app.post(base + '/api/admin/maintenance')
    def admin_maintenance():
        admin_user = _require_admin()
        if not admin_user:
            return _api_404()
        if ctx.accounts.limited('admin-maintenance', admin_user['id'], 30, 300):
            return jsonify(error='Çok fazla bakım işlemi yapıldı. Biraz sonra tekrar dene.'), 429
        payload = request.get_json(silent=True) or {}
        action = str(payload.get('action') or '').strip()

        def _audit(note):
            ctx.accounts.record_audit(
                None,
                f'admin-maintenance:{action}',
                f"actor:{admin_user['id']} | {note}" if note else f"actor:{admin_user['id']}",
            )

        if action == 'purge_shares':
            removed = int(ctx.state.purge_expired_shares() or 0)
            _audit(f'removed={removed}')
            return jsonify(ok=True, message=f'{removed} süresi dolmuş/iptal edilmiş paylaşım kaydı temizlendi.')
        if action == 'clear_spotify_cache':
            sp_cache_dir = getattr(ctx, 'SPOTIFY_CACHE_DIR', None) or Path(ctx.DATA)
            removed = spotify_media.clear_match_cache(sp_cache_dir)
            _audit(f'removed={removed}')
            if not removed and not spotify_media.cache_db_path(sp_cache_dir).is_file():
                return jsonify(ok=True, message='Spotify eşleşme önbelleği zaten boş.')
            return jsonify(ok=True, message=f'{removed} Spotify eşleşme önbellek kaydı temizlendi.')
        if action == 'purge_expired_auth':
            removed = int(ctx.accounts.purge_expired_auth_artifacts() or 0)
            _audit(f'removed={removed}')
            return jsonify(ok=True, message=f'{removed} süresi dolmuş güvenlik kodu ve hız limiti kaydı temizlendi.')
        if action == 'purge_expired_jobs':
            data_dir = Path(ctx.DATA)
            now = ctx.time.time()
            removed_dirs = 0
            freed_bytes = 0
            to_delete = []
            active_states = getattr(ctx, 'ACTIVE', ('queued', 'inspecting', 'downloading', 'cancelling'))
            with ctx.lock:
                shared = ctx.state.shared_job_ids(now)
                for jid, j in list(ctx.jobs.items()):
                    if jid in shared or j.get('status') in active_states or j.get('_action'):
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
            _audit(f'removed={removed_dirs} freed_bytes={freed_bytes}')
            return jsonify(ok=True, removed=removed_dirs, freed_bytes=freed_bytes,
                           message=f'{removed_dirs} süresi dolmuş iş klasörü temizlendi ({freed_mb} MB boşaltıldı).')
        if action == 'purge_oci':
            oci = getattr(ctx, 'oci_downloads', None)
            with ctx.lock:
                all_jobs = list(ctx.jobs.values())
            if not oci or not oci.enabled():
                _audit('oci_disabled')
                return jsonify(
                    ok=True,
                    oci=_read_oci_stats(ctx, all_jobs),
                    message='OCI Object Storage etkin değil.',
                )
            before = oci.stats()
            oci.purge_expired()
            after = _read_oci_stats(ctx, all_jobs)
            removed_objs = max(0, int(before.get('object_count', 0)) - int(after.get('object_count', 0)))
            freed_b = max(0, int(before.get('used_bytes', 0)) - int(after.get('used_bytes', 0)))
            freed_mb = round(freed_b / (1024 * 1024), 1)
            _audit(f'removed={removed_objs} freed_bytes={freed_b}')
            return jsonify(
                ok=True,
                removed=removed_objs,
                freed_bytes=freed_b,
                oci=after,
                message=f'OCI temizliği tamamlandı: {removed_objs} nesne kaldırıldı ({freed_mb} MB boşaltıldı), kalan {after.get("object_count", 0)} nesne.',
            )
        if action == 'wal_checkpoint':
            members_res = ctx.accounts.wal_checkpoint()
            jobs_wal = str(ctx.state.path) + '-wal'
            j_before = _file_size_or_zero(jobs_wal)
            with ctx.state.db() as jdb:
                j_row = jdb.execute('PRAGMA wal_checkpoint(TRUNCATE)').fetchone()
            j_after = _file_size_or_zero(jobs_wal)
            jobs_res = {
                'before_bytes': j_before,
                'after_bytes': j_after,
                'reclaimed_bytes': max(0, j_before - j_after),
                'busy': int(j_row[0]) if j_row else 0,
                'log_frames': int(j_row[1]) if j_row else 0,
                'checkpointed_frames': int(j_row[2]) if j_row else 0,
            }
            total_reclaimed = members_res['reclaimed_bytes'] + jobs_res['reclaimed_bytes']
            reclaimed_kb = round(total_reclaimed / 1024, 1)
            _audit(f'reclaimed_bytes={total_reclaimed}')
            return jsonify(
                ok=True,
                reclaimed_bytes=total_reclaimed,
                members=members_res,
                jobs=jobs_res,
                message=f'SQLite WAL checkpoint tamamlandı ({reclaimed_kb} KB WAL alanı geri kazanıldı).',
            )
        if action == 'rotate_warp':
            if ctx.accounts.limited('admin-rotate-warp', 'global', 1, 10):
                return jsonify(error='WARP yenileme bekleme süresinde. 10 saniye sonra tekrar dene.'), 429
            rotate_fn = getattr(ctx, 'rotate_youtube_proxy', None)
            rotated = False
            if callable(rotate_fn):
                try:
                    rotated = bool(rotate_fn())
                except Exception:
                    rotated = False
            warp_status = _read_warp_status(ctx, force=True)
            _audit(f'rotated={int(rotated)} status={warp_status.get("status")}')
            if rotated:
                msg = f'WARP bağlantısı yenilendi ({warp_status.get("status") or "Connected"}).'
            else:
                msg = f'WARP yenilenemedi ({warp_status.get("status") or "devre dışı veya bekleme süresinde"}).'
            return jsonify(ok=True, rotated=rotated, warp=warp_status, message=msg)
        if action == 'set_maintenance_mode':
            enabled = bool(payload.get('enabled'))
            custom_msg = str(payload.get('message') or '')
            eta = str(payload.get('eta') or '')
            retry_after = payload.get('retry_after', maintenance_mod.DEFAULT_RETRY_AFTER)
            saved = maintenance_mod.write_state(
                ctx.DATA,
                enabled=enabled,
                message=custom_msg,
                eta=eta,
                retry_after=retry_after,
                updated_by=admin_user.get('email') or admin_user['id'],
            )
            _audit(f'enabled={int(saved["enabled"])} eta={saved["eta"] or "-"}')
            msg = (
                'Site bakım modu açıldı. Ziyaretçilere HTTP 503 bakım ekranı gösteriliyor.'
                if saved['enabled']
                else 'Site bakım modu kapatıldı. Linkten tekrar herkese açık.'
            )
            return jsonify(ok=True, maintenance=saved, message=msg)
        return jsonify(error='Geçersiz bakım işlemi.'), 400

    @flask_app.get(base + '/api/admin/export')
    def admin_export():
        admin_user = _require_admin()
        if not admin_user:
            return _api_404()
        if ctx.accounts.limited('admin-export', admin_user['id'], 12, 300):
            return jsonify(error='Çok fazla rapor indirme isteği. Biraz sonra tekrar dene.'), 429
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
