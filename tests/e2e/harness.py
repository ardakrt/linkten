"""Opaque-box E2E server harness, boundary mocks, cookie-aware HTTP/SSE client, and Playwright helpers.

Runs an isolated child-process Flask server against a temporary DATA_DIR with boundary-only mocks:
- Fake SMTP TCP server logging emails to a JSONL file (never touches members.sqlite3).
- Fake Google OAuth / Spotify / Threads boundary HTTP server routed via urllib.request.urlopen.
- Deterministic subprocess boundary simulator for yt-dlp, ffmpeg, ffprobe, and photo_extract.py.
- SSRF-preserving DNS shim mapping only known public platform test domains to 93.184.216.34.
"""

from __future__ import annotations

import argparse
import base64
from dataclasses import dataclass, field
from email import policy
from email.parser import BytesParser
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import signal
import socket
import socketserver
import subprocess
import sys
import tempfile
import threading
import time
import types
from urllib.parse import parse_qs, quote, urlsplit, urlunsplit
import zipfile

WORKSPACE_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_GOOGLE_CLIENT_ID = 'e2e-test-client.apps.googleusercontent.com'
DEFAULT_ADMIN_KEY = 'e2e-admin-secret-key-0123456789'

PUBLIC_TEST_DOMAINS = frozenset({
    'youtube.com', 'www.youtube.com', 'm.youtube.com', 'music.youtube.com', 'youtu.be',
    'x.com', 'www.x.com', 'twitter.com', 'www.twitter.com', 'mobile.twitter.com',
    'instagram.com', 'www.instagram.com',
    'tiktok.com', 'www.tiktok.com', 'm.tiktok.com', 'vm.tiktok.com', 'vt.tiktok.com',
    'facebook.com', 'www.facebook.com', 'm.facebook.com', 'web.facebook.com', 'mbasic.facebook.com',
    'fb.watch', 'www.fb.watch',
    'open.spotify.com', 'play.spotify.com', 'i.scdn.co',
    'reddit.com', 'www.reddit.com', 'old.reddit.com', 'v.redd.it',
    'soundcloud.com', 'www.soundcloud.com', 'on.soundcloud.com', 'm.soundcloud.com',
    'twitch.tv', 'www.twitch.tv', 'clips.twitch.tv',
    'pinterest.com', 'www.pinterest.com', 'pin.it',
    'threads.net', 'www.threads.net', 'threads.com', 'www.threads.com',
    'bsky.app', 'www.bsky.app',
    'vimeo.com', 'www.vimeo.com', 'player.vimeo.com',
})

BOUNDARY_HTTP_HOSTS = frozenset({
    'oauth2.googleapis.com',
    'openidconnect.googleapis.com',
    'open.spotify.com',
    'i.scdn.co',
    'api.song.link',
    'music.youtube.com',
    'www.youtube.com',
})


def make_b64_oauth_token(claims: dict) -> str:
    """Encode deterministic OAuth claims into a token recognized by the fake Google OAuth server."""
    raw = json.dumps(claims, separators=(',', ':')).encode('utf-8')
    return 'tok_' + base64.urlsafe_b64encode(raw).decode('ascii').rstrip('=')


def _decode_b64_oauth_token(token: str) -> dict | None:
    if not isinstance(token, str) or not token.startswith('tok_'):
        return None
    body = token[4:]
    padded = body + '=' * (-len(body) % 4)
    try:
        data = json.loads(base64.urlsafe_b64decode(padded.encode('ascii')).decode('utf-8'))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def _minimal_jpeg_bytes() -> bytes:
    # Small valid JPEG header + EOI (with APP0 marker) for image boundary outputs.
    return (
        b'\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x01\x00H\x00H\x00\x00'
        b'\xff\xdb\x00C\x00' + b'\x08' * 64 +
        b'\xff\xc0\x00\x0b\x08\x00\x01\x00\x01\x01\x01\x11\x00'
        b'\xff\xda\x00\x08\x01\x01\x00\x00?\x00\xd2\xcf \xff\xd9'
    )


def _minimal_mp4_bytes(tag: str = 'e2e') -> bytes:
    payload = tag.encode('utf-8', 'replace')[:64]
    return b'\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom\x00\x00\x00\x10mdat' + payload


def _minimal_audio_bytes(fmt: str = 'mp3', tag: str = 'e2e') -> bytes:
    payload = tag.encode('utf-8', 'replace')[:64]
    if fmt == 'flac':
        return b'fLaC\x00\x00\x00"\x10\x00\x10\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00\x00' + payload
    if fmt == 'opus':
        return b'OggS\x00\x02' + b'\x00' * 20 + b'OpusHead\x01\x02' + payload
    if fmt == 'm4a':
        return b'\x00\x00\x00\x18ftypM4A \x00\x00\x00\x00M4A mp42\x00\x00\x00\x10mdat' + payload
    return b'ID3\x03\x00\x00\x00\x00\x00\x00\xff\xfb\x90\x64' + payload


# ---------------------------------------------------------------------------
# Child Server Boundary Services (Fake SMTP, Fake OAuth/Spotify HTTP, Subprocess)
# ---------------------------------------------------------------------------

class _FakeSMTPHandler(socketserver.StreamRequestHandler):
    def handle(self):
        smtp_log: Path = self.server.smtp_log
        lock: threading.Lock = self.server.log_lock
        self.wfile.write(b'220 linkten-e2e-smtp ESMTP\r\n')
        self.wfile.flush()
        mail_from = ''
        rcpt_to: list[str] = []
        in_data = False
        data_lines: list[bytes] = []
        while True:
            line = self.rfile.readline(65536)
            if not line:
                break
            if in_data:
                if line in (b'.\r\n', b'.\n'):
                    raw_msg = b''.join(data_lines)
                    parsed = BytesParser(policy=policy.default).parsebytes(raw_msg)
                    subject = str(parsed.get('Subject', ''))
                    body_parts: list[str] = []
                    if parsed.is_multipart():
                        for part in parsed.walk():
                            if part.get_content_type() in ('text/plain', 'text/html'):
                                try:
                                    body_parts.append(part.get_content())
                                except Exception:
                                    pass
                    else:
                        try:
                            body_parts.append(parsed.get_content())
                        except Exception:
                            body_parts.append(raw_msg.decode('utf-8', 'replace'))
                    combined = subject + '\n' + '\n'.join(str(p) for p in body_parts)
                    code_match = re.search(r'\b(\d{6})\b', combined)
                    entry = {
                        'ts': time.time(),
                        'from': mail_from,
                        'to': rcpt_to,
                        'subject': subject,
                        'text': '\n'.join(str(p) for p in body_parts),
                        'code': code_match.group(1) if code_match else None,
                    }
                    with lock:
                        with smtp_log.open('a', encoding='utf-8') as fh:
                            fh.write(json.dumps(entry, ensure_ascii=False) + '\n')
                    in_data = False
                    data_lines.clear()
                    self.wfile.write(b'250 2.0.0 Ok\r\n')
                    self.wfile.flush()
                else:
                    if line.startswith(b'..'):
                        line = line[1:]
                    data_lines.append(line)
                continue

            cmd_line = line.decode('utf-8', 'replace').strip()
            upper = cmd_line.upper()
            if upper.startswith('EHLO') or upper.startswith('HELO'):
                self.wfile.write(b'250-linkten-e2e-smtp\r\n250 AUTH PLAIN LOGIN\r\n')
            elif upper.startswith('AUTH'):
                self.wfile.write(b'235 2.7.0 Authentication successful\r\n')
            elif upper.startswith('MAIL FROM:'):
                mail_from = cmd_line.split(':', 1)[1].strip().strip('<>')
                self.wfile.write(b'250 2.1.0 Ok\r\n')
            elif upper.startswith('RCPT TO:'):
                rcpt_to.append(cmd_line.split(':', 1)[1].strip().strip('<>'))
                self.wfile.write(b'250 2.1.5 Ok\r\n')
            elif upper == 'DATA':
                in_data = True
                data_lines.clear()
                self.wfile.write(b'354 End data with <CR><LF>.<CR><LF>\r\n')
            elif upper == 'NOOP':
                self.wfile.write(b'250 2.0.0 Ok\r\n')
            elif upper == 'RSET':
                mail_from = ''
                rcpt_to.clear()
                self.wfile.write(b'250 2.0.0 Ok\r\n')
            elif upper == 'QUIT':
                self.wfile.write(b'221 2.0.0 Bye\r\n')
                self.wfile.flush()
                break
            else:
                self.wfile.write(b'250 Ok\r\n')
            self.wfile.flush()


