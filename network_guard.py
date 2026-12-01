"""Validate HTTP destinations, including redirects before a SOCKS proxy sees them."""
import ipaddress
import socket
import threading
import time
from urllib.parse import urlsplit

_REAL_GETADDRINFO = socket.getaddrinfo
_dns_cache = {}
_dns_lock = threading.Lock()
_DNS_TTL = 60.0


def validate_destination(url):
    parsed=urlsplit(url)
    if parsed.scheme not in ('http','https') or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError('İzin verilmeyen medya adresi.')
    host = parsed.hostname.lower()
    port = parsed.port or (443 if parsed.scheme=='https' else 80)
    use_cache = socket.getaddrinfo is _REAL_GETADDRINFO
    now = time.monotonic()
    if use_cache:
        with _dns_lock:
            if _dns_cache.get((host, port), 0.0) > now:
                return
    addresses=socket.getaddrinfo(parsed.hostname,port,type=socket.SOCK_STREAM)
    for item in addresses or ():
        raw_ip = item[4][0].split('%', 1)[0]
        ip = ipaddress.ip_address(raw_ip)
        if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped:
            ip = ip.ipv4_mapped
        if not ip.is_global:
            raise ValueError('Özel ağ adreslerine erişim engellendi.')
    if not addresses:
        raise ValueError('Özel ağ adreslerine erişim engellendi.')
    if use_cache:
        with _dns_lock:
            if len(_dns_cache) > 512:
                expired = [k for k, exp in _dns_cache.items() if exp <= now]
                for k in expired:
                    _dns_cache.pop(k, None)
            _dns_cache[(host, port)] = now + _DNS_TTL


def install():
    import urllib.request
    original=urllib.request.Request.__init__
    def request(self,url,*args,**kwargs):
        validate_destination(url)
        original(self,url,*args,**kwargs)
    urllib.request.Request.__init__=request
    try:
        import requests
        send=requests.Session.send
        def guarded_send(self,request,**kwargs):
            validate_destination(request.url)
            return send(self,request,**kwargs)
        requests.Session.send=guarded_send
    except ImportError:
        pass
