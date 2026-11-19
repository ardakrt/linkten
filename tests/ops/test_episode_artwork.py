import importlib.util,os,re,sqlite3,tempfile,threading,time,unittest
from pathlib import Path
from unittest.mock import Mock,patch
import xml.etree.ElementTree as ET

spec=importlib.util.spec_from_file_location('artwork',Path(__file__).resolve().parents[2]/'ops/jellyfin/tmdb_episode_refresh.py')
art=importlib.util.module_from_spec(spec);spec.loader.exec_module(art)


class ArtworkTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory();self.addCleanup(folder.cleanup);self.root=Path(folder.name)
        self.nfo=self.root/'show/tvshow.nfo';self.nfo.parent.mkdir();self.nfo.write_text('<tvshow><uniqueid type="tmdb">209475</uniqueid></tvshow>')
        self.stream=self.nfo.parent/'Season 04/Test S04E01.strm';self.stream.parent.mkdir();self.stream.write_text('stream')
        self.episode=self.stream.with_suffix('.nfo');self.episode.write_text('<episodedetails><title>Manual title</title><plot>Manual plot</plot></episodedetails>')
        self.db=self.root/'db.sqlite3'
        with sqlite3.connect(self.db) as con:
            con.execute('CREATE TABLE BaseItems(Id TEXT,Path TEXT)');con.execute('INSERT INTO BaseItems VALUES(?,?)',('episode',str(self.stream)))
        con.close();context=patch.object(art,'DB',self.db);context.start();self.addCleanup(context.stop)
        self.module=Mock(JF='http://local',LOCK=threading.Lock(),EPISODE=re.compile(r'S(\d+)E(\d+)'))
        self.module.img_url.side_effect=lambda path,size:'https://image.tmdb.org/t/p/w500'+path if path else None
        self.module.season_details.return_value={'episodes':[{'episode_number':1,'still_path':'/still.jpg','overview':'Remote plot'}]}
        self.module.jf_headers.return_value={}
        self.module.http_json.return_value=[{'ImageType':'Primary'}]

    def test_preserves_manual_fields_while_adding_missing_thumb(self):
        art.add_episode_fields(self.episode,{'overview':'Remote'},'https://image.tmdb.org/still')
        root=ET.parse(self.episode).getroot()
        self.assertEqual(root.findtext('title'),'Manual title');self.assertEqual(root.findtext('plot'),'Manual plot')
        self.assertEqual(root.findtext('thumb'),'https://image.tmdb.org/still')

    def test_existing_images_do_not_consume_download_budget(self):
        budget=[0]
        self.assertTrue(art.ensure_image(self.module,'token','id','https://image.tmdb.org/still',budget))
        self.assertEqual(self.module.http_json.call_count,1);self.assertEqual(budget,[0])

    def test_zero_budget_defers_missing_image(self):
        self.module.http_json.return_value=[]
        self.assertFalse(art.ensure_image(self.module,'token','id','https://image.tmdb.org/still',[0]))
        self.assertEqual(self.module.http_json.call_count,1)

    def test_remote_download_is_verified_and_restricted_to_tmdb(self):
        self.module.http_json.side_effect=[[],None,[{'ImageType':'Primary'}]]
        self.assertTrue(art.ensure_image(self.module,'token','id','https://image.tmdb.org/still',[1]))
        self.assertFalse(art.ensure_image(self.module,'token','id','http://127.0.0.1/secret',[1]))
        self.assertEqual(self.module.http_json.call_count,3)

    def test_existing_completed_show_reopens_when_new_episode_arrives(self):
        os.utime(self.nfo,ns=(2000000000,2000000000));os.utime(self.stream,ns=(1000000000,1000000000))
        state={};art.refresh(self.module,self.nfo,state,'token')
        self.module.season_details.assert_not_called()
        os.utime(self.stream,ns=(3000000000,3000000000))
        art.refresh(self.module,self.nfo,state,'token')
        self.module.season_details.assert_called_once_with(209475,4)
        self.assertEqual(state['episode_artwork'][str(self.nfo)]['verified_images'],1)

    def test_missing_tmdb_still_is_recorded_and_retried_later(self):
        self.module.season_details.return_value={'episodes':[{'episode_number':1,'still_path':None}]}
        state={};art.refresh(self.module,self.nfo,state,'token',force=True)
        row=state['episode_artwork'][str(self.nfo)]
        self.assertEqual(row['missing_in_tmdb'],1);self.assertEqual(row['watch'],[4]);self.assertGreater(row['retry_after'],time.time())
        self.module.http_json.assert_not_called()
        art.refresh(self.module,self.nfo,state,'token')
        self.assertEqual(self.module.season_details.call_count,1)


if __name__=='__main__':unittest.main()
