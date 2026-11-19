import importlib.util
import json
from pathlib import Path
import sqlite3
import tempfile
import time
import unittest
from unittest.mock import patch

spec=importlib.util.spec_from_file_location('panel_control',Path(__file__).resolve().parents[2]/'dashboard/control_center.py')
cc=importlib.util.module_from_spec(spec);spec.loader.exec_module(cc)


class ControlTests(unittest.TestCase):
    def setUp(self):
        self.folder=tempfile.TemporaryDirectory();self.addCleanup(self.folder.cleanup)
        root=Path(self.folder.name)
        self.stack=[]
        for name,value in {'ROOT':root,'DB':root/'control.sqlite3','SOURCES':{'server':root/'server.json','akis':root/'akis.json'},'JOBS':root/'jobs.sqlite3','MEMBERS':root/'members.sqlite3'}.items():
            context=patch.object(cc,name,value);context.start();self.addCleanup(context.stop)

    def observe(self,level,now,checked=None):
        cc.SOURCES['server'].write_text(json.dumps({'checked':checked or now,'checks':{'disk':{'level':level,'detail':'disk test','started':1000,'last_ok':900,'count':3,'notified':level,'last_sent':now}}}))
        with cc.connection() as con:cc.ingest_incidents(con,now)

    def test_incident_ack_resolution_and_new_occurrence(self):
        self.observe('critical',1000)
        row=cc.query('incidents')['items'][0]
        self.assertEqual(row['started'],1000)
        cc.mutate('ack',{'incident_id':row['id']},'arda')
        self.observe('critical',1010)
        self.assertEqual(cc.query('incidents')['items'][0]['ack_by'],'arda')
        self.observe('ok',1020)
        with self.assertRaises(ValueError):cc.mutate('ack',{'incident_id':row['id']},'arda')
        self.observe('critical',1030)
        self.assertEqual(len(cc.query('incidents')['items']),2)

    def test_stale_snapshot_never_resolves_an_incident(self):
        self.observe('critical',1000)
        self.observe('ok',3000,checked=1100)
        self.assertIsNone(cc.query('incidents')['items'][0]['resolved'])

    def test_existing_panel_alerts_are_durable_and_resolve_without_extra_probes(self):
        alerts=[{'title':'Drive OAuth','message':'Configuration needed','section':'jobs','level':'warning'}]
        cc.observe_panel(alerts,1000);cc.observe_panel(alerts,1010)
        row=cc.query('incidents')['items'][0]
        self.assertEqual(row['source'],'panel');self.assertEqual(row['started'],1000)
        self.assertEqual(row['count'],2)
        cc.observe_panel([],1020)
        self.assertEqual(cc.query('incidents')['items'][0]['resolved'],1020)

    def test_maintenance_scoped_expiry_and_audit(self):
        with patch.object(cc.time,'time',return_value=1000):
            cc.mutate('maintenance-start',{'scope':'akis','minutes':15,'reason':'test maintenance'},'arda')
            rows=cc.maintenance_list();self.assertEqual(rows[0]['expires'],1900)
            with self.assertRaises(ValueError):cc.mutate('maintenance-start',{'scope':'akis','minutes':15,'reason':'test maintenance'},'arda')
        with patch.object(cc.time,'time',return_value=1901):self.assertEqual(cc.maintenance_list(),[])
        self.assertEqual(cc.query('audit')['items'][0]['actor'],'arda')

    def test_maintenance_cancel_reenables_immediately(self):
        cc.mutate('maintenance-start',{'scope':'drive','minutes':15,'reason':'test maintenance'},'arda')
        ident=cc.maintenance_list()[0]['id']
        cc.mutate('maintenance-end',{'id':ident},'arda')
        self.assertEqual(cc.maintenance_list(),[])
        self.assertEqual(cc.query('audit')['total'],2)

    def test_invalid_scope_duration_payload_or_injection_is_rejected(self):
        for change in ({'scope':'/etc/passwd'},{'minutes':0},{'minutes':True},{'minutes':241},{'reason':'ab'}):
            payload={'scope':'akis','minutes':15,'reason':'test'};payload.update(change)
            with self.assertRaises(ValueError):cc.mutate('maintenance-start',payload,'arda')
        with self.assertRaises(ValueError):cc.mutate('restart',{},'arda')
        with self.assertRaises(ValueError):cc.query('resources',{'range':"1h';drop table samples"})
        with self.assertRaises(ValueError):cc.query('audit',{'page':-1})

    def test_backups_do_not_infer_upload_or_restore_evidence(self):
        row=cc.backup_record('minecraft',{'completed_utc':'2026-10-23T10:00:00Z','archive_readable':True})
        self.assertIsNone(row['restored']);self.assertIsNone(row['uploaded'])
        self.assertEqual(row['state'],'complete')
        self.assertIsNone(cc.backup_record('akis',{'state':'complete'}))

    def test_audit_excludes_passwords_and_tokens(self):
        cc.audit('arda','Üyelik yönetimi','completed',{'action':'approve','id':'test','password':'hidden','token':'hidden'})
        row=cc.query('audit')['items'][0]
        self.assertNotIn('hidden',str(row));self.assertEqual(row['detail']['action'],'approve')

    def test_job_projection_has_timings_but_no_url_email_or_credentials(self):
        with sqlite3.connect(cc.JOBS) as con:
            con.execute('CREATE TABLE snapshots(id TEXT,body TEXT)')
            con.execute('INSERT INTO snapshots VALUES(?,?)',('test',json.dumps({'id':'test','url':'private URL','owner':'private account','title':'private title','timings':{'total':4.1}})))
        con.close()
        row=cc.live_jobs()[0]
        self.assertEqual(row['timings']['total'],4.1)
        self.assertNotIn('private',json.dumps(row))

    def test_resource_aggregation_retains_unknown_first_cpu(self):
        now=int(time.time())
        with cc.connection() as con:
            con.execute('INSERT INTO samples VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',(now,None,42,50,1000,None,None,1,1,1,1,'boot'))
        rows=cc.query('resources')['items']
        self.assertEqual(len(rows),1);self.assertIsNone(rows[0]['cpu'])
        self.assertEqual(rows[0]['ram'],42)

    def test_summary_uses_latest_backup_per_application(self):
        with cc.connection() as con:
            for scope,at in [('akis',1000),('akis',1010),('jellyfin',900),('minecraft',800)]:
                con.execute('INSERT INTO backups VALUES(?,?,?,?)',(scope+str(at),scope,at,json.dumps({'scope':scope,'at':at})))
        rows=cc.query('summary')['backups']
        self.assertEqual(len(rows),3);self.assertEqual(next(r for r in rows if r['scope']=='akis')['at'],1010)

    def test_expired_jobs_are_not_active_and_legacy_total_is_preserved(self):
        with sqlite3.connect(cc.MEMBERS) as con:
            con.execute('CREATE TABLE job_metrics(job_id TEXT,platform TEXT,status TEXT,size INTEGER,created REAL,elapsed REAL)')
            con.execute('INSERT INTO job_metrics VALUES(?,?,?,?,?,?)',('old','Instagram','complete',123,time.time(),4.2))
        con.close()
        with cc.connection() as con:
            con.execute('INSERT INTO runs VALUES(?,?,?,?,?)',('expired',time.time(),'Instagram','ready',json.dumps({'id':'expired','status':'ready'})))
        result=cc.akis_data()
        self.assertEqual(result['active'],[])
        self.assertEqual(result['recent'][0]['timings'],{'total':4.2})
        self.assertEqual(result['platforms'][0]['error_rate'],0)


if __name__=='__main__':unittest.main()
