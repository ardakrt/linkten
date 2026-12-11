"""Tier 1 E2E Tests: Happy-path feature coverage for F1-F11 (>=5 tests per feature)."""

from __future__ import annotations

import io
import time
import json
import re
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

TEST_EXT_ID = 'a' * 32


class TestTier1F1Auth(unittest.TestCase):
    """F1: Auth, OAuth (credential + access_token), Extension cookie, OAuth Self-Delete, next= Redirect."""

    def test_f1_01_email_register_and_login_sets_video_auth_root_cookie(self):
        with E2EServer(extension_ids=TEST_EXT_ID) as srv:
            c = srv.client()
            c.register_and_login('f1_reg@example.com', 'StrongPass!123')
            auth_cookie = c.cookie('video_auth')
            self.assertIsNotNone(auth_cookie, 'Registration must issue video_auth cookie')
            self.assertEqual(auth_cookie['path'], '/', 'video_auth cookie path must be /')
            self.assertTrue(auth_cookie['httponly'])

            sess = c.get('/indir/api/session')
            self.assertEqual(sess.status, 200)
            data = sess.json()
            self.assertTrue(data['authenticated'])
            self.assertEqual(data['email'], 'f1_reg@example.com')
            self.assertFalse(data['is_vip'])

    def test_f1_02_google_oauth_credential_login_and_extension_token(self):
        with E2EServer(extension_ids=TEST_EXT_ID) as srv:
            c = srv.client()
            tok = make_b64_oauth_token({
                'aud': srv.google_client_id,
                'sub': 'sub-cred-f1',
                'email': 'cred_f1@example.com',
                'email_verified': 'true',
                'name': 'Cred User',
            })
            resp = c.login_google(credential=tok, headers={'Origin': f'chrome-extension://{TEST_EXT_ID}'})
            self.assertEqual(resp.status, 200, resp.text)
            body = resp.json()
            self.assertTrue(body['ok'])
            self.assertTrue(body.get('session_token'), 'Allowlisted extension must receive session_token')
            sess = c.get('/indir/api/session').json()
            self.assertTrue(sess['authenticated'])
            self.assertFalse(sess['is_vip'])

    def test_f1_03_google_oauth_access_token_login(self):
        with E2EServer(extension_ids=TEST_EXT_ID) as srv:
            c = srv.client()
            tok = make_b64_oauth_token({
                'aud': srv.google_client_id,
                'sub': 'sub-access-f1',
                'email': 'access_f1@example.com',
                'email_verified': 'true',
                'name': 'Access Token User',
            })
            resp = c.login_google(access_token=tok)
            self.assertEqual(resp.status, 200, resp.text)
            sess = c.get('/indir/api/session').json()
            self.assertTrue(sess['authenticated'])
            self.assertEqual(sess['email'], 'access_f1@example.com')

    def test_f1_04_logout_clears_video_auth_and_legacy_video_member(self):
        with E2EServer(extension_ids=TEST_EXT_ID) as srv:
            c = srv.client()
            self.assertEqual(c.login_google(credential='valid-logoutuser').status, 200)
            resp = c.post('/indir/api/logout', {})
            self.assertEqual(resp.status, 200)
            cleared = {(sc['name'], sc['path']) for sc in resp.set_cookies}
            self.assertIn(('video_auth', '/'), cleared, 'Logout must expire video_auth on /')
            self.assertIn(('video_member', '/'), cleared, 'Logout must expire legacy video_member on /')
            self.assertFalse(c.get('/indir/api/session').json()['authenticated'])

    def test_f1_05_member_page_next_redirect_preservation(self):
        with E2EServer() as srv:
            reg = srv.client()
            reg.register_and_login('f1_next@example.com', 'StrongPass!123')

            c = srv.client()
            r = c.get('/indir/ayarlar')
            self.assertEqual(r.status, 302)
            loc = r.header('Location', '')
            self.assertIn('auth=1', loc)
            self.assertIn('next=', loc, 'Unauthenticated redirect must preserve next= destination')

            with BrowserSession(srv) as br:
                br.goto('/ayarlar')
                br.page.wait_for_selector('#login:not([hidden])', timeout=5000)
                br.page.fill('#email', 'f1_next@example.com')
                br.page.fill('#password', 'StrongPass!123')
                br.page.click('#loginButton')
                br.page.wait_for_function(
                    "() => location.pathname.includes('/ayarlar') || (document.querySelector('#panel') && !document.querySelector('#panel').hidden)",
                    timeout=8000,
                )
                if '/ayarlar' not in br.page.url:
                    br.page.wait_for_timeout(250)
                self.assertIn('/ayarlar', br.page.url, f'Logging in after /ayarlar redirect must navigate to /ayarlar, got {br.page.url}')

    def test_f1_06_google_oauth_user_self_delete_via_email_code_or_oauth(self):
        with E2EServer() as srv:
            c = srv.client()
            tok = make_b64_oauth_token({
                'aud': srv.google_client_id,
                'sub': 'sub-selfdel-f1',
                'email': 'selfdel_f1@example.com',
                'email_verified': 'true',
                'name': 'Self Delete User',
            })
            self.assertEqual(c.login_google(access_token=tok).status, 200)
            r_del = c.post('/indir/api/account/delete', {'confirm': 'SIL', 'access_token': tok})
            self.assertEqual(r_del.status, 200, f'OAuth self-delete failed: {r_del.status} {r_del.text}')
            self.assertFalse(c.get('/indir/api/session').json()['authenticated'])
            self.assertEqual(c.get('/indir/api/profile').status, 401)


