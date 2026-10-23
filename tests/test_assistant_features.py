import importlib.util,json,sqlite3,sys,tempfile,time,unittest
from pathlib import Path
from unittest.mock import patch,Mock

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'dashboard'))
import assistant_features as f


class FeaturesTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.db=patch.object(f,'DB',Path(self.tmp.name)/'assistant.sqlite3');self.db.start();self.addCleanup(self.db.stop)

    def test_preferences_are_opt_in_isolated_and_deletable(self):
        self.assertEqual(f.preferences('arda')['default_title'],'')
        f.preferences('arda',{'style':'detailed','default_title':'Çekiç ve Gül'})
        self.assertEqual(f.preferences('other')['style'],'short')
        self.assertEqual(f.preferences('arda')['default_title'],'Çekiç ve Gül')
        f.preferences('arda',{'style':'short','default_title':''})
        self.assertEqual(f.preferences('arda')['default_title'],'')
        with f.connect() as con:self.assertEqual(con.execute('SELECT count(*) FROM preferences').fetchone()[0],0)
        for value in ({'style':'admin'},{'default_title':'x'*161},{'shell':'id'}):
            with self.assertRaises(ValueError):f.preferences('arda',value)

    def test_tracking_requires_new_execution_evidence(self):
        baseline={'InvocationID':'old','ActiveState':'inactive','Result':'success','ExecMainStatus':'0'}
        ident=f.track('arda','backup',baseline)
        with patch.object(f,'unit_state',return_value=baseline):f.poll_watches()
        self.assertEqual(f.watches('arda')['items'][0]['state'],'waiting')
        self.assertEqual(f.track('arda','backup',baseline),ident)
        self.assertEqual(f.watches('other')['items'],[])
        with patch.object(f,'unit_state',return_value={**baseline,'InvocationID':'new'}):f.poll_watches()
        self.assertEqual(f.watches('arda')['items'][0]['state'],'completed')

    def test_failure_and_timeout_do_not_become_success(self):
        baseline={'InvocationID':'old'};ident=f.track('arda','sync',baseline)
        with patch.object(f,'unit_state',return_value={'InvocationID':'new','ActiveState':'failed','Result':'exit-code','ExecMainStatus':'1'}):f.poll_watches()
        self.assertEqual(f.watches('arda')['items'][0]['state'],'failed')
        ident=f.track('arda','backup',baseline)
        with f.connect() as con:con.execute('UPDATE watches SET started=? WHERE id=?',(time.time()-22000,ident))
        with patch.object(f,'unit_state',return_value=baseline):f.poll_watches()
        self.assertIn('unknown',[j['state'] for j in f.watches('arda')['items']])

    def test_catalog_initial_snapshot_is_not_new_content(self):
        initial={'id':'one','title':'Old','kind':'series','created':'2026-01-01'}
        with patch.object(f,'catalog_rows',return_value=([initial],False)):f.sample_catalog()
        with f.connect() as con:self.assertIsNone(con.execute('SELECT first_seen FROM catalog_seen').fetchone()[0])
        with patch.object(f,'catalog_rows',return_value=([initial,{**initial,'id':'two','title':'New'}],False)):f.sample_catalog()
        with patch.object(f.control_center,'query',return_value={'items':[],'started':10}):changes=f.changes({})
        self.assertEqual([r['title'] for r in changes['new_titles']],['New'])

    def test_diagnostics_keep_missing_measurements_unknown(self):
        data={'recent':[{'platform':'Instagram','timings':{'inspect':2,'iphone_prepare':8}},{'platform':'YouTube','timings':{'inspect':100}}],'active':[]}
        with patch.object(f.control_center,'akis_data',return_value=data),patch.object(f.control_center,'query',return_value={'items':[]}):result=f.diagnose({'platform':'instagram'})
        self.assertEqual(result['largest_measured_stage'],'iphone_prepare')
        self.assertIsNone(result['stages']['transfer_merge']['average_seconds'])
        self.assertEqual(result['stages']['inspect']['samples'],1)
        text=f.factual_answer('diagnose',[{'tool':'diagnose','result':json.dumps(result)}])
        self.assertIn('kanıtlamaz',text)
        for stage in result['stages'].values():stage.update(samples=0,average_seconds=None)
        result['largest_measured_stage']=None
        self.assertIn('doğrulayamıyorum',f.factual_answer('diagnose',[{'tool':'diagnose','result':json.dumps(result)}]))
        with self.assertRaises(ValueError):f.diagnose({'platform':'shell'})

    def test_details_distinguish_local_gaps_from_published_catalog(self):
        data={'matches':[{'kind':'series','seasons':[{'season':1,'episode_numbers':[1,3]},{'season':3,'episode_numbers':[1]}]}]}
        with patch.object(f.library_catalog,'search',return_value=data):result=f.details({'q':'A'})
        row=result['matches'][0]
        self.assertEqual(row['missing_between_indexed_seasons'],[2])
        self.assertEqual(row['seasons'][0]['missing_between_indexed_episodes'],[2])
        self.assertIn('doğrulanmaz',result['note'])

    def test_links_use_fixed_host_and_validated_ids(self):
        data={'matches':[{'title':'A','item_id':'a'*32},{'title':'evil','item_id':'../../bad'}],'checked_at':123,'source':'index'}
        result=f.decorate([{'tool':'library_search','result':json.dumps(data)}])
        self.assertEqual(len(result['links']),1);self.assertIn('https://jellyfin.ardakaratas.com.tr/',result['links'][0]['href'])
        self.assertEqual(result['sources'][0]['checked_at'],123)
        result=f.decorate([{'tool':'status','result':'{"error":"offline"}'}])
        self.assertEqual(result['sources'][0]['state'],'unavailable')

    def test_unit_argument_is_allowlisted(self):
        with self.assertRaises(ValueError):f.unit_state('minecraft.service')
        self.assertIsNone(f.track('arda','restart_minecraft',{}))

    def test_recent_titles_deduplicate_quality_variants(self):
        rows=[{'id':'1','title':'A','kind':'series','year':2026},{'id':'2','title':'A','kind':'series','year':2026}]
        with patch.object(f,'catalog_rows',return_value=(rows,False)):self.assertEqual(len(f.recent({})['items']),1)


if __name__=='__main__':unittest.main()
