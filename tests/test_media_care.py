from contextlib import closing
import importlib.util,json,sqlite3,sys,tempfile,types,unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).parents[1]/'dashboard'))
import media_care as m

ID='a'*32
class MediaCareTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.old=(m.SOURCE,m.STORE);m.SOURCE=self.root/'shows';m.SOURCE.mkdir();m.STORE=self.root/'reports.sqlite'
        self.addCleanup(lambda:setattr(m,'SOURCE',self.old[0]));self.addCleanup(lambda:setattr(m,'STORE',self.old[1]))
        self.show=m.SOURCE/'Example';self.show.mkdir();(self.show/'Example.S01E01.strm').write_text('not read')
        self.series=dict(Id=ID,Name='Example',Type='Series',Path='/media/shows/Example',ProviderIds={'Tmdb':'10'})
        self.children=[dict(Id='b'*32,Type='Season',IndexNumber=1),dict(Id='c'*32,Type='Episode',ParentId='b'*32,IndexNumber=1,Name='Episode 1',Path='/media/shows/Example/Example.S01E01.strm',ProviderIds={},ImageTags={})]
        def jf(path):
            if path.startswith('Items?Ids='):return {'Items':[self.series]}
            if path.startswith('Items?'):return {'Items':self.children,'TotalRecordCount':len(self.children)}
            if path=='Sessions':return []
            raise ValueError('not found')
        self.jf=patch.object(m,'jf',side_effect=jf);self.jf.start();self.addCleanup(self.jf.stop)
    def test_ids_and_paths_are_restricted(self):
        for value in ['../../etc/passwd','http://example.com','z'*32,None]:
            with self.assertRaises(ValueError):m.item(value)
        self.series['Path']='/etc/passwd'
        with self.assertRaises(ValueError):m.item(ID)
    def test_source_index_and_metadata_are_independent(self):
        (self.show/'Example.S02E01.strm').write_text('not read')
        d=m.library_health(ID);s=d['seasons'];self.assertEqual(s[1]['not_indexed'],[1]);self.assertEqual(s[0]['without_art'],[1]);self.assertEqual(s[0]['generic_names'],[1]);self.assertEqual(s[0]['without_tmdb'],[1])
    def test_unavailable_source_not_treated_as_missing_files(self):
        m.SOURCE=self.root/'absent';d=m.library_health(ID)
        self.assertFalse(d['source_available']);self.assertEqual(d['seasons'][0]['source_missing'],[])
    def test_partial_index_does_not_claim_missing_episodes(self):
        (self.show/'Example.S01E02.strm').write_text('not read')
        with patch.object(m,'jf',side_effect=lambda path:{'Items':[self.series]} if path.startswith('Items?Ids=') else {'Items':self.children,'TotalRecordCount':5001}):d=m.library_health(ID)
        self.assertTrue(d['limited']);self.assertEqual(d['seasons'][0]['not_indexed'],[])
    def test_unparsed_source_not_treated_as_missing_indexed_file(self):
        (self.show/'Example.S01E01.strm').unlink();(self.show/'unknown.strm').write_text('not read')
        d=m.library_health(ID);self.assertEqual(d['unparsed_files'],1);self.assertEqual(d['seasons'][0]['source_missing'],[])
    def test_source_symlinks_never_followed(self):
        outside=self.root/'outside';outside.mkdir();(outside/'S05E01.strm').write_text('not read')
        try:(self.show/'escape').symlink_to(outside,target_is_directory=True)
        except OSError:self.skipTest('symlink not permitted')
        d=m.library_health(ID);self.assertEqual(len(d['seasons']),1)
    def test_report_deduplicates_and_retains_actor_snapshot(self):
        with patch.object(m,'capture',return_value={'logs':[],'sessions':[],'note':'No evidence'}):
            a=m.mutate('media-report',{'item_id':ID,'actor':'forged','note':'phone'},'real-admin')
            b=m.mutate('media-report',{'item_id':ID},'real-admin')
        self.assertEqual(a['id'],b['id']);rows=m.reports()['items'];self.assertEqual(len(rows),1);self.assertEqual(rows[0]['actor'],'real-admin');self.assertFalse(rows[0]['snapshot']['logs'])
    def test_report_validation_and_resolve(self):
        with self.assertRaises(ValueError):m.mutate('media-report',{'item_id':ID,'note':'x'*501},'admin')
        with patch.object(m,'capture',return_value={}):r=m.mutate('media-report',{'item_id':ID},'admin')
        m.mutate('media-report-resolve',{'id':r['id']},'admin');self.assertIsNotNone(m.reports()['items'][0]['resolved'])
        with self.assertRaises(ValueError):m.mutate('media-report-resolve',{'id':True},'admin')
    def test_reports_are_rate_limited(self):
        with closing(m.connect()) as con,con:
            for n in range(10):con.execute('INSERT INTO reports(at,actor,item_id,title,note,snapshot) VALUES(?,?,?,?,?,?)',(m.time.time(), 'admin',str(n),'title','','{}'))
        with self.assertRaises(ValueError):m.mutate('media-report',{'item_id':ID},'admin')
    def test_source_urls_and_auth_are_redacted(self):
        value=m.safe({'Path':'secret','AccessToken':'hidden','url':'secret','message':'https://host/user/pass token=hidden Authorization: Bearer hidden rtsp://host/hidden'})
        self.assertNotIn('secret',json.dumps(value));self.assertNotIn('hidden',json.dumps(value));self.assertNotIn('host',json.dumps(value))
    def test_item_service_failure_does_not_create_false_report(self):
        with patch.object(m,'jf',side_effect=ValueError('offline')):
            with self.assertRaises(ValueError):m.mutate('media-report',{'item_id':ID},'admin')
        self.assertFalse(m.reports()['items'])

if __name__=='__main__':unittest.main()

