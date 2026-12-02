"""Authenticated JellyPanel bridge; only its existing admin session can reach this."""
import json
import urllib.request
import urllib.error
from pathlib import Path

ROOT = Path('/opt/jellyfin/ui')
KEY = Path('/etc/video-downloader-members.key')


def backend(method='GET', payload=None, endpoint='video-members'):
    req = urllib.request.Request('http://127.0.0.1:8188/internal/'+endpoint, method=method,
        data=json.dumps(payload).encode() if payload is not None else None,
        headers={'X-Members-Key': KEY.read_text().strip(), 'Content-Type': 'application/json'})
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(req, timeout=15) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as error:
        return error.code, error.read()


def get(handler, path):
    assets = {
        '/dashboard/video-members': ('video-members.html', 'text/html; charset=utf-8'),
        '/dashboard/video-members/assets/members.css': ('video-members.css', 'text/css; charset=utf-8'),
        '/dashboard/video-members/assets/members.js': ('video-members.js', 'application/javascript; charset=utf-8'),
    }
    try:
        if path == '/dashboard/video-members/statistics':
            code, body = backend(endpoint='video-statistics')
            handler.send_body(code, body, 'application/json')
        elif path == '/dashboard/video-members/data':
            code, body = backend()
            handler.send_body(code, body, 'application/json')
        elif path in assets:
            name, mime = assets[path]
            handler.send_body(200, (ROOT / name).read_bytes(), mime)
        else:
            handler.send_body(404, b'Not found', 'text/plain')
    except Exception:
        handler.send_body(503, json.dumps({'error': 'Üyelik servisine erişilemiyor. Biraz sonra yeniden dene.'}, ensure_ascii=False).encode(), 'application/json')


def post(handler, body):
    if handler.headers.get('Content-Type', '').split(';')[0] != 'application/json':
        handler.send_body(415, b'{"error":"JSON required"}', 'application/json')
        return
    try:
        payload = json.loads(body)
        if not isinstance(payload, dict):
            raise ValueError()
        code, result = backend('POST', payload)
        handler.send_body(code, result, 'application/json')
    except (ValueError, TypeError):
        handler.send_body(400, b'{"error":"Invalid request"}', 'application/json')
    except Exception:
        handler.send_body(503, json.dumps({'error': 'İşlem tamamlanamadı. Listeyi yenileyip tekrar dene.'}, ensure_ascii=False).encode(), 'application/json')
