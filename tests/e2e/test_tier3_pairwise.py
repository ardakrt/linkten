"""Tier 3 E2E Tests: Pairwise Combinatorial Feature Interaction Coverage (>=11 combinations)."""

from __future__ import annotations

import io
import time
import unittest
from urllib.parse import quote
import zipfile

from tests.e2e.harness import (
    BrowserSession,
    E2EServer,
    make_b64_oauth_token,
)

TEST_EXT_ID = 'd' * 32


class TestTier3PairwiseCombinations(unittest.TestCase):
    """11+ cross-feature pairwise combinations across auth, media pipeline, SSE, PWA, share links, and clients."""

    @classmethod
    def setUpClass(cls):
        cls.server = E2EServer(extension_ids=TEST_EXT_ID).start()
        cls.client = cls.server.client()
        assert cls.client.login_google(credential='valid-t3main').status == 200
        assert cls.client.get('/indir/api/session').json()['is_vip'] is False

    @classmethod
    def tearDownClass(cls):
        cls.server.stop()

    def setUp(self):
        self.client.post('/indir/api/queue/clear', {'include_ready': True})

    def test_t3_01_auth_trim_chapters_subtitles_sponsorblock_sse_ordinary_member(self):
        jid, ready = self.client.inspect_and_wait('https://www.youtube.com/watch?v=PAIRWISE001')
        self.assertGreaterEqual(len(ready.get('chapters') or []), 1)
        self.assertGreaterEqual(len(ready.get('subtitles') or []), 1)

        with self.client.open_sse('/indir/api/jobs/stream') as stream:
            self.assertEqual(stream.status, 200)
            dl = self.client.post(f'/indir/api/jobs/{jid}/download', {
                'mode': 'video',
                'quality': 720,
                'clip_start': 5.0,
                'clip_end': 35.0,
                'subtitle_lang': 'en',
                'subtitle_mode': 'embed',
                'sponsorblock': True,
            })
            self.assertEqual(dl.status, 202, dl.text)
            done = self.client.wait_for_job(jid, statuses=('complete', 'error'))
            self.assertEqual(done['status'], 'complete')
            self.assertEqual(self.client.get(f'/indir/api/jobs/{jid}/file').status, 200)

    def test_t3_02_advanced_audio_flac_loudnorm_cover_plus_soundcloud_and_sse(self):
        before = len(self.server.read_commands())
        jid, ready = self.client.inspect_and_wait('https://soundcloud.com/artist/sample-track')
        self.assertEqual(ready.get('platform'), 'SoundCloud')

        with self.client.open_sse('/indir/api/jobs/stream') as stream:
            self.assertEqual(stream.status, 200)
            dl = self.client.post(f'/indir/api/jobs/{jid}/download', {
                'mode': 'audio',
                'quality': 'lossless',
                'audio_format': 'flac',
                'loudnorm': True,
                'embed_cover': True,
            })
            self.assertEqual(dl.status, 202, dl.text)
            done = self.client.wait_for_job(jid, statuses=('complete', 'error'))
            self.assertEqual(done['status'], 'complete')
            f = self.client.get(f'/indir/api/jobs/{jid}/file')
            self.assertEqual(f.status, 200)
            self.assertIn('.flac', f.header('Content-Disposition', '').lower())
            flat = ' '.join(' '.join(cmd['args']) for cmd in self.server.read_commands()[before:])
            self.assertIn('loudnorm', flat)

    def test_t3_03_share_link_plus_trim_plus_srt_subtitles_and_revoke(self):
        jid, _ = self.client.inspect_and_wait('https://www.youtube.com/watch?v=PAIRWISE003')
        dl = self.client.post(f'/indir/api/jobs/{jid}/download', {
            'mode': 'video',
            'quality': 720,
            'clip_start': 10,
            'clip_end': 40,
            'subtitle_lang': 'tr',
            'subtitle_mode': 'srt',
        })
        self.assertEqual(dl.status, 202, dl.text)
        done = self.client.wait_for_job(jid, statuses=('complete', 'error'))
        self.assertEqual(done['status'], 'complete')
        self.assertEqual(self.client.get(f'/indir/api/jobs/{jid}/subtitles').status, 200)

        sh = self.client.post(f'/indir/api/jobs/{jid}/share', {})
        self.assertIn(sh.status, (200, 201), sh.text)
        token = sh.json()['token']

        anon = self.server.client()
        self.assertEqual(anon.get(f'/indir/s/{token}').status, 200)
        self.assertEqual(anon.get(f'/indir/s/{token}/file').status, 200)

        self.assertIn(self.client.delete(f'/indir/api/shares/{token}').status, (200, 204))
        self.assertIn(anon.get(f'/indir/s/{token}/file').status, (404, 410))

    def test_t3_04_batch_queue_retry_failed_mixed_platforms_and_zip(self):
        b = self.client.post('/indir/api/batch', {
            'mode': 'video',
            'quality': 360,
            'urls': [
                'https://www.reddit.com/r/videos/comments/abc123/sample/',
                'https://vimeo.com/123456789',
                'https://www.youtube.com/watch?v=FAIL_ONCE_3',
            ],
        })
        self.assertEqual(b.status, 202, b.text)
        ids = [it['id'] for it in b.json()['items']]
        for jid in ids:
            self.client.wait_for_job(jid, statuses=('complete', 'error'))

        ret = self.client.post('/indir/api/queue/retry-failed', {})
        self.assertEqual(ret.status, 202, ret.text)
        for jid in ids:
            done = self.client.wait_for_job(jid, statuses=('complete', 'error'))
            self.assertEqual(done['status'], 'complete', f'Job {jid} did not recover: {done}')

        qzip = self.client.get('/indir/api/queue/archive?ids=' + ','.join(ids))
        self.assertEqual(qzip.status, 200)
        with zipfile.ZipFile(io.BytesIO(qzip.body)) as zf:
            self.assertEqual(len(zf.namelist()), 3)

    def test_t3_05_pwa_share_target_plus_bluesky_plus_light_theme_mobile(self):
        with BrowserSession(self.server, viewport={'width': 390, 'height': 844}) as br:
            br.transfer_cookies_from(self.client)
            bsky = quote('https://bsky.app/profile/user.bsky.social/post/3kabcdef', safe='')
            br.goto(f'/?url={bsky}', wait_until='load')
            br.page.wait_for_selector('#url')
            br.page.click('[data-theme-toggle]')
            br.page.wait_for_function("() => document.documentElement.dataset.theme === 'light'", timeout=3000)
            self.assertEqual(br.page.input_value('#url'), 'https://bsky.app/profile/user.bsky.social/post/3kabcdef')
            overflow = br.page.evaluate('document.documentElement.scrollWidth <= window.innerWidth')
            self.assertTrue(overflow, 'Mobile 390x844 layout must not overflow horizontally')

    def test_t3_06_pwa_offline_page_and_api_privacy_boundary(self):
        with BrowserSession(self.server) as br:
            br.transfer_cookies_from(self.client)
            br.goto('/')
            br.page.wait_for_selector('#url')
            off = self.client.get('/indir/offline')
            self.assertEqual(off.status, 200)
            self.assertEqual(self.client.get('/indir/api/history').header('Cache-Control'), 'no-store')

    def test_t3_07_reuse_key_isolation_across_trim_sponsorblock_and_subtitles(self):
        url = 'https://www.youtube.com/watch?v=PAIRWISE007'
        j_raw = self.client.post('/indir/api/inspect', {'url': url, 'mode': 'video', 'quality': 720}).json()['id']
        self.client.wait_for_job(j_raw, statuses=('complete', 'error'))

        j_trim = self.client.post('/indir/api/inspect', {'url': url, 'mode': 'video', 'quality': 720, 'clip_start': 5, 'clip_end': 20})
        self.assertEqual(j_trim.status, 202, j_trim.text)
        j_sb = self.client.post('/indir/api/inspect', {'url': url, 'mode': 'video', 'quality': 720, 'sponsorblock': True})
        self.assertEqual(j_sb.status, 202, j_sb.text)
        j_sub = self.client.post('/indir/api/inspect', {'url': url, 'mode': 'video', 'quality': 720, 'subtitle_mode': 'embed', 'subtitle_lang': 'en'})
        self.assertEqual(j_sub.status, 202, j_sub.text)

        distinct = {j_raw, j_trim.json()['id'], j_sb.json()['id'], j_sub.json()['id']}
        self.assertEqual(len(distinct), 4, 'Power-feature variants must produce 4 isolated job IDs')

    def test_t3_08_oauth_login_preferences_share_and_kvkk_self_delete(self):
        with E2EServer() as srv:
            c = srv.client()
            tok = make_b64_oauth_token({
                'aud': srv.google_client_id,
                'sub': 'sub-t3-kvkk',
                'email': 't3_kvkk@example.com',
                'email_verified': 'true',
            })
            self.assertEqual(c.login_google(access_token=tok).status, 200)
            jid, _ = c.inspect_and_wait('https://youtu.be/jNQXAC9IVRw', mode='video', quality=360, wait_statuses=('complete', 'error'))
            sh = c.post(f'/indir/api/jobs/{jid}/share', {})
            self.assertIn(sh.status, (200, 201), sh.text)
            share_tok = sh.json()['token']

            del_r = c.post('/indir/api/account/delete', {'confirm': 'SIL', 'access_token': tok})
            self.assertEqual(del_r.status, 200, del_r.text)
            self.assertEqual(c.get('/indir/api/profile').status, 401)
            self.assertIn(srv.client().get(f'/indir/s/{share_tok}/file').status, (404, 410))

    def test_t3_09_multi_video_index_2_custom_filename_and_history_reprepare(self):
        jid, _ = self.client.inspect_and_wait('https://x.com/user/status/77777777?tag=MULTI_X')
        dl = self.client.post(f'/indir/api/jobs/{jid}/download', {
            'mode': 'video',
            'quality': 720,
            'video_index': 2,
            'download_name': 'CustomClipTwo',
        })
        self.assertEqual(dl.status, 202, dl.text)
        done = self.client.wait_for_job(jid, statuses=('complete', 'error'))
        self.assertEqual(done['status'], 'complete')
        f = self.client.get(f'/indir/api/jobs/{jid}/file')
        self.assertEqual(f.status, 200)
        self.assertIn('CustomClipTwo', f.header('Content-Disposition', ''))

        hist = self.client.get('/indir/api/history?kind=video').json()['items']
        self.assertTrue(any(it.get('job_id') == jid for it in hist))
        prep = self.client.post(f'/indir/api/history/{jid}/prepare', {})
        self.assertEqual(prep.status, 202, prep.text)

    def test_t3_10_extension_allowlisted_origin_video_auth_and_image_archive(self):
        ext_headers = {'Origin': f'chrome-extension://{TEST_EXT_ID}'}
        r = self.client.login_google(credential='valid-t3main', headers=ext_headers)
        self.assertEqual(r.status, 200)
        tok = r.json().get('session_token')
        self.assertTrue(tok)

        ext = self.server.client()
        auth_hdrs = {**ext_headers, 'X-Linkten-Session': tok}
        ins = ext.post('/indir/api/inspect', {'url': 'https://www.instagram.com/p/C9EXTIMG/?tag=PHOTO', 'include_photos': True}, headers=auth_hdrs)
        self.assertEqual(ins.status, 202, ins.text)
        jid = ins.json()['id']
        deadline = time.monotonic() + 10
        job = {}
        while time.monotonic() < deadline:
            jr = ext.get(f'/indir/api/jobs/{jid}', headers=auth_hdrs)
            job = jr.json()
            if job.get('status') in ('complete', 'error'):
                break
            time.sleep(0.08)
        self.assertEqual(job.get('status'), 'complete')
        self.assertEqual(job.get('media_type'), 'image')
        arch = ext.get(f'/indir/api/jobs/{jid}/archive', headers=auth_hdrs)
        self.assertEqual(arch.status, 200)

    def test_t3_11_desktop_auth_page_validates_loopback_port_and_state(self):
        with BrowserSession(self.server) as br:
            br.goto('/desktop-auth?port=54321&state=' + ('A' * 24))
            br.page.wait_for_selector('#desktopGoogleBtn')
            status_txt = br.page.locator('#desktopAuthStatus').inner_text()
            self.assertNotIn('Geçersiz', status_txt)
            br.goto('/desktop-auth?port=80&state=' + ('A' * 24))
            br.page.wait_for_selector('#desktopAuthStatus')
            bad_txt = br.page.locator('#desktopAuthStatus').inner_text()
            self.assertTrue(len(bad_txt.strip()) > 0)


if __name__ == '__main__':
    unittest.main()
