"""Guarded app-only deployment with rollback and HTTP health checks."""
import hashlib,json,py_compile,shutil,sqlite3,subprocess,time,urllib.request
from pathlib import Path
root=Path('/opt/video-downloader');stage=Path('/home/opc/akis-photo-transport')
assert hashlib.sha256((root/'app.py').read_bytes()).hexdigest()=='7d36bc781ebf64476d85b00adfea799c5b981c6de3471806f9b57ee6616dffc7','Live app changed'
with sqlite3.connect('file:/var/lib/video-downloader/jobs.sqlite3?mode=ro',uri=True) as db:
    jobs=[json.loads(r[0]) for r in db.execute('SELECT body FROM snapshots')]
assert not any(j['status'] in ('queued','inspecting','downloading','cancelling') or j.get('_action') for j in jobs),'Active work: no deployment'
py_compile.compile(str(stage/'app.py'),doraise=True)
backup=stage/'backup';backup.mkdir(mode=0o700)
shutil.copy2(root/'app.py',backup/'app.py')
try:
    temporary=root/'app.py.photo-transport-new'
    temporary.write_bytes((stage/'app.py').read_bytes());temporary.chmod(0o644);temporary.replace(root/'app.py')
    subprocess.run(['restorecon','-F',str(root/'app.py')],check=True)
    subprocess.run(['systemctl','restart','video-downloader'],check=True)
    for attempt in range(40):
        try:
            for base in ('http://127.0.0.1:8188','https://video.ardakaratas.com.tr'):
                with urllib.request.urlopen(base+'/indir/api/session',timeout=5) as response:assert response.status==200
            break
        except Exception:
            if attempt==39:raise
            time.sleep(.5)
except Exception:
    shutil.copy2(backup/'app.py',root/'app.py')
    subprocess.run(['systemctl','restart','video-downloader'],check=True)
    raise
print('PASS: app-only photo transport deployed; local/public HTTP 200; rollback backup:',backup)
