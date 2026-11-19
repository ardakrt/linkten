"""Ephemeral cookie sanitization, RAM-only storage, and metadata secret scrubbing."""

import contextlib
import os

from akis.config import MAX_EPHEMERAL_COOKIE_BYTES, PLATFORM_COOKIE_DOMAINS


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
        dom = domain.lstrip('.').lower()
        if not any(dom == root or dom.endswith('.' + root) for root in allowed):
            continue
        if flag not in ('TRUE', 'FALSE') or secure not in ('TRUE', 'FALSE') or not expires.isdigit():
            continue
        if not name or not cookie_path.startswith('/') or any(ord(c) < 32 for c in stripped.replace('\t', '')):
            continue
        cleaned.append('\t'.join((domain, flag, cookie_path, secure, expires, name, value)))
    if not cleaned:
        raise ValueError('Bu platform için kullanılabilir tarayıcı çerezi bulunamadı.')
    return '# Netscape HTTP Cookie File\n' + '\n'.join(cleaned) + '\n'


def strip_cookie_secrets(info):
    """Strip any cookie values or Cookie headers before persisting metadata to disk."""
    if isinstance(info, dict):
        info.pop('cookies', None)
        headers = info.get('http_headers')
        if isinstance(headers, dict):
            for name in list(headers):
                if name.lower() == 'cookie':
                    headers.pop(name, None)
        for key in ('entries', 'formats', 'requested_formats'):
            items = info.get(key)
            if isinstance(items, list):
                for item in items:
                    strip_cookie_secrets(item)
    elif isinstance(info, list):
        for item in info:
            strip_cookie_secrets(item)
    return info


def store_ephemeral_cookies(ctx, job_id, cookie_text):
    """Keep single-use platform cookies in RAM only, isolated from persisted job state."""
    with ctx.lock:
        ctx._ephemeral_cookies[job_id] = cookie_text


def clear_ephemeral_cookies(ctx, job_id):
    """Immediately drop in-memory ephemeral cookies and any temp cookie jar file for job_id."""
    with ctx.lock:
        ctx._ephemeral_cookies.pop(job_id, None)
    (ctx.DATA / job_id / '.cookies.txt').unlink(missing_ok=True)


@contextlib.contextmanager
def with_ephemeral_cookie_file(ctx, job_id, directory):
    """Materialize ephemeral cookies to a 0600 temp file only for the active child call."""
    with ctx.lock:
        cookie_text = ctx._ephemeral_cookies.get(job_id)
    if not cookie_text:
        yield None
        return
    cookie_path = directory / '.cookies.txt'
    fd = os.open(cookie_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as handle:
            handle.write(cookie_text)
        cookie_path.chmod(0o600)
        yield cookie_path
    finally:
        cookie_path.unlink(missing_ok=True)
