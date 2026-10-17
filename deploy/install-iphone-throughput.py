"""Deploy only AKIS code and its own low-priority CPU budget, with rollback."""
import hashlib,json,py_compile,shutil,sqlite3,subprocess,time,urllib.request
from pathlib import Path
root=Path('/opt/video-downloader');stage=Path('/home/opc/akis-iphone-throughput')
names=('app.py','ios_media.py')
expected=json.loads((stage/'baseline.json').read_text())
for name in names:
    assert hashlib.sha256((root/name).read_bytes()).hexdigest()==expected[name],'Live file changed: '+name
    py_compile.compile(str(stage/name),doraise=True)
unit=Path('/etc/systemd/system/video-downloader.service.d/zz-iphone-throughput.conf')
assert not unit.exists(),'Unexpected existing drop-in'
with sqlite3.connect('file:/var/lib/video-downloader/jobs.sqlite3?mode=ro',uri=True) as db:
    jobs=[json.loads(r[0]) for r in db.execute('SELECT body FROM snapshots')]
assert not any(j['status'] in ('queued','inspecting','downloading','cancelling') or j.get('_action') for j in jobs),'Active work: no deployment performed'
backup=stage/'backup';backup.mkdir(mode=0o700)
for name in names:shutil.copy2(root/name,backup/name)
try:
    for name in names:
        target=root/name;temporary=root/(name+'.throughput-new')
        temporary.write_bytes((stage/name).read_bytes());temporary.chmod(0o644);temporary.replace(target)
        subprocess.run(['restorecon','-F',str(target)],check=True)
    # On this cgroup-v1 host CPUShares defaults to 1024. 128 yields CPU to
    # competing services; the extra core is available when the host is idle.
    unit.write_text('[Service]\nCPUQuota=200%\nCPUShares=128\nNice=15\n')
    subprocess.run(['systemctl','daemon-reload'],check=True)
    subprocess.run(['systemctl','restart','video-downloader'],check=True)
    quota=subprocess.check_output(['systemctl','show','video-downloader','-p','CPUQuotaPerSecUSec','--value'],text=True).strip()
    assert quota=='2s','CPU quota override not effective: '+quota
    for attempt in range(40):
        try:
            for url in ('http://127.0.0.1:8188/indir/api/session','https://video.ardakaratas.com.tr/indir/api/session'):
                with urllib.request.urlopen(url,timeout=5) as response:assert response.status==200
            break
        except Exception:
            if attempt==39:raise
            time.sleep(.5)
except Exception:
    for name in names:shutil.copy2(backup/name,root/name)
    unit.unlink(missing_ok=True)
    subprocess.run(['systemctl','daemon-reload'],check=True)
    subprocess.run(['systemctl','restart','video-downloader'],check=True)
    raise
print('PASS: guarded deployment; backend/public HTTPS 200; only video-downloader resource policy changed')
subprocess.run(['systemctl','show','video-downloader','-p','CPUQuotaPerSecUSec','-p','CPUShares','-p','Nice'],check=True)
