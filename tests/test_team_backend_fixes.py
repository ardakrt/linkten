"""Regression tests for Backend & Security audit fixes (BE-H1..BE-H7, BE-M1..BE-M7, FE-H2)."""
import atexit
import io
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import socket
import tempfile
import threading
import time
import unittest
from unittest.mock import patch
import urllib.request

os.environ.setdefault('SESSION_SECRET', 'test-secret-key-backend-fixes-32bytes!')
if not os.environ.get('DATA_DIR'):
    _test_data_dir = tempfile.mkdtemp(prefix='linkten-be-fixes-')
    os.environ['DATA_DIR'] = _test_data_dir
    atexit.register(shutil.rmtree, _test_data_dir, ignore_errors=True)
os.environ['AKIS_SKIP_WORKERS'] = '1'

import linkten.accounts as accounts_mod
import linkten.app as main_app
import linkten.ephemeral_cookies as ephemeral_cookies
import linkten.i18n as i18n
import linkten.mailer as mailer
import linkten.network_guard as network_guard
import linkten.subscriptions as subscriptions
import linkten.totp as totp


class _FakeUrlopenResp:
    def __init__(self, payload):
        self._raw = json.dumps(payload).encode('utf-8')

    def read(self):
        return self._raw

    def __enter__(self):
        return self

    def __exit__(self, *_a):
        return False


