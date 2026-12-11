import ipaddress
import ast
import importlib.util
import io
import json
import os
import re
import sys
import tarfile
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
DEPLOY = ROOT / 'deploy'
OPS = ROOT / 'ops'


def _load_module(name, path, *, extra_modules=None):
    spec = importlib.util.spec_from_file_location(name, str(path))
    module = importlib.util.module_from_spec(spec)
    saved = {}
    if extra_modules:
        for mod_name, mod_obj in extra_modules.items():
            saved[mod_name] = sys.modules.get(mod_name)
            sys.modules[mod_name] = mod_obj
    try:
        spec.loader.exec_module(module)
    finally:
        if extra_modules:
            for mod_name, old_obj in saved.items():
                if old_obj is None:
                    sys.modules.pop(mod_name, None)
                else:
                    sys.modules[mod_name] = old_obj
    return module


def _public_ipv4_literals(text):
    found = []
    for m in re.findall(r'\b(?:\d{1,3}\.){3}\d{1,3}\b', text):
        try:
            ip = ipaddress.IPv4Address(m)
        except ValueError:
            continue
        if ip.is_global:
            found.append(m)
    return found


def _nginx_braces_balanced(text):
    depth = 0
    for raw_line in text.splitlines():
        line = raw_line.split('#', 1)[0]
        for ch in line:
            if ch == '{':
                depth += 1
            elif ch == '}':
                depth -= 1
                if depth < 0:
                    return False
    return depth == 0


