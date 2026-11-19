import importlib.util
from pathlib import Path
import unittest
import tempfile
from unittest.mock import patch

spec=importlib.util.spec_from_file_location('jellyfin_live',Path(__file__).parents[2]/'ops/jellyfin/jellyfin_live.py')
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
PLAY='#EXTM3U\n#EXTINF:-1 tvg-id="360.tr" group-title="News, TR",360 HD\nhttp://example.test/live/u/p/1.ts\n'


class LiveTests(unittest.TestCase):
    def test_parser_quoted_comma_and_options(self):
        rows=m.parse_playlist(PLAY.replace('http://','#EXTVLCOPT:http-user-agent=VLC\nhttp://'))
        self.assertEqual(rows[0]['name'],'360 HD')
        self.assertEqual(rows[0]['attrs']['group-title'],'News, TR')
        self.assertEqual(len(rows[0]['options']),1)

    def test_preserves_source_and_id_fixes_numbered_name(self):
        text,state,counts=m.prepare_playlist(PLAY,[],[],{})
        row=m.parse_playlist(text)[0]
        self.assertEqual(row['attrs']['tvg-id'],'360.tr')
        self.assertEqual(row['url'],m.parse_playlist(PLAY)[0]['url'])
        self.assertEqual(row['name'],'Kanal 360 HD')
        self.assertEqual(row['attrs']['tvg-chno'],'1')
        self.assertEqual(counts['not_in_provider_retained'],1)
        again,state2,_=m.prepare_playlist(text,[],[],state)
        self.assertEqual(again,text)
        self.assertEqual(state,state2)

    def test_updates_logo_category_not_identity(self):
        text,_,_=m.prepare_playlist(PLAY,[{'stream_id':1,'name':'360 TV','stream_icon':'https://example.test/logo.png','category_id':4}],[{'category_id':4,'category_name':'Ulusal'}],{})
        row=m.parse_playlist(text)[0]
        self.assertEqual(row['attrs']['group-title'],'Ulusal')
        self.assertEqual(row['attrs']['tvg-id'],'360.tr')
        self.assertEqual(row['attrs']['tvg-logo'],'https://example.test/logo.png')

    def test_distinct_variants_not_deleted(self):
        text,_,counts=m.prepare_playlist(PLAY+PLAY.split('\n',1)[1].replace('/1.ts','/2.ts'),[],[],{})
        self.assertEqual(counts['channels'],2)
        self.assertIn('Alternatif 2',text)

    def test_mass_reduction_refused(self):
        with self.assertRaises(ValueError):m.prepare_playlist(PLAY*2,[],[],{})

    def test_stale_empty_invalid_epg_rejected(self):
        for raw in (b'<tv/>',b'<tv><channel id="360.tr"/><programme stop="20200101010000 +0300"/></tv>',b'broken'):
            with self.assertRaises((ValueError,m.ET.ParseError)):m.validate_epg(raw,PLAY,1800000000)

    def test_fresh_epg_mapping(self):
        raw=b'<tv><channel id="360.tr"/><programme channel="360.tr" start="20200101010000 +0300" stop="20300101010000 +0300"/></tv>'
        value=m.validate_epg(raw,PLAY,1800000000)
        self.assertEqual(value['mapped_guide_ids'],1)
        self.assertEqual(value['future_programmes'],1)

    def test_metadata_newline_injection_removed(self):
        text,_,_=m.prepare_playlist(PLAY,[{'stream_id':1,'name':'Name\n#EXTINF:attack"','category_id':1}],[],{})
        self.assertEqual(len(m.parse_playlist(text)),1)

    def test_non_http_source_rejected(self):
        with self.assertRaises(ValueError):m.parse_playlist(PLAY.replace('http://','file://'))

    def test_temporary_errors_never_hide_channels(self):
        state={}
        for now in (100000,121600,143200):
            text,state,counts=m.quarantine_missing(PLAY,[],state,now,lambda e:403)
        self.assertEqual(len(m.parse_playlist(text)),1)
        self.assertEqual(counts['quarantined_channels'],0)

    def test_confirmed_removed_channel_is_restorable(self):
        many='\n'.join([PLAY]+[PLAY.split('\n',1)[1].replace('/1.ts','/'+str(n)+'.ts').replace('360.tr',str(n)+'.tr') for n in range(2,22)])
        streams=[{'stream_id':n} for n in range(2,22)]
        state={}
        for now in (100000,121600,143200):
            text,state,counts=m.quarantine_missing(many,streams,state,now,lambda e:404)
        self.assertEqual(counts['quarantined_channels'],1)
        self.assertEqual(len(m.parse_playlist(text)),20)
        restored,state,counts=m.quarantine_missing(text,[*streams,{'stream_id':1}],state,164800,lambda e:200)
        self.assertEqual(len(m.parse_playlist(restored)),21)
        self.assertEqual(counts['quarantined_channels'],0)

    def test_native_logo_reused_without_changing_channel_identity(self):
        row=m.parse_playlist(PLAY)[0]
        key=m.uuid.UUID(bytes_le=m.hashlib.md5(row['url'].encode('utf-16le')).digest()).hex
        text,state,count=m.reuse_logos(PLAY,{}, {key:'/config/metadata/livetv/'+'a'*32+'/metadata/poster.png'})
        self.assertEqual(count,1)
        self.assertEqual(m.identity(m.parse_playlist(text)[0]),m.identity(row))
        self.assertTrue(m.parse_playlist(text)[0]['attrs']['tvg-logo'].startswith('/config/'))

    def test_changed_provider_logo_not_frozen(self):
        row=m.parse_playlist(PLAY)[0];key=m.identity(row)
        native=m.uuid.UUID(bytes_le=m.hashlib.md5(row['url'].encode('utf-16le')).digest()).hex
        text,state,count=m.reuse_logos(PLAY,{'logo_sources':{key:'https://old.test/logo.png'}},{native:'/config/old.png'})
        self.assertEqual(count,0)

    def test_only_matching_native_guide_cache_is_expired(self):
        with tempfile.TemporaryDirectory() as folder:
            base=Path(folder);(base/'config/config').mkdir(parents=True);(base/'cache/xmltv').mkdir(parents=True)
            key='a'*32;other=base/'cache/xmltv'/('b'*32+'.xml');target=base/'cache/xmltv'/(key+'.xml')
            target.write_text('old guide');other.write_text('other guide')
            (base/'config/config/livetv.xml').write_text('<LiveTvOptions><ListingProviders><ListingsProviderInfo><Id>'+key+'</Id><Path>/config/xtream-epg.xml</Path></ListingsProviderInfo></ListingProviders></LiveTvOptions>')
            before=other.stat().st_mtime
            with patch.object(m,'BASE',base):m.expire_guide_cache()
            self.assertEqual(target.stat().st_mtime,0)
            self.assertEqual(other.stat().st_mtime,before)
            self.assertEqual(target.read_text(),'old guide')

    def test_logo_lookup_is_read_only_and_does_not_walk_remote_files(self):
        with tempfile.TemporaryDirectory() as folder:
            database=Path(folder)/'jellyfin.db'
            with m.closing(m.sqlite3.connect(database)) as con:
                con.execute('create table BaseItems(Id text,ExternalId text,Type text)')
                con.execute('create table BaseItemImageInfos(ItemId text,Path text,ImageType integer)')
                con.execute('insert into BaseItems values(?,?,?)',('id','prefix'+'a'*32,'LiveTvChannel'))
                con.execute('insert into BaseItemImageInfos values(?,?,0)',('id','/config/metadata/livetv/'+'b'*32+'/metadata/poster.png'))
                con.commit()
            with patch.object(Path,'is_file',side_effect=AssertionError('Unexpected filesystem scan')):
                paths=m.cached_logo_paths(database)
            self.assertEqual(list(paths),['a'*32])

if __name__=='__main__':unittest.main()
