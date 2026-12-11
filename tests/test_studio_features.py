"""Unit and integration tests for the 6 Linkten Studio & Shortcut features:
1. URL prefix shortcut (linkten.app/https://...)
2. Android PWA Web Share Target manifest
3. Mute MP4 & High-Res Cover download (/api/jobs/<id>/cover)
4. Clip -> High-Quality GIF / WhatsApp WebP sticker
5. YouTube multi-audio dubbing language selector
6. Spotify / YouTube playlist & album multi-format (MP3/M4A/Opus/FLAC) + square cover + ID3
"""
import atexit
import io
import json
import os
from pathlib import Path
import secrets
import shutil
import tempfile
import time
import unittest
from unittest.mock import patch
import urllib.error

os.environ.setdefault('SESSION_SECRET', 'test-studio-features-secret-32bytes!')
if not os.environ.get('DATA_DIR'):
    _test_data_dir = tempfile.mkdtemp(prefix='linkten-studio-')
    os.environ['DATA_DIR'] = _test_data_dir
    atexit.register(shutil.rmtree, _test_data_dir, ignore_errors=True)
os.environ['AKIS_SKIP_WORKERS'] = '1'

import linkten.app as main_app
from linkten.download_settings import settings as download_settings
from linkten import media
from linkten import reuse
from linkten import spotify_media


def _fake_public_dns(*_args, **_kwargs):
    return [(2, 1, 6, '', ('93.184.216.34', 443))]


class _DummyHTTPResp:
    def __init__(self, data):
        self._buf = io.BytesIO(data)

    def read(self, n=-1):
        return self._buf.read(n)

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        return False


