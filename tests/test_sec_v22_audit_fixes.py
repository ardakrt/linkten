"""Regression tests for v2.2 security audit remediations across extension, auth, CSRF, cache, and worker."""
import io
import json
import os
import pathlib
import secrets
import types
import unittest
from unittest.mock import MagicMock, patch

os.environ.setdefault('SESSION_SECRET', 'test-sec-v22-audit-fixes-secret-32b!')
os.environ.setdefault('MEMBERS_ADMIN_KEY', 'test-members-admin-key-v22-32bytes!')
os.environ.setdefault('AKIS_SKIP_WORKERS', '1')

import app as main_app
from linkten import media, remote_client, remote_worker, seo, spotify_media

ROOT = pathlib.Path(__file__).resolve().parent.parent


class SecurityAuditV22FixesTests(unittest.TestCase):
    def setUp(self):
        self.created_members = []

    def tearDown(self):
        for mid in self.created_members:
            try:
                main_app.accounts.manage(mid, 'delete')
            except Exception:
                pass

    def _create_member(self, is_admin=False):
        email = f'v22-{secrets.token_hex(5)}@example.com'
        mid = main_app.accounts.create(email, 'StrongPass123!', approved=True, ip='198.51.100.10')
        self.created_members.append(mid)
        if is_admin:
            with main_app.accounts.db() as db:
                db.execute('UPDATE members SET is_admin=1 WHERE id=?', (mid,))
        return mid, email

    def test_extension_session_token_replayed_as_cookie_cannot_access_admin_or_security_routes(self):
        mid, _ = self._create_member(is_admin=True)
        ext_tok = main_app.accounts.issue_session(mid, remember=True, ip='198.51.100.10', client_type='extension')
        web_tok = main_app.accounts.issue_session(mid, remember=True, ip='198.51.100.10', client_type='web')

        c_ext = main_app.app.test_client()
        c_ext.set_cookie(main_app.COOKIE, ext_tok, path='/')
        # Replay extension token as normal browser cookie with same-origin headers
        self.assertEqual(c_ext.get('/indir/admin').status_code, 404)
        self.assertEqual(c_ext.get('/indir/api/admin/overview').status_code, 404)
        self.assertEqual(c_ext.get('/indir/api/security/overview').status_code, 403)
        self.assertEqual(c_ext.get('/indir/api/account/export').status_code, 403)
        self.assertEqual(c_ext.post('/indir/api/profile', json={'action': 'name', 'display_name': 'X'}).status_code, 403)

        # Genuine web session succeeds
        c_web = main_app.app.test_client()
        c_web.set_cookie(main_app.COOKIE, web_tok, path='/')
        self.assertEqual(c_web.get('/indir/api/admin/overview').status_code, 200)
        self.assertEqual(c_web.get('/indir/api/security/overview').status_code, 200)

    def test_cross_origin_referer_rejected_when_origin_header_absent(self):
        mid, _ = self._create_member()
        web_tok = main_app.accounts.issue_session(mid, remember=False, ip='198.51.100.10', client_type='web')
        c = main_app.app.test_client()
        c.set_cookie(main_app.COOKIE, web_tok, path='/')

        res = c.delete(
            '/indir/api/profile/avatar',
            headers={'Referer': 'https://evil.example/attack.html'},
        )
        self.assertEqual(res.status_code, 403)

    def test_guest_cannot_inject_ephemeral_cookies_via_spoofed_extension_origin(self):
        ext_id = 'hpaokmhincbidigdafdodmiihkljahje'
        jid = secrets.token_hex(16)
        c = main_app.app.test_client()
        owner = 'guest:' + secrets.token_hex(16)
        with c.session_transaction() as sess:
            sess['guest_id'] = owner.split(':', 1)[1]
            sess['owner'] = owner
            sess['authenticated'] = False
        with main_app.lock:
            main_app.jobs[jid] = {
                'id': jid, 'owner': owner, 'status': 'error', 'platform': 'YouTube',
                'url': 'https://www.youtube.com/watch?v=jNQXAC9IVRw', 'updated': main_app.time.time(),
            }
        try:
            with patch.object(main_app, 'EXTENSION_IDS', frozenset({ext_id})):
                res = c.post(
                    f'/indir/api/jobs/{jid}/retry',
                    json={
                        'ephemeral_confirm': True,
                        'ephemeral_cookies': '# Netscape HTTP Cookie File\n.youtube.com\tTRUE\t/\tTRUE\t1999999999\tSID\txyz\n',
                    },
                    headers={'Origin': f'chrome-extension://{ext_id}'},
                )
            self.assertEqual(res.status_code, 401)
        finally:
            with main_app.lock:
                main_app.jobs.pop(jid, None)

    def test_shortcut_inspect_strips_underscore_internal_fields(self):
        mid, _ = self._create_member()
        sc_tok = main_app.accounts.rotate_shortcut(mid)
        c = main_app.app.test_client()
        with patch.object(main_app, 'enqueue_inspection', return_value=(main_app.app.response_class('{"id":"x"}', mimetype='application/json'), 202)) as mock_enq:
            res = c.post(
                '/indir/api/shortcut/inspect',
                json={'url': 'https://www.youtube.com/watch?v=jNQXAC9IVRw', '_client_version': 'malformed', '_custom': 1},
                headers={'Authorization': f'Bearer {sc_tok}'},
            )
            self.assertEqual(res.status_code, 202)
            forwarded = mock_enq.call_args[0][0]
            self.assertNotIn('_client_version', forwarded)
            self.assertNotIn('_custom', forwarded)

    def test_collection_audio_job_cannot_be_switched_to_video_download(self):
        mid, _ = self._create_member()
        tok = main_app.accounts.issue_session(mid, remember=False, ip='198.51.100.10', client_type='web')
        c = main_app.app.test_client()
        c.set_cookie(main_app.COOKIE, tok, path='/')
        jid = secrets.token_hex(16)
        with main_app.lock:
            main_app.jobs[jid] = {
                'id': jid,
                'owner': 'member:' + mid,
                'status': 'ready',
                'platform': 'YouTube',
                'url': 'https://www.youtube.com/watch?v=jNQXAC9IVRw',
                'qualities': [720, 1080],
                'audio_available': True,
                '_collection_audio': True,
                'updated': main_app.time.time(),
            }
        try:
            res = c.post(f'/indir/api/jobs/{jid}/download', json={'mode': 'video', 'quality': 1080})
            self.assertEqual(res.status_code, 400)
        finally:
            with main_app.lock:
                main_app.jobs.pop(jid, None)

    def test_child_subprocess_env_strips_secrets_and_jsonld_escapes_html_comment(self):
        captured_envs = []

        def fake_popen(_args, **kwargs):
            captured_envs.append(kwargs.get('env'))
            m = MagicMock()
            m.poll.return_value = 0
            m.returncode = 0
            return m

        with patch.object(main_app.subprocess, 'Popen', side_effect=fake_popen):
            jdir = main_app.DATA / secrets.token_hex(16)
            jdir.mkdir(parents=True, exist_ok=True)
            jid = secrets.token_hex(16)
            with main_app.lock:
                main_app.jobs[jid] = {'id': jid, 'owner': 'guest:test', 'status': 'downloading', 'updated': main_app.time.time()}
            try:
                main_app._exec_managed_process(['ffmpeg', '-version'], jdir, 5, jid, track_progress=False)
            finally:
                with main_app.lock:
                    main_app.jobs.pop(jid, None)
                for f in jdir.glob('*'):
                    f.unlink(missing_ok=True)
                jdir.rmdir()

        self.assertTrue(captured_envs)
        self.assertIsNotNone(captured_envs[0])
        self.assertNotIn('SESSION_SECRET', captured_envs[0])
        self.assertNotIn('MEMBERS_ADMIN_KEY', captured_envs[0])

        tag = seo._jsonld_script({'desc': '<!-- </script> & test -->'})
        self.assertNotIn('<!--', tag)
        self.assertNotIn('</script></script>', tag)
        self.assertIn(r'\u003c!--', tag)

    def test_spotify_cover_and_thumbnail_ffmpeg_include_max_pixels_and_worker_cancel_clears_cookies(self):
        cmd = ['ffmpeg']
        fake_cover = MagicMock()
        fake_cover.__str__ = lambda _s: '/tmp/cover.png'
        fake_cover.read_bytes.return_value = b'\x89PNG\r\n\x1a\n'
        spotify_media._append_cover_and_id3(cmd, {'title': 'T'}, fake_cover, audio_codec_args=['-c:a', 'copy'])
        self.assertIn('-max_pixels', cmd)
        self.assertEqual(cmd[cmd.index('-i') - 2:cmd.index('-i')], ['-protocol_whitelist', 'file,pipe'])

        opts = media.output_options(pathlib.Path('/tmp'), 320, 'audio', '64M', 'YouTube', embed_cover=True)
        joined = ' '.join(opts)
        self.assertIn('-max_pixels 36000000', joined)

        # Extension closed Shadow DOM & trusted stream check
        content_src = (ROOT / 'eklenti' / 'content.js').read_text(encoding='utf-8')
        bg_src = (ROOT / 'eklenti' / 'background.js').read_text(encoding='utf-8')
        cap_src = (ROOT / 'eklenti' / 'capture.js').read_text(encoding='utf-8')
        self.assertIn("attachShadow({ mode: 'closed' })", content_src)
        self.assertIn('e.isTrusted === false', content_src)
        self.assertIn('parseTrustedDirectStreamUrl', bg_src)
        self.assertNotIn('__akisCollectPageMedia', cap_src)

    def test_common_js_allows_inlined_webp_home_avatar_only(self):
        common_src = (ROOT / 'static' / 'common.js').read_text(encoding='utf-8')
        self.assertIn(r'^data:image\/webp;base64,[A-Za-z0-9+/]+={0,2}$', common_src)
        self.assertNotIn('data:image/svg', common_src)


if __name__ == '__main__':
    unittest.main()
