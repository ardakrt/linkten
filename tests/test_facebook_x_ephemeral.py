"""Tests for Facebook support, X multi-video support, and ephemeral cookie recovery."""
import importlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import MagicMock, patch

from linkten.accounts import Accounts
from linkten.job_state import JobQueue, JobState


class FacebookAndXTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault('SESSION_SECRET', 'test-only')
        os.environ.setdefault('DATA_DIR', tempfile.mkdtemp())
        with patch('threading.Thread.start'):
            cls.app = importlib.import_module('linkten.app')

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.store = Accounts(self.root / 'members.sqlite3')
        self.owner = self.store.create('fb-owner@example.invalid', 'security-test-password', True)
        self.jobs = {}
        self.state = JobState(self.root / 'jobs.sqlite3')
        self.queue = JobQueue(self.jobs, self.state)
        self.app._ephemeral_cookies.clear()
        for name, value in [
            ('accounts', self.store),
            ('DATA', self.root),
            ('jobs', self.jobs),
            ('state', self.state),
            ('work', self.queue),
            ('NGINX_ACCEL', False),
            ('EXTENSION_IDS', frozenset({'a' * 32})),
        ]:
            p = patch.object(self.app, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.client = self.app.app.test_client()
        self.assertEqual(
            self.client.post(
                '/indir/api/login',
                json=dict(email='fb-owner@example.invalid', password='security-test-password', remember=True),
                environ_overrides=dict(REMOTE_ADDR='198.51.100.31'),
            ).status_code,
            200,
        )

    def test_facebook_url_validation_and_video_key_normalization(self):
        valid_urls = [
            'https://www.facebook.com/watch/?v=123456789012345&ref=share',
            'https://m.facebook.com/reel/9876543210/',
            'https://fb.watch/abc123XYZ/',
            'https://www.facebook.com/share/r/testShare99/',
            'https://www.facebook.com/permalink.php?story_fbid=111&id=222&mibextid=abc',
        ]
        with patch.object(self.app.socket, 'getaddrinfo', return_value=[(2, 1, 6, '', ('157.240.20.35', 443))]):
            for raw in valid_urls:
                url, platform = self.app.validate_url(raw)
                self.assertEqual(platform, 'Facebook')
                self.assertEqual(url, raw)

            self.assertEqual(
                self.app.video_key('https://m.facebook.com/watch/?v=123456789012345', 'Facebook'),
                self.app.video_key('https://www.facebook.com/watch?v=123456789012345&ref=tracking', 'Facebook'),
            )
            with self.assertRaises(ValueError):
                self.app.validate_url('http://www.facebook.com/reel/12345')
            with self.assertRaises(ValueError):
                self.app.validate_url('https://evil.facebook.com.attacker.tld/reel/12345')

    def test_resolve_facebook_share_url_blocks_ssrf_and_unwraps_login_next(self):
        # Private/loopback IP must be rejected by validate_destination before network I/O
        with patch.object(self.app, 'validate_destination', side_effect=ValueError('blocked private target')):
            with self.assertRaises(ValueError):
                self.app.resolve_facebook_share_url('https://www.facebook.com/share/r/private123/')

        class FakeOpener:
            def __init__(self, location='', body=b'', status=200):
                self.location = location
                self.body = body
                self.status = status

            def open(self, req, timeout=None):
                resp = MagicMock()
                resp.headers = {'Location': self.location} if self.location else {}
                resp.status = self.status
                resp.read.return_value = self.body
                resp.__enter__.return_value = resp
                resp.__exit__.return_value = False
                return resp

        with patch.object(self.app, 'validate_destination', return_value=None), \
             patch.object(self.app.socket, 'getaddrinfo', return_value=[(2, 1, 6, '', ('157.240.20.35', 443))]), \
             patch.object(self.app.urllib.request, 'build_opener',
                          return_value=FakeOpener(location='https://www.facebook.com/login/?next=https%3A%2F%2Fwww.facebook.com%2Freel%2F4455667788%2F')):
            resolved = self.app.resolve_facebook_share_url('https://www.facebook.com/share/r/abc/')
        self.assertEqual(resolved, 'https://www.facebook.com/reel/4455667788/')

        # /checkpoint raises DownloadError('...', 'login_required')
        with patch.object(self.app, 'validate_destination', return_value=None), \
             patch.object(self.app.socket, 'getaddrinfo', return_value=[(2, 1, 6, '', ('157.240.20.35', 443))]), \
             patch.object(self.app.urllib.request, 'build_opener',
                          return_value=FakeOpener(location='https://www.facebook.com/checkpoint/?next=123')):
            with self.assertRaises(self.app.DownloadError) as ctx:
                self.app.resolve_facebook_share_url('https://www.facebook.com/share/r/chk/')
        self.assertEqual(ctx.exception.code, 'login_required')

    def test_x_multi_video_inspect_download_selection_and_batch(self):
        job_id = 'd' * 32
        x_url = 'https://x.com/user/status/1899999999999999999'
        job_dir = self.root / job_id
        job_dir.mkdir(parents=True)
        playlist_info = {
            '_type': 'playlist',
            'title': 'İki videolu gönderi',
            'uploader': 'AkisTest',
            'entries': [
                {
                    'title': 'Birinci klip',
                    'duration': 15,
                    'thumbnail': 'https://pbs.twimg.com/thumb1.jpg',
                    'formats': [
                        {'format_id': '1', 'ext': 'mp4', 'vcodec': 'h264', 'acodec': 'aac', 'height': 720, 'filesize': 1_200_000}
                    ],
                },
                {
                    'title': 'İkinci klip',
                    'duration': 42,
                    'thumbnail': 'https://pbs.twimg.com/thumb2.jpg',
                    'formats': [
                        {'format_id': '2', 'ext': 'mp4', 'vcodec': 'h264', 'acodec': 'aac', 'height': 1080, 'filesize': 3_500_000}
                    ],
                },
            ],
        }
        job = {
            'id': job_id,
            'owner': 'member:' + self.owner,
            'url': x_url,
            'platform': 'X',
            'status': 'inspecting',
            'phase': 'inspect',
            'updated': time.time(),
            'mode': 'video',
            'quality': 'best',
            'auto_prepare': False,
            'timings': {},
            '_cache_key': self.app.video_key(x_url, 'X'),
        }
        self.jobs[job_id] = job
        self.state.save(job)

        def fake_extract(cmd, directory, span, jid):
            return json.dumps(playlist_info)

        with patch.object(self.app, 'run_process', side_effect=fake_extract):
            self.app.process(job_id, 'inspect')

        self.assertEqual(job['status'], 'ready')
        self.assertEqual(len(job['video_entries']), 2)
        self.assertEqual(job['video_entries'][0]['index'], 1)
        self.assertEqual(job['video_entries'][1]['index'], 2)
        self.assertEqual(job['video_entries'][1]['duration'], 42)
        self.assertTrue((job_dir / 'source-entries.json').exists())

        with patch.object(self.queue, 'put_nowait') as enqueue:
            res = self.client.post(f'/indir/api/jobs/{job_id}/download', json={'quality': 1080, 'mode': 'video', 'video_index': 2})
        self.assertEqual(res.status_code, 202)
        enqueue.assert_called_once_with((job_id, 'download'))
        self.assertEqual(job['selected_video'], 2)
        swapped = json.loads((job_dir / 'source.info.json').read_text(encoding='utf-8'))
        self.assertEqual(swapped['title'], 'İkinci klip')
        self.assertNotEqual(
            self.app.video_key(x_url, 'X', 1),
            self.app.video_key(x_url, 'X', 2),
        )

        with patch.object(self.app, 'validate_url', return_value=(x_url, 'X')), \
             patch.object(self.queue, 'put_nowait'):
            batch_res = self.client.post('/indir/api/batch', json={'urls': [x_url, {'url': x_url, 'video_index': 2}]})
        self.assertEqual(batch_res.status_code, 202)
        self.assertEqual(len(batch_res.json['items']), 2)
        self.assertEqual(batch_res.json['items'][1]['video_index'], 2)

    def test_sanitize_ephemeral_cookies_filters_domains_and_sizes(self):
        raw = '\n'.join([
            '# Netscape HTTP Cookie File',
            '.x.com\tTRUE\t/\tTRUE\t1999999999\tauth_token\tsecret-x-token',
            '.google.com\tTRUE\t/\tTRUE\t1999999999\tSID\tdo-not-leak',
            '.twitter.com\tTRUE\t/\tTRUE\t1999999999\tct0\tcsrf-token',
        ])
        cleaned = self.app.sanitize_ephemeral_cookies(raw, 'X')
        self.assertIn('auth_token', cleaned)
        self.assertIn('ct0', cleaned)
        self.assertNotIn('google.com', cleaned)
        self.assertNotIn('SID', cleaned)

        with self.assertRaises(ValueError):
            self.app.sanitize_ephemeral_cookies('.google.com\tTRUE\t/\tTRUE\t0\tSID\tx', 'X')

    def test_ephemeral_retry_security_no_persistence_and_immediate_cleanup(self):
        job_id = 'e' * 32
        x_url = 'https://x.com/user/status/1888888888888888888'
        (self.root / job_id).mkdir(parents=True)
        job = {
            'id': job_id,
            'owner': 'member:' + self.owner,
            'url': x_url,
            'platform': 'X',
            'status': 'error',
            'error': 'Oturum gerekli',
            'error_code': 'login_required',
            'updated': time.time(),
            '_cache_key': self.app.video_key(x_url, 'X'),
        }
        self.jobs[job_id] = job
        self.state.save(job)

        cookie_text = '# Netscape HTTP Cookie File\n.x.com\tTRUE\t/\tTRUE\t1999999999\tauth_token\tmega-secret-cookie\n'
        ext_headers = {'Origin': 'chrome-extension://' + 'a' * 32, 'X-Akis-Client': 'chrome-extension'}

        # Normal web request (without extension origin) must be forbidden (403)
        r_web = self.client.post(f'/indir/api/jobs/{job_id}/retry', json={'ephemeral_cookies': cookie_text, 'ephemeral_confirm': True})
        self.assertEqual(r_web.status_code, 403)

        # Extension request without explicit user confirmation must fail (400)
        r_noconfirm = self.client.post(
            f'/indir/api/jobs/{job_id}/retry',
            json={'ephemeral_cookies': cookie_text, 'ephemeral_confirm': False},
            headers=ext_headers,
        )
        self.assertEqual(r_noconfirm.status_code, 400)

        # Non-retry route must preserve strict 4096-byte JSON cap
        r_large = self.client.post('/indir/api/inspect', data='x' * 5000, content_type='application/json', headers=ext_headers)
        self.assertEqual(r_large.status_code, 413)

        # Extension retry WITH confirm and >4096 bytes succeeds and keeps cookies in RAM only
        padded_cookies = cookie_text + '\n'.join(f'.x.com\tTRUE\t/\tTRUE\t1999999999\tk{i}\t' + ('v' * 90) for i in range(60))
        self.assertGreater(len(padded_cookies.encode('utf-8')), 4096)
        with patch.object(self.queue, 'put_nowait'):
            r_ok = self.client.post(
                f'/indir/api/jobs/{job_id}/retry',
                json={'ephemeral_cookies': padded_cookies, 'ephemeral_confirm': True},
                headers=ext_headers,
            )
        self.assertEqual(r_ok.status_code, 202)
        self.assertTrue(job['used_ephemeral_cookies'])
        self.assertTrue(job['_no_reuse'])
        self.assertIn(job_id, self.app._ephemeral_cookies)

        # SQLite job row must NEVER contain the cookie secret
        persisted = [row for row in self.state.load() if row['id'] == job_id][0]
        self.assertNotIn('mega-secret-cookie', json.dumps(persisted))

        # No-reuse job must NOT be reused by a second inspect request
        with patch.object(self.app, 'validate_url', return_value=(x_url, 'X')), \
             patch.object(self.queue, 'put_nowait') as enqueue:
            new_insp = self.client.post('/indir/api/inspect', json={'url': x_url})
        self.assertNotEqual(new_insp.json['id'], job_id)
        self.assertTrue(enqueue.called)

        # _run_managed_process injects temporary .cookies.txt and removes it in finally
        observed_cmds = []
        observed_cookie_exists_during_run = []

        def fake_exec(cmd, directory, timeout, jid, cancel_check=None, track_progress=None, log_name='process.log'):
            observed_cmds.append(list(cmd))
            idx = cmd.index('--cookies') + 1
            cpath = Path(cmd[idx])
            observed_cookie_exists_during_run.append(cpath.exists() and 'mega-secret-cookie' in cpath.read_text(encoding='utf-8'))
            return ''

        with patch.object(self.app, '_exec_managed_process', side_effect=fake_exec):
            self.app._run_managed_process([self.app.YTDLP, '--', x_url], self.root / job_id, 60, job_id)

        self.assertEqual(observed_cookie_exists_during_run, [True])
        self.assertFalse((self.root / job_id / '.cookies.txt').exists())
        # Cookies stay in RAM across inspect -> download and are wiped on terminal transition / cancel
        self.client.post(f'/indir/api/jobs/{job_id}/cancel', json={})
        self.assertNotIn(job_id, self.app._ephemeral_cookies)

    def test_extractor_worker_ephemeral_request_retires_immediately(self):
        with tempfile.TemporaryDirectory() as directory:
            worker = subprocess.Popen(
                [sys.executable, '-u', 'extractor_worker.py'],
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                text=True,
            )
            try:
                log = Path(directory) / 'ephemeral.log'
                worker.stdin.write(json.dumps(dict(args=['--version'], log=str(log), ephemeral=True)) + '\n')
                worker.stdin.flush()
                response = json.loads(worker.stdout.readline())
                self.assertEqual(response['returncode'], 0)
                self.assertTrue(response['retire'])
                self.assertEqual(worker.wait(timeout=10), 0)
            finally:
                if worker.poll() is None:
                    worker.kill()
                worker.wait()
                worker.stdin.close()
                worker.stdout.close()


if __name__ == '__main__':
    unittest.main()