class _FakeSMTPServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, smtp_log: Path):
        self.smtp_log = smtp_log
        self.log_lock = threading.Lock()
        super().__init__(('127.0.0.1', 0), _FakeSMTPHandler)


def _make_boundary_http_handler(default_google_client_id: str):
    class BoundaryHandler(BaseHTTPRequestHandler):
        protocol_version = 'HTTP/1.1'

        def log_message(self, format, *args):  # noqa: A002
            return

        def _send_json(self, code: int, payload: dict):
            raw = json.dumps(payload).encode('utf-8')
            self.send_response(code)
            self.send_header('Content-Type', 'application/json')
            self.send_header('Content-Length', str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def _send_bytes(self, code: int, ctype: str, data: bytes):
            self.send_response(code)
            self.send_header('Content-Type', ctype)
            self.send_header('Content-Length', str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _resolve_token_claims(self, token: str) -> dict | None:
            if not token or token == 'invalid-token':
                return None
            decoded = _decode_b64_oauth_token(token)
            if decoded is not None:
                return decoded
            if token == 'wrong-aud-token':
                return {
                    'aud': 'wrong-client.apps.googleusercontent.com',
                    'sub': 'google-wrong-aud',
                    'email': 'wrongaud@example.com',
                    'email_verified': 'true',
                    'name': 'Wrong Aud',
                }
            if token == 'unverified-email-token':
                return {
                    'aud': default_google_client_id,
                    'sub': 'google-unverified',
                    'email': 'unverified@example.com',
                    'email_verified': 'false',
                    'name': 'Unverified User',
                }
            if token == 'mismatch-sub-token':
                return {
                    'aud': default_google_client_id,
                    'sub': 'sub-tokeninfo-only',
                    'userinfo_sub': 'sub-userinfo-mismatch',
                    'email': 'mismatch@example.com',
                    'email_verified': 'true',
                    'name': 'Mismatch User',
                }
            if token.startswith('valid-'):
                slug = re.sub(r'[^a-zA-Z0-9_-]', '', token[len('valid-'):]) or 'user1'
                return {
                    'aud': default_google_client_id,
                    'sub': f'sub-{slug}',
                    'email': f'{slug}@example.com',
                    'email_verified': 'true',
                    'name': f'OAuth {slug}',
                }
            return None

        def do_GET(self):  # noqa: N802
            parsed = urlsplit(self.path)
            qs = parse_qs(parsed.query)
            if parsed.path == '/tokeninfo':
                tok = (qs.get('id_token') or qs.get('access_token') or [''])[0]
                claims = self._resolve_token_claims(tok)
                if not claims:
                    self._send_json(400, {'error': 'invalid_token'})
                    return
                resp = {
                    'iss': claims.get('iss', 'https://accounts.google.com'),
                    'aud': claims.get('aud', default_google_client_id),
                    'sub': claims.get('sub', 'sub-default'),
                    'email': claims.get('email', 'oauth@example.com'),
                    'email_verified': str(claims.get('email_verified', 'true')).lower(),
                    'name': claims.get('name', 'OAuth User'),
                }
                self._send_json(200, resp)
                return

            if parsed.path == '/v1/userinfo':
                auth = self.headers.get('Authorization', '')
                tok = auth[7:].strip() if auth.lower().startswith('bearer ') else ''
                claims = self._resolve_token_claims(tok)
                if not claims:
                    self._send_json(401, {'error': 'invalid_token'})
                    return
                resp = {
                    'sub': claims.get('userinfo_sub', claims.get('sub', 'sub-default')),
                    'email': claims.get('email', 'oauth@example.com'),
                    'email_verified': str(claims.get('email_verified', 'true')).lower() == 'true',
                    'name': claims.get('name', 'OAuth User'),
                }
                self._send_json(200, resp)
                return

            if parsed.path.startswith('/embed/'):
                parts = parsed.path.strip('/').split('/')
                kind = parts[1] if len(parts) > 1 else 'track'
                sp_id = parts[2] if len(parts) > 2 else '4cOdK2wGLETKBW3PvgPWqT'
                if kind in ('playlist', 'album'):
                    entity = {
                        'name': f'E2E Spotify {kind.title()}',
                        'subtitle': 'E2E Artist',
                        'coverArt': {'sources': [{'url': 'https://i.scdn.co/image/ab67616d0000b273mockcover', 'width': 640}]},
                        'trackList': [
                            {
                                'uri': f'spotify:track:111111111111111111111{idx}',
                                'title': f'Playlist Track {idx}',
                                'subtitle': 'E2E Artist',
                                'duration': 180000,
                            }
                            for idx in range(1, 4)
                        ],
                    }
                else:
                    entity = {
                        'name': f'Midnight Song {sp_id[:6]}',
                        'artists': [{'name': 'E2E Artist'}],
                        'albumName': 'E2E Album',
                        'releaseDate': {'isoString': '2025-01-01'},
                        'duration': 185000,
                        'coverArt': {'sources': [{'url': 'https://i.scdn.co/image/ab67616d0000b273mockcover', 'width': 640}]},
                    }
                next_data = json.dumps({'props': {'pageProps': {'state': {'data': {'entity': entity}}}}})
                html_doc = f'<!doctype html><html><body><script id="__NEXT_DATA__" type="application/json">{next_data}</script></body></html>'
                self._send_bytes(200, 'text/html; charset=utf-8', html_doc.encode('utf-8'))
                return

            if parsed.path.startswith('/image/'):
                self._send_bytes(200, 'image/jpeg', _minimal_jpeg_bytes())
                return

            if parsed.path == '/oembed':
                self._send_json(200, {'title': 'E2E Artist - Midnight Song'})
                return

            if parsed.path.startswith('/v1-alpha.1/'):
                self._send_json(404, {'error': 'not_found'})
                return

            self._send_json(404, {'error': 'not_found'})

        def do_POST(self):  # noqa: N802
            length = int(self.headers.get('Content-Length') or 0)
            if length > 0:
                self.rfile.read(length)
            self._send_json(200, {})

    return BoundaryHandler


class _SimCompleted:
    def __init__(self, args, returncode=0, stdout='', stderr=''):
        self.args = args
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


class _SimPopen:
    """In-process deterministic subprocess simulator writing real stdout/files & responding to poll/wait/kill."""

    def __init__(self, args, *, stdout=None, stderr=None, cwd=None, cmd_log: Path, cmd_lock: threading.Lock):
        self.args = [str(a) for a in args]
        self.stdout_target = stdout
        self.stderr_target = stderr
        self.cwd = Path(cwd) if cwd else Path.cwd()
        self.cmd_log = cmd_log
        self.cmd_lock = cmd_lock
        self.pid = os.getpid() + secrets.randbelow(50000) + 1000
        self.returncode = None
        self.stdin = io.BytesIO()
        self.stdout = None
        self._cancelled = threading.Event()
        self._done = threading.Event()
        self._captured_stdout = ''
        self._captured_stderr = ''
        self._record_invocation()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _record_invocation(self):
        entry = {'ts': time.time(), 'args': self.args, 'cwd': str(self.cwd)}
        with self.cmd_lock:
            with self.cmd_log.open('a', encoding='utf-8') as fh:
                fh.write(json.dumps(entry, ensure_ascii=False) + '\n')

    def _write_log(self, text: str):
        self._captured_stdout += text
        if self.stdout_target is not None and not getattr(self.stdout_target, 'closed', True):
            try:
                data = text.encode('utf-8') if 'b' in getattr(self.stdout_target, 'mode', 'b') else text
                self.stdout_target.write(data)
                self.stdout_target.flush()
            except Exception:
                pass

    def _extract_url(self) -> str:
        if '--' in self.args:
            idx = self.args.index('--')
            if idx + 1 < len(self.args):
                return self.args[idx + 1]
        for arg in reversed(self.args):
            if arg.startswith('https://') or arg.startswith('http://') or arg.startswith('ytsearch'):
                return arg
        return ''

    def _platform_title(self, url: str) -> str:
        host = (urlsplit(url).hostname or '').lower()
        for name, doms in (
            ('YouTube', ('youtube.com', 'youtu.be')),
            ('Reddit', ('reddit.com', 'v.redd.it')),
            ('SoundCloud', ('soundcloud.com',)),
            ('Twitch', ('twitch.tv',)),
            ('Pinterest', ('pinterest.com', 'pin.it')),
            ('Threads', ('threads.net', 'threads.com')),
            ('Bluesky', ('bsky.app',)),
            ('Vimeo', ('vimeo.com',)),
            ('Instagram', ('instagram.com',)),
            ('TikTok', ('tiktok.com',)),
            ('X', ('x.com', 'twitter.com')),
            ('Facebook', ('facebook.com', 'fb.watch')),
        ):
            if any(host == d or host.endswith('.' + d) for d in doms):
                return f'{name} E2E Sample'
        return 'E2E Sample Media'

    def _build_inspect_json(self, url: str) -> dict:
        title = self._platform_title(url)
        if url.startswith('ytsearch'):
            return {
                '_type': 'playlist',
                'entries': [
                    {
                        'id': 'jNQXAC9IVRw',
                        'url': 'https://www.youtube.com/watch?v=jNQXAC9IVRw',
                        'title': 'E2E Artist - Midnight Song',
                        'duration': 185,
                        'uploader': 'E2E Artist',
                    }
                ],
            }
        if '--yes-playlist' in self.args:
            return {
                '_type': 'playlist',
                'title': 'E2E YouTube Playlist',
                'uploader': 'E2E Channel',
                'playlist_count': 2,
                'entries': [
                    {'id': 'jNQXAC9IVRw', 'title': 'Playlist Video 1', 'duration': 120, 'uploader': 'E2E Channel'},
                    {'id': 'dQw4w9WgXcQ', 'title': 'Playlist Video 2', 'duration': 210, 'uploader': 'E2E Channel'},
                ],
            }
        if 'PHOTO' in url or '/photo/' in url or any('photo_extract.py' in a for a in self.args):
            return {
                '_type': 'playlist',
                'title': 'E2E Photo Post',
                'entries': [
                    {'id': 'p1', 'thumbnails': [{'url': 'https://i.scdn.co/image/p1', 'width': 1080, 'height': 1080}]},
                    {'id': 'p2', 'thumbnails': [{'url': 'https://i.scdn.co/image/p2', 'width': 1080, 'height': 1350}]},
                ],
            }
        if 'MULTI_X' in url or 'MULTI_VIDEO' in url:
            def _entry(idx: int):
                return {
                    'id': f'entry_{idx}',
                    'title': f'Multi Video Entry {idx}',
                    'duration': 45 * idx,
                    'thumbnail': 'https://i.scdn.co/image/thumb',
                    'formats': [
                        {'format_id': '18', 'ext': 'mp4', 'height': 360, 'width': 640, 'vcodec': 'avc1', 'acodec': 'mp4a', 'filesize': 2_000_000 * idx},
                        {'format_id': '22', 'ext': 'mp4', 'height': 720, 'width': 1280, 'vcodec': 'avc1', 'acodec': 'mp4a', 'filesize': 5_000_000 * idx},
                        {'format_id': '137', 'ext': 'mp4', 'height': 1080, 'width': 1920, 'vcodec': 'avc1', 'acodec': 'none', 'filesize': 9_000_000 * idx},
                        {'format_id': '140', 'ext': 'm4a', 'vcodec': 'none', 'acodec': 'mp4a', 'filesize': 1_000_000 * idx},
                    ],
                }
            return {
                '_type': 'playlist',
                'title': 'Multi Video Post',
                'entries': [_entry(1), _entry(2)],
            }
        if 'AUDIO_ONLY' in url or 'soundcloud.com' in url:
            return {
                'id': 'sc_track_1',
                'title': title,
                'duration': 180,
                'thumbnail': 'https://i.scdn.co/image/sc',
                'formats': [
                    {'format_id': 'http_mp3', 'ext': 'mp3', 'vcodec': 'none', 'acodec': 'mp3', 'abr': 320, 'filesize': 4_500_000},
                ],
            }
        dur = 180
        if 'LONG_GUEST' in url:
            dur = 1200  # 20 min > 15 min guest limit
        elif 'HUGE_2GB' in url:
            dur = 120
        big = 2_500_000_000 if 'HUGE_2GB' in url else 4_200_000
        return {
            'id': 'e2e_vid_1',
            'webpage_url': url,
            'title': title,
            'duration': dur,
            'thumbnail': 'https://i.scdn.co/image/thumb',
            'chapters': [
                {'title': 'Intro', 'start_time': 0.0, 'end_time': 30.0},
                {'title': 'Main Segment', 'start_time': 30.0, 'end_time': 120.0},
                {'title': 'Outro', 'start_time': 120.0, 'end_time': 180.0},
            ],
            'subtitles': {
                'tr': [{'ext': 'vtt', 'name': 'Turkish'}],
                'en': [{'ext': 'vtt', 'name': 'English'}],
                'en-US': [{'ext': 'srt', 'name': 'English (US)'}],
            },
            'automatic_captions': {
                'en': [{'ext': 'vtt', 'name': 'English (auto)'}],
            },
            'formats': [
                {'format_id': '18', 'ext': 'mp4', 'height': 360, 'width': 640, 'fps': 30, 'vcodec': 'avc1.42001E', 'acodec': 'mp4a.40.2', 'dynamic_range': 'SDR', 'filesize': 1_500_000},
                {'format_id': '22', 'ext': 'mp4', 'height': 720, 'width': 1280, 'fps': 30, 'vcodec': 'avc1.64001F', 'acodec': 'mp4a.40.2', 'dynamic_range': 'SDR', 'filesize': big},
                {'format_id': '137', 'ext': 'mp4', 'height': 1080, 'width': 1920, 'fps': 30, 'vcodec': 'avc1.640028', 'acodec': 'none', 'dynamic_range': 'SDR', 'filesize': 8_000_000},
                {'format_id': '140', 'ext': 'm4a', 'vcodec': 'none', 'acodec': 'mp4a.40.2', 'abr': 192, 'filesize': 1_200_000},
            ],
        }

    def _run_ytdlp(self):
        url = self._extract_url()
        if not url and '--load-info-json' in self.args:
            info_path = Path(self.args[self.args.index('--load-info-json') + 1])
            if info_path.is_file():
                try:
                    loaded = json.loads(info_path.read_text(encoding='utf-8'))
                    url = loaded.get('webpage_url') or loaded.get('url') or ''
                except Exception:
                    pass
        # Check cwd or parent source.info.json for failure markers
        marker_text = url
        if (self.cwd / 'source.info.json').is_file():
            try:
                marker_text += ' ' + (self.cwd / 'source.info.json').read_text(encoding='utf-8', errors='replace')
            except Exception:
                pass

        if 'FAIL_PERM' in marker_text:
            self._write_log('ERROR: Unsupported URL\n')
            self.returncode = 1
            return
        if 'FAIL_PRIV' in marker_text:
            self._write_log('ERROR: [youtube] Video unavailable. This video is private.\n')
            self.returncode = 1
            return
        if 'FAIL_RATE' in marker_text:
            self._write_log('ERROR: [youtube] HTTP Error 429: Too Many Requests\n')
            self.returncode = 1
            return
        if 'FAIL_BLOCKED' in marker_text:
            self._write_log("ERROR: [youtube] Sign in to confirm you're not a bot\n")
            self.returncode = 1
            return

        if '--write-thumbnail' in self.args:
            # Photo download in prepare_images
            out_tpl = ''
            for idx, arg in enumerate(self.args):
                if arg == '-o' and idx + 1 < len(self.args) and not self.args[idx + 1].startswith('thumbnail:'):
                    out_tpl = self.args[idx + 1]
                    break
            target = Path(out_tpl.replace('%(ext)s', 'jpg')) if out_tpl else (self.cwd / 'photo-0.jpg')
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(_minimal_jpeg_bytes())
            self.returncode = 0
            return

        if '--dump-single-json' in self.args:
            if 'SLOW_INSPECT' in url:
                for _ in range(10):
                    if self._cancelled.is_set():
                        self.returncode = -15
                        return
                    time.sleep(0.05)
            payload = self._build_inspect_json(url)
            self._write_log(json.dumps(payload, ensure_ascii=False) + '\n')
            self.returncode = 0
            return

        # Download mode
        if 'FAIL_ONCE' in marker_text:
            sentinel = self.cwd.parent / f'.e2e_failed_once_{self.cwd.name}'
            if not sentinel.exists():
                sentinel.write_text('1', encoding='utf-8')
                self._write_log('ERROR: Unable to download video data\n')
                self.returncode = 1
                return

        if 'FAIL_DL' in marker_text:
            self._write_log('ERROR: Unable to download video data\n')
            self.returncode = 1
            return

        if 'SLOW_PROG' in marker_text:
            steps = [(250_000, 1_000_000), (550_000, 1_000_000), (850_000, 1_000_000), (1_000_000, 1_000_000)]
            delay = 0.25
        else:
            steps = [(300_000, 1_000_000), (700_000, 1_000_000), (1_000_000, 1_000_000)]
            delay = 0.04

        for dl, tot in steps:
            if self._cancelled.is_set():
                self.returncode = -15
                return
            prog = json.dumps({
                'format': '22',
                'progress': {
                    'downloaded_bytes': dl,
                    'total_bytes': tot,
                    'total_bytes_estimate': tot,
                    'speed': 2_097_152,
                },
            })
            self._write_log(f'AKIS_PROGRESS {prog}\n')
            time.sleep(delay)

        out_tpl = str(self.cwd / 'video.%(ext)s')
        if '-o' in self.args:
            out_tpl = self.args[self.args.index('-o') + 1]
        is_audio = '-x' in self.args or '--audio-format' in self.args
        audio_fmt = 'mp3'
        if '--audio-format' in self.args:
            audio_fmt = self.args[self.args.index('--audio-format') + 1]
        ext = audio_fmt if is_audio else 'mp4'
        out_path = Path(out_tpl.replace('%(ext)s', ext))
        out_path.parent.mkdir(parents=True, exist_ok=True)
        if is_audio:
            self._write_log('[ExtractAudio] Destination: ' + str(out_path) + '\n')
            out_path.write_bytes(_minimal_audio_bytes(audio_fmt, marker_text[:32]))
        else:
            self._write_log('[Merger] Merging formats into "' + str(out_path) + '"\n')
            out_path.write_bytes(_minimal_mp4_bytes(marker_text[:32]))

        # Emit subtitle sidecar if yt-dlp subtitle flags were passed
        if '--write-subs' in self.args or '--write-auto-subs' in self.args:
            sub_fmt = 'vtt'
            if '--sub-format' in self.args:
                raw_sf = self.args[self.args.index('--sub-format') + 1]
                sub_fmt = 'srt' if 'srt' in raw_sf else 'vtt'
            if '--convert-subs' in self.args:
                sub_fmt = self.args[self.args.index('--convert-subs') + 1]
            sub_lang = 'en'
            if '--sub-langs' in self.args:
                sub_lang = self.args[self.args.index('--sub-langs') + 1].split(',')[0].strip() or 'en'
            sub_path = out_path.with_name(f'{out_path.stem}.{sub_lang}.{sub_fmt}')
            if sub_fmt == 'srt':
                sub_path.write_text('1\n00:00:00,000 --> 00:00:02,000\nE2E subtitle line\n', encoding='utf-8')
            else:
                sub_path.write_text('WEBVTT\n\n00:00:00.000 --> 00:00:02.000\nE2E subtitle line\n', encoding='utf-8')
        self.returncode = 0

    def _run_ffmpeg(self):
        out_path = Path(self.args[-1])
        out_path.parent.mkdir(parents=True, exist_ok=True)
        ext = out_path.suffix.lower().lstrip('.')
        if ext in ('jpg', 'jpeg'):
            out_path.write_bytes(_minimal_jpeg_bytes())
        elif ext in ('mp3', 'm4a', 'opus', 'flac'):
            out_path.write_bytes(_minimal_audio_bytes(ext, 'ffmpeg'))
        elif ext == 'srt':
            out_path.write_text('1\n00:00:00,000 --> 00:00:02,000\nE2E subtitle\n', encoding='utf-8')
        elif ext == 'vtt':
            out_path.write_text('WEBVTT\n\n00:00:00.000 --> 00:00:02.000\nE2E subtitle\n', encoding='utf-8')
        elif ext == 'webp':
            out_path.write_bytes(b'RIFF\x1a\x00\x00\x00WEBPVP8 \x0e\x00\x00\x000\x01\x00\x9d\x01*\x01\x00\x01\x00\x00\x00')
        else:
            out_path.write_bytes(_minimal_mp4_bytes('ffmpeg'))
        self.returncode = 0

    def _run_ffprobe(self):
        target = Path(self.args[-1])
        if 'default=nw=1:nk=1' in self.args:
            self._write_log('120.0\n')
        elif target.suffix.lower() in ('.jpg', '.jpeg', '.png', '.webp'):
            payload = {'streams': [{'codec_type': 'video', 'codec_name': 'mjpeg', 'width': 1080, 'height': 1080}]}
            self._write_log(json.dumps(payload))
        else:
            payload = {
                'streams': [
                    {'codec_type': 'video', 'codec_name': 'h264', 'pix_fmt': 'yuv420p', 'width': 1280, 'height': 720, 'bit_rate': '1500000', 'duration': '120.0'},
                    {'codec_type': 'audio', 'codec_name': 'aac', 'duration': '120.0'},
                ]
            }
            self._write_log(json.dumps(payload))
        self.returncode = 0

    def _run(self):
        try:
            exe = Path(self.args[0]).name.lower() if self.args else ''
            if any('photo_extract.py' in a for a in self.args):
                payload = self._build_inspect_json(self._extract_url() + ' PHOTO')
                self._write_log(json.dumps(payload, ensure_ascii=False) + '\n')
                self.returncode = 0
            elif 'yt-dlp' in exe or exe == 'yt-dlp.exe':
                self._run_ytdlp()
            elif 'ffprobe' in exe:
                self._run_ffprobe()
            elif 'ffmpeg' in exe:
                self._run_ffmpeg()
            else:
                self.returncode = 0
        except Exception as exc:
            self._captured_stderr = str(exc)
            self._write_log(f'ERROR: {exc}\n')
            self.returncode = 1
        finally:
            self._done.set()

    def poll(self):
        return self.returncode

    def wait(self, timeout=None):
        if not self._done.wait(timeout=timeout):
            raise subprocess.TimeoutExpired(self.args, timeout)
        return self.returncode

    def terminate(self):
        self._cancelled.set()

    def kill(self):
        self._cancelled.set()


def _install_boundary_shims(
    *,
    boundary_http_port: int,
    cmd_log: Path,
    ytdlp_marker: str,
    ffmpeg_dir: str,
):
    """Install boundary-only shims inside the child server process."""
    # 1. Windows compatibility for process_runner._kill_proc (does not affect app logic)
    if os.name == 'nt':
        if not hasattr(signal, 'SIGKILL'):
            signal.SIGKILL = signal.SIGTERM
        if not hasattr(os, 'killpg'):
            def _win_killpg(pid, sig):
                try:
                    os.kill(pid, sig)
                except OSError:
                    pass
            os.killpg = _win_killpg  # type: ignore[attr-defined]

    # 2. SSRF-preserving DNS shim (only resolves known public test domains offline)
    real_getaddrinfo = socket.getaddrinfo

    def _e2e_getaddrinfo(host, port, family=0, type=0, proto=0, flags=0):
        host_l = str(host or '').lower().strip('[]')
        if host_l in PUBLIC_TEST_DOMAINS:
            p = int(port or 443)
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('93.184.216.34', p))]
        return real_getaddrinfo(host, port, family, type, proto, flags)

    socket.getaddrinfo = _e2e_getaddrinfo

    # 3. Boundary HTTP shim (only rewrites OAuth & Spotify external hostnames to local fake HTTP server)
    import urllib.request
    real_urlopen = urllib.request.urlopen
    orig_req_init = urllib.request.Request.__init__

    def _e2e_urlopen(url_or_req, data=None, timeout=socket._GLOBAL_DEFAULT_TIMEOUT, **kwargs):
        if isinstance(url_or_req, urllib.request.Request):
            orig_url = url_or_req.full_url
            headers = dict(url_or_req.header_items())
            method = url_or_req.get_method()
            req_data = url_or_req.data if data is None else data
        else:
            orig_url = str(url_or_req)
            headers = {}
            method = None
            req_data = data
        parts = urlsplit(orig_url)
        host = (parts.hostname or '').lower()
        if host in BOUNDARY_HTTP_HOSTS:
            local_url = urlunsplit(('http', f'127.0.0.1:{boundary_http_port}', parts.path, parts.query, ''))
            new_req = urllib.request.Request.__new__(urllib.request.Request)
            orig_req_init(new_req, local_url, data=req_data, headers=headers, method=method)
            return real_urlopen(new_req, timeout=timeout, **kwargs)
        return real_urlopen(url_or_req, data=data, timeout=timeout, **kwargs)

    urllib.request.urlopen = _e2e_urlopen
    orig_opener_open = urllib.request.OpenerDirector.open

    def _e2e_opener_open(self_opener, fullurl, data=None, timeout=socket._GLOBAL_DEFAULT_TIMEOUT):
        if isinstance(fullurl, urllib.request.Request):
            orig_url = fullurl.full_url
            headers = dict(fullurl.header_items())
            method = fullurl.get_method()
            req_data = fullurl.data if data is None else data
        else:
            orig_url = str(fullurl)
            headers = {}
            method = None
            req_data = data
        parts = urlsplit(orig_url)
        host = (parts.hostname or '').lower()
        if host in BOUNDARY_HTTP_HOSTS:
            local_url = urlunsplit(('http', f'127.0.0.1:{boundary_http_port}', parts.path, parts.query, ''))
            new_req = urllib.request.Request.__new__(urllib.request.Request)
            orig_req_init(new_req, local_url, data=req_data, headers=headers, method=method)
            return orig_opener_open(self_opener, new_req, data=None, timeout=timeout)
        return orig_opener_open(self_opener, fullurl, data=data, timeout=timeout)

    urllib.request.OpenerDirector.open = _e2e_opener_open

    # 4. Deterministic subprocess boundary shim for yt-dlp, ffmpeg, ffprobe, photo_extract.py
    real_popen = subprocess.Popen
    real_run = subprocess.run
    cmd_lock = threading.Lock()
    ytdlp_name = Path(ytdlp_marker).name.lower()
    ffmpeg_marker_dir = str(Path(ffmpeg_dir)).lower()

    def _is_sim_command(args) -> bool:
        if not args or not isinstance(args, (list, tuple)):
            return False
        head = str(args[0])
        head_l = head.lower()
        base = Path(head).name.lower()
        if head_l == ytdlp_marker.lower() or base == ytdlp_name or 'yt-dlp' in base:
            return True
        if base in ('ffmpeg', 'ffmpeg.exe', 'ffprobe', 'ffprobe.exe', 'setfacl'):
            return True
        if ffmpeg_marker_dir and head_l.startswith(ffmpeg_marker_dir):
            return True
        if any('photo_extract.py' in str(a) for a in args):
            return True
        return False

    class _E2EPopen(real_popen):
        def __new__(cls, *pargs, **kwargs):
            if cls is not _E2EPopen:
                return super().__new__(cls)
            args = pargs[0] if pargs else kwargs.get('args')
            if _is_sim_command(args):
                return _SimPopen(
                    args,
                    stdout=kwargs.get('stdout'),
                    stderr=kwargs.get('stderr'),
                    cwd=kwargs.get('cwd'),
                    cmd_log=cmd_log,
                    cmd_lock=cmd_lock,
                )
            return real_popen(*pargs, **kwargs)

    def _e2e_run(args, *pargs, **kwargs):
        if _is_sim_command(args):
            sim = _SimPopen(args, cwd=kwargs.get('cwd'), cmd_log=cmd_log, cmd_lock=cmd_lock)
            timeout = kwargs.get('timeout')
            rc = sim.wait(timeout=timeout)
            if kwargs.get('check') and rc != 0:
                raise subprocess.CalledProcessError(rc, args, output=sim._captured_stdout, stderr=sim._captured_stderr)
            return _SimCompleted(args, rc, sim._captured_stdout, sim._captured_stderr)
        return real_run(args, *pargs, **kwargs)

    subprocess.Popen = _E2EPopen  # type: ignore[assignment]
    subprocess.run = _e2e_run  # type: ignore[assignment]


