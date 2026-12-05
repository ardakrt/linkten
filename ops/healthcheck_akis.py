#!/usr/bin/python3
"""Linkten health checks with throttled Telegram alerts and optional dead-man ping."""
import argparse
import datetime as dt
import json
import os
import secrets
import shutil
import socket
import ssl
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from ops_alerts import publish

try:
    import grp
except ImportError:  # pragma: no cover - Windows test environments
    grp = None

STATE_DIR = Path(os.environ.get('AKIS_OPS_STATE_DIR', '/var/lib/akis-ops'))
STATE = STATE_DIR / 'health-state.json'
STATE_GROUP = os.environ.get('AKIS_OPS_GROUP', 'videodl').strip() or 'videodl'
BACKUP_STATUS = STATE_DIR / 'backup-status.json'
HOST_LABEL = os.environ.get('AKIS_HOST_LABEL', 'oracle-ardak').strip() or 'oracle-ardak'
SSH_TARGET = os.environ.get('AKIS_SSH_TARGET', '').strip()
SERVICE = 'video-downloader'
LOCAL_URL = 'http://127.0.0.1:8188/indir/api/session'
PUBLIC_URL = os.environ.get('AKIS_PUBLIC_URL', 'https://linkten.app/api/session')
CERT_HOST = os.environ.get('AKIS_CERT_HOST', 'linkten.app')
MIN_FREE_BYTES = 3 * 1024 ** 3
MAX_BACKUP_AGE_HOURS = 26
CERT_MIN_DAYS = 14
THROTTLE_SECONDS = int(os.environ.get('HEALTH_ALERT_THROTTLE_SECONDS', '21600'))
PING_URL = os.environ.get('HEALTHCHECK_PING_URL', '').strip()
TELEGRAM_ENV = Path(os.environ.get('TELEGRAM_ENV', '/etc/jellypanel/telegram-alerts.env'))
TELEGRAM_CHAT_ID = os.environ.get('TELEGRAM_CHAT_ID', '').strip()


def utc_now():
    return dt.datetime.now(dt.timezone.utc)


def parse_time(value):
    if not value:
        return None
    try:
        parsed = dt.datetime.fromisoformat(value)
    except (TypeError, ValueError):
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt.timezone.utc)
    return parsed


def load_json(path, default):
    try:
        return json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return default


def _apply_group(fd, group):
    if not group or grp is None or not hasattr(os, 'fchown'):
        return
    if hasattr(os, 'geteuid') and os.geteuid() != 0:
        return
    try:
        gid = grp.getgrnam(group).gr_gid
    except KeyError:
        return
    os.fchown(fd, -1, gid)


def atomic(path, payload, mode=0o640, *, group=STATE_GROUP):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    body = json.dumps(payload, ensure_ascii=False, indent=2).encode('utf-8')
    temp = path.parent / f'.{path.name}.{os.getpid()}.{secrets.token_hex(4)}.tmp'
    flags = (
        os.O_WRONLY
        | os.O_CREAT
        | os.O_EXCL
        | getattr(os, 'O_NOFOLLOW', 0)
        | getattr(os, 'O_BINARY', 0)
    )
    fd = os.open(temp, flags, mode)
    try:
        if hasattr(os, 'fchmod'):
            os.fchmod(fd, mode)
        _apply_group(fd, group)
        with os.fdopen(fd, 'wb') as handle:
            fd = -1
            handle.write(body)
        if not hasattr(os, 'fchmod'):
            temp.chmod(mode)
        os.replace(temp, path)
    except BaseException:
        if fd != -1:
            os.close(fd)
        temp.unlink(missing_ok=True)
        raise


