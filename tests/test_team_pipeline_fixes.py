"""Regression tests for pipeline, OCI storage, remote worker, and media fixes."""
import http.client
from http.server import ThreadingHTTPServer
import io
import json
import logging
import math
import os
from pathlib import Path
import queue
import socket
import subprocess
import tempfile
import threading
import time
import unittest
from unittest.mock import MagicMock, patch
import urllib.error
import urllib.request
import zipfile

os.environ.setdefault('SESSION_SECRET', 'test-secret-team-pipeline-0123456789')
if not os.environ.get('DATA_DIR'):
    import atexit
    import shutil
    _test_data_dir = tempfile.mkdtemp(prefix='linkten-pipeline-test-')
    os.environ['DATA_DIR'] = _test_data_dir
    atexit.register(shutil.rmtree, _test_data_dir, ignore_errors=True)
os.environ['AKIS_SKIP_WORKERS'] = '1'

import linkten.accounts as accounts_mod
import linkten.app as video_app
import linkten.avatar_media as avatar_media
from linkten.download_errors import DownloadError
from linkten.job_routes import _find_reusable_job, _sanitize_search_track
from linkten.job_state import JobQueue, JobState
import linkten.media as media_mod
from linkten.media_pipeline import register_media_pipeline
from linkten.oci_downloads import OciDownloads
import linkten.photo_extract as photo_extract
from linkten.process_runner import _dir_size_bytes, register_process_runner
from linkten.remote_client import RemoteWorkerClient, RemoteWorkerUnavailable
import linkten.remote_worker as remote_worker
from linkten.reuse import reuse_output
import linkten.spotify_media as spotify_media


class OciDownloadsFixTests(unittest.TestCase):
    def _make_store(self, tmpdir, bucket='test-bucket'):
        state = JobState(Path(tmpdir) / 'oci.db')
        return state, OciDownloads(state, bucket, 1024 * 1024, logging.getLogger('test-oci'), socket_path='/nonexistent/oci.sock')

    def test_enabled_reflects_bucket(self):
        with tempfile.TemporaryDirectory() as tmp:
            _, s1 = self._make_store(tmp, 'my-bucket')
            _, s2 = self._make_store(tmp, '')
            self.assertTrue(s1.enabled())
            self.assertFalse(s2.enabled())

    def test_purge_expired_deletes_uncompleted_remote_reservations(self):
        with tempfile.TemporaryDirectory() as tmp:
            state, store = self._make_store(tmp)
            calls = []

            def fake_call(action, *, fd=None, **details):
                calls.append((action, dict(details)))
                if action == 'write_link':
                    return {'id': 'par-write-1', 'url': 'https://objectstorage.eu-frankfurt-1.oraclecloud.com/p/x/n/n/b/b/o/o'}
                return {}

            with patch.object(store, '_call', side_effect=fake_call):
                job_id = 'a' * 32
                info = store.prepare_remote_upload(job_id, 'video.mp4', time.time() + 60)
                self.assertIsNotNone(info)
                # Force reservation row to be expired and uncompleted (bytes=0, uploaded=0)
                with state.db() as db:
                    db.execute("UPDATE oci_downloads SET bytes=0, uploaded=0, expires=? WHERE job_id=?", (time.time() - 5, job_id))
                store.purge_expired()

            actions = [a for a, _ in calls]
            self.assertIn('delete_object', actions)
            with state.db() as db:
                rows = db.execute('SELECT * FROM oci_downloads').fetchall()
            self.assertEqual(rows, [])

    def test_upload_failure_deletes_object_and_reservation_row(self):
        with tempfile.TemporaryDirectory() as tmp:
            state, store = self._make_store(tmp)
            src = Path(tmp) / 'video.mp4'
            src.write_bytes(b'x' * 128)
            calls = []

            def fake_call(action, *, fd=None, **details):
                calls.append((action, dict(details)))
                if action == 'upload':
                    raise OSError('upload boom')
                return {}

            with patch.object(store, '_call', side_effect=fake_call):
                ok = store.upload('b' * 32, src, time.time() + 300, 'video/mp4', 'attachment; filename="a.mp4"')
            self.assertFalse(ok)
            self.assertIn('delete_object', [a for a, _ in calls])
            with state.db() as db:
                self.assertEqual(db.execute('SELECT COUNT(*) FROM oci_downloads').fetchone()[0], 0)

    def test_prepare_remote_upload_caps_inflight_and_retries_pending_par_deletes(self):
        with tempfile.TemporaryDirectory() as tmp:
            with patch.dict(os.environ, {'OCI_MAX_INFLIGHT_REMOTE': '2', 'OCI_REMOTE_RESERVE_BYTES': '1024'}):
                state, store = self._make_store(tmp)
                fail_delete_once = {'failed': False}
                deleted_pars = []

                def fake_call(action, *, fd=None, **details):
                    if action == 'write_link':
                        return {'id': 'par-' + details['name'], 'url': 'https://objectstorage.eu-frankfurt-1.oraclecloud.com/p/x'}
                    if action == 'delete_link':
                        if not fail_delete_once['failed']:
                            fail_delete_once['failed'] = True
                            raise OSError('transient par delete error')
                        deleted_pars.append(details['name'])
                        return {}
                    return {}

                with patch.object(store, '_call', side_effect=fake_call):
                    exp = time.time() + 600
                    r1 = store.prepare_remote_upload('1' * 32, 'video.mp4', exp)
                    r2 = store.prepare_remote_upload('2' * 32, 'video.mp4', exp)
                    r3 = store.prepare_remote_upload('3' * 32, 'video.mp4', exp)
                    self.assertIsNotNone(r1)
                    self.assertIsNotNone(r2)
                    self.assertIsNone(r3)

                    # Completing r1 fails delete_link once (async), persisting to oci_pending_par_deletes
                    ok = store.complete_remote_upload('1' * 32, r1['name'], r1['write_par_id'], 500, exp)
                    self.assertTrue(ok)
                    # Wait briefly for async _retire_write_par to queue pending delete
                    deadline = time.monotonic() + 2.0
                    while time.monotonic() < deadline:
                        with state.db() as db:
                            if db.execute('SELECT COUNT(*) FROM oci_pending_par_deletes').fetchone()[0] > 0:
                                break
                        time.sleep(0.02)
                    # Now a slot freed up for r3
                    r3_retry = store.prepare_remote_upload('3' * 32, 'video.mp4', exp)
                    self.assertIsNotNone(r3_retry)
                    # purge_expired drains pending write PAR delete
                    store.purge_expired()

                self.assertIn(r1['write_par_id'], deleted_pars)
                with state.db() as db:
                    left = db.execute('SELECT COUNT(*) FROM oci_pending_par_deletes').fetchone()[0]
                self.assertEqual(left, 0)


