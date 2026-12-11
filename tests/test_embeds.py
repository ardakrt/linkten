"""Tests for multi-locale OpenGraph, Twitter Card, JSON-LD, share, and profile embeds."""
import html as _html
import json
import os
from pathlib import Path
import re
import secrets
import shutil
import sqlite3
import tempfile
import time
import unittest
from unittest.mock import patch

os.environ.setdefault('SESSION_SECRET', 'test-embeds-secret-key-32-bytes!!')
if not os.environ.get('DATA_DIR'):
    import atexit
    _test_data_dir = tempfile.mkdtemp(prefix='linkten-embeds-')
    os.environ['DATA_DIR'] = _test_data_dir
    atexit.register(shutil.rmtree, _test_data_dir, ignore_errors=True)
os.environ.setdefault('AKIS_SKIP_WORKERS', '1')

import linkten.app as main_app
from linkten import i18n, landing_pages, seo
from linkten.job_state import JobState

_FAKE_JPEG = b'\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00\xff\xd9'


def _populate_og_fixture_dir(static_dir: Path) -> None:
    """Create minimal valid JPEG fixtures matching the full OG asset naming contract."""
    og_dir = static_dir / 'og'
    og_dir.mkdir(parents=True, exist_ok=True)
    for name in ('og-cover.jpg', 'og-privacy.jpg', 'og-terms.jpg', 'og-support.jpg'):
        (static_dir / name).write_bytes(_FAKE_JPEG + name.encode('ascii'))
    for lang in ('en', 'de', 'es', 'fr', 'pt'):
        for kind in ('cover', 'privacy', 'terms', 'support'):
            p = og_dir / f'{kind}-{lang}.jpg'
            p.write_bytes(_FAKE_JPEG + p.name.encode('ascii'))
    for lang in i18n.supported_codes():
        for kind in ('share', 'profile'):
            p = og_dir / f'{kind}-{lang}.jpg'
            p.write_bytes(_FAKE_JPEG + p.name.encode('ascii'))
        for slug in landing_pages.landing_slugs():
            p = og_dir / f'p-{slug}-{lang}.jpg'
            p.write_bytes(_FAKE_JPEG + p.name.encode('ascii'))


def _extract_jsonld(html_text: str) -> dict:
    m = re.search(r'<script type="application/ld\+json">(.*?)</script>', html_text, re.DOTALL)
    assert m is not None, 'Missing JSON-LD script block'
    return json.loads(m.group(1))


def _meta_content(html_text: str, attr: str, key: str) -> str | None:
    m = re.search(
        rf'<meta\s+{attr}="{re.escape(key)}"\s+content="([^"]*)"',
        html_text,
        re.IGNORECASE,
    )
    return _html.unescape(m.group(1)) if m else None


