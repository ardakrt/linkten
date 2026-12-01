"""Bounded assistant evidence, opt-in preferences and durable job observation.

No arbitrary paths/commands and no autonomous remediation. All providers are local.
"""
import datetime as dt
import hashlib
import json
import math
import re
import sqlite3
import subprocess
import time
import uuid
import urllib.request
from contextlib import closing,contextmanager
from pathlib import Path

import library_catalog
import control_center

DB=Path('/var/lib/jellypanel-assistant/assistant.sqlite3')
READ_TOOLS={'diagnose','changes','library_recent','library_details','tracked_jobs'}
UNITS={'backup':'jellyfin-backup.service','minecraft_backup':'minecraft-backup.service',
       'sync':'xtream-sync.service','metadata_start':'tmdb-metadata.service','monitor_check':'jellypanel-monitor.service',
       'library_scan':'jellyfin-library-scan'}
TASK_NAMES={'backup':'Jellyfin yedeği','minecraft_backup':'Minecraft yedeği','sync':'IPTV eşitleme',
            'metadata_start':'Metadata işleyicisi','monitor_check':'İzleme kontrolü','library_scan':'Kütüphane taraması'}
LINKS={'backup_status':('Yedekler','protection'),'backup':('Yedekler','protection'),
       'minecraft_backup':('Yedekler','protection'),'diagnose':('Linkten işlemleri','akis'),
       'changes':('Bildirim merkezi','notifications'),'status':('Servisler','services'),
       'logs':('Günlükler','logs'),'library_recent':('Kütüphane','library'),
       'sync':('TMDB ve Drive','jobs'),'research_start':('TMDB ve Drive','jobs')}


@contextmanager
def connect():
    DB.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    con=sqlite3.connect(str(DB),timeout=3);con.row_factory=sqlite3.Row
    con.executescript('''CREATE TABLE IF NOT EXISTS preferences(actor TEXT PRIMARY KEY,body TEXT NOT NULL,updated REAL);
    CREATE TABLE IF NOT EXISTS watches(id TEXT PRIMARY KEY,actor TEXT,tool TEXT,unit TEXT,started REAL,updated REAL,state TEXT,detail TEXT,baseline TEXT);
    CREATE INDEX IF NOT EXISTS watch_actor ON watches(actor,started);
    CREATE TABLE IF NOT EXISTS catalog_seen(id TEXT PRIMARY KEY,title TEXT,kind TEXT,created TEXT,first_seen REAL);
    CREATE TABLE IF NOT EXISTS metadata(key TEXT PRIMARY KEY,value TEXT);''')
    DB.chmod(0o600)
    try:
        with con:yield con
    finally:con.close()


def owner(session,body):
    # _actor is overwritten by the authenticated HTTP gateway, never the browser.
    return str(body.get('_actor') or 'session:'+hashlib.sha256(session.encode()).hexdigest())[:160]


def preferences(actor,payload=None):
    with connect() as con:
        if payload is not None:
            if not isinstance(payload,dict) or set(payload)-{'style','default_title'}:raise ValueError('Geçersiz tercih.')
            style=payload.get('style','short');title=payload.get('default_title','')
            if style not in ('short','detailed') or not isinstance(title,str) or len(title)>160:raise ValueError('Tercih değerlerini kontrol et.')
            if not title and style=='short':con.execute('DELETE FROM preferences WHERE actor=?',(actor,))
            else:con.execute('INSERT OR REPLACE INTO preferences VALUES(?,?,?)',(actor,json.dumps({'style':style,'default_title':title.strip()},ensure_ascii=False),time.time()))
        row=con.execute('SELECT body FROM preferences WHERE actor=?',(actor,)).fetchone()
    return json.loads(row[0]) if row else {'style':'short','default_title':''}


