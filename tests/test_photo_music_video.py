import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

_sandbox = tempfile.TemporaryDirectory()
os.environ.setdefault('SESSION_SECRET', 'test-only')
os.environ.setdefault('PANEL_PASSWORD_SHA256', 'test-only')
os.environ.setdefault('DATA_DIR', _sandbox.name)
os.environ.setdefault('NGINX_ACCEL', '0')
os.environ.setdefault('AKIS_SKIP_WORKERS', '1')

import linkten.app as app
from linkten.instagram_photos import photo_entries, render_photo_video
from linkten.photo_extract import image_metadata
from linkten.shortcut_details import resolve_shortcut_choice, shortcut_menu_options


class PhotoMusicVideoTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def test_tiktok_photo_extract_retains_background_audio_with_photos(self):
        messages = [
            (2, {}),
            (3, 'https://cdn.example/1.jpg', {'extension': 'jpeg', 'type': 'image'}),
            (3, 'https://cdn.example/2.jpg', {'extension': 'jpeg', 'type': 'image'}),
            (3, 'https://cdn.example/song.mp3', {'extension': 'mp3', 'type': 'audio', 'duration': 18}),
        ]
        info = image_metadata(messages, 'https://vt.tiktok.com/ZSs6LYpD7/')
        self.assertEqual(len(info['entries']), 2)
        self.assertEqual(info['music']['url'], 'https://cdn.example/song.mp3')
        self.assertEqual(info['music']['duration'], 18.0)
        self.assertEqual(len(photo_entries(info)), 2)

    def test_interactive_photo_post_enters_ready_with_photo_and_video_menu(self):
        jid = 'a' * 32
        d = self.root / jid
        d.mkdir()
        fake_meta = json.dumps({
            '_type': 'playlist',
            'title': 'Slideshow',
            'entries': [
                {'id': '0', 'formats': [], 'thumbnails': [{'url': 'https://cdn.example/1.jpg'}]},
                {'id': '1', 'formats': [], 'thumbnails': [{'url': 'https://cdn.example/2.jpg'}]},
            ],
            'music': {'url': 'https://cdn.example/music.mp3', 'ext': 'mp3', 'duration': 12},
        })
        job = dict(
            id=jid,
            owner='member:u1',
            url='https://vt.tiktok.com/ZSs6LYpD7/',
            platform='TikTok',
            status='queued',
            auto_prepare=False,
            requested_quality=None,
            include_photos=True,
            select_quality=True,
            _client_version=15,
            timings={},
            _started=0.0,
        )
        with patch.dict(app.jobs, {jid: job}, clear=False), \
             patch.object(app, 'DATA', self.root), \
             patch.object(app, 'check_job_access'), \
             patch.object(app.state, 'save'), \
             patch.object(app, 'reuse_images', return_value=None), \
             patch.object(app, 'reuse_metadata', return_value=None), \
             patch.object(app, 'run_process', return_value=fake_meta):
            app.process(jid, 'inspect')

        self.assertEqual(job['status'], 'ready')
        self.assertTrue(job['photo_post'])
        self.assertTrue(job['photo_music'])
        self.assertEqual(job['mixed_photo_count'], 2)
        self.assertTrue((d / 'source-photos.json').is_file())
        self.assertTrue((d / 'source-photo-music.json').is_file())

        menu = [o['display'] for o in shortcut_menu_options(job, app.MAX_BYTES)]
        self.assertEqual(menu, ['Fotoğraf (2 görsel)', 'Video · Müzikli MP4', 'Sadece Ses (MP3)'])
        self.assertEqual(resolve_shortcut_choice(job, menu[0], app.MAX_BYTES)['kind'], 'photos')
        self.assertEqual(resolve_shortcut_choice(job, menu[1], app.MAX_BYTES)['kind'], 'video')
        self.assertEqual(resolve_shortcut_choice(job, menu[2], app.MAX_BYTES)['kind'], 'audio')

        # Even if a completed image cache exists, interactive inspection must still present Photo vs Video menu.
        cached = dict(url=job['url'], status='complete', media_type='image', items=[{'index': 0, 'size': 10}], title='Old')
        with patch.dict(app.jobs, {jid: job}, clear=False), \
             patch.object(app, 'DATA', self.root), \
             patch.object(app, 'check_job_access'), \
             patch.object(app.state, 'save'), \
             patch.object(app, 'reuse_images', side_effect=AssertionError('interactive photo must not bypass menu via image cache')), \
             patch.object(app, 'reuse_metadata', return_value=None), \
             patch.object(app, 'run_process', return_value=fake_meta):
            job['status'] = 'queued'
            app.process(jid, 'inspect')
        self.assertEqual(job['status'], 'ready')

    def test_render_photo_video_with_real_ffmpeg_audio_and_carousel_slides(self):
        if os.environ.get('SKIP_FFMPEG_TESTS') == '1':
            self.skipTest('ffmpeg skipped')
        ffmpeg_dir = Path(app.FFMPEG)
        if not (ffmpeg_dir / 'ffmpeg').is_file() and not (ffmpeg_dir / 'ffmpeg.exe').is_file():
            self.skipTest('ffmpeg binary unavailable locally')
        for idx, (color, dims) in enumerate([('red', '480x640'), ('blue', '640x480')]):
            subprocess.run([
                str(ffmpeg_dir / ('ffmpeg.exe' if os.name == 'nt' else 'ffmpeg')),
                '-nostdin', '-y', '-f', 'lavfi', '-i', f'color=c={color}:s={dims}:d=1',
                '-frames:v', '1', str(self.root / f'photo-{idx}.jpg'),
            ], check=True, capture_output=True)
        subprocess.run([
            str(ffmpeg_dir / ('ffmpeg.exe' if os.name == 'nt' else 'ffmpeg')),
            '-nostdin', '-y', '-f', 'lavfi', '-i', 'sine=frequency=440:duration=4',
            '-c:a', 'libmp3lame', '-b:a', '128k', str(self.root / 'photo-music.mp3'),
        ], check=True, capture_output=True)
        entries = [{'thumbnails': [{'url': 'https://cdn.example/1.jpg'}]},
                   {'thumbnails': [{'url': 'https://cdn.example/2.jpg'}]}]
        music = {'url': 'https://cdn.example/song.mp3', 'ext': 'mp3'}
        res = render_photo_video(entries, music, self.root, ['yt-dlp', '--', 'https://vt.tiktok.com/ZSs6LYpD7/'],
                                 str(ffmpeg_dir), lambda cmd: subprocess.run(cmd, check=True, capture_output=True))
        out = self.root / 'video.mp4'
        self.assertTrue(out.is_file() and out.stat().st_size > 1000)
        self.assertEqual((res['width'], res['height']), (640, 640))
        probe = json.loads(subprocess.check_output([
            str(ffmpeg_dir / ('ffprobe.exe' if os.name == 'nt' else 'ffprobe')),
            '-v', 'error', '-show_entries', 'stream=codec_type,codec_name', '-of', 'json', str(out),
        ], text=True))
        codecs = {s['codec_type']: s['codec_name'] for s in probe['streams']}
        self.assertEqual(codecs, {'video': 'h264', 'audio': 'aac'})


if __name__ == '__main__':
    unittest.main()
