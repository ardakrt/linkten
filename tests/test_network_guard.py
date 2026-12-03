import socket
import unittest
import urllib.request
from unittest.mock import patch
from linkten.network_guard import install,validate_destination


class NetworkGuardTests(unittest.TestCase):
    def test_private_and_metadata_destinations_are_rejected(self):
        for address in ('127.0.0.1','169.254.169.254','10.0.0.1','192.168.1.1','::1','fc00::1'):
            with self.subTest(address=address),patch('linkten.network_guard.socket.getaddrinfo',return_value=[(socket.AF_INET,socket.SOCK_STREAM,6,'',(address,443))]):
                with self.assertRaises(ValueError):validate_destination('https://media.example.invalid/video')

    def test_redirect_is_checked_before_proxy_request(self):
        original=urllib.request.Request.__init__
        try:
            import requests
            original_send=requests.Session.send
        except ImportError:
            requests=None
        try:
            install()
            def resolve(host,*args,**kwargs):
                return [(socket.AF_INET,socket.SOCK_STREAM,6,'',('127.0.0.1' if host=='localhost' else '8.8.8.8',443))]
            with patch('linkten.network_guard.socket.getaddrinfo',side_effect=resolve):
                source=urllib.request.Request('https://media.example.invalid/video')
                with self.assertRaises(ValueError):
                    urllib.request.HTTPRedirectHandler().redirect_request(source,None,302,'Found',{},'http://localhost:8080/dashboard')
        finally:
            urllib.request.Request.__init__=original
            if requests:requests.Session.send=original_send


if __name__=='__main__':unittest.main()
