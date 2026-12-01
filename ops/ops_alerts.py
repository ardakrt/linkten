"""Per-check Telegram incidents. No network or service mutation on import."""
import copy
from contextlib import closing
import datetime as dt
import json
import re
import sqlite3
import time
from pathlib import Path

TURKEY = dt.timezone(dt.timedelta(hours=3))
NAMES = {'jellyfin':'Jellyfin', 'disk':'Disk alanı', 'backup':'Minecraft yedeği',
         'jellyfin_backup':'Jellyfin yedeği', 'drive':'Google Drive', 'service':'Linkten servisi',
         'local_http':'Linkten yerel API', 'public_https':'Linkten genel HTTPS',
         'tls':'HTTPS sertifikası', 'akis_backup':'Linkten yedeği'}
LEVELS = {'ok':'Sağlıklı', 'warning':'Uyarı', 'error':'Hata', 'critical':'Kritik'}
MAINTENANCE_DB=Path('/var/lib/jellypanel-control/control.sqlite3')


def maintenance_windows(now):
    try:
        if not MAINTENANCE_DB.is_file():return []
        with closing(sqlite3.connect('file:'+str(MAINTENANCE_DB)+'?mode=ro',uri=True,timeout=1)) as con:
            con.row_factory=sqlite3.Row
            return [dict(row) for row in con.execute('SELECT scope,expires FROM maintenance WHERE cancelled IS NULL AND expires>?',(now,))]
    except (OSError,sqlite3.Error):return []


def muted_checks(source,checks,now):
    """Expiry is evaluated by every publisher, even if the UI/sampler stops."""
    windows=maintenance_windows(now)
    muted=set()
    for item in windows:
        if not isinstance(item,dict) or not isinstance(item.get('expires'),(int,float)) or item['expires']<=now:continue
        scope=item.get('scope')
        for key in checks:
            if (scope=='all' or scope=='akis' and source in ('Linkten','Akış') or scope=='jellyfin' and source=='Sunucu' and key in ('jellyfin','jellyfin_backup')
                or scope=='minecraft' and source=='Sunucu' and key=='backup' or scope=='drive' and source=='Sunucu' and key=='drive'
                or scope=='disk' and key=='disk'):
                muted.add(key)
    return muted


def safe_text(value):
    text = str(value)
    text = re.sub(r'\b\d{6,}:[A-Za-z0-9_-]{20,}\b', '[gizlendi]', text)
    text = re.sub(r'(?i)(bearer\s+|(?:token|password|secret|authorization)[=:]\s*)\S+', r'\1[gizlendi]', text)
    return text[:350]


def stamp(value):
    return dt.datetime.fromtimestamp(value,TURKEY).strftime('%d.%m.%Y %H:%M:%S TSİ') if value is not None else 'Henüz kaydedilmedi'


def duration(value):
    seconds=max(0,int(value));minutes,seconds=divmod(seconds,60);hours,minutes=divmod(minutes,60)
    return (f'{hours} sa ' if hours else '') + f'{minutes} dk {seconds} sn'


def load(path, default=None):
    try:
        result=json.loads(Path(path).read_text(encoding='utf-8'))
        return result if isinstance(result,dict) else (default or {})
    except (OSError,ValueError):return default or {}


def atomic(path, value):
    path=Path(path);path.parent.mkdir(parents=True,exist_ok=True)
    temporary=path.with_suffix(path.suffix+'.tmp')
    temporary.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8')
    temporary.chmod(0o600);temporary.replace(path)


