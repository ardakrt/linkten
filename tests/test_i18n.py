import json
import os
import re
import secrets
import time
import unittest

os.environ.setdefault('SESSION_SECRET', 'test-secret-key-32-bytes-minimum!')
if not os.environ.get('DATA_DIR'):
    import atexit, shutil, tempfile
    _test_data_dir = tempfile.mkdtemp(prefix='linkten-test-')
    os.environ['DATA_DIR'] = _test_data_dir
    atexit.register(shutil.rmtree, _test_data_dir, ignore_errors=True)
os.environ.setdefault('AKIS_SKIP_WORKERS', '1')
import linkten.accounts as accounts_mod
import linkten.app as main_app
import linkten.i18n as i18n
import linkten.mailer as mailer
import linkten.profile_view as profile_view


def _extract_i18n_payload(html_text: str) -> dict:
    match = re.search(
        r'<script[^>]*id="linktenI18nData"[^>]*>(.*?)</script>',
        html_text,
        re.DOTALL,
    )
    assert match is not None, 'linktenI18nData script tag missing'
    return json.loads(match.group(1))


class I18nEngineTests(unittest.TestCase):
    def test_supported_languages_and_normalization(self):
        langs = i18n.supported_languages()
        codes = [item['code'] for item in langs]
        for expected in ('tr', 'en', 'de', 'es', 'fr', 'pt'):
            self.assertIn(expected, codes)
        self.assertEqual(codes[:2], ['tr', 'en'])
        self.assertEqual(i18n.supported_codes()[:2], ('tr', 'en'))
        self.assertEqual(accounts_mod.LANG_CHOICES, ('auto',) + i18n.supported_codes())
        for expected in ('auto', 'tr', 'en', 'de', 'es', 'fr', 'pt'):
            self.assertIn(expected, accounts_mod.LANG_CHOICES)

        self.assertEqual(i18n.normalize_lang('EN-us'), 'en')
        self.assertEqual(i18n.normalize_lang('tr_TR'), 'tr')
        self.assertEqual(i18n.normalize_lang('de-AT'), 'de')
        self.assertEqual(i18n.normalize_lang('pt-BR'), 'pt')
        self.assertIsNone(i18n.normalize_lang('auto'))
        self.assertIsNone(i18n.normalize_lang('xx'))

        self.assertEqual(i18n.normalize_lang_choice('en'), 'en')
        self.assertEqual(i18n.normalize_lang_choice('de'), 'de')
        self.assertEqual(i18n.normalize_lang_choice('auto'), 'auto')
        self.assertEqual(i18n.normalize_lang_choice('invalid'), 'auto')

    def test_resolve_lang_priority(self):
        self.assertEqual(
            i18n.resolve_lang(
                explicit='en',
                cookie_val='tr',
                user_pref='tr',
                accept_lang='tr-TR,tr;q=0.9',
            ),
            'en',
        )
        self.assertEqual(
            i18n.resolve_lang(
                explicit=None,
                cookie_val='en',
                user_pref='tr',
                accept_lang='tr-TR,tr;q=0.9',
            ),
            'en',
        )
        self.assertEqual(
            i18n.resolve_lang(
                explicit=None,
                cookie_val=None,
                user_pref='en',
                accept_lang='tr-TR,tr;q=0.9',
            ),
            'en',
        )
        self.assertEqual(
            i18n.resolve_lang(
                explicit=None,
                cookie_val=None,
                user_pref='auto',
                accept_lang='fr-FR;q=0.9, en-US;q=0.8, tr;q=0.5',
            ),
            'fr',
        )
        self.assertEqual(
            i18n.resolve_lang(
                explicit=None,
                cookie_val=None,
                user_pref='auto',
                accept_lang='ja-JP,de-DE',
            ),
            'de',
        )
        self.assertEqual(
            i18n.resolve_lang(
                explicit=None,
                cookie_val=None,
                user_pref='auto',
                accept_lang='ja-JP,ko-KR;q=0.8',
            ),
            'en',
        )
        self.assertEqual(
            i18n.resolve_lang(
                explicit=None,
                cookie_val=None,
                user_pref='auto',
                accept_lang=None,
            ),
            'tr',
        )
        # Bilingual English-first Accept-Language from Turkey prefers Turkish when no explicit choice is set.
        self.assertEqual(
            i18n.resolve_lang(
                accept_lang='en-US,en;q=0.9,tr;q=0.8',
                country='TR',
            ),
            'tr',
        )
        self.assertEqual(
            i18n.resolve_lang(
                accept_lang='en-US,tr;q=0.9,en;q=0.8',
                country='tr',
            ),
            'tr',
        )
        # Incognito / anti-fingerprinting reduced English-only Accept-Language from Turkey prefers Turkish.
        self.assertEqual(
            i18n.resolve_lang(
                accept_lang='en-US,en;q=0.9',
                country='TR',
            ),
            'tr',
        )
        self.assertEqual(
            i18n.resolve_lang(
                accept_lang='en-US',
                country='TR',
            ),
            'tr',
        )
        # Explicitly rejected Turkish (q=0) or English-only outside TR stays English.
        self.assertEqual(
            i18n.resolve_lang(
                accept_lang='en-US,en;q=0.9,tr;q=0',
                country='TR',
            ),
            'en',
        )
        self.assertEqual(
            i18n.resolve_lang(
                accept_lang='en-US,en;q=0.9',
                country='DE',
            ),
            'en',
        )
        # Non-English primary language, explicit override, or non-matching country stay respected.
        self.assertEqual(
            i18n.resolve_lang(
                accept_lang='de-DE,de;q=0.9,tr;q=0.8',
                country='TR',
            ),
            'de',
        )
        self.assertEqual(
            i18n.resolve_lang(
                cookie_val='en',
                accept_lang='en-US,en;q=0.9,tr;q=0.8',
                country='TR',
            ),
            'en',
        )
        self.assertEqual(
            i18n.resolve_lang(
                accept_lang='en-US,en;q=0.9,tr;q=0.8',
                country='US',
            ),
            'en',
        )
        self.assertEqual(
            i18n.resolve_lang(
                accept_lang='en-US,en;q=0.9,de;q=0.8',
                country='DE',
            ),
            'de',
        )
        self.assertEqual(
            i18n.resolve_lang(
                accept_lang=None,
                country='DE',
            ),
            'de',
        )

    def test_translate_backend_text_and_payload(self):
        self.assertEqual(
            i18n.translate_backend_text('İşlem bulunamadı.', lang='en'),
            'Task not found.',
        )
        self.assertEqual(
            i18n.translate_backend_text('Önce giriş yapın.', lang='en'),
            'Please sign in first.',
        )
        self.assertEqual(
            i18n.translate_backend_text('Önce giriş yapın.', lang='tr'),
            'Önce giriş yapın.',
        )
        self.assertIn(
            '42',
            i18n.translate_backend_text(
                'Yeni bir kod istemeden önce lütfen 42 saniye bekle.',
                lang='en',
            ),
        )
        self.assertNotIn(
            'saniye',
            i18n.translate_backend_text(
                'Yeni bir kod istemeden önce lütfen 42 saniye bekle.',
                lang='en',
            ),
        )

        payload = {
            'ok': False,
            'error': 'İşlem bulunamadı.',
            'job': {
                'preview_error': 'Altyazı dosyası bulunamadı veya işlem henüz tamamlanmadı.',
                'error': 'Geçersiz URL.',
            },
            'jobs': [
                {'error': 'İşlem bulunamadı.'},
            ],
            'sessions': [
                {'id': 's1', 'device': 'Önceki oturum'},
            ],
        }
        translated = i18n.translate_api_payload(payload, lang='en')
        self.assertEqual(translated['error'], 'Task not found.')
        self.assertEqual(translated['job']['error'], 'Invalid URL.')
        self.assertEqual(
            translated['job']['preview_error'],
            'Subtitle file not found or task has not finished yet.',
        )
        self.assertEqual(translated['jobs'][0]['error'], 'Task not found.')
        self.assertNotEqual(translated['sessions'][0]['device'], 'Önceki oturum')


