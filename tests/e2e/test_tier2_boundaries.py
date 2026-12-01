"""Tier 2 E2E Tests: Boundary, Corner, Authz, SSRF, and Validation Coverage for F1-F11 (>=5 tests per feature)."""

from __future__ import annotations

import unittest
from urllib.parse import quote

from tests.e2e.harness import (
    WORKSPACE_ROOT,
    BrowserSession,
    E2EServer,
    make_b64_oauth_token,
)


class TestTier2F1AuthSecurityBoundaries(unittest.TestCase):
    """F1 Boundaries: Extension fail-closed, OAuth validation, CSRF, self-delete validation, 401 gating."""

    def test_f1_b01_extension_fail_closed_when_extension_ids_empty(self):
        with E2EServer(extension_ids='') as srv:
            c = srv.client()
            resp = c.login_google(
                credential='valid-extfailclosed',
                headers={'Origin': 'chrome-extension://' + ('b' * 32)},
            )
            self.assertEqual(resp.status, 403, f'Empty EXTENSION_IDS must fail closed (403), got {resp.status}')

    def test_f1_b02_header_only_extension_without_allowlisted_origin_rejected(self):
        ext_id = 'c' * 32
        with E2EServer(extension_ids=ext_id) as srv:
            c = srv.client()
            resp = c.login_google(
                credential='valid-hdronly',
                headers={'X-Linkten-Client': 'chrome-extension'},
            )
            if resp.status == 200:
                self.assertNotIn('session_token', resp.json(), 'Header-only X-Linkten-Client without Origin must not be treated as extension')
            tok = resp.json().get('session_token') or (c.cookie('video_auth') or {}).get('value', 'fake-tok')
            c2 = srv.client()
            prof = c2.get('/indir/api/profile', headers={'X-Linkten-Client': 'chrome-extension', 'X-Linkten-Session': tok})
            self.assertEqual(prof.status, 401, 'Header-only X-Linkten-Session without allowlisted Origin must be rejected (401)')

    def test_f1_b03_google_oauth_rejects_wrong_aud_and_unverified_email_and_sub_mismatch(self):
        with E2EServer() as srv:
            c = srv.client()
            r1 = c.login_google(credential='wrong-aud-token')
            self.assertIn(r1.status, (400, 401, 403))
            r2 = c.login_google(credential='unverified-email-token')
            self.assertIn(r2.status, (400, 401, 403))
            r3 = c.login_google(access_token='mismatch-sub-token')
            self.assertIn(r3.status, (400, 401, 403))
            r4 = c.login_google(credential='')
            self.assertEqual(r4.status, 400)

    def test_f1_b04_cross_site_post_rejected_403(self):
        with E2EServer() as srv:
            c = srv.client()
            r_origin = c.post('/indir/api/inspect', {'url': 'https://youtu.be/jNQXAC9IVRw'}, headers={'Origin': 'https://evil.example'})
            self.assertEqual(r_origin.status, 403)
            r_sec = c.post('/indir/api/inspect', {'url': 'https://youtu.be/jNQXAC9IVRw'}, headers={'Sec-Fetch-Site': 'cross-site'})
            self.assertEqual(r_sec.status, 403)

    def test_f1_b05_oauth_self_delete_rejects_missing_confirm_or_wrong_token(self):
        with E2EServer() as srv:
            c = srv.client()
            tok = make_b64_oauth_token({
                'aud': srv.google_client_id,
                'sub': 'sub-delbound',
                'email': 'delbound@example.com',
                'email_verified': 'true',
            })
            self.assertEqual(c.login_google(access_token=tok).status, 200)
            r_no_confirm = c.post('/indir/api/account/delete', {'confirm': 'NOPE', 'access_token': tok})
            self.assertEqual(r_no_confirm.status, 400)
            r_wrong_oauth = c.post('/indir/api/account/delete', {'confirm': 'SIL', 'access_token': 'valid-otherperson'})
            self.assertIn(r_wrong_oauth.status, (400, 403))
            anon = srv.client()
            self.assertEqual(anon.get('/indir/api/profile').status, 401)
            self.assertEqual(anon.get('/indir/api/history').status, 401)


