"""SQLite accounts and revocable browser sessions for the video panel."""
import hashlib
import hmac
import os
import secrets
import sqlite3
import threading
import time
import re
from contextlib import contextmanager

from werkzeug.security import generate_password_hash, check_password_hash

import subscriptions

COOKIE = 'video_auth'
COOKIE_DAYS = 400
SESSION_ACTIVITY_INTERVAL = 300
SHORTCUT_MODES = ('ask', 'exact', 'smart', 'best', '720')
THEME_CHOICES = ('dark', 'light', 'system')
MODE_CHOICES = ('video', 'audio')
VIDEO_QUALITY_CHOICES = ('', 'best', '360', '480', '720', '1080', '1440', '2160')
AUDIO_QUALITY_CHOICES = ('', '128', '192', '320')
LATEST_SHORTCUT_VERSION = 16
RESERVED_USERNAMES = frozenset({
    'api', 'static', 'indir', 'profil', 'ayarlar', 'gecmis', 'gizlilik',
    'kullanim-sartlari', 'desktop-auth', 'robots.txt', 'sw.js', 'admin',
    'root', 'akis', 'linkten', 'system', 'support', 'destek', 'help', 'yardim',
    'login', 'register', 'logout', 'oauth', 'health', 'favicon.ico',
})
_USERNAME_RE = re.compile(r'^[a-z0-9][a-z0-9._-]{1,28}[a-z0-9]$')
_CODE_SECRET = (os.environ.get('SESSION_SECRET') or '').encode() or secrets.token_bytes(32)


def _search_fold(value):
    return (value or '').casefold().replace('i\u0307', 'i').replace('ı', 'i')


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


def _code_hash(email, code):
    return hmac.new(_CODE_SECRET, (email + ':' + str(code)).encode(), hashlib.sha256).hexdigest()


