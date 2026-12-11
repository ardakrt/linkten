"""Atomic persistent maintenance-mode state store for Linkten."""
import json
import math
import os
from pathlib import Path
import re
import secrets
import threading
import time

STATE_FILENAME = 'maintenance.json'
DEFAULT_RETRY_AFTER = 300
MIN_RETRY_AFTER = 60
MAX_RETRY_AFTER = 86400
MAX_MESSAGE_LEN = 280
MAX_ETA_LEN = 60

_CTRL_RE = re.compile(r'[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]')
_CACHE_LOCK = threading.Lock()
_CACHE = {}  # str(path) -> (mtime_ns, size, state_dict)


def _clean_text(value, limit):
    if not isinstance(value, str):
        return ''
    cleaned = _CTRL_RE.sub('', value).replace('\r', ' ').replace('\n', ' ')
    cleaned = re.sub(r'\s{2,}', ' ', cleaned).strip()
    return cleaned[:limit]


def _clamp_retry_after(value):
    try:
        raw = float(value)
        if not math.isfinite(raw):
            return DEFAULT_RETRY_AFTER
        num = int(round(raw))
    except (TypeError, ValueError, OverflowError):
        return DEFAULT_RETRY_AFTER
    return max(MIN_RETRY_AFTER, min(MAX_RETRY_AFTER, num))


def _default_state():
    return {
        'enabled': False,
        'message': '',
        'eta': '',
        'retry_after': DEFAULT_RETRY_AFTER,
        'updated_at': None,
        'updated_by': '',
        'source': 'default',
    }


def _env_fallback_state():
    raw = str(os.environ.get('AKIS_MAINTENANCE_MODE') or '').strip().lower()
    if raw not in ('1', 'true', 'yes', 'on'):
        return _default_state()
    return {
        'enabled': True,
        'message': _clean_text(os.environ.get('AKIS_MAINTENANCE_MESSAGE') or '', MAX_MESSAGE_LEN),
        'eta': _clean_text(os.environ.get('AKIS_MAINTENANCE_ETA') or '', MAX_ETA_LEN),
        'retry_after': _clamp_retry_after(os.environ.get('AKIS_MAINTENANCE_RETRY_AFTER', DEFAULT_RETRY_AFTER)),
        'updated_at': None,
        'updated_by': 'env',
        'source': 'env',
    }


def state_path(data_dir):
    return Path(data_dir) / STATE_FILENAME


def _normalize_payload(raw, *, source='file'):
    if not isinstance(raw, dict):
        return _default_state()
    updated_at = raw.get('updated_at')
    try:
        updated_at = float(updated_at) if updated_at is not None else None
    except (TypeError, ValueError):
        updated_at = None
    return {
        'enabled': bool(raw.get('enabled')),
        'message': _clean_text(raw.get('message') or '', MAX_MESSAGE_LEN),
        'eta': _clean_text(raw.get('eta') or '', MAX_ETA_LEN),
        'retry_after': _clamp_retry_after(raw.get('retry_after', DEFAULT_RETRY_AFTER)),
        'updated_at': updated_at,
        'updated_by': _clean_text(raw.get('updated_by') or '', 120),
        'source': source,
    }


def read_state(data_dir):
    """Read maintenance state with mtime/size fast-path caching."""
    path = state_path(data_dir)
    key = str(path)
    try:
        st = path.stat()
    except OSError:
        with _CACHE_LOCK:
            _CACHE.pop(key, None)
        return _env_fallback_state()

    sig = (st.st_mtime_ns, st.st_size)
    with _CACHE_LOCK:
        cached = _CACHE.get(key)
        if cached is not None and cached[0] == sig:
            return dict(cached[1])

    try:
        raw = json.loads(path.read_text(encoding='utf-8'))
        parsed = _normalize_payload(raw, source='file')
    except (OSError, ValueError):
        return _env_fallback_state()

    with _CACHE_LOCK:
        _CACHE[key] = (sig, parsed)
    return dict(parsed)


def write_state(data_dir, *, enabled, message='', eta='', retry_after=DEFAULT_RETRY_AFTER, updated_by=''):
    """Atomically persist maintenance state (0600) and refresh cache."""
    path = state_path(data_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    record = {
        'enabled': bool(enabled),
        'message': _clean_text(message, MAX_MESSAGE_LEN),
        'eta': _clean_text(eta, MAX_ETA_LEN),
        'retry_after': _clamp_retry_after(retry_after),
        'updated_at': round(time.time(), 3),
        'updated_by': _clean_text(updated_by, 120),
    }
    body = (json.dumps(record, ensure_ascii=False, indent=2) + '\n').encode('utf-8')
    temp = path.parent / f'.{STATE_FILENAME}.{os.getpid()}.{secrets.token_hex(4)}.tmp'
    flags = (
        os.O_WRONLY
        | os.O_CREAT
        | os.O_EXCL
        | getattr(os, 'O_NOFOLLOW', 0)
        | getattr(os, 'O_BINARY', 0)
    )
    fd = os.open(temp, flags, 0o600)
    try:
        if hasattr(os, 'fchmod'):
            os.fchmod(fd, 0o600)
        with os.fdopen(fd, 'wb') as handle:
            fd = -1
            handle.write(body)
        if not hasattr(os, 'fchmod'):
            try:
                temp.chmod(0o600)
            except OSError:
                pass
        os.replace(temp, path)
    except BaseException:
        if fd != -1:
            os.close(fd)
        temp.unlink(missing_ok=True)
        raise

    out = dict(record, source='file')
    try:
        st = path.stat()
        with _CACHE_LOCK:
            _CACHE[str(path)] = ((st.st_mtime_ns, st.st_size), out)
    except OSError:
        with _CACHE_LOCK:
            _CACHE.pop(str(path), None)
    return dict(out)