def unit_state(unit):
    if unit not in UNITS.values():raise ValueError('Takip edilmeyen servis.')
    if unit=='jellyfin-library-scan':
        token=Path('/opt/jellyfin/maintenance-api.key').read_text().strip()
        request=urllib.request.Request('http://127.0.0.1:8097/ScheduledTasks',headers={'X-Emby-Token':token})
        with urllib.request.urlopen(request,timeout=3) as response:tasks=json.load(response)
        task=next(t for t in tasks if 'library' in str(t.get('Key','')).lower())
        last=task.get('LastExecutionResult') or {}
        return {'ActiveState':'active' if task.get('State') in ('Running','Cancelling') else 'inactive',
                'InvocationID':str(last.get('EndTimeUtc','')),'Result':'success' if last.get('Status')=='Completed' else 'failed',
                'ExecMainStatus':'0' if last.get('Status')=='Completed' else '1'}
    result=subprocess.run(['systemctl','show',unit,'--property=ActiveState,SubState,Result,InvocationID,ExecMainStartTimestampMonotonic,ExecMainExitTimestampMonotonic,ExecMainStatus'],capture_output=True,text=True,timeout=3,check=True)
    return dict(line.split('=',1) for line in result.stdout.splitlines() if '=' in line)


def track(actor,tool,baseline):
    if tool not in UNITS:return None
    now=time.time();ident=uuid.uuid4().hex
    with connect() as con:
        # An already-running invocation should have one observer per actor.
        old=con.execute("SELECT id FROM watches WHERE actor=? AND unit=? AND state='waiting'",(actor,UNITS[tool])).fetchone()
        if old:return old['id']
        con.execute('INSERT INTO watches VALUES(?,?,?,?,?,?,?,?,?)',(ident,actor,tool,UNITS[tool],now,now,'waiting','Başlatma kabul edildi; tamamlanması izleniyor.',json.dumps(baseline)))
    return ident


def poll_watches():
    now=time.time()
    with connect() as con:
        rows=con.execute("SELECT * FROM watches WHERE state='waiting' ORDER BY started LIMIT 40").fetchall()
    updates=[]
    # Never hold a write transaction while waiting on systemd/Jellyfin.
    for row in rows:
        try:current=unit_state(row['unit'])
        except (OSError,subprocess.SubprocessError,ValueError,StopIteration):continue
        before=json.loads(row['baseline']);changed=any(current.get(k)!=before.get(k) for k in ('InvocationID','ExecMainStartTimestampMonotonic','ExecMainExitTimestampMonotonic'))
        state='waiting';detail='Çalışıyor; tamamlanması bekleniyor.'
        if changed and current.get('ActiveState') in ('inactive','failed'):
            state='failed' if current.get('Result')!='success' or current.get('ExecMainStatus')!='0' else 'completed'
            detail='Servis işi hata ile bitti.' if state=='failed' else 'Servis işi başarıyla bitti. Yedek aktarımı/geri yükleme ve içerik erişimi ayrıca doğrulanır.'
        elif now-row['started']>6*3600:
            state='unknown';detail='Altı saat içinde bitiş doğrulanamadı; başarılı sayılmadı.'
        updates.append((now,state,detail,row['id']))
    with connect() as con:
        con.executemany("UPDATE watches SET updated=?,state=?,detail=? WHERE id=? AND state='waiting'",updates)
        con.execute("DELETE FROM watches WHERE started<? AND state!='waiting'",(now-30*86400,))


def watches(actor):
    with connect() as con:
        rows=[{k:r[k] for k in ('id','tool','started','updated','state','detail')} for r in con.execute('SELECT * FROM watches WHERE actor=? ORDER BY started DESC LIMIT 12',(actor,))]
    return {'items':rows,'checked_at':time.time(),'source':'Asistan iş gözlemcisi; systemd sonuçları'}


