"""Validate HTTP destinations, including redirects before a SOCKS proxy sees them."""
import ipaddress
import socket
from urllib.parse import urlsplit


def validate_destination(url):
    parsed=urlsplit(url)
    if parsed.scheme not in ('http','https') or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError('İzin verilmeyen medya adresi.')
    addresses=socket.getaddrinfo(parsed.hostname,parsed.port or (443 if parsed.scheme=='https' else 80),type=socket.SOCK_STREAM)
    if not addresses or any(not ipaddress.ip_address(a[4][0]).is_global for a in addresses):
        raise ValueError('Özel ağ adreslerine erişim engellendi.')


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