class TestTier1F2CorePipeline(unittest.TestCase):
    """F2: Core Inspect / Prepare / Download / Queue / Batch / Photo ZIP."""

    @classmethod
    def setUpClass(cls):
        cls.server = E2EServer().start()
        cls.client = cls.server.client()
        assert cls.client.login_google(credential='valid-f2main').status == 200

    @classmethod
    def tearDownClass(cls):
        cls.server.stop()

    def setUp(self):
        self.client.post('/indir/api/queue/clear', {'include_ready': True})

    def test_f2_01_single_video_inspect_prepare_and_manual_file_download(self):
        jid, ready = self.client.inspect_and_wait('https://youtu.be/jNQXAC9IVRw')
        self.assertEqual(ready['status'], 'ready')
        self.assertIn(720, ready['qualities'])

        dl = self.client.post(f'/indir/api/jobs/{jid}/download', {'mode': 'video', 'quality': 720})
        self.assertEqual(dl.status, 202, dl.text)
        done = self.client.wait_for_job(jid, statuses=('complete', 'error'))
        self.assertEqual(done['status'], 'complete', done)

        file_resp = self.client.get(f'/indir/api/jobs/{jid}/file')
        self.assertEqual(file_resp.status, 200)
        self.assertIn('video/mp4', file_resp.header('Content-Type', ''))
        self.assertIn('attachment', file_resp.header('Content-Disposition', ''))
        self.assertGreater(len(file_resp.body), 16)

    def test_f2_02_multi_video_entry_switch_regenerates_metadata_for_entry_2(self):
        jid, ready = self.client.inspect_and_wait('https://x.com/user/status/999999999?tag=MULTI_X')
        self.assertEqual(ready['status'], 'ready')
        self.assertEqual(len(ready.get('video_entries') or []), 2)

        dl = self.client.post(f'/indir/api/jobs/{jid}/download', {'mode': 'video', 'quality': 720, 'video_index': 2})
        self.assertEqual(dl.status, 202, dl.text)
        done = self.client.wait_for_job(jid, statuses=('complete', 'error'))
        self.assertEqual(done['status'], 'complete')
        self.assertEqual(done.get('selected_video'), 2)
        self.assertIn('Entry 2', done.get('title', ''))

    def test_x_second_video_explicit_quality_and_prepare(self):
        with BrowserSession(self.server) as br:
            br.transfer_cookies_from(self.client)
            br.goto('/')
            page = br.page
            page.fill('#url', 'https://x.com/MULTI_X/status/998877665')
            page.click('#inspectButton')
            page.locator('#videoEntryTabs .video-entry-tab').nth(1).click(timeout=12000)
            page.click('#downloadTuning > summary')
            page.locator('#qualityOptions button', has_text='1080p').click(timeout=5000)
            with page.expect_request('**/api/jobs/*/download') as pending:
                page.click('#quickDownloadButton')
            self.assertEqual(pending.value.post_data_json['video_index'], 2)
            self.assertEqual(pending.value.post_data_json['quality'], 1080)
            page.wait_for_selector('#completed:not([hidden])', timeout=15000)

    def test_f2_03_spotify_collection_batch_enqueue(self):
        col_id, col_job = self.client.inspect_and_wait('https://open.spotify.com/playlist/37i9dQZF1DXcBWIGoYBM5M')
        self.assertEqual(col_job['status'], 'ready')
        tracks = col_job.get('spotify_tracks') or []
        self.assertGreaterEqual(len(tracks), 2)

        batch = self.client.post('/indir/api/batch', {
            'collection_id': col_id,
            'mode': 'audio',
            'quality': 320,
            'urls': [tracks[0]['url'], tracks[1]['url']],
        })
        self.assertEqual(batch.status, 202, batch.text)
        items = batch.json()['items']
        self.assertEqual(len(items), 2)
        for item in items:
            done = self.client.wait_for_job(item['id'], statuses=('complete', 'error'))
            self.assertEqual(done['status'], 'complete')

    def test_f2_04_photo_gallery_items_and_queue_archive_zip(self):
        p_id, p_job = self.client.inspect_and_wait(
            'https://www.instagram.com/p/C9PHOTO123/?tag=PHOTO',
            include_photos=True,
        )
        self.assertEqual(p_job['status'], 'complete')
        self.assertEqual(p_job.get('media_type'), 'image')
        self.assertEqual(p_job.get('image_count'), 2)

        item0 = self.client.get(f'/indir/api/jobs/{p_id}/items/0/file')
        self.assertEqual(item0.status, 200)
        self.assertTrue(item0.body.startswith(b'\xff\xd8'))

        p_zip = self.client.get(f'/indir/api/jobs/{p_id}/archive')
        self.assertEqual(p_zip.status, 200)
        with zipfile.ZipFile(io.BytesIO(p_zip.body)) as zf:
            self.assertEqual(len(zf.namelist()), 2)

        v1, _ = self.client.inspect_and_wait('https://youtu.be/jNQXAC9IVRw', quality=360, mode='video', wait_statuses=('complete', 'error'))
        v2, _ = self.client.inspect_and_wait('https://youtu.be/dQw4w9WgXcQ', quality=360, mode='video', wait_statuses=('complete', 'error'))
        qzip = self.client.get(f'/indir/api/queue/archive?ids={v1},{v2}')
        self.assertEqual(qzip.status, 200, qzip.text)
        with zipfile.ZipFile(io.BytesIO(qzip.body)) as zf:
            self.assertEqual(len(zf.namelist()), 2)

    def test_f2_05_retry_failed_preserves_configured_options(self):
        jid, ready = self.client.inspect_and_wait('https://www.youtube.com/watch?v=FAIL_ONCE01')
        self.assertEqual(ready['status'], 'ready')
        dl = self.client.post(f'/indir/api/jobs/{jid}/download', {
            'mode': 'audio',
            'quality': 320,
            'audio_format': 'opus',
            'loudnorm': True,
            'sponsorblock': True,
        })
        self.assertEqual(dl.status, 202, dl.text)
        err_job = self.client.wait_for_job(jid, statuses=('complete', 'error'))
        self.assertEqual(err_job['status'], 'error')

        ret = self.client.post('/indir/api/queue/retry-failed', {})
        self.assertEqual(ret.status, 202, ret.text)
        self.assertGreaterEqual(ret.json().get('count', 0), 1)
        recovered = self.client.wait_for_job(jid, statuses=('complete', 'error'))
        self.assertEqual(recovered['status'], 'complete', recovered)
        self.assertEqual(recovered.get('audio_format'), 'opus')
        self.assertTrue(recovered.get('loudnorm'))
        self.assertTrue(recovered.get('sponsorblock'))


