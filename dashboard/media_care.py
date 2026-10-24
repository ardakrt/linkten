"""Read-only library checks, bounded poster-cache telemetry and local playback reports."""
from contextlib import closing
from pathlib import Path, PurePosixPath
import json
import os
import re
import shutil
import sqlite3
import subprocess
import threading
import time
import urllib.parse
import library_catalog

SOURCE=Path('/opt/media/shows')
STORE=Path('/var/lib/jellypanel-control/media-care.sqlite3')
CACHE=Path('/var/cache/nginx/jellyfin_images')
_cache=(0,{})
_cache_lock=threading.Lock()


def jf(path):
    import panel_chat
    try:return panel_chat.jellyfin_request(path)
    except Exception:raise ValueError('Jellyfin yanıtı alınamadı; içerik yok veya bozuk olarak değerlendirilmedi.') from None


def ident(value):
    if not isinstance(value,str) or not re.fullmatch('[a-fA-F0-9]{32}',value):raise ValueError('Geçerli bir Jellyfin içerik kimliği gerekli.')
    return value.lower()


def safe(value):
    if isinstance(value,dict):return {str(k):safe(v) for k,v in value.items() if not re.search('(?i)token|password|secret|authorization|api.?key|path|url',str(k))}
    if isinstance(value,list):return [safe(v) for v in value[:30]]
    if isinstance(value,str):
        value=re.sub(r'\b[a-zA-Z][a-zA-Z0-9+.-]{1,15}://[^\s<>"\']+','[adres gizlendi]',value)
        return re.sub(r'(?i)(authorization|password|token|api.?key|secret)\s*[:=]\s*(?:bearer\s+)?[^\s,;]+',r'\1=[gizlendi]',value)[:2000]
    return value


def item(value):
    key=ident(value);result=jf('Items?Ids='+key+'&Fields=Path,Overview,ProviderIds&Limit=1')
    rows=result.get('Items',[]) if isinstance(result,dict) else []
    row=rows[0] if len(rows)==1 else {}
    if not isinstance(row,dict) or str(row.get('Id','')).replace('-','').lower()!=key:raise ValueError('İçerik doğrulanamadı.')
    path=PurePosixPath(row.get('Path') or '')
    if not any(str(path).startswith(root+'/') for root in ['/media/shows','/media/movies']):raise ValueError('Bu içerik ana film/dizi kütüphanesinde değil.')
    return row


def numbers(row, parents=None):
    season=row.get('ParentIndexNumber')
    if season is None and parents:season=parents.get(row.get('ParentId'))
    episode=row.get('IndexNumber');end=row.get('IndexNumberEnd') or episode
    match=re.search(r'(?i)\bS(\d{1,3})E(\d{1,4})\b',PurePosixPath(row.get('Path') or '').name)
    if match:
        if season is None:season=int(match[1])
        if episode is None:episode=int(match[2]);end=episode
        span=re.search(r'(?i)S\d+E\d+[- ]E?(\d{1,4})',PurePosixPath(row.get('Path') or '').name)
        if span and not row.get('IndexNumberEnd'):end=int(span[1])
    if not isinstance(season,int) or not isinstance(episode,int) or not 0<=season<=200 or not 0<episode<=2000:return set()
    if not isinstance(end,int) or not episode<=end<=episode+10:end=episode
    return {(season,n) for n in range(episode,end+1)}


def source_episodes(relative):
    root=(SOURCE/relative)
    if root.is_symlink() or not root.is_dir() or not root.resolve().is_relative_to(SOURCE.resolve()):return None,False,0
    found=set();limited=False;seen=0;unparsed=0;errors=[];folders=0;deadline=time.monotonic()+2
    for folder,dirs,files in os.walk(root,followlinks=False,onerror=errors.append):
        folders+=1
        if folders>1000 or time.monotonic()>deadline:return found,True,unparsed
        dirs[:]=[d for d in dirs if not (Path(folder)/d).is_symlink()]
        for filename in files:
            seen+=1
            if seen>10000:return found,True,unparsed
            path=Path(folder)/filename
            if path.is_symlink() or path.suffix.lower() not in ('.strm','.mkv','.mp4','.avi','.m4v','.ts'):continue
            row=numbers({'Path':filename})
            if row:found.update(row)
            else:unparsed+=1
    return (None,True,unparsed) if errors else (found,limited,unparsed)


