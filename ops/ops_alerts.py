import os
"""Per-check Telegram incidents in plain Turkish. No network or service mutation on import."""
import copy
from contextlib import closing
import datetime as dt
try:
    import grp
except ImportError:  # pragma: no cover - Windows local tests
    grp = None
import json
import re
import secrets
import sqlite3
import time
from pathlib import Path

TURKEY = dt.timezone(dt.timedelta(hours=3))
DASHBOARD_URL = os.environ.get('DASHBOARD_URL', 'https://linkten.app/admin')
MAINTENANCE_DB = Path(os.environ.get('MAINTENANCE_DB', '/var/lib/linkten-control/control.sqlite3'))

NAMES = {
    'jellyfin': 'Jellyfin Medya Sunucusu',
    'disk': 'Sunucu Disk Alanı',
    'backup': 'Minecraft Yedeği',
    'jellyfin_backup': 'Jellyfin Yedeği',
    'drive': 'Google Drive Bağlantısı',
    'service': 'Linkten Ana Servisi',
    'local_http': 'Linkten Uygulama Bağlantısı',
    'public_https': 'Linkten Web Sitesi (linkten.app)',
    'tls': 'HTTPS Güvenlik Sertifikası',
    'akis_backup': 'Linkten Yedeği',
    'worker_tunnel': 'AWS İndirme Motoru',
    'memory': 'Sunucu Belleği (RAM)',
    'download_probe': 'Otomatik İndirme Testi',
}

WHERE_LABELS = {
    'service': 'Linkten arka plan servisi',
    'local_http': 'Linkten uygulama sunucusu (site arka ucu)',
    'public_https': 'linkten.app web sitesi (dış erişim)',
    'tls': 'linkten.app HTTPS sertifikası',
    'disk': 'Ana sunucu diski',
    'memory': 'Ana sunucu belleği (RAM)',
    'akis_backup': 'Linkten otomatik yedekleme sistemi',
    'worker_tunnel': 'AWS indirme sunucusu ve bağlantısı',
    'download_probe': 'Linkten canlı video indirme akışı',
    'jellyfin': 'Jellyfin medya sunucusu',
    'backup': 'Minecraft otomatik yedekleme sistemi',
    'jellyfin_backup': 'Jellyfin otomatik yedekleme sistemi',
    'drive': 'Google Drive medya/metadata bağlantısı',
}

LEVELS = {
    'ok': 'Sağlıklı',
    'warning': 'Orta (Uyarı)',
    'error': 'Yüksek (Hata)',
    'critical': 'Acil (Kritik)',
}


def maintenance_windows(now):
    try:
        if not MAINTENANCE_DB.is_file():
            return []
        with closing(sqlite3.connect('file:' + str(MAINTENANCE_DB) + '?mode=ro', uri=True, timeout=1)) as con:
            con.row_factory = sqlite3.Row
            return [
                dict(row)
                for row in con.execute(
                    'SELECT scope,expires FROM maintenance WHERE cancelled IS NULL AND expires>?',
                    (now,),
                )
            ]
    except (OSError, sqlite3.Error):
        return []


def muted_checks(source, checks, now):
    """Expiry is evaluated by every publisher, even if the UI/sampler stops."""
    windows = maintenance_windows(now)
    muted = set()
    for item in windows:
        if not isinstance(item, dict) or not isinstance(item.get('expires'), (int, float)) or item['expires'] <= now:
            continue
        scope = item.get('scope')
        for key in checks:
            if (
                scope == 'all'
                or scope == 'akis' and source in ('Linkten', 'Akış')
                or scope == 'jellyfin' and source == 'Sunucu' and key in ('jellyfin', 'jellyfin_backup')
                or scope == 'minecraft' and source == 'Sunucu' and key == 'backup'
                or scope == 'drive' and source == 'Sunucu' and key == 'drive'
                or scope == 'disk' and key == 'disk'
            ):
                muted.add(key)
    return muted


def safe_text(value):
    text = str(value)
    text = re.sub(r'\b\d{6,}:[A-Za-z0-9_-]{20,}\b', '[gizlendi]', text)
    text = re.sub(r'(?i)(bearer\s+|(?:token|password|secret|authorization)[=:]\s*)\S+', r'\1[gizlendi]', text)
    return text[:350]


def stamp(value):
    return dt.datetime.fromtimestamp(value, TURKEY).strftime('%d.%m.%Y %H:%M TSİ') if value is not None else 'Henüz kaydedilmedi'


