"""Security regressions: isolated accounts, no external video requests or production data."""
import importlib
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import MagicMock, patch

from linkten.accounts import Accounts,COOKIE
from linkten.job_state import JobState,JobQueue


class SecurityTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        os.environ.setdefault('SESSION_SECRET','test-only')
        os.environ.setdefault('DATA_DIR',tempfile.mkdtemp())
        with patch('threading.Thread.start'):
            cls.app=importlib.import_module('linkten.app')

    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.store=Accounts(self.root/'members.sqlite3')
        self.owner=self.store.create('owner@example.invalid','security-test-password',True)
        self.other=self.store.create('other@example.invalid','security-test-password',True)
        self.jobs={};self.state=JobState(self.root/'jobs.sqlite3');self.queue=JobQueue(self.jobs,self.state)
        for name,value in [('accounts',self.store),('DATA',self.root),('jobs',self.jobs),('state',self.state),('work',self.queue),('NGINX_ACCEL',False),('MEMBERS_ADMIN_KEY','test-admin')]:
            p=patch.object(self.app,name,value);p.start();self.addCleanup(p.stop)
        self.client=self.app.app.test_client();self.second=self.app.app.test_client()
        self.assertEqual(self.login(self.client,'owner@example.invalid','198.51.100.1').status_code,200)
        self.assertEqual(self.login(self.second,'other@example.invalid','198.51.100.2').status_code,200)

    def login(self,client,email,ip,password='security-test-password'):
        return client.post('/indir/api/login',json=dict(email=email,password=password,remember=True),environ_overrides=dict(REMOTE_ADDR=ip))

    def job(self,status='queued',owner=None,key='a'):
        key=key*32
        job=dict(id=key,owner='member:'+(owner or self.owner),url='https://www.youtube.com/watch?v=jNQXAC9IVRw',status=status,updated=time.time(),title='Private',platform='YouTube',size=4)
        self.jobs[key]=job;self.state.save(job)
        return job

    def test_remote_bad_passwords_cannot_lock_correct_login_and_pair_is_limited(self):
        for _ in range(10):self.login(self.second,'owner@example.invalid','198.51.100.9','wrong')
        self.assertEqual(self.login(self.second,'owner@example.invalid','198.51.100.9','wrong').status_code,429)
        self.assertEqual(self.login(self.client,'owner@example.invalid','198.51.100.3').status_code,200)

    def test_owner_quota_applies_to_inspect_batch_retry_and_download(self):
        url='https://www.youtube.com/watch?v=jNQXAC9IVRw'
        with patch.object(self.app,'validate_url',return_value=(url,'YouTube')):
            for _ in range(4):self.assertEqual(self.client.post('/indir/api/inspect',json=dict(url=url)).status_code,202)
            self.assertEqual(self.client.post('/indir/api/inspect',json=dict(url=url)).status_code,429)
            self.assertEqual(self.client.post('/indir/api/batch',json=dict(urls=[url])).status_code,429)
            retry=self.job('error',key='b')
            self.assertEqual(self.client.post('/indir/api/jobs/'+retry['id']+'/retry',json={}).status_code,429)
            ready=self.job('ready',key='c');ready['qualities']=[720]
            self.assertEqual(self.client.post('/indir/api/jobs/'+ready['id']+'/download',json=dict(quality=720)).status_code,429)
            self.assertEqual(self.second.post('/indir/api/inspect',json=dict(url=url)).status_code,202)

    def test_fair_queue_preserves_owner_order(self):
        a=self.job(key='a');b=self.job(key='b');c=self.job(owner=self.other,key='c')
        for j in (a,b,c):self.queue.put_nowait((j['id'],'inspect'))
        self.assertEqual([self.queue.get_nowait()[0] for _ in range(3)],[a['id'],c['id'],b['id']])

    def test_revoke_prevents_dispatch_and_running_access_check(self):
        job=self.job();self.queue.put_nowait((job['id'],'inspect'))
        self.store.manage(self.owner,'revoke')
        with self.assertRaises(self.app.Cancelled):self.app.check_job_access(job)
        real_get=self.queue.get
        calls=0
        def get():
            nonlocal calls
            calls+=1
            if calls>1:raise SystemExit()
            return real_get()
        with patch.object(self.queue,'get',side_effect=get),patch.object(self.app,'process') as process:
            with self.assertRaises(SystemExit):self.app.worker()
            process.assert_not_called()
        self.assertEqual(job['status'],'cancelled')
        self.assertEqual(self.client.get('/indir/api/jobs').status_code,401)

    def test_admin_delete_purges_files_snapshots_and_prevents_resurrection(self):
        queued=self.job();running=self.job('downloading',key='b')
        self.queue.put_nowait((queued['id'],'inspect'))
        for job in (queued,running):
            directory=self.root/job['id'];directory.mkdir();(directory/'source.info.json').write_text('private')
        result=self.client.post('/internal/video-members',json=dict(id=self.owner,action='delete'),headers={'X-Members-Key':'test-admin'})
        self.assertEqual(result.status_code,200)
        self.assertEqual(self.queue.qsize(),0);self.assertEqual(self.state.load(),[])
        self.assertNotIn(queued['id'],self.jobs);self.assertFalse((self.root/queued['id']).exists())
        self.assertTrue(running['cancel_requested'])
        self.state.save(running);self.assertEqual(self.state.load(),[])

    def test_file_deadline_does_not_slide_on_head_get_or_cached_inspect(self):
        job=self.job('complete');job.update(_expires_at=time.time()+1000,requested_quality=720,_cache_key=self.app.video_key(job['url'],'YouTube'))
        directory=self.root/job['id'];directory.mkdir();(directory/'video.mp4').write_bytes(b'test')
        before=job['_expires_at'];updated=job['updated']
        for method in ('HEAD','GET'):
            response=self.client.open('/indir/api/jobs/'+job['id']+'/file',method=method);self.assertEqual(response.status_code,200);response.close()
        with patch.object(self.app,'validate_url',return_value=(job['url'],'YouTube')):
            self.assertTrue(self.client.post('/indir/api/inspect',json=dict(url=job['url'],quality=720)).json['cached'])
        self.assertEqual(job['_expires_at'],before);self.assertEqual(job['updated'],updated)
        job['_expires_at']=time.time()-1
        self.assertEqual(self.client.get('/indir/api/jobs/'+job['id']+'/file').status_code,404)

    def test_disk_and_hourly_budgets_reject_new_work(self):
        owner='member:'+self.owner
        with patch.object(self.app,'owner_bytes',return_value=self.app.MEMBER_DISK_BYTES):
            with self.assertRaises(ValueError):self.app.admit_work(owner)
        self.assertFalse(self.store.limited('job-budget',owner,60,3600,60))
        with self.assertRaises(ValueError):self.app.admit_work(owner)

    def test_guest_limits_offer_signup_shortcut(self):
        guest=self.app.app.test_client()
        url='https://www.youtube.com/watch?v=jNQXAC9IVRw'
        with patch.object(self.app,'GUEST_PENDING',0), patch.object(self.app,'validate_url',return_value=(url,'YouTube')):
            response=guest.post('/indir/api/inspect',json=dict(url=url),environ_overrides=dict(REMOTE_ADDR='198.51.100.11'))
        self.assertEqual(response.status_code,429)
        self.assertTrue(response.json['upgrade'])
        self.assertIn('kayıt ol',response.json['error'].lower())

    def test_member_only_endpoint_suggests_signup_for_guests(self):
        guest=self.app.app.test_client()
        response=guest.get('/indir/api/profile',environ_overrides=dict(REMOTE_ADDR='198.51.100.12'))
        self.assertEqual(response.status_code,401)
        self.assertTrue(response.json['upgrade'])
        self.assertIn('kayıt ol',response.json['error'].lower())

    def test_sessions_cannot_revoke_other_owner_and_all_logout_is_durable(self):
        mine=self.client.get('/indir/api/sessions').json['items']
        others=self.second.get('/indir/api/sessions').json['items']
        self.assertEqual(len(mine),1);self.assertTrue(mine[0]['current'])
        self.client.post('/indir/api/sessions/revoke',json=dict(id=others[0]['id']))
        self.assertEqual(self.second.get('/indir/api/jobs').status_code,200)
        response=self.client.post('/indir/api/sessions/revoke',json=dict(id='all'))
        self.assertTrue(response.json['logged_out'])
        # After logging out, accessing member-only endpoints returns 401
        self.assertEqual(self.client.get('/indir/api/sessions').status_code,401)
        self.assertEqual(self.store.sessions(self.owner,''),[])

    def test_csrf_sec_fetch_site_and_cookie_hardening(self):
        self.assertTrue(self.app.app.config['SESSION_COOKIE_SECURE'])
        for site in ('cross-site','same-site'):
            self.assertEqual(self.client.post('/indir/api/logout',json={},headers={'Sec-Fetch-Site':site}).status_code,403)
        self.assertEqual(self.client.post('/indir/api/logout',json={},headers={'Origin':'https://evil.example','X-Akis-Client':'chrome-extension','Sec-Fetch-Site':'cross-site'}).status_code,403)
        self.assertEqual(self.client.post('/indir/api/logout',json={},headers={'X-Akis-Client':'chrome-extension','Sec-Fetch-Site':'cross-site'}).status_code,403)
        ext_origin='chrome-extension://'+'a'*32
        ext_client=self.app.app.test_client()
        orig_ids=self.app.EXTENSION_IDS
        try:
            self.app.EXTENSION_IDS=frozenset()
            self.assertEqual(ext_client.post('/indir/api/login',json=dict(email='owner@example.invalid',password='security-test-password',remember=True),headers={'Origin':ext_origin,'Sec-Fetch-Site':'cross-site'},environ_overrides=dict(REMOTE_ADDR='198.51.100.4')).status_code,403)
            hdr_login=self.app.app.test_client().post('/indir/api/login',json=dict(email='owner@example.invalid',password='security-test-password',remember=True),headers={'X-Linkten-Client':'chrome-extension','Sec-Fetch-Site':'same-origin'},environ_overrides=dict(REMOTE_ADDR='198.51.100.5'))
            self.assertEqual(hdr_login.status_code,200)
            self.assertNotIn('session_token',hdr_login.json)

            self.app.EXTENSION_IDS=frozenset({'a'*32})
            ext_login=ext_client.post('/indir/api/login',json=dict(email='owner@example.invalid',password='security-test-password',remember=True),headers={'Origin':ext_origin,'Sec-Fetch-Site':'cross-site'},environ_overrides=dict(REMOTE_ADDR='198.51.100.6'))
            self.assertEqual(ext_login.status_code,200)
            token=ext_login.json['session_token']
            header_only=self.app.app.test_client()
            self.assertFalse(header_only.get('/indir/api/session',headers={'X-Linkten-Client':'chrome-extension','X-Akis-Session':token}).json['authenticated'])
            self.assertTrue(header_only.get('/indir/api/session',headers={'Origin':ext_origin,'X-Akis-Session':token}).json['authenticated'])

            self.app.EXTENSION_IDS=frozenset({'b'*32})
            self.assertEqual(ext_client.post('/indir/api/logout',json={},headers={'Origin':ext_origin,'Sec-Fetch-Site':'cross-site'}).status_code,403)
            self.assertFalse(header_only.get('/indir/api/session',headers={'Origin':ext_origin,'X-Akis-Session':token}).json['authenticated'])
        finally:
            self.app.EXTENSION_IDS=orig_ids
        self.assertEqual(self.client.post('/indir/api/logout',json={},headers={'Sec-Fetch-Site':'same-origin'}).status_code,200)
        with self.store.db() as db:
            indexes={row[1] for row in db.execute("PRAGMA index_list('auth_limits')")}
        self.assertIn('auth_limits_started',indexes)


if __name__=='__main__':unittest.main()