class DeployHardeningTests(unittest.TestCase):
    def test_owned_files_use_lf_and_balanced_nginx_braces(self):
        owned = [
            DEPLOY / 'video-downloader.conf',
            DEPLOY / 'video-domain.conf',
            DEPLOY / 'linkten-api-locations.conf',
            DEPLOY / '00-linkten-limits.conf',
            DEPLOY / 'install.sh',
            OPS / 'backup_akis.py',
            OPS / 'healthcheck_akis.py',
        ]
        for path in owned:
            raw = path.read_bytes()
            self.assertNotIn(b'\r\n', raw, f'{path.name} must use LF line endings')
            if path.suffix == '.conf':
                self.assertTrue(
                    _nginx_braces_balanced(raw.decode('utf-8')),
                    f'{path.name} has unbalanced braces',
                )

    def test_video_downloader_conf_is_clean_444_drop_without_proxy(self):
        conf = (DEPLOY / 'video-downloader.conf').read_text(encoding='utf-8')
        self.assertIn('return 444;', conf)
        self.assertIn('access_log off;', conf)
        self.assertIn('server_tokens off;', conf)
        self.assertNotIn('proxy_pass', conf)
        self.assertNotIn('127.0.0.1:8188', conf)
        self.assertEqual(_public_ipv4_literals(conf), [])

    def test_install_sh_installs_hardened_nginx_templates_and_validates(self):
        script = (DEPLOY / 'install.sh').read_text(encoding='utf-8')
        self.assertIn('00-linkten-limits.conf', script)
        self.assertIn('cloudflare-ips.conf', script)
        self.assertIn('linkten-api-locations.conf', script)
        self.assertIn('video-downloader.conf', script)
        self.assertIn('nginx -t', script)
        self.assertEqual(_public_ipv4_literals(script), [])

    def test_limits_conf_declares_cf_geo_and_rate_zones(self):
        limits = (DEPLOY / '00-linkten-limits.conf').read_text(encoding='utf-8')
        cf_ips = (DEPLOY / 'cloudflare-ips.conf').read_text(encoding='utf-8')

        self.assertIn('geo $realip_remote_addr $akis_cf_origin', limits)
        self.assertIn('default 0;', limits)
        self.assertIn('127.0.0.1/32 1;', limits)
        self.assertIn('::1/128 1;', limits)

        # Every official Cloudflare CIDR in cloudflare-ips.conf must be allowed in geo.
        cidrs = re.findall(r'set_real_ip_from\s+([^\s;]+);', cf_ips)
        self.assertGreaterEqual(len(cidrs), 20)
        for cidr in cidrs:
            self.assertIn(f'{cidr} 1;', limits, f'Missing Cloudflare CIDR {cidr} in 00-linkten-limits.conf')

        self.assertIn('limit_conn_zone $binary_remote_addr zone=akis_sse:10m;', limits)
        self.assertIn('limit_req_zone $binary_remote_addr zone=akis_auth:10m rate=15r/m;', limits)
        self.assertIn('limit_req_zone $binary_remote_addr zone=akis_api:10m rate=60r/m;', limits)
        self.assertIn('limit_req_zone $binary_remote_addr zone=akis_heavy:10m rate=20r/m;', limits)
        self.assertIn('limit_req_zone $binary_remote_addr zone=akis_share:10m rate=30r/m;', limits)
        self.assertIn('limit_req_status 429;', limits)

    def test_api_and_domain_locations_wire_all_limit_zones_cleanly(self):
        limits = (DEPLOY / '00-linkten-limits.conf').read_text(encoding='utf-8')
        api_loc = (DEPLOY / 'linkten-api-locations.conf').read_text(encoding='utf-8')
        domain = (DEPLOY / 'video-domain.conf').read_text(encoding='utf-8')

        declared_req = set(re.findall(r'limit_req_zone\s+\S+\s+zone=([a-z0-9_]+):', limits))
        declared_conn = set(re.findall(r'limit_conn_zone\s+\S+\s+zone=([a-z0-9_]+):', limits))
        used_req = set(re.findall(r'limit_req\s+zone=([a-z0-9_]+)\b', api_loc + '\n' + domain))
        used_conn = set(re.findall(r'limit_conn\s+([a-z0-9_]+)\b', api_loc + '\n' + domain))

        self.assertEqual(used_req, declared_req)
        self.assertEqual(used_conn, declared_conn)

        # Auth regex locations match login/register/support/auth/* on both root and /indir/
        auth_patterns = re.findall(r'location\s+~\s+"([^"]*login[^"]*)"', api_loc)
        self.assertEqual(len(auth_patterns), 2)
        for path in (
            '/api/login', '/api/register', '/api/support',
            '/api/auth/google', '/api/auth/2fa/verify', '/api/auth/send-code', '/api/auth/reset-password',
            '/indir/api/login', '/indir/api/register', '/indir/api/support', '/indir/api/auth/google',
        ):
            self.assertTrue(
                any(re.search(pat, path) for pat in auth_patterns),
                f'Expected auth rate-limit location to match {path}',
            )

        # Heavy regex + exact batch locations match music/search, queue/archive, and batch
        heavy_patterns = re.findall(r'location\s+~\s+"([^"]*music/search[^"]*)"', api_loc)
        self.assertEqual(len(heavy_patterns), 2)
        for path in ('/api/music/search', '/api/queue/archive', '/indir/api/music/search', '/indir/api/queue/archive'):
            self.assertTrue(any(re.search(pat, path) for pat in heavy_patterns), f'Missing heavy match for {path}')
        self.assertIn('location = /api/batch', api_loc)
        self.assertIn('location = /indir/api/batch', api_loc)
        self.assertIn('limit_req zone=akis_auth burst=15 nodelay;', api_loc)
        self.assertIn('limit_req zone=akis_heavy burst=15 nodelay;', api_loc)
        self.assertIn('limit_req zone=akis_api burst=60 nodelay;', api_loc)
        self.assertIn('limit_conn akis_sse 4;', api_loc)

        # Polling routes (batch / single-user / iOS Shortcut v16) must NOT hit tight auth or heavy regexes
        for polling_path in (
            '/api/session',
            '/api/jobs',
            '/api/jobs/0123456789abcdef0123456789abcdef',
            '/api/shortcut/jobs/0123456789abcdef0123456789abcdef',
            '/indir/api/shortcut/jobs/0123456789abcdef0123456789abcdef',
        ):
            self.assertFalse(any(re.search(pat, polling_path) for pat in auth_patterns))
            self.assertFalse(any(re.search(pat, polling_path) for pat in heavy_patterns))

        # Share rate limiting in video-domain.conf
        self.assertIn('location /s/ {', domain)
        self.assertIn('location /indir/s/ {', domain)
        self.assertIn('limit_req zone=akis_share burst=20 nodelay;', domain)
        self.assertIn('if ($akis_cf_origin = 0) { return 444; }', domain)

        # Consistent SameSite=Lax cookie flags + documented rationale
        self.assertIn('proxy_cookie_flags video_auth secure httponly samesite=lax;', api_loc)
        self.assertIn('proxy_cookie_flags video_auth secure httponly samesite=lax;', domain)
        self.assertIn('top-level', api_loc.lower())
        self.assertIn('top-level', domain.lower())

    def test_video_domain_conf_has_no_empty_server_name_directive(self):
        domain = (DEPLOY / 'video-domain.conf').read_text(encoding='utf-8')
        directives = re.findall(r'(?m)^\s*server_name\b([^;]*);', domain)
        self.assertGreaterEqual(len(directives), 2)
        for args in directives:
            self.assertTrue(args.strip(), f'Empty server_name; directive found in video-domain.conf: {directives!r}')
        self.assertIn('server_name legacy.example.com;', domain)

    def test_locale_files_contain_no_private_ardakaratas_domain(self):
        locale_files = sorted((ROOT / 'static' / 'locales').glob('*.json'))
        self.assertGreaterEqual(len(locale_files), 6)
        for path in locale_files:
            text = path.read_text(encoding='utf-8')
            self.assertNotIn(
                'ardakaratas',
                text.lower(),
                f'Private domain leaked in {path.relative_to(ROOT)}',
            )


class BackupHardeningTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.backup = _load_module('test_backup_akis_mod', OPS / 'backup_akis.py')

    def test_no_hardcoded_worker_ip_opc_ssh_or_static_tmp_path(self):
        src = (OPS / 'backup_akis.py').read_text(encoding='utf-8')
        self.assertEqual(_public_ipv4_literals(src), [])
        self.assertNotIn('akis-agent@', src)
        self.assertNotIn('/home/opc/.ssh/', src)
        self.assertNotIn('/tmp/akis-spotify-backup.sqlite3', src)
        self.assertIn("os.environ.get('AKIS_BACKUP_WORKER_SSH'", src)
        self.assertIn("DATA / 'avatars'", src)

    def test_remote_backup_snippet_parses_uses_private_tempdir_and_outputs_tar(self):
        tree = ast.parse(self.backup.REMOTE_BACKUP_PY)
        self.assertIsNotNone(tree)
        self.assertIn('TemporaryDirectory(prefix="akis-sp-bak-")', self.backup.REMOTE_BACKUP_PY)
        self.assertIn('0o700', self.backup.REMOTE_BACKUP_PY)
        self.assertIn('finally:', self.backup.REMOTE_BACKUP_PY)
        self.assertNotIn('/tmp/akis-spotify-backup.sqlite3', self.backup.REMOTE_BACKUP_PY)

        # Execute the remote snippet locally via streaming helper and verify valid gzipped tar
        with tempfile.TemporaryDirectory() as td:
            dest = Path(td) / 'worker.tar.gz'
            res = self.backup._stream_command_to_private_file(
                [sys.executable, '-'],
                self.backup.REMOTE_BACKUP_PY.encode('utf-8'),
                dest,
                max_bytes=1024 * 1024,
                timeout=15,
            )
            self.assertTrue(res['ok'], res)
            self.assertGreater(res['bytes'], 0)
            self.assertTrue(dest.is_file())
            with tarfile.open(dest, 'r:gz') as tf:
                names = tf.getnames()
                self.assertIn('aws-backup-manifest.json', names)
                manifest = json.loads(tf.extractfile('aws-backup-manifest.json').read().decode('utf-8'))
                self.assertIn('archived', manifest)
                self.assertIn('skipped_unreadable', manifest)

    def test_resolve_worker_ssh_prefers_root_ssh_and_skips_when_unset(self):
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop('AKIS_BACKUP_WORKER_SSH', None)
            os.environ.pop('AKIS_BACKUP_WORKER_SSH_KEY', None)
            os.environ.pop('AKIS_BACKUP_WORKER_KNOWN_HOSTS', None)
            target, key, kh = self.backup.resolve_worker_ssh_config()
            self.assertEqual(target, '')
            self.assertEqual(key.as_posix(), '/root/.ssh/akis-aws-worker-ed25519')
            self.assertEqual(kh.as_posix(), '/root/.ssh/known_hosts_akis_aws_worker')

            with tempfile.TemporaryDirectory() as td:
                skipped = self.backup.backup_remote_worker(Path(td) / 'aws')
                self.assertEqual(skipped, {'ok': True, 'skipped': True, 'reason': 'worker-ssh-unconfigured'})

        with mock.patch.dict(os.environ, {
            'AKIS_BACKUP_WORKER_SSH': 'worker@example.invalid',
            'AKIS_BACKUP_WORKER_SSH_KEY': '/custom/key',
            'AKIS_BACKUP_WORKER_KNOWN_HOSTS': '/custom/kh',
        }):
            target, key, kh = self.backup.resolve_worker_ssh_config()
            self.assertEqual(target, 'worker@example.invalid')
            self.assertEqual(key.as_posix(), '/custom/key')
            self.assertEqual(kh.as_posix(), '/custom/kh')

        with tempfile.TemporaryDirectory() as td:
            rejected = self.backup.backup_remote_worker(Path(td) / 'aws', worker_ssh='-oProxyCommand=id')
            self.assertFalse(rejected['ok'])
            self.assertEqual(rejected['error'], 'invalid-worker-ssh-target')

    def test_stream_command_enforces_byte_cap_and_timeout_and_cleans_partial(self):
        with tempfile.TemporaryDirectory() as td:
            over_dest = Path(td) / 'oversized.tar.gz'
            # Child emits 4096 bytes, exceeding max_bytes=1024
            res = self.backup._stream_command_to_private_file(
                [sys.executable, '-c', 'import sys; sys.stdout.buffer.write(b"x" * 4096)'],
                b'',
                over_dest,
                max_bytes=1024,
                timeout=10,
            )
            self.assertFalse(res['ok'])
            self.assertEqual(res['error'], 'output-exceeded-1024-bytes')
            self.assertFalse(over_dest.exists(), 'Oversized partial output must be unlinked')

            # Child fails with non-zero status and stderr
            fail_dest = Path(td) / 'failed.tar.gz'
            res_fail = self.backup._stream_command_to_private_file(
                [sys.executable, '-c', 'import sys; sys.stderr.write("ssh denied"); sys.exit(255)'],
                b'',
                fail_dest,
                max_bytes=4096,
                timeout=10,
            )
            self.assertFalse(res_fail['ok'])
            self.assertIn('ssh denied', res_fail['error'])
            self.assertFalse(fail_dest.exists())

            # Child hangs past timeout
            slow_dest = Path(td) / 'slow.tar.gz'
            res_timeout = self.backup._stream_command_to_private_file(
                [sys.executable, '-c', 'import time; time.sleep(5)'],
                b'',
                slow_dest,
                max_bytes=4096,
                timeout=0.3,
            )
            self.assertFalse(res_timeout['ok'])
            self.assertEqual(res_timeout['error'], 'TimeoutExpired')
            self.assertFalse(slow_dest.exists())

    def test_sensitive_files_created_with_explicit_os_open_modes(self):
        recorded = []
        real_open = os.open

        def spy_open(path, flags, mode=0o777, *args, **kwargs):
            recorded.append((Path(path).name, flags, mode))
            return real_open(path, flags, mode, *args, **kwargs)

        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / 'out'
            status_path = Path(td) / 'ops' / 'backup-status.json'
            secret_path = Path(td) / 'restic' / 'akis.password'
            with mock.patch.object(os, 'open', side_effect=spy_open):
                self.backup.write_private_file(secret_path, 'secret-token\n', mode=0o600, exclusive=True)
                with mock.patch.object(self.backup, 'OUT', out_dir), \
                     mock.patch.object(self.backup, 'STATUS', status_path):
                    self.backup.status('complete', '2026-12-05T00:00:00+00:00')

            self.assertTrue(secret_path.is_file())
            self.assertEqual(secret_path.read_text(encoding='utf-8'), 'secret-token\n')
            self.assertTrue(status_path.is_file())
            self.assertTrue((out_dir / 'run.json').is_file())

            # Verify exact os.open modes at creation time
            pw_calls = [c for c in recorded if c[0] == 'akis.password']
            run_calls = [c for c in recorded if c[0].startswith('.run.json.')]
            status_calls = [c for c in recorded if c[0].startswith('.backup-status.json.')]

            self.assertEqual(len(pw_calls), 1)
            self.assertEqual(pw_calls[0][2], 0o600)
            self.assertTrue(pw_calls[0][1] & os.O_EXCL)

            self.assertEqual(len(run_calls), 1)
            self.assertEqual(run_calls[0][2], 0o600)
            self.assertTrue(run_calls[0][1] & os.O_EXCL)

            self.assertEqual(len(status_calls), 1)
            self.assertEqual(status_calls[0][2], 0o640)
            self.assertTrue(status_calls[0][1] & os.O_EXCL)

    def test_main_wipes_staging_in_finally_even_when_restic_fails(self):
        with tempfile.TemporaryDirectory() as td:
            out_dir = Path(td) / 'out'
            stage_dir = out_dir / 'staging'
            pw_path = Path(td) / 'restic' / 'akis.password'
            status_path = Path(td) / 'ops' / 'backup-status.json'

            def fake_stage():
                (stage_dir / 'etc').mkdir(parents=True, exist_ok=True)
                (stage_dir / 'etc' / 'video-downloader.env').write_text('SECRET=plaintext', encoding='utf-8')
                (stage_dir / 'manifest.json').write_text('{}', encoding='utf-8')
                return {'sqlite_integrity': {}, 'aws_backup': {'ok': True, 'skipped': True}, 'retention': {}, 'scope': ''}

            fake_probe = mock.Mock(returncode=0, stdout=b'', stderr=b'')
            with mock.patch.object(self.backup, 'OUT', out_dir), \
                 mock.patch.object(self.backup, 'STAGE', stage_dir), \
                 mock.patch.object(self.backup, 'PASSWORD', pw_path), \
                 mock.patch.object(self.backup, 'STATUS', status_path), \
                 mock.patch.object(self.backup, 'stage', side_effect=fake_stage), \
                 mock.patch.object(self.backup.subprocess, 'run', return_value=fake_probe), \
                 mock.patch.object(self.backup, 'run', side_effect=RuntimeError('restic network error')):
                with self.assertRaises(RuntimeError):
                    self.backup.main()

            self.assertFalse(stage_dir.exists(), 'Plaintext staging directory MUST be wiped even on backup failure')
            self.assertTrue(pw_path.is_file())
            payload = json.loads(status_path.read_text(encoding='utf-8'))
            self.assertEqual(payload['state'], 'failed')
            self.assertFalse(payload['ok'])
            self.assertIn('restic network error', payload['error'])


class HealthcheckHardeningTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        stub_alerts = types.ModuleType('ops_alerts')
        stub_alerts.publish = lambda *a, **kw: {'checks': {}}
        cls.hc = _load_module(
            'test_healthcheck_akis_mod',
            OPS / 'healthcheck_akis.py',
            extra_modules={'ops_alerts': stub_alerts},
        )

    def test_no_hardcoded_origin_ip_and_env_configurable_target(self):
        src = (OPS / 'healthcheck_akis.py').read_text(encoding='utf-8')
        self.assertEqual(_public_ipv4_literals(src), [])
        self.assertNotIn("if key!='disk'", src)
        self.assertNotIn("if key != 'disk'", src)

        checks = {'disk': {'ok': False, 'detail': 'low disk'}}
        with mock.patch.dict(os.environ, {}, clear=False):
            os.environ.pop('AKIS_SSH_TARGET', None)
            with mock.patch.object(self.hc, 'SSH_TARGET', ''):
                text = self.hc.compose(checks, ['disk'])
        self.assertEqual(_public_ipv4_literals(text), [])
        self.assertIn('Sunucu: oracle-ardak', text)

        with mock.patch.dict(os.environ, {'AKIS_SSH_TARGET': 'ops@example.invalid'}):
            text_cfg = self.hc.compose(checks, ['disk'])
        self.assertIn('Sunucu: ops@example.invalid (oracle-ardak)', text_cfg)

    def test_health_state_atomic_uses_0640_at_creation_time(self):
        recorded = []
        real_open = os.open

        def spy_open(path, flags, mode=0o777, *args, **kwargs):
            recorded.append((Path(path).name, flags, mode))
            return real_open(path, flags, mode, *args, **kwargs)

        with tempfile.TemporaryDirectory() as td:
            state_path = Path(td) / 'health-state.json'
            with mock.patch.object(os, 'open', side_effect=spy_open):
                self.hc.atomic(state_path, {'failing': False, 'last_status': 'ok'})

            self.assertTrue(state_path.is_file())
            self.assertEqual(json.loads(state_path.read_text(encoding='utf-8'))['last_status'], 'ok')
            self.assertEqual(len(recorded), 1)
            self.assertTrue(recorded[0][0].startswith('.health-state.json.'))
            self.assertTrue(recorded[0][1] & os.O_EXCL)
            self.assertEqual(recorded[0][2], 0o640)


class SyncWorkerHardeningTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.sync_worker = _load_module('test_sync_worker_mod', OPS / 'sync_worker.py')

    def test_ssh_run_handles_non_root_and_root_sudo_modes(self):
        fake_proc = mock.Mock(returncode=0, stdout=b'ok\n', stderr=b'')

        # Non-root (euid=1000): must NOT raise UnboundLocalError and must NOT prepend sudo
        with mock.patch.dict(os.environ, {'WORKER_SSH_USER': 'opc'}, clear=False), \
             mock.patch.object(os, 'geteuid', return_value=1000, create=True), \
             mock.patch.object(self.sync_worker.subprocess, 'run', return_value=fake_proc) as run_mock:
            res = self.sync_worker.ssh_run('echo ok')
        self.assertIs(res, fake_proc)
        cmd = run_mock.call_args[0][0]
        self.assertEqual(cmd[0], 'ssh')
        self.assertNotIn('sudo', cmd)

        # Root (euid=0) with WORKER_SSH_USER=opc: prepends sudo -n -u opc --
        with mock.patch.dict(os.environ, {'WORKER_SSH_USER': 'opc'}, clear=False), \
             mock.patch.object(os, 'geteuid', return_value=0, create=True), \
             mock.patch.object(self.sync_worker.subprocess, 'run', return_value=fake_proc) as run_mock:
            self.sync_worker.ssh_run('echo ok')
        cmd = run_mock.call_args[0][0]
        self.assertEqual(cmd[:5], ['sudo', '-n', '-u', 'opc', '--'])
        self.assertEqual(cmd[5], 'ssh')

        # Root (euid=0) without WORKER_SSH_USER: runs ssh directly without sudo
        with mock.patch.dict(os.environ, {}, clear=False), \
             mock.patch.object(os, 'geteuid', return_value=0, create=True), \
             mock.patch.object(self.sync_worker.subprocess, 'run', return_value=fake_proc) as run_mock:
            os.environ.pop('WORKER_SSH_USER', None)
            self.sync_worker.ssh_run('echo ok')
        cmd = run_mock.call_args[0][0]
        self.assertEqual(cmd[0], 'ssh')
        self.assertNotIn('sudo', cmd)


if __name__ == '__main__':
    unittest.main()
