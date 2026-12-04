"""Validate HTTP destinations, including redirects before a SOCKS proxy sees them."""
import ipaddress
import os
import socket
import threading
from urllib.parse import urlsplit

_REAL_GETADDRINFO = socket.getaddrinfo
_dns_cache = {}
_dns_lock = threading.Lock()
_DNS_TTL = 0.0
_INSTALL_LOCK = threading.RLock()
_INSTALLED = False
_ALLOWED_LOCAL_PROXY_PORTS = set()

_NAT64_WELL_KNOWN = ipaddress.IPv6Network('64:ff9b::/96')
_NAT64_LOCAL = ipaddress.IPv6Network('64:ff9b:1::/48')


def allow_local_port(host, port):
    """Allow socket connections to an explicitly configured local loopback host:port."""
    clean_host = str(host or '').strip().lower().strip('[]')
    if clean_host not in ('127.0.0.1', 'localhost', '::1'):
        return
    try:
        clean_port = int(port)
    except (TypeError, ValueError):
        return
    if 1 <= clean_port <= 65535:
        with _INSTALL_LOCK:
            _ALLOWED_LOCAL_PROXY_PORTS.add(clean_port)


def allow_local_proxy(proxy_url):
    """Allow socket connections to an explicitly configured local loopback service URL."""
    if not isinstance(proxy_url, str) or not proxy_url.strip():
        return
    parsed = urlsplit(proxy_url.strip())
    host = (parsed.hostname or '').strip().lower().strip('[]')
    port = parsed.port or (443 if parsed.scheme == 'https' else (80 if parsed.scheme == 'http' else None))
    if host in ('127.0.0.1', 'localhost', '::1') and port:
        allow_local_port(host, port)


def _allow_configured_local_endpoints():
    allow_local_proxy(os.environ.get('YOUTUBE_PROXY', ''))
    allow_local_proxy(os.environ.get('AKIS_REMOTE_WORKER_URL', ''))
    smtp_host = os.environ.get('SMTP_HOST', '').strip()
    if smtp_host:
        allow_local_port(smtp_host, os.environ.get('SMTP_PORT', '587').strip() or 587)


_allow_configured_local_endpoints()


def _is_allowed_local_proxy_addr(address):
    if not isinstance(address, tuple) or len(address) < 2:
        return False
    host = str(address[0] or '').strip().lower().strip('[]')
    if host not in ('127.0.0.1', 'localhost', '::1'):
        return False
    try:
        port = int(address[1])
    except (TypeError, ValueError):
        return False
    with _INSTALL_LOCK:
        return port in _ALLOWED_LOCAL_PROXY_PORTS


def _is_public_ip(ip, *, allow_loopback=False):
    """Return True strictly for globally routable unicast public IP addresses."""
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped:
            return _is_public_ip(ip.ipv4_mapped, allow_loopback=allow_loopback)
        if ip in _NAT64_LOCAL:
            return False
        if ip in _NAT64_WELL_KNOWN:
            embedded_v4 = ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)
            return _is_public_ip(embedded_v4, allow_loopback=allow_loopback)
        if ip.sixtofour is not None:
            return _is_public_ip(ip.sixtofour, allow_loopback=allow_loopback)
        if ip.teredo is not None:
            server_ip, client_ip = ip.teredo
            return (
                _is_public_ip(server_ip, allow_loopback=allow_loopback)
                and _is_public_ip(client_ip, allow_loopback=allow_loopback)
            )
    if allow_loopback and ip.is_loopback:
        return True
    if (
        ip.is_multicast
        or ip.is_private
        or ip.is_loopback
        or ip.is_link_local
        or ip.is_reserved
        or ip.is_unspecified
    ):
        return False
    return bool(ip.is_global)


def _validate_ip(raw_ip, *, allow_loopback=False):
    clean_ip = str(raw_ip or '').split('%', 1)[0].strip()
    try:
        ip = ipaddress.ip_address(clean_ip)
    except ValueError as exc:
        raise ValueError('Özel ağ adreslerine erişim engellendi.') from exc
    if not _is_public_ip(ip, allow_loopback=allow_loopback):
        raise ValueError('Özel ağ adreslerine erişim engellendi.')


