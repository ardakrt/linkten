#!/usr/bin/env python3
"""
JellyPanel · Apple Swift / iOS Tasarımlı Medya & Sistem Yönetim Konsolu
Gri, beyaz ve siyah monokrom tasarım; yüksek veri yoğunluğu ve gerçek telemetri.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import sys
import shutil
import sqlite3
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from zoneinfo import ZoneInfo

import dashboard_telemetry as telemetry
import tmdb_review as review
import ai_tmdb
import panel_chat
import panel_insights as insights
import video_members
import panel_security
from dashboard_rpc import call

TZ = ZoneInfo("Europe/Istanbul")

# Sistem Yolları
ADMIN_PASS_FILE = Path("/opt/jellyfin/admin.pass")
LOG_XTREAM = Path("/opt/jellyfin/xtream-sync.log")
LOG_MC = Path("/opt/minecraft/logs/latest.log")
LOG_NGINX = Path("/var/log/nginx/error.log")
DB_PATH = Path("/opt/jellyfin/config/data/jellyfin.db")

JF = "http://127.0.0.1:8097"
HOST = "127.0.0.1"
PORT = 8080
CACHE_SEC = 2
SESSION_SEC = 7 * 24 * 3600


def session_cookie(token, max_age):
    # The dashboard is served through HTTPS; proxy headers must not downgrade it.
    return f"dash_token={token}; Path=/dashboard; Max-Age={max_age}; Secure; HttpOnly; SameSite=Lax"


def legacy_cookie_clear():
    return 'dash_token=; Path=/; Max-Age=0; Secure; HttpOnly; SameSite=Lax'


_security = None
def security():
    global _security
    with _lock:
        if _security is None:
            _security=panel_security.Security('/var/lib/jellypanel-web/security.sqlite3',ADMIN_PASS_FILE.read_text().strip())
        return _security

_lock = threading.Lock()
_cache = {"at": 0.0, "data": None}
_jf_token = {"token": None, "exp": 0.0}

def get_client_ip(headers, client_address) -> str:
    if client_address[0] not in ("127.0.0.1", "::1"):
        return client_address[0]
    xff = headers.get("X-Forwarded-For")
    if xff:
        return xff.split(",")[0].strip()
    xri = headers.get("X-Real-IP")
    if xri:
        return xri.strip()
    return client_address[0]

def sh(cmd: list[str], timeout: int = 10) -> str:
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return (out.stdout or out.stderr or "").strip()
    except Exception as exc:
        return str(exc)

def format_bytes(n: int | float) -> str:
    if n >= 1024**3:
        return f"{n / 1024**3:.1f} GB"
    if n >= 1024**2:
        return f"{n / 1024**2:.1f} MB"
    return f"{n / 1024:.0f} KB"

def format_ticks(ticks: int | float | None) -> str:
    if not ticks:
        return "00:00"
    s = int(ticks / 10000000)
    h = s // 3600
    m = (s % 3600) // 60
    sec = s % 60
    if h > 0:
        return f"{h:02d}:{m:02d}:{sec:02d}"
    return f"{m:02d}:{sec:02d}"

def get_admin_token() -> str | None:
    now = time.time()
    with _lock:
        if _jf_token["token"] and now < _jf_token["exp"]:
            return _jf_token["token"]

    if not ADMIN_PASS_FILE.exists():
        return None
    try:
        pw = ADMIN_PASS_FILE.read_text(encoding="utf-8").strip()
        auth = 'MediaBrowser Client="JellyPanel", Device="Server", DeviceId="jellypanel-core", Version="3.0"'
        body = json.dumps({"Username": "arda", "Pw": pw}).encode("utf-8")
        req = urllib.request.Request(
            f"{JF}/Users/AuthenticateByName",
            data=body,
            headers={"Content-Type": "application/json", "Authorization": auth},
            method="POST",
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            data = json.loads(resp.read().decode())
            token = data.get("AccessToken")
            if token:
                with _lock:
                    _jf_token["token"] = token
                    _jf_token["exp"] = now + 1800
                return token
    except Exception:
        pass
    return None


def active_sessions(token: str | None) -> list[dict]:
    if not token:
        return []
    try:
        req = urllib.request.Request(
            f"{JF}/Sessions",
            headers={"Authorization": f'MediaBrowser Client="JellyPanel", Device="Server", DeviceId="jellypanel-core", Version="3.0", Token="{token}"'},
        )
        with urllib.request.urlopen(req, timeout=4) as resp:
            data = json.loads(resp.read().decode())
    except Exception:
        return []

    active = []
    for s in data:
        item = s.get("NowPlayingItem")
        user = s.get("UserName") or "Anonim"
        client = s.get("Client") or s.get("DeviceName") or "Bilinmeyen İstemci"
        device = s.get("DeviceName") or ""
        ip = s.get("RemoteEndPoint") or ""

        if not item:
            continue

        item_type = item.get("Type") or "Medya"
        item_id = item.get("Id")
        play_state = s.get("PlayState", {})
        pos_ticks = play_state.get("PositionTicks", 0)
        run_ticks = item.get("RunTimeTicks", 0)
        pos_str = format_ticks(pos_ticks)
        run_str = format_ticks(run_ticks)
        pct = round(pos_ticks / run_ticks * 100) if run_ticks else 0

        # Transcode vs DirectPlay
        trans_info = s.get("TranscodingInfo")
        if trans_info:
            method = "Transcode"
            method_desc = f"{trans_info.get('VideoCodec', '')}/{trans_info.get('AudioCodec', '')} ({trans_info.get('TranscodeReasons', [''])[0]})"
        else:
            method = "Doğrudan Akış (Direct Play)"
            method_desc = "Kayıpsız / İstemci Donanım İşleme"

        if item_type == "Episode":
            series_name = item.get("SeriesName") or ""
            season_num = item.get("ParentIndexNumber") or 1
            ep_num = item.get("IndexNumber") or 1
            ep_title = item.get("Name") or ""
            display_title = f"{series_name} · S{season_num:02d}E{ep_num:02d} · {ep_title}"
        elif item_type == "Movie":
            display_title = f"{item.get('Name')} ({item.get('ProductionYear', '')})"
        elif item_type == "TvChannel":
            display_title = f"Canlı TV · {item.get('Name')}"
        else:
            display_title = item.get("Name", "Bilinmeyen Başlık")

        active.append({
            "user": user,
            "client": client,
            "device": device,
            "ip": ip,
            "title": display_title,
            "type": item_type,
            "item_id": item_id,
            "method": method,
            "method_desc": method_desc,
            "is_paused": play_state.get("IsPaused", False),
            "pos_str": pos_str,
            "run_str": run_str,
            "pct": pct,
        })
    return active





def collect_all_data() -> dict:
    return telemetry.collect(sys.modules[__name__])

def cookie_token(raw_cookie: str | None) -> str | None:
    if not raw_cookie:
        return None
    for part in raw_cookie.split(";"):
        if "=" in part:
            k, v = part.strip().split("=", 1)
            if k == "dash_token":
                return v
    return None

def check_login(headers) -> bool:
    token = cookie_token(headers.get("Cookie"))
    if not token:
        return False
    return bool(security().authenticate(token))

# ================= APPLE SWIFT / iOS DESIGN TEMPLATE (HIGH DENSITY) =================
HTML_PAGE = Path('/opt/jellyfin/ui/dashboard.html').read_text(encoding='utf-8')

# ================= APPLE SWIFT LOGIN PAGE =================
LOGIN_PAGE = Path('/opt/jellyfin/ui/login.html').read_text(encoding='utf-8')

# ================= HTTP HANDLER =================
class Handler(BaseHTTPRequestHandler):
    server_version = "JellyPanel/3.0"

    def send_body(self, code: int, body: bytes, ctype: str, headers: list[tuple[str, str]] | None = None):
        audit_context=getattr(self,'_audit_context',None)
        self._audit_context=None
        if audit_context:
            try:
                actor,action,detail=audit_context
                call('control.audit',actor,action,'accepted' if code==202 else 'completed' if code<400 else 'failed',detail)
            except Exception:
                print('Dashboard audit could not be persisted',flush=True)
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-cache, no-store, must-revalidate")
        if headers:
            for k, v in headers:
                self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = self.path.split("?", 1)[0].rstrip("/")
        if path.startswith('/dashboard/control/'):
            if not check_login(self.headers):
                self.send_body(401,b'{"error":"unauthorized"}','application/json');return
            try:
                view=path.rsplit('/',1)[-1]
                if view not in ('summary','incidents','resources','akis','backups','audit','maintenance','search','service-map','disk-forecast','library-health','image-cache','media-reports'):raise ValueError('Geçersiz bölüm.')
                query=urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                params={'range':query.get('range',['1h'])[0]} if view=='resources' else {'page':int(query.get('page',['1'])[0])} if view=='audit' else {}
                if view=='library-health':params={'q':query.get('q',[''])[0],'item_id':query.get('item_id',[''])[0]}
                if view=='search':params={'q':query.get('q',[''])[0],'category':query.get('category',['all'])[0]}
                result=call('control.query',view,params)
                self.send_body(200,json.dumps(result,ensure_ascii=False).encode(),'application/json')
            except (ValueError,TypeError) as error:
                self.send_body(400,json.dumps({'error':str(error)[:250]},ensure_ascii=False).encode(),'application/json')
            except Exception:
                self.send_body(503,b'{"error":"Kontrol merkezi verisi alinamadi. Yeniden dene."}','application/json')
            return

        if path == '/dashboard/video-members' or path.startswith('/dashboard/video-members/'):
            if not check_login(self.headers):
                if path == '/dashboard/video-members':
                    self.send_body(302, b'', 'text/plain', [('Location', '/dashboard/login')])
                else:
                    self.send_body(401, b'{"error":"unauthorized"}', 'application/json')
                return
            video_members.get(self, path)
            return

        if path == '/dashboard/ai-status':
            if not check_login(self.headers):
                self.send_body(401, b'{"error":"unauthorized"}', 'application/json')
                return
            query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            result = ai_tmdb.status(query.get('id', [None])[0])
            self.send_body(200, json.dumps(result, ensure_ascii=False).encode(), 'application/json')
            return

        if path in ('/dashboard/review', '/dashboard/tmdb-search'):
            if not check_login(self.headers):
                self.send_body(401, b'{"error":"unauthorized"}', 'application/json')
                return
            try:
                query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                result = review.listing(query) if path.endswith('/review') else review.search(query)
                self.send_body(200, json.dumps(result, ensure_ascii=False).encode(), 'application/json')
            except (ValueError, TypeError) as error:
                self.send_body(400, json.dumps({'error': str(error)}, ensure_ascii=False).encode(), 'application/json')
            except Exception:
                self.send_body(503, b'{"error":"Review temporarily unavailable"}', 'application/json')
            return

        if path in ("", "/"):
            self.send_body(302, b"", "text/plain", [("Location", "/dashboard")])
            return

        if path == "/dashboard/logout":
            self.send_body(405,b'POST required','text/plain',[("Allow","POST")])
            return

        if path == "/dashboard/login":
            html = LOGIN_PAGE.replace("__ERR__", "")
            self.send_body(200, html.encode("utf-8"), "text/html; charset=utf-8")
            return

        public_assets={'/dashboard/manifest.webmanifest':('manifest.webmanifest','application/manifest+json'),'/dashboard/sw.js':('sw.js','application/javascript'),'/dashboard/offline':('offline.html','text/html; charset=utf-8'),'/dashboard/assets/panel-icon.svg':('panel-icon.svg','image/svg+xml'),'/dashboard/assets/panel-icon.png':('panel-icon.png','image/png')}
        if path in public_assets:
            name,ctype=public_assets[path]
            self.send_body(200,Path('/opt/jellyfin/ui',name).read_bytes(),ctype)
            return

        if path in ("/dashboard/assets/dashboard.css", "/dashboard/assets/dashboard.js", "/dashboard/assets/dashboard-insights.js", "/dashboard/assets/control-center.css", "/dashboard/assets/control-center.js"):
            # Shared base CSS also styles the public login page; executable admin
            # assets and admin-only styles require an authenticated session.
            if not path.endswith('/dashboard.css') and not check_login(self.headers):
                self.send_body(401,b'Unauthorized','text/plain');return
            name = path.rsplit("/", 1)[-1]
            ctype = "text/css; charset=utf-8" if name.endswith(".css") else "application/javascript; charset=utf-8"
            self.send_body(200, Path("/opt/jellyfin/ui", name).read_bytes(), ctype)
            return

        if path == '/dashboard/security':
            if not check_login(self.headers):
                self.send_body(401,b'{"error":"unauthorized"}','application/json');return
            data=security().view(cookie_token(self.headers.get('Cookie')))
            self.send_body(200,json.dumps(data,ensure_ascii=False).encode(),'application/json');return

        if path == "/dashboard/logs":
            if not check_login(self.headers):
                self.send_body(401, b'{"error":"unauthorized"}', "application/json")
                return
            query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            source = (query.get("source") or ["tmdb"])[0]
            if source not in ("tmdb", "drive", "xtream", "jellyfin", "minecraft", "nginx"):
                self.send_body(400, b'{"error":"invalid source"}', "application/json")
                return
            self.send_body(200, json.dumps(telemetry.logs(source)).encode(), "application/json")
            return

        if path in ('/dashboard/playback','/dashboard/history','/dashboard/backups'):
            if not check_login(self.headers):
                self.send_body(401, b'{"error":"unauthorized"}', 'application/json')
                return
            try:
                query=urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                if path.endswith('playback'): result=insights.playback(sys.modules[__name__])
                elif path.endswith('backups'): result=insights.backups(sys.modules[__name__])
                else: result=insights.history(page=(query.get('page') or ['1'])[0],include_reads=(query.get('reads') or ['0'])[0]=='1')
                self.send_body(200,json.dumps(result,ensure_ascii=False).encode(),'application/json')
            except ValueError as error:
                self.send_body(400,json.dumps({'error':str(error)},ensure_ascii=False).encode(),'application/json')
            except Exception:
                self.send_body(503,json.dumps({'error':'Veri alınamadı. Yenile ile tekrar dene.'},ensure_ascii=False).encode(),'application/json')
            return

        if path == "/dashboard/status":
            if not check_login(self.headers):
                self.send_body(401, json.dumps({"error": "unauthorized"}).encode(), "application/json")
                return
            data = collect_all_data()
            self.send_body(200, json.dumps(data).encode("utf-8"), "application/json")
            return

        if path == "/dashboard":
            if not check_login(self.headers):
                self.send_body(302, b"", "text/plain", [("Location", "/dashboard/login")])
                return
            self.send_body(200, HTML_PAGE.encode("utf-8"), "text/html; charset=utf-8")
            return

        self.send_body(404, b"Not Found", "text/plain")

    def do_POST(self):
        self._audit_context=None
        path = self.path.split("?", 1)[0].rstrip("/")
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            self.send_body(400, b"Invalid Content-Length", "text/plain")
            return
        if length < 0 or length > 16384:
            self.send_body(413, b"Request too large", "text/plain")
            return
        origin = self.headers.get("Origin")
        if (origin and urllib.parse.urlparse(origin).netloc != self.headers.get("Host")) or self.headers.get('Sec-Fetch-Site')=='cross-site':
            self.send_body(403, b"Cross-origin request denied", "text/plain")
            return
        body = self.rfile.read(length) if length > 0 else b""

        if path in ('/dashboard/logout','/dashboard/security/revoke'):
            if not origin or origin != 'https://'+self.headers.get('Host',''):
                self.send_body(403,b'Origin required','text/plain');return
            token=cookie_token(self.headers.get('Cookie'))
            if path=='/dashboard/logout':
                security().logout(token)
                self.send_body(303,b'','text/plain',[("Location","/dashboard/login"),("Set-Cookie",session_cookie('',0)),("Set-Cookie",legacy_cookie_clear())]);return
            if not check_login(self.headers):
                self.send_body(401,b'{"error":"unauthorized"}','application/json');return
            if self.headers.get('Content-Type','').split(';')[0]!='application/json':
                self.send_body(415,b'JSON required','text/plain');return
            try:
                data=json.loads(body)
                if not isinstance(data,dict):raise ValueError('Geçersiz istek.')
                result=security().revoke(token,data.get('mode'),data.get('id'))
                clear=[('Set-Cookie',session_cookie('',0)),('Set-Cookie',legacy_cookie_clear())] if result['signed_out'] else None
                self.send_body(200,json.dumps(result).encode(),'application/json',clear)
            except (ValueError,TypeError):self.send_body(400,b'{"error":"invalid request"}','application/json')
            except PermissionError:self.send_body(401,b'{"error":"unauthorized"}','application/json')
            return

        if path == "/dashboard/login":
            ip = get_client_ip(self.headers, self.client_address)

            params = urllib.parse.parse_qs(body.decode("utf-8", errors="ignore"))
            u = (params.get("user") or [""])[0].strip()
            p = (params.get("pw") or [""])[0].strip()

            expected_pw = ""
            if ADMIN_PASS_FILE.exists():
                expected_pw = ADMIN_PASS_FILE.read_text(encoding="utf-8").strip()

            is_user_ok = secrets.compare_digest(u.encode(), b'arda')
            is_pass_ok = bool(expected_pw) and secrets.compare_digest(p.encode(), expected_pw.encode())
            outcome=security().attempt(is_user_ok and is_pass_ok,ip,self.headers.get('User-Agent',''))

            if outcome.get('token'):
                tok = outcome['token']
                cookie = session_cookie(tok, SESSION_SEC)
                self.send_body(302, b"", "text/plain", [("Location", "/dashboard"), ("Set-Cookie", legacy_cookie_clear()), ("Set-Cookie", cookie)])
                return

            if outcome.get('locked'):
                html=LOGIN_PAGE.replace('__ERR__','<div class="err">Çok fazla giriş denemesi. Bir süre sonra tekrar dene.</div>')
                self.send_body(429,html.encode(),'text/html; charset=utf-8',[("Retry-After",str(outcome['retry_after']))]);return
            err_msg='<div class="err">Kullanıcı adı veya şifre hatalı.</div>'

            time.sleep(1.2)  # Yapay gecikme (brute-force bot yavaşlatma)
            html = LOGIN_PAGE.replace("__ERR__", err_msg)
            self.send_body(200, html.encode("utf-8"), "text/html; charset=utf-8")
            return

        if not check_login(self.headers):
            self.send_body(401, json.dumps({"error": "unauthorized"}).encode(), "application/json")
            return

        actor='arda'
        if path=='/dashboard/control/action':
            if self.headers.get('Content-Type','').split(';')[0]!='application/json':
                self.send_body(415,b'{"error":"JSON required"}','application/json');return
            try:
                payload=json.loads(body or b'{}')
                if not isinstance(payload,dict):raise ValueError('Geçersiz istek.')
                result=call('control.mutate',payload.get('action'),payload,actor)
                self.send_body(200,json.dumps(result,ensure_ascii=False).encode(),'application/json')
            except (ValueError,TypeError) as error:
                self.send_body(400,json.dumps({'error':str(error)[:250]},ensure_ascii=False).encode(),'application/json')
            except Exception:
                self.send_body(503,b'{"error":"Islem kaydedilemedi. Durumu yenile."}','application/json')
            return
        audit_actions={'/dashboard/api/video-members':'Üyelik yönetimi',
            '/dashboard/api/history-undo':'İşlemi geri al','/dashboard/api/chat-confirm':'Asistan işlemini onayla',
            '/dashboard/api/tmdb-review':'TMDB kararını değiştir','/dashboard/api/ai-start':'Araştırmayı başlat',
            '/dashboard/api/ai-stop':'Araştırmayı durdur','/dashboard/api/sync':'IPTV eşitlemesini başlat',
            '/dashboard/api/jellyfin-backup':'Jellyfin yedeğini başlat','/dashboard/api/clear-cache':'Görsel önbelleğini temizle'}
        if path in audit_actions:
            try:raw=json.loads(body or b'{}')
            except ValueError:raw={}
            detail={k:raw[k] for k in ('action','id','member_id') if isinstance(raw,dict) and k in raw and isinstance(raw[k],(str,int))}
            self._audit_context=(actor,audit_actions[path],detail)

        if path == '/dashboard/api/video-members':
            video_members.post(self, body)
            return

        if path=='/dashboard/api/history-undo':
            try:
                payload=json.loads(body or b'{}')
                if not isinstance(payload,dict): raise ValueError('Geçersiz istek.')
                result=insights.undo_action(int(payload.get('id',0)))
                self.send_body(200,json.dumps(result,ensure_ascii=False).encode(),'application/json')
            except (ValueError,TypeError) as error:
                self.send_body(400,json.dumps({'error':str(error)},ensure_ascii=False).encode(),'application/json')
            except Exception:
                self.send_body(503,json.dumps({'error':'Geri alma tamamlanamadı. Güncel ayarı kontrol et.'},ensure_ascii=False).encode(),'application/json')
            return

        if path in ('/dashboard/api/chat', '/dashboard/api/chat-confirm'):
            try:
                payload = json.loads(body or b'{}')
                if not isinstance(payload, dict): raise ValueError('Geçersiz istek.')
                session = cookie_token(self.headers.get('Cookie', ''))
                payload['_actor']=actor
                fn = panel_chat.confirm if path.endswith('chat-confirm') else panel_chat.respond
                result = fn(session, payload, sys.modules[__name__])
                self.send_body(200, json.dumps(result, ensure_ascii=False).encode(), 'application/json')
            except ValueError as error:
                self.send_body(400, json.dumps({'error': str(error)}, ensure_ascii=False).encode(), 'application/json')
            except Exception as error:
                print('Panel chat error:', type(error).__name__, flush=True)
                self.send_body(503, json.dumps({'error': 'Sohbet şu anda yanıt veremiyor. Yeniden dene.'}, ensure_ascii=False).encode(), 'application/json')
            return

        if path == "/dashboard/api/tmdb-review":
            try:
                payload = json.loads(body)
                if not isinstance(payload, dict):
                    raise ValueError('Geçersiz istek.')
                result = review.decide(payload)
                self.send_body(200, json.dumps(result, ensure_ascii=False).encode(), "application/json")
            except (ValueError, TypeError) as error:
                self.send_body(400, json.dumps({'error': str(error)}, ensure_ascii=False).encode(), "application/json")
            except Exception:
                self.send_body(503, json.dumps({'error': 'İnceleme kaydı şu anda kullanılamıyor. Yeniden dene.'}, ensure_ascii=False).encode(), "application/json")
            return

        if path in ('/dashboard/api/ai-start', '/dashboard/api/ai-stop'):
            try:
                payload = json.loads(body or b'{}')
                if not isinstance(payload, dict): raise ValueError('Geçersiz istek.')
                result = ai_tmdb.start(payload) if path.endswith('ai-start') else ai_tmdb.stop()
                self.send_body(202, json.dumps(result, ensure_ascii=False).encode(), 'application/json')
            except (ValueError, TypeError) as error:
                self.send_body(400, json.dumps({'error': str(error)}, ensure_ascii=False).encode(), 'application/json')
            except Exception:
                self.send_body(503, b'{"error":"AI queue unavailable"}', 'application/json')
            return

        if path == "/dashboard/api/sync":
            call('unit.start','xtream-sync.service')
            res = json.dumps({"status": "ok", "message": "IPTV Eşitlemesi arka planda tetiklendi."}).encode()
            self.send_body(200, res, "application/json")
            return

        if path == '/dashboard/api/jellyfin-backup':
            call('unit.start','jellyfin-backup.service')
            self.send_body(202, json.dumps({'status': 'ok', 'message': 'Jellyfin yedeği arka planda başlatıldı. Aktif oynatma varsa uygun zamanı bekler.'}, ensure_ascii=False).encode(), 'application/json')
            return

        if path == "/dashboard/api/clear-cache":
            call('cache.clear')
            res = json.dumps({"status": "ok", "message": "Nginx görsel önbelleği temizlendi."}).encode()
            self.send_body(200, res, "application/json")
            return

        self.send_body(404, b"Not Found", "text/plain")

def run():
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print(f"JellyPanel başlatıldı: http://{HOST}:{PORT}/dashboard")
    server.serve_forever()

if __name__ == "__main__":
    run()
