"""Regression tests for Linkten technical SEO: favicons, sitemap, /en/ routes, hreflang, robots, and landing pages."""
import json
import os
import re
import unittest
from pathlib import Path

os.environ.setdefault('SESSION_SECRET', 'test-secret-key-32-bytes-minimum!')
if not os.environ.get('DATA_DIR'):
    import atexit, shutil, tempfile
    _test_data_dir = tempfile.mkdtemp(prefix='linkten-seo-test-')
    os.environ['DATA_DIR'] = _test_data_dir
    atexit.register(shutil.rmtree, _test_data_dir, ignore_errors=True)
os.environ.setdefault('AKIS_SKIP_WORKERS', '1')

import linkten.app as main_app
import linkten.landing_pages as landing_pages
import linkten.seo as seo

GOOGLEBOT_HEADERS = {
    'User-Agent': 'Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)',
}


def _extract_jsonld(html_text: str) -> dict:
    match = re.search(
        r'<script type="application/ld\+json">(.*?)</script>',
        html_text,
        re.DOTALL,
    )
    assert match is not None, 'JSON-LD script block missing'
    return json.loads(match.group(1))


class SeoRegressionTests(unittest.TestCase):
    def setUp(self):
        self.client = main_app.app.test_client()

    def test_favicon_and_brand_assets_are_crawlable_and_cached(self):
        for path in (
            '/favicon.ico',
            '/indir/favicon.ico',
            '/indir/static/linkten.svg',
            '/indir/static/icon-192.png',
            '/indir/static/icon-512.png',
            '/indir/static/og-cover.jpg',
        ):
            with self.client.get(path, headers=GOOGLEBOT_HEADERS) as res:
                self.assertEqual(res.status_code, 200, path)
                self.assertNotIn('X-Robots-Tag', res.headers, f'{path} must not send X-Robots-Tag: noindex')
                self.assertIn('public', res.headers.get('Cache-Control', ''), path)

    def test_public_pages_declare_ico_png_and_svg_favicons(self):
        for path in ('/indir/', '/en/', '/instagram-video-indir', '/en/instagram-video-downloader', '/indir/destek', '/indir/gizlilik'):
            res = self.client.get(path, headers=GOOGLEBOT_HEADERS)
            self.assertEqual(res.status_code, 200, path)
            body = res.get_data(as_text=True)
            self.assertIn('<link rel="icon" href="/favicon.ico" sizes="48x48">', body, path)
            self.assertRegex(body, r'<link rel="icon" type="image/png" sizes="192x192" href="static/icon-192\.png\?v=\d+">', path)
            self.assertRegex(body, r'<link rel="icon" type="image/svg\+xml" href="static/linkten\.svg\?v=\d+">', path)

    def test_sitemap_uses_clean_tr_and_en_paths_with_zero_query_params(self):
        res = self.client.get('/sitemap.xml', headers=GOOGLEBOT_HEADERS)
        self.assertEqual(res.status_code, 200)
        xml = res.get_data(as_text=True)
        locs = re.findall(r'<loc>(.*?)</loc>', xml)
        self.assertEqual(len(landing_pages.landing_slugs()), 24)
        # 6 homes + (24 landing * 6 langs) + 16 guides + 3 legal = 169 clean URLs
        self.assertEqual(len(locs), 169)
        self.assertEqual(len(set(locs)), 169)
        self.assertNotIn('?lang=', xml)
        self.assertIn('https://linkten.app/', locs)
        self.assertIn('https://linkten.app/en/', locs)
        for tr_slug, en_slug in (
            ('threads-video-indir', 'threads-video-downloader'),
            ('bluesky-video-indir', 'bluesky-video-downloader'),
            ('twitch-klip-indir', 'twitch-clip-downloader'),
            ('vimeo-video-indir', 'vimeo-video-downloader'),
            ('iphone-video-indir', 'iphone-video-downloader'),
            ('youtube-altyazi-indir', 'youtube-subtitle-downloader'),
            ('youtube-video-kirpma', 'youtube-clip-downloader'),
            ('video-gif-yap', 'video-to-gif-maker'),
            ('chrome-video-indirme-eklentisi', 'chrome-video-downloader-extension'),
            ('video-whatsapp-cikartma-yap', 'video-to-whatsapp-sticker'),
            ('tiktok-fotograf-slayt-indir', 'tiktok-photo-slideshow-downloader'),
            ('reddit-sesli-video-indir', 'reddit-video-with-audio-downloader'),
            ('instagram-karusel-indir', 'instagram-carousel-downloader'),
            ('x-gif-indir', 'twitter-gif-downloader'),
        ):
            self.assertIn(f'https://linkten.app/{tr_slug}', locs)
            self.assertIn(f'https://linkten.app/en/{en_slug}', locs)
        for legal_slug in ('destek', 'gizlilik', 'kullanim-sartlari'):
            self.assertIn(f'https://linkten.app/{legal_slug}', locs)

    def test_homepage_seo_metadata_headings_shortcut_and_links(self):
        res_tr = self.client.get('/indir/', headers=GOOGLEBOT_HEADERS)
        self.assertEqual(res_tr.status_code, 200)
        self.assertEqual(res_tr.headers.get('X-Robots-Tag'), 'index, follow')
        html_tr = res_tr.get_data(as_text=True)
        self.assertIn('<meta name="robots" content="index, follow">', html_tr)
        self.assertIn('<link rel="canonical" href="https://linkten.app/">', html_tr)
        self.assertIn('hreflang="x-default" href="https://linkten.app/"', html_tr)
        self.assertIn('hreflang="tr" href="https://linkten.app/"', html_tr)
        self.assertIn('hreflang="en" href="https://linkten.app/en/"', html_tr)
        for code in ('de', 'es', 'fr', 'pt'):
            self.assertIn(f'hreflang="{code}" href="https://linkten.app/{code}/"', html_tr)
        self.assertIn('Video, Reels', html_tr)
        self.assertIn('YouTube, Instagram, TikTok', html_tr)
        h2s = [re.sub(r'<[^>]+>', '', m).strip() for m in re.findall(r'<h2\b[^>]*>.*?</h2>', html_tr, re.S)]
        self.assertTrue(h2s)
        self.assertNotIn('', h2s)
        self.assertNotIn('Linkten’e giriş yap', h2s)
        self.assertNotIn('Son indirmelerin', h2s)
        self.assertIn('class="seo-home-platforms"', html_tr)
        self.assertIn('class="seo-home-guides"', html_tr)
        self.assertIn('href="rehber/iphone-video-galeriye-kaydetme"', html_tr)
        self.assertIn('linkten.app/https://youtu.be/...', html_tr)
        for slug in landing_pages.landing_slugs():
            self.assertIn(f'href="{slug}"', html_tr)
        graph = _extract_jsonld(html_tr)['@graph']
        org = next(node for node in graph if node.get('@type') == 'Organization')
        self.assertIsInstance(org.get('logo'), dict)
        self.assertEqual(org['logo'].get('@type'), 'ImageObject')
        self.assertEqual(org['logo'].get('width'), 512)

    def test_en_routes_base_href_anchors_and_legacy_301_redirects(self):
        # /en redirects cleanly to /en/
        r_noslash = self.client.get('/en', headers=GOOGLEBOT_HEADERS)
        self.assertEqual(r_noslash.status_code, 301)
        self.assertEqual(r_noslash.headers['Location'], '/en/')

        # Legacy ?lang=en on root domain redirects 301 to clean /en/ paths
        r_root_en = self.client.get('/indir/?lang=en', base_url='https://linkten.app', headers=GOOGLEBOT_HEADERS)
        self.assertEqual(r_root_en.status_code, 301)
        self.assertEqual(r_root_en.headers['Location'], '/en/')

        r_lp_en = self.client.get('/instagram-video-indir?lang=en', base_url='https://linkten.app', headers=GOOGLEBOT_HEADERS)
        self.assertEqual(r_lp_en.status_code, 301)
        self.assertEqual(r_lp_en.headers['Location'], '/en/instagram-video-downloader')

        # Clean /en/ homepage renders English even when Accept-Language is tr-TR
        en_home = self.client.get(
            '/en/',
            base_url='https://linkten.app',
            headers={'Accept-Language': 'tr-TR,tr;q=0.9', 'CF-IPCountry': 'TR'},
        )
        self.assertEqual(en_home.status_code, 200)
        self.assertEqual(en_home.headers.get('X-Robots-Tag'), 'index, follow')
        en_html = en_home.get_data(as_text=True)
        self.assertIn('<html lang="en"', en_html)
        self.assertIn('<base href="/">', en_html)
        self.assertIn('href="/en/#main"', en_html)
        self.assertIn('<link rel="canonical" href="https://linkten.app/en/">', en_html)
        self.assertIn('hreflang="tr" href="https://linkten.app/"', en_html)
        self.assertIn('hreflang="en" href="https://linkten.app/en/"', en_html)
        self.assertIn('href="en/instagram-video-downloader"', en_html)
        self.assertIn('href="en/iphone-video-downloader"', en_html)
        self.assertIn('href="en/guides/save-videos-to-iphone-photos"', en_html)

        # Clean /en/<en_slug>/ trailing slash redirects 301 to ../<en_slug>
        r_en_slash = self.client.get('/en/instagram-video-downloader/', headers=GOOGLEBOT_HEADERS)
        self.assertEqual(r_en_slash.status_code, 301)
        self.assertEqual(r_en_slash.headers['Location'], '/en/instagram-video-downloader')

        # Unknown /en/ path returns clean 404 (blocked from prefix shortcut)
        r_en_404 = self.client.get('/en/does-not-exist-xyz', headers=GOOGLEBOT_HEADERS)
        self.assertEqual(r_en_404.status_code, 404)

    def test_lang_query_indexing_policy_for_home_landing_and_legal(self):
        self.client.set_cookie('linkten_lang', 'de')
        for path in ('/indir/', '/indir/youtube-video-indir'):
            with self.client.get(path, headers={'Accept-Language': 'fr-FR'}) as response:
                self.assertIn('lang="tr"', response.get_data(as_text=True).split('>', 2)[1])
                self.assertIn('class="footer-guides-link"', response.get_data(as_text=True))
        self.client.delete_cookie('linkten_lang')

        for path, canonical in (
            ('/indir/rehber/', '/rehber'),
            ('/indir/en/guides/', '/en/guides'),
        ):
            with self.client.get(path) as response:
                self.assertEqual(response.status_code, 301, path)
                self.assertEqual(response.headers['Location'], canonical, path)

        # Unindexed query variants remain localized on legal and noncanonical URLs.
        for path, lang in (
            ('/indir/destek?lang=es', 'es'),
            ('/indir/gizlilik?lang=pt', 'pt'),
            ('/indir/destek?lang=en', 'en'),
            ('/en/?lang=pt', 'en'),
        ):
            res = self.client.get(path, headers=GOOGLEBOT_HEADERS)
            self.assertEqual(res.status_code, 200, path)
            self.assertEqual(res.headers.get('X-Robots-Tag'), 'noindex, follow', path)
            body = res.get_data(as_text=True)
            self.assertIn(f'<html lang="{lang}"', body, path)
            self.assertIn('<meta name="robots" content="noindex, follow">', body, path)
            self.assertNotIn('hreflang=', body, path)

        for path, expected_loc in (
            ('/indir/?lang=pt', '/pt/'),
            ('/indir/?lang=fr', '/fr/'),
            ('/indir/?lang=es', '/es/'),
            ('/indir/?lang=de', '/de/'),
            ('/youtube-video-indir?lang=de', '/de/youtube-video-downloader'),
            ('/pinterest-indir?lang=pt', '/pt/' + landing_pages.slug_for_lang('pinterest-indir', 'pt')),
        ):
            res = self.client.get(path, base_url='https://linkten.app', headers=GOOGLEBOT_HEADERS)
            self.assertEqual(res.status_code, 301, path)
            self.assertEqual(res.headers['Location'], expected_loc, path)

        for path in ('/indir/destek', '/indir/gizlilik', '/indir/kullanim-sartlari'):
            res = self.client.get(path, headers=GOOGLEBOT_HEADERS)
            self.assertEqual(res.status_code, 200, path)
            self.assertEqual(res.headers.get('X-Robots-Tag'), 'index, follow', path)
            body = res.get_data(as_text=True)
            self.assertIn('<meta name="robots" content="index, follow">', body)
            self.assertNotIn('hreflang=', body)

    def test_all_19_tr_and_en_landing_pages_render_rich_copy_specs_shortcut_and_og_cards(self):
        og_dir = Path(__file__).resolve().parent.parent / 'static' / 'og'
        for slug in landing_pages.landing_slugs():
            en_slug = landing_pages.en_slug_for(slug)
            self.assertTrue(en_slug, f'Missing en_slug for {slug}')

            res_tr = self.client.get(f'/{slug}', headers=GOOGLEBOT_HEADERS)
            self.assertEqual(res_tr.status_code, 200, slug)
            self.assertEqual(res_tr.headers.get('X-Robots-Tag'), 'index, follow', slug)
            body_tr = res_tr.get_data(as_text=True)
            self.assertIn(f'<link rel="canonical" href="https://linkten.app/{slug}">', body_tr, slug)
            self.assertIn(f'hreflang="en" href="https://linkten.app/en/{en_slug}"', body_tr, slug)
            self.assertIn('class="seo-landing-guide"', body_tr, slug)
            self.assertIn('class="seo-shortcut-banner"', body_tr, slug)
            self.assertIn('class="seo-specs-grid"', body_tr, slug)
            self.assertNotIn('class="seo-home-platforms"', body_tr, slug)
            graph = _extract_jsonld(body_tr)['@graph']
            types = {node.get('@type') for node in graph}
            self.assertTrue({'WebApplication', 'BreadcrumbList', 'FAQPage', 'HowTo'}.issubset(types), slug)
            faq_node = next(n for n in graph if n.get('@type') == 'FAQPage')
            self.assertGreaterEqual(len(faq_node['mainEntity']), 5, f'{slug} should have >=5 TR FAQs')
            howto_node = next(n for n in graph if n.get('@type') == 'HowTo')
            self.assertEqual([s['position'] for s in howto_node['step']], [1, 2, 3], slug)

            res_en = self.client.get(f'/en/{en_slug}', base_url='https://linkten.app', headers=GOOGLEBOT_HEADERS)
            self.assertEqual(res_en.status_code, 200, en_slug)
            self.assertEqual(res_en.headers.get('X-Robots-Tag'), 'index, follow', en_slug)
            body_en = res_en.get_data(as_text=True)
            self.assertIn('<html lang="en"', body_en, en_slug)
            self.assertIn('<base href="/">', body_en, en_slug)
            self.assertIn(f'<link rel="canonical" href="https://linkten.app/en/{en_slug}">', body_en, en_slug)
            self.assertIn(f'hreflang="tr" href="https://linkten.app/{slug}"', body_en, en_slug)
            self.assertIn(f'href="/en/{en_slug}#main"', body_en, en_slug)
            self.assertIn('class="seo-shortcut-banner"', body_en, en_slug)
            self.assertIn('class="seo-specs-grid"', body_en, en_slug)
            graph_en = _extract_jsonld(body_en)['@graph']
            faq_en = next(n for n in graph_en if n.get('@type') == 'FAQPage')
            self.assertGreaterEqual(len(faq_en['mainEntity']), 5, f'{en_slug} should have >=5 EN FAQs')
            bc_en = next(n for n in graph_en if n.get('@type') == 'BreadcrumbList')
            self.assertEqual(bc_en['itemListElement'][0]['item'], 'https://linkten.app/en/')

            self.assertTrue((og_dir / f'p-{slug}-tr.jpg').is_file(), f'Missing OG card for {slug} tr')
            self.assertTrue((og_dir / f'p-{slug}-en.jpg').is_file(), f'Missing OG card for {slug} en')


    def test_pro_seo_six_langs_guides_llms_slim_and_deterministic(self):
        from linkten import guides
        # All 6 languages titles <= 60, descs <= 155, 19/19 tips
        for slug in landing_pages.landing_slugs():
            self.assertIn(slug, landing_pages._PLATFORM_TIPS)
            for lang in ('tr', 'en', 'de', 'es', 'fr', 'pt'):
                d = landing_pages.get_landing_copy(slug, lang)
                self.assertLessEqual(len(d['title']), 60, f'{slug}:{lang}')
                self.assertLessEqual(len(d['desc']), 155, f'{slug}:{lang}')

        # Deterministic TR language on canonical TR landing URL even for DE Accept-Language
        res_tr = self.client.get('/youtube-video-indir', headers={'Accept-Language': 'de-DE,de;q=0.9', 'CF-IPCountry': 'DE'})
        self.assertEqual(res_tr.status_code, 200)
        self.assertIn('<html lang="tr"', res_tr.get_data(as_text=True))
        self.assertIn('public', res_tr.headers.get('Cache-Control', ''))
        self.assertNotIn('Accept-Language', res_tr.headers.get('Vary', ''))

        # Subfolder routes (de/es/fr/pt) render localized HTML with slim i18n payload (<1KB)
        for code, sample_slug in (
            ('de', 'youtube-video-downloader'),
            ('es', 'descargar-videos-youtube'),
            ('fr', 'telecharger-video-youtube'),
            ('pt', 'baixar-video-youtube'),
        ):
            r_home = self.client.get(f'/{code}/', base_url='https://linkten.app', headers=GOOGLEBOT_HEADERS)
            self.assertEqual(r_home.status_code, 200, code)
            self.assertIn(f'<html lang="{code}"', r_home.get_data(as_text=True), code)
            r_lp = self.client.get(f'/{code}/{sample_slug}', base_url='https://linkten.app', headers=GOOGLEBOT_HEADERS)
            self.assertEqual(r_lp.status_code, 200, code)
            body = r_lp.get_data(as_text=True)
            self.assertIn(f'<link rel="canonical" href="https://linkten.app/{code}/{sample_slug}">', body)
            m = re.search(r'<script[^>]*id="linktenI18nData"[^>]*>(.*?)</script>', body, re.S)
            self.assertIsNotNone(m)
            self.assertLess(len(m.group(1)), 1200)

        # Guides hub + enriched comparison tables across 16 guide URLs
        for gpath in ('/rehber', '/en/guides', '/rehber/iphone-video-galeriye-kaydetme', '/en/guides/save-videos-to-iphone-photos'):
            rg = self.client.get(gpath, headers=GOOGLEBOT_HEADERS)
            self.assertEqual(rg.status_code, 200, gpath)
            self.assertEqual(rg.headers.get('X-Robots-Tag'), 'index, follow', gpath)
            self.assertIn('public', rg.headers.get('Cache-Control', ''), gpath)
            if gpath not in ('/rehber', '/en/guides'):
                g_body = rg.get_data(as_text=True)
                self.assertIn('class="legal-table"', g_body, gpath)
                g_graph = _extract_jsonld(g_body)['@graph']
                g_faq = next(n for n in g_graph if n.get('@type') == 'FAQPage')
                self.assertGreaterEqual(len(g_faq['mainEntity']), 5, gpath)
        self.assertEqual(len(guides.all_guide_urls()), 16)

        # /llms.txt
        rl = self.client.get('/llms.txt', headers=GOOGLEBOT_HEADERS)
        self.assertEqual(rl.status_code, 200)
        self.assertIsNone(rl.headers.get('X-Robots-Tag'))
        self.assertIn('# Linkten (https://linkten.app)', rl.get_data(as_text=True))

        # Static versioned CSS gets immutable public cache
        rcss = self.client.get('/indir/static/style.css?v=1050810')
        self.assertEqual(rcss.status_code, 200)
        self.assertEqual(rcss.headers.get('Cache-Control'), 'public, max-age=31536000, immutable')

if __name__ == '__main__':
    unittest.main()
