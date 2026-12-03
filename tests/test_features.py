"""Media output, cancellation, batch validation and byte-accounting regression tests."""
import gc
import importlib
import json
import os
from pathlib import Path
import shutil
import tempfile
import time
import unittest
from urllib.parse import urlsplit
from unittest.mock import patch, MagicMock

from linkten.accounts import Accounts
from linkten.media import estimate_sizes, output_options
from linkten.traffic_meter import consume
from linkten.job_state import JobState, JobQueue
from linkten.progress_info import update_progress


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
        cls.module=importlib.import_module('linkten.app')

    def setUp(self):
        self.folder=tempfile.TemporaryDirectory()
        def _cleanup_folder():
            for attempt in range(6):
                gc.collect()
                try:
                    self.folder.cleanup()
                    return
                except PermissionError:
                    if attempt == 5:
                        shutil.rmtree(self.folder.name, ignore_errors=True)
                    else:
                        time.sleep(0.15)
        self.addCleanup(_cleanup_folder)
        self.root=Path(self.folder.name);self.store=Accounts(self.root/'members.sqlite3')
        self.uid=self.store.create('features@example.com','feature-test-password',True)
        self.other=self.store.create('elsewhere@example.com','feature-test-password',True)
        self.ids=[];self.addCleanup(lambda:[self.module.jobs.pop(key,None) for key in self.ids])
        for attr,value in [('accounts',self.store),('DATA',self.root),('NGINX_ACCEL',False),('state',JobState(self.root/'jobs.sqlite3'))]:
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

    def test_preview_is_owner_scoped_and_does_not_become_a_download(self):
        key,job=self.job();folder=self.root/key;folder.mkdir()
        self.auth.return_value={'id':self.other,'remember':False}
        self.assertEqual(self.client.post('/indir/api/jobs/'+key+'/preview',json={}).status_code,404)
        self.auth.return_value={'id':self.uid,'remember':False}
        self.assertEqual(self.client.post('/indir/api/jobs/'+key+'/preview',json={}).status_code,200)
        self.enqueue.assert_called_with((key,'preview'))
        job['_action']='preview'
        self.assertEqual(self.client.post('/indir/api/jobs/'+key+'/download',json={'mode':'audio','quality':192}).status_code,409)
        def create(args,directory,*rest):
            self.assertEqual(args[args.index('-f')+1],'worstaudio/worst')
            (directory/'source.m4a').write_bytes(b'audio-source')
            (directory/'sample.mp3').write_bytes(b'ID3-preview');return ''
        with patch.object(self.module,'run_process',side_effect=create),patch.object(self.module.subprocess,'run') as probe:
            probe.return_value.stdout='15.0';self.module.prepare_audio_preview(key)
        self.assertEqual(job['status'],'ready');self.assertEqual(job['preview_status'],'ready')
        response=self.client.get('/indir/api/jobs/'+key+'/preview/file')
        self.assertEqual(response.status_code,200);self.assertEqual(response.mimetype,'audio/mpeg');response.close()
        self.assertEqual(self.store.download_history(self.uid)[0],[])
        self.auth.return_value={'id':self.other,'remember':False}
        self.assertEqual(self.client.get('/indir/api/jobs/'+key+'/preview/file').status_code,404)

    def test_failed_preview_keeps_video_ready_and_rejects_long_sample(self):
        key,job=self.job();(self.root/key).mkdir()
        def create(args,directory,*rest):
            (directory/'source.m4a').write_bytes(b'audio-source')
            (directory/'sample.mp3').write_bytes(b'ID3-preview')
        with patch.object(self.module,'run_process',side_effect=create),patch.object(self.module.subprocess,'run') as probe:
            probe.return_value.stdout='600.0';self.module.prepare_audio_preview(key)
        self.assertEqual(job['status'],'ready');self.assertEqual(job['preview_status'],'error')
        self.assertFalse((self.root/key/'preview').exists())
        self.assertEqual(self.client.get('/indir/api/jobs/'+key+'/preview/file').status_code,404)
        job['audio_available']=False
        self.assertEqual(self.client.post('/indir/api/jobs/'+key+'/preview',json={}).status_code,409)

    def test_multi_video_preview_targets_requested_video_index(self):
        key,job=self.job();folder=self.root/key;folder.mkdir()
        job['platform']='X'
        job['url']='https://x.com/user/status/1234567890'
        job['selected_video']=1
        job['video_entries']=[
            {'index':1,'title':'V1','audio_available':True,'qualities':['best',720]},
            {'index':2,'title':'V2','audio_available':True,'qualities':['best',1080]},
        ]
        (folder/'source-entries.json').write_text('[{"id":"v1"},{"id":"v2"}]',encoding='utf-8')
        res=self.client.post('/indir/api/jobs/'+key+'/preview',json={'video_index':2})
        self.assertEqual(res.status_code,200)
        self.assertEqual(job['_preview_video'],2)
        def create(args,directory,*rest):
            self.assertIn('--load-info-json',args)
            self.assertIn('entry.info.json',args[args.index('--load-info-json')+1])
            (directory/'source.m4a').write_bytes(b'audio-v2')
            (directory/'sample-2.mp3').write_bytes(b'ID3-v2');return ''
        with patch.object(self.module,'run_process',side_effect=create),patch.object(self.module.subprocess,'run') as probe:
            probe.return_value.stdout='15.0';self.module.prepare_audio_preview(key)
        self.assertEqual(self.client.get('/indir/api/jobs/'+key+'/preview?video_index=2').json['status'],'ready')
        self.assertEqual(self.client.get('/indir/api/jobs/'+key+'/preview?video_index=1').json['status'],'idle')
        fres=self.client.get('/indir/api/jobs/'+key+'/preview/file?video_index=2')
        self.assertEqual(fres.status_code,200);self.assertEqual(fres.data,b'ID3-v2');fres.close()

    def test_history_period_and_kind_filters_compose_with_search(self):
        key,job=self.job('complete','a');self.store.record_download(self.uid,key,job)
        other,old=self.job('complete','b');old['mode']='audio';self.store.record_download(self.uid,other,old)
        with self.store.db() as db:db.execute('UPDATE download_history SET downloaded=? WHERE job_id=?',(time.time()-40*86400,other))
        self.assertEqual(len(self.client.get('/indir/api/history?period=7&kind=video&q=güzel&platform=YouTube').json['items']),1)
        self.assertEqual(self.client.get('/indir/api/history?period=30&kind=audio').json['items'],[])
        self.assertEqual(len(self.client.get('/indir/api/history?kind=audio').json['items']),1)
        for query in ['period=no','kind=no','period=today&tz=9999']:
            self.assertEqual(self.client.get('/indir/api/history?'+query).status_code,400)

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

    def test_retry_preserves_selected_format_and_is_private(self):
        key,job=self.job('error');job.update(mode='audio',quality=192,cancel_requested=True)
        self.auth.return_value={'id':self.other,'remember':False}
        self.assertEqual(self.client.post('/indir/api/jobs/'+key+'/retry',json={}).status_code,404)
        self.auth.return_value={'id':self.uid,'remember':False}
        self.assertEqual(self.client.post('/indir/api/jobs/'+key+'/retry',json={}).status_code,202)
        self.assertEqual(job['requested_quality'],192);self.assertEqual(job['mode'],'audio')
        self.assertTrue(job['auto_prepare']);self.assertFalse(job['cancel_requested'])
        self.assertEqual(self.client.post('/indir/api/jobs/'+key+'/retry',json={}).status_code,409)

    def test_audio_retry_reinspects_without_changing_bitrate_to_video_height(self):
        key,job=self.job('queued');job.update(mode='audio',quality=192,requested_quality=192,auto_prepare=True)
        def extract(args,directory,*rest):
            if '--dump-single-json' in args:
                return json.dumps(dict(title='Audio',duration=5,formats=[dict(height=720,vcodec='avc1',acodec='aac')]))
            self.assertEqual(args[args.index('--audio-quality')+1],'192K')
            (directory/'video.mp3').write_bytes(b'ID3-test');return ''
        with patch.object(self.module,'run_process',side_effect=extract),patch.object(self.module.subprocess,'run') as probe:
            probe.return_value.stdout='5.0';self.module.process(key,'inspect')
        self.assertEqual(job['status'],'complete');self.assertEqual(job['quality'],192)

    def test_queue_listing_and_bulk_cancel_are_owner_scoped(self):
        first,a=self.job('queued','a');second,b=self.job('queued','b');third,c=self.job('downloading','c')
        b['owner']='member:'+self.other
        work=JobQueue(self.module.jobs,self.module.state)
        with patch.object(self.module,'work',work):
            work.put((first,'inspect'));work.put((second,'inspect'))
            result=self.client.get('/indir/api/jobs').json
            self.assertEqual({j['id'] for j in result['items']},{first,third})
            self.assertNotIn('owner',result['items'][0]);self.assertNotIn('_action',result['items'][0])
            self.assertEqual(self.client.post('/indir/api/queue/cancel',json={}).json['count'],1)
            self.assertEqual(a['status'],'cancelled');self.assertEqual(b['status'],'queued');self.assertEqual(c['status'],'downloading')
            self.assertEqual(work.pending(),[(second,'inspect')])

    def test_restart_restores_pending_ready_and_finished_jobs(self):
        first,a=self.job('downloading','a');second,b=self.job('ready','b');third,c=self.job('complete','c')
        folder=self.root/third;folder.mkdir();(folder/'video.mp4').write_bytes(b'test')
        a['_action']='download';a['progress']=55
        for job in (a,b,c):self.module.state.save(job)
        for key in (first,second,third):self.module.jobs.pop(key)
        work=JobQueue(self.module.jobs,self.module.state)
        with patch.object(self.module,'work',work):
            self.module.restore_jobs()
            self.assertEqual(work.pending(),[(first,'download')])
            self.assertEqual(self.module.jobs[first]['status'],'queued')
            self.assertEqual(self.module.jobs[second]['status'],'ready')
            self.assertEqual(self.module.jobs[third]['status'],'complete')

    def test_restart_removes_expired_video_even_if_its_directory_is_recent(self):
        key, job = self.job('complete', 'e')
        folder = self.root / key
        folder.mkdir()
        (folder / 'video.mp4').write_bytes(b'test')
        job['_expires_at'] = time.time() - 1
        self.module.state.save(job)
        self.module.jobs.pop(key)
        with patch.object(self.module, 'work', JobQueue(self.module.jobs, self.module.state)):
            self.module.restore_jobs()
        self.assertFalse(folder.exists())
        self.assertNotIn(key, self.module.jobs)

    def test_restart_preserves_complete_image_jobs_and_expires_missing_ones(self):
        ok_id, ok_job = self.job('complete', 'a')
        ok_job.update(media_type='image', items=[{'index': 0}, {'index': 1}])
        ok_dir = self.root / ok_id
        ok_dir.mkdir()
        (ok_dir / 'photo-0.jpg').write_bytes(b'jpg0')
        (ok_dir / 'photo-1.jpg').write_bytes(b'jpg1')

        miss_id, miss_job = self.job('complete', 'b')
        miss_job.update(media_type='image', items=[{'index': 0}, {'index': 1}])
        miss_dir = self.root / miss_id
        miss_dir.mkdir()
        (miss_dir / 'photo-0.jpg').write_bytes(b'jpg0')

        for job in (ok_job, miss_job):
            self.module.state.save(job)
        for key in (ok_id, miss_id):
            self.module.jobs.pop(key)

        work = JobQueue(self.module.jobs, self.module.state)
        with patch.object(self.module, 'work', work):
            self.module.restore_jobs()
        self.assertEqual(self.module.jobs[ok_id]['status'], 'complete')
        self.assertEqual(self.module.jobs[miss_id]['status'], 'error')

    def test_reorder_preserves_other_members_slots_and_survives_restart(self):
        first,a=self.job('queued','a');second,b=self.job('queued','b');third,c=self.job('queued','c')
        b['owner']='member:'+self.other
        work=JobQueue(self.module.jobs,self.module.state)
        with patch.object(self.module,'work',work):
            for key in (first,second,third):work.put((key,'inspect'))
            self.assertEqual(self.client.post('/indir/api/queue/move',json={'id':third,'direction':-1}).status_code,200)
            self.assertEqual([i[0] for i in work.pending()],[third,second,first])
            saved=sorted(self.module.state.load(),key=lambda j:j['_order'])
            self.assertEqual([j['id'] for j in saved],[third,second,first])
            self.assertEqual(self.client.post('/indir/api/queue/move',json={'id':second,'direction':-1}).status_code,404)

    def test_transient_retry_is_bounded_and_success_is_retained(self):
        key,job=self.job('queued')
        work=MagicMock();work.get.side_effect=[(key,'inspect'),SystemExit()]
        def process(*args):
            if process.calls<2:
                process.calls+=1;raise self.module.TransientError('timeout')
            job['status']='ready'
        process.calls=0
        with patch.object(self.module,'work',work),patch.object(self.module,'process',side_effect=process),patch.object(self.module.time,'sleep'):
            with self.assertRaises(SystemExit):self.module.worker()
        self.assertEqual(process.calls,2);self.assertEqual(job['status'],'ready');self.assertEqual(job['retry_count'],2)
        work.task_done.assert_called_once()

    def test_access_errors_are_not_automatically_retried(self):
        key,job=self.job('queued');work=MagicMock();work.get.side_effect=[(key,'inspect'),SystemExit()]
        with patch.object(self.module,'work',work),patch.object(self.module,'process',side_effect=ValueError('Platform erişimi engelledi.')) as process:
            with self.assertRaises(SystemExit):self.module.worker()
        process.assert_called_once();self.assertEqual(job['status'],'error')

    def test_progress_combines_streams_and_reports_postprocessing(self):
        job=dict(mode='video',quality=720,estimates={'video':{'720':2000}},progress=0)
        for fmt,amount in [('video',1000),('audio',500)]:
            update_progress(job,'AKIS_PROGRESS '+json.dumps({'format':fmt,'progress':dict(downloaded_bytes=amount,total_bytes=1000,speed=100)}))
        self.assertEqual(job['downloaded_bytes'],1500);self.assertEqual(job['total_bytes'],2000)
        self.assertEqual(job['eta'],5);self.assertAlmostEqual(job['progress'],71.25)
        update_progress(job,'[Merger] Merging formats')
        self.assertEqual(job['phase'],'merge');self.assertIsNone(job['speed']);self.assertGreater(job['progress'],95)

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

    def test_dismiss_and_clear_remove_jobs_from_queue_and_state(self):
        key,job=self.job('cancelled')
        self.auth.return_value={'id':self.other,'remember':False}
        self.assertEqual(self.client.post('/indir/api/jobs/'+key+'/dismiss',json={}).status_code,404)
        self.auth.return_value={'id':self.uid,'remember':False}
        self.assertEqual(self.client.post('/indir/api/jobs/'+key+'/dismiss',json={}).status_code,200)
        self.assertNotIn(key,self.module.jobs)
        self.assertNotIn(key,[j['id'] for j in self.client.get('/indir/api/jobs').json['items']])
        k1,j1=self.job('complete','1');k2,j2=self.job('cancelled','2');k3,j3=self.job('queued','3')
        self.assertEqual(self.client.post('/indir/api/queue/clear',json={}).json['count'],2)
        remaining={j['id'] for j in self.client.get('/indir/api/jobs').json['items']}
        self.assertIn(k3,remaining);self.assertNotIn(k1,remaining);self.assertNotIn(k2,remaining)
        k4,j4=self.job('ready','4');k5,j5=self.job('ready','5')
        self.assertEqual(self.client.post('/indir/api/queue/clear',json={'include_ready':True,'exclude_id':k5}).json['count'],1)
        remaining2={j['id'] for j in self.client.get('/indir/api/jobs').json['items']}
        self.assertIn(k5,remaining2);self.assertNotIn(k4,remaining2)

    def test_cancel_stops_only_the_active_extractor(self):
        key,job=self.job('downloading');job['cancel_requested']=True
        folder=self.root/key;folder.mkdir()
        proc=MagicMock();proc.poll.return_value=None
        with patch.object(self.module,'YTDLP_WORKER_PYTHON','worker-python'),patch.object(self.module,'extractor_worker',proc),patch.object(self.module,'stop_extractor') as stop:
            with self.assertRaises(self.module.Cancelled):self.module.run_process([self.module.YTDLP],folder,900,key)
            stop.assert_called_once()

    def test_cancel_local_process_does_not_stop_persistent_extractor(self):
        key,job=self.job('downloading');job['cancel_requested']=True
        folder=self.root/key;folder.mkdir();proc=MagicMock();proc.pid=123
        with patch.object(self.module,'YTDLP_WORKER_PYTHON','worker-python'),patch.object(self.module.subprocess,'Popen',return_value=proc),patch.object(self.module.os,'killpg',create=True) as kill,patch.object(self.module.signal,'SIGKILL',9,create=True),patch.object(self.module,'stop_extractor') as stop:
            with self.assertRaises(self.module.Cancelled):self.module.run_process(['/usr/bin/ffmpeg'],folder,900,key)
            stop.assert_not_called();kill.assert_called_once();proc.wait.assert_called_once()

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
        self.assertEqual(manifest['scope'],'/')
        self.assertEqual(manifest['start_url'],'/?source=app')
        for icon in manifest['icons']:
            self.assertTrue((self.module.ROOT/'static'/Path(urlsplit(icon['src']).path).name).is_file())
        self.assertTrue((self.module.ROOT/'static/common.js').is_file())
        response=self.client.get('/indir/sw.js');self.assertEqual(response.status_code,200)
        self.assertEqual(response.headers['Cache-Control'],'no-store')
        self.assertIn(b'static/common.js',response.data);response.close()


    def test_download_validates_clip_fields_and_saves_name(self):
        key,job=self.job();job.update(duration=19)
        bad=self.client.post('/indir/api/jobs/'+key+'/download',json={'quality':720,'download_name':'Video','clip_start':10,'clip_end':25})
        self.assertEqual(bad.status_code,400)
        response=self.client.post('/indir/api/jobs/'+key+'/download',json={'quality':720,'download_name':'Video','clip_start':5,'clip_end':15})
        self.assertEqual(response.status_code,202)
        self.assertEqual(job['download_name'],'Video')
        self.assertEqual(job['clip_start'],5.0);self.assertEqual(job['clip_end'],15.0)

    def test_named_history_reprepare_is_private_and_prepares_full_audio(self):
        key,job=self.job('complete');job.update(mode='audio',quality=192,download_name='Audio',clip_start=2,clip_end=6)
        folder=self.root/key;folder.mkdir();(folder/'video.mp3').write_bytes(b'test')
        response=self.client.get('/indir/api/jobs/'+key+'/file');response.close()
        endpoint='/indir/api/history/'+key+'/prepare'
        self.auth.return_value={'id':self.other,'remember':False}
        self.assertEqual(self.client.post(endpoint,json={}).status_code,404)
        self.auth.return_value={'id':self.uid,'remember':False}
        result=self.client.post(endpoint,json={});self.assertEqual(result.status_code,202)
        fresh=self.module.jobs[result.json['id']];self.ids.append(result.json['id'])
        self.assertEqual((fresh['mode'],fresh['requested_quality'],fresh['download_name']),('audio',192,'Audio'))
        self.assertNotIn('clip_start',fresh);self.assertNotIn('clip_end',fresh)

    def test_full_download_does_not_reuse_legacy_clip(self):
        key,job=self.job('complete');job.update(requested_quality=720,clip_start=2,clip_end=6,_cache_key=self.module.video_key(job['url'],'YouTube'))
        folder=self.root/key;folder.mkdir();(folder/'video.mp4').write_bytes(b'test')
        with patch.object(self.module,'validate_url',return_value=(job['url'],'YouTube')):
            result=self.client.post('/indir/api/inspect',json={'url':job['url'],'quality':720})
        self.assertEqual(result.status_code,202);self.assertNotEqual(result.json['id'],key)
        self.ids.append(result.json['id'])

    def test_retired_video_preview_routes_are_unavailable(self):
        key,job=self.job()
        endpoint='/indir/api/jobs/'+key+'/video-preview'
        self.assertEqual(self.client.post(endpoint,json={}).status_code,404)
        self.assertEqual(self.client.get(endpoint+'/file').status_code,404)

    def test_history_and_settings_standalone_pages(self):
        for route,marker in [('/indir/gecmis',b'history.js'),('/indir/ayarlar',b'settings.js')]:
            response=self.client.get(route)
            self.assertEqual(response.status_code,200)
            self.assertIn(marker,response.data);response.close()
        for route,target in [('/indir/gecmis/','../gecmis'),('/indir/ayarlar/','../ayarlar')]:
            response=self.client.get(route)
            self.assertEqual(response.status_code,301)
            self.assertEqual(response.headers['Location'],target)
        self.auth.return_value=None
        for route in ('/indir/gecmis','/indir/ayarlar'):
            response=self.client.get(route)
            self.assertEqual(response.status_code,302)
            target=route.rsplit('/',1)[-1]
            self.assertEqual(response.headers['Location'],f'./?auth=1&next={target}')


if __name__=='__main__':unittest.main()