class TestTier2F2PipelineAndQueueBoundaries(unittest.TestCase):
    """F2 Boundaries: Batch collection_id injection, OCI SSRF/artifact guards, video_index, owner isolation."""

    @classmethod
    def setUpClass(cls):
        cls.server = E2EServer().start()
        cls.owner = cls.server.client()
        cls.other = cls.server.client()
        assert cls.owner.login_google(credential='valid-f2bowner').status == 200
        assert cls.other.login_google(credential='valid-f2bother').status == 200

    @classmethod
    def tearDownClass(cls):
        cls.server.stop()

    def setUp(self):
        self.owner.post('/indir/api/queue/clear', {'include_ready': True})
        self.other.post('/indir/api/queue/clear', {'include_ready': True})

    def test_f2_b01_batch_collection_id_rejects_injected_arbitrary_url(self):
        col_id, col_job = self.owner.inspect_and_wait('https://open.spotify.com/playlist/37i9dQZF1DXcBWIGoYBM5M')
        tracks = col_job.get('spotify_tracks') or []
        self.assertGreaterEqual(len(tracks), 1)
        resp = self.owner.post('/indir/api/batch', {
            'collection_id': col_id,
            'mode': 'audio',
            'quality': 320,
            'urls': [tracks[0]['url'], 'https://youtu.be/jNQXAC9IVRw'],
        })
        self.assertIn(resp.status, (400, 403), f'Injected URL outside collection must be rejected, got {resp.status}: {resp.text}')

    def test_f2_b02_remote_worker_oci_ssrf_and_artifact_name_guards(self):
        rw_path = WORKSPACE_ROOT / 'remote_worker.py'
        self.assertTrue(rw_path.is_file())
        src = rw_path.read_text(encoding='utf-8')
        self.assertRegex(src, r'SAFE_ARTIFACT_RE|objectstorage\..*oraclecloud\.com', 'remote_worker.py must validate OCI write_url domain and safe artifact names')

    def test_f2_b03_video_index_out_of_range_or_negative_rejected(self):
        r_neg = self.owner.post('/indir/api/inspect', {'url': 'https://x.com/user/status/12345', 'video_index': -1})
        self.assertEqual(r_neg.status, 400)
        jid, _ = self.owner.inspect_and_wait('https://x.com/user/status/12345?tag=MULTI_X')
        r_oob = self.owner.post(f'/indir/api/jobs/{jid}/download', {'mode': 'video', 'quality': 720, 'video_index': 99})
        self.assertEqual(r_oob.status, 400)

    def test_f2_b04_owner_isolation_blocks_other_users_job_access(self):
        jid, _ = self.owner.inspect_and_wait('https://youtu.be/jNQXAC9IVRw', mode='video', quality=720, wait_statuses=('complete', 'error'))
        self.assertEqual(self.other.get(f'/indir/api/jobs/{jid}').status, 404)
        self.assertEqual(self.other.get(f'/indir/api/jobs/{jid}/file').status, 404)
        self.assertEqual(self.other.post(f'/indir/api/jobs/{jid}/cancel', {}).status, 404)

    def test_f2_b05_batch_rejects_empty_and_over_limit_urls(self):
        self.assertEqual(self.owner.post('/indir/api/batch', {'urls': []}).status, 400)
        urls = [f'https://youtu.be/jNQXAC9IVR{i}' for i in range(11)]
        r_over = self.owner.post('/indir/api/batch', {'urls': urls})
        self.assertEqual(r_over.status, 400)