def _serve_main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--serve', action='store_true')
    parser.add_argument('--port', type=int, default=0)
    parser.add_argument('--data-dir', required=True)
    parser.add_argument('--smtp-log', required=True)
    parser.add_argument('--cmd-log', required=True)
    parser.add_argument('--ready-file', required=True)
    parser.add_argument('--extension-ids', default='')
    parser.add_argument('--google-client-id', default=DEFAULT_GOOGLE_CLIENT_ID)
    parser.add_argument('--admin-key', default=DEFAULT_ADMIN_KEY)
    parser.add_argument('--global-queue-max', type=int, default=160)
    args = parser.parse_args(argv)

    data_dir = Path(args.data_dir)
    data_dir.mkdir(parents=True, exist_ok=True)
    smtp_log = Path(args.smtp_log)
    cmd_log = Path(args.cmd_log)
    smtp_log.touch(exist_ok=True)
    cmd_log.touch(exist_ok=True)

    smtp_server = _FakeSMTPServer(smtp_log)
    smtp_port = smtp_server.server_address[1]
    threading.Thread(target=smtp_server.serve_forever, daemon=True).start()

    http_server = ThreadingHTTPServer(('127.0.0.1', 0), _make_boundary_http_handler(args.google_client_id))
    http_port = http_server.server_address[1]
    threading.Thread(target=http_server.serve_forever, daemon=True).start()

    tools_dir = data_dir / '_sim_tools'
    tools_dir.mkdir(parents=True, exist_ok=True)
    ytdlp_path = tools_dir / 'yt-dlp'
    ytdlp_path.write_text('#!/bin/sh\n', encoding='utf-8')
    for tool_name in ('ffmpeg', 'ffprobe'):
        (tools_dir / tool_name).write_text('#!/bin/sh\n', encoding='utf-8')

    os.environ['AKIS_SKIP_WORKERS'] = '1'
    os.environ['DATA_DIR'] = str(data_dir)
    os.environ['SESSION_SECRET'] = secrets.token_hex(32)
    os.environ['MEMBERS_ADMIN_KEY'] = args.admin_key
    os.environ['EXTENSION_IDS'] = args.extension_ids
    os.environ['GOOGLE_CLIENT_ID'] = args.google_client_id
    os.environ['YTDLP'] = str(ytdlp_path)
    os.environ['FFMPEG_DIR'] = str(tools_dir)
    os.environ['AKIS_OCI_BUCKET'] = ''
    os.environ['AKIS_REMOTE_WORKER_URL'] = ''
    os.environ['AKIS_REMOTE_WORKER_TOKEN'] = ''
    os.environ['AKIS_ALLOW_LOOPBACK_WRITE_URL'] = '1'
    os.environ['AKIS_GLOBAL_QUEUE_MAX'] = str(args.global_queue_max)
    os.environ['SMTP_HOST'] = '127.0.0.1'
    os.environ['SMTP_PORT'] = str(smtp_port)
    os.environ['SMTP_USER'] = 'e2e@linkten.app'
    os.environ['SMTP_PASSWORD'] = ''
    os.environ['SMTP_SECURE'] = 'none'
    os.environ['SMTP_FROM'] = 'Linkten <noreply@linkten.app>'

    if str(WORKSPACE_ROOT) not in sys.path:
        sys.path.insert(0, str(WORKSPACE_ROOT))

    # Capture real subprocess.Popen in process_runner before boundary shims wrap it.
    import linkten.process_runner  # noqa: E402, F401

    _install_boundary_shims(
        boundary_http_port=http_port,
        cmd_log=cmd_log,
        ytdlp_marker=str(ytdlp_path),
        ffmpeg_dir=str(tools_dir),
    )

    import app as linkten_app  # noqa: E402
    linkten_app.YTDLP_WORKER_PYTHON = ''
    os.environ.pop('AKIS_SKIP_WORKERS', None)
    linkten_app.start_background_services()
    from werkzeug.serving import make_server  # noqa: E402

    server = make_server('127.0.0.1', args.port, linkten_app.app, threaded=True)
    actual_port = server.server_port

    stop_event = threading.Event()

    def _shutdown_handler(*_a):
        stop_event.set()
        threading.Thread(target=server.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, _shutdown_handler)
    signal.signal(signal.SIGINT, _shutdown_handler)

    ready_tmp = Path(args.ready_file + '.tmp')
    ready_tmp.write_text(
        json.dumps({
            'port': actual_port,
            'smtp_port': smtp_port,
            'http_port': http_port,
            'pid': os.getpid(),
        }),
        encoding='utf-8',
    )
    ready_tmp.replace(args.ready_file)

    try:
        server.serve_forever()
    finally:
        smtp_server.shutdown()
        smtp_server.server_close()
        http_server.shutdown()
        http_server.server_close()
    return 0


