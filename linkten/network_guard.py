"""Validate HTTP destinations, including redirects before a SOCKS proxy sees them."""
import ipaddress
import os
import socket
import threading
from urllib.parse import urljoin, urlsplit

_REAL_GETADDRINFO = socket.getaddrinfo
_dns_cache = {}
_dns_lock = threading.Lock()
_DNS_TTL = 0.0
_INSTALL_LOCK = threading.RLock()
_INSTALLED = False
_ALLOWED_LOCAL_PROXY_PORTS = set()
_CURLOPT_RESOLVE = 10203
_MAX_CURL_REDIRECTS = 5
_REDIRECT_STATUSES = frozenset({301, 302, 303, 307, 308})
_CROSS_ORIGIN_STRIP_HEADERS = frozenset({'authorization', 'proxy-authorization', 'cookie'})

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
    if os.environ.get('AKIS_IS_EXTRACTOR_WORKER') == '1':
        return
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
        or getattr(ip, 'is_site_local', False)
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
    return str(ip)


def validate_host(hostname, port=443, *, getaddrinfo_fn=None, allow_loopback=False):
    """Validate that hostname resolves solely to public global unicast IP addresses and return them."""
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
    validated = []
    for item in addresses:
        ip_str = _validate_ip(item[4][0], allow_loopback=allow_loopback)
        if ip_str not in validated:
            validated.append(ip_str)
    return validated


def validate_destination(url, *, allow_loopback=False):
    if not isinstance(url, str) or not url or '\\' in url or any(ord(ch) <= 32 or ord(ch) == 127 for ch in url):
        raise ValueError('İzin verilmeyen medya adresi.')
    parsed = urlsplit(url)
    if (
        parsed.scheme not in ('http', 'https')
        or not parsed.hostname
        or '@' in parsed.netloc
        or parsed.username
        or parsed.password
    ):
        raise ValueError('İzin verilmeyen medya adresi.')
    try:
        raw_port = parsed.port
    except ValueError as exc:
        raise ValueError('İzin verilmeyen medya adresi.') from exc
    if raw_port is not None and not (1 <= raw_port <= 65535):
        raise ValueError('İzin verilmeyen medya adresi.')
    port = (443 if parsed.scheme == 'https' else 80) if raw_port is None else raw_port
    return validate_host(parsed.hostname, port, allow_loopback=allow_loopback)


def _is_ip_literal(host):
    clean = str(host or '').strip().strip('[]')
    try:
        ipaddress.ip_address(clean)
        return True
    except ValueError:
        return False


def _is_literal_loopback_host(host):
    clean = str(host or '').strip().lower().strip('[]')
    if clean == 'localhost':
        return True
    try:
        return ipaddress.ip_address(clean).is_loopback
    except ValueError:
        return False


def _extract_source_address(args, kwargs):
    if 'source_address' in kwargs:
        return kwargs['source_address']
    if len(args) >= 2:
        return args[1]
    return None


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
        validated_ips = None
        if isinstance(address, tuple) and len(address) >= 2:
            validated_ips = validate_host(address[0], address[1], allow_loopback=allow_loopback)

        sock = None
        if isinstance(address, tuple) and len(address) == 2 and validated_ips:
            candidate_ips = list(validated_ips)
            src_addr = _extract_source_address(args, kwargs)
            if isinstance(src_addr, tuple) and src_addr and isinstance(src_addr[0], str):
                want_v6 = ':' in src_addr[0]
                candidate_ips = [ip for ip in candidate_ips if (':' in ip) == want_v6]
                if not candidate_ips:
                    raise OSError('No validated IP addresses match requested source_address family')
            last_err = None
            for ip_str in candidate_ips:
                try:
                    sock = orig_fn((ip_str, address[1]), *args, **kwargs)
                    break
                except OSError as exc:
                    last_err = exc
            if sock is None:
                raise last_err
        else:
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

    guarded_create_connection._akis_guarded = True
    return guarded_create_connection


def _curl_uses_proxy(session_obj, req_kwargs):
    if req_kwargs.get('proxy'):
        return True
    proxies = req_kwargs.get('proxies')
    if isinstance(proxies, dict) and any(proxies.values()):
        return True
    sess_proxies = getattr(session_obj, 'proxies', None)
    if isinstance(sess_proxies, dict) and any(sess_proxies.values()):
        return True
    curl_handle = getattr(session_obj, 'curl', None)
    if curl_handle is not None and getattr(curl_handle, '_akis_proxy', None):
        return True
    return False


def _format_curl_resolve_entry(hostname, port, ip_str):
    host_token = hostname.strip('[]')
    ip_token = f'[{ip_str}]' if ':' in ip_str else ip_str
    return f'{host_token}:{port}:{ip_token}'