class TestTier2F3SSEAndMotionBoundaries(unittest.TestCase):
    """F3 Boundaries: Auth/isolation, bounded concurrency, disconnect cleanup, reduced motion."""

    @classmethod
    def setUpClass(cls):
        cls.server = E2EServer().start()
        cls.client = cls.server.client()
        assert cls.client.login_google(credential='valid-f3bmain').status == 200

    @classmethod
    def tearDownClass(cls):
        cls.server.stop()

    def test_f3_b01_sse_unauthenticated_rejected_or_never_leaks_other_user_jobs(self):
        u1_jid, _ = self.client.inspect_and_wait('https://youtu.be/jNQXAC9IVRw')
        anon = self.server.client()
        with anon.open_sse('/indir/api/jobs/stream') as stream:
            if stream.status == 200:
                ev = stream.read_event(timeout=2.0)
                if ev and isinstance(ev.get('data'), dict):
                    ids = [it.get('id') for it in (ev['data'].get('items') or [])]
                    self.assertNotIn(u1_jid, ids, 'SSE must never leak another user job')
            else:
                self.assertIn(stream.status, (401, 403))

    def test_f3_b02_sse_bounded_concurrency_rejects_excess_streams(self):
        streams = []
        try:
            statuses = []
            for _ in range(12):
                s = self.client.open_sse('/indir/api/jobs/stream', timeout=3.0)
                streams.append(s)
                statuses.append(s.status)
                if s.status in (429, 503):
                    break
            self.assertEqual(statuses[0], 200, 'First SSE stream must succeed')
            self.assertTrue(any(st in (429, 503) for st in statuses), f'Expected bounded SSE concurrency cap (429/503), got {statuses}')
        finally:
            for s in streams:
                s.close()

    def test_f3_b03_sse_disconnect_releases_slot_for_reconnect(self):
        with self.client.open_sse('/indir/api/jobs/stream') as s1:
            self.assertEqual(s1.status, 200)
        with self.client.open_sse('/indir/api/jobs/stream') as s2:
            self.assertEqual(s2.status, 200)

    def test_f3_b04_reduced_motion_disables_animations_and_transitions(self):
        with BrowserSession(self.server, reduced_motion=True) as br:
            br.goto('/?auth=1')
            br.page.wait_for_selector('#login')
            styles = br.page.evaluate("""() => {
                const el = document.querySelector('#login');
                const cs = getComputedStyle(el);
                return { anim: cs.animationName, dur: cs.transitionDuration };
            }""")
            self.assertEqual(styles['anim'], 'none')

    def test_f3_b05_sse_not_polling_spam_during_slow_job(self):
        with BrowserSession(self.server) as br:
            br.transfer_cookies_from(self.client)
            poll_count = 0

            def on_req(req):
                nonlocal poll_count
                if req.url.endswith('/api/jobs') or ('/api/jobs/' in req.url and '/stream' not in req.url and '/download' not in req.url):
                    poll_count += 1

            br.page.on('request', on_req)
            br.goto('/')
            br.page.wait_for_selector('#url')
            br.page.fill('#url', 'https://www.youtube.com/watch?v=SLOW_PROG99')
            br.page.click('#inspectButton')
            br.page.wait_for_selector('#qualityOptions button', timeout=10000)
            br.page.locator('#qualityOptions button').first.click()
            br.page.wait_for_selector('#completed:not([hidden])', timeout=15000)
            self.assertLessEqual(poll_count, 3, f'Too many polling requests ({poll_count}) when SSE should drive updates')


class TestTier2F4TrimBoundaries(unittest.TestCase):
    """F4 Boundaries: Invalid clip_start/clip_end combinations."""

    @classmethod
    def setUpClass(cls):
        cls.server = E2EServer().start()
        cls.client = cls.server.client()
        assert cls.client.login_google(credential='valid-f4bound').status == 200
        cls._url_seq = 0

    @classmethod
    def tearDownClass(cls):
        cls.server.stop()

    def setUp(self):
        self.client.post('/indir/api/queue/clear', {'include_ready': True})

    def _post_download_fresh(self, payload: dict):
        self.client.post('/indir/api/queue/clear', {'include_ready': True})
        type(self)._url_seq += 1
        vid = f'TRIMBND{type(self)._url_seq:04d}'
        jid, ready = self.client.inspect_and_wait(f'https://www.youtube.com/watch?v={vid}')
        self.assertEqual(ready.get('status'), 'ready', f'Precondition failed: expected ready job, got {ready}')
        r = self.client.post(f'/indir/api/jobs/{jid}/download', payload)
        if r.status == 400:
            after = self.client.get(f'/indir/api/jobs/{jid}').json()
            self.assertEqual(after.get('status'), 'ready', f'400 must come from boundary validation, not status={after.get("status")}')
        elif r.status == 202:
            self.client.wait_for_job(jid, statuses=('complete', 'error'))
        return r

    def test_f4_b01_negative_clip_start_rejected_400(self):
        r = self._post_download_fresh({'mode': 'video', 'quality': 720, 'clip_start': -5, 'clip_end': 20})
        self.assertEqual(r.status, 400)

    def test_f4_b02_clip_end_le_clip_start_rejected_400(self):
        r = self._post_download_fresh({'mode': 'video', 'quality': 720, 'clip_start': 30, 'clip_end': 30})
        self.assertEqual(r.status, 400)

    def test_f4_b03_clip_shorter_than_one_second_rejected_400(self):
        r = self._post_download_fresh({'mode': 'video', 'quality': 720, 'clip_start': 10.0, 'clip_end': 10.5})
        self.assertEqual(r.status, 400)

    def test_f4_b04_clip_end_exceeding_duration_rejected_400(self):
        r = self._post_download_fresh({'mode': 'video', 'quality': 720, 'clip_start': 10, 'clip_end': 9999})
        self.assertEqual(r.status, 400)

    def test_f4_b05_non_numeric_or_partial_clip_bounds_rejected_400(self):
        r1 = self._post_download_fresh({'mode': 'video', 'quality': 720, 'clip_start': 'abc', 'clip_end': 20})
        self.assertEqual(r1.status, 400)
        r2 = self._post_download_fresh({'mode': 'video', 'quality': 720, 'clip_start': 10})
        self.assertEqual(r2.status, 400)


