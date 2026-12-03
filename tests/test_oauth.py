import importlib
import json
import os
import sqlite3
from pathlib import Path
import tempfile
import unittest
from unittest.mock import MagicMock, patch

from linkten.accounts import Accounts
from linkten.job_state import JobState, JobQueue


class OAuthTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.store = Accounts(Path(self.folder.name) / 'test.sqlite3')

    def test_oauth_auto_create_and_login(self):
        email = 'google_user@example.com'
        token = self.store.login_oauth(email, subject='google-user-123', display_name='Google User', ip='198.51.100.1')
        self.assertTrue(bool(token))
        user = self.store.authenticate(token)
        self.assertEqual(user['email'], email)
        self.assertEqual(user['display_name'], 'Google User')
        # Subsequent login reuses existing account without IP quota issues
        token2 = self.store.login_oauth(email, subject='google-user-123', display_name='Google User Updated', ip='198.51.100.1')
        user2 = self.store.authenticate(token2)
        self.assertEqual(user2['id'], user['id'])


class GoogleEndpointTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault('SESSION_SECRET', 'test-only')
        os.environ.setdefault('DATA_DIR', tempfile.mkdtemp())
        with patch('threading.Thread.start'):
            cls.app = importlib.import_module('linkten.app')

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.store = Accounts(self.root / 'members.sqlite3')
        self.jobs = {}
        self.state = JobState(self.root / 'jobs.sqlite3')
        self.queue = JobQueue(self.jobs, self.state)
        for name, value in [('accounts', self.store), ('DATA', self.root), ('jobs', self.jobs),
                            ('state', self.state), ('work', self.queue)]:
            patcher = patch.object(self.app, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.client = self.app.app.test_client()

    def google_sign_in(self, email='guest@example.invalid', **overrides):
        info = {'sub': 'subject-' + email, 'aud': self.app.GOOGLE_CLIENT_ID, 'email_verified': 'true', 'email': email, 'name': 'Guest'}
        info.update(overrides)
        payload = MagicMock()
        payload.read.return_value = json.dumps(info).encode('utf-8')
        context = MagicMock()
        context.__enter__.return_value = payload
        with patch('urllib.request.urlopen', return_value=context):
            return self.client.post('/indir/api/auth/google', json={'credential': 'a' * 200},
                                    environ_overrides={'REMOTE_ADDR': '198.51.100.7'})

    def test_unverified_google_email_is_rejected(self):
        response = self.google_sign_in(email_verified='false')
        self.assertEqual(response.status_code, 400)
        with self.store.db() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM members').fetchone()[0], 0)

    def test_missing_google_subject_is_rejected(self):
        self.assertEqual(self.google_sign_in(sub='').status_code,400)

    def test_guest_can_sign_in_with_google(self):
        response = self.google_sign_in()
        self.assertEqual(response.status_code, 200)
        session = self.client.get('/indir/api/session')
        self.assertTrue(session.get_json()['authenticated'])
        self.assertEqual(session.get_json()['email'], 'guest@example.invalid')

    def test_google_sign_in_creates_member_once(self):
        self.assertEqual(self.google_sign_in().status_code, 200)
        self.assertEqual(self.google_sign_in('second@example.invalid').status_code, 200)
        with self.store.db() as db:
            self.assertEqual(db.execute('SELECT COUNT(*) FROM members').fetchone()[0], 2)

    def test_google_audience_mismatch_is_rejected(self):
        response = self.google_sign_in()
        self.assertEqual(response.status_code, 200)
        info = {'aud': 'someone-else.apps.googleusercontent.com', 'email_verified': 'true', 'email': 'x@example.invalid'}
        payload = MagicMock()
        payload.read.return_value = json.dumps(info).encode('utf-8')
        context = MagicMock()
        context.__enter__.return_value = payload
        with patch('urllib.request.urlopen', return_value=context):
            response = self.client.post('/indir/api/auth/google', json={'credential': 'a' * 200})
        self.assertEqual(response.status_code, 400)

    def test_google_access_token_sign_in_and_validation(self):
        token_info = {
            'aud': self.app.GOOGLE_CLIENT_ID,
            'sub': 'oauth-sub-42',
            'email': 'custombtn@example.invalid',
            'email_verified': 'true',
        }
        user_info = {
            'sub': 'oauth-sub-42',
            'email': 'custombtn@example.invalid',
            'email_verified': True,
            'name': 'Custom Button User',
        }

        def fake_urlopen(req, timeout=10):
            url = req.full_url
            body = token_info if 'tokeninfo' in url else user_info
            payload = MagicMock()
            payload.read.return_value = json.dumps(body).encode('utf-8')
            ctx = MagicMock()
            ctx.__enter__.return_value = payload
            return ctx

        with patch('urllib.request.urlopen', side_effect=fake_urlopen):
            res = self.client.post('/indir/api/auth/google', json={'access_token': 'ya29.valid_token_12345'})
        self.assertEqual(res.status_code, 200)
        auth_cookies = [h for h in res.headers.getlist('Set-Cookie') if h.startswith(f'{self.app.COOKIE}=')]
        self.assertEqual(len(auth_cookies), 1, f'Expected single non-clobbered auth cookie, got: {auth_cookies}')
        self.assertIn('Path=/;', auth_cookies[0])
        self.assertNotIn('Path=/indir', auth_cookies[0])
        self.assertNotIn(f'{self.app.COOKIE}=;', auth_cookies[0])
        session = self.client.get('/indir/api/session').get_json()
        self.assertTrue(session['authenticated'])
        self.assertEqual(session['email'], 'custombtn@example.invalid')
        self.assertEqual(session['display_name'], 'Custom Button User')

        # Reject header-unsafe characters in access_token
        bad = self.client.post('/indir/api/auth/google', json={'access_token': 'ya29.bad\r\nHeader: 1'})
        self.assertEqual(bad.status_code, 400)

        # Reject mismatched client audience on access_token
        token_info['aud'] = 'wrong-client.apps.googleusercontent.com'
        with patch('urllib.request.urlopen', side_effect=fake_urlopen):
            wrong_aud = self.client.post('/indir/api/auth/google', json={'access_token': 'ya29.other_app_token'})
        self.assertEqual(wrong_aud.status_code, 400)


if __name__ == '__main__':
    unittest.main()
