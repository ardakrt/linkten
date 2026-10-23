#!/usr/bin/python3
import json, pathlib, urllib.request, urllib.error, subprocess, shutil, datetime, time, base64, sys, fcntl
sys.path.insert(0,"/opt/akis-ops")
from ops_alerts import publish
STATE_DIR=pathlib.Path("/var/lib/jellypanel-monitor")
STATE_DIR.mkdir(mode=0o700,exist_ok=True)
lock=open(STATE_DIR/"lock","w")
fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
def load(p,default):
    try:return json.loads(p.read_text())
    except (OSError,ValueError):return default
def env(p):
    return {k.strip():v.strip().strip("'\"") for line in p.read_text().splitlines() if "=" in line and not line.lstrip().startswith("#") for k,v in [line.split("=",1)]}
def telegram(text):
    token=env(pathlib.Path("/etc/jellypanel/telegram-alerts.env"))["TELEGRAM_BOT_TOKEN"]
    req=urllib.request.Request("https://api.telegram.org/bot"+token+"/sendMessage",
        data=json.dumps({"chat_id":1412120896,"text":text,"disable_web_page_preview":True}).encode(),
        headers={"Content-Type":"application/json"})
    try:
        with urllib.request.urlopen(req,timeout=15) as r:
            result=json.load(r)
        if not result.get("ok"):raise RuntimeError("Telegram delivery not accepted")
        return True
    except urllib.error.HTTPError as exc:
        raise RuntimeError("Telegram delivery HTTP "+str(exc.code)) from None
def unit(name):
    r=subprocess.run(["systemctl","show",name,"-p","ActiveState","-p","Result"],capture_output=True,text=True,timeout=5)
    return dict(l.split("=",1) for l in r.stdout.splitlines() if "=" in l)
now=time.time()
state=load(STATE_DIR/"state.json",{"checks":{}})
checks={}
jellyfin=unit("jellyfin.service")
jf_bad=jellyfin.get("ActiveState")!="active"
if not jf_bad:
    try:
        with urllib.request.urlopen("http://127.0.0.1:8097/System/Info/Public",timeout=5) as r:
            jf_bad=r.status!=200
    except OSError:jf_bad=True
checks["jellyfin"]=("error" if jf_bad else "ok",f"Servis: {jellyfin.get('ActiveState','bilinmiyor')} · yerel HTTP: {'yanıt alınamadı' if jf_bad else '200'}",3)
transcode_dir = pathlib.Path("/opt/jellyfin/cache/transcodes")
if transcode_dir.exists():
    try:
        t_files = [f for f in transcode_dir.iterdir() if f.is_file()]
        t_size = sum(f.stat().st_size for f in t_files) / 1024**3
        cur_free = shutil.disk_usage("/").free / 1024**3
        if (t_size > 5.0) or (cur_free < 8.0 and t_size > 0.5):
            cleaned_count = 0
            for f in t_files:
                try:
                    file_age = now - f.stat().st_mtime
                    if file_age > 600 or cur_free < 4.0:
                        f.unlink(missing_ok=True)
                        cleaned_count += 1
                except OSError:
                    pass
            if cleaned_count:
                print(f"Jellyfin transcode acil temizlendi: {cleaned_count} dosya")
    except OSError:
        pass

free=shutil.disk_usage("/").free/1024**3
checks["disk"]=("critical" if free<3 else "warning" if free<6 else "ok",f"Diskte kalan boş alan: {free:.1f} GB.",1)
backup=unit("minecraft-backup.service")
manifest=load(pathlib.Path("/opt/backups/minecraft/latest.json"),{})
try:
    stamp=datetime.datetime.fromisoformat(manifest["completed_utc"]).timestamp()
except (KeyError,ValueError):stamp=0
verified=manifest.get("archive_readable") and manifest.get("drive_checksum_verified")
running=backup.get("ActiveState") in ("active","activating")
backup_bad=backup.get("Result") not in ("success",None) or (not running and (not verified or now-stamp>30*3600))
checks["backup"]=("error" if backup_bad else "ok",f"Servis sonucu: {backup.get('Result','bilinmiyor')} · doğrulama: {'başarılı' if verified else 'eksik'} · son doğrulanmış kayıt: {datetime.datetime.fromtimestamp(stamp,datetime.timezone.utc).astimezone(datetime.timezone(datetime.timedelta(hours=3))).strftime('%d.%m %H:%M TSİ') if stamp else 'yok'}",1)
jf_backup=unit("jellyfin-backup.service")
jf_manifest=load(pathlib.Path("/opt/backups/jellyfin/latest.json"),{})
try:
    jf_stamp=datetime.datetime.fromisoformat(jf_manifest["completed_utc"]).timestamp()
