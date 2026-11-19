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
        review.is_excluded=lambda item,decisions=None,keys=None:(read(review.DECISIONS) if decisions is None else decisions).get(item['id'],{}).get('status')=='skipped'
        def exclude(item,reason,code):
            data=read(review.DECISIONS);data[item['id']]={'status':'skipped','reason':reason,'decision_code':code};review.DECISIONS.write_text(json.dumps(data));return data[item['id']]
        review.exclude=exclude
        self.applied=[];review.decide=lambda body:self.applied.append(body)
        provider=types.ModuleType('ai_provider');provider.MODEL='test';provider.pool_status=lambda:{}
        modules={'tmdb_review':review,'ai_provider':provider}
        if sys.platform=='win32':
            fcntl=types.ModuleType('fcntl');fcntl.LOCK_EX=2;fcntl.LOCK_NB=4;fcntl.flock=lambda *args:None
            modules['fcntl']=fcntl
        with patch.dict(sys.modules,modules):
            spec=importlib.util.spec_from_file_location('research_under_test',Path(__file__).parents[2]/'ops'/'jellyfin'/'ai_tmdb.py')
            self.mod=importlib.util.module_from_spec(spec);spec.loader.exec_module(self.mod)
        self.mod.ROOT=Path(self.tmp.name);self.mod.STATE=self.mod.ROOT/'state.json'
        self.mod.resources_busy=lambda:False
        self.actual_research=self.mod.research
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

