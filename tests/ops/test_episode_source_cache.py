import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('episode_source_cache',
    Path(__file__).parents[2] / 'ops/jellyfin/episode_source_cache.py')
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
NOW = 1800000000


def path(n):
    return '/config/metadata/library/aa/' + format(n, '032x') + '/poster.jpg'


class SourceTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.mount = Path(self.folder.name) / 'mount'
        self.mount.mkdir()
        self.state = m.open_state(':memory:')
        self.addCleanup(self.state.close)
        self.status = {'state': 'running', 'attempted': 0, 'ready': 0,
                       'failed': 0, 'bytes_read': 0}

    def write_image(self, source, body=b'\xff\xd8fixture-image'):
        target = self.mount / str(m.relative_image(source))
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(body)
        return target

    def seed(self, count=4):
        m.sync_catalog(self.state, [(path(i), 'rev1', str(i).zfill(5))
                                   for i in range(1, count + 1)], NOW)

    def run_batch(self, reader, pressure=lambda: None, limit=120, seconds=145, clock=lambda: 1):
        m.process_batch(self.state, m.select_batch(self.state, NOW, limit), pressure,
                        self.status, lambda: None, reader=reader, max_files=limit,
                        seconds=seconds, now=lambda: NOW, clock=clock)

    def test_only_remote_metadata_image_paths_allowed(self):
        for source in [path(1), path(1).replace('/config/metadata/', '/metadata/')]:
            self.assertTrue(str(m.relative_image(source)).startswith('library/aa/'))
        for source in ['/etc/passwd', '/media/shows/show/poster.jpg',
                       '/config/metadata/library/../secret.jpg',
                       '/config/metadata/library/a/./poster.jpg',
                       '/config/metadata/library/a//poster.jpg',
                       '/config/metadata/library/a/poster.strm',
                       '/config/metadata/library/a\\b/poster.jpg',
                       '/config/metadata/library/a/poster.jpg\n']:
            with self.subTest(source=source), self.assertRaises(ValueError):
                m.relative_image(source)

    def test_read_does_not_change_source_bytes_or_mtime(self):
        target = self.write_image(path(1))
        before = (target.read_bytes(), target.stat().st_mtime_ns)
        result = m.read_image(path(1), mount=self.mount)
        self.assertTrue(result['ready'])
        self.assertEqual(result['bytes'], len(before[0]))
        self.assertEqual((target.read_bytes(), target.stat().st_mtime_ns), before)

    def test_symlink_escape_is_not_read(self):
        outside = Path(self.folder.name) / 'outside.jpg'
        outside.write_bytes(b'\xff\xd8private-outside')
        target = self.mount / str(m.relative_image(path(1)))
        target.parent.mkdir(parents=True)
        try:
            target.symlink_to(outside)
        except OSError:
            self.skipTest('Symlink creation unavailable on this host')
        result = m.read_image(path(1), mount=self.mount)
        self.assertFalse(result['ready'])
        self.assertEqual(result['bytes'], 0)

    def test_missing_empty_invalid_and_oversize_never_ready(self):
        self.assertEqual(m.read_image(path(1), mount=self.mount)['reason'], 'missing')
        self.write_image(path(1), b'')
        self.assertFalse(m.read_image(path(1), mount=self.mount)['ready'])
        self.write_image(path(1), b'<html>not an image</html>')
        self.assertFalse(m.read_image(path(1), mount=self.mount)['ready'])
        target = self.write_image(path(1), b'\xff\xd8' + b'a' * 20)
        result = m.read_image(path(1), limit=8, mount=self.mount)
        self.assertEqual(result, {'ready': False, 'bytes': 0, 'reason': 'oversize'})
        self.assertEqual(target.stat().st_size, 22)

    def test_source_catalog_reads_only_and_filters_untrusted_paths(self):
        db = Path(self.folder.name) / 'jellyfin.sqlite'
        con = sqlite3.connect(str(db))
        con.executescript('CREATE TABLE BaseItems(Id TEXT,Type TEXT,DateCreated TEXT);'
                          'CREATE TABLE BaseItemImageInfos(ItemId TEXT,Path TEXT,DateModified TEXT,ImageType INTEGER);')
        con.executemany('INSERT INTO BaseItems VALUES (?,?,?)', [
            ('ep', 'MediaBrowser.Controller.Entities.TV.Episode', '2026-01-01'),
            ('season', 'MediaBrowser.Controller.Entities.TV.Season', '2026-01-02'),
            ('movie', 'MediaBrowser.Controller.Entities.Movies.Movie', '2026-01-03')])
        con.executemany('INSERT INTO BaseItemImageInfos VALUES (?,?,?,?)', [
            ('ep', path(1), 'v1', 0), ('ep', path(1), 'v2', 0),
            ('season', path(2), 'v1', 0), ('movie', path(3), 'v1', 0),
            ('ep', '/etc/passwd', 'v1', 0), ('ep', path(4), 'v1', 2)])
        con.commit()
        con.close()
        before = db.read_bytes()
        rows = m.source_catalog(db)
        self.assertEqual(set(rows), {(path(1), 'v2', '2026-01-01'), (path(2), 'v1', '2026-01-02')})
        self.assertEqual(db.read_bytes(), before)
        with patch.object(m, 'MAX_CATALOG_ROWS', 2), self.assertRaises(ValueError):
            m.source_catalog(db)
        self.assertEqual(db.read_bytes(), before)

    def test_sql_deadline_aborts_instead_of_using_partial_catalog(self):
        db = Path(self.folder.name) / 'jellyfin.sqlite'
        con = sqlite3.connect(str(db))
        con.executescript('CREATE TABLE BaseItems(Id INTEGER,Type TEXT,DateCreated TEXT);'
                          'CREATE TABLE BaseItemImageInfos(ItemId INTEGER,Path TEXT,DateModified TEXT,ImageType INTEGER);')
        con.executemany('INSERT INTO BaseItems VALUES (?, ?, ?)',
                        [(i, 'MediaBrowser.Controller.Entities.TV.Episode', '') for i in range(500)])
        con.executemany('INSERT INTO BaseItemImageInfos VALUES (?, ?, ?, 0)',
                        [(i, path(i), 'rev') for i in range(500)])
        con.commit()
        con.close()
        ticks = iter([0] + [100] * 10000)
        with self.assertRaises(sqlite3.OperationalError):
            m.source_catalog(db, seconds=1, clock=lambda: next(ticks))

    def test_changed_revision_resets_ready_and_retry(self):
        self.seed()
        self.state.execute('UPDATE catalog SET done=?,retry=? WHERE path=?', (NOW, NOW + 200, path(1)))
        self.state.commit()
        m.sync_catalog(self.state, [(path(1), 'rev2', 'latest')], NOW + 1)
        self.assertEqual(self.state.execute('SELECT revision,done,retry FROM catalog').fetchone(),
                         ('rev2', 0, 0))

    def test_cursor_persists_and_old_sources_are_not_starved_by_recent_sources(self):
        self.seed(20)
        first = m.select_batch(self.state, NOW, limit=6)
        self.assertEqual(len(first), 6)
        self.assertEqual(first[0]['path'], path(20))
        self.assertEqual(first[1]['path'], path(1))
        self.run_batch(lambda p, limit: {'ready': True, 'bytes': 4}, limit=6)
        cursor = m.meta(self.state, 'cursor')
        self.assertTrue(cursor)
        m.sync_catalog(self.state, [(path(i), 'rev1', str(i).zfill(5)) for i in range(1, 25)], NOW)
        second = m.select_batch(self.state, NOW, limit=6)
        self.assertEqual(second[0]['path'], path(24))
        self.assertTrue(any(j['sweep'] and j['path'] > cursor for j in second))

    def test_success_revisited_after_five_days_without_touching_vfs_metadata(self):
        self.seed(1)
        self.run_batch(lambda p, limit: {'ready': True, 'bytes': 100})
        self.assertEqual(self.status['ready'], 1)
        self.assertEqual(m.select_batch(self.state, NOW + 4*86400), [])
        self.assertTrue(m.select_batch(self.state, NOW + 5*86400))

    def test_resource_and_playback_pauses_do_not_read_or_charge_budget(self):
        self.seed()
        self.run_batch(lambda *args: self.fail('read while paused'), pressure=lambda: 'paused_playback')
        self.assertEqual(self.status['attempted'], 0)
        self.assertEqual(self.status['state'], 'paused_playback')
        self.assertEqual(self.state.execute('SELECT attempts FROM budget').fetchone()[0], 0)
        self.assertEqual(m.resource_reason(1, 4*m.GIB, 19*m.GIB, 0), 'paused_disk')
        self.assertEqual(m.resource_reason(1, 4*m.GIB, 30*m.GIB, 7*m.GIB), 'paused_cache_budget')
        self.assertEqual(m.resource_reason(1.6, 4*m.GIB, 30*m.GIB, 0), 'paused_resources')
        self.assertEqual(m.resource_reason(1, 2*m.GIB, 30*m.GIB, 0), 'paused_resources')

    def test_daily_limit_survives_batch_restart(self):
        self.seed()
        day = m.time.strftime('%Y-%m-%d', m.time.gmtime(NOW))
        self.state.execute('INSERT INTO budget VALUES (?,?)', (day, m.DAILY_LIMIT - 1))
        self.state.commit()
        self.run_batch(lambda p, limit: {'ready': True, 'bytes': 100})
        self.assertEqual(self.status['attempted'], 1)
        self.assertEqual(self.status['state'], 'daily_budget')
        self.assertEqual(self.state.execute('SELECT attempts FROM budget').fetchone()[0], m.DAILY_LIMIT)

    def test_timeout_does_not_mark_ready_and_charges_reserved_bytes(self):
        def timeout(*args, **kwargs):
            self.assertEqual(kwargs['timeout'], 10)
            raise subprocess.TimeoutExpired(args[0], 10)
        result = m.read_one(path(1), limit=1234, runner=timeout)
        self.assertEqual(result, {'ready': False, 'bytes': 1234, 'reason': 'timeout'})
        self.seed(4)
        self.run_batch(lambda p, limit: {'ready': False, 'bytes': limit, 'reason': 'timeout'})
        self.assertEqual(self.status['attempted'], 3)
        self.assertEqual(self.status['ready'], 0)
        self.assertEqual(self.status['bytes_read'], 3*m.MAX_FILE)
        self.assertEqual(self.status['state'], 'paused_errors')
        self.assertEqual(self.state.execute('SELECT count(*) FROM catalog WHERE done>0').fetchone()[0], 0)

    def test_partial_or_oversize_child_report_is_not_ready(self):
        class Result:
            stdout = json.dumps({'ready': True, 'bytes': m.MAX_FILE + 1, 'reason': 'ready'})
        result = m.read_one(path(1), runner=lambda *args, **kwargs: Result())
        self.assertFalse(result['ready'])
        self.assertEqual(result['bytes'], m.MAX_FILE)
        self.seed()
        self.run_batch(lambda p, limit: {'ready': False, 'bytes': 21, 'reason': 'partial'})
        self.assertEqual(self.status['ready'], 0)
        self.assertEqual(self.status['failed'], 3)

    def test_batch_bytes_and_file_count_are_bounded(self):
        self.seed(30)
        calls = []
        def full_file(source, limit):
            calls.append(limit)
            return {'ready': True, 'bytes': limit}
        self.run_batch(full_file)
        self.assertLessEqual(sum(calls), m.MAX_BATCH_BYTES)
        self.assertLess(m.MAX_BATCH_BYTES - sum(calls), m.MAX_FILE)
        self.assertLessEqual(max(calls), m.MAX_FILE)
        self.assertEqual(self.status['state'], 'batch_byte_budget')
        self.status = {'state': 'running', 'attempted': 0, 'ready': 0, 'failed': 0, 'bytes_read': 0}
        self.run_batch(lambda p, limit: {'ready': True, 'bytes': 4}, limit=2)
        self.assertEqual(self.status['attempted'], 2)

    def test_small_batch_remainder_does_not_defer_a_valid_next_image(self):
        self.seed(3)
        self.status['bytes_read'] = m.MAX_BATCH_BYTES - 2 * 1024**2
        self.run_batch(lambda *args: self.fail('a full per-file reservation is unavailable'))
        self.assertEqual(self.status['state'], 'batch_byte_budget')
        self.assertEqual(self.status['attempted'], 0)
        self.assertEqual(self.state.execute('SELECT count(*) FROM catalog WHERE retry>0').fetchone()[0], 0)

    def test_time_limit_stops_before_starting_another_child(self):
        self.seed()
        ticks = iter([0, 146])
        self.run_batch(lambda *args: self.fail('time exhausted'), clock=lambda: next(ticks))
        self.assertEqual(self.status['attempted'], 0)

    def test_error_diagnostics_are_useful_without_echoing_sensitive_messages(self):
        result = m.error_summary('catalog_read', sqlite3.OperationalError('disk I/O error'))
        self.assertEqual(result['error_reason'], 'sqlite_io')
        self.assertEqual(result['error_stage'], 'catalog_read')
        result = m.error_summary('catalog_read', sqlite3.OperationalError('interrupted'))
        self.assertEqual(result['error_reason'], 'sqlite_query_deadline')
        private = 'secret-token-example /private/source/path'
        result = m.error_summary('state_open', OSError(30, private))
        self.assertEqual(result['errno'], 30)
        self.assertNotIn(private, json.dumps(result))
        result = m.error_summary('session_check', ValueError(private))
        self.assertNotIn(private, json.dumps(result))


if __name__ == '__main__':
    unittest.main()
