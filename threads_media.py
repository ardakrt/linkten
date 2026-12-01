"""SSRF-safe metadata extraction helpers for Threads media URLs."""

import html
import ipaddress
import re
import urllib.error
import urllib.request
from urllib.parse import urljoin, urlsplit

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


def _is_safe_https_host(url, socket_mod=None):
    parts = urlsplit(str(url or '').strip())
    host = (parts.hostname or '').lower()
    if parts.scheme != 'https' or not host or parts.username or parts.password or parts.port not in (None, 443):
        return False
    if host in _ALLOWED_HOSTS:
        return True
    try:
        ip = ipaddress.ip_address(host)
        return ip.is_global
    except ValueError:
        pass
    if socket_mod is not None:
        addrs = socket_mod.getaddrinfo(host, 443, type=socket_mod.SOCK_STREAM)
        return bool(addrs) and all(ipaddress.ip_address(a[4][0].split('%', 1)[0]).is_global for a in addrs)
    return True


def fetch_threads_metadata(url, validate_destination, *, urlopen_fn=urllib.request.urlopen):
    """Fetch OpenGraph video/image/title hints from a validated Threads URL without SSRF exposure."""
    current = str(url or '').strip()
    opener = urllib.request.build_opener(_NoRedirect())
    headers = {'User-Agent': 'Mozilla/5.0 (compatible; LinktenBot/1.0)'}
    for _ in range(4):
        if not _is_safe_https_host(current):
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
                if parts.scheme != 'https' or (parts.hostname or '').lower() not in _ALLOWED_HOSTS:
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
    return found
