"""Membership lifecycle, revocation, cookie and administration security checks."""
import os
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path.cwd()))
from linkten.accounts import Accounts, COOKIE


class AccountsTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.store = Accounts(Path(self.folder.name) / 'test.sqlite3')

    def test_signup_requires_approval_and_revocation_kills_all_sessions(self):
        uid = self.store.create(' Member@Example.com ', 'a-long-password')
        with self.assertRaises(PermissionError):
            self.store.login('member@example.com', 'a-long-password', True)
        self.store.manage(uid, 'approve')
        tokens = [self.store.login('member@example.com', 'a-long-password', r) for r in (True, False)]
        for token in tokens:
            self.assertEqual(self.store.authenticate(token)['id'], uid)
        self.store.manage(uid, 'revoke')
        for token in tokens:
            self.assertIsNone(self.store.authenticate(token))
        self.store.manage(uid, 'grant')
        self.assertIsNone(self.store.authenticate(tokens[0]))
        fresh = self.store.login('member@example.com', 'a-long-password', True)
        self.store.manage(uid, 'delete')
        self.assertIsNone(self.store.authenticate(fresh))
        self.assertEqual(self.store.listing(), [])

    def test_remember_survives_reopen_and_time_but_short_session_expires(self):
        uid = self.store.create('member@example.com', 'a-long-password', True)
        long = self.store.login('member@example.com', 'a-long-password', True)
        short = self.store.login('member@example.com', 'a-long-password', False)
        reopened = Accounts(self.store.path)
        # 14 days later: remember session still valid, 12-hour short session expired.
        with patch('linkten.accounts.time.time', return_value=time.time() + 14 * 86400):
            self.assertEqual(reopened.authenticate(long)['id'], uid)
            self.assertIsNone(reopened.authenticate(short))
        # Far future (past REMEMBER_SESSION_TTL & idle TTL): remember session also expires (no eternal tokens).
        with patch('linkten.accounts.time.time', return_value=9999999999):
            self.assertIsNone(reopened.authenticate(long))
        self.store.logout(long)
        self.assertIsNone(reopened.authenticate(long))
        with self.store.db() as db:
            row = db.execute('SELECT * FROM browser_sessions').fetchone()
            self.assertNotEqual(row['token_hash'], short)
            member = db.execute('SELECT * FROM members').fetchone()
            self.assertNotIn('a-long-password', member['password_hash'])

    def test_invalid_and_duplicate_credentials(self):
        for email, pw in [('invalid', 'a-long-password'), ('a@example.com', 'short')]:
            with self.assertRaises(ValueError):
                self.store.create(email, pw)
        self.store.create('a@example.com', 'a-long-password', True)
        with self.assertRaises(ValueError):
            self.store.create('A@example.com', 'a-long-password')
        for email in ('a@example.com', 'missing@example.com'):
            with self.assertRaisesRegex(ValueError, 'E-posta veya şifre yanlış'):
                self.store.login(email, 'incorrect', True)

    def test_rate_limit_persists(self):
        self.assertFalse(self.store.limited('test', 'ip', 1, 300))
        self.assertTrue(Accounts(self.store.path).limited('test', 'ip', 1, 300))
        self.assertFalse(self.store.limited('test', 'different-ip', 1, 300))


class HttpAuthTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault('SESSION_SECRET', 'test-only')
        os.environ.setdefault('DATA_DIR', tempfile.mkdtemp())
        import linkten.app as app
        cls.module = app

    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.store = Accounts(Path(self.folder.name) / 'test.sqlite3')
        self.mock = patch.object(self.module, 'accounts', self.store)
        self.mock.start()
        self.addCleanup(self.mock.stop)
        self.client = self.module.app.test_client()
        self.base = 'https://linkten.app'

    def post(self, path, payload):
        return self.client.post('/indir/api/' + path, json=payload, base_url=self.base,
                                headers={'Origin': self.base})

    def test_legacy_session_rejected_and_remember_cookie_revocable(self):
        with self.client.session_transaction() as sess:
            sess.update(authenticated=True, owner='old-user')
        response = self.client.get('/indir/api/jobs/missing', base_url=self.base)
        self.assertEqual(response.status_code, 401)
        uid = self.store.create('a@example.com', 'a-long-password', True)
        self.store.trust_ip(uid, '127.0.0.1')
        response = self.post('login', {'email': 'a@example.com', 'password': 'a-long-password', 'remember': True})
        self.assertEqual(response.status_code, 200)
        cookie = next(v for v in response.headers.getlist('Set-Cookie') if v.startswith(COOKIE + '='))
        for flag in ('Secure', 'HttpOnly', 'SameSite=Strict', 'Max-Age=34560000'):
            self.assertIn(flag, cookie)
        self.assertTrue(self.client.get('/indir/api/session', base_url=self.base).json['authenticated'])
        self.store.manage(uid, 'revoke')
        self.assertFalse(self.client.get('/indir/api/session', base_url=self.base).json['authenticated'])

    def test_session_cookie_logout_and_cross_origin_denial(self):
        uid = self.store.create('a@example.com', 'a-long-password', True)
        self.store.trust_ip(uid, '127.0.0.1')
        response = self.post('login', {'email': 'a@example.com', 'password': 'a-long-password'})
        cookie = next(v for v in response.headers.getlist('Set-Cookie') if v.startswith(COOKIE + '='))
        self.assertNotIn('Max-Age', cookie)
        blocked = self.client.post('/indir/api/logout', json={}, base_url=self.base, headers={'Origin': 'https://evil.example'})
        self.assertEqual(blocked.status_code, 403)
        self.post('logout', {})
        self.assertFalse(self.client.get('/indir/api/session', base_url=self.base).json['authenticated'])

    def test_internal_admin_rejects_public_and_missing_key(self):
        for headers in ({}, {'X-Members-Key': 'wrong'}):
            response = self.client.get('/internal/video-members', headers=headers)
            self.assertEqual(response.status_code, 403)
        with patch.object(self.module, 'MEMBERS_ADMIN_KEY', 'test-admin-key'):
            self.assertEqual(self.client.get('/internal/video-members', headers={'X-Members-Key': 'test-admin-key'},
                             environ_overrides={'REMOTE_ADDR': '8.8.8.8'}).status_code, 403)
            self.assertEqual(self.client.get('/internal/video-members', headers={'X-Members-Key': 'test-admin-key'}).status_code, 200)


if __name__ == '__main__':
    unittest.main()
