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
            main_app.accounts.clear_limit('reset-link-ip', ip)
            main_app.accounts.clear_limit('reset-verify-ip', ip)
        main_app.accounts.clear_limit('send-code-global', 'global')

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

        # 7. Reset password with code (legacy compatibility)
        with patch.object(main_app.accounts, 'reset_password', return_value=True):
            res = self.client.post('/indir/api/auth/reset-password', json=dict(email=self.email, code='123456', new_password='newPassword123!'))
            self.assertEqual(res.status_code, 200)
            self.assertTrue(res.json.get('ok'))

    def test_password_reset_link_endpoints_and_anti_enumeration(self):
        import linkten.mailer as mailer_mod
        active_email = 'link_active@example.com'
        banned_email = 'link_banned@example.com'
        missing_email = 'link_missing@example.com'
        for em in (active_email, banned_email, missing_email):
            main_app.accounts.clear_limit('reset-link-cooldown', em)
            main_app.accounts.clear_limit('reset-link-hourly', em)
        try:
            active_id = main_app.accounts.create(active_email, 'initialPassword123!', approved=True)
            banned_id = main_app.accounts.create(banned_email, 'initialPassword123!', approved=True)
            main_app.accounts.manage(banned_id, 'ban', reason='test')
            old_sess = main_app.accounts.login(active_email, 'initialPassword123!', False)

            sent_calls = []

            def fake_reset_mail(to_addr, reset_url, **_kw):
                sent_calls.append((to_addr, reset_url))
                return True, 'SENT'

            with patch.object(main_app, 'send_password_reset_email', side_effect=fake_reset_mail):
                r_active = self.client.post('/indir/api/auth/request-password-reset', json={'email': active_email})
                r_active2 = self.client.post('/indir/api/auth/request-password-reset', json={'email': active_email})
                r_banned = self.client.post('/indir/api/auth/request-password-reset', json={'email': banned_email})
                r_missing = self.client.post('/indir/api/auth/request-password-reset', json={'email': missing_email})

            for resp in (r_active, r_active2, r_banned, r_missing):
                self.assertEqual(resp.status_code, 200)
                self.assertEqual(resp.get_json(), r_active.get_json())
            self.assertEqual(len(sent_calls), 1)
            to_addr, reset_url = sent_calls[0]
            self.assertEqual(to_addr, active_email)
            self.assertTrue(reset_url.startswith(mailer_mod.EMAIL_ORIGIN + '/?reset='))
            raw_token = reset_url.split('?reset=', 1)[1]

            # Email HTML templates render properly in both TR and EN
            html_tr = mailer_mod.password_reset_link_email_template(reset_url, lang='tr')
            html_en = mailer_mod.password_reset_link_email_template(reset_url, lang='en')
            self.assertIn(reset_url, html_tr)
            self.assertIn('Şifremi sıfırla', html_tr)
            self.assertIn('Reset password', html_en)

            # Verify token endpoint accepts valid token and rejects garbage
            vr_ok = self.client.post('/indir/api/auth/verify-reset-token', json={'token': raw_token})
            self.assertEqual(vr_ok.status_code, 200)
            self.assertTrue(vr_ok.get_json().get('ok'))
            self.assertIn('@example.com', vr_ok.get_json().get('masked_email', ''))

            vr_bad = self.client.post('/indir/api/auth/verify-reset-token', json={'token': 'invalid-token-1234567890'})
            self.assertEqual(vr_bad.status_code, 400)

            # Reset password using token succeeds, revokes old session, and consumes token
            rp_ok = self.client.post('/indir/api/auth/reset-password', json={'token': raw_token, 'new_password': 'UpdatedPassword456!'})
            self.assertEqual(rp_ok.status_code, 200)
            self.assertTrue(rp_ok.get_json().get('ok'))
            self.assertIsNone(main_app.accounts.authenticate(old_sess))
            self.assertTrue(main_app.accounts.login(active_email, 'UpdatedPassword456!', False))

            # Token cannot be reused
            rp_reuse = self.client.post('/indir/api/auth/reset-password', json={'token': raw_token, 'new_password': 'AnotherPassword789!'})
            self.assertEqual(rp_reuse.status_code, 400)
            vr_used = self.client.post('/indir/api/auth/verify-reset-token', json={'token': raw_token})
            self.assertEqual(vr_used.status_code, 400)

            # Reset link landing page sets noindex, nofollow
            page_resp = self.client.get(f'/indir/?reset={raw_token}')
            self.assertEqual(page_resp.status_code, 200)
            self.assertEqual(page_resp.headers.get('X-Robots-Tag'), 'noindex, nofollow')
            self.assertIn('no-store', page_resp.headers['Cache-Control'])
            self.assertIn('<meta name="robots" content="noindex, nofollow">', page_resp.get_data(as_text=True))
        finally:
            for em in (active_email, banned_email, missing_email):
                with main_app.accounts.db() as db:
                    row = db.execute('SELECT id FROM members WHERE email=?', (em,)).fetchone()
                if row:
                    main_app.accounts.manage(row['id'], 'delete')
                main_app.accounts.clear_limit('reset-link-cooldown', em)
                main_app.accounts.clear_limit('reset-link-hourly', em)

    def tearDown(self):
        with main_app.accounts.db() as db:
            db.execute('DELETE FROM members WHERE email=?', (self.email,))
            db.execute('DELETE FROM email_codes WHERE email=?', (self.email,))
            db.execute('DELETE FROM password_reset_tokens WHERE email=?', (self.email,))