def library_health(value):
    row=item(value)
    if row.get('Type')!='Series':raise ValueError('Bütünlük kontrolü için bir dizi seç.')
    raw=jf('Items?'+urllib.parse.urlencode(dict(ParentId=ident(value),Recursive='true',IncludeItemTypes='Season,Episode',Fields='Path,Overview,ProviderIds',Limit=5000)))
    if not isinstance(raw,dict) or not isinstance(raw.get('Items'),list):raise ValueError('Bölüm indeksi okunamadı.')
    children=raw['Items'];limited=raw.get('TotalRecordCount',len(children))>5000
    season_art={r.get('IndexNumber'):bool((r.get('ImageTags') or {}).get('Primary')) for r in children if r.get('Type')=='Season'}
    parents={r.get('Id'):r.get('IndexNumber') for r in children if r.get('Type')=='Season'}
    indexed=set();art=set();names=set();metadata=set();seasons={}
    for child in children:
        if child.get('Type')!='Episode' or child.get('IsVirtualItem'):continue
        nums=numbers(child,parents);indexed.update(nums)
        if not nums:continue
        if (child.get('ImageTags') or {}).get('Primary'):art.update(nums)
        if not re.fullmatch(r'(?i)(episode|bölüm)\s*\d+',str(child.get('Name') or '').strip()) and child.get('Name'):names.update(nums)
        if str((child.get('ProviderIds') or {}).get('Tmdb') or (child.get('ProviderIds') or {}).get('tmdb') or ''):metadata.update(nums)
    path=PurePosixPath(row['Path']);relative=path.relative_to('/media/shows')
    source,source_limited,unparsed=source_episodes(relative)
    for s in sorted({n[0] for n in indexed}|({n[0] for n in source} if source is not None else set())):
        actual={e for n,e in indexed if n==s};expected={e for n,e in source or set() if n==s}
        seasons[s]=dict(season=s,season_indexed=s in season_art,season_art=season_art.get(s,False),indexed=len(actual),source=len(expected) if source is not None else None,
            not_indexed=sorted(expected-actual)[:100] if source is not None and not limited else [],
            source_missing=sorted(actual-expected)[:100] if source is not None and not source_limited and not unparsed else [],
            without_art=sorted(e for n,e in indexed-art if n==s)[:100],
            generic_names=sorted(e for n,e in indexed-names if n==s)[:100],without_tmdb=sorted(e for n,e in indexed-metadata if n==s)[:100])
    return dict(at=time.time(),title=row.get('Name'),item_id=ident(value),tmdb=bool((row.get('ProviderIds') or {}).get('Tmdb')),
        series_art=bool((row.get('ImageTags') or {}).get('Primary')),seasons=list(seasons.values()),source_available=source is not None,limited=bool(limited or source_limited),unparsed_files=unparsed,
        note='Kaynak dosyalar ile Jellyfin indeksi karşılaştırıldı. TMDB toplam bölüm sayısı ve kaynakların oynatılabilirliği test edilmedi. Görsel kontrolü Jellyfin görsel kaydını değerlendirir.')


def cache_status():
    global _cache
    with _cache_lock:
        if time.time()-_cache[0]<60:return _cache[1]
        used=None
        if CACHE.is_dir():
            try:used=int(subprocess.check_output(['du','-sb',str(CACHE)],text=True,timeout=3).split()[0])
            except (OSError,ValueError,subprocess.TimeoutExpired):pass
        config=Path('/etc/nginx/conf.d/dashboard.conf')
        try:line=next(l for l in config.read_text().splitlines() if 'proxy_cache_path' in l and 'jellyfin_images' in l)
        except (OSError,StopIteration):line=''
        data=dict(at=time.time(),available=CACHE.is_dir(),used_bytes=used,limit_bytes=2*1024**3 if 'max_size=2g' in line else None,
            free_bytes=shutil.disk_usage(CACHE if CACHE.exists() else '/').free,min_free_bytes=5*1024**3 if 'min_free=5g' in line else None,
            note='Afiş önbelleği istek geldikçe dolar. Sınırlar Nginx tarafından kademeli uygulanır; koruma tüm sunucu diskini garanti etmez. İlk istek ve erişim yolları farklı süre alabilir.')
        _cache=(time.time(),data);return data


def connect():
    STORE.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    con=sqlite3.connect(str(STORE),timeout=3);con.row_factory=sqlite3.Row
    con.execute('CREATE TABLE IF NOT EXISTS reports(id INTEGER PRIMARY KEY,at REAL,actor TEXT,item_id TEXT,title TEXT,note TEXT,snapshot TEXT,resolved REAL)')
    con.commit();STORE.chmod(0o600);return con