def catalog_rows(budget=2):
    deadline=time.monotonic()+budget
    with closing(sqlite3.connect('file:'+str(library_catalog.DB)+'?mode=ro',uri=True,timeout=1)) as con:
        con.row_factory=sqlite3.Row;con.execute('PRAGMA query_only=ON')
        con.set_progress_handler(lambda:int(time.monotonic()>deadline),2000)
        rows=con.execute("SELECT Id,Name,Type,Path,DateCreated,ProductionYear FROM BaseItems WHERE IsVirtualItem=0 AND Type IN (?,?) AND (Path GLOB '/media/shows/*' OR Path GLOB '/media/movies/*') LIMIT 25001",tuple(v[0] for v in library_catalog.KINDS.values())).fetchall()
    result=[]
    for r in rows[:25000]:
        kind=next((k for k,v in library_catalog.KINDS.items() if v[0]==r['Type'] and Path(r['Path'] or '').parent.as_posix()==v[1]),None)
        if kind:result.append({'id':str(r['Id']),'title':r['Name'],'kind':kind,'created':r['DateCreated'],'year':r['ProductionYear']})
    return sorted(result,key=lambda r:r['created'] or '',reverse=True),len(rows)>25000


def sample_catalog():
    rows,limited=catalog_rows(budget=10);now=time.time()
    with connect() as con:
        initialized=bool(con.execute("SELECT value FROM metadata WHERE key='catalog_started'").fetchone())
        known={(r['kind'],library_catalog.normalize(r['title'])) for r in con.execute('SELECT title,kind FROM catalog_seen')}
        for row in rows:
            key=(row['kind'],library_catalog.normalize(row['title']))
            con.execute('INSERT OR IGNORE INTO catalog_seen VALUES(?,?,?,?,?)',(row['id'],row['title'],row['kind'],row['created'],now if initialized and key not in known else None))
            known.add(key)
        con.execute("INSERT OR IGNORE INTO metadata VALUES('catalog_started',?)",(str(now),))
        con.execute("INSERT OR REPLACE INTO metadata VALUES('catalog_checked',?)",(str(now),))
    return limited


def recent(args):
    kind=args.get('kind','all')
    if kind not in ('all','series','movie'):raise ValueError('Geçersiz içerik türü.')
    rows,limited=catalog_rows();seen=set();result=[]
    for row in rows:
        if kind!='all' and row['kind']!=kind:continue
        key=(row['kind'],library_catalog.normalize(row['title']),row['year'])
        if key in seen:continue
        seen.add(key);result.append(row)
        if len(result)==12:break
    return {'items':result,'catalog_limited':limited,'checked_at':time.time(),'source':'Jellyfin DateCreated indeksi','note':'İndekse eklenme sırası; yayın tarihi değildir. Yeniden indeksleme sıralamayı etkileyebilir.'}


def details(args):
    data=library_catalog.search(args)
    for row in data['matches']:
        if row['kind']!='series':continue
        numbers=[s['season'] for s in row['seasons'] if s['season']>0]
        row['missing_between_indexed_seasons']=[n for n in range(1,min(200,max(numbers,default=0))+1) if n not in numbers]
        row['latest_indexed_season']=max(numbers,default=None)
        for season in row['seasons']:
            episodes=season.get('episode_numbers',[])
            season['latest_indexed_episode']=max(episodes,default=None)
            season['missing_between_indexed_episodes']=[n for n in range(1,min(1000,max(episodes,default=0))+1) if n not in episodes][:100]
    data['note']='Yalnız yerel indekstir. Sezonlar arasındaki boşluklar gösterilir; yayımlanan son sezon/bölüm ve dış kaynakta eksik içerik doğrulanmaz.'
    return data


