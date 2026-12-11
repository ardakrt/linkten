"""Comprehensive regression tests for Quota/DoS, LRU eviction, HMAC search tracks,
long-poll/base64/preview/share/archive/search/watermark caps, OCI PAR revocation,
reuse ref dedup, WSGI peer-addr middleware, traffic metering, and remote worker hardening.
"""
import io
import json
import logging
import os
from pathlib import Path
import secrets
import shutil
import sqlite3
import tempfile
import threading
import time
import unittest
from unittest.mock import MagicMock, patch

os.environ.setdefault('SESSION_SECRET', 'test-secret-sec-quota-fixes-32bytes!')
if not os.environ.get('DATA_DIR'):
    import atexit
    _test_data_dir = tempfile.mkdtemp(prefix='linkten-sec-quota-')
    os.environ['DATA_DIR'] = _test_data_dir
    atexit.register(shutil.rmtree, _test_data_dir, ignore_errors=True)
os.environ['AKIS_SKIP_WORKERS'] = '1'

import linkten.accounts as accounts_mod
import linkten.app as main_app
from linkten.job_routes import _sanitize_search_track, _sign_search_track
from linkten.job_state import JobQueue, JobState
from linkten.oci_downloads import OciDownloads
from linkten.remote_client import RemoteWorkerClient
import linkten.remote_worker as remote_worker
from linkten.reuse import reuse_output
import linkten.shortcut_pipeline as shortcut_pipeline
import linkten.subscriptions as subscriptions
from linkten.traffic_meter import consume as consume_traffic


class SecQuotaHardeningTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.store = accounts_mod.Accounts(self.root / 'members.sqlite3')
        self.state = JobState(self.root / 'jobs.sqlite3')
        self.jobs = {}
        self.queue = JobQueue(self.jobs, self.state, maximum=160)
        self.uid = self.store.create('quota-user@example.invalid', 'StrongSecretPass123!', True)
        self.other = self.store.create('quota-other@example.invalid', 'StrongSecretPass123!', True)
        self.owner = 'member:' + self.uid
        self.token = self.store.issue_session(self.uid, remember=False, ip='127.0.0.1')
        self.sc_token = self.store.rotate_shortcut(self.uid)

        for name, val in (
            ('accounts', self.store),
            ('DATA', self.root),
            ('jobs', self.jobs),
            ('state', self.state),
            ('work', self.queue),
            ('NGINX_ACCEL', False),
            ('MEMBERS_ADMIN_KEY', 'test-internal-key'),
            ('oci_downloads', None),
            ('remote_worker', None),
        ):
            p = patch.object(main_app, name, val)
            p.start()
            self.addCleanup(p.stop)

        main_app.invalidate_owner_bytes()
        self.client = main_app.app.test_client()
        self.client.set_cookie(main_app.COOKIE, self.token, path=main_app.BASE)
        self.guest = main_app.app.test_client()

    # ------------------------------------------------------------------
    # Contract A: Loopback-only ProxyFix + linkten.peer_addr middleware
    # ------------------------------------------------------------------
    def test_contract_a_loopback_proxyfix_and_video_statistics_peer_addr(self):
        # 1) Legitimate local loopback call succeeds
        r_ok = self.client.get(
            '/internal/video-statistics',
            headers={'X-Members-Key': 'test-internal-key'},
            environ_base={'REMOTE_ADDR': '127.0.0.1'},
        )
        self.assertEqual(r_ok.status_code, 200)

        # 2) Direct external peer spoofing X-Forwarded-For: 127.0.0.1 MUST be rejected (403)
        r_spoof = self.client.get(
            '/internal/video-statistics',
            headers={'X-Members-Key': 'test-internal-key', 'X-Forwarded-For': '127.0.0.1'},
            environ_base={'REMOTE_ADDR': '198.51.100.99'},
        )
        self.assertEqual(r_spoof.status_code, 403)

        # 3) Loopback proxy forwarding an external client IP MUST also be rejected (403)
        r_proxied_ext = self.client.get(
            '/internal/video-statistics',
            headers={'X-Members-Key': 'test-internal-key', 'X-Forwarded-For': '203.0.113.55'},
            environ_base={'REMOTE_ADDR': '127.0.0.1'},
        )
        self.assertEqual(r_proxied_ext.status_code, 403)

        # 4) Verify middleware sets linkten.peer_addr and skips ProxyFix for non-loopback peers
        captured = {}

        def probe_app(environ, _start):
            captured['peer'] = environ.get('linkten.peer_addr')
            captured['remote'] = environ.get('REMOTE_ADDR')
            return []

        from linkten.runtime_config import _LoopbackProxyFix
        mw = _LoopbackProxyFix(probe_app, x_for=1, x_proto=1)
        mw({'REMOTE_ADDR': '198.51.100.5', 'HTTP_X_FORWARDED_FOR': '127.0.0.1', 'wsgi.url_scheme': 'http'}, lambda *a: None)
        self.assertEqual(captured['peer'], '198.51.100.5')
        self.assertEqual(captured['remote'], '198.51.100.5')

        mw({'REMOTE_ADDR': '::ffff:127.0.0.1', 'HTTP_X_FORWARDED_FOR': '203.0.113.7', 'wsgi.url_scheme': 'http'}, lambda *a: None)
        self.assertEqual(captured['peer'], '::ffff:127.0.0.1')
        self.assertEqual(captured['remote'], '203.0.113.7')

    # ------------------------------------------------------------------
    # Finding 1: Global 400-job LRU eviction & Quota Alignment
    # ------------------------------------------------------------------
    def test_global_400_job_lru_eviction_prevents_lockout_from_finished_jobs(self):
        now = time.time()
        # Fill 400 jobs belonging to another user: 390 stale complete (>300s) + 10 error
        for i in range(390):
            jid = f'c{i:031x}'
            d = self.root / jid
            d.mkdir(exist_ok=True)
            (d / 'video.mp4').write_bytes(b'old')
            self.jobs[jid] = {
                'id': jid, 'owner': 'member:' + self.other, 'status': 'complete',
                'platform': 'YouTube', 'updated': now - 500 + i * 0.1, '_expires_at': now + 3000,
            }
        for i in range(10):
            jid = f'e{i:031x}'
            d = self.root / jid
            d.mkdir(exist_ok=True)
            self.jobs[jid] = {
                'id': jid, 'owner': 'member:' + self.other, 'status': 'error',
                'platform': 'YouTube', 'updated': now - 10 + i * 0.1, '_expires_at': now + 3000,
            }
        self.assertEqual(len(self.jobs), 400)

        url = 'https://www.youtube.com/watch?v=jNQXAC9IVRw'
        with patch.object(main_app, 'validate_url', return_value=(url, 'YouTube')):
            res = self.client.post('/indir/api/inspect', json={'url': url})
        self.assertEqual(res.status_code, 202, res.get_data(as_text=True))
        # Oldest error job (e000...) must have been evicted first and its directory removed
        self.assertNotIn(f'e{0:031x}', self.jobs)
        self.assertFalse((self.root / f'e{0:031x}').exists())
        self.assertLessEqual(len(self.jobs), 400)

        # Now replace all 400 with genuinely active downloading jobs -> must return 429
        self.jobs.clear()
        for i in range(400):
            jid = f'a{i:031x}'
            self.jobs[jid] = {
                'id': jid, 'owner': 'member:' + self.other, 'status': 'downloading',
                'platform': 'YouTube', 'updated': now, '_expires_at': now + 3600,
            }
        with patch.object(main_app, 'validate_url', return_value=(url, 'YouTube')):
            res_full = self.client.post('/indir/api/inspect', json={'url': url})
        self.assertEqual(res_full.status_code, 429)

    def test_self_service_plus_and_free_quotas_aligned_below_global_caps(self):
        free_q = subscriptions.PLANS['free']['quotas']
        plus_q = subscriptions.PLANS['plus']['quotas']
        oci_cap = 18_000_000_000  # 18 GB (Oracle Always Free limit: 20 GB)
        self.assertLess(plus_q['disk_bytes'], oci_cap)
        self.assertEqual(plus_q['disk_bytes'], 12 * 1024 ** 3)
        self.assertEqual(free_q['disk_bytes'], 4 * 1024 ** 3)
        self.assertEqual(free_q['max_file_bytes'], 2 * 1024 ** 3)
        self.assertEqual(plus_q['max_file_bytes'], 4 * 1024 ** 3)
        self.assertEqual(free_q['max_duration_seconds'], 2700)
        self.assertEqual(plus_q['max_duration_seconds'], 7200)
        self.assertLessEqual(free_q['disk_bytes'], plus_q['disk_bytes'])
        self.assertLess(plus_q['max_owned_jobs'], 400)
        self.assertLessEqual(free_q['max_owned_jobs'], plus_q['max_owned_jobs'])
        self.assertLessEqual(plus_q['max_owned_non_spotify'], 24)
        self.assertLessEqual(plus_q['hourly_collection'], 150)

    # ------------------------------------------------------------------
    # Contract B & Finding 2: HMAC-Signed Search Tracks & Batch Escalation
    # ------------------------------------------------------------------
    def test_music_search_signs_tracks_and_rejects_unsigned_or_tampered_tracks(self):
        sample_items = [
            {
                'source': 'spotify', 'source_label': 'Spotify', 'id': '4cOdK2wGLETKBW3PvgPWqT',
                'url': 'https://open.spotify.com/track/4cOdK2wGLETKBW3PvgPWqT',
                'title': 'Never Gonna Give You Up', 'artist': 'Rick Astley',
                'artists': ['Rick Astley'], 'album': 'Whenever You Need Somebody',
                'duration': 213.5, 'thumbnail': 'https://i.scdn.co/image/test',
            },
            {
                'source': 'ytm', 'source_label': 'YouTube Music', 'id': 'dQw4w9WgXcQ',
                'url': 'https://music.youtube.com/watch?v=dQw4w9WgXcQ',
                'title': 'Never Gonna Give You Up', 'artist': 'Rick Astley',
                'artists': ['Rick Astley'], 'album': '', 'duration': 214,
                'thumbnail': 'https://i.ytimg.com/vi/dQw4w9WgXcQ/hqdefault.jpg',
            },
        ]
        with patch('linkten.job_routes.search_music_tracks', return_value={'items': sample_items, 'spotify_configured': True}):
            res = self.client.post('/indir/api/music/search', json={'query': 'Rick Astley'})
        self.assertEqual(res.status_code, 200)
        items = res.get_json()['items']
        self.assertEqual(len(items), 2)
        for it in items:
            self.assertTrue(it.get('sig'))
            self.assertIsInstance(it.get('sig_exp'), int)

        secret = main_app.app.secret_key
        # Valid signed Spotify & YTM tracks verify cleanly with verified=True
        ok_sp = _sanitize_search_track(items[0], items[0]['url'], 'Spotify', secret_key=secret)
        self.assertIsNotNone(ok_sp)
        self.assertTrue(ok_sp['verified'])
        ok_yt = _sanitize_search_track(items[1], items[1]['url'], 'YouTube', secret_key=secret)
        self.assertIsNotNone(ok_yt)
        self.assertTrue(ok_yt['verified'])

        # Unsigned, tampered duration/title, or expired -> returns None
        unsigned = dict(items[0])
        unsigned.pop('sig')
        self.assertIsNone(_sanitize_search_track(unsigned, unsigned['url'], 'Spotify', secret_key=secret))

        tampered = dict(items[0], duration=10.0)
        self.assertIsNone(_sanitize_search_track(tampered, tampered['url'], 'Spotify', secret_key=secret))

        expired = _sign_search_track(sample_items[0], secret, now=time.time() - 3600)
        self.assertIsNone(_sanitize_search_track(expired, expired['url'], 'Spotify', secret_key=secret))

        # POST /api/inspect with unsigned Spotify track must NOT write spotify-track.json or trust forged duration
        with patch.object(main_app, 'validate_url', return_value=(items[0]['url'], 'Spotify')):
            ins_bad = self.client.post('/indir/api/inspect', json={
                'url': items[0]['url'], 'mode': 'audio', 'quality': 320, 'track': unsigned,
            })
        self.assertEqual(ins_bad.status_code, 202)
        bad_jid = ins_bad.get_json()['id']
        self.assertFalse((self.root / bad_jid / 'spotify-track.json').exists())
        self.assertIsNone(self.jobs[bad_jid].get('duration'))

        # POST /api/inspect with VALID signed Spotify track writes spotify-track.json with verified=True
        self.jobs.clear()
        with patch.object(main_app, 'validate_url', return_value=(items[0]['url'], 'Spotify')):
            ins_ok = self.client.post('/indir/api/inspect', json={
                'url': items[0]['url'], 'mode': 'audio', 'quality': 320, 'track': items[0],
            })
        self.assertEqual(ins_ok.status_code, 202)
        ok_jid = ins_ok.get_json()['id']
        saved_track = json.loads((self.root / ok_jid / 'spotify-track.json').read_text(encoding='utf-8'))
        self.assertTrue(saved_track['verified'])

    def test_batch_prevents_unsigned_audio_search_escalation_and_flac_lossless_elevation(self):
        yt_urls = [f'https://music.youtube.com/watch?v=vid{i:08d}' for i in range(12)]
        fake_tracks = [
            {'url': u, 'title': f'Song {i}', 'artist': 'Artist', 'duration': 180}
            for i, u in enumerate(yt_urls)
        ]
        # Unsigned tracks cannot escalate to 12-item audio_search_batch -> 400
        with patch.object(main_app, 'validate_url', side_effect=lambda u: (u, 'YouTube')):
            res_unsigned = self.client.post('/indir/api/batch', json={
                'urls': [{'url': u, 'track': t} for u, t in zip(yt_urls, fake_tracks)],
                'mode': 'audio', 'quality': 320, 'audio_format': 'mp3',
            })
        self.assertEqual(res_unsigned.status_code, 400)

        # Signed tracks allow 12-item MP3 audio_search_batch (202)
        secret = main_app.app.secret_key
        signed_tracks = [_sign_search_track(t, secret) for t in fake_tracks]
        with patch.object(main_app, 'validate_url', side_effect=lambda u: (u, 'YouTube')):
            res_signed = self.client.post('/indir/api/batch', json={
                'urls': [{'url': u, 'track': t} for u, t in zip(yt_urls, signed_tracks)],
                'mode': 'audio', 'quality': 320, 'audio_format': 'mp3',
            })
        self.assertEqual(res_signed.status_code, 202, res_signed.get_data(as_text=True))
        self.assertTrue(self.jobs[res_signed.get_json()['items'][0]['id']].get('_collection_audio'))

        # FLAC / lossless must NEVER get elevated collection quotas (12 items rejected 400; 2 items lack _collection_audio)
        self.jobs.clear()
        with patch.object(main_app, 'validate_url', side_effect=lambda u: (u, 'YouTube')):
            res_flac_12 = self.client.post('/indir/api/batch', json={
                'urls': [{'url': u, 'track': t} for u, t in zip(yt_urls, signed_tracks)],
                'mode': 'audio', 'quality': 'lossless', 'audio_format': 'flac',
            })
            self.assertEqual(res_flac_12.status_code, 400)

            res_flac_2 = self.client.post('/indir/api/batch', json={
                'urls': [{'url': u, 'track': t} for u, t in zip(yt_urls[:2], signed_tracks[:2])],
                'mode': 'audio', 'quality': 'lossless', 'audio_format': 'flac',
            })
            self.assertEqual(res_flac_2.status_code, 202)
            for item in res_flac_2.get_json()['items']:
                self.assertFalse(self.jobs[item['id']].get('_collection_audio'))

        # Verify music-search.js preserves sig and sig_exp
        js_src = (main_app.ROOT / 'static' / 'music-search.js').read_text(encoding='utf-8')
        self.assertIn('item.sig', js_src)
        self.assertIn('item.sig_exp', js_src)

    # ------------------------------------------------------------------
    # Finding 3: Shortcut Long-Poll Concurrency Caps
    # ------------------------------------------------------------------
    def test_shortcut_long_poll_caps_per_member_and_global_waiters(self):
        jid = '1' * 32
        self.jobs[jid] = {
            'id': jid, 'owner': self.owner, 'status': 'inspecting',
            'updated': time.time(), '_expires_at': time.time() + 3600,
        }
        alive_mock = MagicMock()
        alive_mock.is_alive.return_value = True
        main_app._shortcut_waiters = {}

        def hold_waiter():
            with main_app.app.test_request_context(f'/indir/api/shortcut/jobs/{jid}'):
                from flask import g, session
                g.video_user = {'id': self.uid}
                session['owner'] = self.owner
                shortcut_pipeline.wait_for_shortcut_job(main_app, jid, timeout=3.0)

        with patch.object(main_app, 'worker_thread', alive_mock):
            t1 = threading.Thread(target=hold_waiter)
            t2 = threading.Thread(target=hold_waiter)
            t1.start()
            t2.start()
            # Wait until both per-member slots (2) are occupied
            deadline = time.monotonic() + 2.0
            while main_app._shortcut_waiters.get(self.uid, 0) < 2 and time.monotonic() < deadline:
                time.sleep(0.01)
            self.assertEqual(main_app._shortcut_waiters.get(self.uid), 2)

            # 3rd waiter for same member must return immediately without blocking!
            t0 = time.monotonic()
            with main_app.app.test_request_context(f'/indir/api/shortcut/jobs/{jid}'):
                from flask import g, session
                g.video_user = {'id': self.uid}
                session['owner'] = self.owner
                shortcut_pipeline.wait_for_shortcut_job(main_app, jid, timeout=5.0)
            self.assertLess(time.monotonic() - t0, 0.25)

            # Wake both held waiters cleanly and verify waiter table drains to empty
            with main_app.lock:
                self.jobs[jid]['status'] = 'ready'
                main_app.job_cv.notify_all()
            t1.join(timeout=2.0)
            t2.join(timeout=2.0)
        self.assertEqual(main_app._shortcut_waiters, {})

        # Verify global cap (SHORTCUT_WAIT_GLOBAL_MAX) also returns immediately when saturated by another member
        self.jobs[jid]['status'] = 'inspecting'
        main_app._shortcut_waiters = {'other-member': 8}
        try:
            with patch.object(main_app, 'worker_thread', alive_mock):
                t0 = time.monotonic()
                with main_app.app.test_request_context(f'/indir/api/shortcut/jobs/{jid}'):
                    from flask import g, session
                    g.video_user = {'id': self.uid}
                    session['owner'] = self.owner
                    shortcut_pipeline.wait_for_shortcut_job(main_app, jid, timeout=5.0)
                self.assertLess(time.monotonic() - t0, 0.25)
        finally:
            main_app._shortcut_waiters = {}

    # ------------------------------------------------------------------
    # Finding 4: Preview Abuse Caps
    # ------------------------------------------------------------------
    def test_preview_caps_video_index_attempts_and_rate_limit(self):
        jid = '2' * 32
        self.jobs[jid] = {
            'id': jid, 'owner': self.owner, 'status': 'ready', 'platform': 'YouTube',
            'audio_available': True, 'updated': time.time(), '_expires_at': time.time() + 3600,
        }
        # Empty video_entries -> video_index=2 MUST fail with 400 (maximum=1)
        r_bad_idx = self.client.post(f'/indir/api/jobs/{jid}/preview', json={'video_index': 2})
        self.assertEqual(r_bad_idx.status_code, 400)

        # Max 2 attempts per (job_id, video_index)
        with patch.object(self.queue, 'put_nowait'):
            for attempt in range(2):
                self.jobs[jid]['preview_status'] = 'error'
                self.jobs[jid]['_action'] = None
                r = self.client.post(f'/indir/api/jobs/{jid}/preview', json={})
                self.assertEqual(r.status_code, 200, f'attempt {attempt + 1} failed')
            self.jobs[jid]['preview_status'] = 'error'
            self.jobs[jid]['_action'] = None
            r3 = self.client.post(f'/indir/api/jobs/{jid}/preview', json={})
            self.assertEqual(r3.status_code, 429)

        # Rate limit across jobs (12 per 600s; already used 2 above -> 10 more allowed, 13th -> 429)
        with patch.object(self.queue, 'put_nowait'):
            for i in range(10):
                k = f'f{i:031x}'
                self.jobs[k] = {
                    'id': k, 'owner': self.owner, 'status': 'ready', 'platform': 'YouTube',
                    'audio_available': True, 'updated': time.time(), '_expires_at': time.time() + 3600,
                }
                self.assertEqual(self.client.post(f'/indir/api/jobs/{k}/preview', json={}).status_code, 200)
            k_over = 'f' * 32
            self.jobs[k_over] = {
                'id': k_over, 'owner': self.owner, 'status': 'ready', 'platform': 'YouTube',
                'audio_available': True, 'updated': time.time(), '_expires_at': time.time() + 3600,
            }
            self.assertEqual(self.client.post(f'/indir/api/jobs/{k_over}/preview', json={}).status_code, 429)

    # ------------------------------------------------------------------
    # Finding 5 & Contract C: Share Caps, OCI Revocable/Short PARs, Reuse, Traffic Meter
    # ------------------------------------------------------------------
    def test_share_reuse_caps_corp_header_download_ceiling_and_par_revocation(self):
        # Verify safe ALTER TABLE migration on a legacy DB without downloads column
        legacy_db = self.root / 'legacy_jobs.sqlite3'
        conn = sqlite3.connect(str(legacy_db))
        conn.execute('''CREATE TABLE share_links (
            token TEXT PRIMARY KEY, job_id TEXT NOT NULL, owner TEXT NOT NULL,
            title TEXT NOT NULL, platform TEXT NOT NULL, media_type TEXT NOT NULL,
            mode TEXT NOT NULL, ext TEXT NOT NULL, size INTEGER NOT NULL,
            expires_at REAL NOT NULL, created REAL NOT NULL, revoked INTEGER NOT NULL DEFAULT 0
        )''')
        conn.commit()
        conn.close()
        migrated = JobState(legacy_db)
        with migrated.db() as db:
            cols = {r[1] for r in db.execute('PRAGMA table_info(share_links)').fetchall()}
        self.assertIn('downloads', cols)

        # Create 1 complete job and test share reuse + CORP header + download ceiling + OCI PAR revoke
        jid = '3' * 32
        jdir = self.root / jid
        jdir.mkdir()
        (jdir / 'video.mp4').write_bytes(b'ftypmp42' + b'\x00' * 16)
        now = time.time()
        self.jobs[jid] = {
            'id': jid, 'owner': self.owner, 'status': 'complete', 'mode': 'video',
            'title': 'Share Clip', 'platform': 'YouTube', 'size': 24,
            'updated': now, '_expires_at': now + 3600, '_oci_ready': False,
        }
        r1 = self.client.post(f'/indir/api/jobs/{jid}/share', json={})
        self.assertEqual(r1.status_code, 201)
        tok1 = r1.get_json()['token']

        # Second share for same (owner, job_id) reuses active share
        r2 = self.client.post(f'/indir/api/jobs/{jid}/share', json={})
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(r2.get_json()['token'], tok1)
        self.assertTrue(r2.get_json().get('reused'))

        # Public download includes Cross-Origin-Resource-Policy: same-origin
        dl = self.guest.get(f'/indir/s/{tok1}/file', environ_base={'REMOTE_ADDR': '198.51.100.50'})
        self.assertEqual(dl.status_code, 200)
        self.assertEqual(dl.headers.get('Cross-Origin-Resource-Policy'), 'same-origin')
        dl.close()

        # Download ceiling (100) blocks 101st download
        with self.state.db() as db:
            db.execute('UPDATE share_links SET downloads=100 WHERE token=?', (tok1,))
        dl_over = self.guest.get(f'/indir/s/{tok1}/file', environ_base={'REMOTE_ADDR': '198.51.100.51'})
        self.assertEqual(dl_over.status_code, 429)

        # Revoking share calls oci_downloads.revoke_read_par
        oci_mock = MagicMock()
        with patch.object(main_app, 'oci_downloads', oci_mock):
            rev = self.client.delete(f'/indir/api/shares/{tok1}')
        self.assertEqual(rev.status_code, 200)
        oci_mock.revoke_read_par.assert_called_with(jid)

        # Active share cap (20 max) blocks 21st distinct job share
        for i in range(20):
            k = f'4{i:031x}'
            (self.root / k).mkdir(exist_ok=True)
            (self.root / k / 'video.mp4').write_bytes(b'data')
            self.jobs[k] = {
                'id': k, 'owner': self.owner, 'status': 'complete', 'mode': 'video',
                'title': f'Clip {i}', 'platform': 'YouTube', 'size': 4,
                'updated': now, '_expires_at': now + 3600,
            }
            self.assertEqual(self.client.post(f'/indir/api/jobs/{k}/share', json={}).status_code, 201)
        k21 = '5' * 32
        (self.root / k21).mkdir(exist_ok=True)
        (self.root / k21 / 'video.mp4').write_bytes(b'data')
        self.jobs[k21] = {
            'id': k21, 'owner': self.owner, 'status': 'complete', 'mode': 'video',
            'title': 'Clip 21', 'platform': 'YouTube', 'size': 4,
            'updated': now, '_expires_at': now + 3600,
        }
        self.assertEqual(self.client.post(f'/indir/api/jobs/{k21}/share', json={}).status_code, 429)

        # invalidate_member_jobs revokes all member shares and calls revoke_read_par
        oci_mock2 = MagicMock()
        with patch.object(main_app, 'oci_downloads', oci_mock2):
            main_app.invalidate_member_jobs(self.uid)
        self.assertEqual(self.state.count_active_shares(self.owner), 0)
        self.assertTrue(oci_mock2.revoke_read_par.called)

    def test_shared_reused_oci_file_survives_private_expiry_until_revoke(self):
        store = OciDownloads(self.state, 'test-bucket', 10 * 1024 ** 3, logging.getLogger('test-oci'))
        source, reused = 'a' * 32, 'b' * 32
        now = time.time()
        self.state.save(dict(id=reused, owner=self.owner, status='complete'))
        store.register_ref(reused, source)
        with self.state.db() as db:
            db.execute('INSERT INTO oci_downloads (name,bucket,job_id,bytes,expires,uploaded) '
                       'VALUES (?,?,?,?,?,1)', ('clip', 'test-bucket', source, 1024, now - 1))
        self.state.create_share('reused-share', reused, self.owner, title='Clip', platform='YouTube',
                                media_type='video', mode='video', ext='mp4', size=1024, expires_at=now + 600)
        with patch.object(store, '_call', return_value={'id': 'read', 'url': 'https://example.invalid/read'}) as rpc:
            store.purge_expired()
            rpc.assert_not_called()
            self.assertIsNone(store.download_url(source, now - 1))
            self.assertTrue(store.share_download_url(source, now + 600))
            self.assertLessEqual(rpc.call_args.kwargs['expires'], time.time() + 300)
            self.state.revoke_share('reused-share', self.owner)
            store.purge_expired()
            self.assertIn('delete_object', [call.args[0] for call in rpc.call_args_list])
            self.assertIsNone(store.share_download_url(source, now + 600))

    def test_oci_short_share_par_revoke_reserve_and_reuse_ref_dedup(self):
        store = OciDownloads(self.state, 'test-bucket', 10 * 1024 ** 3, logging.getLogger('test-oci'))
        self.assertEqual(store._remote_reserve_bytes, 512 * 1024 * 1024)

        now = time.time()
        exp = now + 3600
        jid = '6' * 32
        obj_name = f'akis/{jid}/video.mp4'
        with self.state.db() as db:
            db.execute(
                'INSERT INTO oci_downloads (name,bucket,job_id,bytes,expires,uploaded,par_id,access_uri) '
                'VALUES (?,?,?,?,?,1,?,?)',
                (obj_name, 'test-bucket', jid, 1024, exp, 'owner-par-1', 'https://oci.example/p/owner1'),
            )
        calls = []

        def fake_call(action, *, fd=None, **details):
            calls.append((action, dict(details)))
            if action == 'link':
                return {'id': 'share-par-1', 'url': 'https://oci.example/p/share1'}
            return {}

        with patch.object(store, '_call', side_effect=fake_call):
            share_url = store.share_download_url(jid, exp, ttl_s=300)
            self.assertEqual(share_url, 'https://oci.example/p/share1')
            # Verify link expiry was capped at ~now + 300 (not +3600)
            link_call = next(d for a, d in calls if a == 'link')
            self.assertLessEqual(link_call['expires'], now + 310)

            # Second share_download_url reuses cached share PAR without extra OCI call
            self.assertEqual(store.share_download_url(jid, exp, ttl_s=300), 'https://oci.example/p/share1')
            self.assertEqual(sum(1 for a, _ in calls if a == 'link'), 1)

            # revoke_read_par deletes BOTH owner-par-1 and share-par-1 and clears DB cache
            self.assertTrue(store.revoke_read_par(jid))
            deleted_pars = {d['name'] for a, d in calls if a == 'delete_link'}
            self.assertEqual(deleted_pars, {'owner-par-1', 'share-par-1'})

        # Contract C: reuse_output on local file with active OCI object sets _oci_ready + registers ref
        dst_id = '7' * 32
        (self.root / jid).mkdir(exist_ok=True)
        (self.root / dst_id).mkdir(exist_ok=True)
        (self.root / jid / 'video.mp4').write_bytes(b'local-and-oci-bytes')
        src_job = {
            'id': jid, 'owner': self.owner, 'status': 'complete', '_cache_key': 'yt:dedup',
            'quality': 720, 'mode': 'video', 'updated': now, '_expires_at': exp, '_oci_ready': True,
        }
        dst_job = {
            'id': dst_id, 'owner': self.owner, 'status': 'downloading', '_cache_key': 'yt:dedup',
            'quality': 720, 'mode': 'video',
        }
        reused = reuse_output(
            dst_job, {jid: src_job}, self.root, lambda _j: False, lambda _j: 'mp4', 3600, oci_downloads=store,
        )
        self.assertIsNotNone(reused)
        self.assertTrue(reused.get('_oci_ready'))
        self.assertEqual(reused.get('_oci_source_job_id'), jid)
        with self.state.db() as db:
            ref_row = db.execute('SELECT source_job_id FROM oci_job_refs WHERE job_id=?', (dst_id,)).fetchone()
        self.assertEqual(ref_row, (jid,))

    def test_traffic_meter_counts_share_archive_items_and_preview_routes(self):
        jid = '8' * 32
        self.store.add_job(jid, self.uid, 'YouTube')
        share_tok = 'ShareToken1234567890abcd'
        self.state.create_share(
            share_tok, jid, self.owner, title='T', platform='YouTube',
            media_type='video', mode='video', ext='mp4', size=100, expires_at=time.time() + 3600,
        )
        log_path = self.root / 'downloads.bytes'
        lines = [
            f'1.0 200 100 GET /indir/s/{share_tok}/file?inline=1\n',
            f'2.0 200 200 GET /indir/api/queue/archive?ids={jid}&name=Mix\n',
            f'3.0 200 300 GET /indir/api/jobs/{jid}/items/0/file\n',
            f'4.0 200 400 GET /indir/api/jobs/{jid}/preview/file?video_index=1\n',
            f'5.0 200 500 GET /indir/api/shortcut/jobs/{jid}/items/1/file?encoding=base64\n',
        ]
        log_path.write_text(''.join(lines), encoding='utf-8')
        consume_traffic(log_path, self.store.path, jobs_database=self.state.path)
        self.assertEqual(self.store.statistics()['totals']['traffic_bytes'], 1500)

    # ------------------------------------------------------------------
    # Finding 6: Archive DoS, Unauth Search, Disk Reservation, Watermark/Base64,
    # Queue Fair-Share & Remote Worker Hardening
    # ------------------------------------------------------------------
    def test_queue_archive_rate_limit_and_unauth_music_search_limits(self):
        # 1) Unauth music search rate limit: 8/60s per IP (9th returns 429)
        with patch('linkten.job_routes.search_music_tracks', return_value={'items': [], 'spotify_configured': False}):
            for _ in range(8):
                r = self.guest.post('/indir/api/music/search', json={'query': 'test song'}, environ_base={'REMOTE_ADDR': '198.51.100.77'})
                self.assertEqual(r.status_code, 200)
            r9 = self.guest.post('/indir/api/music/search', json={'query': 'test song'}, environ_base={'REMOTE_ADDR': '198.51.100.77'})
            self.assertEqual(r9.status_code, 429)

        # 2) Music search Semaphore(4) blocks 5th concurrent search
        acquired = [main_app._music_search_sem.acquire(blocking=False) for _ in range(4)]
        try:
            self.assertTrue(all(acquired))
            r_busy = self.client.post('/indir/api/music/search', json={'query': 'busy query'})
            self.assertEqual(r_busy.status_code, 429)
        finally:
            for ok in acquired:
                if ok:
                    main_app._music_search_sem.release()

        # 3) Queue archive rate limit (10/600s)
        j1, j2 = 'a' * 32, 'b' * 32
        now = time.time()
        for jid in (j1, j2):
            (self.root / jid).mkdir(exist_ok=True)
            (self.root / jid / 'video.mp3').write_bytes(b'ID3-data')
            self.jobs[jid] = {
                'id': jid, 'owner': self.owner, 'status': 'complete', 'mode': 'audio',
                'title': jid[:6], 'platform': 'YouTube', 'url': f'https://youtu.be/{jid[:11]}',
                'size': 8, 'updated': now, '_expires_at': now + 3600,
            }
        for _ in range(10):
            resp = self.client.get(f'/indir/api/queue/archive?ids={j1},{j2}')
            self.assertEqual(resp.status_code, 200)
            resp.get_data()
            resp.close()
        resp11 = self.client.get(f'/indir/api/queue/archive?ids={j1},{j2}')
        self.assertEqual(resp11.status_code, 429)

    def test_watermark_and_base64_gates(self):
        url = 'https://www.youtube.com/watch?v=jNQXAC9IVRw'
        # Guest & web member rejected on watermark=True (403)
        with patch.object(main_app, 'validate_url', return_value=(url, 'YouTube')):
            self.assertEqual(
                self.guest.post('/indir/api/inspect', json={'url': url, 'watermark': True}, environ_base={'REMOTE_ADDR': '198.51.100.88'}).status_code,
                403,
            )
            self.assertEqual(
                self.client.post('/indir/api/inspect', json={'url': url, 'watermark': True}).status_code,
                403,
            )
            # Shortcut authenticated request CAN use watermark=True
            r_sc = self.client.post(
                '/indir/api/shortcut/inspect',
                json={'url': url, 'watermark': True},
                headers={'Authorization': 'Bearer ' + self.sc_token},
            )
            self.assertEqual(r_sc.status_code, 202)
            self.assertTrue(self.jobs[r_sc.get_json()['id']].get('watermark'))

        # ?encoding=base64 blocked on non-shortcut route (403), allowed on shortcut route with Semaphore(2)
        pjid = '9' * 32
        (self.root / pjid).mkdir(exist_ok=True)
        (self.root / pjid / 'photo-0.jpg').write_bytes(b'\xff\xd8\xff\xe0TEST')
        self.jobs[pjid] = {
            'id': pjid, 'owner': self.owner, 'status': 'complete', 'media_type': 'image',
            'title': 'Album', 'platform': 'Instagram', 'url': 'https://www.instagram.com/p/TestPhoto1/',
            'items': [{'index': 0}], 'image_count': 1, 'updated': time.time(), '_expires_at': time.time() + 3600,
        }
        self.assertEqual(
            self.client.get(f'/indir/api/jobs/{pjid}/items/0/file?encoding=base64').status_code,
            403,
        )
        ok_b64 = self.client.get(
            f'/indir/api/shortcut/jobs/{pjid}/items/0/file?encoding=base64',
            headers={'Authorization': 'Bearer ' + self.sc_token},
        )
        self.assertEqual(ok_b64.status_code, 200)
        self.assertIn('content_base64', ok_b64.get_json())

        held = [main_app._base64_sem.acquire(blocking=False) for _ in range(2)]
        try:
            self.assertTrue(all(held))
            busy_b64 = self.client.get(
                f'/indir/api/shortcut/jobs/{pjid}/items/0/file?encoding=base64',
                headers={'Authorization': 'Bearer ' + self.sc_token},
            )
            self.assertEqual(busy_b64.status_code, 429)
        finally:
            for ok in held:
                if ok:
                    main_app._base64_sem.release()

    def test_inflight_disk_reservation_and_queue_fair_share_promotion(self):
        # 1) In-flight reserved bytes count toward disk limit even when 0 bytes written to disk
        dl1 = 'd' * 31 + '1'
        dl2 = 'd' * 31 + '2'
        self.jobs[dl1] = {
            'id': dl1, 'owner': self.owner, 'status': 'downloading', 'mode': 'video', 'quality': 1080,
            'estimates': {'video': {'1080': 2 * 1024 ** 3}}, 'updated': time.time(),
        }
        self.jobs[dl2] = {
            'id': dl2, 'owner': self.owner, 'status': 'downloading', 'mode': 'video', 'quality': 1080,
            'estimates': {'video': {'1080': 2 * 1024 ** 3}}, 'updated': time.time(),
        }
        # Free MEMBER_DISK_BYTES is 4 GiB -> 2 GiB + 2 GiB reserved hits limit!
        with self.assertRaises(main_app.PlusUpgradePrompt):
            main_app.admit_work(self.owner)

        # 2) Queue age-based promotion: download waiting > 5s beats brand-new inspect
        q_jobs = {
            '1' * 32: {'id': '1' * 32, 'owner': self.owner, 'status': 'queued'},
            '2' * 32: {'id': '2' * 32, 'owner': 'member:' + self.other, 'status': 'queued'},
        }
        q = JobQueue(q_jobs, self.state, maximum=10, starvation_age=5.0)
        q.put_nowait(('1' * 32, 'download'))
        q._enqueued_at['1' * 32] -= 6.0  # waited 6 seconds
        q.put_nowait(('2' * 32, 'inspect'))
        first_id, first_action = q.get_nowait()
        self.assertEqual((first_id, first_action), ('1' * 32, 'download'))

    def test_remote_worker_hardening_owner_tag_disk_limits_cleaner_and_deferred_par(self):
        w_dir = self.root / 'worker_tmp'
        w_dir.mkdir()
        with patch.dict(os.environ, {'AKIS_WORKER_DATA_DIR': str(w_dir), 'YOUTUBE_PROXY': ''}):
            rw_ctx = remote_worker.RemoteWorkerContext()

        # 1) Disk limits enforced for guest vs member, and owner_bytes measures real disk
        self.assertEqual(rw_ctx.member_disk_limit('guest:abc'), rw_ctx.GUEST_DISK_BYTES)
        self.assertGreaterEqual(rw_ctx.member_disk_limit('member:abc'), rw_ctx.MEMBER_DISK_BYTES)
        self.assertFalse(rw_ctx.is_vip_owner('guest:abc'))
        g_jid = 'a' * 32
        (w_dir / g_jid).mkdir()
        (w_dir / g_jid / 'part.bin').write_bytes(b'x' * 4096)
        rw_ctx.jobs[g_jid] = {'id': g_jid, 'owner': 'guest:abc', 'status': 'downloading', 'updated': time.time()}
        self.assertEqual(rw_ctx.owner_bytes('guest:abc'), 4096)

        # 2) sweep_expired_once clears ephemeral cookies and cancels prewarm
        exp_jid = 'b' * 32
        (w_dir / exp_jid).mkdir()
        rw_ctx.jobs[exp_jid] = {'id': exp_jid, 'owner': 'member:tag1', 'status': 'complete', 'updated': time.time() - rw_ctx.TTL - 10}
        rw_ctx._ephemeral_cookies[exp_jid] = 'secret-cookie'
        prewarm_ev = threading.Event()
        rw_ctx._prewarms[exp_jid] = {'cancel': prewarm_ev, 'done': threading.Event()}
        rw_ctx.sweep_expired_once()
        self.assertNotIn(exp_jid, rw_ctx.jobs)
        self.assertNotIn(exp_jid, rw_ctx._ephemeral_cookies)
        self.assertTrue(prewarm_ev.is_set())
        self.assertFalse((w_dir / exp_jid).exists())

        # 3) RemoteWorkerClient passes HMAC owner_tag (not member:worker) and skips upfront write PAR on Spotify playlist
        rc = RemoteWorkerClient('https://worker.example.com', 'tok-secret', logging.getLogger('test-rc'))
        captured_payloads = []
        oci_mock = MagicMock()
        oci_mock.enabled.return_value = True

        def fake_req(method, path, payload=None, timeout=15):
            if method == 'POST' and path == '/worker/jobs':
                captured_payloads.append(payload)
                return 202, {'ok': True}
            return 200, {'status': 'ready', 'title': 'Playlist', 'spotify_kind': 'playlist'}

        pl_jid = 'c' * 32
        (self.root / pl_jid).mkdir(exist_ok=True)
        pl_job = {
            'id': pl_jid, 'owner': self.owner, 'platform': 'Spotify',
            'url': 'https://open.spotify.com/playlist/37i9dQZF1DXcBWIGoYBM5M',
            'status': 'queued', 'auto_prepare': True, 'mode': 'audio',
            'timings': {}, '_started': time.monotonic(),
        }
        self.jobs[pl_jid] = pl_job
        with patch.object(main_app, 'oci_downloads', oci_mock), \
             patch.object(rc, '_request_json', side_effect=fake_req):
            rc.run_job(main_app, pl_job, pl_jid, self.root / pl_jid, 'inspect')

        self.assertEqual(len(captured_payloads), 1)
        owner_tag = captured_payloads[0].get('owner_tag', '')
        self.assertRegex(owner_tag, r'^member:[a-f0-9]{32}$')
        self.assertNotEqual(owner_tag, 'member:worker')
        self.assertNotIn(self.uid, owner_tag)
        oci_mock.prepare_remote_upload.assert_not_called()


if __name__ == '__main__':
    unittest.main()