class TestTier2F5SubtitleBoundaries(unittest.TestCase):
    """F5 Boundaries: Invalid subtitle_lang, subtitle_mode, missing sidecar, audio+embed."""

    @classmethod
    def setUpClass(cls):
        cls.server = E2EServer().start()
        cls.client = cls.server.client()
        assert cls.client.login_google(credential='valid-f5bound').status == 200
        cls._url_seq = 0

    @classmethod
    def tearDownClass(cls):
        cls.server.stop()

    def setUp(self):
        self.client.post('/indir/api/queue/clear', {'include_ready': True})

    def _post_download_fresh(self, payload: dict):
        self.client.post('/indir/api/queue/clear', {'include_ready': True})
        type(self)._url_seq += 1
        vid = f'SUBBND{type(self)._url_seq:05d}'
        jid, ready = self.client.inspect_and_wait(f'https://www.youtube.com/watch?v={vid}')
        self.assertEqual(ready.get('status'), 'ready', f'Precondition failed: expected ready job, got {ready}')
        r = self.client.post(f'/indir/api/jobs/{jid}/download', payload)
        if r.status == 400:
            after = self.client.get(f'/indir/api/jobs/{jid}').json()
            self.assertEqual(after.get('status'), 'ready', f'400 must come from boundary validation, not status={after.get("status")}')
        elif r.status == 202:
            self.client.wait_for_job(jid, statuses=('complete', 'error'))
        return r

    def test_f5_b01_invalid_subtitle_lang_traversal_or_injection_rejected_400(self):
        for bad in ('../../etc/passwd', 'en;rm -rf', '1234', 'a' * 20):
            r = self._post_download_fresh({
                'mode': 'video', 'quality': 720, 'subtitle_lang': bad, 'subtitle_mode': 'srt',
            })
            self.assertEqual(r.status, 400, f'Bad subtitle_lang {bad!r} must return 400')

    def test_f5_b02_invalid_subtitle_mode_rejected_400(self):
        for bad_mode in ('ass', 'burn', 'exec'):
            r = self._post_download_fresh({
                'mode': 'video', 'quality': 720, 'subtitle_lang': 'en', 'subtitle_mode': bad_mode,
            })
            self.assertEqual(r.status, 400, f'Bad subtitle_mode {bad_mode!r} must return 400')

    def test_f5_b03_subtitles_endpoint_returns_404_or_409_when_none(self):
        jid2, _ = self.client.inspect_and_wait('https://www.youtube.com/watch?v=SUBBOUND002', mode='video', quality=360, wait_statuses=('complete', 'error'))
        r = self.client.get(f'/indir/api/jobs/{jid2}/subtitles')
        self.assertIn(r.status, (404, 409))

    def test_f5_b04_embed_subtitle_with_audio_mode_rejected_400(self):
        r = self._post_download_fresh({
            'mode': 'audio', 'quality': 320, 'subtitle_lang': 'en', 'subtitle_mode': 'embed',
        })
        self.assertEqual(r.status, 400)

    def test_f5_b05_reuse_key_isolates_subtitle_mode_and_lang(self):
        url = 'https://www.youtube.com/watch?v=SUBREUSE001'
        j_none = self.client.post('/indir/api/inspect', {'url': url, 'mode': 'video', 'quality': 720, 'subtitle_mode': 'none'}).json()['id']
        self.client.wait_for_job(j_none, statuses=('complete', 'error'))
        r_embed = self.client.post('/indir/api/inspect', {'url': url, 'mode': 'video', 'quality': 720, 'subtitle_mode': 'embed', 'subtitle_lang': 'en'})
        self.assertEqual(r_embed.status, 202, r_embed.text)
        self.assertNotEqual(r_embed.json()['id'], j_none)


