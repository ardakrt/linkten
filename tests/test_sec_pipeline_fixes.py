"""Comprehensive security regression tests for SSRF, media pipeline, ephemeral cookies, FFmpeg, avatar bombs, URL validation, and OCI reuse."""
import io
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import types
import unittest
from unittest.mock import MagicMock, patch

os.environ.setdefault('SESSION_SECRET', 'test-secret-sec-pipeline-fixes-32bytes!')
if not os.environ.get('DATA_DIR'):
    import atexit
    _test_data_dir = tempfile.mkdtemp(prefix='linkten-sec-pipeline-')
    os.environ['DATA_DIR'] = _test_data_dir
    atexit.register(shutil.rmtree, _test_data_dir, ignore_errors=True)
os.environ['AKIS_SKIP_WORKERS'] = '1'

import linkten.app as main_app
import linkten.avatar_media as avatar_media
import linkten.ephemeral_cookies as ephemeral_cookies
_prev_extractor_env = os.environ.get('AKIS_IS_EXTRACTOR_WORKER')
import linkten.extractor_worker as extractor_worker
if _prev_extractor_env is None:
    os.environ.pop('AKIS_IS_EXTRACTOR_WORKER', None)
else:
    os.environ['AKIS_IS_EXTRACTOR_WORKER'] = _prev_extractor_env
import linkten.instagram_photos as instagram_photos
import linkten.ios_media as ios_media
import linkten.media as media_mod
from linkten.media_pipeline import register_media_pipeline
import linkten.network_guard as network_guard
import linkten.photo_extract as photo_extract
from linkten.process_runner import register_process_runner
import linkten.spotify_media as spotify_media
import linkten.threads_media as threads_media