class RemoteWorkerSecurityAndReliabilityTests(unittest.TestCase):
    def _make_ctx(self, tmpdir, *, max_queue=2):
        env = {
            'AKIS_WORKER_DATA_DIR': str(tmpdir),
            'YOUTUBE_PROXY': '',
        }
        with patch.dict(os.environ, env, clear=False):
            ctx = remote_worker.RemoteWorkerContext()
        ctx.work.maxsize = max_queue
        return ctx

    def test_valid_write_url_policy(self):
        with tempfile.TemporaryDirectory() as tmp:
            ctx = self._make_ctx(tmp)
            with patch.dict(os.environ, {}, clear=False):
                os.environ.pop('AKIS_ALLOW_LOOPBACK_WRITE_URL', None)
                self.assertFalse(ctx._valid_write_url('http://127.0.0.1:9000/put/a'))
                self.assertFalse(ctx._valid_write_url('http://[::1]:9000/put/a'))
                self.assertFalse(ctx._valid_write_url('https://console.eu-frankfurt-1.oraclecloud.com/p/secret'))
                self.assertFalse(ctx._valid_write_url('https://user@objectstorage.eu-frankfurt-1.oraclecloud.com/p/abc'))
                self.assertFalse(ctx._valid_write_url('https://objectstorage.eu-frankfurt-1.oraclecloud.com:8443/p/abc'))
                self.assertFalse(ctx._valid_write_url('https://objectstorage.eu-frankfurt-1.oraclecloud.com/not-par/abc'))
                self.assertTrue(ctx._valid_write_url('https://objectstorage.eu-frankfurt-1.oraclecloud.com/p/abc/n/ns/b/b/o/o'))
                self.assertTrue(ctx._valid_write_url('https://ns123.objectstorage.eu-frankfurt-1.oci.oraclecloud.com/p/abc/n/ns/b/b/o/o'))
            with patch.dict(os.environ, {'AKIS_ALLOW_LOOPBACK_WRITE_URL': '1'}):
                self.assertTrue(ctx._valid_write_url('http://127.0.0.1:9000/put/a'))

    def test_worker_http_validation_collision_and_queue_full(self):
        with tempfile.TemporaryDirectory() as tmp, \
             patch.dict(os.environ, {'AKIS_ALLOW_LOOPBACK_WRITE_URL': '1'}):
            ctx = self._make_ctx(tmp, max_queue=1)
            server = ThreadingHTTPServer(('127.0.0.1', 0), remote_worker.make_handler(ctx, 'tok-123'))
            port = server.server_address[1]
            t = threading.Thread(target=server.serve_forever, daemon=True)
            t.start()
            try:
                base = f'http://127.0.0.1:{port}'

                def raw_post(path, body_bytes, extra_headers=None):
                    headers = {
                        'Authorization': 'Bearer tok-123',
                        'Content-Type': 'application/json',
                    }
                    if extra_headers:
                        headers.update(extra_headers)
                    conn = http.client.HTTPConnection('127.0.0.1', port, timeout=5)
                    try:
                        conn.request('POST', path, body=body_bytes, headers=headers)
                        resp = conn.getresponse()
                        return resp.status, json.loads(resp.read().decode())
                    finally:
                        conn.close()

                # Malformed JSON -> 400
                st, _ = raw_post('/worker/jobs', b'{bad')
                self.assertEqual(st, 400)
                # Non-dict JSON -> 400
                st, _ = raw_post('/worker/jobs', b'[1, 2, 3]')
                self.assertEqual(st, 400)

                # Oversized Content-Length -> 413 (raw socket to avoid sending 9 MiB)
                with socket.create_connection(('127.0.0.1', port), timeout=5) as sock:
                    sock.sendall(
                        b'POST /worker/jobs HTTP/1.1\r\nHost: 127.0.0.1\r\n'
                        b'Authorization: Bearer tok-123\r\n'
                        b'Content-Length: 9999999\r\nConnection: close\r\n\r\n'
                    )
                    head = sock.recv(512).decode('latin-1', 'replace')
                self.assertIn('413', head.splitlines()[0])

                # Active job collision -> 409 without touching disk
                active_jid = 'a' * 32
                ctx.jobs[active_jid] = {'id': active_jid, 'status': 'downloading', 'updated': time.time()}
                st, _ = raw_post('/worker/jobs', json.dumps({
                    'job_id': active_jid, 'action': 'inspect',
                    'job': {'url': 'https://youtu.be/dQw4w9WgXcQ', 'platform': 'YouTube'},
                }).encode())
                self.assertEqual(st, 409)
                self.assertFalse((ctx.DATA / active_jid).exists())

                # Queue full -> 503 without creating job directory
                ctx.work.put_nowait(('f' * 32, 'inspect'))
                new_jid = 'b' * 32
                st, _ = raw_post('/worker/jobs', json.dumps({
                    'job_id': new_jid, 'action': 'inspect',
                    'job': {'url': 'https://youtu.be/dQw4w9WgXcQ', 'platform': 'YouTube'},
                }).encode())
                self.assertEqual(st, 503)
                self.assertFalse((ctx.DATA / new_jid).exists())
                self.assertNotIn(new_jid, ctx.jobs)

                # Non-finite wait query parameter on GET does not crash
                conn = http.client.HTTPConnection('127.0.0.1', port, timeout=5)
                try:
                    conn.request('GET', f'/worker/jobs/{active_jid}?wait=nan', headers={'Authorization': 'Bearer tok-123'})
                    resp = conn.getresponse()
                    self.assertEqual(resp.status, 200)
                    resp.read()
                finally:
                    conn.close()
            finally:
                server.shutdown()
                server.server_close()

    def test_remote_upload_file_handles_oserror_and_cancellation(self):
        with tempfile.TemporaryDirectory() as tmp:
            ctx = self._make_ctx(tmp)
            fpath = Path(tmp) / 'video.mp4'
            fpath.write_bytes(b'data')
            job = {
                'id': 'c' * 32,
                'title': 'Test Video',
                'mode': 'video',
                '_remote_write_url': 'https://objectstorage.eu-frankfurt-1.oraclecloud.com/p/abc',
                'cancel_requested': False,
            }
            with patch('linkten.remote_worker.subprocess.Popen', side_effect=FileNotFoundError('curl missing')):
                self.assertFalse(ctx.remote_upload_file(job, fpath))

            fake_proc = MagicMock()
            fake_proc.pid = None
            fake_proc.poll.return_value = None
            fake_proc.stdin = MagicMock()
            fake_proc.stdout = MagicMock()
            fake_proc.stderr = MagicMock()
            fake_proc.communicate.return_value = (b'', b'')
            job2 = dict(job, cancel_requested=True)
            with patch('linkten.remote_worker.subprocess.Popen', return_value=fake_proc):
                with self.assertRaises(remote_worker.Cancelled):
                    ctx.remote_upload_file(job2, fpath)
                fake_proc.kill.assert_called()