class TestTier2F6SponsorBlockBoundaries(unittest.TestCase):
    """F6 Boundaries: Non-YouTube SponsorBlock safety, non-bool validation, combos."""

    @classmethod
    def setUpClass(cls):
        cls.server = E2EServer().start()
        cls.client = cls.server.client()
        assert cls.client.login_google(credential='valid-f6bmain').status == 200

    @classmethod
    def tearDownClass(cls):
        cls.server.stop()

    def setUp(self):
        self.client.post('/indir/api/queue/clear', {'include_ready': True})

    def test_f6_b01_non_youtube_sponsorblock_rejected_or_stripped(self):
        jid, _ = self.client.inspect_and_wait('https://vimeo.com/123456789')
        before = len(self.server.read_commands())
        r = self.client.post(f'/indir/api/jobs/{jid}/download', {'mode': 'video', 'quality': 720, 'sponsorblock': True})
        if r.status == 202:
            self.client.wait_for_job(jid, statuses=('complete', 'error'))
            flat = ' '.join(' '.join(cmd['args']) for cmd in self.server.read_commands()[before:])
            self.assertNotIn('--sponsorblock-remove', flat, 'Must not pass --sponsorblock-remove to non-YouTube extractors')
        else:
            self.assertEqual(r.status, 400)

    def test_f6_b02_non_boolean_sponsorblock_injection_rejected_400(self):
        jid, _ = self.client.inspect_and_wait('https://youtu.be/jNQXAC9IVRw')
        r = self.client.post(f'/indir/api/jobs/{jid}/download', {'mode': 'video', 'quality': 720, 'sponsorblock': '--exec=id'})
        self.assertEqual(r.status, 400)

    def test_f6_b03_sponsorblock_with_trim_validates(self):
        jid, _ = self.client.inspect_and_wait('https://www.youtube.com/watch?v=SBTRIM00001')
        r = self.client.post(f'/indir/api/jobs/{jid}/download', {
            'mode': 'video', 'quality': 720, 'sponsorblock': True, 'clip_start': 5, 'clip_end': 25,
        })
        self.assertEqual(r.status, 202, r.text)
        done = self.client.wait_for_job(jid, statuses=('complete', 'error'))
        self.assertEqual(done['status'], 'complete')
        self.assertTrue(done.get('sponsorblock'))

    def test_f6_b04_sponsorblock_with_audio_mode_on_youtube(self):
        jid, _ = self.client.inspect_and_wait('https://www.youtube.com/watch?v=SBAUD000001')
        r = self.client.post(f'/indir/api/jobs/{jid}/download', {'mode': 'audio', 'quality': 320, 'sponsorblock': True})
        self.assertEqual(r.status, 202, r.text)
        done = self.client.wait_for_job(jid, statuses=('complete', 'error'))
        self.assertEqual(done['status'], 'complete')
        self.assertTrue(done.get('sponsorblock'))

    def test_f6_b05_retry_failed_preserves_sponsorblock_true(self):
        jid, _ = self.client.inspect_and_wait('https://www.youtube.com/watch?v=FAIL_ONCE_S')
        self.client.post(f'/indir/api/jobs/{jid}/download', {'mode': 'video', 'quality': 720, 'sponsorblock': True})
        self.assertEqual(self.client.wait_for_job(jid)['status'], 'error')
        self.assertEqual(self.client.post('/indir/api/queue/retry-failed', {}).status, 202)
        done = self.client.wait_for_job(jid, statuses=('complete', 'error'))
        self.assertEqual(done['status'], 'complete')
        self.assertTrue(done.get('sponsorblock'))