class I18nHttpAndTemplatesTests(unittest.TestCase):
    def setUp(self):
        self.client = main_app.app.test_client()
        self.guest = main_app.app.test_client()
        self.email = f'i18n-{secrets.token_hex(4)}@example.com'
        self.password = 'correct-horse-battery'
        self.member = main_app.accounts.create(self.email, self.password, approved=True)
        self.token = main_app.accounts.login(self.email, self.password, False, 'test')
        self.client.set_cookie('video_auth', self.token, path='/indir')

    def tearDown(self):
        if main_app.accounts.exists(self.member):
            main_app.accounts.manage(self.member, 'delete')
        with main_app.accounts.db() as db:
            db.execute('DELETE FROM email_codes WHERE email=?', (self.email,))

    def test_guest_language_endpoint_sets_and_clears_cookie(self):
        res = self.guest.post('/indir/api/language', json={'lang': 'en'})
        self.assertEqual(res.status_code, 200)
        data = res.get_json()
        self.assertTrue(data['ok'])
        self.assertEqual(data['lang'], 'en')
        self.assertEqual(data['preference'], 'en')
        self.assertEqual(data['lang_preference'], 'en')
        set_cookie = '\n'.join(res.headers.getlist('Set-Cookie'))
        self.assertIn('linkten_lang=en', set_cookie)

        res_auto = self.guest.post('/indir/api/language', json={'lang': 'auto'})
        self.assertEqual(res_auto.status_code, 200)
        clear_cookie = '\n'.join(res_auto.headers.getlist('Set-Cookie'))
        self.assertIn('linkten_lang=;', clear_cookie)

        res_bad = self.guest.post('/indir/api/language', json={'lang': 'xx'})
        self.assertEqual(res_bad.status_code, 400)
        self.assertTrue(res_bad.get_json().get('error'))

    def test_member_language_preference_persists_in_session_and_profile(self):
        res = self.client.post('/indir/api/language', json={'lang': 'en'})
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.get_json()['lang'], 'en')

        sess = self.client.get('/indir/api/session')
        self.assertEqual(sess.status_code, 200)
        sdata = sess.get_json()
        self.assertTrue(sdata['authenticated'])
        self.assertEqual(sdata['lang'], 'en')
        self.assertEqual(sdata['lang_preference'], 'en')
        self.assertIn('supported_languages', sdata)
        self.assertEqual(sdata['preferences']['lang'], 'en')

        prof_res = self.client.post(
            '/indir/api/profile',
            json={'action': 'preferences', 'lang': 'tr'},
        )
        self.assertEqual(prof_res.status_code, 200)
        self.assertEqual(prof_res.get_json()['profile']['preferences']['lang'], 'tr')

        for locale in ('de', 'es', 'fr', 'pt'):
            loc_res = self.client.post(
                '/indir/api/profile',
                json={'action': 'preferences', 'lang': locale},
            )
            self.assertEqual(loc_res.status_code, 200)
            self.assertEqual(loc_res.get_json()['profile']['preferences']['lang'], locale)
            lang_res = self.client.post('/indir/api/language', json={'lang': locale})
            self.assertEqual(lang_res.status_code, 200)
            self.assertEqual(lang_res.get_json()['lang'], locale)
            self.assertEqual(lang_res.get_json()['lang_preference'], locale)

        with self.assertRaises(ValueError):
            main_app.accounts.update_preferences(self.member, {'lang': 'xx'})

    def test_ssr_pages_render_tr_and_en_html(self):
        tr_home = self.guest.get('/indir/')
        self.assertEqual(tr_home.status_code, 200)
        tr_html = tr_home.get_data(as_text=True)
        self.assertIn('<html lang="tr"', tr_html)
        self.assertIn('property="og:locale" content="tr_TR"', tr_html)
        self.assertIn('Bağlantıyı yapıştır', tr_html)
        self.assertNotIn('class="lang-switch"', tr_html)
        self.assertIn('data-lang-select', tr_html)
        tr_payload = _extract_i18n_payload(tr_html)
        self.assertEqual(tr_payload['lang'], 'tr')

        tr_for_english_browser = self.guest.get('/indir/', headers={'Accept-Language': 'en-US,en;q=0.9'})
        self.assertEqual(_extract_i18n_payload(tr_for_english_browser.get_data(as_text=True))['lang'], 'tr')

        en_home = self.guest.get('/en/', headers={'Accept-Language': 'tr-TR'})
        self.assertEqual(en_home.status_code, 200)
        en_html = en_home.get_data(as_text=True)
        self.assertIn('<html lang="en"', en_html)
        self.assertIn('property="og:locale" content="en_US"', en_html)
        self.assertIn('Drop the link.', en_html)
        self.assertIn('Get your file.', en_html)
        self.assertIn('>Refresh<', en_html)
        self.assertNotIn('class="lang-switch"', en_html)
        self.assertIn('data-lang-select', en_html)
        self.assertIn('static/i18n.js?v=', en_html)
        en_payload = _extract_i18n_payload(en_html)
        self.assertEqual(en_payload['lang'], 'en')
        self.assertNotIn('literals', en_payload)
        self.assertNotIn('ui', en_payload)

        tr_bilingual_home = self.guest.get(
            '/indir/',
            headers={
                'Accept-Language': 'en-US,en;q=0.9,tr;q=0.8',
                'CF-IPCountry': 'TR',
            },
        )
        self.assertEqual(tr_bilingual_home.status_code, 200)
        tr_bi_html = tr_bilingual_home.get_data(as_text=True)
        self.assertIn('<html lang="tr"', tr_bi_html)
        self.assertEqual(_extract_i18n_payload(tr_bi_html)['lang'], 'tr')

        tr_incog_home = self.guest.get(
            '/indir/',
            headers={
                'Accept-Language': 'en-US',
                'CF-IPCountry': 'TR',
            },
        )
        self.assertEqual(tr_incog_home.status_code, 200)
        tr_incog_html = tr_incog_home.get_data(as_text=True)
        self.assertIn('<html lang="tr"', tr_incog_html)
        self.assertEqual(_extract_i18n_payload(tr_incog_html)['lang'], 'tr')

        res_auto_bi = self.guest.post(
            '/indir/api/language',
            json={'lang': 'auto'},
            headers={
                'Accept-Language': 'en-US,en;q=0.9,tr;q=0.8',
                'CF-IPCountry': 'TR',
            },
        )
        self.assertEqual(res_auto_bi.status_code, 200)
        self.assertEqual(res_auto_bi.get_json()['lang'], 'tr')

        for path, expected in (
            ('/indir/ayarlar?lang=en', 'Language'),
            ('/indir/gecmis?lang=en', 'Download history'),
            ('/indir/profil?lang=en', 'Profile'),
        ):
            resp = self.client.get(path)
            self.assertEqual(resp.status_code, 200)
            body = resp.get_data(as_text=True)
            self.assertIn('<html lang="en"', body)
            self.assertIn(expected, body)
            self.assertNotIn('class="lang-switch"', body)
            self.assertIn('data-lang-select', body)

    def test_api_json_errors_translate_when_en_requested(self):
        res_en = self.guest.get(
            '/indir/api/profile',
            headers={'Accept-Language': 'en-US,en;q=0.9'},
        )
        self.assertEqual(res_en.status_code, 401)
        self.assertEqual(
            res_en.get_json()['error'],
            'This section is for members only. Sign up for free to unlock all features.',
        )

        res_tr = self.guest.get('/indir/api/profile')
        self.assertEqual(res_tr.status_code, 401)
        self.assertEqual(
            res_tr.get_json()['error'],
            'Bu bölüm üyelere özel. Ücretsiz kayıt olup tüm özellikleri açabilirsin.',
        )

        self.client.set_cookie('linkten_lang', 'en', path='/')
        missing_job_id = '0' * 32
        res_404 = self.client.get(f'/indir/api/jobs/{missing_job_id}')
        self.assertEqual(res_404.status_code, 404)
        self.assertEqual(
            res_404.get_json().get('error'),
            'Task not found or expired. Send the link again.',
        )

    def test_legal_pages_tr_and_en(self):
        for path, tr_needle, en_needle in (
            ('/indir/gizlilik', 'Gizlilik Politikası', 'Privacy Policy'),
            ('/indir/kullanim-sartlari', 'Kullanım Şartları', 'Terms of Service'),
        ):
            r_tr = self.guest.get(path)
            self.assertEqual(r_tr.status_code, 200)
            b_tr = r_tr.get_data(as_text=True)
            self.assertIn('<html lang="tr"', b_tr)
            self.assertIn(tr_needle, b_tr)
            self.assertNotIn('class="lang-switch"', b_tr)
            self.assertIn('data-lang-select', b_tr)

            r_en = self.guest.get(path, headers={'Accept-Language': 'en-US'})
            self.assertEqual(r_en.status_code, 200)
            b_en = r_en.get_data(as_text=True)
            self.assertIn('<html lang="en"', b_en)
            self.assertIn(en_needle, b_en)
            self.assertNotIn('class="lang-switch"', b_en)
            self.assertIn('data-lang-select', b_en)
            self.assertRegex(b_en, r'static/i18n\.js\?v=\d+')

    def test_public_profile_and_not_found_localized(self):
        sample_profile = {
            'username': 'linktentest',
            'display_name': 'Linkten Test',
            'bio': 'Creator',
            'avatar_version': 0,
            'created_at': int(time.time()),
            'stats': {
                'total_downloads': 5,
                'video_downloads': 3,
                'audio_downloads': 2,
                'total_bytes': 12 * 1024 * 1024,
            },
        }
        html_tr = profile_view.render_public_profile(sample_profile, is_public=True, lang='tr')
        self.assertIn('<html lang="tr"', html_tr)
        self.assertIn('Toplam İndirme', html_tr)
        self.assertNotIn('class="lang-switch"', html_tr)
        self.assertIn('data-lang-select', html_tr)

        html_en = profile_view.render_public_profile(sample_profile, is_public=True, lang='en')
        self.assertIn('<html lang="en"', html_en)
        self.assertIn('Total Downloads', html_en)
        self.assertIn('Member since', html_en)
        self.assertNotIn('class="lang-switch"', html_en)
        self.assertIn('data-lang-select', html_en)

        nf_tr = profile_view.render_not_found(lang='tr')
        nf_en = profile_view.render_not_found(lang='en')
        self.assertIn('<html lang="tr"', nf_tr)
        self.assertIn('Ana sayfaya dön', nf_tr)
        self.assertIn('<html lang="en"', nf_en)
        self.assertIn('Back to home', nf_en)

    def test_mailer_templates_tr_and_en(self):
        html_tr = mailer.email_html_template('123456', 'register', lang='tr')
        html_en = mailer.email_html_template('123456', 'register', lang='en')
        self.assertIn('<html lang="tr"', html_tr)
        self.assertIn('Doğrulama kodu', html_tr)
        self.assertIn('<html lang="en"', html_en)
        self.assertIn('verification code', html_en.lower())
        self.assertIn('123456', html_en)

        sub_html_en = mailer.subscription_email_template(
            'activated', display_name='Ada', period_end=time.time() + 86400, lang='en'
        )
        self.assertIn('<html lang="en"', sub_html_en)
        self.assertIn('Linkten+', sub_html_en)
        self.assertIn('Ada', sub_html_en)

        ban_html_en = mailer.ban_email_template(
            reason='Abuse', banned_at=time.time(), ban_expires=0, unban=False, lang='en'
        )
        self.assertIn('<html lang="en"', ban_html_en)
        self.assertIn('banned', ban_html_en.lower())
        self.assertIn('Abuse', ban_html_en)

    def test_no_legacy_hash_keys_compact_ssr_and_client_bundles(self):
        from pathlib import Path
        root = Path(__file__).resolve().parent.parent
        tr_data = json.loads((root / 'static' / 'locales' / 'tr.json').read_text(encoding='utf-8'))
        en_data = json.loads((root / 'static' / 'locales' / 'en.json').read_text(encoding='utf-8'))
        self.assertNotIn('literals', tr_data)
        self.assertNotIn('literals', en_data)
        self.assertEqual(set(tr_data.get('ui', {})), set(en_data.get('ui', {})))
        for name, data in (('tr.json', tr_data), ('en.json', en_data)):
            legacy = [k for k in data.get('ui', {}) if k.startswith('h_')]
            self.assertEqual(legacy, [], f'Legacy hash keys found in {name}: {legacy[:5]}')
        for code in ('de', 'es', 'fr', 'pt'):
            loc = json.loads((root / 'static' / 'locales' / f'{code}.json').read_text(encoding='utf-8'))
            self.assertNotIn('literals', loc)
            self.assertEqual(set(loc.get('ui', {})), set(tr_data['ui']), f'{code}.json ui mismatch')
            self.assertEqual(set(loc.get('backend_exact', {})), set(en_data['backend_exact']), f'{code}.json backend_exact mismatch')
            self.assertEqual(set(loc.get('mailer', {})), set(en_data['mailer']), f'{code}.json mailer mismatch')
            self.assertEqual(set(loc.get('legal', {})), set(en_data['legal']), f'{code}.json legal mismatch')
        for hp in [*(root / 'static').glob('*.html'), root / 'admin_assets' / 'admin.html']:
            txt = hp.read_text(encoding='utf-8')
            self.assertIsNone(re.search(r'data-i18n(?:-[a-z-]+)?="h_', txt), hp.name)
            for m in re.finditer(r'data-i18n(?:-[a-z-]+)?="([^"]+)"', txt):
                self.assertIn(m.group(1), tr_data['ui'], f'{hp.name} missing key {m.group(1)}')
        for jp in [*(root / 'static').glob('*.js'), root / 'admin_assets' / 'admin.js']:
            if jp.name == 'i18n.js':
                continue
            self.assertNotIn('window.__lt', jp.read_text(encoding='utf-8'), jp.name)

        tr_home = self.guest.get('/indir/')
        tr_html = tr_home.get_data(as_text=True)
        self.assertNotIn('i18n-bundles.js', tr_html)
        raw_match = re.search(r'<script[^>]*id="linktenI18nData"[^>]*>(.*?)</script>', tr_html, re.DOTALL)
        self.assertIsNotNone(raw_match)
        self.assertLess(len(raw_match.group(1)), 1000)
        tr_payload = json.loads(raw_match.group(1))
        self.assertIn('en', tr_payload.get('client_versions', {}))

        en_html = self.guest.get('/en/', headers={'Accept-Language': 'tr-TR'}).get_data(as_text=True)
        self.assertIn('data-i18n="auth.or">or<', en_html)
        self.assertNotIn('>veya<', en_html)
        self.assertLess(tr_html.index('id="linktenI18nData"'), tr_html.index('i18n.js'))
        self.assertLess(en_html.index('id="linktenI18nData"'), en_html.index('i18n.js'))

        res_lang = self.guest.post('/indir/api/language', json={'lang': 'en'})
        set_cookie = '\n'.join(res_lang.headers.getlist('Set-Cookie'))
        self.assertIn('SameSite=Lax', set_cookie)

        # Verify localized admin page renders in English when admin requests lang=en
        main_app.accounts.manage(self.member, 'grant_admin')
        adm_en = self.client.get('/indir/admin?lang=en')
        self.assertEqual(adm_en.status_code, 200)
        adm_body = adm_en.get_data(as_text=True)
        self.assertIn('<html lang="en"', adm_body)
        self.assertIn('Linkten Control Center', adm_body)
        self.assertNotIn('class="lang-switch"', adm_body)
        self.assertIn('data-lang-select', adm_body)
        self.assertLess(adm_body.index('id="linktenI18nData"'), adm_body.index('i18n.js'))


if __name__ == '__main__':
    unittest.main()
