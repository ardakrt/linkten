"""Unit and endpoint tests for Linkten Spotify track, album, and playlist downloader."""
import io
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch
import zipfile

os.environ.setdefault('SESSION_SECRET', 'test-spotify-secret-key-32bytes!')
if not os.environ.get('DATA_DIR'):
    import atexit
    _test_data_dir = tempfile.mkdtemp(prefix='linkten-test-')
    os.environ['DATA_DIR'] = _test_data_dir
    atexit.register(shutil.rmtree, _test_data_dir, ignore_errors=True)
os.environ.setdefault('AKIS_SKIP_WORKERS', '1')

import linkten.app as main_app
import linkten.spotify_media as spotify_media
from linkten.url_rules import video_key


SAMPLE_TRACK_ENTITY = {
    'type': 'track',
    'name': 'Never Gonna Give You Up',
    'title': 'Never Gonna Give You Up',
    'artists': [{'name': 'Rick Astley'}],
    'duration': 213573,
    'releaseDate': {'isoString': '1987-11-12T00:00:00Z'},
    'visualIdentity': {
        'image': [
            {'url': 'https://image-cdn-ak.spotifycdn.com/image/ab67616d00001e02baf89eb11ec7c657805d2da0', 'maxWidth': 300},
            {'url': 'https://image-cdn-ak.spotifycdn.com/image/ab67616d00004851baf89eb11ec7c657805d2da0', 'maxWidth': 64},
        ]
    },
}

SAMPLE_PLAYLIST_ENTITY = {
    'type': 'playlist',
    'name': 'Gece Yolculuğu',
    'subtitle': 'Arda',
    'coverArt': {'sources': [{'url': 'https://i.scdn.co/image/ab67706f00000002testcover', 'width': 640}]},
    'trackList': [
        {'uri': 'spotify:track:4cOdK2wGLETKBW3PvgPWqT', 'title': 'Never Gonna Give You Up', 'subtitle': 'Rick\u00a0Astley', 'duration': 213573},
        {'uri': 'spotify:track:7xGfFoTpQ2E7fRF5lN10tr', 'title': 'Run Away With Me', 'subtitle': 'Carly Rae Jepsen', 'duration': 251320},
    ],
}


