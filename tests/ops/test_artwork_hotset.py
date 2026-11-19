import importlib.util
from pathlib import Path
import sqlite3
import unittest
from unittest.mock import patch
import urllib.error
import urllib.parse

spec = importlib.util.spec_from_file_location('artwork_hotset',
    Path(__file__).parents[2] / 'ops/jellyfin/artwork_hotset.py')
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


def item(number, kind='Movie', tag='revision-1'):
    return {'Id': format(number, '032x'), 'Type': kind,
            'ImageTags': {'Primary': tag}, 'BackdropImageTags': ['backdrop-1']}


class HotsetTests(unittest.TestCase):
    def setUp(self):
        self.state = m.open_state(':memory:')
        self.status = {'state': 'running', 'attempted': 0, 'ready': 0,
                       'failed': 0, 'by_kind': {}, 'bytes_prepared': 0}
        self.addCleanup(self.state.close)

    def run_batch(self, client, pressure=lambda: None, limit=160):
        m.warm_batch(self.state, m.build_queue([item(1)]), client, pressure,
                     self.status, lambda: None, max_requests=limit,
                     now=lambda: 1800000000, sleep=lambda _: None)

    def test_real_client_dimensions_and_both_formats(self):
        jobs = m.variants(item(1))
        self.assertTrue(any('maxWidth=320&maxHeight=480' in j['path'] for j in jobs))
        self.assertTrue(any('fillWidth=297&fillHeight=446&quality=96' in j['path'] for j in jobs))
        self.assertEqual({j['format'] for j in jobs}, {'jpeg', 'webp'})
        self.assertEqual(len({j['key'] for j in jobs}), len(jobs))

    def test_any_season_episode_is_eligible_and_missing_images_not_requested(self):
        episode = item(2, 'Episode')
        episode.update(ParentIndexNumber=8, IndexNumber=12)
        self.assertTrue(m.variants(episode))
        episode['ImageTags'] = {}
        episode['BackdropImageTags'] = []
        self.assertEqual(m.variants(episode), [])

    def test_no_arbitrary_paths_or_unsupported_entity_types(self):
        malicious = item(1)
        malicious['Id'] = '../../Sessions/Logout?x='
        self.assertEqual(m.variants(malicious), [])
        self.assertEqual(m.variants(item(1, 'Folder')), [])

    def test_fair_queue_and_duplicate_elimination(self):
        jobs = m.build_queue([item(1), item(2), item(1)])
        self.assertIn(format(1, '032x'), jobs[0]['path'])
        self.assertIn(format(2, '032x'), jobs[1]['path'])
        self.assertEqual(len(jobs), len({j['key'] for j in jobs}))

    def test_changed_image_tag_invalidates_progress(self):
        before = m.build_queue([item(1)])
        after = m.build_queue([item(1, tag='revision-2')])
        primary_before = {j['key'] for j in before if '/Primary?' in j['path']}
        primary_after = {j['key'] for j in after if '/Primary?' in j['path']}
        self.assertFalse(primary_before & primary_after)

    def test_playback_resource_and_disk_guards(self):
        self.assertTrue(m.active_playback([{'NowPlayingItem': {'Id': 'x'}}]))
        self.assertFalse(m.active_playback([{'NowPlayingItem': {'Id': 'x'},
                                            'PlayState': {'IsPaused': True}}]))
        self.assertEqual(m.resource_reason(1, 4*m.GIB, 19*m.GIB, 0), 'paused_disk')
        self.assertEqual(m.resource_reason(1, 4*m.GIB, 30*m.GIB, 8*m.GIB), 'paused_cache_budget')
        self.assertEqual(m.resource_reason(1.6, 4*m.GIB, 30*m.GIB, 0), 'paused_resources')
        self.assertEqual(m.resource_reason(1, 2*m.GIB, 30*m.GIB, 0), 'paused_resources')
        self.assertIsNone(m.resource_reason(1, 4*m.GIB, 30*m.GIB, 0))

    def test_pause_does_not_fetch_or_charge_budget(self):
        class Client:
            def image(self, job):
                raise AssertionError('must not fetch during playback')
        self.run_batch(Client(), lambda: 'paused_playback')
        self.assertEqual(self.status['attempted'], 0)
        self.assertEqual(self.status['state'], 'paused_playback')
        self.assertEqual(self.state.execute('SELECT attempts FROM budget').fetchone()[0], 0)

    def test_success_persists_and_restart_skips_ready_variants(self):
        class Client:
            def image(self, job):
                return 120
        self.run_batch(Client(), limit=3)
        self.assertEqual(self.status['ready'], 3)
        self.assertEqual(self.status['bytes_prepared'], 360)
        queue = m.pending(self.state, m.build_queue([item(1)]), 1800000001)
        self.assertEqual(len(queue), len(m.build_queue([item(1)])) - 3)

    def test_failed_download_not_marked_ready_and_retry_is_delayed(self):
        class Client:
            def image(self, job):
                raise urllib.error.HTTPError('local', 503, '', {}, None)
        self.run_batch(Client())
        self.assertEqual(self.status['state'], 'paused_errors')
        self.assertEqual(self.status['attempted'], 3)
        self.assertEqual(self.status['ready'], 0)
        self.assertEqual(self.state.execute('SELECT count(*) FROM ready WHERE done>0').fetchone()[0], 0)
        self.assertEqual(self.state.execute('SELECT attempts FROM budget').fetchone()[0], 3)
        self.assertEqual(self.state.execute('SELECT min(retry) FROM ready').fetchone()[0], 1800021600)

    def test_auth_failure_stops_after_one_request(self):
        class Client:
            def image(self, job):
                raise urllib.error.HTTPError('local', 401, '', {}, None)
        self.run_batch(Client())
        self.assertEqual(self.status['state'], 'paused_auth')
        self.assertEqual(self.status['attempted'], 1)

    def test_daily_limit_is_persistent(self):
        day = m.time.strftime('%Y-%m-%d', m.time.gmtime(1800000000))
        self.state.execute('INSERT INTO budget VALUES (?, ?)', (day, m.DAILY_LIMIT))
        self.state.commit()
        class Client:
            def image(self, job):
                raise AssertionError('daily budget exhausted')
        self.run_batch(Client())
        self.assertEqual(self.status['state'], 'daily_budget')
        self.assertEqual(self.status['attempted'], 0)

    def test_time_budget_stops_before_fetch(self):
        class Client:
            def image(self, job):
                raise AssertionError('time exhausted')
        with patch.object(m.time, 'time', return_value=1800000000):
            clock = iter([0, 11])
            m.warm_batch(self.state, m.build_queue([item(1)]), Client(), lambda: None,
                         self.status, lambda: None, seconds=10,
                         monotonic=lambda: next(clock))
        self.assertEqual(self.status['attempted'], 0)

    def test_selection_keeps_resume_nextup_and_later_season_parents(self):
        class Client:
            def json(self, path):
                if path == '/Users':
                    return [{'Id': format(20, '032x')},
                            {'Id': format(21, '032x'), 'Policy': {'IsDisabled': True}}]
                if '/Items/Resume?' in path:
                    result = item(2, 'Episode')
                    result['SeriesId'] = format(3, '032x')
                    return {'Items': [result]}
                if path.startswith('/Shows/NextUp?'):
                    return {'Items': [item(4, 'Episode')]}
                if path.startswith('/Items?Recursive'):
                    return {'Items': [item(5), item(4, 'Episode')]}
                if path.startswith('/Items?Ids='):
                    return {'Items': [item(3, 'Series')]}
                if path.startswith('/Shows/'):
                    return {'Items': []}
                raise AssertionError(path)
        with patch.object(m, 'recent_image_items', return_value=[]):
            items, sources, partial = m.select_items(Client())
        self.assertEqual([i['Id'] for i in items], [format(i, '032x') for i in [2, 4, 3, 5]])
        self.assertEqual(sources, {'resume': 1, 'next_up': 1, 'recent': 1, 'parent': 1})
        self.assertEqual(partial, 0)

    def test_image_response_requires_nonempty_bounded_image(self):
        class Response:
            headers = {'Content-Type': 'text/html'}
            def __enter__(self): return self
            def __exit__(self, *args): pass
        with patch.object(m.urllib.request, 'urlopen', return_value=Response()):
            with self.assertRaises(ValueError):
                m.Client('a'*32).image(m.variants(item(1))[0])
        Response.headers = {'Content-Type': 'image/jpeg'}
        Response.read = lambda self, limit: b''
        with patch.object(m.urllib.request, 'urlopen', return_value=Response()):
            with self.assertRaises(ValueError):
                m.Client('a'*32).image(m.variants(item(1))[0])

    def test_recent_requests_ignore_queries_and_arbitrary_paths(self):
        class Result:
            stdout = '\n'.join([
                'ip "GET /Items/' + format(1, '032x') + '/Images/Primary HTTP/1.1" 200',
                'ip "GET /Items/' + format(2, '032x') + '/Images/Primary HTTP/1.1" 200',
                'ip "GET /Items/' + format(1, '032x') + '/Images/Logo HTTP/1.1" 200',
                'ip "GET /Items/../../Sessions/Images/Primary HTTP/1.1" 200',
                'ip "POST /Users/AuthenticateByName HTTP/1.1" 200',
            ])
        with patch.object(m.subprocess, 'run', return_value=Result()):
            self.assertEqual(m.recent_image_items(), [format(1, '032x'), format(2, '032x')])

    def test_aiostreams_episode_and_season_shapes_and_indexed_backdrop(self):
        episodes = m.variants(item(1, 'Episode'))
        for width in (320, 400, 480, 640, 800, 960):
            self.assertEqual(sum(j['path'].endswith('?maxWidth=' + str(width) + '&quality=90')
                                 for j in episodes), 2)
        seasons = m.variants(item(2, 'Season'))
        for width in (120, 160, 240):
            self.assertEqual(sum(j['path'].endswith('?maxWidth=' + str(width) + '&quality=90')
                                 for j in seasons), 2)
        backdrops = [j for j in episodes if j['kind'].endswith('_backdrop')]
        self.assertTrue(backdrops)
        self.assertTrue(all('/Images/Backdrop/0?' in j['path'] for j in backdrops))
        self.assertEqual(len(seasons), len({j['key'] for j in seasons}))

    def test_opened_series_episode_row_precedes_minor_poster_shapes(self):
        archive = [item(n) for n in range(100, 140)]
        episodes = [dict(item(n, 'Episode'), _hot_artwork=True) for n in range(1, 8)]
        seasons = [dict(item(20, 'Season'), _hot_artwork=True)]
        jobs = m.build_queue(archive + episodes + seasons)
        first = jobs[:7*4 + 6]
        self.assertEqual({j['kind'] for j in first}, {'episode_primary', 'season_primary'})
        self.assertEqual(len(first), len({j['key'] for j in first}))
        for number in range(1, 8):
            episode = [j for j in first if format(number, '032x') in j['path']]
            self.assertEqual({j['format'] for j in episode}, {'jpeg', 'webp'})
            self.assertTrue(any('maxWidth=400&quality=90' in j['path'] for j in episode))
            self.assertTrue(any('maxWidth=640&quality=90' in j['path'] for j in episode))

    def test_explicit_series_selects_all_anne_seasons_and_27_episodes(self):
        sid = 'fa98c2d7a9b6077a98f0f90db14e983e'
        calls = []
        class Client:
            def json(self, path):
                calls.append(path)
                if path.startswith('/Items?Ids='):
                    return {'Items': [dict(item(1, 'Series'), Id=sid)]}
                if '/Seasons?' in path:
                    return {'Items': [dict(item(20+n, 'Season'), IndexNumber=n+1)
                                      for n in range(3)]}
                if '/Episodes?' in path:
                    return {'Items': [dict(item(100+n, 'Episode'),
                                           ParentIndexNumber=n//10+1, IndexNumber=n%10+1)
                                      for n in range(27)]}
                raise AssertionError(path)
        selected, sources, partial = m.select_items(Client(), series_id=sid)
        self.assertEqual(len(selected), 31)
        self.assertEqual(sources, {'requested_series': 1, 'related_episode': 27,
                                   'related_season': 3})
        self.assertEqual(partial, 0)
        self.assertFalse(any('/Users' in p for p in calls))
        self.assertTrue(any('/Episodes?Limit=48&' in p for p in calls))
        self.assertFalse(any('SeasonId=' in p for p in calls if '/Episodes?' in p))
        urgent = m.build_queue(selected)[:132]
        self.assertEqual(sum(j['kind']=='episode_primary' for j in urgent), 108)
        self.assertEqual(sum(j['kind']=='season_primary' for j in urgent), 18)

    def test_later_resumed_season_warms_current_row_not_season_one(self):
        sid, season = format(7, '032x'), format(8, '032x')
        calls = []
        class Client:
            def json(self, path):
                calls.append(path)
                if path == '/Users': return [{'Id': format(1, '032x')}]
                if '/Items/Resume?' in path:
                    return {'Items': [dict(item(9, 'Episode'), SeriesId=sid,
                                           SeasonId=season, ParentIndexNumber=8)]}
                if path.startswith('/Items?Ids='):
                    return {'Items': [item(7, 'Series'), item(8, 'Season')]}
                if '/Episodes?' in path:
                    return {'Items': [dict(item(10, 'Episode'), ParentIndexNumber=8)]}
                return {'Items': []}
        with patch.object(m, 'recent_image_items', return_value=[]):
            selected, sources, partial = m.select_items(Client())
        episode_calls = [p for p in calls if '/Episodes?' in p]
        self.assertEqual(len(episode_calls), 1)
        self.assertIn('SeasonId=' + season, episode_calls[0])
        self.assertEqual(sources['related_episode'], 1)
        self.assertEqual(partial, 0)

    def test_selection_limits_unbounded_upstream_rows_and_read_budget(self):
        calls = []
        class Client:
            def json(self, path):
                calls.append(path)
                if path == '/Users': return [{'Id': format(n, '032x')} for n in range(1, 100)]
                if '/Resume?' in path or '/NextUp?' in path:
                    return {'Items': [dict(item(1000+len(calls)*100+n, 'Episode'),
                                           SeriesId=format(200+n, '032x'))
                                      for n in range(100)]}
                if '/Seasons?' in path:
                    return {'Items': [item(4000+n, 'Season') for n in range(100)]}
                if '/Episodes?' in path:
                    return {'Items': [item(5000+n, 'Episode') for n in range(100)]}
                return {'Items': []}
        with patch.object(m, 'recent_image_items', return_value=[]):
            selected, sources, _ = m.select_items(Client())
        self.assertLessEqual(len(calls), m.MAX_SELECTION_READS)
        self.assertLessEqual(sum('/Resume?' in p or '/NextUp?' in p for p in calls), 24)
        self.assertLessEqual(len(selected), m.MAX_SELECTED)
        self.assertLessEqual(sum('/Episodes?' in p for p in calls), 4)
        self.assertLessEqual(sources.get('related_episode', 0), 4*48)

    def test_explicit_series_rejects_arbitrary_paths_before_api(self):
        class Client:
            def json(self, path): raise AssertionError('must not call API')
        with self.assertRaises(ValueError):
            m.select_items(Client(), series_id='../../Sessions/Logout')

    def test_selection_read_exhaustion_is_reported_without_unbounded_calls(self):
        calls = []
        class Client:
            def json(self, path):
                calls.append(path)
                return [{'Id': format(1, '032x')}] if path == '/Users' else {'Items': []}
        with patch.object(m, 'MAX_SELECTION_READS', 1), \
             patch.object(m, 'recent_image_items', return_value=[]):
            selected, _, partial = m.select_items(Client())
        self.assertEqual(calls, ['/Users'])
        self.assertFalse(selected)
        self.assertEqual(partial, 1)

    def test_existing_episode_variant_keeps_its_persisted_key(self):
        jobs = m.variants(item(2, 'Episode'))
        old = next(j for j in jobs if j['path'].endswith('?maxWidth=480&quality=80')
                   and j['format'] == 'jpeg')
        self.assertEqual(old['key'], 'f366c5f0cdcd35651274015d60bd1e600cbdf7d04c6535d8507533daf2a1d5df')

    def test_related_episode_row_displaces_cold_candidates_when_full(self):
        sid = format(3, '032x')
        class Client:
            def json(self, path):
                if path == '/Users': return []
                if path.startswith('/Items?Ids='):
                    return {'Items': [dict(item(3, 'Series'), Id=sid)]}
                if path.startswith('/Items?Recursive'):
                    return {'Items': [item(100+n) for n in range(64)]}
                if '/Episodes?' in path:
                    return {'Items': [item(800+n, 'Episode') for n in range(7)]}
                return {'Items': []}
        with patch.object(m, 'MAX_SELECTED', 12), \
             patch.object(m, 'recent_image_items', return_value=[sid]):
            selected, sources, _ = m.select_items(Client())
        self.assertEqual(len(selected), 12)
        self.assertEqual(sources['related_episode'], 7)
        self.assertEqual(sum(sources.values()), len(selected))
        self.assertEqual(sum(i['Type']=='Episode' for i in selected), 7)

    def test_newest_browsed_series_keeps_priority_when_api_returns_it_last(self):
        recent = [format(n, '032x') for n in range(1, 6)]
        expanded = []
        class Client:
            def json(self, path):
                if path == '/Users': return []
                if path.startswith('/Items?Ids='):
                    return {'Items': [item(n, 'Series') for n in range(5, 0, -1)]}
                if '/Seasons?' in path:
                    expanded.append(path.split('/')[2])
                return {'Items': []}
        with patch.object(m, 'recent_image_items', return_value=recent):
            selected, _, _ = m.select_items(Client())
        self.assertEqual([i['Id'] for i in selected], recent)
        self.assertEqual(expanded, recent[:4])


    def test_cold_source_timeout_retries_in_minutes_not_hours(self):
        class Client:
            def image(self, job):
                raise TimeoutError('cold source read')
        self.run_batch(Client(), limit=1)
        self.assertEqual(self.status['ready'], 0)
        self.assertEqual(self.state.execute('SELECT retry FROM ready').fetchone()[0], 1800000300)


if __name__ == '__main__':
    unittest.main()
