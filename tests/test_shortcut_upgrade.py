import io
import zipfile
"""Comprehensive tests for server-side Shortcut speed & UX upgrades (zero .shortcut changes)."""
import base64
import importlib
import json
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import MagicMock, patch

sandbox = tempfile.TemporaryDirectory()
os.environ.setdefault('SESSION_SECRET', 'test-only')
os.environ.setdefault('PANEL_PASSWORD_SHA256', 'test-only')
os.environ.setdefault('DATA_DIR', sandbox.name)
os.environ.setdefault('NGINX_ACCEL', '0')
os.environ.setdefault('AKIS_SKIP_WORKERS', '1')

from linkten.accounts import Accounts
from linkten.instagram_photos import prepare_images
from linkten.ios_media import instant_qualities, native_format, prepare_photos
from linkten.shortcut_details import quality_options, resolve_quality

app = importlib.import_module('app')


class ShortcutUpgradeTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.store = Accounts(self.root / 'members.sqlite3')
        self.uid = self.store.create('upgrade@example.invalid', 'test-password-123', True)
        self.store.trust_ip(self.uid, '127.0.0.1')
        self.browser_tok = self.store.login('upgrade@example.invalid', 'test-password-123', True)
        self.sc_token = self.store.rotate_shortcut(self.uid)
        self.sc_headers = {'Authorization': 'Bearer ' + self.sc_token}
        self.jobs = {}
        for name, val in [('accounts', self.store), ('jobs', self.jobs), ('DATA', self.root), ('NGINX_ACCEL', False)]:
            p = patch.object(app, name, val)
            p.start()
            self.addCleanup(p.stop)
        self.client = app.app.test_client()
        self.base = 'https://video.ardakaratas.com.tr'

    def test_tiktok_and_instagram_native_h264_with_missing_dynamic_range(self):
        # TikTok: bytevc1 (h265) selected by default, play_addr_h264 available at same 1080x1920, dynamic_range=None.
        tiktok_info = {
            'vcodec': 'h265', 'acodec': 'aac', 'width': 1080, 'height': 1920, 'ext': 'mp4',
            'requested_formats': None,
            'formats': [
                {'format_id': 'play_addr_h264', 'vcodec': 'h264', 'acodec': 'aac', 'width': 1080, 'height': 1920, 'ext': 'mp4'},
                {'format_id': 'bytevc1_1080p', 'vcodec': 'h265', 'acodec': 'aac', 'width': 1080, 'height': 1920, 'ext': 'mp4'},
            ],
        }
        self.assertEqual(native_format(tiktok_info), 'play_addr_h264')

        # Instagram 720p Reel: VP9 DASH + progressive H264 format '3', dynamic_range=None, fps=None.
        efg = base64.urlsafe_b64encode(
            json.dumps({'vencode_tag': 'xpv_progressive.INSTAGRAM.CLIPS.C3.720.progressive_h264', 'duration_s': 15}).encode()
        ).decode().rstrip('=')
        ig_720 = {
            'requested_formats': [
                {'format_id': 'dash-v', 'vcodec': 'vp09.00', 'acodec': 'none', 'width': 720, 'height': 1280, 'ext': 'mp4'},
                {'format_id': 'dash-a', 'vcodec': 'none', 'acodec': 'mp4a.40.5', 'ext': 'm4a'},
            ],
            'formats': [
                {'format_id': '3', 'ext': 'mp4', 'vcodec': None, 'acodec': None, 'url': f'https://cdn.example/v.mp4?efg={efg}'},
                {'format_id': 'dash-v', 'vcodec': 'vp09.00', 'acodec': 'none', 'width': 720, 'height': 1280, 'ext': 'mp4'},
                {'format_id': 'dash-a', 'vcodec': 'none', 'acodec': 'mp4a.40.5', 'ext': 'm4a'},
            ],
        }
        self.assertEqual(native_format(ig_720), '3')

        # Mixed VP9 1080p + native H264 720p highlights 720p with 'Anında' and resolves back to 1280.
        ig_1080 = {
            'requested_formats': [
                {'format_id': 'dash-1080', 'vcodec': 'vp09.00', 'acodec': 'none', 'width': 1080, 'height': 1920, 'ext': 'mp4'},
                {'format_id': 'dash-a', 'vcodec': 'none', 'acodec': 'mp4a.40.5', 'ext': 'm4a'},
            ],
            'formats': ig_720['formats'] + [
                {'format_id': 'dash-1080', 'vcodec': 'vp09.00', 'acodec': 'none', 'width': 1080, 'height': 1920, 'ext': 'mp4'},
            ],
        }
        inst = instant_qualities(ig_1080, ['best', 1280, 1920])
        self.assertEqual(inst, [1280])
        job = {
            'qualities': ['best', 1280, 1920],
            'quality_labels': {'1080p': 1920, '720p': 1280},
            'instant_qualities': inst,
            'estimates': {'video': {'1920': 4_000_000, '1280': 1_200_000}},
        }
        opts = quality_options(job, app.MAX_BYTES)
        self.assertIn('Anında', opts[-1]['display'])
        self.assertNotIn('Anında', opts[0]['display'])
        self.assertEqual(resolve_quality(job, opts[-1]['display'], app.MAX_BYTES), 1280)

    def test_long_polling_wakes_immediately_on_status_transition(self):
        job_id = '1' * 32
        self.jobs[job_id] = dict(
            id=job_id, owner='member:' + self.uid, status='inspecting', phase='inspect',
            updated=time.time(), qualities=['best', 1080], url='https://youtu.be/jNQXAC9IVRw', platform='YouTube',
        )

        def finish_soon():
            time.sleep(0.12)
            with app.lock:
                self.jobs[job_id]['status'] = 'ready'
                app.state.save(self.jobs[job_id])

        alive_mock = MagicMock()
        alive_mock.is_alive.return_value = True
        with patch.object(app, 'worker_thread', alive_mock):
            t0 = time.monotonic()
            threading.Thread(target=finish_soon, daemon=True).start()
            resp = self.client.get(f'/indir/api/shortcut/jobs/{job_id}', base_url=self.base, headers=self.sc_headers)
            elapsed = time.monotonic() - t0
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json['status'], 'ready')
        self.assertGreaterEqual(elapsed, 0.10)
        self.assertLess(elapsed, 0.60)

    def test_shortcut_quality_modes_without_new_shortcut_file(self):
        self.client.post('/indir/api/login', base_url=self.base,
                         json={'email': 'upgrade@example.invalid', 'password': 'test-password-123'})
        status_resp = self.client.get('/indir/api/shortcut-key', base_url=self.base)
        self.assertEqual(status_resp.json['quality_mode'], 'ask')

        # Switch to 'best' (one-tap auto download)
        upd = self.client.post('/indir/api/shortcut-key', base_url=self.base,
                               json={'action': 'mode', 'quality_mode': 'best'})
        self.assertEqual(upd.status_code, 200)
        self.assertEqual(upd.json['quality_mode'], 'best')

        url = 'https://www.instagram.com/reel/De4T-y6NYFH/'
        with patch.object(app, 'validate_url', return_value=(url, 'Instagram')), \
             patch.object(app, 'admit_work'), patch.object(app.work, 'put_nowait'):
            created = self.client.post(
                '/indir/api/shortcut/inspect', base_url=self.base, headers=self.sc_headers,
                json={'url': url, 'select_quality': True, 'ios_compatible': True, 'include_photos': True},
            )
        self.assertEqual(created.status_code, 202)
        best_job = self.jobs[created.json['id']]
        self.assertTrue(best_job['auto_prepare'])
        self.assertEqual(best_job['requested_quality'], 'best')

        # Switch to '720' auto mode and verify portrait 720p (height 1280) auto-triggers download
        self.client.post('/indir/api/shortcut-key', base_url=self.base,
                         json={'action': 'mode', 'quality_mode': '720'})
        jid = '2' * 32
        self.jobs[jid] = dict(
            id=jid, owner='member:' + self.uid, url=url, platform='Instagram',
            status='queued', auto_prepare=False, requested_quality=None,
            ios_compatible=True, select_quality=True, _shortcut_auto_mode='720',
            timings={}, _started=time.monotonic(),
        )
        fake_meta = json.dumps({
            'title': 'Reel', 'duration': 10,
            'formats': [
                {'format_id': 'v720', 'width': 720, 'height': 1280, 'vcodec': 'h264', 'acodec': 'aac', 'ext': 'mp4'},
                {'format_id': 'v1080', 'width': 1080, 'height': 1920, 'vcodec': 'vp09', 'acodec': 'none', 'ext': 'mp4'},
            ],
        })

        def fake_run(args, d, *_):
            if '--dump-single-json' in args:
                return fake_meta
            (d / 'video.mp4').write_bytes(b'mp4data')
            return ''

        with patch.object(app, 'run_process', side_effect=fake_run), \
             patch.object(app, 'prepare_photos', side_effect=lambda f, t, r, platform=None, probed_out=None: (probed_out.update(duration=10.0) if isinstance(probed_out, dict) else None) or False), \
             patch.object(app.subprocess, 'run', side_effect=AssertionError('Redundant 3rd ffprobe should be skipped!')):
            app.process(jid, 'inspect')
        self.assertEqual(self.jobs[jid]['status'], 'complete')
        self.assertEqual(self.jobs[jid]['quality'], 1280)

    def test_fast_mode_picks_highest_native_quality_without_transcoding(self):
        from linkten.ios_media import fast_native_quality
        self.client.post('/indir/api/login', base_url=self.base,
                         json={'email': 'upgrade@example.invalid', 'password': 'test-password-123'})
        upd = self.client.post('/indir/api/shortcut-key', base_url=self.base,
                               json={'action': 'mode', 'quality_mode': 'fast'})
        self.assertEqual(upd.status_code, 200)
        self.assertEqual(upd.json['quality_mode'], 'fast')

        # 1080p VP9 + 720p progressive H.264 -> fast mode selects 1280 (720p native H.264)
        efg = base64.urlsafe_b64encode(
            json.dumps({'vencode_tag': 'xpv_progressive.INSTAGRAM.CLIPS.C3.720.dash_baseline_1_v1'}).encode()
        ).decode().rstrip('=')
        ig_info = {
            'requested_formats': [
                {'format_id': 'v1080', 'width': 1080, 'height': 1920, 'vcodec': 'vp09', 'acodec': 'none', 'dynamic_range': 'SDR'},
                {'format_id': 'a', 'vcodec': 'none', 'acodec': 'mp4a.40.5', 'ext': 'm4a'},
            ],
            'formats': [
                {'format_id': '1', 'ext': 'mp4', 'vcodec': None, 'acodec': None, 'url': f'https://cdn.example/v.mp4?efg={efg}'},
                {'format_id': 'v720', 'width': 720, 'height': 1280, 'vcodec': 'vp09', 'acodec': 'none', 'dynamic_range': 'SDR'},
                {'format_id': 'v1080', 'width': 1080, 'height': 1920, 'vcodec': 'vp09', 'acodec': 'none', 'dynamic_range': 'SDR'},
                {'format_id': 'a', 'vcodec': 'none', 'acodec': 'mp4a.40.5', 'ext': 'm4a'},
            ],
        }
        self.assertEqual(fast_native_quality(ig_info, [1920, 1280], {'1080p': 1920, '720p': 1280}), 1280)

        # Native H.264 or SDR HEVC at best keeps 'best'
        tt_hevc = {
            'requested_formats': [
                {'format_id': 'bytevc1_720p', 'width': 720, 'height': 1280, 'vcodec': 'h265', 'acodec': 'aac', 'dynamic_range': 'SDR'},
            ],
            'formats': [
                {'format_id': 'bytevc1_720p', 'width': 720, 'height': 1280, 'vcodec': 'h265', 'acodec': 'aac', 'dynamic_range': 'SDR'},
            ],
        }
        self.assertEqual(fast_native_quality(tt_hevc, [1280], {'720p': 1280}), 'best')

        # 4K VP9 YouTube with 1080p H.264 -> fast mode selects 1080
        yt_4k = {
            'requested_formats': [
                {'format_id': '313', 'width': 3840, 'height': 2160, 'fps': 30, 'vcodec': 'vp9', 'acodec': 'none', 'dynamic_range': 'SDR'},
                {'format_id': '251', 'vcodec': 'none', 'acodec': 'opus', 'ext': 'webm'},
            ],
            'formats': [
                {'format_id': '140', 'vcodec': 'none', 'acodec': 'mp4a.40.2', 'ext': 'm4a'},
                {'format_id': '137', 'width': 1920, 'height': 1080, 'fps': 30, 'vcodec': 'avc1.640028', 'acodec': 'none', 'ext': 'mp4', 'dynamic_range': 'SDR'},
                {'format_id': '313', 'width': 3840, 'height': 2160, 'fps': 30, 'vcodec': 'vp9', 'acodec': 'none', 'ext': 'webm', 'dynamic_range': 'SDR'},
            ],
        }
        self.assertEqual(fast_native_quality(yt_4k, [2160, 1080], {'2160p': 2160, '1080p': 1080}), 1080)

        # End-to-end inspect with quality_mode='fast'
        url = 'https://www.instagram.com/reel/De4T-y6NYFH/'
        jid = 'f' * 32
        self.jobs[jid] = dict(
            id=jid, owner='member:' + self.uid, url=url, platform='Instagram',
            status='queued', auto_prepare=False, requested_quality=None,
            ios_compatible=True, select_quality=True, _shortcut_auto_mode='fast',
            timings={}, _started=time.monotonic(),
        )
        fake_meta = json.dumps({
            'title': 'Reel', 'duration': 10,
            'requested_formats': ig_info['requested_formats'],
            'formats': ig_info['formats'],
        })
        def fake_run(args, d, *_):
            if '--dump-single-json' in args:
                return fake_meta
            (d / 'video.mp4').write_bytes(b'mp4data')
            return ''
        with patch.object(app, 'run_process', side_effect=fake_run),              patch.object(app, 'prepare_photos', side_effect=lambda f, t, r, platform=None, probed_out=None: (probed_out.update(duration=10.0) if isinstance(probed_out, dict) else None) or False),              patch.object(app.subprocess, 'run', side_effect=AssertionError('Redundant ffprobe skipped')):
            app.process(jid, 'inspect')
        self.assertEqual(self.jobs[jid]['status'], 'complete')
        self.assertEqual(self.jobs[jid]['quality'], 1280)

    def test_multi_video_and_mixed_instagram_carousel_in_shortcut(self):
        jid = '3' * 32
        url = 'https://www.instagram.com/p/MixedPost123/'
        self.jobs[jid] = dict(
            id=jid, owner='member:' + self.uid, url=url, platform='Instagram',
            status='queued', auto_prepare=False, requested_quality=None,
            ios_compatible=True, include_photos=True, select_quality=True,
            timings={}, _started=time.monotonic(),
        )
        carousel = json.dumps({
            '_type': 'playlist',
            'title': 'Mixed Carousel',
            'entries': [
                {'id': 'v1', 'title': 'Clip 1', 'duration': 8,
                 'formats': [{'format_id': 'm1', 'width': 720, 'height': 1280, 'vcodec': 'h264', 'acodec': 'aac', 'ext': 'mp4'}]},
                {'id': 'v2', 'title': 'Clip 2', 'duration': 12,
                 'formats': [{'format_id': 'm2', 'width': 1080, 'height': 1920, 'vcodec': 'h264', 'acodec': 'aac', 'ext': 'mp4'}]},
                {'id': 'p1', 'title': 'Photo 1', 'formats': [],
                 'thumbnails': [{'url': 'https://cdn.example/p1.jpg'}]},
                {'id': 'p2', 'title': 'Photo 2', 'formats': [],
                 'thumbnails': [{'url': 'https://cdn.example/p2.jpg'}]},
            ],
        })
        with patch.object(app, 'run_process', return_value=carousel):
            app.process(jid, 'inspect')

        self.assertEqual(self.jobs[jid]['status'], 'ready')
        self.assertEqual(self.jobs[jid]['mixed_photo_count'], 2)
        self.assertEqual(len(self.jobs[jid]['video_entries']), 2)

        poll = self.client.get(f'/indir/api/shortcut/jobs/{jid}', base_url=self.base, headers=self.sc_headers).json
        menu = poll['menu_choices']
        self.assertTrue(any(c.startswith('1. Video · En yüksek kalite') for c in menu))
        self.assertTrue(any(c.startswith('2. Video · En yüksek kalite') for c in menu))
        self.assertIn('Tüm fotoğrafları kaydet (2 fotoğraf)', menu)

        # Pick Video 2 from the Shortcut menu
        v2_choice = next(c for c in menu if c.startswith('2. Video · En yüksek kalite'))
        with patch.object(app, 'admit_work'), patch.object(app.work, 'put_nowait') as q_put:
            dl_resp = self.client.post(
                f'/indir/api/shortcut/jobs/{jid}/download', base_url=self.base, headers=self.sc_headers,
                json={'quality': v2_choice, 'quality_feedback': True},
            )
        self.assertEqual(dl_resp.status_code, 202)
        self.assertEqual(dl_resp.json['accepted'], 'yes')
        self.assertEqual(self.jobs[jid]['selected_video'], 2)
        q_put.assert_called_once_with((jid, 'download'))

        # Reset to ready and pick 'Tüm fotoğrafları kaydet (2 fotoğraf)'
        self.jobs[jid]['status'] = 'ready'
        with patch.object(app, 'admit_work'), patch.object(app.work, 'put_nowait') as q_put2:
            ph_resp = self.client.post(
                f'/indir/api/shortcut/jobs/{jid}/download', base_url=self.base, headers=self.sc_headers,
                json={'quality': 'Tüm fotoğrafları kaydet (2 fotoğraf)', 'quality_feedback': True},
            )
        self.assertEqual(ph_resp.status_code, 202)
        self.assertEqual(ph_resp.json['accepted'], 'yes')
        q_put2.assert_called_once_with((jid, 'photos'))

    def test_parallel_photo_preparation_runs_concurrently(self):
        entries = [
            {'id': str(i), 'formats': [], 'thumbnails': [{'url': f'https://cdn.example/{i}.jpg'}]}
            for i in range(4)
        ]
        barrier = threading.Barrier(4, timeout=2.0)

        def concurrent_run(args):
            # All 4 download_one calls must enter concurrently for the barrier not to BrokenBarrierError!
            barrier.wait()
            out_arg = args[args.index('-o') + 1]
            target = Path(out_arg.replace('.%(ext)s', '.jpg'))
            target.write_bytes(b'jpeg-bytes')

        with tempfile.TemporaryDirectory() as tmp:
            with patch('linkten.instagram_photos.subprocess.run') as probe:
                probe.return_value.stdout = json.dumps({'streams': [{'codec_name': 'mjpeg', 'width': 800, 'height': 800}]})
                items = prepare_images(entries, Path(tmp), ['yt-dlp', '--', 'https://www.instagram.com/p/x/'], '/tools', concurrent_run)
        self.assertEqual(len(items), 4)


    def test_instant_zero_wait_menu_and_deferred_download_handoff(self):
        alive_mock = MagicMock()
        alive_mock.is_alive.return_value = True
        url = 'https://www.instagram.com/reel/De4T-y6NYFH/'
        with patch.object(app, 'worker_thread', alive_mock),              patch.object(app, 'validate_url', return_value=(url, 'Instagram')),              patch.object(app, 'admit_work'), patch.object(app.work, 'put_nowait'):
            t0 = time.monotonic()
            ins = self.client.post(
                '/indir/api/shortcut/inspect', base_url=self.base, headers=self.sc_headers,
                json={'url': url, 'select_quality': True, 'ios_compatible': True, 'include_photos': True},
            )
            jid = ins.json['id']
            # Job is still 'queued' (inspect hasn't even started!), yet GET returns 'ready' in 0ms!
            poll = self.client.get(f'/indir/api/shortcut/jobs/{jid}', base_url=self.base, headers=self.sc_headers)
            elapsed = time.monotonic() - t0

        self.assertLess(elapsed, 0.05)
        self.assertEqual(poll.json['status'], 'ready')
        self.assertEqual(poll.json['menu_choices'], ['En yüksek kalite', 'En yüksek kalite - filigranlı', '1080p', '720p', '540p'])
        self.assertTrue(all('MB' not in c and 'boyut' not in c for c in poll.json['menu_choices']))

        # Fast tap BEFORE inspect finishes records deferred choice and hands off to download when inspect completes!
        dl = self.client.post(
            f'/indir/api/shortcut/jobs/{jid}/download', base_url=self.base, headers=self.sc_headers,
            json={'quality': '720p', 'quality_feedback': True},
        )
        self.assertEqual(dl.status_code, 202)
        self.assertEqual(dl.json['accepted'], 'yes')
        self.assertTrue(self.jobs[jid]['_deferred_choice'])

        fake_meta = json.dumps({
            'title': 'Instant Reel', 'duration': 12,
            'formats': [
                {'format_id': 'v720', 'width': 720, 'height': 1280, 'vcodec': 'h264', 'acodec': 'aac', 'ext': 'mp4'},
                {'format_id': 'v1080', 'width': 1080, 'height': 1920, 'vcodec': 'vp09', 'acodec': 'none', 'ext': 'mp4'},
            ],
        })
        with patch.object(app, 'run_process', return_value=fake_meta),              patch.object(app.work, 'put_nowait') as q_put:
            app.process(jid, 'inspect')
        self.assertEqual(self.jobs[jid]['quality'], 1280)
        q_put.assert_called_once_with((jid, 'download'))


    def test_v14_inline_state_mp3_audio_and_zip_photo_archive(self):
        alive_mock = MagicMock()
        alive_mock.is_alive.return_value = True
        url = 'https://www.instagram.com/reel/De4T-y6NYFH/'
        with patch.object(app, 'worker_thread', alive_mock), \
             patch.object(app, 'validate_url', return_value=(url, 'Instagram')), \
             patch.object(app, 'admit_work'), patch.object(app.work, 'put_nowait'):
            # 1. v14 inline_state inspect returns full ready menu + MP3 option in ONE single HTTP call
            ins = self.client.post(
                '/indir/api/shortcut/inspect', base_url=self.base, headers=self.sc_headers,
                json={
                    'url': url, 'select_quality': True, 'ios_compatible': True,
                    'include_photos': True, 'client_version': 14, 'inline_state': True,
                },
            )
            self.assertEqual(ins.status_code, 202)
            self.assertEqual(ins.json['status'], 'ready')
            self.assertEqual(
                ins.json['menu_choices'],
                ['En yüksek kalite', 'En yüksek kalite - filigranlı', '1080p', '720p', '540p', 'Sadece Ses (MP3)'],
            )
            jid = ins.json['id']

            # 2. Choosing Sadece Ses (MP3) with inline_state wakes up immediately with media_type='audio'
            def finish_audio_soon():
                time.sleep(0.08)
                d = self.root / jid
                d.mkdir(exist_ok=True)
                (d / 'video.mp3').write_bytes(b'ID3-MOCK-MP3-DATA')
                with app.lock:
                    self.jobs[jid].update(
                        status='complete', phase='complete', mode='audio', quality=320,
                        title='Harika Muzik', duration=15, size=17, updated=time.time(),
                    )
                    app.state.save(self.jobs[jid])

            threading.Thread(target=finish_audio_soon, daemon=True).start()
            t0 = time.monotonic()
            dl = self.client.post(
                f'/indir/api/shortcut/jobs/{jid}/download', base_url=self.base, headers=self.sc_headers,
                json={'quality': 'Sadece Ses (MP3)', 'quality_feedback': True, 'inline_state': True},
            )
            elapsed = time.monotonic() - t0
            self.assertEqual(dl.status_code, 202)
            self.assertLess(elapsed, 0.5)
            self.assertEqual(dl.json['accepted'], 'yes')
            self.assertEqual(dl.json['status'], 'complete')
            self.assertEqual(dl.json['media_type'], 'audio')
            self.assertEqual(dl.json['download_filename'], 'Harika Muzik.mp3')

        # 3. Photo carousel /archive returns uncompressed ZIP with exact ordered JPEGs and deduplicates history
        pjid = '8' * 32
        pdir = self.root / pjid
        pdir.mkdir(parents=True, exist_ok=True)
        raw_jpegs = [b'\xff\xd8\xff\xe0PHOTO_ONE', b'\xff\xd8\xff\xe0PHOTO_TWO', b'\xff\xd8\xff\xe0PHOTO_THREE']
        for idx, payload in enumerate(raw_jpegs):
            (pdir / f'photo-{idx}.jpg').write_bytes(payload)
        self.jobs[pjid] = dict(
            id=pjid, owner='member:' + self.uid, url='https://www.instagram.com/p/Cxyz123/',
            platform='Instagram', status='complete', media_type='image', title='Tatiller',
            items=[{'index': i} for i in range(3)], image_count=3,
            updated=time.time(), _expires_at=time.time() + 1800,
        )
        arch_resp = self.client.get(
            f'/indir/api/shortcut/jobs/{pjid}/archive', base_url=self.base, headers=self.sc_headers,
        )
        self.assertEqual(arch_resp.status_code, 200)
        self.assertEqual(arch_resp.mimetype, 'application/zip')
        self.assertIn(f'LINKTEN-{pjid}.zip', arch_resp.headers.get('Content-Disposition', ''))
        with zipfile.ZipFile(io.BytesIO(arch_resp.data), 'r') as zf:
            self.assertEqual(zf.namelist(), ['LINKTEN-01.jpg', 'LINKTEN-02.jpg', 'LINKTEN-03.jpg'])
            for idx, name in enumerate(zf.namelist()):
                self.assertEqual(zf.getinfo(name).compress_type, zipfile.ZIP_STORED)
                self.assertEqual(zf.read(name), raw_jpegs[idx])
        # Unauthenticated request must fail 401
        unauth = self.client.get(f'/indir/api/shortcut/jobs/{pjid}/archive', base_url=self.base)
        self.assertEqual(unauth.status_code, 401)


    def test_watermarked_menu_option_and_real_ffmpeg_burn_in(self):
        import subprocess
        ff_dir = '/opt/video-downloader/bin'
        ff = Path(ff_dir) / 'ffmpeg'
        if not ff.is_file():
            self.skipTest('Linux ffmpeg binary unavailable locally')
        clip = self.root / 'wm-sample.mp4'
        subprocess.run(
            [str(ff), '-y', '-f', 'lavfi', '-i', 'color=c=#182038:s=720x1280:r=24:d=1',
             '-f', 'lavfi', '-i', 'sine=frequency=440:duration=1',
             '-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p',
             '-c:a', 'aac', str(clip)],
            check=True, capture_output=True,
        )
        # Without watermark=True, already-compatible H.264/AAC skips transcoding
        self.assertFalse(prepare_photos(clip, ff_dir, lambda cmd: subprocess.run(cmd, check=True, capture_output=True)))
        raw_before = subprocess.check_output(
            [str(ff), '-v', 'error', '-i', str(clip), '-vf', 'crop=200:100:520:1180',
             '-frames:v', '1', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'],
        )
        # With watermark=True, burns Linkten badge cleanly in 1 pass
        self.assertTrue(prepare_photos(
            clip, ff_dir, lambda cmd: subprocess.run(cmd, check=True, capture_output=True), watermark=True,
        ))
        raw_after = subprocess.check_output(
            [str(ff), '-v', 'error', '-i', str(clip), '-vf', 'crop=200:100:520:1180',
             '-frames:v', '1', '-f', 'rawvideo', '-pix_fmt', 'rgb24', '-'],
        )
        self.assertNotEqual(raw_before, raw_after)

    def test_youtube_and_exact_mode_skip_blind_instant_menu_and_expose_title_prompt(self):
        alive_mock = MagicMock()
        alive_mock.is_alive.return_value = True
        yt_url = 'https://www.youtube.com/watch?v=jNQXAC9IVRw'
        ig_url = 'https://www.instagram.com/reel/De4T-y6NYFH/'
        with patch.object(app, 'worker_thread', alive_mock), \
             patch.object(app, 'admit_work'), patch.object(app.work, 'put_nowait'):
            # YouTube never enables blind instant menu even in default 'ask' mode
            with patch.object(app, 'validate_url', return_value=(yt_url, 'YouTube')):
                yt_ins = self.client.post(
                    '/indir/api/shortcut/inspect', base_url=self.base, headers=self.sc_headers,
                    json={'url': yt_url, 'select_quality': True, 'ios_compatible': True, 'client_version': 16},
                )
            self.assertEqual(yt_ins.status_code, 202)
            self.assertFalse(self.jobs[yt_ins.json['id']].get('_instant_menu'))

            # Exact mode disables blind instant menu on Instagram Reels too
            self.client.post('/indir/api/login', base_url=self.base,
                             json={'email': 'upgrade@example.invalid', 'password': 'test-password-123'})
            mode_resp = self.client.post('/indir/api/shortcut-key', base_url=self.base,
                                         json={'action': 'mode', 'quality_mode': 'exact'})
            self.assertEqual(mode_resp.status_code, 200)
            self.assertEqual(mode_resp.json['quality_mode'], 'exact')
            self.assertEqual(mode_resp.json['latest_version'], 16)

            with patch.object(app, 'validate_url', return_value=(ig_url, 'Instagram')):
                ig_ins = self.client.post(
                    '/indir/api/shortcut/inspect', base_url=self.base, headers=self.sc_headers,
                    json={'url': ig_url, 'select_quality': True, 'ios_compatible': True, 'client_version': 16},
                )
            self.assertEqual(ig_ins.status_code, 202)
            self.assertTrue(self.jobs[ig_ins.json['id']].get('_exact_menu'))
            self.assertFalse(self.jobs[ig_ins.json['id']].get('_instant_menu'))

        # Ready job returns menu_prompt with title and update_available flag
        jid = yt_ins.json['id']
        self.jobs[jid].update(status='ready', title='Harika 4K Belgesel', qualities=['best', 1080, 2160],
                              quality_labels={'2160p': 2160, '1080p': 1080})
        poll = self.client.get(f'/indir/api/shortcut/jobs/{jid}?v=16', base_url=self.base, headers=self.sc_headers).json
        self.assertEqual(poll['menu_prompt'], 'Harika 4K Belgesel · Kalite seç')
        self.assertEqual(poll['latest_client_version'], 16)
        self.assertFalse(poll['update_available'])

        # Older client reports update_available=True and v>=14 polling uses SHORTCUT_INLINE_WAIT
        self.jobs[jid]['_client_version'] = 14
        seen_waits = []
        with patch.object(app, 'wait_for_shortcut_job', side_effect=lambda j, timeout=None: seen_waits.append(timeout)):
            p16 = self.client.get(f'/indir/api/shortcut/jobs/{jid}?v=16', base_url=self.base, headers=self.sc_headers).json
            self.client.get(f'/indir/api/shortcut/jobs/{jid}', base_url=self.base, headers=self.sc_headers)
        self.assertTrue(p16['update_available'])
        self.assertEqual(seen_waits, [app.SHORTCUT_INLINE_WAIT, app.SHORTCUT_INLINE_WAIT])

    def test_tiktok_photo_url_skips_ytdlp_and_uses_photo_extractor_directly(self):
        jid = '4' * 32
        url = 'https://www.tiktok.com/@creator/photo/7500000000000000001'
        self.jobs[jid] = dict(
            id=jid, owner='member:' + self.uid, url=url, platform='TikTok',
            status='queued', auto_prepare=False, requested_quality=None,
            include_photos=True, select_quality=True, _client_version=16,
            timings={}, _started=time.monotonic(),
        )
        fake_photo_meta = json.dumps({
            '_type': 'playlist', 'title': 'TikTok Slayt',
            'entries': [{'id': '0', 'formats': [], 'thumbnails': [{'url': 'https://cdn.example/p0.jpg'}]}],
            'music': {'url': 'https://cdn.example/m.mp3', 'ext': 'mp3', 'duration': 15},
        })
        called_cmds = []

        def fake_run(cmd, *_):
            called_cmds.append(cmd)
            return fake_photo_meta

        with patch.object(app, '_photo_extract_command', return_value=['/photo-py', 'photo_extract.py', url]), \
             patch.object(app, 'run_process', side_effect=fake_run):
            app.process(jid, 'inspect')

        self.assertEqual(len(called_cmds), 1)
        self.assertEqual(called_cmds[0][1], 'photo_extract.py')
        self.assertEqual(self.jobs[jid]['status'], 'ready')
        self.assertTrue(self.jobs[jid]['photo_post'])
        self.assertTrue(self.jobs[jid]['photo_music'])

    def test_photo_post_retry_preserves_video_audio_and_photos_targets(self):
        fake_photo_meta = json.dumps({
            '_type': 'playlist', 'title': 'Müzikli Gönderi',
            'entries': [{'id': '0', 'formats': [], 'thumbnails': [{'url': 'https://cdn.example/p0.jpg'}]}],
            'music': {'url': 'https://cdn.example/m.mp3', 'ext': 'mp3', 'duration': 12},
        })
        for target_mode, expected_ext in (('video', 'mp4'), ('audio', 'mp3')):
            jid = ('5' if target_mode == 'video' else '6') * 32
            d = self.root / jid
            d.mkdir(exist_ok=True)
            (d / 'source-photos.json').write_text(json.dumps([{'id': '0', 'formats': [], 'thumbnails': [{'url': 'https://cdn.example/p0.jpg'}]}]))
            (d / 'source-photo-music.json').write_text(json.dumps({'url': 'https://cdn.example/m.mp3', 'ext': 'mp3', 'duration': 12}))
            self.jobs[jid] = dict(
                id=jid, owner='member:' + self.uid, url='https://vt.tiktok.com/ZSs6LYpD7/',
                platform='TikTok', status='ready', photo_post=True, mixed_photo_count=1,
                photo_music=True, audio_available=True, qualities=['best'], _client_version=16,
                include_photos=True, select_quality=True, updated=time.time(), timings={}, _started=time.monotonic(),
            )
            choice = 'Video · Müzikli MP4' if target_mode == 'video' else 'Sadece Ses (MP3)'
            with patch.object(app, 'admit_work'), patch.object(app.work, 'put_nowait'):
                dl = self.client.post(f'/indir/api/shortcut/jobs/{jid}/download', base_url=self.base,
                                      headers=self.sc_headers, json={'quality': choice})
            self.assertEqual(dl.status_code, 202)
            self.assertEqual(self.jobs[jid]['_photo_retry_target'], target_mode)

            # Simulate transient error (worker clears job dir) and user taps "Tekrar dene"
            self.jobs[jid].update(status='error', error='Ağ hatası', error_kind='transient', _action=None)
            with patch.object(app, 'admit_work'), patch.object(app.work, 'put_nowait'):
                ret = self.client.post(f'/indir/api/shortcut/jobs/{jid}/retry', base_url=self.base,
                                       headers=self.sc_headers, json={'quality': 'Tekrar dene'})
            self.assertEqual(ret.status_code, 202)

            def fake_media(job, job_id, directory, file, mode):
                self.assertEqual(mode, target_mode)
                file.write_bytes(b'rendered-media')
                return {'duration': 12.0}

            with patch.object(app, 'run_process', return_value=fake_photo_meta), \
                 patch.object(app, '_process_photo_post_media', side_effect=fake_media) as media_mock, \
                 patch.object(app, '_finalize_image_inspection', side_effect=AssertionError('Must NOT fall back to JPEG download!')):
                app.process(jid, 'inspect')
            media_mock.assert_called_once()
            self.assertEqual(self.jobs[jid]['status'], 'complete')
            self.assertEqual(self.jobs[jid]['mode'], target_mode)
            self.assertTrue((d / ('video.' + expected_ext)).is_file())

        # Pure photo-post where user picked "Fotoğraf" and retried after transient failure must download JPEGs.
        pjid = '8' * 31 + 'a'
        pd = self.root / pjid
        pd.mkdir(exist_ok=True)
        (pd / 'source-photos.json').write_text(json.dumps([{'id': '0', 'formats': [], 'thumbnails': [{'url': 'https://cdn.example/p0.jpg'}]}]))
        self.jobs[pjid] = dict(
            id=pjid, owner='member:' + self.uid, url='https://vt.tiktok.com/ZSs6LYpD7/',
            platform='TikTok', status='ready', photo_post=True, mixed_photo_count=1,
            photo_music=True, audio_available=True, qualities=['best'], _client_version=16,
            include_photos=True, select_quality=True, updated=time.time(), timings={}, _started=time.monotonic(),
        )
        with patch.object(app, 'admit_work'), patch.object(app.work, 'put_nowait'):
            dl_p = self.client.post(f'/indir/api/shortcut/jobs/{pjid}/download', base_url=self.base,
                                    headers=self.sc_headers, json={'quality': 'Fotoğraf'})
        self.assertEqual(dl_p.status_code, 202)
        self.assertEqual(self.jobs[pjid]['_photo_retry_target'], 'photos')
        self.jobs[pjid].update(status='error', error='Ağ hatası', error_kind='transient', _action=None)
        with patch.object(app, 'admit_work'), patch.object(app.work, 'put_nowait'):
            ret_p = self.client.post(f'/indir/api/shortcut/jobs/{pjid}/retry', base_url=self.base,
                                     headers=self.sc_headers, json={'quality': 'Tekrar dene'})
        self.assertEqual(ret_p.status_code, 202)
        with patch.object(app, 'run_process', return_value=fake_photo_meta), \
             patch.object(app, 'prepare_images', return_value=[dict(index=0, kind='image', width=800, height=800, size=1024)]) as img_mock:
            app.process(pjid, 'inspect')
        img_mock.assert_called_once()
        self.assertEqual(self.jobs[pjid]['status'], 'complete')
        self.assertEqual(self.jobs[pjid]['media_type'], 'image')

    def test_deferred_choice_oversized_fails_before_download_and_retry_clears_instant_menu(self):
        jid = '7' * 32
        url = 'https://www.instagram.com/reel/De4T-y6NYFH/'
        self.jobs[jid] = dict(
            id=jid, owner='member:' + self.uid, url=url, platform='Instagram',
            status='queued', auto_prepare=False, requested_quality=None,
            ios_compatible=True, select_quality=True, _instant_menu=True,
            _deferred_choice=True, _deferred_mode='video', _deferred_shortcut_short='best',
            updated=time.time(), timings={}, _started=time.monotonic(),
        )
        big_meta = json.dumps({
            'title': 'Huge Reel', 'duration': 600,
            'requested_formats': [
                {'format_id': 'v1080', 'width': 1080, 'height': 1920, 'vcodec': 'h264', 'acodec': 'none', 'filesize': app.MAX_BYTES + 500},
                {'format_id': 'a', 'vcodec': 'none', 'acodec': 'aac', 'filesize': 1000},
            ],
            'formats': [
                {'format_id': 'v1080', 'width': 1080, 'height': 1920, 'vcodec': 'h264', 'acodec': 'none', 'filesize': app.MAX_BYTES + 500},
                {'format_id': 'v720', 'width': 720, 'height': 1280, 'vcodec': 'h264', 'acodec': 'none', 'filesize': 30 * 1024 * 1024},
                {'format_id': 'a', 'vcodec': 'none', 'acodec': 'aac', 'filesize': 1000},
            ],
        })
        with patch.object(app, 'run_process', return_value=big_meta), \
             patch.object(app.work, 'put_nowait', side_effect=AssertionError('Oversized deferred job must not queue download')):
            with self.assertRaises(app.SizeLimitError):
                app.process(jid, 'inspect')

        # Simulate worker error transition and verify recovery_choices + retry clearing _instant_menu
        self.jobs[jid].update(status='error', error='2 GB sınırı', error_kind='size_limit', _action=None)
        poll = self.client.get(f'/indir/api/shortcut/jobs/{jid}', base_url=self.base, headers=self.sc_headers).json
        self.assertTrue(any(c.startswith('720p') for c in poll['recovery_choices']))
        with patch.object(app, 'admit_work'), patch.object(app.work, 'put_nowait'):
            ret = self.client.post(f'/indir/api/shortcut/jobs/{jid}/retry', base_url=self.base,
                                   headers=self.sc_headers, json={'quality': poll['recovery_choices'][0]})
        self.assertEqual(ret.status_code, 202)
        self.assertNotIn('_instant_menu', self.jobs[jid])
        self.assertNotIn('_deferred_choice', self.jobs[jid])
        self.assertTrue(self.jobs[jid]['auto_prepare'])
        self.assertEqual(self.jobs[jid]['requested_quality'], 1280)


if __name__ == '__main__':
    unittest.main()