def stamp_precise(value):
    return dt.datetime.fromtimestamp(value, TURKEY).strftime('%d.%m.%Y %H:%M:%S TSİ') if value is not None else 'Henüz kaydedilmedi'


def duration(value):
    seconds = max(0, int(value))
    minutes, seconds = divmod(seconds, 60)
    hours, minutes = divmod(minutes, 60)
    if hours:
        return f'{hours} sa {minutes} dk'
    if minutes:
        return f'{minutes} dk {seconds} sn'
    return f'{seconds} sn'


def load(path, default=None):
    try:
        result = json.loads(Path(path).read_text(encoding='utf-8'))
        return result if isinstance(result, dict) else (default or {})
    except (OSError, ValueError):
        return default or {}


def atomic(path, value, mode=0o640, *, group=None):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    body = json.dumps(value, ensure_ascii=False, indent=2).encode('utf-8')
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
        if group and grp is not None and hasattr(os, 'fchown') and (not hasattr(os, 'geteuid') or os.geteuid() == 0):
            try:
                os.fchown(fd, -1, grp.getgrnam(group).gr_gid)
            except KeyError:
                pass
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


def explain_problem(key, raw_detail):
    """Translate raw technical check findings into plain Turkish (sorun, neden)."""
    detail = safe_text(raw_detail).strip()
    low = detail.lower()

    # Common network / HTTP / SSL failure patterns
    if 'connection refused' in low or 'errno 111' in low:
        return (
            'Uygulama şu an bağlantı kabul etmiyor.',
            'Servis yeniden başlatılıyor, kilitlenmiş veya durmuş olabilir.',
        )
    if 'timed out' in low or 'timeouterror' in low or 'timeout' in low:
        return (
            'Kontrol isteği zaman aşımına uğradı, yanıt alınamadı.',
            'Sunucu aşırı yoğun olabilir veya ağ bağlantısında geçici kopma yaşanıyor olabilir.',
        )
    if 'name or service not known' in low or 'temporary failure in name resolution' in low or 'gaierror' in low:
        return (
            'Sunucu adresine ulaşılamadı (DNS sorunu).',
            'İnternet veya DNS tarafında geçici bir kesinti olabilir.',
        )
    if 'ssl' in low or 'certificate' in low or ('sertifika' in low and ('bitiyor' in low or 'süre' in low)):
        return (
            f'HTTPS güvenlik sertifikasında sorun var ({detail}).' if 'sertifika' in low else 'HTTPS güvenlik sertifikası doğrulanamadı.',
            'Sertifika süresi dolmak üzere olabilir veya otomatik yenileme çalışmamış olabilir.',
        )
    http_match = re.search(r'\bhttp\s*(\d{3})\b', low)
    if http_match:
        code = int(http_match.group(1))
        if code in (502, 503, 504):
            return (
                f'Site geçici olarak yanıt veremiyor (HTTP {code}).',
                'Arka plan uygulaması yeniden başlıyor veya Nginx uygulamaya ulaşamıyor olabilir.',
            )
        if code >= 500:
            return (
                f'Sunucu iç hata verdi (HTTP {code}).',
                'Uygulama veya veritabanı tarafında beklenmedik bir hata oluşmuş olabilir.',
            )
        if code in (401, 403):
            return (
                f'Kontrol isteği reddedildi (HTTP {code}).',
                'Erişim yetkisi veya güvenlik anahtarı uyuşmuyor olabilir.',
            )
        if code == 429:
            return (
                'İstek sınırı aşıldı (HTTP 429).',
                'Kısa sürede çok fazla istek geldiği için geçici kısıtlama uygulanmış olabilir.',
            )

    # Check-specific friendly explanations
    if key == 'service':
        return (
            'Linkten ana servisi çalışmıyor.',
            'Servis beklenmedik şekilde durmuş veya hata verip kapanmış olabilir.',
        )
    if key == 'disk':
        return (
            f'Sunucuda boş disk alanı tehlikeli seviyeye düştü ({detail}).',
            'Geçici indirme dosyaları, loglar veya medya önbelleği diski doldurmuş olabilir.',
        )
    if key == 'memory':
        return (
            f'Sunucu belleği (RAM) dolmak üzere ({detail}).',
            'Aynı anda çok fazla indirme veya arka plan işlemi çalışıyor olabilir.',
        )
    if key == 'worker_tunnel':
        if 'tünel' in low:
            return (
                'AWS indirme sunucusuna giden bağlantı kopmuş.',
                'Sunucular arası tünel düşmüş veya AWS tarafı yeniden başlamış olabilir.',
            )
        if 'warp' in low:
            return (
                'İndirme sunucusundaki WARP bağlantısı kopmuş.',
                'Cloudflare WARP servisi bağlantıyı kaybetmiş olabilir.',
            )
        if 'disk düşük' in low:
            return (
                f'AWS indirme sunucusunda disk alanı çok azaldı ({detail}).',
                'Geçici video/ses dosyaları birikmiş olabilir.',
            )
        return (
            'AWS indirme motoru yanıt vermiyor.',
            'AWS üzerindeki indirme servisi durmuş veya bağlantı kesilmiş olabilir.',
        )
    if key in ('akis_backup', 'backup', 'jellyfin_backup'):
        return (
            f'Otomatik yedekleme tamamlanamadı veya güncel değil ({detail}).',
            'Google Drive bağlantısı kopmuş, disk yetersiz kalmış veya yedek servisi hata vermiş olabilir.',
        )
    if key == 'download_probe':
        if 'güncel değil' in low:
            return (
                'Otomatik indirme testi uzun süredir çalışmamış.',
                'Zamanlanmış test servisi durmuş veya takılmış olabilir.',
            )
        return (
            f'Canlı video indirme testinde hata alındı ({detail}).',
            'Video platformu geçici kısıtlama uygulamış veya indirme motorunda aksama oluşmuş olabilir.',
        )
    if key == 'jellyfin':
        return (
            'Jellyfin medya sunucusu yanıt vermiyor.',
            'Jellyfin servisi kilitlenmiş veya durmuş olabilir.',
        )
    if key == 'drive':
        if 'kuyruk' in low or 'kuyruğunda' in low:
            return (
                'Google Drive dosya yüklemeleri takılmış görünüyor.',
                'Drive API hız sınırı veya geçici bağlantı kopması yaşanıyor olabilir.',
            )
        return (
            'Google Drive bağlantısında sorun var.',
            'Drive bağlantısı kopmuş, rclone servisi durmuş veya erişim izni yenilenememiş olabilir.',
        )

    # Clean fallback
    cleaned = re.sub(r'^[A-Za-z]+Error:\s*', '', detail).strip() or detail or 'Beklenmeyen durum tespit edildi.'
    return (
        cleaned,
        'Detaylı durum için izleme panelini kontrol edebilirsin.',
    )


