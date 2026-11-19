import time
from pathlib import Path
from unittest.mock import patch

from akis.shortcut_details import alternatives, best_source_size, quality_options, resolve_quality, stage_details
from tests.akis._shortcut_base import ShortcutTestMixin


class ShortcutDetailsTests(ShortcutTestMixin):
    def fixture(self, **extra):
        key='f'*32
        job=dict(id=key,owner='member:'+self.uid,status='ready',updated=time.time(),
                 qualities=['best',1280,1920],quality_labels={'1080p':1920,'720p':1280},
                 estimates={'video':{'1920':self.module.MAX_BYTES+1,'1280':20*1024*1024}},
                 best_source_bytes=self.module.MAX_BYTES+1,duration=10,quality='best')
        job.update(extra);self.module.jobs[key]=job
        return job,'shortcut/jobs/'+key

    def test_source_estimates_and_portrait_selection(self):
        job,_=self.fixture()
        options=quality_options(job,self.module.MAX_BYTES)
        self.assertTrue(options[0]['over_limit'])
        self.assertEqual(options[-1]['display'],'720p · ≈ 20,0 MB')
        self.assertEqual(resolve_quality(job,options[-1]['display'],self.module.MAX_BYTES),1280)
        self.assertEqual(alternatives(job,self.module.MAX_BYTES),[options[-1]['display']])
        self.assertIsNone(best_source_size({'requested_formats':[{'filesize':10},{}]}))
        self.assertEqual(best_source_size({'requested_formats':[{'filesize':10},{'filesize_approx':20}]}),30)

    def test_two_gib_boundary_and_downloader_share_the_same_limit(self):
        job,_=self.fixture(best_source_bytes=2*1024**3)
        self.assertEqual(self.module.MAX_BYTES,2*1024**3)
        self.assertFalse(quality_options(job,self.module.MAX_BYTES)[0]['over_limit'])
        job['best_source_bytes']+=1
        self.assertTrue(quality_options(job,self.module.MAX_BYTES)[0]['over_limit'])
        with patch.object(Path,'is_file',return_value=False):
            args=self.module.command('https://youtu.be/jNQXAC9IVRw')
        self.assertEqual(int(args[args.index('--max-filesize')+1]),self.module.MAX_BYTES)
        self.assertGreaterEqual(self.module.MEMBER_DISK_BYTES,4*self.module.MAX_BYTES)

    def test_oversized_feedback_does_not_queue_or_lower_quality(self):
        job,path=self.fixture()
        with patch.object(self.module.work,'put_nowait') as queue:
            result=self.post(path+'/download',dict(quality='En yüksek kalite',quality_feedback=True),headers=self.headers)
        self.assertEqual(result.status_code,200)
        self.assertEqual(result.json['accepted'],'no')
        self.assertEqual(result.json['suggested_choices'],['720p · ≈ 20,0 MB'])
        self.assertEqual(job['status'],'ready');self.assertEqual(job['quality'],'best');queue.assert_not_called()
        with patch.object(self.module,'admit_work'),patch.object(self.module.work,'put_nowait') as queue:
            result=self.post(path+'/download',dict(quality=result.json['suggested_choices'][0],quality_feedback=True),headers=self.headers)
        self.assertEqual(result.status_code,202);self.assertEqual(result.json['accepted'],'yes')
        self.assertEqual(job['quality'],1280);queue.assert_called_once()

    def test_transient_retry_keeps_job_and_selected_quality(self):
        job,path=self.fixture(status='error',error_kind='transient',quality=1280)
        self.assertEqual(self.get(path,headers=self.headers).json['recovery_choices'],['Tekrar dene','Vazgeç'])
        with patch.object(self.module,'admit_work'),patch.object(self.module.work,'put_nowait') as queue:
            result=self.post(path+'/retry',{'quality':'Tekrar dene'},headers=self.headers)
        self.assertEqual(result.status_code,202);self.assertEqual(result.json['id'],job['id'])
        self.assertEqual(job['requested_quality'],1280);self.assertEqual(job['manual_retries'],1)
        self.assertIsNone(job['error_kind']);queue.assert_called_once_with((job['id'],'inspect'))

    def test_size_retry_requires_explicit_lower_choice(self):
        job,path=self.fixture(status='error',error_kind='size_limit')
        self.assertEqual(self.post(path+'/retry',{},headers=self.headers).status_code,400)
        choices=self.get(path,headers=self.headers).json['recovery_choices']
        self.assertEqual(choices,['720p · ≈ 20,0 MB','Vazgeç'])
        with patch.object(self.module,'admit_work'),patch.object(self.module.work,'put_nowait'):
            response=self.post(path+'/retry',{'quality':choices[0]},headers=self.headers)
        self.assertEqual(response.status_code,202);self.assertEqual(job['requested_quality'],1280)

    def test_retry_boundaries_and_ownership(self):
        job,path=self.fixture(status='error',error_kind='permanent')
        for changes in ({},{'error_kind':'transient','_action':'download'},
                        {'_action':None,'manual_retries':2}):
            job.update(changes)
            self.assertEqual(self.get(path,headers=self.headers).json['recovery_choices'],[])
            self.assertEqual(self.post(path+'/retry',{},headers=self.headers).status_code,409)
        job.update(owner='member:other')
        self.assertEqual(self.post(path+'/retry',{},headers=self.headers).status_code,404)
        self.assertEqual(self.post(path+'/retry',{}).status_code,401)

    def test_stage_message_and_unknown_size(self):
        job,path=self.fixture(status='downloading',phase='iphone',progress=98)
        result=self.get(path,headers=self.headers).json
        self.assertEqual(result['stage_key'],'iphone')
        self.assertEqual(result['stage_message'],'iPhone için hazırlanıyor')
        self.assertEqual(stage_details({'phase':'retry','retry_count':2}),('retry:2','Bağlantı yeniden deneniyor (2/2)'))
        self.assertIn('boyut bilinmiyor',quality_options({'qualities':['best',360]},self.module.MAX_BYTES)[-1]['display'])
