import importlib
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch
from accounts import Accounts


class ShortcutTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault('SESSION_SECRET','test-only')
        os.environ.setdefault('DATA_DIR',tempfile.mkdtemp())
        with patch('threading.Thread.start'):
            cls.module=importlib.import_module('app')

    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.store=Accounts(Path(self.temp.name)/'members.db')
        self.uid=self.store.create('shortcut@example.invalid','original-password',True)
        self.browser=self.store.login('shortcut@example.invalid','original-password',True)
        self.token=self.store.rotate_shortcut(self.uid)
        self.headers={'Authorization':'Bearer '+self.token}
        self.client=self.module.app.test_client();self.base='https://video.ardakaratas.com.tr'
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
        self.assertEqual(self.post('shortcut/inspect',{},headers={**self.headers,'Origin':'https://evil.invalid'}).status_code,403)

    def test_job_choices_download_and_file_ownership(self):
        job_id='a'*32
        job=dict(id=job_id,owner='member:'+self.uid,status='ready',updated=time.time(),qualities=['best',360,1080],title='Test',url='https://youtu.be/jNQXAC9IVRw',platform='YouTube',size=4,mode='video')
        self.module.jobs[job_id]=job
        path='shortcut/jobs/'+job_id
        self.assertEqual(self.get(path,headers=self.headers).json['choices'],['1080p','360p'])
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


if __name__=='__main__':unittest.main()