class TestTier1F3RealTimeSSEAndUI(unittest.TestCase):
    """F3: Real-Time SSE (/api/jobs/stream), NumberFlow Counters, and Sonner Toasts."""

    @classmethod
    def setUpClass(cls):
        cls.server = E2EServer().start()
        cls.client = cls.server.client()
        assert cls.client.login_google(credential='valid-f3main').status == 200

    @classmethod
    def tearDownClass(cls):
        cls.server.stop()

    def setUp(self):
        self.client.post('/indir/api/queue/clear', {'include_ready': True})

    def test_f3_01_sse_stream_headers_and_live_progress_events(self):
        with self.client.open_sse('/indir/api/jobs/stream') as stream:
            self.assertEqual(stream.status, 200, 'SSE endpoint /indir/api/jobs/stream must exist and return 200')
            self.assertIn('text/event-stream', stream.headers.get('content-type', ''))

            r = self.client.post('/indir/api/inspect', {'url': 'https://www.youtube.com/watch?v=SLOW_PROG01', 'quality': 720, 'mode': 'video'})
            self.assertEqual(r.status, 202)
            jid = r.json()['id']

            seen_statuses = []
            seen_progress = []
            for _ in range(30):
                ev = stream.read_event(timeout=3.0)
                if not ev:
                    break
                payload = ev.get('data') if isinstance(ev.get('data'), dict) else {}
                items = payload.get('items') if isinstance(payload.get('items'), list) else [payload]
                for item in items:
                    if isinstance(item, dict) and item.get('id') == jid:
                        seen_statuses.append(item.get('status'))
                        if isinstance(item.get('progress'), (int, float)):
                            seen_progress.append(item['progress'])
                if 'complete' in seen_statuses:
                    break
            self.assertIn('complete', seen_statuses, f'Expected SSE completion event; saw {seen_statuses}')
            self.assertTrue(any(0 < p < 100 for p in seen_progress) or 100 in seen_progress)

    def test_f3_02_sse_snapshot_exposes_power_feature_fields(self):
        jid, _ = self.client.inspect_and_wait('https://youtu.be/jNQXAC9IVRw')
        with self.client.open_sse('/indir/api/jobs/stream') as stream:
            self.assertEqual(stream.status, 200)
            ev = stream.read_event(timeout=3.0)
            self.assertIsNotNone(ev)
            payload = ev['data']
            items = payload.get('items', []) if isinstance(payload, dict) else []
            job_snap = next((it for it in items if it.get('id') == jid), None)
            self.assertIsNotNone(job_snap)
            for field in ('chapters', 'subtitles'):
                self.assertIn(field, job_snap, f'SSE snapshot missing {field}')

    def test_f3_03_playwright_home_uses_sse_without_polling_spam(self):
        with BrowserSession(self.server) as br:
            br.transfer_cookies_from(self.client)
            sse_requests = []
            jobs_poll_requests = []
            br.page.on('request', lambda req: (
                sse_requests.append(req.url) if '/api/jobs/stream' in req.url
                else jobs_poll_requests.append(req.url) if req.url.endswith('/api/jobs')
                else None
            ))
            br.goto('/')
            br.page.wait_for_selector('#url')
            br.page.fill('#url', 'https://www.youtube.com/watch?v=SLOW_PROG02')
            br.page.click('#inspectButton')
            br.page.wait_for_selector('#qualityOptions button', timeout=10000)
            initial_polls = len(jobs_poll_requests)
            br.page.wait_for_timeout(2500)
            self.assertGreaterEqual(len(sse_requests), 1, 'Frontend must open EventSource /api/jobs/stream')
            self.assertLessEqual(len(jobs_poll_requests) - initial_polls, 1, 'Frontend must not poll /api/jobs every 1s when SSE is active')

    def test_f3_04_playwright_numberflow_live_counters(self):
        with BrowserSession(self.server) as br:
            br.goto('/?auth=1')
            br.page.wait_for_selector('.nf-value[data-nf-metric]')
            count = br.page.locator('.nf-value[data-nf-metric]').count()
            self.assertGreaterEqual(count, 1)
            has_reel = br.page.locator('.nf-value .nf-reel, .nf-value .nf-sr').count()
            self.assertGreaterEqual(has_reel, 1, 'NumberFlow counter must render accessible reel/sr nodes')

    def test_f3_05_playwright_sonner_monochrome_toast_renders(self):
        with BrowserSession(self.server) as br:
            br.transfer_cookies_from(self.client)
            br.goto('/')
            br.page.wait_for_selector('#url')
            br.page.fill('#url', 'https://youtu.be/jNQXAC9IVRw')
            br.page.click('#inspectButton')
            br.page.wait_for_selector('#qualityOptions button', timeout=10000)
            br.page.locator('#qualityOptions button').first.click()
            if br.page.locator('#quickDownloadButton').is_visible():
                br.page.click('#quickDownloadButton')
            br.page.wait_for_selector('#completed:not([hidden])', timeout=12000)
            toast_loc = br.page.locator('[data-sonner-toaster], [data-sonner-toast], .sonner-toaster, .sonner-toast, .toast-region, #toastRegion, #sonnerToaster, [role="status"].toast')
            self.assertGreaterEqual(toast_loc.count(), 1, 'Sonner toast container must be present and triggered on completion/action')


class TestTier1F4SmartTrimAndChapters(unittest.TestCase):
    """F4: Smart Trim/Clip (clip_start/clip_end) + YouTube Chapters (all logged-in users, no paywall)."""

    @classmethod
    def setUpClass(cls):
        cls.server = E2EServer().start()
        cls.client = cls.server.client()
        assert cls.client.login_google(credential='valid-f4main').status == 200
        assert cls.client.get('/indir/api/session').json()['is_vip'] is False

    @classmethod
    def tearDownClass(cls):
        cls.server.stop()

    def setUp(self):
        self.client.post('/indir/api/queue/clear', {'include_ready': True})

    def test_f4_01_youtube_inspect_returns_chapters_for_ordinary_user(self):
        jid, ready = self.client.inspect_and_wait('https://www.youtube.com/watch?v=CHAPTERS001')
        self.assertEqual(ready['status'], 'ready')
        chapters = ready.get('chapters') or []
        self.assertGreaterEqual(len(chapters), 2, 'Job payload must include YouTube chapters')
        self.assertIn('title', chapters[0])
        self.assertIn('start_time', chapters[0])
        self.assertIn('end_time', chapters[0])

    def test_f4_02_ordinary_user_downloads_trimmed_clip_without_paywall(self):
        jid, _ = self.client.inspect_and_wait('https://www.youtube.com/watch?v=CHAPTERS002')
        dl = self.client.post(f'/indir/api/jobs/{jid}/download', {
            'mode': 'video',
            'quality': 720,
            'clip_start': 10.0,
            'clip_end': 45.0,
        })
        self.assertEqual(dl.status, 202, f'Ordinary user must be able to trim without paywall: {dl.status} {dl.text}')
        done = self.client.wait_for_job(jid, statuses=('complete', 'error'))
        self.assertEqual(done['status'], 'complete')
        self.assertEqual(done.get('clip_start'), 10.0)
        self.assertEqual(done.get('clip_end'), 45.0)

    def test_f4_03_worker_invokes_trim_arguments(self):
        jid, _ = self.client.inspect_and_wait('https://www.youtube.com/watch?v=TRIMARGS003')
        before_cmds = len(self.server.read_commands())
        dl = self.client.post(f'/indir/api/jobs/{jid}/download', {
            'mode': 'video', 'quality': 720, 'clip_start': 15, 'clip_end': 50,
        })
        self.assertEqual(dl.status, 202, dl.text)
        self.client.wait_for_job(jid, statuses=('complete', 'error'))
        new_cmds = self.server.read_commands()[before_cmds:]
        flat = ' '.join(' '.join(cmd['args']) for cmd in new_cmds)
        self.assertTrue(
            '--download-sections' in flat or '-ss' in flat,
            f'Expected --download-sections or -ss trim flags in worker invocations; got: {flat}',
        )

    def test_f4_04_reuse_key_isolates_full_vs_trimmed_job(self):
        url = 'https://www.youtube.com/watch?v=REUSETRIM01'
        j_full = self.client.post('/indir/api/inspect', {'url': url, 'mode': 'video', 'quality': 720}).json()['id']
        self.client.wait_for_job(j_full, statuses=('complete', 'error'))

        j_clip_resp = self.client.post('/indir/api/inspect', {
            'url': url, 'mode': 'video', 'quality': 720, 'clip_start': 10, 'clip_end': 40,
        })
        self.assertEqual(j_clip_resp.status, 202, j_clip_resp.text)
        j_clip = j_clip_resp.json()['id']
        self.assertNotEqual(j_clip, j_full, 'Trimmed clip must not reuse unclipped job output')

    def test_f4_05_playwright_chapters_and_trim_ui_enabled_for_ordinary_user(self):
        with BrowserSession(self.server) as br:
            br.transfer_cookies_from(self.client)
            br.goto('/')
            br.page.wait_for_selector('#url')
            br.page.fill('#url', 'https://www.youtube.com/watch?v=CHAPTERSU01')
            br.page.click('#inspectButton')
            br.page.wait_for_selector('#qualityOptions button', timeout=10000)
            chapters_ui = br.page.locator(
                '[data-chapter], [data-chapter-index], .chapter-chip, #chapterList button, .chapters-list button, '
                '[data-option="clip_start"], [data-option="clip_end"], [name="clip_start"], [name="clip_end"], #clipStart, #clipEnd'
            )
            self.assertGreaterEqual(chapters_ui.count(), 1, 'Trim/Chapters UI controls must render for ordinary user')


