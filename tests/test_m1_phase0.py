"""Automated regression suite for Milestone M1 Phase 0 fixes."""
import importlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
import threading
import time
import unittest
from unittest.mock import MagicMock, patch

from linkten.accounts import Accounts
from linkten.job_state import JobQueue, JobState
from linkten.remote_client import RemoteWorkerClient


def _assert_lock_unlocked_from_other_thread(test_case, lock):
    """Verify lock is not held by the calling thread by acquiring it from a helper thread."""
    acquired = [False]

    def probe():
        got = lock.acquire(blocking=False)
        acquired[0] = got
        if got:
            lock.release()

    t = threading.Thread(target=probe)
    t.start()
    t.join(timeout=2.0)
    test_case.assertTrue(acquired[0], 'Expected ctx.lock to be unlocked during blocking I/O')


class _BaseM1TestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault('SESSION_SECRET', 'test-only-m1')
        os.environ.setdefault('DATA_DIR', tempfile.mkdtemp())
        with patch('threading.Thread.start'):
            cls.app = importlib.import_module('linkten.app')

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.store = Accounts(self.root / 'members.sqlite3')
        self.owner = self.store.create('m1owner@example.invalid', 'm1-test-password-1', True)
        self.jobs = {}
        self.state = JobState(self.root / 'jobs.sqlite3')
        self.queue = JobQueue(self.jobs, self.state)
        for name, value in [
            ('accounts', self.store),
            ('DATA', self.root),
            ('jobs', self.jobs),
            ('state', self.state),
            ('work', self.queue),
            ('NGINX_ACCEL', False),
            ('MEMBERS_ADMIN_KEY', 'test-admin-m1'),
            ('_ephemeral_cookies', {}),
            ('_prewarms', {}),
            ('_last_warp_rotation', None),
            ('_retire_primary_extractor', False),
            ('_extractor_gen', 0),
        ]:
            p = patch.object(self.app, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.client = self.app.app.test_client()


class ExtensionOriginFailClosedTests(_BaseM1TestCase):
    def _login_web(self, ip='198.51.100.10'):
        res = self.client.post(
            '/indir/api/login',
            json=dict(email='m1owner@example.invalid', password='m1-test-password-1', remember=True),
            environ_overrides=dict(REMOTE_ADDR=ip),
        )
        self.assertEqual(res.status_code, 200)
        return res

    def test_empty_extension_ids_fails_closed_across_all_endpoints(self):
        ext_origin = 'chrome-extension://' + 'a' * 32
        with patch.object(self.app, 'EXTENSION_IDS', frozenset()):
            with self.app.app.test_request_context('/indir/api/session', headers={'Origin': ext_origin}):
                self.assertFalse(self.app.is_allowed_extension_origin(ext_origin))
                self.assertFalse(self.app.is_extension_request())

            # Origin chrome-extension://... rejected on POST when EXTENSION_IDS is empty
            ext_client = self.app.app.test_client()
            res = ext_client.post(
                '/indir/api/login',
                json=dict(email='m1owner@example.invalid', password='m1-test-password-1', remember=True),
                headers={'Origin': ext_origin, 'Sec-Fetch-Site': 'cross-site'},
                environ_overrides=dict(REMOTE_ADDR='198.51.100.21'),
            )
            self.assertEqual(res.status_code, 403)

            # Header-only without Origin does NOT get session_token on /api/login, /api/register, or /api/auth/google
            hdr_login = self.app.app.test_client().post(
                '/indir/api/login',
                json=dict(email='m1owner@example.invalid', password='m1-test-password-1', remember=True),
                headers={'X-Linkten-Client': 'chrome-extension', 'Sec-Fetch-Site': 'same-origin'},
                environ_overrides=dict(REMOTE_ADDR='198.51.100.22'),
            )
            self.assertEqual(hdr_login.status_code, 200)
            self.assertNotIn('session_token', hdr_login.json)

            code = self.store.create_email_code('m1new@example.invalid', 'register')
            hdr_reg = self.app.app.test_client().post(
                '/indir/api/register',
                json=dict(email='m1new@example.invalid', password='m1-test-password-1', code=code, remember=True),
                headers={'X-Akis-Client': 'chrome-extension', 'Sec-Fetch-Site': 'same-origin'},
                environ_overrides=dict(REMOTE_ADDR='198.51.100.23'),
            )
            self.assertEqual(hdr_reg.status_code, 201)
            self.assertNotIn('session_token', hdr_reg.json)

            fake_resp = io.BytesIO(json.dumps({
                'aud': self.app.GOOGLE_CLIENT_ID,
                'sub': 'g-sub-1',
                'email': 'guser@example.com',
                'email_verified': 'true',
                'name': 'G User',
            }).encode('utf-8'))
            with patch.object(self.app.urllib.request, 'urlopen', return_value=fake_resp):
                hdr_google = self.app.app.test_client().post(
                    '/indir/api/auth/google',
                    json=dict(credential='fake-id-token'),
                    headers={'X-Linkten-Client': 'chrome-extension', 'Sec-Fetch-Site': 'same-origin'},
                    environ_overrides=dict(REMOTE_ADDR='198.51.100.24'),
                )
            self.assertEqual(hdr_google.status_code, 200)
            self.assertNotIn('session_token', hdr_google.json)

            # X-Linkten-Session / X-Akis-Session does NOT authenticate without allowlisted Origin
            web_tok = self.store.issue_session(self.owner, remember=True)
            anon = self.app.app.test_client()
            self.assertFalse(anon.get(
                '/indir/api/session',
                headers={'X-Linkten-Client': 'chrome-extension', 'X-Linkten-Session': web_tok},
            ).json['authenticated'])
            self.assertFalse(anon.get(
                '/indir/api/session',
                headers={'Origin': ext_origin, 'X-Akis-Session': web_tok},
            ).json['authenticated'])

            # /retry with ephemeral_cookies and >4096 bytes blocked when not allowlisted extension
            self._login_web('198.51.100.25')
            jid = 'a' * 32
            self.jobs[jid] = dict(
                id=jid, owner='member:' + self.owner, status='error', platform='YouTube',
                url='https://www.youtube.com/watch?v=jNQXAC9IVRw', quality='best',
                updated=time.time(), timings={},
            )
            retry_cookie = self.client.post(
                f'/indir/api/jobs/{jid}/retry',
                json=dict(ephemeral_cookies='.youtube.com\tTRUE\t/\tTRUE\t1999999999\tSID\tabc', ephemeral_confirm=True),
                headers={'X-Linkten-Client': 'chrome-extension'},
            )
            self.assertEqual(retry_cookie.status_code, 403)

            big_payload = json.dumps({'ephemeral_cookies': 'x' * 5000, 'ephemeral_confirm': True})
            retry_big = self.client.post(
                f'/indir/api/jobs/{jid}/retry',
                data=big_payload,
                content_type='application/json',
                headers={'X-Linkten-Client': 'chrome-extension'},
            )
            self.assertEqual(retry_big.status_code, 413)

    def test_populated_extension_ids_allows_only_allowlisted_origin_and_caps_retry_at_64k(self):
        good_id = 'a' * 32
        bad_id = 'b' * 32
        good_origin = 'chrome-extension://' + good_id
        bad_origin = 'chrome-extension://' + bad_id
        with patch.object(self.app, 'EXTENSION_IDS', frozenset({good_id})):
            ext_client = self.app.app.test_client()
            # Wrong extension ID -> 403
            bad_login = ext_client.post(
                '/indir/api/login',
                json=dict(email='m1owner@example.invalid', password='m1-test-password-1', remember=True),
                headers={'Origin': bad_origin, 'Sec-Fetch-Site': 'cross-site'},
                environ_overrides=dict(REMOTE_ADDR='198.51.100.31'),
            )
            self.assertEqual(bad_login.status_code, 403)

            # Allowlisted extension ID -> 200 + session_token
            good_login = ext_client.post(
                '/indir/api/login',
                json=dict(email='m1owner@example.invalid', password='m1-test-password-1', remember=True),
                headers={'Origin': good_origin, 'Sec-Fetch-Site': 'cross-site'},
                environ_overrides=dict(REMOTE_ADDR='198.51.100.32'),
            )
            self.assertEqual(good_login.status_code, 200)
            tok = good_login.json['session_token']
            self.assertTrue(bool(tok))

            # Header-only without Origin still rejected, with allowlisted Origin accepted
            hdr_only = self.app.app.test_client()
            self.assertFalse(hdr_only.get(
                '/indir/api/session',
                headers={'X-Linkten-Client': 'chrome-extension', 'X-Linkten-Session': tok},
            ).json['authenticated'])
            self.assertTrue(hdr_only.get(
                '/indir/api/session',
                headers={'Origin': good_origin, 'X-Linkten-Session': tok},
            ).json['authenticated'])

            # /retry up to 64KB succeeds (202), >65536 rejected (413)
            jid = 'c' * 32
            self.jobs[jid] = dict(
                id=jid, owner='member:' + self.owner, status='error', platform='YouTube',
                url='https://www.youtube.com/watch?v=jNQXAC9IVRw', quality='best',
                updated=time.time(), timings={},
            )
            cookie_val = 'v' * 10000
            cookie_line = f'.youtube.com\tTRUE\t/\tTRUE\t1999999999\tSID\t{cookie_val}'
            ok_retry = hdr_only.post(
                f'/indir/api/jobs/{jid}/retry',
                json=dict(ephemeral_cookies=cookie_line, ephemeral_confirm=True),
                headers={'Origin': good_origin, 'X-Linkten-Session': tok, 'Sec-Fetch-Site': 'cross-site'},
            )
            self.assertEqual(ok_retry.status_code, 202)

            too_big_body = json.dumps({'ephemeral_cookies': 'x' * 70000, 'ephemeral_confirm': True})
            over_retry = hdr_only.post(
                f'/indir/api/jobs/{jid}/retry',
                data=too_big_body,
                content_type='application/json',
                headers={'Origin': good_origin, 'X-Linkten-Session': tok, 'Sec-Fetch-Site': 'cross-site'},
            )
            self.assertEqual(over_retry.status_code, 413)


class CtxLockDecouplingTests(_BaseM1TestCase):
    def test_sweep_expired_data_calls_remote_cleanup_and_exists_outside_ctx_lock(self):
        jid = '1' * 32
        (self.root / jid).mkdir(exist_ok=True)
        self.jobs[jid] = dict(
            id=jid, owner='member:' + self.owner, status='complete',
            updated=time.time() - 7200, _expires_at=time.time() - 10, timings={},
        )
        seen = {'cleanup': False, 'exists': False}
        orig_exists = self.store.exists

        def check_exists(mid):
            _assert_lock_unlocked_from_other_thread(self, self.app.lock)
            seen['exists'] = True
            return orig_exists(mid)

        remote_stub = MagicMock()
        remote_stub.enabled.return_value = True

        def check_cleanup(job_id):
            _assert_lock_unlocked_from_other_thread(self, self.app.lock)
            seen['cleanup'] = True

        remote_stub.cleanup_job.side_effect = check_cleanup
        with patch.object(self.store, 'exists', side_effect=check_exists), \
             patch.object(self.app, 'remote_worker', remote_stub):
            self.app.sweep_expired_data()

        self.assertTrue(seen['exists'])
        self.assertTrue(seen['cleanup'])
        self.assertNotIn(jid, self.jobs)

    def test_account_delete_calls_remote_cleanup_outside_ctx_lock(self):
        res = self.client.post(
            '/indir/api/login',
            json=dict(email='m1owner@example.invalid', password='m1-test-password-1', remember=False),
            environ_overrides=dict(REMOTE_ADDR='198.51.100.41'),
        )
        self.assertEqual(res.status_code, 200)
        jid = '2' * 32
        (self.root / jid).mkdir(exist_ok=True)
        self.jobs[jid] = dict(
            id=jid, owner='member:' + self.owner, status='ready',
            updated=time.time(), timings={},
        )
        called = []
        remote_stub = MagicMock()
        remote_stub.enabled.return_value = True

        def check_cleanup(job_id):
            _assert_lock_unlocked_from_other_thread(self, self.app.lock)
            called.append(job_id)

        remote_stub.cleanup_job.side_effect = check_cleanup
        with patch.object(self.app, 'remote_worker', remote_stub):
            del_res = self.client.post(
                '/indir/api/account/delete',
                json=dict(password='m1-test-password-1', confirm='SIL'),
            )
        self.assertEqual(del_res.status_code, 200)
        self.assertEqual(called, [jid])

    def test_remote_client_run_job_cancel_releases_ctx_lock_before_network_and_oci_calls(self):
        jid = '3' * 32
        job = dict(
            id=jid, owner='member:' + self.owner, status='downloading',
            media_type='video', ext='mp4', mode='video', cancel_requested=True,
            timings={}, _started=time.monotonic(),
        )
        self.jobs[jid] = job
        (self.root / jid).mkdir(exist_ok=True)
        events = []

        oci_stub = MagicMock()
        oci_stub.prepare_remote_upload.return_value = {'name': 'obj', 'write_url': 'https://oci.example/put', 'write_par_id': 'par1'}

        def check_abort(name, par_id):
            _assert_lock_unlocked_from_other_thread(self, self.app.lock)
            events.append(('abort', name, par_id))

        oci_stub.abort_remote_upload.side_effect = check_abort

        rc = RemoteWorkerClient('http://127.0.0.1:18200', 'tok-1', self.app.app.logger)

        def fake_req(method, path, payload=None, timeout=10.0):
            if method == 'POST' and path == '/worker/jobs':
                return 202, {'ok': True}
            if method == 'POST' and path == f'/worker/jobs/{jid}/cancel':
                _assert_lock_unlocked_from_other_thread(self, self.app.lock)
                events.append(('cancel', jid))
                return 200, {'ok': True}
            if method == 'DELETE':
                _assert_lock_unlocked_from_other_thread(self, self.app.lock)
                events.append(('delete', jid))
                return 200, {'ok': True}
            raise AssertionError(f'Unexpected request: {method} {path}')

        with patch.object(self.app, 'oci_downloads', oci_stub), \
             patch.object(rc, '_request_json', side_effect=fake_req):
            with self.assertRaises(self.app.Cancelled):
                rc.run_job(self.app, job, jid, self.root / jid, 'download')

        self.assertIn(('cancel', jid), events)
        self.assertIn(('abort', 'obj', 'par1'), events)

    def test_shortcut_archive_and_image_release_ctx_lock_before_io(self):
        self.client.post(
            '/indir/api/login',
            json=dict(email='m1owner@example.invalid', password='m1-test-password-1', remember=False),
            environ_overrides=dict(REMOTE_ADDR='198.51.100.42'),
        )
        jid = '4' * 32
        jdir = self.root / jid
        jdir.mkdir(exist_ok=True)
        (jdir / 'photo-0.jpg').write_bytes(b'jpeg-bytes-0')
        (jdir / 'photo-1.jpg').write_bytes(b'jpeg-bytes-1')
        self.jobs[jid] = dict(
            id=jid, owner='member:' + self.owner, status='complete', media_type='image',
            platform='Instagram', title='Photos', url='https://www.instagram.com/p/abc/',
            items=[dict(index=0, kind='image', size=12), dict(index=1, kind='image', size=12)],
            updated=time.time(), _expires_at=time.time() + 300, timings={},
        )
        seen = {'acl': False, 'send_zip': False, 'send_img': False}

        def check_acl(*args):
            _assert_lock_unlocked_from_other_thread(self, self.app.lock)
            seen['acl'] = True

        def check_send(ctx, accel_path, file_path, mime, inline, download_name, cache_control=None):
            _assert_lock_unlocked_from_other_thread(self, self.app.lock)
            if mime == 'application/zip':
                seen['send_zip'] = True
            else:
                seen['send_img'] = True
            return self.app.app.response_class(b'ok', mimetype=mime)

        with patch.object(self.app, '_grant_nginx_access', side_effect=check_acl), \
             patch.object(self.app, 'send_media_file', side_effect=check_send):
            arch_res = self.client.get(f'/indir/api/jobs/{jid}/archive')
            self.assertEqual(arch_res.status_code, 200)
            self.assertTrue((jdir / 'photos.zip').is_file())
            self.assertEqual(list(jdir.glob('photos.zip.*.tmp')), [])

            img_res = self.client.get(f'/indir/api/jobs/{jid}/items/0/file')
            self.assertEqual(img_res.status_code, 200)

        # Also check base64 path reads outside ctx.lock
        orig_read_bytes = Path.read_bytes
        read_unlocked = []

        def tracked_read_bytes(p_self):
            if p_self.name == 'photo-0.jpg':
                _assert_lock_unlocked_from_other_thread(self, self.app.lock)
                read_unlocked.append(p_self.name)
            return orig_read_bytes(p_self)

        with patch.object(Path, 'read_bytes', tracked_read_bytes):
            b64_res = self.client.get(f'/indir/api/jobs/{jid}/items/0/file?encoding=base64')
        self.assertEqual(b64_res.status_code, 200)
        self.assertEqual(read_unlocked, ['photo-0.jpg'])
        self.assertTrue(all(seen.values()), seen)

    def test_shortcut_image_defaults_missing_size_before_record_download(self):
        self.client.post(
            '/indir/api/login',
            json=dict(email='m1owner@example.invalid', password='m1-test-password-1', remember=False),
            environ_overrides=dict(REMOTE_ADDR='198.51.100.43'),
        )
        jid = '9' * 32
        jdir = self.root / jid
        jdir.mkdir(exist_ok=True)
        (jdir / 'photo-0.jpg').write_bytes(b'jpeg-bytes-99')
        self.jobs[jid] = dict(
            id=jid, owner='member:' + self.owner, status='complete', media_type='image',
            platform='Instagram', title='No Size Photo', url='https://www.instagram.com/p/nosize/',
            items=[dict(index=0, kind='image')],
            updated=time.time(), _expires_at=time.time() + 300, timings={},
        )
        with patch.object(
            self.app, 'send_media_file',
            side_effect=lambda ctx, accel, path, mime, inline, name, cache_control=None: self.app.app.response_class(b'ok', mimetype=mime),
        ):
            res = self.client.get(f'/indir/api/jobs/{jid}/items/0/file')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(self.jobs[jid]['size'], len(b'jpeg-bytes-99'))
        hist = self.store.history_item(self.owner, jid)
        self.assertIsNotNone(hist)
        self.assertEqual(hist['size'], len(b'jpeg-bytes-99'))


class WarpLockAndExtractorSafetyTests(_BaseM1TestCase):
    def test_stop_extractor_defers_retirement_while_extractor_lock_held(self):
        jid = '5' * 32
        jdir = self.root / jid
        jdir.mkdir(exist_ok=True)
        self.jobs[jid] = dict(
            id=jid, owner='member:' + self.owner, status='inspecting',
            cancel_requested=False, timings={},
        )

        class FakeWorker:
            def __init__(self, pid):
                self.pid = pid
                self.stdin = io.BytesIO()
                self.stdout = io.BytesIO(json.dumps({'returncode': 0, 'retire': False}).encode('utf-8') + b'\n')
            def poll(self):
                return None
            def wait(self):
                return 0

        worker_proc = FakeWorker(77777)
        killed = []
        entered_lock = threading.Event()
        stop_called = threading.Event()

        def fake_killpg(pid, sig):
            killed.append(pid)

        def fake_select(rlist, wlist, xlist, timeout=None):
            if not entered_lock.is_set():
                entered_lock.set()
                stop_called.wait(timeout=2.0)
            return (rlist, [], [])

        fake_py = self.root / 'fake-py'
        fake_py.write_text('', encoding='utf-8')

        with patch.object(self.app, 'YTDLP_WORKER_PYTHON', str(fake_py)), \
             patch.object(self.app, 'extractor_worker', worker_proc), \
             patch.object(self.app.os, 'killpg', side_effect=fake_killpg, create=True), \
             patch.object(self.app.signal, 'SIGKILL', 9, create=True), \
             patch('linkten.process_runner.select.select', side_effect=fake_select), \
             patch.object(self.app, 'warm_extractor'):
            def stopper():
                entered_lock.wait(timeout=2.0)
                self.app.stop_extractor()
                # Must NOT have killed active primary worker while lock is held!
                self.assertEqual(killed, [])
                self.assertTrue(self.app._retire_primary_extractor)
                stop_called.set()

            t = threading.Thread(target=stopper)
            t.start()
            self.app._exec_managed_process([self.app.YTDLP, '--', 'https://example.com'], jdir, 10, jid)
            t.join(timeout=2.0)

        # Retired cleanly when _exec_managed_process exited
        self.assertEqual(killed, [77777])
        self.assertIsNone(self.app.extractor_worker)
        self.assertFalse(self.app._retire_primary_extractor)

    def test_stop_extractor_during_extractor_lock_release_window_kills_worker_and_clears_flag(self):
        jid = 'a' * 32
        jdir = self.root / jid
        jdir.mkdir(exist_ok=True)
        self.jobs[jid] = dict(
            id=jid, owner='member:' + self.owner, status='inspecting',
            cancel_requested=False, timings={},
        )

        class FakeWorker:
            def __init__(self, pid):
                self.pid = pid
                self.stdin = io.BytesIO()
                self.stdout = io.BytesIO(json.dumps({'returncode': 0, 'retire': False}).encode('utf-8') + b'\n')
            def poll(self):
                return None
            def wait(self):
                return 0

        worker_proc = FakeWorker(77778)
        killed = []
        releasing_outer = threading.Event()
        stop_finished = threading.Event()
        armed = {'on': True}

        class TracingRLock:
            def __init__(self):
                self._lock = threading.RLock()
                self._owner = None
                self._depth = 0

            def acquire(self, blocking=True, timeout=-1):
                got = self._lock.acquire(blocking=blocking) if timeout == -1 else self._lock.acquire(blocking=blocking, timeout=timeout)
                if got:
                    self._owner = threading.get_ident()
                    self._depth += 1
                return got

            def release(self):
                if armed['on'] and self._owner == threading.get_ident() and self._depth == 1:
                    armed['on'] = False
                    releasing_outer.set()
                    stop_finished.wait(timeout=2.0)
                self._depth -= 1
                if self._depth == 0:
                    self._owner = None
                self._lock.release()

            def __enter__(self):
                self.acquire()
                return self

            def __exit__(self, exc_type, exc, tb):
                self.release()

        tracing_lock = TracingRLock()
        fake_py = self.root / 'fake-py'
        fake_py.write_text('', encoding='utf-8')
        stop_acquire_results = []

        def fake_killpg(pid, sig):
            killed.append(pid)

        with patch.object(self.app, 'YTDLP_WORKER_PYTHON', str(fake_py)), \
             patch.object(self.app, 'extractor_lock', tracing_lock), \
             patch.object(self.app, 'extractor_worker', worker_proc), \
             patch.object(self.app.os, 'killpg', side_effect=fake_killpg, create=True), \
             patch.object(self.app.signal, 'SIGKILL', 9, create=True), \
             patch('linkten.process_runner.select.select', side_effect=lambda r, w, x, t=None: (r, [], [])), \
             patch.object(self.app, 'warm_extractor'):
            def stopper():
                self.assertTrue(releasing_outer.wait(timeout=2.0))
                # Confirm lock is still held while Thread A is paused inside release()
                got = tracing_lock.acquire(blocking=False)
                stop_acquire_results.append(got)
                if got:
                    tracing_lock.release()
                self.app.stop_extractor()
                stop_finished.set()

            t = threading.Thread(target=stopper)
            t.start()
            self.app._exec_managed_process([self.app.YTDLP, '--', 'https://example.com'], jdir, 10, jid)
            t.join(timeout=2.0)

        self.assertEqual(stop_acquire_results, [False])
        self.assertEqual(killed, [77778])
        self.assertIsNone(self.app.extractor_worker)
        self.assertFalse(self.app._retire_primary_extractor)

    def test_primary_worker_generation_prevents_stale_reuse_and_protects_fresh_worker(self):
        jid = 'b' * 32
        jdir = self.root / jid
        jdir.mkdir(exist_ok=True)
        self.jobs[jid] = dict(
            id=jid, owner='member:' + self.owner, status='inspecting',
            cancel_requested=False, timings={},
        )

        class FakeWorker:
            def __init__(self, pid):
                self.pid = pid
                self.stdin = io.BytesIO()
                self.stdout = io.BytesIO(json.dumps({'returncode': 0, 'retire': False}).encode('utf-8') + b'\n')
            def poll(self):
                return None
            def wait(self):
                return 0

        old_worker = FakeWorker(77779)
        fresh_worker = FakeWorker(77780)
        killed = []
        fake_py = self.root / 'fake-py'
        fake_py.write_text('', encoding='utf-8')

        with patch.object(self.app, 'YTDLP_WORKER_PYTHON', str(fake_py)), \
             patch.object(self.app, 'extractor_worker', old_worker), \
             patch.object(self.app, '_extractor_gen', 1), \
             patch.object(self.app, '_retire_primary_extractor', False), \
             patch.object(self.app, '_start_extractor_proc', return_value=fresh_worker), \
             patch.object(self.app.os, 'killpg', side_effect=lambda pid, sig: killed.append(pid), create=True), \
             patch.object(self.app.signal, 'SIGKILL', 9, create=True), \
             patch('linkten.process_runner.select.select', side_effect=lambda r, w, x, t=None: (r, [], [])):
            old_worker._akis_gen = 0
            self.app._exec_managed_process([self.app.YTDLP, '--', 'https://example.com'], jdir, 10, jid)
            self.assertEqual(killed, [77779])
            self.assertIs(self.app.extractor_worker, fresh_worker)
            self.assertEqual(fresh_worker._akis_gen, 1)
            self.assertFalse(self.app._retire_primary_extractor)

    def test_warp_cooldown_and_max_one_rotation_for_all_youtube_error_codes(self):
        fake_warp = self.root / 'warp-cli'
        fake_warp.write_text('', encoding='utf-8')
        warp_calls = []

        class StatusResult:
            returncode = 0
            stdout = 'Status update: Connected\n'

        def fake_run(cmd, **kwargs):
            warp_calls.append(cmd)
            return StatusResult()

        ips = iter(['104.28.1.1', '104.28.1.2', '104.28.1.3', '104.28.1.4'])
        with patch.object(self.app, 'YOUTUBE_PROXY', 'socks5://127.0.0.1:40000'), \
             patch.object(self.app, 'WARP_CLI', str(fake_warp)), \
             patch.object(self.app, 'warp_exit_ip', side_effect=lambda h, p: next(ips, '104.28.1.9')), \
             patch.object(self.app.subprocess, 'run', side_effect=fake_run), \
             patch.object(self.app.time, 'sleep'):
            first = self.app.rotate_youtube_proxy()
            self.assertTrue(first)
            count_after_first = len(warp_calls)
            # Second call immediately within 60s global cooldown returns False without invoking warp-cli
            second = self.app.rotate_youtube_proxy()
            self.assertFalse(second)
            self.assertEqual(len(warp_calls), count_after_first)

        # Max 1 rotation per job for platform_blocked, login_required, rate_limit, unavailable
        for err_line, err_code in [
            (b"ERROR: [youtube] vid1: Sign in to confirm you're not a bot.\n", 'platform_blocked'),
            (b"ERROR: [youtube] vid2: Please sign in to view this video.\n", 'login_required'),
            (b"ERROR: [youtube] vid3: HTTP Error 429: Too Many Requests\n", 'rate_limit'),
            (b"ERROR: [youtube] vid4: Video unavailable\n", 'unavailable'),
        ]:
            with self.subTest(err_code=err_code):
                self.app._last_warp_rotation = None
                jid = '6' * 31 + err_code[0]
                if not re.fullmatch(r'[a-f0-9]{32}', jid):
                    jid = '7' * 32
                jdir = self.root / jid
                jdir.mkdir(exist_ok=True)
                self.jobs[jid] = dict(
                    id=jid, owner='member:' + self.owner, status='inspecting',
                    cancel_requested=False, timings={},
                )

                class DummyProc:
                    pid = 88888
                    returncode = 1
                    def poll(self): return 1
                    def wait(self): return 1

                def fake_popen(args, stdout=None, **kwargs):
                    stdout.write(err_line)
                    stdout.flush()
                    return DummyProc()

                with patch.object(self.app, 'YOUTUBE_PROXY', 'socks5://127.0.0.1:40000'), \
                     patch.object(self.app, 'WARP_CLI', str(fake_warp)), \
                     patch.object(self.app, 'YTDLP_WORKER_PYTHON', ''), \
                     patch.object(self.app, 'warp_exit_ip', side_effect=['104.28.2.1', '104.28.2.2']), \
                     patch.object(self.app.subprocess, 'Popen', side_effect=fake_popen), \
                     patch.object(self.app.subprocess, 'run', side_effect=fake_run), \
                     patch.object(self.app.os, 'killpg', create=True), \
                     patch.object(self.app.signal, 'SIGKILL', 9, create=True), \
                     patch.object(self.app.time, 'sleep'):
                    with self.assertRaises(self.app.TransientError):
                        self.app.run_process([self.app.YTDLP, '--', 'https://youtube.com/watch?v=1'], jdir, 10, jid)
                    self.assertEqual(self.jobs[jid]['timings'].get('warp_rotations'), 1)

                    # Second attempt on same job (even after cooldown) must NOT rotate again!
                    self.app._last_warp_rotation = None
                    with self.assertRaises(self.app.DownloadError):
                        self.app.run_process([self.app.YTDLP, '--', 'https://youtube.com/watch?v=1'], jdir, 10, jid)
                    self.assertEqual(self.jobs[jid]['timings'].get('warp_rotations'), 1)
                shutil.rmtree(jdir, ignore_errors=True)
                self.jobs.pop(jid, None)

    def test_exec_managed_process_missing_job_raises_cancelled_not_keyerror(self):
        jid = '8' * 32
        jdir = self.root / jid
        jdir.mkdir(exist_ok=True)
        self.jobs[jid] = dict(
            id=jid, owner='member:' + self.owner, status='inspecting',
            cancel_requested=False, timings={},
        )

        class DummyProc:
            pid = 88889
            returncode = 1
            def poll(self):
                self.parent_jobs.pop(jid, None)
                return 1
            def wait(self):
                return 1

        proc = DummyProc()
        proc.parent_jobs = self.jobs

        with patch.object(self.app, 'YTDLP_WORKER_PYTHON', ''), \
             patch.object(self.app.subprocess, 'Popen', return_value=proc), \
             patch.object(self.app.os, 'killpg', create=True), \
             patch.object(self.app.signal, 'SIGKILL', 9, create=True):
            with self.assertRaises(self.app.Cancelled):
                self.app._exec_managed_process([self.app.YTDLP, '--', 'https://example.com'], jdir, 10, jid)


class SecretScrubRegressionTests(unittest.TestCase):
    def test_deploy_email_has_no_plaintext_resend_key_and_mailer_reads_env(self):
        root = Path(__file__).resolve().parents[1]
        deploy_email = root / 'deploy' / 'deploy-email.sh'
        if deploy_email.is_file():
            text = deploy_email.read_text(encoding='utf-8')
            self.assertIsNone(re.search(r'\bre_[A-Za-z0-9_]{10,}', text))
            self.assertIn('SMTP_PASSWORD:?', text)
            self.assertIn('https://linkten.app/api/session', text)
        mailer_text = (root / 'linkten' / 'mailer.py').read_text(encoding='utf-8')
        self.assertIn("os.environ.get('SMTP_PASSWORD'", mailer_text)


if __name__ == '__main__':
    unittest.main()