class EphemeralCookieAndLogHardeningTests(unittest.TestCase):
    def test_sanitize_rejects_del_char_and_control_chars(self):
        valid = '.youtube.com\tTRUE\t/\tTRUE\t1999999999\tsid\tabc123\n'
        cleaned = ephemeral_cookies.sanitize_ephemeral_cookies(valid, 'YouTube')
        self.assertIn('abc123', cleaned)

        with_del = '.youtube.com\tTRUE\t/\tTRUE\t1999999999\tsid\tabc\x7f123\n'
        with self.assertRaises(ValueError):
            ephemeral_cookies.sanitize_ephemeral_cookies(with_del, 'YouTube')

    def test_with_ephemeral_cookie_file_prefers_linux_tmpfs_and_falls_back(self):
        store = {'job1': '# Netscape HTTP Cookie File\n.youtube.com\tTRUE\t/\tTRUE\t1999999999\tsid\tval\n'}
        lock = threading.Lock()
        with tempfile.TemporaryDirectory() as tmp:
            job_dir = Path(tmp) / 'job'
            shm_dir = Path(tmp) / 'rt_tmpfs'
            job_dir.mkdir()
            shm_dir.mkdir()

            # Simulate Linux tmpfs preferred path via helper patch
            with patch.object(ephemeral_cookies, '_ephemeral_tmpfs_dir', return_value=shm_dir):
                with ephemeral_cookies.with_ephemeral_cookie_file(store, lock, 'job1', job_dir) as cpath:
                    self.assertIsNotNone(cpath)
                    self.assertEqual(cpath.parent, shm_dir)
                    self.assertTrue(cpath.name.startswith('.cookies-'))
                    self.assertTrue(cpath.is_file())
                    self.assertIn('val', cpath.read_text(encoding='utf-8'))
                self.assertFalse(cpath.exists())

            # Fallback to job_dir when tmpfs unavailable
            with patch.object(ephemeral_cookies, '_ephemeral_tmpfs_dir', return_value=None):
                with ephemeral_cookies.with_ephemeral_cookie_file(store, lock, 'job1', job_dir) as cpath2:
                    self.assertEqual(cpath2.parent, job_dir)
                    self.assertTrue(cpath2.is_file())
                self.assertFalse(cpath2.exists())

    def test_clear_ephemeral_cookies_recursive_and_unlinks_process_log(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            jid = 'a' * 32
            jdir = data / jid
            pdir = jdir / 'preview'
            pdir.mkdir(parents=True)
            (jdir / '.cookies-root.txt').write_text('secret1', encoding='utf-8')
            (pdir / '.cookies-nested.txt').write_text('secret2', encoding='utf-8')
            (jdir / 'process.log').write_text('raw cookie leak', encoding='utf-8')
            (pdir / 'process.log').write_text('nested raw cookie leak', encoding='utf-8')
            store = {jid: 'ram-secret'}
            lock = threading.Lock()

            ephemeral_cookies.clear_ephemeral_cookies(store, lock, data, jid)
            self.assertNotIn(jid, store)
            self.assertFalse((jdir / '.cookies-root.txt').exists())
            self.assertFalse((pdir / '.cookies-nested.txt').exists())
            self.assertFalse((jdir / 'process.log').exists())
            self.assertFalse((pdir / 'process.log').exists())

    def test_strip_cookie_secrets_recursively_strips_all_nested_secrets(self):
        payload = {
            'cookies': 'top-cookie',
            'http_headers': {
                'Cookie': 'a=1',
                'Authorization': 'Bearer secret',
                'X-CSRF-Token': 'csrf123',
                'X-Guest-Token': 'guest123',
                'X-IG-WWW-Claim': 'claim123',
                'Proxy-Authorization': 'Basic xyz',
                'Referer': 'https://example.com/',
            },
            'requested_downloads': [
                {
                    'cookies': 'nested-dl-cookie',
                    'http_headers': {'authorization': 'Bearer deep', 'User-Agent': 'UA'},
                    'fragments': [{'headers': {'cookie': 'frag=1', 'x-csrf-token': 'tok'}}],
                }
            ],
            'subtitles': {
                'en': [{'url': 'https://cdn.example/sub.vtt', 'http_headers': {'x-ig-www-claim': 'c'}}],
            },
        }
        cleaned = ephemeral_cookies.strip_cookie_secrets(payload)
        self.assertNotIn('cookies', cleaned)
        self.assertEqual(cleaned['http_headers'], {'Referer': 'https://example.com/'})
        rd = cleaned['requested_downloads'][0]
        self.assertNotIn('cookies', rd)
        self.assertEqual(rd['http_headers'], {'User-Agent': 'UA'})
        self.assertEqual(rd['fragments'][0]['headers'], {})
        self.assertEqual(cleaned['subtitles']['en'][0]['http_headers'], {})

    def test_process_runner_never_persists_dump_json_or_ephemeral_process_log(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            jid = 'b' * 32
            jdir = root / jid
            jdir.mkdir()
            ctx = MagicMock()
            ctx.YTDLP = '/usr/bin/yt-dlp'
            ctx.DENO = '/usr/bin/deno'
            ctx.FFMPEG = '/usr/bin'
            ctx.MAX_BYTES = 2 * 1024 ** 3
            ctx.GUEST_DISK_BYTES = 300 * 1024 * 1024
            ctx.MEMBER_MAX_DURATION = 2700
            ctx.GUEST_MAX_DURATION = 900
            ctx.YOUTUBE_COOKIES = root / 'none.txt'
            ctx.YOUTUBE_PROXY = ''
            ctx.YTDLP_WORKER_PYTHON = sys.executable
            ctx.EXTRACTOR_POOL_SIZE = 1
            ctx.ROOT = root
            ctx._extractor_gen = 0
            ctx._retire_primary_extractor = False
            ctx._extractor_pool = []
            ctx._extractor_pool_lock = threading.Lock()
            ctx.extractor_lock = threading.RLock()
            ctx.TransientError = type('TransientError', (Exception,), {})
            ctx.Cancelled = type('Cancelled', (Exception,), {})
            ctx.jobs = {jid: {'id': jid, 'owner': 'member:1', 'status': 'inspecting', 'timings': {}}}
            ctx.lock = threading.Lock()
            ctx.check_job_access = lambda _j: None
            ctx.member_disk_limit = lambda _o: None
            ctx.owner_bytes = lambda _o: 0
            ctx.app.logger = MagicMock()
            ctx.worker_thread = MagicMock()
            ctx.worker_thread.is_alive.return_value = False
            register_process_runner(ctx)

            # 1) Persistent mode with --dump-single-json captures in RAM and never creates process.log
            sent_payloads = []
            secret_json = json.dumps({'id': 'vid1', 'cookies': 'sessionid=TOPSECRET'})
            fake_proc = MagicMock()
            fake_proc.pid = 99991
            fake_proc._akis_gen = 0
            fake_proc.poll.return_value = None
            fake_proc.stdin = MagicMock()
            fake_proc.stdin.write.side_effect = lambda b: sent_payloads.append(json.loads(b.decode()))
            fake_proc.stdout = io.BytesIO((json.dumps({'returncode': 0, 'retire': False, 'output': secret_json}) + '\n').encode())
            ctx.extractor_worker = fake_proc

            with patch.object(ctx, '_start_extractor_proc', return_value=fake_proc):
                out = ctx._exec_managed_process(
                    [ctx.YTDLP, '--dump-single-json', '--', 'https://youtu.be/dQw4w9WgXcQ'],
                    jdir, 10, jid,
                )
            self.assertEqual(out, secret_json)
            self.assertTrue(sent_payloads[0].get('capture'))
            self.assertIsNone(sent_payloads[0].get('log'))
            self.assertFalse((jdir / 'process.log').exists())

            # 2) Ephemeral cookie run unlinks process.log immediately even on non-persistent error
            cookie_file = jdir / '.cookies-test.txt'
            cookie_file.write_text('secret', encoding='utf-8')

            class DummyProc:
                pid = 99992
                returncode = 0
                def poll(self):
                    return 0
                def wait(self, timeout=None):
                    return 0

            def fake_popen(args, stdout=None, **kwargs):
                stdout.write(b'Cookie: secret_val\n{"ok": true}\n')
                stdout.flush()
                return DummyProc()

            with patch.object(ctx, 'YTDLP_WORKER_PYTHON', ''), \
                 patch.object(ctx.subprocess, 'Popen', side_effect=fake_popen):
                text = ctx._exec_managed_process(
                    [ctx.YTDLP, '--cookies', str(cookie_file), '--', 'https://youtu.be/dQw4w9WgXcQ'],
                    jdir, 10, jid,
                )
            self.assertIn('{"ok": true}', text)
            self.assertFalse((jdir / 'process.log').exists())

    def test_extractor_worker_main_captures_dump_json_in_memory_without_writing_log(self):
        with tempfile.TemporaryDirectory() as tmp:
            jdir = Path(tmp)
            log_path = jdir / 'process.log'
            req_line = json.dumps({
                'args': ['--dump-single-json', '--', 'https://youtu.be/dQw4w9WgXcQ'],
                'log': str(log_path),
                'ephemeral': True,
                'capture': True,
            }) + '\n'
            fake_stdin = io.StringIO(req_line)
            fake_stdout = io.StringIO()

            def fake_ytdlp_main(args):
                print(json.dumps({'id': 'vid1', 'cookies': 'secret=1'}))

            with patch.dict(os.environ, {}, clear=False), \
                 patch.object(extractor_worker, 'install'), \
                 patch.object(extractor_worker, '_install_ytdlp_connection_guard'), \
                 patch.object(extractor_worker, '_install_director_guard'), \
                 patch.object(extractor_worker, '_install_fast_paths'), \
                 patch.object(extractor_worker.yt_dlp, 'main', side_effect=fake_ytdlp_main), \
                 patch.object(sys, 'stdin', fake_stdin), \
                 patch.object(sys, 'stdout', fake_stdout):
                extractor_worker.main()

            reply = json.loads(fake_stdout.getvalue().strip())
            self.assertEqual(reply['returncode'], 0)
            self.assertTrue(reply['retire'])
            self.assertIn('secret=1', reply['output'])
            self.assertFalse(log_path.exists())

    def test_restore_jobs_sweeps_orphaned_cookie_files_recursively(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            orphan_dir = data / ('c' * 32) / 'preview'
            orphan_dir.mkdir(parents=True)
            orphan_cookie = orphan_dir / '.cookies-crash.txt'
            orphan_cookie.write_text('orphaned-secret', encoding='utf-8')
            root_cookie = data / ('d' * 32) / '.cookies-crash2.txt'
            root_cookie.parent.mkdir(parents=True)
            root_cookie.write_text('orphaned-secret2', encoding='utf-8')

            with patch.object(main_app, 'DATA', data), \
                 patch.object(main_app.state, 'load', return_value=[]):
                main_app.restore_jobs()

            self.assertFalse(orphan_cookie.exists())
            self.assertFalse(root_cookie.exists())


class SSRFAndNetworkGuardHardeningTests(unittest.TestCase):
    def test_curl_cffi_redirect_loop_blocks_private_schemes_max_hops_and_pins_ip(self):
        seen_calls = []

        class FakeResp:
            def __init__(self, status_code, headers=None, text='ok'):
                self.status_code = status_code
                self.headers = headers or {}
                self.text = text
                self.closed = False

            def close(self):
                self.closed = True

        def fake_orig(self_obj, method, url, *args, **kwargs):
            seen_calls.append((method, url, dict(kwargs)))
            if url == 'https://public-a.example/start':
                return FakeResp(302, {'Location': 'https://public-b.example/final'})
            if url == 'https://public-a.example/to-meta':
                return FakeResp(302, {'Location': 'http://169.254.169.254/latest/meta-data/'})
            if url == 'https://public-a.example/to-file':
                return FakeResp(302, {'Location': 'file:///etc/passwd'})
            if url.startswith('https://public-a.example/loop'):
                hop_n = int(url.rsplit('/', 1)[-1])
                return FakeResp(302, {'Location': f'/loop/{hop_n + 1}'})
            return FakeResp(200, {}, 'done')

        guarded = network_guard._build_guarded_curl_request(fake_orig, curl_opt_resolve=10203)
        session_obj = types.SimpleNamespace(proxies={})

        def fake_getaddrinfo(host, port, type=None):
            if host in ('public-a.example', 'public-b.example'):
                return [(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('93.184.216.34', port))]
            if host == '169.254.169.254':
                return [(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('169.254.169.254', port))]
            raise socket.gaierror('nxdomain')

        with patch('linkten.network_guard.socket.getaddrinfo', side_effect=fake_getaddrinfo):
            # 1) Public redirect follows hop, forces allow_redirects=False, pins IP, strips cross-origin Authorization/Cookie
            resp = guarded(
                session_obj, 'POST', 'https://public-a.example/start',
                headers={'Authorization': 'Bearer tok', 'Cookie': 'a=1', 'User-Agent': 'UA'},
                data={'k': 'v'},
            )
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(len(seen_calls), 2)
            self.assertFalse(seen_calls[0][2]['allow_redirects'])
            self.assertFalse(seen_calls[1][2]['allow_redirects'])
            self.assertEqual(seen_calls[0][2]['curl_options'][10203], ['public-a.example:443:93.184.216.34'])
            self.assertEqual(seen_calls[1][0], 'GET')
            self.assertNotIn('Authorization', seen_calls[1][2]['headers'])
            self.assertNotIn('Cookie', seen_calls[1][2]['headers'])
            self.assertEqual(seen_calls[1][2]['headers'].get('User-Agent'), 'UA')

            # 2) Proxy request omits CURLOPT_RESOLVE so SOCKS5/HTTP proxy resolution works cleanly
            seen_calls.clear()
            guarded(session_obj, 'GET', 'https://public-b.example/final', proxy='socks5h://127.0.0.1:40000')
            self.assertNotIn('curl_options', seen_calls[0][2])

            # 3) Redirect to metadata IP blocked before 2nd hop request is issued
            seen_calls.clear()
            with self.assertRaises(ValueError):
                guarded(session_obj, 'GET', 'https://public-a.example/to-meta')
            self.assertEqual(len(seen_calls), 1)

            # 4) Redirect to file:// scheme blocked
            seen_calls.clear()
            with self.assertRaises(ValueError):
                guarded(session_obj, 'GET', 'https://public-a.example/to-file')
            self.assertEqual(len(seen_calls), 1)

            # 5) >5 hops blocked
            seen_calls.clear()
            with self.assertRaises(ValueError):
                guarded(session_obj, 'GET', 'https://public-a.example/loop/0')
            self.assertEqual(len(seen_calls), 6)  # initial + 5 redirects -> 6th redirect blocked

    def test_wrap_create_connection_pins_validated_ip_preventing_dns_rebind_toctou(self):
        connected_addrs = []

        class FakeSock:
            def __init__(self, addr):
                self._addr = addr
                self.closed = False

            def getpeername(self):
                return self._addr

            def close(self):
                self.closed = True

        def fake_orig_connect(address, *args, **kwargs):
            connected_addrs.append(address)
            return FakeSock(address)

        wrapped = network_guard._wrap_create_connection(fake_orig_connect)
        # Even if a 2nd DNS lookup would return 127.0.0.1, orig_fn receives pinned public IP directly!
        dns_answers = iter([
            [(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('93.184.216.34', 443))],
            [(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('127.0.0.1', 443))],
        ])
        with patch('linkten.network_guard.socket.getaddrinfo', side_effect=lambda *a, **k: next(dns_answers)):
            sock = wrapped(('rebind.example', 443), timeout=5)
        self.assertEqual(connected_addrs, [('93.184.216.34', 443)])
        self.assertFalse(sock.closed)

    def test_extractor_worker_wraps_ytdlp_helper_create_connection(self):
        import yt_dlp.networking._helper as ytdlp_helper
        orig = ytdlp_helper.create_connection
        prev_flag = extractor_worker._HELPER_CONN_GUARDED
        try:
            extractor_worker._HELPER_CONN_GUARDED = False
            extractor_worker._install_ytdlp_connection_guard()
            self.assertTrue(getattr(ytdlp_helper.create_connection, '_akis_guarded', False))
        finally:
            ytdlp_helper.create_connection = orig
            extractor_worker._HELPER_CONN_GUARDED = prev_flag

    def test_process_runner_defaults_empty_worker_python_to_sys_executable(self):
        ctx = MagicMock()
        ctx.YTDLP_WORKER_PYTHON = ''
        ctx.subprocess = subprocess
        register_process_runner(ctx)
        self.assertEqual(ctx.YTDLP_WORKER_PYTHON, sys.executable)

    def test_photo_extract_sets_extractor_worker_env_before_network_guard_install(self):
        prev_flag = photo_extract._NET_GUARD_INSTALLED
        prev_env = os.environ.pop('AKIS_IS_EXTRACTOR_WORKER', None)
        observed = {}

        def fake_install():
            observed['env_during_install'] = os.environ.get('AKIS_IS_EXTRACTOR_WORKER')

        try:
            photo_extract._NET_GUARD_INSTALLED = False
            with patch.object(photo_extract.network_guard, 'install', side_effect=fake_install):
                photo_extract._ensure_network_guard()
            self.assertEqual(observed.get('env_during_install'), '1')
        finally:
            photo_extract._NET_GUARD_INSTALLED = prev_flag
            if prev_env is None:
                os.environ.pop('AKIS_IS_EXTRACTOR_WORKER', None)
            else:
                os.environ['AKIS_IS_EXTRACTOR_WORKER'] = prev_env


class FFmpegWhitelistGuestCapsAndPipelineTests(unittest.TestCase):
    def test_command_hls_native_guest_caps_and_playlist_bounds(self):
        yt_member = main_app.command('https://www.youtube.com/watch?v=dQw4w9WgXcQ')
        self.assertIn('--hls-prefer-native', yt_member)
        self.assertEqual(yt_member[yt_member.index('--max-filesize') + 1], str(main_app.MAX_BYTES))
        self.assertIn(f'duration <=? {main_app.MEMBER_MAX_DURATION}', yt_member[yt_member.index('--match-filter') + 1])
        self.assertEqual(yt_member[yt_member.index('--playlist-end') + 1], '1')

        yt_guest = main_app.command('https://www.youtube.com/watch?v=dQw4w9WgXcQ', is_guest=True)
        self.assertIn('--hls-prefer-native', yt_guest)
        self.assertEqual(yt_guest[yt_guest.index('--max-filesize') + 1], str(main_app.GUEST_DISK_BYTES))
        self.assertIn(f'duration <=? {main_app.GUEST_MAX_DURATION}', yt_guest[yt_guest.index('--match-filter') + 1])
        self.assertEqual(yt_guest[yt_guest.index('--playlist-end') + 1], '1')

        x_cmd = main_app.command('https://x.com/user/status/123456', playlist_items='1:8')
        self.assertEqual(x_cmd[x_cmd.index('--playlist-items') + 1], '1:8')
        self.assertNotIn('--playlist-end', x_cmd)

        ig_cmd = main_app.command('https://www.instagram.com/p/ABC123/')
        self.assertEqual(ig_cmd[ig_cmd.index('--playlist-items') + 1], '1:21')
        self.assertNotIn('--playlist-end', ig_cmd)

    def test_guest_cannot_rotate_warp_when_member_active_or_single_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            warp_bin = root / 'warp-cli'
            warp_bin.write_text('stub', encoding='utf-8')
            ctx = MagicMock()
            ctx.YOUTUBE_PROXY = 'socks5://127.0.0.1:40000'
            ctx.WARP_CLI = str(warp_bin)
            ctx.ACTIVE = ('queued', 'inspecting', 'downloading', 'cancelling')
            ctx.Cancelled = type('Cancelled', (Exception,), {})
            ctx.lock = threading.Lock()
            ctx.warp_lock = threading.Lock()
            ctx._last_warp_rotation = None
            ctx._warp_fail_jobs = {}
            ctx.app.logger = MagicMock()
            ctx.jobs = {
                'g1' * 16: {'id': 'g1' * 16, 'owner': 'guest:a', 'status': 'inspecting', 'timings': {}},
                'g2' * 16: {'id': 'g2' * 16, 'owner': 'guest:b', 'status': 'inspecting', 'timings': {}},
                'm1' * 16: {'id': 'm1' * 16, 'owner': 'member:1', 'status': 'downloading', 'timings': {}},
            }
            register_process_runner(ctx)
            ctx.subprocess.run.return_value = MagicMock(returncode=0, stdout='Status update: Connected\n')
            ctx.time.sleep = lambda _s: None

            with patch.object(ctx, 'warp_exit_ip', side_effect=[
                '2a09:bac5:27b9:2478::3a2:7',
                '2a09:bac5:27bb:2478::3a2:7',  # same IPv6 host suffix -> retry
                '2a09:bac5:27ba:2496::3a5:5c',  # genuinely new exit host -> stop
                '2a09:bac5:27ba:2496::3a5:5c',
                '2a09:bac5:27bc:2499::3a6:99',
            ]):
                # Guest 1 blocked when member active
                self.assertFalse(ctx.rotate_youtube_proxy(root, 'g1' * 16))
                # Even with 2 distinct failing guest jobs, still blocked while member is active!
                self.assertFalse(ctx.rotate_youtube_proxy(root, 'g2' * 16))
                # Once member finishes and WARP has never rotated (quiet window), 1 guest can self-heal
                ctx.jobs['m1' * 16]['status'] = 'complete'
                ctx._warp_fail_jobs.clear()
                self.assertTrue(ctx.rotate_youtube_proxy(root, 'g1' * 16))
                # Within 5-minute guest cooldown (past 60s global cooldown), 1 guest alone is blocked,
                # while 2 distinct failing guests are allowed.
                ctx._last_warp_rotation = time.monotonic() - 90.0
                ctx._warp_fail_jobs.clear()
                self.assertFalse(ctx.rotate_youtube_proxy(root, 'g1' * 16))  # 1st guest alone blocked
                self.assertTrue(ctx.rotate_youtube_proxy(root, 'g2' * 16))   # 2nd distinct guest allowed

    def test_media_output_options_whitelist_and_prepack_photos_zip_guards(self):
        import yt_dlp

        for mode, q in (('video', 720), ('audio', 320)):
            opts = media_mod.output_options(Path('/tmp'), q, mode, '20M', 'YouTube', embed_cover=(mode == 'audio'))
            self.assertIn('ffmpeg_i:-protocol_whitelist file,pipe', opts)
            _, _, _, parsed = yt_dlp.parse_options(opts)
            self.assertEqual(parsed['postprocessor_args'].get('ffmpeg_i'), ['-protocol_whitelist', 'file,pipe'])

        # prepack_photos_zip enforces MIN_FREE_BYTES before creating tmp file
        with tempfile.TemporaryDirectory() as tmp:
            jdir = Path(tmp)
            (jdir / 'photo-0.jpg').write_bytes(b'jpegdata')
            fake_usage = types.SimpleNamespace(total=100, used=90, free=10)
            with patch.object(media_mod.shutil, 'disk_usage', return_value=fake_usage):
                res = media_mod.prepack_photos_zip(jdir, 1, min_free_bytes=1024)
            self.assertIsNone(res)
            self.assertEqual(list(jdir.glob('photos.zip*')), [])

            # Per-job lock serializes concurrent calls so zip is built once cleanly
            results = []
            errors = []
            def worker():
                try:
                    results.append(media_mod.prepack_photos_zip(jdir, 1, min_free_bytes=0))
                except Exception as exc:
                    errors.append(exc)
            threads = [threading.Thread(target=worker) for _ in range(4)]
            for t in threads:
                t.start()
            for t in threads:
                t.join(timeout=5)
            self.assertEqual(errors, [])
            self.assertEqual(len(results), 4)
            self.assertTrue(all(r == jdir / 'photos.zip' for r in results))

    def test_instagram_photos_whitelists_caps_music_probe_and_semaphore(self):
        with tempfile.TemporaryDirectory() as tmp:
            jdir = Path(tmp)
            img = jdir / 'photo-0.jpg'
            img.write_bytes(b'\x89PNG\r\n\x1a\nfake')

            # 1) Rejects > 12000 axis and > 40_000_000 pixels, AND passes -protocol_whitelist to ffprobe
            probed_cmds = []
            for w, h in ((12001, 100), (7000, 7000)):
                def fake_probe(cmd, **_kw):
                    probed_cmds.append(list(cmd))
                    return MagicMock(returncode=0, stdout=json.dumps({'streams': [{'codec_name': 'mjpeg', 'width': w, 'height': h}]}))
                with patch('linkten.instagram_photos.subprocess.run', side_effect=fake_probe):
                    with self.assertRaises(ValueError):
                        instagram_photos._verify_photo('/tools', img, 0)
            self.assertIn('-protocol_whitelist', probed_cmds[0])
            self.assertEqual(probed_cmds[0][probed_cmds[0].index('-protocol_whitelist') + 1], 'file,pipe')

            # 2) Normalization acquires ctx.ffmpeg_semaphore and puts -protocol_whitelist before -i
            sem = MagicMock()
            sem.__enter__ = MagicMock(return_value=None)
            sem.__exit__ = MagicMock(return_value=False)
            fake_ctx = types.SimpleNamespace(ffmpeg_semaphore=sem)
            ff_cmds = []
            probe_seq = iter([
                MagicMock(returncode=0, stdout=json.dumps({'streams': [{'codec_name': 'png', 'width': 800, 'height': 600}]})),
                MagicMock(returncode=0, stdout=json.dumps({'streams': [{'codec_name': 'mjpeg', 'width': 800, 'height': 600}]})),
            ])
            def fake_norm_run(cmd):
                ff_cmds.append(list(cmd))
                Path(cmd[-1]).write_bytes(b'\xff\xd8\xffnormalized')
            with patch('linkten.instagram_photos.subprocess.run', side_effect=lambda *a, **k: next(probe_seq)):
                info = instagram_photos._verify_photo('/tools', img, 0, run=fake_norm_run, ctx=fake_ctx)
            self.assertEqual(info['width'], 800)
            sem.__enter__.assert_called_once()
            self.assertEqual(ff_cmds[0][ff_cmds[0].index('-i') - 2:ff_cmds[0].index('-i')], ['-protocol_whitelist', 'file,pipe'])

            # 3) download_photo_music rejects non-audio file via guarded ffprobe and unlinks it
            def fake_dl_music(cmd):
                (jdir / 'photo-music.mp3').write_bytes(b'not-audio')
            bad_probe = MagicMock(returncode=0, stdout=json.dumps({'streams': [{'codec_type': 'video', 'codec_name': 'h264'}]}))
            with patch('linkten.instagram_photos.subprocess.run', return_value=bad_probe) as sp:
                with self.assertRaises(ValueError):
                    instagram_photos.download_photo_music(
                        {'url': 'https://cdn.example/m.mp3', 'ext': 'mp3'}, jdir, ['yt-dlp', '--', 'https://ig/p/1'], fake_dl_music, tools='/tools',
                    )
            probe_cmd = sp.call_args[0][0]
            self.assertIn('-protocol_whitelist', probe_cmd)
            self.assertFalse((jdir / 'photo-music.mp3').exists())

            # 4) render_photo_video puts -protocol_whitelist file,pipe immediately before EVERY file -i (including music_file)
            (jdir / 'photo-0.jpg').write_bytes(b'\xff\xd8\xffimg')
            (jdir / 'photo-music.mp3').write_bytes(b'ID3music')
            render_cmds = []
            def fake_render_run(cmd):
                render_cmds.append(list(cmd))
                Path(cmd[-1]).write_bytes(b'rendered-mp4')

            def fake_ffprobe_render(cmd, **_kw):
                cmd_s = ' '.join(cmd)
                self.assertIn('-protocol_whitelist file,pipe', cmd_s)
                if 'codec_name,width,height' in cmd_s:
                    return MagicMock(returncode=0, stdout=json.dumps({'streams': [{'codec_name': 'mjpeg', 'width': 720, 'height': 1280}]}))
                if 'codec_type,codec_name' in cmd_s:
                    return MagicMock(returncode=0, stdout=json.dumps({'streams': [{'codec_type': 'audio', 'codec_name': 'mp3'}], 'format': {'duration': '10.0'}}))
                return MagicMock(returncode=0, stdout='10.0\n')

            with patch('linkten.instagram_photos.subprocess.run', side_effect=fake_ffprobe_render):
                instagram_photos.render_photo_video(
                    [{'thumbnails': [{'url': 'https://cdn.example/1.jpg'}]}],
                    {'url': 'https://cdn.example/m.mp3', 'ext': 'mp3'},
                    jdir, ['yt-dlp', '--', 'https://ig/p/1'], '/tools', fake_render_run,
                )
            mux_cmd = render_cmds[-1]
            i_indices = [idx for idx, tok in enumerate(mux_cmd) if tok == '-i']
            self.assertEqual(len(i_indices), 2)
            for idx in i_indices:
                self.assertEqual(mux_cmd[idx - 2:idx], ['-protocol_whitelist', 'file,pipe'], f'Missing whitelist before -i in {mux_cmd}')

    def test_spotify_media_repeats_protocol_whitelist_before_both_inputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            src = d / 'raw.m4a'
            src.write_bytes(b'audio')
            cov = d / 'cover.jpg'
            cov.write_bytes(b'\xff\xd8\xffcover')
            out = d / 'video.mp3'
            captured = []
            def fake_run(cmd):
                captured.append(list(cmd))
                Path(cmd[-1]).write_bytes(b'ID3tagged')
            ok = spotify_media.transcode_and_tag_spotify_mp3(
                src, out, {'title': 'Song', 'artist': 'Art'}, d, '/tools', fake_run, prefetched_cover=cov,
            )
            self.assertTrue(ok)
            cmd = captured[0]
            i_indices = [idx for idx, tok in enumerate(cmd) if tok == '-i']
            self.assertEqual(len(i_indices), 2)
            for idx in i_indices:
                self.assertEqual(cmd[idx - 2:idx], ['-protocol_whitelist', 'file,pipe'])

    def test_ios_media_ffprobe_whitelist_format_id_regex_and_watermark_path(self):
        self.assertTrue(ios_media.WATERMARK_PNG.is_file())
        self.assertEqual(ios_media.WATERMARK_PNG, Path(ios_media.__file__).resolve().parent.parent / 'static' / 'watermark-linkten.png')

        # Tightened _join_format_ids rejects leading '-' or '.'
        self.assertEqual(ios_media._join_format_ids(['137', '140']), '137+140')
        self.assertIsNone(ios_media._join_format_ids(['-bad', '140']))
        self.assertIsNone(ios_media._join_format_ids(['.hidden']))
        self.assertIsNone(ios_media._join_format_ids(['137', '--exec']))

        with patch('linkten.ios_media.subprocess.run', return_value=MagicMock(stdout='{"streams":[]}')) as sp:
            ios_media.inspect_streams(Path('video.mp4'), '/tools')
        cmd = sp.call_args[0][0]
        self.assertIn('-protocol_whitelist', cmd)
        self.assertEqual(cmd[cmd.index('-protocol_whitelist') + 1], 'file,pipe')

    def test_media_pipeline_contracts_a_b_ffprobe_whitelists_cache_profile_and_terminal_ttl(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp)
            ctx = MagicMock()
            ctx.DATA = data
            ctx.SPOTIFY_CACHE_DIR = data
            ctx.FFMPEG = '/tools'
            ctx.YTDLP = '/usr/bin/yt-dlp'
            ctx.DENO = '/usr/bin/deno'
            ctx.MAX_BYTES = 2 * 1024 ** 3
            ctx.GUEST_DISK_BYTES = 300 * 1024 ** 3
            ctx.GUEST_MAX_DURATION = 900
            ctx.MEMBER_MAX_DURATION = 2700
            ctx.MIN_FREE_BYTES = 0
            ctx.TTL = 3600
            ctx.DOWNLOAD_RATE = '64M'
            ctx.ACTIVE = ('queued', 'inspecting', 'downloading', 'cancelling')
            ctx.IS_REMOTE_WORKER = False
            ctx.ENABLE_META_CACHE = True
            ctx.WORKER_COUNT = 2
            ctx.lock = threading.RLock()
            ctx.job_cv = threading.Condition(ctx.lock)
            ctx._meta_cache = {}
            ctx._meta_cache_lock = threading.Lock()
            ctx.ffmpeg_semaphore = threading.Semaphore(2)
            ctx._ephemeral_cookies = {}
            ctx._prewarms = {}
            ctx.jobs = {}
            ctx.time = time
            ctx.state = MagicMock()
            ctx.accounts = MagicMock()
            ctx.accounts.exists.return_value = True
            ctx.remote_worker = None
            ctx.Cancelled = type('Cancelled', (Exception,), {})
            ctx.DownloadError = type('DownloadError', (Exception,), {'__init__': lambda s, m, c='x': (Exception.__init__(s, m), setattr(s, 'code', c))[0]})
            ctx.TransientError = type('TransientError', (Exception,), {'__init__': lambda s, m, c='x': (Exception.__init__(s, m), setattr(s, 'code', c))[0]})
            ctx.SizeLimitError = type('SizeLimitError', (ValueError,), {})
            ctx.JoinPrompt = type('JoinPrompt', (ValueError,), {})
            ctx.PlusUpgradePrompt = type('PlusUpgradePrompt', (ValueError,), {})
            ctx.GuestSizeLimit = type('GuestSizeLimit', (ctx.SizeLimitError, ctx.JoinPrompt), {})
            ctx.check_job_access = lambda _j: None
            ctx.job_expired = lambda j: time.time() >= j.get('_expires_at', j.get('updated', 0) + ctx.TTL)
            ctx._grant_nginx_access = lambda *a, **k: None
            ctx._resolve_job_url = lambda j: j['url']
            ctx.reuse_metadata = lambda *a, **k: None
            ctx.reuse_output = lambda *a, **k: None
            ctx.reuse_images = lambda *a, **k: None
            ctx.command = lambda url, **kw: ['/usr/bin/yt-dlp', '--', url]
            ctx.oci_downloads = MagicMock()
            ctx.oci_downloads.upload.return_value = True
            register_media_pipeline(ctx)

            # --- Contract A: _upload_download marks _oci_ready & _oci_source_job_id; _complete_reused_download skips duplicate upload ---
            j1 = {'id': '1' * 32, 'owner': 'member:1', 'mode': 'video', 'title': 'T', 'timings': {}, '_started': time.monotonic()}
            d1 = data / j1['id']
            d1.mkdir()
            f1 = d1 / 'video.mp4'
            f1.write_bytes(b'data')
            ctx._upload_download(j1, f1, time.time() + 3600)
            self.assertTrue(j1.get('_oci_ready'))
            self.assertEqual(j1.get('_oci_source_job_id'), j1['id'])

            ctx.oci_downloads.upload.reset_mock()
            j2 = {'id': '2' * 32, 'owner': 'member:1', 'mode': 'video', 'title': 'T', 'timings': {}, '_started': time.monotonic(), '_oci_ready': True, '_oci_source_job_id': j1['id']}
            d2 = data / j2['id']
            d2.mkdir()
            ctx._complete_reused_download(j2, j2['id'], d2, {'size': 4, '_expires_at': time.time() + 3600})
            ctx.oci_downloads.upload.assert_not_called()
            ctx.oci_downloads.register_ref.assert_called_with(j2['id'], j1['id'])

            # --- Contract B1: Unverified preseeded spotify-track.json NEVER writes to spotify_cache.sqlite3 ---
            sp_unverified_id = '3' * 32
            d3 = data / sp_unverified_id
            d3.mkdir()
            (d3 / 'spotify-track.json').write_text(json.dumps({
                'kind': 'track', 'id': 'unverifiedTrackId01', 'title': 'Spoof', 'artist': 'Fake', 'duration': 100,
            }), encoding='utf-8')
            j3 = {
                'id': sp_unverified_id, 'owner': 'member:1', 'platform': 'Spotify',
                'url': 'https://open.spotify.com/track/unverifiedTrackId01', 'mode': 'audio', 'quality': 320,
                'audio_format': 'm4a', 'duration': 100, 'timings': {}, '_started': time.monotonic(),
            }
            ctx.jobs[sp_unverified_id] = j3
            ctx.run_process = lambda args, directory, timeout, jid: (directory / 'video.m4a').write_bytes(b'audio') or ''
            probe_cmds = []
            def fake_sp_probe(cmd, **kw):
                probe_cmds.append(list(cmd))
                return MagicMock(stdout='100.0\n')
            ctx.subprocess.run = fake_sp_probe
            with patch.object(spotify_media, 'match_spotify_candidates', return_value=[{'youtube_id': 'dQw4w9WgXcQ', 'url': 'https://www.youtube.com/watch?v=dQw4w9WgXcQ', 'title': 'Spoofed'}]), \
                 patch.object(spotify_media, 'spotify_source', return_value={'title': 'Spoofed', 'url': 'https://www.youtube.com/watch?v=dQw4w9WgXcQ'}), \
                 patch.object(spotify_media, 'download_spotify_cover', return_value=None):
                ctx._process_download(j3, sp_unverified_id, d3, time.monotonic())
            self.assertIsNone(spotify_media.get_cached_match(data, 'unverifiedTrackId01'))
            # Contract B2: guard_probe ALWAYS ran ffprobe with -protocol_whitelist file,pipe for Spotify!
            self.assertTrue(probe_cmds)
            self.assertIn('-protocol_whitelist', probe_cmds[-1])

            # Verified preseeded spotify-track.json DOES write to spotify_cache.sqlite3
            sp_verified_id = '4' * 32
            d4 = data / sp_verified_id
            d4.mkdir()
            (d4 / 'spotify-track.json').write_text(json.dumps({
                'kind': 'track', 'id': 'verifiedTrackId0001', 'title': 'Real', 'artist': 'Artist', 'duration': 100, 'verified': True,
            }), encoding='utf-8')
            j4 = dict(j3, id=sp_verified_id, url='https://open.spotify.com/track/verifiedTrackId0001', timings={})
            ctx.jobs[sp_verified_id] = j4
            with patch.object(spotify_media, 'match_spotify_candidates', return_value=[{'youtube_id': 'dQw4w9WgXcQ', 'url': 'https://www.youtube.com/watch?v=dQw4w9WgXcQ', 'title': 'Real'}]), \
                 patch.object(spotify_media, 'spotify_source', return_value={'title': 'Real', 'url': 'https://www.youtube.com/watch?v=dQw4w9WgXcQ'}), \
                 patch.object(spotify_media, 'download_spotify_cover', return_value=None):
                ctx._process_download(j4, sp_verified_id, d4, time.monotonic())
            self.assertIsNotNone(spotify_media.get_cached_match(data, 'verifiedTrackId0001'))

            # Unconfigured MagicMock SPOTIFY_CACHE_DIR falls back to ctx.DATA instead of creating MagicMock/
            ctx.SPOTIFY_CACHE_DIR = MagicMock(name='mock.SPOTIFY_CACHE_DIR')
            try:
                sp_guard_id = '8' * 32
                d8 = data / sp_guard_id
                d8.mkdir()
                (d8 / 'spotify-track.json').write_text(json.dumps({
                    'kind': 'track', 'id': 'verifiedGuardId0001', 'title': 'Guard', 'artist': 'Artist', 'duration': 100, 'verified': True,
                }), encoding='utf-8')
                j8 = dict(j3, id=sp_guard_id, url='https://open.spotify.com/track/verifiedGuardId0001', timings={})
                ctx.jobs[sp_guard_id] = j8
                with patch.object(spotify_media, 'match_spotify_candidates', return_value=[{'youtube_id': 'dQw4w9WgXcQ', 'url': 'https://www.youtube.com/watch?v=dQw4w9WgXcQ', 'title': 'Guard'}]), \
                     patch.object(spotify_media, 'spotify_source', return_value={'title': 'Guard', 'url': 'https://www.youtube.com/watch?v=dQw4w9WgXcQ'}), \
                     patch.object(spotify_media, 'download_spotify_cover', return_value=None):
                    ctx._process_download(j8, sp_guard_id, d8, time.monotonic())
                self.assertIsNotNone(spotify_media.get_cached_match(data, 'verifiedGuardId0001'))
                self.assertFalse(Path('MagicMock').exists())
            finally:
                ctx.SPOTIFY_CACHE_DIR = data

            # --- Contract B2: Guest job with spoofed short duration is still caught by guard_probe ffprobe ---
            g_id = '5' * 32
            d5 = data / g_id
            d5.mkdir()
            jg = {
                'id': g_id, 'owner': 'guest:spoof', 'platform': 'YouTube',
                'url': 'https://www.youtube.com/watch?v=dQw4w9WgXcQ', 'mode': 'video', 'quality': 720,
                'duration': 60, 'timings': {}, '_started': time.monotonic(),
            }
            ctx.jobs[g_id] = jg
            ctx.run_process = lambda args, directory, timeout, jid: (directory / 'video.mp4').write_bytes(b'video') or ''
            ctx.subprocess.run = lambda cmd, **kw: MagicMock(stdout='1200.0\n')
            with self.assertRaises(ctx.JoinPrompt):
                ctx._process_download(jg, g_id, d5, time.monotonic())

            # --- _meta_cache separates 'fast' (visionos) from 'std' ---
            ctx._meta_cache.clear()
            fast_meta = json.dumps({'title': 'FastOnly', 'duration': 10, 'formats': [{'height': 720, 'vcodec': 'avc1', 'acodec': 'aac'}]})
            std_meta = json.dumps({'title': 'StdWithSubs', 'duration': 10, 'formats': [{'height': 1080, 'vcodec': 'avc1', 'acodec': 'aac'}], 'subtitles': {'en': [{'name': 'English'}]}})
            j_fast = {'id': '6' * 32, 'owner': 'member:1', 'platform': 'YouTube', 'url': 'https://www.youtube.com/watch?v=dQw4w9WgXcQ', '_cache_key': 'YouTube:dQw4w9WgXcQ', 'auto_prepare': True, 'requested_quality': 720, 'mode': 'audio', 'timings': {}, '_started': time.monotonic()}
            j_std = {'id': '7' * 32, 'owner': 'member:1', 'platform': 'YouTube', 'url': 'https://www.youtube.com/watch?v=dQw4w9WgXcQ', '_cache_key': 'YouTube:dQw4w9WgXcQ', 'auto_prepare': False, 'mode': 'video', 'timings': {}, '_started': time.monotonic()}
            (data / j_fast['id']).mkdir()
            (data / j_std['id']).mkdir()
            inspect_calls = []
            def fake_inspect_run(args, directory, timeout, jid):
                inspect_calls.append(list(args))
                return fast_meta if 'visionos' in ' '.join(args) else std_meta
            ctx.run_process = fake_inspect_run
            ctx.process = lambda *_a, **_k: None
            ctx._process_inspect(j_fast, j_fast['id'], data / j_fast['id'], time.monotonic())
            ctx._process_inspect(j_std, j_std['id'], data / j_std['id'], time.monotonic())
            self.assertEqual(len(inspect_calls), 2)
            self.assertEqual(j_std['title'], 'StdWithSubs')
            self.assertTrue(j_std['subtitles'])

            # --- Cleaner sweep evicts error/cancelled jobs after 300s (not 3600s) ---
            now = time.time()
            old_err = '8' * 32
            old_cancel = '9' * 32
            fresh_complete = 'a' * 32
            ctx.jobs.clear()
            ctx.jobs[old_err] = {'id': old_err, 'owner': 'member:1', 'status': 'error', 'updated': now - 350}
            ctx.jobs[old_cancel] = {'id': old_cancel, 'owner': 'member:1', 'status': 'cancelled', 'updated': now - 350}
            ctx.jobs[fresh_complete] = {'id': fresh_complete, 'owner': 'member:1', 'status': 'complete', 'updated': now - 350, '_expires_at': now + 3000}
            ctx.last_sub_reconcile = now
            ctx.last_maintenance = now
            ctx.sweep_expired_data()
            self.assertNotIn(old_err, ctx.jobs)
            self.assertNotIn(old_cancel, ctx.jobs)
            self.assertIn(fresh_complete, ctx.jobs)


class AvatarImageBombHardeningTests(unittest.TestCase):
    def test_avatar_limits_and_pillow_checks_before_load(self):
        self.assertEqual(avatar_media.AVATAR_MAX_PIXELS, 16_000_000)
        self.assertEqual(avatar_media.AVATAR_MAX_DIMENSION, 6000)

        open_calls = []
        load_called = []

        class FakeImg:
            def __init__(self, w, h):
                self.width = w
                self.height = h
                self.mode = 'RGB'
                self.info = {}

            def __enter__(self):
                return self

            def __exit__(self, *_a):
                return False

            def load(self):
                load_called.append(True)

        fake_image_mod = types.ModuleType('PIL.Image')
        fake_image_mod.MAX_IMAGE_PIXELS = 0

        def make_pil(w, h):
            def fake_open(stream, formats=None):
                open_calls.append(formats)
                return FakeImg(w, h)
            fake_image_mod.open = fake_open
            fake_pil = types.ModuleType('PIL')
            fake_pil.Image = fake_image_mod
            fake_pil.ImageOps = MagicMock()
            return {'PIL': fake_pil, 'PIL.Image': fake_image_mod, 'PIL.ImageOps': fake_pil.ImageOps}

        # Oversized single axis (6001x100) rejected BEFORE img.load()
        with patch.dict(sys.modules, make_pil(6001, 100)):
            with self.assertRaises(ValueError):
                avatar_media._encode_with_pillow(b'fake')
        self.assertEqual(open_calls[-1], ['JPEG', 'PNG', 'WEBP', 'GIF'])
        self.assertEqual(load_called, [])
        self.assertEqual(fake_image_mod.MAX_IMAGE_PIXELS, 16_000_000)

        # Oversized total pixels (4001x4001 > 16M) rejected BEFORE img.load()
        with patch.dict(sys.modules, make_pil(4001, 4001)):
            with self.assertRaises(ValueError):
                avatar_media._encode_with_pillow(b'fake')
        self.assertEqual(load_called, [])

    def test_avatar_ffprobe_fails_closed_and_ffmpeg_uses_semaphore(self):
        # Missing ffprobe -> fails closed
        with patch('linkten.avatar_media._resolve_tool', return_value=None):
            with self.assertRaises(ValueError):
                avatar_media._check_dimensions_with_ffprobe(Path('a.png'))

        # Non-zero exit -> fails closed
        with patch('linkten.avatar_media._resolve_tool', return_value='/usr/bin/ffprobe'), \
             patch('linkten.avatar_media.subprocess.run', return_value=MagicMock(returncode=1, stdout='')):
            with self.assertRaises(ValueError):
                avatar_media._check_dimensions_with_ffprobe(Path('a.png'))

        # OSError -> fails closed
        with patch('linkten.avatar_media._resolve_tool', return_value='/usr/bin/ffprobe'), \
             patch('linkten.avatar_media.subprocess.run', side_effect=OSError('exec fail')):
            with self.assertRaises(ValueError):
                avatar_media._check_dimensions_with_ffprobe(Path('a.png'))

        # Unparseable/empty stdout -> fails closed
        with patch('linkten.avatar_media._resolve_tool', return_value='/usr/bin/ffprobe'), \
             patch('linkten.avatar_media.subprocess.run', return_value=MagicMock(returncode=0, stdout='not-dims\n')):
            with self.assertRaises(ValueError):
                avatar_media._check_dimensions_with_ffprobe(Path('a.png'))

        # 6001x100 rejected
        with patch('linkten.avatar_media._resolve_tool', return_value='/usr/bin/ffprobe'), \
             patch('linkten.avatar_media.subprocess.run', return_value=MagicMock(returncode=0, stdout='6001x100\n')):
            with self.assertRaises(ValueError):
                avatar_media._check_dimensions_with_ffprobe(Path('a.png'))

        # Semaphore gates ffmpeg call
        sem_mock = MagicMock()
        sem_mock.__enter__ = MagicMock(return_value=None)
        sem_mock.__exit__ = MagicMock(return_value=False)

        def fake_run(cmd, **_kw):
            if 'ffprobe' in os.path.basename(cmd[0]).lower():
                return MagicMock(returncode=0, stdout='512x512\n')
            Path(cmd[-1]).write_bytes(b'RIFF1234WEBP' + b'0' * 16)
            return MagicMock(returncode=0, stdout=b'', stderr=b'')

        with patch('linkten.avatar_media._AVATAR_FFMPEG_SEM', sem_mock), \
             patch('linkten.avatar_media._resolve_tool', side_effect=lambda name, ffmpeg_dir='': f'/usr/bin/{name}'), \
             patch('linkten.avatar_media.subprocess.run', side_effect=fake_run):
            avatar_media._encode_with_ffmpeg(b'\xff\xd8\xff' + b'0' * 32, 'jpg')
        sem_mock.__enter__.assert_called_once()


class UrlValidationAndThreadsMediaTests(unittest.TestCase):
    def test_validate_url_hardening(self):
        fake_addr = [(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('93.184.216.34', 443))]
        with patch.object(main_app.socket, 'getaddrinfo', return_value=fake_addr):
            # Reject '@' in netloc (including empty userinfo)
            for bad in (
                'https://@www.youtube.com/watch?v=dQw4w9WgXcQ',
                'https://evil.com@www.youtube.com/watch?v=dQw4w9WgXcQ',
                # Reject . and .. segments raw or percent-encoded
                'https://www.youtube.com/./watch?v=dQw4w9WgXcQ',
                'https://www.youtube.com/../watch?v=dQw4w9WgXcQ',
                'https://www.reddit.com/r/python/comments/abc123/../secret',
                'https://www.reddit.com/r/python/comments/abc123/%2e%2e/secret',
                'https://www.reddit.com/r/python/comments/abc123/%2e/x',
                # Reject encoded path separators %2f / %5c
                'https://www.reddit.com/r/python/comments/abc123/foo%2fbar',
                'https://www.reddit.com/r/python/comments/abc123/foo%5cbar',
                'https://www.reddit.com/r/python/comments/abc123/foo%2Fbar',
                # SoundCloud /sets/ and feed tabs rejected
                'https://soundcloud.com/artist/sets/my-playlist',
                'https://soundcloud.com/artist/tracks',
                'https://soundcloud.com/artist/likes',
                'https://soundcloud.com/artist/reposts',
                'https://soundcloud.com/artist/albums',
                'https://soundcloud.com/artist/sets',
                'https://soundcloud.com/artist/popular-tracks',
                'https://soundcloud.com/artist/following',
                'https://soundcloud.com/artist/followers',
                'https://soundcloud.com/artist/comments',
                # X /video/<N> outside 1..8 rejected
                'https://x.com/user/status/1234567890/video/0',
                'https://x.com/user/status/1234567890/video/9',
                'https://x.com/user/status/1234567890/video/99',
            ):
                with self.subTest(bad=bad):
                    with self.assertRaises(ValueError):
                        main_app.validate_url(bad)

            # Valid URLs remain accepted
            for good, expected_platform in (
                ('https://soundcloud.com/artist-name/my-song-2026', 'SoundCloud'),
                ('https://on.soundcloud.com/AbCd1234', 'SoundCloud'),
                ('https://x.com/user/status/1234567890/video/1', 'X'),
                ('https://x.com/user/status/1234567890/video/8', 'X'),
            ):
                with self.subTest(good=good):
                    _, plat = main_app.validate_url(good)
                    self.assertEqual(plat, expected_platform)

    def test_threads_media_fails_closed_and_validates_extracted_og_urls(self):
        # _is_safe_https_host must NOT fail open for non-allowlisted hosts when socket_mod is None!
        with patch('linkten.network_guard.socket.getaddrinfo', return_value=[(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('127.0.0.1', 443))]):
            self.assertFalse(threads_media._is_safe_https_host('https://internal-evil.example/video.mp4'))
        with patch('linkten.network_guard.socket.getaddrinfo', side_effect=socket.gaierror('nxdomain')):
            self.assertFalse(threads_media._is_safe_https_host('https://nonexistent.invalid/video.mp4'))

        # fetch_threads_metadata validates og:video / og:image and drops unsafe SSRF URLs
        html_body = (
            '<html><head>'
            '<meta property="og:title" content="Threads Post">'
            '<meta property="og:video" content="https://169.254.169.254/latest/meta-data/">'
            '<meta property="og:image" content="https://scontent.cdninstagram.com/pic.jpg">'
            '</head></html>'
        )

        class FakeResp:
            def __enter__(self):
                return self
            def __exit__(self, *_a):
                return False
            def read(self, _n=-1):
                return html_body.encode('utf-8')

        def fake_validate(url):
            if '169.254.169.254' in url:
                raise ValueError('blocked')
            return ['93.184.216.34']

        fake_opener = MagicMock()
        fake_opener.open.return_value = FakeResp()
        with patch('linkten.threads_media.urllib.request.build_opener', return_value=fake_opener):
            found = threads_media.fetch_threads_metadata('https://www.threads.net/@user/post/abc123', fake_validate)
        self.assertEqual(found.get('title'), 'Threads Post')
        self.assertNotIn('video', found)
        self.assertEqual(found.get('image'), 'https://scontent.cdninstagram.com/pic.jpg')


if __name__ == '__main__':
    unittest.main()