class TestTier1F5Subtitles(unittest.TestCase):
    """F5: Subtitles (SRT/VTT standalone & MP4 Soft-Sub)."""

    @classmethod
    def setUpClass(cls):
        cls.server = E2EServer().start()
        cls.client = cls.server.client()
        assert cls.client.login_google(credential='valid-f5main').status == 200

    @classmethod
    def tearDownClass(cls):
        cls.server.stop()

    def setUp(self):
        self.client.post('/indir/api/queue/clear', {'include_ready': True})

    def test_f5_01_inspect_returns_subtitles_list(self):
        _, ready = self.client.inspect_and_wait('https://www.youtube.com/watch?v=SUBSLIST001')
        subs = ready.get('subtitles') or []
        self.assertGreaterEqual(len(subs), 1, 'Job payload must include available subtitles')
        langs = {s.get('lang') for s in subs if isinstance(s, dict)}
        self.assertTrue({'tr', 'en'} & langs)

    def test_f5_02_standalone_srt_subtitle_download(self):
        jid, _ = self.client.inspect_and_wait('https://www.youtube.com/watch?v=SUBSSRT0002')
        dl = self.client.post(f'/indir/api/jobs/{jid}/download', {
            'mode': 'video', 'quality': 720, 'subtitle_lang': 'tr', 'subtitle_mode': 'srt',
        })
        self.assertEqual(dl.status, 202, dl.text)
        done = self.client.wait_for_job(jid, statuses=('complete', 'error'))
        self.assertEqual(done['status'], 'complete')
        sub_r = self.client.get(f'/indir/api/jobs/{jid}/subtitles')
        self.assertEqual(sub_r.status, 200, sub_r.text)
        self.assertIn('-->', sub_r.text)

    def test_f5_03_standalone_vtt_subtitle_download(self):
        jid, _ = self.client.inspect_and_wait('https://www.youtube.com/watch?v=SUBSVTT0003')
        dl = self.client.post(f'/indir/api/jobs/{jid}/download', {
            'mode': 'video', 'quality': 720, 'subtitle_lang': 'en-US', 'subtitle_mode': 'vtt',
        })
        self.assertEqual(dl.status, 202, dl.text)
        done = self.client.wait_for_job(jid, statuses=('complete', 'error'))
        self.assertEqual(done['status'], 'complete')
        sub_r = self.client.get(f'/indir/api/jobs/{jid}/subtitles')
        self.assertEqual(sub_r.status, 200, sub_r.text)
        self.assertIn('WEBVTT', sub_r.text)

    def test_f5_04_embed_soft_sub_passes_embed_args_and_completes(self):
        jid, _ = self.client.inspect_and_wait('https://www.youtube.com/watch?v=SUBSEMBED04')
        before_cmds = len(self.server.read_commands())
        dl = self.client.post(f'/indir/api/jobs/{jid}/download', {
            'mode': 'video', 'quality': 720, 'subtitle_lang': 'en', 'subtitle_mode': 'embed',
        })
        self.assertEqual(dl.status, 202, dl.text)
        done = self.client.wait_for_job(jid, statuses=('complete', 'error'))
        self.assertEqual(done['status'], 'complete')
        self.assertEqual(done.get('subtitle_mode'), 'embed')
        flat = ' '.join(' '.join(cmd['args']) for cmd in self.server.read_commands()[before_cmds:])
        self.assertTrue('--embed-subs' in flat or '-c:s' in flat, f'Expected embed subtitle args, got: {flat}')

    def test_f5_05_default_subtitle_mode_none_omits_subtitle_sidecar(self):
        jid, _ = self.client.inspect_and_wait('https://www.youtube.com/watch?v=SUBSNONE005')
        before = len(self.server.read_commands())
        dl = self.client.post(f'/indir/api/jobs/{jid}/download', {'mode': 'video', 'quality': 720})
        self.assertEqual(dl.status, 202)
        done = self.client.wait_for_job(jid, statuses=('complete', 'error'))
        self.assertEqual(done['status'], 'complete')
        self.assertIn(done.get('subtitle_mode', 'none'), ('none', None))
        flat = ' '.join(' '.join(cmd['args']) for cmd in self.server.read_commands()[before:])
        self.assertNotIn('--write-subs', flat)
        self.assertNotIn('--embed-subs', flat)
        sub_r = self.client.get(f'/indir/api/jobs/{jid}/subtitles')
        self.assertIn(sub_r.status, (404, 409), f'Expected 404/409 on /subtitles when subtitle_mode=none, got {sub_r.status}')


