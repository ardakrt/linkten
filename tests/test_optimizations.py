import gzip
import os
import re
import secrets
import shutil
import time
import unittest
from pathlib import Path

os.environ.setdefault('SESSION_SECRET', 'test-secret-key-32-bytes-minimum!')
if not os.environ.get('DATA_DIR'):
    import atexit, tempfile
    _test_data_dir = tempfile.mkdtemp(prefix='linkten-test-')
    os.environ['DATA_DIR'] = _test_data_dir
    atexit.register(shutil.rmtree, _test_data_dir, ignore_errors=True)
os.environ.setdefault('AKIS_SKIP_WORKERS', '1')
import linkten.app as main_app
import linkten.spotify_media as spotify_media


class OptimizationTests(unittest.TestCase):
    def setUp(self):
        self.created_members = []
        self.created_jobs = []

    def tearDown(self):
        for jid in self.created_jobs:
            with main_app.lock:
                main_app.jobs.pop(jid, None)
            shutil.rmtree(main_app.DATA / jid, ignore_errors=True)
        for mid in self.created_members:
            if main_app.accounts.exists(mid):
                main_app.accounts.manage(mid, 'delete')

    def _make_member(self, prefix='opt'):
        email = f'{prefix}-{secrets.token_hex(4)}@example.com'
        pw = 'correct-horse-battery'
        mid = main_app.accounts.create(email, pw, approved=True)
        self.created_members.append(mid)
        return mid, email, pw

    def test_sqlite_indexes_and_cte_queries(self):
        with main_app.accounts.db(invalidate_cache=False) as db:
            idx_rows = {
                row['name']
                for row in db.execute("SELECT name FROM sqlite_master WHERE type='index'").fetchall()
            }
        expected_acc_idx = {
            'browser_sessions_expires',
            'job_metrics_status_created',
            'job_metrics_created',
            'email_codes_expires',
            'oauth_identities_member',
            'members_ban_active',
        }
        self.assertTrue(expected_acc_idx.issubset(idx_rows))

        with main_app.state.db() as jdb:
            jidx = {
                row[0]
                for row in jdb.execute("SELECT name FROM sqlite_master WHERE type='index'").fetchall()
            }
        self.assertIn('share_links_active', jidx)

        mid, _, _ = self._make_member('cte')
        rows = main_app.accounts.listing()
        self.assertTrue(any(r['id'] == mid for r in rows))
        stats = main_app.accounts.statistics()
        self.assertIn('totals', stats)
        self.assertIn('users', stats)
        self.assertIn('platforms', stats)

    def test_selective_cache_invalidation_and_lightweight_queries(self):
        m1, e1, pw1 = self._make_member('sel1')
        m2, e2, _ = self._make_member('sel2')
        p1 = main_app.accounts.profile(m1)
        p2 = main_app.accounts.profile(m2)
        self.assertEqual(p1['email'], e1)
        self.assertEqual(p2['email'], e2)
        self.assertIn(m1, main_app.accounts._profile_cache)
        self.assertIn(m2, main_app.accounts._profile_cache)

        # Read-only DB use keeps cache warm.
        with main_app.accounts.db(invalidate_cache=False):
            pass
        self.assertIn(m1, main_app.accounts._profile_cache)
        self.assertIn(m2, main_app.accounts._profile_cache)

        # Single-member write invalidates only m1, preserving m2.
        with main_app.accounts.db(member_id=m1) as db:
            db.execute('UPDATE members SET display_name = display_name WHERE id = ?', (m1,))
        self.assertNotIn(m1, main_app.accounts._profile_cache)
        self.assertIn(m2, main_app.accounts._profile_cache)

        self.assertEqual(main_app.accounts.member_email(m2), e2)
        self.assertEqual(main_app.accounts.download_history(m1, limit=2), ([], False))

        uname = f'optuser_{secrets.token_hex(3)}'
        tok1 = main_app.accounts.login(e1, pw1, False, 'test')
        main_app.accounts.update_profile(m1, tok1, {'action': 'name', 'display_name': 'Opt User', 'username': uname, 'bio': 'bio'})
        # Not public yet -> profile_public False
        self.assertFalse(main_app.accounts.public_avatar_info(uname)['profile_public'])
        main_app.accounts.update_profile(m1, tok1, {'action': 'visibility', 'profile_public': True, 'public_stats': False})
        info = main_app.accounts.public_avatar_info(uname)
        self.assertIsNotNone(info)
        self.assertTrue(info['profile_public'])
        self.assertEqual(info['id'], m1)

    def test_admit_work_count_budget_false_does_not_burn_hourly_limit(self):
        guest_owner = f'guest:{secrets.token_hex(6)}'
        with main_app.app.test_request_context('/indir/', environ_base={'REMOTE_ADDR': '198.51.100.42'}):
            for _ in range(12):
                main_app.ctx.admit_work(guest_owner, count_budget=False)

    def test_share_outlives_private_download_and_queue_cleanup(self):
        mid, email, pw = self._make_member('sharecap')
        token = main_app.accounts.login(email, pw, False, 'test')
        client = main_app.app.test_client()
        client.set_cookie('video_auth', token, path='/indir')
        jid = secrets.token_hex(16)
        self.created_jobs.append(jid)
        job_dir = main_app.DATA / jid
        job_dir.mkdir(parents=True, exist_ok=True)
        out_file = job_dir / 'video.mp4'
        out_file.write_bytes(b'ftypmp42' + b'\x00' * 32)
        now = time.time()
        with main_app.lock:
            main_app.jobs[jid] = {
                'id': jid,
                'owner': f'member:{mid}',
                'status': 'complete',
                'mode': 'video',
                'title': 'Short TTL Video',
                'file': out_file.name,
                'size': out_file.stat().st_size,
                'updated': now,
                '_expires_at': now + 300,
            }
        res = client.post(f'/indir/api/jobs/{jid}/share', json={})
        self.assertEqual(res.status_code, 201, res.get_data(as_text=True))
        payload = res.get_json()
        self.assertAlmostEqual(payload['expires_at'], now + 86400, delta=10)
        self.assertEqual(main_app.jobs[jid]['_expires_at'], now + 300)
        self.assertEqual(client.post('/indir/api/queue/clear', json={}).status_code, 200)
        self.assertTrue(main_app.jobs[jid]['_queue_hidden'])
        self.assertIn(jid, main_app.state.shared_job_ids(now + 86399))
        self.assertNotIn(jid, main_app.state.shared_job_ids(now + 86415))
        main_app.jobs[jid]['_expires_at'] = now - 1
        main_app.sweep_expired_data()
        self.assertTrue(out_file.exists())
        self.assertEqual(client.get('/indir/api/jobs/' + jid + '/file').status_code, 404)
        self.assertEqual(client.get(payload['url'] + '/file').status_code, 200)
        share_tok = payload['token']
        client.delete(f'/indir/api/shares/{share_tok}')
        main_app.sweep_expired_data()
        self.assertFalse(out_file.exists())

    def test_cancel_preview_preserves_ready_folder(self):
        mid, email, pw = self._make_member('prevcancel')
        token = main_app.accounts.login(email, pw, False, 'test')
        client = main_app.app.test_client()
        client.set_cookie('video_auth', token, path='/indir')
        jid = secrets.token_hex(16)
        self.created_jobs.append(jid)
        job_dir = main_app.DATA / jid
        job_dir.mkdir(parents=True, exist_ok=True)
        marker = job_dir / 'keep.txt'
        marker.write_text('keep', encoding='utf-8')
        with main_app.lock:
            main_app.jobs[jid] = {
                'id': jid,
                'owner': f'member:{mid}',
                'status': 'ready',
                '_action': 'preview',
                'updated': time.time(),
            }
        res = client.post(f'/indir/api/jobs/{jid}/cancel', json={})
        self.assertIn(res.status_code, (200, 202))
        self.assertTrue(marker.is_file())
        with main_app.lock:
            self.assertTrue(main_app.jobs[jid]['cancel_requested'])

    def test_empty_queue_archive_returns_404(self):
        mid, email, pw = self._make_member('emptyzip')
        token = main_app.accounts.login(email, pw, False, 'test')
        client = main_app.app.test_client()
        client.set_cookie('video_auth', token, path='/indir')
        res = client.get('/indir/api/queue/archive?ids=' + ('0' * 32))
        self.assertEqual(res.status_code, 404)

    def test_spotify_clear_match_cache(self):
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            cache_dir = Path(tmp)
            spotify_id = 'track123456'
            youtube_id = 'dQw4w9WgXcQ'
            spotify_media.save_cached_match(cache_dir, spotify_id, youtube_id, 'Test Artist - Test Song', 180)
            self.assertIsNotNone(spotify_media.get_cached_match(cache_dir, spotify_id))
            spotify_media.clear_match_cache(cache_dir)
            self.assertIsNone(spotify_media.get_cached_match(cache_dir, spotify_id))

    def test_static_asset_hashes_and_gz_files_in_sync(self):
        root = main_app.ROOT
        index_text = (root / 'static' / 'index.html').read_text(encoding='utf-8')
        sw_text = (root / 'static' / 'sw.js').read_text(encoding='utf-8')
        admin_text = (root / 'admin_assets' / 'admin.html').read_text(encoding='utf-8')

        for asset in ('style.css', 'result.css', 'home.css', 'app.js', 'common.js', 'enhancements.js', 'extras.js', 'preparation.js'):
            m = re.search(r'static/' + re.escape(asset) + r'\?v=\d+', index_text)
            self.assertIsNotNone(m, f'{asset} missing in index.html')
            self.assertIn(m.group(0), sw_text, f'{asset} version mismatch in sw.js')
            raw_path = root / 'static' / asset
            gz_path = root / 'static' / (asset + '.gz')
            self.assertTrue(gz_path.is_file(), f'missing {gz_path.name}')
            self.assertEqual(gzip.decompress(gz_path.read_bytes()), raw_path.read_bytes())

        for asset in ('admin.css', 'admin.js'):
            m = re.search(r'admin/assets/' + re.escape(asset) + r'\?v=\d+', admin_text)
            self.assertIsNotNone(m, f'{asset} missing in admin.html')
            raw_path = root / 'admin_assets' / asset
            gz_path = root / 'admin_assets' / (asset + '.gz')
            self.assertTrue(gz_path.is_file(), f'missing {gz_path.name}')
            self.assertEqual(gzip.decompress(gz_path.read_bytes()), raw_path.read_bytes())

    def test_links_check_endpoint_detects_history_and_queue(self):
        mid, email, pw = self._make_member('linkcheck')
        token = main_app.accounts.login(email, pw, False, 'test')
        client = main_app.app.test_client()
        client.set_cookie('video_auth', token, path='/indir')
        hist_url = 'https://www.youtube.com/watch?v=jNQXAC9IVRw'
        queue_url = 'https://vimeo.com/123456789'
        fresh_url = 'https://youtu.be/dQw4w9WgXcQ'
        # Seed history item & active queued job
        h_jid = secrets.token_hex(16)
        main_app.accounts.record_download(mid, h_jid, {
            'title': 'Me at the zoo',
            'platform': 'YouTube',
            'url': hist_url,
            'quality': 720,
            'size': 2048,
            'mode': 'video',
        })
        q_jid = secrets.token_hex(16)
        self.created_jobs.append(q_jid)
        with main_app.lock:
            main_app.jobs[q_jid] = {
                'id': q_jid,
                'owner': f'member:{mid}',
                'status': 'ready',
                'url': queue_url,
                'title': 'Vimeo Sample',
                'updated': time.time(),
            }
        res = client.post('/indir/api/links/check', json={
            'urls': [hist_url, queue_url, fresh_url, 'not-a-valid-url'],
        })
        self.assertEqual(res.status_code, 200, res.get_data(as_text=True))
        matches = res.get_json()['matches']
        self.assertIn(hist_url, matches)
        self.assertTrue(matches[hist_url]['in_history'])
        self.assertFalse(matches[hist_url]['in_queue'])
        self.assertEqual(matches[hist_url]['title'], 'Me at the zoo')
        self.assertIn(queue_url, matches)
        self.assertTrue(matches[queue_url]['in_queue'])
        self.assertNotIn(fresh_url, matches)

    def test_playwright_visual_trim_scrubber_and_multi_link_composer(self):
        from tests.e2e.harness import BrowserSession, E2EServer, make_b64_oauth_token
        with E2EServer() as srv:
            c = srv.client()
            tok = make_b64_oauth_token({
                'aud': srv.google_client_id,
                'sub': 'sub-opt-ui-1',
                'email': 'opt_ui_user@example.com',
                'email_verified': 'true',
                'name': 'Opt UI User',
            })
            self.assertEqual(c.login_google(access_token=tok).status, 200)
            with BrowserSession(srv) as br:
                br.transfer_cookies_from(c)
                br.goto('/')
                br.page.wait_for_selector('#url')

                # Feature 1: Visual trim timeline scrubber + chapter chip + two-way input sync
                br.page.fill('#url', 'https://www.youtube.com/watch?v=CHAPTERSU01')
                br.page.click('#inspectButton')
                br.page.wait_for_selector('#qualityOptions button', timeout=10000)
                if br.page.locator('#downloadTuning').count() and not br.page.locator('#downloadTuning').evaluate('el => el.open'):
                    br.page.locator('#downloadTuning > summary').click()
                if br.page.locator('#trimOptions').count() and not br.page.locator('#trimOptions').evaluate('el => el.open'):
                    br.page.locator('#trimOptions > summary').click()
                br.page.wait_for_selector('#trimTimelineWrap:not([hidden])', timeout=5000)
                self.assertGreaterEqual(br.page.locator('#trimChapterTicks .trim-chapter-tick').count(), 2)
                br.page.locator('#chapterList button').nth(1).click()
                self.assertEqual(br.page.input_value('#clipStart'), '30')
                self.assertEqual(br.page.input_value('#clipEnd'), '120')
                self.assertIn('0:30', br.page.locator('#trimRangeSummary').inner_text())
                br.page.locator('#trimResetButton').click()
                self.assertEqual(br.page.input_value('#clipStart'), '')
                self.assertEqual(br.page.input_value('#clipEnd'), '')

                # Keyboard slider adjustment on start handle
                br.page.locator('#trimHandleStart').focus()
                br.page.keyboard.press('Shift+ArrowRight')
                self.assertEqual(br.page.input_value('#clipStart'), '5')

                # Feature 3: Multi-link input opens smart batch composer, deduplicates, and queues
                multi_text = (
                    'https://www.youtube.com/watch?v=jNQXAC9IVRw\n'
                    'https://www.youtube.com/watch?v=jNQXAC9IVRw\n'
                    'https://vimeo.com/123456789\n'
                )
                br.page.fill('#url', multi_text)
                br.page.wait_for_selector('#bulkComposer:not([hidden])', timeout=5000)
                self.assertEqual(br.page.locator('#bulkList .bulk-row').count(), 2)
                self.assertIn('1 tekrar çıkarıldı', br.page.locator('#bulkMeta').inner_text())
                br.page.locator('#bulkEnqueueBtn').click()
                br.page.wait_for_selector('#bulkComposer', state='hidden', timeout=5000)
                br.page.wait_for_selector('#batchQueue:not([hidden])', timeout=5000)
                self.assertGreaterEqual(br.page.locator('#batchItems > *, #previousItems > *').count(), 2)

    def test_shortcut_prewarm_and_reusable_remote_and_auto_jobs(self):
        import linkten.shortcut_pipeline as shortcut_pipeline
        from linkten.remote_worker import RemoteWorkerContext
        import tempfile

        with tempfile.TemporaryDirectory() as tmp:
            old_data = os.environ.get('AKIS_WORKER_DATA_DIR')
            os.environ['AKIS_WORKER_DATA_DIR'] = tmp
            try:
                rw_ctx = RemoteWorkerContext()
                self.assertGreater(rw_ctx.PREWARM_MAX_SECONDS, 0)
                rw_ctx.worker_thread = type('Alive', (), {'is_alive': lambda _s: True})()
                self.assertTrue(shortcut_pipeline.prewarm_active(rw_ctx))
            finally:
                if old_data is None:
                    os.environ.pop('AKIS_WORKER_DATA_DIR', None)
                else:
                    os.environ['AKIS_WORKER_DATA_DIR'] = old_data

        # Verify remote_client resolves _deferred_choice on inspect completion without stalling
        from types import SimpleNamespace
        from linkten.remote_client import RemoteWorkerClient
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            jid = secrets.token_hex(16)
            (data_dir / jid).mkdir(parents=True, exist_ok=True)
            chained = []
            saved = []
            fake_ctx = SimpleNamespace(
                lock=main_app.lock,
                DATA=data_dir,
                ACTIVE=main_app.ACTIVE,
                MAX_BYTES=main_app.MAX_BYTES,
                TTL=3600,
                SizeLimitError=main_app.SizeLimitError,
                Cancelled=main_app.Cancelled,
                TransientError=main_app.TransientError,
                DownloadError=main_app.DownloadError,
                JoinPrompt=main_app.JoinPrompt,
                oci_downloads=None,
                _ephemeral_cookies={},
                check_job_access=lambda _j: None,
                clear_ephemeral_cookies=lambda _id: None,
                state=SimpleNamespace(save=lambda j: saved.append(dict(j))),
                accounts=SimpleNamespace(finish_job=lambda *_a, **_k: None),
                process=lambda target_id, action: chained.append((target_id, action)),
            )
            job = {
                'id': jid,
                'owner': 'member:test',
                'platform': 'Instagram',
                'status': 'inspecting',
                '_started': time.monotonic(),
                'timings': {},
                '_instant_menu': True,
                '_deferred_choice': True,
                '_deferred_mode': 'video',
                '_deferred_shortcut_short': 720,
                '_deferred_watermark': False,
            }
            rw = RemoteWorkerClient('http://127.0.0.1:19999', 'tok', main_app.app.logger)
            call_seq = {'n': 0}
            def fake_req(method, path, payload=None, timeout=15.0):
                call_seq['n'] += 1
                if method == 'POST' and path == '/worker/jobs':
                    return 202, {'ok': True}
                return 200, {
                    'status': 'ready',
                    'title': 'IG Reel',
                    'duration': 15.0,
                    'qualities': ['best', 720, 1080],
                    'quality_labels': {'720p': 720, '1080p': 1080},
                    'audio_available': True,
                    'timings': {'inspect': 0.5},
                }
            rw._request_json = fake_req
            rw.run_job(fake_ctx, job, jid, data_dir / jid, 'inspect')
            self.assertEqual(chained, [(jid, 'download')])
            self.assertEqual(job['status'], 'downloading')
            self.assertEqual(job['quality'], 720)
            self.assertEqual(job['mode'], 'video')

            # Verify _find_reusable_job matches fresh remote 'ready' jobs and shortcut_auto jobs
            from linkten.job_routes import _find_reusable_job
            reuse_ctx = SimpleNamespace(
                DATA=data_dir,
                ACTIVE=main_app.ACTIVE,
                time=time,
                remote_worker=SimpleNamespace(enabled=lambda: True),
                job_expired=lambda _j: False,
                job_output_exists=lambda _j, _d: True,
                state=SimpleNamespace(save=lambda j: saved.append(dict(j))),
            )
            remote_ready_job = {
                'id': 'remote1234',
                '_cache_key': 'k-remote',
                'selected_video': 1,
                'status': 'ready',
                'include_photos': False,
                'select_quality': True,
                '_photo_choice': False,
                'updated': time.time(),
                'timings': {'remote_worker': True},
            }
            auto_complete_job = {
                'id': 'auto5678',
                '_cache_key': 'k-auto',
                '_shortcut_auto_mode': 'smart',
                'selected_video': 1,
                'mode': 'video',
                'ios_compatible': True,
                'include_photos': False,
                'status': 'complete',
            }
            with main_app.app.app_context():
                res_r, code_r = _find_reusable_job(
                    reuse_ctx, [remote_ready_job], 'k-remote', None, 'video', True,
                    False, True, {}, client_version=16,
                )
                self.assertEqual(code_r, 202)
                self.assertEqual(res_r.get_json()['id'], 'remote1234')

                res_a, code_a = _find_reusable_job(
                    reuse_ctx, [auto_complete_job], 'k-auto', None, 'video', True,
                    False, False, {}, client_version=16, shortcut_auto='smart',
                )
                self.assertEqual(code_a, 202)
                self.assertEqual(res_a.get_json()['id'], 'auto5678')

        # Verify complete_remote_upload retires write_par synchronously and checks authoritative HEAD metadata
        import threading
        from linkten.job_state import JobState
        from linkten.oci_downloads import OciDownloads
        with tempfile.TemporaryDirectory() as tmp_oci:
            retired_done = threading.Event()
            tmp_state = JobState(Path(tmp_oci) / 'oci.sqlite3')
            try:
                fake_oci = OciDownloads(tmp_state, 'b', 1024 * 1024, main_app.app.logger)
                def slow_delete(action, target, *_ok):
                    if action == 'delete_link':
                        time.sleep(0.05)
                        retired_done.set()
                fake_oci._delete = slow_delete
                fake_oci._report = lambda *_a: None
                fake_oci._call = lambda op, **kw: (
                    {'size': 1234, 'content_type': 'video/mp4', 'content_disposition': 'attachment; filename="ok.mp4"'}
                    if op == 'head_object' else {}
                )
                ok = fake_oci.complete_remote_upload('job-sync-par', 'obj-sync-par', 'par-id-1', 1234, time.time() + 60)
                self.assertTrue(ok)
                self.assertTrue(retired_done.is_set())
            finally:
                if tmp_state._conn:
                    tmp_state._conn.close()

    def test_prepack_photos_zip_builds_valid_archive(self):
        import zipfile
        import tempfile
        from linkten.media import prepack_photos_zip

        with tempfile.TemporaryDirectory() as tmp:
            jdir = Path(tmp)
            for idx in range(3):
                (jdir / f'photo-{idx}.jpg').write_bytes(b'jpeg-' + bytes([48 + idx]))
            zpath = prepack_photos_zip(jdir, 3)
            self.assertIsNotNone(zpath)
            self.assertTrue(zpath.is_file())
            with zipfile.ZipFile(zpath, 'r') as zf:
                self.assertEqual(zf.namelist(), ['LINKTEN-01.jpg', 'LINKTEN-02.jpg', 'LINKTEN-03.jpg'])


if __name__ == '__main__':
    unittest.main()
