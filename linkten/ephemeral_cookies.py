"""RAM-only single-use platform cookies for Chrome extension recovery retries."""
import contextlib
import os
from pathlib import Path
import re
import secrets
import sys
import threading

MAX_EPHEMERAL_COOKIE_BYTES = 48 * 1024
_COOKIE_HOST_RE = re.compile(r'^[a-z0-9](?:[a-z0-9-]*[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]*[a-z0-9])?)+$')
_SENSITIVE_HEADERS = frozenset({
    'cookie',
    'authorization',
    'x-csrf-token',
    'x-guest-token',
    'x-ig-www-claim',
    'proxy-authorization',
})

PLATFORM_COOKIE_DOMAINS = {
    'YouTube': ('youtube.com',),
    'X': ('x.com', 'twitter.com'),
    'Instagram': ('instagram.com',),
    'Facebook': ('facebook.com', 'fb.com'),
    'TikTok': ('tiktok.com',),
}


def sanitize_ephemeral_cookies(raw, platform):
    """Filter Netscape cookie lines to the job's platform hosts and enforce strict size/format caps."""
    allowed = PLATFORM_COOKIE_DOMAINS.get(platform)
    if not allowed or not isinstance(raw, str) or not raw or len(raw.encode('utf-8')) > MAX_EPHEMERAL_COOKIE_BYTES:
        raise ValueError('Geçersiz geçici çerez verisi.')
    if '\x00' in raw:
        raise ValueError('Geçersiz geçici çerez verisi.')
    cleaned = []
    for line in raw.replace('\r\n', '\n').replace('\r', '\n').split('\n'):
        stripped = line.strip()
        if not stripped or stripped.startswith('#'):
            continue
        parts = stripped.split('\t')
        if len(parts) != 7:
            continue
        domain, flag, cookie_path, secure, expires, name, value = parts
        dom = (domain[1:] if domain.startswith('.') else domain).lower()
        if not _COOKIE_HOST_RE.fullmatch(dom):
            continue
        if not any(dom == root or dom.endswith('.' + root) for root in allowed):
            continue
        if flag not in ('TRUE', 'FALSE') or secure not in ('TRUE', 'FALSE') or not expires.isdigit():
            continue
        if not name or not cookie_path.startswith('/') or any(ord(c) < 32 or ord(c) == 127 for c in stripped.replace('\t', '')):
            continue
        cleaned.append('\t'.join((domain, flag, cookie_path, secure, expires, name, value)))
    if not cleaned:
        raise ValueError('Bu platform için kullanılabilir tarayıcı çerezi bulunamadı.')
    return '# Netscape HTTP Cookie File\n' + '\n'.join(cleaned) + '\n'


def store_ephemeral_cookies(store, lock, job_id, cookie_text):
    """Keep single-use platform cookies in RAM only, isolated from persisted job state."""
    with lock:
        store[job_id] = cookie_text


def _safe_job_tag(job_id):
    return re.sub(r'[^a-zA-Z0-9_-]', '', str(job_id or ''))[:32] or 'job'


def _ephemeral_tmpfs_dir():
    """Return a private 0700 RAM-backed directory on Linux when writable, else None."""
    if os.name != 'posix' or not sys.platform.startswith('linux'):
        return None
    candidates = []
    runtime_dir = os.environ.get('RUNTIME_DIRECTORY', '').strip()
    if runtime_dir:
        first_rt = runtime_dir.split(':', 1)[0].strip()
        if first_rt:
            candidates.append(Path(first_rt) / 'ephemeral-cookies')
    shm = Path('/dev/shm')
    if shm.is_dir():
        candidates.append(shm / 'linkten-ephemeral')
    uid = os.getuid() if hasattr(os, 'getuid') else None
    for candidate in candidates:
        try:
            if candidate.is_symlink():
                continue
            if not candidate.exists():
                candidate.mkdir(mode=0o700, parents=True, exist_ok=True)
            if candidate.is_symlink() or not candidate.is_dir():
                continue
            if uid is not None and os.lstat(candidate).st_uid != uid:
                continue
            os.chmod(candidate, 0o700)
            if os.access(candidate, os.W_OK | os.X_OK):
                return candidate
        except OSError:
            continue
    return None