class TestTier1F6SponsorBlock(unittest.TestCase):
    """F6: SponsorBlock Support (YouTube, accessible to all logged-in users)."""

    @classmethod
    def setUpClass(cls):
        cls.server = E2EServer().start()
        cls.client = cls.server.client()
        assert cls.client.login_google(credential='valid-f6main').status == 200

    @classmethod
    def tearDownClass(cls):
        cls.server.stop()

    def setUp(self):
        self.client.post('/indir/api/queue/clear', {'include_ready': True})

    def test_f6_01_ordinary_user_enables_sponsorblock_on_youtube(self):
        jid, _ = self.client.inspect_and_wait('https://www.youtube.com/watch?v=SPONSOR0001')
        dl = self.client.post(f'/indir/api/jobs/{jid}/download', {'mode': 'video', 'quality': 720, 'sponsorblock': True})
        self.assertEqual(dl.status, 202, dl.text)
        done = self.client.wait_for_job(jid, statuses=('complete', 'error'))
        self.assertEqual(done['status'], 'complete')
        self.assertTrue(done.get('sponsorblock'))

    def test_f6_02_worker_receives_sponsorblock_remove_flag(self):
        jid, _ = self.client.inspect_and_wait('https://www.youtube.com/watch?v=SPONSOR0002')
        before = len(self.server.read_commands())
        dl = self.client.post(f'/indir/api/jobs/{jid}/download', {'mode': 'video', 'quality': 720, 'sponsorblock': True})
        self.assertEqual(dl.status, 202, dl.text)
        self.client.wait_for_job(jid, statuses=('complete', 'error'))
        flat = ' '.join(' '.join(cmd['args']) for cmd in self.server.read_commands()[before:])
        self.assertIn('--sponsorblock-remove', flat, f'Expected --sponsorblock-remove in worker args: {flat}')

    def test_f6_03_job_payload_and_sse_reflect_sponsorblock(self):
        jid, _ = self.client.inspect_and_wait('https://www.youtube.com/watch?v=SPONSOR0003')
        with self.client.open_sse('/indir/api/jobs/stream') as stream:
            self.assertEqual(stream.status, 200, 'SSE endpoint /indir/api/jobs/stream must return 200')
            dl = self.client.post(f'/indir/api/jobs/{jid}/download', {'mode': 'video', 'quality': 720, 'sponsorblock': True})
            self.assertEqual(dl.status, 202, dl.text)
            sse_done = None
            for _ in range(30):
                ev = stream.read_event(timeout=3.0)
                if not ev:
                    break
                payload = ev.get('data') if isinstance(ev.get('data'), dict) else {}
                items = payload.get('items') if isinstance(payload.get('items'), list) else [payload]
                for item in items:
                    if isinstance(item, dict) and item.get('id') == jid and item.get('status') in ('complete', 'error'):
                        sse_done = item
                if sse_done is not None:
                    break
            self.assertIsNotNone(sse_done, 'Expected SSE completion event for SponsorBlock job')
            self.assertEqual(sse_done.get('status'), 'complete')
            self.assertTrue(sse_done.get('sponsorblock'), f'SSE job snapshot must reflect sponsorblock=True: {sse_done}')
        done = self.client.wait_for_job(jid, statuses=('complete', 'error'))
        self.assertTrue(done.get('sponsorblock'))

    def test_f6_04_reuse_key_isolates_sponsorblock_true_vs_false(self):
        url = 'https://www.youtube.com/watch?v=SPONSORRE01'
        j1 = self.client.post('/indir/api/inspect', {'url': url, 'mode': 'video', 'quality': 720, 'sponsorblock': False}).json()['id']
        self.client.wait_for_job(j1, statuses=('complete', 'error'))
        j2_resp = self.client.post('/indir/api/inspect', {'url': url, 'mode': 'video', 'quality': 720, 'sponsorblock': True})
        self.assertEqual(j2_resp.status, 202, j2_resp.text)
        self.assertNotEqual(j2_resp.json()['id'], j1)

    def test_f6_05_playwright_sponsorblock_visible_for_youtube_and_hidden_for_vimeo(self):
        with BrowserSession(self.server) as br:
            br.transfer_cookies_from(self.client)
            br.goto('/')
            br.page.wait_for_selector('#url')
            br.page.fill('#url', 'https://www.youtube.com/watch?v=SPONSORUI01')
            br.page.click('#inspectButton')
            br.page.wait_for_selector('#qualityOptions button', timeout=10000)
            if br.page.locator('#downloadTuning:not([open])').count() > 0:
                br.page.click('#downloadTuning > summary')
            sb = br.page.locator('#sponsorblockToggle, input[name="sponsorblock"], [name="sponsorblock"], [data-option="sponsorblock"]')
            self.assertGreaterEqual(sb.count(), 1, 'SponsorBlock toggle must be rendered for YouTube')
            self.assertTrue(sb.first.is_visible())

            br.page.fill('#url', 'https://vimeo.com/123456789')
            br.page.click('#inspectButton')
            br.page.wait_for_function(
                "() => document.querySelectorAll('#qualitySettings:not([hidden]) #qualityOptions button').length > 0 || (document.querySelector('#message') && !document.querySelector('#message').hidden)",
                timeout=10000,
            )
            self.assertGreaterEqual(
                br.page.locator('#qualitySettings:not([hidden]) #qualityOptions button').count(),
                1,
                'Vimeo inspect must render quality options in UI',
            )
            sb_vimeo = br.page.locator('#sponsorblockToggle, input[name="sponsorblock"], [name="sponsorblock"], [data-option="sponsorblock"]')
            if sb_vimeo.count() > 0:
                self.assertTrue(
                    not sb_vimeo.first.is_visible() or sb_vimeo.first.is_disabled(),
                    'SponsorBlock toggle must be hidden or disabled for non-YouTube URLs like Vimeo',
                )


