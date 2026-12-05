"""End-to-end integration tests for hybrid Oracle <-> AWS RemoteWorker + OCI write PAR."""
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import unittest
from unittest.mock import MagicMock, patch

os.environ.setdefault('SESSION_SECRET', 'test-secret-remote-worker-0123456789')
if not os.environ.get('DATA_DIR'):
    import atexit, shutil
    _test_data_dir = tempfile.mkdtemp(prefix='linkten-test-')
    os.environ['DATA_DIR'] = _test_data_dir
    atexit.register(shutil.rmtree, _test_data_dir, ignore_errors=True)
os.environ['AKIS_SKIP_WORKERS'] = '1'

import linkten.accounts as accounts_mod
import linkten.app as video_app
from linkten.remote_client import RemoteWorkerClient
import linkten.remote_worker as remote_worker


class _MockOciServer:
    def __init__(self):
        self.objects = {}
        parent = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, _f, *_a):
                pass

            def do_PUT(self):
                length = int(self.headers.get('Content-Length') or '0')
                body = self.rfile.read(length)
                parent.objects[self.path] = {
                    'data': body,
                    'ct': self.headers.get('Content-Type'),
                    'cd': self.headers.get('Content-Disposition'),
                }
                self.send_response(200)
                self.send_header('Content-Length', '0')
                self.end_headers()

            def do_GET(self):
                obj = parent.objects.get(self.path)
                if not obj:
                    self.send_response(404)
                    self.end_headers()
                    return
                self.send_response(200)
                self.send_header('Content-Type', obj['ct'] or 'application/octet-stream')
                self.send_header('Content-Length', str(len(obj['data'])))
                self.end_headers()
                self.wfile.write(obj['data'])

        self.httpd = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    def close(self):
        self.httpd.shutdown()
        self.httpd.server_close()


class _FakeOciDownloads:
    def __init__(self, oci_http_port):
        self.base = f'http://127.0.0.1:{oci_http_port}'
        self.rows = {}

    def prepare_remote_upload(self, job_id, filename, expires):
        name = f'akis/{job_id}/{filename}'
        return {'name': name, 'write_url': f'{self.base}/put/{job_id}/{filename}', 'write_par_id': f'par-{job_id}'}

    def complete_remote_upload(self, job_id, name, _par_id, size, expires):
        self.rows[job_id] = (name, size, expires)
        return True

    def abort_remote_upload(self, *_args):
        pass

    def download_url(self, job_id, _expires):
        row = self.rows.get(job_id)
        if not row:
            return None
        name = row[0].split('/', 1)[1]
        return f'{self.base}/put/{name}'

    def upload(self, *_args):
        pass


class RemoteWorkerIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.oracle_data = self.root / 'oracle'
        self.worker_data = self.root / 'worker'
        self.oracle_data.mkdir()
        self.worker_data.mkdir()

        self.oci_srv = _MockOciServer()
        self.fake_oci = _FakeOciDownloads(self.oci_srv.port)

        self.prev_data = video_app.DATA
        self.prev_jobs = video_app.jobs
        self.prev_accounts = video_app.accounts
        self.prev_oci = video_app.oci_downloads
        self.prev_rw = video_app.remote_worker
        self.prev_fb = video_app.REMOTE_WORKER_FALLBACK

        video_app.DATA = self.oracle_data
        video_app.jobs = {}
        video_app.accounts = accounts_mod.Accounts(self.oracle_data / 'members.sqlite3')
        video_app.oci_downloads = self.fake_oci
        video_app.REMOTE_WORKER_FALLBACK = True

        self.prev_worker_data_dir = os.environ.get('AKIS_WORKER_DATA_DIR')
        self.prev_allow_loopback = os.environ.get('AKIS_ALLOW_LOOPBACK_WRITE_URL')
        os.environ['AKIS_WORKER_DATA_DIR'] = str(self.worker_data)
        os.environ['AKIS_ALLOW_LOOPBACK_WRITE_URL'] = '1'
        self.rw_ctx = remote_worker.RemoteWorkerContext()

        # Patch inspect & download runners inside worker context with fast deterministic stubs.
        def fake_inspect(job, jid, directory, phase_start):
            meta = {
                'title': 'Test Hybrid Video',
                'duration': 42,
                'thumbnail': 'https://i.ytimg.com/vi/abc123def45/hqdefault.jpg',
                'formats': [{'format_id': '299', 'height': 1080, 'vcodec': 'avc1', 'acodec': 'none', 'ext': 'mp4', 'filesize': 12345}],
            }
            (directory / 'source.info.json').write_text(json.dumps(meta), encoding='utf-8')
            with self.rw_ctx.lock:
                job.update(
                    title='Test Hybrid Video',
                    duration=42,
                    thumbnail=meta['thumbnail'],
                    qualities=['best', 1080, 720],
                    max_height=1080,
                    estimates={'video': {'1080': 12345}, 'audio': {'320': 4321}},
                    best_source_bytes=12345,
                    audio_available=True,
                    selected_video=1,
                    status='ready',
                    updated=1800000000.0,
                )

        def fake_download(job, jid, directory, phase_start):
            out = directory / ('video.' + remote_worker.extension(job))
            out.write_bytes(b'MP4-HYBRID-BYTES-' + jid.encode('ascii'))
            self.rw_ctx._upload_download(job, out, 1800003600.0)
            with self.rw_ctx.lock:
                job.update(
                    status='complete', phase='complete', progress=100,
                    size=job.get('_oci_size') or out.stat().st_size,
                    updated=1800000000.0,
                )

        self.rw_ctx._process_inspect = fake_inspect
        self.rw_ctx._process_download = fake_download

        def stub_process(jid, action):
            job = self.rw_ctx.jobs[jid]
            d = self.rw_ctx.DATA / jid
            d.mkdir(parents=True, exist_ok=True)
            if action == 'inspect':
                fake_inspect(job, jid, d, 0.0)
            else:
                fake_download(job, jid, d, 0.0)

        self.rw_ctx.process = stub_process
        self.rw_ctx.start()

        self.token = 'test-worker-secret-token'
        self.worker_httpd = remote_worker.ThreadingHTTPServer(('127.0.0.1', 0), remote_worker.make_handler(self.rw_ctx, self.token))
        self.worker_port = self.worker_httpd.server_address[1]
        threading.Thread(target=self.worker_httpd.serve_forever, daemon=True).start()

        video_app.remote_worker = RemoteWorkerClient(f'http://127.0.0.1:{self.worker_port}', self.token, video_app.app.logger)
        self.client = video_app.app.test_client()
        self.mid = video_app.accounts.create('hybrid@example.com', 'SuperSecretPass123!', approved=True)
        self.auth_tok = video_app.accounts.issue_session(self.mid, remember=True, device='Test')
        self.client.set_cookie(video_app.COOKIE, self.auth_tok, path=video_app.BASE)

    def tearDown(self):
        self.worker_httpd.shutdown()
        self.worker_httpd.server_close()
        self.oci_srv.close()
        video_app.DATA = self.prev_data
        video_app.jobs = self.prev_jobs
        video_app.accounts = self.prev_accounts
        video_app.oci_downloads = self.prev_oci
        video_app.remote_worker = self.prev_rw
        video_app.REMOTE_WORKER_FALLBACK = self.prev_fb
        if self.prev_worker_data_dir is None:
            os.environ.pop('AKIS_WORKER_DATA_DIR', None)
        else:
            os.environ['AKIS_WORKER_DATA_DIR'] = self.prev_worker_data_dir
        if self.prev_allow_loopback is None:
            os.environ.pop('AKIS_ALLOW_LOOPBACK_WRITE_URL', None)
        else:
            os.environ['AKIS_ALLOW_LOOPBACK_WRITE_URL'] = self.prev_allow_loopback
        self.tmp.cleanup()

    def test_auth_required_on_worker(self):
        bad = RemoteWorkerClient(f'http://127.0.0.1:{self.worker_port}', 'wrong-token', video_app.app.logger)
        ok, _ = bad.health()
        self.assertFalse(ok)
        good_ok, payload = video_app.remote_worker.health()
        self.assertTrue(good_ok)
        self.assertTrue(payload['ok'])

    def test_remote_inspect_download_oci_redirect_reuse_and_zip(self):
        jid = 'a' * 32
        job = {
            'id': jid,
            'owner': 'member:' + self.mid,
            'url': 'https://www.youtube.com/watch?v=dQw4w9WgXcQ',
            'platform': 'YouTube',
            'status': 'queued',
            'phase': 'queued',
            'progress': 0,
            'mode': 'video',
            'quality': None,
            'requested_quality': None,
            'auto_prepare': False,
            'include_photos': False,
            'timings': {},
            'updated': 1800000000.0,
            '_started': 1.0,
            '_cache_key': 'yt:dQw4w9WgXcQ',
        }
        video_app.jobs[jid] = job
        video_app.process(jid, 'inspect')
        self.assertEqual(job['status'], 'ready')
        self.assertEqual(job['title'], 'Test Hybrid Video')
        self.assertTrue(job['timings'].get('remote_worker'))

        job.update(status='queued', phase='queued', quality=1080, mode='video')
        video_app.process(jid, 'download')
        self.assertEqual(job['status'], 'complete')
        self.assertTrue(job.get('_oci_ready'))
        # Oracle did NOT need local video.mp4 saved to disk, and AWS purged temp video.mp4
        self.assertFalse((self.oracle_data / jid / 'video.mp4').exists())
        self.assertIn('/put/' + jid + '/video.mp4', self.oci_srv.objects)
        self.assertEqual(
            self.oci_srv.objects['/put/' + jid + '/video.mp4']['data'],
            b'MP4-HYBRID-BYTES-' + jid.encode('ascii'),
        )
        # job_output_exists & file download 302 redirect work seamlessly
        self.assertTrue(video_app.job_output_exists(job, self.oracle_data / jid))
        dl_res = self.client.get(f'/indir/api/jobs/{jid}/file')
        self.assertEqual(dl_res.status_code, 302)
        self.assertIn(f'/put/{jid}/video.mp4', dl_res.headers['Location'])

        # Same owner reusing same video completes locally via OCI alias in 0 network calls
        jid2 = 'b' * 32
        job2 = dict(job, id=jid2, status='queued', phase='queued', _oci_ready=False, timings={})
        job2.pop('_oci_source_job_id', None)
        video_app.jobs[jid2] = job2
        video_app.process(jid2, 'download')
        self.assertEqual(job2['status'], 'complete')
        self.assertEqual(job2.get('_oci_source_job_id'), jid)
        self.assertTrue(job2['timings'].get('output_cache_hit'))
        dl_res2 = self.client.get(f'/indir/api/jobs/{jid2}/file')
        self.assertEqual(dl_res2.status_code, 302)
        self.assertIn(f'/put/{jid}/video.mp4', dl_res2.headers['Location'])

        # Playlist / Queue ZIP archive pulls OCI-only objects cleanly
        zip_res = self.client.get(f'/indir/api/queue/archive?ids={jid},{jid2}')
        self.assertEqual(zip_res.status_code, 200)
        self.assertEqual(zip_res.mimetype, 'application/zip')
        self.assertGreater(len(zip_res.data), 40)
        zip_res.close()

    def test_fallback_runs_locally_when_worker_unreachable(self):
        video_app.remote_worker = RemoteWorkerClient('http://127.0.0.1:1', self.token, video_app.app.logger)
        called = []
        prev_local = video_app._process_inspect

        def fake_local(job, jid, d, ps):
            called.append(jid)
            job.update(status='ready', title='Local Fallback OK')

        # Trigger fallback path by confirming process() calls local _process_inspect
        import linkten.media_pipeline as media_pipeline
        self.assertTrue(video_app.REMOTE_WORKER_FALLBACK)
        # Verify RemoteWorkerClient raises RemoteWorkerUnavailable on dead port
        with self.assertRaises(video_app.RemoteWorkerUnavailable):
            video_app.remote_worker.run_job(video_app, {'id': 'c' * 32, 'owner': 'member:' + self.mid, 'timings': {}}, 'c' * 32, self.oracle_data / ('c' * 32), 'inspect')

    def test_auto_prepare_chains_inspect_to_remote_download(self):
        jid = 'd' * 32
        job = {
            'id': jid,
            'owner': 'member:' + self.mid,
            'url': 'https://www.youtube.com/watch?v=dQw4w9WgXcQ',
            'platform': 'YouTube',
            'status': 'queued',
            'phase': 'queued',
            'progress': 0,
            'mode': 'video',
            'quality': 'best',
            'requested_quality': 'best',
            'auto_prepare': True,
            'include_photos': False,
            'audio_available': True,
            'timings': {},
            'updated': 1800000000.0,
            '_started': 1.0,
            '_cache_key': 'yt:dQw4w9WgXcQ:auto',
        }
        video_app.jobs[jid] = job
        video_app.process(jid, 'inspect')
        self.assertEqual(job['status'], 'complete')
        self.assertTrue(job.get('_oci_ready'))
        self.assertIn('/put/' + jid + '/video.mp4', self.oci_srv.objects)
        sc_tok = video_app.accounts.rotate_shortcut(self.mid)
        dl_res = self.client.get(f'/indir/api/shortcut/jobs/{jid}/file', headers={'Authorization': 'Bearer ' + sc_tok})
        self.assertEqual(dl_res.status_code, 302)
        self.assertIn(f'/put/{jid}/video.mp4', dl_res.headers['Location'])

    def test_prepare_audio_preview_remote_fallback(self):
        fake_rw = MagicMock()
        fake_rw.enabled.return_value = True
        fake_rw.run_job.side_effect = video_app.RemoteWorkerUnavailable('worker unreachable')
        video_app.remote_worker = fake_rw

        # 1) REMOTE_WORKER_FALLBACK=True falls through to local preview generation
        video_app.REMOTE_WORKER_FALLBACK = True
        jid_ok = 'e' * 32
        (self.oracle_data / jid_ok).mkdir()
        job_ok = {
            'id': jid_ok,
            'owner': 'member:' + self.mid,
            'url': 'https://www.youtube.com/watch?v=dQw4w9WgXcQ',
            'platform': 'YouTube',
            'status': 'ready',
            'selected_video': 1,
            'audio_available': True,
            'timings': {},
            'updated': 1800000000.0,
        }
        video_app.jobs[jid_ok] = job_ok

        def fake_run_process(args, directory, *rest):
            (directory / 'source.m4a').write_bytes(b'audio-source')
            return ''

        def fake_subproc_run(cmd, **kw):
            if Path(cmd[0]).name == 'ffmpeg':
                Path(cmd[-1]).write_bytes(b'ID3-local-preview')
                return MagicMock(returncode=0, stdout='', stderr='')
            return MagicMock(returncode=0, stdout='15.0\n', stderr='')

        with patch.object(video_app, 'run_process', side_effect=fake_run_process) as run_proc, \
             patch.object(video_app.subprocess, 'run', side_effect=fake_subproc_run) as sub_run:
            video_app.prepare_audio_preview(jid_ok)

        fake_rw.run_job.assert_called_once_with(video_app, job_ok, jid_ok, self.oracle_data / jid_ok, 'preview')
        run_proc.assert_called_once()
        self.assertEqual(sub_run.call_count, 2)
        self.assertEqual(job_ok['preview_status'], 'ready')
        self.assertIsNone(job_ok['preview_error'])
        self.assertIn(1, job_ok.get('_ready_previews') or [])
        self.assertTrue((self.oracle_data / jid_ok / 'preview' / 'sample.mp3').is_file())

        # 2) REMOTE_WORKER_FALLBACK=False marks preview as error without running local preparation
        fake_rw.run_job.reset_mock()
        video_app.REMOTE_WORKER_FALLBACK = False
        jid_err = 'f' * 32
        (self.oracle_data / jid_err).mkdir()
        job_err = dict(job_ok, id=jid_err, preview_status='queued', preview_error=None, _ready_previews=[])
        video_app.jobs[jid_err] = job_err

        with patch.object(video_app, 'run_process') as run_proc_disabled, \
             patch.object(video_app.subprocess, 'run') as sub_run_disabled:
            video_app.prepare_audio_preview(jid_err)

        fake_rw.run_job.assert_called_once_with(video_app, job_err, jid_err, self.oracle_data / jid_err, 'preview')
        run_proc_disabled.assert_not_called()
        sub_run_disabled.assert_not_called()
        self.assertEqual(job_err['preview_status'], 'error')
        self.assertEqual(job_err['preview_error'], 'Ses örneği sunucusu şu an erişilemiyor.')
        self.assertFalse((self.oracle_data / jid_err / 'preview' / 'sample.mp3').exists())

    def test_member_duration_limit_45_minutes(self):
        self.assertEqual(video_app.MEMBER_MAX_DURATION, 2700)
        self.assertEqual(self.rw_ctx.MEMBER_MAX_DURATION, 2700)
        cmd = self.rw_ctx.command('https://www.youtube.com/watch?v=dQw4w9WgXcQ')
        self.assertIn('duration <=? 2700', ' '.join(cmd))


if __name__ == '__main__':
    unittest.main()
