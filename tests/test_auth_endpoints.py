import unittest, json, tempfile, os
from pathlib import Path
from unittest.mock import patch

os.environ['SESSION_SECRET'] = 'test-secret-key-32-bytes-minimum!'
if not os.environ.get('DATA_DIR'):
    import atexit, shutil
    _test_data_dir = tempfile.mkdtemp(prefix='linkten-test-')
    os.environ['DATA_DIR'] = _test_data_dir
    atexit.register(shutil.rmtree, _test_data_dir, ignore_errors=True)
os.environ.setdefault('AKIS_SKIP_WORKERS', '1')
import linkten.app as main_app

class AuthEndpointsTests(unittest.TestCase):
    def setUp(self):
        self.client = main_app.app.test_client()
        self.email = 'endp_user@example.com'
        for ip in ('', '127.0.0.1', 'localhost'):
            main_app.accounts.clear_limit('register', ip)
            main_app.accounts.clear_limit('send-code-ip', ip)
            main_app.accounts.clear_limit('reset-password-ip', ip)

    def test_send_code_and_register_and_reset(self):
        # 1. Send register code
        with patch('linkten.app.send_verification_email', return_value=(True, 'SENT')) as mock_mail:
            res = self.client.post('/indir/api/auth/send-code', json=dict(email=self.email, purpose='register'))
            self.assertEqual(res.status_code, 200)
            self.assertTrue(res.json.get('ok'))
            self.assertEqual(mock_mail.call_count, 1)

        # 2. Extract code from database
        with main_app.accounts.db() as db:
            row = db.execute('SELECT * FROM email_codes WHERE email=? AND purpose="register"', (self.email,)).fetchone()
            self.assertIsNotNone(row)

        # 3. Register without code fails
        res = self.client.post('/indir/api/register', json=dict(email=self.email, password='testPassword123!'))
        self.assertEqual(res.status_code, 400)
        self.assertIn('kod', res.json.get('error', '').lower())

        # 4. Register with invalid code fails
        res = self.client.post('/indir/api/register', json=dict(email=self.email, password='testPassword123!', code='999999'))
        self.assertEqual(res.status_code, 400)

        # 5. Register with correct code succeeds and signs in automatically
        with patch.object(main_app.accounts, 'verify_email_code', return_value=True):
            res = self.client.post('/indir/api/register', json=dict(email=self.email, password='testPassword123!', code='123456'))
            self.assertEqual(res.status_code, 201)
            self.assertTrue(res.json.get('authenticated'))
            self.assertIn('video_auth=', res.headers.get('Set-Cookie', ''))

        # 6. Send reset password code
        with patch('linkten.app.send_verification_email', return_value=(True, 'SENT')) as mock_mail:
            res = self.client.post('/indir/api/auth/send-code', json=dict(email=self.email, purpose='reset'))
            self.assertEqual(res.status_code, 200)
            self.assertTrue(res.json.get('ok'))

        # 7. Reset password with code
        with patch.object(main_app.accounts, 'reset_password', return_value=True):
            res = self.client.post('/indir/api/auth/reset-password', json=dict(email=self.email, code='123456', new_password='newPassword123!'))
            self.assertEqual(res.status_code, 200)
            self.assertTrue(res.json.get('ok'))

    def tearDown(self):
        with main_app.accounts.db() as db:
            db.execute('DELETE FROM members WHERE email=?', (self.email,))
            db.execute('DELETE FROM email_codes WHERE email=?', (self.email,))