def explain_recovery(key, raw_detail):
    """Turn recovery check details into a short plain-Turkish status line."""
    detail = safe_text(raw_detail).strip()
    low = detail.lower()
    if low == 'active':
        return 'Servis tekrar normal çalışıyor.'
    ms_match = re.search(r'http\s*200\s*·\s*(\d+\s*ms)', low)
    if ms_match:
        return f'Normal çalışıyor ({ms_match.group(1)} yanıt).'
    if key == 'disk' and detail:
        return f'Disk alanı normale döndü ({detail}).'
    if key == 'memory' and detail:
        return f'Bellek kullanımı normale döndü ({detail}).'
    if key == 'jellyfin' and '200' in low:
        return 'Jellyfin tekrar normal çalışıyor.'
    if key == 'drive':
        return 'Google Drive bağlantısı tekrar sağlıklı.'
    return detail or 'Tekrar sağlıklı duruma döndü.'


def format_incident_message(source, key, level, notified, item, detail, now):
    title = NAMES.get(key, key)
    where = WHERE_LABELS.get(key, title)

    if level == 'ok':
        end = item.get('recovered_at') or now
        outage = duration(end - item['started']) if item.get('started') is not None else 'Bilinmiyor'
        status_line = explain_recovery(key, detail)
        lines = [
            f'🟢 Düzeldi · {title}',
            '',
            f'Neresi: {where}',
            f'Durum: {status_line}',
            f'Kesinti süresi: {outage}',
            f'Zaman: {stamp(end)}',
            '',
            f'Panel: {DASHBOARD_URL}',
        ]
        return '\n'.join(lines)

    marker = '🟠' if level == 'warning' else '🔴'
    if level == notified:
        heading = f'{marker} Sorun sürüyor · {title}'
    elif notified == 'ok':
        heading = f'{marker} Sorun var · {title}'
    else:
        heading = f'{marker} Önem değişti · {title}'

    problem, cause = explain_problem(key, detail)
    lines = [
        heading,
        '',
        f'Önem: {LEVELS[level]}',
        f'Neresi: {where}',
        f'Sorun: {problem}',
        f'Olası neden: {cause}',
    ]
    elapsed = (now - item['started']) if item.get('started') is not None else 0
    if level == notified and elapsed >= 60:
        lines.append(f'Devam etme süresi: {duration(elapsed)} (Başlangıç: {stamp(item["started"])})')
    else:
        lines.append(f'Zaman: {stamp(now)}')
    lines.extend(['', f'Panel: {DASHBOARD_URL}'])
    return '\n'.join(lines)