# ---------------------------------------------------------------------------
# Parent Test-Side Ephemeral Server & Cookie-Aware HTTP / SSE Client
# ---------------------------------------------------------------------------

@dataclass
class HttpResponse:
    status: int
    headers: dict[str, str]
    raw_headers: list[tuple[str, str]]
    body: bytes
    set_cookies: list[dict] = field(default_factory=list)

    @property
    def text(self) -> str:
        return self.body.decode('utf-8', 'replace')

    def json(self) -> dict:
        return json.loads(self.text)

    def header(self, name: str, default: str | None = None) -> str | None:
        return self.headers.get(name.lower(), default)


class SSEStream:
    """Streaming reader for text/event-stream responses."""

    def __init__(self, conn: http.client.HTTPConnection, resp: http.client.HTTPResponse):
        self.conn = conn
        self.resp = resp
        self.status = resp.status
        self.headers = {k.lower(): v for k, v in resp.getheaders()}
        self._buf = ''
        self._closed = False

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def close(self):
        if not self._closed:
            self._closed = True
            try:
                self.resp.close()
            except Exception:
                pass
            try:
                self.conn.close()
            except Exception:
                pass

    def read_event(self, timeout: float = 5.0) -> dict | None:
        deadline = time.monotonic() + timeout
        if self.conn.sock:
            self.conn.sock.settimeout(max(0.1, timeout))
        event_name = 'message'
        data_lines: list[str] = []
        event_id = None
        while time.monotonic() < deadline:
            try:
                raw_line = self.resp.fp.readline()
            except (TimeoutError, socket.timeout, OSError):
                return None
            if not raw_line:
                return None
            line = raw_line.decode('utf-8', 'replace').rstrip('\r\n')
            if line == '':
                if data_lines:
                    raw_data = '\n'.join(data_lines)
                    try:
                        parsed = json.loads(raw_data)
                    except json.JSONDecodeError:
                        parsed = raw_data
                    return {'event': event_name, 'data': parsed, 'id': event_id, 'raw': raw_data}
                event_name = 'message'
                continue
            if line.startswith(':'):
                continue
            field_name, _, val = line.partition(':')
            val = val.lstrip(' ')
            if field_name == 'event':
                event_name = val
            elif field_name == 'data':
                data_lines.append(val)
            elif field_name == 'id':
                event_id = val
        return None


