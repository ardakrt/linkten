"""Guarded two-file label fix; preserve active work and roll back on failure."""
import hashlib,json,py_compile,shutil,sqlite3,subprocess,time,urllib.request
from pathlib import Path
root=Path('/opt/video-downloader');stage=Path('/home/opc/akis-shortcut-labels')
expected={'app.py':'5bcefeaf3a833f7b4be3eb806f7409e0cd7f82b241a5fbaa5b521133c4c5fbac',
          'media.py':'eac91330c79553db5c8df497eaf1811604a7f14da8afbf074db158658361c595'}
for name,digest in expected.items():
    assert hashlib.sha256((root/name).read_bytes()).hexdigest()==digest,'Live source changed: '+name
    py_compile.compile(str(stage/name),doraise=True)
with sqlite3.connect('file:/var/lib/video-downloader/jobs.sqlite3?mode=ro',uri=True) as db:
    jobs=[json.loads(r[0]) for r in db.execute('SELECT body FROM snapshots')]
assert not any(j['status'] in ('queued','inspecting','downloading','cancelling') or j.get('_action') for j in jobs),'Active work: no deployment'
backup=stage/'backup';backup.mkdir(mode=0o700)
for name in expected:shutil.copy2(root/name,backup/name)
try:
    for name in ('media.py','app.py'):
        temporary=root/(name+'.labels-new');temporary.write_bytes((stage/name).read_bytes())
        temporary.chmod(0o644);temporary.replace(root/name)
        subprocess.run(['restorecon','-F',str(root/name)],check=True)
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
    for name in expected:shutil.copy2(backup/name,root/name)
    subprocess.run(['systemctl','restart','video-downloader'],check=True)
    raise
print('PASS: quality label fix deployed; local and public HTTP 200; backup:',backup)