def update(source, checks, previous, send, now=None, throttle=21600, persist=None, muted=None):
    """Advance observations; acknowledge incidents only after confirmed delivery.

    checks: key -> (level, detail, consecutive threshold). Reminders have a
    per-check clock; failed delivery is retried on the next scheduled run.
    """
    now = time.time() if now is None else now
    state = copy.deepcopy(previous)
    records = state.setdefault('checks', {})
    state.update(schema=2, source=source, checked=now)
    pending = []
    messages = []
    for key, (level, detail, threshold) in checks.items():
        if level not in LEVELS:
            raise ValueError('Unknown alert severity')
        item = records.setdefault(key, {'level': 'ok', 'notified': 'ok', 'count': 0})
        old = item.get('level', 'ok')
        item['count'] = item.get('count', 0) + 1 if old == level else 1
        item.update(level=level, detail=safe_text(detail), checked=now)
        if level != 'ok':
            if old == 'ok':
                item.update(started=now, recovered_at=None)
            item.setdefault('started', now)
        else:
            item['last_ok'] = now
            if old != 'ok':
                item['recovered_at'] = now
        notified = item.get('notified', 'ok')
        was_muted = item.get('muted', False)
        item['muted'] = key in (muted or set())
        if item['muted']:
            continue
        due = level != 'ok' and (was_muted or item.get('last_sent') is None or now - item['last_sent'] >= throttle)
        if item['count'] < threshold or (level == notified and not due):
            continue
        if level == 'ok' and notified == 'ok':
            continue
        text = format_incident_message(source, key, level, notified, item, detail, now)
        messages.append(text)
        pending.append((key, level))

    for (key, level), text in zip(pending, messages):
        try:
            delivered = send(text)
        except Exception as error:
            print('Bildirim gönderilemedi: ' + type(error).__name__, flush=True)
            delivered = False
        if delivered:
            records[key].update(notified=level, last_sent=now)
        if persist:
            persist(state)
    return state


def publish(source, checks, state_path, send, now=None, throttle=21600):
    now = time.time() if now is None else now
    state = update(
        source,
        checks,
        load(state_path),
        send,
        now,
        throttle,
        persist=lambda value: atomic(state_path, value),
        muted=muted_checks(source, checks, now),
    )
    atomic(state_path, state)
    return state


def status_text(paths, metrics='', now=None):
    now = time.time() if now is None else now
    lines = ['🖥 Sunucu durumu', stamp_precise(now)]
    for item in maintenance_windows(now):
        if isinstance(item, dict) and isinstance(item.get('expires'), (int, float)) and item['expires'] > now:
            lines.append(f'Bakım: {safe_text(item.get("scope"))} · {stamp(item["expires"])} tarihine kadar bildirimler sessiz')
    if metrics:
        lines.extend(['', metrics])
    for label, path in paths:
        data = load(path)
        checked = data.get('checked')
        lines.extend(['', label])
        if not checked:
            lines.append('⚪ Henüz kontrol kaydı yok')
            continue
        stale = now - checked > 900
        lines.append(('⚠ Eski kayıt · ' if stale else 'Son kontrol: ') + stamp(checked))
        for key, item in data.get('checks', {}).items():
            level = item.get('level', 'unknown')
            mark = '✅' if level == 'ok' and not stale else '⚪' if level == 'ok' else '🟠' if level == 'warning' else '🔴'
            detail = item.get('detail', 'bilgi yok')
            if level != 'ok':
                summary, _ = explain_problem(key, detail)
            else:
                summary = explain_recovery(key, detail)
            lines.append(f'{mark} {NAMES.get(key, key)}: {summary}')
            if level != 'ok' and item.get('started') is not None:
                lines.append(f'   Süre: {duration(now - item["started"])} (Başlangıç: {stamp(item["started"])})')
    lines.extend(['', 'Kontroller zamanlanmış ölçümlerdir; /durum servisleri yeniden başlatmaz.', DASHBOARD_URL])
    return '\n'.join(lines)[:3900]