class TestTier1F7AdvancedAudio(unittest.TestCase):
    """F7: Advanced Audio Mode (MP3/M4A/Opus/FLAC + Square Cover + loudnorm)."""

    @classmethod
    def setUpClass(cls):
        cls.server = E2EServer().start()
        cls.client = cls.server.client()
        assert cls.client.login_google(credential='valid-f7main').status == 200

    @classmethod
    def tearDownClass(cls):
        cls.server.stop()

    def setUp(self):
        self.client.post('/indir/api/queue/clear', {'include_ready': True})

    def test_f7_01_m4a_with_loudnorm_and_embed_cover(self):
        jid, _ = self.client.inspect_and_wait('https://www.youtube.com/watch?v=AUDM4A00001')
        before = len(self.server.read_commands())
        dl = self.client.post(f'/indir/api/jobs/{jid}/download', {
            'mode': 'audio', 'quality': 320, 'audio_format': 'm4a', 'loudnorm': True, 'embed_cover': True,
        })
        self.assertEqual(dl.status, 202, dl.text)
        done = self.client.wait_for_job(jid, statuses=('complete', 'error'))
        self.assertEqual(done['status'], 'complete')
        self.assertEqual(done.get('audio_format'), 'm4a')
        f = self.client.get(f'/indir/api/jobs/{jid}/file')
        self.assertEqual(f.status, 200)
        self.assertIn('.m4a', f.header('Content-Disposition', '').lower())
        flat = ' '.join(' '.join(cmd['args']) for cmd in self.server.read_commands()[before:])
        self.assertIn('loudnorm', flat)

    def test_f7_02_opus_audio_format(self):
        jid, _ = self.client.inspect_and_wait('https://www.youtube.com/watch?v=AUDOPUS0002')
        dl = self.client.post(f'/indir/api/jobs/{jid}/download', {
            'mode': 'audio', 'quality': 192, 'audio_format': 'opus',
        })
        self.assertEqual(dl.status, 202, dl.text)
        done = self.client.wait_for_job(jid, statuses=('complete', 'error'))
        self.assertEqual(done['status'], 'complete')
        f = self.client.get(f'/indir/api/jobs/{jid}/file')
        self.assertEqual(f.status, 200)
        self.assertIn('.opus', f.header('Content-Disposition', '').lower())

    def test_f7_03_flac_lossless_audio_format(self):
        jid, _ = self.client.inspect_and_wait('https://www.youtube.com/watch?v=AUDFLAC0003')
        dl = self.client.post(f'/indir/api/jobs/{jid}/download', {
            'mode': 'audio', 'quality': 'lossless', 'audio_format': 'flac',
        })
        self.assertEqual(dl.status, 202, dl.text)
        done = self.client.wait_for_job(jid, statuses=('complete', 'error'))
        self.assertEqual(done['status'], 'complete')
        f = self.client.get(f'/indir/api/jobs/{jid}/file')
        self.assertEqual(f.status, 200)
        self.assertIn('.flac', f.header('Content-Disposition', '').lower())

    def test_f7_04_embed_cover_invokes_square_crop_and_linkten_metadata(self):
        jid, _ = self.client.inspect_and_wait('https://www.youtube.com/watch?v=AUDCOV00004')
        before = len(self.server.read_commands())
        dl = self.client.post(f'/indir/api/jobs/{jid}/download', {
            'mode': 'audio', 'quality': 320, 'audio_format': 'mp3', 'embed_cover': True,
        })
        self.assertEqual(dl.status, 202, dl.text)
        self.client.wait_for_job(jid, statuses=('complete', 'error'))
        flat = ' '.join(' '.join(cmd['args']) for cmd in self.server.read_commands()[before:])
        self.assertTrue(
            '--embed-thumbnail' in flat or 'comment=Linkten' in flat or 'crop=' in flat,
            f'Expected cover embed/crop args, got: {flat}',
        )

    def test_f7_05_playwright_audio_controls_available_to_ordinary_user(self):
        with BrowserSession(self.server) as br:
            br.transfer_cookies_from(self.client)
            br.goto('/')
            br.page.wait_for_selector('#url')
            br.page.fill('#url', 'https://youtu.be/jNQXAC9IVRw')
            br.page.click('#inspectButton')
            br.page.wait_for_selector('#qualityOptions button', timeout=10000)
            br.page.locator('input[name="outputType"][value="audio"]').check()
            fmt_ctrl = br.page.locator('[data-option="audio_format"], [name="audio_format"], #audioFormatSelect, [data-audio-format]')
            self.assertGreaterEqual(fmt_ctrl.count(), 1, 'Advanced audio format control must appear when Audio mode selected')
            adv_ctrl = br.page.locator('[data-option="loudnorm"], [name="loudnorm"], #loudnormToggle, [data-option="embed_cover"], [name="embed_cover"], #embedCoverToggle')
            self.assertGreaterEqual(adv_ctrl.count(), 1, 'Advanced audio loudnorm/embed_cover controls must appear when Audio mode selected')


