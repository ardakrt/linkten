"""SQLite accounts and revocable browser sessions for the video panel."""
import hashlib
import hmac
import ipaddress
import json
import math
import os
import secrets
import sqlite3
import threading
import time
import re
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

from werkzeug.security import generate_password_hash, check_password_hash

from . import i18n
from . import subscriptions
from . import totp

COOKIE = 'video_auth'
COOKIE_DAYS = 400
REMEMBER_SESSION_TTL = 180 * 86400
SESSION_IDLE_TTL = 90 * 86400
MAX_SESSIONS_PER_MEMBER = 25
SESSION_ACTIVITY_INTERVAL = 300
SHORTCUT_MODES = ('ask', 'exact', 'smart', 'best', 'fast', '720')
THEME_CHOICES = ('dark', 'light', 'system')
MODE_CHOICES = ('video', 'audio')
LANG_CHOICES = ('auto',) + i18n.supported_codes()
VIDEO_QUALITY_CHOICES = ('', 'best', '360', '480', '720', '1080', '1440', '2160')
AUDIO_QUALITY_CHOICES = ('', '128', '192', '320')
PROFILE_ACCENT_CHOICES = ('auto', 'obsidian', 'iris', 'ocean', 'emerald', 'amber')
PLUS_ONLY_ACCENTS = frozenset({'iris', 'ocean', 'emerald', 'amber'})
SOCIAL_LINK_PLATFORMS = ('instagram', 'x', 'youtube', 'spotify', 'github', 'website')
LATEST_SHORTCUT_VERSION = 16
RESERVED_USERNAMES = frozenset({
    'api', 'static', 'indir', 'profil', 'ayarlar', 'gecmis', 'gizlilik',
    'kullanim-sartlari', 'robots.txt', 'sw.js', 'admin',
    'root', 'akis', 'linkten', 'system', 'support', 'destek', 'help', 'yardim',
    'login', 'register', 'logout', 'oauth', 'health', 'favicon.ico',
})
_USERNAME_RE = re.compile(r'^[a-z0-9][a-z0-9._-]{1,28}[a-z0-9]$')
_CODE_SECRET = (os.environ.get('SESSION_SECRET') or '').encode() or secrets.token_bytes(32)


def _search_fold(value):
    return (value or '').casefold().replace('i\u0307', 'i').replace('ı', 'i')


_AUDIT_ACTOR_RE = re.compile(r'^actor:([a-f0-9]{32})(?:\s*\|\s*(.*))?$')
_ERROR_URL_RE = re.compile(r'https?://\S+')
_ERROR_HEX_RE = re.compile(r'\b[a-f0-9]{16,}\b', re.IGNORECASE)
_ERROR_NUM_RE = re.compile(r'\b\d{4,}\b')
_WS_RE = re.compile(r'\s+')
_SHA256_RE = re.compile(r'^[a-f0-9]{64}$')
_CACHE_MAX_ENTRIES = 2048


def client_ip_bucket(raw_ip):
    """Normalize a client IP for rate-limiting: unwrap IPv4-mapped IPv6 and mask IPv6 to /64."""
    raw = str(raw_ip or '').strip()
    if not raw:
        return ''
    if raw.startswith('[') and ']' in raw:
        raw = raw[1:raw.index(']')]
    if '%' in raw:
        raw = raw.split('%', 1)[0]
    try:
        addr = ipaddress.ip_address(raw)
    except ValueError:
        return raw[:64]
    if isinstance(addr, ipaddress.IPv6Address):
        if addr.ipv4_mapped is not None:
            return str(addr.ipv4_mapped)
        if addr.is_loopback:
            return str(addr)
        return str(ipaddress.IPv6Network((addr, 64), strict=False))
    return str(addr)


_MEMBER_LIMIT_OPS = (
    ('job-budget', 'member:'),
    ('spotify-budget', 'member:'),
    ('admin-member-action', ''),
    ('admin-member-security', ''),
    ('admin-maintenance', ''),
    ('admin-rotate-warp', ''),
    ('shortcut-poll', ''),
    ('shortcut-key', ''),
    ('shortcut-mode', ''),
    ('twofa-verify-member', ''),
    ('twofa-verify-member-hr', ''),
    ('twofa-alert-mail', ''),
    ('twofa-resend-member', ''),
    ('totp-setup', ''),
    ('twofa-toggle', ''),
    ('twofa-recovery', ''),
    ('profile-update', ''),
    ('preferences-update', ''),
    ('avatar-update', ''),
    ('cover-update', ''),
    ('subscription-action', ''),
    ('subscription-mail', ''),
    ('security-lockdown', ''),
    ('security-password', ''),
    ('security-prefs', ''),
    ('trusted-ip-revoke', ''),
    ('google-link', ''),
    ('google-unlink', ''),
)
_EMAIL_LIMIT_OPS = ('email-code-hourly', 'support-email', 'login-email', 'reset-code-cooldown', 'reset-link-cooldown', 'reset-link-hourly')
_IP_LIMIT_OPS = (
    'login-ip', 'oauth-ip', 'twofa-verify-ip', 'twofa-resend-ip',
    'send-code-ip', 'reset-password-ip', 'reset-link-ip', 'reset-verify-ip', 'register', 'support-ip',
)


def _percentile(sorted_vals, pct):
    if not sorted_vals:
        return None
    n = len(sorted_vals)
    if n == 1:
        return round(sorted_vals[0], 2)
    pos = (pct / 100.0) * (n - 1)
    lo = int(pos)
    hi = min(n - 1, lo + 1)
    frac = pos - lo
    return round(sorted_vals[lo] + (sorted_vals[hi] - sorted_vals[lo]) * frac, 2)


def _normalize_error_key(raw_error):
    text = _WS_RE.sub(' ', str(raw_error or '').strip())
    if not text:
        return 'bilinmeyen hata'
    text = _ERROR_URL_RE.sub('<url>', text)
    text = _ERROR_HEX_RE.sub('<id>', text)
    text = _ERROR_NUM_RE.sub('<num>', text)
    return text[:96].strip()


def _parse_audit_detail(detail):
    raw = str(detail or '').strip()
    m = _AUDIT_ACTOR_RE.match(raw)
    if m:
        return m.group(1), (m.group(2) or '').strip()
    return None, raw


def _enrich_audit_rows(db, rows):
    if not rows:
        return rows
    actor_ids = []
    parsed = []
    for row in rows:
        actor_id, note = _parse_audit_detail(row.get('detail'))
        parsed.append((actor_id, note))
        if actor_id:
            actor_ids.append(actor_id)
    actor_emails = {}
    unique_actors = list(dict.fromkeys(actor_ids))
    if unique_actors:
        placeholders = ','.join('?' for _ in unique_actors)
        for mrow in db.execute(
            f'SELECT id, email FROM members WHERE id IN ({placeholders})',
            unique_actors,
        ):
            actor_emails[mrow['id']] = mrow['email']
    for row, (actor_id, note) in zip(rows, parsed):
        row['actor_id'] = actor_id
        row['actor_email'] = actor_emails.get(actor_id) if actor_id else None
        row['note'] = note
    return rows


def _resolve_rate_limits(db, rows):
    if not rows:
        return []
    raw_keys = [str(r['key'] or '') for r in rows]
    unresolved = {k for k in raw_keys if _SHA256_RE.fullmatch(k)}
    resolved = {}
    if unresolved:
        # Check global keys first
        for g_op, g_sub in (
            ('admin-rotate-warp', 'global'),
            ('send-code-global', 'global'),
            ('support-global', 'global'),
        ):
            h = hashlib.sha256(f'{g_op}:{g_sub}'.encode()).hexdigest()
            if h in unresolved:
                resolved[h] = (g_op, g_sub)
                unresolved.discard(h)
        if unresolved:
            member_rows = db.execute('SELECT id, email, created_ip FROM members LIMIT 1000').fetchall()
            ip_set = {'127.0.0.1', '::1'}
            for mr in member_rows:
                if not unresolved:
                    break
                mid = mr['id']
                em = mr['email'] or ''
                cip = (mr['created_ip'] or '').strip()
                if cip:
                    ip_set.add(cip)
                    ip_bkt = client_ip_bucket(cip)
                    if ip_bkt:
                        ip_set.add(ip_bkt)
                for op, prefix in _MEMBER_LIMIT_OPS:
                    h = hashlib.sha256(f'{op}:{prefix}{mid}'.encode()).hexdigest()
                    if h in unresolved:
                        resolved[h] = (op, em or mid)
                        unresolved.discard(h)
                        if not unresolved:
                            break
                if unresolved and em:
                    for op in _EMAIL_LIMIT_OPS:
                        h = hashlib.sha256(f'{op}:{em}'.encode()).hexdigest()
                        if h in unresolved:
                            resolved[h] = (op, em)
                            unresolved.discard(h)
                            if not unresolved:
                                break
            if unresolved:
                for trow in db.execute('SELECT DISTINCT ip FROM trusted_ips WHERE ip <> "" LIMIT 500'):
                    ip_set.add(trow['ip'])
                    tbkt = client_ip_bucket(trow['ip'])
                    if tbkt:
                        ip_set.add(tbkt)
                for ip in ip_set:
                    if not unresolved:
                        break
                    for op in _IP_LIMIT_OPS:
                        h = hashlib.sha256(f'{op}:{ip}'.encode()).hexdigest()
                        if h in unresolved:
                            resolved[h] = (op, ip)
                            unresolved.discard(h)
                            if not unresolved:
                                break
    out = []
    for r in rows:
        k = str(r['key'] or '')
        if k in resolved:
            scope, subject = resolved[k]
        elif ':' in k and not _SHA256_RE.fullmatch(k):
            scope, subject = k.split(':', 1)
        elif _SHA256_RE.fullmatch(k):
            scope, subject = 'hashed', k[:16]
        else:
            scope, subject = 'limit', k[:64]
        out.append({
            'scope': scope,
            'subject': subject,
            'count': int(r['count'] or 0),
            'started': float(r['started'] or 0),
        })
    return out


def _format_ban_duration(seconds):
    total_m = max(1, int(round(max(0, float(seconds or 0)) / 60)))
    days, rem_m = divmod(total_m, 1440)
    hours, mins = divmod(rem_m, 60)
    parts = []
    if days:
        parts.append(f'{days} gün')
    if hours:
        parts.append(f'{hours} sa')
    if mins and not days:
        parts.append(f'{mins} dk')
    return ' '.join(parts) or '1 dk'


def parse_ban_duration(payload):
    """Parse optional duration_seconds / duration_hours / duration_minutes into integer seconds (0 = permanent)."""
    if not isinstance(payload, dict):
        return 0
    if payload.get('duration_seconds') is not None:
        raw = payload.get('duration_seconds')
        unit = 1
    elif payload.get('duration_hours') is not None:
        raw = payload.get('duration_hours')
        unit = 3600
    elif payload.get('duration_minutes') is not None:
        raw = payload.get('duration_minutes')
        unit = 60
    else:
        return 0
    if raw in ('', None, False):
        return 0
    if isinstance(raw, bool):
        raise ValueError('Geçerli bir yasaklama süresi seç.')
    try:
        raw_float = float(raw)
        if not math.isfinite(raw_float):
            raise ValueError('non-finite')
        secs = int(round(raw_float * unit))
    except (TypeError, ValueError, OverflowError):
        raise ValueError('Geçerli bir yasaklama süresi seç.')
    if secs < 0 or secs > 10 * 365 * 86400:
        raise ValueError('Yasaklama süresi 0 ile 10 yıl arasında olmalıdır.')
    return secs


def _ban_error_message(reason='', ban_expires=0, now=None):
    clean = str(reason or '').strip()
    exp = float(ban_expires or 0)
    cur = time.time() if now is None else float(now)
    if exp > cur:
        dt = datetime.fromtimestamp(exp, tz=timezone(timedelta(hours=3)))
        rem_text = _format_ban_duration(exp - cur)
        end_text = dt.strftime('%d.%m.%Y %H:%M')
        base = f'Hesabın geçici olarak yasaklandı. Kalan süre: {rem_text} (Bitiş: {end_text}). Bu hesapla giriş yapamazsın.'
    else:
        base = 'Hesabın kalıcı olarak yasaklandı. Bu hesapla giriş yapamazsın.'
    return f'{base} Sebep: {clean}' if clean else base


def normalize_username(value):
    if not isinstance(value, str):
        raise ValueError('Geçerli bir kullanıcı adı gir.')
    value = value.strip()
    if value.startswith('@'):
        value = value[1:]
    value = value.lower()
    if not value:
        return ''
    if len(value) < 3 or len(value) > 30:
        raise ValueError('Kullanıcı adı 3–30 karakter olmalı.')
    if '..' in value or not _USERNAME_RE.fullmatch(value):
        raise ValueError('Kullanıcı adı yalnızca küçük harf (a-z), rakam, nokta, alt çizgi ve tire içerebilir; harf veya rakamla başlayıp bitmelidir.')
    if value in RESERVED_USERNAMES:
        raise ValueError('Bu kullanıcı adı sistem için ayrılmış. Başka bir ad seç.')
    return value


def normalize_bio(value):
    if value is None:
        return ''
    if not isinstance(value, str) or any(ord(c) < 32 and c not in ('\n', '\r') for c in value):
        raise ValueError('Hakkımda metni geçersiz karakter içeriyor.')
    normalized = value.replace('\r\n', '\n').replace('\r', '\n').strip()
    normalized = re.sub(r'\n{3,}', '\n\n', normalized)
    if len(normalized) > 160:
        raise ValueError('Hakkımda metni en fazla 160 karakter olmalı.')
    return normalized


_SOCIAL_HANDLE_RE = re.compile(r'^[A-Za-z0-9._-]{1,64}$')
_SOCIAL_HOSTS = {
    'instagram': ('instagram.com', 'www.instagram.com'),
    'x': ('x.com', 'www.x.com', 'twitter.com', 'www.twitter.com'),
    'youtube': ('youtube.com', 'www.youtube.com', 'm.youtube.com', 'youtu.be'),
    'spotify': ('open.spotify.com', 'play.spotify.com'),
    'github': ('github.com', 'www.github.com'),
}


def normalize_profile_accent(value, *, is_plus=True):
    if value is None or value == '':
        return 'auto'
    if not isinstance(value, str):
        raise ValueError('Geçerli bir kapak tonu seç.')
    clean = value.strip().lower()
    if clean not in PROFILE_ACCENT_CHOICES:
        raise ValueError('Geçerli bir kapak tonu seç.')
    if clean in PLUS_ONLY_ACCENTS and not is_plus:
        raise ValueError('Bu kapak tonu Linkten+ üyelerine özeldir.')
    return clean


def _normalize_one_social_link(platform, raw_value):
    if raw_value is None:
        return ''
    if not isinstance(raw_value, str):
        raise ValueError('Geçerli bir sosyal bağlantı gir.')
    val = raw_value.strip()
    if not val:
        return ''
    if len(val) > 160 or any(ord(c) < 32 or c.isspace() for c in val):
        raise ValueError('Bağlantı geçersiz karakter içeriyor veya çok uzun.')

    if platform in ('instagram', 'x', 'github'):
        if '://' not in val and '/' not in val:
            handle = val.lstrip('@')
            if not _SOCIAL_HANDLE_RE.fullmatch(handle):
                raise ValueError('Geçerli bir kullanıcı adı veya bağlantı gir.')
            base_url = {'instagram': 'https://instagram.com/', 'x': 'https://x.com/', 'github': 'https://github.com/'}[platform]
            return base_url + handle
        candidate = val if '://' in val else ('https://' + val)
        parsed = urlparse(candidate)
        host = (parsed.hostname or '').lower()
        if parsed.scheme not in ('http', 'https') or host not in _SOCIAL_HOSTS[platform]:
            raise ValueError('Bağlantı seçili platformla eşleşmiyor.')
        path = (parsed.path or '').strip('/')
        if not path:
            raise ValueError('Profil bağlantısı eksik.')
        canonical_host = {'instagram': 'instagram.com', 'x': 'x.com', 'github': 'github.com'}[platform]
        return f'https://{canonical_host}/{path}'

    if platform == 'youtube':
        if '://' not in val and '/' not in val:
            handle = val if val.startswith('@') else ('@' + val)
            if not _SOCIAL_HANDLE_RE.fullmatch(handle[1:]):
                raise ValueError('Geçerli bir YouTube kanalı veya bağlantısı gir.')
            return 'https://youtube.com/' + handle
        candidate = val if '://' in val else ('https://' + val)
        parsed = urlparse(candidate)
        host = (parsed.hostname or '').lower()
        if parsed.scheme not in ('http', 'https') or host not in _SOCIAL_HOSTS['youtube']:
            raise ValueError('Geçerli bir YouTube bağlantısı gir.')
        path = (parsed.path or '').strip('/')
        if not path:
            raise ValueError('YouTube kanal bağlantısı eksik.')
        return f'https://youtube.com/{path}'

    if platform == 'spotify':
        candidate = val if '://' in val else ('https://' + val)
        parsed = urlparse(candidate)
        host = (parsed.hostname or '').lower()
        if parsed.scheme not in ('http', 'https') or host not in _SOCIAL_HOSTS['spotify']:
            raise ValueError('Geçerli bir Spotify bağlantısı gir (open.spotify.com).')
        path = (parsed.path or '').strip('/')
        if not path:
            raise ValueError('Spotify profil veya sanatçı bağlantısı eksik.')
        return f'https://open.spotify.com/{path}'

    # website
    candidate = val if '://' in val else ('https://' + val)
    parsed = urlparse(candidate)
    host = (parsed.hostname or '').lower()
    if parsed.scheme not in ('http', 'https') or not host or '.' not in host or host in ('localhost', '127.0.0.1', '::1'):
        raise ValueError('Geçerli bir web sitesi adresi gir (ör. https://ornek.com).')
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            raise ValueError('Geçerli bir genel web sitesi adresi gir.')
    except ValueError as err:
        if 'genel web sitesi' in str(err):
            raise
    if parsed.username or parsed.password:
        raise ValueError('Geçerli bir web sitesi adresi gir.')
    path = parsed.path or ''
    if path == '/':
        path = ''
    query = ('?' + parsed.query) if parsed.query else ''
    return f'{parsed.scheme}://{host}{path}{query}'


def normalize_profile_links(value):
    """Validate and normalize an optional dict of public social links."""
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise ValueError('Geçersiz sosyal bağlantı biçimi.')
    out = {}
    for key in SOCIAL_LINK_PLATFORMS:
        if key not in value:
            continue
        cleaned = _normalize_one_social_link(key, value.get(key))
        if cleaned:
            out[key] = cleaned
    return out


def parse_profile_links(raw_json):
    """Safely parse stored profile_links JSON into a clean ordered dict."""
    if not raw_json or not isinstance(raw_json, str):
        return {}
    try:
        loaded = json.loads(raw_json)
    except Exception:
        return {}
    if not isinstance(loaded, dict):
        return {}
    out = {}
    for key in SOCIAL_LINK_PLATFORMS:
        val = loaded.get(key)
        if isinstance(val, str) and (val.startswith('https://') or val.startswith('http://')) and len(val) <= 160:
            out[key] = val
    return out


def _code_hash(email, code):
    return hmac.new(_CODE_SECRET, (email + ':' + str(code)).encode(), hashlib.sha256).hexdigest()


def email_address(value):
    if not isinstance(value, str) or any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise ValueError('Geçerli bir e-posta adresi gir.')
    value = value.strip().lower()
    if len(value) > 254 or not re.fullmatch(r'[a-z0-9.!#$%&\x27*+/=?^_`{|}~-]+@[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?\.[a-z]{2,63}', value):
        raise ValueError('Geçerli bir e-posta adresi gir.')
    return value


def password_value(value):
    if not isinstance(value, str) or not 10 <= len(value) <= 128:
        raise ValueError('Şifre 10–128 karakter uzunluğunda olmalı.')
    return value