class SpotifyMediaTests(unittest.TestCase):
    def test_url_parsing_and_canonical_keys(self):
        self.assertEqual(
            spotify_media.parse_spotify_url('https://open.spotify.com/track/4cOdK2wGLETKBW3PvgPWqT?si=abc123'),
            ('track', '4cOdK2wGLETKBW3PvgPWqT'),
        )
        self.assertEqual(
            spotify_media.parse_spotify_url('https://open.spotify.com/intl-tr/playlist/37i9dQZF1DXcBWIGoYBM5M?si=xyz'),
            ('playlist', '37i9dQZF1DXcBWIGoYBM5M'),
        )
        self.assertEqual(
            spotify_media.parse_spotify_url('https://open.spotify.com/album/1DFixLWuPkv3KT3TnV35m3'),
            ('album', '1DFixLWuPkv3KT3TnV35m3'),
        )
        for bad in (
            'http://open.spotify.com/track/4cOdK2wGLETKBW3PvgPWqT',
            'https://open.spotify.com/artist/0gxyHStUsqpMadRV0Di1Qt',
            'https://open.spotify.com/user/demo',
            'https://evil.spotify.com/track/4cOdK2wGLETKBW3PvgPWqT',
        ):
            self.assertIsNone(spotify_media.parse_spotify_url(bad))

        self.assertEqual(
            video_key('https://open.spotify.com/intl-tr/track/4cOdK2wGLETKBW3PvgPWqT?si=1', 'Spotify'),
            video_key('https://open.spotify.com/track/4cOdK2wGLETKBW3PvgPWqT', 'Spotify'),
        )

    def test_embed_parsing_and_cover_upgrade(self):
        track = spotify_media._parse_embed_entity('track', '4cOdK2wGLETKBW3PvgPWqT', SAMPLE_TRACK_ENTITY)
        self.assertEqual(track['kind'], 'track')
        self.assertEqual(track['artist'], 'Rick Astley')
        self.assertEqual(track['release_year'], '1987')
        self.assertAlmostEqual(track['duration'], 213.573, places=2)
        self.assertIn('ab67616d0000b273', track['thumbnail'])

        pl = spotify_media._parse_embed_entity('playlist', '37i9dQZF1DXcBWIGoYBM5M', SAMPLE_PLAYLIST_ENTITY)
        self.assertEqual(pl['kind'], 'playlist')
        self.assertEqual(len(pl['tracks']), 2)
        self.assertEqual(pl['tracks'][0]['artist'], 'Rick Astley')
        self.assertEqual(pl['tracks'][0]['url'], 'https://open.spotify.com/track/4cOdK2wGLETKBW3PvgPWqT')

    def test_candidate_scoring_prefers_official_audio_over_variants(self):
        track = {'title': 'Never Gonna Give You Up', 'artists': ['Rick Astley'], 'artist': 'Rick Astley', 'duration': 213.5}
        official = {'youtube_id': 'lYBUbBu4W08', 'title': 'Never Gonna Give You Up', 'artist': 'Rick Astley - Topic', 'meta': 'Song • 3:34', 'duration': 214, 'is_song_catalog': True}
        slowed = {'youtube_id': 'aaaaaaaaaaa', 'title': 'Never Gonna Give You Up (Slowed + Reverb)', 'artist': 'LoFi Edits', 'meta': '', 'duration': 260, 'is_song_catalog': False}
        karaoke = {'youtube_id': 'bbbbbbbbbbb', 'title': 'Never Gonna Give You Up Karaoke', 'artist': 'SingKing', 'meta': '', 'duration': 215, 'is_song_catalog': False}
        self.assertGreater(spotify_media.score_candidate(track, official), spotify_media.score_candidate(track, slowed))
        self.assertGreater(spotify_media.score_candidate(track, official), spotify_media.score_candidate(track, karaoke))

    def test_sqlite_match_cache_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(spotify_media.get_cached_match(tmp, '4cOdK2wGLETKBW3PvgPWqT'))
            spotify_media.save_cached_match(tmp, '4cOdK2wGLETKBW3PvgPWqT', 'lYBUbBu4W08', 'Never Gonna Give You Up', 214)
            hit = spotify_media.get_cached_match(tmp, '4cOdK2wGLETKBW3PvgPWqT')
            self.assertIsNotNone(hit)
            self.assertEqual(hit['youtube_id'], 'lYBUbBu4W08')
            spotify_media.invalidate_cached_match(tmp, '4cOdK2wGLETKBW3PvgPWqT')
            self.assertIsNone(spotify_media.get_cached_match(tmp, '4cOdK2wGLETKBW3PvgPWqT'))

    def test_interactive_inspection_publishes_record_before_download(self):
        track = spotify_media._parse_embed_entity('track', '4cOdK2wGLETKBW3PvgPWqT', SAMPLE_TRACK_ENTITY)
        candidate = {
            'title': 'Never Gonna Give You Up (Official Audio)',
            'url': 'https://www.youtube.com/watch?v=lYBUbBu4W08',
            'youtube_id': 'lYBUbBu4W08',
        }
        job_id = 'd47f2589335a40ca847f6d038be15d5b'
        job = dict(id=job_id, owner='guest:spotify-inspection-test', status='inspecting',
                   url='https://open.spotify.com/track/4cOdK2wGLETKBW3PvgPWqT', platform='Spotify', timings={})
        self.addCleanup(main_app.jobs.pop, job_id, None)
        main_app.jobs[job_id] = job
        with tempfile.TemporaryDirectory() as tmp, \
             patch.object(main_app, 'DATA', Path(tmp)), \
             patch.object(main_app.state, 'save'), \
             patch.object(spotify_media, 'fetch_spotify_metadata', return_value=track), \
             patch.object(spotify_media, 'match_spotify_candidates', return_value=[candidate]):
            main_app.process(job_id, 'inspect')
        public = main_app.public_job(job)
        self.assertEqual(public['status'], 'ready')
        self.assertEqual(public['spotify_source'], {key: candidate[key] for key in ('title', 'url')})
        self.assertNotIn('_spotify_candidates', public)

    def test_fallback_candidates_skip_excluded_art_track_and_prefer_clean_upload(self):
        track = {'id': 'abc1234567890123456789', 'title': 'Sorun Var', 'artists': ['Set', 'Wegh'], 'artist': 'Set, Wegh', 'duration': 133}
        ytm_vids = [
            {'youtube_id': 'deadArtTrk1', 'title': 'Sorun Var', 'artist': 'Set - Topic', 'meta': 'Song', 'duration': 133, 'is_song_catalog': False},
            {'youtube_id': 'slowed12345', 'title': 'Set & Wegh - Sorun Var (Slowed + Reverb)', 'artist': 'Editz', 'meta': '', 'duration': 160, 'is_song_catalog': False},
        ]
        yt_search = [
            {'id': 'typeBeat123', 'title': 'Wegh Type Beat "Sorun Var"', 'uploader': 'Beats', 'duration': 177},
            {'id': 'yKE_lDqLuk8', 'title': 'Set & Wegh - Sorun Var (Lyrics)', 'uploader': 'MusicTR', 'duration': 133},
        ]
        with patch.object(spotify_media, '_ytm_search', return_value=ytm_vids):
            cands = spotify_media.match_spotify_candidates(
                track, ytdlp_search_fn=lambda q: yt_search, exclude_ids={'deadArtTrk1'}, include_fallback=True,
            )
        self.assertTrue(cands)
        self.assertEqual(cands[0]['youtube_id'], 'yKE_lDqLuk8')
        self.assertNotIn('deadArtTrk1', [c['youtube_id'] for c in cands])

    def test_batch_endpoint_accepts_spotify_tracks_and_rejects_nested_playlists(self):
        email = f'spotify-test-{os.getpid()}-{id(self)}@example.com'
        password = 'SpotifyTestPassword123!'
        member_id = main_app.accounts.create(email, password, approved=True)
        token = main_app.accounts.login(email, password, False, 'test')
        client = main_app.app.test_client()
        client.set_cookie('video_auth', token, path='/indir')
        created_ids = []
        fake_addr = [(2, 1, 6, '', ('35.186.224.24', 443))]
        try:
            with patch.object(main_app.socket, 'getaddrinfo', return_value=fake_addr), \
                 patch.object(main_app.work, 'put_nowait'):
                ok_res = client.post('/indir/api/batch', json={
                    'urls': [
                        f'https://open.spotify.com/track/{i:022d}'
                        for i in range(1, 86)
                    ],
                    'mode': 'audio',
                    'quality': 320,
                })
                self.assertEqual(ok_res.status_code, 202, ok_res.get_data(as_text=True))
                items = ok_res.get_json()['items']
                self.assertEqual(len(items), 85)
                created_ids = [it['id'] for it in items]
                created_job = main_app.jobs[items[0]['id']]
                self.assertEqual(created_job['platform'], 'Spotify')
                self.assertEqual(created_job['mode'], 'audio')
                self.assertEqual(created_job['requested_quality'], 320)
                self.assertTrue(created_job['auto_prepare'])

                # Inspecting both a Spotify playlist and a regular YouTube video must still work
                # while 85 Spotify tracks are queued in the background.
                sp_inspect = client.post('/indir/api/inspect', json={
                    'url': 'https://open.spotify.com/playlist/37i9dQZF1DXcBWIGoYBM5M',
                })
                self.assertEqual(sp_inspect.status_code, 202, sp_inspect.get_data(as_text=True))
                created_ids.append(sp_inspect.get_json()['id'])

                yt_inspect = client.post('/indir/api/inspect', json={
                    'url': 'https://www.youtube.com/watch?v=dQw4w9WgXcQ',
                })
                self.assertEqual(yt_inspect.status_code, 202, yt_inspect.get_data(as_text=True))
                created_ids.append(yt_inspect.get_json()['id'])

                too_big_inspect = client.post('/indir/api/inspect', json={'url': 'https://open.spotify.com/track/' + ('a' * 4200)})
                self.assertEqual(too_big_inspect.status_code, 413)
                too_big_batch = client.post('/indir/api/batch', json={'urls': ['https://open.spotify.com/track/' + ('a' * 34000)]})
                self.assertEqual(too_big_batch.status_code, 413)
                main_app.restore_jobs()
                self.assertGreaterEqual(main_app.work.maxsize, 120)

                bad_res = client.post('/indir/api/batch', json={
                    'urls': ['https://open.spotify.com/playlist/37i9dQZF1DXcBWIGoYBM5M'],
                    'mode': 'audio',
                    'quality': 320,
                })
                self.assertEqual(bad_res.status_code, 400)
        finally:
            for jid in created_ids:
                main_app.jobs.pop(jid, None)
            try:
                main_app.accounts.manage(member_id, 'delete')
            except Exception:
                pass

    def test_queue_archive_returns_direct_mp3_for_one_and_zip_for_multiple(self):
        email = f'spotify-zip-{os.getpid()}-{id(self)}@example.com'
        password = 'SpotifyTestPassword123!'
        member_id = main_app.accounts.create(email, password, approved=True)
        token = main_app.accounts.login(email, password, False, 'test')
        client = main_app.app.test_client()
        client.set_cookie('video_auth', token, path='/indir')
        j1, j2, j3 = '1' * 32, '2' * 32, '3' * 32
        now = main_app.time.time()
        try:
            for jid, title, payload in (
                (j1, 'Wegh - Murabba', b'ID3-track-one'),
                (j2, 'Wegh - Murabba', b'ID3-track-two'),
            ):
                d = main_app.DATA / jid
                d.mkdir(parents=True, exist_ok=True)
                (d / 'video.mp3').write_bytes(payload)
                main_app.jobs[jid] = dict(
                    id=jid, owner='member:' + member_id, status='complete', platform='Spotify',
                    mode='audio', quality=320, title=title, url=f'https://open.spotify.com/track/{jid[:22]}',
                    updated=now, _expires_at=now + 3600, size=len(payload),
                )
            # Single requested ID -> direct MP3 (not ZIP)
            one = client.get(f'/indir/api/queue/archive?ids={j1}')
            self.assertEqual(one.status_code, 200)
            self.assertEqual(one.mimetype, 'audio/mpeg')
            self.assertEqual(one.data, b'ID3-track-one')
            one.close()

            # Multiple ready tracks -> ZIP_STORED archive with deduplicated clean filenames
            pack = client.get('/indir/api/queue/archive?name=Gece+Listesi')
            self.assertEqual(pack.status_code, 200)
            self.assertEqual(pack.mimetype, 'application/zip')
            self.assertIn('Gece Listesi [linkten.app].zip', pack.headers.get('Content-Disposition', ''))
            with zipfile.ZipFile(io.BytesIO(pack.data), 'r') as zf:
                names = sorted(zf.namelist())
                self.assertEqual(names, ['Wegh - Murabba (2).mp3', 'Wegh - Murabba.mp3'])
                self.assertEqual(zf.read('Wegh - Murabba.mp3'), b'ID3-track-one')
                self.assertEqual(zf.read('Wegh - Murabba (2).mp3'), b'ID3-track-two')
            pack.close()
        finally:
            for jid in (j1, j2, j3):
                main_app.jobs.pop(jid, None)
                shutil.rmtree(main_app.DATA / jid, ignore_errors=True)
            try:
                main_app.accounts.manage(member_id, 'delete')
            except Exception:
                pass

    def test_unlimited_member_quotas_flag_bypasses_member_job_caps(self):
        email = f'spotify-unlim-{os.getpid()}-{id(self)}@example.com'
        password = 'SpotifyTestPassword123!'
        member_id = main_app.accounts.create(email, password, approved=True)
        token = main_app.accounts.login(email, password, False, 'test')
        client = main_app.app.test_client()
        client.set_cookie('video_auth', token, path='/indir')
        fake_addr = [(2, 1, 6, '', ('35.186.224.24', 443))]
        created_ids = []
        orig_maxsize = main_app.work.maxsize
        try:
            now = main_app.time.time()
            for i in range(150):
                jid = f'9{i:031x}'
                created_ids.append(jid)
                main_app.jobs[jid] = dict(
                    id=jid, owner='member:' + member_id, status='complete', platform='Spotify',
                    mode='audio', quality=320, title=f'Track {i}', url=f'https://open.spotify.com/track/{i:022d}',
                    updated=now, _expires_at=now + 3600,
                )
            main_app.accounts.manage(member_id, 'grant_vip')
            with patch.object(main_app.socket, 'getaddrinfo', return_value=fake_addr), \
                 patch.object(main_app.work, 'put_nowait'):
                main_app.work.maxsize = 0
                res_batch = client.post('/indir/api/batch', json={
                    'urls': [f'https://open.spotify.com/track/{i:022d}' for i in range(200, 240)],
                    'mode': 'audio',
                    'quality': 320,
                })
                self.assertEqual(res_batch.status_code, 202, res_batch.get_data(as_text=True))
                created_ids.extend(it['id'] for it in res_batch.get_json()['items'])
                res_ins = client.post('/indir/api/inspect', json={'url': 'https://www.youtube.com/watch?v=dQw4w9WgXcQ'})
                self.assertEqual(res_ins.status_code, 202, res_ins.get_data(as_text=True))
                created_ids.append(res_ins.get_json()['id'])
        finally:
            main_app.work.maxsize = orig_maxsize
            for jid in created_ids:
                main_app.jobs.pop(jid, None)
            try:
                main_app.accounts.manage(member_id, 'delete')
            except Exception:
                pass

    def test_parallel_workers_and_collection_metadata_preseeding(self):
        self.assertGreaterEqual(len(main_app.worker_threads), 3)
        email = f'spotify-seed-{os.getpid()}-{id(self)}@example.com'
        password = 'SpotifyTestPassword123!'
        member_id = main_app.accounts.create(email, password, approved=True)
        token = main_app.accounts.login(email, password, False, 'test')
        client = main_app.app.test_client()
        client.set_cookie('video_auth', token, path='/indir')
        col_id = 'c' * 32
        col_dir = main_app.DATA / col_id
        created_ids = [col_id]
        fake_addr = [(2, 1, 6, '', ('35.186.224.24', 443))]
        try:
            col_dir.mkdir(parents=True, exist_ok=True)
            track_url = 'https://open.spotify.com/track/4cOdK2wGLETKBW3PvgPWqT'
            (col_dir / 'spotify-collection.json').write_text(json.dumps({
                'kind': 'playlist', 'id': '37i9dQZF1DXcBWIGoYBM5M', 'title': 'Gece',
                'thumbnail': 'https://i.scdn.co/image/ab67706f00000002testcover',
                'tracks': [{
                    'index': 1, 'id': '4cOdK2wGLETKBW3PvgPWqT', 'url': track_url,
                    'title': 'Never Gonna Give You Up', 'artist': 'Rick Astley',
                    'artists': ['Rick Astley'], 'album': 'Whenever You Need Somebody', 'duration': 213.5,
                }],
            }), encoding='utf-8')
            main_app.jobs[col_id] = dict(
                id=col_id, owner='member:' + member_id, status='ready', platform='Spotify',
                updated=main_app.time.time(),
            )
            with patch.object(main_app.socket, 'getaddrinfo', return_value=fake_addr), \
                 patch.object(main_app.work, 'put_nowait'):
                res = client.post('/indir/api/batch', json={
                    'urls': [track_url], 'mode': 'audio', 'quality': 320, 'collection_id': col_id,
                })
                self.assertEqual(res.status_code, 202, res.get_data(as_text=True))
                jid = res.get_json()['items'][0]['id']
                created_ids.append(jid)
                self.assertEqual(main_app.jobs[jid]['title'], 'Rick Astley - Never Gonna Give You Up')
                self.assertEqual(main_app.jobs[jid]['duration'], 213.5)
                self.assertTrue((main_app.DATA / jid / 'spotify-track.json').is_file())
        finally:
            for jid in created_ids:
                main_app.jobs.pop(jid, None)
                shutil.rmtree(main_app.DATA / jid, ignore_errors=True)
            try:
                main_app.accounts.manage(member_id, 'delete')
            except Exception:
                pass


if __name__ == '__main__':
    unittest.main()