class TestTier1F8ShareLinkAndHistoryPhoto(unittest.TestCase):
    """F8: 24h Share Link (/api/jobs/<id>/share, /s/<token>, /file, DELETE) & History Photo Filter."""

    @classmethod
    def setUpClass(cls):
        cls.server = E2EServer().start()
        cls.client = cls.server.client()
        assert cls.client.login_google(credential='valid-f8main').status == 200

    @classmethod
    def tearDownClass(cls):
        cls.server.stop()

    def setUp(self):
        self.client.post('/indir/api/queue/clear', {'include_ready': True})

    def test_f8_01_create_24h_share_link_as_ordinary_user(self):
        jid, _ = self.client.inspect_and_wait('https://www.youtube.com/watch?v=SHARE000001', mode='video', quality=720, wait_statuses=('complete', 'error'))
        r = self.client.post(f'/indir/api/jobs/{jid}/share', {})
        self.assertIn(r.status, (200, 201), r.text)
        body = r.json()
        self.assertTrue(body.get('token'))
        self.assertIn('/s/' + body['token'], body.get('url', ''))
        self.assertAlmostEqual(body['expires_at'] - time.time(), 86400, delta=15)
        self.assertEqual(self.client.post('/indir/api/queue/clear', {}).status, 200)
        self.assertNotIn(jid, [item['id'] for item in self.client.get('/indir/api/jobs').json()['items']])
        self.assertIn(body['token'], [item['token'] for item in self.client.get('/indir/api/shares').json()['items']])
        self.assertEqual(self.server.client().get(body['url'] + '/file').status, 200)
        with BrowserSession(self.server) as br:
            br.transfer_cookies_from(self.client)
            br.goto('/gecmis')
            br.page.click('#activeShares summary', timeout=7000)
            link = br.page.locator('#shareRows a').first
            self.assertIn(body['token'], link.get_attribute('href'))
            br.page.click('#shareRows button')
            br.page.wait_for_selector('#activeShares', state='hidden', timeout=7000)
        self.assertEqual(self.server.client().get(body['url']).status, 404)

    def test_f8_02_anonymous_visitor_opens_share_page_with_noindex(self):
        jid, _ = self.client.inspect_and_wait('https://www.youtube.com/watch?v=SHARE000002', mode='video', quality=720, wait_statuses=('complete', 'error'))
        sh = self.client.post(f'/indir/api/jobs/{jid}/share', {})
        self.assertIn(sh.status, (200, 201), sh.text)
        token = sh.json()['token']

        anon = self.server.client()
        page = anon.get(f'/indir/s/{token}')
        self.assertEqual(page.status, 200, page.text)
        self.assertIn('noindex', page.header('X-Robots-Tag', '').lower())
        self.assertIn(f'/s/{token}/file', page.text)

    def test_f8_03_anonymous_visitor_downloads_share_file(self):
        jid, _ = self.client.inspect_and_wait('https://www.youtube.com/watch?v=SHARE000003', mode='video', quality=720, wait_statuses=('complete', 'error'))
        sh = self.client.post(f'/indir/api/jobs/{jid}/share', {})
        self.assertIn(sh.status, (200, 201), sh.text)
        token = sh.json()['token']

        anon = self.server.client()
        dl = anon.get(f'/indir/s/{token}/file')
        self.assertEqual(dl.status, 200, dl.text)
        self.assertGreater(len(dl.body), 16)

    def test_f8_04_owner_revokes_share_link(self):
        jid, _ = self.client.inspect_and_wait('https://www.youtube.com/watch?v=SHARE000004', mode='video', quality=720, wait_statuses=('complete', 'error'))
        sh = self.client.post(f'/indir/api/jobs/{jid}/share', {})
        self.assertIn(sh.status, (200, 201), sh.text)
        token = sh.json()['token']

        rev = self.client.delete(f'/indir/api/shares/{token}')
        self.assertIn(rev.status, (200, 204), rev.text)
        anon = self.server.client()
        self.assertIn(anon.get(f'/indir/s/{token}').status, (404, 410))
        self.assertIn(anon.get(f'/indir/s/{token}/file').status, (404, 410))

    def test_f8_05_history_photo_filter_api_and_ui(self):
        p_id, p_job = self.client.inspect_and_wait('https://www.instagram.com/p/C9PHOTO999/?tag=PHOTO', include_photos=True)
        self.assertEqual(p_job['status'], 'complete')
        self.assertEqual(self.client.get(f'/indir/api/jobs/{p_id}/archive').status, 200)

        h = self.client.get('/indir/api/history?kind=image')
        self.assertEqual(h.status, 200, h.text)
        items = h.json().get('items', [])
        self.assertTrue(all(it.get('media_type') == 'image' for it in items))

        with BrowserSession(self.server) as br:
            br.transfer_cookies_from(self.client)
            br.goto('/gecmis')
            br.page.wait_for_selector('#historyKind')
            opt = br.page.locator('#historyKind option[value="image"]')
            self.assertEqual(opt.count(), 1, '#historyKind must offer image/photo filter option')


class TestTier1F9NewPlatforms(unittest.TestCase):
    """F9: New Platforms (Reddit, SoundCloud, Twitch, Pinterest, Threads, Bluesky, Vimeo)."""

    @classmethod
    def setUpClass(cls):
        cls.server = E2EServer().start()
        cls.client = cls.server.client()
        assert cls.client.login_google(credential='valid-f9main').status == 200

    @classmethod
    def tearDownClass(cls):
        cls.server.stop()

    def setUp(self):
        self.client.post('/indir/api/queue/clear', {'include_ready': True})

    def test_f9_01_reddit_and_vimeo_accepted_and_completed(self):
        for url, expected_plat in (
            ('https://www.reddit.com/r/videos/comments/abc123/sample/', 'Reddit'),
            ('https://vimeo.com/123456789', 'Vimeo'),
        ):
            jid, ready = self.client.inspect_and_wait(url)
            self.assertEqual(ready['status'], 'ready', f'{expected_plat} failed: {ready}')
            self.assertEqual(ready.get('platform'), expected_plat)

    def test_f9_02_soundcloud_and_twitch_clips_accepted(self):
        for url, expected_plat in (
            ('https://soundcloud.com/artist/sample-track', 'SoundCloud'),
            ('https://clips.twitch.tv/HandsomeSpotlessClip', 'Twitch'),
        ):
            jid, ready = self.client.inspect_and_wait(url)
            self.assertEqual(ready['status'], 'ready', f'{expected_plat} failed: {ready}')
            self.assertEqual(ready.get('platform'), expected_plat)

    def test_f9_03_pinterest_threads_and_bluesky_accepted(self):
        for url, expected_plat in (
            ('https://www.pinterest.com/pin/123456789012345/', 'Pinterest'),
            ('https://www.threads.net/@user/post/C9abc123', 'Threads'),
            ('https://bsky.app/profile/user.bsky.social/post/3kabcdef', 'Bluesky'),
        ):
            jid, ready = self.client.inspect_and_wait(url)
            self.assertEqual(ready['status'], 'ready', f'{expected_plat} failed: {ready}')
            self.assertEqual(ready.get('platform'), expected_plat)

    def test_f9_04_playwright_canonical_platform_detection_ui(self):
        with BrowserSession(self.server) as br:
            br.goto('/')
            br.page.wait_for_selector('#url')
            for url, expected in (
                ('https://www.reddit.com/r/videos/comments/abc123/sample/', 'Reddit'),
                ('https://soundcloud.com/artist/sample-track', 'SoundCloud'),
                ('https://clips.twitch.tv/HandsomeSpotlessClip', 'Twitch'),
                ('https://bsky.app/profile/user.bsky.social/post/3kabcdef', 'Bluesky'),
                ('https://vimeo.com/123456789', 'Vimeo'),
            ):
                br.page.fill('#url', url)
                br.page.dispatch_event('#url', 'input')
                txt = br.page.locator('#detectedPlatform').inner_text().strip()
                self.assertIn(expected, txt, f'Expected {expected} detected in UI for {url}, got {txt!r}')

    def test_f9_05_history_platform_filter_includes_new_platforms(self):
        with BrowserSession(self.server) as br:
            br.transfer_cookies_from(self.client)
            br.goto('/gecmis')
            br.page.wait_for_selector('#historyPlatform')
            options = br.page.locator('#historyPlatform option').all_inner_texts()
            joined = ' '.join(options)
            for plat in ('Reddit', 'SoundCloud', 'Twitch', 'Pinterest', 'Threads', 'Bluesky', 'Vimeo'):
                self.assertIn(plat, joined, f'Missing {plat} in #historyPlatform filter')