except (KeyError,ValueError):jf_stamp=0
jf_verified=jf_manifest.get("repository_checked") and jf_manifest.get("sqlite_consistent") and jf_manifest.get("sample_restore_verified")
jf_running=jf_backup.get("ActiveState") in ("active","activating")
jf_backup_bad=jf_backup.get("Result") not in ("success",None) or (not jf_running and (not jf_verified or now-jf_stamp>30*3600))
checks["jellyfin_backup"]=("error" if jf_backup_bad else "ok",f"Servis sonucu: {jf_backup.get('Result','bilinmiyor')} · doğrulama: {'başarılı' if jf_verified else 'eksik'} · son doğrulanmış kayıt: {datetime.datetime.fromtimestamp(jf_stamp,datetime.timezone.utc).astimezone(datetime.timezone(datetime.timedelta(hours=3))).strftime('%d.%m %H:%M TSİ') if jf_stamp else 'yok'}",1)
# Use the lightweight queue endpoint: vfs/stats traverses the large metadata
# cache and can block even while the mount and Google Drive are healthy.
drive_diag={}
try:
    e=env(pathlib.Path("/root/.config/rclone/mount-rc.env"))
    auth=base64.b64encode((e["RCLONE_RC_USER"]+":"+e["RCLONE_RC_PASS"]).encode()).decode()
    def drive_rc(endpoint):
        started=time.monotonic()
        req=urllib.request.Request("http://127.0.0.1:5572/"+endpoint,data=b"{}",headers={"Content-Type":"application/json","Authorization":"Basic "+auth})
        with urllib.request.urlopen(req,timeout=5) as response:result=json.load(response)
        drive_diag[endpoint+"_seconds"]=round(time.monotonic()-started,3)
        return result
    drive_rc("core/pid")
    queue=drive_rc("vfs/queue")["queue"]
    if not isinstance(queue,list):raise ValueError("invalid queue")
    mounted=any(" /mnt/jellyfin-metadata " in line and " - fuse.rclone " in line for line in pathlib.Path("/proc/self/mountinfo").read_text().splitlines())
    if not mounted:raise RuntimeError("mount missing")
    previous=state.get("drive_queue_items",{})
    current={str(item["id"]):previous.get(str(item["id"]),now) for item in queue}
    state["drive_queue_items"]=current
    state.pop("drive_queue_since",None)
    stuck=any(now-stamp>1800 for stamp in current.values())
    retries=any(item.get("tries",0)>=3 for item in queue)
    started=time.monotonic()
    result=subprocess.run(["/usr/local/bin/rclone","lsf","gdrive:JellyfinTMDB/metadata",
        "--config","/root/.config/rclone/rclone.conf","--max-depth","1","--dirs-only",
        "--tpslimit","2","--retries","1","--low-level-retries","1",
        "--contimeout","8s","--timeout","12s"],capture_output=True,text=True,timeout=25)
    drive_diag["remote_seconds"]=round(time.monotonic()-started,3)
    drive_diag["remote_exit"]=result.returncode
    drive_diag["queued"]=len(queue)
    if result.returncode:
        drive_diag["failure"]="remote_listing_failed"
        checks["drive"]=("error","Google Drive metadata dizinine doğrudan erişilemiyor.",3)
    elif retries:
        checks["drive"]=("error","Drive metadata yüklemeleri tekrar tekrar başarısız oluyor.",3)
    elif stuck:
        checks["drive"]=("warning","Aynı Drive metadata dosyası 30 dakikadan uzun süredir yükleme kuyruğunda.",3)
    else:
        checks["drive"]=("ok","Drive metadata bağlantısı sağlıklı.",3)
except (OSError,KeyError,ValueError,RuntimeError,subprocess.TimeoutExpired) as exc:
    drive_diag["failure"]=type(exc).__name__
    checks["drive"]=("error","Drive metadata bağlantı kontrolü başarısız; servis veya erişim kontrol edilmeli.",3)
level,detail,threshold=checks['drive']
checks['drive']=(level, detail+f" Kuyruk: {drive_diag.get('queued','bilinmiyor')} · uzak kontrol: {drive_diag.get('remote_seconds','bilinmiyor')} sn · sonuç: {drive_diag.get('failure','başarılı')}",threshold)
state["drive_diagnostics"]=drive_diag
print(json.dumps({"drive_diagnostics":drive_diag}))
# Preserve collection, Drive diagnostics and disk protection above verbatim.
# Incident delivery uses its own state; existing diagnostic state is retained.
publish('Sunucu',checks,STATE_DIR/'alerts-v2.json',telegram,now=now)
state['checked_utc']=datetime.datetime.now(datetime.timezone.utc).isoformat()
tmp=STATE_DIR/'state.tmp'
tmp.write_text(json.dumps(state))
tmp.replace(STATE_DIR/'state.json')
print(json.dumps({"checks":{k:v[0] for k,v in checks.items()},"free_gb":round(free,1)}))