class RemoteClientFixTests(unittest.TestCase):
    def test_enabled_enforces_https_unless_loopback_or_opt_in(self):
        log = logging.getLogger('test-rc')
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop('AKIS_ALLOW_INSECURE_REMOTE_WORKER', None)
            self.assertFalse(RemoteWorkerClient('http://10.0.0.5:8765', 'tok', log).enabled())
            self.assertTrue(RemoteWorkerClient('http://127.0.0.1:8765', 'tok', log).enabled())
            self.assertTrue(RemoteWorkerClient('https://worker.example.com', 'tok', log).enabled())
        with patch.dict(os.environ, {'AKIS_ALLOW_INSECURE_REMOTE_WORKER': '1'}):
            self.assertTrue(RemoteWorkerClient('http://10.0.0.5:8765', 'tok', log).enabled())

    def test_poll_retries_transient_error_and_cancels_on_404_when_cancelled(self):
        with tempfile.TemporaryDirectory() as tmp:
            client = RemoteWorkerClient('https://worker.example.com', 'tok', logging.getLogger('test-rc'))
            ctx = MagicMock()
            ctx.lock = threading.Lock()
            ctx.Cancelled = type('Cancelled', (Exception,), {})
            ctx.DATA = Path(tmp)
            ctx.TTL = 3600
            ctx.oci_downloads = None
            ctx._ephemeral_cookies = {}
            ctx.state = MagicMock()
            ctx.accounts = MagicMock()
            ctx.job_cv = MagicMock()
            jid_a = 'a' * 32
            dir_a = Path(tmp) / jid_a
            dir_a.mkdir()
            job_a = {'id': jid_a, 'owner': 'member:1', 'platform': 'YouTube', 'url': 'https://youtu.be/abc', 'status': 'inspecting', 'timings': {}, '_started': time.monotonic()}
            ctx.jobs = {jid_a: job_a}
            ctx.check_job_access = lambda j: None

            # 1) Retry transient 503 then succeed
            calls = {'n': 0}

            def flaky_req(method, path, payload=None, timeout=15):
                if method == 'POST' and path == '/worker/jobs':
                    return 202, {'ok': True}
                if method == 'GET' and path.startswith('/worker/jobs/'):
                    calls['n'] += 1
                    if calls['n'] == 1:
                        raise RemoteWorkerUnavailable('503')
                    return 200, {'status': 'ready', 'title': 'Recovered', 'qualities': [720], 'estimates': {}}
                return 200, {}

            with patch.object(client, '_request_json', side_effect=flaky_req), \
                 patch('linkten.remote_client.time.sleep', return_value=None):
                client.run_job(ctx, job_a, jid_a, dir_a, 'inspect')
            self.assertEqual(job_a['title'], 'Recovered')
            self.assertEqual(calls['n'], 2)

            # 2) HTTP 404 while cancel_requested=True raises ctx.Cancelled (no fallback)
            jid_b = 'b' * 32
            dir_b = Path(tmp) / jid_b
            dir_b.mkdir()
            job_b = {'id': jid_b, 'owner': 'member:1', 'platform': 'YouTube', 'url': 'https://youtu.be/abc', 'status': 'inspecting', 'timings': {}, 'cancel_requested': False, '_started': time.monotonic()}
            ctx.jobs[jid_b] = job_b

            def cancel_on_poll(method, path, payload=None, timeout=15):
                if method == 'POST' and path == '/worker/jobs':
                    return 202, {'ok': True}
                job_b['cancel_requested'] = True
                return 404, {'error': 'gone'}

            with patch.object(client, '_request_json', side_effect=cancel_on_poll):
                with self.assertRaises(ctx.Cancelled):
                    client.run_job(ctx, job_b, jid_b, dir_b, 'inspect')

    def test_fallback_syncs_metadata_before_download_details_and_picks_video_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            client = RemoteWorkerClient('https://worker.example.com', 'tok', logging.getLogger('test-rc'))
            jid = 'd' * 32
            jdir = Path(tmp) / jid
            jdir.mkdir()
            ctx = MagicMock()
            ctx.lock = threading.Lock()
            ctx.Cancelled = type('Cancelled', (Exception,), {})
            ctx.DATA = Path(tmp)
            ctx.TTL = 3600
            ctx._ephemeral_cookies = {}
            ctx.job_cv = MagicMock()
            ctx.state = MagicMock()
            ctx.accounts = MagicMock()
            ctx.check_job_access = lambda j: None
            job = {
                'id': jid, 'owner': 'member:1', 'platform': 'YouTube', 'url': 'https://youtu.be/abc',
                'status': 'downloading', 'mode': 'video', 'quality': 720, 'timings': {},
                '_started': time.monotonic(),
            }
            ctx.jobs = {jid: job}
            uploaded = {}
            oci_mock = MagicMock()
            oci_mock.enabled.return_value = True
            oci_mock.prepare_remote_upload.return_value = {
                'name': f'akis/{jid}/video.mp4',
                'write_url': 'https://objectstorage.eu-frankfurt-1.oraclecloud.com/p/w',
                'write_par_id': 'par-w',
            }

            def fake_upload(job_id, target, expires, mime, disp):
                uploaded['target'] = target.name
                uploaded['disp'] = disp
                return True

            oci_mock.upload.side_effect = fake_upload
            ctx.oci_downloads = oci_mock

            def fake_req(method, path, payload=None, timeout=15):
                if method == 'POST':
                    return 202, {'ok': True}
                if method == 'GET':
                    return 200, {
                        'status': 'complete', 'title': 'Remote Fresh Title', 'mode': 'video',
                        'size': 10, '_oci_uploaded': False,
                        'artifacts': ['subtitle.srt', 'video.mp4'],
                    }
                return 200, {}

            def fake_artifact(job_id, filename, dest_path, timeout=300.0):
                dest_path.parent.mkdir(parents=True, exist_ok=True)
                dest_path.write_bytes(b'0123456789')

            with patch.object(client, '_request_json', side_effect=fake_req), \
                 patch.object(client, '_download_artifact', side_effect=fake_artifact):
                client.run_job(ctx, job, jid, jdir, 'download')

            oci_mock.abort_remote_upload.assert_called_once()
            self.assertEqual(uploaded.get('target'), 'video.mp4')
            self.assertIn('Remote Fresh Title', uploaded.get('disp') or '')


