import importlib.util
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import Mock,patch

root=Path(__file__).resolve().parents[2]
spec=importlib.util.spec_from_file_location('index_guard',root/'ops/jellyfin/jellyfin_index.py')
guard=importlib.util.module_from_spec(spec);spec.loader.exec_module(guard)
spec=importlib.util.spec_from_file_location('index_install',root/'ops/jellyfin/install_index_guard.py')
installer=importlib.util.module_from_spec(spec);spec.loader.exec_module(installer)


class IndexTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory();self.addCleanup(folder.cleanup)
        self.base=Path(folder.name)
        for name,filename in [('TARGETS','targets.json'),('RECOVERY','recovery.json'),('DB','jf.db')]:
            context=patch.object(guard,name,self.base/filename);context.start();self.addCleanup(context.stop)
        with sqlite3.connect(guard.DB) as con:con.execute('CREATE TABLE BaseItems(Id TEXT,Path TEXT,Type TEXT)')
        con.close()
        self.episode='/media/shows/Example/Season 04/E01.strm'

    def client(self,state='Idle',playing=False):
        return Mock(call=Mock(side_effect=lambda path,*body:[{'Key':'RefreshLibrary','State':state}] if path=='/ScheduledTasks' else [{'NowPlayingItem':{'Id':'x'}}] if path=='/Sessions' and playing else []))

    def test_queue_rejects_paths_outside_media_roots(self):
        guard.queue([self.episode,self.episode,'/etc/passwd','/media/shows/../secret.strm','/media/shows/item.strm','/media/shows/Test/poster.jpg'])
        self.assertEqual(guard.read(guard.TARGETS,[]),[self.episode])

    def test_verified_removal_retains_concurrent_new_paths(self):
        other=self.episode.replace('E01','E02')
        guard.queue([self.episode]);guard.queue([other]);guard.remove_verified({self.episode})
        self.assertEqual(guard.read(guard.TARGETS,[]),[other])

    def test_http_acceptance_is_not_database_evidence(self):
        self.assertEqual(guard.missing([self.episode]),[self.episode])
        with sqlite3.connect(guard.DB) as con:con.execute('INSERT INTO BaseItems VALUES(?,?,?)',('episode',self.episode,'TV.Episode'))
        con.close()
        self.assertEqual(guard.missing([self.episode]),[])

    def test_new_season_uses_known_series_parent(self):
        with sqlite3.connect(guard.DB) as con:con.execute('INSERT INTO BaseItems VALUES(?,?,?)',('series','/media/shows/Example','MediaBrowser.Controller.Entities.TV.Series'))
        con.close()
        self.assertEqual(guard.parent_items([self.episode]),{'series':'/media/shows/Example'})

    def test_existing_season_is_the_smallest_refresh_target(self):
        with sqlite3.connect(guard.DB) as con:
            con.executemany('INSERT INTO BaseItems VALUES(?,?,?)',[('series','/media/shows/Example','TV.Series'),('season','/media/shows/Example/Season 04','TV.Season')])
        con.close()
        self.assertEqual(guard.parent_items([self.episode]),{'season':'/media/shows/Example/Season 04'})

    def test_running_scan_is_not_started_again(self):
        client=self.client('Running');state={'first_missing':0}
        self.assertEqual(guard.fallback(client,state,1000),'scan_running')
        self.assertEqual(client.call.call_count,1)

    def test_grace_cooldown_and_playback_defer_global_scan(self):
        for state,client,expected in [({'first_missing':950},self.client(),'targeted_grace'),({'first_missing':0,'last_fallback':900},self.client(),'cooldown'),({'first_missing':0},self.client(playing=True),'waiting_playback')]:
            self.assertEqual(guard.fallback(client,state,1000),expected)
            self.assertFalse(any(call.args[0]=='/Library/Refresh' for call in client.call.call_args_list))

    def test_fallback_is_persisted_and_not_repeated_after_restart(self):
        client=self.client();state={'first_missing':0}
        with patch('shutil.disk_usage',return_value=Mock(free=10*1024**3)):
            self.assertEqual(guard.fallback(client,state,10000),'fallback_started')
            self.assertEqual(guard.fallback(client,guard.read(guard.RECOVERY,{}),10001),'cooldown')
        self.assertEqual(sum(call.args[0]=='/Library/Refresh' for call in client.call.call_args_list),1)

    def test_failed_submission_is_not_recorded_as_started(self):
        client=self.client();original=client.call.side_effect
        client.call.side_effect=lambda path,*body:(_ for _ in ()).throw(OSError()) if path=='/Library/Refresh' else original(path,*body)
        state={'first_missing':0}
        with patch('shutil.disk_usage',return_value=Mock(free=10*1024**3)),self.assertRaises(OSError):guard.fallback(client,state,10000)
        self.assertNotIn('last_fallback',state)

    def test_insufficient_disk_defers_scan(self):
        with patch('shutil.disk_usage',return_value=Mock(free=1024)):
            self.assertEqual(guard.fallback(self.client(),{'first_missing':0},10000),'waiting_disk')

    def test_installer_refuses_unknown_source_and_is_idempotent(self):
        with self.assertRaises(AssertionError):installer.patch_sync('print("unexpected")')
        source='import jellyfin_index\n'
        self.assertEqual(installer.patch_sync(source),source)


if __name__=='__main__':unittest.main()
