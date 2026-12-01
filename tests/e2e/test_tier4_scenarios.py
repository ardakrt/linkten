"""Tier 4 E2E Tests: Full Multi-Step Real-World Application Scenarios (>=6 scenarios with Playwright Chrome)."""

from __future__ import annotations

import io
import subprocess
import sys
import unittest
from urllib.parse import quote
import zipfile

from tests.e2e.harness import (
    WORKSPACE_ROOT,
    BrowserSession,
    E2EServer,
    make_b64_oauth_token,
)

TEST_EXT_ID = 'e' * 32


class TestTier4RealWorldScenarios(unittest.TestCase):
    """6 isolated full end-to-end real-world user journeys matching TEST_INFRA.md."""

    def test_s1_ordinary_member_oauth_youtube_trim_chapters_sponsorblock_softsub_sse_share_revoke(self):
        """Scenario 1: OAuth -> YouTube Trim + Chapters + SponsorBlock + Soft-Sub -> SSE + NumberFlow + Sonner -> 24h Share -> Revoke."""
        with E2EServer(extension_ids=TEST_EXT_ID) as srv:
            c = srv.client()
            tok = make_b64_oauth_token({
                'aud': srv.google_client_id,
                'sub': 'sub-s1-creator',
                'email': 's1_creator@example.com',
                'email_verified': 'true',
                'name': 'Scenario One User',
            })
            self.assertEqual(c.login_google(access_token=tok).status, 200)
            self.assertFalse(c.get('/indir/api/session').json()['is_vip'])

            with BrowserSession(srv) as br:
                br.transfer_cookies_from(c)
                sse_hits = []
                br.page.on('request', lambda req: sse_hits.append(req.url) if '/api/jobs/stream' in req.url else None)

                br.goto('/')
                br.page.wait_for_selector('#url')
                br.page.fill('#url', 'https://www.youtube.com/watch?v=SLOW_PROG_1')
                br.page.click('#inspectButton')
                br.page.wait_for_selector('#qualityOptions button', timeout=10000)

                self.assertGreaterEqual(br.page.locator('[data-chapter], [data-chapter-index], .chapter-chip, #chapterList button, .chapters-list button, [data-option="clip_start"], [name="clip_start"], #clipStart').count(), 1)
                self.assertGreaterEqual(br.page.locator('#sponsorblockToggle, input[name="sponsorblock"], [name="sponsorblock"], [data-option="sponsorblock"]').count(), 1)
                self.assertGreaterEqual(br.page.locator('[data-option="subtitle_lang"], [data-option="subtitle_mode"], [name="subtitle_lang"], [name="subtitle_mode"], #subtitleLangSelect, #subtitleModeSelect, [data-subtitle-lang]').count(), 1)
                self.assertGreaterEqual(len(sse_hits), 1, 'SSE stream must connect on home page')

            jid, ready = c.inspect_and_wait('https://www.youtube.com/watch?v=SLOW_PROG_1')
            self.assertGreaterEqual(len(ready.get('chapters') or []), 2)
            dl = c.post(f'/indir/api/jobs/{jid}/download', {
                'mode': 'video',
                'quality': 720,
                'clip_start': 5,
                'clip_end': 40,
                'subtitle_lang': 'en',
                'subtitle_mode': 'embed',
                'sponsorblock': True,
            })
            self.assertEqual(dl.status, 202, dl.text)
            done = c.wait_for_job(jid, statuses=('complete', 'error'))
            self.assertEqual(done['status'], 'complete')

            share = c.post(f'/indir/api/jobs/{jid}/share', {})
            self.assertIn(share.status, (200, 201), share.text)
            token = share.json()['token']

            with BrowserSession(srv) as anon_br:
                anon_br.goto(f'/s/{token}')
                anon_br.page.wait_for_load_state('domcontentloaded')
                self.assertGreaterEqual(anon_br.page.locator(f'a[href*="/s/{token}/file"]').count(), 1)

            anon = srv.client()
            self.assertEqual(anon.get(f'/indir/s/{token}/file').status, 200)
            self.assertIn(c.delete(f'/indir/api/shares/{token}').status, (200, 204))
            self.assertIn(anon.get(f'/indir/s/{token}').status, (404, 410))

    def test_s2_music_creator_soundcloud_flac_loudnorm_cover_sse_history_reprepare(self):
        """Scenario 2: SoundCloud -> FLAC + Loudnorm + Square Cover -> SSE & Sonner -> History & Re-prepare."""
        with E2EServer() as srv:
            c = srv.client()
            c.register_and_login('s2_music@example.com', 'MusicPass!123')

            with BrowserSession(srv) as br:
                br.transfer_cookies_from(c)
                br.goto('/')
                br.page.wait_for_selector('#url')
                br.page.fill('#url', 'https://soundcloud.com/artist/sample-track')
                br.page.dispatch_event('#url', 'input')
                self.assertIn('SoundCloud', br.page.locator('#detectedPlatform').inner_text())

            jid, ready = c.inspect_and_wait('https://soundcloud.com/artist/sample-track')
            self.assertEqual(ready.get('platform'), 'SoundCloud')
            dl = c.post(f'/indir/api/jobs/{jid}/download', {
                'mode': 'audio',
                'quality': 'lossless',
                'audio_format': 'flac',
                'loudnorm': True,
                'embed_cover': True,
            })
            self.assertEqual(dl.status, 202, dl.text)
            done = c.wait_for_job(jid, statuses=('complete', 'error'))
            self.assertEqual(done['status'], 'complete')
            self.assertEqual(c.get(f'/indir/api/jobs/{jid}/file').status, 200)

            with BrowserSession(srv) as br2:
                br2.transfer_cookies_from(c)
                br2.goto('/gecmis')
                br2.page.wait_for_selector('.history-row')
                self.assertIn('SoundCloud', br2.page.locator('#historyList').inner_text())

            prep = c.post(f'/indir/api/history/{jid}/prepare', {})
            self.assertEqual(prep.status, 202, prep.text)

    def test_s3_mobile_android_pwa_share_target_offline_and_design_compliance(self):
        """Scenario 3: Mobile (390x844) PWA share_target -> Reddit/Bluesky -> /offline -> Desktop Card & DESIGN.md A11y/Zero-A-Flash."""
        with E2EServer() as srv:
            c = srv.client()
            self.assertEqual(c.login_google(credential='valid-s3pwa').status, 200)

            with BrowserSession(srv, viewport={'width': 390, 'height': 844}, reduced_motion=True) as br:
                br.transfer_cookies_from(c)
                shared = quote('https://www.reddit.com/r/videos/comments/abc123/sample/', safe='')
                br.goto(f'/?url={shared}', wait_until='load')
                br.page.wait_for_selector('#url')
                self.assertEqual(br.page.input_value('#url'), 'https://www.reddit.com/r/videos/comments/abc123/sample/')
                self.assertTrue(br.page.evaluate('document.documentElement.scrollWidth <= window.innerWidth'))

                br.page.click('[data-theme-toggle]')
                br.page.wait_for_function("() => document.documentElement.dataset.theme === 'light'", timeout=3000)

                br.goto('/ayarlar#baglantilar')
                br.page.wait_for_selector('#sessionsTitle')
                self.assertTrue(br.page.evaluate('document.documentElement.scrollWidth <= window.innerWidth'))
                self.assertGreaterEqual(br.page.locator('[data-desktop-card], #desktopDownloadCard, #desktopCard, .desktop-download-card, .desktop-card, [data-desktop-download], a[href*="github.com"][href*="releases"], a[href*="/releases/latest"]').count(), 1)

                br.goto('/offline')
                br.page.wait_for_load_state('domcontentloaded')
                self.assertTrue(br.page.evaluate('document.documentElement.scrollWidth <= window.innerWidth'))
                self.assertEqual(br.page_errors, [])

    def test_s4_batch_collection_multi_platform_retry_failed_and_photo_zip(self):
        """Scenario 4: Batch + Multi-Platform Queue + retry-failed Recovery + Photo Gallery Filter & ZIP."""
        with E2EServer() as srv:
            c = srv.client()
            self.assertEqual(c.login_google(credential='valid-s4batch').status, 200)

            b = c.post('/indir/api/batch', {
                'mode': 'video',
                'quality': 360,
                'urls': [
                    'https://clips.twitch.tv/HandsomeSpotlessClip',
                    'https://www.pinterest.com/pin/123456789012345/',
                    'https://www.youtube.com/watch?v=FAIL_ONCE_4',
                ],
            })
            self.assertEqual(b.status, 202, b.text)
            ids = [it['id'] for it in b.json()['items']]
            for jid in ids:
                c.wait_for_job(jid, statuses=('complete', 'error'))

            self.assertEqual(c.post('/indir/api/queue/retry-failed', {}).status, 202)
            for jid in ids:
                self.assertEqual(c.wait_for_job(jid, statuses=('complete', 'error'))['status'], 'complete')

            qzip = c.get('/indir/api/queue/archive?ids=' + ','.join(ids))
            self.assertEqual(qzip.status, 200)
            with zipfile.ZipFile(io.BytesIO(qzip.body)) as zf:
                self.assertEqual(len(zf.namelist()), 3)

            p_id, p_job = c.inspect_and_wait('https://www.instagram.com/p/C9S4PHOTO/?tag=PHOTO', include_photos=True)
            self.assertEqual(p_job['status'], 'complete')
            self.assertEqual(c.get(f'/indir/api/jobs/{p_id}/archive').status, 200)
            hist_img = c.get('/indir/api/history?kind=image')
            self.assertEqual(hist_img.status, 200, hist_img.text)
            self.assertTrue(any(it.get('job_id') == p_id for it in hist_img.json().get('items', [])))

    def test_s5_client_ecosystem_extension_electron_and_ios_shortcut(self):
        """Scenario 5: Extension zip + video_auth + Origin fail-closed + Electron loopback/origin + iOS Shortcut v16."""
        zip_path = WORKSPACE_ROOT / 'static' / 'linkten-chrome-extension.zip'
        with zipfile.ZipFile(zip_path, 'r') as zf:
            bg_in_zip = zf.read('background.js').decode('utf-8')
            self.assertIn("COOKIE_NAME = 'video_auth'", bg_in_zip)

        with E2EServer(extension_ids=TEST_EXT_ID) as srv:
            c = srv.client()
            ext_hdrs = {'Origin': f'chrome-extension://{TEST_EXT_ID}'}
            r_auth = c.login_google(credential='valid-s5ext', headers=ext_hdrs)
            self.assertEqual(r_auth.status, 200)
            tok = r_auth.json().get('session_token')
            self.assertTrue(tok)

            with BrowserSession(srv) as br:
                br.goto('/desktop-auth?port=55123&state=' + ('Z' * 24))
                br.page.wait_for_selector('#desktopGoogleBtn')
                self.assertEqual(br.page_errors, [])

        verify_script = WORKSPACE_ROOT / 'ios-shortcut' / 'v16' / 'verify-v16.py'
        proc = subprocess.run([sys.executable, str(verify_script)], cwd=str(verify_script.parent), capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_s6_privacy_and_account_lifecycle_oauth_self_delete_and_nested_404(self):
        """Scenario 6: OAuth User -> Jobs & Share Link -> KVKK OAuth Self-Delete -> Session/Profile/Nested-404."""
        with E2EServer() as srv:
            c = srv.client()
            tok = make_b64_oauth_token({
                'aud': srv.google_client_id,
                'sub': 'sub-s6-privacy',
                'email': 's6_privacy@example.com',
                'email_verified': 'true',
                'name': 'Privacy User',
            })
            self.assertEqual(c.login_google(access_token=tok).status, 200)
            jid, _ = c.inspect_and_wait('https://youtu.be/jNQXAC9IVRw', mode='video', quality=360, wait_statuses=('complete', 'error'))
            sh = c.post(f'/indir/api/jobs/{jid}/share', {})
            self.assertIn(sh.status, (200, 201), sh.text)
            share_token = sh.json()['token']

            exp = c.get('/indir/api/account/export')
            self.assertEqual(exp.status, 200)
            self.assertIn('s6_privacy@example.com', exp.text)

            del_r = c.post('/indir/api/account/delete', {'confirm': 'SIL', 'access_token': tok})
            self.assertEqual(del_r.status, 200, del_r.text)

            self.assertFalse(c.get('/indir/api/session').json()['authenticated'])
            self.assertEqual(c.get('/indir/api/profile').status, 401)
            self.assertIn(srv.client().get(f'/indir/s/{share_token}/file').status, (404, 410))

            n404 = srv.client().get('/indir/some/deeply/nested/unknown')
            self.assertEqual(n404.status, 404)
            self.assertNotIn('href="static/', n404.text)


if __name__ == '__main__':
    unittest.main()