class BackendSecurityFixesTests(unittest.TestCase):
    def setUp(self):
        self.client = main_app.app.test_client()
        self.created_members = []
        self.created_jobs = []
        self.created_emails = []
        for op in (
            'login-ip', 'oauth-ip', 'twofa-verify-ip', 'twofa-resend-ip',
            'send-code-ip', 'reset-password-ip', 'register',
        ):
            for ip in ('', '127.0.0.1', 'localhost', '198.51.100.1', '198.51.100.2', '203.0.113.50'):
                main_app.accounts.clear_limit(op, ip)

    def tearDown(self):
        for jid in self.created_jobs:
            with main_app.lock:
                main_app.work.discard(jid)
                main_app.jobs.pop(jid, None)
                main_app.state.delete(jid)
            shutil.rmtree(Path(main_app.DATA) / jid, ignore_errors=True)
        for mid in self.created_members:
            if main_app.accounts.exists(mid):
                main_app.accounts.manage(mid, 'delete')
        for em in self.created_emails:
            with main_app.accounts.db(invalidate_cache=False) as db:
                db.execute('DELETE FROM email_codes WHERE email=?', (em,))
                db.execute('DELETE FROM auth_limits WHERE key=?', (main_app.accounts.digest('email-code-hourly:' + em),))

    def _new_member(self, prefix='be', *, password='StrongPassword123!', ip=None, is_admin=False):
        email = f'{prefix}-{secrets.token_hex(5)}@example.com'
        if ip is None:
            ip = f'198.51.100.{10 + (len(self.created_members) % 200)}'
        mid = main_app.accounts.create(email, password, approved=True, ip=ip)
        self.created_members.append(mid)
        self.created_emails.append(email)
        if is_admin:
            main_app.accounts.manage(mid, 'grant_admin')
        return mid, email, password

    def _cookie_values(self, resp, name=main_app.COOKIE):
        return [
            h for h in resp.headers.getlist('Set-Cookie')
            if h.startswith(name + '=')
        ]

    # ------------------------------------------------------------------
    # BE-H1: Cookie-renewal guard on auth-mutating endpoints
    # ------------------------------------------------------------------
    def test_be_h1_lockdown_and_delete_never_reissue_old_remembered_cookie(self):
        mid, email, pw = self._new_member('h1lock')
        tok = main_app.accounts.issue_session(mid, remember=True, ip='198.51.100.1')
        client = main_app.app.test_client()
        client.set_cookie(main_app.COOKIE, tok, path='/')

        res = client.post('/indir/api/security/lockdown', json={}, environ_overrides={'REMOTE_ADDR': '198.51.100.1'})
        self.assertEqual(res.status_code, 200)
        set_cookies = self._cookie_values(res)
        self.assertTrue(set_cookies)
        for header in set_cookies:
            self.assertNotIn(tok, header, 'after_request must not re-set revoked remembered cookie')

        # Account deletion with remembered cookie also must not re-set the old cookie.
        mid2, email2, pw2 = self._new_member('h1del')
        tok2 = main_app.accounts.issue_session(mid2, remember=True, ip='198.51.100.1')
        c2 = main_app.app.test_client()
        c2.set_cookie(main_app.COOKIE, tok2, path='/')
        res2 = c2.post(
            '/indir/api/account/delete',
            json={'confirm': 'SIL', 'password': pw2},
            environ_overrides={'REMOTE_ADDR': '198.51.100.1'},
        )
        self.assertEqual(res2.status_code, 200)
        for header in self._cookie_values(res2):
            self.assertNotIn(tok2, header)

    def test_be_h1_relogin_via_google_does_not_overwrite_new_cookie_with_old(self):
        mid1, _e1, _p1 = self._new_member('h1old', ip='198.51.100.1')
        mid2, e2, _p2 = self._new_member('h1new', ip='198.51.100.1')
        old_tok = main_app.accounts.issue_session(mid1, remember=True, ip='198.51.100.1')
        client = main_app.app.test_client()
        client.set_cookie(main_app.COOKIE, old_tok, path='/')

        fake_info = {
            'iss': 'https://accounts.google.com',
            'aud': main_app.GOOGLE_CLIENT_ID,
            'sub': 'g-sub-' + secrets.token_hex(6),
            'email': e2,
            'email_verified': 'true',
            'name': 'User Two',
        }
        with patch.object(main_app.urllib.request, 'urlopen', return_value=_FakeUrlopenResp(fake_info)):
            res = client.post(
                '/indir/api/auth/google',
                json={'credential': 'fake-id-token'},
                environ_overrides={'REMOTE_ADDR': '198.51.100.1'},
            )
        self.assertEqual(res.status_code, 200)
        cookies = self._cookie_values(res)
        self.assertTrue(cookies)
        for header in cookies:
            self.assertNotIn(old_tok, header)

    # ------------------------------------------------------------------
    # BE-H2 & BE-H3: Deferred OAuth link + single-use SQLite 2FA challenges
    # ------------------------------------------------------------------
    def test_be_h2_oauth_login_defers_link_and_session_revocation_until_2fa(self):
        mid, email, _pw = self._new_member('h2oauth', ip='198.51.100.1')
        setup = main_app.accounts.begin_totp_setup(mid)
        secret = setup['secret']
        t0 = time.time() - 90
        with patch('time.time', return_value=t0):
            main_app.accounts.confirm_totp_setup(mid, totp.totp_code(secret, for_time=t0))

        existing_sess = main_app.accounts.issue_session(mid, remember=True, ip='198.51.100.1')
        existing_sc = main_app.accounts.rotate_shortcut(mid)
        gsub = 'g-defer-' + secrets.token_hex(6)

        fake_info = {
            'iss': 'https://accounts.google.com',
            'aud': main_app.GOOGLE_CLIENT_ID,
            'sub': gsub,
            'email': email,
            'email_verified': 'true',
            'name': 'Victim',
        }
        with patch.object(main_app.urllib.request, 'urlopen', return_value=_FakeUrlopenResp(fake_info)):
            res = self.client.post(
                '/indir/api/auth/google',
                json={'credential': 'valid-google-cred'},
                environ_overrides={'REMOTE_ADDR': '198.51.100.1'},
            )
        self.assertEqual(res.status_code, 200)
        body = res.get_json()
        self.assertTrue(body['requires_2fa'])
        self.assertTrue(body['need_totp'])
        challenge_token = body['challenge_token']

        # Before 2FA completes: Google MUST NOT be linked and existing sessions/shortcut MUST remain valid!
        self.assertFalse(main_app.accounts.has_oauth(mid))
        self.assertIsNotNone(main_app.accounts.authenticate(existing_sess))
        self.assertIsNotNone(main_app.accounts.authenticate_shortcut(existing_sc))

        # Complete 2FA -> Google is linked and pre-link sessions/shortcut are revoked atomically.
        v_res = self.client.post(
            '/indir/api/auth/2fa/verify',
            json={'challenge_token': challenge_token, 'code': totp.totp_code(secret)},
            environ_overrides={'REMOTE_ADDR': '198.51.100.1'},
        )
        self.assertEqual(v_res.status_code, 200)
        self.assertTrue(main_app.accounts.verify_oauth_member(mid, 'google', gsub))
        self.assertIsNone(main_app.accounts.authenticate(existing_sess))
        self.assertIsNone(main_app.accounts.authenticate_shortcut(existing_sc))

    def test_be_h3_2fa_challenge_single_use_invalidated_on_lockdown_and_tracks_totp_upgrade(self):
        mid, email, pw = self._new_member('h3twofa', ip='198.51.100.1')
        setup = main_app.accounts.begin_totp_setup(mid)
        secret = setup['secret']
        t0 = time.time() - 120
        with patch('time.time', return_value=t0):
            main_app.accounts.confirm_totp_setup(mid, totp.totp_code(secret, for_time=t0))

        # 1. Single-use enforcement: replay of consumed challenge_token must fail even with a fresh TOTP code.
        login_res = self.client.post(
            '/indir/api/login',
            json={'email': email, 'password': pw, 'remember': False},
            environ_overrides={'REMOTE_ADDR': '198.51.100.1'},
        )
        self.assertEqual(login_res.status_code, 200)
        tok = login_res.get_json()['challenge_token']

        t1 = time.time() - 60
        with patch('time.time', return_value=t1):
            ok_res = self.client.post(
                '/indir/api/auth/2fa/verify',
                json={'challenge_token': tok, 'code': totp.totp_code(secret, for_time=t1)},
                environ_overrides={'REMOTE_ADDR': '198.51.100.1'},
            )
        self.assertEqual(ok_res.status_code, 200)

        # Replay with a valid future step code must STILL fail because challenge jti was consumed!
        replay_res = self.client.post(
            '/indir/api/auth/2fa/verify',
            json={'challenge_token': tok, 'code': totp.totp_code(secret)},
            environ_overrides={'REMOTE_ADDR': '198.51.100.1'},
        )
        self.assertEqual(replay_res.status_code, 400)

        # 2. Lockdown invalidates any in-flight 2FA challenge.
        login_res2 = self.client.post(
            '/indir/api/login',
            json={'email': email, 'password': pw, 'remember': False},
            environ_overrides={'REMOTE_ADDR': '198.51.100.1'},
        )
        tok2 = login_res2.get_json()['challenge_token']
        main_app.accounts.security_lockdown(mid)
        after_lock = self.client.post(
            '/indir/api/auth/2fa/verify',
            json={'challenge_token': tok2, 'code': totp.totp_code(secret)},
            environ_overrides={'REMOTE_ADDR': '198.51.100.1'},
        )
        self.assertEqual(after_lock.status_code, 400)

        # 3. Enabling TOTP after an email-only 2FA challenge is issued invalidates/blocks bypass.
        mid3, email3, pw3 = self._new_member('h3up', ip='198.51.100.1')
        sent_codes = []

        def fake_send(_to, code, _purpose, **_kw):
            sent_codes.append(code)
            return True, 'SENT'

        with patch.object(main_app, 'send_verification_email', side_effect=fake_send):
            r_login = self.client.post(
                '/indir/api/login',
                json={'email': email3, 'password': pw3, 'remember': False},
                environ_overrides={'REMOTE_ADDR': '203.0.113.50'},
            )
        self.assertEqual(r_login.status_code, 200)
        ch_tok = r_login.get_json()['challenge_token']
        self.assertEqual(len(sent_codes), 1)

        # Now victim enables TOTP before attacker finishes email step
        setup3 = main_app.accounts.begin_totp_setup(mid3)
        t_en = time.time() - 60
        with patch('time.time', return_value=t_en):
            main_app.accounts.confirm_totp_setup(mid3, totp.totp_code(setup3['secret'], for_time=t_en))

        bypass_res = self.client.post(
            '/indir/api/auth/2fa/verify',
            json={'challenge_token': ch_tok, 'code': sent_codes[0]},
            environ_overrides={'REMOTE_ADDR': '203.0.113.50'},
        )
        self.assertEqual(bypass_res.status_code, 400)

    # ------------------------------------------------------------------
    # BE-H4: Extension/header auth blocked on /api/security/* & /api/shortcut-key + OAuth hardening
    # ------------------------------------------------------------------
    def test_be_h4_security_and_shortcut_key_block_extension_and_header_auth_and_rate_limit(self):
        mid, _email, _pw = self._new_member('h4sec')
        sess_tok = main_app.accounts.issue_session(mid, remember=True, ip='198.51.100.1')
        ext_id = 'a' * 32
        ext_origin = f'chrome-extension://{ext_id}'

        with patch.object(main_app, 'EXTENSION_IDS', frozenset({ext_id})):
            ext_client = main_app.app.test_client()
            for method, path, body in (
                ('GET', '/indir/api/security/overview', None),
                ('POST', '/indir/api/security/2fa/setup', {}),
                ('POST', '/indir/api/security/google/unlink', {}),
                ('POST', '/indir/api/shortcut-key', {'action': 'create'}),
            ):
                resp = ext_client.open(
                    path,
                    method=method,
                    json=body,
                    headers={'Origin': ext_origin, 'X-Linkten-Session': sess_tok},
                )
                self.assertEqual(resp.status_code, 403, f'Expected 403 for extension on {path}')

        # Rate limit on /api/security/google/unlink and /link
        browser = main_app.app.test_client()
        browser.set_cookie(main_app.COOKIE, sess_tok, path='/')
        for _ in range(10):
            r = browser.post('/indir/api/security/google/unlink', json={})
            self.assertEqual(r.status_code, 400)
        r_lim = browser.post('/indir/api/security/google/unlink', json={})
        self.assertEqual(r_lim.status_code, 429)

        # Missing iss on Google id_token is rejected
        bad_info = {
            'aud': main_app.GOOGLE_CLIENT_ID,
            'sub': 'sub-no-iss',
            'email': 'noiss@example.com',
            'email_verified': 'true',
        }
        with patch.object(main_app.urllib.request, 'urlopen', return_value=_FakeUrlopenResp(bad_info)):
            res_iss = browser.post('/indir/api/security/google/link', json={'credential': 'tok'})
        self.assertEqual(res_iss.status_code, 400)

    # ------------------------------------------------------------------
    # BE-H5: URL control chars, gaierror, multicast/NAT64, no DNS cache, network_guard.install
    # ------------------------------------------------------------------
    def test_be_h5_url_and_network_guard_hardening(self):
        # Control characters and whitespace rejected cleanly
        for bad in (
            'https://www.youtube.com/watch?v=dQw4w\r\n9WgXcQ',
            'https://www.youtube.com/watch?v=dQw4w9WgXcQ&x=\x00y',
            'https://www.youtube.com/watch?v=dQw4w9WgXcQ foo',
        ):
            with self.assertRaises(ValueError):
                main_app.validate_url(bad)

        # socket.gaierror converted into ValueError
        with patch.object(main_app.socket, 'getaddrinfo', side_effect=socket.gaierror('nxdomain')):
            with self.assertRaises(ValueError):
                main_app.validate_url('https://www.youtube.com/watch?v=dQw4w9WgXcQ')

        # Multicast, NAT64, and 6to4 loopback blocked
        for addr in ('224.0.0.1', 'ff0e::1', '64:ff9b::169.254.169.254', '64:ff9b:1::1', '2002:7f00:0001::1'):
            family = socket.AF_INET6 if ':' in addr else socket.AF_INET
            fake_lookup = lambda _h, _p, type=None, a=addr, f=family: [(f, socket.SOCK_STREAM, 6, '', (a, 443))]
            with self.assertRaises(ValueError, msg=f'Expected {addr} to be rejected'):
                network_guard.validate_host('evil.example', 443, getaddrinfo_fn=fake_lookup)

        # No positive DNS caching across rebind
        seq = iter([
            [(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('93.184.216.34', 443))],
            [(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('127.0.0.1', 443))],
        ])
        with patch('linkten.network_guard.socket.getaddrinfo', side_effect=lambda *a, **k: next(seq)):
            network_guard.validate_host('rebind-test.example', 443)
            with self.assertRaises(ValueError):
                network_guard.validate_host('rebind-test.example', 443)

        # network_guard.install() is active, idempotent, and never self-deadlocks when local endpoints are set in env
        with patch.dict(
            os.environ,
            {
                'YOUTUBE_PROXY': 'socks5h://127.0.0.1:40000',
                'AKIS_REMOTE_WORKER_URL': 'http://127.0.0.1:18200',
                'SMTP_HOST': '127.0.0.1',
                'SMTP_PORT': '2525',
            },
            clear=False,
        ):
            network_guard.install()
        self.assertIn(18200, network_guard._ALLOWED_LOCAL_PROXY_PORTS)
        self.assertIn(40000, network_guard._ALLOWED_LOCAL_PROXY_PORTS)
        self.assertIn(2525, network_guard._ALLOWED_LOCAL_PROXY_PORTS)
        prev_allow = os.environ.pop('AKIS_ALLOW_LOOPBACK_WRITE_URL', None)
        try:
            with self.assertRaises(ValueError):
                urllib.request.Request('http://169.254.169.254/latest/meta-data/')
            with self.assertRaises(ValueError):
                urllib.request.Request('http://127.0.0.1:8080/internal')
        finally:
            if prev_allow is not None:
                os.environ['AKIS_ALLOW_LOOPBACK_WRITE_URL'] = prev_allow

        # Configured AKIS_REMOTE_WORKER_URL loopback port succeeds without AKIS_ALLOW_LOOPBACK_WRITE_URL,
        # while DNS rebinding to 127.0.0.1 and unallowlisted loopback ports in extractor mode stay blocked.
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        from linkten.remote_client import RemoteWorkerClient

        class _OkHandler(BaseHTTPRequestHandler):
            def log_message(self, _f, *_a):
                pass

            def do_GET(self):
                body = b'{"ok": true}'
                self.send_response(200)
                self.send_header('Content-Type', 'application/json')
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        srv = ThreadingHTTPServer(('127.0.0.1', 0), _OkHandler)
        port = srv.server_address[1]
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        prev_allow2 = os.environ.pop('AKIS_ALLOW_LOOPBACK_WRITE_URL', None)
        prev_ext = os.environ.get('AKIS_IS_EXTRACTOR_WORKER')
        try:
            network_guard.allow_local_proxy(f'http://127.0.0.1:{port}')
            rw = RemoteWorkerClient(f'http://127.0.0.1:{port}', 'tok', main_app.app.logger)
            ok, payload = rw.health()
            self.assertTrue(ok)
            self.assertTrue(payload.get('ok'))

            # Even under AKIS_IS_EXTRACTOR_WORKER=1, explicitly allowlisted port succeeds while other loopback ports fail.
            os.environ['AKIS_IS_EXTRACTOR_WORKER'] = '1'
            ok_ext, _ = rw.health()
            self.assertTrue(ok_ext)
            blocked_port = port + 1 if port < 65535 else port - 1
            with self.assertRaises(ValueError):
                socket.create_connection(('127.0.0.1', blocked_port), timeout=1)

            # DNS rebinding external hostname -> 127.0.0.1 must still fail even when not in extractor mode.
            os.environ.pop('AKIS_IS_EXTRACTOR_WORKER', None)
            with patch(
                'linkten.network_guard.socket.getaddrinfo',
                return_value=[(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('127.0.0.1', port))],
            ):
                with self.assertRaises(ValueError):
                    socket.create_connection(('evil-rebind.example', port), timeout=1)
        finally:
            srv.shutdown()
            srv.server_close()
            if prev_allow2 is not None:
                os.environ['AKIS_ALLOW_LOOPBACK_WRITE_URL'] = prev_allow2
            if prev_ext is None:
                os.environ.pop('AKIS_IS_EXTRACTOR_WORKER', None)
            else:
                os.environ['AKIS_IS_EXTRACTOR_WORKER'] = prev_ext

    # ------------------------------------------------------------------
    # BE-H6: Admin peer-admin guard, actor attribution, rate limits
    # ------------------------------------------------------------------
    def test_be_h6_admin_peer_guard_actor_audit_and_rate_limit(self):
        a1_id, _a1_em, _ = self._new_member('adm1', is_admin=True)
        a2_id, _a2_em, _ = self._new_member('adm2', is_admin=True)
        u_id, _u_em, _ = self._new_member('usr1', is_admin=False)

        a1_tok = main_app.accounts.issue_session(a1_id, remember=False, ip='198.51.100.1')
        u_tok = main_app.accounts.issue_session(u_id, remember=False, ip='198.51.100.1')
        adm_client = main_app.app.test_client()
        adm_client.set_cookie(main_app.COOKIE, a1_tok, path='/')

        # Self-ban still returns 400 (preserving existing contract)
        self.assertEqual(
            adm_client.post('/indir/api/admin/members/action', json={'id': a1_id, 'action': 'ban'}).status_code,
            400,
        )

        # Peer-admin destructive/credential actions must return 403
        for act in ('ban', 'revoke', 'delete', 'reset_password', 'revoke_sessions'):
            body = {'id': a2_id, 'action': act}
            if act == 'reset_password':
                body['password'] = 'NewAdminPass123!'
            res = adm_client.post('/indir/api/admin/members/action', json=body)
            self.assertEqual(res.status_code, 403, f'Peer admin action {act} must return 403')

        res_sec = adm_client.post(
            f'/indir/api/admin/members/{a2_id}/security',
            json={'action': 'revoke_shortcut'},
        )
        self.assertEqual(res_sec.status_code, 403)

        # Action against regular member records actor:<admin_id> in membership_audit.detail
        res_rev = adm_client.post(
            '/indir/api/admin/members/action',
            json={'id': u_id, 'action': 'revoke_sessions'},
        )
        self.assertEqual(res_rev.status_code, 200)
        self.assertIsNone(main_app.accounts.authenticate(u_tok))
        with main_app.accounts.db(invalidate_cache=False) as db:
            audit_row = db.execute(
                "SELECT detail FROM membership_audit WHERE member_id=? AND action='admin-revoke-sessions' ORDER BY id DESC LIMIT 1",
                (u_id,),
            ).fetchone()
        self.assertIsNotNone(audit_row)
        self.assertIn(f'actor:{a1_id}', audit_row['detail'])

    # ------------------------------------------------------------------
    # BE-H7: purge_expired_jobs safety
    # ------------------------------------------------------------------
    def test_be_h7_purge_expired_jobs_preserves_cancelling_preview_and_fresh_dirs(self):
        adm_id, _, _ = self._new_member('h7adm', is_admin=True)
        adm_tok = main_app.accounts.issue_session(adm_id, remember=False, ip='198.51.100.1')
        adm_client = main_app.app.test_client()
        adm_client.set_cookie(main_app.COOKIE, adm_tok, path='/')

        now = time.time()
        cancelling_id = secrets.token_hex(16)
        preview_id = secrets.token_hex(16)
        expired_id = secrets.token_hex(16)
        fresh_orphan_id = secrets.token_hex(16)
        stale_orphan_id = secrets.token_hex(16)
        self.created_jobs.extend([cancelling_id, preview_id, expired_id, fresh_orphan_id, stale_orphan_id])

        with main_app.lock:
            main_app.jobs[cancelling_id] = {
                'id': cancelling_id, 'owner': 'member:' + adm_id, 'status': 'cancelling',
                'updated': now - 7200, '_expires_at': now - 10,
            }
            main_app.jobs[preview_id] = {
                'id': preview_id, 'owner': 'member:' + adm_id, 'status': 'ready', '_action': 'preview',
                'updated': now - 7200, '_expires_at': now - 10,
            }
            main_app.jobs[expired_id] = {
                'id': expired_id, 'owner': 'member:' + adm_id, 'status': 'complete',
                'updated': now - 7200, '_expires_at': now - 10,
            }
        ephemeral_cookies.store_ephemeral_cookies(main_app._ephemeral_cookies, main_app.lock, expired_id, 'dummy')
        for jid in (cancelling_id, preview_id, expired_id, fresh_orphan_id, stale_orphan_id):
            d = Path(main_app.DATA) / jid
            d.mkdir(parents=True, exist_ok=True)
            (d / 'artifact.bin').write_bytes(b'123456')
        stale_dir = Path(main_app.DATA) / stale_orphan_id
        os.utime(stale_dir, (now - 600, now - 600))

        res = adm_client.post('/indir/api/admin/maintenance', json={'action': 'purge_expired_jobs'})
        self.assertEqual(res.status_code, 200)

        with main_app.lock:
            self.assertIn(cancelling_id, main_app.jobs)
            self.assertIn(preview_id, main_app.jobs)
            self.assertNotIn(expired_id, main_app.jobs)
            self.assertNotIn(expired_id, main_app._ephemeral_cookies)

        self.assertTrue((Path(main_app.DATA) / cancelling_id).is_dir())
        self.assertTrue((Path(main_app.DATA) / preview_id).is_dir())
        self.assertTrue((Path(main_app.DATA) / fresh_orphan_id).is_dir())
        self.assertFalse((Path(main_app.DATA) / expired_id).exists())
        self.assertFalse(stale_dir.exists())

    # ------------------------------------------------------------------
    # BE-M1 & BE-M2: link_google non-nested tx + encrypted TOTP & HMAC recovery codes
    # ------------------------------------------------------------------
    def test_be_m1_link_google_idempotent_no_nested_db(self):
        mid, email, _ = self._new_member('m1link')
        sub = 'sub-m1-' + secrets.token_hex(5)
        p1 = main_app.accounts.link_google(mid, email, sub)
        self.assertTrue(p1['google_connected'])
        p2 = main_app.accounts.link_google(mid, email, sub)
        self.assertTrue(p2['google_connected'])

    def test_be_m2_totp_secret_encrypted_and_legacy_plaintext_fallback(self):
        mid, _email, _ = self._new_member('m2totp')
        setup = main_app.accounts.begin_totp_setup(mid)
        plain_secret = setup['secret']
        with main_app.accounts.db(invalidate_cache=False) as db:
            row = db.execute('SELECT totp_pending_secret FROM members WHERE id=?', (mid,)).fetchone()
        self.assertTrue(totp.is_encrypted_secret(row['totp_pending_secret']))
        self.assertNotEqual(row['totp_pending_secret'], plain_secret)

        t0 = time.time() - 90
        with patch('time.time', return_value=t0):
            _prof, rec_codes = main_app.accounts.confirm_totp_setup(mid, totp.totp_code(plain_secret, for_time=t0))
        with main_app.accounts.db(invalidate_cache=False) as db:
            row2 = db.execute('SELECT totp_secret FROM members WHERE id=?', (mid,)).fetchone()
            rec_row = db.execute('SELECT code_hash FROM totp_recovery_codes WHERE member_id=? LIMIT 1', (mid,)).fetchone()
        self.assertTrue(totp.is_encrypted_secret(row2['totp_secret']))
        self.assertEqual(totp.decrypt_secret(row2['totp_secret'], key_material=main_app.accounts._totp_key_material()), plain_secret)
        self.assertTrue(rec_row['code_hash'].startswith('hmac1:'))

        # Active encrypted secret and HMAC recovery code verify cleanly
        main_app.accounts.verify_member_totp(mid, totp.totp_code(plain_secret))
        main_app.accounts.verify_member_totp_or_recovery(mid, rec_codes[0])

        # Legacy plaintext totp_secret + legacy SHA-256 recovery code hash also work seamlessly
        legacy_secret = totp.generate_secret()
        legacy_code = 'ABCD-EFGH'
        legacy_hash = totp.hash_recovery_code(mid, legacy_code)  # legacy sha256 without key_material
        with main_app.accounts.db(invalidate_cache=False) as db:
            db.execute('UPDATE members SET totp_secret=?, totp_last_step=0 WHERE id=?', (legacy_secret, mid))
            db.execute(
                'INSERT INTO totp_recovery_codes(id,member_id,code_hash,used,created,used_at) VALUES (?,?,?,0,?,0)',
                (secrets.token_hex(16), mid, legacy_hash, time.time()),
            )
        main_app.accounts.verify_member_totp(mid, totp.totp_code(legacy_secret))
        main_app.accounts.verify_member_totp_or_recovery(mid, legacy_code)

    # ------------------------------------------------------------------
    # BE-M3: No reset-password oracle & durable hourly email code limit
    # ------------------------------------------------------------------
    def test_be_m3_reset_password_oracle_and_durable_hourly_limit(self):
        _mid, existing_email, _ = self._new_member('m3exist')
        missing_email = f'm3missing-{secrets.token_hex(5)}@example.com'

        r1 = self.client.post(
            '/indir/api/auth/reset-password',
            json={'email': existing_email, 'code': '123456', 'new_password': 'BrandNewPassword123!'},
        )
        r2 = self.client.post(
            '/indir/api/auth/reset-password',
            json={'email': missing_email, 'code': '123456', 'new_password': 'BrandNewPassword123!'},
        )
        self.assertEqual(r1.status_code, 400)
        self.assertEqual(r2.status_code, 400)
        self.assertEqual(r1.get_json()['error'], r2.get_json()['error'])

        # Durable hourly limit: deleting verified/expired email_codes rows cannot bypass 5/hour cap.
        em = f'm3cap-{secrets.token_hex(5)}@example.com'
        self.created_emails.append(em)
        base_t = time.time() - 600
        for i in range(5):
            ts = base_t + i * 70
            with patch('time.time', return_value=ts):
                code = main_app.accounts.create_email_code(em, 'register')
                main_app.accounts.verify_email_code(em, code, 'register', consume=True)
        # 6th attempt within the same hour must be blocked even though prior rows were verified & pruned!
        with patch('time.time', return_value=base_t + 5 * 70):
            with self.assertRaises(ValueError) as ctx:
                main_app.accounts.create_email_code(em, 'register')
        self.assertIn('saatlik', str(ctx.exception).lower())

        # Rollback decrements hourly counter so SMTP failure does not burn user quota
        em_rb = f'm3rb-{secrets.token_hex(5)}@example.com'
        self.created_emails.append(em_rb)
        main_app.accounts.create_email_code(em_rb, 'register')
        main_app.accounts.rollback_email_code(em_rb, 'register')
        self.assertEqual(main_app.accounts.hourly_budget_used('email-code-hourly', em_rb, 3600), 0)

    # ------------------------------------------------------------------
    # BE-M4 & FE-H2: No PII in i18n._HTML_CACHE + explicit queue_items & recent_items
    # ------------------------------------------------------------------
    def test_be_m4_and_fe_h2_home_bootstrap_no_pii_in_html_cache_and_explicit_lists(self):
        mid, email, _ = self._new_member('m4home')
        tok = main_app.accounts.issue_session(mid, remember=False, ip='198.51.100.1')
        jid = secrets.token_hex(16)
        self.created_jobs.append(jid)
        with main_app.lock:
            main_app.jobs[jid] = {
                'id': jid,
                'owner': 'member:' + mid,
                'url': 'https://www.youtube.com/watch?v=dQw4w9WgXcQ',
                'title': 'Queue Item Title',
                'platform': 'YouTube',
                'status': 'ready',
                'updated': time.time(),
                '_secret_internal': 'must-not-leak',
            }

        i18n._HTML_CACHE.clear()
        client = main_app.app.test_client()
        client.set_cookie(main_app.COOKIE, tok, path='/')
        resp = client.get('/indir/', headers={'Accept': 'text/html', 'Accept-Language': 'en'})
        self.assertEqual(resp.status_code, 200)
        html_body = resp.get_data(as_text=True)
        self.assertIn(email, html_body)

        # Verify i18n._HTML_CACHE has ZERO user email or akisHomeData PII
        for cached_html in i18n._HTML_CACHE.values():
            self.assertNotIn(email, cached_html)
            self.assertNotIn('akisHomeData', cached_html)

        # Verify FE-H2 bootstrap shape: account, recent_items, queue_items, items
        m = re.search(r'<script id="akisHomeData" type="application/json">(.*?)</script>', html_body, re.S)
        self.assertIsNotNone(m)
        boot = json.loads(m.group(1))
        self.assertIn('account', boot)
        self.assertIn('recent_items', boot)
        self.assertIn('queue_items', boot)
        self.assertIn('items', boot)
        self.assertEqual(len(boot['queue_items']), 1)
        self.assertEqual(boot['queue_items'][0]['id'], jid)
        self.assertNotIn('owner', boot['queue_items'][0])
        self.assertNotIn('_secret_internal', boot['queue_items'][0])

        # BE-M5 attachment export skips translate_api_payload
        with patch.object(i18n, 'translate_api_payload', side_effect=AssertionError('must not translate attachment export')):
            exp_res = client.get('/indir/api/account/export', headers={'Accept-Language': 'en'})
        self.assertEqual(exp_res.status_code, 200)

    # ------------------------------------------------------------------
    # BE-M5: Mailer fail-closed + shortcut 404 fast-path + non-blocking download error
    # ------------------------------------------------------------------
    def test_be_m5_mailer_fail_closed_and_shortcut_routes_hardening(self):
        with patch.dict(os.environ, {'SMTP_HOST': 'smtp.example.com', 'SMTP_USER': 'u', 'SMTP_SECURE': 'none'}, clear=False):
            os.environ.pop('SMTP_ALLOW_INSECURE', None)
            with patch('smtplib.SMTP', side_effect=AssertionError('must not open plaintext SMTP')):
                ok, reason = mailer.send_email('to@example.com', 'Subj', 'Body')
        self.assertFalse(ok)
        self.assertEqual(reason, 'INVALID_SMTP_SECURE')

        mid, _, _ = self._new_member('m5sc')
        sc_tok = main_app.accounts.rotate_shortcut(mid)
        sc_headers = {'Authorization': 'Bearer ' + sc_tok}

        # Unknown shortcut job must return 404 immediately WITHOUT calling wait_for_shortcut_job
        with patch.object(main_app, 'wait_for_shortcut_job', side_effect=AssertionError('must not wait for unknown job')):
            r404 = self.client.get(f'/indir/api/shortcut/jobs/{secrets.token_hex(16)}', headers=sc_headers)
        self.assertEqual(r404.status_code, 404)

        # Error instant-menu shortcut download must release ctx.lock BEFORE waiting
        err_jid = secrets.token_hex(16)
        self.created_jobs.append(err_jid)
        with main_app.lock:
            main_app.jobs[err_jid] = {
                'id': err_jid,
                'owner': 'member:' + mid,
                'status': 'error',
                '_instant_menu': True,
                'title': 'Broken',
                'error': 'failed',
                'updated': time.time(),
            }
        lock_acquired_from_other_thread = {'ok': False}

        def check_lock_free(_jid, timeout=None):
            def _probe():
                acquired = main_app.lock.acquire(blocking=False)
                if acquired:
                    lock_acquired_from_other_thread['ok'] = True
                    main_app.lock.release()
            t = threading.Thread(target=_probe)
            t.start()
            t.join(timeout=1.0)

        with patch.object(main_app, 'wait_for_shortcut_job', side_effect=check_lock_free):
            r_dl = self.client.post(
                f'/indir/api/shortcut/jobs/{err_jid}/download',
                json={'quality': '720p', 'inline_state': True},
                headers=sc_headers,
            )
        self.assertEqual(r_dl.status_code, 202)
        self.assertTrue(lock_acquired_from_other_thread['ok'], 'ctx.lock was still held during _finish_download_response')

    # ------------------------------------------------------------------
    # BE-M6: set_password sets has_password=1, banned checks, pre_ban_video_access preservation
    # ------------------------------------------------------------------
    def test_be_m6_password_flag_ban_checks_and_pre_ban_video_access(self):
        # OAuth-only user starts with has_password=0; admin set_password must set has_password=1
        oauth_em = f'm6oauth-{secrets.token_hex(5)}@example.com'
        self.created_emails.append(oauth_em)
        oauth_tok = main_app.accounts.login_oauth(oauth_em, 'g-m6-' + secrets.token_hex(5), ip='198.51.100.1')
        oauth_user = main_app.accounts.authenticate(oauth_tok)
        self.created_members.append(oauth_user['id'])
        self.assertFalse(main_app.accounts.profile(oauth_user['id'])['has_password'])
        main_app.accounts.set_password(oauth_em, 'AdminResetPass123!')
        self.assertTrue(main_app.accounts.profile(oauth_user['id'])['has_password'])

        # Revoked user -> banned -> unbanned MUST remain revoked (video_access=0)
        mid, _em, _pw = self._new_member('m6ban')
        main_app.accounts.manage(mid, 'revoke')
        self.assertFalse(main_app.accounts.authorized(mid))
        main_app.accounts.manage(mid, 'ban', reason='abuse', duration_seconds=3600)
        self.assertFalse(main_app.accounts.authorized(mid))
        main_app.accounts.manage(mid, 'unban')
        self.assertFalse(main_app.accounts.authorized(mid), 'unban must not restore video_access for previously revoked account')

        # Revoked user -> temp ban -> auto-expiry MUST also preserve video_access=0
        main_app.accounts.manage(mid, 'ban', reason='temp', duration_seconds=60)
        with main_app.accounts.db(invalidate_cache=False) as db:
            db.execute('UPDATE members SET ban_expires=? WHERE id=?', (time.time() - 5, mid))
        main_app.accounts._reconcile_expired_bans_if_due(time.time())
        self.assertFalse(main_app.accounts.authorized(mid))

        # Active user -> banned -> unbanned restores video_access=1
        mid_ok, _, _ = self._new_member('m6ok')
        main_app.accounts.manage(mid_ok, 'ban', reason='temp')
        self.assertFalse(main_app.accounts.authorized(mid_ok))
        main_app.accounts.manage(mid_ok, 'unban')
        self.assertTrue(main_app.accounts.authorized(mid_ok))

    # ------------------------------------------------------------------
    # BE-M7 & Low hardening: consistent 10 GB Plus quota + cookie domain + Origin scheme
    # ------------------------------------------------------------------
    def test_be_m7_and_low_hardening(self):
        mid, _, _ = self._new_member('m7quota')
        with patch.object(main_app, 'owner_bytes', return_value=main_app.MEMBER_DISK_BYTES):
            with self.assertRaises(main_app.PlusUpgradePrompt) as ctx:
                main_app.admit_work('member:' + mid)
        expected_gb = round(subscriptions.PLANS['plus']['quotas']['disk_bytes'] / (1024 ** 3))
        self.assertIn(f'{expected_gb} GB', str(ctx.exception))
        self.assertNotIn('20 GB', str(ctx.exception))

        # Strict cookie domain validation
        bad_cookie = '..youtube.com\tTRUE\t/\tTRUE\t9999999999\tsid\tval\n'
        with self.assertRaises(ValueError):
            ephemeral_cookies.sanitize_ephemeral_cookies(bad_cookie, 'YouTube')

        # Origin scheme mismatch rejected (https Origin against http test server)
        res_scheme = self.client.post(
            '/indir/api/logout',
            json={},
            headers={'Origin': 'https://localhost', 'Sec-Fetch-Site': 'same-origin'},
        )
        self.assertEqual(res_scheme.status_code, 403)


if __name__ == '__main__':
    unittest.main()