def _build_guarded_curl_request(orig_curl_req, *, curl_opt_resolve=_CURLOPT_RESOLVE):
    """Wrap curl_cffi Session.request to disable native redirects, validate every hop, and pin resolved IPs."""
    def guarded_curl_request(self, method, url, *args, **kwargs):
        allow_loopback = os.environ.get('AKIS_ALLOW_LOOPBACK_WRITE_URL') == '1'
        base_kwargs = dict(kwargs)
        follow_redirects = bool(base_kwargs.pop('allow_redirects', True))
        raw_max = base_kwargs.get('max_redirects', _MAX_CURL_REDIRECTS)
        try:
            max_hops = min(_MAX_CURL_REDIRECTS, max(0, int(raw_max)))
        except (TypeError, ValueError):
            max_hops = _MAX_CURL_REDIRECTS
        base_kwargs['allow_redirects'] = False

        current_method = method
        current_url = url
        uses_proxy = _curl_uses_proxy(self, base_kwargs)

        for hop in range(max_hops + 1):
            parsed = urlsplit(str(current_url or ''))
            if parsed.scheme not in ('http', 'https'):
                raise ValueError('İzin verilmeyen medya adresi.')
            validated_ips = validate_destination(current_url, allow_loopback=allow_loopback)
            port = parsed.port or (443 if parsed.scheme == 'https' else 80)

            hop_kwargs = dict(base_kwargs)
            need_pin = (
                not uses_proxy
                and curl_opt_resolve is not None
                and bool(validated_ips)
                and bool(parsed.hostname)
                and not _is_ip_literal(parsed.hostname)
            )
            sess_curl_opts = getattr(self, 'curl_options', None)
            use_session_opts = isinstance(sess_curl_opts, dict)
            prev_sess_opts = None
            if need_pin:
                preferred_ip = next((ip for ip in validated_ips if ':' not in ip), validated_ips[0])
                resolve_entry = _format_curl_resolve_entry(parsed.hostname, port, preferred_ip)
                if use_session_opts:
                    prev_sess_opts = dict(sess_curl_opts)
                    opts = dict(sess_curl_opts)
                    existing = opts.get(curl_opt_resolve)
                    resolve_list = list(existing) if isinstance(existing, (list, tuple)) else ([] if existing is None else [existing])
                    resolve_list.append(resolve_entry)
                    opts[curl_opt_resolve] = resolve_list
                    self.curl_options = opts
                else:
                    opts = dict(hop_kwargs.get('curl_options') or {})
                    existing = opts.get(curl_opt_resolve)
                    resolve_list = list(existing) if isinstance(existing, (list, tuple)) else ([] if existing is None else [existing])
                    resolve_list.append(resolve_entry)
                    opts[curl_opt_resolve] = resolve_list
                    hop_kwargs['curl_options'] = opts

            try:
                resp = orig_curl_req(self, current_method, current_url, *args, **hop_kwargs)
            finally:
                if prev_sess_opts is not None:
                    self.curl_options = prev_sess_opts

            primary_ip = getattr(resp, 'primary_ip', None)
            if not uses_proxy and isinstance(primary_ip, str) and primary_ip.strip():
                try:
                    _validate_ip(primary_ip, allow_loopback=allow_loopback)
                except Exception:
                    close_fn = getattr(resp, 'close', None)
                    if callable(close_fn):
                        try:
                            close_fn()
                        except Exception:
                            pass
                    raise

            status = getattr(resp, 'status_code', None)
            headers = getattr(resp, 'headers', None) or {}
            location = headers.get('location') or headers.get('Location')
            if not follow_redirects or status not in _REDIRECT_STATUSES or not location:
                return resp

            close_fn = getattr(resp, 'close', None)
            if callable(close_fn):
                try:
                    close_fn()
                except Exception:
                    pass

            if hop >= max_hops:
                raise ValueError('Çok fazla yönlendirme (redirect) algılandı.')

            next_url = urljoin(current_url, str(location).strip())
            next_parsed = urlsplit(next_url)
            if next_parsed.scheme not in ('http', 'https'):
                raise ValueError('İzin verilmeyen medya adresi.')

            # Switch POST -> GET on 303 (or 301/302 POST) per RFC 9110.
            method_upper = str(current_method or 'GET').upper()
            if status == 303 or (status in (301, 302) and method_upper == 'POST'):
                current_method = 'GET'
                for body_key in ('data', 'json', 'files'):
                    base_kwargs.pop(body_key, None)
                if isinstance(base_kwargs.get('headers'), dict):
                    base_kwargs['headers'] = {
                        k: v for k, v in base_kwargs['headers'].items()
                        if str(k).lower() not in ('content-length', 'content-type')
                    }

            # Strip sensitive auth/cookie headers on cross-origin redirects.
            prev_origin = (parsed.scheme, (parsed.hostname or '').lower(), port)
            next_port = next_parsed.port or (443 if next_parsed.scheme == 'https' else 80)
            next_origin = (next_parsed.scheme, (next_parsed.hostname or '').lower(), next_port)
            if prev_origin != next_origin and isinstance(base_kwargs.get('headers'), dict):
                base_kwargs['headers'] = {
                    k: v for k, v in base_kwargs['headers'].items()
                    if str(k).lower() not in _CROSS_ORIGIN_STRIP_HEADERS
                }

            current_url = next_url

        raise ValueError('Çok fazla yönlendirme (redirect) algılandı.')

    guarded_curl_request._akis_guarded = True
    return guarded_curl_request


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
            opt_resolve = _CURLOPT_RESOLVE
            opt_proxy = None
            try:
                from curl_cffi.const import CurlOpt
                opt_resolve = getattr(CurlOpt, 'RESOLVE', _CURLOPT_RESOLVE)
                opt_proxy = getattr(CurlOpt, 'PROXY', None)
            except Exception:
                pass

            if opt_proxy is not None:
                try:
                    from curl_cffi.curl import Curl
                    orig_setopt = Curl.setopt
                    if not getattr(orig_setopt, '_akis_proxy_tracked', False):
                        def tracked_setopt(self, option, value):
                            if option == opt_proxy:
                                self._akis_proxy = bool(value)
                            return orig_setopt(self, option, value)
                        tracked_setopt._akis_proxy_tracked = True
                        Curl.setopt = tracked_setopt
                except Exception:
                    pass

            orig_curl_req = curl_requests.Session.request
            curl_requests.Session.request = _build_guarded_curl_request(
                orig_curl_req, curl_opt_resolve=opt_resolve,
            )
        except Exception:
            pass
        _INSTALLED = True
