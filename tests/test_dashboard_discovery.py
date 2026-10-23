import json,sqlite3,sys,tempfile,time,unittest
from pathlib import Path
from contextlib import closing
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'dashboard'))
import dashboard_discovery as d


class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.now=2000000;self.capacity=100*1024**3
    def rows(self,hours=48,rate=1024**3):
        return [{'at':self.now-(hours-i)*3600,'free':60*1024**3-rate*i/24,'disk':100*(1-(60*1024**3-rate*i/24)/self.capacity)} for i in range(hours+1)]
    def test_linear_growth_and_90_percent_threshold(self):
        result=d.forecast(self.rows(),self.now)
        self.assertEqual(result['state'],'estimated');self.assertAlmostEqual(result['daily_growth_bytes'],1024**3,delta=1)
        self.assertAlmostEqual(result['days_to_90'],48,delta=.1);self.assertAlmostEqual(result['days_to_full'],58,delta=.1)
    def test_insufficient_and_old_samples_do_not_produce_dates(self):
        for rows,now in [(self.rows(12),self.now),(self.rows(),self.now+10000),([],self.now)]:
            result=d.forecast(rows,now);self.assertIsNone(result['days_to_full']);self.assertNotEqual(result['state'],'estimated')
    def test_flat_and_falling_usage_have_no_exhaustion_date(self):
        for rate in (0,-1024**3):self.assertEqual(d.forecast(self.rows(rate=rate),self.now)['state'],'stable')
    def test_missing_hours_and_capacity_change_reject_prediction(self):
        self.assertEqual(d.forecast(self.rows()[::3],self.now)['state'],'insufficient')
        rows=self.rows();rows[-1]['disk']=10
        self.assertEqual(d.forecast(rows,self.now)['state'],'changed')
    def test_noisy_and_invalid_samples_are_not_confident_predictions(self):
        rows=self.rows()
        for i,row in enumerate(rows):
            row['free']+=(8*1024**3 if i%2 else -8*1024**3);row['disk']=100*(1-row['free']/self.capacity)
        self.assertEqual(d.forecast(rows,self.now)['state'],'unstable')
        self.assertEqual(d.forecast([{'at':self.now,'free':float('nan'),'disk':50}],self.now)['state'],'insufficient')
        self.assertEqual(d.forecast([{'at':self.now,'free':0,'disk':100}],self.now)['state'],'full')
    def test_search_validation_and_unavailable_sources(self):
        for q in ('a','%'*121,'%_'):
            with self.assertRaises(ValueError):d.search({'q':q})
        with self.assertRaises(ValueError):d.search({'q':'Arda','category':'shell'})
        with patch.object(d.library_catalog,'search',side_effect=ValueError('offline')):
            result=d.search({'q':'Behzat','category':'titles'})
        self.assertFalse(result['groups'][0]['available'])
    def test_members_and_jobs_project_only_safe_fields(self):
        with tempfile.TemporaryDirectory() as folder:
            db=Path(folder)/'members.sqlite3';jobs=Path(folder)/'jobs.sqlite3'
            with closing(sqlite3.connect(db)) as con:
                con.executescript('CREATE TABLE members(id,email,display_name,approved,video_access,created,password_hash);CREATE TABLE job_metrics(job_id,platform,status,created);CREATE TABLE download_history(job_id,title,url);')
                con.execute('INSERT INTO members VALUES(?,?,?,?,?,?,?)',('1','arda@example.test','Arda',1,1,1,'HIDDEN-PASSWORD'))
                con.execute('INSERT INTO job_metrics VALUES(?,?,?,?)',('job1','Instagram','complete',1));con.execute('INSERT INTO download_history VALUES(?,?,?)',('job1','Arda video','HIDDEN-URL'))
                con.commit()
            with closing(sqlite3.connect(jobs)) as con:
                con.execute('CREATE TABLE snapshots(body)');con.execute('INSERT INTO snapshots VALUES(?)',(json.dumps({'id':'job2','title':'Arda active','platform':'X','status':'downloading','url':'HIDDEN-URL','token':'HIDDEN-TOKEN'}),))
                con.commit()
            with patch.object(d.control,'MEMBERS',db),patch.object(d.control,'JOBS',jobs):
                member=d.search({'q':'Arda','category':'members'});job=d.search({'q':'Arda','category':'jobs'})
            self.assertEqual(len(member['groups'][0]['items']),1);self.assertEqual(len(job['groups'][0]['items']),2)
            rendered=json.dumps([member,job]);self.assertNotIn('HIDDEN-',rendered)
    def test_service_map_does_not_make_failure_cascade_claims(self):
        with patch.object(d,'services',return_value={'checked_at':1,'items':[{'unit':'nginx.service','state':'failed','ok':False,'status':'Hata'}]}):result=d.service_map()
        self.assertFalse(result['nodes'][0]['ok']);self.assertIsNone(result['nodes'][1]['ok'])
        self.assertFalse(any(e['source']=='minecraft' or e['target']=='minecraft' for e in result['edges']))


if __name__=='__main__':unittest.main()