def update(source, checks, previous, send, now=None, throttle=21600, persist=None, muted=None):
    """Advance observations; acknowledge incidents only after confirmed delivery.

    checks: key -> (level, detail, consecutive threshold). Reminders have a
    per-check clock; failed delivery is retried on the next scheduled run.
    """
    now=time.time() if now is None else now
    state=copy.deepcopy(previous);records=state.setdefault('checks',{})
    state.update(schema=2,source=source,checked=now)
    pending=[];messages=[]
    for key,(level,detail,threshold) in checks.items():
        if level not in LEVELS:raise ValueError('Unknown alert severity')
        item=records.setdefault(key,{'level':'ok','notified':'ok','count':0})
        old=item.get('level','ok');item['count']=item.get('count',0)+1 if old==level else 1
        item.update(level=level,detail=safe_text(detail),checked=now)
        if level!='ok':
            if old=='ok':item.update(started=now,recovered_at=None)
            item.setdefault('started',now)
        else:
            item['last_ok']=now
            if old!='ok':item['recovered_at']=now
        notified=item.get('notified','ok')
        was_muted=item.get('muted',False);item['muted']=key in (muted or set())
        if item['muted']:continue
        due=level!='ok' and (was_muted or item.get('last_sent') is None or now-item['last_sent']>=throttle)
        if item['count']<threshold or (level==notified and not due):continue
        title=NAMES.get(key,key)
        if level=='ok':
            if notified=='ok':continue
            end=item.get('recovered_at') or now
            text=f'🟢 Düzeldi · {title}\nÖnceki önem: {LEVELS.get(notified,notified)}\nBaşlangıç: {stamp(item.get("started"))}\nDüzelme: {stamp(end)}\nKesinti: {duration(end-item["started"]) if item.get("started") is not None else "Önceki sürümde kaydedilmedi"}\nSonuç: {safe_text(detail)}'
        else:
            marker='🟠' if level=='warning' else '🔴'
            kind='Hatırlatma' if level==notified else 'Yeni sorun' if notified=='ok' else 'Önem değişti'
            text=f'{marker} {kind} · {title}\nÖnem: {LEVELS[level]}\nBaşlangıç: {stamp(item.get("started"))}\nGeçen süre: {duration(now-item["started"])}\nArt arda kontrol: {item["count"]}\nSon sağlıklı kontrol: {stamp(item.get("last_ok"))}\nBulgu: {safe_text(detail)}'
        messages.append(text);pending.append((key,level))
    # A bounded independent message for each incident prevents truncating other
    # checks; successful deliveries survive a later failure in the same batch.
    for (key,level),text in zip(pending,messages):
        try:delivered=send(f'{source}\n{stamp(now)}\n\n{text}\n\nhttps://dashboard.ardakaratas.com.tr/')
        except Exception as error:
            print('Bildirim gönderilemedi: '+type(error).__name__,flush=True);delivered=False
        if delivered:
            records[key].update(notified=level,last_sent=now)
        if persist:persist(state)
    return state


def publish(source, checks, state_path, send, now=None, throttle=21600):
    now=time.time() if now is None else now
    state=update(source,checks,load(state_path),send,now,throttle,
                 persist=lambda value:atomic(state_path,value),muted=muted_checks(source,checks,now))
    atomic(state_path,state)
    return state


def status_text(paths, metrics='', now=None):
    now=time.time() if now is None else now
    lines=['🖥 Sunucu durumu',stamp(now)]
    for item in maintenance_windows(now):
        if isinstance(item,dict) and isinstance(item.get('expires'),(int,float)) and item['expires']>now:
            lines.append(f'Bakım: {safe_text(item.get("scope"))} · {stamp(item["expires"])} tarihine kadar bildirimler sessiz')
    if metrics:lines.extend(['',metrics])
    for label,path in paths:
        data=load(path);checked=data.get('checked')
        lines.extend(['',label])
        if not checked:
            lines.append('⚪ Henüz kontrol kaydı yok');continue
        stale=now-checked>900
        lines.append(('⚠ Eski kayıt · ' if stale else 'Son kontrol: ')+stamp(checked))
        for key,item in data.get('checks',{}).items():
            level=item.get('level','unknown')
            mark='✅' if level=='ok' and not stale else '⚪' if level=='ok' else '🟠' if level=='warning' else '🔴'
            lines.append(f'{mark} {NAMES.get(key,key)}: {safe_text(item.get("detail","bilgi yok"))}')
            if level!='ok' and item.get('started') is not None:
                lines.append(f'   İlk tespit: {stamp(item["started"])} · Süre: {duration(now-item["started"])}')
    lines.extend(['','Kontroller zamanlanmış ölçümlerdir; /durum servisleri yeniden başlatmaz.',
                  'https://dashboard.ardakaratas.com.tr/'])
    return '\n'.join(lines)[:3900]
