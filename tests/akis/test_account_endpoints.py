import json
import os
import secrets
import tempfile
import unittest

os.environ.setdefault('SESSION_SECRET', 'test-secret-key-32-bytes-minimum!')
os.environ.setdefault('AKIS_SKIP_WORKERS', '1')
os.environ.setdefault('DATA_DIR', tempfile.mkdtemp(prefix='akis-account-ep-'))
import app as main_app


class AccountEndpointTests(unittest.TestCase):
    def setUp(self):
        self.client = main_app.app.test_client()
        self.email = f'account-{secrets.token_hex(4)}@example.com'
        self.password = 'correct-horse-battery'
        self.member = main_app.accounts.create(self.email, self.password, approved=True)
        self.token = main_app.accounts.login(self.email, self.password, False, 'test')
        self.client.set_cookie('video_auth', self.token, path='/indir')

    def tearDown(self):
        if main_app.accounts.exists(self.member):
            main_app.accounts.manage(self.member, 'delete')
        with main_app.accounts.db() as db:
            db.execute('DELETE FROM email_codes WHERE email=?', (self.email,))

    def test_legal_pages_are_public(self):
        guest = main_app.app.test_client()
        for path, text in (('/indir/gizlilik', 'Gizlilik Politikası'), ('/indir/kullanim-sartlari', 'Kullanım Şartları')):
            response = guest.get(path)
            self.assertEqual(response.status_code, 200)
            self.assertIn(text, response.get_data(as_text=True))

    def test_guest_cannot_export(self):
        guest = main_app.app.test_client()
        response = guest.get('/indir/api/account/export')
        self.assertEqual(response.status_code, 401)

    def test_export_and_delete(self):
        response = self.client.get('/indir/api/account/export')
        self.assertEqual(response.status_code, 200)
        self.assertIn('attachment', response.headers.get('Content-Disposition', ''))
        self.assertEqual(json.loads(response.get_data(as_text=True))['account']['email'], self.email)

        response = self.client.post('/indir/api/account/delete', json={'password': 'wrong', 'confirm': 'SIL'})
        self.assertEqual(response.status_code, 400)
        self.assertTrue(main_app.accounts.exists(self.member))

        response = self.client.post('/indir/api/account/delete', json={'password': self.password, 'confirm': 'SIL'})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(main_app.accounts.exists(self.member))


if __name__ == '__main__':
    unittest.main()
