import importlib
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch
from linkten.accounts import Accounts


class ShortcutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault('SESSION_SECRET','test-only')
        os.environ.setdefault('DATA_DIR',tempfile.mkdtemp())
        with patch('threading.Thread.start'):
            cls.module=importlib.import_module('linkten.app')

    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.store=Accounts(Path(self.temp.name)/'members.db')
        self.uid=self.store.create('shortcut@example.invalid','original-password',True)
        self.browser=self.store.login('shortcut@example.invalid','original-password',True)
        self.token=self.store.rotate_shortcut(self.uid)
        self.headers={'Authorization':'Bearer '+self.token}
        self.client=self.module.app.test_client();self.base='https://linkten.app'
        for name,value in [('accounts',self.store),('jobs',{}),('DATA',Path(self.temp.name))]:
            p=patch.object(self.module,name,value);p.start();self.addCleanup(p.stop)

    def get(self,path,**kw):
        return self.client.get('/indir/api/'+path,base_url=self.base,**kw)

    def post(self,path,body,**kw):
        return self.client.post('/indir/api/'+path,base_url=self.base,json=body,**kw)

    def test_rotation_hashing_and_revocation(self):
        self.assertTrue(self.store.authenticate_shortcut(self.token))
        with self.store.db() as db:
            self.assertNotEqual(db.execute('SELECT token_hash FROM shortcut_keys').fetchone()[0],self.token)
        newer=self.store.rotate_shortcut(self.uid)
        self.assertIsNone(self.store.authenticate_shortcut(self.token))
        self.assertTrue(self.store.authenticate_shortcut(newer))
        self.store.manage(self.uid,'revoke');self.store.manage(self.uid,'grant')
        self.assertIsNone(self.store.authenticate_shortcut(newer))

    def test_authentication_cannot_escape_scope_or_use_query_token(self):
        self.assertEqual(self.get('profile',headers=self.headers).status_code,401)
        self.assertEqual(self.post('shortcut-key',{'action':'create'},headers=self.headers).status_code,401)
        self.assertEqual(self.get('shortcut/jobs/missing?token='+self.token).status_code,401)
        self.post('login',dict(email='shortcut@example.invalid',password='original-password'))
        self.assertEqual(self.get('shortcut/jobs/missing').status_code,401)
        self.assertEqual(self.get('shortcut/jobs/missing',headers=self.headers).status_code,404)
        self.assertEqual(self.post('shortcut/inspect',{'url':'https://example.com'},headers=self.headers).status_code,400)
        self.assertEqual(self.post('shortcut/inspect',{'url':'https://example.com'},headers={'Authorization':'bearer '+self.token}).status_code,400)
        self.assertEqual(self.post('shortcut/inspect',{},headers={**self.headers,'Origin':'https://evil.invalid'}).status_code,403)
        fresh=self.module.app.test_client()
        for client in (fresh,self.client):
            missing=client.post('/indir/api/shortcut/inspect',base_url=self.base,json={'url':'https://www.instagram.com/'})
            self.assertEqual(missing.status_code,401)
            self.assertIn('API anahtarı',missing.json['error'])
            revoked=client.post('/indir/api/shortcut/inspect',base_url=self.base,json={'url':'https://www.instagram.com/'},headers={'Authorization':'Bearer akis_revoked_or_old'})
            self.assertEqual(revoked.status_code,401)
            self.assertIn('geçersiz veya iptal edilmiş',revoked.json['error'])
            self.assertNotIn('kayıt ol',revoked.json['error'].lower())

    def test_job_choices_download_and_file_ownership(self):
        job_id='a'*32
        job=dict(id=job_id,owner='member:'+self.uid,status='ready',updated=time.time(),qualities=['best',360,1080],title='Test',url='https://youtu.be/jNQXAC9IVRw',platform='YouTube',size=4,mode='video')
        self.module.jobs[job_id]=job
        path='shortcut/jobs/'+job_id
        self.assertEqual(self.get(path,headers=self.headers).json['choices'],['En yüksek kalite','1080p','360p'])
        with patch.object(self.module,'admit_work'),patch.object(self.module.work,'put_nowait') as queued:
            self.assertEqual(self.post(path+'/download',{'quality':'1080p'},headers=self.headers).status_code,202)
            self.assertEqual(job['quality'],1080);queued.assert_called_once()
        job['status']='complete'
        (Path(self.temp.name)/job_id).mkdir();(Path(self.temp.name)/job_id/'video.mp4').write_bytes(b'test')
        with patch.object(self.module,'NGINX_ACCEL',False):
            response=self.get(path+'/file',headers=self.headers)
            self.assertEqual(response.status_code,200);self.assertEqual(response.data,b'test');response.close()
        self.assertEqual(len(self.store.download_history(self.uid)[0]),1)
        job['owner']='member:someone-else'
        self.assertEqual(self.get(path,headers=self.headers).status_code,404)
        self.assertEqual(self.get(path+'/file',headers=self.headers).status_code,404)

    def test_shortcut_inspect_starts_best_video_without_quality_prompt(self):
        with patch.object(self.module,'enqueue_inspection') as enqueue:
            enqueue.return_value=({'id':'new'},202)
            response=self.post('shortcut/inspect',{'url':'https://youtu.be/jNQXAC9IVRw','quality':360,'mode':'audio'},headers=self.headers)
        self.assertEqual(response.status_code,202)
        self.assertEqual(enqueue.call_args.args[0],{'url':'https://youtu.be/jNQXAC9IVRw','quality':'best','mode':'video'})

    def test_portrait_labels_download_the_original_height(self):
        key='e'*32
        job=dict(id=key,owner='member:'+self.uid,status='ready',updated=time.time(),
                 qualities=['best',640,960,1280,1920],quality_labels={'1080p':1920,'720p':1280,'540p':960,'360p':640},duration=10)
        self.module.jobs[key]=job;path='shortcut/jobs/'+key
        self.assertEqual(self.get(path,headers=self.headers).json['choices'],['En yüksek kalite','1080p','720p','540p','360p'])
        with patch.object(self.module,'admit_work'),patch.object(self.module.work,'put_nowait'):
            self.assertEqual(self.post(path+'/download',{'quality':'720p'},headers=self.headers).status_code,202)
        self.assertEqual(job['quality'],1280)
        job['status']='ready'
        self.assertEqual(self.post(path+'/download',{'quality':'1280p'},headers=self.headers).status_code,400)

    def test_shortcut_download_defaults_to_best(self):
        key='b'*32
        job=dict(id=key,owner='member:'+self.uid,status='ready',updated=time.time(),qualities=['best',360,1080],duration=19)
        self.module.jobs[key]=job
        with patch.object(self.module,'admit_work'),patch.object(self.module.work,'put_nowait'):
            response=self.post('shortcut/jobs/'+key+'/download',{},headers=self.headers)
        self.assertEqual(response.status_code,202)
        self.assertEqual((job['quality'],job['mode']),('best','video'))

    def test_browser_preview_is_owned_inline_and_does_not_record_download(self):
        key='8'*32;path='jobs/'+key
        job=dict(id=key,owner='member:'+self.uid,status='complete',updated=time.time(),title='Test',size=10,mode='video')
        self.module.jobs[key]=job
        directory=Path(self.temp.name)/key;directory.mkdir();(directory/'video.mp4').write_bytes(b'0123456789')
        # Unauthenticated request from a guest cannot access a member's job (returns 404 not found)
        self.assertEqual(self.get(path+'/watch').status_code,404)
        self.post('login',dict(email='shortcut@example.invalid',password='original-password'))
        with patch.object(self.module,'NGINX_ACCEL',False),patch.object(self.store,'record_download') as record:
            response=self.get(path+'/watch',headers={'Range':'bytes=2-5'})
            self.assertEqual(response.status_code,206);self.assertEqual(response.data,b'2345')
            self.assertTrue(response.headers['Content-Disposition'].startswith('inline'));response.close();record.assert_not_called()
            response=self.get(path+'/file');self.assertTrue(response.headers['Content-Disposition'].startswith('attachment'));response.close();record.assert_called_once()
        with patch.object(self.module,'NGINX_ACCEL',True):
            response=self.get(path+'/watch');self.assertTrue(response.headers['Content-Disposition'].startswith('inline'))
            self.assertEqual(response.headers['X-Accel-Redirect'],'/_video_files/'+key+'/video.mp4')
        job['owner']='member:other';self.assertEqual(self.get(path+'/watch').status_code,404)
        job['owner']='member:'+self.uid;job['_expires_at']=time.time()-1
        self.assertEqual(self.get(path+'/watch').status_code,404)

    def test_browser_photo_preview_and_explicit_photo_inspection(self):
        key='7'*32;path='jobs/'+key+'/items/0/file'
        job=dict(id=key,owner='member:'+self.uid,status='complete',updated=time.time(),media_type='image',items=[dict(index=0)],title='Photo')
        self.module.jobs[key]=job
        directory=Path(self.temp.name)/key;directory.mkdir();(directory/'photo-0.jpg').write_bytes(b'jpeg')
        # Unauthenticated request from a guest cannot access a member's photo (returns 404 not found)
        self.assertEqual(self.get(path+'?inline=1').status_code,404)
        self.post('login',dict(email='shortcut@example.invalid',password='original-password'))
        with patch.object(self.store,'record_download') as record:
            response=self.get(path+'?inline=1');self.assertEqual(response.data,b'jpeg')
            self.assertTrue(response.headers['Content-Disposition'].startswith('inline'));response.close();record.assert_not_called()
        job['owner']='member:other';self.assertEqual(self.get(path+'?inline=1').status_code,404)
        with patch.object(self.module,'admit_work'),patch.object(self.module.work,'put_nowait'),patch.object(self.module.state,'save'):
            result=self.post('inspect',dict(url='https://www.instagram.com/p/DedvoaAiS7y/',include_photos=True))
            self.assertEqual(result.status_code,202);self.assertTrue(self.module.jobs[result.json['id']]['include_photos'])

    def test_quality_selection_is_explicit_opt_in(self):
        with patch.object(self.module,'enqueue_inspection') as enqueue:
            enqueue.return_value=({'id':'new'},202)
            result=self.post('shortcut/inspect',{'url':'https://youtu.be/jNQXAC9IVRw','select_quality':True,'quality':360,'mode':'audio'},headers=self.headers)
        self.assertEqual(result.status_code,202)
        self.assertIsNone(enqueue.call_args.args[0]['quality'])
        self.assertEqual(enqueue.call_args.args[0]['mode'],'video')

    def test_iphone_profile_separates_cache_and_browser_cannot_enable_it(self):
        url='https://youtu.be/jNQXAC9IVRw';key='c'*32
        previous=dict(id=key,owner='member:'+self.uid,status='complete',updated=time.time(),
            requested_quality='best',mode='video',_cache_key=self.module.video_key(url,'YouTube'))
        self.module.jobs[key]=previous
        directory=Path(self.temp.name)/key;directory.mkdir();(directory/'video.mp4').write_bytes(b'VP9')
        with patch.object(self.module,'admit_work'),patch.object(self.module.work,'put_nowait'),patch.object(self.module.state,'save'):
            result=self.post('shortcut/inspect',{'url':url,'ios_compatible':True},headers=self.headers)
            self.assertEqual(result.status_code,202)
            iphone=result.json['id'];self.assertNotEqual(iphone,key)
            self.assertTrue(self.module.jobs[iphone]['ios_compatible'])
            self.assertEqual(self.post('shortcut/inspect',{'url':url,'ios_compatible':True},headers=self.headers).json['id'],iphone)
            self.assertEqual(self.post('shortcut/inspect',{'url':url},headers=self.headers).json['id'],key)
            self.post('login',dict(email='shortcut@example.invalid',password='original-password'))
            result=self.post('inspect',{'url':url,'quality':'best','ios_compatible':True})
            self.assertEqual(result.json['id'],key)

    def test_browser_management_and_credential_changes_invalidate_key(self):
        self.post('login',dict(email='shortcut@example.invalid',password='original-password'))
        self.assertTrue(self.get('shortcut-key').json['enabled'])
        self.assertNotIn('token',self.get('shortcut-key').json)
        self.assertEqual(self.post('shortcut-key',{'action':'revoke'}).status_code,200)
        self.assertIsNone(self.store.authenticate_shortcut(self.token))
        token=self.post('shortcut-key',{'action':'create'}).json['token']
        self.store.update_profile(self.uid,self.browser,dict(action='password',current_password='original-password',new_password='replacement-password'))
        self.assertIsNone(self.store.authenticate_shortcut(token))
        token=self.store.rotate_shortcut(self.uid);self.store.revoke_session(self.uid)
        self.assertIsNone(self.store.authenticate_shortcut(token))

    def test_photo_file_requires_owned_complete_unexpired_photo_job(self):
        key='d'*32
        job=dict(id=key,owner='member:'+self.uid,status='complete',updated=time.time(),
            media_type='image',items=[dict(index=0,kind='image')],image_count=1,title='Photo',size=4,
            platform='Instagram',url='https://www.instagram.com/p/DedvoaAiS7y/',quality='best',mode='video')
        self.module.jobs[key]=job
        directory=Path(self.temp.name)/key;directory.mkdir();(directory/'photo-0.jpg').write_bytes(b'jpeg')
        path='shortcut/jobs/'+key+'/items/0/file'
        self.assertEqual(self.get(path).status_code,401)
        response=self.get(path,headers=self.headers)
        self.assertEqual(response.status_code,200);self.assertEqual(response.mimetype,'image/jpeg')
        self.assertEqual(response.data,b'jpeg');self.assertIn('no-store',response.headers['Cache-Control']);response.close()
        encoded=self.get(path+'?encoding=base64',headers=self.headers)
        self.assertEqual(encoded.status_code,200)
        self.assertEqual(encoded.json,dict(content_base64='anBlZw==',filename='LINKTEN-1.jpg',mime_type='image/jpeg'))
        self.assertIn('no-store',encoded.headers['Cache-Control'])
        self.assertEqual(self.get(path+'?encoding=base64').status_code,401)
        self.assertEqual(self.get(path.replace('/0/','/1/'),headers=self.headers).status_code,404)
        job['owner']='member:another'
        self.assertEqual(self.get(path,headers=self.headers).status_code,404)
        self.assertEqual(self.get(path+'?encoding=base64',headers=self.headers).status_code,404)
        job['owner']='member:'+self.uid;job['updated']=time.time()-self.module.TTL-1
        self.assertEqual(self.get(path,headers=self.headers).status_code,404)
        self.assertEqual(self.get(path+'?encoding=base64',headers=self.headers).status_code,404)

    def test_browser_can_explicitly_enable_photo_mode(self):
        self.post('login',dict(email='shortcut@example.invalid',password='original-password'))
        with patch.object(self.module,'admit_work'),patch.object(self.module.work,'put_nowait'),patch.object(self.module.state,'save'):
            result=self.post('inspect',{'url':'https://www.instagram.com/p/DedvoaAiS7y/','quality':'best','include_photos':True})
        self.assertEqual(result.status_code,202)
        self.assertTrue(self.module.jobs[result.json['id']]['include_photos'])

    def test_shortcut_reuses_completed_photo_job_across_ios_flag(self):
        url='https://www.instagram.com/p/DedvoaAiS7y/';key='f'*32
        self.module.jobs[key]=dict(id=key,owner='member:'+self.uid,status='complete',updated=time.time(),
            media_type='image',items=[dict(index=0,kind='image',size=4)],image_count=1,
            requested_quality='best',mode='video',include_photos=True,ios_compatible=False,
            _cache_key=self.module.video_key(url,'Instagram'))
        directory=Path(self.temp.name)/key;directory.mkdir();(directory/'photo-0.jpg').write_bytes(b'jpeg')
        with patch.object(self.module,'admit_work'),patch.object(self.module.work,'put_nowait') as queued,patch.object(self.module.state,'save'):
            result=self.post('shortcut/inspect',{'url':url,'include_photos':True,'ios_compatible':True},headers=self.headers)
        self.assertEqual(result.status_code,202)
        self.assertEqual(result.json['id'],key)
        self.assertTrue(result.json.get('cached'))
        queued.assert_not_called()


if __name__=='__main__':unittest.main()