class ProcessRunnerAndPipelineFixTests(unittest.TestCase):
    def test_dir_size_bytes_ignores_vanished_entries(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / 'keep.bin').write_bytes(b'12345')
            ghost = MagicMock()
            ghost.is_file.return_value = True
            ghost.stat.side_effect = FileNotFoundError('gone')
            real = root / 'keep.bin'
            fake_dir = MagicMock()
            fake_dir.iterdir.return_value = [ghost, real]
            self.assertEqual(_dir_size_bytes(fake_dir), 5)

    def test_spawn_process_cleans_up_broken_pipe_and_rotate_clears_youtube_meta_cache(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            warp_bin = root / 'warp-cli'
            warp_bin.write_text('stub', encoding='utf-8')
            ctx = MagicMock()
            ctx.YTDLP = '/bin/false'
            ctx.DENO = '/bin/false'
            ctx.FFMPEG = '/usr/bin'
            ctx.MAX_BYTES = 1000
            ctx.MEMBER_MAX_DURATION = 2700
            ctx.YOUTUBE_COOKIES = root / 'none.txt'
            ctx.YOUTUBE_PROXY = 'socks5://127.0.0.1:40000'
            ctx.YTDLP_WORKER_PYTHON = '/usr/bin/python3'
            ctx.DOWNLOAD_RATE = '64M'
            ctx.WARP_CLI = str(warp_bin)
            ctx.EXTRACTOR_POOL_SIZE = 1
            ctx._retire_primary_extractor = False
            ctx._extractor_gen = 0
            ctx._last_warp_rotation = None
            ctx._extractor_pool_lock = threading.Lock()
            ctx.extractor_lock = threading.RLock()
            ctx.warp_lock = threading.Lock()
            ctx._extractor_pool = []
            ctx.TransientError = type('TransientError', (Exception,), {})
            ctx.Cancelled = type('Cancelled', (Exception,), {})
            ctx.jobs = {}
            ctx.lock = threading.Lock()
            ctx.app.logger = MagicMock()
            ctx._meta_cache = {
                'yt_key': (time.monotonic(), {'id': '1'}, 'YouTube'),
                'ig_key': (time.monotonic(), {'id': '2'}, 'Instagram'),
            }
            ctx._clear_youtube_meta_cache = lambda: [
                ctx._meta_cache.pop(k, None)
                for k in list(ctx._meta_cache)
                if len(ctx._meta_cache[k]) >= 3 and ctx._meta_cache[k][2] == 'YouTube'
            ]
            register_process_runner(ctx)

            # Simulate BrokenPipeError on both reused primary and fresh respawned worker
            bad_proc = MagicMock()
            bad_proc.pid = 424242
            bad_proc._akis_gen = 0
            bad_proc.poll.return_value = None
            bad_proc.stdin = MagicMock()
            bad_proc.stdin.write.side_effect = BrokenPipeError('broken')
            bad_proc.stdout = MagicMock()
            fresh_bad = MagicMock()
            fresh_bad.pid = 424243
            fresh_bad.poll.return_value = None
            fresh_bad.stdin = MagicMock()
            fresh_bad.stdin.write.side_effect = BrokenPipeError('broken again')
            fresh_bad.stdout = MagicMock()
            ctx.extractor_worker = bad_proc
            with patch.object(ctx, '_start_extractor_proc', return_value=fresh_bad):
                with self.assertRaises(ValueError):
                    ctx._spawn_process([ctx.YTDLP, '--', 'https://youtu.be/x'], root, root / 'process.log', None, True, True)
            self.assertIsNone(ctx.extractor_worker)
            self.assertGreaterEqual(ctx.os.killpg.call_count, 2)

            # Simulate successful warp-cli rotate clearing YouTube meta cache
            ctx.subprocess.run.return_value = MagicMock(returncode=0, stdout='Status update: Connected\n')
            ctx.time.sleep = lambda _s: None
            with patch.object(ctx, 'warp_exit_ip', side_effect=['1.2.3.4', '5.6.7.8']):
                self.assertTrue(ctx.rotate_youtube_proxy(root, None))
            self.assertNotIn('yt_key', ctx._meta_cache)
            self.assertIn('ig_key', ctx._meta_cache)

    def test_job_queue_survives_purged_job_and_job_state_strips_observed_phase(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = JobState(Path(tmp) / 'jobs.db')
            jobs = {
                'a' * 32: {'id': 'a' * 32, 'owner': 'member:1', 'status': 'queued'},
                'b' * 32: {'id': 'b' * 32, 'owner': 'member:1', 'status': 'queued'},
            }
            q = JobQueue(jobs, state, maximum=8)
            q.put_nowait(('a' * 32, 'inspect'))
            q.put_nowait(('b' * 32, 'inspect'))
            # Purge 'a' * 32 from jobs dict before worker pops
            del jobs['a' * 32]
            got_id, got_action = q.get_inspection(timeout=1.0)
            self.assertEqual((got_id, got_action), ('b' * 32, 'inspect'))

            state.save({
                'id': 'c' * 32,
                'owner': 'member:1',
                'status': 'downloading',
                'updated': time.time(),
                '_started': 123.4,
                '_observed_process_phase': 'ffmpeg',
            })
            loaded = {j['id']: j for j in state.load()}
            self.assertNotIn('_started', loaded['c' * 32])
            self.assertNotIn('_observed_process_phase', loaded['c' * 32])

    def test_reuse_output_hardlinks_subtitles_on_oci_reuse_and_checks_select_quality(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            src_id = '1' * 32
            dst_id = '2' * 32
            (data / src_id).mkdir()
            (data / dst_id).mkdir()
            (data / src_id / 'subtitle.srt').write_text('1\n00:00:00,000 --> 00:00:01,000\nHi\n', encoding='utf-8')

            src_job = {
                'id': src_id, 'owner': 'member:1', 'status': 'complete',
                '_cache_key': 'yt:abc', 'quality': 720, 'mode': 'video',
                'subtitle_mode': 'srt', 'subtitle_lang': 'en', 'subtitle_file': 'subtitle.srt',
                '_oci_ready': True, 'size': 999, 'select_quality': False,
                'updated': time.time(),
            }
            jobs_map = {src_id: src_job}
            # Different select_quality must NOT match
            dst_mismatch = {
                'id': dst_id, 'owner': 'member:1', 'status': 'downloading',
                '_cache_key': 'yt:abc', 'quality': 720, 'mode': 'video',
                'subtitle_mode': 'srt', 'subtitle_lang': 'en', 'select_quality': True,
            }
            self.assertIsNone(reuse_output(dst_mismatch, jobs_map, data, lambda j: False, lambda j: 'mp4', 3600))

            # Matching select_quality reuses OCI output AND hardlinks subtitle.srt
            dst_ok = dict(dst_mismatch, select_quality=False)
            reused = reuse_output(dst_ok, jobs_map, data, lambda j: False, lambda j: 'mp4', 3600)
            self.assertIsNotNone(reused)
            self.assertTrue((data / dst_id / 'subtitle.srt').is_file())
            self.assertEqual(reused.get('subtitle_file'), 'subtitle.srt')

    def test_complete_image_job_shortcut_prepacks_zip_without_nameerror(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            jid = 'e' * 32
            jdir = data / jid
            jdir.mkdir()
            ctx = MagicMock()
            ctx.DATA = data
            ctx.SPOTIFY_CACHE_DIR = data
            ctx.TTL = 3600
            ctx.WORKER_COUNT = 2
            ctx.GUEST_DISK_BYTES = 300 * 1024 * 1024
            ctx.IS_REMOTE_WORKER = False
            ctx.lock = threading.Lock()
            ctx.oci_downloads = MagicMock()
            ctx.state = MagicMock()
            ctx.accounts = MagicMock()
            ctx.job_cv = MagicMock()
            ctx._ephemeral_cookies = {}
            ctx.check_job_access = lambda j: None
            ctx._grant_nginx_access = lambda *a, **kw: None
            prepack_called = threading.Event()
            ctx.jobs = {
                jid: {
                    'id': jid, 'owner': 'member:1', 'status': 'downloading',
                    'title': 'Album', '_client_version': '3.0', 'timings': {},
                    '_started': time.monotonic(),
                }
            }
            register_media_pipeline(ctx)
            with patch('linkten.media_pipeline.prepack_photos_zip', side_effect=lambda *a, **kw: prepack_called.set()):
                ctx._complete_image_job(ctx.jobs[jid], jid, jdir, [{'index': 0, 'size': 1024}], title='Album')
                self.assertEqual(ctx.jobs[jid]['status'], 'complete')
                self.assertTrue(prepack_called.wait(timeout=2.0))


class JobRoutesFixTests(unittest.TestCase):
    def setUp(self):
        self.app = video_app.app
        self.base = video_app.BASE
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp_dir.cleanup)
        self.root = Path(self.tmp_dir.name)
        self.store = accounts_mod.Accounts(self.root / 'members.sqlite3')
        self.uid = self.store.create('pipeline-fixes@example.com', 'pipeline-test-password', True)
        self.owner = 'member:' + self.uid
        self.client = self.app.test_client()
        self.saved_jobs = dict(video_app.jobs)
        video_app.jobs.clear()
        for attr, val in (
            ('accounts', self.store),
            ('DATA', self.root),
            ('NGINX_ACCEL', False),
            ('state', JobState(self.root / 'jobs.sqlite3')),
        ):
            p = patch.object(video_app, attr, val)
            p.start()
            self.addCleanup(p.stop)
        p_auth = patch.object(self.store, 'authenticate', return_value={'id': self.uid, 'remember': False})
        p_auth.start()
        self.addCleanup(p_auth.stop)

    def tearDown(self):
        with video_app.lock:
            video_app.jobs.clear()
            video_app.jobs.update(self.saved_jobs)

    def test_non_dict_json_returns_400(self):
        jid = '1' * 32
        for path in (
            f'{self.base}/api/inspect',
            f'{self.base}/api/batch',
            f'{self.base}/api/queue/move',
            f'{self.base}/api/queue/clear',
            f'{self.base}/api/music/search',
            f'{self.base}/api/links/check',
            f'{self.base}/api/history/delete',
            f'{self.base}/api/jobs/{jid}/download',
            f'{self.base}/api/jobs/{jid}/retry',
            f'{self.base}/api/jobs/{jid}/preview',
        ):
            res = self.client.post(path, data='[1, 2, 3]', content_type='application/json')
            self.assertEqual(res.status_code, 400, f'{path} returned {res.status_code}')

    def test_queue_archive_deduplicates_names_and_enforces_per_owner_limit(self):
        jids = ['a' * 32, 'b' * 32, 'c' * 32]
        titles = ['Song', 'Song', 'Song (2)']
        with video_app.lock:
            for idx, (jid, title) in enumerate(zip(jids, titles)):
                d = self.root / jid
                d.mkdir(parents=True, exist_ok=True)
                (d / 'video.mp3').write_bytes(f'payload-{idx}'.encode())
                video_app.jobs[jid] = {
                    'id': jid, 'owner': self.owner, 'status': 'complete',
                    'platform': 'YouTube', 'url': f'https://youtu.be/test{idx}',
                    'title': title, 'mode': 'audio', 'audio_format': 'mp3',
                    'quality': 320, 'size': 10, 'updated': time.time(),
                    '_order': idx, '_expires_at': time.time() + 3600,
                }

        # Keep stream open without consuming to verify per-owner active archive limit
        resp1 = self.client.get(f'{self.base}/api/queue/archive?ids=' + ','.join(jids))
        self.assertEqual(resp1.status_code, 200)
        resp2 = self.client.get(f'{self.base}/api/queue/archive?ids=' + ','.join(jids))
        self.assertEqual(resp2.status_code, 429)

        raw_zip = resp1.get_data()
        resp1.close()
        with zipfile.ZipFile(io.BytesIO(raw_zip)) as zf:
            names = zf.namelist()
            self.assertEqual(len(names), 3)
            self.assertEqual(len(set(n.lower() for n in names)), 3)

        # After closing resp1, owner slot is released and a new archive succeeds
        resp3 = self.client.get(f'{self.base}/api/queue/archive?ids=' + ','.join(jids))
        self.assertEqual(resp3.status_code, 200)
        resp3.get_data()
        resp3.close()

    def test_dismiss_active_preview_and_clear_finished_guards(self):
        jid_prev = '1' * 32
        jid_done = '2' * 32
        fake_remote = MagicMock()
        fake_remote.enabled.return_value = True

        with video_app.lock:
            video_app.jobs[jid_prev] = {
                'id': jid_prev, 'owner': self.owner, 'status': 'complete',
                '_action': 'preview', 'updated': time.time(),
            }
            video_app.jobs[jid_done] = {
                'id': jid_done, 'owner': self.owner, 'status': 'complete',
                '_action': None, 'updated': time.time(),
            }

        with patch.object(video_app, 'remote_worker', fake_remote):
            # clear_finished must skip jid_prev because _action='preview', and clear jid_done + call cleanup_job
            res_clear = self.client.post(f'{self.base}/api/queue/clear', json={})
            self.assertEqual(res_clear.status_code, 200)
            self.assertEqual(res_clear.get_json()['count'], 1)
            self.assertIn(jid_prev, video_app.jobs)
            self.assertNotIn(jid_done, video_app.jobs)
            fake_remote.cleanup_job.assert_called_with(jid_done)

            # dismiss_job on active preview sets cancelling + dismiss_requested and calls cancel_job
            res_dismiss = self.client.post(f'{self.base}/api/jobs/{jid_prev}/dismiss', json={})
            self.assertEqual(res_dismiss.status_code, 200)
            self.assertEqual(video_app.jobs[jid_prev]['status'], 'cancelling')
            self.assertTrue(video_app.jobs[jid_prev]['dismiss_requested'])
            fake_remote.cancel_job.assert_called_with(jid_prev)

    def test_shortcut_auto_reuse_checks_options_and_track_strips_control_chars(self):
        ctx = MagicMock()
        ctx.DATA = Path(tempfile.gettempdir())
        ctx.job_expired = lambda j: False
        ctx.job_output_exists = lambda j, p: True
        ctx.ACTIVE = ('queued', 'inspecting', 'downloading')
        owned = [{
            'id': 'a' * 32, '_cache_key': 'yt:1', '_shortcut_auto_mode': 'smart',
            'selected_video': 1, 'mode': 'video', 'ios_compatible': False,
            'include_photos': False, 'status': 'complete', 'watermark': True,
        }]
        with self.app.app_context():
            self.assertIsNone(_find_reusable_job(
                ctx, owned, 'yt:1', None, 'video', False, False, False,
                {'watermark': False}, shortcut_auto='smart',
            ))
            self.assertIsNotNone(_find_reusable_job(
                ctx, owned, 'yt:1', None, 'video', False, False, False,
                {'watermark': True}, shortcut_auto='smart',
            ))

        sanitized = _sanitize_search_track(
            {'title': 'Hi\x00There\nNow', 'artist': 'Art\x07ist', 'album': 'Alb\x1fum', 'artists': ['One\x00Two']},
            'https://open.spotify.com/track/4cOdK2wGLETKBW3PvgPWqT',
            'Spotify',
        )
        self.assertEqual(sanitized['title'], 'Hi There Now')
        self.assertEqual(sanitized['artist'], 'Art ist')
        self.assertEqual(sanitized['album'], 'Alb um')
        self.assertEqual(sanitized['artists'], ['One Two'])


class MediaHelpersFixTests(unittest.TestCase):
    def test_avatar_ffmpeg_protocol_whitelist_threads_and_ffprobe_guard(self):
        captured = []

        def fake_run(cmd, **kwargs):
            captured.append(list(cmd))
            if 'ffprobe' in os.path.basename(cmd[0]).lower():
                return MagicMock(returncode=0, stdout='512x512\n')
            Path(cmd[-1]).write_bytes(b'RIFF1234WEBP' + b'0' * 16)
            return MagicMock(returncode=0, stdout=b'', stderr=b'')

        with patch('linkten.avatar_media._resolve_tool', side_effect=lambda name, ffmpeg_dir='': f'/usr/bin/{name}'), \
             patch('linkten.avatar_media.subprocess.run', side_effect=fake_run):
            out = avatar_media._encode_with_ffmpeg(b'\xff\xd8\xff' + b'0' * 32, 'jpg')
        self.assertTrue(out.startswith(b'RIFF'))
        ff_cmd = captured[-1]
        self.assertIn('-protocol_whitelist', ff_cmd)
        self.assertEqual(ff_cmd[ff_cmd.index('-protocol_whitelist') + 1], 'file,pipe')
        self.assertIn('-threads', ff_cmd)
        self.assertEqual(ff_cmd[ff_cmd.index('-threads') + 1], '1')

        # Oversized dimensions rejected by ffprobe pre-check
        with patch('linkten.avatar_media._resolve_tool', return_value='/usr/bin/ffprobe'), \
             patch('linkten.avatar_media.subprocess.run', return_value=MagicMock(returncode=0, stdout='20000x20000\n')):
            with self.assertRaises(ValueError):
                avatar_media._check_dimensions_with_ffprobe(Path('dummy.png'))

    def test_spotify_normalization_and_short_search_skips_oauth(self):
        self.assertEqual(spotify_media._clean_text('foo\x00bar\tbaz'), 'foo bar baz')
        self.assertEqual(spotify_media._normalize_match_text('Işık Şarkı'), 'isik sarki')
        self.assertEqual(spotify_media._normalize_match_text('İstanbul'), 'istanbul')
        self.assertEqual(spotify_media._normalize_match_text('東京'), '東京')
        self.assertEqual(spotify_media._normalize_match_text('Кино - Группа крови'), 'кино группа крови')
        with patch.object(spotify_media, '_spotify_api_token', side_effect=AssertionError('should not call OAuth')):
            res = spotify_media.search_music_tracks('a')
        self.assertEqual(res['items'], [])

    def test_media_output_options_avoids_scientific_notation_for_large_clip(self):
        # Video clips must NOT pass --download-sections (avoids remote FFmpeg SSRF bypass)
        v_opts = media_mod.output_options(Path('/tmp'), 720, 'video', '10M', clip_start=1000000, clip_end=1000060.5)
        self.assertNotIn('--download-sections', v_opts)
        self.assertIn('--downloader-args', v_opts)
        self.assertIn('ffmpeg_i:-protocol_whitelist file,pipe', v_opts)
        # Audio clips format postprocessor timestamps without scientific notation
        a_opts = media_mod.output_options(Path('/tmp'), 192, 'audio', '10M', clip_start=1000000, clip_end=1000060.5)
        self.assertNotIn('--download-sections', a_opts)
        pp_vals = [a_opts[i + 1] for i, v in enumerate(a_opts) if v == '--postprocessor-args' and i + 1 < len(a_opts)]
        joined_pp = ' '.join(pp_vals)
        self.assertIn('-ss 1000000', joined_pp)
        self.assertIn('-t 60.5', joined_pp)
        self.assertNotIn('e+', joined_pp.lower())

    def test_photo_extract_mixed_album_raises_unsupported_download_error(self):
        class FakeDataJob:
            def __init__(self, url, file=None, resolve=1):
                self.data = [
                    (3, 'https://cdn.example.com/1.jpg', {'extension': 'jpg', 'type': 'image', 'title': 'Mix'}),
                    (3, 'https://cdn.example.com/2.mp4', {'extension': 'mp4', 'type': 'video'}),
                ]
                self.status = 0
                self.exception = None

            def run(self):
                pass

        fake_gdl = MagicMock()
        fake_gdl.config = MagicMock()
        fake_gdl.job = MagicMock(DataJob=FakeDataJob)
        with patch.object(photo_extract, '_ensure_network_guard'), \
             patch.dict('sys.modules', {'gallery_dl': fake_gdl}):
            with self.assertRaises(DownloadError) as ctx_err:
                photo_extract.extract('https://www.instagram.com/p/abc/')
        self.assertEqual(ctx_err.exception.code, 'unsupported')


if __name__ == '__main__':
    unittest.main()
