"""Privileged, bounded operations behind JellyPanel's existing UID-checked RPC.

No arbitrary paths, shell commands or service controls are accepted from HTTP.
The minute sampler reads local telemetry and manifests; it never starts backups.
"""
import argparse
import datetime as dt
import hashlib
import json
import math
import os
import shutil
import sqlite3
import subprocess
import time
from contextlib import contextmanager,closing
from pathlib import Path

ROOT=Path(os.environ.get('JELLYPANEL_CONTROL_DIR','/var/lib/jellypanel-control'))
DB=ROOT/'control.sqlite3'
SOURCES={'server':Path('/var/lib/jellypanel-monitor/alerts-v2.json'),
         'akis':Path('/var/lib/akis-ops/alerts-v2.json')}
SCOPES={'all':'Tüm kontroller','jellyfin':'Jellyfin','minecraft':'Minecraft yedeği',
        'drive':'Google Drive','akis':'Linkten','disk':'Disk alanı'}
NAMES={'jellyfin':'Jellyfin erişimi','disk':'Disk alanı','backup':'Minecraft yedeği',
       'jellyfin_backup':'Jellyfin yedeği','drive':'Google Drive','service':'Linkten servisi',
       'local_http':'Linkten yerel API','public_https':'Linkten genel HTTPS','tls':'HTTPS sertifikası','akis_backup':'Linkten yedeği'}
MEMBERS=Path('/var/lib/video-downloader/members.sqlite3')
JOBS=Path('/var/lib/video-downloader/jobs.sqlite3')
BACKUPS={'akis':Path('/var/lib/akis-ops/backup-status.json'),
         'jellyfin':Path('/opt/backups/jellyfin/latest.json'),
         'minecraft':Path('/opt/backups/minecraft/latest.json')}
TIMERS={'akis':'akis-backup.timer','jellyfin':'jellyfin-backup.timer','minecraft':'minecraft-backup.timer'}


def read(path):
    try:
        value=json.loads(Path(path).read_text());return value if isinstance(value,dict) else {}
    except (OSError,ValueError):return {}


def number(value):
    return value if isinstance(value,(int,float)) and not isinstance(value,bool) and math.isfinite(value) else None


def timestamp(value):
    if number(value) is not None:return value
    try:
        parsed=dt.datetime.fromisoformat(value.replace('Z','+00:00'))
        return parsed.replace(tzinfo=dt.timezone.utc).timestamp() if parsed.tzinfo is None else parsed.timestamp()
    except (ValueError,TypeError,AttributeError):return None


@contextmanager
def connection():
    ROOT.mkdir(mode=0o700,parents=True,exist_ok=True)
    con=sqlite3.connect(DB,timeout=3);con.row_factory=sqlite3.Row
    con.execute('PRAGMA busy_timeout=3000')
    con.executescript('''
      CREATE TABLE IF NOT EXISTS samples(at INTEGER PRIMARY KEY,cpu REAL,ram REAL,disk REAL,free INTEGER,rx REAL,tx REAL,cpu_total INTEGER,cpu_idle INTEGER,rx_bytes INTEGER,tx_bytes INTEGER,boot TEXT);
      CREATE TABLE IF NOT EXISTS incidents(id INTEGER PRIMARY KEY,source TEXT,check_key TEXT,title TEXT,level TEXT,detail TEXT,started REAL,last_seen REAL,resolved REAL,count INTEGER,last_ok REAL,notified TEXT,last_sent REAL,ack_by TEXT,ack_at REAL);
      CREATE UNIQUE INDEX IF NOT EXISTS one_open ON incidents(source,check_key) WHERE resolved IS NULL;
      CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY,at REAL,actor TEXT,action TEXT,status TEXT,detail TEXT);
      CREATE TABLE IF NOT EXISTS maintenance(id INTEGER PRIMARY KEY,scope TEXT,reason TEXT,actor TEXT,started REAL,expires REAL,cancelled REAL);
      CREATE TABLE IF NOT EXISTS backups(id TEXT PRIMARY KEY,scope TEXT,at REAL,payload TEXT);
      CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY,at REAL,platform TEXT,status TEXT,payload TEXT);
      CREATE INDEX IF NOT EXISTS runs_at ON runs(at);
      CREATE TABLE IF NOT EXISTS metadata(key TEXT PRIMARY KEY,value TEXT);
    ''')
    DB.chmod(0o600)
    try:
        with con:yield con
    finally:con.close()