def validate_host(hostname, port=443, *, getaddrinfo_fn=None, allow_loopback=False):
    """Validate that hostname resolves solely to public global unicast IP addresses."""
    if not hostname or not isinstance(hostname, str):
        raise ValueError('Bu bağlantıya erişilemiyor.')
    if any(ord(ch) <= 32 or ord(ch) == 127 for ch in hostname):
        raise ValueError('Bu bağlantıya erişilemiyor.')
    lookup = getaddrinfo_fn or socket.getaddrinfo
    try:
        addresses = lookup(hostname, port, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise ValueError('Bu bağlantıya erişilemiyor.') from exc
    if not addresses:
        raise ValueError('Özel ağ adreslerine erişim engellendi.')
    for item in addresses:
        _validate_ip(item[4][0], allow_loopback=allow_loopback)


def validate_destination(url, *, allow_loopback=False):
    if not isinstance(url, str) or not url or any(ord(ch) <= 32 or ord(ch) == 127 for ch in url):
        raise ValueError('İzin verilmeyen medya adresi.')
    parsed = urlsplit(url)
    if parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError('İzin verilmeyen medya adresi.')
    port = parsed.port or (443 if parsed.scheme == 'https' else 80)
    validate_host(parsed.hostname, port, allow_loopback=allow_loopback)


def _is_literal_loopback_host(host):
    clean = str(host or '').strip().lower().strip('[]')
    if clean == 'localhost':
        return True
    try:
        return ipaddress.ip_address(clean).is_loopback
    except ValueError:
        return False


def _wrap_create_connection(orig_fn):
    def guarded_create_connection(address, *args, **kwargs):
        is_extractor = os.environ.get('AKIS_IS_EXTRACTOR_WORKER') == '1'
        literal_loopback = (
            isinstance(address, tuple)
            and len(address) >= 2
            and _is_literal_loopback_host(address[0])
        )
        allow_loopback = (
            os.environ.get('AKIS_ALLOW_LOOPBACK_WRITE_URL') == '1'
            or _is_allowed_local_proxy_addr(address)
            or (literal_loopback and not is_extractor)
        )
        if isinstance(address, tuple) and len(address) >= 2:
            validate_host(address[0], address[1], allow_loopback=allow_loopback)
        sock = orig_fn(address, *args, **kwargs)
        try:
            peer = sock.getpeername()
            peer_ip = peer[0] if isinstance(peer, tuple) and peer else ''
            if peer_ip:
                _validate_ip(peer_ip, allow_loopback=allow_loopback)
        except Exception:
            try:
                sock.close()
            except OSError:
                pass
            raise
        return sock

    return guarded_create_connection


def install():
    """Idempotently guard outbound HTTP and socket calls against SSRF and DNS rebinding."""
    global _INSTALLED
    with _INSTALL_LOCK:
        if _INSTALLED:
            _allow_configured_local_endpoints()
            return
        _allow_configured_local_endpoints()
        socket.create_connection = _wrap_create_connection(socket.create_connection)
        try:
            import urllib3.util.connection as urllib3_conn

            urllib3_conn.create_connection = _wrap_create_connection(urllib3_conn.create_connection)
        except ImportError:
            pass

        import urllib.request

        original = urllib.request.Request.__init__

        def request(self, url, *args, **kwargs):
            allow_loopback = os.environ.get('AKIS_ALLOW_LOOPBACK_WRITE_URL') == '1'
            validate_destination(url, allow_loopback=allow_loopback)
            original(self, url, *args, **kwargs)

        urllib.request.Request.__init__ = request
        try:
            import requests

            send = requests.Session.send

            def guarded_send(self, req, **kwargs):
                allow_loopback = os.environ.get('AKIS_ALLOW_LOOPBACK_WRITE_URL') == '1'
                validate_destination(req.url, allow_loopback=allow_loopback)
                return send(self, req, **kwargs)

            requests.Session.send = guarded_send
        except ImportError:
            pass
        try:
            from curl_cffi import requests as curl_requests

            orig_curl_req = curl_requests.Session.request

            def guarded_curl_request(self, method, url, *args, **kwargs):
                allow_loopback = os.environ.get('AKIS_ALLOW_LOOPBACK_WRITE_URL') == '1'
                validate_destination(url, allow_loopback=allow_loopback)
                return orig_curl_req(self, method, url, *args, **kwargs)

            curl_requests.Session.request = guarded_curl_request
        except Exception:
            pass
        _INSTALLED = True
