"""Comprehensive regression tests for Auth, Session, IPv6, 2FA, Stealth-404, Scrubbing, OG Host, and CLI fixes."""
import atexit
import io
import json
import os
from pathlib import Path
import secrets
import shutil
import sqlite3
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

os.environ.setdefault('SESSION_SECRET', 'test-sec-auth-fixes-secret-key-32bytes!')
if not os.environ.get('DATA_DIR'):
    _test_data_dir = tempfile.mkdtemp(prefix='linkten-sec-auth-')
    os.environ['DATA_DIR'] = _test_data_dir
    atexit.register(shutil.rmtree, _test_data_dir, ignore_errors=True)
os.environ['AKIS_SKIP_WORKERS'] = '1'

import linkten.accounts as accounts_mod
import linkten.admin_routes as admin_routes
import linkten.app as main_app
import linkten.job_state as job_state
import linkten.mailer as mailer
import linkten.manage as manage_cli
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


class SecAuthFixesTests(unittest.TestCase):
    def setUp(self):
        self.client = main_app.app.test_client()
        self.created_members = []
        self.created_emails = []
        main_app.MEMBERS_ADMIN_KEY = main_app.MEMBERS_ADMIN_KEY or 'test-internal-key'
        main_app.accounts.clear_limit('send-code-global', 'global')
        main_app.accounts.clear_limit('support-global', 'global')
        for op in (
            'login-ip', 'oauth-ip', 'twofa-verify-ip', 'twofa-resend-ip',
            'send-code-ip', 'reset-password-ip', 'register', 'support-ip',
        ):
            for ip in ('', '127.0.0.1', '::1', '198.51.100.1', '2001:db8:9999:1111::/64', '2001:db8:cafe:1234::/64'):
                main_app.accounts.clear_limit(op, ip)

    def tearDown(self):
        main_app.accounts.clear_limit('send-code-global', 'global')
        main_app.accounts.clear_limit('support-global', 'global')
        for mid in self.created_members:
            if main_app.accounts.exists(mid):
                main_app.accounts.manage(mid, 'delete')
        for em in self.created_emails:
            with main_app.accounts.db(invalidate_cache=False) as db:
                db.execute('DELETE FROM email_codes WHERE email=?', (em,))
            for op in ('email-code-hourly', 'login-email', 'reset-code-cooldown', 'support-email'):
                main_app.accounts.clear_limit(op, em)

    def _new_member(self, prefix='sa', *, password='StrongPassword123!', ip=None, is_admin=False):
        email = f'{prefix}-{secrets.token_hex(5)}@example.com'
        if ip is None:
            ip = f'198.51.100.{10 + (len(self.created_members) % 200)}'
        mid = main_app.accounts.create(email, password, approved=True, ip=ip)
        self.created_members.append(mid)
        self.created_emails.append(email)
        if is_admin:
            main_app.accounts.manage(mid, 'grant_admin')
        return mid, email, password

    # ------------------------------------------------------------------
    # 1. IPv6 /64 normalization, per-email login limit, global throttles,
    #    auth_limits window pruning, and bounded 5s caches
    # ------------------------------------------------------------------
    def test_client_ip_bucket_normalization(self):
        b = accounts_mod.client_ip_bucket
        self.assertEqual(b(''), '')
        self.assertEqual(b(None), '')
        self.assertEqual(b('198.51.100.7'), '198.51.100.7')
        self.assertEqual(b('::ffff:198.51.100.7'), '198.51.100.7')
        self.assertEqual(b('::ffff:c633:6407'), '198.51.100.7')
        self.assertEqual(b('::1'), '::1')
        self.assertEqual(b('2001:db8:abcd:1234::1'), '2001:db8:abcd:1234::/64')
        self.assertEqual(b('2001:db8:abcd:1234:ffff:eeee:dddd:cccc'), '2001:db8:abcd:1234::/64')
        self.assertEqual(b('[2001:db8:abcd:1234::9]'), '2001:db8:abcd:1234::/64')
        self.assertEqual(b('fe80::1234%eth0'), 'fe80::/64')
        self.assertNotEqual(b('2001:db8:abcd:1234::1'), b('2001:db8:abcd:1235::1'))
        self.assertEqual(b('not-an-ip'), 'not-an-ip')

    def test_ipv6_slash64_enforced_on_created_ip_cap_login_and_support(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = accounts_mod.Accounts(Path(tmp) / 'acc.sqlite3')
            m1 = store.create('v6a@example.com', 'StrongPassword123!', approved=True, ip='2001:db8:1111:2222::1')
            m2 = store.create('v6b@example.com', 'StrongPassword123!', approved=True, ip='2001:db8:1111:2222::2')
            self.assertTrue(store.exists(m1) and store.exists(m2))
            # 3rd account from a different host inside the SAME /64 must be blocked
            with self.assertRaisesRegex(ValueError, 'en fazla 2 hesap'):
                store.create('v6c@example.com', 'StrongPassword123!', approved=True, ip='2001:db8:1111:2222:aaaa::3')
            # Same for OAuth creation inside the same /64
            with self.assertRaisesRegex(ValueError, 'en fazla 2 hesap'):
                store.login_oauth('v6oauth@example.com', 'sub-v6-1', ip='2001:db8:1111:2222:bbbb::4')
            # IPv4 + IPv4-mapped IPv6 share the same bucket
            store.create('v4a@example.com', 'StrongPassword123!', approved=True, ip='198.51.100.77')
            store.create('v4b@example.com', 'StrongPassword123!', approved=True, ip='::ffff:198.51.100.77')
            with self.assertRaisesRegex(ValueError, 'en fazla 2 hesap'):
                store.create('v4c@example.com', 'StrongPassword123!', approved=True, ip='198.51.100.77')

        # Rotating IPv6 hosts within one /64 share login-ip rate limit (20/300s)
        prefix = '2001:db8:9999:1111'
        for idx in range(20):
            res = self.client.post(
                '/indir/api/login',
                json={'email': f'rot-{idx}@example.com', 'password': 'wrong-password-here'},
                environ_overrides={'REMOTE_ADDR': f'{prefix}::{idx + 1:x}'},
            )
            self.assertEqual(res.status_code, 401)
        res_lim = self.client.post(
            '/indir/api/login',
            json={'email': 'rot-21@example.com', 'password': 'wrong-password-here'},
            environ_overrides={'REMOTE_ADDR': f'{prefix}:abcd::99'},
        )
        self.assertEqual(res_lim.status_code, 429)

        # Rotating IPv6 hosts within one /64 share support-ip rate limit (5/900s)
        sp_prefix = '2001:db8:cafe:1234'
        with patch.object(mailer, 'send_email', return_value=(True, 'SENT')):
            for idx in range(5):
                r = self.client.post(
                    '/indir/api/support',
                    json={'email': f'supv6-{idx}@example.com', 'topic': 'other', 'message': f'Detayli destek mesaji {idx}.'},
                    environ_overrides={'REMOTE_ADDR': f'{sp_prefix}::{idx + 1:x}'},
                )
                self.assertEqual(r.status_code, 200)
            r6 = self.client.post(
                '/indir/api/support',
                json={'email': 'supv6-6@example.com', 'topic': 'other', 'message': 'Altinci destek mesaji ayni /64.'},
                environ_overrides={'REMOTE_ADDR': f'{sp_prefix}:dead::beef'},
            )
            self.assertEqual(r6.status_code, 429)

    def test_per_email_login_rate_limit_and_reset_on_success(self):
        mid, email, pw = self._new_member('emailcap', ip='198.51.100.1')
        main_app.accounts.trust_ip(mid, '203.0.113.100')
        # 25 distributed wrong-password attempts from 25 distinct IPs hit 429 on #26
        for idx in range(25):
            r = self.client.post(
                '/indir/api/login',
                json={'email': email, 'password': 'wrong-password-123'},
                environ_overrides={'REMOTE_ADDR': f'203.0.113.{idx + 1}'},
            )
            self.assertEqual(r.status_code, 401, f'attempt {idx + 1}')
        r26 = self.client.post(
            '/indir/api/login',
            json={'email': email, 'password': pw},
            environ_overrides={'REMOTE_ADDR': '203.0.113.100'},
        )
        self.assertEqual(r26.status_code, 429)

        # After clearing, a valid login clears login-email cleanly
        main_app.accounts.clear_limit('login-email', email)
        for idx in range(5):
            self.client.post(
                '/indir/api/login',
                json={'email': email, 'password': 'wrong-password-123'},
                environ_overrides={'REMOTE_ADDR': f'203.0.113.{50 + idx}'},
            )
        ok = self.client.post(
            '/indir/api/login',
            json={'email': email, 'password': pw},
            environ_overrides={'REMOTE_ADDR': '203.0.113.100'},
        )
        self.assertEqual(ok.status_code, 200)
        self.assertEqual(main_app.accounts.hourly_budget_used('login-email', email, 900), 0)

    def test_global_smtp_and_support_throttles(self):
        main_app.accounts.limited('send-code-global', 'global', 100, 3600, 100)
        r_reg = self.client.post(
            '/indir/api/auth/send-code',
            json={'email': f'glob-{secrets.token_hex(4)}@example.com', 'purpose': 'register'},
            environ_overrides={'REMOTE_ADDR': '198.51.100.210'},
        )
        self.assertEqual(r_reg.status_code, 429)
        r_rst = self.client.post(
            '/indir/api/auth/send-code',
            json={'email': f'glob2-{secrets.token_hex(4)}@example.com', 'purpose': 'reset'},
            environ_overrides={'REMOTE_ADDR': '198.51.100.211'},
        )
        self.assertEqual(r_rst.status_code, 429)

        main_app.accounts.limited('support-global', 'global', 50, 3600, 50)
        with patch.object(mailer, 'send_email', return_value=(True, 'SENT')) as mock_send:
            r_sup = self.client.post(
                '/indir/api/support',
                json={'email': 'glob-sup@example.com', 'topic': 'other', 'message': 'Global destek siniri testi.'},
                environ_overrides={'REMOTE_ADDR': '198.51.100.212'},
            )
            self.assertEqual(r_sup.status_code, 429)
            mock_send.assert_not_called()

    def test_auth_limits_window_expiry_pruning_and_bounded_caches(self):
        with tempfile.TemporaryDirectory() as tmp:
            store = accounts_mod.Accounts(Path(tmp) / 'limits.sqlite3')
            t0 = 1_800_000_000.0
            with patch('linkten.accounts.time.time', return_value=t0):
                self.assertFalse(store.limited('short-op', 'u1', 5, 10))
                self.assertFalse(store.limited('long-op', 'u2', 5, 3600))
            # 35 seconds later: short-op (10s window) is pruned, long-op (3600s) remains!
            with patch('linkten.accounts.time.time', return_value=t0 + 35.0):
                self.assertFalse(store.limited('trigger-op', 'u3', 5, 60))
            with store.db(invalidate_cache=False) as db:
                keys = {r['key'] for r in db.execute('SELECT key FROM auth_limits').fetchall()}
            self.assertNotIn(store.digest('short-op:u1'), keys)
            self.assertIn(store.digest('long-op:u2'), keys)

            # In-memory 5s caches must never grow past 2048 entries
            now = time.time()
            for idx in range(2500):
                store._cache_put(store._auth_cache, f'k{idx}', (now, None, {'id': str(idx)}), now)
                store._cache_put(store._member_cache, f'm{idx}', (now, True), now)
            self.assertLessEqual(len(store._auth_cache), accounts_mod._CACHE_MAX_ENTRIES)
            self.assertLessEqual(len(store._member_cache), accounts_mod._CACHE_MAX_ENTRIES)

    # ------------------------------------------------------------------
    # 2. TOTP 2FA challenge attempt cap, DB migration, & hourly lockout alert
    # ------------------------------------------------------------------
    def test_twofa_challenge_migration_attempt_cap_and_hourly_alert(self):
        # Verify safe ALTER TABLE migration on legacy DB without twofa_challenges.attempts
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / 'legacy.sqlite3'
            conn = sqlite3.connect(db_path)
            try:
                with conn:
                    conn.executescript('''
                        CREATE TABLE members (
                            id TEXT PRIMARY KEY, email TEXT UNIQUE NOT NULL,
                            password_hash TEXT NOT NULL, approved INTEGER NOT NULL DEFAULT 0,
                            video_access INTEGER NOT NULL DEFAULT 0,
                            created REAL NOT NULL, last_login REAL);
                        CREATE TABLE twofa_challenges (
                            jti TEXT PRIMARY KEY,
                            member_id TEXT NOT NULL,
                            email TEXT NOT NULL,
                            remember INTEGER NOT NULL,
                            ip TEXT NOT NULL DEFAULT '',
                            need_email INTEGER NOT NULL DEFAULT 0,
                            need_totp INTEGER NOT NULL DEFAULT 0,
                            pending_oauth_subject TEXT NOT NULL DEFAULT '',
                            pending_oauth_link INTEGER NOT NULL DEFAULT 0,
                            expires REAL NOT NULL,
                            created REAL NOT NULL,
                            consumed INTEGER NOT NULL DEFAULT 0);
                    ''')
            finally:
                conn.close()
            migrated = accounts_mod.Accounts(db_path)
            with migrated.db(invalidate_cache=False) as db:
                cols = {r[1] for r in db.execute('PRAGMA table_info(twofa_challenges)')}
            self.assertIn('attempts', cols)

        mid, email, pw = self._new_member('twofa5', ip='198.51.100.1')
        setup = main_app.accounts.begin_totp_setup(mid)
        secret = setup['secret']
        t_setup = time.time() - 90
        with patch('time.time', return_value=t_setup):
            main_app.accounts.confirm_totp_setup(mid, totp.totp_code(secret, for_time=t_setup))

        login_res = self.client.post(
            '/indir/api/login',
            json={'email': email, 'password': pw, 'remember': False},
            environ_overrides={'REMOTE_ADDR': '198.51.100.1'},
        )
        self.assertEqual(login_res.status_code, 200)
        ch_tok = login_res.get_json()['challenge_token']

        valid_now = totp.totp_code(secret)
        wrong_code = '000000' if valid_now != '000000' else '111111'
        for i in range(5):
            r_bad = self.client.post(
                '/indir/api/auth/2fa/verify',
                json={'challenge_token': ch_tok, 'code': wrong_code},
                environ_overrides={'REMOTE_ADDR': '198.51.100.1'},
            )
            self.assertEqual(r_bad.status_code, 400, f'wrong guess {i + 1}')

        # 6th attempt with the CORRECT TOTP code must fail because challenge is invalidated after 5 failures!
        r_after5 = self.client.post(
            '/indir/api/auth/2fa/verify',
            json={'challenge_token': ch_tok, 'code': valid_now},
            environ_overrides={'REMOTE_ADDR': '198.51.100.1'},
        )
        self.assertEqual(r_after5.status_code, 400)

        # Hourly cap (20/3600s) triggers 429 and dispatches security alert email
        login_res2 = self.client.post(
            '/indir/api/login',
            json={'email': email, 'password': pw, 'remember': False},
            environ_overrides={'REMOTE_ADDR': '198.51.100.1'},
        )
        ch_tok2 = login_res2.get_json()['challenge_token']
        main_app.accounts.clear_limit('twofa-verify-member', mid)
        main_app.accounts.limited('twofa-verify-member-hr', mid, 20, 3600, 15)  # total becomes 20
        alert_calls = []

        def fake_alert(*args, **kwargs):
            alert_calls.append((args, kwargs))
            return True, 'SENT'

        with patch.object(main_app, 'send_security_alert_email', side_effect=fake_alert):
            r_hr = self.client.post(
                '/indir/api/auth/2fa/verify',
                json={'challenge_token': ch_tok2, 'code': valid_now},
                environ_overrides={'REMOTE_ADDR': '198.51.100.1'},
            )
            self.assertEqual(r_hr.status_code, 429)
            deadline = time.time() + 1.5
            while not alert_calls and time.time() < deadline:
                time.sleep(0.02)
        self.assertEqual(len(alert_calls), 1)
        self.assertEqual(alert_calls[0][0][0], email)

    # ------------------------------------------------------------------
    # 3. Security mutations: session/shortcut revocation, dual email alert,
    #    link_google / unlink_google step-up, lockdown OAuth unlinking
    # ------------------------------------------------------------------
    def test_security_mutations_revoke_other_sessions_and_shortcuts(self):
        # 3a. set_initial_password revokes other sessions + shortcut while keeping current session active
        oauth_em = f'initpw-{secrets.token_hex(5)}@example.com'
        self.created_emails.append(oauth_em)
        tok1 = main_app.accounts.login_oauth(oauth_em, 'g-init-' + secrets.token_hex(5), ip='198.51.100.1')
        uid = main_app.accounts.authenticate(tok1)['id']
        self.created_members.append(uid)
        tok_other = main_app.accounts.issue_session(uid, remember=True, ip='198.51.100.1')
        sc_tok = main_app.accounts.rotate_shortcut(uid)

        c = main_app.app.test_client()
        c.set_cookie(main_app.COOKIE, tok1, path='/')
        r_pw = c.post('/indir/api/security/password', json={'new_password': 'InitialStrongPass123!'})
        self.assertEqual(r_pw.status_code, 200)
        self.assertIsNotNone(main_app.accounts.authenticate(tok1))
        self.assertIsNone(main_app.accounts.authenticate(tok_other))
        self.assertIsNone(main_app.accounts.authenticate_shortcut(sc_tok))

        # 3b. confirm_totp_setup revokes other sessions + shortcut while keeping current session active
        tok_other2 = main_app.accounts.issue_session(uid, remember=True, ip='198.51.100.1')
        sc_tok2 = main_app.accounts.rotate_shortcut(uid)
        setup = c.post('/indir/api/security/2fa/setup', json={}).get_json()
        secret = setup['secret']
        t_en = time.time() - 60
        with patch('time.time', return_value=t_en):
            r_en = c.post('/indir/api/security/2fa', json={'action': 'enable', 'code': totp.totp_code(secret, for_time=t_en)})
        self.assertEqual(r_en.status_code, 200)
        self.assertIsNotNone(main_app.accounts.authenticate(tok1))
        self.assertIsNone(main_app.accounts.authenticate(tok_other2))
        self.assertIsNone(main_app.accounts.authenticate_shortcut(sc_tok2))

        # 3c. disable_totp revokes other sessions + shortcut while keeping current session active
        tok_other3 = main_app.accounts.issue_session(uid, remember=True, ip='198.51.100.1')
        sc_tok3 = main_app.accounts.rotate_shortcut(uid)
        r_dis = c.post('/indir/api/security/2fa', json={'action': 'disable', 'code': totp.totp_code(secret)})
        self.assertEqual(r_dis.status_code, 200)
        self.assertIsNotNone(main_app.accounts.authenticate(tok1))
        self.assertIsNone(main_app.accounts.authenticate(tok_other3))
        self.assertIsNone(main_app.accounts.authenticate_shortcut(sc_tok3))

    def test_email_change_notifies_both_old_and_new_addresses(self):
        mid, old_email, pw = self._new_member('emalert', ip='198.51.100.1')
        new_email = f'emalert-new-{secrets.token_hex(5)}@example.com'
        self.created_emails.append(new_email)
        tok = main_app.accounts.issue_session(mid, remember=False, ip='198.51.100.1')
        c = main_app.app.test_client()
        c.set_cookie(main_app.COOKIE, tok, path='/')
        code = main_app.accounts.create_email_code(new_email, 'change-email', member_id=mid)

        sent_to = []

        def fake_alert(to_addr, *_a, **_kw):
            sent_to.append(to_addr)
            return True, 'SENT'

        with patch.object(main_app, 'send_security_alert_email', side_effect=fake_alert):
            res = c.post(
                '/indir/api/profile',
                json={'action': 'email', 'email': new_email, 'current_password': pw, 'code': code},
            )
            self.assertEqual(res.status_code, 200)
            deadline = time.time() + 1.5
            while len(sent_to) < 2 and time.time() < deadline:
                time.sleep(0.02)
        self.assertEqual(set(sent_to), {old_email, new_email})

    def test_google_link_unlink_step_up_and_lockdown_unlinks_oauth(self):
        mid, email, pw = self._new_member('gstep', ip='198.51.100.1')
        tok = main_app.accounts.issue_session(mid, remember=False, ip='198.51.100.1')
        c = main_app.app.test_client()
        c.set_cookie(main_app.COOKIE, tok, path='/')

        # Mismatched Google email WITHOUT password/TOTP must be rejected!
        other_sub = 'g-other-' + secrets.token_hex(5)
        mismatch_info = {
            'iss': 'https://accounts.google.com',
            'aud': main_app.GOOGLE_CLIENT_ID,
            'sub': other_sub,
            'email': 'attacker@example.com',
            'email_verified': 'true',
        }
        with patch.object(main_app.urllib.request, 'urlopen', return_value=_FakeUrlopenResp(mismatch_info)):
            r_no_pw = c.post('/indir/api/security/google/link', json={'credential': 'tok'})
            self.assertEqual(r_no_pw.status_code, 400)
            self.assertFalse(main_app.accounts.has_oauth(mid))

            # Mismatched Google email WITH wrong password is rejected
            r_bad_pw = c.post('/indir/api/security/google/link', json={'credential': 'tok', 'password': 'wrong-password'})
            self.assertEqual(r_bad_pw.status_code, 400)

            # Mismatched Google email WITH valid password succeeds
            r_ok_pw = c.post('/indir/api/security/google/link', json={'credential': 'tok', 'password': pw})
            self.assertEqual(r_ok_pw.status_code, 200)
            self.assertTrue(main_app.accounts.verify_oauth_member(mid, 'google', other_sub))

        # Unlink without password/TOTP is rejected
        self.assertEqual(c.post('/indir/api/security/google/unlink', json={}).status_code, 400)
        self.assertTrue(main_app.accounts.has_oauth(mid))
        # Unlink with wrong password is rejected
        self.assertEqual(c.post('/indir/api/security/google/unlink', json={'password': 'wrong'}).status_code, 400)
        # Unlink with valid password succeeds
        self.assertEqual(c.post('/indir/api/security/google/unlink', json={'password': pw}).status_code, 200)
        self.assertFalse(main_app.accounts.has_oauth(mid))

        # Same-email Google link still works seamlessly without password (Settings UI flow)
        same_sub = 'g-same-' + secrets.token_hex(5)
        same_info = {
            'iss': 'https://accounts.google.com',
            'aud': main_app.GOOGLE_CLIENT_ID,
            'sub': same_sub,
            'email': email,
            'email_verified': 'true',
        }
        with patch.object(main_app.urllib.request, 'urlopen', return_value=_FakeUrlopenResp(same_info)):
            r_same = c.post('/indir/api/security/google/link', json={'credential': 'tok'})
            self.assertEqual(r_same.status_code, 200)
            self.assertTrue(main_app.accounts.verify_oauth_member(mid, 'google', same_sub))

        # Lockdown on password-backed account ALSO revokes oauth_identities!
        r_lock = c.post('/indir/api/security/lockdown', json={})
        self.assertEqual(r_lock.status_code, 200)
        self.assertFalse(main_app.accounts.has_oauth(mid))

        # Lockdown on Google-only account (has_password=0) preserves oauth_identities so user isn't orphaned
        g_only_em = f'gonly-{secrets.token_hex(5)}@example.com'
        self.created_emails.append(g_only_em)
        g_tok = main_app.accounts.login_oauth(g_only_em, 'g-only-' + secrets.token_hex(5), ip='198.51.100.1')
        g_uid = main_app.accounts.authenticate(g_tok)['id']
        self.created_members.append(g_uid)
        main_app.accounts.security_lockdown(g_uid)
        self.assertTrue(main_app.accounts.has_oauth(g_uid))
        self.assertIsNone(main_app.accounts.authenticate(g_tok))

    # ------------------------------------------------------------------
    # 4. Expanded browser-cookie-only guard
    # ------------------------------------------------------------------
    def test_extension_and_header_only_blocked_on_account_sessions_profile_write_and_send_code(self):
        mid, email, _pw = self._new_member('extgrd', ip='198.51.100.1')
        tok = main_app.accounts.issue_session(mid, remember=True, ip='198.51.100.1')
        ext_id = 'a' * 32
        ext_origin = f'chrome-extension://{ext_id}'

        with patch.object(main_app, 'EXTENSION_IDS', frozenset({ext_id})):
            ext_client = main_app.app.test_client()
            hdrs = {'Origin': ext_origin, 'X-Linkten-Session': tok}

            # Blocked endpoints
            for method, path, body in (
                ('GET', '/indir/api/account/export', None),
                ('POST', '/indir/api/account/delete', {'confirm': 'SIL', 'password': 'x'}),
                ('GET', '/indir/api/sessions', None),
                ('POST', '/indir/api/sessions/revoke', {'id': 'all'}),
                ('POST', '/indir/api/profile', {'action': 'name', 'display_name': 'Hack'}),
                ('DELETE', '/indir/api/profile/avatar', None),
                ('POST', '/indir/api/auth/send-code', {'purpose': 'change-email', 'email': 'new@example.com'}),
                ('POST', '/indir/api/auth/send-code', {'purpose': 'delete-account'}),
                ('POST', '/indir/api/auth/send-code', {'purpose': '2fa-disable'}),
            ):
                r = ext_client.open(path, method=method, json=body, headers=hdrs)
                self.assertEqual(r.status_code, 403, f'Expected 403 for extension {method} {path}, got {r.status_code}')

            # Header-only session without Origin also blocked on /api/sessions & /api/account/export
            r_hdr_only = ext_client.get('/indir/api/sessions', headers={'X-Akis-Session': tok})
            self.assertEqual(r_hdr_only.status_code, 403)

            # GET /api/profile remains allowed for authenticated extension
            r_prof_get = ext_client.get('/indir/api/profile', headers=hdrs)
            self.assertEqual(r_prof_get.status_code, 200)
            self.assertEqual(r_prof_get.get_json()['profile']['email'], email)

    # ------------------------------------------------------------------
    # 5. Account & ban-status enumeration fixes
    # ------------------------------------------------------------------
    def test_reset_send_code_uniform_response_and_register_otp_ordering(self):
        active_id, active_em, _ = self._new_member('enumact', ip='198.51.100.1')
        banned_id, banned_em, _ = self._new_member('enumban', ip='198.51.100.2')
        main_app.accounts.manage(banned_id, 'ban', reason='abuse')
        missing_em = f'enummiss-{secrets.token_hex(5)}@example.com'
        self.created_emails.append(missing_em)

        sent_to = []

        def fake_send(to_addr, _code, _purpose, **_kw):
            sent_to.append(to_addr)
            return True, 'SENT'

        with patch.object(main_app, 'send_verification_email', side_effect=fake_send):
            r_act1 = self.client.post('/indir/api/auth/send-code', json={'email': active_em, 'purpose': 'reset'})
            r_act2 = self.client.post('/indir/api/auth/send-code', json={'email': active_em, 'purpose': 'reset'})
            r_ban1 = self.client.post('/indir/api/auth/send-code', json={'email': banned_em, 'purpose': 'reset'})
            r_ban2 = self.client.post('/indir/api/auth/send-code', json={'email': banned_em, 'purpose': 'reset'})
            r_mis1 = self.client.post('/indir/api/auth/send-code', json={'email': missing_em, 'purpose': 'reset'})
            r_mis2 = self.client.post('/indir/api/auth/send-code', json={'email': missing_em, 'purpose': 'reset'})

        for resp in (r_act1, r_act2, r_ban1, r_ban2, r_mis1, r_mis2):
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.get_json(), r_act1.get_json())
        # Only active email first call actually triggered SMTP
        self.assertEqual(sent_to, [active_em])

        # POST /api/register with invalid OTP must NOT reveal email existence
        reg_act = self.client.post('/indir/api/register', json={'email': active_em, 'password': 'StrongPassword123!', 'code': '000000'})
        reg_ban = self.client.post('/indir/api/register', json={'email': banned_em, 'password': 'StrongPassword123!', 'code': '000000'})
        reg_mis = self.client.post('/indir/api/register', json={'email': missing_em, 'password': 'StrongPassword123!', 'code': '000000'})
        self.assertEqual(reg_act.status_code, 400)
        self.assertEqual(reg_ban.status_code, 400)
        self.assertEqual(reg_mis.status_code, 400)
        self.assertEqual(reg_act.get_json()['error'], reg_mis.get_json()['error'])
        self.assertEqual(reg_ban.get_json()['error'], reg_mis.get_json()['error'])

        # send-code purpose='register' returns identical message for active and banned registered emails
        sc_act = self.client.post('/indir/api/auth/send-code', json={'email': active_em, 'purpose': 'register'})
        sc_ban = self.client.post('/indir/api/auth/send-code', json={'email': banned_em, 'purpose': 'register'})
        self.assertEqual(sc_act.status_code, 400)
        self.assertEqual(sc_ban.status_code, 400)
        self.assertEqual(sc_act.get_json()['error'], sc_ban.get_json()['error'])

    # ------------------------------------------------------------------
    # 6. Raw TCP peer check on /internal/video-members
    # ------------------------------------------------------------------
    def test_internal_video_members_uses_linkten_peer_addr(self):
        hdrs = {'X-Members-Key': main_app.MEMBERS_ADMIN_KEY}
        # External peer forging X-Forwarded-For: 127.0.0.1 must be rejected
        r_spoof_ext = self.client.get(
            '/internal/video-members',
            headers={**hdrs, 'X-Forwarded-For': '127.0.0.1'},
            environ_overrides={'REMOTE_ADDR': '203.0.113.55'},
        )
        self.assertEqual(r_spoof_ext.status_code, 403)

        # Loopback proxy forwarding an external client X-Forwarded-For must also be rejected
        r_spoof_proxied = self.client.get(
            '/internal/video-members',
            headers={**hdrs, 'X-Forwarded-For': '203.0.113.55'},
            environ_overrides={'REMOTE_ADDR': '127.0.0.1'},
        )
        self.assertEqual(r_spoof_proxied.status_code, 403)

        # Route itself directly honors environ['linkten.peer_addr'] even if REMOTE_ADDR is 127.0.0.1
        with main_app.app.test_request_context(
            '/internal/video-members',
            headers=hdrs,
            environ_base={'REMOTE_ADDR': '127.0.0.1', 'linkten.peer_addr': '203.0.113.55'},
        ):
            rv = main_app.app.full_dispatch_request()
            self.assertEqual(rv.status_code, 403)

        # Genuine loopback peer_addr (IPv4, IPv6, and IPv4-mapped IPv6) succeeds
        for peer in ('127.0.0.1', '::1', '::ffff:127.0.0.1'):
            r_ok = self.client.get(
                '/internal/video-members',
                headers=hdrs,
                environ_overrides={'REMOTE_ADDR': peer},
            )
            self.assertEqual(r_ok.status_code, 200, f'Failed for peer_addr={peer}')

    # ------------------------------------------------------------------
    # 7. Admin stealth-404 fingerprinting & expanded log/alert scrubbing
    # ------------------------------------------------------------------
    def test_admin_stealth_404_methods_csp_body_and_robots(self):
        guest = main_app.app.test_client()
        mid_reg, _, _ = self._new_member('nonadm2')
        reg_tok = main_app.accounts.issue_session(mid_reg, remember=False, ip='198.51.100.1')
        reg_client = main_app.app.test_client()
        reg_client.set_cookie(main_app.COOKIE, reg_tok, path='/')

        baseline_html = guest.get('/indir/does-not-exist-stealth-check')
        baseline_api = reg_client.get('/indir/api/does-not-exist-stealth-check')
        self.assertEqual(baseline_html.status_code, 404)
        self.assertEqual(baseline_api.status_code, 404)
        self.assertEqual(baseline_api.get_json(), {'error': 'Aradığın uç nokta bulunamadı.'})

        for cli in (guest, reg_client):
            for method in ('GET', 'POST', 'OPTIONS', 'DELETE'):
                for path in ('/indir/admin', '/indir/admin/', '/indir/admin/assets/admin.js'):
                    r = cli.open(path, method=method)
                    self.assertEqual(r.status_code, 404, f'{method} {path} returned {r.status_code}')
                    self.assertEqual(r.headers.get('Content-Security-Policy'), baseline_html.headers.get('Content-Security-Policy'))
                    if method != 'HEAD':
                        self.assertEqual(r.get_data(as_text=True), baseline_html.get_data(as_text=True))
                r_api = cli.open('/indir/api/admin/overview', method=method)
                self.assertEqual(r_api.status_code, 404, f'{method} /indir/api/admin/overview returned {r_api.status_code}')
                self.assertEqual(r_api.get_json(), baseline_api.get_json())
                self.assertEqual(r_api.headers.get('Content-Security-Policy'), baseline_api.headers.get('Content-Security-Policy'))

        # Genuine admin gets 200 with strict admin CSP on /admin, but standard CSP on 404 asset
        adm_id, _, _ = self._new_member('realadm', is_admin=True)
        adm_tok = main_app.accounts.issue_session(adm_id, remember=False, ip='198.51.100.1')
        adm_client = main_app.app.test_client()
        adm_client.set_cookie(main_app.COOKIE, adm_tok, path='/')
        adm_ok = adm_client.get('/indir/admin')
        self.assertEqual(adm_ok.status_code, 200)
        self.assertIn("script-src 'self';", adm_ok.headers.get('Content-Security-Policy', ''))
        self.assertNotIn('accounts.google.com', adm_ok.headers.get('Content-Security-Policy', ''))

        adm_404 = adm_client.get('/indir/admin/assets/nonexistent.js')
        self.assertEqual(adm_404.status_code, 404)
        self.assertEqual(adm_404.headers.get('Content-Security-Policy'), baseline_html.headers.get('Content-Security-Policy'))

        # /robots.txt must NOT advertise /admin
        robots_txt = guest.get('/robots.txt').get_data(as_text=True)
        self.assertNotIn('/admin', robots_txt)

    def test_expanded_log_and_alert_scrubbing(self):
        samples = [
            ('{"cookies": "sessionid=SESS111; csrftoken=CSRF222"}', ('SESS111', 'CSRF222')),
            ('params _token=TOK111&my_secret=SEC222&x_api_key=API333&session_id=SID444', ('TOK111', 'SEC222', 'API333', 'SID444')),
            ('cookies csrftoken=C1; sapisid=C2; ct0=C3; xs=C4; c_user=C5; sid_tt=C6', ('C1', 'C2', 'C3', 'C4', 'C5', 'C6')),
            ('proxy https://alice:superpass123@proxy.example:8080/a socks5h://bob:p4ss@127.0.0.1:40000', ('alice', 'superpass123', 'bob', 'p4ss')),
            ('upload https://objectstorage.eu-frankfurt-1.oraclecloud.com/p/SECRET_PAR_999/n/ns1/b/bkt/o/v.mp4', ('SECRET_PAR_999',)),
        ]
        for raw, secrets_list in samples:
            scrubbed_log = admin_routes._scrub_log_line(raw)
            scrubbed_alert = admin_routes._clean_alert_text(raw)
            for s in secrets_list:
                self.assertNotIn(s, scrubbed_log, f'{s} leaked in log: {scrubbed_log}')
                self.assertNotIn(s, scrubbed_alert, f'{s} leaked in alert: {scrubbed_alert}')
            self.assertIn('[REDACTED]', scrubbed_log)
            self.assertIn('[REDACTED]', scrubbed_alert)

    # ------------------------------------------------------------------
    # 8. Unvalidated request.host in OG tags & CLI delete share revocation
    # ------------------------------------------------------------------
    def test_og_meta_tags_ignore_forged_host_header(self):
        mid, _em, _pw = self._new_member('oghost', ip='198.51.100.1')
        tok = main_app.accounts.issue_session(mid, remember=False, ip='198.51.100.1')
        uname = 'oguser_' + secrets.token_hex(4)
        main_app.accounts.update_profile(mid, tok, {'action': 'name', 'display_name': 'OG User', 'username': uname})
        main_app.accounts.update_profile(mid, tok, {'action': 'visibility', 'profile_public': True})

        guest = main_app.app.test_client()
        for path in (f'/indir/@{uname}', '/indir/gizlilik', '/indir/kullanim-sartlari', '/indir/destek'):
            r = guest.get(path, headers={'Host': 'evil.attacker.example'})
            self.assertEqual(r.status_code, 200, path)
            body = r.get_data(as_text=True)
            self.assertNotIn('evil.attacker.example', body, f'Forged Host reflected in {path}')
            self.assertIn('https://linkten.app/', body)

    def test_manage_cli_delete_revokes_share_links_safely(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            store = accounts_mod.Accounts(data_dir / 'members.sqlite3')
            m_target = store.create('deltarget@example.com', 'StrongPassword123!', approved=True)
            m_other = store.create('delother@example.com', 'StrongPassword123!', approved=True)
            js = job_state.JobState(data_dir / 'jobs.sqlite3')
            exp = time.time() + 3600
            js.create_share('tok_target_00000001', 'a' * 32, 'member:' + m_target,
                            title='T', platform='YouTube', media_type='video', mode='video', ext='mp4', size=10, expires_at=exp)
            js.create_share('tok_other_000000001', 'b' * 32, 'member:' + m_other,
                            title='O', platform='YouTube', media_type='video', mode='video', ext='mp4', size=10, expires_at=exp)

            rc = manage_cli.main(['--data-dir', str(data_dir), 'delete', m_target, '--yes'])
            self.assertEqual(rc, 0)
            self.assertFalse(store.exists(m_target))
            self.assertIsNone(js.get_share('tok_target_00000001'))
            self.assertIsNotNone(js.get_share('tok_other_000000001'))

        # Missing jobs.sqlite3 must not crash manage.py delete
        with tempfile.TemporaryDirectory() as tmp2:
            data_dir2 = Path(tmp2)
            store2 = accounts_mod.Accounts(data_dir2 / 'members.sqlite3')
            m2 = store2.create('nojobs@example.com', 'StrongPassword123!', approved=True)
            rc2 = manage_cli.main(['--data-dir', str(data_dir2), 'delete', m2, '--yes'])
            self.assertEqual(rc2, 0)
            self.assertFalse(store2.exists(m2))

    def test_manage_cli_handles_cp1252_console_encoding(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            store = accounts_mod.Accounts(data_dir / 'members.sqlite3')
            mid = store.create('cp1252@example.com', 'StrongPassword123!', approved=True)
            with store.db() as db:
                db.execute('UPDATE members SET display_name=? WHERE id=?', ('Çağrı Şen', mid))

            out_buf = io.BytesIO()
            err_buf = io.BytesIO()
            fake_out = io.TextIOWrapper(out_buf, encoding='cp1252', errors='strict')
            fake_err = io.TextIOWrapper(err_buf, encoding='cp1252', errors='strict')
            with patch.object(sys, 'stdout', fake_out), patch.object(sys, 'stderr', fake_err):
                rc_list = manage_cli.main(['--data-dir', str(data_dir), 'list'])
                rc_json = manage_cli.main(['--data-dir', str(data_dir), '--json', 'show', 'cp1252@example.com'])
                rc_del = manage_cli.main(['--data-dir', str(data_dir), 'delete', mid, '--yes'])
                rc_missing = manage_cli.main(['--data-dir', str(data_dir), 'delete', mid, '--yes'])
                fake_out.flush()
                fake_err.flush()

            self.assertEqual(rc_list, 0)
            self.assertEqual(rc_json, 0)
            self.assertEqual(rc_del, 0)
            self.assertEqual(rc_missing, 1)
            self.assertFalse(store.exists(mid))
            decoded_out = out_buf.getvalue().decode('cp1252')
            self.assertIn('silindi', decoded_out)
            self.assertIn('\\u011f', decoded_out)
            self.assertIn('Hata:', err_buf.getvalue().decode('cp1252'))


if __name__ == '__main__':
    unittest.main()