def _parse_set_cookie(header_val: str) -> dict | None:
    parts = [p.strip() for p in header_val.split(';')]
    if not parts or '=' not in parts[0]:
        return None
    name, value = parts[0].split('=', 1)
    attrs: dict = {
        'name': name.strip(),
        'value': value,
        'path': '/',
        'secure': False,
        'httponly': False,
        'samesite': '',
        'max_age': None,
        'expires': None,
    }
    for attr in parts[1:]:
        if '=' in attr:
            k, v = attr.split('=', 1)
            kl = k.strip().lower()
            vl = v.strip()
            if kl == 'path':
                attrs['path'] = vl or '/'
            elif kl == 'samesite':
                attrs['samesite'] = vl
            elif kl == 'max-age':
                try:
                    attrs['max_age'] = int(vl)
                except ValueError:
                    pass
            elif kl == 'expires':
                attrs['expires'] = vl
        else:
            kl = attr.lower()
            if kl == 'secure':
                attrs['secure'] = True
            elif kl == 'httponly':
                attrs['httponly'] = True
    return attrs


class HttpClient:
    """Cookie-aware HTTP/SSE client honoring Secure cookies on 127.0.0.1 and Path matching."""

    def __init__(self, server: 'E2EServer'):
        self.server = server
        self.cookies: dict[tuple[str, str], dict] = {}
        self.last_set_cookies: list[dict] = []

    def _matching_cookie_header(self, path: str) -> str:
        clean_path = path.split('?', 1)[0] or '/'
        selected: list[tuple[int, str, str]] = []
        for (name, cpath), info in self.cookies.items():
            if not info.get('value'):
                continue
            if cpath == '/' or clean_path == cpath or clean_path.startswith(cpath.rstrip('/') + '/'):
                selected.append((len(cpath), name, info['value']))
        selected.sort(key=lambda item: -item[0])
        return '; '.join(f'{name}={val}' for _, name, val in selected)

    def _store_set_cookies(self, raw_headers: list[tuple[str, str]]) -> list[dict]:
        parsed_list: list[dict] = []
        for k, v in raw_headers:
            if k.lower() != 'set-cookie':
                continue
            cookie = _parse_set_cookie(v)
            if not cookie:
                continue
            parsed_list.append(cookie)
            key = (cookie['name'], cookie['path'])
            if cookie['max_age'] is not None and cookie['max_age'] <= 0:
                self.cookies.pop(key, None)
            elif cookie['value'] == '' or (cookie['expires'] and '1970' in cookie['expires']):
                self.cookies.pop(key, None)
            else:
                self.cookies[key] = cookie
        self.last_set_cookies = parsed_list
        return parsed_list

    def cookie(self, name: str) -> dict | None:
        matches = [info for (cname, _), info in self.cookies.items() if cname == name]
        return matches[0] if matches else None

    def request(
        self,
        method: str,
        path: str,
        *,
        json_body=None,
        body: bytes | None = None,
        headers: dict[str, str] | None = None,
        timeout: float = 15.0,
    ) -> HttpResponse:
        req_headers = {k: v for k, v in (headers or {}).items()}
        if json_body is not None:
            body = json.dumps(json_body).encode('utf-8')
            req_headers.setdefault('Content-Type', 'application/json')
        cookie_hdr = self._matching_cookie_header(path)
        if cookie_hdr and 'Cookie' not in req_headers:
            req_headers['Cookie'] = cookie_hdr
        conn = http.client.HTTPConnection('127.0.0.1', self.server.port, timeout=timeout)
        try:
            conn.request(method, path, body=body, headers=req_headers)
            resp = conn.getresponse()
            raw_headers = resp.getheaders()
            data = resp.read()
        finally:
            conn.close()
        set_cookies = self._store_set_cookies(raw_headers)
        hdr_dict = {k.lower(): v for k, v in raw_headers}
        return HttpResponse(
            status=resp.status,
            headers=hdr_dict,
            raw_headers=raw_headers,
            body=data,
            set_cookies=set_cookies,
        )

    def get(self, path: str, **kwargs) -> HttpResponse:
        return self.request('GET', path, **kwargs)

    def head(self, path: str, **kwargs) -> HttpResponse:
        return self.request('HEAD', path, **kwargs)

    def post(self, path: str, json_body=None, **kwargs) -> HttpResponse:
        return self.request('POST', path, json_body=json_body, **kwargs)

    def delete(self, path: str, **kwargs) -> HttpResponse:
        return self.request('DELETE', path, **kwargs)

    def post_multipart(
        self,
        path: str,
        *,
        fields: dict[str, str] | None = None,
        files: dict[str, tuple[str, bytes, str]] | None = None,
        headers: dict[str, str] | None = None,
    ) -> HttpResponse:
        boundary = '----LinktenE2EBoundary' + secrets.token_hex(8)
        buf = io.BytesIO()
        for k, v in (fields or {}).items():
            buf.write(f'--{boundary}\r\n'.encode('ascii'))
            buf.write(f'Content-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode('utf-8'))
        for field_name, (filename, content, ctype) in (files or {}).items():
            buf.write(f'--{boundary}\r\n'.encode('ascii'))
            buf.write(
                f'Content-Disposition: form-data; name="{field_name}"; filename="{filename}"\r\n'
                f'Content-Type: {ctype}\r\n\r\n'.encode('utf-8')
            )
            buf.write(content)
            buf.write(b'\r\n')
        buf.write(f'--{boundary}--\r\n'.encode('ascii'))
        hdrs = dict(headers or {})
        hdrs['Content-Type'] = f'multipart/form-data; boundary={boundary}'
        return self.request('POST', path, body=buf.getvalue(), headers=hdrs)

    def open_sse(self, path: str, *, headers: dict[str, str] | None = None, timeout: float = 10.0) -> SSEStream:
        req_headers = {'Accept': 'text/event-stream'}
        if headers:
            req_headers.update(headers)
        cookie_hdr = self._matching_cookie_header(path)
        if cookie_hdr and 'Cookie' not in req_headers:
            req_headers['Cookie'] = cookie_hdr
        conn = http.client.HTTPConnection('127.0.0.1', self.server.port, timeout=timeout)
        conn.request('GET', path, headers=req_headers)
        resp = conn.getresponse()
        self._store_set_cookies(resp.getheaders())
        return SSEStream(conn, resp)

    # --- High-level opaque-box workflows ---
    def register_and_login(self, email: str, password: str = 'StrongPass!123', *, remember: bool = True) -> dict:
        r1 = self.post('/indir/api/auth/send-code', {'email': email, 'purpose': 'register'})
        assert r1.status == 200, f'send-code failed: {r1.status} {r1.text}'
        code = self.server.wait_for_email_code(email)
        r2 = self.post('/indir/api/register', {
            'email': email,
            'password': password,
            'code': code,
            'remember': remember,
        })
        assert r2.status == 201, f'register failed: {r2.status} {r2.text}'
        return r2.json()

    def login(self, email: str, password: str = 'StrongPass!123', *, remember: bool = True) -> HttpResponse:
        return self.post('/indir/api/login', {'email': email, 'password': password, 'remember': remember})

    def login_google(self, *, credential: str | None = None, access_token: str | None = None, headers: dict | None = None) -> HttpResponse:
        body = {}
        if credential is not None:
            body['credential'] = credential
        if access_token is not None:
            body['access_token'] = access_token
        return self.post('/indir/api/auth/google', body, headers=headers)

    def wait_for_job(self, job_id: str, *, statuses=('ready', 'complete', 'error', 'cancelled'), timeout: float = 15.0) -> dict:
        deadline = time.monotonic() + timeout
        last = {}
        while time.monotonic() < deadline:
            r = self.get(f'/indir/api/jobs/{job_id}')
            if r.status == 200:
                last = r.json()
                if last.get('status') in statuses:
                    return last
            time.sleep(0.08)
        raise TimeoutError(f'Job {job_id} did not reach {statuses} within {timeout}s; last={last}')

    def inspect_and_wait(self, url: str, *, wait_statuses=('ready', 'complete', 'error'), **extra) -> tuple[str, dict]:
        payload = {'url': url, **extra}
        r = self.post('/indir/api/inspect', payload)
        assert r.status in (200, 202), f'inspect failed: {r.status} {r.text}'
        job_id = r.json()['id']
        return job_id, self.wait_for_job(job_id, statuses=wait_statuses)


class E2EServer:
    """Manages an isolated ephemeral child-process Linkten Flask server."""

    def __init__(
        self,
        *,
        extension_ids: str = '',
        google_client_id: str = DEFAULT_GOOGLE_CLIENT_ID,
        admin_key: str = DEFAULT_ADMIN_KEY,
        global_queue_max: int = 160,
    ):
        self.extension_ids = extension_ids
        self.google_client_id = google_client_id
        self.admin_key = admin_key
        self.global_queue_max = global_queue_max
        self._tmpdir: tempfile.TemporaryDirectory | None = None
        self._proc: subprocess.Popen | None = None
        self.port: int = 0
        self.smtp_port: int = 0
        self.http_port: int = 0
        self.smtp_log: Path | None = None
        self.cmd_log: Path | None = None

    @property
    def base_url(self) -> str:
        return f'http://127.0.0.1:{self.port}/indir'

    def start(self) -> 'E2EServer':
        self._tmpdir = tempfile.TemporaryDirectory(prefix='linkten_e2e_')
        root = Path(self._tmpdir.name)
        data_dir = root / 'data'
        self.smtp_log = root / 'smtp.jsonl'
        self.cmd_log = root / 'commands.jsonl'
        self.server_log = root / 'server.log'
        ready_file = root / 'ready.json'

        cmd = [
            sys.executable, '-m', 'tests.e2e.harness',
            '--serve',
            '--data-dir', str(data_dir),
            '--smtp-log', str(self.smtp_log),
            '--cmd-log', str(self.cmd_log),
            '--ready-file', str(ready_file),
            '--extension-ids', self.extension_ids,
            '--google-client-id', self.google_client_id,
            '--admin-key', self.admin_key,
            '--global-queue-max', str(self.global_queue_max),
        ]
        env = dict(os.environ)
        env['PYTHONIOENCODING'] = 'utf-8'
        self._server_log_fh = self.server_log.open('w', encoding='utf-8')
        self._proc = subprocess.Popen(
            cmd,
            cwd=str(WORKSPACE_ROOT),
            env=env,
            stdout=self._server_log_fh,
            stderr=subprocess.STDOUT,
        )

        deadline = time.monotonic() + 45.0
        while time.monotonic() < deadline:
            if ready_file.is_file():
                info = json.loads(ready_file.read_text(encoding='utf-8'))
                self.port = int(info['port'])
                self.smtp_port = int(info['smtp_port'])
                self.http_port = int(info['http_port'])
                ng = sys.modules.get('linkten.network_guard') or sys.modules.get('network_guard')
                if ng is not None and hasattr(ng, 'allow_local_proxy'):
                    for p in (self.port, self.smtp_port, self.http_port):
                        ng.allow_local_proxy(f'http://127.0.0.1:{p}')
                return self
            if self._proc.poll() is not None:
                self._server_log_fh.flush()
                out = self.server_log.read_text(encoding='utf-8', errors='replace')
                raise RuntimeError(f'E2E server exited prematurely ({self._proc.returncode}):\n{out}')
            time.sleep(0.05)

        self.stop()
        raise TimeoutError('E2E server did not become ready within 20s.')

    def stop(self):
        if self._proc is not None:
            if self._proc.poll() is None:
                try:
                    self._proc.terminate()
                    self._proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    self._proc.kill()
                    self._proc.wait(timeout=5)
            self._proc = None
        if getattr(self, '_server_log_fh', None) is not None:
            try:
                self._server_log_fh.close()
            except Exception:
                pass
            self._server_log_fh = None

        if self._tmpdir is not None:
            for attempt in range(6):
                try:
                    self._tmpdir.cleanup()
                    break
                except PermissionError:
                    if attempt == 5:
                        shutil.rmtree(self._tmpdir.name, ignore_errors=True)
                    else:
                        time.sleep(0.15)
            self._tmpdir = None

    def __enter__(self) -> 'E2EServer':
        return self.start()

    def __exit__(self, *args):
        self.stop()

    def client(self) -> HttpClient:
        return HttpClient(self)

    def read_emails(self) -> list[dict]:
        if not self.smtp_log or not self.smtp_log.is_file():
            return []
        out = []
        for line in self.smtp_log.read_text(encoding='utf-8').splitlines():
            if line.strip():
                out.append(json.loads(line))
        return out

    def wait_for_email_code(self, email: str, timeout: float = 5.0) -> str:
        target = email.strip().lower()
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            for msg in reversed(self.read_emails()):
                recips = [r.lower() for r in (msg.get('to') or [])]
                if target in recips and msg.get('code'):
                    return str(msg['code'])
            time.sleep(0.05)
        raise TimeoutError(f'No verification email code arrived for {email}')

    def read_commands(self) -> list[dict]:
        if not self.cmd_log or not self.cmd_log.is_file():
            return []
        out = []
        for line in self.cmd_log.read_text(encoding='utf-8').splitlines():
            if line.strip():
                out.append(json.loads(line))
        return out


# ---------------------------------------------------------------------------
# Playwright Headless Chrome Helpers
# ---------------------------------------------------------------------------

class BrowserSession:
    """Manages Playwright sync_api Chromium (installed Chrome channel) against E2EServer."""

    def __init__(self, server: E2EServer, *, viewport=None, reduced_motion=False, reduced_transparency=False, color_scheme=None):
        self.server = server
        self.viewport = viewport or {'width': 1280, 'height': 900}
        self.reduced_motion = reduced_motion
        self.reduced_transparency = reduced_transparency
        self.color_scheme = color_scheme
        self._pw = None
        self.browser = None
        self.context = None
        self.page = None
        self.console_errors: list[str] = []
        self.page_errors: list[str] = []
        self.api_log: list[str] = []

    def __enter__(self) -> 'BrowserSession':
        from playwright.sync_api import sync_playwright
        self._pw = sync_playwright().start()
        try:
            try:
                self.browser = self._pw.chromium.launch(headless=True, timeout=30000)
            except Exception:
                self.browser = self._pw.chromium.launch(channel='chrome', headless=True, timeout=30000)
            ctx_kwargs = {
                'viewport': self.viewport,
                'service_workers': 'allow',
            }
            if self.reduced_motion:
                ctx_kwargs['reduced_motion'] = 'reduce'
            if self.color_scheme:
                ctx_kwargs['color_scheme'] = self.color_scheme
            self.context = self.browser.new_context(**ctx_kwargs)
            self.page = self.context.new_page()
            self.page.route(
                'https://i.scdn.co/**',
                lambda route: route.fulfill(status=200, content_type='image/jpeg', body=_minimal_jpeg_bytes()),
            )
            if self.reduced_transparency:
                cdp = self.context.new_cdp_session(self.page)
                cdp.send('Emulation.setEmulatedMedia', {
                    'features': [{'name': 'prefers-reduced-transparency', 'value': 'reduce'}],
                })
            self.page.on('console', lambda msg: self.console_errors.append(f'{msg.text} @ {(msg.location or {}).get("url", "")}') if msg.type == 'error' else None)
            self.page.on('pageerror', lambda err: self.page_errors.append(str(err)))
            self.page.on('requestfailed', lambda req: self.page_errors.append(f'requestfailed: {req.url} ({req.failure})') if 'ERR_ABORTED' not in str(req.failure or '') else None)
            self.page.on('response', lambda res: self.page_errors.append(f'http {res.status}: {res.url}') if res.status >= 400 else None)
            self.page.on('response', lambda res: self.api_log.append(f'{res.status} {res.request.method} {res.url}') if '/api/' in res.url else None)
            return self
        except Exception:
            self.__exit__(None, None, None)
            raise

    def __exit__(self, exc_type=None, exc=None, tb=None):
        # Bir test patlarsa sessizce zaman asimina dusmesin: tarayicida olusan
        # JS hatalari, basarisiz istekler ve API yanitlari CI logunda gorunsun.
        if exc_type is not None:
            print(f'[e2e diagnostics] {exc_type.__name__}: {exc}', file=sys.stderr)
            print(f'[e2e diagnostics] url={self.page.url if self.page else "?"}', file=sys.stderr)
            for msg in self.page_errors[-12:]:
                print(f'  page: {msg}', file=sys.stderr)
            for msg in self.console_errors[-12:]:
                print(f'  console: {msg}', file=sys.stderr)
            for msg in self.api_log[-20:]:
                print(f'  api: {msg}', file=sys.stderr)
            try:
                html = self.page.eval_on_selector('#qualityOptions', 'e => e.outerHTML')[:300]
                text = self.page.inner_text('body')[:400].replace('\n', ' | ')
                print(f'  dom: {html}', file=sys.stderr)
                print(f'  body: {text}', file=sys.stderr)
            except Exception:
                pass
            sys.stderr.flush()
        for target in (self.context, self.browser):
            if target is not None:
                try:
                    target.close()
                except Exception:
                    pass
        if self._pw is not None:
            try:
                self._pw.stop()
            except Exception:
                pass

    def transfer_cookies_from(self, client: HttpClient):
        pw_cookies = []
        for info in client.cookies.values():
            pw_cookies.append({
                'name': info['name'],
                'value': info['value'],
                'domain': '127.0.0.1',
                'path': info['path'],
                'httpOnly': info['httponly'],
                'secure': False,  # Playwright expects False or matches http://127.0.0.1
                'sameSite': info['samesite'].capitalize() if info['samesite'] in ('lax', 'strict', 'none') else 'Lax',
            })
        if pw_cookies:
            self.context.add_cookies(pw_cookies)

    def goto(self, sub_path: str = '/', wait_until: str = 'domcontentloaded'):
        if not sub_path.startswith('/'):
            sub_path = '/' + sub_path
        url = self.server.base_url + sub_path
        return self.page.goto(url, wait_until=wait_until)


if __name__ == '__main__':
    raise SystemExit(_serve_main(sys.argv[1:]))