def diagnose(args):
    platform=args.get('platform','instagram')
    if platform not in ('instagram','youtube','twitter','tiktok','all'):raise ValueError('Geçersiz platform.')
    data=control_center.akis_data()
    def normalized(value):
        name=str(value or '').casefold()
        return 'twitter' if name=='x' else name
    rows=[j for j in data['recent'] if platform=='all' or normalized(j.get('platform'))==platform][:12]
    stages={}
    for name in ('inspect','transfer_merge','iphone_prepare','total'):
        values=[j.get('timings',{}).get(name) for j in rows if j.get('status','complete')=='complete' and isinstance(j.get('timings',{}).get(name),(int,float)) and math.isfinite(j['timings'][name]) and j['timings'][name]>=0]
        stages[name]={'samples':len(values),'average_seconds':round(sum(values)/len(values),2) if values else None}
    measured=[(k,v['average_seconds']) for k,v in stages.items() if k!='total' and v['average_seconds'] is not None]
    return {'platform':platform,'stages':stages,'largest_measured_stage':max(measured,key=lambda p:p[1])[0] if measured else None,
            'jobs':rows,'active':[{k:j.get(k) for k in ('platform','status','phase','progress')} for j in data['active'][:10]],
            'incidents':control_center.query('incidents')['items'][:8], 'checked_at':time.time(),
            'source':'Linkten aşama kayıtları ve izleme olayları','note':'Son iş örnekleri aynı video/kalite değildir. En uzun ölçülen aşama kök neden kanıtı değildir; eksik süre tahmin edilmez. Hata günlükleri logs aracıyla ayrıca incelenir.'}


def changes(args):
    now=time.time();since=now-86400
    data=control_center.query('incidents');items=[r for r in data['items'] if r['started']>=since or (r.get('resolved') or 0)>=since]
    with connect() as con:
        meta=dict(con.execute('SELECT key,value FROM metadata'))
        titles=[dict(r) for r in con.execute('SELECT title,kind,first_seen FROM catalog_seen WHERE first_seen>=? ORDER BY first_seen DESC LIMIT 30',(since,))]
    return {'since':since,'checked_at':now,'incidents':items,'new_titles':titles,'catalog_observation_started':float(meta.get('catalog_started',now)),
            'catalog_last_checked':float(meta.get('catalog_checked',0)) or None,'incident_observation_started':data.get('started'),
            'source':'Kontrol merkezi olay geçmişi ve asistan katalog gözlemi','note':'Son 24 saat. İlk katalog fotoğrafı yeni içerik sayılmaz; kurulum öncesi değişiklikler yeniden oluşturulmaz. Liste en çok 30 başlık/100 olay kapsamındadır.'}


def execute(name,args,actor):
    if name=='diagnose':return diagnose(args)
    if name=='changes':return changes(args)
    if name=='library_recent':return recent(args)
    if name=='library_details':return details(args)
    if name=='tracked_jobs':return watches(actor)
    raise ValueError('Desteklenmeyen asistan aracı.')


