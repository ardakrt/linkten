"""Regression tests for Oracle/AWS hardening, WARP gating, logging, and sync."""
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

os.environ.setdefault('SESSION_SECRET', 'test-secret-key-32-bytes-minimum!')
if not os.environ.get('DATA_DIR'):
    import atexit, shutil
    _test_data_dir = tempfile.mkdtemp(prefix='linkten-test-')
    os.environ['DATA_DIR'] = _test_data_dir
    atexit.register(shutil.rmtree, _test_data_dir, ignore_errors=True)
os.environ.setdefault('AKIS_SKIP_WORKERS', '1')

from linkten.download_errors import DownloadError
from linkten.process_runner import register_process_runner
from linkten.remote_client import RemoteWorkerClient, RemoteWorkerUnavailable
import linkten.remote_worker as remote_worker


class HardeningRegressionTests(unittest.TestCase):
    def test_warp_rotation_skipped_on_copyright_or_private_content(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            ctx = MagicMock()
            ctx.YTDLP = '/bin/false'
            ctx.DENO = '/bin/false'
            ctx.FFMPEG = '/usr/bin'
            ctx.MAX_BYTES = 1000
            ctx.MEMBER_MAX_DURATION = 2700
            ctx.YOUTUBE_COOKIES = root / 'none.txt'
            ctx.YOUTUBE_PROXY = 'socks5://127.0.0.1:40000'
            ctx.YTDLP_WORKER_PYTHON = ''
            ctx.DOWNLOAD_RATE = '64M'
            ctx.WARP_CLI = '/bin/false'
            ctx.EXTRACTOR_POOL_SIZE = 1
            ctx.TransientError = type('TransientError', (Exception,), {'__init__': lambda s, m, c='x': Exception.__init__(s, m)})
            ctx.Cancelled = type('Cancelled', (Exception,), {})
            ctx.jobs = {'a' * 32: {'id': 'a' * 32, 'timings': {}}}
            ctx.lock = MagicMock()
            ctx.lock.__enter__ = lambda s: None
            ctx.lock.__exit__ = lambda s, *a: None
            ctx.app.logger = MagicMock()
            register_process_runner(ctx)

            log_path = root / 'process.log'
            log_path.write_text(
                '[youtube] XHNmyTu_a1g: Video unavailable. It was blocked due to the claimed content by Universal Pictures.\n'
                'ERROR: [youtube] XHNmyTu_a1g: Video unavailable. It was blocked due to the claimed content by Universal Pictures.\n',
                encoding='utf-8',
            )
            with patch.object(ctx, 'rotate_youtube_proxy', return_value=True) as rot:
                # Simulate non-zero exit without spawning real process
                with patch('subprocess.Popen') as popen:
                    proc = MagicMock()
                    proc.poll.return_value = 1
                    proc.returncode = 1
                    proc.stdout = io.BytesIO(b'')
                    popen.return_value = proc
                    with self.assertRaises(DownloadError):
                        ctx._exec_managed_process(['yt-dlp', '--', 'https://youtu.be/x'], root, 10, 'a' * 32, track_progress=True)
                rot.assert_not_called()

    def test_worker_logger_warning_suppresses_traceback(self):
        logger = remote_worker._WorkerLogger()
        buf = io.StringIO()
        with patch('sys.stdout', buf):
            try:
                raise DownloadError('blocked', 'platform_blocked')
            except DownloadError:
                logger.warning('Job %s failed: %s', '1' * 32, 'DownloadError')
        out = buf.getvalue()
        self.assertIn('[WARN] Job', out)
        self.assertNotIn('Traceback', out)

    def test_remote_client_retries_get_on_connection_refused(self):
        client = RemoteWorkerClient('http://127.0.0.1:18200', 'tok', MagicMock())
        calls = {'n': 0}

        def fake_conn(_timeout):
            calls['n'] += 1
            conn = MagicMock()
            conn.sock = MagicMock()
            if calls['n'] == 1:
                conn.request.side_effect = ConnectionRefusedError('refused')
            else:
                resp = MagicMock()
                resp.status = 200
                resp.will_close = False
                resp.read.return_value = b'{"ok": true}'
                conn.getresponse.return_value = resp
            return conn

        with patch.object(client, '_new_conn', side_effect=fake_conn), patch('time.sleep'):
            code, data = client._request_json('GET', '/health', timeout=2.0)
        self.assertEqual(code, 200)
        self.assertTrue(data['ok'])
        self.assertEqual(calls['n'], 2)

    def test_sync_worker_modules_exist(self):
        import importlib.util

        from pathlib import Path as _Path

        project_root = _Path(__file__).resolve().parents[1]
        spec = importlib.util.spec_from_file_location('sync_worker', project_root / 'ops' / 'sync_worker.py')
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        for name in mod.SHARED_MODULES:
            self.assertTrue(
                (project_root / 'linkten' / name).is_file() or (project_root / name).is_file(),
                f'Missing shared module: {name}',
            )
        import ast
        mod.ORACLE_PKG = project_root / 'linkten'
        mod.ORACLE_APP = project_root
        pkg_mods = {p.stem for p in (project_root / 'linkten').glob('*.py') if p.stem != '__init__'}
        shared_set = set(mod.SHARED_MODULES)
        for name in mod.SHARED_MODULES:
            tree = ast.parse(mod.flatten_for_worker(name).decode('utf-8'))
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        top = alias.name.split('.')[0]
                        if top in pkg_mods:
                            self.assertIn(f'{top}.py', shared_set, f'{name} imports {top}.py missing from SHARED_MODULES')
                elif isinstance(node, ast.ImportFrom) and node.module:
                    top = node.module.split('.')[0]
                    if top in pkg_mods:
                        self.assertIn(f'{top}.py', shared_set, f'{name} imports {top}.py missing from SHARED_MODULES')

    def test_valid_write_url_rejects_curl_config_escape_and_whitespace(self):
        ctx = remote_worker.RemoteWorkerContext.__new__(remote_worker.RemoteWorkerContext)
        self.assertTrue(ctx._valid_write_url('https://objectstorage.eu-frankfurt-1.oraclecloud.com/p/abc/o/file.mp4'))
        for bad in (
            'https://example.com/a"b',
            'https://example.com/a\\',
            'https://example.com/a b',
            'https://example.com/a\nb',
        ):
            self.assertFalse(ctx._valid_write_url(bad), f'Expected rejection for {bad!r}')

    def test_spotify_safe_urlopen_blocks_private_targets_and_redirects(self):
        import urllib.error
        import urllib.request
        import linkten.spotify_media as spotify_media

        with self.assertRaises(urllib.error.URLError):
            spotify_media._safe_urlopen('http://127.0.0.1:8080/secret', timeout=1)
        with self.assertRaises(urllib.error.URLError):
            spotify_media._safe_urlopen('https://169.254.169.254/latest/meta-data/', timeout=1)

        handler = spotify_media._ValidatedRedirectHandler()
        req = urllib.request.Request('https://open.spotify.com/track/123')
        with self.assertRaises(urllib.error.URLError):
            handler.redirect_request(req, None, 302, 'Found', {}, 'http://169.254.169.254/latest/meta-data/')
        with self.assertRaises(urllib.error.URLError):
            handler.redirect_request(req, None, 302, 'Found', {}, 'http://example.com/downgrade')

    def test_totp_setup_blocks_overwrite_when_already_enabled_and_disable_is_atomic(self):
        import time
        import linkten.accounts as accounts
        import linkten.totp as totp

        with tempfile.TemporaryDirectory() as tmp:
            store = accounts.Accounts(Path(tmp) / 'accounts.db')
            mid = store.create('totp_guard@example.com', 'StrongPass123!', approved=True, ip='198.51.100.1')
            setup = store.begin_totp_setup(mid)
            original_secret = setup['secret']
            setup_time = time.time() - 60
            with patch('time.time', return_value=setup_time):
                store.confirm_totp_setup(mid, totp.totp_code(original_secret, for_time=setup_time))

            with self.assertRaises(ValueError):
                store.begin_totp_setup(mid)
            with self.assertRaises(ValueError):
                store.confirm_totp_setup(mid, '000000')
            with store.db(invalidate_cache=False) as db:
                row = db.execute('SELECT two_factor_enabled, totp_secret FROM members WHERE id=?', (mid,)).fetchone()
            self.assertEqual(int(row['two_factor_enabled']), 1)
            self.assertTrue(totp.is_encrypted_secret(row['totp_secret']))
            self.assertEqual(totp.decrypt_secret(row['totp_secret']), original_secret)

            with self.assertRaises(ValueError):
                store.disable_totp(mid, code='000000')
            with store.db(invalidate_cache=False) as db:
                row = db.execute('SELECT two_factor_enabled FROM members WHERE id=?', (mid,)).fetchone()
            self.assertEqual(int(row['two_factor_enabled']), 1)

            store.disable_totp(mid, code=totp.totp_code(original_secret))
            with store.db(invalidate_cache=False) as db:
                row = db.execute('SELECT two_factor_enabled, totp_secret FROM members WHERE id=?', (mid,)).fetchone()
            self.assertEqual(int(row['two_factor_enabled']), 0)
            self.assertEqual(row['totp_secret'], '')

    def test_2fa_verify_does_not_trust_ip_before_totp_completes(self):
        import time
        import linkten.app as main_app
        import linkten.totp as totp

        email = 'twofa_ip_order@example.com'
        known_ip = '198.51.100.10'
        new_ip = '203.0.113.77'
        mid = None
        try:
            with main_app.accounts.db() as db:
                db.execute('DELETE FROM members WHERE email=?', (email,))
                db.execute('DELETE FROM email_codes WHERE email=?', (email,))
            mid = main_app.accounts.create(email, 'StrongPass123!', approved=True, ip=known_ip)
            setup = main_app.accounts.begin_totp_setup(mid)
            secret = setup['secret']
            setup_time = time.time() - 60
            with patch('time.time', return_value=setup_time):
                main_app.accounts.confirm_totp_setup(mid, totp.totp_code(secret, for_time=setup_time))

            client = main_app.app.test_client()
            with patch('linkten.app.send_verification_email', return_value=(True, 'SENT')):
                res = client.post(
                    '/indir/api/login',
                    json={'email': email, 'password': 'StrongPass123!'},
                    headers={'X-Forwarded-For': new_ip},
                )
            self.assertEqual(res.status_code, 200)
            self.assertTrue(res.json.get('requires_2fa'))
            self.assertTrue(res.json.get('need_email'))
            self.assertTrue(res.json.get('need_totp'))
            challenge = res.json['challenge_token']

            with patch.object(main_app.accounts, 'verify_email_code', return_value=True):
                step1 = client.post(
                    '/indir/api/auth/2fa/verify',
                    json={'challenge_token': challenge, 'code': '123456'},
                    headers={'X-Forwarded-For': new_ip},
                )
            self.assertEqual(step1.status_code, 200)
            self.assertFalse(step1.json.get('authenticated'))
            self.assertEqual(step1.json.get('step'), 'totp')
            # Critical assertion: new_ip must NOT be trusted before TOTP finishes.
            self.assertFalse(main_app.accounts.is_ip_trusted(mid, new_ip))

            step2 = client.post(
                '/indir/api/auth/2fa/verify',
                json={'challenge_token': step1.json['challenge_token'], 'code': totp.totp_code(secret)},
                headers={'X-Forwarded-For': new_ip},
            )
            self.assertEqual(step2.status_code, 200)
            self.assertTrue(step2.json.get('ok'))
            self.assertFalse(step2.json.get('requires_2fa', False))
            self.assertIn('video_auth=', step2.headers.get('Set-Cookie', ''))
            self.assertTrue(main_app.accounts.is_ip_trusted(mid, new_ip))
        finally:
            if mid:
                with main_app.accounts.db() as db:
                    db.execute('DELETE FROM trusted_ips WHERE member_id=?', (mid,))
                    db.execute('DELETE FROM membership_audit WHERE member_id=?', (mid,))
                    db.execute('DELETE FROM browser_sessions WHERE member_id=?', (mid,))
                    db.execute('DELETE FROM totp_recovery_codes WHERE member_id=?', (mid,))
                    db.execute('DELETE FROM members WHERE id=?', (mid,))
            with main_app.accounts.db() as db:
                db.execute('DELETE FROM email_codes WHERE email=?', (email,))

    def test_remote_worker_oci_upload_stdin_close_does_not_crash_communicate(self):
        import subprocess as real_sp
        import sys
        import linkten.remote_worker as rw

        with tempfile.TemporaryDirectory() as tmp:
            with patch.dict(os.environ, {'AKIS_WORKER_DATA_DIR': tmp, 'AKIS_ALLOW_LOOPBACK_WRITE_URL': '1'}):
                ctx = rw.RemoteWorkerContext()
                media_file = Path(tmp) / 'video.mp4'
                media_file.write_bytes(b'test-video-payload')
                job = {
                    'id': 'a' * 32,
                    'mode': 'video',
                    'title': 'Probe Test',
                    '_remote_write_url': 'http://127.0.0.1:9999/p/secret/n/ns/b/bucket/o/test.mp4',
                }
                captured_stdin = []
                orig_popen = real_sp.Popen

                def fake_popen(_cmd, **kwargs):
                    helper = (
                        'import sys; '
                        'data = sys.stdin.read(); '
                        'sys.stdout.write("200" if "127.0.0.1:9999" in data else "400")'
                    )
                    captured_stdin.append(_cmd)
                    return orig_popen([sys.executable, '-c', helper], **kwargs)

                with patch.object(rw.subprocess, 'Popen', side_effect=fake_popen):
                    ok = ctx.remote_upload_file(job, media_file)
                self.assertTrue(ok)
                self.assertTrue(job.get('_oci_uploaded'))
                self.assertFalse(media_file.exists())
                # Verify PAR URL was NOT passed in argv
                self.assertNotIn(job['_remote_write_url'], ' '.join(captured_stdin[0]))


if __name__ == '__main__':
    unittest.main()
