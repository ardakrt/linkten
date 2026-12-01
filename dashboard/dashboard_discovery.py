"""Read-only discovery, declared service flows and conservative disk forecasting."""
import math
import json
import sqlite3
import subprocess
import time
from contextlib import closing

import control_center as control
import library_catalog

SERVICE_NODES=(('web','Nginx','nginx.service'),('akis','Linkten','video-downloader.service'),
 ('jellyfin','Jellyfin','jellyfin.service'),('dashboard','JellyPanel','dashboard.service'),
 ('drive','Drive bağlantısı','jellyfin-metadata-mount.service'),('metadata','TMDB işleyicisi','tmdb-metadata.service'),
 ('sync','İçerik eşitleme','xtream-sync.service'),('minecraft','Minecraft','minecraft.service'))
EDGES=(('web','akis','HTTPS → uygulama'),('web','jellyfin','HTTPS → medya'),('web','dashboard','HTTPS → panel'),
 ('jellyfin','drive','Metadata dosyaları'),('metadata','drive','Görseller ve metadata'),('sync','jellyfin','İçerik indeksi'))
_services_cache=None


def services():
    global _services_cache
    if _services_cache and time.time()-_services_cache['checked_at']<15:return _services_cache
    import dashboard_telemetry
    rows=dashboard_telemetry.service_states()
    missing=[unit for _,_,unit in SERVICE_NODES if unit not in {r['unit'] for r in rows}]
    if missing:
        try:
            result=subprocess.run(['systemctl','show',*missing,'--property=Id,ActiveState,SubState,LoadState'],capture_output=True,text=True,timeout=4)
            for block in result.stdout.strip().split('\n\n'):
                props=dict(line.split('=',1) for line in block.splitlines() if '=' in line);unit=props.get('Id')
                if unit not in missing:continue
                state=props.get('ActiveState') if props.get('LoadState')=='loaded' else None
                label=next(label for _,label,name in SERVICE_NODES if name==unit)
                rows.append({'unit':unit,'name':label,'state':state,'substate':props.get('SubState'),
                             'ok':state=='active' if state else None,'status':{'active':'Çalışıyor','inactive':'Durdu','failed':'Hata','activating':'Başlıyor'}.get(state,'Durum alınamadı')})
        except (OSError,subprocess.SubprocessError):pass
    _services_cache={'checked_at':time.time(),'items':[{k:r.get(k) for k in ('unit','name','state','substate','ok','status')} for r in rows]}
    return _services_cache


def service_map():
    snapshot=services();by_unit={r['unit']:r for r in snapshot['items']}
    nodes=[{'id':ident,'label':label,'unit':unit,**{k:by_unit.get(unit,{}).get(k) for k in ('state','ok','status')}} for ident,label,unit in SERVICE_NODES]
    return {'nodes':nodes,'edges':[dict(source=a,target=b,label=label) for a,b,label in EDGES],
            'checked_at':snapshot['checked_at'],'source':'Salt okunur systemd durumları',
            'note':'Bağlantılar uygulamanın tanımlı veri akışıdır; canlı ağ keşfi veya tüm systemd bağımlılıkları değildir. Bir düğümün durumu diğerinin bozuk olduğunu kanıtlamaz. Minecraft bu web akışından bağımsızdır.'}


def sql_rows(path,sql,params=()):
    deadline=time.monotonic()+2
    with closing(sqlite3.connect('file:'+str(path)+'?mode=ro',uri=True,timeout=1)) as con:
        con.row_factory=sqlite3.Row;con.execute('PRAGMA query_only=ON')
        con.set_progress_handler(lambda:int(time.monotonic()>deadline),2000)
        return [dict(row) for row in con.execute(sql,params)]