class StudioFeaturesTests(unittest.TestCase):
    def setUp(self):
        self.client = main_app.app.test_client()
        self.base = main_app.BASE
        self.dns_patch = patch.object(main_app.socket, 'getaddrinfo', side_effect=_fake_public_dns)
        self.dns_patch.start()

    def tearDown(self):
        self.dns_patch.stop()

    def _create_member_client(self, prefix='studio'):
        email = f'{prefix}-{secrets.token_hex(4)}@example.com'
        mid = main_app.accounts.create(email, 'StrongPass!1234', approved=True)
        tok = main_app.accounts.issue_session(mid, remember=False, ip='198.51.100.10')
        c = main_app.app.test_client()
        c.set_cookie(main_app.COOKIE, tok, domain='localhost')
        return c, mid

    # 1. URL Prefix Shortcut
    def test_url_prefix_shortcut_redirects_youtube_and_collapsed_slashes(self):
        with patch('linkten.network_guard.socket.getaddrinfo', side_effect=_fake_public_dns):
            for path in (
                f'{self.base}/https://www.youtube.com/watch?v=HOfdboHvshg',
                f'{self.base}/https:/www.youtube.com/watch?v=HOfdboHvshg',
                f'{self.base}/http:/www.youtube.com/watch?v=HOfdboHvshg',
                f'{self.base}/youtu.be/HOfdboHvshg',
            ):
                resp = self.client.get(path)
                self.assertEqual(resp.status_code, 302, path)
                loc = resp.headers.get('Location', '')
                self.assertIn('?url=https%3A%2F%2F', loc)
                self.assertIn('HOfdboHvshg', loc)
                self.assertEqual(resp.headers.get('X-Robots-Tag'), 'noindex, nofollow')
                self.assertEqual(resp.headers.get('Cache-Control'), 'no-store')

    def test_url_prefix_shortcut_root_domain_uses_clean_root_redirect(self):
        with patch('linkten.network_guard.socket.getaddrinfo', side_effect=_fake_public_dns):
            resp = self.client.get(
                f'{self.base}/https:/www.youtube.com/watch?v=HOfdboHvshg',
                headers={'Host': 'linkten.app', 'X-Forwarded-Proto': 'https'},
            )
            self.assertEqual(resp.status_code, 302)
            self.assertTrue(
                resp.headers['Location'].startswith('/?url=https%3A%2F%2Fwww.youtube.com%2Fwatch%3Fv%3DHOfdboHvshg'),
                resp.headers['Location'],
            )

    def test_url_prefix_shortcut_blocks_open_redirect_and_preserves_api_404(self):
        with patch('linkten.network_guard.socket.getaddrinfo', side_effect=_fake_public_dns):
            evil = self.client.get(f'{self.base}/https://evil.example.com/phishing')
            self.assertEqual(evil.status_code, 404)
            self.assertIn('text/html', evil.content_type)

            trav = self.client.get(f'{self.base}/https://www.youtube.com/watch/../../admin')
            self.assertEqual(trav.status_code, 404)

            authed, _ = self._create_member_client('api-miss')
            api_miss = authed.get(f'{self.base}/api/does-not-exist-endpoint')
            self.assertEqual(api_miss.status_code, 404)
            self.assertTrue(api_miss.is_json)

    # 2. Android PWA Web Share Target manifest
    def test_manifest_has_valid_web_share_target(self):
        manifest = json.loads((main_app.ROOT / 'static' / 'manifest.webmanifest').read_text(encoding='utf-8'))
        st = manifest.get('share_target') or {}
        self.assertEqual(st.get('action'), '/')
        self.assertEqual(st.get('method'), 'GET')
        self.assertEqual(st.get('enctype'), 'application/x-www-form-urlencoded')
        self.assertEqual(st.get('params'), {'title': 'title', 'text': 'text', 'url': 'url'})

    # 3. Mute MP4 & High-Res Cover Download
    def test_mute_audio_settings_and_format_selector(self):
        opts = download_settings({'mute_audio': True, 'audio_lang': 'tr'}, duration=60, mode='video')
        self.assertTrue(opts['mute_audio'])
        self.assertEqual(opts['clip_format'], 'mp4')
        self.assertIsNone(opts['audio_lang'])

        with self.assertRaises(ValueError):
            download_settings({'mute_audio': True}, duration=60, mode='audio')

        cmd = media.output_options(Path('/tmp/j'), 1080, 'video', '5M', platform='YouTube', mute_audio=True)
        fmt = cmd[cmd.index('-f') + 1]
        self.assertNotIn('+ba', fmt)
        self.assertIn('bv*[height<=1080][ext=mp4]', fmt)

    def test_cover_download_upgrades_youtube_maxres_with_fallback(self):
        c, mid = self._create_member_client('cover')
        jid = secrets.token_hex(16)
        fake_jpg = b'\xff\xd8\xff\xe0' + b'\x00' * 128
        with main_app.lock:
            main_app.jobs[jid] = dict(
                id=jid,
                owner='member:' + mid,
                url='https://www.youtube.com/watch?v=HOfdboHvshg',
                platform='YouTube',
                title='Test Cover Video',
                thumbnail='https://i.ytimg.com/vi/HOfdboHvshg/hqdefault.jpg',
                status='ready',
                updated=time.time(),
            )
        seen_urls = []

        def fake_urlopen(req, timeout=8):
            url = req.full_url if hasattr(req, 'full_url') else str(req)
            seen_urls.append(url)
            if url.endswith('maxresdefault.jpg'):
                raise urllib.error.HTTPError(url, 404, 'Not Found', {}, None)
            return _DummyHTTPResp(fake_jpg)

        try:
            with patch('linkten.job_routes._safe_cover_urlopen', side_effect=fake_urlopen):
                resp = c.get(f'{self.base}/api/jobs/{jid}/cover')
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.mimetype, 'image/jpeg')
            self.assertEqual(resp.data, fake_jpg)
            self.assertIn('attachment;', resp.headers.get('Content-Disposition', ''))
            self.assertIn('-cover.jpg', resp.headers.get('Content-Disposition', ''))
            self.assertEqual(
                seen_urls,
                [
                    'https://i.ytimg.com/vi/HOfdboHvshg/maxresdefault.jpg',
                    'https://i.ytimg.com/vi/HOfdboHvshg/sddefault.jpg',
                ],
            )
            # Non-owner gets 404
            other, _ = self._create_member_client('cover-other')
            self.assertEqual(other.get(f'{self.base}/api/jobs/{jid}/cover').status_code, 404)
        finally:
            with main_app.lock:
                main_app.jobs.pop(jid, None)

    def test_cover_download_rejects_non_image_payload(self):
        c, mid = self._create_member_client('cover-bad')
        jid = secrets.token_hex(16)
        with main_app.lock:
            main_app.jobs[jid] = dict(
                id=jid,
                owner='member:' + mid,
                url='https://www.youtube.com/watch?v=HOfdboHvshg',
                platform='YouTube',
                title='Bad Cover',
                thumbnail='https://i.ytimg.com/vi/HOfdboHvshg/not-an-image.jpg',
                status='ready',
                updated=time.time(),
            )
        try:
            with patch('linkten.job_routes._safe_cover_urlopen', return_value=_DummyHTTPResp(b'<html>not image</html>')):
                resp = c.get(f'{self.base}/api/jobs/{jid}/cover')
            self.assertEqual(resp.status_code, 502)
        finally:
            with main_app.lock:
                main_app.jobs.pop(jid, None)

    # 4. Clip -> GIF / WebP
    def test_gif_and_webp_validation_and_extension_details(self):
        gif_opts = download_settings({'clip_format': 'gif', 'clip_start': 2, 'clip_end': 12}, duration=120, mode='video')
        self.assertEqual(gif_opts['clip_format'], 'gif')
        self.assertTrue(gif_opts['mute_audio'])

        short_webp = download_settings({'clip_format': 'webp'}, duration=15, mode='video')
        self.assertEqual(short_webp['clip_format'], 'webp')
        self.assertTrue(short_webp['mute_audio'])

        # Longer than 20s trimmed range rejected
        with self.assertRaises(ValueError):
            download_settings({'clip_format': 'gif', 'clip_start': 0, 'clip_end': 25}, duration=120, mode='video')
        # Untrimmed video > 20s rejected
        with self.assertRaises(ValueError):
            download_settings({'clip_format': 'webp'}, duration=45, mode='video')
        # Audio mode rejected
        with self.assertRaises(ValueError):
            download_settings({'clip_format': 'gif'}, duration=10, mode='audio')
        # Embedded subtitles rejected
        with self.assertRaises(ValueError):
            download_settings(
                {'clip_format': 'gif', 'clip_start': 0, 'clip_end': 5, 'subtitle_mode': 'embed', 'subtitle_lang': 'tr'},
                duration=10, mode='video',
            )

        gif_job = {'mode': 'video', 'clip_format': 'gif', 'title': 'Funny Clip'}
        webp_job = {'mode': 'video', 'clip_format': 'webp', 'title': 'Sticker'}
        self.assertEqual(media.extension(gif_job), 'gif')
        self.assertEqual(media.extension(webp_job), 'webp')
        self.assertEqual(media.download_details(gif_job)[0], 'image/gif')
        self.assertEqual(media.download_details(webp_job)[0], 'image/webp')

    def test_share_page_renders_animated_webp_as_image(self):
        c, mid = self._create_member_client('share-webp')
        jid = secrets.token_hex(16)
        jdir = main_app.DATA / jid
        jdir.mkdir(exist_ok=True)
        webp_bytes = b'RIFF\x1a\x00\x00\x00WEBP' + b'\x00' * 16
        (jdir / 'video.webp').write_bytes(webp_bytes)
        with main_app.lock:
            main_app.jobs[jid] = dict(
                id=jid,
                owner='member:' + mid,
                url='https://www.youtube.com/watch?v=HOfdboHvshg',
                platform='YouTube',
                title='Animated Sticker',
                mode='video',
                clip_format='webp',
                quality=720,
                size=len(webp_bytes),
                status='complete',
                updated=time.time(),
                _expires_at=time.time() + 3600,
            )
        try:
            create_resp = c.post(f'{self.base}/api/jobs/{jid}/share', json={})
            self.assertEqual(create_resp.status_code, 201)
            tok = create_resp.get_json()['token']
            page = self.client.get(f'{self.base}/s/{tok}')
            self.assertEqual(page.status_code, 200)
            html = page.get_data(as_text=True)
            self.assertIn('class="share-animated-img"', html)
            self.assertNotIn('<video class="share-video-player"', html)

            f_resp = self.client.get(f'{self.base}/s/{tok}/file')
            self.assertEqual(f_resp.status_code, 200)
            self.assertEqual(f_resp.mimetype, 'image/webp')
        finally:
            with main_app.lock:
                main_app.jobs.pop(jid, None)
            shutil.rmtree(jdir, ignore_errors=True)

    # 5. YouTube Multi-Audio Dubbing Selector
    def test_extract_audio_tracks_and_selector_injection(self):
        single = {'formats': [{'acodec': 'mp4a', 'vcodec': 'none', 'language': 'en', 'format_note': 'default'}]}
        self.assertEqual(media.extract_audio_tracks(single), [])

        multi = {
            'formats': [
                {'acodec': 'mp4a', 'vcodec': 'none', 'language': 'tr', 'format_note': 'Turkish'},
                {'acodec': 'mp4a', 'vcodec': 'none', 'language': 'en', 'format_note': 'English original (default)', 'language_preference': 10},
                {'acodec': 'opus', 'vcodec': 'none', 'language': 'es', 'format_note': 'Spanish'},
                {'acodec': 'none', 'vcodec': 'avc1', 'language': 'fr'},  # video-only ignored
            ]
        }
        tracks = media.extract_audio_tracks(multi)
        self.assertEqual([t['lang'] for t in tracks], ['en', 'es', 'tr'])
        self.assertTrue(tracks[0]['is_original'])
        self.assertEqual(tracks[2]['label'], 'Türkçe')

        opts = download_settings({'audio_lang': 'tr'}, duration=60, mode='video')
        self.assertEqual(opts['audio_lang'], 'tr')
        with self.assertRaises(ValueError):
            download_settings({'audio_lang': 'tr;rm -rf'}, duration=60, mode='video')

        vid_cmd = media.output_options(Path('/tmp/j'), 1080, 'video', '5M', platform='YouTube', audio_lang='tr')
        self.assertIn('ba[language=tr][ext=m4a]', vid_cmd[vid_cmd.index('-f') + 1])

        aud_cmd = media.output_options(Path('/tmp/j'), 320, 'audio', '5M', platform='YouTube', audio_lang='tr')
        self.assertIn('ba[language=tr][ext=m4a]', aud_cmd[aud_cmd.index('-f') + 1])

    def test_extract_audio_tracks_native_names_bcp47_variants_dedup_and_cap(self):
        # 1) South Asian / regional / legacy codes resolve to native endonyms (no raw ML/TA/TE)
        info_names = {
            'formats': [
                {'acodec': 'mp4a', 'vcodec': 'none', 'language': 'en', 'format_note': 'English original (default)', 'language_preference': 10},
                {'acodec': 'mp4a', 'vcodec': 'none', 'language': 'ml', 'format_note': 'Malayalam'},
                {'acodec': 'mp4a', 'vcodec': 'none', 'language': 'ta', 'format_note': 'Tamil'},
                {'acodec': 'mp4a', 'vcodec': 'none', 'language': 'te', 'format_note': 'Telugu'},
                {'acodec': 'mp4a', 'vcodec': 'none', 'language': 'kn', 'format_note': 'Kannada'},
                {'acodec': 'mp4a', 'vcodec': 'none', 'language': 'gu', 'format_note': 'Gujarati'},
                {'acodec': 'mp4a', 'vcodec': 'none', 'language': 'mr', 'format_note': 'Marathi'},
                {'acodec': 'mp4a', 'vcodec': 'none', 'language': 'pa', 'format_note': 'Punjabi'},
                {'acodec': 'mp4a', 'vcodec': 'none', 'language': 'fil', 'format_note': 'Filipino'},
                {'acodec': 'mp4a', 'vcodec': 'none', 'language': 'sw', 'format_note': 'Swahili'},
                {'acodec': 'mp4a', 'vcodec': 'none', 'language': 'yue', 'format_note': 'Cantonese'},
                {'acodec': 'mp4a', 'vcodec': 'none', 'language': 'iw', 'format_note': 'Hebrew legacy'},
                {'acodec': 'mp4a', 'vcodec': 'none', 'language': 'in', 'format_note': 'Indonesian legacy'},
                {'acodec': 'mp4a', 'vcodec': 'none', 'language': 'ji', 'format_note': 'Yiddish legacy'},
            ]
        }
        by_lang = {t['lang']: t['label'] for t in media.extract_audio_tracks(info_names)}
        self.assertEqual(by_lang['ml'], 'മലയാളം')
        self.assertEqual(by_lang['ta'], 'தமிழ்')
        self.assertEqual(by_lang['te'], 'తెలుగు')
        self.assertEqual(by_lang['kn'], 'ಕನ್ನಡ')
        self.assertEqual(by_lang['gu'], 'ગુજરાતી')
        self.assertEqual(by_lang['mr'], 'मराठी')
        self.assertEqual(by_lang['pa'], 'ਪੰਜਾਬੀ')
        self.assertEqual(by_lang['fil'], 'Filipino')
        self.assertEqual(by_lang['sw'], 'Kiswahili')
        self.assertEqual(by_lang['yue'], '粵語')
        self.assertEqual(by_lang['iw'], 'עברית')
        self.assertEqual(by_lang['in'], 'Bahasa Indonesia')
        self.assertEqual(by_lang['ji'], 'ייִדיש')
        for raw_upper in ('ML', 'TA', 'TE'):
            self.assertNotIn(raw_upper, by_lang.values())

        # 2) Script & region BCP-47 variants produce distinct, clean labels
        info_bcp47 = {
            'formats': [
                {'acodec': 'mp4a', 'vcodec': 'none', 'language': 'zh-Hans'},
                {'acodec': 'mp4a', 'vcodec': 'none', 'language': 'zh-Hant'},
                {'acodec': 'mp4a', 'vcodec': 'none', 'language': 'zh-TW'},
                {'acodec': 'mp4a', 'vcodec': 'none', 'language': 'zh-HK'},
                {'acodec': 'mp4a', 'vcodec': 'none', 'language': 'es-419'},
                {'acodec': 'mp4a', 'vcodec': 'none', 'language': 'pt-BR'},
                {'acodec': 'mp4a', 'vcodec': 'none', 'language': 'pt-PT'},
                {'acodec': 'mp4a', 'vcodec': 'none', 'language': 'en-US'},
                {'acodec': 'mp4a', 'vcodec': 'none', 'language': 'sr-Latn'},
                {'acodec': 'mp4a', 'vcodec': 'none', 'language': 'sr-Cyrl'},
            ]
        }
        tracks_bcp47 = media.extract_audio_tracks(info_bcp47)
        labels_bcp47 = {t['lang']: t['label'] for t in tracks_bcp47}
        self.assertEqual(labels_bcp47['zh-Hans'], '中文（简体）')
        self.assertEqual(labels_bcp47['zh-Hant'], '中文（繁體）')
        self.assertNotEqual(labels_bcp47['zh-Hans'], labels_bcp47['zh-Hant'])
        self.assertEqual(labels_bcp47['zh-TW'], '中文（繁體·台灣）')
        self.assertEqual(labels_bcp47['zh-HK'], '中文（香港）')
        self.assertEqual(labels_bcp47['es-419'], 'Español (Latinoamérica)')
        self.assertEqual(labels_bcp47['pt-BR'], 'Português (BR)')
        self.assertEqual(labels_bcp47['pt-PT'], 'Português (PT)')
        self.assertEqual(labels_bcp47['en-US'], 'English (US)')
        self.assertEqual(labels_bcp47['sr-Latn'], 'Srpski (Latinica)')
        self.assertEqual(labels_bcp47['sr-Cyrl'], 'Српски (Ћирилица)')
        # Every returned track must have a unique label and preserve exact schema keys
        self.assertEqual(len(set(labels_bcp47.values())), len(tracks_bcp47))
        for t in tracks_bcp47:
            self.assertEqual(set(t.keys()), {'lang', 'label', 'is_original', 'is_default'})

        # 3) Duplicate formatted labels (e.g. zh-Hans + zh-CN or nb + nn) are disambiguated with tag
        info_collide = {
            'formats': [
                {'acodec': 'mp4a', 'vcodec': 'none', 'language': 'zh-Hans'},
                {'acodec': 'mp4a', 'vcodec': 'none', 'language': 'zh-CN'},
                {'acodec': 'mp4a', 'vcodec': 'none', 'language': 'nb'},
                {'acodec': 'mp4a', 'vcodec': 'none', 'language': 'nn'},
            ]
        }
        collide_labels = {t['lang']: t['label'] for t in media.extract_audio_tracks(info_collide)}
        self.assertEqual(collide_labels['zh-Hans'], '中文（简体） (zh-Hans)')
        self.assertEqual(collide_labels['zh-CN'], '中文（简体） (zh-CN)')
        self.assertEqual(collide_labels['nb'], 'Norsk (nb)')
        self.assertEqual(collide_labels['nn'], 'Norsk (nn)')

        # 4) 3-part BCP-47 tags accepted across extract_audio_tracks, download_settings, and output_options
        info_3part = {
            'formats': [
                {'acodec': 'mp4a', 'vcodec': 'none', 'language': 'en', 'format_note': 'original'},
                {'acodec': 'mp4a', 'vcodec': 'none', 'language': 'zh-Hans-CN'},
                {'acodec': 'mp4a', 'vcodec': 'none', 'language': 'zh-Hans;rm -rf'},
                {'acodec': 'mp4a', 'vcodec': 'none', 'language': 'en]ba'},
                {'acodec': 'mp4a', 'vcodec': 'none', 'language': 'abc-12345678-12345678'},  # len 21 > 20
            ]
        }
        tracks_3part = media.extract_audio_tracks(info_3part)
        self.assertEqual([t['lang'] for t in tracks_3part], ['en', 'zh-Hans-CN'])
        self.assertEqual(tracks_3part[1]['label'], '中文（简体）')

        opts_3part = download_settings(
            {'audio_lang': 'zh-Hans-CN', 'subtitle_mode': 'srt', 'subtitle_lang': 'zh-Hans-CN'},
            duration=60, mode='video',
        )
        self.assertEqual(opts_3part['audio_lang'], 'zh-Hans-CN')
        self.assertEqual(opts_3part['subtitle_lang'], 'zh-Hans-CN')
        cmd_3part = media.output_options(Path('/tmp/j'), 1080, 'video', '5M', platform='YouTube', audio_lang='zh-Hans-CN')
        self.assertIn('ba[language=zh-Hans-CN][ext=m4a]', cmd_3part[cmd_3part.index('-f') + 1])

        for bad_tag in ('zh-Hans;rm -rf', 'en]ba', 'en "quoted"', "en'x", 'en-a-b-c', 'abc-12345678-12345678'):
            with self.assertRaises(ValueError, msg=f'Should reject {bad_tag!r}'):
                download_settings({'audio_lang': bad_tag}, duration=60, mode='video')
            with self.assertRaises(ValueError, msg=f'Should reject subtitle_lang {bad_tag!r}'):
                download_settings({'subtitle_mode': 'srt', 'subtitle_lang': bad_tag}, duration=60, mode='video')
            safe_cmd = media.output_options(Path('/tmp/j'), 1080, 'video', '5M', platform='YouTube', audio_lang=bad_tag)
            self.assertNotIn(bad_tag, safe_cmd[safe_cmd.index('-f') + 1])

        # 5) Case-insensitive deduplication merges EN vs en and preserves flags & canonical casing
        info_case = {
            'formats': [
                {'acodec': 'mp4a', 'vcodec': 'none', 'language': 'EN', 'format_note': 'English'},
                {'acodec': 'opus', 'vcodec': 'none', 'language': 'en', 'format_note': 'English original', 'language_preference': 10},
                {'acodec': 'mp4a', 'vcodec': 'none', 'language': 'zh-hans'},
                {'acodec': 'opus', 'vcodec': 'none', 'language': 'zh-Hans'},
                {'acodec': 'mp4a', 'vcodec': 'none', 'language': 'TR'},
            ]
        }
        tracks_case = media.extract_audio_tracks(info_case)
        self.assertEqual(len(tracks_case), 3)
        self.assertEqual(tracks_case[0]['lang'], 'en')
        self.assertTrue(tracks_case[0]['is_original'])
        self.assertTrue(tracks_case[0]['is_default'])
        case_map = {t['lang'].lower(): t for t in tracks_case}
        self.assertEqual(case_map['zh-hans']['lang'], 'zh-Hans')
        self.assertEqual(case_map['tr']['lang'], 'TR')  # verbatim preserved when only TR exists
        self.assertEqual(case_map['tr']['label'], 'Türkçe')

        # 6) Track cap expanded to 50 (not truncated at 30)
        many_langs = [
            'en', 'tr', 'de', 'es', 'fr', 'pt', 'ar', 'ru', 'ja', 'ko',
            'hi', 'it', 'nl', 'pl', 'id', 'vi', 'uk', 'az', 'sv', 'th',
            'el', 'he', 'ro', 'cs', 'hu', 'fa', 'bn', 'ur', 'ms', 'fi',
            'no', 'da', 'bg', 'sr', 'ml', 'ta', 'te', 'kn', 'gu', 'mr',
            'pa', 'as', 'or', 'si', 'ne', 'my', 'km', 'lo', 'fil', 'sw',
            'am', 'zu', 'af', 'ka', 'hy',
        ]
        info_many = {
            'formats': [{'acodec': 'mp4a', 'vcodec': 'none', 'language': code} for code in many_langs]
        }
        self.assertEqual(len(media.extract_audio_tracks(info_many)), 50)

    def test_extract_subtitles_native_labels_bcp47_dedup_and_schema(self):
        info = {
            'subtitles': {
                'tr': [{'ext': 'vtt', 'name': 'Turkish'}],
                'ml': [{'ext': 'vtt'}],
                'ta': [{'ext': 'vtt', 'name': 'ta'}],
                'te': [],
                'zh-Hans': [{'ext': 'vtt', 'name': 'Chinese'}],
                'zh-Hant': [{'ext': 'vtt', 'name': 'Chinese'}],
                'es-419': [{'ext': 'vtt', 'name': 'Spanish (Latin America)'}],
                'pt-BR': [{'ext': 'vtt'}],
                'en-US': [{'ext': 'srt', 'name': 'English (US)'}],
                'zh-Hans-TW': [{'ext': 'vtt'}],
                'haw': [{'ext': 'vtt', 'name': 'Hawaiian'}],
                'qxx': [{'ext': 'vtt'}],
                'live_chat': [{'ext': 'json'}],
                'bad;rm -rf': [{'ext': 'vtt'}],
                'abc-12345678-12345678': [{'ext': 'vtt'}],
            },
            'automatic_captions': {
                'TR': [{'ext': 'vtt', 'name': 'Turkish (auto)'}],  # duplicate of manual 'tr'
                'ja': [{'ext': 'vtt'}],
                'zh-Hans-CN': [{'ext': 'vtt'}],  # collides in label with zh-Hans -> disambiguated
            },
        }
        subs = media.extract_subtitles(info)
        by_lang = {s['lang']: s for s in subs}
        self.assertNotIn('live_chat', by_lang)
        self.assertNotIn('bad;rm -rf', by_lang)
        self.assertNotIn('abc-12345678-12345678', by_lang)
        self.assertNotIn('TR', by_lang)

        # Schema preserved: {'lang', 'name', 'auto'}
        for s in subs:
            self.assertEqual(set(s.keys()), {'lang', 'name', 'auto'})

        self.assertEqual(by_lang['tr'], {'lang': 'tr', 'name': 'Türkçe', 'auto': False})
        self.assertEqual(by_lang['ml'], {'lang': 'ml', 'name': 'മലയാളം', 'auto': False})
        self.assertEqual(by_lang['ta'], {'lang': 'ta', 'name': 'தமிழ்', 'auto': False})
        self.assertEqual(by_lang['te'], {'lang': 'te', 'name': 'తెలుగు', 'auto': False})
        self.assertEqual(by_lang['zh-Hant'], {'lang': 'zh-Hant', 'name': '中文（繁體）', 'auto': False})
        self.assertEqual(by_lang['zh-Hans']['name'], '中文（简体） (zh-Hans)')
        self.assertEqual(by_lang['zh-Hans-CN'], {'lang': 'zh-Hans-CN', 'name': '中文（简体） (zh-Hans-CN)', 'auto': True})
        self.assertEqual(by_lang['zh-Hans-TW']['name'], '中文（简体·TW）')
        self.assertEqual(by_lang['es-419']['name'], 'Español (Latinoamérica)')
        self.assertEqual(by_lang['pt-BR']['name'], 'Português (BR)')
        self.assertEqual(by_lang['en-US']['name'], 'English (US)')
        self.assertEqual(by_lang['haw']['name'], 'Hawaiian')
        self.assertEqual(by_lang['qxx']['name'], 'QXX')
        self.assertEqual(by_lang['ja'], {'lang': 'ja', 'name': '日本語', 'auto': True})

        # Manual subtitles without duplicate zh-Hans/zh-Hans-CN keep clean script names
        clean_zh = media.extract_subtitles({
            'subtitles': {
                'zh-Hans': [{'ext': 'vtt'}],
                'zh-Hant': [{'ext': 'vtt'}],
            }
        })
        self.assertEqual(
            clean_zh,
            [
                {'lang': 'zh-Hans', 'name': '中文（简体）', 'auto': False},
                {'lang': 'zh-Hant', 'name': '中文（繁體）', 'auto': False},
            ],
        )

    def test_reuse_output_isolates_mute_clip_format_and_audio_lang(self):
        d1 = main_app.DATA / 'reuse-src-1'
        d2 = main_app.DATA / 'reuse-dst-2'
        d1.mkdir(exist_ok=True)
        d2.mkdir(exist_ok=True)
        (d1 / 'video.mp4').write_bytes(b'0' * 128)
        now = time.time()
        base_job = {
            'id': 'reuse-src-1', 'owner': 'member:u1', '_cache_key': 'YouTube:abc12345678',
            'status': 'complete', 'media_type': 'video', 'mode': 'video', 'quality': 720,
            'updated': now, '_expires_at': now + 3600,
            'mute_audio': False, 'clip_format': 'mp4', 'audio_lang': None,
        }
        try:
            jobs = {'reuse-src-1': base_job}
            for diff in ({'mute_audio': True}, {'clip_format': 'gif'}, {'audio_lang': 'tr'}):
                candidate = dict(base_job, id='reuse-dst-2', **diff)
                res = reuse.reuse_output(candidate, jobs, main_app.DATA, lambda _j: False, media.extension, 3600)
                self.assertIsNone(res, f'Should not reuse across {diff}')
        finally:
            shutil.rmtree(d1, ignore_errors=True)
            shutil.rmtree(d2, ignore_errors=True)

    # 6. Spotify & YouTube Playlist Multi-Format + Square Cover + ID3
    def test_collection_batch_supports_flac_and_enforces_10_track_cap(self):
        c, mid = self._create_member_client('col-flac')
        col_id = secrets.token_hex(16)
        col_dir = main_app.DATA / col_id
        col_dir.mkdir(exist_ok=True)
        tracks = [
            {
                'index': i + 1,
                'id': f'6rqhFgbbKwnb9MLmUQDh{i:02d}',
                'url': f'https://open.spotify.com/track/6rqhFgbbKwnb9MLmUQDh{i:02d}',
                'title': f'Track {i + 1}',
                'artist': 'Artist',
                'artists': ['Artist'],
                'album': 'Album',
                'duration': 180,
                'thumbnail': 'https://i.scdn.co/image/ab67616d0000b2731234567890abcdef12345678',
            }
            for i in range(12)
        ]
        (col_dir / 'spotify-collection.json').write_text(
            json.dumps({'kind': 'album', 'title': 'Test Album', 'tracks': tracks}),
            encoding='utf-8',
        )
        with main_app.lock:
            main_app.jobs[col_id] = dict(
                id=col_id, owner='member:' + mid, url='https://open.spotify.com/album/4aawyAB9vmqN3uQ7FjRGTy',
                platform='Spotify', spotify_kind='album', status='ready', updated=time.time(),
            )
        created_ids = []
        try:
            with patch('linkten.network_guard.socket.getaddrinfo', side_effect=_fake_public_dns):
                # 12 FLAC tracks rejected (cap is 10)
                too_many = c.post(f'{self.base}/api/batch', json={
                    'collection_id': col_id,
                    'urls': [t['url'] for t in tracks],
                    'mode': 'audio',
                    'quality': 'lossless',
                    'audio_format': 'flac',
                    'embed_cover': True,
                })
                self.assertEqual(too_many.status_code, 400)

                # 2 FLAC tracks accepted on Spotify collection with square cover & lossless quality!
                ok = c.post(f'{self.base}/api/batch', json={
                    'collection_id': col_id,
                    'urls': [t['url'] for t in tracks[:2]],
                    'mode': 'audio',
                    'quality': 'lossless',
                    'audio_format': 'flac',
                    'embed_cover': True,
                    'loudnorm': True,
                })
                self.assertEqual(ok.status_code, 202, ok.get_data(as_text=True))
                items = ok.get_json()['items']
                self.assertEqual(len(items), 2)
                created_ids = [it['id'] for it in items]
                with main_app.lock:
                    j0 = main_app.jobs[created_ids[0]]
                    self.assertEqual(j0['audio_format'], 'flac')
                    self.assertEqual(j0['requested_quality'], 'lossless')
                    self.assertTrue(j0['embed_cover'])
                    self.assertTrue(j0['loudnorm'])
                    self.assertTrue(j0['_embed_cover_set'])
        finally:
            with main_app.lock:
                main_app.jobs.pop(col_id, None)
                for cid in created_ids:
                    main_app.jobs.pop(cid, None)
                    main_app.work.discard(cid)
            shutil.rmtree(col_dir, ignore_errors=True)
            for cid in created_ids:
                shutil.rmtree(main_app.DATA / cid, ignore_errors=True)

    def test_spotify_ffmpeg_command_square_crops_cover_for_mp3_m4a_flac_and_skips_opus(self):
        tmp_cover = main_app.DATA / 'dummy-cover.jpg'
        tmp_cover.write_bytes(b'\xff\xd8\xff\xe0\x00\x10JFIF')
        track = {'title': 'Song', 'artist': 'Singer', 'album': 'LP', 'release_year': '2026'}
        try:
            for fmt in ('mp3', 'm4a', 'flac'):
                cmd = ['ffmpeg', '-i', 'in.webm']
                spotify_media._append_cover_and_id3(
                    cmd, track, tmp_cover,
                    audio_codec_args=spotify_media._audio_codec_args_for_format(fmt, 320),
                    audio_format=fmt, embed_cover=True,
                )
                joined = ' '.join(cmd)
                self.assertIn("crop='min(iw,ih)':'min(iw,ih)'", joined)
                self.assertIn('attached_pic', joined)
                self.assertIn('title=Song', joined)
                self.assertIn('artist=Singer', joined)
                if fmt == 'mp3':
                    self.assertIn('-id3v2_version 3', joined)
                else:
                    self.assertNotIn('-id3v2_version', joined)

            opus_cmd = ['ffmpeg', '-i', 'in.webm']
            spotify_media._append_cover_and_id3(
                opus_cmd, track, tmp_cover,
                audio_codec_args=spotify_media._audio_codec_args_for_format('opus', 192),
                audio_format='opus', embed_cover=True,
            )
            self.assertNotIn('attached_pic', opus_cmd)
            self.assertIn('libopus', opus_cmd)

            wav_cmd = ['ffmpeg', '-i', 'in.webm']
            spotify_media._append_cover_and_id3(
                wav_cmd, track, tmp_cover,
                audio_codec_args=spotify_media._audio_codec_args_for_format('wav', 320),
                audio_format='wav', embed_cover=True,
            )
            self.assertNotIn('attached_pic', wav_cmd)
            self.assertIn('pcm_s16le', wav_cmd)
        finally:
            tmp_cover.unlink(missing_ok=True)

    def test_wav_studio_format_settings_and_output_options(self):
        opts = download_settings({'audio_format': 'wav', 'loudnorm': True, 'embed_cover': True}, duration=60, mode='audio')
        self.assertEqual(opts['audio_format'], 'wav')
        self.assertTrue(opts['loudnorm'])
        self.assertEqual(media.extension({'mode': 'audio', 'audio_format': 'wav'}), 'wav')
        mime, fname, _disp = media.download_details({'mode': 'audio', 'audio_format': 'wav', 'title': 'Beat Loop'})
        self.assertEqual(mime, 'audio/wav')
        self.assertTrue(fname.endswith('.wav'))
        args = media.output_options(
            Path('/tmp/wav_test'), 'lossless', 'audio', '5M',
            audio_format='wav', loudnorm=True, embed_cover=True,
        )
        self.assertIn('--audio-format', args)
        self.assertEqual(args[args.index('--audio-format') + 1], 'wav')
        self.assertNotIn('--embed-thumbnail', args)
        self.assertIn('pcm_s16le', ' '.join(args))

        # Trimmed audio uses local sample-accurate FFmpeg trimming (avoids FFmpegFD SOCKS5 failure)
        trim_args = media.output_options(
            Path('/tmp/wav_trim'), 'lossless', 'audio', '5M', platform='YouTube',
            audio_format='wav', clip_start=12.5, clip_end=20,
        )
        self.assertNotIn('--download-sections', trim_args)
        self.assertIn('-ss 12.5 -t 7.5', ' '.join(trim_args))

        trim_norm_args = media.output_options(
            Path('/tmp/wav_trim_norm'), 'lossless', 'audio', '5M', platform='YouTube',
            audio_format='wav', clip_start=10, clip_end=18, loudnorm=True,
        )
        self.assertNotIn('--download-sections', trim_norm_args)
        self.assertIn('atrim=start=10:end=18,asetpts=PTS-STARTPTS,loudnorm=', ' '.join(trim_norm_args))


if __name__ == '__main__':
    unittest.main()
