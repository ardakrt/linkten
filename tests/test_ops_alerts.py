import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock,patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'ops'))
from ops_alerts import atomic,load,publish,safe_text,status_text,update
from telegram_ops import handle,Telegram
import ops_alerts


class AlertsTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory();self.addCleanup(folder.cleanup)
        context=patch.object(ops_alerts,'MAINTENANCE_DB',Path(folder.name)/'missing.sqlite3')
        context.start();self.addCleanup(context.stop)

    def test_unreadable_maintenance_does_not_stop_notifications(self):
        with patch.object(Path,'is_file',side_effect=PermissionError('denied')):
            self.assertEqual(ops_alerts.maintenance_windows(1000),[])
            send=Mock(return_value=True)
            with tempfile.TemporaryDirectory() as folder:
                publish('Test',{'disk':('critical','low',1)},Path(folder)/'state.json',send,1000)
            send.assert_called_once()

    def advance(self,checks,state=None,now=1000,send=None):
        send=send or Mock(return_value=True)
        return update('Test',checks,state or {},send,now,throttle=100),send

    def test_healthy_first_run_is_silent_and_records_last_good(self):
        state,send=self.advance({'disk':('ok','50 GiB',1)})
        send.assert_not_called();self.assertEqual(state['checks']['disk']['last_ok'],1000)

    def test_failure_preserves_first_seen_and_consecutive_threshold(self):
        state,send=self.advance({'drive':('error','no response',3)})
        send.assert_not_called()
        state,send=self.advance({'drive':('error','no response',3)},state,1010)
        send.assert_not_called()
        state,send=self.advance({'drive':('error','no response',3)},state,1020)
        send.assert_called_once();text=send.call_args.args[0]
        self.assertIn('Art arda kontrol: 3',text);self.assertIn('0 dk 20 sn',text)
        self.assertEqual(state['checks']['drive']['started'],1000)

    def test_new_failure_during_another_incident_sends_without_waiting(self):
        state,_=self.advance({'disk':('error','low',1)})
        state,send=self.advance({'disk':('error','lower',1),'service':('error','stopped',1)},state,1010)
        send.assert_called_once();self.assertIn('Linkten servisi',send.call_args.args[0])

    def test_changed_detail_does_not_spam_but_severity_escalates(self):
        state,_=self.advance({'disk':('warning','5 GiB',1)})
        state,send=self.advance({'disk':('warning','4 GiB',1)},state,1010)
        send.assert_not_called()
        state,send=self.advance({'disk':('critical','2 GiB',1)},state,1020)
        self.assertIn('Önem değişti',send.call_args.args[0])

    def test_recovery_delivery_failure_retries_and_preserves_duration(self):
        state,_=self.advance({'disk':('error','low',1)})
        failed=Mock(return_value=False)
        state,_=self.advance({'disk':('ok','free',1)},state,1060,failed)
        self.assertEqual(state['checks']['disk']['notified'],'error')
        state,send=self.advance({'disk':('ok','free',1)},state,1070)
        self.assertIn('Kesinti: 1 dk 0 sn',send.call_args.args[0])
        self.assertEqual(state['checks']['disk']['notified'],'ok')

    def test_failed_delivery_does_not_ack_or_prevent_other_check(self):
        send=Mock(side_effect=[OSError('bad'),True])
        state,_=self.advance({'disk':('error','low',1),'service':('error','down',1)},send=send)
        self.assertEqual(state['checks']['disk']['notified'],'ok')
        self.assertEqual(state['checks']['service']['notified'],'error')

    def test_reminder_is_per_check_and_throttled(self):
        state,_=self.advance({'disk':('error','low',1)})
        state,send=self.advance({'disk':('error','low',1)},state,1099)
        send.assert_not_called()
        state,send=self.advance({'disk':('error','low',1)},state,1100)
        self.assertIn('Hatırlatma',send.call_args.args[0])

    def test_flapping_before_confirmation_is_silent(self):
        state,_=self.advance({'drive':('error','down',3)})
        state,send=self.advance({'drive':('ok','up',3)},state,1010)
        send.assert_not_called()

    def test_atomic_persist_and_restart_does_not_repeat_alert(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'state.json';send=Mock(return_value=True)
            publish('Test',{'disk':('critical','low',1)},path,send,1000)
            publish('Test',{'disk':('critical','low',1)},path,send,1010)
            send.assert_called_once();self.assertEqual(load(path)['schema'],2)

    def test_partial_delivery_survives_process_interruption(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'state.json';send=Mock(side_effect=[True,SystemExit()])
            with self.assertRaises(SystemExit):
                publish('Test',{'disk':('error','low',1),'drive':('error','down',1)},path,send,1000)
            self.assertEqual(load(path)['checks']['disk']['notified'],'error')
            self.assertEqual(load(path)['checks']['drive']['notified'],'ok')

    def test_stale_status_is_explicit_not_green(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'state.json'
            state,_=self.advance({'disk':('ok','50 GiB',1)});atomic(path,state)
            text=status_text([('test',path)],now=2000)
            self.assertIn('Eski kayıt',text);self.assertNotIn('✅',text)

    def test_credential_redaction_and_missing_status(self):
        self.assertNotIn('abc123',safe_text('password=abc123 Bearer abc123'))
        self.assertIn('Henüz kontrol kaydı yok',status_text([('test','/missing/none')]))

    def test_maintenance_suppresses_only_scoped_checks_and_expires(self):
        with patch.object(ops_alerts,'maintenance_windows',return_value=[{'scope':'akis','expires':1100}]):
            muted=ops_alerts.muted_checks('Linkten',{'service':None},1000)
            self.assertEqual(muted,{'service'})
            self.assertEqual(ops_alerts.muted_checks('Sunucu',{'drive':None},1000),set())
            self.assertEqual(ops_alerts.muted_checks('Linkten',{'service':None},1101),set())
        state,_=self.advance({'service':('error','down',1)})
        send=Mock(return_value=True)
        state=update('Linkten',{'service':('error','down',1)},state,send,1010,muted={'service'})
        send.assert_not_called()
        state=update('Linkten',{'service':('error','down',1)},state,send,1020)
        send.assert_called_once()

    def test_real_maintenance_db_is_read_only_and_expiry_filtered(self):
        import sqlite3
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/'control.sqlite3'
            with sqlite3.connect(path) as con:
                con.execute('CREATE TABLE maintenance(scope TEXT,expires REAL,cancelled REAL)')
                con.executemany('INSERT INTO maintenance VALUES(?,?,?)',[('akis',2000,None),('all',900,None),('disk',3000,500)])
            con.close()
            with patch.object(ops_alerts,'MAINTENANCE_DB',path):
                rows=ops_alerts.maintenance_windows(1000)
            self.assertEqual([r['scope'] for r in rows],['akis'])


class BotTests(unittest.TestCase):
    def message(self):
        return {'message':{'chat':{'id':10,'type':'private'},'from':{'id':10,'is_bot':False},'date':1000,'text':'/durum'}}

    def test_authorized_status_uses_renderer_once(self):
        send=Mock();render=Mock(return_value='report')
        self.assertTrue(handle(self.message(),10,10,send,render,1001))
        send.assert_called_once_with(10,'report');render.assert_called_once()

    def test_unauthorized_chat_sender_groups_stale_or_bot_never_read_status(self):
        for field,value in [('chat',{'id':99,'type':'private'}),('chat',{'id':10,'type':'group'}),
                            ('from',{'id':99}),('from',{'id':10,'is_bot':True}),('date',100),('text','/restart')]:
            message=self.message();message['message'][field]=value
            send=Mock();render=Mock()
            self.assertFalse(handle(message,10,10,send,render,1001))
            send.assert_not_called();render.assert_not_called()

    def test_directed_command_must_target_this_bot(self):
        message=self.message();message['message']['text']='/durum@AnotherBot'
        self.assertFalse(handle(message,10,10,Mock(),Mock(),1001,bot_name='ThisBot'))
        message['message']['text']='/durum@ThisBot'
        self.assertTrue(handle(message,10,10,Mock(),Mock(),1001,bot_name='ThisBot'))

    def test_transport_never_exposes_token_in_errors(self):
        import urllib.error
        with patch('urllib.request.urlopen',side_effect=urllib.error.URLError('secret-token-in-url')):
            with self.assertRaises(RuntimeError) as result:Telegram('secret-token').call('getMe')
        self.assertNotIn('secret-token',str(result.exception))


if __name__=='__main__':unittest.main()