def active_items():
    try:rows=jf('Sessions')
    except ValueError:return []
    found={}
    for session in rows:
        row=session.get('NowPlayingItem') or {};key=row.get('Id')
        if key and re.fullmatch('[a-fA-F0-9]{32}',key):found[key]=dict(item_id=key,title=safe(row.get('Name','İçerik')))
    return list(found.values())[:20]


def reports():
    with closing(connect()) as con:
        rows=[dict(r) for r in con.execute('SELECT * FROM reports ORDER BY id DESC LIMIT 30')]
    for row in rows:row['snapshot']=json.loads(row['snapshot'])
    return dict(at=time.time(),items=rows,active=active_items())


def capture(row):
    sessions=[]
    try:
        for session in jf('Sessions'):
            if (session.get('NowPlayingItem') or {}).get('Id')!=row['Id']:continue
            state=session.get('PlayState') or {};trans=session.get('TranscodingInfo') or {}
            sessions.append(dict(client=session.get('Client'),device=session.get('DeviceName'),method=state.get('PlayMethod'),
                position_seconds=(state.get('PositionTicks') or 0)/10000000,reasons=trans.get('TranscodeReasons') or []))
    except ValueError:pass
    logs=[]
    try:
        raw=subprocess.check_output(['journalctl','-u','jellyfin.service','--since','-5 min','-n','100','--no-pager','-o','cat'],text=True,timeout=3)
        title=str(row.get('Name') or '')
        logs=[safe(line) for line in raw.splitlines() if row['Id'].lower() in line.lower() or (len(title)>=5 and title.casefold() in line.casefold())][-10:]
    except (OSError,subprocess.SubprocessError):pass
    return safe(dict(at=time.time(),sessions=sessions,logs=logs,note='Bildirimin çevresindeki son 5 dakikada içerikle eşleşen kayıtlar. Kayıt bulunmaması sorunsuz oynatma kanıtı değildir. Kaynak URL veya oturum anahtarı saklanmaz.'))


def mutate(action,payload,actor):
    if action=='media-report-resolve':
        value=payload.get('id')
        if not isinstance(value,int) or isinstance(value,bool):raise ValueError('Rapor kimliği geçersiz.')
        with closing(connect()) as con,con:
            if con.execute('UPDATE reports SET resolved=? WHERE id=? AND resolved IS NULL',(time.time(),value)).rowcount!=1:raise ValueError('Rapor bulunamadı veya zaten kapalı.')
        return dict(ok=True,message='Rapor çözüldü olarak işaretlendi.')
    if action!='media-report':raise ValueError('Geçersiz medya işlemi.')
    key=ident(payload.get('item_id'));note=payload.get('note','')
    if not isinstance(note,str) or len(note)>500:raise ValueError('Açıklama en fazla 500 karakter olabilir.')
    now=time.time()
    with closing(connect()) as con:
        existing=con.execute('SELECT id FROM reports WHERE item_id=? AND actor=? AND at>?',(key,actor,now-60)).fetchone()
        if existing:return dict(ok=True,id=existing['id'],message='Bu içerik için az önce açılan rapor korunuyor.')
        if con.execute('SELECT count(*) FROM reports WHERE actor=? AND at>?',(actor,now-3600)).fetchone()[0]>=10:raise ValueError('Bir saat içinde en fazla 10 rapor oluşturulabilir.')
    row=item(key);snapshot=capture(row)
    with closing(connect()) as con,con:
        con.execute('BEGIN IMMEDIATE')
        if con.execute('SELECT count(*) FROM reports WHERE actor=? AND at>?',(actor,now-3600)).fetchone()[0]>=10:raise ValueError('Rapor sınırına ulaşıldı.')
        existing=con.execute('SELECT id FROM reports WHERE item_id=? AND actor=? AND at>?',(key,actor,now-60)).fetchone()
        if existing:return dict(ok=True,id=existing['id'],message='Mevcut rapor korundu.')
        value=con.execute('INSERT INTO reports(at,actor,item_id,title,note,snapshot) VALUES(?,?,?,?,?,?)',(now,actor,key,safe(row.get('Name','İçerik')),safe(note),json.dumps(snapshot,ensure_ascii=False))).lastrowid
        con.execute('DELETE FROM reports WHERE at<?',(now-90*86400,))
    return dict(ok=True,id=value,message='Sorun kaydedildi. İçerik, rapor saati ve eşleşen oynatma kayıtları eklendi.')


def query(view,params):
    if view=='library-health':
        if params.get('item_id'):return library_health(params['item_id'])
        return library_catalog.search(dict(q=params.get('q',''),kind='series'))
    if view=='image-cache':return cache_status()
    if view=='media-reports':return reports()
    raise ValueError('Geçersiz medya bölümü.')