def audit(actor,action,status,detail=None):
    actor=str(actor)[:60];action=str(action)[:100]
    if status not in ('completed','failed','accepted'):raise ValueError('Geçersiz sonuç.')
    allowed=('action','id','member_id','scope','minutes','reason','incident_id')
    detail=detail if isinstance(detail,dict) else {}
    safe={k:str(detail[k])[:220] for k in allowed if k in detail and isinstance(detail[k],(str,int,float))}
    with connection() as con:
        con.execute('INSERT INTO audit(at,actor,action,status,detail) VALUES(?,?,?,?,?)',
                    (time.time(),actor,action,status,json.dumps(safe,ensure_ascii=False)))
    return {'ok':True}


def collect_metrics(con,now):
    cpu=[int(v) for v in Path('/proc/stat').read_text().splitlines()[0].split()[1:9]]
    total,idle=sum(cpu),cpu[3]+cpu[4]
    memory={k:int(v.split()[0])*1024 for k,v in (line.split(':',1) for line in Path('/proc/meminfo').read_text().splitlines())}
    disk=shutil.disk_usage('/');rx=tx=0
    for line in Path('/proc/net/dev').read_text().splitlines()[2:]:
        name,values=line.split(':',1)
        if name.strip().startswith(('enp','eth','ens')):
            values=values.split();rx,tx=int(values[0]),int(values[8]);break
    boot=Path('/proc/sys/kernel/random/boot_id').read_text().strip()
    old=con.execute('SELECT * FROM samples ORDER BY at DESC LIMIT 1').fetchone()
    pct=receive=transmit=None
    if old and old['boot']==boot and now>old['at']:
        delta=total-old['cpu_total'];elapsed=now-old['at']
        if delta>0:pct=max(0,min(100,100*(1-(idle-old['cpu_idle'])/delta)))
        if rx>=old['rx_bytes'] and tx>=old['tx_bytes']:
            receive=(rx-old['rx_bytes'])*8/elapsed/1e6;transmit=(tx-old['tx_bytes'])*8/elapsed/1e6
    ram=(memory['MemTotal']-memory['MemAvailable'])*100/memory['MemTotal']
    con.execute('INSERT OR IGNORE INTO samples VALUES(?,?,?,?,?,?,?,?,?,?,?,?)',
                (int(now),pct,ram,disk.used*100/disk.total,disk.free,receive,transmit,total,idle,rx,tx,boot))


