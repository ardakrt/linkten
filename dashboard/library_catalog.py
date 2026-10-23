"""Bounded, read-only title search over Jellyfin's indexed primary libraries."""
from contextlib import closing
from pathlib import Path,PurePosixPath
import re
import sqlite3
import time
import unicodedata
import uuid

DB=Path('/opt/jellyfin/config/data/jellyfin.db')
KINDS={'series':('MediaBrowser.Controller.Entities.TV.Series','/media/shows'),
       'movie':('MediaBrowser.Controller.Entities.Movies.Movie','/media/movies')}


def normalize(value):
    value=unicodedata.normalize('NFKD',str(value).casefold().replace('ı','i'))
    value=''.join(c for c in value if not unicodedata.combining(c))
    return ' '.join(re.findall(r'[a-z0-9]+',value))


def search(args):
    query=args.get('q');kind=args.get('kind','series');season=args.get('season')
    if not isinstance(query,str) or not 2<=len(query.strip())<=160 or len(normalize(query))<2:
        raise ValueError('Aramak için 2–160 karakterlik bir dizi veya film adı belirt.')
    if kind not in (*KINDS,'all'):raise ValueError('Tür series, movie veya all olmalı.')
    if season is not None and (not isinstance(season,int) or isinstance(season,bool) or not 0<=season<=200):
        raise ValueError('Sezon numarası 0–200 arasında olmalı.')
    query=query.strip();needle=normalize(query);tokens=set(needle.split());deadline=time.monotonic()+2
    groups={};limited=False
    try:
        with closing(sqlite3.connect('file:'+str(DB)+'?mode=ro',uri=True,timeout=1)) as con:
            con.row_factory=sqlite3.Row
            con.execute('PRAGMA query_only=ON')
            con.set_progress_handler(lambda:int(time.monotonic()>deadline),2000)
            for label,(entity,root) in KINDS.items():
                if kind not in (label,'all'):continue
                rows=con.execute('SELECT Id,Name,Path,ProductionYear FROM BaseItems WHERE Type=? AND IsVirtualItem=0 LIMIT 25001',(entity,)).fetchall()
                limited=limited or len(rows)>25000
                for row in rows[:25000]:
                    if not row['Path'] or str(PurePosixPath(row['Path']).parent)!=root:continue
                    name=str(row['Name'] or PurePosixPath(row['Path']).name)
                    alias=normalize(PurePosixPath(row['Path']).name)
                    title=normalize(name);haystack=set((title+' '+alias).split())
                    if not tokens.issubset(haystack):continue
                    key=(label,title,row['ProductionYear'])
                    score=100 if needle==title else 80 if needle in title else 60
                    group=groups.setdefault(key,{'title':name,'year':row['ProductionYear'],'kind':label,'score':score,'rows':[]})
                    group['score']=max(group['score'],score);group['rows'].append(dict(row))
            ordered=sorted(groups.values(),key=lambda g:(-g['score'],g['title'],str(g['year'] or '')))
            exact=[g for g in ordered if g['score']==100]
            if exact:ordered=exact
            results=[]
            for group in ordered[:5]:
                rows=sorted(group.pop('rows'),key=lambda r:('[4k]' in r['Path'].lower(),len(r['Path'])))
                group.pop('score')
                try:group['item_id']=uuid.UUID(rows[0]['Id']).hex
                except (ValueError,TypeError):continue
                group['jellyfin_path']='/web/index.html#!/details?id='+group['item_id']
                if group['kind']=='series':
                    seasons={}
                    for row in rows:
                        for entry in con.execute('SELECT Id,IndexNumber FROM BaseItems WHERE ParentId=? AND Type=? AND IsVirtualItem=0',(row['Id'],'MediaBrowser.Controller.Entities.TV.Season')):
                            number=entry['IndexNumber']
                            if number is None:continue
                            episodes=con.execute('SELECT IndexNumber,Path FROM BaseItems WHERE ParentId=? AND Type=? AND IsVirtualItem=0',(entry['Id'],'MediaBrowser.Controller.Entities.TV.Episode')).fetchall()
                            numbers=seasons.setdefault(number,set())
                            for episode in episodes:
                                index=episode['IndexNumber']
                                if index is None:
                                    # Newly indexed STRM rows can precede metadata.
                                    # Read the indexed filename, never count files
                                    # that have not reached Jellyfin's database.
                                    match=re.search(r'(?i)\bS(\d{1,3})E(\d{1,4})\b',PurePosixPath(episode['Path'] or '').name)
                                    if match and int(match[1])==number:index=int(match[2])
                                if index is not None:numbers.add(index)
                    group['seasons']=[{'season':n,'episodes':len(numbers),'episode_numbers':sorted(numbers)} for n,numbers in sorted(seasons.items())]
                    group['episode_count']=sum(s['episodes'] for s in group['seasons'])
                    if season is not None:
                        found=next((s for s in group['seasons'] if s['season']==season),None)
                        group['requested_season']={'season':season,'present':bool(found and found['episodes']),'episodes':found['episodes'] if found else 0}
                results.append(group)
    except sqlite3.Error:
        raise ValueError('Jellyfin kataloğu şu anda okunamadı; bunu içerik yok şeklinde yorumlama.') from None
    return {'query':query,'found':bool(results),'matches':results,'matched_titles':len(ordered),'more_results':len(ordered)>5,'catalog_limited':limited,'checked_at':time.time(),'source':'Jellyfin yerel indeksi; ana dizi/film kütüphaneleri','note':'İndekste bulunan içeriklerdir; bağlantının oynatılabilirliği test edilmedi. Aynı bölümün kalite kopyaları toplamı artırmaz.'}