def factual_answer(name,evidence):
    """These operational summaries are formatted from typed evidence, not guesses."""
    if name not in READ_TOOLS:return None
    entries=[e for e in evidence if e['tool']==name]
    if not entries:return None
    try:data=json.loads(entries[-1]['result'])
    except (TypeError,ValueError):return 'Kontrol sonucu okunamadı; kesin bir sonuca varamıyorum.'
    if data.get('error'):return 'Bu bilgiyi şu anda doğrulayamadım. Hata, içeriğin veya işin olmadığı anlamına gelmez.'
    if name=='diagnose':
        total=data['stages']['total'];measured=data.get('largest_measured_stage')
        intro=f"Son {total['samples']} ölçülen tamamlanmış işte ortalama hazırlama {total['average_seconds']} saniye." if total['samples'] else 'Bu platform için ölçülmüş tamamlanma süresi yok.'
        if not measured:return intro+' Aşama süreleri yeterince kayıtlı değil; gecikmenin nedenini bu veriden doğrulayamıyorum.'
        label={'inspect':'bilgi alma','transfer_merge':'indirme/birleştirme','iphone_prepare':'iPhone uyarlaması'}[measured]
        return intro+f" En uzun ölçülen aşama {label}: {data['stages'][measured]['average_seconds']} saniye. Videolar ve kaliteler farklı olabilir; bu ölçüm tek başına kök nedeni kanıtlamaz."
    if name=='changes':
        started=[r for r in data['incidents'] if r['started']>=data['since']];resolved=[r for r in data['incidents'] if (r.get('resolved') or 0)>=data['since']]
        return f"Son 24 saatin kayıtlarında {len(started)} başlayan ve {len(resolved)} düzelen olay var. Yeni gözlenen başlık sayısı: {len(data['new_titles'])}."+('\n'+', '.join(r['title'] for r in data['new_titles'][:6]) if data['new_titles'] else '')+'\nKatalog karşılaştırması gözlemci kurulduktan sonraki kayıtları kapsar; ilk fotoğraf yeni içerik sayılmaz. Olay listesi en fazla son 100 kayıttır.'
    if name=='library_recent':
        return ('İndekse son eklenen başlıklar:\n'+'\n'.join(f"{i+1}. {r['title']}"+(f" ({r['year']})" if r.get('year') else '') for i,r in enumerate(data['items'][:8])) if data['items'] else 'Bu kapsamda başlık bulunamadı.')+'\nİndekse eklenme sırasıdır; yayın tarihi değildir.'
    if name=='tracked_jobs':
        labels={'waiting':'sürüyor','completed':'servis işi tamamlandı','failed':'hata ile bitti','unknown':'bitişi doğrulanamadı'}
        return '\n'.join(f"{TASK_NAMES.get(r['tool'],r['tool'])}: {labels.get(r['state'],r['state'])}. {r['detail']}" for r in data['items'][:5]) or 'Bu yönetici hesabında takip edilen bir asistan işi yok.'
    if name=='library_details':
        rows=data.get('matches',[])
        if not rows:return 'Bu başlık mevcut yerel indekste bulunamadı.' if not data.get('catalog_limited') else 'Katalog kontrolü sınırlı; yokluğunu doğrulayamıyorum.'
        if len(rows)>1:return '\n'.join(f"{i+1}. {r['title']} ({r.get('year') or 'yıl bilinmiyor'})" for i,r in enumerate(rows))+'\nHangisini kastediyorsun?'
        row=rows[0];requested=row.get('requested_season');seasons=row.get('seasons',[])
        selected=next((s for s in seasons if s['season']==requested['season']),None) if requested else (seasons[-1] if seasons else None)
        answer=row['title']+': '
        if selected:
            answer+=f"{selected['season']}. sezonda {selected['episodes']} bölüm indeksli. Son indekslenmiş bölüm: {selected.get('latest_indexed_episode') or 'bilinmiyor'}."
            gaps=selected.get('missing_between_indexed_episodes',[])
            if gaps:answer+=' Aradaki eksik bölüm numaraları: '+', '.join(map(str,gaps))+'.'
        else:answer+='İstenen sezon yerel indekste bulunamadı.'
        if row.get('missing_between_indexed_seasons'):answer+=' Aradaki eksik sezonlar: '+', '.join(map(str,row['missing_between_indexed_seasons']))+'.'
        return answer+'\nYayımlanan son bölüm listesi kontrol edilmedi; tüm yayımlanmış bölümlerin mevcut olduğunu doğrulayamıyorum.'


def decorate(evidence):
    now=time.time();sources=[];links=[]
    for item in evidence:
        try:data=json.loads(item['result'])
        except (ValueError,TypeError):data={}
        if not isinstance(data,dict):continue
        sources.append({'tool':item['tool'],'checked_at':data.get('checked_at',data.get('at',now)),
                        'source':data.get('source',item['tool']),'state':'unavailable' if data.get('error') else 'checked'})
        if item['tool'] in LINKS:
            label,section=LINKS[item['tool']];links.append({'label':label,'section':section})
        for row in data.get('matches',[])[:5]:
            ident=str(row.get('item_id',''))
            if re.fullmatch('[0-9a-f]{32}',ident):links.append({'label':str(row['title'])[:160],'href':'https://jellyfin.ardakaratas.com.tr/web/index.html#!/details?id='+ident})
    return {'sources':sources,'links':list({json.dumps(x,sort_keys=True):x for x in links}.values())}


if __name__=='__main__':
    poll_watches()
    with connect() as con:last=con.execute("SELECT value FROM metadata WHERE key='catalog_checked'").fetchone()
    if last is None or time.time()-float(last[0])>=300:sample_catalog()