class Accounts:
    def __init__(self, path):
        self.path = str(path)
        self._lock = threading.RLock()
        self._cache_lock = threading.RLock()
        self._conn = None
        self._auth_cache = {}
        self._shortcut_cache = {}
        self._member_cache = {}
        self._profile_cache = {}
        self._entitlements_cache = {}
        self._last_limit_prune = 0.0
        self.dummy = generate_password_hash(secrets.token_urlsafe(32), method='pbkdf2:sha256:1000000')
        with self.db() as db:
            db.executescript('''
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS members (
                    id TEXT PRIMARY KEY, email TEXT UNIQUE NOT NULL,
                    password_hash TEXT NOT NULL, approved INTEGER NOT NULL DEFAULT 0,
                    video_access INTEGER NOT NULL DEFAULT 0,
                    created REAL NOT NULL, last_login REAL);
                CREATE TABLE IF NOT EXISTS browser_sessions (
                    token_hash TEXT PRIMARY KEY, member_id TEXT NOT NULL REFERENCES members(id) ON DELETE CASCADE,
                    remember INTEGER NOT NULL, expires REAL, created REAL NOT NULL);
                CREATE INDEX IF NOT EXISTS sessions_member ON browser_sessions(member_id);
                CREATE INDEX IF NOT EXISTS browser_sessions_expires ON browser_sessions(expires);
                CREATE TABLE IF NOT EXISTS shortcut_keys (
                    member_id TEXT PRIMARY KEY REFERENCES members(id) ON DELETE CASCADE,
                    token_hash TEXT UNIQUE NOT NULL, created REAL NOT NULL, last_seen REAL);
                CREATE TABLE IF NOT EXISTS download_history (
                    job_id TEXT PRIMARY KEY,
                    member_id TEXT NOT NULL REFERENCES members(id) ON DELETE CASCADE,
                    title TEXT NOT NULL, platform TEXT NOT NULL, url TEXT NOT NULL,
                    thumbnail TEXT, quality TEXT, size INTEGER NOT NULL, downloaded REAL NOT NULL);
                CREATE INDEX IF NOT EXISTS history_member_date ON download_history(member_id, downloaded DESC);
                CREATE INDEX IF NOT EXISTS history_member_url ON download_history(member_id, url);
                CREATE TABLE IF NOT EXISTS job_metrics (
                    job_id TEXT PRIMARY KEY,member_id TEXT NOT NULL REFERENCES members(id) ON DELETE CASCADE,
                    platform TEXT NOT NULL,created REAL NOT NULL,status TEXT NOT NULL DEFAULT 'queued',
                    mode TEXT NOT NULL DEFAULT 'video',size INTEGER NOT NULL DEFAULT 0,
                    elapsed REAL,error TEXT,downloaded INTEGER NOT NULL DEFAULT 0);
                CREATE INDEX IF NOT EXISTS metrics_member ON job_metrics(member_id);
                CREATE INDEX IF NOT EXISTS job_metrics_status_created ON job_metrics(status, created DESC);
                CREATE INDEX IF NOT EXISTS job_metrics_created ON job_metrics(created);
                CREATE TABLE IF NOT EXISTS transfer_events (
                    id TEXT PRIMARY KEY,member_id TEXT NOT NULL REFERENCES members(id) ON DELETE CASCADE,
                    job_id TEXT NOT NULL,bytes INTEGER NOT NULL,created REAL NOT NULL);
                CREATE INDEX IF NOT EXISTS transfers_member ON transfer_events(member_id);
                CREATE INDEX IF NOT EXISTS transfers_member_created ON transfer_events(member_id, created DESC);
                CREATE TABLE IF NOT EXISTS traffic_checkpoint(source TEXT PRIMARY KEY,inode TEXT NOT NULL,offset INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS auth_limits (key TEXT PRIMARY KEY, count INTEGER NOT NULL, started REAL NOT NULL);
                CREATE INDEX IF NOT EXISTS auth_limits_started ON auth_limits(started);
                CREATE TABLE IF NOT EXISTS membership_audit (id INTEGER PRIMARY KEY, member_id TEXT, action TEXT NOT NULL, created REAL NOT NULL);
                CREATE INDEX IF NOT EXISTS membership_audit_member ON membership_audit(member_id);
                CREATE INDEX IF NOT EXISTS membership_audit_created ON membership_audit(created);
                CREATE TABLE IF NOT EXISTS email_codes (
                    id TEXT PRIMARY KEY, email TEXT NOT NULL, code_hash TEXT NOT NULL, purpose TEXT NOT NULL,
                    attempts INTEGER NOT NULL DEFAULT 0, expires REAL NOT NULL, created REAL NOT NULL, verified INTEGER NOT NULL DEFAULT 0);
                CREATE INDEX IF NOT EXISTS email_codes_lookup ON email_codes(email, purpose);
                CREATE INDEX IF NOT EXISTS email_codes_expires ON email_codes(expires);
                CREATE TABLE IF NOT EXISTS password_reset_tokens (
                    id TEXT PRIMARY KEY,
                    member_id TEXT NOT NULL REFERENCES members(id) ON DELETE CASCADE,
                    email TEXT NOT NULL,
                    token_hash TEXT UNIQUE NOT NULL,
                    expires REAL NOT NULL,
                    created REAL NOT NULL,
                    used INTEGER NOT NULL DEFAULT 0,
                    used_at REAL NOT NULL DEFAULT 0);
                CREATE INDEX IF NOT EXISTS pw_reset_tokens_member ON password_reset_tokens(member_id, used);
                CREATE INDEX IF NOT EXISTS pw_reset_tokens_expires ON password_reset_tokens(expires);
                CREATE TABLE IF NOT EXISTS oauth_identities (
                    provider TEXT NOT NULL, subject TEXT NOT NULL,
                    member_id TEXT NOT NULL REFERENCES members(id) ON DELETE CASCADE,
                    PRIMARY KEY(provider,subject));
                CREATE INDEX IF NOT EXISTS oauth_identities_member ON oauth_identities(member_id);
                CREATE TABLE IF NOT EXISTS trusted_ips (
                    member_id TEXT NOT NULL REFERENCES members(id) ON DELETE CASCADE,
                    ip TEXT NOT NULL,
                    first_seen REAL NOT NULL,
                    last_seen REAL NOT NULL,
                    PRIMARY KEY(member_id, ip));
                CREATE INDEX IF NOT EXISTS trusted_ips_member ON trusted_ips(member_id, last_seen DESC);
                CREATE TABLE IF NOT EXISTS totp_recovery_codes (
                    id TEXT PRIMARY KEY,
                    member_id TEXT NOT NULL REFERENCES members(id) ON DELETE CASCADE,
                    code_hash TEXT NOT NULL,
                    used INTEGER NOT NULL DEFAULT 0,
                    created REAL NOT NULL,
                    used_at REAL NOT NULL DEFAULT 0);
                CREATE INDEX IF NOT EXISTS recovery_codes_member ON totp_recovery_codes(member_id, used);
                CREATE TABLE IF NOT EXISTS twofa_challenges (
                    jti TEXT PRIMARY KEY,
                    member_id TEXT NOT NULL REFERENCES members(id) ON DELETE CASCADE,
                    email TEXT NOT NULL,
                    remember INTEGER NOT NULL,
                    ip TEXT NOT NULL DEFAULT '',
                    need_email INTEGER NOT NULL DEFAULT 0,
                    need_totp INTEGER NOT NULL DEFAULT 0,
                    pending_oauth_subject TEXT NOT NULL DEFAULT '',
                    pending_oauth_link INTEGER NOT NULL DEFAULT 0,
                    expires REAL NOT NULL,
                    created REAL NOT NULL,
                    consumed INTEGER NOT NULL DEFAULT 0,
                    attempts INTEGER NOT NULL DEFAULT 0);
                CREATE INDEX IF NOT EXISTS twofa_challenges_member ON twofa_challenges(member_id);
                CREATE INDEX IF NOT EXISTS twofa_challenges_expires ON twofa_challenges(expires);
            ''')

        with self.db() as db:
            if 'email_verified' not in {row[1] for row in db.execute('PRAGMA table_info(members)')}:
                db.execute('BEGIN IMMEDIATE')
                db.execute('ALTER TABLE members ADD COLUMN email_verified INTEGER NOT NULL DEFAULT 0')
                # Older email changes did not prove ownership of the new address.
                db.execute("UPDATE members SET email_verified=1 WHERE id NOT IN "
                           "(SELECT member_id FROM membership_audit WHERE action='profile-email' AND member_id IS NOT NULL)")
                for row in db.execute('SELECT id FROM members WHERE email_verified=0').fetchall():
                    hashed = generate_password_hash(secrets.token_urlsafe(32), method='pbkdf2:sha256:1000000')
                    db.execute('UPDATE members SET password_hash=? WHERE id=?', (hashed,row['id']))
                    db.execute('DELETE FROM browser_sessions WHERE member_id=?', (row['id'],))
                    db.execute('DELETE FROM shortcut_keys WHERE member_id=?', (row['id'],))
                    db.execute("INSERT INTO membership_audit(member_id,action,created) VALUES (?,'security-email-reverification',?)",
                               (row['id'],time.time()))
            if 'display_name' not in {row[1] for row in db.execute('PRAGMA table_info(members)')}:
                db.execute("ALTER TABLE members ADD COLUMN display_name TEXT NOT NULL DEFAULT ''")
            if 'created_ip' not in {row[1] for row in db.execute('PRAGMA table_info(members)')}:
                db.execute("ALTER TABLE members ADD COLUMN created_ip TEXT NOT NULL DEFAULT ''")
                db.execute("CREATE INDEX IF NOT EXISTS members_created_ip ON members(created_ip)")
            if 'shortcut_mode' not in {row[1] for row in db.execute('PRAGMA table_info(members)')}:
                db.execute("ALTER TABLE members ADD COLUMN shortcut_mode TEXT NOT NULL DEFAULT 'ask'")
            member_columns = {row[1] for row in db.execute('PRAGMA table_info(members)')}
            for name, definition in (
                ('pref_theme', "TEXT NOT NULL DEFAULT ''"),
                ('pref_mode', "TEXT NOT NULL DEFAULT ''"),
                ('pref_video', "TEXT NOT NULL DEFAULT ''"),
                ('pref_audio', "TEXT NOT NULL DEFAULT ''"),
                ('pref_lang', "TEXT NOT NULL DEFAULT ''"),
                ('prefs_updated', 'REAL NOT NULL DEFAULT 0'),
                ('avatar_version', 'INTEGER NOT NULL DEFAULT 0'),
                ('cover_version', 'INTEGER NOT NULL DEFAULT 0'),
                ('profile_accent', "TEXT NOT NULL DEFAULT 'auto'"),
                ('profile_links', "TEXT NOT NULL DEFAULT '{}'"),
                ('username', "TEXT NOT NULL DEFAULT ''"),
                ('bio', "TEXT NOT NULL DEFAULT ''"),
                ('profile_public', 'INTEGER NOT NULL DEFAULT 0'),
                ('public_stats', 'INTEGER NOT NULL DEFAULT 1'),
                ('is_vip', 'INTEGER NOT NULL DEFAULT 0'),
                ('is_admin', 'INTEGER NOT NULL DEFAULT 0'),
                ('is_banned', 'INTEGER NOT NULL DEFAULT 0'),
                ('ban_reason', "TEXT NOT NULL DEFAULT ''"),
                ('banned_at', 'REAL NOT NULL DEFAULT 0'),
                ('ban_expires', 'REAL NOT NULL DEFAULT 0'),
                ('pre_ban_video_access', 'INTEGER NOT NULL DEFAULT 1'),
                ('two_factor_enabled', 'INTEGER NOT NULL DEFAULT 0'),
                ('totp_secret', "TEXT NOT NULL DEFAULT ''"),
                ('totp_pending_secret', "TEXT NOT NULL DEFAULT ''"),
                ('totp_pending_created', 'REAL NOT NULL DEFAULT 0'),
                ('totp_last_step', 'INTEGER NOT NULL DEFAULT 0'),
                ('has_password', 'INTEGER NOT NULL DEFAULT 1'),
                ('notify_security_changes', 'INTEGER NOT NULL DEFAULT 1'),
                ('notify_new_login', 'INTEGER NOT NULL DEFAULT 0'),
                ('created_ip_bucket', "TEXT NOT NULL DEFAULT ''"),
            ):
                if name not in member_columns:
                    db.execute('ALTER TABLE members ADD COLUMN ' + name + ' ' + definition)
            if 'has_password' not in member_columns:
                db.execute(
                    "UPDATE members SET has_password=0 WHERE id IN ("
                    "SELECT o.member_id FROM oauth_identities o "
                    "LEFT JOIN membership_audit a ON a.member_id=o.member_id "
                    "AND a.action IN ('create','reset-password-email','profile-password','password-set') "
                    "WHERE a.id IS NULL)"
                )
            for b_row in db.execute("SELECT id, created_ip FROM members WHERE TRIM(created_ip) <> '' AND created_ip_bucket = ''").fetchall():
                bkt = client_ip_bucket(b_row['created_ip'])
                if bkt:
                    db.execute('UPDATE members SET created_ip_bucket=? WHERE id=?', (bkt, b_row['id']))
            db.execute("CREATE INDEX IF NOT EXISTS members_created_ip_bucket ON members(created_ip_bucket)")
            auth_limit_columns = {row[1] for row in db.execute('PRAGMA table_info(auth_limits)')}
            if 'expires' not in auth_limit_columns:
                db.execute('ALTER TABLE auth_limits ADD COLUMN expires REAL NOT NULL DEFAULT 0')
            db.execute('CREATE INDEX IF NOT EXISTS auth_limits_expires ON auth_limits(expires)')
            twofa_columns = {row[1] for row in db.execute('PRAGMA table_info(twofa_challenges)')}
            if 'attempts' not in twofa_columns:
                db.execute('ALTER TABLE twofa_challenges ADD COLUMN attempts INTEGER NOT NULL DEFAULT 0')
            db.execute(
                "INSERT OR IGNORE INTO trusted_ips(member_id, ip, first_seen, last_seen) "
                "SELECT id, TRIM(created_ip), created, created FROM members WHERE TRIM(created_ip) <> ''"
            )
            db.execute("CREATE UNIQUE INDEX IF NOT EXISTS members_username ON members(username) WHERE username <> ''")
            db.execute("CREATE INDEX IF NOT EXISTS members_ban_active ON members(is_banned, ban_expires)")
            columns={row[1] for row in db.execute('PRAGMA table_info(browser_sessions)')}
            for name, definition in (
                ('device', 'TEXT'),
                ('last_seen', 'REAL'),
                ('ip', "TEXT NOT NULL DEFAULT ''"),
                ('client_type', "TEXT NOT NULL DEFAULT 'web'"),
            ):
                if name not in columns:
                    db.execute('ALTER TABLE browser_sessions ADD COLUMN ' + name + ' ' + definition)
            audit_columns = {row[1] for row in db.execute('PRAGMA table_info(membership_audit)')}
            if 'detail' not in audit_columns:
                db.execute("ALTER TABLE membership_audit ADD COLUMN detail TEXT NOT NULL DEFAULT ''")
            if 'mode' not in {row[1] for row in db.execute('PRAGMA table_info(download_history)')}:
                db.execute("ALTER TABLE download_history ADD COLUMN mode TEXT NOT NULL DEFAULT 'video'")
            history_columns={row[1] for row in db.execute('PRAGMA table_info(download_history)')}
            for name, definition in [
                ('download_name', "TEXT NOT NULL DEFAULT ''"),
                ('prepare_options', "TEXT NOT NULL DEFAULT '{}'"),
                ('media_type', "TEXT NOT NULL DEFAULT 'video'"),
            ]:
                if name not in history_columns:
                    db.execute('ALTER TABLE download_history ADD COLUMN '+name+' '+definition)
            db.execute('''INSERT OR IGNORE INTO job_metrics(job_id,member_id,platform,created,status,mode,size,downloaded)
                SELECT job_id,member_id,platform,downloaded,'complete',mode,size,1 FROM download_history''')
            subscriptions.ensure_schema(db)

    @contextmanager
    def db(self, *, invalidate_cache=True, member_id=None):
        with self._lock:
            if os.name != 'nt':
                if self._conn is None:
                    self._conn = sqlite3.connect(self.path, timeout=10, check_same_thread=False)
                    self._conn.row_factory = sqlite3.Row
                    self._conn.create_function('searchfold', 1, _search_fold)
                    self._conn.execute('PRAGMA busy_timeout=5000')
                    self._conn.execute('PRAGMA journal_mode=WAL')
                    self._conn.execute('PRAGMA synchronous=NORMAL')
                    self._conn.execute('PRAGMA temp_store=MEMORY')
                    self._conn.execute('PRAGMA cache_size=-16000')
                    self._conn.execute('PRAGMA wal_autocheckpoint=1000')
                    self._conn.execute('PRAGMA foreign_keys=ON')
                before = self._conn.total_changes
                try:
                    with self._conn:
                        yield self._conn
                finally:
                    if invalidate_cache and self._conn.total_changes != before:
                        if member_id:
                            self._invalidate_member_caches(member_id)
                        else:
                            self._clear_caches()
                return
            db = sqlite3.connect(self.path, timeout=10)
            db.row_factory = sqlite3.Row
            db.create_function('searchfold', 1, _search_fold)
            db.execute('PRAGMA busy_timeout=5000')
            db.execute('PRAGMA journal_mode=WAL')
            db.execute('PRAGMA synchronous=NORMAL')
            db.execute('PRAGMA temp_store=MEMORY')
            db.execute('PRAGMA foreign_keys=ON')
            before = db.total_changes
            try:
                with db:
                    yield db
            finally:
                if invalidate_cache and db.total_changes != before:
                    if member_id:
                        self._invalidate_member_caches(member_id)
                    else:
                        self._clear_caches()
                db.close()

    def _clear_caches(self):
        with self._cache_lock:
            self._auth_cache.clear()
            self._shortcut_cache.clear()
            self._member_cache.clear()
            self._profile_cache.clear()
            self._entitlements_cache.clear()

    @staticmethod
    def _cache_put(cache, key, value, now):
        """Insert into a bounded 5s TTL cache, pruning expired then oldest entries beyond _CACHE_MAX_ENTRIES."""
        cache[key] = value
        if len(cache) > _CACHE_MAX_ENTRIES:
            expired_keys = [k for k, v in cache.items() if not v or now - v[0] >= 5.0]
            for k in expired_keys:
                cache.pop(k, None)
            while len(cache) > _CACHE_MAX_ENTRIES:
                cache.pop(next(iter(cache)))

    @staticmethod
    def _totp_key_material():
        return (
            os.environ.get('TOTP_ENCRYPTION_KEY')
            or os.environ.get('SESSION_SECRET')
            or _CODE_SECRET
        )

    @staticmethod
    def _needs_sub_reconcile(row, ts):
        return bool(
            row
            and row['plan'] == 'plus'
            and row['billing_cycle'] == 'monthly'
            and 0 < float(row['current_period_end'] or 0) <= ts
        )

    def _reconcile_subscription_if_due(self, member_id, ts):
        with self.db(member_id=member_id) as db:
            db.execute('BEGIN IMMEDIATE')
            subscriptions.reconcile_row(db, member_id, now=ts)

    def _reconcile_expired_bans_if_due(self, now):
        with self.db(invalidate_cache=False) as db:
            has_due = db.execute(
                'SELECT 1 FROM members WHERE is_banned=1 AND ban_expires>0 AND ban_expires<=? LIMIT 1',
                (now,),
            ).fetchone()
        if not has_due:
            return []
        with self.db(invalidate_cache=False) as db:
            db.execute('BEGIN IMMEDIATE')
            expired = self._reconcile_expired_bans(db, now)
        for mid in expired:
            self._invalidate_member_caches(mid)
        return expired

    def is_admin_member(self, member_id):
        with self.db(invalidate_cache=False) as db:
            row = db.execute('SELECT is_admin FROM members WHERE id=?', (member_id,)).fetchone()
        return bool(row and int(row['is_admin'] or 0))

    def add_job(self,job_id,member_id,platform):
        with self.db(invalidate_cache=False) as db:
            db.execute('INSERT INTO job_metrics(job_id,member_id,platform,created) SELECT ?,id,?,? FROM members WHERE id=?',
                       (job_id,platform,time.time(),member_id))

    def finish_job(self,job_id,status,job):
        with self.db(invalidate_cache=False) as db:
            db.execute('UPDATE job_metrics SET status=?,mode=?,size=?,elapsed=?,error=? WHERE job_id=?',
                       (status,job.get('mode','video'),job.get('size',0),job.get('timings',{}).get('total'),job.get('error'),job_id))

    def delete_history(self,member_id,job_id):
        with self.db(invalidate_cache=False) as db:db.execute('DELETE FROM download_history WHERE member_id=? AND job_id=?',(member_id,job_id))

    def statistics(self):
        with self.db(invalidate_cache=False) as db:
            totals=dict(db.execute('''SELECT COUNT(*) AS jobs,COALESCE(SUM(status='complete'),0) AS completed,
                COALESCE(SUM(status='error'),0) AS errors,COALESCE(SUM(status='cancelled'),0) AS cancelled,
                COALESCE(SUM(downloaded),0) AS downloads,COALESCE(SUM(CASE WHEN status='complete' THEN size ELSE 0 END),0) AS prepared_bytes
                FROM job_metrics''').fetchone())
            totals['traffic_bytes']=db.execute('SELECT COALESCE(SUM(bytes),0) FROM transfer_events').fetchone()[0]
            totals['vip_members']=db.execute('SELECT COUNT(*) FROM members WHERE is_vip=1 AND approved=1 AND video_access=1').fetchone()[0]
            users=[dict(row) for row in db.execute('''WITH job_agg AS (
                    SELECT member_id, COALESCE(SUM(downloaded),0) AS downloads,
                        SUM(CASE WHEN status='error' THEN 1 ELSE 0 END) AS errors
                    FROM job_metrics GROUP BY member_id
                ),
                xfer_agg AS (
                    SELECT member_id, COALESCE(SUM(bytes),0) AS traffic_bytes
                    FROM transfer_events GROUP BY member_id
                )
                SELECT m.id, m.email, m.is_vip,
                    COALESCE(j.downloads, 0) AS downloads,
                    COALESCE(j.errors, 0) AS errors,
                    COALESCE(t.traffic_bytes, 0) AS traffic_bytes
                FROM members m
                LEFT JOIN job_agg j ON j.member_id=m.id
                LEFT JOIN xfer_agg t ON t.member_id=m.id
                ORDER BY traffic_bytes DESC, m.email''')]
            errors=[dict(row) for row in db.execute('''SELECT m.email,j.platform,j.error,j.created
                FROM job_metrics j JOIN members m ON m.id=j.member_id WHERE j.status='error' ORDER BY j.created DESC LIMIT 15''')]
            platforms=[dict(row) for row in db.execute('''SELECT platform,COUNT(*) AS jobs,
                SUM(status='complete') AS completed,SUM(status='error') AS errors,
                AVG(CASE WHEN status='complete' THEN elapsed END) AS average_seconds
                FROM job_metrics GROUP BY platform ORDER BY platform''')]
            elapsed_by_platform = {}
            for row in db.execute(
                "SELECT platform, elapsed FROM job_metrics "
                "WHERE status='complete' AND elapsed IS NOT NULL ORDER BY platform, elapsed"
            ):
                try:
                    val = float(row['elapsed'])
                except (TypeError, ValueError):
                    continue
                if val >= 0:
                    elapsed_by_platform.setdefault(row['platform'], []).append(val)
            for p in platforms:
                vals = elapsed_by_platform.get(p['platform'], [])
                p['p50_seconds'] = _percentile(vals, 50)
                p['p95_seconds'] = _percentile(vals, 95)
                jobs_cnt = int(p.get('jobs') or 0)
                err_cnt = int(p.get('errors') or 0)
                p['error_rate_pct'] = round((100.0 * err_cnt) / jobs_cnt, 1) if jobs_cnt > 0 else 0.0
        return dict(totals=totals,users=users,errors=errors,platforms=platforms)

    def limited(self, operation, identity, maximum, seconds, amount=1):
        key = hashlib.sha256((operation + ':' + identity).encode()).hexdigest()
        now = time.time()
        window = max(1.0, float(seconds))
        with self.db(invalidate_cache=False) as db:
            db.execute('BEGIN IMMEDIATE')
            if now - self._last_limit_prune >= 30.0:
                db.execute(
                    'DELETE FROM auth_limits WHERE (expires > 0 AND expires <= ?) OR (expires <= 0 AND started < ?)',
                    (now, now - 7200),
                )
                self._last_limit_prune = now
            row = db.execute('SELECT * FROM auth_limits WHERE key=?', (key,)).fetchone()
            if row and now - row['started'] < window:
                if row['count'] + amount > maximum:
                    return True
                db.execute('UPDATE auth_limits SET count=count+? WHERE key=?', (amount, key))
            else:
                if amount > maximum:
                    return True
                db.execute(
                    'INSERT OR REPLACE INTO auth_limits(key, count, started, expires) VALUES (?,?,?,?)',
                    (key, amount, now, now + window),
                )
        return False

    def create(self, email, password, approved=False, ip='', code=None):
        email = email_address(email)
        validated_password = password_value(password)
        ip = (ip or '').strip()[:64]
        ip_bucket = client_ip_bucket(ip)
        if code is not None:
            # Verify the email OTP BEFORE revealing whether the email or IP already has accounts.
            self.verify_email_code(email, code, 'register', consume=True)
            approved = True
        else:
            with self.db() as db:
                if db.execute('SELECT 1 FROM members WHERE email=?', (email,)).fetchone():
                    raise ValueError('Bu e-posta ile zaten bir üyelik var. Giriş yap veya yöneticiye başvur.')
                if ip_bucket:
                    count = db.execute(
                        "SELECT COUNT(*) FROM members WHERE created_ip_bucket=? OR (created_ip_bucket='' AND created_ip=?)",
                        (ip_bucket, ip),
                    ).fetchone()[0]
                    if count >= 2:
                        raise ValueError('Bu IP adresinden en fazla 2 hesap oluşturulabilir.')
        hashed = generate_password_hash(validated_password, method='pbkdf2:sha256:1000000')
        member_id = secrets.token_hex(16)
        now = time.time()
        try:
            with self.db(invalidate_cache=False) as db:
                db.execute('BEGIN IMMEDIATE')
                if db.execute('SELECT 1 FROM members WHERE email=?', (email,)).fetchone():
                    raise ValueError('Bu e-posta ile zaten bir üyelik var. Giriş yap veya yöneticiye başvur.')
                if ip_bucket:
                    count = db.execute(
                        "SELECT COUNT(*) FROM members WHERE created_ip_bucket=? OR (created_ip_bucket='' AND created_ip=?)",
                        (ip_bucket, ip),
                    ).fetchone()[0]
                    if count >= 2:
                        raise ValueError('Bu IP adresinden en fazla 2 hesap oluşturulabilir.')
                db.execute(
                    'INSERT INTO members(id,email,password_hash,approved,video_access,created,created_ip,created_ip_bucket,email_verified) '
                    'VALUES (?,?,?,?,?,?,?,?,?)',
                    (member_id, email, hashed, int(approved), int(approved), now, ip, ip_bucket, int(approved)),
                )
                if ip:
                    db.execute(
                        'INSERT OR IGNORE INTO trusted_ips(member_id,ip,first_seen,last_seen) VALUES (?,?,?,?)',
                        (member_id, ip, now, now),
                    )
                db.execute('INSERT INTO membership_audit(member_id,action,created) VALUES (?,?,?)', (member_id, 'create', now))
        except sqlite3.IntegrityError:
            raise ValueError('Bu e-posta ile zaten bir üyelik var. Giriş yap veya yöneticiye başvur.')
        return member_id

    @staticmethod
    def code_scope(purpose, member_id=None):
        if purpose in ('change-email', 'delete-account', '2fa-setup', '2fa-disable', 'login-2fa', 'login-ip') and isinstance(member_id, str) and re.fullmatch(r'[a-f0-9]{32}', member_id):
            return purpose + ':' + member_id
        if purpose not in ('register', 'reset'):
            raise ValueError('Geçersiz doğrulama türü.')
        return purpose

    def create_email_code(self, email, purpose, member_id=None):
        purpose = self.code_scope(purpose, member_id)
        email = email_address(email)
        now = time.time()
        hourly_key = self.digest('email-code-hourly:' + email)
        expired = []
        try:
            with self.db(invalidate_cache=False) as db:
                db.execute('BEGIN IMMEDIATE')
                expired = self._reconcile_expired_bans(db, now)
                existing = db.execute('SELECT id,is_banned,ban_reason,ban_expires FROM members WHERE email=?', (email,)).fetchone()
                if purpose == 'register' and existing:
                    raise ValueError('Bu e-posta adresiyle zaten kayıtlı bir hesap var.')
                if purpose == 'reset' and not existing:
                    raise ValueError('Bu e-posta adresine ait bir hesap bulunamadı.')
                if purpose == 'reset' and existing and int(existing['is_banned'] or 0):
                    raise ValueError('Bu e-posta adresiyle şifre sıfırlama işlemi yapılamıyor.')
                if purpose.startswith('change-email:') and existing:
                    raise ValueError('Bu e-posta kullanılamıyor. Farklı bir adres dene.')
                recent_sql = (
                    'SELECT created FROM email_codes WHERE email=? AND purpose=? AND verified=0 ORDER BY created DESC LIMIT 1'
                    if purpose.startswith('login-ip:') else
                    'SELECT created FROM email_codes WHERE email=? AND purpose=? ORDER BY created DESC LIMIT 1'
                )
                recent = db.execute(recent_sql, (email, purpose)).fetchone()
                if recent and (now - recent['created']) < 60:
                    remaining = int(60 - (now - recent['created']))
                    raise ValueError(f'Yeni bir kod istemeden önce lütfen {remaining} saniye bekle.')
                hourly_count = db.execute('SELECT COUNT(*) FROM email_codes WHERE email=? AND created > ?',
                                          (email, now - 3600)).fetchone()[0]
                limit_row = db.execute('SELECT count, started FROM auth_limits WHERE key=?', (hourly_key,)).fetchone()
                tracked_hourly = int(limit_row['count'] or 0) if (limit_row and (now - float(limit_row['started'] or 0)) < 3600) else 0
                if max(hourly_count, tracked_hourly) >= 5:
                    raise ValueError('Bu e-posta için saatlik kod isteme sınırına ulaşıldı. Lütfen daha sonra tekrar dene.')
                code = f"{secrets.randbelow(900000) + 100000}"
                code_hash = _code_hash(email, code)
                code_id = secrets.token_hex(16)
                expires = now + 900
                db.execute('UPDATE email_codes SET verified=1 WHERE email=? AND purpose=? AND verified=0', (email, purpose))
                db.execute('INSERT INTO email_codes(id, email, code_hash, purpose, attempts, expires, created, verified) VALUES (?,?,?,?,?,?,?,?)',
                           (code_id, email, code_hash, purpose, 0, expires, now, 0))
                if limit_row and (now - float(limit_row['started'] or 0)) < 3600:
                    db.execute('UPDATE auth_limits SET count=count+1 WHERE key=?', (hourly_key,))
                else:
                    db.execute(
                        'INSERT OR REPLACE INTO auth_limits(key, count, started, expires) VALUES (?,?,?,?)',
                        (hourly_key, max(hourly_count, 0) + 1, now, now + 3600),
                    )
                db.execute('DELETE FROM email_codes WHERE email=? AND (expires < ? OR verified = 1)', (email, now))
                return code
        finally:
            for mid in expired:
                self._invalidate_member_caches(mid)

    def pending_email_code_wait(self, email, purpose, member_id=None):
        """Return remaining cooldown seconds if an unexpired, unverified code was created <60s ago."""
        scoped = self.code_scope(purpose, member_id)
        email = email_address(email)
        now = time.time()
        with self.db(invalidate_cache=False) as db:
            row = db.execute(
                'SELECT created, expires FROM email_codes '
                'WHERE email=? AND purpose=? AND verified=0 ORDER BY created DESC LIMIT 1',
                (email, scoped),
            ).fetchone()
        if not row or float(row['expires'] or 0) <= now:
            return 0
        elapsed = now - float(row['created'] or 0)
        if elapsed < 60:
            return max(1, int(60 - elapsed))
        return 0

    def rollback_email_code(self, email, purpose, member_id=None):
        """Remove the newest unverified email code if outbound SMTP delivery fails."""
        try:
            scoped = self.code_scope(purpose, member_id)
            clean_email = email_address(email)
        except ValueError:
            return
        hourly_key = self.digest('email-code-hourly:' + clean_email)
        with self.db(invalidate_cache=False) as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute(
                'SELECT id FROM email_codes WHERE email=? AND purpose=? AND verified=0 ORDER BY created DESC LIMIT 1',
                (clean_email, scoped),
            ).fetchone()
            if row:
                db.execute('DELETE FROM email_codes WHERE id=?', (row['id'],))
                lim = db.execute('SELECT count FROM auth_limits WHERE key=?', (hourly_key,)).fetchone()
                if lim:
                    if int(lim['count'] or 0) <= 1:
                        db.execute('DELETE FROM auth_limits WHERE key=?', (hourly_key,))
                    else:
                        db.execute('UPDATE auth_limits SET count=count-1 WHERE key=?', (hourly_key,))

    def verify_email_code(self, email, code, purpose, consume=True, member_id=None):
        purpose = self.code_scope(purpose, member_id)
        email = email_address(email)
        code = str(code or '').strip()
        if len(code) != 6 or not code.isdigit():
            raise ValueError('Doğrulama kodu 6 haneli bir sayı olmalıdır.')
        now = time.time()
        error = None
        with self.db(invalidate_cache=False) as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT * FROM email_codes WHERE email=? AND purpose=? AND verified=0 AND expires > ? ORDER BY created DESC LIMIT 1',
                             (email, purpose, now)).fetchone()
            if not row:
                raise ValueError('Geçersiz veya süresi dolmuş doğrulama kodu. Yeni bir kod iste.')
            if row['attempts'] >= 5:
                raise ValueError('Çok fazla hatalı deneme yapıldı. Lütfen yeni bir kod iste.')
            expected_hash = _code_hash(email, code)
            if hmac.compare_digest(row['code_hash'], expected_hash):
                if consume:
                    db.execute('UPDATE email_codes SET verified=1 WHERE email=? AND purpose=? AND verified=0', (email, purpose))
                return True
            else:
                new_attempts = row['attempts'] + 1
                db.execute('UPDATE email_codes SET attempts=? WHERE id=?', (new_attempts, row['id']))
                remaining = 5 - new_attempts
                error = ('Kod hatalı. 5 kez yanlış girildiği için iptal edildi. Yeni bir kod iste.'
                         if remaining <= 0 else f'Girdiğin kod hatalı. Kalan deneme hakkı: {remaining}')
        # Raise only after the failed-attempt update has committed.
        if error:
            raise ValueError(error)

    def reset_password(self, email, code, new_password):
        email = email_address(email)
        validated_password = password_value(new_password)
        self.verify_email_code(email, code, 'reset', consume=True)
        hashed = generate_password_hash(validated_password, method='pbkdf2:sha256:1000000')
        now = time.time()
        expired = []
        member_id = None
        try:
            with self.db(invalidate_cache=False) as db:
                db.execute('BEGIN IMMEDIATE')
                expired = self._reconcile_expired_bans(db, now)
                member = db.execute('SELECT id, is_banned FROM members WHERE email=?', (email,)).fetchone()
                if not member or int(member['is_banned'] or 0):
                    raise ValueError('Geçersiz veya süresi dolmuş doğrulama kodu. Yeni bir kod iste.')
                member_id = member['id']
                db.execute('UPDATE members SET password_hash=?,email_verified=1,has_password=1 WHERE id=?', (hashed, member_id))
                self._invalidate_pending_reset_and_codes(db, member_id, email, now)
                db.execute('DELETE FROM browser_sessions WHERE member_id=?', (member_id,))
                db.execute('DELETE FROM shortcut_keys WHERE member_id=?', (member_id,))
                db.execute('DELETE FROM twofa_challenges WHERE member_id=?', (member_id,))
                db.execute('INSERT INTO membership_audit(member_id, action, created) VALUES (?,?,?)', (member_id, 'reset-password-email', now))
        finally:
            for mid in expired:
                self._invalidate_member_caches(mid)
            if member_id:
                self._invalidate_member_caches(member_id)
        return True

    @staticmethod
    def _reset_token_hash(raw_token):
        return hashlib.sha256(('linkten-pw-reset-v1:' + str(raw_token)).encode('utf-8')).hexdigest()

    @staticmethod
    def _validate_reset_token_format(raw_token):
        if not isinstance(raw_token, str):
            return ''
        clean = raw_token.strip()
        if not (20 <= len(clean) <= 128) or not re.fullmatch(r'[A-Za-z0-9_-]+', clean):
            return ''
        return clean

    def create_password_reset_token(self, email, ttl_seconds=1800):
        """Create a single-use, time-limited password reset token (stored hashed in SQLite)."""
        email = email_address(email)
        now = time.time()
        hourly_key = self.digest('reset-link-hourly:' + email)
        expired = []
        try:
            with self.db(invalidate_cache=False) as db:
                db.execute('BEGIN IMMEDIATE')
                expired = self._reconcile_expired_bans(db, now)
                existing = db.execute('SELECT id, is_banned FROM members WHERE email=?', (email,)).fetchone()
                if not existing:
                    raise ValueError('Bu e-posta adresine ait bir hesap bulunamadı.')
                if int(existing['is_banned'] or 0):
                    raise ValueError('Bu e-posta adresiyle şifre sıfırlama işlemi yapılamıyor.')
                member_id = existing['id']
                recent = db.execute(
                    'SELECT created FROM password_reset_tokens WHERE member_id=? ORDER BY created DESC LIMIT 1',
                    (member_id,),
                ).fetchone()
                if recent and (now - float(recent['created'] or 0)) < 60:
                    remaining = max(1, int(60 - (now - float(recent['created'] or 0))))
                    raise ValueError(f'Yeni bir bağlantı istemeden önce lütfen {remaining} saniye bekle.')
                hourly_count = db.execute(
                    'SELECT COUNT(*) FROM password_reset_tokens WHERE email=? AND created > ?',
                    (email, now - 3600),
                ).fetchone()[0]
                limit_row = db.execute('SELECT count, started FROM auth_limits WHERE key=?', (hourly_key,)).fetchone()
                tracked_hourly = int(limit_row['count'] or 0) if (limit_row and (now - float(limit_row['started'] or 0)) < 3600) else 0
                if max(hourly_count, tracked_hourly) >= 5:
                    raise ValueError('Bu e-posta için saatlik şifre sıfırlama sınırına ulaşıldı. Lütfen daha sonra tekrar dene.')
                raw_token = secrets.token_urlsafe(32)
                token_hash = self._reset_token_hash(raw_token)
                token_id = secrets.token_hex(16)
                expires = now + max(300, int(ttl_seconds or 1800))
                db.execute('UPDATE password_reset_tokens SET used=1, used_at=? WHERE member_id=? AND used=0', (now, member_id))
                db.execute(
                    'INSERT INTO password_reset_tokens(id, member_id, email, token_hash, expires, created, used, used_at) '
                    'VALUES (?,?,?,?,?,?,0,0)',
                    (token_id, member_id, email, token_hash, expires, now),
                )
                if limit_row and (now - float(limit_row['started'] or 0)) < 3600:
                    db.execute('UPDATE auth_limits SET count=count+1 WHERE key=?', (hourly_key,))
                else:
                    db.execute(
                        'INSERT OR REPLACE INTO auth_limits(key, count, started, expires) VALUES (?,?,?,?)',
                        (hourly_key, max(hourly_count, 0) + 1, now, now + 3600),
                    )
                db.execute('DELETE FROM password_reset_tokens WHERE expires < ? AND created < ?', (now, now - 3600))
                return raw_token
        finally:
            for mid in expired:
                self._invalidate_member_caches(mid)

    def rollback_password_reset_token(self, email, raw_token=None):
        """Remove a newly issued password reset token if outbound SMTP delivery fails."""
        try:
            clean_email = email_address(email)
        except ValueError:
            return
        hourly_key = self.digest('reset-link-hourly:' + clean_email)
        token_hash = self._reset_token_hash(raw_token) if raw_token else None
        with self.db(invalidate_cache=False) as db:
            db.execute('BEGIN IMMEDIATE')
            if token_hash:
                row = db.execute(
                    'SELECT id FROM password_reset_tokens WHERE email=? AND token_hash=? AND used=0',
                    (clean_email, token_hash),
                ).fetchone()
            else:
                row = db.execute(
                    'SELECT id FROM password_reset_tokens WHERE email=? AND used=0 ORDER BY created DESC LIMIT 1',
                    (clean_email,),
                ).fetchone()
            if row:
                db.execute('DELETE FROM password_reset_tokens WHERE id=?', (row['id'],))
                lim = db.execute('SELECT count FROM auth_limits WHERE key=?', (hourly_key,)).fetchone()
                if lim:
                    if int(lim['count'] or 0) <= 1:
                        db.execute('DELETE FROM auth_limits WHERE key=?', (hourly_key,))
                    else:
                        db.execute('UPDATE auth_limits SET count=count-1 WHERE key=?', (hourly_key,))

    def _invalidate_pending_reset_and_codes(self, db, member_id, email, now):
        """Revoke all unused password reset tokens and pending email OTPs for a member inside an active write tx."""
        db.execute(
            'UPDATE password_reset_tokens SET used=1, used_at=? WHERE member_id=? AND used=0',
            (now, member_id),
        )
        if email:
            db.execute(
                "DELETE FROM email_codes WHERE LOWER(email)=LOWER(?) AND purpose IN ('reset', ?, ?, ?, ?, ?, ?)",
                (
                    email,
                    'change-email:' + member_id,
                    'delete-account:' + member_id,
                    '2fa-setup:' + member_id,
                    '2fa-disable:' + member_id,
                    'login-2fa:' + member_id,
                    'login-ip:' + member_id,
                ),
            )
        db.execute(
            'DELETE FROM email_codes WHERE purpose IN (?,?,?,?,?,?)',
            (
                'change-email:' + member_id,
                'delete-account:' + member_id,
                '2fa-setup:' + member_id,
                '2fa-disable:' + member_id,
                'login-2fa:' + member_id,
                'login-ip:' + member_id,
            ),
        )

    def _prune_excess_sessions_in_tx(self, db, member_id, *, max_sessions=MAX_SESSIONS_PER_MEMBER):
        db.execute(
            'DELETE FROM browser_sessions WHERE member_id=? AND token_hash NOT IN ('
            'SELECT token_hash FROM browser_sessions WHERE member_id=? '
            'ORDER BY COALESCE(last_seen, created) DESC, created DESC LIMIT ?)',
            (member_id, member_id, int(max_sessions)),
        )

    def _verify_active_session_in_tx(self, db, member_id, token, now):
        if not token:
            return False
        hit = db.execute(
            'SELECT 1 FROM browser_sessions WHERE member_id=? AND token_hash=? '
            'AND (expires IS NULL OR expires>?) AND COALESCE(last_seen, created)>?',
            (member_id, self.digest(token), now, now - SESSION_IDLE_TTL),
        ).fetchone()
        return hit is not None

    def _increment_limit_in_tx(self, db, operation, identity, limit, seconds, now):
        key = self.digest(operation + ':' + identity)
        row = db.execute('SELECT count, started, expires FROM auth_limits WHERE key=?', (key,)).fetchone()
        if not row or now - float(row['started'] or 0) >= seconds:
            db.execute(
                'INSERT OR REPLACE INTO auth_limits(key, count, started, expires) VALUES (?,1,?,?)',
                (key, now, now + seconds),
            )
            return False
        count = int(row['count'] or 0)
        if count >= limit:
            return True
        db.execute('UPDATE auth_limits SET count=? WHERE key=?', (count + 1, key))
        return False

    def verify_password_reset_token(self, raw_token):
        """Verify that a password reset token exists, matches current email, is unused, and has not expired (read-only)."""
        clean = self._validate_reset_token_format(raw_token)
        if not clean:
            raise ValueError('Şifre sıfırlama bağlantısı geçersiz veya süresi dolmuş. Yeni bir bağlantı iste.')
        token_hash = self._reset_token_hash(clean)
        now = time.time()
        with self.db(invalidate_cache=False) as db:
            row = db.execute(
                'SELECT t.member_id, t.email, t.expires, m.email AS cur_email, m.approved, m.video_access, m.is_banned '
                'FROM password_reset_tokens t '
                'JOIN members m ON m.id = t.member_id '
                'WHERE t.token_hash=? AND t.used=0 AND t.expires > ?',
                (token_hash, now),
            ).fetchone()
        if (
            not row
            or int(row['is_banned'] or 0)
            or not int(row['approved'] or 0)
            or not int(row['video_access'] or 0)
            or (row['email'] or '').strip().lower() != (row['cur_email'] or '').strip().lower()
        ):
            raise ValueError('Şifre sıfırlama bağlantısı geçersiz veya süresi dolmuş. Yeni bir bağlantı iste.')
        return {'member_id': row['member_id'], 'email': row['email'], 'expires': float(row['expires'])}

    def reset_password_with_token(self, raw_token, new_password):
        """Consume a valid password reset token, update the password, and revoke active sessions."""
        validated_password = password_value(new_password)
        clean = self._validate_reset_token_format(raw_token)
        if not clean:
            raise ValueError('Şifre sıfırlama bağlantısı geçersiz veya süresi dolmuş. Yeni bir bağlantı iste.')
        token_hash = self._reset_token_hash(clean)
        now = time.time()
        # Check token existence before running expensive PBKDF2 hashing.
        with self.db(invalidate_cache=False) as db:
            preview = db.execute(
                'SELECT t.id, t.member_id, t.email, m.email AS cur_email, m.approved, m.video_access, m.is_banned '
                'FROM password_reset_tokens t '
                'JOIN members m ON m.id = t.member_id '
                'WHERE t.token_hash=? AND t.used=0 AND t.expires > ?',
                (token_hash, now),
            ).fetchone()
        if (
            not preview
            or int(preview['is_banned'] or 0)
            or not int(preview['approved'] or 0)
            or not int(preview['video_access'] or 0)
            or (preview['email'] or '').strip().lower() != (preview['cur_email'] or '').strip().lower()
        ):
            raise ValueError('Şifre sıfırlama bağlantısı geçersiz veya süresi dolmuş. Yeni bir bağlantı iste.')
        hashed = generate_password_hash(validated_password, method='pbkdf2:sha256:1000000')
        expired = []
        member_id = None
        try:
            with self.db(invalidate_cache=False) as db:
                db.execute('BEGIN IMMEDIATE')
                expired = self._reconcile_expired_bans(db, now)
                row = db.execute(
                    'SELECT t.id, t.member_id, t.email, m.email AS cur_email, m.approved, m.video_access, m.is_banned '
                    'FROM password_reset_tokens t '
                    'JOIN members m ON m.id = t.member_id '
                    'WHERE t.token_hash=? AND t.used=0 AND t.expires > ?',
                    (token_hash, time.time()),
                ).fetchone()
                if (
                    not row
                    or int(row['is_banned'] or 0)
                    or not int(row['approved'] or 0)
                    or not int(row['video_access'] or 0)
                    or (row['email'] or '').strip().lower() != (row['cur_email'] or '').strip().lower()
                ):
                    raise ValueError('Şifre sıfırlama bağlantısı geçersiz veya süresi dolmuş. Yeni bir bağlantı iste.')
                cur = db.execute(
                    'UPDATE password_reset_tokens SET used=1, used_at=? WHERE id=? AND used=0',
                    (now, row['id']),
                )
                if cur.rowcount != 1:
                    raise ValueError('Şifre sıfırlama bağlantısı geçersiz veya süresi dolmuş. Yeni bir bağlantı iste.')
                member_id = row['member_id']
                self._invalidate_pending_reset_and_codes(db, member_id, row['email'], now)
                db.execute('UPDATE members SET password_hash=?,email_verified=1,has_password=1 WHERE id=?', (hashed, member_id))
                db.execute('DELETE FROM browser_sessions WHERE member_id=?', (member_id,))
                db.execute('DELETE FROM shortcut_keys WHERE member_id=?', (member_id,))
                db.execute('DELETE FROM twofa_challenges WHERE member_id=?', (member_id,))
                db.execute('INSERT INTO membership_audit(member_id, action, created) VALUES (?,?,?)', (member_id, 'reset-password-email', now))
        finally:
            for mid in expired:
                self._invalidate_member_caches(mid)
            if member_id:
                self._invalidate_member_caches(member_id)
        return member_id

    def _purge_member(self, db, member_id, email):
        """Delete a member and every row that can identify them while preserving anti-abuse rate limits."""
        db.execute('DELETE FROM members WHERE id=?', (member_id,))
        db.execute('DELETE FROM password_reset_tokens WHERE member_id=?', (member_id,))
        if email:
            db.execute('DELETE FROM email_codes WHERE email=?', (email,))
            db.execute('DELETE FROM password_reset_tokens WHERE email=?', (email,))
        db.execute('DELETE FROM email_codes WHERE purpose IN (?,?,?,?,?,?)', (
            'change-email:' + member_id,
            'delete-account:' + member_id,
            '2fa-setup:' + member_id,
            '2fa-disable:' + member_id,
            'login-2fa:' + member_id,
            'login-ip:' + member_id,
        ))
        db.execute('DELETE FROM twofa_challenges WHERE member_id=?', (member_id,))
        db.execute('DELETE FROM trusted_ips WHERE member_id=?', (member_id,))
        db.execute('DELETE FROM totp_recovery_codes WHERE member_id=?', (member_id,))
        db.execute('DELETE FROM membership_audit WHERE member_id=?', (member_id,))
        for operation, identity in (
            ('profile-update', member_id),
            ('preferences-update', member_id),
            ('avatar-update', member_id),
            ('shortcut-key', member_id),
            ('shortcut-mode', member_id),
            ('shortcut-poll', member_id),
            ('account-export', member_id),
            ('subscription-action', member_id),
            ('totp-setup', member_id),
            ('twofa-toggle', member_id),
            ('twofa-recovery', member_id),
            ('twofa-verify-member', member_id),
            ('twofa-verify-member-hr', member_id),
            ('twofa-alert-mail', member_id),
            ('twofa-resend-member', member_id),
            ('trusted-ip-revoke', member_id),
            ('security-prefs', member_id),
            ('security-password', member_id),
            ('security-lockdown', member_id),
            ('google-link', member_id),
            ('google-unlink', member_id),
            ('change-email-code', member_id),
            ('delete-account-code', member_id),
            ('twofa-disable-code', member_id),
        ):
            db.execute('DELETE FROM auth_limits WHERE key=?', (self.digest(operation + ':' + identity),))

    def has_oauth(self, member_id):
        with self.db() as db:
            row = db.execute('SELECT 1 FROM oauth_identities WHERE member_id=? LIMIT 1', (member_id,)).fetchone()
        return row is not None

    def verify_oauth_member(self, member_id, provider, subject):
        """Return True when the given OAuth identity belongs to member_id."""
        if not member_id or not isinstance(subject, str) or not subject:
            return False
        with self.db() as db:
            row = db.execute(
                'SELECT member_id FROM oauth_identities WHERE provider=? AND subject=?',
                (provider, subject),
            ).fetchone()
        return bool(row and row['member_id'] == member_id)

    def delete_self(self, member_id, password=None, *, code=None, oauth_verified=False, current_token=None):
        """Delete an account after verifying password, fresh Google login, or email code for OAuth accounts."""
        with self.db() as db:
            row = db.execute('SELECT id,email,password_hash,approved,video_access,is_banned FROM members WHERE id=?', (member_id,)).fetchone()
            has_oauth = db.execute('SELECT 1 FROM oauth_identities WHERE member_id=? LIMIT 1', (member_id,)).fetchone() is not None
        if not row or not row['approved'] or not row['video_access'] or int(row['is_banned'] or 0):
            raise ValueError('Hesap bulunamadı.')
        if oauth_verified:
            if not has_oauth:
                raise ValueError('Bu hesap Google ile bağlı değil.')
        elif code is not None and str(code).strip():
            self.verify_email_code(row['email'], code, 'delete-account', consume=True, member_id=member_id)
        else:
            if not isinstance(password, str) or not password or len(password) > 128:
                msg = 'Hesabı silmek için şifreni gir veya e-posta doğrulama kodu kullan.' if has_oauth else 'Şifre doğrulanamadı.'
                raise ValueError(msg)
            valid = check_password_hash(row['password_hash'], password)
            if not valid:
                raise ValueError('Şifren yanlış. Hesabı silmek için mevcut şifreni gir.')
        now = time.time()
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            current = db.execute('SELECT email,password_hash,approved,video_access,is_banned FROM members WHERE id=?', (member_id,)).fetchone()
            if (
                not current
                or not current['approved']
                or not current['video_access']
                or int(current['is_banned'] or 0)
                or not hmac.compare_digest(current['password_hash'], row['password_hash'])
            ):
                raise ValueError('Hesap bilgilerin değişti. Sayfayı yenileyip tekrar dene.')
            if current_token and not self._verify_active_session_in_tx(db, member_id, current_token, now):
                raise ValueError('Oturum bilgilerin değişti. Sayfayı yenileyip tekrar dene.')
            email = current['email']
            self._purge_member(db, member_id, email)
        self._invalidate_member_caches(member_id)
        return email

    def maintenance(self):
        """Drop short-lived security rows, expired/idle sessions, stale queues, and old audit records."""
        now = time.time()
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            db.execute(
                'DELETE FROM browser_sessions WHERE (expires IS NOT NULL AND expires < ?) OR COALESCE(last_seen, created) < ?',
                (now, now - SESSION_IDLE_TTL),
            )
            db.execute(
                'DELETE FROM auth_limits WHERE (expires > 0 AND expires <= ?) OR (expires <= 0 AND started < ?)',
                (now, now - 2 * 86400),
            )
            db.execute('DELETE FROM email_codes WHERE expires < ? OR created < ?', (now - 86400, now - 7 * 86400))
            db.execute('DELETE FROM password_reset_tokens WHERE expires < ? OR (used=1 AND created < ?)', (now - 3600, now - 3600))
            db.execute('DELETE FROM twofa_challenges WHERE expires <= ? OR consumed = 1', (now - 60,))
            db.execute("UPDATE job_metrics SET status='cancelled', error='expired_queue' WHERE status='queued' AND created < ?", (now - 7200,))
            db.execute('DELETE FROM membership_audit WHERE created < ?', (now - 365 * 86400,))
            db.execute('DELETE FROM subscription_events WHERE created < ?', (now - 365 * 86400,))

    def member_id(self, email):
        email = email_address(email)
        with self.db() as db:
            row = db.execute('SELECT id FROM members WHERE email=?', (email,)).fetchone()
        if not row:
            raise ValueError('Bu e-posta ile kayıtlı bir üyelik yok.')
        return row['id']

    def set_password(self, email, password, *, actor_id=''):
        """Administrative password reset. Revokes every existing session and shortcut key."""
        email = email_address(email)
        hashed = generate_password_hash(password_value(password), method='pbkdf2:sha256:1000000')
        detail = f'actor:{actor_id}' if actor_id else ''
        with self.db(invalidate_cache=False) as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT id FROM members WHERE email=?', (email,)).fetchone()
            if not row:
                raise ValueError('Bu e-posta ile kayıtlı bir üyelik yok.')
            member_id = row['id']
            now = time.time()
            db.execute('UPDATE members SET password_hash=?, has_password=1, email_verified=1 WHERE id=?', (hashed, member_id))
            self._invalidate_pending_reset_and_codes(db, member_id, email, now)
            db.execute('DELETE FROM browser_sessions WHERE member_id=?', (member_id,))
            db.execute('DELETE FROM shortcut_keys WHERE member_id=?', (member_id,))
            db.execute('DELETE FROM twofa_challenges WHERE member_id=?', (member_id,))
            db.execute('INSERT INTO membership_audit(member_id,action,detail,created) VALUES (?,?,?,?)',
                       (member_id, 'admin-reset-password', detail[:200], now))
        self._invalidate_member_caches(member_id)
        return member_id

    def clear_limit(self, operation, identity):
        with self.db(invalidate_cache=False) as db:
            db.execute('DELETE FROM auth_limits WHERE key=?', (self.digest(operation+':'+identity),))

    def authorized(self, member_id):
        now = time.time()
        with self._cache_lock:
            cached = self._member_cache.get(member_id)
            if cached is not None and cached[0] <= now < cached[0] + 5.0:
                return cached[1]
        with self.db(invalidate_cache=False) as db:
            ok = db.execute('SELECT 1 FROM members WHERE id=? AND approved=1 AND video_access=1 AND is_banned=0', (member_id,)).fetchone() is not None
        with self._cache_lock:
            self._cache_put(self._member_cache, member_id, (now, ok), now)
        return ok

    def twofa_state_material(self, member_id):
        """Return security-state fingerprint material for invalidating 2FA tokens on credential/lockdown events."""
        with self.db(invalidate_cache=False) as db:
            row = db.execute(
                'SELECT password_hash, email, approved, video_access, is_banned, two_factor_enabled FROM members WHERE id=?',
                (member_id,),
            ).fetchone()
            if not row:
                return None
            audit = db.execute(
                "SELECT COALESCE(MAX(id), 0), COALESCE(MAX(created), 0) FROM membership_audit "
                "WHERE member_id=? AND action IN ("
                "'security-lockdown','reset-password-email','admin-reset-password',"
                "'profile-password','profile-email','password-set','admin-revoke-sessions','revoke','ban','totp-enable','totp-disable')",
                (member_id,),
            ).fetchone()
        return (
            f"{row['password_hash']}|{row['email']}|"
            f"{int(row['approved'] or 0)}|{int(row['video_access'] or 0)}|{int(row['is_banned'] or 0)}|"
            f"{int(row['two_factor_enabled'] or 0)}|{audit[0]}|{audit[1]}"
        )

    def create_2fa_challenge(
        self,
        member_id,
        email,
        remember,
        *,
        ip='',
        need_email=False,
        need_totp=False,
        oauth_google_sub='',
        ttl=900,
    ):
        """Persist a single-use server-side 2FA challenge record and return (jti, exp)."""
        jti = secrets.token_hex(16)
        now = time.time()
        exp = int(now) + int(ttl)
        clean_ip = str(ip or '').strip()[:64]
        clean_sub = str(oauth_google_sub or '')[:255]
        with self.db(invalidate_cache=False) as db:
            db.execute('BEGIN IMMEDIATE')
            db.execute('DELETE FROM twofa_challenges WHERE expires <= ? OR consumed = 1', (now - 60,))
            db.execute(
                'INSERT INTO twofa_challenges('
                'jti, member_id, email, remember, ip, need_email, need_totp, '
                'pending_oauth_subject, pending_oauth_link, expires, created, consumed, attempts'
                ') VALUES (?,?,?,?,?,?,?,?,?,?,?,0,0)',
                (
                    jti, member_id, email, int(bool(remember)), clean_ip,
                    int(bool(need_email)), int(bool(need_totp)),
                    clean_sub, int(bool(clean_sub)), float(exp), now,
                ),
            )
        return jti, exp

    def inspect_2fa_challenge(self, jti, member_id):
        """Validate that a server-side 2FA challenge exists, is unconsumed, and return live TOTP state."""
        if not isinstance(jti, str) or not re.fullmatch(r'[a-f0-9]{32}', jti):
            raise ValueError('Doğrulama oturumu geçersiz veya süresi doldu. Lütfen yeniden giriş yap.')
        if not isinstance(member_id, str) or not re.fullmatch(r'[a-f0-9]{32}', member_id):
            raise ValueError('Doğrulama oturumu geçersiz veya süresi doldu. Lütfen yeniden giriş yap.')
        now = time.time()
        with self.db(invalidate_cache=False) as db:
            ch = db.execute(
                'SELECT * FROM twofa_challenges WHERE jti=? AND member_id=?',
                (jti, member_id),
            ).fetchone()
            if not ch or int(ch['consumed'] or 0) or int(ch['attempts'] or 0) >= 5 or float(ch['expires'] or 0) <= now:
                raise ValueError('Doğrulama oturumu geçersiz veya süresi doldu. Lütfen yeniden giriş yap.')
            member = db.execute(
                'SELECT approved, video_access, is_banned, ban_reason, ban_expires, two_factor_enabled, totp_secret '
                'FROM members WHERE id=?',
                (member_id,),
            ).fetchone()
        if not member:
            raise ValueError('Doğrulama oturumu geçersiz veya süresi doldu. Lütfen yeniden giriş yap.')
        if int(member['is_banned'] or 0):
            raise PermissionError(_ban_error_message(member['ban_reason'], member['ban_expires'], now=now))
        if not member['approved'] or not member['video_access']:
            raise PermissionError('Video paneline erişimin kapalı. Yöneticiye başvur.')
        live_totp = bool(int(member['two_factor_enabled'] or 0) and (member['totp_secret'] or ''))
        return dict(
            jti=ch['jti'],
            member_id=ch['member_id'],
            email=ch['email'],
            remember=bool(ch['remember']),
            ip=ch['ip'] or '',
            need_email=bool(ch['need_email']),
            need_totp=bool(ch['need_totp']) or live_totp,
            oauth_google_sub=ch['pending_oauth_subject'] or '',
            attempts=int(ch['attempts'] or 0),
        )

    def record_2fa_challenge_failure(self, jti, member_id, max_attempts=5):
        """Atomically increment failed attempt count on a 2FA challenge and consume it once max_attempts is reached."""
        if not isinstance(jti, str) or not re.fullmatch(r'[a-f0-9]{32}', jti):
            return max_attempts
        if not isinstance(member_id, str) or not re.fullmatch(r'[a-f0-9]{32}', member_id):
            return max_attempts
        now = time.time()
        with self.db(invalidate_cache=False) as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute(
                'SELECT attempts, consumed FROM twofa_challenges WHERE jti=? AND member_id=?',
                (jti, member_id),
            ).fetchone()
            if not row or int(row['consumed'] or 0):
                return max_attempts
            new_attempts = int(row['attempts'] or 0) + 1
            should_consume = 1 if new_attempts >= max_attempts else 0
            db.execute(
                'UPDATE twofa_challenges SET attempts=?, consumed=CASE WHEN ? THEN 1 ELSE consumed END '
                'WHERE jti=? AND member_id=?',
                (new_attempts, should_consume, jti, member_id),
            )
            if should_consume:
                db.execute(
                    'INSERT INTO membership_audit(member_id,action,created,detail) VALUES (?,?,?,?)',
                    (member_id, 'twofa-challenge-locked', now, f'jti:{jti[:8]}'),
                )
            return new_attempts

    def reserve_2fa_challenge_attempt(self, jti, member_id, max_attempts=5):
        """Atomically reserve one verification attempt slot before checking OTP/TOTP to stop concurrent brute-force races."""
        if not isinstance(jti, str) or not re.fullmatch(r'[a-f0-9]{32}', jti):
            raise ValueError('Doğrulama oturumu geçersiz veya süresi doldu. Lütfen yeniden giriş yap.')
        if not isinstance(member_id, str) or not re.fullmatch(r'[a-f0-9]{32}', member_id):
            raise ValueError('Doğrulama oturumu geçersiz veya süresi doldu. Lütfen yeniden giriş yap.')
        now = time.time()
        with self.db(invalidate_cache=False) as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute(
                'SELECT attempts, consumed, expires FROM twofa_challenges WHERE jti=? AND member_id=?',
                (jti, member_id),
            ).fetchone()
            if not row or int(row['consumed'] or 0) or float(row['expires'] or 0) <= now:
                raise ValueError('Doğrulama oturumu geçersiz veya süresi doldu. Lütfen yeniden giriş yap.')
            cur_attempts = int(row['attempts'] or 0)
            if cur_attempts >= max_attempts:
                db.execute('UPDATE twofa_challenges SET consumed=1 WHERE jti=? AND member_id=?', (jti, member_id))
                raise ValueError('Çok fazla hatalı doğrulama denemesi yapıldı. Güvenlik için yeniden giriş yap.')
            new_attempts = cur_attempts + 1
            db.execute(
                'UPDATE twofa_challenges SET attempts=? WHERE jti=? AND member_id=?',
                (new_attempts, jti, member_id),
            )
            return new_attempts

    def lock_2fa_challenge_if_exhausted(self, jti, member_id, max_attempts=5):
        """Consume a 2FA challenge if its reserved attempts reached max_attempts on failure."""
        if not isinstance(jti, str) or not re.fullmatch(r'[a-f0-9]{32}', jti):
            return max_attempts
        if not isinstance(member_id, str) or not re.fullmatch(r'[a-f0-9]{32}', member_id):
            return max_attempts
        now = time.time()
        with self.db(invalidate_cache=False) as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute(
                'SELECT attempts, consumed FROM twofa_challenges WHERE jti=? AND member_id=?',
                (jti, member_id),
            ).fetchone()
            if not row:
                return max_attempts
            attempts = int(row['attempts'] or 0)
            if attempts >= max_attempts and not int(row['consumed'] or 0):
                db.execute('UPDATE twofa_challenges SET consumed=1 WHERE jti=? AND member_id=?', (jti, member_id))
                db.execute(
                    'INSERT INTO membership_audit(member_id,action,created,detail) VALUES (?,?,?,?)',
                    (member_id, 'twofa-challenge-locked', now, f'jti:{jti[:8]}'),
                )
            return attempts

    def consume_2fa_challenge(self, jti, member_id):
        """Atomically consume a single-use 2FA challenge record."""
        if not isinstance(jti, str) or not re.fullmatch(r'[a-f0-9]{32}', jti):
            raise ValueError('Doğrulama oturumu geçersiz veya süresi doldu. Lütfen yeniden giriş yap.')
        now = time.time()
        with self.db(invalidate_cache=False) as db:
            db.execute('BEGIN IMMEDIATE')
            cur = db.execute(
                'UPDATE twofa_challenges SET consumed=1 WHERE jti=? AND member_id=? AND consumed=0 AND attempts<=5 AND expires>?',
                (jti, member_id, now),
            )
            if cur.rowcount != 1:
                raise ValueError('Doğrulama oturumu geçersiz veya daha önce kullanıldı. Lütfen yeniden giriş yap.')

    def is_vip(self, member_id):
        return bool(self.entitlements(member_id).get('is_plus'))

    def subscription(self, member_id, *, now=None):
        """Return reconciled normalized subscription details for a member."""
        ts = time.time() if now is None else float(now)
        with self.db(invalidate_cache=False) as db:
            member = db.execute(
                'SELECT id, approved, video_access, is_banned, is_vip FROM members WHERE id=?',
                (member_id,),
            ).fetchone()
            if not member:
                raise ValueError('Hesap bulunamadı. Yeniden giriş yap.')
            row = db.execute('SELECT * FROM subscriptions WHERE member_id=?', (member_id,)).fetchone()
        if self._needs_sub_reconcile(row, ts):
            self._reconcile_subscription_if_due(member_id, ts)
            with self.db(invalidate_cache=False) as db:
                row = db.execute('SELECT * FROM subscriptions WHERE member_id=?', (member_id,)).fetchone()
        sub = subscriptions.format_subscription(row, now=ts)
        if not member['approved'] or not member['video_access'] or int(member['is_banned'] or 0):
            sub = subscriptions.format_subscription(None, now=ts)
        return sub

    def entitlements(self, member_id, *, now=None):
        """Return cached quota and feature entitlements for a member."""
        ts = time.time() if now is None else float(now)
        use_cache = now is None
        if use_cache:
            with self._cache_lock:
                cached = self._entitlements_cache.get(member_id)
                if cached is not None and cached[0] <= ts < cached[0] + 5.0:
                    return dict(cached[1])
        with self.db(invalidate_cache=False) as db:
            member = db.execute(
                'SELECT approved, video_access, is_banned, is_vip FROM members WHERE id=?',
                (member_id,),
            ).fetchone()
            row = db.execute('SELECT * FROM subscriptions WHERE member_id=?', (member_id,)).fetchone() if member else None
        if member and member['approved'] and member['video_access'] and not int(member['is_banned'] or 0) and self._needs_sub_reconcile(row, ts):
            self._reconcile_subscription_if_due(member_id, ts)
            with self.db(invalidate_cache=False) as db:
                member = db.execute(
                    'SELECT approved, video_access, is_banned, is_vip FROM members WHERE id=?',
                    (member_id,),
                ).fetchone()
                row = db.execute('SELECT * FROM subscriptions WHERE member_id=?', (member_id,)).fetchone() if member else None
        if not member or not member['approved'] or not member['video_access'] or int(member['is_banned'] or 0):
            ent = subscriptions.get_entitlements(None)
        else:
            if row:
                sub = subscriptions.format_subscription(row, now=ts)
            elif int(member['is_vip'] or 0):
                sub = {'is_plus': True, 'is_admin_grant': True}
            else:
                sub = None
            ent = subscriptions.get_entitlements(sub)
        if use_cache:
            with self._cache_lock:
                self._cache_put(self._entitlements_cache, member_id, (ts, ent), ts)
        return dict(ent)

    def reconcile_due_subscriptions(self, *, now=None):
        """Process all monthly subscriptions whose period has elapsed."""
        ts = time.time() if now is None else float(now)
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            return subscriptions.reconcile_due(db, now=ts)

    def activate_plus(self, member_id, *, now=None):
        ts = time.time() if now is None else float(now)
        with self.db(member_id=member_id) as db:
            db.execute('BEGIN IMMEDIATE')
            member = db.execute('SELECT approved, video_access, is_banned FROM members WHERE id=?', (member_id,)).fetchone()
            if not member or not member['approved'] or not member['video_access'] or int(member['is_banned'] or 0):
                raise PermissionError('Hesabın aktif değil.')
            return subscriptions.activate_plus(db, member_id, now=ts)

    def cancel_plus(self, member_id, *, now=None):
        ts = time.time() if now is None else float(now)
        with self.db(member_id=member_id) as db:
            db.execute('BEGIN IMMEDIATE')
            member = db.execute('SELECT approved, video_access, is_banned FROM members WHERE id=?', (member_id,)).fetchone()
            if not member or not member['approved'] or not member['video_access'] or int(member['is_banned'] or 0):
                raise PermissionError('Hesabın aktif değil.')
            return subscriptions.cancel_plus(db, member_id, now=ts)

    def resume_plus(self, member_id, *, now=None):
        ts = time.time() if now is None else float(now)
        with self.db(member_id=member_id) as db:
            db.execute('BEGIN IMMEDIATE')
            member = db.execute('SELECT approved, video_access, is_banned FROM members WHERE id=?', (member_id,)).fetchone()
            if not member or not member['approved'] or not member['video_access'] or int(member['is_banned'] or 0):
                raise PermissionError('Hesabın aktif değil.')
            return subscriptions.resume_plus(db, member_id, now=ts)

    def subscription_events(self, member_id, limit=15):
        with self.db(invalidate_cache=False) as db:
            return subscriptions.list_events(db, member_id, limit=limit)

    def hourly_budget_used(self, operation, identity, seconds=3600):
        now = time.time()
        key = self.digest(operation + ':' + identity)
        with self.db(invalidate_cache=False) as db:
            row = db.execute('SELECT count, started FROM auth_limits WHERE key=?', (key,)).fetchone()
        if not row or now - float(row['started'] or 0) >= seconds:
            return 0
        return max(0, int(row['count'] or 0))

    def exists(self, member_id):
        with self.db() as db:
            return db.execute('SELECT 1 FROM members WHERE id=?', (member_id,)).fetchone() is not None

    def _reconcile_expired_bans(self, db, now=None):
        cur = time.time() if now is None else float(now)
        expired = db.execute(
            'SELECT id FROM members WHERE is_banned=1 AND ban_expires>0 AND ban_expires<=?', (cur,),
        ).fetchall()
        if not expired:
            return []
        db.execute(
            "UPDATE members SET is_banned=0,ban_reason='',banned_at=0,ban_expires=0,video_access=pre_ban_video_access "
            'WHERE is_banned=1 AND ban_expires>0 AND ban_expires<=?', (cur,),
        )
        for r in expired:
            db.execute(
                'INSERT INTO membership_audit(member_id,action,created) VALUES (?,?,?)',
                (r['id'], 'ban-expired', cur),
            )
        return [r['id'] for r in expired]

    def _record_trusted_ip_in_tx(self, db, member_id, ip, now):
        clean_ip = (ip or '').strip()
        if not clean_ip:
            return
        db.execute(
            'INSERT INTO trusted_ips(member_id, ip, first_seen, last_seen) VALUES (?,?,?,?) '
            'ON CONFLICT(member_id, ip) DO UPDATE SET last_seen=excluded.last_seen',
            (member_id, clean_ip, now, now),
        )
        db.execute(
            'DELETE FROM trusted_ips WHERE member_id=? AND ip NOT IN ('
            'SELECT ip FROM trusted_ips WHERE member_id=? ORDER BY last_seen DESC LIMIT 25)',
            (member_id, member_id),
        )

    def _check_or_seed_trusted_ip(self, db, member_id, ip, created_ip='', now=None):
        clean_ip = (ip or '').strip()
        if not clean_ip:
            return False
        cur_now = time.time() if now is None else float(now)
        hit = db.execute(
            'SELECT 1 FROM trusted_ips WHERE member_id=? AND ip=?',
            (member_id, clean_ip),
        ).fetchone()
        if hit:
            db.execute(
                'UPDATE trusted_ips SET last_seen=? WHERE member_id=? AND ip=?',
                (cur_now, member_id, clean_ip),
            )
            return True
        return False

    def trust_ip(self, member_id, ip):
        """Record an IP address as trusted for member_id after verification."""
        clean_ip = (ip or '').strip()
        if not clean_ip:
            return
        now = time.time()
        with self.db(member_id=member_id) as db:
            db.execute('BEGIN IMMEDIATE')
            self._record_trusted_ip_in_tx(db, member_id, clean_ip, now)

    def is_ip_trusted(self, member_id, ip):
        clean_ip = (ip or '').strip()
        if not clean_ip:
            return False
        with self.db(invalidate_cache=False) as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT created_ip FROM members WHERE id=?', (member_id,)).fetchone()
            if not row:
                return False
            return self._check_or_seed_trusted_ip(db, member_id, clean_ip, row['created_ip'])

    def issue_session(
        self,
        member_id,
        remember=True,
        device='',
        trust_ip_addr='',
        ip='',
        client_type='web',
        oauth_google_sub='',
        challenge_jti='',
    ):
        """Issue a new browser session for an already-authorized member without re-hashing."""
        if oauth_google_sub and (not isinstance(oauth_google_sub, str) or len(oauth_google_sub) > 255):
            raise ValueError('Geçersiz Google kullanıcı kimliği.')
        if challenge_jti and (not isinstance(challenge_jti, str) or not re.fullmatch(r'[a-f0-9]{32}', challenge_jti)):
            raise ValueError('Doğrulama oturumu geçersiz veya süresi doldu. Lütfen yeniden giriş yap.')
        fallback_hash = None
        if oauth_google_sub:
            with self.db(invalidate_cache=False) as db:
                pre_row = db.execute('SELECT email_verified FROM members WHERE id=?', (member_id,)).fetchone()
            if pre_row and not pre_row['email_verified']:
                fallback_hash = generate_password_hash(secrets.token_urlsafe(32), method='pbkdf2:sha256:1000000')
        token = secrets.token_urlsafe(32)
        now = time.time()
        clean_ip = (trust_ip_addr or ip or '').strip()[:64]
        clean_client = client_type if client_type in ('web', 'desktop', 'extension', 'shortcut') else 'web'
        linked_now = False
        expired = []
        try:
            with self.db(invalidate_cache=False) as db:
                db.execute('BEGIN IMMEDIATE')
                expired = self._reconcile_expired_bans(db, now)
                if challenge_jti:
                    cur = db.execute(
                        'UPDATE twofa_challenges SET consumed=1 WHERE jti=? AND member_id=? AND consumed=0 AND attempts<=5 AND expires>?',
                        (challenge_jti, member_id, now),
                    )
                    if cur.rowcount != 1:
                        raise ValueError('Doğrulama oturumu geçersiz veya daha önce kullanıldı. Lütfen yeniden giriş yap.')
                current = db.execute(
                    'SELECT email,email_verified,approved,video_access,is_banned,ban_reason,ban_expires FROM members WHERE id=?',
                    (member_id,),
                ).fetchone()
                if not current:
                    raise PermissionError('Video paneline erişimin kapalı. Yöneticiye başvur.')
                if int(current['is_banned'] or 0):
                    raise PermissionError(_ban_error_message(current['ban_reason'], current['ban_expires'], now=now))
                if not current['approved'] or not current['video_access']:
                    raise PermissionError('Video paneline erişimin kapalı. Yöneticiye başvur.')
                if oauth_google_sub:
                    existing_sub = db.execute(
                        "SELECT member_id FROM oauth_identities WHERE provider='google' AND subject=?",
                        (oauth_google_sub,),
                    ).fetchone()
                    if existing_sub and existing_sub['member_id'] != member_id:
                        raise PermissionError('Bu Google hesabı başka bir Linkten hesabına zaten bağlı.')
                    if existing_sub is None:
                        if db.execute(
                            "SELECT 1 FROM oauth_identities WHERE provider='google' AND member_id=?",
                            (member_id,),
                        ).fetchone():
                            raise PermissionError('Bu hesap farklı bir Google kimliğine bağlı. Mevcut giriş yöntemini kullan.')
                        if not current['email_verified'] and fallback_hash is None:
                            fallback_hash = generate_password_hash(secrets.token_urlsafe(32), method='pbkdf2:sha256:1000000')
                        db.execute('DELETE FROM browser_sessions WHERE member_id=?', (member_id,))
                        db.execute('DELETE FROM shortcut_keys WHERE member_id=?', (member_id,))
                        if not current['email_verified']:
                            db.execute(
                                'UPDATE members SET password_hash=?,email_verified=1,has_password=0 WHERE id=?',
                                (fallback_hash, member_id),
                            )
                        db.execute(
                            "INSERT INTO oauth_identities(provider,subject,member_id) VALUES ('google',?,?)",
                            (oauth_google_sub, member_id),
                        )
                        db.execute(
                            'INSERT INTO membership_audit(member_id,action,created,detail) VALUES (?,?,?,?)',
                            (member_id, 'oauth-link', now, str(current['email'] or '')[:120]),
                        )
                        linked_now = True
                if (trust_ip_addr or '').strip():
                    self._record_trusted_ip_in_tx(db, member_id, trust_ip_addr, now)
                db.execute('DELETE FROM browser_sessions WHERE expires IS NOT NULL AND expires < ?', (now,))
                sess_expires = (now + REMEMBER_SESSION_TTL) if remember else (now + 43200)
                db.execute(
                    'INSERT INTO browser_sessions(token_hash,member_id,remember,expires,created,device,last_seen,ip,client_type) '
                    'VALUES (?,?,?,?,?,?,?,?,?)',
                    (self.digest(token), member_id, int(remember), sess_expires, now, (device or '')[:250], now, clean_ip, clean_client),
                )
                self._prune_excess_sessions_in_tx(db, member_id)
                db.execute('UPDATE members SET last_login=? WHERE id=?', (now, member_id))
        finally:
            for mid in expired:
                self._invalidate_member_caches(mid)
            if linked_now:
                self._invalidate_member_caches(member_id)
        return token

    def login(self, email, password, remember, device='', ip='', defer_2fa=False, client_type='web'):
        email = email_address(email)
        if not isinstance(password, str) or len(password) > 128:
            raise ValueError('E-posta veya şifre yanlış.')
        with self.db(invalidate_cache=False) as db:
            row = db.execute('SELECT * FROM members WHERE email=?', (email,)).fetchone()
        valid = check_password_hash(row['password_hash'] if row else self.dummy, password)
        if not row or not valid:
            raise ValueError('E-posta veya şifre yanlış.')
        now = time.time()
        exp = float(row['ban_expires'] or 0)
        if int(row['is_banned'] or 0) and (exp <= 0 or exp > now):
            raise PermissionError(_ban_error_message(row['ban_reason'], exp, now=now))
        token = secrets.token_urlsafe(32)
        clean_ip = (ip or '').strip()[:64]
        clean_client = client_type if client_type in ('web', 'desktop', 'extension', 'shortcut') else 'web'
        expired = []
        try:
            with self.db(invalidate_cache=False) as db:
                # Recheck authorization inside the write transaction: approval or ban may have changed or expired.
                db.execute('BEGIN IMMEDIATE')
                expired = self._reconcile_expired_bans(db, now)
                current = db.execute(
                    'SELECT approved,video_access,is_banned,ban_reason,ban_expires,two_factor_enabled,totp_secret,created_ip '
                    'FROM members WHERE id=?',
                    (row['id'],),
                ).fetchone()
                if current and int(current['is_banned'] or 0):
                    raise PermissionError(_ban_error_message(current['ban_reason'], current['ban_expires'], now=now))
                if not current or not current['approved']:
                    raise PermissionError('Üyeliğin yönetici onayı bekliyor. Onaydan sonra giriş yapabilirsin.')
                if not current['video_access']:
                    raise PermissionError('Video paneline erişimin kapalı. Yöneticiye başvur.')
                if defer_2fa:
                    need_email = not self._check_or_seed_trusted_ip(db, row['id'], clean_ip, current['created_ip'], now)
                    need_totp = bool(int(current['two_factor_enabled'] or 0) and (current['totp_secret'] or ''))
                    if need_email or need_totp:
                        return dict(
                            requires_2fa=True,
                            member_id=row['id'],
                            email=row['email'],
                            remember=bool(remember),
                            need_email=need_email,
                            need_totp=need_totp,
                            ip=clean_ip,
                        )
                elif clean_ip:
                    self._record_trusted_ip_in_tx(db, row['id'], clean_ip, now)
                db.execute('DELETE FROM browser_sessions WHERE expires IS NOT NULL AND expires < ?', (now,))
                sess_expires = (now + REMEMBER_SESSION_TTL) if remember else (now + 43200)
                db.execute(
                    'INSERT INTO browser_sessions(token_hash,member_id,remember,expires,created,device,last_seen,ip,client_type) '
                    'VALUES (?,?,?,?,?,?,?,?,?)',
                    (self.digest(token), row['id'], int(remember), sess_expires, now, device[:250], now, clean_ip, clean_client),
                )
                self._prune_excess_sessions_in_tx(db, row['id'])
                db.execute('UPDATE members SET last_login=? WHERE id=?', (now, row['id']))
        finally:
            for mid in expired:
                self._invalidate_member_caches(mid)
        return token

    def login_oauth(self, email, subject, display_name='', remember=True, device='', ip='', defer_2fa=False, client_type='web'):
        email = email_address(email)
        if not isinstance(subject, str) or not subject or len(subject) > 255:
            raise ValueError('Geçersiz Google kullanıcı kimliği.')
        # Only compute a 1M-round PBKDF2 placeholder hash outside the write lock when needed.
        with self.db(invalidate_cache=False) as db:
            pre_row = db.execute(
                'SELECT m.email_verified FROM members m JOIN oauth_identities o ON o.member_id=m.id '
                "WHERE o.provider='google' AND o.subject=?",
                (subject,),
            ).fetchone()
        fallback_hash = (
            None if (pre_row and pre_row['email_verified'])
            else generate_password_hash(secrets.token_urlsafe(32), method='pbkdf2:sha256:1000000')
        )
        now = time.time()
        clean_ip = (ip or '').strip()[:64]
        clean_client = client_type if client_type in ('web', 'desktop', 'extension', 'shortcut') else 'web'
        expired = []
        row = None
        linked = False
        newly_created = False
        deferred_challenge = None
        token = None
        try:
            with self.db(invalidate_cache=False) as db:
                db.execute('BEGIN IMMEDIATE')
                expired = self._reconcile_expired_bans(db, now)
                row = db.execute('SELECT m.* FROM members m JOIN oauth_identities o ON o.member_id=m.id '
                                 "WHERE o.provider='google' AND o.subject=?", (subject,)).fetchone()
                linked = row is not None
                if not linked:
                    row = db.execute('SELECT * FROM members WHERE email=?', (email,)).fetchone()
                    if row and db.execute("SELECT 1 FROM oauth_identities WHERE provider='google' AND member_id=?",
                                          (row['id'],)).fetchone():
                        raise PermissionError('Bu hesap farklı bir Google kimliğine bağlı. Mevcut giriş yöntemini kullan.')
                if not row:
                    newly_created = True
                    if fallback_hash is None:
                        fallback_hash = generate_password_hash(secrets.token_urlsafe(32), method='pbkdf2:sha256:1000000')
                    ip_bucket = client_ip_bucket(clean_ip)
                    if ip_bucket:
                        if self._increment_limit_in_tx(db, 'register', ip_bucket, 5, 3600, now):
                            raise ValueError('Çok fazla kayıt isteği. Daha sonra tekrar dene.')
                        count = db.execute(
                            "SELECT COUNT(*) FROM members WHERE created_ip_bucket=? OR (created_ip_bucket='' AND created_ip=?)",
                            (ip_bucket, clean_ip),
                        ).fetchone()[0]
                        if count >= 2:
                            raise ValueError('Bu IP adresinden en fazla 2 hesap oluşturulabilir.')
                    if self._increment_limit_in_tx(db, 'oauth-create-sub', subject, 3, 86400, now):
                        raise ValueError('Bu Google hesabıyla çok sık yeni üyelik oluşturuldu. Lütfen daha sonra tekrar dene.')
                    if self._increment_limit_in_tx(db, 'oauth-create-email', email, 3, 86400, now):
                        raise ValueError('Bu e-posta adresiyle çok sık yeni üyelik oluşturuldu. Lütfen daha sonra tekrar dene.')
                    member_id = secrets.token_hex(16)
                    name = (display_name or '').strip()[:80]
                    db.execute(
                        'INSERT INTO members(id,email,password_hash,approved,video_access,created,created_ip,created_ip_bucket,display_name,email_verified,has_password) '
                        'VALUES (?,?,?,?,?,?,?,?,?,?,?)',
                        (member_id, email, fallback_hash, 1, 1, now, clean_ip, ip_bucket, name, 1, 0),
                    )
                    if clean_ip:
                        db.execute(
                            'INSERT OR IGNORE INTO trusted_ips(member_id,ip,first_seen,last_seen) VALUES (?,?,?,?)',
                            (member_id, clean_ip, now, now),
                        )
                    db.execute('INSERT INTO membership_audit(member_id,action,created) VALUES (?,?,?)', (member_id, 'create_oauth', now))
                    row = db.execute('SELECT * FROM members WHERE id=?', (member_id,)).fetchone()
                if int(row['is_banned'] or 0):
                    raise PermissionError(_ban_error_message(row['ban_reason'], row['ban_expires'], now=now))
                if not row['approved']:
                    raise PermissionError('Üyeliğin yönetici onayı bekliyor. Onaydan sonra giriş yapabilirsin.')
                if not row['video_access']:
                    raise PermissionError('Video paneline erişimin kapalı. Yöneticiye başvur.')
                if defer_2fa:
                    need_email = False if newly_created else (not self._check_or_seed_trusted_ip(db, row['id'], clean_ip, row['created_ip'], now))
                    need_totp = bool(int(row['two_factor_enabled'] or 0) and (row['totp_secret'] or ''))
                    if need_email or need_totp:
                        deferred_challenge = dict(
                            requires_2fa=True,
                            member_id=row['id'],
                            email=row['email'],
                            remember=bool(remember),
                            need_email=need_email,
                            need_totp=need_totp,
                            ip=clean_ip,
                        )
                        if not linked:
                            deferred_challenge['oauth_google_sub'] = subject
                if deferred_challenge is None:
                    if not linked:
                        if not row['email_verified'] and fallback_hash is None:
                            fallback_hash = generate_password_hash(secrets.token_urlsafe(32), method='pbkdf2:sha256:1000000')
                        # First verified Google login revokes sessions established before
                        # the link. Legacy unverified address changes must also lose the
                        # previous owner's password and shortcut keys.
                        db.execute('DELETE FROM browser_sessions WHERE member_id=?', (row['id'],))
                        db.execute('DELETE FROM shortcut_keys WHERE member_id=?', (row['id'],))
                        if not row['email_verified']:
                            db.execute('UPDATE members SET password_hash=?,email_verified=1,has_password=0 WHERE id=?', (fallback_hash, row['id']))
                        db.execute('INSERT INTO oauth_identities(provider,subject,member_id) VALUES (?,?,?)',
                                   ('google', subject, row['id']))
                    if not defer_2fa and clean_ip:
                        self._record_trusted_ip_in_tx(db, row['id'], clean_ip, now)
                    token = secrets.token_urlsafe(32)
                    db.execute('DELETE FROM browser_sessions WHERE expires IS NOT NULL AND expires < ?', (now,))
                    sess_expires = (now + REMEMBER_SESSION_TTL) if remember else (now + 43200)
                    db.execute(
                        'INSERT INTO browser_sessions(token_hash,member_id,remember,expires,created,device,last_seen,ip,client_type) '
                        'VALUES (?,?,?,?,?,?,?,?,?)',
                        (self.digest(token), row['id'], int(remember), sess_expires, now, device[:250], now, clean_ip, clean_client),
                    )
                    self._prune_excess_sessions_in_tx(db, row['id'])
                    db.execute('UPDATE members SET last_login=? WHERE id=?', (now, row['id']))
        finally:
            for mid in expired:
                self._invalidate_member_caches(mid)
            if deferred_challenge is None and row is not None and (not linked or newly_created):
                self._invalidate_member_caches(row['id'])
        if deferred_challenge is not None:
            return deferred_challenge
        return token

    @staticmethod
    def digest(token):
        return hashlib.sha256(token.encode()).hexdigest()

    def authenticate(self, token):
        if not token or len(token) > 128:
            return None
        token_hash = self.digest(token)
        now = time.time()
        with self._cache_lock:
            cached = self._auth_cache.get(token_hash)
            if cached is not None and cached[0] <= now < cached[0] + 5.0 and (cached[1] is None or cached[1] > now):
                return dict(cached[2])
        with self.db(invalidate_cache=False) as db:
            row = db.execute('''SELECT m.id,m.email,m.display_name,m.is_vip,m.is_admin,m.two_factor_enabled,m.pref_lang,s.remember,s.expires,s.last_seen,s.created,s.client_type FROM browser_sessions s
                JOIN members m ON m.id=s.member_id WHERE s.token_hash=? AND m.approved=1 AND m.video_access=1 AND m.is_banned=0
                AND (s.expires IS NULL OR s.expires>?) AND COALESCE(s.last_seen, s.created)>?''',
                (token_hash, now, now - SESSION_IDLE_TTL)).fetchone()
        # Track activity without writing SQLite on every polling request, using an explicit write tx only when due.
        if row and (row['last_seen'] is None or row['last_seen'] <= now - SESSION_ACTIVITY_INTERVAL):
            with self.db(invalidate_cache=False) as db:
                db.execute('BEGIN IMMEDIATE')
                if row['remember'] and (row['expires'] is None or float(row['expires']) < now + REMEMBER_SESSION_TTL - 86400):
                    db.execute(
                        'UPDATE browser_sessions SET last_seen=?, expires=? WHERE token_hash=?',
                        (now, now + REMEMBER_SESSION_TTL, token_hash),
                    )
                else:
                    db.execute('UPDATE browser_sessions SET last_seen=? WHERE token_hash=?', (now, token_hash))
        if not row:
            with self._cache_lock:
                self._auth_cache.pop(token_hash, None)
            return None
        user = dict(
            id=row['id'], email=row['email'], display_name=row['display_name'],
            is_vip=bool(row['is_vip']), is_admin=bool(row['is_admin']),
            two_factor_enabled=bool(row['two_factor_enabled']), remember=row['remember'],
            lang=i18n.normalize_lang_choice(row['pref_lang']),
            client_type=(row['client_type'] or 'web'),
        )
        with self._cache_lock:
            self._cache_put(self._auth_cache, token_hash, (now, row['expires'], user), now)
        return dict(user)

    def shortcut_status(self, member_id):
        with self.db() as db:
            row = db.execute('SELECT created,last_seen FROM shortcut_keys WHERE member_id=?', (member_id,)).fetchone()
            mrow = db.execute('SELECT shortcut_mode FROM members WHERE id=?', (member_id,)).fetchone()
        mode = (mrow['shortcut_mode'] if mrow and mrow['shortcut_mode'] in SHORTCUT_MODES else 'ask')
        return dict(enabled=bool(row), quality_mode=mode, latest_version=LATEST_SHORTCUT_VERSION, **(dict(row) if row else {}))

    def set_shortcut_mode(self, member_id, mode):
        if mode not in SHORTCUT_MODES:
            raise ValueError('Geçerli bir kestirme indirme modu seç.')
        with self.db() as db:
            db.execute('UPDATE members SET shortcut_mode=? WHERE id=?', (mode, member_id))
        return mode

    def rotate_shortcut(self, member_id):
        token = 'akis_' + secrets.token_urlsafe(32)
        with self.db() as db:
            db.execute('INSERT OR REPLACE INTO shortcut_keys(member_id,token_hash,created) VALUES (?,?,?)',
                       (member_id,self.digest(token),time.time()))
        return token

    def revoke_shortcut(self, member_id):
        with self.db() as db:
            db.execute('DELETE FROM shortcut_keys WHERE member_id=?', (member_id,))

    def authenticate_shortcut(self, token):
        if not isinstance(token, str) or not token.startswith(('akis_', 'lnk_')) or len(token) > 128:
            return None
        token_hash = self.digest(token)
        now = time.time()
        with self._cache_lock:
            cached = self._shortcut_cache.get(token_hash)
            if cached is not None and cached[0] <= now < cached[0] + 5.0:
                return dict(cached[1])
        with self.db(invalidate_cache=False) as db:
            row = db.execute('''SELECT m.id,m.email,m.shortcut_mode,m.is_vip,k.last_seen FROM shortcut_keys k JOIN members m ON m.id=k.member_id
                WHERE k.token_hash=? AND m.approved=1 AND m.video_access=1 AND m.is_banned=0''', (token_hash,)).fetchone()
        if row and (row['last_seen'] is None or row['last_seen'] < now - SESSION_ACTIVITY_INTERVAL):
            with self.db(invalidate_cache=False) as db:
                db.execute('BEGIN IMMEDIATE')
                db.execute('UPDATE shortcut_keys SET last_seen=? WHERE member_id=? AND (last_seen IS NULL OR last_seen<?)',
                           (now, row['id'], now - SESSION_ACTIVITY_INTERVAL))
        if not row:
            with self._cache_lock:
                self._shortcut_cache.pop(token_hash, None)
            return None
        mode = row['shortcut_mode'] if row['shortcut_mode'] in SHORTCUT_MODES else 'ask'
        user = dict(id=row['id'], email=row['email'], is_vip=bool(row['is_vip']), remember=False, shortcut_mode=mode)
        with self._cache_lock:
            self._cache_put(self._shortcut_cache, token_hash, (now, user), now)
        return dict(user)

    def sessions(self, member_id, current_token):
        with self.db() as db:
            rows = db.execute(
                'SELECT token_hash,created,device,last_seen,ip,client_type FROM browser_sessions '
                'WHERE member_id=? AND (expires IS NULL OR expires>?) ORDER BY created DESC',
                (member_id, time.time()),
            ).fetchall()
        return [
            dict(
                id=r['token_hash'],
                created=r['created'],
                device=r['device'] or 'Önceki oturum',
                last_seen=r['last_seen'],
                ip=r['ip'] or '',
                client_type=r['client_type'] or 'web',
                current=secrets.compare_digest(r['token_hash'], self.digest(current_token)),
            )
            for r in rows
        ]

    @staticmethod
    def _preferences_from_row(row):
        theme = row['pref_theme'] if row['pref_theme'] in THEME_CHOICES else 'dark'
        mode = row['pref_mode'] if row['pref_mode'] in MODE_CHOICES else 'video'
        video = row['pref_video'] if row['pref_video'] in VIDEO_QUALITY_CHOICES else ''
        audio = row['pref_audio'] if row['pref_audio'] in AUDIO_QUALITY_CHOICES else ''
        lang = i18n.normalize_lang_choice(row['pref_lang'] if 'pref_lang' in row.keys() else '')
        return dict(
            theme=theme,
            mode=mode,
            video=video,
            audio=audio,
            lang=lang,
            configured=bool(row['prefs_updated']),
        )

    def profile(self, member_id):
        now = time.time()
        with self._cache_lock:
            cached = self._profile_cache.get(member_id)
            if cached is not None and cached[0] <= now < cached[0] + 5.0:
                res = dict(cached[1])
                res['preferences'] = dict(res['preferences'])
                res['profile_links'] = dict(res.get('profile_links') or {})
                return res
        with self.db(invalidate_cache=False) as db:
            row = db.execute(
                'SELECT display_name,email,created,username,bio,profile_public,public_stats,is_vip,two_factor_enabled,'
                'has_password,notify_security_changes,notify_new_login,'
                'pref_theme,pref_mode,pref_video,pref_audio,pref_lang,prefs_updated,avatar_version,'
                'cover_version,profile_accent,profile_links '
                'FROM members WHERE id=?',
                (member_id,),
            ).fetchone()
            if not row:
                raise ValueError('Hesap bulunamadı. Yeniden giriş yap.')
            sub_row = db.execute('SELECT * FROM subscriptions WHERE member_id=?', (member_id,)).fetchone()
            google_row = db.execute(
                "SELECT 1 FROM oauth_identities WHERE provider='google' AND member_id=? LIMIT 1",
                (member_id,),
            ).fetchone()
            rec_count = db.execute(
                'SELECT COUNT(*) FROM totp_recovery_codes WHERE member_id=? AND used=0',
                (member_id,),
            ).fetchone()[0]
            ip_count = db.execute(
                'SELECT COUNT(*) FROM trusted_ips WHERE member_id=?',
                (member_id,),
            ).fetchone()[0]
        if self._needs_sub_reconcile(sub_row, now):
            self._reconcile_subscription_if_due(member_id, now)
            with self.db(invalidate_cache=False) as db:
                row = db.execute(
                    'SELECT display_name,email,created,username,bio,profile_public,public_stats,is_vip,two_factor_enabled,'
                    'has_password,notify_security_changes,notify_new_login,'
                    'pref_theme,pref_mode,pref_video,pref_audio,pref_lang,prefs_updated,avatar_version,'
                    'cover_version,profile_accent,profile_links '
                    'FROM members WHERE id=?',
                    (member_id,),
                ).fetchone()
                sub_row = db.execute('SELECT * FROM subscriptions WHERE member_id=?', (member_id,)).fetchone()
        sub = subscriptions.format_subscription(sub_row, now=now)
        is_plus = bool(sub['is_plus']) or (sub_row is None and bool(row['is_vip']))
        avatar_version = int(row['avatar_version'] or 0)
        cover_version = int(row['cover_version'] or 0)
        raw_accent = (row['profile_accent'] or 'auto').strip().lower()
        if raw_accent not in PROFILE_ACCENT_CHOICES:
            raw_accent = 'auto'
        eff_accent = raw_accent if (is_plus or raw_accent not in PLUS_ONLY_ACCENTS) else 'auto'
        eff_cover = cover_version if is_plus else 0
        links_dict = parse_profile_links(row['profile_links'])
        data = dict(
            display_name=row['display_name'],
            email=row['email'],
            created=row['created'],
            username=row['username'] or '',
            bio=row['bio'] or '',
            profile_public=bool(row['profile_public']),
            public_stats=bool(row['public_stats']),
            is_vip=is_plus,
            plan='plus' if is_plus else 'free',
            subscription_status=sub['status'],
            two_factor_enabled=bool(row['two_factor_enabled']),
            has_password=bool(row['has_password']),
            google_connected=bool(google_row),
            notify_security_changes=bool(row['notify_security_changes']),
            notify_new_login=bool(row['notify_new_login']),
            recovery_remaining=int(rec_count or 0),
            trusted_ips_count=int(ip_count or 0),
            avatar_version=avatar_version,
            avatar_url=f'api/profile/avatar?v={avatar_version}' if avatar_version > 0 else None,
            cover_version=eff_cover,
            cover_url=f'api/profile/cover?v={eff_cover}' if eff_cover > 0 else None,
            profile_accent=eff_accent,
            profile_links=links_dict,
            preferences=self._preferences_from_row(row),
        )
        with self._cache_lock:
            snap = dict(data)
            snap['preferences'] = dict(data['preferences'])
            snap['profile_links'] = dict(links_dict)
            self._cache_put(self._profile_cache, member_id, (now, snap), now)
        return data

    def _member_analytics(self, db, member_id, now=None, tz_offset=-180):
        """Compute aggregate media statistics without exposing any titles, URLs, or emails."""
        from datetime import datetime, timezone

        months_short = ('Oca', 'Şub', 'Mar', 'Nis', 'May', 'Haz', 'Tem', 'Ağu', 'Eyl', 'Eki', 'Kas', 'Ara')
        now = time.time() if now is None else float(now)
        tz_offset = max(-840, min(840, int(tz_offset)))
        shift_sec = -tz_offset * 60
        today_idx = int((now + shift_sec) // 86400)
        since_7d = now - 7 * 86400
        since_30d = now - 30 * 86400
        since_90d = (today_idx - 90) * 86400 - shift_sec

        totals = db.execute(
            "SELECT COUNT(*) AS total_downloads,"
            " COALESCE(SUM(size), 0) AS total_bytes,"
            " MAX(downloaded) AS last_download,"
            " MIN(downloaded) AS first_download,"
            " COALESCE(SUM(CASE WHEN downloaded >= ? THEN 1 ELSE 0 END), 0) AS downloads_7d,"
            " COALESCE(SUM(CASE WHEN downloaded >= ? THEN 1 ELSE 0 END), 0) AS downloads_30d,"
            " COALESCE(SUM(CASE WHEN downloaded >= ? THEN size ELSE 0 END), 0) AS bytes_30d,"
            " COALESCE(SUM(CASE WHEN media_type = 'image' THEN 1 ELSE 0 END), 0) AS image_count,"
            " COALESCE(SUM(CASE WHEN media_type <> 'image' AND mode = 'audio' THEN 1 ELSE 0 END), 0) AS audio_count,"
            " COALESCE(SUM(CASE WHEN media_type <> 'image' AND mode <> 'audio' THEN 1 ELSE 0 END), 0) AS video_count"
            " FROM download_history WHERE member_id=?",
            (since_7d, since_30d, since_30d, member_id),
        ).fetchone()
        total_downloads = int(totals['total_downloads'] or 0)
        total_bytes = int(totals['total_bytes'] or 0)

        platform_rows = db.execute(
            'SELECT platform, COUNT(*) AS count, COALESCE(SUM(size), 0) AS bytes '
            'FROM download_history WHERE member_id=? '
            'GROUP BY platform ORDER BY count DESC, bytes DESC LIMIT 5',
            (member_id,),
        ).fetchall()
        platforms = [
            dict(
                platform=r['platform'] or 'Medya',
                count=int(r['count'] or 0),
                bytes=int(r['bytes'] or 0),
                share=round((int(r['count'] or 0) * 100) / total_downloads) if total_downloads else 0,
            )
            for r in platform_rows
        ]

        qual_row = db.execute(
            "SELECT quality, COUNT(*) AS c FROM download_history "
            "WHERE member_id=? AND quality <> '' GROUP BY quality ORDER BY c DESC LIMIT 1",
            (member_id,),
        ).fetchone()

        pcount_row = db.execute(
            "SELECT COUNT(DISTINCT platform) AS pc FROM download_history WHERE member_id=? AND TRIM(platform) <> ''",
            (member_id,),
        ).fetchone()
        platform_count = int(pcount_row['pc'] or 0) if pcount_row else len(platforms)

        today_dt = datetime.fromtimestamp(today_idx * 86400, tz=timezone.utc)
        today_wd = today_dt.weekday()  # 0=Mon .. 6=Sun
        grid_start_idx = today_idx - (12 * 7 + today_wd)  # 13 aligned Mon..Sun weeks ending today
        since_grid = min(since_90d, grid_start_idx * 86400 - shift_sec)

        day_counts = {}
        weekday_counts = [0] * 7
        period_counts = {'night': 0, 'morning': 0, 'afternoon': 0, 'evening': 0}
        for r in db.execute(
            'SELECT downloaded FROM download_history WHERE member_id=? AND downloaded >= ?',
            (member_id, since_grid),
        ):
            ts_local = float(r['downloaded']) + shift_sec
            d_idx = int(ts_local // 86400)
            day_counts[d_idx] = day_counts.get(d_idx, 0) + 1
            if d_idx >= grid_start_idx:
                loc_dt = datetime.fromtimestamp(ts_local, tz=timezone.utc)
                weekday_counts[loc_dt.weekday()] += 1
                hr = loc_dt.hour
                if 5 <= hr < 12:
                    period_counts['morning'] += 1
                elif 12 <= hr < 18:
                    period_counts['afternoon'] += 1
                elif 18 <= hr < 22:
                    period_counts['evening'] += 1
                else:
                    period_counts['night'] += 1

        active_days_30d = sum(1 for d in day_counts if today_idx - 29 <= d <= today_idx)
        streak = 0
        cursor = today_idx if day_counts.get(today_idx) else today_idx - 1
        while day_counts.get(cursor, 0) > 0 and streak < 95:
            streak += 1
            cursor -= 1

        longest_streak = 0
        run_streak = 0
        max_90d = 0
        peak_day = None
        total_90d = 0
        active_days_90d = 0
        raw_grid = []
        for idx in range(grid_start_idx, today_idx + 1):
            dt = datetime.fromtimestamp(idx * 86400, tz=timezone.utc)
            cnt = int(day_counts.get(idx, 0))
            lbl = f'{dt.day} {months_short[dt.month - 1]}'
            iso_day = dt.strftime('%Y-%m-%d')
            if cnt > 0:
                run_streak += 1
                if run_streak > longest_streak:
                    longest_streak = run_streak
                active_days_90d += 1
                total_90d += cnt
                if cnt >= max_90d:
                    max_90d = cnt
                    peak_day = dict(day=iso_day, label=lbl, count=cnt)
            else:
                run_streak = 0
            raw_grid.append((iso_day, lbl, dt.weekday(), cnt))

        daily_90d = []
        for iso_day, lbl, wd, cnt in raw_grid:
            if cnt <= 0 or max_90d <= 0:
                lvl = 0
            elif max_90d <= 3:
                lvl = min(4, cnt + 1) if cnt == max_90d else min(3, cnt)
            else:
                ratio = (cnt / max_90d) ** 0.55
                lvl = 4 if ratio >= 0.82 else (3 if ratio >= 0.56 else (2 if ratio >= 0.30 else 1))
            daily_90d.append(dict(day=iso_day, label=lbl, weekday=wd, count=cnt, level=lvl))

        top_wd = max(range(7), key=lambda i: weekday_counts[i]) if sum(weekday_counts) > 0 else None
        top_period = max(period_counts, key=lambda k: period_counts[k]) if sum(period_counts.values()) > 0 else ''
        rhythm = dict(
            top_weekday=top_wd,
            top_period=top_period,
            avg_per_active_day=round(total_90d / active_days_90d, 1) if active_days_90d else 0.0,
        )

        daily_14d = []
        for idx in range(today_idx - 13, today_idx + 1):
            dt = datetime.fromtimestamp(idx * 86400, tz=timezone.utc)
            daily_14d.append(dict(
                day=dt.strftime('%Y-%m-%d'),
                label=f'{dt.day} {months_short[dt.month - 1]}',
                count=int(day_counts.get(idx, 0)),
            ))

        return dict(
            total_downloads=total_downloads,
            total_bytes=total_bytes,
            avg_bytes=(total_bytes // total_downloads) if total_downloads else 0,
            last_download=totals['last_download'],
            first_download=totals['first_download'],
            downloads_7d=int(totals['downloads_7d'] or 0),
            downloads_30d=int(totals['downloads_30d'] or 0),
            bytes_30d=int(totals['bytes_30d'] or 0),
            video_count=int(totals['video_count'] or 0),
            audio_count=int(totals['audio_count'] or 0),
            image_count=int(totals['image_count'] or 0),
            top_quality=(qual_row['quality'] if qual_row else ''),
            active_days_30d=active_days_30d,
            streak_days=streak,
            longest_streak=longest_streak,
            total_90d=total_90d,
            active_days_90d=active_days_90d,
            peak_day=peak_day,
            platform_count=platform_count,
            rhythm=rhythm,
            platforms=platforms,
            daily_14d=daily_14d,
            daily_90d=daily_90d,
        )

    def public_avatar_info(self, username):
        """Return minimal fields needed to serve /@username/avatar and /cover without analytics scans."""
        try:
            clean = normalize_username(username)
        except ValueError:
            return None
        if not clean:
            return None
        with self.db(invalidate_cache=False) as db:
            row = db.execute(
                'SELECT id, avatar_version, cover_version, profile_public, is_vip FROM members WHERE username=? AND approved=1 AND video_access=1 AND is_banned=0',
                (clean,),
            ).fetchone()
            if not row:
                return None
            sub_row = db.execute('SELECT * FROM subscriptions WHERE member_id=?', (row['id'],)).fetchone()
        is_plus = bool(subscriptions.format_subscription(sub_row)['is_plus']) if sub_row else bool(row['is_vip'])
        return dict(
            id=row['id'],
            avatar_version=int(row['avatar_version'] or 0),
            cover_version=int(row['cover_version'] or 0) if is_plus else 0,
            profile_public=bool(row['profile_public']),
        )

    def public_profile(self, username, tz_offset=-180, *, viewer_id=None):
        """Return public-safe fields for an approved active member by username, or None."""
        try:
            clean = normalize_username(username)
        except ValueError:
            return None
        if not clean:
            return None
        now = time.time()
        with self.db(invalidate_cache=False) as db:
            row = db.execute(
                'SELECT id,display_name,username,bio,created,avatar_version,cover_version,profile_accent,profile_links,profile_public,public_stats,is_vip '
                'FROM members WHERE username=? AND approved=1 AND video_access=1 AND is_banned=0',
                (clean,),
            ).fetchone()
            if not row:
                return None
            if not bool(row['profile_public']) and (not viewer_id or viewer_id != row['id']):
                return None
            sub_row = db.execute('SELECT * FROM subscriptions WHERE member_id=?', (row['id'],)).fetchone()
            show_stats = bool(row['public_stats'])
            stats = self._member_analytics(db, row['id'], tz_offset=tz_offset) if show_stats else None
        if self._needs_sub_reconcile(sub_row, now):
            self._reconcile_subscription_if_due(row['id'], now)
            with self.db(invalidate_cache=False) as db:
                sub_row = db.execute('SELECT * FROM subscriptions WHERE member_id=?', (row['id'],)).fetchone()
        is_plus = bool(subscriptions.format_subscription(sub_row, now=now)['is_plus']) if sub_row else bool(row['is_vip'])
        raw_accent = (row['profile_accent'] or 'auto').strip().lower()
        if raw_accent not in PROFILE_ACCENT_CHOICES:
            raw_accent = 'auto'
        eff_accent = raw_accent if (is_plus or raw_accent not in PLUS_ONLY_ACCENTS) else 'auto'
        eff_cover = int(row['cover_version'] or 0) if is_plus else 0
        return dict(
            id=row['id'],
            display_name=row['display_name'] or '',
            username=row['username'] or clean,
            bio=row['bio'] or '',
            created=row['created'],
            avatar_version=int(row['avatar_version'] or 0),
            cover_version=eff_cover,
            profile_accent=eff_accent,
            profile_links=parse_profile_links(row['profile_links']),
            profile_public=bool(row['profile_public']),
            public_stats=show_stats,
            is_vip=is_plus,
            plan='plus' if is_plus else 'free',
            stats=stats,
        )

    def profile_summary(self, member_id, tz_offset=-180):
        """Return owner-only profile summary: rich analytics and latest 6 downloads."""
        now = time.time()
        with self.db(invalidate_cache=False) as db:
            member_row = db.execute(
                'SELECT display_name,email,created,username,bio,profile_public,public_stats,is_vip,two_factor_enabled,shortcut_mode,'
                'pref_theme,pref_mode,pref_video,pref_audio,pref_lang,prefs_updated,avatar_version,'
                'cover_version,profile_accent,profile_links '
                'FROM members WHERE id=?',
                (member_id,),
            ).fetchone()
            if not member_row:
                raise ValueError('Hesap bulunamadı. Yeniden giriş yap.')
            sub_row = db.execute('SELECT * FROM subscriptions WHERE member_id=?', (member_id,)).fetchone()
            analytics = self._member_analytics(db, member_id, now=now, tz_offset=tz_offset)
            session_row = db.execute(
                'SELECT COUNT(*) AS active_sessions FROM browser_sessions '
                'WHERE member_id=? AND (expires IS NULL OR expires>?)',
                (member_id, now),
            ).fetchone()
            shortcut_row = db.execute(
                'SELECT 1 FROM shortcut_keys WHERE member_id=? LIMIT 1',
                (member_id,),
            ).fetchone()
            recent_rows = db.execute(
                'SELECT job_id,title,platform,url,thumbnail,quality,size,downloaded,mode,download_name,media_type '
                'FROM download_history WHERE member_id=? ORDER BY downloaded DESC, job_id DESC LIMIT 6',
                (member_id,),
            ).fetchall()
        if self._needs_sub_reconcile(sub_row, now):
            self._reconcile_subscription_if_due(member_id, now)
            with self.db(invalidate_cache=False) as db:
                sub_row = db.execute('SELECT * FROM subscriptions WHERE member_id=?', (member_id,)).fetchone()
        sub = subscriptions.format_subscription(sub_row, now=now)
        is_plus = bool(sub['is_plus']) or (sub_row is None and bool(member_row['is_vip']))
        avatar_version = int(member_row['avatar_version'] or 0)
        cover_version = int(member_row['cover_version'] or 0)
        raw_accent = (member_row['profile_accent'] or 'auto').strip().lower()
        if raw_accent not in PROFILE_ACCENT_CHOICES:
            raw_accent = 'auto'
        eff_accent = raw_accent if (is_plus or raw_accent not in PLUS_ONLY_ACCENTS) else 'auto'
        eff_cover = cover_version if is_plus else 0
        profile = dict(
            display_name=member_row['display_name'],
            email=member_row['email'],
            created=member_row['created'],
            username=member_row['username'] or '',
            bio=member_row['bio'] or '',
            profile_public=bool(member_row['profile_public']),
            public_stats=bool(member_row['public_stats']),
            is_vip=is_plus,
            plan='plus' if is_plus else 'free',
            subscription_status=sub['status'],
            two_factor_enabled=bool(member_row['two_factor_enabled']),
            avatar_version=avatar_version,
            avatar_url=f'api/profile/avatar?v={avatar_version}' if avatar_version > 0 else None,
            cover_version=eff_cover,
            cover_url=f'api/profile/cover?v={eff_cover}' if eff_cover > 0 else None,
            profile_accent=eff_accent,
            profile_links=parse_profile_links(member_row['profile_links']),
            preferences=self._preferences_from_row(member_row),
        )
        analytics['active_sessions'] = int(session_row['active_sessions'] or 0)
        analytics['shortcut_mode'] = member_row['shortcut_mode'] or 'ask'
        analytics['shortcut_configured'] = bool(shortcut_row)
        return dict(
            profile=profile,
            stats=analytics,
            recent=[dict(r) for r in recent_rows],
        )

    def update_preferences(self, member_id, payload):
        """Persist user appearance and download preferences in SQLite."""
        if not isinstance(payload, dict):
            raise ValueError('Geçersiz tercih bilgisi.')
        updates = {}
        if 'theme' in payload:
            theme = str(payload.get('theme') or '').strip()
            if theme not in THEME_CHOICES:
                raise ValueError('Geçerli bir tema seç.')
            updates['pref_theme'] = theme
        if 'mode' in payload:
            mode = str(payload.get('mode') or '').strip()
            if mode not in MODE_CHOICES:
                raise ValueError('Geçerli bir dosya türü seç.')
            updates['pref_mode'] = mode
        if 'video' in payload:
            video = str(payload.get('video') if payload.get('video') is not None else '').strip()
            if video not in VIDEO_QUALITY_CHOICES:
                raise ValueError('Geçerli bir video kalitesi seç.')
            updates['pref_video'] = video
        if 'audio' in payload:
            audio = str(payload.get('audio') if payload.get('audio') is not None else '').strip()
            if audio not in AUDIO_QUALITY_CHOICES:
                raise ValueError('Geçerli bir ses kalitesi seç.')
            updates['pref_audio'] = audio
        if 'lang' in payload:
            raw_lang = str(payload.get('lang') if payload.get('lang') is not None else '').strip().lower()
            allowed_langs = ('auto',) + i18n.supported_codes()
            if raw_lang not in allowed_langs:
                raise ValueError('Geçerli bir dil seç.')
            updates['pref_lang'] = raw_lang
        if not updates:
            return self.profile(member_id)
        updates['prefs_updated'] = time.time()
        assignments = ', '.join(f'{col}=?' for col in updates)
        with self.db(member_id=member_id) as db:
            cur = db.execute('UPDATE members SET ' + assignments + ' WHERE id=?', (*updates.values(), member_id))
            if cur.rowcount == 0:
                raise ValueError('Hesap bulunamadı. Yeniden giriş yap.')
        return self.profile(member_id)

    def set_avatar_version(self, member_id, has_avatar=True):
        """Increment or clear the avatar cache-busting version for a member."""
        now = time.time()
        with self.db(member_id=member_id) as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT avatar_version FROM members WHERE id=?', (member_id,)).fetchone()
            if not row:
                raise ValueError('Hesap bulunamadı. Yeniden giriş yap.')
            next_version = max(int(row['avatar_version'] or 0) + 1, int(now)) if has_avatar else 0
            db.execute('UPDATE members SET avatar_version=? WHERE id=?', (next_version, member_id))
            db.execute(
                'INSERT INTO membership_audit(member_id,action,created) VALUES (?,?,?)',
                (member_id, 'profile-avatar' if has_avatar else 'profile-avatar-delete', now),
            )
        return self.profile(member_id)

    def set_cover_version(self, member_id, has_cover=True):
        """Increment or clear the profile cover cache-busting version for a member."""
        now = time.time()
        with self.db(member_id=member_id) as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT cover_version FROM members WHERE id=?', (member_id,)).fetchone()
            if not row:
                raise ValueError('Hesap bulunamadı. Yeniden giriş yap.')
            next_version = max(int(row['cover_version'] or 0) + 1, int(now)) if has_cover else 0
            db.execute('UPDATE members SET cover_version=? WHERE id=?', (next_version, member_id))
            db.execute(
                'INSERT INTO membership_audit(member_id,action,created) VALUES (?,?,?)',
                (member_id, 'profile-cover' if has_cover else 'profile-cover-delete', now),
            )
        return self.profile(member_id)

    def update_profile(self, member_id, token, payload):
        """Update only the authenticated account; credentials require reauthentication."""
        action = payload.get('action')
        if action not in ('name', 'email', 'password', 'visibility'):
            raise ValueError('Geçerli bir ayar seç.')
        has_username = 'username' in payload
        has_bio = 'bio' in payload
        has_links = 'profile_links' in payload
        has_accent = 'profile_accent' in payload
        username_val = ''
        bio_val = ''
        links_json = '{}'
        accent_val = 'auto'
        if action == 'name':
            value = payload.get('display_name')
            if not isinstance(value, str) or len(value) > 80 or any(ord(c) < 32 for c in value):
                raise ValueError('Profil adı en fazla 80 karakter olmalı ve kontrol karakteri içermemeli.')
            value = value.strip()
            if has_username:
                username_val = normalize_username(payload.get('username'))
            if has_bio:
                bio_val = normalize_bio(payload.get('bio'))
            if has_links:
                links_json = json.dumps(normalize_profile_links(payload.get('profile_links')), ensure_ascii=False, separators=(',', ':'))
            if has_accent:
                member_prof = self.profile(member_id)
                accent_val = normalize_profile_accent(payload.get('profile_accent'), is_plus=bool(member_prof.get('is_vip')))
        elif action == 'visibility':
            has_pub = 'profile_public' in payload
            has_stats = 'public_stats' in payload
            if not has_pub and not has_stats:
                raise ValueError('Geçerli bir gizlilik seçimi yap.')
            if has_pub and not isinstance(payload.get('profile_public'), bool):
                raise ValueError('Geçerli bir gizlilik seçimi yap.')
            if has_stats and not isinstance(payload.get('public_stats'), bool):
                raise ValueError('Geçerli bir istatistik görünürlüğü seçimi yap.')
            value = payload.get('profile_public') if has_pub else None
            stats_val = payload.get('public_stats') if has_stats else None
        elif action == 'email':
            value = email_address(payload.get('email'))
        else:
            value = password_value(payload.get('new_password'))
        with self.db(invalidate_cache=False) as db:
            original = db.execute(
                'SELECT email, password_hash, two_factor_enabled, totp_secret, totp_last_step FROM members WHERE id=?',
                (member_id,),
            ).fetchone()
        if action not in ('name', 'visibility'):
            password = payload.get('current_password')
            if not isinstance(password, str) or len(password) > 128 or not original or not check_password_hash(original['password_hash'], password):
                raise ValueError('Mevcut şifren yanlış. Kontrol edip tekrar dene.')
        totp_input = payload.get('totp_code') if action == 'email' else (
            payload.get('totp_code') if payload.get('totp_code') is not None else payload.get('code')
        )
        key_material = self._totp_key_material()
        now_ts = time.time()
        # Pre-check TOTP before burning a one-time email OTP (atomic replay check still runs inside BEGIN IMMEDIATE).
        if action == 'email' and original and int(original['two_factor_enabled'] or 0):
            pre_secret = original['totp_secret'] or ''
            if not pre_secret or not totp_input or not str(totp_input).strip():
                raise ValueError('Bu işlem için Authenticator (2FA) uygulamasındaki 6 haneli kodu gir.')
            pre_plain = totp.decrypt_secret(pre_secret, key_material=key_material)
            totp.verify_totp(pre_plain, totp_input, for_time=now_ts, last_step=int(original['totp_last_step'] or 0))
        if action == 'password':
            value = generate_password_hash(value, method='pbkdf2:sha256:1000000')
        if action == 'email':
            self.verify_email_code(value, payload.get('code'), 'change-email', member_id=member_id)
        try:
            with self.db(member_id=member_id) as db:
                db.execute('BEGIN IMMEDIATE')
                current = db.execute('''SELECT m.email, m.password_hash, m.profile_public, m.username, m.two_factor_enabled, m.totp_secret, m.totp_last_step
                    FROM members m JOIN browser_sessions s ON s.member_id=m.id
                    WHERE m.id=? AND s.token_hash=? AND m.approved=1 AND m.video_access=1 AND m.is_banned=0
                    AND (s.expires IS NULL OR s.expires>?) AND COALESCE(s.last_seen, s.created)>?''',
                    (member_id, self.digest(token), now_ts, now_ts - SESSION_IDLE_TTL)).fetchone()
                if not current or not original or current['password_hash'] != original['password_hash']:
                    raise ValueError('Oturum bilgilerin değişti. Sayfayı yenileyip tekrar dene.')
                if action in ('email', 'password') and int(current['two_factor_enabled'] or 0):
                    secret = current['totp_secret'] or ''
                    if not secret or not totp_input or not str(totp_input).strip():
                        raise ValueError('Bu işlem için Authenticator (2FA) uygulamasındaki 6 haneli kodu gir.')
                    secret_plain = totp.decrypt_secret(secret, key_material=key_material)
                    _, step = totp.verify_totp(secret_plain, totp_input, for_time=now_ts, last_step=int(current['totp_last_step'] or 0))
                    db.execute('UPDATE members SET totp_last_step=? WHERE id=?', (step, member_id))
                if action == 'name':
                    if has_username and not username_val and int(current['profile_public'] or 0):
                        raise ValueError('Herkese açık profil için kullanıcı adı gereklidir. Önce profilini gizliye al.')
                    clauses = ['display_name=?']
                    params = [value]
                    if has_username:
                        clauses.append('username=?')
                        params.append(username_val)
                    if has_bio:
                        clauses.append('bio=?')
                        params.append(bio_val)
                    if has_links:
                        clauses.append('profile_links=?')
                        params.append(links_json)
                    if has_accent:
                        clauses.append('profile_accent=?')
                        params.append(accent_val)
                    params.append(member_id)
                    db.execute('UPDATE members SET ' + ', '.join(clauses) + ' WHERE id=?', params)
                elif action == 'visibility':
                    if value and not (current['username'] or '').strip():
                        raise ValueError('Profilini herkese açık yapmadan önce yukarıdan bir kullanıcı adı belirle.')
                    v_clauses = []
                    v_params = []
                    if value is not None:
                        v_clauses.append('profile_public=?')
                        v_params.append(1 if value else 0)
                    if stats_val is not None:
                        v_clauses.append('public_stats=?')
                        v_params.append(1 if stats_val else 0)
                    v_params.append(member_id)
                    db.execute('UPDATE members SET ' + ', '.join(v_clauses) + ' WHERE id=?', v_params)
                else:
                    old_email = current['email']
                    column = {'email': 'email', 'password': 'password_hash'}[action]
                    db.execute('UPDATE members SET ' + column + '=? WHERE id=?', (value, member_id))
                    if action == 'email':
                        db.execute('UPDATE members SET email_verified=1 WHERE id=?', (member_id,))
                        db.execute('DELETE FROM oauth_identities WHERE member_id=?', (member_id,))
                    else:
                        db.execute('UPDATE members SET has_password=1 WHERE id=?', (member_id,))
                    self._invalidate_pending_reset_and_codes(db, member_id, old_email, now_ts)
                    db.execute('DELETE FROM browser_sessions WHERE member_id=? AND token_hash<>?', (member_id, self.digest(token)))
                    db.execute('DELETE FROM shortcut_keys WHERE member_id=?', (member_id,))
                    db.execute('DELETE FROM twofa_challenges WHERE member_id=?', (member_id,))
                db.execute('INSERT INTO membership_audit(member_id,action,created) VALUES (?,?,?)', (member_id, 'profile-' + action, now_ts))
        except sqlite3.IntegrityError:
            if action == 'name':
                raise ValueError('Bu kullanıcı adı zaten kullanılıyor. Farklı bir ad dene.')
            raise ValueError('Bu e-posta kullanılamıyor. Farklı bir adres dene.')
        return self.profile(member_id)

    def begin_totp_setup(self, member_id):
        """Generate and store a pending TOTP secret + QR matrix for Authenticator app enrollment."""
        now = time.time()
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            self._reconcile_expired_bans(db, now)
            row = db.execute(
                'SELECT email,approved,video_access,is_banned,ban_reason,ban_expires,two_factor_enabled FROM members WHERE id=?',
                (member_id,),
            ).fetchone()
            if row and int(row['two_factor_enabled'] or 0):
                raise ValueError('İki aşamalı doğrulama zaten etkin. Yeni kurulum için önce mevcut korumayı kapat.')
            if not row:
                raise ValueError('Hesap bulunamadı. Yeniden giriş yap.')
            if int(row['is_banned'] or 0):
                raise PermissionError(_ban_error_message(row['ban_reason'], row['ban_expires'], now=now))
            if not row['approved'] or not row['video_access']:
                raise PermissionError('Video paneline erişimin kapalı. Yöneticiye başvur.')
            secret = totp.generate_secret()
            encrypted_secret = totp.encrypt_secret(secret, key_material=self._totp_key_material())
            db.execute(
                'UPDATE members SET totp_pending_secret=?, totp_pending_created=? WHERE id=?',
                (encrypted_secret, now, member_id),
            )
        uri = totp.provisioning_uri(row['email'], secret)
        return dict(
            secret=secret,
            formatted_secret=totp.format_secret(secret),
            otpauth_uri=uri,
            qr_matrix=totp.qr_matrix(uri),
            email=row['email'],
        )

    def _replace_recovery_codes_in_tx(self, db, member_id, now):
        codes = totp.generate_recovery_codes(8)
        key_material = self._totp_key_material()
        db.execute('DELETE FROM totp_recovery_codes WHERE member_id=?', (member_id,))
        for code in codes:
            db.execute(
                'INSERT INTO totp_recovery_codes(id,member_id,code_hash,used,created,used_at) VALUES (?,?,?,0,?,0)',
                (secrets.token_hex(16), member_id, totp.hash_recovery_code(member_id, code, key_material=key_material), now),
            )
        return codes

    def confirm_totp_setup(self, member_id, code, *, current_token=None):
        """Verify 6-digit TOTP code against pending secret, activate 2FA, and generate backup codes."""
        now = time.time()
        key_material = self._totp_key_material()
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            self._reconcile_expired_bans(db, now)
            row = db.execute(
                'SELECT approved,video_access,is_banned,ban_reason,ban_expires,totp_pending_secret,totp_pending_created,two_factor_enabled '
                'FROM members WHERE id=?',
                (member_id,),
            ).fetchone()
            if row and int(row['two_factor_enabled'] or 0):
                raise ValueError('İki aşamalı doğrulama zaten etkin. Değiştirmek için önce mevcut korumayı kapat.')
            if not row:
                raise ValueError('Hesap bulunamadı. Yeniden giriş yap.')
            if int(row['is_banned'] or 0):
                raise PermissionError(_ban_error_message(row['ban_reason'], row['ban_expires'], now=now))
            if not row['approved'] or not row['video_access']:
                raise PermissionError('Video paneline erişimin kapalı. Yöneticiye başvur.')
            if current_token and not self._verify_active_session_in_tx(db, member_id, current_token, now):
                raise ValueError('Oturum bilgilerin değişti. Sayfayı yenileyip tekrar dene.')
            pending = row['totp_pending_secret'] or ''
            pending_created = float(row['totp_pending_created'] or 0)
            if not pending or (now - pending_created) > 1800:
                raise ValueError('Kurulum anahtarı bulunamadı veya süresi doldu. Lütfen yeni QR kodu oluştur.')
            pending_plain = totp.decrypt_secret(pending, key_material=key_material)
            _, step = totp.verify_totp(pending_plain, code, for_time=now)
            encrypted_active = totp.encrypt_secret(pending_plain, key_material=key_material)
            db.execute(
                "UPDATE members SET totp_secret=?, totp_pending_secret='', totp_pending_created=0, "
                'two_factor_enabled=1, totp_last_step=? WHERE id=?',
                (encrypted_active, step, member_id),
            )
            if current_token:
                db.execute(
                    'DELETE FROM browser_sessions WHERE member_id=? AND token_hash<>?',
                    (member_id, self.digest(current_token)),
                )
            else:
                db.execute('DELETE FROM browser_sessions WHERE member_id=?', (member_id,))
            db.execute('DELETE FROM shortcut_keys WHERE member_id=?', (member_id,))
            db.execute('DELETE FROM twofa_challenges WHERE member_id=?', (member_id,))
            recovery_codes = self._replace_recovery_codes_in_tx(db, member_id, now)
            db.execute(
                'INSERT INTO membership_audit(member_id,action,created,detail) VALUES (?,?,?,?)',
                (member_id, 'totp-enable', now, 'Authenticator + 8 kurtarma kodu'),
            )
        self._invalidate_member_caches(member_id)
        return self.profile(member_id), recovery_codes

    def regenerate_recovery_codes(self, member_id, code):
        """Generate 8 fresh recovery codes after verifying an active TOTP code."""
        now = time.time()
        key_material = self._totp_key_material()
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            self._reconcile_expired_bans(db, now)
            row = db.execute(
                'SELECT approved,video_access,is_banned,ban_reason,ban_expires,two_factor_enabled,totp_secret,totp_last_step '
                'FROM members WHERE id=?',
                (member_id,),
            ).fetchone()
            if not row:
                raise ValueError('Hesap bulunamadı. Yeniden giriş yap.')
            if int(row['is_banned'] or 0):
                raise PermissionError(_ban_error_message(row['ban_reason'], row['ban_expires'], now=now))
            if not row['approved'] or not row['video_access']:
                raise PermissionError('Video paneline erişimin kapalı. Yöneticiye başvur.')
            if not int(row['two_factor_enabled'] or 0) or not (row['totp_secret'] or ''):
                raise ValueError('Kurtarma kodu oluşturmak için önce Authenticator doğrulamasını etkinleştir.')
            secret_plain = totp.decrypt_secret(row['totp_secret'], key_material=key_material)
            _, step = totp.verify_totp(
                secret_plain, code, for_time=now, last_step=int(row['totp_last_step'] or 0),
            )
            db.execute('UPDATE members SET totp_last_step=? WHERE id=?', (step, member_id))
            codes = self._replace_recovery_codes_in_tx(db, member_id, now)
            db.execute(
                'INSERT INTO membership_audit(member_id,action,created,detail) VALUES (?,?,?,?)',
                (member_id, 'recovery-rotate', now, 'Yeni 8 kurtarma kodu'),
            )
        return self.profile(member_id), codes

    def verify_member_totp_or_recovery(self, member_id, code, *, ip=''):
        """Verify either a 6-digit TOTP code or a single-use XXXX-XXXX recovery code."""
        clean = str(code or '').strip()
        if clean.isdigit() and len(clean) == 6:
            return self.verify_member_totp(member_id, clean)
        norm = totp.normalize_recovery_code(clean)
        key_material = self._totp_key_material()
        now = time.time()
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            self._reconcile_expired_bans(db, now)
            row = db.execute(
                'SELECT approved,video_access,is_banned,ban_reason,ban_expires,two_factor_enabled FROM members WHERE id=?',
                (member_id,),
            ).fetchone()
            if not row or not row['approved'] or not row['video_access']:
                raise PermissionError('Video paneline erişimin kapalı. Yöneticiye başvur.')
            if int(row['is_banned'] or 0):
                raise PermissionError(_ban_error_message(row['ban_reason'], row['ban_expires'], now=now))
            if not int(row['two_factor_enabled'] or 0):
                raise ValueError('Bu hesapta Authenticator iki aşamalı doğrulaması aktif değil.')
            rec_rows = db.execute(
                'SELECT id,code_hash FROM totp_recovery_codes WHERE member_id=? AND used=0',
                (member_id,),
            ).fetchall()
            matched_id = None
            for r in rec_rows:
                if totp.verify_recovery_code_hash(r['code_hash'], member_id, norm, key_material=key_material):
                    matched_id = r['id']
                    break
            if not matched_id:
                raise ValueError('Kurtarma kodu geçersiz veya daha önce kullanılmış.')
            db.execute('UPDATE totp_recovery_codes SET used=1, used_at=? WHERE id=?', (now, matched_id))
            detail = f'IP: {ip}' if ip else 'Kurtarma kodu ile giriş'
            db.execute(
                'INSERT INTO membership_audit(member_id,action,created,detail) VALUES (?,?,?,?)',
                (member_id, 'recovery-used', now, detail),
            )
        return 0

    def verify_member_totp(self, member_id, code):
        """Verify an active TOTP code for member_id with single-use step replay protection."""
        now = time.time()
        key_material = self._totp_key_material()
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            self._reconcile_expired_bans(db, now)
            row = db.execute(
                'SELECT approved,video_access,is_banned,ban_reason,ban_expires,two_factor_enabled,totp_secret,totp_last_step '
                'FROM members WHERE id=?',
                (member_id,),
            ).fetchone()
            if not row:
                raise ValueError('Hesap bulunamadı. Yeniden giriş yap.')
            if int(row['is_banned'] or 0):
                raise PermissionError(_ban_error_message(row['ban_reason'], row['ban_expires'], now=now))
            if not row['approved'] or not row['video_access']:
                raise PermissionError('Video paneline erişimin kapalı. Yöneticiye başvur.')
            secret = row['totp_secret'] or ''
            if not int(row['two_factor_enabled'] or 0) or not secret:
                raise ValueError('Bu hesapta Authenticator iki aşamalı doğrulaması aktif değil.')
            secret_plain = totp.decrypt_secret(secret, key_material=key_material)
            _, step = totp.verify_totp(secret_plain, code, for_time=now, last_step=int(row['totp_last_step'] or 0))
            db.execute('UPDATE members SET totp_last_step=? WHERE id=?', (step, member_id))
            return step

    def disable_totp(self, member_id, *, code=None, email_code=None, password=None, current_token=None):
        """Disable Authenticator 2FA after verifying active TOTP code or fallback email code."""
        now = time.time()
        key_material = self._totp_key_material()
        self._reconcile_expired_bans_if_due(now)
        with self.db(invalidate_cache=False) as db:
            row = db.execute(
                'SELECT email,has_password,password_hash,approved,video_access,is_banned,ban_reason,ban_expires,two_factor_enabled,totp_secret,totp_last_step '
                'FROM members WHERE id=?',
                (member_id,),
            ).fetchone()
            if not row:
                raise ValueError('Hesap bulunamadı. Yeniden giriş yap.')
            if int(row['is_banned'] or 0):
                raise PermissionError(_ban_error_message(row['ban_reason'], row['ban_expires'], now=now))
            if not row['approved'] or not row['video_access']:
                raise PermissionError('Video paneline erişimin kapalı. Yöneticiye başvur.')
        if password is not None:
            if not isinstance(password, str) or not password or len(password) > 128 or not int(row['has_password'] or 0) or not check_password_hash(row['password_hash'], password):
                raise ValueError('Mevcut şifren yanlış. Kontrol edip tekrar dene.')
        has_email_code = email_code is not None and bool(str(email_code).strip())
        if has_email_code:
            self.verify_email_code(row['email'], email_code, '2fa-disable', consume=True, member_id=member_id)
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            self._reconcile_expired_bans(db, now)
            cur_row = db.execute(
                'SELECT email,approved,video_access,is_banned,ban_reason,ban_expires,password_hash,two_factor_enabled,totp_secret,totp_last_step '
                'FROM members WHERE id=?',
                (member_id,),
            ).fetchone()
            if not cur_row:
                raise ValueError('Hesap bulunamadı.')
            if int(cur_row['is_banned'] or 0):
                raise PermissionError(_ban_error_message(cur_row['ban_reason'], cur_row['ban_expires'], now=now))
            if not cur_row['approved'] or not cur_row['video_access']:
                raise PermissionError('Video paneline erişimin kapalı. Yöneticiye başvur.')
            if not int(cur_row['two_factor_enabled'] or 0):
                raise ValueError('Bu hesapta Authenticator iki aşamalı doğrulaması zaten devre dışı.')
            if password is not None and not hmac.compare_digest(cur_row['password_hash'], row['password_hash']):
                raise ValueError('Hesap bilgilerin değişti. Sayfayı yenileyip tekrar dene.')
            if current_token and not self._verify_active_session_in_tx(db, member_id, current_token, now):
                raise ValueError('Oturum bilgilerin değişti. Sayfayı yenileyip tekrar dene.')
            if not has_email_code:
                if not (cur_row['totp_secret'] or ''):
                    raise ValueError('Doğrulama kodu geçersiz.')
                secret_plain = totp.decrypt_secret(cur_row['totp_secret'], key_material=key_material)
                totp.verify_totp(secret_plain, code, for_time=now, last_step=int(cur_row['totp_last_step'] or 0))
            cur = db.execute(
                "UPDATE members SET two_factor_enabled=0, totp_secret='', totp_pending_secret='', "
                'totp_pending_created=0, totp_last_step=0 WHERE id=?',
                (member_id,),
            )
            if cur.rowcount == 0:
                raise ValueError('Hesap bulunamadı. Yeniden giriş yap.')
            if current_token:
                db.execute(
                    'DELETE FROM browser_sessions WHERE member_id=? AND token_hash<>?',
                    (member_id, self.digest(current_token)),
                )
            else:
                db.execute('DELETE FROM browser_sessions WHERE member_id=?', (member_id,))
            db.execute('DELETE FROM shortcut_keys WHERE member_id=?', (member_id,))
            db.execute('DELETE FROM totp_recovery_codes WHERE member_id=?', (member_id,))
            db.execute('DELETE FROM twofa_challenges WHERE member_id=?', (member_id,))
            db.execute(
                'DELETE FROM email_codes WHERE email=? AND purpose IN (?,?,?,?)',
                (row['email'], f'login-2fa:{member_id}', f'login-ip:{member_id}', f'2fa-setup:{member_id}', f'2fa-disable:{member_id}'),
            )
            db.execute(
                'INSERT INTO membership_audit(member_id,action,created) VALUES (?,?,?)',
                (member_id, 'totp-disable', now),
            )
        self._invalidate_member_caches(member_id)
        return self.profile(member_id)

    def record_audit(self, member_id, action, detail=''):
        with self.db(invalidate_cache=False) as db:
            db.execute(
                'INSERT INTO membership_audit(member_id,action,created,detail) VALUES (?,?,?,?)',
                (member_id, str(action)[:64], time.time(), str(detail or '')[:200]),
            )

    def notification_prefs(self, member_id):
        with self.db(invalidate_cache=False) as db:
            row = db.execute(
                'SELECT email, notify_security_changes, notify_new_login, pref_lang FROM members WHERE id=?',
                (member_id,),
            ).fetchone()
        if not row:
            return None
        return dict(
            email=row['email'],
            notify_security_changes=bool(row['notify_security_changes']),
            notify_new_login=bool(row['notify_new_login']),
            lang=i18n.normalize_lang_choice(row['pref_lang']),
        )

    def security_overview(self, member_id, current_ip=''):
        clean_cur_ip = (current_ip or '').strip()[:64]
        labels = {
            'create': 'Hesap oluşturuldu',
            'create_oauth': 'Google ile hesap oluşturuldu',
            'profile-password': 'Şifre değiştirildi',
            'profile-email': 'E-posta adresi güncellendi',
            'reset-password-email': 'Şifre e-posta koduyla sıfırlandı',
            'password-set': 'Hesap şifresi tanımlandı',
            'totp-enable': 'Authenticator (2FA) etkinleştirildi',
            'totp-disable': 'Authenticator (2FA) devre dışı bırakıldı',
            'twofa-challenge-locked': 'Çoklu hatalı 2FA denemesi engellendi',
            'recovery-rotate': 'Kurtarma kodları yenilendi',
            'recovery-used': 'Kurtarma kodu ile giriş yapıldı',
            'login-ip-verified': 'Yeni IP e-posta ile doğrulandı',
            'trusted-ip-revoke': 'Güvenilen IP kaldırıldı',
            'trusted-ips-clear': 'Tüm güvenilen IP kayıtları temizlendi',
            'security-prefs': 'Güvenlik bildirim tercihleri güncellendi',
            'security-lockdown': 'Acil durum erişim sıfırlaması yapıldı',
            'oauth-link': 'Google hesabı bağlandı',
            'oauth-unlink': 'Google hesap bağlantısı kaldırıldı',
            'ban': 'Hesap yasaklandı',
            'unban': 'Hesap yasağı kaldırıldı',
            'ban-expired': 'Süreli yasak sona erdi',
        }
        with self.db(invalidate_cache=False) as db:
            row = db.execute(
                'SELECT has_password,notify_security_changes,notify_new_login,two_factor_enabled '
                'FROM members WHERE id=?',
                (member_id,),
            ).fetchone()
            if not row:
                raise ValueError('Hesap bulunamadı.')
            ips = db.execute(
                'SELECT ip,first_seen,last_seen FROM trusted_ips WHERE member_id=? ORDER BY last_seen DESC',
                (member_id,),
            ).fetchall()
            rec_left = db.execute(
                'SELECT COUNT(*) FROM totp_recovery_codes WHERE member_id=? AND used=0',
                (member_id,),
            ).fetchone()[0]
            google_row = db.execute(
                "SELECT 1 FROM oauth_identities WHERE provider='google' AND member_id=? LIMIT 1",
                (member_id,),
            ).fetchone()
            action_placeholders = ','.join('?' for _ in labels)
            audit_rows = db.execute(
                f'SELECT id,action,created,detail FROM membership_audit WHERE member_id=? '
                f'AND action IN ({action_placeholders}) '
                'ORDER BY created DESC, id DESC LIMIT 20',
                (member_id, *tuple(labels.keys())),
            ).fetchall()
        return dict(
            has_password=bool(row['has_password']),
            google_connected=bool(google_row),
            two_factor_enabled=bool(row['two_factor_enabled']),
            recovery_remaining=int(rec_left or 0),
            notify_security_changes=bool(row['notify_security_changes']),
            notify_new_login=bool(row['notify_new_login']),
            current_ip=clean_cur_ip,
            trusted_ips=[
                dict(
                    ip=r['ip'],
                    first_seen=r['first_seen'],
                    last_seen=r['last_seen'],
                    current=bool(clean_cur_ip and r['ip'] == clean_cur_ip),
                )
                for r in ips
            ],
            audit=[
                dict(
                    id=r['id'],
                    action=r['action'],
                    label=labels.get(r['action'], r['action']),
                    detail=_parse_audit_detail(r['detail'])[1],
                    created=r['created'],
                )
                for r in audit_rows
            ],
        )

    def revoke_trusted_ip(self, member_id, ip):
        clean = str(ip or '').strip()
        if not clean:
            raise ValueError('Geçerli bir IP seç.')
        now = time.time()
        with self.db(member_id=member_id) as db:
            db.execute('BEGIN IMMEDIATE')
            if clean == 'all':
                db.execute('DELETE FROM trusted_ips WHERE member_id=?', (member_id,))
                db.execute(
                    'INSERT INTO membership_audit(member_id,action,created,detail) VALUES (?,?,?,?)',
                    (member_id, 'trusted-ips-clear', now, ''),
                )
            else:
                cur = db.execute('DELETE FROM trusted_ips WHERE member_id=? AND ip=?', (member_id, clean))
                if cur.rowcount == 0:
                    raise ValueError('Seçilen IP kaydı bulunamadı.')
                db.execute(
                    'INSERT INTO membership_audit(member_id,action,created,detail) VALUES (?,?,?,?)',
                    (member_id, 'trusted-ip-revoke', now, clean[:64]),
                )
        return True

    def set_initial_password(self, member_id, new_password, *, current_token=None, totp_code=None):
        hashed = generate_password_hash(password_value(new_password), method='pbkdf2:sha256:1000000')
        now = time.time()
        key_material = self._totp_key_material()
        with self.db(member_id=member_id) as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute(
                'SELECT email, has_password, approved, video_access, is_banned, two_factor_enabled, totp_secret, totp_last_step '
                'FROM members WHERE id=?',
                (member_id,),
            ).fetchone()
            if not row:
                raise ValueError('Hesap bulunamadı.')
            if not row['approved'] or not row['video_access'] or int(row['is_banned'] or 0):
                raise PermissionError('Video paneline erişimin kapalı. Yöneticiye başvur.')
            if int(row['has_password'] or 0):
                raise ValueError('Hesabında zaten şifre tanımlı. Şifre değiştirme formunu kullan.')
            if current_token and not self._verify_active_session_in_tx(db, member_id, current_token, now):
                raise ValueError('Oturum bilgilerin değişti. Sayfayı yenileyip tekrar dene.')
            if int(row['two_factor_enabled'] or 0):
                secret = row['totp_secret'] or ''
                if not secret or not totp_code or not str(totp_code).strip():
                    raise ValueError('Bu işlem için Authenticator (2FA) uygulamasındaki 6 haneli kodu gir.')
                secret_plain = totp.decrypt_secret(secret, key_material=key_material)
                _, step = totp.verify_totp(secret_plain, totp_code, for_time=now, last_step=int(row['totp_last_step'] or 0))
                db.execute('UPDATE members SET totp_last_step=? WHERE id=?', (step, member_id))
            db.execute('UPDATE members SET password_hash=?, has_password=1 WHERE id=?', (hashed, member_id))
            self._invalidate_pending_reset_and_codes(db, member_id, row['email'], now)
            if current_token:
                db.execute(
                    'DELETE FROM browser_sessions WHERE member_id=? AND token_hash<>?',
                    (member_id, self.digest(current_token)),
                )
            else:
                db.execute('DELETE FROM browser_sessions WHERE member_id=?', (member_id,))
            db.execute('DELETE FROM shortcut_keys WHERE member_id=?', (member_id,))
            db.execute('DELETE FROM twofa_challenges WHERE member_id=?', (member_id,))
            db.execute('INSERT INTO membership_audit(member_id,action,created,detail) VALUES (?,?,?,?)', (member_id, 'password-set', now, ''))
        self._invalidate_member_caches(member_id)
        return self.profile(member_id)

    def link_google(self, member_id, google_email, subject, *, password=None, totp_code=None, current_token=None):
        clean_email = email_address(google_email)
        if not isinstance(subject, str) or not subject or len(subject) > 255:
            raise ValueError('Geçersiz Google kullanıcı kimliği.')
        if password is not None and not isinstance(password, str):
            raise ValueError('Mevcut şifren yanlış. Kontrol edip tekrar dene.')
        has_pw_arg = isinstance(password, str) and bool(password)
        has_totp_arg = totp_code is not None and bool(str(totp_code).strip())
        now = time.time()
        with self.db(invalidate_cache=False) as db:
            pre = db.execute(
                'SELECT email, has_password, password_hash, two_factor_enabled, approved, video_access, is_banned '
                'FROM members WHERE id=?',
                (member_id,),
            ).fetchone()
        if not pre:
            raise ValueError('Hesap bulunamadı.')
        if not pre['approved'] or not pre['video_access'] or int(pre['is_banned'] or 0):
            raise PermissionError('Video paneline erişimin kapalı. Yöneticiye başvur.')
        step_up_ok = False
        if has_pw_arg:
            if len(password) > 128 or not int(pre['has_password'] or 0) or not check_password_hash(pre['password_hash'], password):
                raise ValueError('Mevcut şifren yanlış. Kontrol edip tekrar dene.')
            step_up_ok = True
        key_material = self._totp_key_material()
        already_linked = False
        with self.db(member_id=member_id) as db:
            db.execute('BEGIN IMMEDIATE')
            member = db.execute(
                'SELECT email, has_password, password_hash, two_factor_enabled, totp_secret, totp_last_step, approved, video_access, is_banned '
                'FROM members WHERE id=?',
                (member_id,),
            ).fetchone()
            if not member:
                raise ValueError('Hesap bulunamadı.')
            if not member['approved'] or not member['video_access'] or int(member['is_banned'] or 0):
                raise PermissionError('Video paneline erişimin kapalı. Yöneticiye başvur.')
            if has_pw_arg and not hmac.compare_digest(member['password_hash'], pre['password_hash']):
                raise ValueError('Hesap bilgilerin değişti. Sayfayı yenileyip tekrar dene.')
            if current_token and not self._verify_active_session_in_tx(db, member_id, current_token, now):
                raise ValueError('Oturum bilgilerin değişti. Sayfayı yenileyip tekrar dene.')
            existing_sub = db.execute(
                "SELECT member_id FROM oauth_identities WHERE provider='google' AND subject=?",
                (subject,),
            ).fetchone()
            if existing_sub:
                if existing_sub['member_id'] == member_id:
                    already_linked = True
                else:
                    raise PermissionError('Bu Google hesabı başka bir Linkten hesabına zaten bağlı.')
            if not already_linked:
                existing_member = db.execute(
                    "SELECT 1 FROM oauth_identities WHERE provider='google' AND member_id=?",
                    (member_id,),
                ).fetchone()
                if existing_member:
                    raise ValueError('Hesabına zaten bir Google kimliği bağlı.')
                same_email = clean_email.lower() == (member['email'] or '').strip().lower()
                has_pw_member = bool(int(member['has_password'] or 0))
                has_totp_member = bool(int(member['two_factor_enabled'] or 0))
                if not same_email:
                    if has_pw_member and not step_up_ok:
                        raise ValueError('Farklı e-posta adresine sahip bir Google hesabını bağlamak için mevcut şifreni doğrulamalısın.')
                    if has_totp_member:
                        secret = member['totp_secret'] or ''
                        if not secret or not has_totp_arg:
                            raise ValueError('Bu işlem için Authenticator (2FA) uygulamasındaki 6 haneli kodu gir.')
                        secret_plain = totp.decrypt_secret(secret, key_material=key_material)
                        _, step = totp.verify_totp(secret_plain, totp_code, for_time=now, last_step=int(member['totp_last_step'] or 0))
                        db.execute('UPDATE members SET totp_last_step=? WHERE id=?', (step, member_id))
                    elif not has_pw_member:
                        raise ValueError('Farklı e-posta adresine sahip bir Google hesabını bağlamak için mevcut şifreni veya Authenticator kodunu doğrulamalısın.')
                db.execute(
                    "INSERT INTO oauth_identities(provider,subject,member_id) VALUES ('google',?,?)",
                    (subject, member_id),
                )
                if not same_email:
                    if current_token:
                        db.execute(
                            'DELETE FROM browser_sessions WHERE member_id=? AND token_hash<>?',
                            (member_id, self.digest(current_token)),
                        )
                    else:
                        db.execute('DELETE FROM browser_sessions WHERE member_id=?', (member_id,))
                    db.execute('DELETE FROM shortcut_keys WHERE member_id=?', (member_id,))
                    db.execute('DELETE FROM twofa_challenges WHERE member_id=?', (member_id,))
                db.execute(
                    'INSERT INTO membership_audit(member_id,action,created,detail) VALUES (?,?,?,?)',
                    (member_id, 'oauth-link', now, clean_email[:120]),
                )
        return self.profile(member_id)

    def unlink_google(self, member_id, *, password=None, totp_code=None, current_token=None):
        if password is not None and not isinstance(password, str):
            raise ValueError('Mevcut şifren yanlış. Kontrol edip tekrar dene.')
        has_pw_arg = isinstance(password, str) and bool(password)
        has_totp_arg = totp_code is not None and bool(str(totp_code).strip())
        now = time.time()
        with self.db(invalidate_cache=False) as db:
            pre = db.execute(
                'SELECT has_password, password_hash, two_factor_enabled, approved, video_access, is_banned '
                'FROM members WHERE id=?',
                (member_id,),
            ).fetchone()
            has_google = db.execute(
                "SELECT 1 FROM oauth_identities WHERE provider='google' AND member_id=? LIMIT 1",
                (member_id,),
            ).fetchone() is not None if pre else False
        if not pre:
            raise ValueError('Hesap bulunamadı.')
        if not pre['approved'] or not pre['video_access'] or int(pre['is_banned'] or 0):
            raise PermissionError('Video paneline erişimin kapalı. Yöneticiye başvur.')
        if not int(pre['has_password'] or 0):
            raise ValueError('Google bağlantısını kaldırmadan önce hesabın için bir şifre belirlemelisin.')
        if not has_google:
            raise ValueError('Bağlı bir Google hesabı bulunamadı.')
        if not has_pw_arg:
            raise ValueError('Google bağlantısını kaldırmak için mevcut şifreni gir.')
        if len(password) > 128 or not check_password_hash(pre['password_hash'], password):
            raise ValueError('Mevcut şifren yanlış. Kontrol edip tekrar dene.')
        key_material = self._totp_key_material()
        with self.db(member_id=member_id) as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute(
                'SELECT has_password, password_hash, two_factor_enabled, totp_secret, totp_last_step, approved, video_access, is_banned '
                'FROM members WHERE id=?',
                (member_id,),
            ).fetchone()
            if not row:
                raise ValueError('Hesap bulunamadı.')
            if not row['approved'] or not row['video_access'] or int(row['is_banned'] or 0):
                raise PermissionError('Video paneline erişimin kapalı. Yöneticiye başvur.')
            if not int(row['has_password'] or 0):
                raise ValueError('Google bağlantısını kaldırmadan önce hesabın için bir şifre belirlemelisin.')
            if not hmac.compare_digest(row['password_hash'], pre['password_hash']):
                raise ValueError('Hesap bilgilerin değişti. Sayfayı yenileyip tekrar dene.')
            if current_token and not self._verify_active_session_in_tx(db, member_id, current_token, now):
                raise ValueError('Oturum bilgilerin değişti. Sayfayı yenileyip tekrar dene.')
            if int(row['two_factor_enabled'] or 0):
                secret = row['totp_secret'] or ''
                if not secret or not has_totp_arg:
                    raise ValueError('Bu işlem için Authenticator (2FA) uygulamasındaki 6 haneli kodu gir.')
                secret_plain = totp.decrypt_secret(secret, key_material=key_material)
                _, step = totp.verify_totp(secret_plain, totp_code, for_time=now, last_step=int(row['totp_last_step'] or 0))
                db.execute('UPDATE members SET totp_last_step=? WHERE id=?', (step, member_id))
            cur = db.execute(
                "DELETE FROM oauth_identities WHERE provider='google' AND member_id=?",
                (member_id,),
            )
            if cur.rowcount == 0:
                raise ValueError('Bağlı bir Google hesabı bulunamadı.')
            db.execute('DELETE FROM twofa_challenges WHERE member_id=?', (member_id,))
            db.execute(
                'INSERT INTO membership_audit(member_id,action,created,detail) VALUES (?,?,?,?)',
                (member_id, 'oauth-unlink', now, ''),
            )
        return self.profile(member_id)

    def update_security_notifications(self, member_id, *, notify_security_changes=None, notify_new_login=None):
        updates = {}
        if notify_security_changes is not None:
            if not isinstance(notify_security_changes, bool):
                raise ValueError('Geçersiz bildirim tercihi.')
            updates['notify_security_changes'] = int(notify_security_changes)
        if notify_new_login is not None:
            if not isinstance(notify_new_login, bool):
                raise ValueError('Geçersiz bildirim tercihi.')
            updates['notify_new_login'] = int(notify_new_login)
        if not updates:
            return self.profile(member_id)
        now = time.time()
        assigns = ', '.join(f'{k}=?' for k in updates)
        with self.db(member_id=member_id) as db:
            db.execute('BEGIN IMMEDIATE')
            cur = db.execute(
                'UPDATE members SET ' + assigns + ' WHERE id=? AND approved=1 AND video_access=1 AND is_banned=0',
                (*updates.values(), member_id),
            )
            if cur.rowcount == 0:
                raise ValueError('Hesap bulunamadı.')
            db.execute('INSERT INTO membership_audit(member_id,action,created,detail) VALUES (?,?,?,?)', (member_id, 'security-prefs', now, ''))
        return self.profile(member_id)

    def security_lockdown(self, member_id, detail=''):
        """Revoke all browser sessions, trusted IPs, pending 2FA challenges, shortcut tokens, and (if password-backed) OAuth links."""
        now = time.time()
        with self.db(member_id=member_id) as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT email, has_password FROM members WHERE id=?', (member_id,)).fetchone()
            if not row:
                raise ValueError('Hesap bulunamadı.')
            db.execute('DELETE FROM browser_sessions WHERE member_id=?', (member_id,))
            db.execute('DELETE FROM trusted_ips WHERE member_id=?', (member_id,))
            db.execute('DELETE FROM shortcut_keys WHERE member_id=?', (member_id,))
            db.execute('DELETE FROM twofa_challenges WHERE member_id=?', (member_id,))
            self._invalidate_pending_reset_and_codes(db, member_id, row['email'], now)
            if int(row['has_password'] or 0):
                db.execute('DELETE FROM oauth_identities WHERE member_id=?', (member_id,))
            db.execute(
                'INSERT INTO membership_audit(member_id,action,created,detail) VALUES (?,?,?,?)',
                (member_id, 'security-lockdown', now, str(detail or '')[:120]),
            )
        self._invalidate_member_caches(member_id)
        return row['email']

    def revoke_session(self, member_id, token_hash=None):
        with self.db(member_id=member_id) as db:
            db.execute('BEGIN IMMEDIATE')
            if token_hash is None:
                db.execute('DELETE FROM browser_sessions WHERE member_id=?', (member_id,))
                db.execute('DELETE FROM shortcut_keys WHERE member_id=?', (member_id,))
                db.execute('DELETE FROM twofa_challenges WHERE member_id=?', (member_id,))
            elif isinstance(token_hash, (list, tuple, set)):
                clean_hashes = [str(h) for h in token_hash if isinstance(h, str) and re.fullmatch(r'[a-f0-9]{64}', h)]
                if clean_hashes:
                    placeholders = ','.join('?' for _ in clean_hashes)
                    db.execute(
                        f'DELETE FROM browser_sessions WHERE member_id=? AND token_hash IN ({placeholders})',
                        (member_id, *clean_hashes),
                    )
            else:
                db.execute('DELETE FROM browser_sessions WHERE member_id=? AND token_hash=?', (member_id,token_hash))

    def logout(self, token):
        if token and len(token) <= 128:
            token_hash = self.digest(token)
            with self.db(invalidate_cache=False) as db:
                db.execute('BEGIN IMMEDIATE')
                db.execute('DELETE FROM browser_sessions WHERE token_hash=?', (token_hash,))
            with self._cache_lock:
                self._auth_cache.pop(token_hash, None)

    def member_email(self, member_id):
        """Return email address for member_id, or None."""
        with self.db(invalidate_cache=False) as db:
            row = db.execute('SELECT email FROM members WHERE id=?', (member_id,)).fetchone()
        return row['email'] if row else None

    def listing(self):
        now = time.time()
        self._reconcile_expired_bans_if_due(now)
        with self.db(invalidate_cache=False) as db:
            has_due_sub = db.execute(
                "SELECT 1 FROM subscriptions WHERE plan='plus' AND billing_cycle='monthly' "
                "AND current_period_end > 0 AND current_period_end <= ? LIMIT 1",
                (now,),
            ).fetchone()
        if has_due_sub:
            self.reconcile_due_subscriptions(now=now)
        with self.db(invalidate_cache=False) as db:
            rows = [dict(row) for row in db.execute('''WITH sess_agg AS (
                    SELECT member_id, COUNT(*) AS sessions
                    FROM browser_sessions
                    WHERE expires IS NULL OR expires>?
                    GROUP BY member_id
                ),
                job_agg AS (
                    SELECT member_id, COALESCE(SUM(downloaded),0) AS downloads,
                        SUM(CASE WHEN status='error' THEN 1 ELSE 0 END) AS errors
                    FROM job_metrics GROUP BY member_id
                ),
                xfer_agg AS (
                    SELECT member_id, COALESCE(SUM(bytes),0) AS traffic_bytes
                    FROM transfer_events GROUP BY member_id
                ),
                hist_agg AS (
                    SELECT member_id, COUNT(*) AS history_count
                    FROM download_history GROUP BY member_id
                ),
                oauth_agg AS (
                    SELECT member_id, 1 AS oauth_google
                    FROM oauth_identities WHERE provider='google' GROUP BY member_id
                )
                SELECT m.id,m.email,m.display_name,m.username,m.approved,m.video_access,m.is_vip,m.is_admin,m.is_banned,m.ban_reason,m.banned_at,m.ban_expires,m.two_factor_enabled,m.email_verified,m.profile_public,m.created_ip,m.created,m.last_login,
                COALESCE(sub.plan, CASE WHEN m.is_vip=1 THEN 'plus' ELSE 'free' END) AS subscription_plan,
                COALESCE(sub.status, 'active') AS subscription_status,
                COALESCE(sub.provider, CASE WHEN m.is_vip=1 THEN 'admin_grant' ELSE 'none' END) AS subscription_provider,
                COALESCE(sub.billing_cycle, 'none') AS subscription_cycle,
                COALESCE(sub.current_period_end, 0) AS subscription_period_end,
                COALESCE(sub.cancel_at_period_end, 0) AS cancel_at_period_end,
                COALESCE(s.sessions, 0) AS sessions,
                COALESCE(j.downloads, 0) AS downloads,
                COALESCE(j.errors, 0) AS errors,
                COALESCE(t.traffic_bytes, 0) AS traffic_bytes,
                COALESCE(h.history_count, 0) AS history_count,
                COALESCE(o.oauth_google, 0) AS oauth_google,
                CASE WHEN sk.member_id IS NOT NULL THEN 1 ELSE 0 END AS shortcut_linked
                FROM members m
                LEFT JOIN subscriptions sub ON sub.member_id=m.id
                LEFT JOIN sess_agg s ON s.member_id=m.id
                LEFT JOIN job_agg j ON j.member_id=m.id
                LEFT JOIN xfer_agg t ON t.member_id=m.id
                LEFT JOIN hist_agg h ON h.member_id=m.id
                LEFT JOIN oauth_agg o ON o.member_id=m.id
                LEFT JOIN shortcut_keys sk ON sk.member_id=m.id
                ORDER BY m.is_admin DESC,m.is_banned,m.approved,m.is_vip DESC,m.created DESC''', (now,))]
        return rows

    def _invalidate_member_caches(self, member_id):
        with self._cache_lock:
            self._member_cache.pop(member_id, None)
            self._profile_cache.pop(member_id, None)
            self._entitlements_cache.pop(member_id, None)
            for cache, idx in ((self._auth_cache, 2), (self._shortcut_cache, 1)):
                dead = [k for k, v in cache.items() if v and len(v) > idx and v[idx].get('id') == member_id]
                for k in dead:
                    cache.pop(k, None)

    def revoke_member_sessions(self, member_id, *, actor_id=''):
        """Revoke every active browser session for member_id."""
        detail = f'actor:{actor_id}' if actor_id else ''
        with self.db(invalidate_cache=False) as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT id FROM members WHERE id=?', (member_id,)).fetchone()
            if not row:
                raise ValueError('Üyelik bulunamadı.')
            cur = db.execute('DELETE FROM browser_sessions WHERE member_id=?', (member_id,))
            db.execute('DELETE FROM twofa_challenges WHERE member_id=?', (member_id,))
            db.execute('INSERT INTO membership_audit(member_id,action,detail,created) VALUES (?,?,?,?)',
                       (member_id, 'admin-revoke-sessions', detail[:200], time.time()))
            count = cur.rowcount
        self._invalidate_member_caches(member_id)
        return count

    def admin_overview_extras(self, tz_offset=-180):
        """Return extended platform/member/error/audit summaries for the protected admin console."""
        now = time.time()
        offset_min = max(-840, min(840, int(tz_offset)))
        local_tz = timezone(timedelta(minutes=-offset_min))
        today_local = datetime.fromtimestamp(now, local_tz).date()
        start_local = datetime.combine(today_local - timedelta(days=13), datetime.min.time(), tzinfo=local_tz)
        since_14d = start_local.timestamp()
        since_30d = now - 30 * 86400
        since_7d = now - 7 * 86400
        since_24h = now - 86400
        self._reconcile_expired_bans_if_due(now)
        with self.db(invalidate_cache=False) as db:
            counts = dict(db.execute('''SELECT
                COUNT(*) AS total_members,
                COALESCE(SUM(CASE WHEN approved=0 THEN 1 ELSE 0 END), 0) AS pending_members,
                COALESCE(SUM(CASE WHEN approved=1 AND video_access=1 AND is_admin=1 AND is_banned=0 THEN 1 ELSE 0 END), 0) AS admin_members,
                COALESCE(SUM(CASE WHEN is_banned=1 THEN 1 ELSE 0 END), 0) AS banned_members,
                COALESCE(SUM(CASE WHEN approved=1 AND video_access=0 AND is_banned=0 THEN 1 ELSE 0 END), 0) AS blocked_members,
                COALESCE(SUM(CASE WHEN is_vip=1 AND approved=1 AND is_banned=0 THEN 1 ELSE 0 END), 0) AS vip_members,
                COALESCE(SUM(CASE WHEN two_factor_enabled=1 THEN 1 ELSE 0 END), 0) AS two_factor_members,
                COALESCE(SUM(CASE WHEN email_verified=1 THEN 1 ELSE 0 END), 0) AS verified_emails,
                COALESCE(SUM(CASE WHEN profile_public=1 THEN 1 ELSE 0 END), 0) AS public_profiles
                FROM members''').fetchone())
            counts['active_sessions'] = int(db.execute(
                'SELECT COUNT(*) FROM browser_sessions WHERE expires IS NULL OR expires>?', (now,),
            ).fetchone()[0] or 0)
            counts['oauth_members'] = int(db.execute(
                'SELECT COUNT(DISTINCT member_id) FROM oauth_identities',
            ).fetchone()[0] or 0)
            counts['shortcut_members'] = int(db.execute(
                'SELECT COUNT(*) FROM shortcut_keys',
            ).fetchone()[0] or 0)
            counts['trusted_ip_count'] = int(db.execute(
                'SELECT COUNT(*) FROM trusted_ips',
            ).fetchone()[0] or 0)
            counts['active_rate_limits'] = int(db.execute(
                'SELECT COUNT(*) FROM auth_limits WHERE (expires > 0 AND expires > ?) OR (expires <= 0 AND started >= ?)',
                (now, now - 86400),
            ).fetchone()[0] or 0)
            counts['pending_email_codes'] = int(db.execute(
                'SELECT COUNT(*) FROM email_codes WHERE verified=0 AND expires>?', (now,),
            ).fetchone()[0] or 0)
            counts['expired_auth_artifacts'] = int(
                (db.execute(
                    'SELECT COUNT(*) FROM auth_limits WHERE (expires > 0 AND expires <= ?) OR (expires <= 0 AND started < ?)',
                    (now, now - 86400),
                ).fetchone()[0] or 0)
                + (db.execute('SELECT COUNT(*) FROM email_codes WHERE expires<=?', (now,)).fetchone()[0] or 0)
            )

            sub_rows = db.execute('''SELECT
                COALESCE(sub.plan, CASE WHEN m.is_vip=1 THEN 'plus' ELSE 'free' END) AS plan,
                COALESCE(sub.provider, CASE WHEN m.is_vip=1 THEN 'admin_grant' ELSE 'none' END) AS provider,
                COALESCE(sub.cancel_at_period_end, 0) AS canceling,
                COUNT(*) AS cnt
                FROM members m LEFT JOIN subscriptions sub ON sub.member_id=m.id
                GROUP BY 1, 2, 3''').fetchall()
            plan_breakdown = {'free': 0, 'plus_self': 0, 'plus_canceling': 0, 'plus_admin': 0}
            for sr in sub_rows:
                if sr['plan'] == 'plus':
                    if sr['provider'] == 'admin_grant':
                        plan_breakdown['plus_admin'] += int(sr['cnt'] or 0)
                    elif sr['canceling']:
                        plan_breakdown['plus_canceling'] += int(sr['cnt'] or 0)
                    else:
                        plan_breakdown['plus_self'] += int(sr['cnt'] or 0)
                else:
                    plan_breakdown['free'] += int(sr['cnt'] or 0)
            counts['plus_canceling'] = plan_breakdown['plus_canceling']

            mode_rows = db.execute(
                'SELECT LOWER(COALESCE(mode, "video")) AS mode, COUNT(*) AS cnt FROM job_metrics GROUP BY 1'
            ).fetchall()
            mode_breakdown = {'video': 0, 'audio': 0, 'photo': 0}
            for mr in mode_rows:
                m_key = mr['mode']
                if m_key == 'audio':
                    mode_breakdown['audio'] += int(mr['cnt'] or 0)
                elif m_key in ('photo', 'photos', 'image'):
                    mode_breakdown['photo'] += int(mr['cnt'] or 0)
                else:
                    mode_breakdown['video'] += int(mr['cnt'] or 0)

            sess_client_rows = db.execute(
                "SELECT LOWER(COALESCE(client_type, 'web')) AS ct, COUNT(*) AS cnt "
                "FROM browser_sessions WHERE expires IS NULL OR expires>? GROUP BY 1",
                (now,),
            ).fetchall()
            client_breakdown = {
                'web': 0,
                'extension': 0,
                'shortcut': int(counts['shortcut_members'] or 0),
                'guest': 0,
            }
            for cr in sess_client_rows:
                ct = cr['ct']
                cnt = int(cr['cnt'] or 0)
                if ct == 'extension':
                    client_breakdown['extension'] += cnt
                elif ct == 'shortcut':
                    client_breakdown['shortcut'] += cnt
                else:
                    client_breakdown['web'] += cnt

            windows = {}
            for label, cutoff in (('24h', since_24h), ('7d', since_7d), ('30d', since_30d)):
                jm = db.execute(
                    '''SELECT COUNT(*) AS jobs,
                        COALESCE(SUM(CASE WHEN status='complete' THEN 1 ELSE 0 END), 0) AS completed,
                        COALESCE(SUM(CASE WHEN status='error' THEN 1 ELSE 0 END), 0) AS errors,
                        COALESCE(SUM(downloaded), 0) AS downloads,
                        COALESCE(SUM(CASE WHEN status='complete' THEN size ELSE 0 END), 0) AS prepared_bytes
                    FROM job_metrics WHERE created>=?''',
                    (cutoff,),
                ).fetchone()
                tx = db.execute(
                    'SELECT COALESCE(SUM(bytes), 0) FROM transfer_events WHERE created>=?',
                    (cutoff,),
                ).fetchone()[0]
                new_members = db.execute(
                    'SELECT COUNT(*) FROM members WHERE created>=?',
                    (cutoff,),
                ).fetchone()[0]
                windows[label] = {
                    'jobs': int(jm['jobs'] or 0),
                    'completed': int(jm['completed'] or 0),
                    'errors': int(jm['errors'] or 0),
                    'downloads': int(jm['downloads'] or 0),
                    'prepared_bytes': int(jm['prepared_bytes'] or 0),
                    'traffic_bytes': int(tx or 0),
                    'new_members': int(new_members or 0),
                }

            recent_downloads = [dict(row) for row in db.execute(
                '''SELECT d.job_id, d.member_id, COALESCE(m.email, '(silinmiş)') AS email,
                    d.title, d.platform, d.url, d.quality, d.mode, d.media_type, d.size, d.downloaded
                FROM download_history d LEFT JOIN members m ON m.id=d.member_id
                ORDER BY d.downloaded DESC LIMIT 40''',
            )]
            recent_errors = [dict(row) for row in db.execute(
                '''SELECT j.job_id, j.member_id, m.email, j.platform, j.mode, j.error, j.created
                FROM job_metrics j LEFT JOIN members m ON m.id=j.member_id
                WHERE j.status='error' ORDER BY j.created DESC LIMIT 50''',
            )]
            err_7d_rows = db.execute(
                '''SELECT job_id, platform, error, created
                FROM job_metrics WHERE status='error' AND created>=?
                ORDER BY created DESC''',
                (since_7d,),
            ).fetchall()
            grouped_errors = {}
            for er in err_7d_rows:
                plat = er['platform'] or '-'
                raw_err = str(er['error'] or '').strip()
                err_key = _normalize_error_key(raw_err)
                g_id = (plat, err_key.casefold())
                created_ts = float(er['created'] or 0)
                bucket = grouped_errors.get(g_id)
                if bucket is None:
                    bucket = {
                        'platform': plat,
                        'error_key': err_key,
                        'sample_error': (raw_err or err_key)[:240],
                        'count_24h': 0,
                        'count_7d': 0,
                        'last_seen': created_ts,
                        'sample_job_id': er['job_id'],
                    }
                    grouped_errors[g_id] = bucket
                bucket['count_7d'] += 1
                if created_ts >= since_24h:
                    bucket['count_24h'] += 1
                if created_ts > bucket['last_seen']:
                    bucket['last_seen'] = created_ts
                    bucket['sample_job_id'] = er['job_id']
                    if raw_err:
                        bucket['sample_error'] = raw_err[:240]
            error_groups = sorted(
                grouped_errors.values(),
                key=lambda item: (-item['count_7d'], -item['count_24h'], -item['last_seen']),
            )[:15]

            active_2fa_challenges = int(db.execute(
                'SELECT COUNT(*) FROM twofa_challenges WHERE consumed=0 AND expires>?',
                (now,),
            ).fetchone()[0] or 0)
            limit_rows = db.execute(
                'SELECT key, count, started FROM auth_limits '
                'WHERE (expires > 0 AND expires > ?) OR (expires <= 0 AND started >= ?) '
                'ORDER BY count DESC, started DESC LIMIT 25',
                (now, now - 86400),
            ).fetchall()
            rate_limits = _resolve_rate_limits(db, limit_rows)

            recent_audit = [dict(row) for row in db.execute(
                '''SELECT a.id, a.member_id,
                    CASE WHEN a.member_id IS NULL THEN
                        CASE WHEN a.action = 'admin-delete' THEN '(silinmiş)' ELSE '(sistem)' END
                    ELSE COALESCE(m.email, '(silinmiş)') END AS email,
                    a.action, COALESCE(a.detail, '') AS detail, a.created
                FROM membership_audit a LEFT JOIN members m ON m.id=a.member_id
                ORDER BY a.created DESC, a.id DESC LIMIT 80''',
            )]
            _enrich_audit_rows(db, recent_audit)
            metric_rows = db.execute(
                'SELECT created, status, downloaded, size FROM job_metrics WHERE created>=?', (since_14d,),
            ).fetchall()
        day_buckets = {}
        for i in range(14):
            d_key = (today_local - timedelta(days=13 - i)).isoformat()
            day_buckets[d_key] = {'date': d_key, 'jobs': 0, 'completed': 0, 'errors': 0, 'downloads': 0, 'prepared_bytes': 0}
        for r in metric_rows:
            d_key = datetime.fromtimestamp(float(r['created']), local_tz).date().isoformat()
            b = day_buckets.get(d_key)
            if not b:
                continue
            b['jobs'] += 1
            if r['status'] == 'complete':
                b['completed'] += 1
                b['prepared_bytes'] += int(r['size'] or 0)
            elif r['status'] == 'error':
                b['errors'] += 1
            if r['downloaded']:
                b['downloads'] += 1
        return {
            'counts': counts,
            'windows': windows,
            'breakdowns': {
                'plans': plan_breakdown,
                'modes': mode_breakdown,
                'clients': client_breakdown,
                'cache_hits': {'cached': 0, 'cold': 0},
            },
            'daily_14d': list(day_buckets.values()),
            'recent_downloads': recent_downloads,
            'recent_errors': recent_errors,
            'error_groups': error_groups,
            'guests_and_limits': {
                'active_guest_jobs': 0,
                'guest_jobs_24h': 0,
                'member_jobs_24h': windows['24h']['jobs'],
                'active_2fa_challenges': active_2fa_challenges,
                'rate_limits': rate_limits,
            },
            'recent_audit': recent_audit,
        }

    def admin_member_detail(self, member_id):
        """Return full diagnostic record, active sessions, trusted IPs, history, and events for member_id."""
        now = time.time()
        with self.db(invalidate_cache=False) as db:
            row = db.execute(
                '''SELECT m.id,m.email,m.display_name,m.username,m.bio,m.profile_public,
                    m.approved,m.video_access,m.is_vip,m.is_admin,m.is_banned,m.ban_reason,
                    m.banned_at,m.ban_expires,m.two_factor_enabled,m.email_verified,
                    m.shortcut_mode,m.created_ip,m.created,m.last_login,
                    COALESCE(sub.plan, CASE WHEN m.is_vip=1 THEN 'plus' ELSE 'free' END) AS subscription_plan,
                    COALESCE(sub.status, 'active') AS subscription_status,
                    COALESCE(sub.provider, CASE WHEN m.is_vip=1 THEN 'admin_grant' ELSE 'none' END) AS subscription_provider,
                    COALESCE(sub.billing_cycle, 'none') AS subscription_cycle,
                    COALESCE(sub.current_period_start, 0) AS subscription_period_start,
                    COALESCE(sub.current_period_end, 0) AS subscription_period_end,
                    COALESCE(sub.cancel_at_period_end, 0) AS cancel_at_period_end
                FROM members m LEFT JOIN subscriptions sub ON sub.member_id=m.id
                WHERE m.id=?''',
                (member_id,),
            ).fetchone()
            if not row:
                return None
            member = dict(row)
            sessions = [dict(r) for r in db.execute(
                '''SELECT substr(token_hash, 1, 12) AS session_id, remember, expires, created,
                    COALESCE(last_seen, created) AS last_seen,
                    COALESCE(device, '') AS device, COALESCE(ip, '') AS ip,
                    COALESCE(client_type, 'web') AS client_type
                FROM browser_sessions
                WHERE member_id=? AND (expires IS NULL OR expires>?)
                ORDER BY COALESCE(last_seen, created) DESC''',
                (member_id, now),
            )]
            trusted_ips = [dict(r) for r in db.execute(
                'SELECT ip, first_seen, last_seen FROM trusted_ips WHERE member_id=? ORDER BY last_seen DESC',
                (member_id,),
            )]
            oauth = [r['provider'] for r in db.execute(
                'SELECT provider FROM oauth_identities WHERE member_id=? ORDER BY provider',
                (member_id,),
            )]
            sc_row = db.execute(
                'SELECT created, last_seen FROM shortcut_keys WHERE member_id=?',
                (member_id,),
            ).fetchone()
            usage_row = db.execute(
                '''SELECT COUNT(*) AS jobs_total,
                    COALESCE(SUM(CASE WHEN status='complete' THEN 1 ELSE 0 END), 0) AS completed,
                    COALESCE(SUM(CASE WHEN status='error' THEN 1 ELSE 0 END), 0) AS errors,
                    COALESCE(SUM(downloaded), 0) AS downloads,
                    COALESCE(SUM(CASE WHEN status='complete' THEN size ELSE 0 END), 0) AS prepared_bytes
                FROM job_metrics WHERE member_id=?''',
                (member_id,),
            ).fetchone()
            tx_bytes = int(db.execute(
                'SELECT COALESCE(SUM(bytes), 0) FROM transfer_events WHERE member_id=?',
                (member_id,),
            ).fetchone()[0] or 0)
            recent_downloads = [dict(r) for r in db.execute(
                '''SELECT job_id, title, platform, url, quality, mode, media_type, size, downloaded
                FROM download_history WHERE member_id=? ORDER BY downloaded DESC LIMIT 25''',
                (member_id,),
            )]
            recent_jobs = [dict(r) for r in db.execute(
                '''SELECT job_id, platform, status, mode, size, elapsed, error, downloaded, created
                FROM job_metrics WHERE member_id=? ORDER BY created DESC LIMIT 25''',
                (member_id,),
            )]
            recent_audit = [dict(r) for r in db.execute(
                '''SELECT id, action, COALESCE(detail, '') AS detail, created
                FROM membership_audit WHERE member_id=? ORDER BY created DESC, id DESC LIMIT 30''',
                (member_id,),
            )]
            _enrich_audit_rows(db, recent_audit)
            sub_events = [dict(r) for r in db.execute(
                '''SELECT event_type, from_plan, to_plan, provider, note, created
                FROM subscription_events WHERE member_id=? ORDER BY created DESC LIMIT 20''',
                (member_id,),
            )]
        usage = dict(usage_row)
        usage['traffic_bytes'] = tx_bytes
        return {
            'member': member,
            'sessions': sessions,
            'trusted_ips': trusted_ips,
            'oauth_providers': oauth,
            'shortcut': {
                'linked': sc_row is not None,
                'created': sc_row['created'] if sc_row else None,
                'last_seen': sc_row['last_seen'] if sc_row else None,
                'last_client_version': None,
            },
            'usage': usage,
            'recent_downloads': recent_downloads,
            'recent_jobs': recent_jobs,
            'recent_audit': recent_audit,
            'subscription_events': sub_events,
        }

    def admin_search(self, query):
        """Search members and audit records for the admin quick-search palette."""
        q = str(query or '').strip()[:120]
        if not q:
            return {'members': [], 'audit': []}
        with self.db(invalidate_cache=False) as db:
            member_rows = db.execute(
                '''SELECT id, email, display_name, username, is_vip, is_admin, is_banned, approved, video_access
                FROM members
                WHERE instr(searchfold(email), searchfold(?)) > 0
                   OR instr(searchfold(display_name), searchfold(?)) > 0
                   OR instr(searchfold(username), searchfold(?)) > 0
                   OR instr(searchfold(id), searchfold(?)) > 0
                   OR instr(searchfold(created_ip), searchfold(?)) > 0
                ORDER BY is_admin DESC, is_vip DESC, created DESC
                LIMIT 8''',
                (q, q, q, q, q),
            ).fetchall()
            members = [
                {
                    'id': r['id'],
                    'email': r['email'],
                    'display_name': r['display_name'] or '',
                    'username': r['username'] or '',
                    'is_vip': bool(r['is_vip']),
                    'is_admin': bool(r['is_admin']),
                    'is_banned': bool(r['is_banned']),
                    'approved': bool(r['approved']),
                    'video_access': bool(r['video_access']),
                }
                for r in member_rows
            ]
            audit_rows = [dict(r) for r in db.execute(
                '''SELECT a.id, a.member_id,
                    CASE WHEN a.member_id IS NULL THEN
                        CASE WHEN a.action = 'admin-delete' THEN '(silinmiş)' ELSE '(sistem)' END
                    ELSE COALESCE(m.email, '(silinmiş)') END AS email,
                    a.action, COALESCE(a.detail, '') AS detail, a.created
                FROM membership_audit a LEFT JOIN members m ON m.id = a.member_id
                WHERE instr(searchfold(a.action), searchfold(?)) > 0
                   OR instr(searchfold(COALESCE(a.detail, '')), searchfold(?)) > 0
                   OR instr(searchfold(COALESCE(m.email, '')), searchfold(?)) > 0
                   OR EXISTS (
                       SELECT 1 FROM members am
                       WHERE instr(searchfold(am.email), searchfold(?)) > 0
                         AND instr(COALESCE(a.detail, ''), 'actor:' || am.id) > 0
                   )
                ORDER BY a.created DESC, a.id DESC
                LIMIT 6''',
                (q, q, q, q),
            )]
            _enrich_audit_rows(db, audit_rows)
            audit = [
                {
                    'id': r['id'],
                    'email': r['email'],
                    'actor_email': r['actor_email'],
                    'action': r['action'],
                    'note': r['note'],
                    'created': r['created'],
                }
                for r in audit_rows
            ]
        return {'members': members, 'audit': audit}

    def wal_checkpoint(self):
        """Run PRAGMA wal_checkpoint(TRUNCATE) on members.sqlite3 and report reclaimed WAL bytes."""
        wal_path = self.path + '-wal'
        try:
            before = int(os.path.getsize(wal_path))
        except OSError:
            before = 0
        with self.db(invalidate_cache=False) as db:
            row = db.execute('PRAGMA wal_checkpoint(TRUNCATE)').fetchone()
        try:
            after = int(os.path.getsize(wal_path))
        except OSError:
            after = 0
        return {
            'before_bytes': before,
            'after_bytes': after,
            'reclaimed_bytes': max(0, before - after),
            'busy': int(row[0]) if row else 0,
            'log_frames': int(row[1]) if row else 0,
            'checkpointed_frames': int(row[2]) if row else 0,
        }

    def revoke_single_session(self, member_id, session_prefix, *, actor_id=''):
        """Revoke one active browser session matching token_hash prefix for member_id."""
        if not isinstance(session_prefix, str) or not re.fullmatch(r'[a-f0-9]{10,16}', session_prefix):
            raise ValueError('Geçersiz oturum kimliği.')
        detail = f'actor:{actor_id} | {session_prefix}' if actor_id else session_prefix
        with self.db(invalidate_cache=False) as db:
            db.execute('BEGIN IMMEDIATE')
            cur = db.execute(
                'DELETE FROM browser_sessions WHERE member_id=? AND substr(token_hash, 1, ?)=?',
                (member_id, len(session_prefix), session_prefix),
            )
            if cur.rowcount:
                db.execute('INSERT INTO membership_audit(member_id,action,detail,created) VALUES (?,?,?,?)',
                           (member_id, 'admin-revoke-session', detail[:200], time.time()))
            count = cur.rowcount
        if count:
            self._invalidate_member_caches(member_id)
        return count

    def remove_trusted_ip(self, member_id, ip, *, actor_id=''):
        """Remove a trusted IP record for member_id."""
        clean_ip = str(ip or '').strip()[:64]
        if not clean_ip:
            raise ValueError('Geçerli bir IP adresi gir.')
        detail = f'actor:{actor_id} | {clean_ip}' if actor_id else clean_ip
        with self.db(invalidate_cache=False) as db:
            db.execute('BEGIN IMMEDIATE')
            cur = db.execute('DELETE FROM trusted_ips WHERE member_id=? AND ip=?', (member_id, clean_ip))
            if cur.rowcount:
                db.execute('INSERT INTO membership_audit(member_id,action,detail,created) VALUES (?,?,?,?)',
                           (member_id, 'admin-untrust-ip', detail[:200], time.time()))
            return cur.rowcount > 0

    def revoke_shortcut_key(self, member_id, *, actor_id=''):
        """Revoke the iOS Shortcut token for member_id."""
        detail = f'actor:{actor_id}' if actor_id else ''
        with self.db(invalidate_cache=False) as db:
            db.execute('BEGIN IMMEDIATE')
            cur = db.execute('DELETE FROM shortcut_keys WHERE member_id=?', (member_id,))
            if cur.rowcount:
                db.execute('INSERT INTO membership_audit(member_id,action,detail,created) VALUES (?,?,?,?)',
                           (member_id, 'admin-revoke-shortcut', detail[:200], time.time()))
            removed = cur.rowcount > 0
        if removed:
            self._invalidate_member_caches(member_id)
        return removed

    def purge_expired_auth_artifacts(self):
        """Delete expired auth rate-limit buckets, stale verification codes, and expired 2FA challenges."""
        now = time.time()
        with self.db(invalidate_cache=False) as db:
            db.execute('BEGIN IMMEDIATE')
            c1 = db.execute(
                'DELETE FROM auth_limits WHERE (expires > 0 AND expires <= ?) OR (expires <= 0 AND started < ?)',
                (now, now - 86400),
            ).rowcount
            c2 = db.execute('DELETE FROM email_codes WHERE expires<=?', (now,)).rowcount
            c3 = db.execute('DELETE FROM twofa_challenges WHERE expires<=? OR consumed=1', (now,)).rowcount
            c4 = db.execute('DELETE FROM password_reset_tokens WHERE expires<=? OR (used=1 AND created<?)', (now, now - 3600)).rowcount
            return int(c1 or 0) + int(c2 or 0) + int(c3 or 0) + int(c4 or 0)

    def manage(self, member_id, action, reason='', duration_seconds=0, *, actor_id=''):
        if action not in ('approve', 'grant', 'revoke', 'grant_vip', 'revoke_vip', 'grant_admin', 'revoke_admin', 'ban', 'unban', 'delete'):
            raise ValueError('Geçersiz üyelik işlemi.')
        clean_reason = str(reason or '').strip()[:240]
        dur = max(0, int(duration_seconds or 0))
        now = time.time()
        detail_parts = []
        if actor_id:
            detail_parts.append(f'actor:{actor_id}')
        if clean_reason:
            detail_parts.append(clean_reason)
        audit_detail = ' | '.join(detail_parts)[:200]
        with self.db(invalidate_cache=False) as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute(
                'SELECT id,email,approved,video_access,is_banned,pre_ban_video_access FROM members WHERE id=?',
                (member_id,),
            ).fetchone()
            if not row:
                raise ValueError('Üyelik bulunamadı. Listeyi yenile.')
            if action == 'delete':
                self._purge_member(db, member_id, row['email'])
                if actor_id:
                    db.execute(
                        'INSERT INTO membership_audit(member_id,action,detail,created) VALUES (?,?,?,?)',
                        (None, 'admin-delete', f'actor:{actor_id} | target:{member_id}'[:200], now),
                    )
            elif action == 'approve':
                db.execute(
                    "UPDATE members SET approved=1,video_access=1,pre_ban_video_access=1,is_banned=0,ban_reason='',banned_at=0,ban_expires=0 WHERE id=?",
                    (member_id,),
                )
            elif action == 'grant':
                if not row['approved']:
                    raise ValueError('Önce üyeliği onayla.')
                if int(row['is_banned'] or 0):
                    raise ValueError('Yasaklı üyeye erişim açmadan önce yasağı kaldırmalısın.')
                db.execute('UPDATE members SET video_access=1,pre_ban_video_access=1 WHERE id=?', (member_id,))
            elif action == 'revoke':
                db.execute('UPDATE members SET video_access=0,pre_ban_video_access=0 WHERE id=?', (member_id,))
            elif action == 'grant_vip':
                if not row['approved']:
                    raise ValueError('Önce üyeliği onayla.')
                if int(row['is_banned'] or 0):
                    raise ValueError('Yasaklı üyeye önce yasağı kaldırmalısın.')
                subscriptions.admin_set_plus(db, member_id, True)
            elif action == 'revoke_vip':
                subscriptions.admin_set_plus(db, member_id, False)
            elif action == 'grant_admin':
                if not row['approved']:
                    raise ValueError('Önce üyeliği onayla.')
                if int(row['is_banned'] or 0):
                    raise ValueError('Yasaklı üyeye önce yasağı kaldırmalısın.')
                db.execute('UPDATE members SET is_admin=1,video_access=1,pre_ban_video_access=1 WHERE id=?', (member_id,))
            elif action == 'revoke_admin':
                db.execute('UPDATE members SET is_admin=0 WHERE id=?', (member_id,))
            elif action == 'ban':
                ban_expires = (now + dur) if dur > 0 else 0.0
                saved_access = int(row['pre_ban_video_access']) if int(row['is_banned'] or 0) else int(row['video_access'] or 0)
                db.execute(
                    'UPDATE members SET is_banned=1,ban_reason=?,banned_at=?,ban_expires=?,pre_ban_video_access=?,video_access=0,is_admin=0 WHERE id=?',
                    (clean_reason, now, ban_expires, saved_access, member_id),
                )
            elif action == 'unban':
                db.execute(
                    "UPDATE members SET is_banned=0,ban_reason='',banned_at=0,ban_expires=0,video_access=pre_ban_video_access WHERE id=?",
                    (member_id,),
                )
            if action in ('revoke', 'ban'):
                db.execute('DELETE FROM browser_sessions WHERE member_id=?', (member_id,))
                db.execute('DELETE FROM shortcut_keys WHERE member_id=?', (member_id,))
                db.execute('DELETE FROM twofa_challenges WHERE member_id=?', (member_id,))
                self._invalidate_pending_reset_and_codes(db, member_id, row['email'], now)
            if action != 'delete':
                db.execute(
                    'INSERT INTO membership_audit(member_id,action,detail,created) VALUES (?,?,?,?)',
                    (member_id, action, audit_detail, now),
                )
        self._invalidate_member_caches(member_id)

    def record_download(self, member_id, job_id, job):
        # Range requests and download-manager retries must not create duplicate rows.
        media_type = 'image' if job.get('media_type') == 'image' else 'video'
        keys = ('clip_start', 'clip_end', 'subtitle_mode', 'subtitle_lang', 'sponsorblock',
                'audio_format', 'loudnorm', 'embed_cover', 'mute_audio', 'clip_format', 'audio_lang')
        options = {key: job[key] for key in keys if job.get(key) is not None}
        if job.get('platform') == 'X' and type(job.get('selected_video')) is int:
            options['video_index'] = job['selected_video']
        with self.db(invalidate_cache=False) as db:
            db.execute('UPDATE job_metrics SET downloaded=1 WHERE job_id=? AND member_id=?',(job_id,member_id))
            db.execute('''INSERT OR IGNORE INTO download_history
                (job_id,member_id,title,platform,url,thumbnail,quality,size,downloaded,mode,download_name,media_type,prepare_options)
                SELECT ?,id,?,?,?,?,?,?,?,?,?,?,? FROM members WHERE id=?''',
                (job_id, job['title'], job['platform'], job['url'], job.get('thumbnail'),
                 str(job.get('quality') or 'best'), job['size'], time.time(), job.get('mode','video'),
                 job.get('download_name',''), media_type, json.dumps(options), member_id))

    def history_item(self, member_id, job_id):
        with self.db() as db:
            row=db.execute('SELECT * FROM download_history WHERE member_id=? AND job_id=?',(member_id,job_id)).fetchone()
        return dict(row) if row else None

    def download_history(self, member_id, offset=0, query='', platform='all', since=0, kind='all', limit=50):
        page_size = max(1, min(100, int(limit or 50)))
        where='member_id=?';args=[member_id]
        if query:
            where+=' AND instr(searchfold(title),searchfold(?))>0';args.append(query[:150])
        if platform!='all':
            where+=' AND platform=?';args.append(platform)
        if since:
            where+=' AND downloaded>=?';args.append(since)
        if kind == 'image':
            where += " AND media_type='image'"
        elif kind != 'all':
            where += " AND media_type <> 'image' AND mode=?"; args.append(kind)
        with self.db(invalidate_cache=False) as db:
            rows=db.execute('SELECT job_id,title,platform,url,thumbnail,quality,size,downloaded,mode,download_name,media_type FROM download_history WHERE '+where+
                f' ORDER BY downloaded DESC,job_id DESC LIMIT {page_size + 1} OFFSET ?',args+[offset]).fetchall()
        return [dict(row) for row in rows[:page_size]],len(rows)>page_size

    def history_matches(self, member_id, urls):
        clean = [u for u in dict.fromkeys(urls or ()) if isinstance(u, str) and u][:50]
        if not member_id or not clean:
            return {}
        placeholders = ','.join('?' for _ in clean)
        with self.db(invalidate_cache=False) as db:
            rows = db.execute(
                f'SELECT url, title, quality, mode, downloaded, size FROM download_history '
                f'WHERE member_id=? AND url IN ({placeholders}) ORDER BY downloaded DESC',
                [member_id, *clean],
            ).fetchall()
        matches = {}
        for row in rows:
            u = row['url']
            if u not in matches:
                matches[u] = dict(
                    title=row['title'] or '',
                    quality=row['quality'] or '',
                    mode=row['mode'] or 'video',
                    downloaded=row['downloaded'],
                    size=row['size'],
                )
        return matches
