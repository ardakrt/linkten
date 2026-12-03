import unittest, json, tempfile, os, re
from pathlib import Path
from unittest.mock import patch

os.environ['SESSION_SECRET'] = 'test-secret-key-32-bytes-minimum!'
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

    def test_revoked_member_cookie_uses_guest_queue_without_member_access(self):
        member_id = main_app.accounts.create('revoked-session@example.invalid', 'test-password-valid-123!', True)
        self.addCleanup(main_app.accounts.manage, member_id, 'delete')
        token = main_app.accounts.issue_session(member_id, remember=False)
        self.client.set_cookie(main_app.COOKIE, token, path=main_app.BASE)
        self.assertTrue(self.client.get('/indir/api/session').json['authenticated'])
        main_app.accounts.logout(token)
        self.assertEqual(self.client.get('/indir/api/jobs').status_code, 401)

        session = self.client.get('/indir/api/session')
        self.assertFalse(session.json['authenticated'])
        self.assertEqual(self.client.get('/indir/api/history').status_code, 401)
        self.assertEqual(self.client.get('/indir/api/jobs').json, {'authenticated': False, 'items': []})
        url = 'https://www.youtube.com/watch?v=jNQXAC9IVRw'
        with patch.object(main_app, 'validate_url', return_value=(url, 'YouTube')), \
             patch.object(main_app.work, 'put_nowait'):
            response = self.client.post('/indir/api/inspect', json={'url': url})
        self.assertEqual(response.status_code, 202, response.json)
        job_id = response.json['id']
        self.addCleanup(main_app.state.delete, job_id)
        self.addCleanup(main_app.jobs.pop, job_id, None)
        self.assertTrue(main_app.jobs[job_id]['owner'].startswith('guest:'))
        self.assertEqual(self.client.get(f'/indir/api/jobs/{job_id}').status_code, 200)

    def test_member_navigation_bootstraps_private_data_but_offline_shell_does_not(self):
        accounts = main_app.accounts
        member = accounts.create('home-first-paint@example.invalid', 'test-password-valid-123!', True)
        self.addCleanup(accounts.manage, member, 'delete')
        token = accounts.issue_session(member, remember=False)
        self.client.set_cookie(main_app.COOKIE, token, path=main_app.BASE)
        accounts.update_preferences(member, {'theme': 'light'})
        title = '<Örnek & kayıt>'
        accounts.record_download(member, '1' * 32, {
            'title': title, 'platform': 'YouTube', 'url': 'https://youtu.be/jNQXAC9IVRw',
            'quality': 720, 'size': 100,
        })
        navigation = {'Sec-Fetch-Mode': 'navigate', 'Sec-Fetch-Dest': 'document'}
        response = self.client.get('/indir/', headers=navigation)
        self.assertEqual(response.status_code, 200)
        self.assertIn('no-store', response.cache_control.to_header())
        self.assertIn('Cookie', response.vary)
        html = response.get_data(as_text=True)
        self.assertIn('data-account-theme="light"', html)
        self.assertNotIn(title, html)
        match = re.search(r'<script id="akisHomeData" type="application/json">(.*?)</script>', html)
        self.assertIsNotNone(match)
        payload = json.loads(match.group(1))
        self.assertEqual(payload['account']['email'], 'home-first-paint@example.invalid')
        self.assertEqual(payload['items'][0]['title'], title)
        self.assertFalse(payload['items'][0]['available'])
        html_accept = {'Accept': 'text/html, application/xhtml+xml, */*;q=0.8'}
        self.assertIn('akisHomeData', self.client.get('/indir/', headers=html_accept).get_data(as_text=True))
        for path, headers in (('/indir/?shell=1', html_accept), ('/indir/', {'Accept': '*/*'}), ('/indir/', {})):
            public = self.client.get(path, headers=headers).get_data(as_text=True)
            self.assertNotIn('akisHomeData', public)
            self.assertNotIn('home-first-paint@example.invalid', public)
        accounts.logout(token)
        self.assertNotIn('akisHomeData', self.client.get('/indir/', headers=navigation).get_data(as_text=True))

    def tearDown(self):
        with main_app.accounts.db() as db:
            db.execute('DELETE FROM members WHERE email=?', (self.email,))
            db.execute('DELETE FROM email_codes WHERE email=?', (self.email,))