class WorkflowTests(ParallelResearchTests):
    # Run only the additional workflow tests here; base coordinator cases run separately.
    def setUp(self):
        super().setUp()
        modules={}
        if sys.platform=='win32':modules['fcntl']=self.mod.fcntl
        with patch.dict(sys.modules,modules):
            spec=importlib.util.spec_from_file_location('real_review',Path(__file__).parents[2]/'ops'/'jellyfin'/'tmdb_review.py')
            real=importlib.util.module_from_spec(spec);spec.loader.exec_module(real)
        real.DECISIONS=Path(self.tmp.name)/'decisions.json';real.catalog=lambda:self.items;real.allowed=lambda path:True
        self.mod.review=real
        for item in self.items.values():item['pending']=True

    def test_no_match_is_durably_excluded(self):
        self.seed(['0'],auto_apply=True);self.mod.run_queue()
        self.assertEqual(self.mod.review.read(self.mod.review.DECISIONS)['0']['status'],'skipped')
        self.assertTrue(self.mod.review.is_excluded(self.items['0']))
        self.assertNotIn('0',[r['id'] for r in self.mod.review.listing({'scope':['pending']})['items']])

    def test_same_source_new_id_stays_excluded(self):
        self.mod.review.exclude(self.items['0'],'no match')
        regenerated=dict(self.items['0'],id='regenerated',path='/safe/new-path')
        self.assertTrue(self.mod.review.is_excluded(regenerated))
        self.assertFalse(self.mod.review.is_excluded(dict(regenerated,title='Different title')))

    def test_explicit_reopen_is_required_to_override_exclusion(self):
        self.mod.review.exclude(self.items['0'],'uncertain')
        self.mod.review.decide({'id':'0','action':'reopen'})
        self.assertFalse(self.mod.review.is_excluded(self.items['0']))

    def test_provider_failure_never_excludes(self):
        self.seed(['0'],auto_apply=True)
        self.mod.research=lambda item:(_ for _ in ()).throw(ValueError('temporary provider outage'))
        self.mod.run_queue()
        self.assertFalse(self.mod.review.is_excluded(self.items['0']))
        self.assertEqual(self.mod.load()['queue'],['0'])

    def test_weak_candidate_is_excluded_not_applied(self):
        self.seed(['0'],auto_apply=True)
        self.mod.research=lambda item:{'candidate':{'id':100},'auto_safe':False,'reason':'Year conflicts'}
        self.mod.run_queue()
        row=self.mod.review.read(self.mod.review.DECISIONS)['0']
        self.assertEqual(row['status'],'skipped');self.assertEqual(row['decision_code'],'uncertain')

    def test_status_counts_actual_outcomes_not_old_auto_queued_flags(self):
        for key,state in [('0','applied'),('1','error'),('2','queued')]:self.mod.review.mutate(key,{'status':state})
        self.mod.review.exclude(self.items['3'],'not a match')
        self.mod.change(lambda s:s.update(results={'1':{'auto_queued':True},'4':{'auto_queued':True}}))
        counts=self.mod.status()['counts']
        self.assertEqual(counts,dict(waiting=2,queued=1,applied=1,excluded=1,error=1,ready=0))
        self.assertEqual(self.mod.review.listing({'scope':['error']})['total'],1)

    def test_exclusion_cannot_overwrite_applied_or_processing(self):
        self.mod.review.mutate('0',{'status':'applied'})
        self.assertIsNone(self.mod.review.exclude(self.items['0'],'late result'))
        self.assertEqual(self.mod.review.read(self.mod.review.DECISIONS)['0']['status'],'applied')

    def test_cache_migration_routes_unsuitable_without_new_ai(self):
        self.mod.change(lambda s:s.update(auto_apply=True,results={'0':{'candidate':None,'auto_safe':False,'reason':'No match'}}))
        self.mod.research=lambda item:self.fail('cached result researched again')
        self.assertEqual(self.mod.apply_saved_strong(),1)
        self.assertTrue(self.mod.review.is_excluded(self.items['0']))

    def test_verified_match_enters_real_application_queue(self):
        self.mod.review.tmdb=lambda endpoint,**params:{'id':100,'title':'Verified title'}
        result={'candidate':{'id':100},'auto_safe':True}
        self.mod.route_result(self.items['0'],result)
        row=self.mod.review.read(self.mod.review.DECISIONS)['0']
        self.assertEqual(row['status'],'queued');self.assertEqual(row['tmdb_id'],100)
        self.assertEqual(self.mod.status()['counts']['queued'],1)
        self.mod.review.mutate('0',{'status':'applied'})
        self.assertEqual(self.mod.status()['counts']['applied'],1)

    def test_one_new_title_is_enough_for_automatic_dispatch(self):
        self.mod.ai_provider.ready=lambda:True
        self.items={'0':self.items['0']}
        self.seed([])
        with patch.object(self.mod.subprocess,'run') as run:
            run.return_value.stdout='inactive'
            self.mod.start_locked({'mode':'automatic','auto_apply':False})
        self.assertEqual(self.mod.load()['queue'],['0'])
        self.assertTrue(self.mod.load()['auto_apply'])
        self.mod.review.exclude(self.items['0'],'unsuitable')
        with patch.object(self.mod.subprocess,'run') as run:
            run.return_value.stdout='inactive'
            self.mod.start_locked({'mode':'all'})
        self.assertEqual(self.mod.load()['queue'],[])

    def test_missing_tmdb_search_payload_is_technical_not_no_match(self):
        self.mod.research=self.actual_research
        self.mod.ai=lambda prompt:{'queries':[]}
        self.mod.review.tmdb=lambda *args,**kwargs:{}
        with self.assertRaises(ValueError):self.mod.research(self.items['0'])
        self.assertFalse(self.mod.review.is_excluded(self.items['0']))

    def test_unknown_ai_selected_id_is_not_an_exclusion(self):
        self.mod.research=self.actual_research
        values=iter([{'queries':[]},{'id':999,'confidence':1}])
        self.mod.ai=lambda prompt:next(values)
        self.mod.review.tmdb=lambda *args,**kwargs:{'results':[{'id':100,'title':'Real title','release_date':'2024-01-01'}]}
        with patch.object(self.mod.time,'sleep'):
            with self.assertRaises(ValueError):self.mod.research(self.items['0'])
        self.assertFalse(self.mod.review.is_excluded(self.items['0']))

    def test_turkish_title_normalization_survives_encoding(self):
        self.assertEqual(self.mod.normalize('IŞIK Türkçe 1080p'),'isikturkce')

# Avoid rerunning inherited coordinator methods with the real review stub.
for _name in list(ParallelResearchTests.__dict__):
    if _name.startswith('test_') and _name not in WorkflowTests.__dict__:
        setattr(WorkflowTests,_name,None)

if __name__=='__main__':unittest.main()