def sweep_orphaned_ephemeral_cookies(data_dir):
    """Unlink any orphaned .cookies*.txt files left under data_dir or RAM tmpfs after a crash."""
    root = Path(data_dir)
    if root.is_dir():
        for cookie_file in root.rglob('.cookies*.txt'):
            try:
                cookie_file.unlink(missing_ok=True)
            except OSError:
                pass
    tmpfs_dir = _ephemeral_tmpfs_dir()
    if tmpfs_dir is not None and tmpfs_dir.is_dir():
        for cookie_file in tmpfs_dir.glob('.cookies*.txt'):
            try:
                cookie_file.unlink(missing_ok=True)
            except OSError:
                pass


def clear_ephemeral_cookies(store, lock, data_dir, job_id):
    """Immediately drop in-memory ephemeral cookies, temp cookie jar files, and process logs for job_id."""
    with lock:
        store.pop(job_id, None)
    job_dir = Path(data_dir) / job_id
    if job_dir.is_dir():
        for cookie_file in job_dir.rglob('.cookies*.txt'):
            try:
                cookie_file.unlink(missing_ok=True)
            except OSError:
                pass
        for log_file in (job_dir / 'process.log', job_dir / 'preview' / 'process.log'):
            try:
                log_file.unlink(missing_ok=True)
            except OSError:
                pass
    tmpfs_dir = _ephemeral_tmpfs_dir()
    if tmpfs_dir is not None and tmpfs_dir.is_dir():
        tag = _safe_job_tag(job_id)
        for cookie_file in tmpfs_dir.glob(f'.cookies-{tag}-*.txt'):
            try:
                cookie_file.unlink(missing_ok=True)
            except OSError:
                pass


@contextlib.contextmanager
def with_ephemeral_cookie_file(store, lock, job_id, directory):
    """Materialize ephemeral cookies to a unique 0600 temp file (preferring Linux tmpfs) only for the active child call."""
    with lock:
        cookie_text = store.get(job_id)
    if not cookie_text:
        yield None
        return
    tag = _safe_job_tag(job_id)
    fname = f'.cookies-{tag}-{threading.get_ident()}-{secrets.token_hex(4)}.txt'
    open_flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0)
    tmpfs_dir = _ephemeral_tmpfs_dir()
    cookie_path = None
    fd = None
    if tmpfs_dir is not None:
        candidate = tmpfs_dir / fname
        try:
            fd = os.open(candidate, open_flags, 0o600)
            cookie_path = candidate
        except OSError:
            fd = None
            cookie_path = None
    if fd is None:
        cookie_path = Path(directory) / fname
        fd = os.open(cookie_path, open_flags, 0o600)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as handle:
            handle.write(cookie_text)
        cookie_path.chmod(0o600)
        yield cookie_path
    finally:
        cookie_path.unlink(missing_ok=True)


def strip_cookie_secrets(info):
    """Recursively strip any cookie values or sensitive auth/cookie headers before persisting metadata."""
    stack = [info]
    seen = set()
    while stack:
        node = stack.pop()
        obj_id = id(node)
        if obj_id in seen:
            continue
        seen.add(obj_id)
        if isinstance(node, dict):
            for key in list(node):
                if isinstance(key, str) and key.lower() == 'cookies':
                    node.pop(key, None)
            for hdr_key in ('http_headers', 'headers'):
                headers = node.get(hdr_key)
                if isinstance(headers, dict):
                    for name in list(headers):
                        if isinstance(name, str) and name.lower() in _SENSITIVE_HEADERS:
                            headers.pop(name, None)
            for value in node.values():
                if isinstance(value, (dict, list)):
                    stack.append(value)
        elif isinstance(node, list):
            for item in node:
                if isinstance(item, (dict, list)):
                    stack.append(item)
    return info
