import importlib.util
import json
import os
import socket
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent


class VipPlaylistAndPhase1Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmpdir = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmpdir.cleanup)
        config = dict(
            DATA_DIR=cls.tmpdir.name,
            SESSION_SECRET='test-secret-key-for-vip-and-playlists-123456',
            MEMBERS_ADMIN_KEY='test-admin-key-for-vip',
            AKIS_SKIP_WORKERS='1',
            AKIS_OCI_BUCKET='',
        )
        import linkten  # noqa: F401
        spec = importlib.util.spec_from_file_location('linkten._akis_vip_test_app', ROOT / 'linkten' / 'app.py')
        cls.app = importlib.util.module_from_spec(spec)
        with mock.patch.dict(os.environ, config), mock.patch.dict(sys.modules, {spec.name: cls.app}):
            spec.loader.exec_module(cls.app)
        if cls.app.state._conn is not None:
            cls.addClassCleanup(cls.app.state._conn.close)
        cls.client = cls.app.app.test_client()

    def test_vip_management_session_badges_and_quota_bypass(self):
        acc = self.app.accounts
        vip_id = acc.create('vip@example.com', 'VeryStrongPass123!', approved=True)
        std_id = acc.create('std@example.com', 'VeryStrongPass123!', approved=True)

        # Grant VIP via internal dashboard endpoint
        res = self.client.post(
            '/internal/video-members',
            json={'id': vip_id, 'action': 'grant_vip'},
            headers={'X-Members-Key': 'test-admin-key-for-vip'},
        )
        self.assertEqual(res.status_code, 200)

        listing_res = self.client.get(
            '/internal/video-members',
            headers={'X-Members-Key': 'test-admin-key-for-vip'},
        )
        self.assertEqual(listing_res.status_code, 200)
        by_id = {m['id']: m for m in listing_res.get_json()['members']}
        self.assertTrue(by_id[vip_id]['is_vip'])
        self.assertFalse(by_id[std_id]['is_vip'])

        # Session and profile payloads reflect VIP status cleanly
        vip_token = acc.issue_session(vip_id, remember=False)
        acc.update_profile(vip_id, vip_token, {'action': 'name', 'display_name': 'VIP Arda', 'username': 'viparda'})
        acc.update_profile(vip_id, vip_token, {'action': 'visibility', 'profile_public': True})

        vip_client = self.app.app.test_client()
        vip_client.set_cookie(self.app.COOKIE, vip_token, path=self.app.BASE)
        sess = vip_client.get('/indir/api/session').get_json()
        self.assertTrue(sess['authenticated'])
        self.assertTrue(sess['is_vip'])

        pub_html = self.client.get('/indir/@viparda').get_data(as_text=True)
        self.assertIn('is-plus', pub_html)
        self.assertIn('linkten+', pub_html)

        # Standard member stays blocked above 4 non-Spotify jobs while VIP bypasses personal limit
        with self.app.lock:
            for idx in range(self.app.MEMBER_PENDING):
                self.app.jobs[f'stdjob{idx:026d}'] = {
                    'id': f'stdjob{idx:026d}',
                    'owner': f'member:{std_id}',
                    'status': 'downloading',
                    'platform': 'YouTube',
                    'updated': 9e9,
                }
            with self.assertRaises(ValueError):
                self.app.admit_work(f'member:{std_id}', 1)
            for idx in range(self.app.MEMBER_PENDING):
                self.app.jobs[f'vipjob{idx:026d}'] = {
                    'id': f'vipjob{idx:026d}',
                    'owner': f'member:{vip_id}',
                    'status': 'downloading',
                    'platform': 'YouTube',
                    'updated': 9e9,
                }
            self.app.admit_work(f'member:{vip_id}', 1)

        # Revoking VIP removes privilege and badge
        rev = self.client.post(
            '/internal/video-members',
            json={'id': vip_id, 'action': 'revoke_vip'},
            headers={'X-Members-Key': 'test-admin-key-for-vip'},
        )
        self.assertEqual(rev.status_code, 200)
        self.assertFalse(acc.is_vip(vip_id))
        sess2 = vip_client.get('/indir/api/session').get_json()
        self.assertFalse(sess2['is_vip'])

    def test_youtube_and_ytmusic_playlist_validation_and_batch_video_mode(self):
        from linkten.url_rules import is_youtube_playlist_url
        with mock.patch.object(socket, 'getaddrinfo', return_value=[(socket.AF_INET, socket.SOCK_STREAM, 6, '', ('93.184.216.34', 443))]):
            yt_url = 'https://www.youtube.com/playlist?list=PL1234567890abcdef'
            ytm_url = 'https://music.youtube.com/playlist?list=OLAK5uy_1234567890abcdef'
            self.assertEqual(is_youtube_playlist_url(yt_url), ('PL1234567890abcdef', False))
            self.assertEqual(is_youtube_playlist_url(ytm_url), ('OLAK5uy_1234567890abcdef', True))
            self.assertEqual(self.app.validate_url(yt_url), (yt_url, 'YouTube'))
            self.assertEqual(self.app.validate_url(ytm_url), (ytm_url, 'YouTube'))
            with self.assertRaises(ValueError):
                self.app.validate_url('https://www.youtube.com/playlist?list=WL')

            acc = self.app.accounts
            mid = acc.create('plist@example.com', 'VeryStrongPass123!', approved=True)
            tok = acc.issue_session(mid, remember=False)
            cli = self.app.app.test_client()
            cli.set_cookie(self.app.COOKIE, tok, path=self.app.BASE)

            col_id = 'a' * 32
            col_dir = Path(self.tmpdir.name) / col_id
            col_dir.mkdir(parents=True, exist_ok=True)
            tracks = [
                {
                    'index': 1,
                    'id': 'dQw4w9WgXcQ',
                    'url': 'https://www.youtube.com/watch?v=dQw4w9WgXcQ',
                    'title': 'Sample Video 1',
                    'artist': 'Channel One',
                    'duration': 180,
                    'thumbnail': 'https://i.ytimg.com/vi/dQw4w9WgXcQ/hqdefault.jpg',
                },
                {
                    'index': 2,
                    'id': 'jNQXAC9IVRw',
                    'url': 'https://www.youtube.com/watch?v=jNQXAC9IVRw',
                    'title': 'Sample Video 2',
                    'artist': 'Channel Two',
                    'duration': 95,
                    'thumbnail': 'https://i.ytimg.com/vi/jNQXAC9IVRw/hqdefault.jpg',
                },
            ]
            (col_dir / 'spotify-collection.json').write_text(json.dumps({'tracks': tracks}), encoding='utf-8')
            with self.app.lock:
                self.app.jobs[col_id] = {
                    'id': col_id,
                    'owner': f'member:{mid}',
                    'platform': 'YouTube',
                    'status': 'ready',
                    'spotify_kind': 'playlist',
                    'spotify_tracks': tracks,
                    'updated': 9e9,
                }
            res = cli.post('/indir/api/batch', json={
                'urls': [t['url'] for t in tracks],
                'mode': 'video',
                'quality': 720,
                'collection_id': col_id,
            })
            self.assertEqual(res.status_code, 202)
            items = res.get_json()['items']
            self.assertEqual(len(items), 2)
            with self.app.lock:
                first = self.app.jobs[items[0]['id']]
                self.assertEqual(first['mode'], 'video')
                self.assertEqual(first['requested_quality'], 720)
                self.assertEqual(first['title'], 'Sample Video 1')

    def test_web_routes_404_favicon_webmanifest_and_ops_guards(self):
        r404 = self.client.get('/indir/olmayan-bir-adres-xyz')
        self.assertEqual(r404.status_code, 404)
        self.assertIn('Aradığın sayfa bulunamadı', r404.get_data(as_text=True))

        mid = self.app.accounts.create('notfound@example.com', 'NotFoundPass123!', approved=True)
        tok = self.app.accounts.issue_session(mid, remember=False)
        cli = self.app.app.test_client()
        cli.set_cookie(self.app.COOKIE, tok, path=self.app.BASE)
        r_api_404 = cli.get('/indir/api/yok-boyle-bir-uc-nokta')
        self.assertEqual(r_api_404.status_code, 404)
        self.assertEqual(r_api_404.mimetype, 'application/json')
        try:
            self.app.accounts.manage(mid, 'delete')
        except Exception:
            pass

        r_fav = self.client.get('/favicon.ico')
        self.assertEqual(r_fav.status_code, 200)

        r_man = self.client.get('/indir/static/manifest.webmanifest')
        self.assertEqual(r_man.status_code, 200)
        self.assertEqual(r_man.mimetype, 'application/manifest+json')

        # Network guard blocks IPv4-mapped loopback
        import linkten.network_guard as network_guard
        with mock.patch.object(socket, 'getaddrinfo', return_value=[(socket.AF_INET6, socket.SOCK_STREAM, 6, '', ('::ffff:127.0.0.1', 443, 0, 0))]):
            with self.assertRaises(ValueError):
                network_guard.validate_destination('https://rebind.example/video.mp4')

        # Healthcheck must publish disk alerts too (regression check for removed `if key!='disk'`)
        hc = (ROOT / 'ops' / 'healthcheck_akis.py').read_text(encoding='utf-8')
        self.assertNotIn("if key!='disk'", hc)
        self.assertNotIn("if key != 'disk'", hc)

        # Backup includes avatars and restore supports root-relative restic layout
        bk = (ROOT / 'ops' / 'backup_akis.py').read_text(encoding='utf-8')
        self.assertIn("DATA / 'avatars'", bk)
        rs = (ROOT / 'ops' / 'akis-restore').read_text(encoding='utf-8')
        self.assertIn('STAGE="$TARGET"', rs)


if __name__ == '__main__':
    unittest.main()