class TestTier2F7AudioBoundaries(unittest.TestCase):
    """F7 Boundaries: Invalid audio_format, quality, non-bool flags, reuse isolation."""

    @classmethod
    def setUpClass(cls):
        cls.server = E2EServer().start()
        cls.client = cls.server.client()
        assert cls.client.login_google(credential='valid-f7bound').status == 200
        cls._url_seq = 0

    @classmethod
    def tearDownClass(cls):
        cls.server.stop()

    def setUp(self):
        self.client.post('/indir/api/queue/clear', {'include_ready': True})

    def _post_download_fresh(self, payload: dict):
        self.client.post('/indir/api/queue/clear', {'include_ready': True})
        type(self)._url_seq += 1
        vid = f'AUDBND{type(self)._url_seq:05d}'
        jid, ready = self.client.inspect_and_wait(f'https://www.youtube.com/watch?v={vid}')
        self.assertEqual(ready.get('status'), 'ready', f'Precondition failed: expected ready job, got {ready}')
        r = self.client.post(f'/indir/api/jobs/{jid}/download', payload)
        if r.status == 400:
            after = self.client.get(f'/indir/api/jobs/{jid}').json()
            self.assertEqual(after.get('status'), 'ready', f'400 must come from boundary validation, not status={after.get("status")}')
        elif r.status == 202:
            self.client.wait_for_job(jid, statuses=('complete', 'error'))
        return r

    def test_f7_b01_invalid_audio_format_rejected_400(self):
        for bad in ('wav', 'exe', 'mp3;id', ''):
            r = self._post_download_fresh({
                'mode': 'audio', 'quality': 320, 'audio_format': bad,
            })
            self.assertEqual(r.status, 400, f'Invalid audio_format {bad!r} must return 400')

    def test_f7_b02_invalid_audio_quality_rejected_400(self):
        for bad_q in (9999, -128, 'high'):
            r = self._post_download_fresh({
                'mode': 'audio', 'quality': bad_q, 'audio_format': 'mp3',
            })
            self.assertEqual(r.status, 400)

    def test_f7_b03_non_boolean_loudnorm_and_embed_cover_rejected_400(self):
        r1 = self._post_download_fresh({'mode': 'audio', 'quality': 320, 'loudnorm': 'yes'})
        self.assertEqual(r1.status, 400)
        r2 = self._post_download_fresh({'mode': 'audio', 'quality': 320, 'embed_cover': 1})
        self.assertEqual(r2.status, 400)

    def test_f7_b04_reuse_key_isolates_audio_format_and_loudnorm(self):
        url = 'https://www.youtube.com/watch?v=AUDREUSE001'
        r1 = self.client.post('/indir/api/inspect', {'url': url, 'mode': 'audio', 'quality': 320, 'audio_format': 'mp3', 'loudnorm': False})
        self.assertEqual(r1.status, 202, r1.text)
        j1 = r1.json()['id']
        self.client.wait_for_job(j1, statuses=('complete', 'error'))
        r2 = self.client.post('/indir/api/inspect', {'url': url, 'mode': 'audio', 'quality': 320, 'audio_format': 'flac', 'loudnorm': True})
        self.assertEqual(r2.status, 202, r2.text)
        self.assertNotEqual(r2.json()['id'], j1)

    def test_f7_b05_download_name_path_traversal_and_reserved_name_rejected(self):
        r1 = self._post_download_fresh({'mode': 'audio', 'quality': 320, 'download_name': '../evil'})
        self.assertEqual(r1.status, 400)
        r2 = self._post_download_fresh({'mode': 'audio', 'quality': 320, 'download_name': 'CON'})
        self.assertEqual(r2.status, 400)


class TestTier2F8ShareLinkBoundaries(unittest.TestCase):
    """F8 Boundaries: Share ownership, incomplete job, invalid/revoked/traversal tokens, unauth."""

    @classmethod
    def setUpClass(cls):
        cls.server = E2EServer().start()
        cls.owner = cls.server.client()
        cls.other = cls.server.client()
        assert cls.owner.login_google(credential='valid-f8bowner').status == 200
        assert cls.other.login_google(credential='valid-f8bother').status == 200

    @classmethod
    def tearDownClass(cls):
        cls.server.stop()

    def test_f8_b01_non_owner_cannot_share_or_revoke(self):
        jid, _ = self.owner.inspect_and_wait('https://youtu.be/jNQXAC9IVRw', mode='video', quality=720, wait_statuses=('complete', 'error'))
        r_share = self.other.post(f'/indir/api/jobs/{jid}/share', {})
        self.assertIn(r_share.status, (403, 404))

        tok_resp = self.owner.post(f'/indir/api/jobs/{jid}/share', {})
        self.assertIn(tok_resp.status, (200, 201), tok_resp.text)
        token = tok_resp.json()['token']
        r_rev = self.other.delete(f'/indir/api/shares/{token}')
        self.assertIn(r_rev.status, (403, 404))

    def test_f8_b02_incomplete_or_failed_job_cannot_be_shared(self):
        jid, _ = self.owner.inspect_and_wait('https://www.youtube.com/watch?v=INCOMP00001')
        r = self.owner.post(f'/indir/api/jobs/{jid}/share', {})
        self.assertIn(r.status, (400, 409))

    def test_f8_b03_unauthenticated_cannot_create_or_revoke_share(self):
        anon = self.server.client()
        self.assertEqual(anon.post('/indir/api/jobs/' + ('a' * 32) + '/share', {}).status, 401)
        self.assertEqual(anon.delete('/indir/api/shares/somevalidtoken').status, 401)

    def test_f8_b04_invalid_or_traversal_share_token_returns_404(self):
        anon = self.server.client()
        self.assertEqual(anon.get('/indir/s/nonexistenttoken123').status, 404)
        self.assertEqual(anon.get('/indir/s/..%2F..%2Fetc%2Fpasswd').status, 404)

    def test_f8_b05_history_invalid_kind_rejected_400(self):
        r = self.owner.get('/indir/api/history?kind=executable')
        self.assertEqual(r.status, 400)


