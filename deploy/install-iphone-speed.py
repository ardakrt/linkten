"""Guarded helper-only update, with rollback and public endpoint check."""
import hashlib,json,py_compile,shutil,sqlite3,subprocess,time,urllib.request
from pathlib import Path
root=Path('/opt/video-downloader');stage=Path('/home/opc/akis-iphone-speed')
expected=json.loads((stage/'baseline.json').read_text())
target=root/'ios_media.py'
assert hashlib.sha256(target.read_bytes()).hexdigest()==expected['ios_media.py'],'Live helper changed'
with sqlite3.connect('file:/var/lib/video-downloader/jobs.sqlite3?mode=ro',uri=True) as db:
    jobs=[json.loads(r[0]) for r in db.execute('SELECT body FROM snapshots')]
assert not any(j['status'] in ('queued','inspecting','downloading','cancelling') or j.get('_action') for j in jobs),'Active work: no deployment performed'
py_compile.compile(str(stage/'ios_media.py'),doraise=True)
backup=stage/'backup';backup.mkdir(mode=0o700)
shutil.copy2(target,backup/'ios_media.py')
try:
    temporary=root/'ios_media.py.speed-new'
    temporary.write_bytes((stage/'ios_media.py').read_bytes());temporary.chmod(0o644);temporary.replace(target)
    subprocess.run(['restorecon','-F',str(target)],check=True)
    subprocess.run(['systemctl','restart','video-downloader'],check=True)
    for attempt in range(40):
        try:
            for url in ('http://127.0.0.1:8188/indir/api/session','https://video.ardakaratas.com.tr/indir/api/session'):
                with urllib.request.urlopen(url,timeout=5) as response:assert response.status==200
            break
        except Exception:
            if attempt==39:raise
            time.sleep(.5)
except Exception:
    shutil.copy2(backup/'ios_media.py',target)
    subprocess.run(['restorecon','-F',str(target)],check=True)
    subprocess.run(['systemctl','restart','video-downloader'],check=True)
    raise
print('PASS: helper deployed; backend and public HTTPS 200; backup:',backup)
