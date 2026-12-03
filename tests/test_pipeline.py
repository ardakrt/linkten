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
app = importlib.import_module('linkten.app')

class PipelineTests(unittest.TestCase):
    def test_x_album_targets_one_video_and_keeps_cache_entries_separate(self):
        root = 'https://x.com/asikomenn/status/2111835376197267691'
        for base in (root, root.replace('x.com', 'twitter.com'),
                     'https://x.com/i/web/status/2111835376197267691'):
            self.assertEqual(app.command(base + '?s=46')[-1], base + '?s=46')
            args=app.command(base)
            self.assertEqual(args[args.index('--playlist-items')+1],'1')
            self.assertEqual(app.command(base + '/video/2?s=46')[-1], base + '/video/2?s=46')
        self.assertEqual(app.video_key(root, 'X'), app.video_key(root + '/video/1?s=46', 'X'))
        self.assertNotEqual(app.video_key(root, 'X'), app.video_key(root + '/video/2', 'X'))

    def test_x_album_video_does_not_enter_photo_fallback(self):
        for selected in (1, 2):
            key = str(selected) * 32
            root = 'https://x.com/asikomenn/status/2111835376197267691'
            app.jobs[key] = dict(id=key,owner='member:'+self.owner,
                url=root if selected==1 else root+'/video/2',platform='X',
                status='queued',auto_prepare=False,include_photos=True,timings={},_started=time.monotonic())
            def run(args, *unused):
                self.assertEqual(args[-1], root if selected==1 else root+'/video/2')
                entry=dict(id=str(selected),title='Clip '+str(selected),duration=selected*10,
                    formats=[dict(format_id='mp4',height=720,vcodec='h264',acodec='aac')])
                return json.dumps(dict(_type='playlist',entries=[entry]) if selected==1 else entry)
            with patch.object(app,'run_process',side_effect=run) as runner:
                app.process(key,'inspect')
            self.assertEqual(runner.call_count,1)
            self.assertEqual(app.jobs[key]['status'],'ready')
            self.assertEqual(app.jobs[key]['duration'],selected*10)
            stored=json.loads((app.DATA/key/'source.info.json').read_text())
            self.assertEqual(stored['id'],str(selected))

    def setUp(self):
        app._last_warp_rotation = None
        app._retire_primary_extractor = False
        self.owner=app.accounts.create(self._testMethodName+'@example.invalid','pipeline-test-password',True)
        self.addCleanup(lambda:app.accounts.manage(self.owner,'delete'))

    def test_worker_retries_transient_errors_but_not_private_posts(self):
        from linkten.download_errors import make_error
        class StopWorker(BaseException):pass
        for code,succeeds,count in [('network',True,3),('rate_limit',False,3),('private',False,1)]:
            key='9'*32
            job=dict(id=key,owner='member:'+self.owner,status='queued',updated=time.time())
            app.jobs[key]=job;calls=[]
            def process(*args):
                calls.append(args)
                if succeeds and len(calls)==3:job['status']='complete';return
                raise make_error(code)
            with patch.object(app.work,'get',side_effect=[(key,'inspect'),StopWorker()]),patch.object(app.work,'task_done'),patch.object(app,'process',side_effect=process),patch.object(app.time,'sleep'),patch.object(app.state,'save'),patch.object(app.accounts,'finish_job'):
                with self.assertRaises(StopWorker):app.worker()
            self.assertEqual(len(calls),count)
            if succeeds:self.assertEqual(job['status'],'complete')
            else:
                self.assertEqual(job['error_code'],code)
                self.assertEqual(job['retryable'],code=='rate_limit')
                self.assertEqual(job['status'],'error')

    def test_photo_fallback_only_for_opted_in_tiktok_and_x(self):
        for platform,opt_in in [('TikTok',True),('X',True),('Instagram',True),('X',False)]:
            key='c'*32
            app.jobs[key]=dict(id=key,owner='member:'+self.owner,url='https://x.com/a/status/1',platform=platform,
                status='queued',include_photos=opt_in,timings={},_started=time.monotonic())
            metadata=json.dumps(dict(_type='playlist',entries=[dict(id='1',thumbnails=[dict(url='https://cdn.example/a.jpg')])]))
            def run(args,*unused):
                if '--dump-single-json' in args:raise ValueError('No video')
                self.assertIn('photo_extract.py',args[1]);return metadata
            with patch.object(app,'run_process',side_effect=run) as runner,patch.object(Path,'is_file',return_value=True),patch.object(app,'prepare_images',return_value=[dict(index=0,size=100)]):
                if opt_in and platform in ('TikTok','X'):
                    app.process(key,'inspect');self.assertEqual(app.jobs[key]['media_type'],'image')
                    self.assertEqual(runner.call_count,2)
                else:
                    with self.assertRaises(ValueError):app.process(key,'inspect')
                    self.assertEqual(runner.call_count,1)

    def test_x_metadata_without_video_formats_uses_photo_extractor(self):
        key='c'*32
        app.jobs[key]=dict(id=key,owner='member:'+self.owner,url='https://x.com/a/status/1',platform='X',
            status='queued',include_photos=True,timings={},_started=time.monotonic())
        video_metadata=json.dumps(dict(title='Tweet',formats=[],duration=5,thumbnails=[dict(url='https://cdn.example/cover.jpg')]))
        photo_metadata=json.dumps(dict(_type='playlist',entries=[dict(id='1',thumbnails=[dict(url='https://cdn.example/a.jpg')])]))
        with patch.object(app,'run_process',side_effect=[video_metadata,photo_metadata]) as runner,patch.object(app,'prepare_images',return_value=[dict(index=0,size=100)]):
            app.process(key,'inspect')
        self.assertEqual(runner.call_count,2);self.assertEqual(app.jobs[key]['media_type'],'image')

    def test_guest_photo_album_cannot_exceed_guest_disk_limit(self):
        key='d'*32
        metadata=json.dumps(dict(_type='playlist',entries=[dict(id='1',thumbnails=[dict(url='https://cdn.example/a.jpg')])]))
        for owner,size,allowed in [('guest:test',app.GUEST_DISK_BYTES+1,False),
                                   ('guest:test',app.GUEST_DISK_BYTES,True),
                                   ('member:'+self.owner,app.GUEST_DISK_BYTES+1,True)]:
            app.jobs[key]=dict(id=key,owner=owner,url='https://www.instagram.com/p/example/',
                platform='Instagram',status='queued',include_photos=True,timings={},_started=time.monotonic())
            with patch.object(app,'run_process',return_value=metadata),patch.object(Path,'is_file',return_value=True),\
                    patch.object(app,'prepare_images',return_value=[dict(index=0,size=size)]):
                if allowed:
                    app.process(key,'inspect')
                    self.assertEqual(app.jobs[key]['media_type'],'image')
                else:
                    with self.assertRaises(app.JoinPrompt):app.process(key,'inspect')


    def execute(self, expired=False, ios=False, best=False, oversized=False, select_quality=False):
        job_id = ('a' if expired else 'b') * 32
        app.jobs[job_id] = dict(id=job_id,owner='member:'+self.owner,url='https://www.youtube.com/watch?v=jNQXAC9IVRw',
            status='queued', auto_prepare=True, requested_quality='best' if ios or best else 720,
            ios_compatible=ios, select_quality=select_quality, timings={},
            _started=time.monotonic())
        calls = []
        def download(args, directory, timeout, current_id):
            calls.append(args)
            if '--dump-single-json' in args:
                selected=dict(format_id='av1',vcodec='av01',acodec='none',width=1920,height=1080,fps=60,dynamic_range='SDR',ext='mp4')
                audio=dict(format_id='251',vcodec='none',acodec='opus')
                native={**selected,'format_id':'137','vcodec':'avc1.64002a'}
                if oversized:native['filesize']=app.MAX_BYTES+1
                return json.dumps(dict(title='Test video', duration=5,
                    requested_formats=[selected,audio],
                    formats=[dict(height=h, vcodec='avc1') for h in (360,720,1080)]+[native,selected,audio]))
            if expired and len(calls) == 2:
                (directory/'process.log').write_text('HTTP Error 403: Forbidden')
                raise ValueError('Expired URL')
            (directory/'video.mp4').write_bytes(b'test video')
            return ''
        with patch.object(app, 'run_process', side_effect=download), patch.object(app,'prepare_photos',return_value=False), patch.object(app.subprocess, 'run') as probe:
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

    def test_repeat_link_keeps_quality_selection_and_reuses_verified_output(self):
        source, _, source_dir = self.execute()
        source['_cache_key'] = app.video_key(source['url'], 'YouTube')
        key = 'f' * 32
        target = dict(id=key, owner=source['owner'], url=source['url'], platform='YouTube',
                      _cache_key=source['_cache_key'], status='queued', auto_prepare=False,
                      requested_quality=None, timings={}, _started=time.monotonic())
        app.jobs[key] = target
        with patch.object(app, 'run_process') as runner:
            app.process(key, 'inspect')
            self.assertEqual(target['status'], 'ready')
            self.assertTrue(target['timings']['metadata_cache_hit'])
            target['quality'] = 720
            app.process(key, 'download')
            runner.assert_not_called()
        self.assertEqual(target['status'], 'complete')
        self.assertTrue(target['timings']['output_cache_hit'])
        self.assertEqual(target['_expires_at'],source['_expires_at'])
        self.assertTrue((app.DATA/key/'video.mp4').samefile(source_dir/'video.mp4'))

    def test_final_file_accepts_one_and_two_gib_but_rejects_one_byte_more(self):
        key = 'e' * 32
        for size in (1024**3, 2*1024**3, 2*1024**3+1):
            app.jobs[key] = dict(id=key,owner='member:'+self.owner,
                url='https://youtu.be/jNQXAC9IVRw',status='queued',quality=720,
                duration=5,timings={},_started=time.monotonic())
            def download(args,directory,*unused):
                # A sparse file exercises real stat checks without allocating gigabytes.
                with (directory/'video.mp4').open('wb') as stream:stream.truncate(size)
                return ''
            with self.subTest(size=size),patch.object(app,'run_process',side_effect=download):
                if size>app.MAX_BYTES:
                    with self.assertRaisesRegex(app.SizeLimitError,'2 GB'):app.process(key,'download')
                else:
                    app.process(key,'download')
                    self.assertEqual(app.jobs[key]['status'],'complete')
                    self.assertEqual(app.jobs[key]['size'],size)

    def test_shortcut_menu_excludes_synthetic_resolutions(self):
        job,_,_=self.execute(select_quality=True)
        self.assertEqual(job['qualities'],['best',360,720,1080])

    def test_expired_source_refreshes_once(self):
        job, calls, _ = self.execute(expired=True)
        self.assertEqual(job['status'], 'complete')
        self.assertEqual(len(calls), 3)
        self.assertEqual(calls[2][-1], job['url'])
        self.assertTrue(job['timings']['refreshed_source'])

    def test_iphone_uses_equal_quality_native_stream_and_refresh_resets_ids(self):
        job,calls,_=self.execute(ios=True,expired=True)
        self.assertEqual(job['status'],'complete')
        self.assertEqual(calls[1][calls[1].index('-f')+1],'137+251/bv*+ba/b')
        self.assertEqual(calls[2][calls[2].index('-f')+1],'bv*+ba/b')

    def test_browser_best_selection_stays_unchanged(self):
        job,calls,_=self.execute(best=True)
        self.assertEqual(job['status'],'complete')
        self.assertEqual(calls[1][calls[1].index('-f')+1],'bv*+ba/b')

    def test_tiktok_forces_ipv4_and_keeps_anonymous_cookies_only_without_user_cookies(self):
        tk_url = 'https://vt.tiktok.com/ZSpC2vT9r/'
        cmd = app.command(tk_url)
        self.assertIn('--force-ipv4', cmd)
        self.assertLess(cmd.index('--force-ipv4'), cmd.index('--'))
        self.assertEqual(cmd[-2:], ['--', tk_url])

        payload = {
            'title': 'TikTok clip',
            'duration': 14,
            'cookies': 'ttwid=anon; tt_chain_token="tok=="; Domain=.tiktok.com',
            'http_headers': {'Referer': 'https://www.tiktok.com/', 'Cookie': 'session=hdr'},
            'formats': [{
                'format_id': 'bytevc1_720p-1', 'height': 1280, 'vcodec': 'h265', 'acodec': 'none',
                'cookies': 'tt_chain_token="tok=="; Domain=.tiktok.com',
            }],
        }
        pub_id = 'a' * 31 + '1'
        app.jobs[pub_id] = dict(
            id=pub_id, owner='member:' + self.owner, url=tk_url, platform='TikTok',
            status='queued', auto_prepare=False, timings={}, _started=time.monotonic(),
        )
        with patch.object(app, 'run_process', return_value=json.dumps(payload)), \
             patch.object(app, 'prepare_photos', return_value=False):
            app.process(pub_id, 'inspect')
        pub_saved = json.loads((app.DATA / pub_id / 'source.info.json').read_text(encoding='utf-8'))
        self.assertIn('tt_chain_token', pub_saved.get('cookies', ''))
        self.assertIn('tt_chain_token', pub_saved['formats'][0].get('cookies', ''))

        # Private/ephemeral cookie runs must still strip all cookies from disk metadata.
        priv_id = 'b' * 31 + '2'
        app.jobs[priv_id] = dict(
            id=priv_id, owner='member:' + self.owner, url=tk_url, platform='TikTok',
            status='queued', auto_prepare=False, _no_reuse=True, timings={}, _started=time.monotonic(),
        )
        app.store_ephemeral_cookies(priv_id, '# Netscape HTTP Cookie File\n.tiktok.com\tTRUE\t/\tTRUE\t1999999999\tsid\tsecret\n')
        try:
            with patch.object(app, 'run_process', return_value=json.dumps(payload)), \
                 patch.object(app, 'prepare_photos', return_value=False):
                app.process(priv_id, 'inspect')
        finally:
            app.clear_ephemeral_cookies(priv_id)
        priv_saved = json.loads((app.DATA / priv_id / 'source.info.json').read_text(encoding='utf-8'))
        self.assertNotIn('cookies', priv_saved)
        self.assertNotIn('Cookie', priv_saved.get('http_headers', {}))
        self.assertNotIn('cookies', priv_saved['formats'][0])

    def test_tiktok_download_retries_transient_403_and_respects_retry_limit(self):
        tk_url = 'https://vt.tiktok.com/ZSpC2vT9r/'
        job_id = 'a' * 31 + '3'
        directory = app.DATA / job_id
        directory.mkdir(exist_ok=True)
        (directory / 'source.info.json').write_text(json.dumps({
            'title': 'TikTok clip', 'duration': 14,
            'formats': [{'format_id': 'bytevc1_720p-1', 'height': 1280, 'vcodec': 'h265', 'acodec': 'aac'}],
        }), encoding='utf-8')
        app.jobs[job_id] = dict(
            id=job_id, owner='member:' + self.owner, url=tk_url, platform='TikTok',
            status='queued', quality='best', mode='video', duration=14,
            timings={}, _started=time.monotonic(),
        )
        calls = []
        part_saw_removed = []

        def fake_dl(args, d, *_):
            calls.append(args)
            part = d / 'video.mp4.part'
            part_saw_removed.append(not part.exists())
            if len(calls) <= 2:
                part.write_bytes(b'partial')
                (d / 'process.log').write_text('ERROR: unable to download video data: HTTP Error 403: Forbidden')
                raise ValueError('403')
            (d / 'video.mp4').write_bytes(b'ok')
            return ''

        with patch.object(app, 'run_process', side_effect=fake_dl), \
             patch.object(app, 'prepare_photos', return_value=False), \
             patch.object(app.time, 'sleep'), \
             patch.object(app.subprocess, 'run') as probe:
            probe.return_value.stdout = '14.0'
            app.process(job_id, 'download')

        self.assertEqual(app.jobs[job_id]['status'], 'complete')
        self.assertEqual(len(calls), 3)
        self.assertIn('--load-info-json', calls[0])
        self.assertEqual(calls[1][-1], tk_url)
        self.assertEqual(calls[2][-1], tk_url)
        self.assertEqual(part_saw_removed, [True, True, True])
        self.assertTrue(app.jobs[job_id]['timings']['refreshed_source'])

        # Exhausting all 4 TikTok attempts raises cleanly.
        fail_id = 'a' * 31 + '4'
        (app.DATA / fail_id).mkdir(exist_ok=True)
        app.jobs[fail_id] = dict(
            id=fail_id, owner='member:' + self.owner, url=tk_url, platform='TikTok',
            status='queued', quality='best', mode='video', duration=14,
            timings={}, _started=time.monotonic(),
        )
        fail_calls = []

        def always_403(args, d, *_):
            fail_calls.append(args)
            (d / 'process.log').write_text('ERROR: unable to download video data: HTTP Error 403: Forbidden')
            raise ValueError('403')

        with patch.object(app, 'run_process', side_effect=always_403), \
             patch.object(app, 'prepare_photos', return_value=False), \
             patch.object(app.time, 'sleep'):
            with self.assertRaises(ValueError):
                app.process(fail_id, 'download')
        self.assertEqual(len(fail_calls), 4)


    def test_iphone_known_oversized_native_format_fails_before_transfer(self):
        with self.assertRaisesRegex(ValueError,'2 GB'):
            self.execute(ios=True,oversized=True)

    def test_youtube_bot_gate_rotates_warp_and_raises_transient_error(self):
        job_id = 'd' * 32
        directory = app.DATA / job_id
        directory.mkdir(exist_ok=True)
        (directory / 'source.info.json').write_text('{}', encoding='utf-8')
        fake_warp = directory / 'warp-cli'
        fake_warp.write_text('', encoding='utf-8')
        app.jobs[job_id] = dict(id=job_id, owner='member:' + self.owner,
            url='https://www.youtube.com/watch?v=jNQXAC9IVRw', status='inspecting', timings={})
        ips = iter(['2a09:bac1:1e20:8::1', '2a09:bac1:1e20:8::2', '2a09:bac5:27bc:18fa::9'])
        class DummyProc:
            pid = 99999
            returncode = 1
            def poll(self):
                return 1
            def wait(self):
                return 1
        def fake_popen(args, stdout=None, **kwargs):
            stdout.write(b"ERROR: [youtube] jNQXAC9IVRw: Sign in to confirm you're not a bot.\n")
            stdout.flush()
            return DummyProc()
        class StatusResult:
            returncode = 0
            stdout = 'Status update: Connected\n'
        with patch.object(app, 'YOUTUBE_PROXY', 'socks5://127.0.0.1:40000'), \
             patch.object(app, 'WARP_CLI', str(fake_warp)), \
             patch.object(app, 'YTDLP_WORKER_PYTHON', ''), \
             patch.object(app, 'warp_exit_ip', side_effect=lambda h, p: next(ips)), \
             patch.object(app.subprocess, 'Popen', side_effect=fake_popen), \
             patch.object(app.subprocess, 'run', return_value=StatusResult()), \
             patch.object(app.os, 'killpg', create=True), \
             patch.object(app.signal, 'SIGKILL', 9, create=True), \
             patch.object(app.time, 'sleep'):
            with self.assertRaises(app.TransientError):
                app.run_process([app.YTDLP, '--dump-single-json', '--', app.jobs[job_id]['url']], directory, 10, job_id)
        self.assertEqual(app.jobs[job_id]['timings'].get('warp_rotations'), 1)
        self.assertFalse((directory / 'source.info.json').exists())

    def test_youtube_unavailable_rotates_warp_once_then_fails_permanently(self):
        job_id = 'a' * 32
        directory = app.DATA / job_id
        directory.mkdir(exist_ok=True)
        self.addCleanup(lambda: (app.jobs.pop(job_id, None), __import__('shutil').rmtree(directory, ignore_errors=True)))
        app.jobs[job_id] = {
            'id': job_id, 'owner': 'guest:test', 'url': 'https://music.youtube.com/watch?v=pTzlvJ65BRo',
            'platform': 'YouTube', 'status': 'inspecting', 'phase': 'inspecting', 'progress': 0,
            'cancel_requested': False, 'timings': {},
        }
        fake_warp = directory / 'warp-cli'
        fake_warp.write_text('')
        ips = iter(['104.28.229.14', '104.28.229.13'])
        class DummyProc:
            pid = 99999
            returncode = 1
            def poll(self): return 1
            def wait(self): return 1
        def fake_popen(args, stdout=None, **kwargs):
            stdout.write(b"ERROR: [youtube] pTzlvJ65BRo: Video unavailable\n")
            stdout.flush()
            return DummyProc()
        class StatusResult:
            returncode = 0
            stdout = 'Status update: Connected\n'
        with patch.object(app, 'YOUTUBE_PROXY', 'socks5://127.0.0.1:40000'), \
             patch.object(app, 'WARP_CLI', str(fake_warp)), \
             patch.object(app, 'YTDLP_WORKER_PYTHON', ''), \
             patch.object(app, 'warp_exit_ip', side_effect=lambda h, p: next(ips)), \
             patch.object(app.subprocess, 'Popen', side_effect=fake_popen), \
             patch.object(app.subprocess, 'run', return_value=StatusResult()), \
             patch.object(app.os, 'killpg', create=True), \
             patch.object(app.signal, 'SIGKILL', 9, create=True), \
             patch.object(app.time, 'sleep'):
            with self.assertRaises(app.TransientError):
                app.run_process([app.YTDLP, '--dump-single-json', '--', app.jobs[job_id]['url']], directory, 10, job_id)
            self.assertEqual(app.jobs[job_id]['timings'].get('warp_rotations'), 1)
            with self.assertRaises(app.DownloadError) as ctx_err:
                app.run_process([app.YTDLP, '--dump-single-json', '--', app.jobs[job_id]['url']], directory, 10, job_id)
            self.assertEqual(ctx_err.exception.code, 'unavailable')
            self.assertEqual(app.jobs[job_id]['timings'].get('warp_rotations'), 1)

    def test_photo_inspect_hits_completed_image_cache_without_reextracting(self):
        import shutil
        url = 'https://www.instagram.com/p/DedvoaAiS7y/'
        cache_key = app.video_key(url, 'Instagram')
        src_id = '1' * 32
        dst_id = '2' * 32
        self.addCleanup(lambda: (
            shutil.rmtree(app.DATA / src_id, ignore_errors=True),
            shutil.rmtree(app.DATA / dst_id, ignore_errors=True),
            app.jobs.pop(src_id, None),
            app.jobs.pop(dst_id, None),
        ))
        (app.DATA / src_id).mkdir(exist_ok=True)
        (app.DATA / src_id / 'photo-0.jpg').write_bytes(b'cached-jpeg')
        app.jobs[src_id] = dict(
            id=src_id, owner='member:' + self.owner, url=url, platform='Instagram', _cache_key=cache_key,
            status='complete', media_type='image', items=[dict(index=0, kind='image', size=11)],
            image_count=1, updated=time.time(), _expires_at=time.time() + 120,
        )
        app.jobs[dst_id] = dict(
            id=dst_id, owner='member:' + self.owner, url=url, platform='Instagram', _cache_key=cache_key,
            status='queued', include_photos=True, timings={}, _started=time.monotonic(),
        )
        with patch.object(app, 'run_process') as runner:
            app.process(dst_id, 'inspect')
            runner.assert_not_called()
        self.assertEqual(app.jobs[dst_id]['status'], 'complete')
        self.assertTrue(app.jobs[dst_id]['timings']['output_cache_hit'])
        self.assertTrue((app.DATA / dst_id / 'photo-0.jpg').samefile(app.DATA / src_id / 'photo-0.jpg'))

    def test_prewarm_adopts_matching_quality_and_cancels_mismatch(self):
        import base64
        import shutil
        import threading
        job_id = '9' * 32
        directory = app.DATA / job_id
        directory.mkdir(exist_ok=True)
        self.addCleanup(lambda: (
            app.cancel_prewarm(job_id),
            shutil.rmtree(directory, ignore_errors=True),
            app.jobs.pop(job_id, None),
        ))
        efg = base64.urlsafe_b64encode(json.dumps({'duration_s': 11}).encode()).decode().rstrip('=')
        prog = dict(format_id='1', ext='mp4', url=f'https://cdn.example/p.mp4?efg={efg}')
        info = dict(title='Reel', duration=11,
                    requested_formats=[dict(format_id='v1080', height=1920, width=1080, vcodec='vp09', acodec='none', tbr=2500),
                                       dict(format_id='a', height=None, vcodec='none', acodec='mp4a.40.5', tbr=77)],
                    formats=[prog, dict(format_id='v1080', height=1920, width=1080, vcodec='vp09', acodec='none'),
                             dict(format_id='v720', height=1280, width=720, vcodec='vp09', acodec='none'),
                             dict(format_id='a', vcodec='none', acodec='mp4a.40.5')])
        (directory / 'source.info.json').write_text(json.dumps(info), encoding='utf-8')
        # Long or huge videos must not start speculative prewarm.
        long_job = dict(id=job_id, owner='member:' + self.owner, url='https://www.instagram.com/reel/De2bR-Gti6S/',
                        platform='Instagram', status='ready', ios_compatible=True, select_quality=True,
                        mode='video', duration=120, best_source_bytes=4100000, max_height=1920, timings={})
        with patch.object(app, '_prewarm_active', return_value=True):
            app._maybe_prewarm(long_job, job_id, directory, info)
            self.assertNotIn(job_id, app._prewarms)
        # Instagram Reels without top-level duration/filesize fall back to efg duration_s + tbr.
        ig_job = dict(long_job, duration=None, best_source_bytes=None)
        app.jobs[job_id] = ig_job
        with patch.object(app, '_prewarm_active', return_value=True), \
             patch.object(app, '_run_prewarm'):
            app._maybe_prewarm(ig_job, job_id, directory, info)
            self.assertIn(job_id, app._prewarms)
            app._prewarms.pop(job_id, None)
        # Matching max numeric quality adopts prewarm without re-running download.
        app.jobs[job_id] = dict(long_job, duration=11, quality=1920, _started=time.monotonic())
        prewarm_dir = directory / '_prewarm'
        prewarm_dir.mkdir(exist_ok=True)
        ready_file = prewarm_dir / 'video.mp4'
        ready_file.write_bytes(b'prepared-h264')
        done = threading.Event(); done.set()
        app._prewarms[job_id] = dict(cancel=threading.Event(), done=done, file=ready_file, transcoded=True,
                                     preferred=None, max_height=1920, transfer_merge=0.2, iphone_prepare=3.1)
        with patch.object(app, 'run_process', side_effect=AssertionError('Should adopt prewarm')), \
             patch.object(app, 'prepare_photos', side_effect=AssertionError('Already normalized')), \
             patch.object(app.subprocess, 'run') as probe:
            probe.return_value.stdout = '11.0'
            app.process(job_id, 'download')
        self.assertEqual(app.jobs[job_id]['status'], 'complete')
        self.assertTrue(app.jobs[job_id]['timings']['prewarm_hit'])
        self.assertTrue((directory / 'video.mp4').is_file())
        self.assertFalse(prewarm_dir.exists())
        # Lower quality (720p) cancels prewarm and runs the requested lower-res download.
        cancel_ev = threading.Event()
        app._prewarms[job_id] = dict(cancel=cancel_ev, done=done, file=ready_file, transcoded=True,
                                     preferred=None, max_height=1920, transfer_merge=0.2, iphone_prepare=3.1)
        app.jobs[job_id].update(status='queued', quality=1280, _started=time.monotonic(), timings={})
        def fake_dl(args, d, *_):
            (d / 'video.mp4').write_bytes(b'720p')
            return ''
        with patch.object(app, 'run_process', side_effect=fake_dl) as dl, \
             patch.object(app, 'prepare_photos', return_value=False), \
             patch.object(app.subprocess, 'run') as probe:
            probe.return_value.stdout = '11.0'
            app.process(job_id, 'download')
        self.assertTrue(cancel_ev.is_set())
        dl.assert_called_once()
        self.assertNotIn('prewarm_hit', app.jobs[job_id]['timings'])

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

    def test_secondary_extractor_pool_reuses_and_drains_on_stop(self):
        from unittest.mock import MagicMock
        app._extractor_pool.clear()
        proc1 = MagicMock(pid=101); proc1.poll.return_value = None
        proc2 = MagicMock(pid=102); proc2.poll.return_value = None
        with patch.object(app, '_start_extractor_proc', side_effect=[proc1, proc2]) as starter, \
             patch.object(app.os, 'killpg', create=True), \
             patch.object(app.signal, 'SIGKILL', 9, create=True):
            acquired = app._acquire_secondary_extractor()
            self.assertIs(acquired, proc1)
            app._release_secondary_extractor(proc1, retire=False)
            self.assertIs(app._acquire_secondary_extractor(), proc1)
            self.assertEqual(starter.call_count, 1)
            app._release_secondary_extractor(proc1, retire=False)
            app._release_secondary_extractor(proc2, retire=True)
            proc2.wait.assert_called_once()
            app.stop_extractor()
            proc1.wait.assert_called_once()
            self.assertEqual(app._extractor_pool, [])


if __name__ == '__main__':
    unittest.main()
