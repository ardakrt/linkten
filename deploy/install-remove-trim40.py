"""Deploy private mini-player endpoints and UI after checking for concurrent changes."""
import hashlib,json,py_compile,shutil,sqlite3,subprocess,time,urllib.request
from pathlib import Path

root=Path('/opt/video-downloader');stage=Path('/home/opc/akis-remove-trim40')
expected=json.loads((stage/'baseline.json').read_text())
for name,digest in expected.items():
    assert hashlib.sha256((root/name).read_bytes()).hexdigest()==digest,'Live file changed: '+name
with sqlite3.connect('/var/lib/video-downloader/jobs.sqlite3') as db:
    active=[json.loads(r[0]) for r in db.execute('SELECT body FROM snapshots')]
assert not [j['id'] for j in active if j['status'] in ('queued','inspecting','downloading','cancelling') or j.get('_action') in ('preview','video-preview')],'Wait for active work'
py_compile.compile(str(stage/'app.py'),doraise=True)
backup=stage/'backup';backup.mkdir(mode=0o700)
names=['app.py','accounts.py','download_settings.py','static/trim-player.js','static/app.js','static/download-options.js','static/extras.js','static/style.css','static/index.html','static/sw.js']
for name in names:
    saved=backup/name
    if (root/name).exists():saved.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(root/name,saved)
try:
    for name in names:
        if name=='static/trim-player.js':
            (root/name).unlink(missing_ok=True);continue
        target=root/name;temporary=target.with_name(target.name+'.remove40')
        if target.exists():shutil.copy2(target,temporary)
        temporary.write_bytes((stage/Path(name).name).read_bytes());temporary.chmod(0o644);temporary.replace(target)
        subprocess.run(['restorecon','-F',str(target)],check=True)
    subprocess.run(['systemctl','restart','video-downloader'],check=True)
    for attempt in range(30):
        try:
            with urllib.request.urlopen('http://127.0.0.1:8188/indir/api/session',timeout=2) as r:assert r.status==200
            break
        except Exception:
            if attempt==29:raise
            time.sleep(.5)
except Exception:
    for name in names:
        if (backup/name).exists():shutil.copy2(backup/name,root/name)
    subprocess.run(['systemctl','restart','video-downloader'],check=True)
    raise
print('Trimming removed, backend HTTP 200. Backup:',backup)
