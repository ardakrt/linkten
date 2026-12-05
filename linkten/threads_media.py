"""SSRF-safe metadata extraction helpers for Threads media URLs."""

import html
import re
import urllib.error
import urllib.request
from urllib.parse import urljoin, urlsplit

from .network_guard import validate_destination as _default_validate_destination, validate_host

_ALLOWED_HOSTS = frozenset({
    'threads.net', 'www.threads.net',
    'threads.com', 'www.threads.com',
})
_META_PATTERNS = {
    'video': (
        r'<meta[^>]+property=["\']og:video(?::secure_url)?["\'][^>]+content=["\']([^"\']+)["\']',
        r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:video(?::secure_url)?["\']',
    ),
    'image': (
        r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)["\']',
        r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:image["\']',
    ),
    'title': (
        r'<meta[^>]+property=["\']og:title["\'][^>]+content=["\']([^"\']+)["\']',
        r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:title["\']',
    ),
}


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _is_safe_https_host(url, socket_mod=None, *, require_allowed_host=False, validate_fn=None):
    raw = str(url or '').strip()
    if not raw or any(ord(ch) <= 32 or ord(ch) == 127 for ch in raw):
        return False
    parts = urlsplit(raw)
    host = (parts.hostname or '').lower()
    if (
        parts.scheme != 'https'
        or not host
        or '@' in parts.netloc
        or parts.username
        or parts.password
        or parts.port not in (None, 443)
    ):
        return False
    if require_allowed_host and host not in _ALLOWED_HOSTS:
        return False
    try:
        if socket_mod is not None:
            validate_host(host, 443, getaddrinfo_fn=socket_mod.getaddrinfo)
        elif validate_fn is not None:
            validate_fn(raw)
        else:
            _default_validate_destination(raw)
    except (ValueError, OSError):
        return False
    return True


def fetch_threads_metadata(url, validate_destination, *, urlopen_fn=urllib.request.urlopen):
    """Fetch OpenGraph video/image/title hints from a validated Threads URL without SSRF exposure."""
    current = str(url or '').strip()
    opener = urllib.request.build_opener(_NoRedirect())
    headers = {'User-Agent': 'Mozilla/5.0 (compatible; LinktenBot/1.0)'}
    for _ in range(4):
        if not _is_safe_https_host(current, require_allowed_host=True, validate_fn=validate_destination):
            raise ValueError('Geçersiz Threads adresi.')
        validate_destination(current)
        req = urllib.request.Request(current, headers=headers, method='GET')
        try:
            with opener.open(req, timeout=10) as resp:
                body = resp.read(262144).decode('utf-8', 'replace')
                break
        except urllib.error.HTTPError as exc:
            if exc.code in (301, 302, 303, 307, 308):
                loc = exc.headers.get('Location') or ''
                nxt = urljoin(current, loc)
                parts = urlsplit(nxt)
                if (
                    parts.scheme != 'https'
                    or (parts.hostname or '').lower() not in _ALLOWED_HOSTS
                    or '@' in parts.netloc
                    or parts.port not in (None, 443)
                ):
                    raise ValueError('Threads yönlendirmesi izin verilen alan adı dışında.') from exc
                current = nxt
                continue
            raise
    else:
        raise ValueError('Threads sayfasına ulaşılamadı.')

    found = {}
    for key, patterns in _META_PATTERNS.items():
        for pattern in patterns:
            m = re.search(pattern, body, re.IGNORECASE)
            if m:
                found[key] = html.unescape(m.group(1)).strip()
                break
    for media_key in ('video', 'image'):
        if media_key in found and not _is_safe_https_host(found[media_key], validate_fn=validate_destination):
            found.pop(media_key, None)
    return found
