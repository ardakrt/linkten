import importlib.util,sqlite3,tempfile,unittest,uuid
from pathlib import Path
from unittest.mock import patch

spec=importlib.util.spec_from_file_location('catalog',Path(__file__).resolve().parents[1]/'dashboard/library_catalog.py')
catalog=importlib.util.module_from_spec(spec);spec.loader.exec_module(catalog)


class CatalogTests(unittest.TestCase):
    def setUp(self):
        folder=tempfile.TemporaryDirectory();self.addCleanup(folder.cleanup)
        self.db=Path(folder.name)/'jf.db';context=patch.object(catalog,'DB',self.db);context.start();self.addCleanup(context.stop)
        with sqlite3.connect(self.db) as con:
            con.execute('CREATE TABLE BaseItems(Id TEXT,Name TEXT,Path TEXT,ProductionYear INTEGER,Type TEXT,ParentId TEXT,IndexNumber INTEGER,IsVirtualItem INTEGER)')
            con.execute('CREATE INDEX parent ON BaseItems(ParentId)');con.execute('CREATE INDEX kind ON BaseItems(Type)')
        con.close()
        self.series=self.add('Çekiç ve Gül: Bir Behzat Ç. Hikayesi','/media/shows/Çekiç ve Gül Bir Behzat Ç. Hikayesi (2022)','TV.Series',year=2022)
        season=self.add('4. Sezon','/media/shows/Example/Season 04','TV.Season',parent=self.series,index=4)
        for i in range(1,9):self.add(str(i),'/media/shows/Example/Season 04/E'+str(i)+'.strm','TV.Episode',parent=season,index=i)

    def add(self,name,path,kind,parent=None,index=None,year=None,virtual=0):
        ident=str(uuid.uuid4()).upper()
        with sqlite3.connect(self.db) as con:con.execute('INSERT INTO BaseItems VALUES(?,?,?,?,?,?,?,?)',(ident,name,path,year,'MediaBrowser.Controller.Entities.'+kind,parent,index,virtual))
        con.close();return ident

    def test_turkish_diacritics_and_ascii_match(self):
        result=catalog.search({'q':'cekic ve gul'})
        self.assertTrue(result['found']);self.assertEqual(result['matches'][0]['episode_count'],8)
        self.assertEqual(catalog.normalize('IŞIK İÇİN'),'isik icin')

    def test_requested_season_is_checked_against_real_episode_rows(self):
        row=catalog.search({'q':'ÇEKİÇ VE GÜL','season':4})['matches'][0]
        self.assertEqual(row['requested_season'],{'season':4,'present':True,'episodes':8})
        row=catalog.search({'q':'Çekiç ve Gül','season':5})['matches'][0]
        self.assertFalse(row['requested_season']['present'])

    def test_quality_duplicates_do_not_double_episode_count(self):
        other=self.add('Çekiç ve Gül: Bir Behzat Ç. Hikayesi','/media/shows/Çekiç ve Gül [4K] (2022)','TV.Series',year=2022)
        season=self.add('4. Sezon','/media/shows/4K/Season 04','TV.Season',parent=other,index=4)
        self.add('One','/media/shows/4K/E01.strm','TV.Episode',parent=season,index=1)
        result=catalog.search({'q':'cekic ve gul'})
        self.assertEqual(len(result['matches']),1);self.assertEqual(result['matches'][0]['episode_count'],8)

    def test_ambiguous_titles_stay_distinct(self):
        self.add('Behzat Ç. Bir Ankara Polisiyesi','/media/shows/Behzat Ç. (2010)','TV.Series',year=2010)
        result=catalog.search({'q':'Behzat'})
        self.assertEqual(result['matched_titles'],2)

    def test_newly_indexed_episode_without_metadata_uses_its_indexed_filename(self):
        with sqlite3.connect(self.db) as con:
            season=con.execute('SELECT Id FROM BaseItems WHERE ParentId=?',(self.series,)).fetchone()[0]
        con.close()
        self.add('New','/media/shows/Example/Season 04/Example - S04E09.strm','TV.Episode',parent=season,index=None)
        row=catalog.search({'q':'cekic ve gul','season':4})['matches'][0]
        self.assertEqual(row['requested_season']['episodes'],9)

    def test_missing_title_and_sql_text_are_not_false_matches(self):
        before=self.db.read_bytes()
        self.assertFalse(catalog.search({'q':"Missing' OR 1=1 --"})['found'])
        self.assertEqual(self.db.read_bytes(),before)

    def test_alternate_roots_and_virtual_entries_are_not_reported(self):
        self.add('Hidden','/media/xamarin/shows/Hidden','TV.Series')
        self.add('Upcoming','/media/shows/Upcoming','TV.Series',virtual=1)
        self.assertFalse(catalog.search({'q':'Hidden'})['found'])
        self.assertFalse(catalog.search({'q':'Upcoming'})['found'])

    def test_database_failure_is_not_reported_as_absence(self):
        with patch.object(catalog,'DB',self.db.parent/'missing.db'),self.assertRaises(ValueError):catalog.search({'q':'Test'})

    def test_validation_and_movie_scope(self):
        self.add('Arrival','/media/movies/Arrival (2016)','Movies.Movie',year=2016)
        self.assertFalse(catalog.search({'q':'Arrival'})['found'])
        self.assertTrue(catalog.search({'q':'Arrival','kind':'movie'})['found'])
        for args in [{'q':'a'},{'q':'test','season':True},{'q':'test','kind':'shell'}]:
            with self.assertRaises(ValueError):catalog.search(args)


if __name__=='__main__':unittest.main()
