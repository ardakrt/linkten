"""Regression tests for reserved metadata capacity, private reuse and write reduction."""
import json
import os
from pathlib import Path
import queue
import tempfile
import time
import unittest
from unittest.mock import patch

from linkten.job_state import JobQueue, JobState
from linkten.media import extension, output_options, transfer_profile
from linkten.reuse import reuse_images, reuse_metadata, reuse_output
from linkten.accounts import Accounts


class PerformanceTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.data = Path(self.folder.name)
        self.state = JobState(self.data / 'jobs.sqlite3')
        self.addCleanup(lambda: self.state._conn and self.state._conn.close())
        self.now = time.time()
        self.source = dict(id='a'*32, owner='member:a', _cache_key='YouTube:video',
                           status='complete', quality=720, updated=self.now, _expires_at=self.now+60)
        self.target = dict(self.source, id='b'*32, status='ready', updated=self.now+1)
        for job in (self.source, self.target):
            (self.data / job['id']).mkdir()
        (self.data / self.source['id'] / 'video.mp4').write_bytes(b'verified-file')
        (self.data / self.source['id'] / 'source.info.json').write_text(json.dumps({'title':'Source'}))
        self.jobs = {job['id']:job for job in (self.source,self.target)}

    def expired(self, job):
        return job.get('_expires_at',job['updated']+3600) <= time.time()

    def reuse(self):
        return reuse_output(self.target,self.jobs,self.data,self.expired,extension,3600)

    def test_reused_output_keeps_original_deadline_and_survives_source_deletion(self):
        result=self.reuse()
        self.assertEqual(result['_expires_at'], self.source['_expires_at'])
        source=self.data/self.source['id']/'video.mp4'
        target=self.data/self.target['id']/'video.mp4'
        self.assertEqual(source.stat().st_ino,target.stat().st_ino)
        source.unlink()
        self.assertEqual(target.read_bytes(), b'verified-file')

    def test_output_rejects_other_member_expired_missing_or_different_output(self):
        for changes in ({'owner':'member:b'},{'_expires_at':self.now-1},{'quality':1080},
                        {'mode':'audio'},{'ios_compatible':True},{'clip_start':2},
                        {'status':'downloading'},{'cancel_requested':True}):
            with self.subTest(changes=changes), patch.dict(self.source,changes):
                self.assertIsNone(self.reuse())
        (self.data/self.source['id']/'video.mp4').unlink()
        self.assertIsNone(self.reuse())

    def test_metadata_reuses_source_mtime_without_extending_signed_url_life(self):
        path=self.data/self.source['id']/'source.info.json'
        os.utime(path,(self.now-150,self.now-150))
        self.assertEqual(json.loads(reuse_metadata(self.target,self.jobs,self.data,self.expired))['title'],'Source')
        self.assertAlmostEqual((self.data/self.target['id']/'source.info.json').stat().st_mtime,path.stat().st_mtime,places=2)
        os.utime(path,(self.now-301,self.now-301))
        self.assertIsNone(reuse_metadata(self.target,self.jobs,self.data,self.expired))
        with patch.dict(self.source,owner='member:b'):
            self.assertIsNone(reuse_metadata(self.target,self.jobs,self.data,self.expired))

    def test_metadata_lane_works_while_both_download_workers_are_occupied(self):
        work=JobQueue(self.jobs,self.state)
        work.put((self.source['id'],'download'))
        work.put((self.target['id'],'download'))
        self.assertEqual(work.get()[1],'download')
        self.assertEqual(work.get()[1],'download')
        work.put((self.target['id'],'inspect'))
        self.assertEqual(work.get_inspection(timeout=.05),(self.target['id'],'inspect'))
        for _ in range(3):work.task_done()
        self.assertEqual(work.unfinished_tasks,0)

    def test_reserved_lane_does_not_start_automatic_video_downloads(self):
        self.target['auto_prepare']=True
        work=JobQueue(self.jobs,self.state)
        work.put((self.target['id'],'inspect'))
        with self.assertRaises(queue.Empty):work.get_inspection(timeout=.01)
        self.assertEqual(work.get(),(self.target['id'],'inspect'))
        work.task_done()

    def test_unchanged_snapshot_does_not_write_again(self):
        # Exercise the persistent connection used by the Linux service.
        with patch('linkten.job_state.os.name','posix'):
            self.state.save(self.source)
            with self.state.db() as db:before=db.total_changes
            self.state.save(self.source)
            with self.state.db() as db:self.assertEqual(db.total_changes,before)
            self.source['status']='cancelled'
            self.state.save(self.source)
            with self.state.db() as db:self.assertEqual(db.total_changes,before+1)

    def test_platform_profiles_are_isolated_bounded_and_control_log_frequency(self):
        with patch.dict(os.environ,DOWNLOAD_YOUTUBE_FRAGMENTS='4',DOWNLOAD_YOUTUBE_CHUNK_MIB='2'):
            self.assertEqual(transfer_profile('YouTube'),(4,2))
            self.assertEqual(transfer_profile('Instagram'),(10,10))
            args=output_options(self.data,720,'video','64M','YouTube')
            self.assertEqual(args[args.index('--concurrent-fragments')+1],'4')
            self.assertEqual(args[args.index('--progress-delta')+1],'0.5')
        with patch.dict(os.environ,DOWNLOAD_YOUTUBE_FRAGMENTS='900',DOWNLOAD_YOUTUBE_CHUNK_MIB='-2'):
            self.assertEqual(transfer_profile('YouTube'),(16,1))
        with patch.dict(os.environ,DOWNLOAD_YOUTUBE_FRAGMENTS='invalid'):
            self.assertEqual(transfer_profile('YouTube')[0],10)

    def test_reuse_images_hardlinks_verified_jpegs_for_same_owner(self):
        source_img=dict(id='1'*32,owner='member:a',_cache_key='Instagram:/p/abc',status='complete',
                        media_type='image',items=[dict(index=0,kind='image',size=5)],image_count=1,
                        title='Galeri',updated=self.now,_expires_at=self.now+60)
        target_img=dict(id='2'*32,owner='member:a',_cache_key='Instagram:/p/abc',status='inspecting',
                        include_photos=True,updated=self.now+1)
        for job in (source_img,target_img):(self.data/job['id']).mkdir()
        (self.data/source_img['id']/'photo-0.jpg').write_bytes(b'jpeg!')
        jobs={source_img['id']:source_img,target_img['id']:target_img}
        reused=reuse_images(target_img,jobs,self.data,self.expired)
        self.assertIsNotNone(reused)
        self.assertEqual(reused['size'],5)
        self.assertTrue((self.data/target_img['id']/'photo-0.jpg').samefile(self.data/source_img['id']/'photo-0.jpg'))
        target_img['include_photos']=False
        self.assertIsNone(reuse_images(target_img,jobs,self.data,self.expired))

    def test_shortcut_auth_cache_hits_and_clears_on_rotation_or_revocation(self):
        store=Accounts(self.data/'members.sqlite3')
        uid=store.create('cache@example.invalid','secret-password-123',True)
        token=store.rotate_shortcut(uid)
        first=store.authenticate_shortcut(token)
        self.assertEqual(first['id'],uid)
        with patch.object(store,'db',side_effect=AssertionError('should serve from cache')):
            cached=store.authenticate_shortcut(token)
        self.assertEqual(cached['id'],uid)
        newer=store.rotate_shortcut(uid)
        self.assertIsNone(store.authenticate_shortcut(token))
        self.assertEqual(store.authenticate_shortcut(newer)['id'],uid)
        store.revoke_shortcut(uid)
        self.assertIsNone(store.authenticate_shortcut(newer))


if __name__ == '__main__':
    unittest.main()
