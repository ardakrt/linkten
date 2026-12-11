"""Comprehensive regression tests for the December 2026 full-stack security audit remediation."""
import atexit
import concurrent.futures
import ipaddress
import os
from pathlib import Path
import secrets
import shutil
import tempfile
import time
import types
import unittest
from unittest.mock import MagicMock, patch

os.environ.setdefault('SESSION_SECRET', 'test-sec-audit-2026-secret-key-32bytes!')
if not os.environ.get('DATA_DIR'):
    _test_data_dir = tempfile.mkdtemp(prefix='linkten-sec-audit-2026-')
    os.environ['DATA_DIR'] = _test_data_dir
    atexit.register(shutil.rmtree, _test_data_dir, ignore_errors=True)
os.environ['AKIS_SKIP_WORKERS'] = '1'

import linkten.accounts as accounts_mod
import linkten.app as main_app
import linkten.avatar_media as avatar_media
try:
    import linkten.extractor_worker as extractor_worker
except ImportError:
    extractor_worker = None
import linkten.job_routes as job_routes
import linkten.job_state as job_state
import linkten.mailer as mailer
import linkten.maintenance as maintenance_mod
import linkten.media_pipeline as media_pipeline
import linkten.network_guard as network_guard
import linkten.oci_downloads as oci_downloads
import linkten.photo_extract as photo_extract
import linkten.process_runner as process_runner
import linkten.profile_view as profile_view
import linkten.remote_worker as remote_worker
import linkten.totp as totp
import linkten.url_rules as url_rules

ROOT = Path(__file__).resolve().parent.parent


