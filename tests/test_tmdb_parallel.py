"""Isolated coordinator tests: no API calls, production files or service mutations."""
import importlib.util
import json
import sys
import tempfile
import threading
import time
import types
import unittest
from pathlib import Path
from unittest.mock import patch


class ParallelResearchTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        review=types.ModuleType('tmdb_review')
        def read(path):
            try:return json.loads(Path(path).read_text(encoding='utf-8'))
            except FileNotFoundError:return {}
        review.read=read;review.DECISIONS=Path(self.tmp.name)/'decisions.json'
        self.items={str(i):{'id':str(i),'title':'Title '+str(i),'path':'/safe/'+str(i),'kind':'movie','year':2024} for i in range(6)}
        review.catalog=lambda:self.items;review.allowed=lambda p:True;review.queued=lambda:[]
        self.applied=[];review.decide=lambda body:self.applied.append(body)
        provider=types.ModuleType('ai_provider');provider.MODEL='test';provider.pool_status=lambda:{}
        modules={'tmdb_review':review,'ai_provider':provider}
        if sys.platform=='win32':
            fcntl=types.ModuleType('fcntl');fcntl.LOCK_EX=2;fcntl.LOCK_NB=4;fcntl.flock=lambda *args:None
            modules['fcntl']=fcntl
        with patch.dict(sys.modules,modules):
            spec=importlib.util.spec_from_file_location('research_under_test',Path(__file__).parents[1]/'ops'/'ai_tmdb.py')
            self.mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(self.mod)
        self.mod.ROOT=Path(self.tmp.name);self.mod.STATE=self.mod.ROOT/'state.json'
        self.mod.resources_busy=lambda:False
        self.mod.research=lambda item:{'candidate':None,'confidence':0,'auto_safe':False}
        self.seed(['0','1','2','3'])

    def tearDown(self):self.tmp.cleanup()
    def seed(self,queue,**extra):
        data={'queue':queue,'completed':0,'total':len(queue),'results':{},'auto_apply':False,'stop':False}
        data.update(extra);self.mod.STATE.write_text(json.dumps(data))

    def test_two_workers_no_duplicate_claims_and_atomic_completion(self):
        barrier=threading.Barrier(2);guard=threading.Lock();seen=[];active=0;peak=0
        def research(item):
            nonlocal active,peak
            with guard:active+=1;peak=max(peak,active);seen.append(item['id'])
            barrier.wait(timeout=3)
            with guard:active-=1
            return {'candidate':None,'auto_safe':False}
        self.mod.research=research;self.mod.run_queue();s=self.mod.load()
        self.assertEqual(peak,2);self.assertCountEqual(seen,['0','1','2','3'])
        self.assertEqual(s['completed'],4);self.assertEqual(s['queue'],[]);self.assertEqual(s['active'],[])
        self.assertEqual(s['status'],'completed');self.assertEqual(len(s['results']),4)

    def test_cached_results_do_not_repeat_research(self):
        self.seed(['0'],results={'0':{'candidate':None,'auto_safe':False}})
        self.mod.research=lambda _:self.fail('cached result researched again')
        self.mod.run_queue();self.assertTrue(self.mod.load()['results']['0']['cached'])

    def test_stop_drains_active_results_without_new_claims_or_apply(self):
        self.seed(['0','1','2'],auto_apply=True);barrier=threading.Barrier(2);seen=[]
        def research(item):
            seen.append(item['id']);barrier.wait(timeout=3)
            self.mod.change(lambda s:s.update(stop=True))
            return {'candidate':{'id':99},'auto_safe':True}
        self.mod.research=research;self.mod.run_queue();s=self.mod.load()
        self.assertCountEqual(seen,['0','1']);self.assertEqual(s['queue'],['2'])
        self.assertEqual(len(s['results']),2);self.assertEqual(s['status'],'paused');self.assertFalse(self.applied)

    def test_failure_keeps_failed_id_and_saves_other_inflight_result(self):
        self.seed(['0','1','2']);barrier=threading.Barrier(2)
        def research(item):
            barrier.wait(timeout=3)
            if item['id']=='0':raise RuntimeError('provider limit')
            time.sleep(.03);return {'candidate':None,'auto_safe':False}
        self.mod.research=research;self.mod.run_queue();s=self.mod.load()
        self.assertEqual(s['queue'],['0','2']);self.assertEqual(s['completed'],1)
        self.assertIn('1',s['results']);self.assertEqual(s['status'],'paused');self.assertEqual(s['error'],'provider limit')

    def test_application_is_coordinator_only_and_respects_strong_gate(self):
        self.seed(['0','1'],auto_apply=True)
        self.mod.research=lambda item:{'candidate':{'id':12},'auto_safe':item['id']=='0'}
        owner=threading.get_ident()
        def decide(body):
            self.assertEqual(threading.get_ident(),owner);self.applied.append(body)
        self.mod.review.decide=decide;self.mod.run_queue()
        self.assertEqual([x['id'] for x in self.applied],['0'])
        self.assertTrue(self.mod.load()['results']['0']['auto_queued'])

    def test_apply_failure_retains_result_for_resume(self):
        self.seed(['0'],auto_apply=True)
        self.mod.research=lambda item:{'candidate':{'id':12},'auto_safe':True}
        self.mod.review.decide=lambda body:(_ for _ in ()).throw(ValueError('full queue'))
        self.mod.run_queue();s=self.mod.load()
        self.assertEqual(s['queue'],['0']);self.assertIn('0',s['results'])
        self.mod.review.decide=lambda body:self.applied.append(body)
        self.mod.strong_match=lambda *args:True
        self.mod.research=lambda _:self.fail('result should survive resume')
        self.mod.run_queue();self.assertEqual(self.mod.load()['queue'],[])

    def test_resource_guard_prevents_admission(self):
        def busy():
            self.mod.change(lambda s:s.update(stop=True));return True
        self.mod.resources_busy=busy;self.mod.run_queue()
        self.assertEqual(self.mod.load()['queue'],['0','1','2','3']);self.assertEqual(self.mod.load()['completed'],0)

    def test_recovered_active_queue_and_duplicate_ids(self):
        self.seed(['0','0','1'],active=[{'id':'0','title':'interrupted'}])
        seen=[]
        def research(item):seen.append(item['id']);return {'candidate':None,'auto_safe':False}
        self.mod.research=research;self.mod.run_queue()
        self.assertCountEqual(seen,['0','1']);self.assertEqual(self.mod.load()['queue'],[])

    def test_full_application_queue_keeps_research_result_without_apply(self):
        self.seed(['0'],auto_apply=True)
        self.mod.research=lambda item:{'candidate':{'id':12},'auto_safe':True}
        self.mod.review.queued=lambda:list(range(10))
        self.mod.run_queue()
        self.assertFalse(self.applied)
        self.assertIn('0',self.mod.load()['results'])
        self.assertEqual(self.mod.load()['status'],'completed')

    @unittest.skipIf(sys.platform=='win32','Requires real Linux flock')
    def test_second_coordinator_cannot_enter(self):
        entered=[]
        def nested():
            entered.append(1)
            self.mod.worker()
        self.mod.run_queue=nested
        self.mod.worker()
        self.assertEqual(entered,[1])

if __name__=='__main__':unittest.main()
