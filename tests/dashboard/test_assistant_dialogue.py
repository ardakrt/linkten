import importlib.util,json,sys,tempfile,unittest
from pathlib import Path
from unittest.mock import Mock,patch

ROOT=Path(__file__).resolve().parents[2]
spec=importlib.util.spec_from_file_location('assistant_context',ROOT/'dashboard/assistant_context.py')
context=importlib.util.module_from_spec(spec);spec.loader.exec_module(context)


class DialogueTests(unittest.TestCase):
    def setUp(self):
        dependencies={name:Mock() for name in ('ai_tmdb','ai_provider','tmdb_review','panel_insights','library_catalog','assistant_features')}
        dependencies['assistant_features'].decorate.return_value={}
        dependencies['assistant_context']=context
        spec=importlib.util.spec_from_file_location('chat_test',ROOT/'dashboard/panel_chat.py')
        self.chat=importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules,dependencies):spec.loader.exec_module(self.chat)
        self.chat.model=Mock();self.chat.execute=Mock()
        self.clock=10000
        self.core=Mock()
        self.result={'query':'Çekiç ve Gül','found':True,'matches':[{'title':'Çekiç ve Gül','kind':'series','year':2022,'requested_season':{'season':4,'present':True,'episodes':8}}]}
        self.chat.execute.return_value=self.result

    def ask(self,message):
        self.clock+=4
        with patch.object(self.chat.time,'time',return_value=self.clock):return self.chat.respond('session',{'message':message},self.core)

    def plan(self,tool=None,args=None,message=''):
        return {'message':message,'actions':[{'tool':tool,'args':args or {}}] if tool else []}

    def test_greeting_needs_no_status_snapshot(self):
        self.chat.model.return_value=self.plan(message='Sunucuda her şey yolunda.')
        reply=self.ask('Selam')
        self.chat.execute.assert_not_called();self.assertEqual(reply['evidence'],[])
        self.chat.model.assert_not_called();self.assertNotIn('yolunda',reply['message'])
        self.assertIsNone(context.greeting('Selam, sunucu nasıl?'))

    def test_followup_resolves_single_title_and_refreshes_its_season(self):
        self.chat.model.side_effect=[self.plan('library_search',{'q':'Çekiç ve Gül','season':4}),self.plan(message='4. sezon 8 bölümle var.')]
        self.ask('Çekiç ve Gül dizisinin 4. sezonu var mı?')
        self.chat.model.side_effect=[self.plan('library_search',{'season':5}),self.plan(message='5. sezonu kontrol ettim.')]
        self.ask('Peki 5. sezonu?')
        self.assertEqual(self.chat.execute.call_args.args[1],{'q':'Çekiç ve Gül','kind':'series','season':5})
        history=self.chat.model.call_args_list[-2].args[0]
        self.assertEqual(history[0]['past_conversation'][0]['user'],'Çekiç ve Gül dizisinin 4. sezonu var mı?')

    def test_ambiguous_followup_is_not_assigned_to_first_candidate(self):
        state={'catalog':{'matches':[{'title':'A','kind':'series'},{'title':'B','kind':'series'}]}}
        self.assertNotIn('q',context.resolve_catalog({'season':4},'Peki 4. sezon?',state))
        self.assertEqual(context.resolve_catalog({},'İkincisi',state)['q'],'B')
        self.assertEqual(context.resolve_catalog({},'İkincisinin 4. sezonu?',state)['q'],'B')
        self.assertNotIn('q',context.resolve_catalog({},'İlk sezonu?',state))

    def test_duplicate_tool_calls_run_once(self):
        self.chat.model.side_effect=[self.plan('library_search',{'q':'Çekiç ve Gül'}),self.plan('library_search',{'q':'Çekiç ve Gül'}),self.plan(message='Kütüphanede var.')]
        reply=self.ask('Çekiç ve Gül dizisi var mı?')
        self.assertEqual(self.chat.execute.call_count,1);self.assertEqual(len(reply['evidence']),1)

    def test_episode_detail_question_promotes_basic_catalog_call(self):
        self.chat.model.return_value=self.plan('library_search',{'q':'Çekiç ve Gül','season':4})
        self.ask('Çekiç ve Gül 4. sezonun son bölümü gelmiş mi?')
        self.assertEqual(self.chat.execute.call_args.args[0],'library_details')

    def test_new_read_features_cannot_trigger_a_model_mutation(self):
        self.chat.model.return_value=self.plan('backup')
        self.ask('Instagram neden yavaş?')
        self.chat.model.assert_not_called()
        self.assertEqual(self.chat.execute.call_args.args[0],'diagnose')

    def test_explicit_title_and_season_override_model_guess(self):
        state={'catalog':{'matches':[{'title':'Old','kind':'series'},{'title':'Second','kind':'series'}]}}
        self.assertEqual(context.resolve_catalog({'q':'Old'},'Behzat var mı?',state)['q'],'behzat')
        resolved=context.resolve_catalog({'q':'Old','season':2},'İkincisinin 4. sezonu kaç bölüm?',state)
        self.assertEqual((resolved['q'],resolved['season']),('Second',4))
        self.assertIsNone(context.explicit_catalog_title('Yedek var mı?'))

    def test_missing_ordinal_subject_asks_instead_of_guessing(self):
        self.chat.SESSIONS['session']={'turns':[],'catalog':{'matches':[{'title':'Only'}]},'at':0,'busy':False,'count':1}
        self.chat.model.return_value=self.plan('library_search',{'q':'Only','season':2})
        reply=self.ask('İkincisinin 4. sezonu?')
        self.chat.execute.assert_not_called();self.assertIn('adını belirt',reply['message'])

    def test_ungrounded_catalog_claim_is_not_shown(self):
        self.chat.model.return_value=self.plan(message='Evet, 999 bölüm var.')
        reply=self.ask('Çekiç ve Gül dizisi var mı?')
        self.assertNotIn('999',reply['message']);self.assertIn('tamamlayamadım',reply['message'])

    def test_old_backup_instruction_does_not_authorize_new_mutation(self):
        self.chat.SESSIONS['session']={'turns':[{'user':'Yedek al','assistant':'İstek kabul edildi.'}],'at':0,'busy':False,'count':1}
        self.chat.model.side_effect=[self.plan('backup'),self.plan('library_search',{'q':'Çekiç ve Gül'}),self.plan(message='Dizi var.')]
        reply=self.ask('Çekiç ve Gül dizisi var mı?')
        self.assertEqual([call.args[0] for call in self.chat.execute.call_args_list],['library_search'])
        self.assertEqual(reply['actions'],[])

    def test_failed_read_cannot_turn_into_a_not_found_claim(self):
        self.chat.execute.side_effect=ValueError('Katalog okunamadı')
        self.chat.model.side_effect=[self.plan('library_search',{'q':'Çekiç ve Gül'}),self.plan(message='Dizi yok.')]
        reply=self.ask('Çekiç ve Gül dizisi var mı?')
        self.assertIn('doğrulayamadım',reply['message']);self.assertNotEqual(reply['message'],'Dizi yok.')

    def test_clarification_does_not_loop_for_an_ambiguous_subject(self):
        self.chat.SESSIONS['session']={'turns':[],'catalog':{'matches':[{'title':'A'},{'title':'B'}]},'at':0,'busy':False,'count':1}
        self.chat.model.return_value=self.plan(message='Hangi dizinin sezonunu kastediyorsun?')
        reply=self.ask('Peki 4. sezon?')
        self.assertEqual(self.chat.model.call_count,1);self.chat.execute.assert_not_called()
        self.assertIn('Hangi',reply['message'])

    def test_topic_switch_does_not_reuse_catalog_subject(self):
        state={'catalog':{'matches':[{'title':'Old'}]}}
        self.assertEqual(context.required_read('Yedek var mı?',state),'backup_status')
        self.assertEqual(context.required_read('Diskte ne kadar boş alan var?',state),'disk_usage')
        self.assertEqual(context.resolve_catalog({'q':'Lupin'},'Lupin var mı?',state)['q'],'lupin')

    def test_complete_turns_are_kept_without_large_tool_payloads(self):
        state={}
        evidence=[{'tool':'status','result':'x'*20000}]
        for i in range(10):context.remember(state,'question'+str(i),'answer'+str(i),evidence)
        self.assertEqual(len(state['turns']),8);self.assertEqual(state['turns'][0]['user'],'question2')
        self.assertNotIn('x'*100,json.dumps(context.conversation(state,'current')))

    def test_duplicate_confirmation_is_not_created_twice(self):
        action=self.plan('restart_jellyfin')
        action['actions']*=2
        self.chat.model.return_value=action
        reply=self.ask('Jellyfin’i yeniden başlat')
        self.assertEqual(len(reply['actions']),1);self.assertEqual(len(self.chat.PENDING),1)
        self.chat.execute.assert_not_called()

    def test_negated_command_and_read_question_cannot_change_services(self):
        for question,tool in [('Dünden beri ne değişti?','changes'),('Son eklenen diziler neler?','library_recent'),('Çekiç ve Gül 4. sezonun son bölümü gelmiş mi?','library_details'),('Instagram neden yavaş?','diagnose'),('Başlattığın işler ne durumda?','tracked_jobs')]:
            self.assertIs(self.chat.context.explicit_change(question),False)
            self.assertEqual(context.required_read(question,{}),tool)
        self.assertFalse(context.explicit_change('Yedeklemeyi başlatma, sadece durumunu söyle.'))
        self.assertFalse(context.explicit_change('Yedekleme nasıl başlatılır?'))
        self.assertFalse(context.explicit_change('Devam Et filmi var mı?'))
        self.assertFalse(context.explicit_change('Yedek al demedim, sadece durumu söyle.'))
        self.assertTrue(context.explicit_change('Şimdi yedek alabilir misin?'))


if __name__=='__main__':unittest.main()