class SecAudit2026AuthAndWebTests(unittest.TestCase):
    _ip_counter = 20

    def setUp(self):
        self.client = main_app.app.test_client()
        self.created_members = []
        self.created_emails = []
        for op in ('send-code-global', 'sec-alert-global', 'subscription-mail-global'):
            main_app.accounts.clear_limit(op, 'global')
        for op in (
            'login-ip', 'oauth-ip', 'twofa-verify-ip', 'twofa-resend-ip',
            'send-code-ip', 'reset-password-ip', 'register', 'account-delete-ip',
        ):
            for ip in ('', '127.0.0.1', '::1', '198.51.100.1', '198.51.100.50'):
                main_app.accounts.clear_limit(op, ip)

    def tearDown(self):
        maintenance_mod.write_state(main_app.DATA, enabled=False)
        for op in ('send-code-global', 'sec-alert-global', 'subscription-mail-global'):
            main_app.accounts.clear_limit(op, 'global')
        for mid in self.created_members:
            if main_app.accounts.exists(mid):
                main_app.accounts.manage(mid, 'delete')
        for em in self.created_emails:
            with main_app.accounts.db(invalidate_cache=False) as db:
                db.execute('DELETE FROM email_codes WHERE email=?', (em,))
                db.execute('DELETE FROM password_reset_tokens WHERE LOWER(email)=LOWER(?)', (em,))
            for op in (
                'email-code-hourly', 'login-email', 'reset-code-cooldown',
                'oauth-create-email', 'account-delete',
            ):
                main_app.accounts.clear_limit(op, em)

    def _next_ip(self):
        SecAudit2026AuthAndWebTests._ip_counter = (SecAudit2026AuthAndWebTests._ip_counter % 220) + 20
        return f'198.51.100.{SecAudit2026AuthAndWebTests._ip_counter}'

    def _new_member(self, prefix='sa26', *, password='StrongPassword123!', ip=None, is_admin=False):
        email = f'{prefix}-{secrets.token_hex(5)}@example.com'
        use_ip = ip or self._next_ip()
        mid = main_app.accounts.create(email, password, approved=True, ip=use_ip)
        self.created_members.append(mid)
        self.created_emails.append(email)
        if is_admin:
            main_app.accounts.manage(mid, 'grant_admin')
        return mid, email, password

    def _enable_totp(self, mid):
        setup = main_app.accounts.begin_totp_setup(mid)
        secret = setup['secret']
        code = totp.totp_code(secret)
        main_app.accounts.confirm_totp_setup(mid, code)
        return secret

    # 1. Remember-me sessions have bounded expiry, idle timeout, and 25-session cap
    def test_session_explicit_expiry_idle_timeout_and_per_member_cap(self):
        mid, _, _ = self._new_member('sesscap')
        tokens = []
        for i in range(accounts_mod.MAX_SESSIONS_PER_MEMBER + 4):
            tokens.append(main_app.accounts.issue_session(mid, remember=True, ip=f'198.51.100.{(i % 200) + 1}'))
        with main_app.accounts.db(invalidate_cache=False) as db:
            rows = db.execute('SELECT token_hash, expires, last_seen FROM browser_sessions WHERE member_id=?', (mid,)).fetchall()
        self.assertLessEqual(len(rows), accounts_mod.MAX_SESSIONS_PER_MEMBER)
        for r in rows:
            self.assertIsNotNone(r['expires'])
            self.assertGreater(r['expires'], time.time())
        self.assertIsNone(main_app.accounts.authenticate(tokens[0]))
        newest = tokens[-1]
        self.assertIsNotNone(main_app.accounts.authenticate(newest))
        with main_app.accounts.db() as db:
            db.execute(
                'UPDATE browser_sessions SET last_seen=? WHERE token_hash=?',
                (time.time() - accounts_mod.SESSION_IDLE_TTL - 10, main_app.accounts.digest(newest)),
            )
        self.assertIsNone(main_app.accounts.authenticate(newest))

    # 2. 2FA step-up required on email/password/google-unlink when TOTP enabled
    def test_totp_step_up_on_sensitive_account_mutations(self):
        mid, email, pw = self._new_member('totpstep')
        secret = self._enable_totp(mid)
        tok = main_app.accounts.issue_session(mid, remember=False, ip='198.51.100.50')

        # Password change rejected without TOTP, succeeds with valid TOTP (advance accounts clock by 35s to avoid step replay)
        t_step = time.time() + 35
        with self.assertRaises(ValueError):
            main_app.accounts.update_profile(mid, tok, {'action': 'password', 'current_password': pw, 'new_password': 'NewStrongPassword123!'})
        with patch.object(accounts_mod.time, 'time', return_value=t_step):
            res = main_app.accounts.update_profile(
                mid, tok,
                {'action': 'password', 'current_password': pw, 'new_password': 'NewStrongPassword123!', 'totp_code': totp.totp_code(secret, for_time=t_step)},
            )
        self.assertEqual(res['email'], email)
        pw = 'NewStrongPassword123!'

        # Email change rejected without TOTP (does NOT burn email OTP!), succeeds with valid TOTP
        new_email = f'changed-{secrets.token_hex(4)}@example.com'
        self.created_emails.append(new_email)
        code = main_app.accounts.create_email_code(new_email, 'change-email', member_id=mid)
        with self.assertRaises(ValueError):
            main_app.accounts.update_profile(mid, tok, {'action': 'email', 'email': new_email, 'current_password': pw, 'code': code})
        t_step2 = t_step + 35
        with patch.object(accounts_mod.time, 'time', return_value=t_step2):
            res2 = main_app.accounts.update_profile(
                mid, tok,
                {'action': 'email', 'email': new_email, 'current_password': pw, 'code': code, 'totp_code': totp.totp_code(secret, for_time=t_step2)},
            )
        self.assertEqual(res2['email'], new_email)

        # Google unlink requires BOTH password and TOTP when password+TOTP exist
        with main_app.accounts.db() as db:
            db.execute(
                "INSERT INTO oauth_identities(provider,subject,member_id) VALUES(?,?,?)",
                ('google', 'gsub-' + secrets.token_hex(4), mid),
            )
        t_step3 = t_step2 + 35
        with patch.object(accounts_mod.time, 'time', return_value=t_step3):
            with self.assertRaises(ValueError):
                main_app.accounts.unlink_google(mid, password='', totp_code=totp.totp_code(secret, for_time=t_step3), current_token=tok)
            with self.assertRaises(ValueError):
                main_app.accounts.unlink_google(mid, password=pw, totp_code='', current_token=tok)
            main_app.accounts.unlink_google(mid, password=pw, totp_code=totp.totp_code(secret, for_time=t_step3), current_token=tok)

    # 3. Password reset tokens invalidated on email change, lockdown, ban, and status checked
    def test_password_reset_token_invalidation_and_email_binding(self):
        mid, email, pw = self._new_member('resetinv')
        tok_a = main_app.accounts.create_password_reset_token(email)
        self.assertIsNotNone(tok_a)
        self.assertEqual(main_app.accounts.verify_password_reset_token(tok_a)['email'], email)

        # Lockdown invalidates pending reset tokens
        main_app.accounts.security_lockdown(mid)
        with self.assertRaises(ValueError):
            main_app.accounts.verify_password_reset_token(tok_a)

        # Email change invalidates pending reset tokens issued for old email
        with main_app.accounts.db(invalidate_cache=False) as db:
            db.execute('UPDATE password_reset_tokens SET created=? WHERE LOWER(email)=LOWER(?)', (time.time() - 120, email))
        tok_b = main_app.accounts.create_password_reset_token(email)
        self.assertEqual(main_app.accounts.verify_password_reset_token(tok_b)['email'], email)
        new_email = f'resetnew-{secrets.token_hex(4)}@example.com'
        self.created_emails.append(new_email)
        code = main_app.accounts.create_email_code(new_email, 'change-email', member_id=mid)
        sess_tok = main_app.accounts.issue_session(mid, remember=False, ip='198.51.100.50')
        main_app.accounts.update_profile(mid, sess_tok, {'action': 'email', 'email': new_email, 'current_password': pw, 'code': code})
        with self.assertRaises(ValueError):
            main_app.accounts.verify_password_reset_token(tok_b)

        # Banning invalidates pending reset tokens
        with main_app.accounts.db(invalidate_cache=False) as db:
            db.execute('UPDATE password_reset_tokens SET created=? WHERE member_id=?', (time.time() - 120, mid))
        tok_c = main_app.accounts.create_password_reset_token(new_email)
        self.assertEqual(main_app.accounts.verify_password_reset_token(tok_c)['email'], new_email)
        main_app.accounts.manage(mid, 'ban', reason='abuse', duration_seconds=86400)
        with self.assertRaises(ValueError):
            main_app.accounts.verify_password_reset_token(tok_c)

    # 4. Concurrent 2FA brute-force race fixed via atomic attempt reservation
    def test_concurrent_2fa_verify_attempt_reservation_caps_at_five(self):
        mid, email, _ = self._new_member('race2fa')
        self._enable_totp(mid)
        jti, _exp = main_app.accounts.create_2fa_challenge(mid, email, False, ip='198.51.100.50', need_totp=True)

        def try_wrong(_i):
            try:
                return main_app.accounts.reserve_2fa_challenge_attempt(jti, mid)
            except ValueError:
                return None

        with concurrent.futures.ThreadPoolExecutor(max_workers=10) as pool:
            results = list(pool.map(try_wrong, range(10)))
        allowed = [r for r in results if r is not None]
        self.assertEqual(len(allowed), 5)
        with self.assertRaises(ValueError):
            main_app.accounts.reserve_2fa_challenge_attempt(jti, mid)

    # 5. Superseded OTP cannot resurface after a newer OTP is issued
    def test_superseded_otp_cannot_resurface(self):
        email = f'supotp-{secrets.token_hex(4)}@example.com'
        self.created_emails.append(email)
        c1 = main_app.accounts.create_email_code(email, 'register')
        with main_app.accounts.db(invalidate_cache=False) as db:
            db.execute("UPDATE email_codes SET created=? WHERE email=? AND purpose='register'", (time.time() - 90, email))
        c2 = main_app.accounts.create_email_code(email, 'register')
        with main_app.accounts.db(invalidate_cache=False) as db:
            cnt = db.execute("SELECT COUNT(*) FROM email_codes WHERE email=? AND purpose='register'", (email,)).fetchone()[0]
        self.assertEqual(cnt, 1)
        if c1 != c2:
            with self.assertRaises(ValueError):
                main_app.accounts.verify_email_code(email, c1, 'register')
        self.assertTrue(main_app.accounts.verify_email_code(email, c2, 'register'))

    # 6. created_ip is no longer irrevocable after user revokes trusted IPs
    def test_created_ip_revocation_requires_2fa_on_next_login(self):
        use_ip = self._next_ip()
        mid, _, _ = self._new_member('revip', ip=use_ip)
        self.assertTrue(main_app.accounts.is_ip_trusted(mid, use_ip))
        main_app.accounts.revoke_trusted_ip(mid, use_ip)
        self.assertFalse(main_app.accounts.is_ip_trusted(mid, use_ip))

    # 7. Email header-injection CR/LF control characters rejected in accounts + mailer
    def test_control_chars_rejected_in_email_and_mailer(self):
        with self.assertRaises(ValueError):
            accounts_mod.email_address('user@example.com\r\nBcc: evil@attacker.test')
        with self.assertRaises(ValueError):
            accounts_mod.email_address('user@example.com\n')
        ok, err = mailer.send_email('user@example.com\r\nBcc: evil@attacker.test', 'Subj', 'Body')
        self.assertFalse(ok)
        self.assertEqual(err, 'INVALID_RECIPIENT')

    # 8. OAuth delete-and-recreate preserves anti-abuse rate limits (4th create in 24h blocked!)
    def test_oauth_delete_preserves_rate_limit_buckets(self):
        sub = 'g-sub-' + secrets.token_hex(6)
        email = f'oauth-del-{secrets.token_hex(4)}@example.com'
        self.created_emails.append(email)
        used_ips = []
        try:
            for _ in range(3):
                use_ip = self._next_ip()
                used_ips.append(use_ip)
                tok = main_app.accounts.login_oauth(email, sub, 'OAuth User', ip=use_ip)
                user = main_app.accounts.authenticate(tok)
                self.assertIsNotNone(user)
                main_app.accounts.manage(user['id'], 'delete')
            use_ip4 = self._next_ip()
            used_ips.append(use_ip4)
            with self.assertRaises(ValueError):
                main_app.accounts.login_oauth(email, sub, 'OAuth User', ip=use_ip4)
        finally:
            main_app.accounts.clear_limit('oauth-create-sub', sub)
            main_app.accounts.clear_limit('oauth-create-email', email)
            for uip in used_ips:
                main_app.accounts.clear_limit('register', uip)

    # 9. parse_ban_duration & maintenance clamp reject inf/nan/overflow values cleanly
    def test_inf_and_nan_duration_parsing_safe(self):
        with self.assertRaises(ValueError):
            accounts_mod.parse_ban_duration({'duration_seconds': 'inf'})
        with self.assertRaises(ValueError):
            accounts_mod.parse_ban_duration({'duration_seconds': 'nan'})
        with self.assertRaises(ValueError):
            accounts_mod.parse_ban_duration({'duration_hours': 1e308})
        self.assertEqual(maintenance_mod._clamp_retry_after('nan'), maintenance_mod.DEFAULT_RETRY_AFTER)
        self.assertEqual(maintenance_mod._clamp_retry_after('inf'), maintenance_mod.DEFAULT_RETRY_AFTER)
        self.assertEqual(maintenance_mod._clamp_retry_after(float('inf')), maintenance_mod.DEFAULT_RETRY_AFTER)

    # 10. Stealth admin oracle parity (maintenance 503, cross-site CSRF 403, non-JSON POST 404)
    def test_stealth_admin_oracle_parity_and_cross_site_get_block(self):
        guest = main_app.app.test_client()
        r_adm_csrf = guest.post('/indir/api/admin/overview', headers={'Origin': 'https://evil.example'})
        r_non_csrf = guest.post('/indir/api/nonexistent-xyz', headers={'Origin': 'https://evil.example'})
        self.assertEqual(r_adm_csrf.status_code, 403)
        self.assertEqual(r_non_csrf.status_code, 403)

        r_adm_404 = guest.post('/indir/api/admin/overview', data='raw', content_type='text/plain')
        r_non_404 = guest.post('/indir/api/nonexistent-xyz', data='raw', content_type='text/plain')
        self.assertEqual(r_adm_404.status_code, 404)
        self.assertEqual(r_non_404.status_code, 404)
        self.assertEqual(r_adm_404.get_json(), r_non_404.get_json())

        maintenance_mod.write_state(main_app.DATA, enabled=True, message='Bakım')
        try:
            r_adm_m = guest.get('/indir/admin')
            r_non_m = guest.get('/indir/nonexistent-xyz')
            self.assertEqual(r_adm_m.status_code, 503)
            self.assertEqual(r_non_m.status_code, 503)
        finally:
            maintenance_mod.write_state(main_app.DATA, enabled=False)

        adm_id, _, _ = self._new_member('admget', is_admin=True)
        adm_tok = main_app.accounts.issue_session(adm_id, remember=False, ip='198.51.100.50')
        adm_cli = main_app.app.test_client()
        adm_cli.set_cookie(main_app.COOKIE, adm_tok, path='/')

        r_exp_xsite = adm_cli.get('/indir/api/account/export', headers={'Sec-Fetch-Site': 'cross-site'})
        self.assertEqual(r_exp_xsite.status_code, 403)
        r_adm_xsite = adm_cli.get('/indir/api/admin/overview', headers={'Sec-Fetch-Site': 'cross-site'})
        self.assertEqual(r_adm_xsite.status_code, 403)
        r_adm_same = adm_cli.get('/indir/api/admin/overview', headers={'Sec-Fetch-Site': 'same-origin'})
        self.assertEqual(r_adm_same.status_code, 200)

    # 11. Non-browser (extension/header) sessions blocked from /api/subscription/*
    def test_extension_session_blocked_from_subscription_endpoints(self):
        mid, _, _ = self._new_member('extsub')
        tok = main_app.accounts.issue_session(mid, remember=False, ip='198.51.100.50', client_type='extension')
        cli = main_app.app.test_client()
        r = cli.get('/indir/api/subscription', headers={'X-Linkten-Session': tok})
        self.assertEqual(r.status_code, 403)
        r_post = cli.post(
            '/indir/api/subscription/activate',
            json={},
            headers={'X-Linkten-Session': tok},
        )
        self.assertEqual(r_post.status_code, 403)

    # 12. Security overview strips internal admin actor IDs
    def test_security_overview_hides_admin_actor_id(self):
        mid, _, _ = self._new_member('secov')
        main_app.accounts.record_audit(mid, 'admin_grant_vip', detail='by=admin-secret-uuid-999; reason=test')
        ov = main_app.accounts.security_overview(mid)
        for ev in ov['audit']:
            self.assertNotIn('admin-secret-uuid-999', ev.get('detail', ''))
            self.assertNotIn('by=', ev.get('detail', ''))


