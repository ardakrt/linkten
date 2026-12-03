"""Membership isolation and persistent download-history regression tests."""
import importlib
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch
from linkten.accounts import Accounts

class HistoryTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault('SESSION_SECRET','test-only')
        os.environ.setdefault('DATA_DIR',tempfile.mkdtemp())
        cls.module=importlib.import_module('linkten.app')

    def setUp(self):
        self.folder=tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.root=Path(self.folder.name)
        self.store=Accounts(self.root/'accounts.sqlite3')
        self.uid=self.store.create('history@example.com','history-test-password',True)
        self.other=self.store.create('other@example.com','history-test-password',True)
        self.job_id='f'*32
        self.job=dict(id=self.job_id,owner='member:'+self.uid,status='complete',updated=time.time(),
            title='A video <title>',platform='YouTube',url='https://www.youtube.com/watch?v=jNQXAC9IVRw',
            thumbnail=None,quality=720,size=10)
        self.module.jobs[self.job_id]=self.job
        self.addCleanup(lambda:self.module.jobs.pop(self.job_id,None))
        directory=self.root/self.job_id;directory.mkdir();(directory/'video.mp4').write_bytes(b'0123456789')
        for attr,value in [('accounts',self.store),('DATA',self.root),('NGINX_ACCEL',False)]:
            handle=patch.object(self.module,attr,value);handle.start();self.addCleanup(handle.stop)
        self.auth=patch.object(self.store,'authenticate',return_value={'id':self.uid,'email':'history@example.com','remember':False}).start()
        self.addCleanup(patch.stopall)
        self.client=self.module.app.test_client()

    def test_downloads_persist_and_range_requests_deduplicate(self):
        response=self.client.head('/indir/api/jobs/'+self.job_id+'/file')
        self.assertEqual(response.status_code,200);response.close()
        self.assertEqual(self.store.download_history(self.uid)[0],[])
        for _ in range(2):
            response=self.client.get('/indir/api/jobs/'+self.job_id+'/file',headers={'Range':'bytes=0-2'})
            self.assertEqual(response.status_code,206);response.close()
        rows,_=Accounts(self.store.path).download_history(self.uid)
        self.assertEqual(len(rows),1);self.assertEqual(rows[0]['quality'],'720')
        self.assertEqual(rows[0]['title'],'A video <title>')
        self.assertTrue(self.client.get('/indir/api/history').json['items'][0]['available'])
        self.module.jobs.pop(self.job_id)
        self.assertFalse(self.client.get('/indir/api/history').json['items'][0]['available'])

    def test_history_is_private_and_cascades_on_account_delete(self):
        self.store.record_download(self.uid,self.job_id,self.job)
        self.auth.return_value={'id':self.other,'email':'other@example.com','remember':False}
        self.assertEqual(self.client.get('/indir/api/history').json['items'],[])
        self.assertEqual(self.client.get('/indir/api/jobs/'+self.job_id+'/file').status_code,404)
        self.auth.return_value=None
        self.assertEqual(self.client.get('/indir/api/history').status_code,401)
        self.store.manage(self.uid,'delete')
        with self.store.db() as db:self.assertEqual(db.execute('SELECT COUNT(*) FROM download_history').fetchone()[0],0)

    def test_object_download_redirect_still_checks_ownership_and_expiry(self):
        from unittest.mock import Mock

        self.job['_expires_at'] = time.time() + 3600
        store = Mock()
        store.download_url.return_value = 'https://objectstorage.example.test/p/test'
        path = '/indir/api/jobs/' + self.job_id + '/file'
        with patch.object(self.module, 'oci_downloads', store):
            response = self.client.get(path)
            self.assertEqual(response.status_code, 302)
            self.assertEqual(response.location, store.download_url.return_value)
            self.assertEqual(response.headers['Cache-Control'], 'no-store')
            self.assertEqual(response.headers['Referrer-Policy'], 'no-referrer')
            self.auth.return_value = {'id': self.other, 'email': 'other@example.com', 'remember': False}
            self.assertEqual(self.client.get(path).status_code, 404)
            self.auth.return_value = {'id': self.uid, 'email': 'history@example.com', 'remember': False}
            self.job['_expires_at'] = time.time() - 1
            self.assertEqual(self.client.get(path).status_code, 404)
            store.download_url.assert_called_once()

    def test_history_pagination_and_invalid_offset(self):
        for index in range(52):self.store.record_download(self.uid,str(index),self.job)
        first,more=self.store.download_history(self.uid);second,more_second=self.store.download_history(self.uid,50)
        self.assertEqual(len(first),50);self.assertTrue(more)
        self.assertEqual(len(second),2);self.assertFalse(more_second)
        self.assertFalse({r['job_id'] for r in first}&{r['job_id'] for r in second})
        for offset in ['-1','invalid','1000001']:
            self.assertEqual(self.client.get('/indir/api/history?offset='+offset).status_code,400)

    def test_missing_or_unfinished_file_is_not_recorded(self):
        self.job['status']='downloading'
        self.assertEqual(self.client.get('/indir/api/jobs/'+self.job_id+'/file').status_code,404)
        self.job['status']='complete';(self.root/self.job_id/'video.mp4').unlink()
        self.assertEqual(self.client.get('/indir/api/jobs/'+self.job_id+'/file').status_code,404)
        self.assertEqual(self.store.download_history(self.uid)[0],[])

    def test_photo_history_availability_and_reprepare_includes_photos(self):
        photo_id='a'*32
        photo_job=dict(id=photo_id,owner='member:'+self.uid,status='complete',updated=time.time(),
            title='Photo carousel',platform='Instagram',url='https://www.instagram.com/p/AbCdEf123/',
            thumbnail=None,quality='best',size=2048,media_type='image',items=[{'index':0,'size':1024},{'index':1,'size':1024}])
        self.module.jobs[photo_id]=photo_job
        self.addCleanup(lambda:self.module.jobs.pop(photo_id,None))
        pdir=self.root/photo_id;pdir.mkdir()
        (pdir/'photo-0.jpg').write_bytes(b'jpg0');(pdir/'photo-1.jpg').write_bytes(b'jpg1')
        self.store.record_download(self.uid,photo_id,photo_job)
        items=self.client.get('/indir/api/history').json['items']
        self.assertEqual(items[0]['media_type'],'image')
        self.assertTrue(items[0]['available'])
        self.module.jobs.pop(photo_id)
        with patch.object(self.module,'validate_url',return_value=('https://www.instagram.com/p/AbCdEf123/','Instagram')), \
             patch.object(self.module.work,'put_nowait') as mock_put:
            res=self.client.post('/indir/api/history/'+photo_id+'/prepare',json={})
            self.assertEqual(res.status_code,202)
            new_id=res.json['id']
            self.addCleanup(lambda:self.module.jobs.pop(new_id,None))
            self.assertTrue(self.module.jobs[new_id]['include_photos'])
            mock_put.assert_called_once_with((new_id,'inspect'))

if __name__=='__main__':unittest.main()
