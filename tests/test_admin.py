"""Security and functional tests for stealth /admin console and internal admin role assignment."""
import os
import shutil
import time
import unittest

os.environ.setdefault('SESSION_SECRET', 'test-admin-secret-key-32bytes!')
if not os.environ.get('DATA_DIR'):
    import atexit, tempfile
    _test_data_dir = tempfile.mkdtemp(prefix='linkten-test-')
    os.environ['DATA_DIR'] = _test_data_dir
    atexit.register(shutil.rmtree, _test_data_dir, ignore_errors=True)
os.environ.setdefault('AKIS_SKIP_WORKERS', '1')

import linkten.app as main_app


class AdminConsoleTests(unittest.TestCase):
    def setUp(self):
        main_app.MEMBERS_ADMIN_KEY = main_app.MEMBERS_ADMIN_KEY or 'test-internal-admin-key'
        self.created_members = []
        self.created_jobs = []
        self.created_shares = []

    def tearDown(self):
        for tok, owner in self.created_shares:
            try:
                main_app.state.revoke_share(tok, owner)
            except Exception:
                pass
        for jid in self.created_jobs:
            main_app.jobs.pop(jid, None)
            shutil.rmtree(main_app.DATA / jid, ignore_errors=True)
        for mid in self.created_members:
            try:
                main_app.accounts.manage(mid, 'delete')
            except Exception:
                pass

    def _make_member(self, prefix):
        email = f'{prefix}-{int(time.time() * 1000)}@example.com'
        password = 'TestPassword123!'
        mid = main_app.accounts.create(email, password, approved=True)
        self.created_members.append(mid)
        tok = main_app.accounts.login(email, password, False, 'test')
        client = main_app.app.test_client()
        client.set_cookie(main_app.COOKIE, tok, path='/indir')
        return mid, email, client

    def test_stealth_404_for_guests_and_non_admins(self):
        guest = main_app.app.test_client()
        for path in (
            '/indir/admin',
            '/indir/admin/',
            '/indir/admin/assets/admin.js',
            '/indir/admin/assets/admin.css',
            '/indir/admin/assets/admin.html',
            '/indir/static/admin.html',
            '/indir/api/admin/overview',
            '/indir/api/admin/members',
            f'/indir/api/admin/members/{"0" * 32}',
            '/indir/api/admin/jobs',
            '/indir/api/admin/shares',
            '/indir/api/admin/export',
        ):
            r = guest.get(path)
            self.assertEqual(r.status_code, 404, f'Guest GET {path} leaked {r.status_code}')

        r_post = guest.post('/indir/api/admin/members/action', json={'id': '0' * 32, 'action': 'approve'})
        self.assertEqual(r_post.status_code, 404)
        self.assertEqual(
            guest.post(f'/indir/api/admin/members/{"0" * 32}/security', json={'action': 'revoke_shortcut'}).status_code,
            404,
        )

        _, _, member_client = self._make_member('regular-user')
        sess = member_client.get('/indir/api/session').get_json()
        self.assertTrue(sess['authenticated'])
        self.assertNotIn('is_admin', sess)

        for path in (
            '/indir/admin',
            '/indir/admin/assets/admin.js',
            '/indir/api/admin/overview',
            '/indir/api/admin/members',
        ):
            r = member_client.get(path)
            self.assertEqual(r.status_code, 404, f'Non-admin GET {path} leaked {r.status_code}')

    def test_internal_grant_and_console_operations(self):
        admin_id, admin_email, admin_client = self._make_member('boss')
        target_id, target_email, target_client = self._make_member('target')

        # Promote via localhost /internal/video-members (dashboard bridge)
        internal = main_app.app.test_client()
        hdrs = {'X-Members-Key': main_app.MEMBERS_ADMIN_KEY}
        r_grant = internal.post(
            '/internal/video-members',
            json={'id': admin_id, 'action': 'grant_admin'},
            headers=hdrs,
            environ_base={'REMOTE_ADDR': '127.0.0.1'},
        )
        self.assertEqual(r_grant.status_code, 200, r_grant.get_data(as_text=True))

        # Auth cache invalidated immediately; session now exposes is_admin=True
        sess = admin_client.get('/indir/api/session').get_json()
        self.assertTrue(sess.get('is_admin'))

        # Admin page and protected assets load cleanly
        page = admin_client.get('/indir/admin')
        self.assertEqual(page.status_code, 200)
        self.assertIn('Linkten Kontrol Merkezi', page.get_data(as_text=True))
        page.close()
        js = admin_client.get('/indir/admin/assets/admin.js')
        self.assertEqual(js.status_code, 200)
        js.close()
        css = admin_client.get('/indir/admin/assets/admin.css')
        self.assertEqual(css.status_code, 200)
        css.close()

        # Cannot access via extension origin
        ext_try = admin_client.get(
            '/indir/api/admin/overview',
            headers={'Origin': 'chrome-extension://' + 'a' * 32},
        )
        self.assertEqual(ext_try.status_code, 404)

        # Cannot grant_admin or self-revoke via web admin API
        r_esc = admin_client.post('/indir/api/admin/members/action', json={'id': target_id, 'action': 'grant_admin'})
        self.assertEqual(r_esc.status_code, 403)
        r_self = admin_client.post('/indir/api/admin/members/action', json={'id': admin_id, 'action': 'revoke'})
        self.assertEqual(r_self.status_code, 400)

        # Grant VIP, revoke sessions, reset password
        self.assertEqual(
            admin_client.post('/indir/api/admin/members/action', json={'id': target_id, 'action': 'grant_vip'}).status_code,
            200,
        )
        self.assertTrue(main_app.accounts.is_vip(target_id))
        self.assertEqual(
            admin_client.post('/indir/api/admin/members/action', json={'id': target_id, 'action': 'revoke_sessions'}).status_code,
            200,
        )
        self.assertFalse(target_client.get('/indir/api/session').get_json()['authenticated'])

        # Jobs & Shares management
        jid = 'f' * 32
        self.created_jobs.append(jid)
        now = time.time()
        main_app.jobs[jid] = dict(
            id=jid, owner='member:' + target_id, status='downloading', phase='download',
            progress=40, platform='YouTube', title='Admin Cancel Test', mode='video',
            quality=1080, url='https://www.youtube.com/watch?v=dQw4w9WgXcQ', updated=now,
        )
        jobs_resp = admin_client.get('/indir/api/admin/jobs').get_json()
        self.assertTrue(any(j['id'] == jid and j['owner'] == target_email for j in jobs_resp['jobs']))
        self.assertEqual(admin_client.post(f'/indir/api/admin/jobs/{jid}/cancel', json={}).status_code, 200)
        self.assertTrue(main_app.jobs[jid]['cancel_requested'])

        tok = 'admintestsharetoken0001'
        self.created_shares.append((tok, 'member:' + target_id))
        main_app.state.create_share(
            tok, jid, 'member:' + target_id,
            title='Shared Admin Test', platform='X', media_type='video', mode='video',
            ext='mp4', size=1024, expires_at=now + 3600,
        )
        shares_resp = admin_client.get('/indir/api/admin/shares').get_json()
        self.assertTrue(any(s['token'] == tok for s in shares_resp['shares']))
        self.assertEqual(admin_client.delete(f'/indir/api/admin/shares/{tok}').status_code, 200)
        self.assertIsNone(main_app.state.get_share(tok))

        # Overview structure & telemetry
        ov = admin_client.get('/indir/api/admin/overview').get_json()
        self.assertEqual(len(ov['daily_14d']), 14)
        self.assertEqual(ov['counts']['admin_members'], 1)
        self.assertIn('system', ov)
        self.assertIn('storage', ov)
        self.assertIn('windows', ov)
        self.assertIn('breakdowns', ov)
        self.assertIn('recent_downloads', ov)
        self.assertEqual(
            admin_client.post('/indir/api/admin/maintenance', json={'action': 'purge_shares'}).status_code,
            200,
        )
        self.assertEqual(
            admin_client.post('/indir/api/admin/maintenance', json={'action': 'purge_expired_auth'}).status_code,
            200,
        )
        self.assertEqual(
            admin_client.post('/indir/api/admin/maintenance', json={'action': 'purge_expired_jobs'}).status_code,
            200,
        )

        # Export JSON snapshot
        exp = admin_client.get('/indir/api/admin/export')
        self.assertEqual(exp.status_code, 200)
        self.assertIn('attachment', exp.headers.get('Content-Disposition', ''))
        exp_json = exp.get_json()
        self.assertIn('members', exp_json)
        self.assertIn('overview_extras', exp_json)

        # Deep member inspector & per-session / IP / shortcut security controls
        main_app.accounts.trust_ip(target_id, '203.0.113.9')
        main_app.accounts.rotate_shortcut(target_id)
        second_tok = main_app.accounts.login(target_email, 'TestPassword123!', False, 'Second Browser')
        detail = admin_client.get(f'/indir/api/admin/members/{target_id}').get_json()
        self.assertEqual(detail['member']['id'], target_id)
        self.assertTrue(detail['shortcut']['linked'])
        self.assertTrue(any(ip['ip'] == '203.0.113.9' for ip in detail['trusted_ips']))
        self.assertGreaterEqual(len(detail['sessions']), 1)
        sess_prefix = detail['sessions'][0]['session_id']
        self.assertEqual(
            admin_client.post(
                f'/indir/api/admin/members/{target_id}/security',
                json={'action': 'revoke_session', 'session_id': sess_prefix},
            ).status_code,
            200,
        )
        self.assertIsNone(main_app.accounts.authenticate(second_tok))
        self.assertEqual(
            admin_client.post(
                f'/indir/api/admin/members/{target_id}/security',
                json={'action': 'untrust_ip', 'ip': '203.0.113.9'},
            ).status_code,
            200,
        )
        self.assertEqual(
            admin_client.post(
                f'/indir/api/admin/members/{target_id}/security',
                json={'action': 'revoke_shortcut'},
            ).status_code,
            200,
        )
        detail2 = admin_client.get(f'/indir/api/admin/members/{target_id}').get_json()
        self.assertFalse(detail2['shortcut']['linked'])
        self.assertFalse(any(ip['ip'] == '203.0.113.9' for ip in detail2['trusted_ips']))

        # Revoke admin via internal endpoint immediately removes /admin access
        r_rev = internal.post(
            '/internal/video-members',
            json={'id': admin_id, 'action': 'revoke_admin'},
            headers=hdrs,
            environ_base={'REMOTE_ADDR': '127.0.0.1'},
        )
        self.assertEqual(r_rev.status_code, 200)
        self.assertEqual(admin_client.get('/indir/admin').status_code, 404)
        self.assertEqual(admin_client.get('/indir/api/admin/overview').status_code, 404)

    def test_ban_blocks_login_oauth_revokes_session_and_sends_email(self):
        from unittest.mock import patch
        admin_id, _, admin_client = self._make_member('ban-admin')
        target_id, target_email, target_client = self._make_member('ban-target')

        internal = main_app.app.test_client()
        hdrs = {'X-Members-Key': main_app.MEMBERS_ADMIN_KEY}
        self.assertEqual(
            internal.post(
                '/internal/video-members',
                json={'id': admin_id, 'action': 'grant_admin'},
                headers=hdrs,
                environ_base={'REMOTE_ADDR': '127.0.0.1'},
            ).status_code,
            200,
        )

        # Ban target via /api/admin/members/action with SMTP mocked
        with patch('linkten.mailer.send_email', return_value=(True, 'SENT')) as mock_send:
            r_ban = admin_client.post(
                '/indir/api/admin/members/action',
                json={'id': target_id, 'action': 'ban', 'reason': 'Kural ihlali'},
            )
            self.assertEqual(r_ban.status_code, 200, r_ban.get_data(as_text=True))
            self.assertTrue(r_ban.get_json().get('email_sent'))
            mock_send.assert_called_once()
            sent_to, sent_subj, sent_txt, sent_html = mock_send.call_args.args
            self.assertEqual(sent_to, target_email)
            self.assertIn('yasaklandı', sent_subj.lower())
            self.assertIn('Kural ihlali', sent_txt)
            self.assertIn('HESAP YASAKLANDI', sent_html)

        # Active browser session is immediately rejected
        self.assertFalse(target_client.get('/indir/api/session').get_json()['authenticated'])

        # Password login fails with 403 and explicit ban message + reason
        anon = main_app.app.test_client()
        r_login = anon.post(
            '/indir/api/login',
            json={'email': target_email, 'password': 'TestPassword123!', 'remember': False},
        )
        self.assertEqual(r_login.status_code, 403)
        self.assertIn('yasaklandı', r_login.get_json()['error'].lower())
        self.assertIn('Kural ihlali', r_login.get_json()['error'])

        # Direct OAuth login also fails with PermissionError ban message
        with self.assertRaises(PermissionError) as ctx_oauth:
            main_app.accounts.login_oauth(target_email, 'google-sub-ban-test')
        self.assertIn('yasaklandı', str(ctx_oauth.exception).lower())

        # Unban restores access and sends unban email
        with patch('linkten.mailer.send_email', return_value=(True, 'SENT')) as mock_unban:
            r_unban = admin_client.post(
                '/indir/api/admin/members/action',
                json={'id': target_id, 'action': 'unban'},
            )
            self.assertEqual(r_unban.status_code, 200)
            mock_unban.assert_called_once()
            self.assertIn('kaldırıldı', mock_unban.call_args.args[1].lower())

        main_app.accounts.trust_ip(target_id, '127.0.0.1')
        r_login2 = anon.post(
            '/indir/api/login',
            json={'email': target_email, 'password': 'TestPassword123!', 'remember': False},
        )
        self.assertEqual(r_login2.status_code, 200)

        # Timed ban shows expiry in email + login error, and auto-expires cleanly when ban_expires <= now
        with patch('linkten.mailer.send_email', return_value=(True, 'SENT')) as mock_timed:
            r_timed = admin_client.post(
                '/indir/api/admin/members/action',
                json={'id': target_id, 'action': 'ban', 'duration_seconds': 7200, 'reason': 'Spam'},
            )
            self.assertEqual(r_timed.status_code, 200)
            payload = r_timed.get_json()
            self.assertGreater(payload.get('ban_expires') or 0, time.time() + 3600)
            mock_timed.assert_called_once()
            self.assertIn('geçici', mock_timed.call_args.args[1].lower())
            self.assertIn('GEÇİCİ YASAKLANDI', mock_timed.call_args.args[3])

        r_timed_login = anon.post(
            '/indir/api/login',
            json={'email': target_email, 'password': 'TestPassword123!', 'remember': False},
        )
        self.assertEqual(r_timed_login.status_code, 403)
        self.assertIn('kalan süre', r_timed_login.get_json()['error'].lower())
        self.assertIn('spam', r_timed_login.get_json()['error'].lower())

        # Fast-forward expiry in DB -> login automatically clears ban and succeeds
        with main_app.accounts.db() as db:
            db.execute('UPDATE members SET ban_expires=? WHERE id=?', (time.time() - 5, target_id))
        r_auto_unban = anon.post(
            '/indir/api/login',
            json={'email': target_email, 'password': 'TestPassword123!', 'remember': False},
        )
        self.assertEqual(r_auto_unban.status_code, 200)
        row_after = next(m for m in main_app.accounts.listing() if m['id'] == target_id)
        self.assertEqual(row_after['is_banned'], 0)
        self.assertEqual(row_after['ban_expires'], 0)


if __name__ == '__main__':
    unittest.main()
