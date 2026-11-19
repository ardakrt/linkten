"""Repository-wide consistency checks for static assets, service worker shell, zip sync, and entrypoints."""

import importlib
import os
from pathlib import Path
import re
import subprocess
import sys
import unittest

from scripts.build_extension_zip import verify_zip

ROOT = Path(__file__).resolve().parents[2]


class RepoConsistencyTests(unittest.TestCase):
    def test_service_worker_shell_matches_html_asset_versions(self):
        static_dir = ROOT / 'static'
        sw_text = (static_dir / 'sw.js').read_text(encoding='utf-8')
        match = re.search(r"const SHELL=\[(.*?)\];", sw_text)
        self.assertIsNotNone(match)
        shell_urls = re.findall(r"'([^']+)'", match.group(1))
        self.assertIn('/indir/', shell_urls)

        sw_assets = {}
        for url in shell_urls:
            if url == '/indir/':
                continue
            self.assertTrue(url.startswith('/indir/static/'), url)
            rel = url.removeprefix('/indir/static/')
            path_part, _, query = rel.partition('?')
            self.assertTrue((static_dir / path_part).is_file(), f'Missing asset: {path_part}')
            sw_assets[path_part] = query

        html_refs = {}
        for html_name in ('index.html', 'history.html', 'settings.html'):
            text = (static_dir / html_name).read_text(encoding='utf-8')
            for asset, query in re.findall(r'static/([a-z0-9._-]+\.(?:js|css|svg))\?(v=[a-z0-9.-]+)', text):
                html_refs.setdefault(asset, set()).add(query)

        for asset, queries in html_refs.items():
            self.assertEqual(len(queries), 1, f'Inconsistent version query for {asset} across HTML: {queries}')
            self.assertIn(asset, sw_assets, f'{asset} referenced in HTML but missing from sw.js SHELL')
            self.assertEqual(sw_assets[asset], next(iter(queries)), f'sw.js mismatch for {asset}')

    def test_chrome_extension_zip_matches_source(self):
        self.assertEqual(verify_zip(), [])

    def test_shortcut_download_route_serves_signed_aea_template(self):
        os.environ.setdefault('SESSION_SECRET', 'test-only-secret-key-32-bytes-minimum')
        os.environ.setdefault('AKIS_SKIP_WORKERS', '1')
        app_mod = importlib.import_module('app')
        self.assertEqual(app_mod.ROOT.resolve(), ROOT.resolve())
        client = app_mod.app.test_client()
        response = client.get('/indir/static/ios/AKIS-v13.shortcut')
        try:
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.data[:4], b'AEA1')
        finally:
            response.close()

    def test_root_entrypoints_cli_smoke(self):
        proc = subprocess.run([sys.executable, 'manage.py', '--help'], cwd=ROOT, capture_output=True, text=True, timeout=15)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn('Akış üyelik yönetimi', proc.stdout)
