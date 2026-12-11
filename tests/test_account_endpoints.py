import json
import os
import re
import secrets
import unittest

os.environ.setdefault('SESSION_SECRET', 'test-secret-key-32-bytes-minimum!')
if not os.environ.get('DATA_DIR'):
    import atexit, shutil, tempfile
    _test_data_dir = tempfile.mkdtemp(prefix='linkten-test-')
    os.environ['DATA_DIR'] = _test_data_dir
    atexit.register(shutil.rmtree, _test_data_dir, ignore_errors=True)
os.environ.setdefault('AKIS_SKIP_WORKERS', '1')
import linkten.app as main_app


class AccountEndpointTests(unittest.TestCase):
    def setUp(self):
        self.client = main_app.app.test_client()
        self.email = f'account-{secrets.token_hex(4)}@example.com'
        self.password = 'correct-horse-battery'
        self.member = main_app.accounts.create(self.email, self.password, approved=True)
        self.token = main_app.accounts.login(self.email, self.password, False, 'test')
        self.client.set_cookie('video_auth', self.token, path='/indir')

    def tearDown(self):
        if main_app.accounts.exists(self.member):
            main_app.accounts.manage(self.member, 'delete')
        with main_app.accounts.db() as db:
            db.execute('DELETE FROM email_codes WHERE email=?', (self.email,))

    def test_legal_pages_are_public(self):
        guest = main_app.app.test_client()
        for path, text in (('/indir/gizlilik', 'Gizlilik Politikası'), ('/indir/kullanim-sartlari', 'Kullanım Şartları')):
            response = guest.get(path)
            self.assertEqual(response.status_code, 200)
            body = response.get_data(as_text=True)
            self.assertIn(text, body)
            self.assertRegex(body, r'static/linkten\.svg\?v=\d+')
            self.assertRegex(body, r'static/theme\.js\?v=\d+')
            self.assertRegex(body, r'static/style\.css\?v=\d+')
            self.assertRegex(body, r'static/legal\.js\?v=\d+')
            self.assertIn('data-theme-toggle', body)
            self.assertIn('property="og:image"', body)
            self.assertIn('name="twitter:card" content="summary_large_image"', body)
            self.assertIn('name="twitter:image:alt"', body)
            if path.endswith('kullanim-sartlari'):
                self.assertNotIn('11. İletişim', body)
                self.assertRegex(body, r'property="og:image" content="https://linkten\.app/static/og-terms\.jpg\?v=\d+"')
            else:
                self.assertIn('profil fotoğrafı', body)
                self.assertNotIn('sunucuya gönderilmez', body)
                self.assertRegex(body, r'property="og:image" content="https://linkten\.app/static/og-privacy\.jpg\?v=\d+"')
            self.assertIn('class="legal-page"', body)
            self.assertIn('class="glass legal-card', body)
            self.assertIn('class="glass legal-toc"', body)
            self.assertIn('href="ayarlar#guvenlik"', body)
            self.assertNotIn('#c7f36b', body)
            self.assertNotIn('<style>', body)
            self.assertNotIn('style=', body)
            self.assertNotIn('/indir/', body)
            if path.endswith('kullanim-sartlari'):
                self.assertIn('15 dakika', body)
                self.assertIn('45 dakika', body)
                self.assertIn('300 MB', body)
                self.assertIn('8 GB', body)

    def test_public_og_embeds_and_robots(self):
        guest = main_app.app.test_client()
        home = guest.get('/indir/')
        self.assertEqual(home.status_code, 200)
        home_body = home.get_data(as_text=True)
        self.assertRegex(home_body, r'property="og:image" content="https://linkten\.app/static/og-cover\.jpg\?v=\d+"')
        self.assertIn('name="twitter:card" content="summary_large_image"', home_body)
        self.assertIn('name="twitter:image:alt"', home_body)

        for img_path in (
            '/indir/static/og-cover.jpg?v=1',
            '/indir/static/og-privacy.jpg?v=1',
            '/indir/static/og-terms.jpg?v=1',
            '/indir/static/og-support.jpg?v=1',
            '/indir/static/og/cover-en.jpg?v=1',
            '/indir/static/og/privacy-en.jpg?v=1',
            '/indir/static/og/terms-en.jpg?v=1',
            '/indir/static/og/support-en.jpg?v=1',
        ):
            with guest.get(img_path) as resp:
                self.assertEqual(resp.status_code, 200, img_path)
                self.assertEqual(resp.mimetype, 'image/jpeg', img_path)
                self.assertEqual(resp.headers.get('Cache-Control'), 'public, max-age=86400', img_path)
                self.assertEqual(resp.data[:2], b'\xff\xd8', img_path)

        self.assertEqual(home.headers.get('X-Robots-Tag'), 'index, follow')
        robots = guest.get('/robots.txt')
        self.assertEqual(robots.status_code, 200)
        robots_text = robots.get_data(as_text=True)
        self.assertIn('User-agent: *\nAllow: /', robots_text)
        self.assertIn('Disallow: /api/', robots_text)
        self.assertNotIn('Disallow: /admin', robots_text)
        self.assertNotIn('/admin', robots_text)
        self.assertIn('Sitemap: https://linkten.app/sitemap.xml', robots_text)
        sitemap = guest.get('/sitemap.xml')
        self.assertEqual(sitemap.status_code, 200)
        self.assertEqual(sitemap.headers.get('Cache-Control'), 'public, max-age=3600')
        sm_text = sitemap.get_data(as_text=True)
        self.assertIn('https://linkten.app/', sm_text)
        self.assertIn('https://linkten.app/en/', sm_text)
        self.assertIn('hreflang="x-default"', sm_text)

        home_html = home.get_data(as_text=True)
        self.assertIn('<link rel="canonical" href="https://linkten.app/">', home_html)
        self.assertIn('hreflang="en" href="https://linkten.app/en/"', home_html)
        self.assertIn('"@type":"WebApplication"', home_html)
        self.assertIn('og:locale:alternate', home_html)

        home_en_legacy = guest.get('/indir/?lang=en')
        self.assertEqual(home_en_legacy.status_code, 301)
        self.assertEqual(home_en_legacy.headers['Location'], '/indir/en/')

        home_en = guest.get('/indir/en/')
        self.assertEqual(home_en.status_code, 200)
        en_html = home_en.get_data(as_text=True)
        self.assertIn('<link rel="canonical" href="https://linkten.app/en/">', en_html)
        self.assertIn('<meta property="og:url" content="https://linkten.app/en/">', en_html)
        self.assertRegex(en_html, r'property="og:image" content="https://linkten\.app/static/og/cover-en\.jpg\?v=\d+"')

        for path, expected_rel in (
            ('/indir/gizlilik?lang=en', 'og/privacy-en.jpg'),
            ('/indir/kullanim-sartlari?lang=en', 'og/terms-en.jpg'),
            ('/indir/destek?lang=en', 'og/support-en.jpg'),
        ):
            lres = guest.get(path)
            self.assertEqual(lres.status_code, 200, path)
            self.assertRegex(
                lres.get_data(as_text=True),
                r'property="og:image" content="https://linkten\.app/static/' + re.escape(expected_rel) + r'\?v=\d+"',
                path,
            )

        support_resp = guest.get('/indir/destek')
        self.assertEqual(support_resp.status_code, 200)
        sup_html = support_resp.get_data(as_text=True)
        self.assertIn('<link rel="canonical" href="https://linkten.app/destek">', sup_html)
        self.assertRegex(sup_html, r'property="og:image" content="https://linkten\.app/static/og-support\.jpg\?v=\d+"')
        self.assertNotIn('og-privacy', sup_html)
        self.assertIn('"@type":"FAQPage"', sup_html)
        self.assertIn('"@type":"BreadcrumbList"', sup_html)

        from linkten import landing_pages, seo
        for slug in landing_pages.landing_slugs():
            lp = guest.get(f'/indir/{slug}')
            self.assertEqual(lp.status_code, 200, slug)
            self.assertEqual(lp.headers.get('X-Robots-Tag'), 'index, follow')
            lp_html = lp.get_data(as_text=True)
            self.assertIn(f'<link rel="canonical" href="https://linkten.app/{slug}">', lp_html)
            self.assertIn('"@type":"FAQPage"', lp_html)
            self.assertIn('"@type":"BreadcrumbList"', lp_html)
            self.assertIn('class="seo-landing-guide"', lp_html)
        lp_en_legacy = guest.get('/indir/youtube-video-indir?lang=en')
        self.assertEqual(lp_en_legacy.status_code, 301)
        self.assertEqual(lp_en_legacy.headers['Location'], '/indir/en/youtube-video-downloader')
        lp_en = guest.get('/indir/en/youtube-video-downloader')
        self.assertEqual(lp_en.status_code, 200)
        self.assertIn('<link rel="canonical" href="https://linkten.app/en/youtube-video-downloader">', lp_en.get_data(as_text=True))
        self.assertIn('YouTube video downloader.', lp_en.get_data(as_text=True))
        lp_slash = guest.get('/indir/instagram-video-indir/')
        self.assertEqual(lp_slash.status_code, 301)
        self.assertEqual(lp_slash.headers['Location'], '/indir/instagram-video-indir')

        inow = guest.get(f'/{seo.INDEXNOW_KEY}.txt')
        self.assertEqual(inow.status_code, 200)
        self.assertEqual(inow.get_data(as_text=True), seo.INDEXNOW_KEY)
        self.assertIsNone(inow.headers.get('X-Robots-Tag'))
        self.assertEqual(len(seo.all_sitemap_urls()), 169)

    def test_trailing_slash_and_guest_page_redirects(self):
        guest = main_app.app.test_client()
        for path, expected in (
            ('/indir/gizlilik/', '../gizlilik'),
            ('/indir/kullanim-sartlari/', '../kullanim-sartlari'),
            ('/indir/gecmis/', '../gecmis'),
            ('/indir/ayarlar/', '../ayarlar'),
        ):
            response = guest.get(path)
            self.assertEqual(response.status_code, 301)
            self.assertEqual(response.headers['Location'], expected)
        for path in ('/indir/gecmis', '/indir/ayarlar'):
            response = guest.get(path)
            self.assertEqual(response.status_code, 302)
            target = path.rsplit('/', 1)[-1]
            self.assertEqual(response.headers['Location'], f'./?auth=1&next={target}')

    def test_guest_cannot_export(self):
        guest = main_app.app.test_client()
        response = guest.get('/indir/api/account/export')
        self.assertEqual(response.status_code, 401)

    def test_preferences_persist_in_database(self):
        session_before = self.client.get('/indir/api/session')
        self.assertEqual(session_before.status_code, 200)
        sdata = session_before.get_json()
        self.assertTrue(sdata['authenticated'])
        self.assertEqual(sdata['preferences']['theme'], 'dark')
        self.assertEqual(sdata['preferences']['mode'], 'video')
        self.assertFalse(sdata['preferences']['configured'])

        bad = self.client.post('/indir/api/profile', json={'action': 'preferences', 'theme': 'neon'})
        self.assertEqual(bad.status_code, 400)

        saved = self.client.post('/indir/api/profile', json={
            'action': 'preferences',
            'theme': 'light',
            'mode': 'audio',
            'video': '1080',
            'audio': '320',
        })
        self.assertEqual(saved.status_code, 200)
        prefs = saved.get_json()['profile']['preferences']
        self.assertEqual(prefs['theme'], 'light')
        self.assertEqual(prefs['mode'], 'audio')
        self.assertEqual(prefs['video'], '1080')
        self.assertEqual(prefs['audio'], '320')
        self.assertTrue(prefs['configured'])

        # Partial update preserves untouched preferences.
        partial = self.client.post('/indir/api/profile', json={'action': 'preferences', 'theme': 'system'})
        self.assertEqual(partial.status_code, 200)
        prefs2 = partial.get_json()['profile']['preferences']
        self.assertEqual(prefs2['theme'], 'system')
        self.assertEqual(prefs2['mode'], 'audio')
        self.assertEqual(prefs2['video'], '1080')
        self.assertEqual(prefs2['audio'], '320')

        session_after = self.client.get('/indir/api/session').get_json()
        self.assertEqual(session_after['preferences']['theme'], 'system')
        self.assertEqual(session_after['preferences']['video'], '1080')

        exported = json.loads(self.client.get('/indir/api/account/export').get_data(as_text=True))
        self.assertEqual(exported['account']['preferences']['theme'], 'system')
        self.assertEqual(exported['account']['preferences']['default_mode'], 'audio')
        self.assertEqual(exported['account']['preferences']['favorite_video_quality'], '1080')
        self.assertEqual(exported['account']['preferences']['favorite_audio_quality'], '320')

    def test_avatar_upload_serve_delete_and_account_purge(self):
        import io
        import struct
        import zlib
        import linkten.avatar_media as avatar_media

        # Build a tiny valid 4x4 PNG without requiring external fixtures.
        def make_png():
            sig = b'\x89PNG\r\n\x1a\n'
            def chunk(kind, data):
                return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data) & 0xffffffff)
            ihdr = struct.pack('>IIBBBBB', 4, 4, 8, 2, 0, 0, 0)
            raw = b''.join(b'\x00' + (b'\x30\x90\xf0' * 4) for _ in range(4))
            return sig + chunk(b'IHDR', ihdr) + chunk(b'IDAT', zlib.compress(raw)) + chunk(b'IEND', b'')

        self.assertEqual(self.client.get('/indir/api/profile/avatar').status_code, 404)

        bad = self.client.post(
            '/indir/api/profile/avatar',
            data={'avatar': (io.BytesIO(b'<svg><script>alert(1)</script></svg>'), 'evil.svg', 'image/svg+xml')},
            content_type='multipart/form-data',
        )
        self.assertEqual(bad.status_code, 400)

        upload = self.client.post(
            '/indir/api/profile/avatar',
            data={'avatar': (io.BytesIO(make_png()), 'me.png', 'image/png')},
            content_type='multipart/form-data',
        )
        self.assertEqual(upload.status_code, 200)
        profile = upload.get_json()['profile']
        self.assertGreater(profile['avatar_version'], 0)
        self.assertTrue(profile['avatar_url'].startswith('api/profile/avatar?v='))

        stored_file = avatar_media.avatar_path(main_app.DATA, self.member)
        self.assertTrue(stored_file.is_file())

        # Regression test: cleaner must never delete avatars/ even after job TTL expires,
        # while still deleting expired orphan 32-hex job directories.
        import time as time_mod
        old_time = time_mod.time() - main_app.TTL - 120
        orphan_job = main_app.DATA / ('a' * 32)
        orphan_job.mkdir(parents=True, exist_ok=True)
        os.utime(orphan_job, (old_time, old_time))
        os.utime(stored_file, (old_time, old_time))
        os.utime(stored_file.parent, (old_time, old_time))
        main_app.sweep_expired_data()
        self.assertTrue(stored_file.is_file(), 'sweep_expired_data must preserve uploaded avatars past job TTL')
        self.assertFalse(orphan_job.exists(), 'sweep_expired_data must still remove expired orphan job dirs')

        # If a file goes missing on disk, session/profile must not advertise a dead avatar_url.
        fetched = self.client.get('/indir/' + profile['avatar_url'])
        self.assertEqual(fetched.status_code, 200)
        self.assertEqual(fetched.mimetype, 'image/webp')
        self.assertEqual(fetched.headers.get('Cache-Control'), 'private, max-age=86400')
        self.assertEqual(fetched.data[:4], b'RIFF')
        self.assertEqual(fetched.data[8:12], b'WEBP')

        stored_file.unlink()
        self.assertIsNone(self.client.get('/indir/api/profile').get_json()['profile']['avatar_url'])
        self.assertIsNone(self.client.get('/indir/api/session').get_json()['avatar_url'])

        # Re-upload for export/delete assertions.
        upload2 = self.client.post(
            '/indir/api/profile/avatar',
            data={'avatar': (io.BytesIO(make_png()), 'me-again.png', 'image/png')},
            content_type='multipart/form-data',
        )
        self.assertEqual(upload2.status_code, 200)
        self.assertTrue(stored_file.is_file())

        exported = json.loads(self.client.get('/indir/api/account/export').get_data(as_text=True))
        self.assertTrue(exported['account']['has_avatar'])

        removed = self.client.delete('/indir/api/profile/avatar')
        self.assertEqual(removed.status_code, 200)
        self.assertIsNone(removed.get_json()['profile']['avatar_url'])
        self.assertFalse(stored_file.exists())
        self.assertEqual(self.client.get('/indir/api/profile/avatar').status_code, 404)

        # Re-upload and confirm account deletion purges the avatar file too.
        reupload = self.client.post(
            '/indir/api/profile/avatar',
            data={'avatar': (io.BytesIO(make_png()), 'me2.png', 'image/png')},
            content_type='multipart/form-data',
        )
        self.assertEqual(reupload.status_code, 200)
        self.assertTrue(stored_file.is_file())
        deleted = self.client.post('/indir/api/account/delete', json={'password': self.password, 'confirm': 'SIL'})
        self.assertEqual(deleted.status_code, 200)
        self.assertFalse(stored_file.exists())

    def test_export_and_delete(self):
        response = self.client.get('/indir/api/account/export')
        self.assertEqual(response.status_code, 200)
        self.assertIn('attachment', response.headers.get('Content-Disposition', ''))
        self.assertEqual(json.loads(response.get_data(as_text=True))['account']['email'], self.email)

        response = self.client.post('/indir/api/account/delete', json={'password': 'wrong', 'confirm': 'SIL'})
        self.assertEqual(response.status_code, 400)
        self.assertTrue(main_app.accounts.exists(self.member))

        response = self.client.post('/indir/api/account/delete', json={'password': self.password, 'confirm': 'SIL'})
        self.assertEqual(response.status_code, 200)
        self.assertFalse(main_app.accounts.exists(self.member))

    def test_profile_username_bio_visibility_and_public_page(self):
        import io
        import struct
        import zlib

        def make_png():
            sig = b'\x89PNG\r\n\x1a\n'
            def chunk(kind, data):
                return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data) & 0xffffffff)
            ihdr = struct.pack('>IIBBBBB', 4, 4, 8, 2, 0, 0, 0)
            raw = b''.join(b'\x00' + (b'\x30\x90\xf0' * 4) for _ in range(4))
            return sig + chunk(b'IHDR', ihdr) + chunk(b'IDAT', zlib.compress(raw)) + chunk(b'IEND', b'')

        # Authenticated /profil HTML page & unauthenticated redirect.
        self.assertEqual(self.client.get('/indir/profil').status_code, 200)
        anon_client = main_app.app.test_client()
        self.assertEqual(anon_client.get('/indir/profil').status_code, 302)

        # Cannot switch to public before picking a username.
        no_handle_pub = self.client.post('/indir/api/profile', json={'action': 'visibility', 'profile_public': True})
        self.assertEqual(no_handle_pub.status_code, 400)

        # Invalid & reserved usernames are rejected.
        for bad_name in ('ab', '-bad', 'bad..name', 'ayarlar', 'admin', 'profil'):
            bad_res = self.client.post('/indir/api/profile', json={
                'action': 'name', 'display_name': 'Arda', 'username': bad_name, 'bio': '',
            })
            self.assertEqual(bad_res.status_code, 400, f'Expected 400 for username={bad_name!r}')

        # Save display name, username (with @ prefix normalization), bio, and upload avatar.
        saved = self.client.post('/indir/api/profile', json={
            'action': 'name',
            'display_name': 'Arda <Test>',
            'username': '@Arda_Karatas',
            'bio': 'Video arşivi & test.',
        })
        self.assertEqual(saved.status_code, 200)
        prof = saved.get_json()['profile']
        self.assertEqual(prof['username'], 'arda_karatas')
        self.assertEqual(prof['bio'], 'Video arşivi & test.')
        self.assertFalse(prof['profile_public'])

        self.assertEqual(
            self.client.post('/indir/api/profile/avatar', data={'avatar': (io.BytesIO(make_png()), 'a.png', 'image/png')}, content_type='multipart/form-data').status_code,
            200,
        )

        # While private: guest gets identical 404 for existing private profile and unknown profile.
        priv_guest = anon_client.get('/indir/@arda_karatas')
        missing_guest = anon_client.get('/indir/@does_not_exist_xyz')
        self.assertEqual(priv_guest.status_code, 404)
        self.assertEqual(missing_guest.status_code, 404)
        self.assertEqual(priv_guest.get_data(as_text=True), missing_guest.get_data(as_text=True))
        self.assertEqual(anon_client.get('/indir/@arda_karatas/avatar').status_code, 404)

        # While private: signed-in owner gets preview page with banner and zero private cache on avatar.
        priv_owner = self.client.get('/indir/@arda_karatas')
        self.assertEqual(priv_owner.status_code, 200)
        self.assertIn('Önizleme modu', priv_owner.get_data(as_text=True))
        priv_owner_avatar = self.client.get('/indir/@arda_karatas/avatar?v=1')
        self.assertEqual(priv_owner_avatar.status_code, 200)
        self.assertEqual(priv_owner_avatar.headers.get('Cache-Control'), 'no-store')

        # Duplicate username check with second approved user.
        other_email = f'other-{secrets.token_hex(4)}@example.com'
        other_id = main_app.accounts.create(other_email, 'secret-password-456', approved=True)
        try:
            other_tok = main_app.accounts.login(other_email, 'secret-password-456', False, 'test-agent')
            other_client = main_app.app.test_client()
            other_client.set_cookie('video_auth', other_tok, path='/indir')
            dup = other_client.post('/indir/api/profile', json={'action': 'name', 'display_name': 'Other', 'username': 'arda_karatas'})
            self.assertEqual(dup.status_code, 400)
            self.assertIn('zaten kullanılıyor', dup.get_json()['error'])
        finally:
            if main_app.accounts.exists(other_id):
                main_app.accounts.manage(other_id, 'delete')

        # Record one download item and fetch owner /api/profile/summary.
        main_app.accounts.record_download(self.member, 'job_' + 'a' * 28, {
            'title': 'Secret Video Title', 'platform': 'YouTube', 'url': 'https://youtube.com/watch?v=secret',
            'thumbnail': None, 'quality': '1080p', 'size': 2048, 'mode': 'video', 'download_name': 'secret.mp4',
        })
        summary_res = self.client.get('/indir/api/profile/summary?tz=-180')
        self.assertEqual(summary_res.status_code, 200)
        summary = summary_res.get_json()
        self.assertEqual(summary['stats']['total_downloads'], 1)
        self.assertEqual(summary['stats']['total_bytes'], 2048)
        self.assertEqual(summary['stats']['video_count'], 1)
        self.assertEqual(summary['stats']['platforms'][0]['platform'], 'YouTube')
        self.assertEqual(len(summary['stats']['daily_14d']), 14)
        self.assertEqual(summary['recent'][0]['title'], 'Secret Video Title')

        # Switch profile to Public -> guest sees escaped HTML, OG tags & safe aggregate stats (when enabled), ZERO email/history leak!
        pub_on = self.client.post('/indir/api/profile', json={'action': 'visibility', 'profile_public': True})
        self.assertEqual(pub_on.status_code, 200)
        self.assertTrue(pub_on.get_json()['profile']['profile_public'])
        self.assertTrue(pub_on.get_json()['profile']['public_stats'])

        pub_page = anon_client.get('/indir/@arda_karatas')
        self.assertEqual(pub_page.status_code, 200)
        pub_html = pub_page.get_data(as_text=True)
        self.assertIn('Arda &lt;Test&gt;', pub_html)
        self.assertIn('@arda_karatas', pub_html)
        self.assertIn('og:image', pub_html)
        self.assertIn('Platform dağılımı', pub_html)
        self.assertIn('YouTube', pub_html)
        self.assertNotIn(self.email, pub_html)
        self.assertNotIn('Secret Video Title', pub_html)
        self.assertNotIn(self.member, pub_html)

        # Disabling public_stats hides aggregate stats while keeping the public bio profile up.
        hide_stats = self.client.post('/indir/api/profile', json={'action': 'visibility', 'public_stats': False})
        self.assertEqual(hide_stats.status_code, 200)
        self.assertFalse(hide_stats.get_json()['profile']['public_stats'])
        minimal_pub_html = anon_client.get('/indir/@arda_karatas').get_data(as_text=True)
        self.assertIn('Arda &lt;Test&gt;', minimal_pub_html)
        self.assertNotIn('Platform dağılımı', minimal_pub_html)

        pub_avatar = anon_client.get('/indir/@arda_karatas/avatar?v=1')
        self.assertEqual(pub_avatar.status_code, 200)
        self.assertEqual(pub_avatar.mimetype, 'image/webp')
        self.assertEqual(pub_avatar.headers.get('Cache-Control'), 'public, max-age=3600')

        # Cannot clear username while profile is public.
        clear_while_pub = self.client.post('/indir/api/profile', json={'action': 'name', 'display_name': 'Arda', 'username': ''})
        self.assertEqual(clear_while_pub.status_code, 400)

        # Export includes username, bio, profile_public, public_stats; SW & profile_view asset versions stay in sync.
        exported = json.loads(self.client.get('/indir/api/account/export').get_data(as_text=True))
        self.assertEqual(exported['account']['username'], 'arda_karatas')
        self.assertEqual(exported['account']['bio'], 'Video arşivi & test.')
        self.assertTrue(exported['account']['profile_public'])
        self.assertFalse(exported['account']['public_stats'])
        static = main_app.ROOT / 'static'
        sw_text = (static / 'sw.js').read_text(encoding='utf-8')
        profile_html = (static / 'profile.html').read_text(encoding='utf-8')
        home_html = (static / 'index.html').read_text(encoding='utf-8')
        for asset, html in (
            ('profile.js', profile_html), ('public-profile.js', pub_html),
            ('app.js', home_html), ('result.css', home_html), ('style.css', profile_html),
        ):
            with self.subTest(asset=asset):
                versioned = re.search(r'static/' + re.escape(asset) + r'\?v=\d+', html)
                self.assertIsNotNone(versioned)
                self.assertIn("'" + versioned.group(0) + "'", sw_text)
        shared_style = re.search(r'static/style\.css\?v=\d+', profile_html)
        self.assertIsNotNone(shared_style)
        self.assertIn(shared_style.group(0), pub_html)


if __name__ == '__main__':
    unittest.main()
