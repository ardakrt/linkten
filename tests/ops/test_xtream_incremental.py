import copy,importlib.util,json,tempfile,unittest
from pathlib import Path
from unittest.mock import Mock

spec=importlib.util.spec_from_file_location('incremental',Path(__file__).resolve().parents[2]/'ops/jellyfin/xtream_incremental.py')
poll=importlib.util.module_from_spec(spec);spec.loader.exec_module(poll)


class IncrementalTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory();self.addCleanup(folder.cleanup)
        config=Path(folder.name)/'alternate.json';config.write_text(json.dumps({'host':'unused','username':'unused','password':'unused'}))
        self.state={'series':{'1':{'last_modified':'100','episodes':['one']}}}
        self.rows=[{'series_id':1,'name':'Existing','last_modified':'100'}]
        self.sync=Mock(XAMARIN_CONFIG_FILE=config)
        self.sync.load_config.return_value={'host':'unused','username':'unused','password':'unused'}
        self.sync.load_state.return_value=self.state
        self.original=Mock(side_effect=lambda action,*args,**kwargs:self.rows if action=='get_series' else {'episodes':{}})
        self.sync.fetch_xtream=self.original
        self.events=[]
        self.sync.save_state.side_effect=lambda state:self.events.append(('save',copy.deepcopy(state)))
        self.sync.jellyfin_index.queue.side_effect=lambda paths:self.events.append(('queue',list(paths)))
        self.sync.notify_jellyfin.side_effect=lambda token,paths:self.events.append(('notify',list(paths))) or []
        def import_series(cfg,state,force=False):
            row=self.sync.fetch_xtream('get_series')[0]
            try:self.sync.fetch_xtream('get_series_info',params={'series_id':row['series_id']})
            except ValueError:return [],{}
            state['series'][str(row['series_id'])]={'last_modified':str(row['last_modified']),'episodes':['new']}
            return ['/media/shows/New/Season 01/E1.strm'],{}
        self.sync.sync_series.side_effect=import_series

    def test_unchanged_list_makes_only_one_source_request_and_no_scan(self):
        result=poll.run(self.sync,10000)
        self.assertEqual(result['detail_requests'],0)
        self.assertEqual(self.original.call_count,1)
        self.sync.sync_series.assert_not_called();self.sync.notify_jellyfin.assert_not_called()
        self.sync.jellyfin_index.queue.assert_not_called()

    def test_new_and_updated_series_are_selected_but_unchanged_are_not(self):
        rows=self.rows+[{'series_id':2,'name':'New','last_modified':'200'}]
        selected,total=poll.select_changes(rows,self.state['series'],{},10000)
        self.assertEqual([r['series_id'] for r,_ in selected],[2]);self.assertEqual(total,1)
        rows[0]['last_modified']='300'
        selected,_=poll.select_changes(rows,self.state['series'],{},10000)
        self.assertEqual([r['series_id'] for r,_ in selected],[1,2])

    def test_detail_budget_retains_unprocessed_changes(self):
        self.rows=[{'series_id':i,'name':'New','last_modified':str(1000+i)} for i in range(2,12)]
        result=poll.run(self.sync,10000)
        self.assertEqual(result['detail_requests'],4);self.assertEqual(result['remaining_changes'],6)
        self.assertEqual(len(self.state['series']),5)

    def test_state_and_target_queue_are_saved_before_notification(self):
        self.rows[0]['last_modified']='200'
        poll.run(self.sync,10000)
        self.assertEqual([e[0] for e in self.events[:3]],['save','queue','notify'])
        self.assertTrue(self.events[0][1]['pending_notifications'])
        self.assertEqual(self.state['pending_notifications'],[])

    def test_invalid_detail_does_not_acknowledge_change_and_gets_backoff(self):
        self.rows[0]['last_modified']='200'
        self.original.side_effect=lambda action,*args,**kwargs:self.rows if action=='get_series' else None
        result=poll.run(self.sync,10000)
        self.assertEqual(result['failed'],1);self.assertEqual(self.state['series']['1']['last_modified'],'100')
        self.assertEqual(self.state['incremental_series']['retry_after']['1'],11800)
        self.sync.notify_jellyfin.assert_not_called()

    def test_empty_response_preserves_existing_series(self):
        self.rows=[]
        with self.assertRaises(ValueError):poll.run(self.sync,10000)
        self.assertEqual(self.state['series']['1']['last_modified'],'100')

    def test_legacy_cache_without_episode_ids_does_not_force_archive_fetch(self):
        self.state['series']['1'].pop('episodes')
        selected,_=poll.select_changes(self.rows,self.state['series'],{},10000)
        self.assertEqual(selected,[])
        self.rows[0]['last_modified']='200'
        selected,_=poll.select_changes(self.rows,self.state['series'],{},10000)
        self.assertEqual(len(selected),1)

    def test_rare_audit_is_bounded_and_does_not_delay_changes(self):
        selected,_=poll.select_changes(self.rows,self.state['series'],{'last_audit':0},10000)
        self.assertEqual(selected,[])
        selected,_=poll.select_changes(self.rows,self.state['series'],{'last_audit':0},30000)
        self.assertEqual(len(selected),1);self.assertEqual(selected[0][1],'audit')


if __name__=='__main__':unittest.main()
