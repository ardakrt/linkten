"""Media output, cancellation, batch validation and byte-accounting regression tests."""
import importlib
import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch, MagicMock

from accounts import Accounts
from media import estimate_sizes, output_options
from traffic_meter import consume


class MediaTests(unittest.TestCase):
    def test_separate_stream_estimates_and_mp3_duration(self):
        info=dict(duration=10,formats=[dict(height=720,vcodec='avc1',acodec='none',ext='mp4',filesize=1000),
            dict(vcodec='none',acodec='aac',filesize=250)])
        sizes=estimate_sizes(info,[720])
        self.assertEqual(sizes['video']['720'],1250)
        self.assertEqual(sizes['audio']['192'],240000)

    def test_unknown_size_is_not_zero(self):
        self.assertIsNone(estimate_sizes({'formats':[dict(height=360,vcodec='avc1',ext='mp4')]},[360])['video']['360'])

    def test_size_follows_extractor_preference_over_highest_bitrate(self):
        info=dict(formats=[dict(height=1080,vcodec='avc1',acodec='aac',ext='mp4',tbr=5000,filesize=2000),
            dict(height=1080,vcodec='av01',acodec='aac',ext='mp4',tbr=2500,filesize=1000)])
        self.assertEqual(estimate_sizes(info,[1080])['video']['1080'],1000)

    def test_audio_extracts_and_encodes_mp3(self):
        args=output_options(Path('output'),192,'audio','20M')
        self.assertIn('-x',args);self.assertEqual(args[args.index('--audio-format')+1],'mp3')
        self.assertEqual(args[args.index('--audio-quality')+1],'192K')


class FeatureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault('SESSION_SECRET','test-only')
        os.environ.setdefault('DATA_DIR',tempfile.mkdtemp())
        cls.module=importlib.import_module('app')

    def setUp(self):
        self.folder=tempfile.TemporaryDirectory();self.addCleanup(self.folder.cleanup)
        self.root=Path(self.folder.name);self.store=Accounts(self.root/'members.sqlite3')
        self.uid=self.store.create('features@example.com','feature-test-password',True)
        self.other=self.store.create('elsewhere@example.com','feature-test-password',True)
        self.ids=[];self.addCleanup(lambda:[self.module.jobs.pop(key,None) for key in self.ids])
        for attr,value in [('accounts',self.store),('DATA',self.root),('NGINX_ACCEL',False)]:
            handle=patch.object(self.module,attr,value);handle.start();self.addCleanup(handle.stop)
        self.auth=patch.object(self.store,'authenticate',return_value={'id':self.uid,'remember':False}).start()
        self.enqueue=patch.object(self.module.work,'put_nowait').start()
        self.addCleanup(patch.stopall);self.client=self.module.app.test_client()

    def job(self,status='ready',suffix='e'):
        key=suffix*32;self.ids.append(key)
        job=dict(id=key,status=status,owner='member:'+self.uid,qualities=['best',720],quality=720,
            url='https://www.youtube.com/watch?v=jNQXAC9IVRw',title='GÜZEL İŞIK',platform='YouTube',
            audio_available=True,updated=time.time(),timings={},_started=time.monotonic(),auto_prepare=False,size=4)
        self.module.jobs[key]=job;self.store.add_job(key,self.uid,'YouTube');return key,job

    def test_mp3_pipeline_and_attachment(self):
        key,job=self.job()
        result=self.client.post('/indir/api/jobs/'+key+'/download',json={'mode':'audio','quality':192})
        self.assertEqual(result.status_code,202);self.assertEqual(job['mode'],'audio')
        def convert(args,directory,*rest):
            self.assertIn('--audio-format',args);(directory/'video.mp3').write_bytes(b'ID3-test')
            return ''
        with patch.object(self.module,'run_process',side_effect=convert),patch.object(self.module.subprocess,'run') as probe:
            probe.return_value.stdout='5.0';self.module.process(key,'download')
        self.assertEqual(job['status'],'complete')
        response=self.client.get('/indir/api/jobs/'+key+'/file')
        self.assertEqual(response.status_code,200);self.assertEqual(response.mimetype,'audio/mpeg');response.close()
        self.assertEqual(self.store.download_history(self.uid)[0][0]['mode'],'audio')
        with patch.object(self.module,'NGINX_ACCEL',True):
            response=self.client.get('/indir/api/jobs/'+key+'/file')
            self.assertEqual(response.headers['X-Accel-Redirect'],'/_video_files/'+key+'/video.mp3')

    def test_invalid_audio_rate_and_no_audio_are_rejected(self):
        key,job=self.job()
        for rate in [0,720,True,'192']:
            self.assertEqual(self.client.post('/indir/api/jobs/'+key+'/download',json={'mode':'audio','quality':rate}).status_code,400)
        job['audio_available']=False
        self.assertEqual(self.client.post('/indir/api/jobs/'+key+'/download',json={'mode':'audio','quality':192}).status_code,400)
        job.pop('qualities');job['status']='queued'
        self.assertEqual(self.client.post('/indir/api/jobs/'+key+'/download',json={'quality':720}).status_code,400)

    def test_cancel_is_private_and_distinguishes_running(self):
        key,job=self.job('queued')
        self.auth.return_value={'id':self.other,'remember':False}
        self.assertEqual(self.client.post('/indir/api/jobs/'+key+'/cancel',json={}).status_code,404)
        self.auth.return_value={'id':self.uid,'remember':False}
        self.assertEqual(self.client.post('/indir/api/jobs/'+key+'/cancel',json={}).status_code,202)
        self.assertEqual(job['status'],'cancelled')
        self.assertEqual(self.client.post('/indir/api/jobs/'+key+'/cancel',json={}).status_code,409)
        job['status']='downloading'
        self.assertEqual(self.client.post('/indir/api/jobs/'+key+'/cancel',json={}).status_code,202)
        self.assertEqual(job['status'],'cancelling')

    def test_cancel_stops_only_the_active_extractor(self):
        key,job=self.job('downloading');job['cancel_requested']=True
        folder=self.root/key;folder.mkdir()
        proc=MagicMock();proc.poll.return_value=None
        with patch.object(self.module,'YTDLP_WORKER_PYTHON','worker-python'),patch.object(self.module,'extractor_worker',proc),patch.object(self.module,'stop_extractor') as stop:
            with self.assertRaises(self.module.Cancelled):self.module.run_process(['yt-dlp'],folder,900,key)
            stop.assert_called_once()

    def test_batch_validates_all_before_creating_and_deduplicates(self):
        url='https://www.youtube.com/watch?v=jNQXAC9IVRw'
        def validate(value):
            if value=='bad':raise ValueError()
            return value,'YouTube'
        with patch.object(self.module,'validate_url',side_effect=validate):
            response=self.client.post('/indir/api/batch',json={'urls':[url,'bad']})
            self.assertEqual(response.status_code,400);self.enqueue.assert_not_called()
            response=self.client.post('/indir/api/batch',json={'urls':[url,url]})
            self.assertEqual(response.status_code,202);self.assertEqual(len(response.json['items']),1)
            key=response.json['items'][0]['id'];self.ids.append(key)
            self.assertFalse(self.module.jobs[key]['auto_prepare']);self.enqueue.assert_called_once_with((key,'inspect'))
        self.assertEqual(self.client.post('/indir/api/batch',json={'urls':[url]*11}).status_code,400)

    def test_more_links_are_queued_without_changing_active_download(self):
        key,job=self.job('downloading')
        url='https://www.youtube.com/watch?v=zExseVP7C6o'
        with patch.object(self.module,'validate_url',return_value=(url,'YouTube')):
            response=self.client.post('/indir/api/inspect',json={'url':url})
        self.assertEqual(response.status_code,202)
        added=response.json['id'];self.ids.append(added)
        self.assertEqual(job['status'],'downloading');self.assertFalse(job.get('cancel_requested',False))
        self.assertEqual(self.module.jobs[added]['status'],'queued')
        self.assertEqual(self.module.jobs[added]['owner'],'member:'+self.uid)
        self.enqueue.assert_called_once_with((added,'inspect'))

    def test_additional_links_still_respect_queue_capacity(self):
        self.job('downloading')
        url='https://www.youtube.com/watch?v=zExseVP7C6o'
        with patch.object(self.module,'validate_url',return_value=(url,'YouTube')),patch.object(self.module.work,'full',return_value=True):
            self.assertEqual(self.client.post('/indir/api/inspect',json={'url':url}).status_code,429)
        self.enqueue.assert_not_called()

    def test_history_search_filter_delete_preserves_metrics_and_other_owner(self):
        key,job=self.job('complete');self.store.finish_job(key,'complete',job);self.store.record_download(self.uid,key,job)
        self.assertEqual(len(self.client.get('/indir/api/history?q=güzel%20işık&platform=YouTube').json['items']),1)
        self.assertEqual(self.client.get('/indir/api/history?platform=Instagram').json['items'],[])
        self.auth.return_value={'id':self.other,'remember':False}
        self.client.post('/indir/api/history/delete',json={'id':key})
        self.assertEqual(len(self.store.download_history(self.uid)[0]),1)
        self.auth.return_value={'id':self.uid,'remember':False}
        self.client.post('/indir/api/history/delete',json={'id':key})
        self.assertEqual(self.store.download_history(self.uid)[0],[])
        self.assertEqual(self.store.statistics()['totals']['downloads'],1)

    def test_byte_meter_counts_ranges_once_and_survives_rotation(self):
        key,job=self.job('complete');log=self.root/'download.log'
        log.write_bytes(('1.0 206 200 GET /indir/api/jobs/'+key+'/file\n').encode())
        consume(log,self.store.path);consume(log,self.store.path)
        self.assertEqual(self.store.statistics()['totals']['traffic_bytes'],200)
        with log.open('ab') as out:out.write(('2.0 200 500 GET /indir/api/jobs/'+key+'/file').encode())
        consume(log,self.store.path)
        self.assertEqual(self.store.statistics()['totals']['traffic_bytes'],200)
        rotated=Path(str(log)+'.1');log.rename(rotated)
        with rotated.open('ab') as out:out.write(b'\n')
        log.write_bytes(('3.0 200 50 GET /indir/api/jobs/'+key+'/file\n4.0 404 80 GET /indir/api/jobs/'+key+'/file\n').encode())
        consume(log,self.store.path);consume(log,self.store.path)
        stats=self.store.statistics();self.assertEqual(stats['totals']['traffic_bytes'],750)
        self.assertEqual(next(row for row in stats['users'] if row['id']==self.uid)['traffic_bytes'],750)

    def test_statistics_requires_internal_secret(self):
        self.assertEqual(self.client.get('/internal/video-statistics').status_code,403)
        with patch.object(self.module,'MEMBERS_ADMIN_KEY','test-only'):
            self.assertEqual(self.client.get('/internal/video-statistics',headers={'X-Members-Key':'test-only'}).status_code,200)
            self.assertEqual(self.client.get('/internal/video-statistics',headers={'X-Members-Key':'test-only'},environ_base={'REMOTE_ADDR':'8.8.8.8'}).status_code,403)

    def test_pwa_scope_icons_and_worker(self):
        manifest=json.loads((self.module.ROOT/'static/manifest.webmanifest').read_text(encoding='utf-8-sig'))
        self.assertEqual(manifest['scope'],'/indir/')
        for icon in manifest['icons']:
            self.assertTrue((self.module.ROOT/'static'/Path(icon['src']).name).is_file())
        response=self.client.get('/indir/sw.js');self.assertEqual(response.status_code,200)
        self.assertEqual(response.headers['Cache-Control'],'no-store');response.close()


if __name__=='__main__':unittest.main()