class SecAudit2026PipelineAndInfraTests(unittest.TestCase):
    # 13. network_guard IPv6 site-local, port 0, backslash, curl_cffi pinning + primary_ip validation
    def test_network_guard_pinning_ipv6_sitelocal_and_port_zero(self):
        self.assertFalse(network_guard._is_public_ip(ipaddress.ip_address('fec0::1')))
        self.assertFalse(network_guard._is_public_ip(ipaddress.ip_address('64:ff9b::10.0.0.1')))
        with self.assertRaises(ValueError):
            network_guard.validate_destination('https://example.com:0/video')
        with self.assertRaises(ValueError):
            network_guard.validate_destination(r'https://example.com\evil/video')

        class FakeCurlOpt:
            RESOLVE = 10203
            PROXY = 10004

        observed_resolve = []

        class FakeSession:
            def __init__(self):
                self.proxies = {}
                self.curl_options = {}

            def request(self, method, url, **kwargs):
                if 'curl_options' in kwargs:
                    raise TypeError('Session.request() got an unexpected keyword argument curl_options')
                observed_resolve.append(list(self.curl_options.get(FakeCurlOpt.RESOLVE, [])))
                return types.SimpleNamespace(
                    status_code=200,
                    headers={},
                    url=url,
                    primary_ip='93.184.216.34',
                )

        wrapped = network_guard._build_guarded_curl_request(FakeSession.request, curl_opt_resolve=FakeCurlOpt.RESOLVE)
        sess = FakeSession()
        with patch.object(network_guard, 'validate_destination', return_value=['93.184.216.34']):
            resp = wrapped(sess, 'GET', 'https://example.com/path')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(observed_resolve, [['example.com:443:93.184.216.34']])
        self.assertNotIn(FakeCurlOpt.RESOLVE, sess.curl_options)

        class BadIpSession(FakeSession):
            def request(self, method, url, **kwargs):
                return types.SimpleNamespace(status_code=200, headers={}, url=url, primary_ip='127.0.0.1')

        wrapped_bad = network_guard._build_guarded_curl_request(BadIpSession.request, curl_opt_resolve=FakeCurlOpt.RESOLVE)
        with patch.object(network_guard, 'validate_destination', return_value=['93.184.216.34']):
            with self.assertRaises(ValueError):
                wrapped_bad(BadIpSession(), 'GET', 'https://example.com/path')

    # 14. extractor_worker disables FFmpegFD & ExternalFD
    def test_extractor_worker_blocks_external_and_ffmpeg_fd(self):
        if extractor_worker is None:
            self.skipTest('yt_dlp not installed in this runtime')
        class FakeFFmpegFD:
            def real_download(self, filename, info_dict):
                return True

        class FakeExternalFD:
            def real_download(self, filename, info_dict):
                return True

        fake_pkg = types.ModuleType('yt_dlp.downloader')
        fake_ext = types.ModuleType('yt_dlp.downloader.external')
        fake_ext.FFmpegFD = FakeFFmpegFD
        fake_ext.ExternalFD = FakeExternalFD
        fake_pkg.external = fake_ext
        prev_flag = extractor_worker._EXTERNAL_FD_GUARDED
        try:
            extractor_worker._EXTERNAL_FD_GUARDED = False
            with patch.dict('sys.modules', {
                'yt_dlp.downloader': fake_pkg,
                'yt_dlp.downloader.external': fake_ext,
            }):
                extractor_worker._install_external_fd_guard()
        finally:
            extractor_worker._EXTERNAL_FD_GUARDED = prev_flag
        with self.assertRaises(ValueError):
            FakeFFmpegFD().real_download('x.mp4', {})
        with self.assertRaises(ValueError):
            FakeExternalFD().real_download('x.mp4', {})

    # 15. Spotify HMAC signs all client-round-tripped track metadata (blocks cache poisoning)
    def test_spotify_track_hmac_blocks_metadata_tampering(self):
        track = {
            'url': 'https://open.spotify.com/track/4cOdK2wGLETKBW3PvgPWqT',
            'id': '4cOdK2wGLETKBW3PvgPWqT',
            'title': 'Never Gonna Give You Up',
            'artist': 'Rick Astley',
            'artists': ['Rick Astley'],
            'album': 'Whenever You Need Somebody',
            'duration': 213,
            'thumbnail': 'https://i.scdn.co/image/ab67616d0000b2735755e164993798e0c9ef7d7a',
        }
        secret = main_app.app.secret_key
        signed = job_routes._sign_search_track(track, secret)
        sanitized = job_routes._sanitize_search_track(signed, track['url'], 'Spotify', secret_key=secret)
        self.assertIsNotNone(sanitized)
        for field, evil_val in (
            ('artists', ['Rick Astley', 'Injected Artist']),
            ('album', 'Poisoned Album'),
            ('thumbnail', 'https://evil.example/track.jpg'),
        ):
            tampered = dict(signed, **{field: evil_val})
            self.assertIsNone(
                job_routes._sanitize_search_track(tampered, track['url'], 'Spotify', secret_key=secret),
                f'Tampered {field} accepted!',
            )

    # 16. Vimeo & SoundCloud private tokens included in video_key + public meta-cache guard present
    def test_private_tokens_isolated_in_video_key_and_meta_cache(self):
        self.assertNotEqual(
            url_rules.video_key('https://vimeo.com/123456789?h=secretA', 'Vimeo'),
            url_rules.video_key('https://vimeo.com/123456789?h=secretB', 'Vimeo'),
        )
        self.assertNotEqual(
            url_rules.video_key('https://soundcloud.com/artist/track?secret_token=s-aaa', 'SoundCloud'),
            url_rules.video_key('https://soundcloud.com/artist/track?secret_token=s-bbb', 'SoundCloud'),
        )
        mp_src = (ROOT / 'linkten' / 'media_pipeline.py').read_text(encoding='utf-8')
        self.assertIn('def _is_public_cacheable_url(', mp_src)
        self.assertIn("'secret_token'", mp_src)

    # 17. Avatar FFmpeg demuxer pinned, -max_pixels set, and child env scrubbed of secrets
    def test_avatar_ffmpeg_hardening_and_sanitized_env(self):
        with patch.dict(os.environ, {'SESSION_SECRET': 'topsecret', 'SMTP_PASS': 'pw', 'CUSTOM_TOKEN': 'tok', 'PATH': '/usr/bin'}):
            clean = process_runner.sanitized_child_env()
            self.assertNotIn('SESSION_SECRET', clean)
            self.assertNotIn('SMTP_PASS', clean)
            self.assertNotIn('CUSTOM_TOKEN', clean)
            self.assertIn('PATH', clean)

        captured_cmds = []
        captured_envs = []

        def fake_run(cmd, **kwargs):
            captured_cmds.append(list(cmd))
            captured_envs.append(kwargs.get('env'))
            if 'ffprobe' in str(cmd[0]):
                return MagicMock(returncode=0, stdout='256x256\n')
            Path(cmd[-1]).write_bytes(b'RIFF\x00\x00\x00\x00WEBP' + b'0' * 16)
            return MagicMock(returncode=0, stderr=b'')

        with patch.dict(os.environ, {'SESSION_SECRET': 'leak-me-not', 'SMTP_PASS': 'pw'}), \
             patch('linkten.avatar_media._resolve_tool', side_effect=lambda name, **kw: f'/usr/bin/{name}'), \
             patch('linkten.avatar_media.subprocess.run', side_effect=fake_run):
            out = avatar_media._encode_with_ffmpeg(b'\x89PNG\r\n\x1a\n' + b'0' * 32, 'png')
        self.assertTrue(out.startswith(b'RIFF'))
        ff_cmd = captured_cmds[-1]
        self.assertIn('-f', ff_cmd)
        self.assertEqual(ff_cmd[ff_cmd.index('-f') + 1], 'png_pipe')
        self.assertIn('-max_pixels', ff_cmd)
        self.assertIn('-max_streams', ff_cmd)
        for env in captured_envs:
            self.assertIsNotNone(env)
            self.assertNotIn('SESSION_SECRET', env)
            self.assertNotIn('SMTP_PASS', env)

    # 18. Cover download endpoint blocks arbitrary non-CDN hosts before any network call
    def test_cover_endpoint_blocks_arbitrary_hosts(self):
        mid = main_app.accounts.create(f'cov-{secrets.token_hex(4)}@example.com', 'StrongPassword123!', approved=True, ip='198.51.100.241')
        try:
            tok = main_app.accounts.issue_session(mid, remember=False, ip='198.51.100.241')
            jid = secrets.token_hex(16)
            with main_app.lock:
                main_app.jobs[jid] = {
                    'id': jid,
                    'owner': 'member:' + mid,
                    'status': 'complete',
                    'thumbnail': 'https://attacker.example.com/slow-tarpit.jpg',
                    'title': 'Test',
                    'updated': time.time(),
                }
            cli = main_app.app.test_client()
            cli.set_cookie(main_app.COOKIE, tok, path='/')
            with patch.object(job_routes, '_safe_cover_urlopen', side_effect=AssertionError('must not fetch disallowed host')):
                r = cli.get(f'/indir/api/jobs/{jid}/cover')
            self.assertEqual(r.status_code, 404)
        finally:
            with main_app.lock:
                main_app.jobs.pop(jid, None)
            if main_app.accounts.exists(mid):
                main_app.accounts.manage(mid, 'delete')

    # 19. OCI complete_remote_upload rejects bad HEAD metadata + revokes reused-job PAR
    def test_oci_head_validation_and_reused_par_revocation(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = job_state.JobState(Path(tmp) / 'oci.sqlite3')
            try:
                mgr = oci_downloads.OciDownloads(state, 'b', 2048, main_app.app.logger)
                deleted = []
                mgr._delete = lambda action, target, *_ok: deleted.append((action, target))
                mgr._report = lambda *_a: None

                mgr._call = lambda op, **kw: (
                    {'size': 99999999, 'content_type': 'text/html', 'content_disposition': 'inline'}
                    if op == 'head_object' else {}
                )
                ok_bad = mgr.complete_remote_upload('j-bad', 'obj-bad', 'par-w1', 100, time.time() + 60)
                self.assertFalse(ok_bad)
                self.assertIn(('delete_link', 'par-w1'), deleted)
                self.assertIn(('delete_object', 'obj-bad'), deleted)

                deleted.clear()
                mgr._call = lambda op, **kw: (
                    {'size': 512, 'content_type': 'video/mp4', 'content_disposition': 'attachment; filename="ok.mp4"'}
                    if op == 'head_object' else {}
                )
                self.assertTrue(mgr.complete_remote_upload('j-src', 'obj-ok', 'par-w2', 512, time.time() + 60))
                with state.db() as db:
                    db.execute(
                        "UPDATE oci_downloads SET par_id=?, access_uri=? WHERE job_id=?",
                        ('par-read-src', 'https://oci.example/p/x', 'j-src'),
                    )
                    db.execute(
                        "INSERT OR REPLACE INTO oci_job_refs (job_id, source_job_id) VALUES (?,?)",
                        ('j-clone', 'j-src'),
                    )
                mgr.revoke_read_par('j-clone')
                self.assertIn(('delete_link', 'par-read-src'), deleted)
            finally:
                if state._conn:
                    state._conn.close()

    # 20. profile_view base_href rejects protocol-relative URLs
    def test_profile_view_base_href_rejects_protocol_relative(self):
        html = profile_view.render_not_found(base_href='//evil.example/', lang='tr')
        self.assertIn('href="/"', html)
        self.assertNotIn('evil.example', html)

    # 21. photo_extract disables recursive resolve=0
    def test_photo_extract_uses_resolve_zero(self):
        seen_resolve = []

        class SpyDataJob:
            def __init__(self, url, file=None, resolve=1):
                seen_resolve.append(resolve)
                self.data = [(3, 'https://cdn.example.com/1.jpg', {'extension': 'jpg', 'type': 'image', 'title': 'Ok'})]
                self.status = 0
                self.exception = None

            def run(self):
                pass

        fake_gdl = MagicMock()
        fake_gdl.config = MagicMock()
        fake_gdl.job = MagicMock(DataJob=SpyDataJob)
        with patch.object(photo_extract, '_ensure_network_guard'), \
             patch.dict('sys.modules', {'gallery_dl': fake_gdl}):
            res = photo_extract.extract('https://www.instagram.com/p/abc/')
        self.assertEqual(seen_resolve, [0])
        self.assertTrue(isinstance(res, dict) and any(isinstance(v, list) and len(v) == 1 for v in res.values()))

    # 22. Remote worker, ops scripts, SW & settings hardening contracts
    def test_remote_worker_ops_sw_and_settings_hardening_contracts(self):
        rw_src = (ROOT / 'linkten' / 'remote_worker.py').read_text(encoding='utf-8')
        self.assertIn("os.environ.get('YOUTUBE_PROXY', 'socks5h://127.0.0.1:40000')", rw_src)
        self.assertIn('AKIS_WORKER_ALLOW_NONLOCAL', rw_src)
        self.assertIn('_wait_sem = threading.BoundedSemaphore(16)', rw_src)
        restore_src = (ROOT / 'ops' / 'akis-restore').read_text(encoding='utf-8')
        self.assertIn('umask 077', restore_src)
        self.assertIn('mktemp -d', restore_src)
        self.assertIn('STAGE_ROOT=/opt/backups/akis', restore_src)
        sync_src = (ROOT / 'ops' / 'sync_worker.py').read_text(encoding='utf-8')
        self.assertIn('StrictHostKeyChecking=yes', sync_src)
        self.assertIn('IdentitiesOnly=yes', sync_src)
        self.assertIn('umask 077 && tmp=$(mktemp', sync_src)
        sw_src = (ROOT / 'static' / 'sw.js').read_text(encoding='utf-8')
        self.assertIn("credentials: 'omit'", sw_src)
        self.assertIn('MAX_CACHE_ENTRIES', sw_src)
        settings_src = (ROOT / 'static' / 'settings.js').read_text(encoding='utf-8')
        self.assertIn('^api\\/profile\\/cover\\?v=\\d+$', settings_src)


if __name__ == '__main__':
    unittest.main()