def ingest_incidents(con,now):
    for source,path in SOURCES.items():
        data=read(path);checked=number(data.get('checked'))
        if checked is None or now-checked>900:continue
        for key,item in data.get('checks',{}).items():
            if not isinstance(item,dict):continue
            old=con.execute('SELECT * FROM incidents WHERE source=? AND check_key=? AND resolved IS NULL',(source,key)).fetchone()
            level=item.get('level','unknown')
            if level=='ok':
                if old:con.execute('UPDATE incidents SET resolved=?,last_seen=? WHERE id=?',(number(item.get('recovered_at')) or checked,checked,old['id']))
                continue
            if level not in ('warning','error','critical'):continue
            values=(level,str(item.get('detail',''))[:500],checked,int(item.get('count',1)),
                    number(item.get('last_ok')),str(item.get('notified','ok')),number(item.get('last_sent')))
            if old:
                con.execute('UPDATE incidents SET level=?,detail=?,last_seen=?,count=?,last_ok=?,notified=?,last_sent=? WHERE id=?',(*values,old['id']))
            else:
                con.execute('INSERT INTO incidents(source,check_key,title,started,level,detail,last_seen,count,last_ok,notified,last_sent) VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                    (source,key,NAMES.get(key,key),number(item.get('started')) or checked,*values))


def observe_panel(alerts,now=None):
    """Record the existing status endpoint's observations, without extra probes."""
    now=time.time() if now is None else now
    if not isinstance(alerts,list):return
    with connection() as con:
        open_rows={r['check_key']:r for r in con.execute("SELECT * FROM incidents WHERE source='panel' AND resolved IS NULL")}
        for item in alerts[:50]:
            if not isinstance(item,dict):continue
            key=hashlib.sha256((str(item.get('section'))+':'+str(item.get('title'))).encode()).hexdigest()[:24]
            title=str(item.get('title','Panel uyarısı'))[:200];detail=str(item.get('message',''))[:500]
            level='error' if item.get('level')=='danger' else 'warning'
            old=open_rows.pop(key,None)
            if old:
                con.execute('UPDATE incidents SET detail=?,level=?,last_seen=?,count=count+1 WHERE id=?',(detail,level,now,old['id']))
            else:
                con.execute("INSERT INTO incidents(source,check_key,title,level,detail,started,last_seen,count) VALUES('panel',?,?,?,?,?,?,1)",(key,title,level,detail,now,now))
        for old in open_rows.values():con.execute('UPDATE incidents SET resolved=? WHERE id=?',(now,old['id']))


def live_jobs():
    if not JOBS.is_file():return []
    with closing(sqlite3.connect('file:'+str(JOBS)+'?mode=ro',uri=True,timeout=2)) as con:
        rows=con.execute('SELECT body FROM snapshots LIMIT 500').fetchall()
    result=[]
    for (body,) in rows:
        try:job=json.loads(body)
        except ValueError:continue
        if not isinstance(job,dict):continue
        values={k:job.get(k) for k in ('id','platform','status','phase','progress','quality','size','error_code','iphone_transcoded','created','updated')}
        values['timings']={k:number(job.get('timings',{}).get(k)) for k in ('inspect','transfer_merge','iphone_prepare','total')}
        result.append(values)
    return result


def backup_record(scope,data):
    at=timestamp(data.get('completed_utc')) or timestamp(data.get('started_utc'))
    if at is None:return None
    complete=data.get('state')=='complete' if scope=='akis' else bool(data.get('completed_utc'))
    upload=data.get('drive_checksum_verified') if scope=='minecraft' else (True if complete and data.get('repository_checked') else None)
    return {'scope':scope,'at':at,'state':data.get('state','complete' if complete else 'unknown'),
            'bytes':number(data.get('bytes')) or number(data.get('archive_bytes')),
            'duration':number(data.get('duration_seconds')),'uploaded':upload,
            'restored':data.get('sample_restore_verified') if isinstance(data.get('sample_restore_verified'),bool) else None,
            'repository_checked':data.get('repository_checked'),
            'archive_readable':data.get('archive_readable'),
            'sqlite_consistent':data.get('sqlite_consistent',data.get('sqlite_integrity'))}


def collect_once(now=None):
    now=time.time() if now is None else now
    with connection() as con:
        collect_metrics(con,now);ingest_incidents(con,now)
        for job in live_jobs():
            ident=str(job.get('id',''))
            if not ident:continue
            at=number(job.get('updated')) or now
            con.execute('INSERT OR REPLACE INTO runs VALUES(?,?,?,?,?)',
                        (ident,at,job.get('platform'),job.get('status'),json.dumps(job)))
        for scope,path in BACKUPS.items():
            record=backup_record(scope,read(path))
            if record:
                ident=scope+':'+str(record['at'])
                con.execute('INSERT OR REPLACE INTO backups VALUES(?,?,?,?)',(ident,scope,record['at'],json.dumps(record)))
        con.execute('DELETE FROM samples WHERE at<?',(now-8*86400,))
        con.execute('DELETE FROM runs WHERE at<?',(now-8*86400,))
        con.execute('DELETE FROM backups WHERE at<?',(now-90*86400,))
        con.execute('DELETE FROM incidents WHERE resolved<?',(now-90*86400,))
        con.execute('DELETE FROM audit WHERE at<?',(now-180*86400,))
        con.execute('INSERT OR REPLACE INTO metadata VALUES(?,?)',('last_sample',str(now)))
        con.execute('INSERT OR IGNORE INTO metadata VALUES(?,?)',('started',str(now)))
    return {'ok':True,'at':now}


def maintenance_list():
    with connection() as con:
        return [dict(r) for r in con.execute('SELECT * FROM maintenance WHERE cancelled IS NULL AND expires>? ORDER BY started DESC',(time.time(),))]


def mutate(action,payload,actor):
    if not isinstance(payload,dict) or not isinstance(actor,str) or not actor:raise ValueError('Geçersiz istek.')
    actor=actor[:60];now=time.time()
    if action in ('media-report','media-report-resolve'):
        import media_care
        result=media_care.mutate(action,payload,actor)
        audit(actor,action,'completed',{'id':result.get('id',payload.get('id',0))})
        return result
    if action not in ('ack','maintenance-start','maintenance-end'):raise ValueError('Geçersiz işlem.')
    with connection() as con:
        con.execute('BEGIN IMMEDIATE')
        if action=='ack':
            ident=payload.get('incident_id')
            if not isinstance(ident,int) or isinstance(ident,bool):raise ValueError('Sorun kimliği geçersiz.')
            row=con.execute('SELECT * FROM incidents WHERE id=?',(ident,)).fetchone()
            if not row or row['resolved'] is not None:raise ValueError('Sorun artık açık değil; listeyi yenile.')
            con.execute('UPDATE incidents SET ack_by=?,ack_at=? WHERE id=?',(actor,now,ident))
            detail={'incident_id':ident}
        elif action=='maintenance-start':
            scope=payload.get('scope');minutes=payload.get('minutes');reason=payload.get('reason','')
            if scope not in SCOPES or not isinstance(minutes,int) or isinstance(minutes,bool) or not 15<=minutes<=240:
                raise ValueError('Bakım kapsamını ve 15–240 dakika arasında süreyi seç.')
            if not isinstance(reason,str) or not 3<=len(reason.strip())<=200:raise ValueError('3–200 karakter arasında bakım açıklaması yaz.')
            existing=con.execute('SELECT id FROM maintenance WHERE scope=? AND cancelled IS NULL AND expires>?',(scope,now)).fetchone()
            if existing:raise ValueError('Bu kapsamda bakım zaten etkin. Önce mevcut bakımı bitir.')
            ident=con.execute('INSERT INTO maintenance(scope,reason,actor,started,expires) VALUES(?,?,?,?,?)',(scope,reason.strip(),actor,now,now+minutes*60)).lastrowid
            detail={'scope':scope,'minutes':minutes,'reason':reason.strip()}
        else:
            ident=payload.get('id')
            if not isinstance(ident,int) or isinstance(ident,bool):raise ValueError('Bakım kimliği geçersiz.')
            cursor=con.execute('UPDATE maintenance SET cancelled=? WHERE id=? AND cancelled IS NULL AND expires>?',(now,ident,now))
            if not cursor.rowcount:raise ValueError('Bakım zaten bitmiş; listeyi yenile.')
            detail={'id':ident}
        con.execute('INSERT INTO audit(at,actor,action,status,detail) VALUES(?,?,?,?,?)',(now,actor,action,'completed',json.dumps(detail,ensure_ascii=False)))
    return {'ok':True,'id':ident,'message':'İnceleme kaydedildi.' if action=='ack' else 'Bakım başlatıldı; kapsam içindeki bildirimler süreli susturuldu.' if action=='maintenance-start' else 'Bakım bitirildi; bildirimler yeniden açık.'}


def timer_info():
    result={}
    for scope,unit in TIMERS.items():
        try:
            proc=subprocess.run(['systemctl','show',unit,'-p','NextElapseUSecRealtime','-p','ActiveState'],capture_output=True,text=True,timeout=2,env={**os.environ,'LC_ALL':'C'})
            fields=dict(line.split('=',1) for line in proc.stdout.splitlines() if '=' in line)
            raw=fields.get('NextElapseUSecRealtime','');next_at=None
            try:next_at=dt.datetime.strptime(raw,'%a %Y-%m-%d %H:%M:%S %Z').replace(tzinfo=dt.timezone.utc).timestamp()
            except ValueError:pass
            result[scope]={'active':fields.get('ActiveState')=='active','next_at':next_at,'next_label':raw or 'Takvim alınamadı'}
        except (OSError,subprocess.TimeoutExpired):result[scope]={'active':False,'next_at':None,'next_label':'Zamanlayıcı bilgisi alınamadı'}
    return result


def akis_data():
    current=live_jobs();now=time.time();platforms=[];metric_jobs=[]
    if MEMBERS.is_file():
        with closing(sqlite3.connect('file:'+str(MEMBERS)+'?mode=ro',uri=True,timeout=2)) as con:
            con.row_factory=sqlite3.Row
            platforms=[dict(r) for r in con.execute("SELECT platform,count(*) AS total,sum(status='complete') AS completed,sum(status='error') AS errors,avg(CASE WHEN status='complete' THEN elapsed END) AS avg_seconds FROM job_metrics WHERE created>? GROUP BY platform",(now-7*86400,))]
            for item in platforms:
                ended=item['completed']+item['errors']
                item['error_rate']=item['errors']*100/ended if ended else None
            for row in con.execute("SELECT job_id,platform,status,size,created,elapsed FROM job_metrics WHERE created>? AND status IN ('complete','error','cancelled') ORDER BY created DESC LIMIT 30",(now-7*86400,)):
                metric_jobs.append({'id':row['job_id'],'platform':row['platform'],'status':row['status'],'size':row['size'],
                    'updated':row['created'],'quality':None,'timings':{'total':row['elapsed']}})
    with connection() as con:
        archived=[json.loads(r[0]) for r in con.execute('SELECT payload FROM runs ORDER BY at DESC LIMIT 200')]
    terminal={'complete','error','cancelled'}
    by_id={j['id']:j for j in metric_jobs}
    by_id.update({j['id']:j for j in archived if j.get('status') in terminal})
    by_id.update({j['id']:j for j in current if j.get('status') in terminal})
    rows=sorted(by_id.values(),key=lambda j:j.get('updated') or 0,reverse=True)
    return {'at':now,'active':[j for j in current if j.get('status') not in terminal][:50],
            'recent':[j for j in rows if j.get('status') in terminal][:30],'platforms':platforms,
            'note':'Platform toplamları mevcut son 7 günlük iş kayıtlarıdır. Aşama süreleri kaydedilen işlerde bulunur; eksik ölçümler tahmin edilmez.'}


def query(view,params=None):
    params=params or {};now=time.time()
    if not isinstance(params,dict):raise ValueError('Geçersiz sorgu.')
    if view in ('library-health','image-cache','media-reports'):
        import media_care
        return media_care.query(view,params)
    if view in ('search','service-map','disk-forecast'):
        import dashboard_discovery
        return dashboard_discovery.query(view,params)
    if view=='akis':return akis_data()
    if view=='maintenance':return {'items':maintenance_list(),'scopes':SCOPES,'at':now}
    with connection() as con:
        meta=dict(con.execute('SELECT key,value FROM metadata'))
        base={'at':now,'last_sample':float(meta.get('last_sample',0)) or None,'started':float(meta.get('started',now))}
        if view=='incidents':
            rows=[dict(r) for r in con.execute('SELECT * FROM incidents ORDER BY (resolved IS NULL) DESC,started DESC LIMIT 100')]
            return {**base,'items':rows}
        if view=='resources':
            key=params.get('range','1h')
            if key not in ('1h','24h','7d'):raise ValueError('Geçersiz zaman aralığı.')
            span,bucket={'1h':(3600,60),'24h':(86400,300),'7d':(7*86400,1800)}[key]
            rows=[dict(r) for r in con.execute('SELECT min(at) AS at,avg(cpu) AS cpu,avg(ram) AS ram,avg(disk) AS disk,min(free) AS free,avg(rx) AS rx,avg(tx) AS tx,count(*) AS samples FROM samples WHERE at>=? GROUP BY CAST(at/? AS INTEGER) ORDER BY at',(now-span,bucket))]
            return {**base,'items':rows,'range':key,'bucket_seconds':bucket,'retention_days':8}
        if view=='audit':
            page=params.get('page',1)
            if not isinstance(page,int) or isinstance(page,bool) or not 1<=page<=200:raise ValueError('Geçersiz sayfa.')
            rows=[dict(r) for r in con.execute('SELECT * FROM audit ORDER BY id DESC LIMIT 30 OFFSET ?',((page-1)*30,))]
            for row in rows:row['detail']=json.loads(row['detail'])
            return {**base,'items':rows,'page':page,'total':con.execute('SELECT count(*) FROM audit').fetchone()[0]}
        if view=='backups':
            rows=[json.loads(r[0]) for r in con.execute('SELECT payload FROM backups ORDER BY at DESC LIMIT 90')]
            return {**base,'items':rows,'schedule':timer_info()}
        if view=='summary':
            sample=con.execute('SELECT at,cpu,ram,disk,free,rx,tx FROM samples ORDER BY at DESC LIMIT 1').fetchone()
            incidents=[dict(r) for r in con.execute('SELECT * FROM incidents WHERE resolved IS NULL ORDER BY started DESC LIMIT 5')]
            backups=[json.loads(r[0]) for r in con.execute('SELECT b.payload FROM backups b JOIN (SELECT scope,max(at) AS latest FROM backups GROUP BY scope) newest ON b.scope=newest.scope AND b.at=newest.latest')]
            return {**base,'sample':dict(sample) if sample else None,'incidents':incidents,
                    'open_count':con.execute('SELECT count(*) FROM incidents WHERE resolved IS NULL').fetchone()[0],
                    'backups':backups,'maintenance':maintenance_list()}
    raise ValueError('Geçersiz bölüm.')


if __name__=='__main__':
    parser=argparse.ArgumentParser();parser.add_argument('--sample',action='store_true');args=parser.parse_args()
    if args.sample:print(json.dumps(collect_once()))