def read_env(path):
    values = {}
    try:
        lines = Path(path).read_text(encoding='utf-8').splitlines()
    except OSError:
        return values
    for line in lines:
        line = line.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, value = line.split('=', 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def notify(text):
    env_vals = read_env(TELEGRAM_ENV)
    token = (os.environ.get('TELEGRAM_BOT_TOKEN') or env_vals.get('TELEGRAM_BOT_TOKEN') or '').strip()
    chat_id = (TELEGRAM_CHAT_ID or env_vals.get('TELEGRAM_CHAT_ID') or '').strip()
    if not token or not chat_id:
        print(json.dumps({'telegram_ok': False, 'telegram_detail': 'Telegram yapılandırılmamış'}), flush=True)
        return False
    payload = json.dumps({
        'chat_id': chat_id,
        'text': text[:3900],
        'disable_web_page_preview': True,
    }).encode('utf-8')
    request = urllib.request.Request(
        'https://api.telegram.org/bot' + token + '/sendMessage',
        data=payload,
        headers={'Content-Type': 'application/json'},
    )
    try:
        with urllib.request.urlopen(request, timeout=20) as response:
            result = json.load(response)
        if not result.get('ok'):
            raise RuntimeError('Telegram mesajı kabul edilmedi')
        print(json.dumps({'telegram_ok': True, 'telegram_detail': 'SENT'}), flush=True)
        return True
    except urllib.error.HTTPError as error:
        print(json.dumps({'telegram_ok': False, 'telegram_detail': 'HTTP ' + str(error.code)}), flush=True)
        return False
    except Exception as error:
        print(json.dumps({'telegram_ok': False, 'telegram_detail': type(error).__name__}), flush=True)
        return False


def check_service():
    proc = subprocess.run(['systemctl', 'is-active', SERVICE], capture_output=True, text=True, timeout=15)
    state = proc.stdout.strip()
    if state != 'active':
        return False, f'servis {state or "bilinmiyor"}'
    return True, 'active'


def check_url(url, timeout, retries=1):
    last_error = None
    for attempt in range(retries + 1):
        started = time.monotonic()
        request = urllib.request.Request(url, headers={'User-Agent': 'Akis-Healthcheck/1.0'})
        try:
            with urllib.request.urlopen(request, timeout=timeout) as response:
                if response.status == 200:
                    return True, f'HTTP 200 · {round((time.monotonic() - started) * 1000)} ms'
                if response.status not in (502, 503, 504) or attempt >= retries:
                    return False, f'HTTP {response.status}'
                last_error = None
        except urllib.error.HTTPError as exc:
            if exc.code not in (502, 503, 504) or attempt >= retries:
                raise
            last_error = exc
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            if attempt >= retries:
                raise
            last_error = exc
        time.sleep(2)
    if last_error:
        raise last_error
    return False, 'HTTP bağlantı hatası'


def check_certificate():
    context = ssl.create_default_context()
    with socket.create_connection(('127.0.0.1', 443), timeout=10) as raw:
        with context.wrap_socket(raw, server_hostname=CERT_HOST) as tls:
            cert = tls.getpeercert()
    expires = dt.datetime.fromtimestamp(ssl.cert_time_to_seconds(cert['notAfter']), dt.timezone.utc)
    days = (expires - utc_now()).total_seconds() / 86400
    if days < CERT_MIN_DAYS:
        return False, f'sertifika {days:.1f} gün içinde bitiyor'
    return True, f'sertifika {days:.0f} gün geçerli'


def check_disk():
    disk=shutil.disk_usage('/');free=disk.free
    if free < MIN_FREE_BYTES:
        return False, f'boş alan {free / 1024 ** 3:.1f} GiB'
    return True, f'boş alan {free / 1024 ** 3:.1f} / {disk.total / 1024 ** 3:.1f} GiB'


def check_memory():
    mem = {}
    for line in Path('/proc/meminfo').read_text(encoding='utf-8').splitlines():
        if ':' in line:
            k, v = line.split(':', 1)
            parts = v.strip().split()
            if parts and parts[0].isdigit():
                mem[k] = int(parts[0]) * 1024
    total = mem.get('MemTotal', 0)
    avail = mem.get('MemAvailable', 0)
    swap_total = mem.get('SwapTotal', 0)
    swap_free = mem.get('SwapFree', 0)
    swap_pct = ((swap_total - swap_free) * 100 / swap_total) if swap_total else 0.0
    detail = f'boş RAM {avail / 1024 ** 3:.1f} / {total / 1024 ** 3:.1f} GiB · swap %{swap_pct:.0f}'
    if avail < 384 * 1024 ** 2 and swap_pct > 85:
        return False, detail
    return True, detail


def check_local_warp():
    warp_cli = os.environ.get('WARP_CLI', '/usr/bin/warp-cli')
    if not Path(warp_cli).is_file():
        return True, 'yerel Oracle modu · WARP kurulu değil'
    proc = subprocess.run([warp_cli, '--accept-tos', 'status'], capture_output=True, text=True, timeout=10)
    lines = [ln.strip() for ln in (proc.stdout or '').splitlines() if ln.strip()]
    status_line = next((ln for ln in lines if ln.startswith('Status update:')), lines[0] if lines else '')
    if proc.returncode != 0 or 'Connected' not in (proc.stdout or ''):
        detail = status_line or (proc.stderr or '').strip()[:120] or 'durum alınamadı'
        return False, f'yerel Oracle modu · WARP bağlı değil ({detail})'
    try:
        with socket.create_connection(('127.0.0.1', 40000), timeout=3):
            pass
    except OSError as exc:
        return False, f'yerel Oracle modu · WARP 127.0.0.1:40000 erişilemiyor ({type(exc).__name__})'
    return True, f'yerel Oracle modu · WARP {status_line}'


def check_remote_worker():
    env_vals = read_env('/etc/video-downloader.env')
    base_url = (os.environ.get('AKIS_REMOTE_WORKER_URL') or env_vals.get('AKIS_REMOTE_WORKER_URL') or '').strip().rstrip('/')
    if not base_url:
        return check_local_warp()
    tun = subprocess.run(['systemctl', 'is-active', 'akis-worker-tunnel'], capture_output=True, text=True, timeout=10)
    tun_state = tun.stdout.strip()
    if tun_state != 'active':
        return False, f'tünel {tun_state or "bilinmiyor"}'
    token = (os.environ.get('AKIS_REMOTE_WORKER_TOKEN') or env_vals.get('AKIS_REMOTE_WORKER_TOKEN') or '').strip()
    if not token:
        return False, 'worker token eksik'
    req = urllib.request.Request(f'{base_url}/health', headers={'Authorization': f'Bearer {token}'})
    with urllib.request.urlopen(req, timeout=5) as resp:
        if resp.status != 200:
            return False, f'worker HTTP {resp.status}'
        data = json.load(resp)
    if not data.get('ok'):
        return False, 'worker sağlıksız'
    parts = [f"aktif {data.get('active', 0)}", f"kuyruk {data.get('queue', 0)}"]
    free_b = data.get('free_bytes')
    if isinstance(free_b, (int, float)):
        parts.append(f"AWS boş {free_b / 1024 ** 3:.1f} GiB")
        if free_b < 2 * 1024 ** 3:
            return False, ' · '.join(parts) + ' (disk düşük)'
    if data.get('warp_ok') is False:
        return False, ' · '.join(parts) + f" · WARP: {data.get('warp_detail', 'hata')}"
    if data.get('warp_detail'):
        parts.append(f"WARP {data.get('warp_detail')}")
    return True, ' · '.join(parts)


def check_backup():
    unit = subprocess.run(
        ['systemctl', 'show', 'akis-backup.service', '-p', 'Result', '-p', 'ActiveState'],
        capture_output=True, text=True, timeout=15,
    )
    unit_data = dict(line.split('=', 1) for line in unit.stdout.splitlines() if '=' in line)
    if unit_data.get('ActiveState') not in ('active', 'activating') and unit_data.get('Result') == 'failed':
        return False, 'yedek servisi başarısız oldu'
    data = load_json(BACKUP_STATUS, None)
    if not data:
        return False, 'yedek durumu yok'
    state = data.get('state')
    completed = parse_time(data.get('completed_utc'))
    started = parse_time(data.get('started_utc'))
    now = utc_now()
    if state == 'failed':
        return False, 'son yedek başarısız: ' + str(data.get('error', 'bilinmeyen hata'))[:160]
    if state in ('preparing', 'uploading', 'checking'):
        if started and (now - started).total_seconds() < 7200:
            return True, f'yedek sürüyor ({state})'
        return False, f'yedek 2 saatten uzun süredir {state}'
    if state != 'complete' or not completed:
        return False, f'yedek durumu geçersiz ({state or "boş"})'
    age_hours = (now - completed).total_seconds() / 3600
    if age_hours > MAX_BACKUP_AGE_HOURS:
        return False, f'son yedek {age_hours:.1f} saat önce'
    if not data.get('sample_restore_verified'):
        return False, 'son yedekte örnek geri yükleme doğrulanmadı'
    aws_bk = data.get('aws_backup')
    if isinstance(aws_bk, dict) and aws_bk.get('ok') is False:
        return False, 'AWS worker yedeği başarısız: ' + str(aws_bk.get('error', 'hata'))[:120]
    return True, f'son yedek {age_hours:.1f} saat önce · örnek geri yükleme doğrulandı'


def check_download_probe():
    data = load_json(STATE_DIR / 'download-probe.json', {})
    if time.time() - data.get('at', 0) > 75 * 60:
        return False, 'indirme kontrolü güncel değil'
    summaries = []
    healthy = True
    for name, info in sorted(data.get('platforms', {}).items()):
        recent = info['samples'][-2:]
        failing = len(recent) == 2 and not any(row['ok'] for row in recent)
        healthy = healthy and not failing
        latest = info['latest']
        detail = f"başarı %{info['success_pct']:g}"
        if info['median_prepare_ms'] is not None:
            detail += f", ortanca hazırlama {info['median_prepare_ms']} ms"
        if not latest['ok']:
            detail += f", son deneme {latest['error']}"
        summaries.append(f'{name}: {detail}')
    return healthy and bool(summaries), ' · '.join(summaries) or 'platform sonucu yok'


def collect():
    checks = {}
    for name, func in (
        ('service', check_service),
        ('worker_tunnel', check_remote_worker),
        ('local_http', lambda: check_url(LOCAL_URL, 10)),
        ('public_https', lambda: check_url(PUBLIC_URL, 15)),
        ('tls', check_certificate),
        ('disk', check_disk),
        ('memory', check_memory),
        ('backup', check_backup),
    ):
        try:
            ok, detail = func()
        except Exception as error:
            ok, detail = False, type(error).__name__ + ': ' + str(error)[:160]
        checks[name] = {'ok': ok, 'detail': detail}
    if Path('/etc/linkten/download-probe.json').is_file():
        try:
            ok, detail = check_download_probe()
        except Exception as error:
            ok, detail = False, type(error).__name__ + ': ' + str(error)[:160]
        checks['download_probe'] = {'ok': ok, 'detail': detail}
    failed = [name for name, item in checks.items() if not item['ok']]
    return checks, failed


def ping(suffix=''):
    if not PING_URL:
        return
    url = PING_URL.rstrip('/') + suffix
    try:
        with urllib.request.urlopen(url, timeout=10) as response:
            response.read(1024)
    except Exception as error:
        print(f'Healthcheck ping failed: {type(error).__name__}', file=sys.stderr)


def compose(checks, failed):
    lines = [
        f'Linkten sağlık kontrolü: {"SORUN VAR" if failed else "SAĞLIKLI"}',
        f'Zaman: {utc_now().isoformat()}',
        '',
    ]
    for name, item in checks.items():
        lines.append(f'- {name}: {"OK" if item["ok"] else "HATA"} — {item["detail"]}')
    if failed:
        ssh_target = os.environ.get('AKIS_SSH_TARGET', '').strip() or SSH_TARGET
        host_label = os.environ.get('AKIS_HOST_LABEL', '').strip() or HOST_LABEL
        host_line = f'Sunucu: {ssh_target} ({host_label})' if ssh_target else f'Sunucu: {host_label}'
        lines += ['', host_line, 'Log: journalctl -u akis-healthcheck -n 100']
    return '\n'.join(lines)


def send_alert(subject, body):
    return notify(subject + '\n\n' + body)


def test_telegram():
    body = (
        'Bu, Linkten yedek ve sağlık izleme sisteminin test mesajıdır.\n'
        'Bir sorun yok; Telegram alarm kanalı çalışıyor.\n'
    )
    return 0 if send_alert('[Linkten] Sağlık alarmı testi', body) else 1


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--dry-run', action='store_true', help='print checks without Telegram/state changes')
    parser.add_argument('--test-telegram', action='store_true', help='send a test Telegram message')
    parser.add_argument('--strict', action='store_true', help='exit 1 when a check fails')
    args = parser.parse_args()
    if args.test_telegram:
        return test_telegram()

    checks, failed = collect()
    result = {'ok': not failed, 'checked_utc': utc_now().isoformat(), 'checks': checks}
    print(json.dumps(result, ensure_ascii=False), flush=True)
    if args.dry_run:
        return 1 if (args.strict and failed) else 0

    STATE_DIR.mkdir(parents=True, exist_ok=True)
    now = utc_now()
    observed={('akis_backup' if key=='backup' else key):
              ('ok' if item['ok'] else 'critical' if key=='disk' else 'error',item['detail'],1)
              for key,item in checks.items()}
    incidents=publish('Linkten',observed,STATE_DIR/'alerts-v2.json',notify,
                      now.timestamp(),THROTTLE_SECONDS)
    sent=[i.get('last_sent') for i in incidents['checks'].values() if i.get('last_sent')]
    last_alert=dt.datetime.fromtimestamp(max(sent),dt.timezone.utc) if sent else None
    alert_sent=any(i.get('last_sent')==now.timestamp() for i in incidents['checks'].values())
    ping('/fail' if failed else '')

    atomic(STATE, {
        'failing': bool(failed),
        'last_status': 'fail' if failed else 'ok',
        'last_run_utc': now.isoformat(),
        'last_alert_utc': last_alert.isoformat() if last_alert else None,
        'alert_sent_now': alert_sent,
        'failed_checks': failed,
    })
    return 1 if (args.strict and failed) else 0


if __name__ == '__main__':
    sys.exit(main())
