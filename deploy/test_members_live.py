"""Run as root on the host. Creates and removes only uniquely named test members."""
import http.cookiejar
import json
import secrets
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

VIDEO = 'https://video.ardakaratas.com.tr/indir/api/'
DASH = 'https://dashboard.ardakaratas.com.tr'


def browser():
    jar = http.cookiejar.CookieJar()
    return urllib.request.build_opener(urllib.request.ProxyHandler({}), urllib.request.HTTPCookieProcessor(jar)), jar


def call(opener, url, payload=None, headers=None, raw=False):
    data = json.dumps(payload).encode() if payload is not None else None
    h = {'Origin': 'https://' + urllib.parse.urlsplit(url).netloc}
    if data is not None:
        h['Content-Type'] = 'application/json'
    h.update(headers or {})
    try:
        with opener.open(urllib.request.Request(url, data=data, headers=h), timeout=30) as r:
            body = r.read()
            return r.status, body if raw else json.loads(body), r.headers
    except urllib.error.HTTPError as error:
        body = error.read()
        return error.code, body if raw else json.loads(body), error.headers


admin, _ = browser()
params = urllib.parse.urlencode({'user': 'arda', 'pw': Path('/opt/jellyfin/admin.pass').read_text().strip()}).encode()
with admin.open(urllib.request.Request(DASH + '/dashboard/login', data=params,
        headers={'Origin': DASH, 'Content-Type': 'application/x-www-form-urlencoded'}), timeout=30) as r:
    assert r.status == 200
assert call(admin, DASH + '/dashboard/video-members/data')[0] == 200

email = 'membership-smoke-' + secrets.token_hex(6) + '@example.invalid'
password = secrets.token_urlsafe(24)
user, jar = browser()
ids = []
results = {}
try:
    code, _, _ = call(user, VIDEO + 'register', {'email': email, 'password': password})
    assert code == 201, code
    rows = call(admin, DASH + '/dashboard/video-members/data')[1]['members']
    uid = next(m['id'] for m in rows if m['email'] == email)
    ids.append(uid)
    assert call(user, VIDEO + 'login', {'email': email, 'password': password, 'remember': True})[0] == 403
    results['pending_login_denied'] = True
    assert call(admin, DASH + '/dashboard/api/video-members', {'id': uid, 'action': 'approve'})[0] == 200
    assert call(user, VIDEO + 'login', {'email': email, 'password': password, 'remember': True})[0] == 200
    cookie = next(c for c in jar if c.name == 'video_auth')
    assert cookie.secure and cookie.expires and cookie.expires - time.time() > 390 * 86400
    results['remember_cookie_secure_and_persistent'] = True
    code, created, _ = call(user, VIDEO + 'inspect', {'url': 'https://www.youtube.com/watch?v=jNQXAC9IVRw', 'quality': 'best'})
    assert code == 202, code
    until = time.monotonic() + 90
    while time.monotonic() < until:
        job = call(user, VIDEO + 'jobs/' + created['id'])[1]
        if job['status'] in ('complete', 'error'):
            break
        time.sleep(.3)
    assert job['status'] == 'complete', job.get('error')
    code, data, headers = call(user, VIDEO + 'jobs/' + created['id'] + '/file', headers={'Range': 'bytes=0-1023'}, raw=True)
    assert code == 206 and len(data) == 1024
    results['youtube_range_download'] = code
    subprocess.run(['systemctl', 'restart', 'video-downloader'], check=True, timeout=20)
    for _ in range(60):
        try:
            code, session, _ = call(user, VIDEO + 'session')
            if code == 200:
                break
        except Exception:
            pass
        time.sleep(.25)
    assert session['authenticated'] and session['email'] == email
    results['remember_survives_service_restart'] = True
    assert call(admin, DASH + '/dashboard/api/video-members', {'id': uid, 'action': 'revoke'})[0] == 200
    assert not call(user, VIDEO + 'session')[1]['authenticated']
    assert call(user, VIDEO + 'inspect', {'url': 'https://www.youtube.com/watch?v=jNQXAC9IVRw'})[0] == 401
    results['revocation_invalidates_open_browser'] = True
    assert call(admin, DASH + '/dashboard/api/video-members', {'id': uid, 'action': 'grant'})[0] == 200
    assert not call(user, VIDEO + 'session')[1]['authenticated']
    assert call(user, VIDEO + 'login', {'email': email, 'password': password, 'remember': False})[0] == 200
    assert next(c for c in jar if c.name == 'video_auth').expires is None
    assert call(user, VIDEO + 'logout', {})[0] == 200
    assert not call(user, VIDEO + 'session')[1]['authenticated']
    results['grant_requires_fresh_login_and_logout_revokes'] = True
    assert call(user, VIDEO + 'login', {'email': email, 'password': password, 'remember': True})[0] == 200
    assert call(admin, DASH + '/dashboard/api/video-members', {'id': uid, 'action': 'delete'})[0] == 200
    assert not call(user, VIDEO + 'session')[1]['authenticated']
    results['delete_invalidates_open_browser'] = True
    # Also exercise direct account creation through the dashboard bridge.
    code, new, _ = call(admin, DASH + '/dashboard/api/video-members', {'action': 'create', 'email': email, 'password': password})
    assert code == 201
    ids.append(new['id'])
    assert call(user, VIDEO + 'login', {'email': email, 'password': password})[0] == 200
    results['admin_create_active_member'] = True
    anonymous, _ = browser()
    assert call(anonymous, DASH + '/dashboard/video-members/data')[0] == 401
    assert call(anonymous, DASH + '/dashboard/api/video-members', {'action': 'grant', 'id': uid})[0] == 401
    results['anonymous_admin_denied'] = True
finally:
    for uid in ids:
        call(admin, DASH + '/dashboard/api/video-members', {'id': uid, 'action': 'delete'})
print(json.dumps(results, ensure_ascii=False, indent=2))