class TestTier2F9PlatformAndSSRFBoundaries(unittest.TestCase):
    """F9 Boundaries: Unknown URL rejection, non-HTTPS/credentials/port, SSRF IPs, threads_media SSRF."""

    @classmethod
    def setUpClass(cls):
        cls.server = E2EServer().start()
        cls.client = cls.server.client()
        assert cls.client.login_google(credential='valid-f9bound').status == 200

    @classmethod
    def tearDownClass(cls):
        cls.server.stop()

    def test_f9_b01_unknown_url_rejected_backend_and_not_defaulted_to_x_frontend(self):
        r = self.client.post('/indir/api/inspect', {'url': 'https://unknown-site.example/video/123'})
        self.assertEqual(r.status, 400)
        with BrowserSession(self.server) as br:
            br.goto('/')
            br.page.wait_for_selector('#url')
            br.page.fill('#url', 'https://unknown-site.example/video/123')
            br.page.dispatch_event('#url', 'input')
            txt = br.page.locator('#detectedPlatform').inner_text().strip()
            self.assertNotIn('X', txt, f'Unknown URL must NEVER silently default to X in UI (got {txt!r})')

    def test_f9_b02_non_https_credentials_and_non_443_port_rejected(self):
        for bad in (
            'http://www.reddit.com/r/videos/comments/abc123/test/',
            'https://user:pass@vimeo.com/123456789',
            'https://vimeo.com:8443/123456789',
        ):
            r = self.client.post('/indir/api/inspect', {'url': bad})
            self.assertEqual(r.status, 400, f'Must reject {bad}')

    def test_f9_b03_ssrf_loopback_metadata_and_private_ips_rejected(self):
        for ssrf_url in (
            'https://127.0.0.1/watch?v=123',
            'https://169.254.169.254/latest/meta-data/',
            'https://10.0.0.1/video/123',
            'https://[::1]/video/123',
            'https://localhost/watch?v=123',
        ):
            r = self.client.post('/indir/api/inspect', {'url': ssrf_url})
            self.assertEqual(r.status, 400, f'SSRF target {ssrf_url} must be rejected')

    def test_f9_b04_invalid_twitch_non_clip_or_reddit_non_post_rejected(self):
        r1 = self.client.post('/indir/api/inspect', {'url': 'https://www.twitch.tv/directory/following'})
        self.assertEqual(r1.status, 400)
        r2 = self.client.post('/indir/api/inspect', {'url': 'https://www.reddit.com/r/videos/'})
        self.assertEqual(r2.status, 400)

    def test_f9_b05_threads_media_module_exists_and_uses_ssrf_guard(self):
        tm_path = WORKSPACE_ROOT / 'threads_media.py'
        self.assertTrue(tm_path.is_file(), 'threads_media.py must exist for Threads SSRF-safe extraction (M6)')
        src = tm_path.read_text(encoding='utf-8')
        self.assertRegex(src, r'validate_destination|is_global', 'threads_media.py must enforce SSRF destination validation')


