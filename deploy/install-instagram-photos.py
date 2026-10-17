"""Small guarded deployment: app.py plus opt-in iPhone media helper."""
import hashlib,json,py_compile,shutil,sqlite3,subprocess,time,urllib.request
from pathlib import Path

root=Path('/opt/video-downloader');stage=Path('/home/opc/akis-instagram-photos')
expected=json.loads((stage/'baseline.json').read_text())
assert hashlib.sha256((root/'app.py').read_bytes()).hexdigest()==expected['app.py'], 'Live app changed'
assert not (root/'instagram_photos.py').exists(), 'Unexpected existing iPhone helper'
with sqlite3.connect('file:/var/lib/video-downloader/jobs.sqlite3?mode=ro',uri=True) as db:
    jobs=[json.loads(r[0]) for r in db.execute('SELECT body FROM snapshots')]
assert not any(j['status'] in ('queued','inspecting','downloading','cancelling') or j.get('_action') for j in jobs), 'Active work: no deployment performed'
for name in ('app.py','instagram_photos.py'):py_compile.compile(str(stage/name),doraise=True)
backup=stage/'backup';backup.mkdir(mode=0o700)
shutil.copy2(root/'app.py',backup/'app.py')
try:
    for name in ('instagram_photos.py','app.py'):
        target=root/name;temporary=root/(name+'.iphone-new')
        temporary.write_bytes((stage/name).read_bytes());temporary.chmod(0o644);temporary.replace(target)
        subprocess.run(['restorecon','-F',str(target)],check=True)
    subprocess.run(['systemctl','restart','video-downloader'],check=True)
    for attempt in range(40):
        try:
            with urllib.request.urlopen('http://127.0.0.1:8188/indir/api/session',timeout=2) as response:
                assert response.status==200
            with urllib.request.urlopen('https://video.ardakaratas.com.tr/indir/api/session',timeout=5) as response:
                assert response.status==200
            break
        except Exception:
            if attempt==39:raise
            time.sleep(.5)
except Exception:
    shutil.copy2(backup/'app.py',root/'app.py')
    (root/'instagram_photos.py').unlink(missing_ok=True)
    subprocess.run(['systemctl','restart','video-downloader'],check=True)
    raise
print('PASS: opt-in iPhone preparation deployed; backend and public HTTPS return 200. Backup:',backup)