def search(params):
    q=params.get('q','');category=params.get('category','all')
    if not isinstance(q,str) or not 2<=len(q.strip())<=120:raise ValueError('2–120 karakterlik bir arama yaz.')
    if category not in ('all','titles','members','jobs','services','incidents'):raise ValueError('Geçersiz arama kapsamı.')
    q=q.strip();needle=library_catalog.normalize(q);groups=[]
    if len(needle)<2:raise ValueError('En az iki harf veya rakam içeren bir arama yaz.')
    def matches(*values):return needle in library_catalog.normalize(' '.join(str(v or '') for v in values))
    def group(kind,reader):
        if category not in ('all',kind):return
        try:
            items,limited=reader();groups.append({'kind':kind,'items':items[:8],'limited':limited or len(items)>8,'available':True})
        except (OSError,ValueError,sqlite3.Error,ImportError):groups.append({'kind':kind,'items':[],'available':False,'limited':False})
    def titles():
        result=library_catalog.search({'q':q,'kind':'all'})
        return [{k:r.get(k) for k in ('title','year','kind','item_id')} for r in result['matches']],result['catalog_limited'] or result['more_results']
    def members():
        columns=sql_rows(control.MEMBERS,'PRAGMA table_info(members)');col_names={r['name'] for r in columns}
        name='display_name' if 'display_name' in col_names else "''"
        vip='is_vip' if 'is_vip' in col_names else '0'
        rows=sql_rows(control.MEMBERS,f'SELECT id,email,{name} AS display_name,approved,video_access,{vip} AS is_vip FROM members ORDER BY created DESC LIMIT 2001')
        return [{'id':r['id'],'title':r['display_name'] or r['email'],'email':r['email'],'approved':bool(r['approved']),'video_access':bool(r['video_access']),'is_vip':bool(r['is_vip'])} for r in rows[:2000] if matches(r['display_name'],r['email'],r['id'])],len(rows)>2000
    def jobs():
        rows=sql_rows(control.MEMBERS,'SELECT m.job_id,m.platform,m.status,m.created,h.title FROM job_metrics m LEFT JOIN download_history h ON h.job_id=m.job_id ORDER BY m.created DESC LIMIT 1001')
        by_id={r['job_id']:{'id':r['job_id'],'title':r['title'] or str(r['platform'])+' · '+r['job_id'][:8],'platform':r['platform'],'status':r['status'],'created':r['created']} for r in rows[:1000]}
        if control.JOBS.is_file():
            for row in sql_rows(control.JOBS,'SELECT body FROM snapshots LIMIT 500'):
                try:job=json.loads(row['body'])
                except (TypeError,ValueError):continue
                if isinstance(job,dict) and isinstance(job.get('id'),str):by_id[job['id']]={'id':job['id'],'title':str(job.get('title') or job.get('platform') or 'Video')[:200],'platform':job.get('platform'),'status':job.get('status'),'created':job.get('created')}
        return [r for r in sorted(by_id.values(),key=lambda r:r.get('created') or 0,reverse=True) if matches(r['id'],r['title'],r['platform'],r['status'])],len(rows)>1000
    def service_results():
        rows=services()['items'];return [{'title':r['name'],'unit':r['unit'],'status':r['status']} for r in rows if matches(r['unit'],r['name'],r['status'])],False
    def incidents():
        rows=control.query('incidents')['items'];return [{'id':r['id'],'title':r['title'],'resolved':r['resolved'],'started':r['started']} for r in rows if matches(r['title'],r['detail'],r['source'])],len(rows)>=100
    for kind,reader in (('titles',titles),('members',members),('jobs',jobs),('services',service_results),('incidents',incidents)):group(kind,reader)
    return {'query':q,'groups':groups,'checked_at':time.time(),'note':'En fazla 5 içerik, 2.000 kullanıcı, son 1.000 indirme işi ve son 100 olay aranır; liste başına en fazla 8 sonuç gösterilir. Okunamayan kaynak boş sonuç sayılmaz.'}


def forecast(rows,now=None):
    now=time.time() if now is None else now
    valid=[r for r in rows if all(control.number(r.get(k)) is not None for k in ('at','free','disk')) and 0<=r['disk']<=100 and r['free']>=0]
    base={'state':'insufficient','reason':'Tahmin için en az 24 saatlik, düzenli ve güncel ölçüm gerekiyor.','daily_growth_bytes':None,'days_to_90':None,'days_to_full':None,'r_squared':None,'checked_at':now,'points':valid,'source':'Kök diskin son 8 günlük saatlik ölçümleri'}
    if not valid:return base
    valid.sort(key=lambda r:r['at']);last=valid[-1];base.update(latest=last,observed_hours=(last['at']-valid[0]['at'])/3600)
    if now-last['at']>5400:return {**base,'state':'stale','reason':'Son saatlik ölçüm eski; güncel doluluk tahmini verilmiyor.'}
    if last['disk']>=100:return {**base,'state':'full','reason':'Son ölçümde disk dolu; ileriye dönük tarih hesaplanmıyor.'}
    span=last['at']-valid[0]['at']
    if span<24*3600 or len(valid)<24 or len(valid)/(span/3600+1)<.7:return base
    if any(r['disk']==100 for r in valid):return {**base,'state':'changed','reason':'Geçmişte disk tamamen dolmuş; yeni ve tutarlı bir eğilim birikmeli.'}
    totals=[r['free']/(1-r['disk']/100) for r in valid]
    if min(totals)<=0 or max(totals)/min(totals)>1.02:return {**base,'state':'changed','reason':'Disk kapasitesi değişmiş veya ölçümler tutarsız; yeni bir eğilim birikmeli.'}
    xs=[(r['at']-valid[0]['at'])/86400 for r in valid];ys=[r['free'] for r in valid];xm=sum(xs)/len(xs);ym=sum(ys)/len(ys)
    slope=sum((x-xm)*(y-ym) for x,y in zip(xs,ys))/sum((x-xm)**2 for x in xs)
    variance=sum((y-ym)**2 for y in ys);residual=sum((y-(ym+slope*(x-xm)))**2 for x,y in zip(xs,ys))
    r2=max(0,1-residual/variance) if variance else 0;growth=-slope;base.update(r_squared=round(r2,3),daily_growth_bytes=growth)
    if growth<=1024**2:return {**base,'state':'stable','reason':'Diskte güvenilir bir büyüme eğilimi yok; dolma tarihi hesaplanmıyor.'}
    if r2<.5:return {**base,'state':'unstable','reason':'Doluluk dalgalı; bu eğilimle güvenilir bir tarih verilemiyor.'}
    capacity=totals[-1];days=max(0,(last['free']-capacity*.1)/growth);full=last['free']/growth
    return {**base,'state':'estimated','reason':'Saatlik boş alan ölçümlerine doğrusal eğilim uygulandı. Aynı kullanım sürerse geçerli olan yaklaşık süredir; garanti değildir.',
            'days_to_90':round(days,1) if days<=3650 else None,'days_to_full':round(full,1) if full<=3650 else None}


def disk_forecast():
    now=time.time()
    with control.connection() as con:
        rows=[dict(r) for r in con.execute('SELECT max(at) AS at,avg(free) AS free,avg(disk) AS disk,count(*) AS samples FROM samples WHERE at>=? GROUP BY CAST(at/3600 AS INTEGER) ORDER BY at',(now-8*86400,))]
    return forecast(rows,now)


def query(view,params):
    if view=='search':return search(params)
    if view=='service-map':return service_map()
    if view=='disk-forecast':return disk_forecast()
    raise ValueError('Geçersiz keşif bölümü.')