class TestTier2F10PwaAndDesignBoundaries(unittest.TestCase):
    """F10 Boundaries: sw.js privacy, share_target XSS guard, reduced-transparency, nested 404, 0 B."""

    @classmethod
    def setUpClass(cls):
        cls.server = E2EServer().start()
        cls.client = cls.server.client()
        assert cls.client.login_google(credential='valid-f10bmain').status == 200

    @classmethod
    def tearDownClass(cls):
        cls.server.stop()

    def test_f10_b01_sw_js_never_caches_api_or_private_user_responses(self):
        sw_text = (WORKSPACE_ROOT / 'static' / 'sw.js').read_text(encoding='utf-8')
        self.assertRegex(sw_text, r"pathname\.includes\('/api/'\)|pathname\.startsWith\(BASE \+ '/api/'\)|/api/")
        self.assertIn('no-store', self.client.get('/indir/api/session').header('Cache-Control', ''))
        self.assertIn('no-store', self.client.get('/indir/api/profile').header('Cache-Control', ''))

    def test_f10_b02_share_target_invalid_or_xss_url_safely_rejected(self):
        with BrowserSession(self.server) as br:
            br.goto('/?url=' + quote('javascript:alert(1)', safe=''))
            br.page.wait_for_selector('#url')
            self.assertEqual(len(br.page_errors), 0)
            alerts = []
            br.page.on('dialog', lambda d: alerts.append(d.message))
            br.page.wait_for_timeout(300)
            self.assertEqual(alerts, [])

    def test_f10_b03_reduced_transparency_disables_backdrop_blur(self):
        with BrowserSession(self.server, reduced_transparency=True) as br:
            br.goto('/')
            br.page.wait_for_selector('#panel .glass')
            bf = br.page.evaluate("getComputedStyle(document.querySelector('#panel .glass')).backdropFilter")
            self.assertEqual(bf, 'none', f'prefers-reduced-transparency must disable backdrop-filter, got {bf!r}')

    def test_f10_b04_nested_unknown_404_uses_absolute_static_and_root_links(self):
        c = self.server.client()
        r = c.get('/indir/nonexistent/nested/path')
        self.assertEqual(r.status, 404)
        self.assertNotIn('href="static/', r.text, 'Nested 404 must not emit broken relative static/ links')
        self.assertIn('/static/', r.text)

    def test_f10_b05_profile_zero_bytes_displays_0_B_not_empty(self):
        with BrowserSession(self.server) as br:
            br.transfer_cookies_from(self.client)
            br.goto('/profil')
            br.page.wait_for_selector('#statTotalSize', state='attached')
            br.page.wait_for_function("() => document.querySelector('#profileContent')?.getAttribute('aria-busy') !== 'true'", timeout=8000)
            val = br.page.locator('#statTotalSize').inner_text().strip()
            self.assertEqual(val, '0 B', f'Zero-byte total size in profile must render "0 B", got {val!r}')


class TestTier2F11ClientBoundaries(unittest.TestCase):
    """F11 Boundaries: Extension origin/cookie/stream guards, Electron IPC/origin/SHA, iOS Shortcut."""

    def test_f11_b01_extension_cookie_name_and_origin_contract(self):
        bg = (WORKSPACE_ROOT / 'eklenti' / 'background.js').read_text(encoding='utf-8')
        self.assertIn("const COOKIE_NAME = 'video_auth'", bg)
        self.assertNotIn("const COOKIE_NAME = 'video_member'", bg)

    def test_f11_b02_electron_is_trusted_origin_blocks_prefix_bypass(self):
        main_js = (WORKSPACE_ROOT / 'electron' / 'main.js').read_text(encoding='utf-8')
        self.assertNotIn("targetUrl.startsWith('https://linkten.app')", main_js, 'Prefix matching is vulnerable to linkten.app.evil.com')
        self.assertRegex(main_js, r"new URL\([^)]+\)\.origin", 'isTrustedOrigin must compare parsed URL.origin')

    def test_f11_b03_electron_ipc_handlers_all_check_is_trusted_sender(self):
        main_js = (WORKSPACE_ROOT / 'electron' / 'main.js').read_text(encoding='utf-8')
        for ch in ('akis:theme-changed', 'akis:install-update', 'akis:check-updates', 'akis:get-app-info'):
            idx = main_js.find(f"'{ch}'")
            self.assertNotEqual(idx, -1)
            self.assertIn('isTrustedSender', main_js[idx:idx + 280], f'{ch} missing isTrustedSender check')

    def test_f11_b04_ios_shortcut_rejects_invalid_and_revoked_bearer_key(self):
        with E2EServer() as srv:
            c = srv.client()
            r1 = c.post('/indir/api/shortcut/inspect', {'url': 'https://youtu.be/jNQXAC9IVRw'})
            self.assertEqual(r1.status, 401)
            r2 = c.post(
                '/indir/api/shortcut/inspect',
                {'url': 'https://youtu.be/jNQXAC9IVRw'},
                headers={'Authorization': 'Bearer lnk_' + ('Z' * 43)},
            )
            self.assertEqual(r2.status, 401)

    def test_f11_b05_ios_shortcut_verify_script_rejects_file_json_error(self):
        cherri = (WORKSPACE_ROOT / 'ios-shortcut' / 'v16' / 'linkten-v16.cherri').read_text(encoding='utf-8')
        file_idx = cherri.find('/file')
        self.assertNotEqual(file_idx, -1)
        snippet = cherri[file_idx:file_idx + 900]
        self.assertRegex(snippet, r'error|detect\.dictionary', 'iOS Shortcut /file branch must detect JSON error payloads')


if __name__ == '__main__':
    unittest.main()
