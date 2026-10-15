"""Pipeline regression checks; run with the deployed Flask virtualenv."""
import importlib
import json
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sandbox = tempfile.TemporaryDirectory()
os.environ.update(SESSION_SECRET='test-only', PANEL_PASSWORD_SHA256='test-only',
                  DATA_DIR=sandbox.name, NGINX_ACCEL='0', YOUTUBE_COOKIES_FILE=sandbox.name+'/cookies.txt')
sys.path.insert(0, str(Path.cwd()))
app = importlib.import_module('app')

class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.owner=app.accounts.create(self._testMethodName+'@example.invalid','pipeline-test-password',True)
        self.addCleanup(lambda:app.accounts.manage(self.owner,'delete'))

    def execute(self, expired=False):
        job_id = ('a' if expired else 'b') * 32
        app.jobs[job_id] = dict(id=job_id,owner='member:'+self.owner,url='https://www.youtube.com/watch?v=jNQXAC9IVRw',
            status='queued', auto_prepare=True, requested_quality=720, timings={},
            _started=time.monotonic())
        calls = []
        def download(args, directory, timeout, current_id):
            calls.append(args)
            if '--dump-single-json' in args:
                return json.dumps(dict(title='Test video', duration=5,
                    formats=[dict(height=h, vcodec='avc1') for h in (360,720,1080)]))
            if expired and len(calls) == 2:
                (directory/'process.log').write_text('HTTP Error 403: Forbidden')
                raise ValueError('Expired URL')
            (directory/'video.mp4').write_bytes(b'test video')
            return ''
        with patch.object(app, 'run_process', side_effect=download), patch.object(app.subprocess, 'run') as probe:
            probe.return_value.stdout = '5.0'
            app.process(job_id, 'inspect')
        return app.jobs[job_id], calls, app.DATA/job_id

    def test_auto_quality_and_single_extraction(self):
        job, calls, directory = self.execute()
        self.assertEqual(job['status'], 'complete')
        self.assertEqual(job['quality'], 720)
        self.assertEqual(len(calls), 2)
        self.assertIn('--load-info-json', calls[1])
        self.assertNotIn(job['url'], calls[1])
        if os.name == 'posix':
            self.assertEqual((directory/'source.info.json').stat().st_mode & 0o777, 0o600)
        self.assertIn('height<=720', calls[1][calls[1].index('-f')+1])

    def test_expired_source_refreshes_once(self):
        job, calls, _ = self.execute(expired=True)
        self.assertEqual(job['status'], 'complete')
        self.assertEqual(len(calls), 3)
        self.assertEqual(calls[2][-1], job['url'])
        self.assertTrue(job['timings']['refreshed_source'])

class CacheTests(unittest.TestCase):
    def setUp(self):
        app.jobs.clear()
        self.client = app.app.test_client()
        with self.client.session_transaction() as session:
            session.update(authenticated=True, owner='owner-a')
        self.auth = patch.object(app.accounts, 'authenticate', return_value={'id': 'a', 'email': 'owner@example.com', 'remember': 0})
        self.auth.start()
        self.addCleanup(self.auth.stop)
        self.job_id = 'c' * 32
        self.url = 'https://www.youtube.com/watch?v=jNQXAC9IVRw'
        directory = app.DATA / self.job_id
        directory.mkdir(exist_ok=True)
        (directory / 'video.mp4').write_bytes(b'cached')
        app.jobs[self.job_id] = dict(id=self.job_id, owner='member:a', url=self.url,
            _cache_key=app.video_key(self.url, 'YouTube'), requested_quality='best',
            status='complete', updated=time.time())

    def request(self, quality='best'):
        with patch.object(app, 'validate_url', return_value=(self.url, 'YouTube')), \
             patch.object(app.work, 'put_nowait') as enqueue:
            response = self.client.post('/indir/api/inspect', json=dict(url=self.url, quality=quality))
            return response, enqueue.called

    def test_cached_file_skips_queue(self):
        response, queued = self.request()
        self.assertTrue(response.json['cached'])
        self.assertEqual(response.json['id'], self.job_id)
        self.assertFalse(queued)

    def test_other_session_cannot_reuse_file(self):
        app.jobs[self.job_id]['owner'] = 'owner-b'
        response, queued = self.request()
        self.assertNotEqual(response.json['id'], self.job_id)
        self.assertTrue(queued)
        self.assertEqual(self.client.get('/indir/api/jobs/'+self.job_id+'/file').status_code, 404)

    def test_other_quality_does_not_reuse(self):
        response, queued = self.request(360)
        self.assertNotEqual(response.json['id'], self.job_id)
        self.assertTrue(queued)

    def test_missing_or_expired_file_not_reused(self):
        (app.DATA / self.job_id / 'video.mp4').unlink()
        response, queued = self.request()
        self.assertNotEqual(response.json['id'], self.job_id)
        self.assertTrue(queued)

    def test_active_duplicate_reuses_job(self):
        app.jobs[self.job_id]['status'] = 'downloading'
        response, queued = self.request()
        self.assertTrue(response.json['reused'])
        self.assertFalse(queued)

    def test_expired_cache_not_reused(self):
        app.jobs[self.job_id]['updated'] = time.time() - app.TTL - 1
        response, queued = self.request()
        self.assertNotEqual(response.json['id'], self.job_id)
        self.assertTrue(queued)

    def test_youtube_tracking_links_share_key(self):
        self.assertEqual(app.video_key(self.url, 'YouTube'),
                         app.video_key('https://youtu.be/jNQXAC9IVRw?si=tracking', 'YouTube'))


if __name__ == '__main__':
    unittest.main()