class EmbedsTests(unittest.TestCase):
    def setUp(self):
        self.tmp_static = tempfile.TemporaryDirectory(prefix='linkten-og-static-')
        self.static_root = Path(self.tmp_static.name)
        _populate_og_fixture_dir(self.static_root)
        self.seo_patch = patch.object(seo, 'STATIC_DIR', self.static_root)
        self.seo_patch.start()
        self.guest = main_app.app.test_client()

        self.email = f'embeds-{secrets.token_hex(4)}@example.com'
        self.password = 'EmbedsTestPass!123'
        self.member = main_app.accounts.create(self.email, self.password, approved=True)
        self.token = main_app.accounts.issue_session(self.member, remember=False, ip='198.51.100.12')
        self.client = main_app.app.test_client()
        self.client.set_cookie(main_app.COOKIE, self.token, path=main_app.BASE)

    def tearDown(self):
        self.seo_patch.stop()
        self.tmp_static.cleanup()
        if main_app.accounts.exists(self.member):
            main_app.accounts.manage(self.member, 'delete')

    def test_og_asset_version_hashes_and_auto_refreshes_on_change(self):
        ver1 = seo.og_asset_version('og-cover.jpg')
        self.assertRegex(ver1, r'^\d{7}$')
        self.assertEqual(seo.og_asset_version('og-cover.jpg'), ver1)

        # Updating file bytes & size invalidates cached hash automatically
        target = self.static_root / 'og-cover.jpg'
        target.write_bytes(_FAKE_JPEG + b'updated-card-payload-v2')
        ver2 = seo.og_asset_version('og-cover.jpg')
        self.assertRegex(ver2, r'^\d{7}$')
        self.assertNotEqual(ver1, ver2)

        # Missing or traversal paths safely return '1'
        self.assertEqual(seo.og_asset_version('og/does-not-exist.jpg'), '1')
        self.assertEqual(seo.og_asset_version('../secrets.txt'), '1')

    def test_homepage_all_six_locales_emit_localized_og_twitter_and_jsonld(self):
        for lang in ('tr', 'en', 'de', 'es', 'fr', 'pt'):
            url = '/indir/' if lang == 'tr' else f'/indir/{lang}/'
            resp = self.guest.get(url, headers={'Host': 'evil.example'})
            self.assertEqual(resp.status_code, 200, lang)
            body = resp.get_data(as_text=True)

            expected_rel = 'og-cover.jpg' if lang == 'tr' else f'og/cover-{lang}.jpg'
            expected_url = seo.og_image_url(expected_rel)
            expected_meta = i18n.lang_meta(lang)

            self.assertEqual(_meta_content(body, 'property', 'og:image'), expected_url, lang)
            self.assertEqual(_meta_content(body, 'property', 'og:image:secure_url'), expected_url, lang)
            self.assertEqual(_meta_content(body, 'name', 'twitter:image'), expected_url, lang)
            self.assertEqual(_meta_content(body, 'property', 'og:locale'), expected_meta['og_locale'], lang)
            self.assertEqual(len(re.findall(r'property="og:locale:alternate"', body)), 5, lang)

            og_alt = _meta_content(body, 'property', 'og:image:alt')
            tw_alt = _meta_content(body, 'name', 'twitter:image:alt')
            self.assertTrue(og_alt)
            self.assertEqual(tw_alt, og_alt, lang)

            # Never leaks forged Host header
            self.assertNotIn('evil.example', body)
            self.assertTrue((_meta_content(body, 'property', 'og:url') or '').startswith('https://linkten.app/'))

            graph = _extract_jsonld(body)['@graph']
            app_node = next(n for n in graph if n.get('@type') == 'WebApplication')
            self.assertEqual(app_node['image'], expected_url, lang)

    def test_platform_landing_pages_emit_platform_localized_og_cards_and_alt(self):
        for slug in landing_pages.landing_slugs():
            for lang in ('tr', 'en', 'fr'):
                loc_slug = landing_pages.slug_for_lang(slug, lang) or slug
                url = f'/indir/{slug}' if lang == 'tr' else f'/indir/{lang}/{loc_slug}'
                resp = self.guest.get(url)
                self.assertEqual(resp.status_code, 200, f'{slug}:{lang}')
                body = resp.get_data(as_text=True)

                expected_url = seo.og_image_url(f'og/p-{slug}-{lang}.jpg')
                expected_title = landing_pages.get_landing_copy(slug, lang)['title']

                self.assertEqual(_meta_content(body, 'property', 'og:image'), expected_url)
                self.assertEqual(_meta_content(body, 'property', 'og:image:secure_url'), expected_url)
                self.assertEqual(_meta_content(body, 'name', 'twitter:image'), expected_url)
                self.assertEqual(_meta_content(body, 'property', 'og:image:alt'), expected_title)
                self.assertEqual(_meta_content(body, 'name', 'twitter:image:alt'), expected_title)
                # Landing og:image:alt must strip data-i18n-content so client i18n does not overwrite it
                og_alt_tag = re.search(r'<meta\s+property="og:image:alt"[^>]*>', body)
                self.assertIsNotNone(og_alt_tag)
                self.assertNotIn('data-i18n-content', og_alt_tag.group(0))

                graph = _extract_jsonld(body)['@graph']
                app_node = next(n for n in graph if n.get('@type') == 'WebApplication')
                self.assertEqual(app_node['image'], expected_url)

    def test_legal_and_support_pages_emit_distinct_localized_og_cards(self):
        pages = (
            ('gizlilik', 'privacy'),
            ('kullanim-sartlari', 'terms'),
            ('destek', 'support'),
        )
        for slug, kind in pages:
            for lang in ('tr', 'en', 'de', 'es', 'fr', 'pt'):
                url = f'/indir/{slug}' if lang == 'tr' else f'/indir/{slug}?lang={lang}'
                resp = self.guest.get(url)
                self.assertEqual(resp.status_code, 200, f'{slug}:{lang}')
                body = resp.get_data(as_text=True)

                expected_rel = f'og-{kind}.jpg' if lang == 'tr' else f'og/{kind}-{lang}.jpg'
                expected_url = seo.og_image_url(expected_rel)
                self.assertEqual(_meta_content(body, 'property', 'og:image'), expected_url)
                self.assertEqual(_meta_content(body, 'property', 'og:image:secure_url'), expected_url)
                self.assertEqual(_meta_content(body, 'name', 'twitter:image'), expected_url)
                self.assertEqual(
                    _meta_content(body, 'name', 'twitter:image:alt'),
                    _meta_content(body, 'property', 'og:image:alt'),
                )
                if slug == 'destek':
                    self.assertNotIn('og-privacy', body)
                    self.assertNotIn('privacy-', body)

        # Even if og-support.jpg is missing on disk, /destek never falls back to og-privacy.jpg
        (self.static_root / 'og-support.jpg').unlink()
        fallback_sup = self.guest.get('/indir/destek').get_data(as_text=True)
        self.assertNotIn('og-privacy', fallback_sup)
        self.assertIn('og-cover.jpg?v=', fallback_sup)

    def test_share_links_sqlite_migration_eviction_embeds_and_localized_404(self):
        # 1) Additive migration on a legacy share_links schema without thumbnail/duration/quality
        with tempfile.TemporaryDirectory() as td:
            legacy_db = Path(td) / 'legacy.sqlite3'
            conn = sqlite3.connect(legacy_db)
            try:
                with conn:
                    conn.execute('''CREATE TABLE share_links (
                        token TEXT PRIMARY KEY,
                        job_id TEXT NOT NULL,
                        owner TEXT NOT NULL,
                        title TEXT NOT NULL,
                        platform TEXT NOT NULL,
                        media_type TEXT NOT NULL,
                        mode TEXT NOT NULL,
                        ext TEXT NOT NULL,
                        size INTEGER NOT NULL,
                        expires_at REAL NOT NULL,
                        created REAL NOT NULL,
                        revoked INTEGER NOT NULL DEFAULT 0
                    )''')
            finally:
                conn.close()
            st = JobState(legacy_db)
            st.create_share(
                'tok_migrated_000001',
                'a' * 32,
                'member:1',
                title='Migrated Video',
                platform='YouTube',
                media_type='video',
                mode='video',
                ext='mp4',
                size=4096,
                expires_at=time.time() + 3600,
                thumbnail='https://i.ytimg.com/vi/dQw4w9WgXcQ/hqdefault.jpg',
                duration=212.4,
                quality='1080',
            )
            loaded = st.get_share('tok_migrated_000001')
            self.assertIsNotNone(loaded)
            self.assertEqual(loaded['thumbnail'], 'https://i.ytimg.com/vi/dQw4w9WgXcQ/hqdefault.jpg')
            self.assertAlmostEqual(loaded['duration'], 212.4, places=1)
            self.assertEqual(loaded['quality'], '1080')

        # 2) Video share persists thumbnail/duration/quality across in-memory job eviction
        created_dirs = []
        created_jobs = []
        try:
            jid_vid = secrets.token_hex(16)
            jdir_vid = main_app.DATA / jid_vid
            jdir_vid.mkdir(parents=True, exist_ok=True)
            (jdir_vid / 'video.mp4').write_bytes(b'\x00\x00\x00\x18ftypmp42' + b'\x00' * 128)
            created_dirs.append(jdir_vid)
            created_jobs.append(jid_vid)
            with main_app.lock:
                main_app.jobs[jid_vid] = {
                    'id': jid_vid,
                    'owner': 'member:' + self.member,
                    'url': 'https://www.youtube.com/watch?v=dQw4w9WgXcQ',
                    'platform': 'YouTube',
                    'title': 'Shared Cinema Clip',
                    'thumbnail': 'https://i.ytimg.com/vi/dQw4w9WgXcQ/maxresdefault.jpg',
                    'duration': 185,
                    'quality': 1080,
                    'mode': 'video',
                    'media_type': 'video',
                    'size': 2_500_000,
                    'status': 'complete',
                    'updated': time.time(),
                    '_expires_at': time.time() + 3600,
                }
            res_create = self.client.post(f'/indir/api/jobs/{jid_vid}/share', json={})
            self.assertEqual(res_create.status_code, 201)
            tok_vid = res_create.get_json()['token']

            # Evict job from RAM to verify SQLite fallback populates full embed metadata
            with main_app.lock:
                main_app.jobs.pop(jid_vid, None)

            page = self.guest.get(
                f'/indir/s/{tok_vid}',
                headers={'Host': 'evil.example', 'Accept-Language': 'en-US,en;q=0.9'},
            )
            self.assertEqual(page.status_code, 200)
            self.assertEqual(page.headers.get('X-Robots-Tag'), 'noindex, nofollow')
            self.assertEqual(page.headers.get('Cache-Control'), 'no-store')
            self.assertEqual(page.headers.get('Referrer-Policy'), 'no-referrer')
            html = page.get_data(as_text=True)

            self.assertNotIn('evil.example', html)
            self.assertNotIn('og:video', html)
            self.assertEqual(_meta_content(html, 'property', 'og:site_name'), 'Linkten')
            self.assertEqual(_meta_content(html, 'property', 'og:locale'), 'en_US')
            self.assertEqual(_meta_content(html, 'property', 'og:url'), f'https://linkten.app/s/{tok_vid}')
            self.assertEqual(_meta_content(html, 'property', 'og:type'), 'video.other')
            self.assertEqual(_meta_content(html, 'property', 'og:title'), 'Shared Cinema Clip')
            self.assertIn('1080p', _meta_content(html, 'property', 'og:description') or '')
            self.assertIn('3:05', _meta_content(html, 'property', 'og:description') or '')
            self.assertEqual(
                _meta_content(html, 'property', 'og:image'),
                'https://i.ytimg.com/vi/dQw4w9WgXcQ/maxresdefault.jpg',
            )
            self.assertEqual(
                _meta_content(html, 'property', 'og:image:secure_url'),
                'https://i.ytimg.com/vi/dQw4w9WgXcQ/maxresdefault.jpg',
            )
            self.assertEqual(_meta_content(html, 'name', 'twitter:card'), 'summary_large_image')
            self.assertEqual(
                _meta_content(html, 'name', 'twitter:image'),
                'https://i.ytimg.com/vi/dQw4w9WgXcQ/maxresdefault.jpg',
            )
            self.assertTrue(_meta_content(html, 'name', 'twitter:image:alt'))

            # /s/<token>/file retains CORP: same-origin
            with self.guest.get(f'/indir/s/{tok_vid}/file') as fresp:
                self.assertEqual(fresp.status_code, 200)
                self.assertEqual(fresp.headers.get('Cross-Origin-Resource-Policy'), 'same-origin')

            # 3) Audio share without thumbnail uses localized og/share-<lang>.jpg fallback + 1200x630 dims
            jid_aud = secrets.token_hex(16)
            jdir_aud = main_app.DATA / jid_aud
            jdir_aud.mkdir(parents=True, exist_ok=True)
            (jdir_aud / 'video.mp3').write_bytes(b'ID3\x03\x00' + b'\x00' * 64)
            created_dirs.append(jdir_aud)
            created_jobs.append(jid_aud)
            with main_app.lock:
                main_app.jobs[jid_aud] = {
                    'id': jid_aud,
                    'owner': 'member:' + self.member,
                    'url': 'https://soundcloud.com/artist/track',
                    'platform': 'SoundCloud',
                    'title': 'Midnight Track',
                    'thumbnail': '',
                    'duration': 95,
                    'quality': 320,
                    'mode': 'audio',
                    'media_type': 'audio',
                    'audio_format': 'mp3',
                    'size': 1_200_000,
                    'status': 'complete',
                    'updated': time.time(),
                    '_expires_at': time.time() + 3600,
                }
            tok_aud = self.client.post(f'/indir/api/jobs/{jid_aud}/share', json={}).get_json()['token']
            aud_page = self.guest.get(f'/indir/s/{tok_aud}', headers={'Accept-Language': 'de-DE,de;q=0.9'})
            self.assertEqual(aud_page.status_code, 200)
            aud_html = aud_page.get_data(as_text=True)
            expected_share_img = seo.og_image_url('og/share-de.jpg')
            self.assertEqual(_meta_content(aud_html, 'property', 'og:type'), 'music.song')
            self.assertEqual(_meta_content(aud_html, 'property', 'og:locale'), 'de_DE')
            self.assertEqual(_meta_content(aud_html, 'property', 'og:image'), expected_share_img)
            self.assertEqual(_meta_content(aud_html, 'property', 'og:image:type'), 'image/jpeg')
            self.assertEqual(_meta_content(aud_html, 'property', 'og:image:width'), '1200')
            self.assertEqual(_meta_content(aud_html, 'property', 'og:image:height'), '630')
            self.assertNotIn('og:video', aud_html)

            # 4) Animated WebP share emits og:type="website"
            jid_webp = secrets.token_hex(16)
            jdir_webp = main_app.DATA / jid_webp
            jdir_webp.mkdir(parents=True, exist_ok=True)
            (jdir_webp / 'video.webp').write_bytes(b'RIFF\x1a\x00\x00\x00WEBP' + b'\x00' * 16)
            created_dirs.append(jdir_webp)
            created_jobs.append(jid_webp)
            with main_app.lock:
                main_app.jobs[jid_webp] = {
                    'id': jid_webp,
                    'owner': 'member:' + self.member,
                    'url': 'https://www.youtube.com/watch?v=dQw4w9WgXcQ',
                    'platform': 'YouTube',
                    'title': 'Sticker Clip',
                    'mode': 'video',
                    'clip_format': 'webp',
                    'quality': 720,
                    'size': 32,
                    'status': 'complete',
                    'updated': time.time(),
                    '_expires_at': time.time() + 3600,
                }
            tok_webp = self.client.post(f'/indir/api/jobs/{jid_webp}/share', json={}).get_json()['token']
            webp_html = self.guest.get(f'/indir/s/{tok_webp}').get_data(as_text=True)
            self.assertEqual(_meta_content(webp_html, 'property', 'og:type'), 'website')

            # 5) Expired / nonexistent share 404 is localized across locales
            for lang, expected_phrase in (
                ('tr', 'Bu paylaşım bağlantısı artık geçerli değil'),
                ('en', 'This share link is no longer valid'),
                ('de', 'Dieser Freigabelink ist nicht mehr gültig'),
                ('es', 'Este enlace compartido ya no es válido'),
                ('fr', 'Ce lien de partage n&#x27;est plus valide'),
                ('pt', 'Este link de compartilhamento não é mais válido'),
            ):
                nf = self.guest.get(f'/indir/s/nonexistentShareToken00001?lang={lang}')
                self.assertEqual(nf.status_code, 404, lang)
                self.assertEqual(nf.headers.get('X-Robots-Tag'), 'noindex, nofollow')
                self.assertIn(expected_phrase, nf.get_data(as_text=True), lang)
        finally:
            with main_app.lock:
                for jid in created_jobs:
                    main_app.jobs.pop(jid, None)
            for d in created_dirs:
                shutil.rmtree(d, ignore_errors=True)

    def test_public_profile_embeds_canonical_alternates_fallback_and_private_anti_enum(self):
        uname = f'pub{secrets.token_hex(4)}'
        main_app.accounts.update_profile(
            self.member,
            self.token,
            {'action': 'name', 'display_name': 'Ada Tester', 'username': uname, 'bio': ''},
        )

        # Private profile anti-enumeration: byte-for-byte identical to nonexistent handle
        priv_404 = self.guest.get(f'/indir/@{uname}')
        miss_404 = self.guest.get(f'/indir/@no_such_{secrets.token_hex(4)}')
        self.assertEqual(priv_404.status_code, 404)
        self.assertEqual(miss_404.status_code, 404)
        self.assertEqual(priv_404.data, miss_404.data)

        # Owner preview of private profile stays noindex and omits canonical/OG tags
        owner_preview = self.client.get(f'/indir/@{uname}')
        self.assertEqual(owner_preview.status_code, 200)
        owner_html = owner_preview.get_data(as_text=True)
        self.assertIn('<meta name="robots" content="noindex, nofollow">', owner_html)
        self.assertNotIn('rel="canonical"', owner_html)
        self.assertNotIn('property="og:image"', owner_html)

        # Make profile public and verify French og:desc fix + canonical + profile:username + alternates + profile OG fallback
        main_app.accounts.update_profile(
            self.member,
            self.token,
            {'action': 'visibility', 'profile_public': True},
        )
        pub_fr = self.guest.get(f'/indir/@{uname}?lang=fr', headers={'Host': 'evil.example'})
        self.assertEqual(pub_fr.status_code, 200)
        fr_html = pub_fr.get_data(as_text=True)
        expected_prof_img = seo.og_image_url('og/profile-fr.jpg')

        self.assertNotIn('evil.example', fr_html)
        self.assertNotIn(self.email, fr_html)
        self.assertNotIn(self.member, fr_html)
        self.assertIn(f'<link rel="canonical" href="https://linkten.app/@{uname}">', fr_html)
        self.assertEqual(_meta_content(fr_html, 'property', 'profile:username'), uname)
        self.assertEqual(_meta_content(fr_html, 'property', 'og:locale'), 'fr_FR')
        self.assertEqual(len(re.findall(r'property="og:locale:alternate"', fr_html)), 5)
        self.assertEqual(_meta_content(fr_html, 'property', 'og:description'), f'Profil @{uname} sur Linkten.')
        self.assertEqual(_meta_content(fr_html, 'property', 'og:image'), expected_prof_img)
        self.assertEqual(_meta_content(fr_html, 'property', 'og:image:secure_url'), expected_prof_img)
        self.assertEqual(_meta_content(fr_html, 'name', 'twitter:card'), 'summary_large_image')
        self.assertEqual(_meta_content(fr_html, 'name', 'twitter:image'), expected_prof_img)
        self.assertEqual(
            _meta_content(fr_html, 'name', 'twitter:image:alt'),
            _meta_content(fr_html, 'property', 'og:image:alt'),
        )

    def test_static_og_subdirectory_serves_with_public_24h_cache_control(self):
        prev_static = main_app.app.static_folder
        main_app.app.static_folder = str(self.static_root)
        try:
            for path in (
                '/indir/static/og-cover.jpg?v=1234567',
                '/indir/static/og/cover-en.jpg?v=1234567',
                '/indir/static/og/p-youtube-video-indir-tr.jpg?v=1234567',
                '/indir/static/og/share-en.jpg?v=1234567',
                '/indir/static/og/profile-fr.jpg?v=1234567',
            ):
                with self.guest.get(path) as resp:
                    self.assertEqual(resp.status_code, 200, path)
                    self.assertEqual(resp.mimetype, 'image/jpeg', path)
                    self.assertEqual(resp.headers.get('Cache-Control'), 'public, max-age=86400', path)
                    self.assertEqual(resp.data[:2], b'\xff\xd8', path)
        finally:
            main_app.app.static_folder = prev_static


if __name__ == '__main__':
    unittest.main()
