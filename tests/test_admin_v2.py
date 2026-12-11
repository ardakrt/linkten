"""Tests for Linkten Admin Control Center v2 backend APIs, telemetry, scrubbing, search, and maintenance."""
import json
import os
import shutil
import socket
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

os.environ.setdefault('SESSION_SECRET', 'test-admin-v2-secret-key-32bytes!')
if not os.environ.get('DATA_DIR'):
    import atexit
    _test_data_dir = tempfile.mkdtemp(prefix='linkten-admin-v2-')
    os.environ['DATA_DIR'] = _test_data_dir
    atexit.register(shutil.rmtree, _test_data_dir, ignore_errors=True)
os.environ.setdefault('AKIS_SKIP_WORKERS', '1')

import linkten.admin_routes as admin_routes
import linkten.app as main_app
from linkten.oci_downloads import OciDownloads


class AdminControlCenterV2Tests(unittest.TestCase):
    def setUp(self):
        main_app.MEMBERS_ADMIN_KEY = main_app.MEMBERS_ADMIN_KEY or 'test-internal-admin-key'
        self.created_members = []
        self.created_jobs = []
        self.created_shares = []
        self._orig_oci = main_app.oci_downloads
        self._orig_yt_proxy = main_app.YOUTUBE_PROXY
        self._orig_warp_cli = main_app.WARP_CLI
        self._orig_last_rot = getattr(main_app, '_last_warp_rotation', None)
        with admin_routes._WARP_CACHE_LOCK:
            admin_routes._WARP_CACHE.update(ts=0.0, key=None, data=None)
        with admin_routes._TOOLS_CACHE_LOCK:
            admin_routes._TOOLS_CACHE.update(ts=0.0, key=None, data=None)
        main_app.accounts.clear_limit('admin-rotate-warp', 'global')

    def tearDown(self):
        main_app.oci_downloads = self._orig_oci
        main_app.YOUTUBE_PROXY = self._orig_yt_proxy
        main_app.WARP_CLI = self._orig_warp_cli
        main_app._last_warp_rotation = self._orig_last_rot
        main_app.accounts.clear_limit('admin-rotate-warp', 'global')
        for tok, owner in self.created_shares:
            try:
                main_app.state.revoke_share(tok, owner)
            except Exception:
                pass
        for jid in self.created_jobs:
            main_app.jobs.pop(jid, None)
            shutil.rmtree(main_app.DATA / jid, ignore_errors=True)
        for mid in self.created_members:
            try:
                main_app.accounts.clear_limit('admin-maintenance', mid)
                main_app.accounts.clear_limit('job-budget', 'member:' + mid)
                main_app.accounts.manage(mid, 'delete')
            except Exception:
                pass

    def _make_member(self, prefix, *, is_admin=False, client_type='web'):
        email = f'{prefix}-{int(time.time() * 1000)}-{len(self.created_members)}@example.com'
        password = 'TestPassword123!'
        mid = main_app.accounts.create(email, password, approved=True)
        self.created_members.append(mid)
        if is_admin:
            main_app.accounts.manage(mid, 'grant_admin')
        tok = main_app.accounts.login(email, password, False, 'test-device', client_type=client_type)
        client = main_app.app.test_client()
        client.set_cookie(main_app.COOKIE, tok, path='/indir')
        return mid, email, client

    def test_stealth_404_for_new_v2_endpoints(self):
        guest = main_app.app.test_client()
        _, _, regular_client = self._make_member('v2-regular')
        admin_id, _, admin_client = self._make_member('v2-guard-admin', is_admin=True)
        sc_tok = main_app.accounts.rotate_shortcut(admin_id)
        fake_jid = 'a' * 32

        for cli in (guest, regular_client):
            self.assertEqual(cli.get('/indir/api/admin/search?q=test').status_code, 404)
            self.assertEqual(cli.get(f'/indir/api/admin/jobs/{fake_jid}/log').status_code, 404)
            self.assertEqual(
                cli.post('/indir/api/admin/maintenance', json={'action': 'wal_checkpoint'}).status_code,
                404,
            )

        ext_hdr = {'Origin': 'chrome-extension://' + 'b' * 32}
        with patch.object(main_app, 'EXTENSION_IDS', frozenset({'b' * 32})):
            self.assertEqual(admin_client.get('/indir/api/admin/search?q=test', headers=ext_hdr).status_code, 404)
            self.assertEqual(admin_client.get(f'/indir/api/admin/jobs/{fake_jid}/log', headers=ext_hdr).status_code, 404)
            self.assertEqual(
                admin_client.post('/indir/api/admin/maintenance', json={'action': 'wal_checkpoint'}, headers=ext_hdr).status_code,
                404,
            )

        sc_hdr = {'Authorization': f'Bearer {sc_tok}'}
        self.assertEqual(admin_client.get('/indir/api/admin/search?q=test', headers=sc_hdr).status_code, 404)
        self.assertEqual(admin_client.get(f'/indir/api/admin/jobs/{fake_jid}/log', headers=sc_hdr).status_code, 404)

    def test_overview_v2_telemetry_ops_oci_warp_percentiles_and_audit(self):
        admin_id, admin_email, admin_client = self._make_member('v2-ov-admin', is_admin=True)
        user_id, user_email, _ = self._make_member('v2-ov-user', client_type='extension')
        main_app.accounts.rotate_shortcut(user_id)
        main_app.accounts.manage(user_id, 'grant_vip', reason='VIP testi', actor_id=admin_id)

        # Seed job_metrics with elapsed values and grouped errors
        now = time.time()
        with main_app.accounts.db(invalidate_cache=False) as db:
            for idx, elapsed in enumerate((2.0, 4.0, 6.0, 8.0, 10.0)):
                db.execute(
                    "INSERT INTO job_metrics(job_id, member_id, platform, created, status, mode, size, elapsed, error, downloaded) "
                    "VALUES (?,?,?,?, 'complete', 'video', 1024, ?, NULL, 1)",
                    (f'c{idx:031d}', user_id, 'YouTube', now - 100 - idx, elapsed),
                )
            # 3 errors in last 7d (2 in last 24h, 1 from 3d ago) that normalize to same error_key
            db.execute(
                "INSERT INTO job_metrics(job_id, member_id, platform, created, status, mode, size, elapsed, error, downloaded) "
                "VALUES (?,?,?,?, 'error', 'video', 0, NULL, ?, 0)",
                ('e' + '1' * 31, user_id, 'YouTube', now - 60, 'HTTP 429 on https://youtu.be/abc12345678 retry 99999'),
            )
            db.execute(
                "INSERT INTO job_metrics(job_id, member_id, platform, created, status, mode, size, elapsed, error, downloaded) "
                "VALUES (?,?,?,?, 'error', 'video', 0, NULL, ?, 0)",
                ('e' + '2' * 31, user_id, 'YouTube', now - 120, 'HTTP 429 on https://youtu.be/xyz98765432 retry 12345'),
            )
            db.execute(
                "INSERT INTO job_metrics(job_id, member_id, platform, created, status, mode, size, elapsed, error, downloaded) "
                "VALUES (?,?,?,?, 'error', 'video', 0, NULL, ?, 0)",
                ('e' + '3' * 31, user_id, 'YouTube', now - 3 * 86400, 'HTTP 429 on https://youtu.be/old00001111 retry 55555'),
            )
            # Active 2FA challenge and rate limit row
            db.execute(
                "INSERT INTO twofa_challenges(jti, member_id, email, remember, ip, need_email, need_totp, "
                "pending_oauth_subject, pending_oauth_link, expires, created, consumed) "
                "VALUES (?,?,?,0,'127.0.0.1',1,0,'',0,?,?,0)",
                ('1' * 32, user_id, user_email, now + 600, now),
            )
        main_app.accounts.limited('job-budget', 'member:' + user_id, 60, 3600, 3)

        # Live jobs: guest active, completed OCI cached, completed local cold
        j_guest = '1' * 32
        j_oci = '2' * 32
        j_local = '3' * 32
        self.created_jobs.extend([j_guest, j_oci, j_local])
        main_app.jobs[j_guest] = dict(
            id=j_guest, owner='guest:abc12345', status='downloading', platform='TikTok',
            title='Guest Clip', mode='video', created=now - 30, updated=now - 10,
        )
        main_app.jobs[j_oci] = dict(
            id=j_oci, owner='member:' + user_id, status='complete', platform='YouTube',
            title='OCI Cached Clip', mode='video', cached=True, _oci_ready=True,
            created=now - 50, updated=now - 20,
        )
        main_app.jobs[j_local] = dict(
            id=j_local, owner='member:' + user_id, status='complete', platform='X',
            title='Local Cold Clip', mode='video', created=now - 40, updated=now - 15,
        )

        # Enable temporary OCI downloads backed by main_app.state
        oci = OciDownloads(main_app.state, 'test-bucket', 10 * 1024 ** 3, main_app.app.logger)
        with main_app.state.db() as db:
            db.execute(
                "INSERT OR REPLACE INTO oci_downloads(name, bucket, job_id, bytes, expires, uploaded, par_id, access_uri) "
                "VALUES (?,?,?,?,?,1,NULL,NULL)",
                ('akis/test/video.mp4', 'test-bucket', j_oci, 50 * 1024 * 1024, now + 3600),
            )
            db.execute(
                "INSERT OR REPLACE INTO oci_job_refs(job_id, source_job_id) VALUES (?,?)",
                ('4' * 32, j_oci),
            )
            db.execute(
                "INSERT OR REPLACE INTO oci_pending_par_deletes(par_id, created) VALUES (?,?)",
                ('par-pending-1', now),
            )
        main_app.oci_downloads = oci

        # Bind an ephemeral local TCP listener to test WARP proxy_ok=True
        srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        srv.bind(('127.0.0.1', 0))
        srv.listen(2)
        proxy_port = srv.getsockname()[1]
        self.addCleanup(srv.close)
        main_app.YOUTUBE_PROXY = f'socks5h://127.0.0.1:{proxy_port}'
        main_app._last_warp_rotation = time.monotonic() - 15.0

        # Prepare mock ops state directory
        ops_dir = Path(tempfile.mkdtemp(prefix='linkten-ops-'))
        self.addCleanup(shutil.rmtree, ops_dir, ignore_errors=True)
        (ops_dir / 'health-state.json').write_text(json.dumps({
            'failing': False,
            'last_status': 'ok',
            'last_run_utc': '2026-12-04T15:00:00+00:00',
            'last_alert_utc': None,
            'failed_checks': [],
        }), encoding='utf-8')
        (ops_dir / 'backup-status.json').write_text(json.dumps({
            'state': 'complete',
            'started_utc': '2026-12-04T03:00:00+00:00',
            'completed_utc': '2026-12-04T03:02:10+00:00',
            'duration_seconds': 130.5,
            'sample_restore_verified': True,
            'aws_backup': {'ok': True, 'skipped': True, 'reason': 'local-oracle-mode'},
            'error': None,
        }), encoding='utf-8')
        probe_samples = [
            {'at': now - (15 - i) * 600, 'ok': i != 5, 'prepare_ms': 900 + i * 10, 'total_ms': 1500 + i * 10, 'error': 'timeout' if i == 5 else None}
            for i in range(15)
        ]
        (ops_dir / 'download-probe.json').write_text(json.dumps({
            'at': now - 60,
            'platforms': {
                'youtube': {
                    'latest': probe_samples[-1],
                    'success_pct': 93.3,
                    'median_prepare_ms': 970,
                    'samples': probe_samples,
                }
            },
        }), encoding='utf-8')
        (ops_dir / 'alerts-v2.json').write_text(json.dumps({
            'bot_token': '123456:SHOULD_NEVER_LEAK',
            'chat_id': '-100999888777',
            'checks': {
                'disk': {
                    'state': 'critical',
                    'detail': 'Low disk alert bot123456:ABCDEF1234567890SECRET',
                    'since': now - 300,
                    'last_sent': now - 120,
                    'telegram_chat_id': '-100999888777',
                },
                'warp_probe': {
                    'level': 'warn',
                    'detail': 'WARP latency spike',
                    'started': now - 450,
                    'last_sent': now - 60,
                },
                'service': {
                    'level': 'ok',
                    'detail': 'active',
                    'started': now - 7200,
                    'last_sent': None,
                },
            },
        }), encoding='utf-8')

        try:
            with patch.dict(os.environ, {'AKIS_OPS_STATE_DIR': str(ops_dir)}):
                resp = admin_client.get('/indir/api/admin/overview')
            self.assertEqual(resp.status_code, 200)
            ov = resp.get_json()

            # system.tools, system.process, system.runtime
            tools = ov['system']['tools']
            for key in ('ytdlp', 'ffmpeg', 'ffmpeg_version', 'deno', 'deno_version', 'gallery_dl', 'curl_cffi', 'python'):
                self.assertIn(key, tools)
            proc = ov['system']['process']
            for key in ('rss_bytes', 'peak_rss_bytes', 'memory_limit_bytes', 'threads', 'open_fds'):
                self.assertIn(key, proc)
            rt = ov['system']['runtime']
            self.assertEqual(rt['mode'], 'local_oracle')
            self.assertGreaterEqual(rt['worker_count'], 1)
            self.assertGreaterEqual(rt['ffmpeg_slots_total'], 1)
            self.assertGreaterEqual(rt['sse_max'], 1)
            self.assertEqual(rt['sse_active'], 0)
            self.assertTrue(rt['youtube_proxy_configured'])
            self.assertIn('download_rate', rt)

            # warp
            warp = ov['warp']
            self.assertTrue(warp['proxy_ok'])
            self.assertIsNotNone(warp['last_rotation'])
            self.assertIn('installed', warp)
            self.assertIn('connected', warp)
            self.assertIn('status', warp)

            # ops snapshots & secret stripping
            ops = ov['ops']
            self.assertFalse(ops['health_state']['failing'])
            self.assertEqual(ops['backup_status']['state'], 'complete')
            self.assertTrue(ops['backup_status']['sample_restore_verified'])
            yt_probe = ops['download_probe']['platforms']['youtube']
            self.assertEqual(yt_probe['sample_count'], 15)
            self.assertEqual(len(yt_probe['recent_samples']), 12)
            self.assertEqual(len(ops['alerts']['active_incidents']), 2)
            by_chk = {inc['check']: inc for inc in ops['alerts']['active_incidents']}
            self.assertEqual(by_chk['warp_probe']['severity'], 'warn')
            self.assertEqual(by_chk['warp_probe']['since'], now - 450)
            self.assertNotIn('service', by_chk)
            self.assertEqual(len(ops['alerts']['recent_sent']), 2)
            alerts_dump = json.dumps(ops['alerts'])
            self.assertNotIn('SHOULD_NEVER_LEAK', alerts_dump)
            self.assertNotIn('-100999888777', alerts_dump)
            self.assertNotIn('ABCDEF1234567890SECRET', alerts_dump)

            # oci
            oci_out = ov['oci']
            self.assertTrue(oci_out['enabled'])
            self.assertEqual(oci_out['bucket'], 'test-bucket')
            self.assertEqual(oci_out['used_bytes'], 50 * 1024 * 1024)
            self.assertEqual(oci_out['object_count'], 1)
            self.assertEqual(oci_out['active_refs'], 1)
            self.assertEqual(oci_out['pending_par_deletes'], 1)
            self.assertEqual(oci_out['delivery_live']['oci'], 1)
            self.assertGreaterEqual(oci_out['delivery_live']['local'], 1)

            # databases
            dbs = ov['databases']
            self.assertGreater(dbs['members']['bytes'], 0)
            self.assertIn('wal_bytes', dbs['members'])
            self.assertIn('shm_bytes', dbs['members'])
            self.assertGreater(dbs['jobs']['bytes'], 0)
            self.assertIn('count', dbs['spotify_cache'])

            # platforms percentiles + error_rate_pct
            yt_plat = next(p for p in ov['platforms'] if p['platform'] == 'YouTube')
            self.assertIsNotNone(yt_plat['p50_seconds'])
            self.assertIsNotNone(yt_plat['p95_seconds'])
            self.assertGreaterEqual(yt_plat['p95_seconds'], yt_plat['p50_seconds'])
            self.assertGreater(yt_plat['error_rate_pct'], 0)

            # breakdowns.clients & cache_hits
            clients = ov['breakdowns']['clients']
            self.assertGreaterEqual(clients['web'], 1)
            self.assertGreaterEqual(clients['extension'], 1)
            self.assertGreaterEqual(clients['shortcut'], 1)
            self.assertGreaterEqual(clients['guest'], 1)
            self.assertGreaterEqual(ov['breakdowns']['cache_hits']['cached'], 1)
            self.assertGreaterEqual(ov['breakdowns']['cache_hits']['cold'], 1)

            # error_groups
            self.assertTrue(ov['error_groups'])
            grp = next(g for g in ov['error_groups'] if g['platform'] == 'YouTube' and '429' in g['error_key'])
            self.assertEqual(grp['count_7d'], 3)
            self.assertEqual(grp['count_24h'], 2)
            self.assertEqual(grp['sample_job_id'], 'e' + '1' * 31)

            # guests_and_limits
            gal = ov['guests_and_limits']
            self.assertGreaterEqual(gal['active_guest_jobs'], 1)
            self.assertGreaterEqual(gal['guest_jobs_24h'], 1)
            self.assertGreaterEqual(gal['member_jobs_24h'], 5)
            self.assertGreaterEqual(gal['active_2fa_challenges'], 1)
            self.assertTrue(any(r['scope'] == 'job-budget' and r['subject'] == user_email for r in gal['rate_limits']))

            # recent_audit enrichment
            vip_audit = next(a for a in ov['recent_audit'] if a['action'] == 'grant_vip' and a['member_id'] == user_id)
            self.assertEqual(vip_audit['actor_id'], admin_id)
            self.assertEqual(vip_audit['actor_email'], admin_email)
            self.assertEqual(vip_audit['note'], 'VIP testi')

            # Absent ops dir returns graceful None per file
            missing_dir = ops_dir / 'does-not-exist'
            with patch.dict(os.environ, {'AKIS_OPS_STATE_DIR': str(missing_dir)}):
                ov_empty_ops = admin_client.get('/indir/api/admin/overview').get_json()['ops']
            self.assertEqual(
                ov_empty_ops,
                {'health_state': None, 'backup_status': None, 'download_probe': None, 'alerts': None},
            )
        finally:
            with main_app.state.db() as db:
                db.execute("DELETE FROM oci_downloads WHERE bucket='test-bucket'")
                db.execute("DELETE FROM oci_job_refs WHERE source_job_id=?", (j_oci,))
                db.execute("DELETE FROM oci_pending_par_deletes WHERE par_id='par-pending-1'")

    def test_process_metrics_parser_on_fake_proc_and_cgroup(self):
        fake_root = Path(tempfile.mkdtemp(prefix='linkten-proc-'))
        self.addCleanup(shutil.rmtree, fake_root, ignore_errors=True)
        proc_self = fake_root / 'proc' / 'self'
        (proc_self / 'fd').mkdir(parents=True)
        for idx in range(7):
            (proc_self / 'fd' / str(idx)).write_text('', encoding='utf-8')
        (proc_self / 'status').write_text(
            'Name:\tpython3\nVmRSS:\t  131072 kB\nVmHWM:\t  262144 kB\nThreads:\t12\n',
            encoding='utf-8',
        )
        cg = fake_root / 'cgroup'
        cg.mkdir(parents=True)
        (cg / 'memory.max').write_text('2147483648\n', encoding='utf-8')

        parsed = admin_routes._read_process_metrics(proc_root=fake_root / 'proc', cgroup_root=cg)
        self.assertEqual(parsed['rss_bytes'], 131072 * 1024)
        self.assertEqual(parsed['peak_rss_bytes'], 262144 * 1024)
        self.assertEqual(parsed['memory_limit_bytes'], 2147483648)
        self.assertEqual(parsed['threads'], 12)
        self.assertEqual(parsed['open_fds'], 7)

    def test_jobs_v2_fields_and_log_scrubbing(self):
        _, _, admin_client = self._make_member('v2-jobs-admin', is_admin=True)
        user_id, _, _ = self._make_member('v2-jobs-user')
        now = time.time()

        j_sc = 'a' * 32
        j_ext = 'b' * 32
        j_alt = 'c' * 32
        self.created_jobs.extend([j_sc, j_ext, j_alt])

        main_app.jobs[j_sc] = dict(
            id=j_sc, owner='member:' + user_id, status='complete', platform='YouTube',
            title='Shortcut Video', mode='video', _client_version=16, cached=True, _oci_ready=True,
            updated=now,
        )
        main_app.jobs[j_ext] = dict(
            id=j_ext, owner='member:' + user_id, status='error', platform='Instagram',
            title='Ext Video', mode='video', used_ephemeral_cookies=True,
            error='Giriş gerekli', error_code='login_required', error_kind='permanent',
            updated=now - 5,
        )
        main_app.jobs[j_alt] = dict(
            id=j_alt, owner='guest:99887766', status='downloading', platform='X',
            title='Guest Video', mode='video', updated=now - 10,
        )

        # Write 55-line process.log for j_sc containing sensitive tokens/headers/paths
        log_dir = main_app.DATA / j_sc
        log_dir.mkdir(parents=True, exist_ok=True)
        raw_lines = [f'[download] line {i}' for i in range(50)] + [
            'Cookie: video_auth=SECRET_COOKIE_VALUE; SID=XYZ999',
            'Authorization: Bearer eyJhbGciOiJIUzI1NiJ9.SUPERSECRET',
            'https://example.com/v?sig=SIGSECRET123&token=TOKSECRET456&password=PASS789&key=KEY000',
            'cmd: yt-dlp --cookies /var/lib/video-downloader/youtube-cookies.txt https://youtu.be/test',
            'ephemeral /tmp/work/.cookies-ephem123.txt akis_ShortcutSecretToken123456',
        ]
        (log_dir / 'process.log').write_text('\n'.join(raw_lines) + '\n', encoding='utf-8')

        # Fallback process-*.log for j_alt
        alt_dir = main_app.DATA / j_alt
        alt_dir.mkdir(parents=True, exist_ok=True)
        (alt_dir / 'process-alt.log').write_text('[info] fallback log line\n', encoding='utf-8')

        jobs_resp = admin_client.get('/indir/api/admin/jobs').get_json()['jobs']
        by_id = {j['id']: j for j in jobs_resp}

        self.assertEqual(by_id[j_sc]['client'], 'shortcut')
        self.assertEqual(by_id[j_sc]['client_version'], 16)
        self.assertTrue(by_id[j_sc]['cached'])
        self.assertEqual(by_id[j_sc]['delivery'], 'oci')
        self.assertTrue(by_id[j_sc]['has_log'])

        self.assertEqual(by_id[j_ext]['client'], 'extension')
        self.assertEqual(by_id[j_ext]['delivery'], 'local')
        self.assertEqual(by_id[j_ext]['error_code'], 'login_required')
        self.assertEqual(by_id[j_ext]['error_kind'], 'permanent')
        self.assertFalse(by_id[j_ext]['has_log'])

        self.assertEqual(by_id[j_alt]['client'], 'guest')
        self.assertTrue(by_id[j_alt]['has_log'])

        # Fetch log tail & verify truncation + scrubbing
        log_res = admin_client.get(f'/indir/api/admin/jobs/{j_sc}/log')
        self.assertEqual(log_res.status_code, 200)
        body = log_res.get_json()
        self.assertTrue(body['ok'])
        self.assertEqual(body['job_id'], j_sc)
        self.assertTrue(body['truncated'])
        self.assertEqual(len(body['lines']), 40)
        joined = '\n'.join(body['lines'])
        for secret in (
            'SECRET_COOKIE_VALUE', 'SUPERSECRET', 'SIGSECRET123', 'TOKSECRET456',
            'PASS789', 'KEY000', 'youtube-cookies.txt', '.cookies-ephem123.txt',
            'akis_ShortcutSecretToken123456',
        ):
            self.assertNotIn(secret, joined, f'Secret leaked in log tail: {secret}')
        self.assertIn('[REDACTED]', joined)

        # Fallback process*.log works
        alt_res = admin_client.get(f'/indir/api/admin/jobs/{j_alt}/log')
        self.assertEqual(alt_res.status_code, 200)
        self.assertEqual(alt_res.get_json()['lines'], ['[info] fallback log line'])

        # Missing log -> 404, bad job_id -> 400
        self.assertEqual(admin_client.get(f'/indir/api/admin/jobs/{j_ext}/log').status_code, 404)
        self.assertEqual(admin_client.get('/indir/api/admin/jobs/not-a-valid-hex/log').status_code, 400)

    def test_member_detail_quotas_shortcut_version_and_audit(self):
        admin_id, admin_email, admin_client = self._make_member('v2-mem-admin', is_admin=True)
        target_id, _, _ = self._make_member('v2-mem-target')
        now = time.time()

        main_app.accounts.rotate_shortcut(target_id)
        main_app.accounts.limited('job-budget', 'member:' + target_id, 60, 3600, 4)
        j_active = 'd' * 32
        self.created_jobs.append(j_active)
        main_app.jobs[j_active] = dict(
            id=j_active, owner='member:' + target_id, status='downloading', platform='YouTube',
            title='Active Shortcut Job', mode='video', _client_version=16, updated=now,
        )
        main_app.accounts.manage(target_id, 'grant', reason='Erişim kontrolü', actor_id=admin_id)

        detail = admin_client.get(f'/indir/api/admin/members/{target_id}').get_json()
        q = detail['quotas']
        self.assertEqual(q['plan'], 'free')
        self.assertFalse(q['unlimited'])
        self.assertEqual(q['hourly_used'], 4)
        self.assertEqual(q['hourly_limit'], 45)
        self.assertEqual(q['pending_jobs'], 1)
        self.assertEqual(q['pending_limit'], main_app.MEMBER_PENDING)
        self.assertEqual(q['disk_limit_bytes'], main_app.MEMBER_DISK_BYTES)
        self.assertEqual(detail['shortcut']['last_client_version'], 16)

        grant_audit = next(a for a in detail['recent_audit'] if a['action'] == 'grant')
        self.assertEqual(grant_audit['actor_id'], admin_id)
        self.assertEqual(grant_audit['actor_email'], admin_email)
        self.assertEqual(grant_audit['note'], 'Erişim kontrolü')

        # Admin-granted VIP -> unlimited quotas
        main_app.accounts.manage(target_id, 'grant_vip', actor_id=admin_id)
        detail_vip = admin_client.get(f'/indir/api/admin/members/{target_id}').get_json()
        self.assertEqual(detail_vip['quotas']['plan'], 'plus')
        self.assertTrue(detail_vip['quotas']['unlimited'])
        self.assertIsNone(detail_vip['quotas']['hourly_limit'])
        self.assertIsNone(detail_vip['quotas']['disk_limit_bytes'])
        self.assertIsNone(detail_vip['quotas']['pending_limit'])

    def test_admin_search_palette(self):
        admin_id, admin_email, admin_client = self._make_member('v2-srch-admin', is_admin=True)
        target_id, target_email, _ = self._make_member('zephyrunique')
        now = time.time()

        # Empty query returns empty groups
        empty = admin_client.get('/indir/api/admin/search?q=   ').get_json()
        self.assertEqual(empty, {'query': '', 'members': [], 'jobs': [], 'audit': [], 'shares': []})

        main_app.accounts.manage(target_id, 'grant_vip', reason='zephyrunique bonus', actor_id=admin_id)
        jid = '5' * 32
        self.created_jobs.append(jid)
        main_app.jobs[jid] = dict(
            id=jid, owner='member:' + target_id, status='complete', platform='YouTube',
            title='Zephyrunique Video Title', mode='video', updated=now,
        )
        tok = 'zephyruniqueshare00001'
        self.created_shares.append((tok, 'member:' + target_id))
        main_app.state.create_share(
            tok, jid, 'member:' + target_id,
            title='Zephyrunique Shared Clip', platform='YouTube', media_type='video',
            mode='video', ext='mp4', size=2048, expires_at=now + 3600,
        )

        res = admin_client.get('/indir/api/admin/search?q=zephyrunique').get_json()
        self.assertEqual(res['query'], 'zephyrunique')
        self.assertTrue(any(m['id'] == target_id and m['email'] == target_email for m in res['members']))
        m_hit = next(m for m in res['members'] if m['id'] == target_id)
        for k in ('id', 'email', 'display_name', 'username', 'is_vip', 'is_admin', 'is_banned', 'approved', 'video_access'):
            self.assertIn(k, m_hit)
        self.assertTrue(any(j['id'] == jid for j in res['jobs']))
        self.assertTrue(any(a['actor_email'] == admin_email and 'zephyrunique' in a['note'] for a in res['audit']))
        s_hit = next(s for s in res['shares'] if s['token'] == tok)
        self.assertEqual(s_hit['owner_label'], target_email)
        self.assertGreater(s_hit['expires'], now)

    def test_maintenance_v2_actions_audit_and_rate_limits(self):
        admin_id, admin_email, admin_client = self._make_member('v2-maint-admin', is_admin=True)

        # 1. wal_checkpoint
        r_wal = admin_client.post('/indir/api/admin/maintenance', json={'action': 'wal_checkpoint'})
        self.assertEqual(r_wal.status_code, 200)
        wal_data = r_wal.get_json()
        self.assertTrue(wal_data['ok'])
        self.assertIn('reclaimed_bytes', wal_data)

        # 2. purge_oci (enabled mock)
        mock_oci = MagicMock()
        mock_oci.enabled.return_value = True
        oci_after = {
            'enabled': True, 'bucket': 'b', 'used_bytes': 0, 'max_bytes': 10000, 'used_pct': 0.0,
            'object_count': 0, 'inflight_count': 0, 'active_refs': 0, 'pending_par_deletes': 0,
        }
        mock_oci.stats.side_effect = [
            {'enabled': True, 'bucket': 'b', 'used_bytes': 1024, 'max_bytes': 10000, 'used_pct': 10.2,
             'object_count': 2, 'inflight_count': 0, 'active_refs': 0, 'pending_par_deletes': 0},
            oci_after,
            oci_after,
        ]
        main_app.oci_downloads = mock_oci
        r_oci = admin_client.post('/indir/api/admin/maintenance', json={'action': 'purge_oci'})
        self.assertEqual(r_oci.status_code, 200)
        mock_oci.purge_expired.assert_called_once()
        self.assertEqual(r_oci.get_json()['removed'], 2)
        main_app.oci_downloads = self._orig_oci

        # 3. rotate_warp + 10s cooldown (second call returns 429)
        with patch.object(main_app, 'rotate_youtube_proxy', return_value=True) as mock_rot:
            r_rot1 = admin_client.post('/indir/api/admin/maintenance', json={'action': 'rotate_warp'})
            self.assertEqual(r_rot1.status_code, 200)
            self.assertTrue(r_rot1.get_json()['rotated'])
            self.assertIn('warp', r_rot1.get_json())
            mock_rot.assert_called_once()

            r_rot2 = admin_client.post('/indir/api/admin/maintenance', json={'action': 'rotate_warp'})
            self.assertEqual(r_rot2.status_code, 429)

        # Verify audit rows recorded with actor:<admin_id>
        ov = admin_client.get('/indir/api/admin/overview').get_json()
        actions_logged = {
            a['action']: a for a in ov['recent_audit']
            if a.get('actor_id') == admin_id and a['action'].startswith('admin-maintenance:')
        }
        for act in ('admin-maintenance:wal_checkpoint', 'admin-maintenance:purge_oci', 'admin-maintenance:rotate_warp'):
            self.assertIn(act, actions_logged)
            self.assertEqual(actions_logged[act]['actor_email'], admin_email)

        # 4. Rate limit 30/300s per admin
        main_app.accounts.clear_limit('admin-maintenance', admin_id)
        main_app.accounts.limited('admin-maintenance', admin_id, 30, 300, 30)
        r_lim = admin_client.post('/indir/api/admin/maintenance', json={'action': 'purge_shares'})
        self.assertEqual(r_lim.status_code, 429)


if __name__ == '__main__':
    unittest.main()