class TestTier1F10PwaDesignAndAccessibility(unittest.TestCase):
    """F10: PWA (share_target, /offline, sw.js, manifest), Asset Manifest, Desktop Card & DESIGN.md."""

    @classmethod
    def setUpClass(cls):
        cls.server = E2EServer().start()
        cls.client = cls.server.client()
        assert cls.client.login_google(credential='valid-f10main').status == 200

    @classmethod
    def tearDownClass(cls):
        cls.server.stop()

    def test_f10_01_manifest_has_share_target_and_maskable_icon(self):
        r = self.server.client().get('/indir/static/manifest.webmanifest')
        self.assertEqual(r.status, 200)
        manifest = r.json()
        self.assertIn('share_target', manifest, 'manifest.webmanifest must define share_target')
        params = manifest['share_target'].get('params', {})
        self.assertIn('url', params)
        self.assertIn('text', params)
        icons = manifest.get('icons', [])
        self.assertTrue(any('maskable' in str(ic.get('purpose', '')) for ic in icons), 'manifest must include maskable icon')

    def test_f10_02_offline_route_and_sw_precaching(self):
        c = self.server.client()
        off = c.get('/indir/offline')
        self.assertEqual(off.status, 200, '/indir/offline must return HTTP 200')
        sw = c.get('/indir/sw.js')
        self.assertEqual(sw.status, 200)
        self.assertIn('offline', sw.text)
        self.assertIn('linkten-shell-', sw.text)

    def test_f10_03_pwa_share_target_query_populates_url_and_detects_platform(self):
        with BrowserSession(self.server) as br:
            shared = quote('https://youtu.be/jNQXAC9IVRw', safe='')
            br.goto(f'/?url={shared}', wait_until='load')
            br.page.wait_for_selector('#url')
            val = br.page.input_value('#url')
            self.assertEqual(val, 'https://youtu.be/jNQXAC9IVRw')

    def test_f10_04_asset_manifest_hashes_consistent_across_html_pages(self):
        versions = set()
        for path in ('/', '/gecmis', '/profil', '/ayarlar'):
            html = self.client.get('/indir' + path).text
            m = re.search(r'theme\.js\?v=([a-zA-Z0-9_-]+)', html)
            self.assertIsNotNone(m, f'Missing theme.js?v= in {path}')
            versions.add(m.group(1))
        self.assertEqual(len(versions), 1, f'Version drift detected for theme.js across pages: {versions}')

    def test_f10_05_design_tokens_dark_light_theme_and_desktop_card(self):
        with BrowserSession(self.server) as br:
            br.goto('/', wait_until='load')
            br.page.wait_for_selector('[data-theme-toggle]')
            dark_bg = br.page.evaluate("getComputedStyle(document.body).backgroundColor")
            self.assertEqual(dark_bg, 'rgb(8, 9, 11)', f'Expected #08090b dark paper, got {dark_bg}')

            br.page.click('[data-theme-toggle]')
            br.page.wait_for_function("() => document.documentElement.dataset.theme === 'light'", timeout=3000)
            br.page.wait_for_function(
                "() => getComputedStyle(document.body).backgroundColor === 'rgb(245, 245, 247)'",
                timeout=3000,
            )
            light_bg = br.page.evaluate("getComputedStyle(document.body).backgroundColor")
            self.assertEqual(light_bg, 'rgb(245, 245, 247)', f'Expected #f5f5f7 light paper, got {light_bg}')

            order_ok = br.page.evaluate("""() => {
                const headings = [...document.querySelectorAll('#login h1, #login h2')].map(el => el.tagName);
                return headings.length >= 1 && headings[0] === 'H1';
            }""")
            self.assertTrue(order_ok, '#login must start with H1 before any H2 in DOM order')

            card_count = br.page.locator(
                '[data-desktop-card], #desktopDownloadCard, #desktopCard, .desktop-download-card, .desktop-card, '
                '[data-desktop-download]'
            ).count()
            self.assertEqual(card_count, 0, 'Removed Electron Desktop Download Card must not be rendered on home page')


class TestTier1F11ClientEcosystemContracts(unittest.TestCase):
    """F11: Client & Packaging Contracts (Chrome Extension ZIP, Electron, iOS Shortcut v16)."""

    def test_f11_01_chrome_extension_zip_matches_eklenti_directory(self):
        zip_path = WORKSPACE_ROOT / 'static' / 'linkten-chrome-extension.zip'
        eklenti_dir = WORKSPACE_ROOT / 'eklenti'
        self.assertTrue(zip_path.is_file(), 'static/linkten-chrome-extension.zip must exist')
        with zipfile.ZipFile(zip_path, 'r') as zf:
            names = set(zf.namelist())
            for fname in ('manifest.json', 'background.js', 'popup.js', 'popup.html', 'popup.css'):
                self.assertIn(fname, names, f'{fname} missing from extension zip')
                self.assertEqual(
                    zf.read(fname),
                    (eklenti_dir / fname).read_bytes(),
                    f'{fname} inside zip does not match eklenti/{fname}',
                )

    def test_f11_02_ios_shortcut_verify_v16_passes_all_scenarios(self):
        verify_script = WORKSPACE_ROOT / 'ios-shortcut' / 'v16' / 'verify-v16.py'
        self.assertTrue(verify_script.is_file())
        proc = subprocess.run([sys.executable, str(verify_script)], cwd=str(verify_script.parent), capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, f'verify-v16.py failed:\n{proc.stdout}\n{proc.stderr}')

    def test_f11_03_ios_shortcut_cherri_validates_file_json_error_and_linkten_domain(self):
        cherri = (WORKSPACE_ROOT / 'ios-shortcut' / 'v16' / 'linkten-v16.cherri').read_text(encoding='utf-8')
        self.assertIn('https://linkten.app/api/shortcut', cherri)
        file_idx = cherri.find('/file')
        self.assertNotEqual(file_idx, -1)
        tail = cherri[file_idx:file_idx + 900]
        self.assertRegex(tail, r'error|getDictionary|detect\.dictionary', 'Cherri /file download must guard against JSON error payloads')

    def test_f11_04_ios_shortcut_publish_v16_uses_linkten_names_and_no_hardcoded_host(self):
        pub = (WORKSPACE_ROOT / 'ios-shortcut' / 'v16' / 'publish-v16.py').read_text(encoding='utf-8')
        self.assertNotIn('video.ardakaratas.com.tr', pub, 'publish-v16.py must not reference old domain')
        self.assertNotIn('AKIS-v16.shortcut', pub, 'publish-v16.py must use LINKTEN-v16.shortcut')
        self.assertIn('Linkten ile İndir.shortcut', pub)


if __name__ == '__main__':
    unittest.main()