def email_address(value):
    if not isinstance(value, str):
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
        self._conn = None
        self._auth_cache = {}
        self._shortcut_cache = {}
        self._member_cache = {}
        self._vip_cache = {}
        self._entitlements_cache = {}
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
                CREATE TABLE IF NOT EXISTS shortcut_keys (
                    member_id TEXT PRIMARY KEY REFERENCES members(id) ON DELETE CASCADE,
                    token_hash TEXT UNIQUE NOT NULL, created REAL NOT NULL, last_seen REAL);
                CREATE TABLE IF NOT EXISTS download_history (
                    job_id TEXT PRIMARY KEY,
                    member_id TEXT NOT NULL REFERENCES members(id) ON DELETE CASCADE,
                    title TEXT NOT NULL, platform TEXT NOT NULL, url TEXT NOT NULL,
                    thumbnail TEXT, quality TEXT, size INTEGER NOT NULL, downloaded REAL NOT NULL);
                CREATE INDEX IF NOT EXISTS history_member_date ON download_history(member_id, downloaded DESC);
                CREATE TABLE IF NOT EXISTS job_metrics (
                    job_id TEXT PRIMARY KEY,member_id TEXT NOT NULL REFERENCES members(id) ON DELETE CASCADE,
                    platform TEXT NOT NULL,created REAL NOT NULL,status TEXT NOT NULL DEFAULT 'queued',
                    mode TEXT NOT NULL DEFAULT 'video',size INTEGER NOT NULL DEFAULT 0,
                    elapsed REAL,error TEXT,downloaded INTEGER NOT NULL DEFAULT 0);
                CREATE INDEX IF NOT EXISTS metrics_member ON job_metrics(member_id);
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
                CREATE TABLE IF NOT EXISTS oauth_identities (
                    provider TEXT NOT NULL, subject TEXT NOT NULL,
                    member_id TEXT NOT NULL REFERENCES members(id) ON DELETE CASCADE,
                    PRIMARY KEY(provider,subject));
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
                ('prefs_updated', 'REAL NOT NULL DEFAULT 0'),
                ('avatar_version', 'INTEGER NOT NULL DEFAULT 0'),
                ('username', "TEXT NOT NULL DEFAULT ''"),
                ('bio', "TEXT NOT NULL DEFAULT ''"),
                ('profile_public', 'INTEGER NOT NULL DEFAULT 0'),
                ('public_stats', 'INTEGER NOT NULL DEFAULT 1'),
                ('is_vip', 'INTEGER NOT NULL DEFAULT 0'),
            ):
                if name not in member_columns:
                    db.execute('ALTER TABLE members ADD COLUMN ' + name + ' ' + definition)
            db.execute("CREATE UNIQUE INDEX IF NOT EXISTS members_username ON members(username) WHERE username <> ''")
            columns={row[1] for row in db.execute('PRAGMA table_info(browser_sessions)')}
            for name in ('device','last_seen'):
                if name not in columns:
                    db.execute('ALTER TABLE browser_sessions ADD COLUMN '+name+(' REAL' if name=='last_seen' else ' TEXT'))
            if 'mode' not in {row[1] for row in db.execute('PRAGMA table_info(download_history)')}:
                db.execute("ALTER TABLE download_history ADD COLUMN mode TEXT NOT NULL DEFAULT 'video'")
            history_columns={row[1] for row in db.execute('PRAGMA table_info(download_history)')}
            for name, definition in [
                ('download_name', "TEXT NOT NULL DEFAULT ''"),
                ('media_type', "TEXT NOT NULL DEFAULT 'video'"),
            ]:
                if name not in history_columns:
                    db.execute('ALTER TABLE download_history ADD COLUMN '+name+' '+definition)
            db.execute('''INSERT OR IGNORE INTO job_metrics(job_id,member_id,platform,created,status,mode,size,downloaded)
                SELECT job_id,member_id,platform,downloaded,'complete',mode,size,1 FROM download_history''')
            subscriptions.ensure_schema(db)

    @contextmanager
    def db(self, *, invalidate_cache=True):
        with self._lock:
            if os.name != 'nt':
                if self._conn is None:
                    self._conn = sqlite3.connect(self.path, timeout=10, check_same_thread=False)
                    self._conn.row_factory = sqlite3.Row
                    self._conn.create_function('searchfold', 1, _search_fold)
                    self._conn.execute('PRAGMA journal_mode=WAL')
                    self._conn.execute('PRAGMA synchronous=NORMAL')
                    self._conn.execute('PRAGMA cache_size=-8000')
                    self._conn.execute('PRAGMA foreign_keys=ON')
                before = self._conn.total_changes
                try:
                    with self._conn:
                        yield self._conn
                finally:
                    if invalidate_cache and self._conn.total_changes != before:
                        self._clear_caches()
                return
            db = sqlite3.connect(self.path, timeout=10)
            db.row_factory = sqlite3.Row
            db.create_function('searchfold', 1, _search_fold)
            db.execute('PRAGMA foreign_keys=ON')
            before = db.total_changes
            try:
                with db:
                    yield db
            finally:
                if invalidate_cache and db.total_changes != before:
                    self._clear_caches()
                db.close()

    def _clear_caches(self):
        self._auth_cache.clear()
        self._shortcut_cache.clear()
        self._member_cache.clear()
        self._vip_cache.clear()
        self._entitlements_cache.clear()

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
        with self.db() as db:
            totals=dict(db.execute('''SELECT COUNT(*) AS jobs,COALESCE(SUM(status='complete'),0) AS completed,
                COALESCE(SUM(status='error'),0) AS errors,COALESCE(SUM(status='cancelled'),0) AS cancelled,
                COALESCE(SUM(downloaded),0) AS downloads,COALESCE(SUM(CASE WHEN status='complete' THEN size ELSE 0 END),0) AS prepared_bytes
                FROM job_metrics''').fetchone())
            totals['traffic_bytes']=db.execute('SELECT COALESCE(SUM(bytes),0) FROM transfer_events').fetchone()[0]
            totals['vip_members']=db.execute('SELECT COUNT(*) FROM members WHERE is_vip=1 AND approved=1 AND video_access=1').fetchone()[0]
            users=[dict(row) for row in db.execute('''SELECT m.id,m.email,m.is_vip,
                (SELECT COALESCE(SUM(downloaded),0) FROM job_metrics j WHERE j.member_id=m.id) AS downloads,
                (SELECT COUNT(*) FROM job_metrics j WHERE j.member_id=m.id AND j.status='error') AS errors,
                (SELECT COALESCE(SUM(bytes),0) FROM transfer_events t WHERE t.member_id=m.id) AS traffic_bytes
                FROM members m ORDER BY traffic_bytes DESC,email''')]
            errors=[dict(row) for row in db.execute('''SELECT m.email,j.platform,j.error,j.created
                FROM job_metrics j JOIN members m ON m.id=j.member_id WHERE j.status='error' ORDER BY j.created DESC LIMIT 15''')]
            platforms=[dict(row) for row in db.execute('''SELECT platform,COUNT(*) AS jobs,
                SUM(status='complete') AS completed,SUM(status='error') AS errors,
                AVG(CASE WHEN status='complete' THEN elapsed END) AS average_seconds
                FROM job_metrics GROUP BY platform ORDER BY platform''')]
        return dict(totals=totals,users=users,errors=errors,platforms=platforms)

    def limited(self, operation, identity, maximum, seconds, amount=1):
        key = hashlib.sha256((operation + ':' + identity).encode()).hexdigest()
        now = time.time()
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            db.execute('DELETE FROM auth_limits WHERE started < ?', (now - 86400,))
            row = db.execute('SELECT * FROM auth_limits WHERE key=?', (key,)).fetchone()
            if row and now - row['started'] < seconds:
                if row['count'] + amount > maximum:
                    return True
                db.execute('UPDATE auth_limits SET count=count+? WHERE key=?', (amount,key))
            else:
                if amount > maximum:return True
                db.execute('INSERT OR REPLACE INTO auth_limits VALUES (?,?,?)', (key, amount, now))
        return False

    def create(self, email, password, approved=False, ip='', code=None):
        email = email_address(email)
        validated_password = password_value(password)
        ip = (ip or '').strip()
        with self.db() as db:
            if db.execute('SELECT 1 FROM members WHERE email=?', (email,)).fetchone():
                raise ValueError('Bu e-posta ile zaten bir üyelik var. Giriş yap veya yöneticiye başvur.')
            if ip:
                count = db.execute('SELECT COUNT(*) FROM members WHERE created_ip=?', (ip,)).fetchone()[0]
                if count >= 2:
                    raise ValueError('Bu IP adresinden en fazla 2 hesap oluşturulabilir.')
        if code is not None:
            self.verify_email_code(email, code, 'register', consume=True)
            approved = True
        hashed = generate_password_hash(validated_password, method='pbkdf2:sha256:1000000')
        member_id = secrets.token_hex(16)
        now = time.time()
        try:
            with self.db() as db:
                db.execute('BEGIN IMMEDIATE')
                if ip:
                    count = db.execute('SELECT COUNT(*) FROM members WHERE created_ip=?', (ip,)).fetchone()[0]
                    if count >= 2:
                        raise ValueError('Bu IP adresinden en fazla 2 hesap oluşturulabilir.')
                db.execute('INSERT INTO members(id,email,password_hash,approved,video_access,created,created_ip,email_verified) VALUES (?,?,?,?,?,?,?,?)',
                           (member_id, email, hashed, int(approved), int(approved), now, ip, int(approved)))
                db.execute('INSERT INTO membership_audit(member_id,action,created) VALUES (?,?,?)', (member_id, 'create', now))
        except sqlite3.IntegrityError:
            raise ValueError('Bu e-posta ile zaten bir üyelik var. Giriş yap veya yöneticiye başvur.')
        return member_id

    @staticmethod
    def code_scope(purpose, member_id=None):
        if purpose in ('change-email', 'delete-account') and isinstance(member_id, str) and re.fullmatch(r'[a-f0-9]{32}', member_id):
            return purpose + ':' + member_id
        if purpose not in ('register', 'reset'):
            raise ValueError('Geçersiz doğrulama türü.')
        return purpose

    def create_email_code(self, email, purpose, member_id=None):
        purpose = self.code_scope(purpose, member_id)
        email = email_address(email)
        now = time.time()
        with self.db() as db:
            existing = db.execute('SELECT id FROM members WHERE email=?', (email,)).fetchone()
            if purpose == 'register' and existing:
                raise ValueError('Bu e-posta adresiyle zaten kayıtlı bir hesap var.')
            if purpose == 'reset' and not existing:
                raise ValueError('Bu e-posta adresine ait bir hesap bulunamadı.')
            if purpose.startswith('change-email:') and existing:
                raise ValueError('Bu e-posta kullanılamıyor. Farklı bir adres dene.')
            recent = db.execute('SELECT created FROM email_codes WHERE email=? AND purpose=? ORDER BY created DESC LIMIT 1',
                                (email, purpose)).fetchone()
            if recent and (now - recent['created']) < 60:
                remaining = int(60 - (now - recent['created']))
                raise ValueError(f'Yeni bir kod istemeden önce lütfen {remaining} saniye bekle.')
            hourly_count = db.execute('SELECT COUNT(*) FROM email_codes WHERE email=? AND created > ?',
                                      (email, now - 3600)).fetchone()[0]
            if hourly_count >= 5:
                raise ValueError('Bu e-posta için saatlik kod isteme sınırına ulaşıldı. Lütfen daha sonra tekrar dene.')
            code = f"{secrets.randbelow(900000) + 100000}"
            code_hash = _code_hash(email, code)
            code_id = secrets.token_hex(16)
            expires = now + 900
            db.execute('INSERT INTO email_codes(id, email, code_hash, purpose, attempts, expires, created, verified) VALUES (?,?,?,?,?,?,?,?)',
                       (code_id, email, code_hash, purpose, 0, expires, now, 0))
            db.execute('DELETE FROM email_codes WHERE email=? AND (expires < ? OR verified = 1)', (email, now))
            return code

    def rollback_email_code(self, email, purpose, member_id=None):
        """Remove the newest unverified email code if outbound SMTP delivery fails."""
        try:
            scoped = self.code_scope(purpose, member_id)
            clean_email = email_address(email)
        except ValueError:
            return
        with self.db() as db:
            row = db.execute(
                'SELECT id FROM email_codes WHERE email=? AND purpose=? AND verified=0 ORDER BY created DESC LIMIT 1',
                (clean_email, scoped),
            ).fetchone()
            if row:
                db.execute('DELETE FROM email_codes WHERE id=?', (row['id'],))

    def verify_email_code(self, email, code, purpose, consume=True, member_id=None):
        purpose = self.code_scope(purpose, member_id)
        email = email_address(email)
        code = str(code or '').strip()
        if len(code) != 6 or not code.isdigit():
            raise ValueError('Doğrulama kodu 6 haneli bir sayı olmalıdır.')
        now = time.time()
        error = None
        with self.db() as db:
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
                    db.execute('UPDATE email_codes SET verified=1 WHERE id=?', (row['id'],))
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
        with self.db() as db:
            member = db.execute('SELECT id FROM members WHERE email=?', (email,)).fetchone()
            if not member:
                raise ValueError('Hesap bulunamadı.')
        self.verify_email_code(email, code, 'reset', consume=True)
        hashed = generate_password_hash(validated_password, method='pbkdf2:sha256:1000000')
        now = time.time()
        with self.db() as db:
            member = db.execute('SELECT id FROM members WHERE email=?', (email,)).fetchone()
            if not member:
                raise ValueError('Hesap bulunamadı.')
            member_id = member['id']
            db.execute('UPDATE members SET password_hash=?,email_verified=1 WHERE id=?', (hashed, member_id))
            db.execute('DELETE FROM browser_sessions WHERE member_id=?', (member_id,))
            db.execute('DELETE FROM shortcut_keys WHERE member_id=?', (member_id,))
            db.execute('INSERT INTO membership_audit(member_id, action, created) VALUES (?,?,?)', (member_id, 'reset-password-email', now))
        with self._lock:
            self._member_cache.pop(member_id, None)
        return True

    def _purge_member(self, db, member_id, email):
        """Delete a member and every row that can identify them. Caller owns the transaction."""
        db.execute('DELETE FROM members WHERE id=?', (member_id,))
        if email:
            db.execute('DELETE FROM email_codes WHERE email=?', (email,))
        db.execute('DELETE FROM email_codes WHERE purpose IN (?,?)', ('change-email:' + member_id, 'delete-account:' + member_id))
        db.execute('DELETE FROM membership_audit WHERE member_id=?', (member_id,))
        for operation, identity in (
            ('job-budget', 'member:' + member_id),
            ('spotify-budget', 'member:' + member_id),
            ('profile-update', member_id),
            ('preferences-update', member_id),
            ('avatar-update', member_id),
            ('shortcut-key', member_id),
            ('account-delete', member_id),
            ('account-export', member_id),
            ('subscription-action', member_id),
            ('subscription-mail', member_id),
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

    def delete_self(self, member_id, password=None, *, code=None, oauth_verified=False):
        """Delete an account after verifying password, fresh Google login, or email code for OAuth accounts."""
        with self.db() as db:
            row = db.execute('SELECT id,email,password_hash FROM members WHERE id=?', (member_id,)).fetchone()
            has_oauth = db.execute('SELECT 1 FROM oauth_identities WHERE member_id=? LIMIT 1', (member_id,)).fetchone() is not None
        if not row:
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
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            current = db.execute('SELECT email,password_hash FROM members WHERE id=?', (member_id,)).fetchone()
            if not current or not hmac.compare_digest(current['password_hash'], row['password_hash']):
                raise ValueError('Hesap bilgilerin değişti. Sayfayı yenileyip tekrar dene.')
            email = current['email']
            self._purge_member(db, member_id, email)
        return email

    def maintenance(self):
        """Drop short-lived security rows, expired sessions, stale queues, and old audit records."""
        now = time.time()
        with self.db() as db:
            db.execute('DELETE FROM browser_sessions WHERE expires IS NOT NULL AND expires < ?', (now,))
            db.execute('DELETE FROM auth_limits WHERE started < ?', (now - 2 * 86400,))
            db.execute('DELETE FROM email_codes WHERE expires < ? OR created < ?', (now - 86400, now - 7 * 86400))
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

    def set_password(self, email, password):
        """Administrative password reset. Revokes every existing session and shortcut key."""
        email = email_address(email)
        hashed = generate_password_hash(password_value(password), method='pbkdf2:sha256:1000000')
        with self.db() as db:
            row = db.execute('SELECT id FROM members WHERE email=?', (email,)).fetchone()
            if not row:
                raise ValueError('Bu e-posta ile kayıtlı bir üyelik yok.')
            member_id = row['id']
            db.execute('UPDATE members SET password_hash=? WHERE id=?', (hashed, member_id))
            db.execute('DELETE FROM browser_sessions WHERE member_id=?', (member_id,))
            db.execute('DELETE FROM shortcut_keys WHERE member_id=?', (member_id,))
            db.execute('INSERT INTO membership_audit(member_id,action,created) VALUES (?,?,?)',
                       (member_id, 'admin-reset-password', time.time()))
        return member_id

    def clear_limit(self, operation, identity):
        with self.db() as db:
            db.execute('DELETE FROM auth_limits WHERE key=?', (self.digest(operation+':'+identity),))

    def authorized(self, member_id):
        now = time.time()
        with self._lock:
            cached = self._member_cache.get(member_id)
            if cached is not None and cached[0] <= now < cached[0] + 5.0:
                return cached[1]
            with self.db() as db:
                ok = db.execute('SELECT 1 FROM members WHERE id=? AND approved=1 AND video_access=1', (member_id,)).fetchone() is not None
            self._member_cache[member_id] = (now, ok)
            return ok

    def is_vip(self, member_id):
        return bool(self.entitlements(member_id).get('is_plus'))

    def subscription(self, member_id, *, now=None):
        """Return reconciled normalized subscription details for a member."""
        ts = time.time() if now is None else float(now)
        with self.db() as db:
            member = db.execute(
                'SELECT id, approved, video_access, is_vip FROM members WHERE id=?',
                (member_id,),
            ).fetchone()
            if not member:
                raise ValueError('Hesap bulunamadı. Yeniden giriş yap.')
            subscriptions.reconcile_row(db, member_id, now=ts)
            row = db.execute('SELECT * FROM subscriptions WHERE member_id=?', (member_id,)).fetchone()
            sub = subscriptions.format_subscription(row, now=ts)
            if not member['approved'] or not member['video_access']:
                sub = subscriptions.format_subscription(None, now=ts)
            return sub

    def entitlements(self, member_id, *, now=None):
        """Return cached quota and feature entitlements for a member."""
        ts = time.time() if now is None else float(now)
        use_cache = now is None
        with self._lock:
            if use_cache:
                cached = self._entitlements_cache.get(member_id)
                if cached is not None and cached[0] <= ts < cached[0] + 5.0:
                    return dict(cached[1])
            with self.db() as db:
                member = db.execute(
                    'SELECT approved, video_access, is_vip FROM members WHERE id=?',
                    (member_id,),
                ).fetchone()
                if not member or not member['approved'] or not member['video_access']:
                    ent = subscriptions.get_entitlements(None)
                else:
                    subscriptions.reconcile_row(db, member_id, now=ts)
                    row = db.execute('SELECT * FROM subscriptions WHERE member_id=?', (member_id,)).fetchone()
                    if row:
                        sub = subscriptions.format_subscription(row, now=ts)
                    elif int(member['is_vip'] or 0):
                        sub = {'is_plus': True, 'is_admin_grant': True}
                    else:
                        sub = None
                    ent = subscriptions.get_entitlements(sub)
            if use_cache:
                self._entitlements_cache[member_id] = (ts, ent)
                self._vip_cache[member_id] = (ts, bool(ent['is_plus']))
            return dict(ent)

    def reconcile_due_subscriptions(self, *, now=None):
        """Process all monthly subscriptions whose period has elapsed."""
        ts = time.time() if now is None else float(now)
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            return subscriptions.reconcile_due(db, now=ts)

    def activate_plus(self, member_id, *, now=None):
        ts = time.time() if now is None else float(now)
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            member = db.execute('SELECT approved, video_access FROM members WHERE id=?', (member_id,)).fetchone()
            if not member or not member['approved'] or not member['video_access']:
                raise PermissionError('Hesabın aktif değil.')
            return subscriptions.activate_plus(db, member_id, now=ts)

    def cancel_plus(self, member_id, *, now=None):
        ts = time.time() if now is None else float(now)
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            member = db.execute('SELECT approved, video_access FROM members WHERE id=?', (member_id,)).fetchone()
            if not member or not member['approved'] or not member['video_access']:
                raise PermissionError('Hesabın aktif değil.')
            return subscriptions.cancel_plus(db, member_id, now=ts)

    def resume_plus(self, member_id, *, now=None):
        ts = time.time() if now is None else float(now)
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            member = db.execute('SELECT approved, video_access FROM members WHERE id=?', (member_id,)).fetchone()
            if not member or not member['approved'] or not member['video_access']:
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

    def issue_session(self, member_id, remember=True, device=''):
        """Issue a new browser session for an already-authorized member without re-hashing."""
        token = secrets.token_urlsafe(32)
        now = time.time()
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            current = db.execute('SELECT approved,video_access FROM members WHERE id=?', (member_id,)).fetchone()
            if not current or not current['approved'] or not current['video_access']:
                raise PermissionError('Video paneline erişimin kapalı. Yöneticiye başvur.')
            db.execute('DELETE FROM browser_sessions WHERE expires IS NOT NULL AND expires < ?', (now,))
            db.execute('INSERT INTO browser_sessions(token_hash,member_id,remember,expires,created,device,last_seen) VALUES (?,?,?,?,?,?,?)',
                       (self.digest(token), member_id, int(remember), None if remember else now + 43200, now, (device or '')[:250], now))
            db.execute('UPDATE members SET last_login=? WHERE id=?', (now, member_id))
        return token

    def login(self, email, password, remember, device=''):
        email = email_address(email)
        if not isinstance(password, str) or len(password) > 128:
            raise ValueError('E-posta veya şifre yanlış.')
        with self.db() as db:
            row = db.execute('SELECT * FROM members WHERE email=?', (email,)).fetchone()
        valid = check_password_hash(row['password_hash'] if row else self.dummy, password)
        if not row or not valid:
            raise ValueError('E-posta veya şifre yanlış.')
        if not row['approved']:
            raise PermissionError('Üyeliğin yönetici onayı bekliyor. Onaydan sonra giriş yapabilirsin.')
        if not row['video_access']:
            raise PermissionError('Video paneline erişimin kapalı. Yöneticiye başvur.')
        token = secrets.token_urlsafe(32)
        now = time.time()
        with self.db() as db:
            # Recheck authorization inside the write transaction: approval may have changed during hashing.
            db.execute('BEGIN IMMEDIATE')
            current = db.execute('SELECT approved,video_access FROM members WHERE id=?', (row['id'],)).fetchone()
            if not current or not current['approved'] or not current['video_access']:
                raise PermissionError('Video paneline erişimin kapalı. Yöneticiye başvur.')
            db.execute('DELETE FROM browser_sessions WHERE expires IS NOT NULL AND expires < ?', (now,))
            db.execute('INSERT INTO browser_sessions(token_hash,member_id,remember,expires,created,device,last_seen) VALUES (?,?,?,?,?,?,?)',
                       (self.digest(token), row['id'], int(remember), None if remember else now + 43200, now, device[:250], now))
            db.execute('UPDATE members SET last_login=? WHERE id=?', (now, row['id']))
        return token

    def login_oauth(self, email, subject, display_name='', remember=True, device='', ip=''):
        email = email_address(email)
        if not isinstance(subject, str) or not subject or len(subject) > 255:
            raise ValueError('Geçersiz Google kullanıcı kimliği.')
        # Pre-compute random placeholder password hash outside the SQLite BEGIN IMMEDIATE write lock.
        fallback_hash = generate_password_hash(secrets.token_urlsafe(32), method='pbkdf2:sha256:1000000')
        now = time.time()
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT m.* FROM members m JOIN oauth_identities o ON o.member_id=m.id '
                             "WHERE o.provider='google' AND o.subject=?", (subject,)).fetchone()
            linked = row is not None
            if not linked:
                row = db.execute('SELECT * FROM members WHERE email=?', (email,)).fetchone()
                if row and db.execute("SELECT 1 FROM oauth_identities WHERE provider='google' AND member_id=?",
                                      (row['id'],)).fetchone():
                    raise PermissionError('Bu hesap farklı bir Google kimliğine bağlı. Mevcut giriş yöntemini kullan.')
            if not row:
                ip = (ip or '').strip()
                if ip:
                    count = db.execute('SELECT COUNT(*) FROM members WHERE created_ip=?', (ip,)).fetchone()[0]
                    if count >= 2:
                        raise ValueError('Bu IP adresinden en fazla 2 hesap oluşturulabilir.')
                member_id = secrets.token_hex(16)
                name = (display_name or '').strip()[:80]
                db.execute('INSERT INTO members(id,email,password_hash,approved,video_access,created,created_ip,display_name,email_verified) VALUES (?,?,?,?,?,?,?,?,?)',
                           (member_id, email, fallback_hash, 1, 1, now, ip, name, 1))
                db.execute('INSERT INTO membership_audit(member_id,action,created) VALUES (?,?,?)', (member_id, 'create_oauth', now))
                row = db.execute('SELECT * FROM members WHERE id=?', (member_id,)).fetchone()
            if not row['approved']:
                raise PermissionError('Üyeliğin yönetici onayı bekliyor. Onaydan sonra giriş yapabilirsin.')
            if not row['video_access']:
                raise PermissionError('Video paneline erişimin kapalı. Yöneticiye başvur.')
            if not linked:
                # First verified Google login revokes sessions established before
                # the link. Legacy unverified address changes must also lose the
                # previous owner's password and shortcut keys.
                db.execute('DELETE FROM browser_sessions WHERE member_id=?', (row['id'],))
                db.execute('DELETE FROM shortcut_keys WHERE member_id=?', (row['id'],))
                if not row['email_verified']:
                    db.execute('UPDATE members SET password_hash=?,email_verified=1 WHERE id=?', (fallback_hash, row['id']))
                db.execute('INSERT INTO oauth_identities(provider,subject,member_id) VALUES (?,?,?)',
                           ('google', subject, row['id']))
            token = secrets.token_urlsafe(32)
            current = db.execute('SELECT approved,video_access FROM members WHERE id=?', (row['id'],)).fetchone()
            if not current or not current['approved'] or not current['video_access']:
                raise PermissionError('Video paneline erişimin kapalı. Yöneticiye başvur.')
            db.execute('DELETE FROM browser_sessions WHERE expires IS NOT NULL AND expires < ?', (now,))
            db.execute('INSERT INTO browser_sessions(token_hash,member_id,remember,expires,created,device,last_seen) VALUES (?,?,?,?,?,?,?)',
                       (self.digest(token), row['id'], int(remember), None if remember else now + 43200, now, device[:250], now))
            db.execute('UPDATE members SET last_login=? WHERE id=?', (now, row['id']))
        return token

    @staticmethod
    def digest(token):
        return hashlib.sha256(token.encode()).hexdigest()

    def authenticate(self, token):
        if not token or len(token) > 128:
            return None
        token_hash = self.digest(token)
        now = time.time()
        with self._lock:
            cached = self._auth_cache.get(token_hash)
            if cached is not None and cached[0] <= now < cached[0] + 5.0 and (cached[1] is None or cached[1] > now):
                return dict(cached[2])
            with self.db(invalidate_cache=False) as db:
                row = db.execute('''SELECT m.id,m.email,m.display_name,m.is_vip,s.remember,s.expires,s.last_seen FROM browser_sessions s
                    JOIN members m ON m.id=s.member_id WHERE s.token_hash=? AND m.approved=1 AND m.video_access=1
                    AND (s.expires IS NULL OR s.expires>?)''', (token_hash, now)).fetchone()
                # Track activity without writing SQLite on every polling request.
                # Only an authenticated, enabled account may touch its session.
                if row and (row['last_seen'] is None or row['last_seen'] <= now - SESSION_ACTIVITY_INTERVAL):
                    db.execute('UPDATE browser_sessions SET last_seen=? WHERE token_hash=?', (now, token_hash))
            if not row:
                self._auth_cache.pop(token_hash, None)
                return None
            user = dict(id=row['id'], email=row['email'], display_name=row['display_name'], is_vip=bool(row['is_vip']), remember=row['remember'])
            self._auth_cache[token_hash] = (now, row['expires'], user)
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
        with self._lock:
            cached = self._shortcut_cache.get(token_hash)
            if cached is not None and cached[0] <= now < cached[0] + 5.0:
                return dict(cached[1])
            with self.db(invalidate_cache=False) as db:
                row = db.execute('''SELECT m.id,m.email,m.shortcut_mode,m.is_vip FROM shortcut_keys k JOIN members m ON m.id=k.member_id
                    WHERE k.token_hash=? AND m.approved=1 AND m.video_access=1''', (token_hash,)).fetchone()
                if row:
                    db.execute('UPDATE shortcut_keys SET last_seen=? WHERE member_id=? AND (last_seen IS NULL OR last_seen<?)',
                               (now, row['id'], now - SESSION_ACTIVITY_INTERVAL))
            if not row:
                self._shortcut_cache.pop(token_hash, None)
                return None
            mode = row['shortcut_mode'] if row['shortcut_mode'] in SHORTCUT_MODES else 'ask'
            user = dict(id=row['id'], email=row['email'], is_vip=bool(row['is_vip']), remember=False, shortcut_mode=mode)
            self._shortcut_cache[token_hash] = (now, user)
            return dict(user)

    def sessions(self, member_id, current_token):
        with self.db() as db:
            rows=db.execute('SELECT token_hash,created,device,last_seen FROM browser_sessions WHERE member_id=? AND (expires IS NULL OR expires>?) ORDER BY created DESC', (member_id,time.time())).fetchall()
        return [dict(id=r['token_hash'],created=r['created'],device=r['device'] or 'Önceki oturum',last_seen=r['last_seen'],current=secrets.compare_digest(r['token_hash'],self.digest(current_token))) for r in rows]

    @staticmethod
    def _preferences_from_row(row):
        theme = row['pref_theme'] if row['pref_theme'] in THEME_CHOICES else 'dark'
        mode = row['pref_mode'] if row['pref_mode'] in MODE_CHOICES else 'video'
        video = row['pref_video'] if row['pref_video'] in VIDEO_QUALITY_CHOICES else ''
        audio = row['pref_audio'] if row['pref_audio'] in AUDIO_QUALITY_CHOICES else ''
        return dict(
            theme=theme,
            mode=mode,
            video=video,
            audio=audio,
            configured=bool(row['prefs_updated']),
        )

    def profile(self, member_id):
        now = time.time()
        with self.db() as db:
            subscriptions.reconcile_row(db, member_id, now=now)
            row = db.execute(
                'SELECT display_name,email,created,username,bio,profile_public,public_stats,is_vip,'
                'pref_theme,pref_mode,pref_video,pref_audio,prefs_updated,avatar_version '
                'FROM members WHERE id=?',
                (member_id,),
            ).fetchone()
            if not row:
                raise ValueError('Hesap bulunamadı. Yeniden giriş yap.')
            sub_row = db.execute('SELECT * FROM subscriptions WHERE member_id=?', (member_id,)).fetchone()
        sub = subscriptions.format_subscription(sub_row, now=now)
        is_plus = bool(sub['is_plus']) or (sub_row is None and bool(row['is_vip']))
        avatar_version = int(row['avatar_version'] or 0)
        return dict(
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
            avatar_version=avatar_version,
            avatar_url=f'api/profile/avatar?v={avatar_version}' if avatar_version > 0 else None,
            preferences=self._preferences_from_row(row),
        )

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

        day_counts = {}
        for r in db.execute(
            'SELECT downloaded FROM download_history WHERE member_id=? AND downloaded >= ?',
            (member_id, since_90d),
        ):
            d_idx = int((float(r['downloaded']) + shift_sec) // 86400)
            day_counts[d_idx] = day_counts.get(d_idx, 0) + 1

        active_days_30d = sum(1 for d in day_counts if today_idx - 29 <= d <= today_idx)
        streak = 0
        cursor = today_idx if day_counts.get(today_idx) else today_idx - 1
        while day_counts.get(cursor, 0) > 0 and streak < 90:
            streak += 1
            cursor -= 1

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
            platforms=platforms,
            daily_14d=daily_14d,
        )

    def public_profile(self, username, tz_offset=-180):
        """Return public-safe fields for an approved active member by username, or None."""
        try:
            clean = normalize_username(username)
        except ValueError:
            return None
        if not clean:
            return None
        with self.db() as db:
            row = db.execute(
                'SELECT id,display_name,username,bio,created,avatar_version,profile_public,public_stats,is_vip '
                'FROM members WHERE username=? AND approved=1 AND video_access=1',
                (clean,),
            ).fetchone()
            if not row:
                return None
            subscriptions.reconcile_row(db, row['id'])
            sub_row = db.execute('SELECT * FROM subscriptions WHERE member_id=?', (row['id'],)).fetchone()
            is_plus = bool(subscriptions.format_subscription(sub_row)['is_plus']) if sub_row else bool(row['is_vip'])
            show_stats = bool(row['public_stats'])
            stats = self._member_analytics(db, row['id'], tz_offset=tz_offset) if show_stats else None
        return dict(
            id=row['id'],
            display_name=row['display_name'] or '',
            username=row['username'] or clean,
            bio=row['bio'] or '',
            created=row['created'],
            avatar_version=int(row['avatar_version'] or 0),
            profile_public=bool(row['profile_public']),
            public_stats=show_stats,
            is_vip=is_plus,
            plan='plus' if is_plus else 'free',
            stats=stats,
        )

    def profile_summary(self, member_id, tz_offset=-180):
        """Return owner-only profile summary: rich analytics and latest 6 downloads."""
        now = time.time()
        with self.db() as db:
            subscriptions.reconcile_row(db, member_id, now=now)
            member_row = db.execute(
                'SELECT display_name,email,created,username,bio,profile_public,public_stats,is_vip,shortcut_mode,'
                'pref_theme,pref_mode,pref_video,pref_audio,prefs_updated,avatar_version '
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
        sub = subscriptions.format_subscription(sub_row, now=now)
        is_plus = bool(sub['is_plus']) or (sub_row is None and bool(member_row['is_vip']))
        avatar_version = int(member_row['avatar_version'] or 0)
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
            avatar_version=avatar_version,
            avatar_url=f'api/profile/avatar?v={avatar_version}' if avatar_version > 0 else None,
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
        if not updates:
            return self.profile(member_id)
        updates['prefs_updated'] = time.time()
        assignments = ', '.join(f'{col}=?' for col in updates)
        with self.db() as db:
            cur = db.execute('UPDATE members SET ' + assignments + ' WHERE id=?', (*updates.values(), member_id))
            if cur.rowcount == 0:
                raise ValueError('Hesap bulunamadı. Yeniden giriş yap.')
        return self.profile(member_id)

    def set_avatar_version(self, member_id, has_avatar=True):
        """Increment or clear the avatar cache-busting version for a member."""
        now = time.time()
        with self.db() as db:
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

    def update_profile(self, member_id, token, payload):
        """Update only the authenticated account; credentials require reauthentication."""
        action = payload.get('action')
        if action not in ('name', 'email', 'password', 'visibility'):
            raise ValueError('Geçerli bir ayar seç.')
        has_username = 'username' in payload
        has_bio = 'bio' in payload
        username_val = ''
        bio_val = ''
        if action == 'name':
            value = payload.get('display_name')
            if not isinstance(value, str) or len(value) > 80 or any(ord(c) < 32 for c in value):
                raise ValueError('Profil adı en fazla 80 karakter olmalı ve kontrol karakteri içermemeli.')
            value = value.strip()
            if has_username:
                username_val = normalize_username(payload.get('username'))
            if has_bio:
                bio_val = normalize_bio(payload.get('bio'))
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
            value = generate_password_hash(password_value(payload.get('new_password')), method='pbkdf2:sha256:1000000')
        with self.db() as db:
            original = db.execute('SELECT password_hash FROM members WHERE id=?', (member_id,)).fetchone()
        if action not in ('name', 'visibility'):
            password = payload.get('current_password')
            if not isinstance(password, str) or len(password) > 128 or not original or not check_password_hash(original['password_hash'], password):
                raise ValueError('Mevcut şifren yanlış. Kontrol edip tekrar dene.')
        if action == 'email':
            self.verify_email_code(value, payload.get('code'), 'change-email', member_id=member_id)
        try:
            with self.db() as db:
                db.execute('BEGIN IMMEDIATE')
                current = db.execute('''SELECT m.password_hash, m.profile_public, m.username FROM members m JOIN browser_sessions s ON s.member_id=m.id
                    WHERE m.id=? AND s.token_hash=? AND m.approved=1 AND m.video_access=1
                    AND (s.expires IS NULL OR s.expires>?)''', (member_id,self.digest(token),time.time())).fetchone()
                if not current or not original or current['password_hash'] != original['password_hash']:
                    raise ValueError('Oturum bilgilerin değişti. Sayfayı yenileyip tekrar dene.')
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
                    column = {'email': 'email', 'password': 'password_hash'}[action]
                    db.execute('UPDATE members SET ' + column + '=? WHERE id=?', (value, member_id))
                    if action == 'email':
                        db.execute('UPDATE members SET email_verified=1 WHERE id=?', (member_id,))
                        db.execute('DELETE FROM oauth_identities WHERE member_id=?', (member_id,))
                    db.execute('DELETE FROM browser_sessions WHERE member_id=? AND token_hash<>?', (member_id, self.digest(token)))
                    db.execute('DELETE FROM shortcut_keys WHERE member_id=?', (member_id,))
                db.execute('INSERT INTO membership_audit(member_id,action,created) VALUES (?,?,?)', (member_id, 'profile-' + action, time.time()))
        except sqlite3.IntegrityError:
            if action == 'name':
                raise ValueError('Bu kullanıcı adı zaten kullanılıyor. Farklı bir ad dene.')
            raise ValueError('Bu e-posta kullanılamıyor. Farklı bir adres dene.')
        return self.profile(member_id)

    def revoke_session(self, member_id, token_hash=None):
        with self.db() as db:
            if token_hash is None:
                db.execute('DELETE FROM browser_sessions WHERE member_id=?', (member_id,))
                db.execute('DELETE FROM shortcut_keys WHERE member_id=?', (member_id,))
            else:
                db.execute('DELETE FROM browser_sessions WHERE member_id=? AND token_hash=?', (member_id,token_hash))

    def logout(self, token):
        if token and len(token) <= 128:
            with self.db() as db:
                db.execute('DELETE FROM browser_sessions WHERE token_hash=?', (self.digest(token),))

    def listing(self):
        now = time.time()
        with self.db() as db:
            subscriptions.reconcile_due(db, now=now)
            return [dict(row) for row in db.execute('''SELECT m.id,m.email,m.display_name,m.username,m.approved,m.video_access,m.is_vip,m.created,m.last_login,
                COALESCE(sub.plan, CASE WHEN m.is_vip=1 THEN 'plus' ELSE 'free' END) AS subscription_plan,
                COALESCE(sub.status, 'active') AS subscription_status,
                COALESCE(sub.provider, CASE WHEN m.is_vip=1 THEN 'admin_grant' ELSE 'none' END) AS subscription_provider,
                COALESCE(sub.billing_cycle, 'none') AS subscription_cycle,
                COALESCE(sub.current_period_end, 0) AS subscription_period_end,
                COALESCE(sub.cancel_at_period_end, 0) AS cancel_at_period_end,
                (SELECT COUNT(*) FROM browser_sessions s WHERE s.member_id=m.id AND (s.expires IS NULL OR s.expires>?)) AS sessions,
                (SELECT COALESCE(SUM(downloaded),0) FROM job_metrics j WHERE j.member_id=m.id) AS downloads,
                (SELECT COUNT(*) FROM job_metrics j WHERE j.member_id=m.id AND j.status='error') AS errors,
                (SELECT COALESCE(SUM(bytes),0) FROM transfer_events t WHERE t.member_id=m.id) AS traffic_bytes
                FROM members m LEFT JOIN subscriptions sub ON sub.member_id=m.id
                ORDER BY m.approved,m.is_vip DESC,m.created DESC''', (now,))]

    def manage(self, member_id, action):
        if action not in ('approve', 'grant', 'revoke', 'grant_vip', 'revoke_vip', 'delete'):
            raise ValueError('Geçersiz üyelik işlemi.')
        with self.db() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT id,email,approved FROM members WHERE id=?', (member_id,)).fetchone()
            if not row:
                raise ValueError('Üyelik bulunamadı. Listeyi yenile.')
            if action == 'delete':
                self._purge_member(db, member_id, row['email'])
            elif action == 'approve':
                db.execute('UPDATE members SET approved=1,video_access=1 WHERE id=?', (member_id,))
            elif action == 'grant':
                if not row['approved']:
                    raise ValueError('Önce üyeliği onayla.')
                db.execute('UPDATE members SET video_access=1 WHERE id=?', (member_id,))
            elif action == 'revoke':
                db.execute('UPDATE members SET video_access=0 WHERE id=?', (member_id,))
            elif action == 'grant_vip':
                if not row['approved']:
                    raise ValueError('Önce üyeliği onayla.')
                subscriptions.admin_set_plus(db, member_id, True)
            elif action == 'revoke_vip':
                subscriptions.admin_set_plus(db, member_id, False)
            if action == 'revoke':
                db.execute('DELETE FROM browser_sessions WHERE member_id=?', (member_id,))
                db.execute('DELETE FROM shortcut_keys WHERE member_id=?', (member_id,))
            if action != 'delete':
                db.execute('INSERT INTO membership_audit(member_id,action,created) VALUES (?,?,?)', (member_id, action, time.time()))

    def record_download(self, member_id, job_id, job):
        # Range requests and download-manager retries must not create duplicate rows.
        media_type = 'image' if job.get('media_type') == 'image' else 'video'
        with self.db(invalidate_cache=False) as db:
            db.execute('UPDATE job_metrics SET downloaded=1 WHERE job_id=? AND member_id=?',(job_id,member_id))
            db.execute('''INSERT OR IGNORE INTO download_history
                (job_id,member_id,title,platform,url,thumbnail,quality,size,downloaded,mode,download_name,media_type)
                SELECT ?,id,?,?,?,?,?,?,?,?,?,? FROM members WHERE id=?''',
                (job_id, job['title'], job['platform'], job['url'], job.get('thumbnail'),
                 str(job.get('quality') or 'best'), job['size'], time.time(), job.get('mode','video'),
                 job.get('download_name',''), media_type, member_id))

    def history_item(self, member_id, job_id):
        with self.db() as db:
            row=db.execute('SELECT * FROM download_history WHERE member_id=? AND job_id=?',(member_id,job_id)).fetchone()
        return dict(row) if row else None

    def download_history(self, member_id, offset=0, query='', platform='all', since=0, kind='all'):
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
        with self.db() as db:
            rows=db.execute('SELECT job_id,title,platform,url,thumbnail,quality,size,downloaded,mode,download_name,media_type FROM download_history WHERE '+where+
                ' ORDER BY downloaded DESC,job_id DESC LIMIT 51 OFFSET ?',args+[offset]).fetchall()
        return [dict(row) for row in rows[:50]],len(rows)>50
