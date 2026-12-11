"""Unit and integration tests for Linkten Site Maintenance Mode (HTTP 503, Admin toggle, CLI)."""
import atexit
import io
import json
import os
from pathlib import Path
import secrets
import shutil
import sys
import tempfile
import unittest
from unittest.mock import patch

os.environ.setdefault('SESSION_SECRET', 'test-maintenance-mode-secret-32bytes!')
if not os.environ.get('DATA_DIR'):
    _test_data_dir = tempfile.mkdtemp(prefix='linkten-maint-')
    os.environ['DATA_DIR'] = _test_data_dir
    atexit.register(shutil.rmtree, _test_data_dir, ignore_errors=True)
os.environ['AKIS_SKIP_WORKERS'] = '1'

import linkten.app as main_app
import linkten.maintenance as maintenance_mod
import linkten.manage as manage_cli


class MaintenanceModeTests(unittest.TestCase):
    def setUp(self):
        maintenance_mod.state_path(main_app.DATA).unlink(missing_ok=True)
        with maintenance_mod._CACHE_LOCK:
            maintenance_mod._CACHE.clear()
        os.environ.pop('AKIS_MAINTENANCE_MODE', None)
        os.environ.pop('AKIS_MAINTENANCE_MESSAGE', None)
        os.environ.pop('AKIS_MAINTENANCE_ETA', None)

    def tearDown(self):
        maintenance_mod.state_path(main_app.DATA).unlink(missing_ok=True)
        with maintenance_mod._CACHE_LOCK:
            maintenance_mod._CACHE.clear()
        os.environ.pop('AKIS_MAINTENANCE_MODE', None)
        os.environ.pop('AKIS_MAINTENANCE_MESSAGE', None)
        os.environ.pop('AKIS_MAINTENANCE_ETA', None)

    def _create_member(self, prefix, *, is_admin=False):
        email = f'{prefix}-{secrets.token_hex(4)}@example.com'
        mid = main_app.accounts.create(email, 'StrongPass!1234', approved=True)
        if is_admin:
            main_app.accounts.manage(mid, 'grant_admin')
        tok = main_app.accounts.issue_session(mid, remember=False, ip='198.51.100.10')
        return mid, email, tok

    def _client_for(self, token):
        cli = main_app.app.test_client()
        cli.set_cookie(main_app.COOKIE, token, domain='localhost')
        return cli

    def test_state_store_sanitizes_clamps_and_falls_back_to_env(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            st0 = maintenance_mod.read_state(d)
            self.assertFalse(st0['enabled'])
            self.assertEqual(st0['source'], 'default')

            saved = maintenance_mod.write_state(
                d,
                enabled=True,
                message='Bakım\x00\x07\n  mesajı   ' + ('x' * 400),
                eta='05:00\tTSİ ' + ('y' * 100),
                retry_after=5,
                updated_by='admin@example.com',
            )
            self.assertTrue(saved['enabled'])
            self.assertEqual(saved['retry_after'], maintenance_mod.MIN_RETRY_AFTER)
            self.assertLessEqual(len(saved['message']), maintenance_mod.MAX_MESSAGE_LEN)
            self.assertLessEqual(len(saved['eta']), maintenance_mod.MAX_ETA_LEN)
            self.assertNotIn('\x00', saved['message'])
            self.assertNotIn('\n', saved['message'])

            reloaded = maintenance_mod.read_state(d)
            self.assertEqual(reloaded['enabled'], True)
            self.assertEqual(reloaded['message'], saved['message'])
            self.assertEqual(reloaded['eta'], saved['eta'])

            maintenance_mod.state_path(d).unlink()
            with patch.dict(os.environ, {'AKIS_MAINTENANCE_MODE': '1', 'AKIS_MAINTENANCE_ETA': '10 dk'}):
                env_st = maintenance_mod.read_state(d)
                self.assertTrue(env_st['enabled'])
                self.assertEqual(env_st['source'], 'env')
                self.assertEqual(env_st['eta'], '10 dk')

    def test_503_gate_blocks_guests_and_members_but_exempts_admin_health_and_stealth_404(self):
        _mid_u, _em_u, tok_u = self._create_member('maintuser', is_admin=False)
        _mid_a, _em_a, tok_a = self._create_member('maintadmin', is_admin=True)
        guest = main_app.app.test_client()
        member = self._client_for(tok_u)
        admin = self._client_for(tok_a)

        maintenance_mod.write_state(
            main_app.DATA,
            enabled=True,
            message='Sunucu güncelleniyor.',
            eta='05:15 TSİ',
            retry_after=420,
            updated_by='maintadmin@example.com',
        )

        # Guest HTML -> 503 with Retry-After, noindex, custom message & ETA
        r_home = guest.get('/indir/')
        self.assertEqual(r_home.status_code, 503)
        self.assertEqual(r_home.headers.get('Retry-After'), '420')
        self.assertEqual(r_home.headers.get('X-Robots-Tag'), 'noindex, nofollow')
        body = r_home.get_data(as_text=True)
        self.assertIn('HTTP 503', body)
        self.assertIn('Sunucu güncelleniyor.', body)
        self.assertIn('05:15 TSİ', body)

        # Localized English maintenance page
        r_en = guest.get('/indir/', headers={'Accept-Language': 'en-US,en;q=0.9'})
        self.assertEqual(r_en.status_code, 503)
        self.assertIn('Scheduled maintenance', r_en.get_data(as_text=True))

        # Guest & Member API -> 503 JSON
        for cli in (guest, member):
            r_api = cli.post(
                '/indir/api/inspect',
                json={'url': 'https://www.youtube.com/watch?v=HOfdboHvshg'},
                headers={'Origin': 'http://localhost'},
            )
            self.assertEqual(r_api.status_code, 503)
            self.assertEqual(r_api.headers.get('Retry-After'), '420')
            payload = r_api.get_json()
            self.assertTrue(payload.get('maintenance'))
            self.assertEqual(payload.get('eta'), '05:15 TSİ')

        # Regular member page -> 503
        self.assertEqual(member.get('/indir/gecmis').status_code, 503)

        # During maintenance mode, non-admins get uniform 503 on /admin and nonexistent paths (no stealth oracle!)
        self.assertEqual(guest.get('/indir/admin').status_code, 503)
        self.assertEqual(member.get('/indir/admin').status_code, 503)
        self.assertEqual(guest.get('/indir/api/admin/overview').status_code, 503)
        self.assertEqual(guest.get('/indir/does-not-exist-maint-check').status_code, 503)

        # Healthcheck /api/session stays 200 with maintenance flag
        r_sess = guest.get('/indir/api/session')
        self.assertEqual(r_sess.status_code, 200)
        sess_json = r_sess.get_json()
        self.assertTrue(sess_json.get('maintenance'))
        self.assertEqual(sess_json.get('maintenance_eta'), '05:15 TSİ')

        # Legal, offline, static, robots, and ?auth=1 admin re-entry stay 200
        self.assertEqual(guest.get('/indir/gizlilik').status_code, 200)
        self.assertEqual(guest.get('/indir/destek').status_code, 200)
        self.assertEqual(guest.get('/indir/offline').status_code, 200)
        self.assertEqual(guest.get('/indir/robots.txt').status_code, 200)
        self.assertEqual(guest.get('/indir/?auth=1').status_code, 200)

        # Authenticated admin bypasses maintenance completely
        self.assertEqual(admin.get('/indir/').status_code, 200)
        self.assertEqual(admin.get('/indir/admin').status_code, 200)
        ov = admin.get('/indir/api/admin/overview')
        self.assertEqual(ov.status_code, 200)
        self.assertTrue((ov.get_json().get('maintenance') or {}).get('enabled'))

    def test_admin_api_toggle_and_cli_under_cp1252(self):
        _mid_a, _em_a, tok_a = self._create_member('admintog', is_admin=True)
        admin = self._client_for(tok_a)
        guest = main_app.app.test_client()

        # Enable via Admin API
        r_on = admin.post(
            '/indir/api/admin/maintenance',
            json={'action': 'set_maintenance_mode', 'enabled': True, 'message': 'Planlı bakım', 'eta': '10 dk'},
            headers={'Origin': 'http://localhost'},
        )
        self.assertEqual(r_on.status_code, 200)
        self.assertTrue(r_on.get_json()['maintenance']['enabled'])
        self.assertEqual(guest.get('/indir/').status_code, 503)

        # Disable via Admin API
        r_off = admin.post(
            '/indir/api/admin/maintenance',
            json={'action': 'set_maintenance_mode', 'enabled': False},
            headers={'Origin': 'http://localhost'},
        )
        self.assertEqual(r_off.status_code, 200)
        self.assertFalse(r_off.get_json()['maintenance']['enabled'])
        self.assertEqual(guest.get('/indir/').status_code, 200)

        # CLI under strict cp1252 stdout
        with tempfile.TemporaryDirectory() as tmp:
            out_buf = io.BytesIO()
            fake_out = io.TextIOWrapper(out_buf, encoding='cp1252', errors='strict')
            with patch.object(sys, 'stdout', fake_out):
                rc1 = manage_cli.main(['--data-dir', tmp, 'maintenance', 'on', '--message', 'Kısa bakım', '--eta', '5 dk'])
                rc2 = manage_cli.main(['--data-dir', tmp, '--json', 'maintenance', 'status'])
                rc3 = manage_cli.main(['--data-dir', tmp, 'maintenance', 'off'])
                fake_out.flush()
            self.assertEqual((rc1, rc2, rc3), (0, 0, 0))
            self.assertFalse(maintenance_mod.read_state(tmp)['enabled'])


if __name__ == '__main__':
    unittest.main()
