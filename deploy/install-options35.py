"""Publish only the options feature, preserving a code/database rollback snapshot."""
import hashlib
import json
from pathlib import Path
import py_compile
import shutil
import sqlite3
import subprocess
import sys
import time
import urllib.request

stage=Path(sys.argv[1]).resolve()
root=Path('/opt/video-downloader')
expected=json.loads((stage/'baseline.json').read_text())
for relative,digest in expected.items():
    assert hashlib.sha256((root/relative).read_bytes()).hexdigest()==digest, 'Live file changed: '+relative
with sqlite3.connect('/var/lib/video-downloader/jobs.sqlite3') as db:
    active=[json.loads(row[0]) for row in db.execute('SELECT body FROM snapshots')]
    active=[j['id'] for j in active if j['status'] in ('queued','inspecting','downloading','cancelling') or j.get('_action')=='preview']
assert not active, 'Wait for active jobs before restarting: '+str(active)
for name in ('app.py','accounts.py','download_settings.py'):
    py_compile.compile(str(stage/name),doraise=True)
backup=stage/'backup'
backup.mkdir(mode=0o700)
with sqlite3.connect('/var/lib/video-downloader/members.sqlite3') as db, sqlite3.connect(backup/'members.sqlite3') as dest:
    db.backup(dest)
names=['app.py','accounts.py','download_settings.py','static/index.html','static/app.js','static/extras.js','static/style.css','static/sw.js','static/download-options.js']
for relative in names:
    target=root/relative
    saved=backup/relative
    if target.exists():saved.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(target,saved)
try:
    for relative in names:
        target=root/relative;temporary=target.with_name(target.name+'.options35')
        if target.exists():shutil.copy2(target,temporary)
        temporary.write_bytes((stage/Path(relative).name).read_bytes())
        temporary.chmod(0o644)
        temporary.replace(target)
    subprocess.run(['systemctl','restart','video-downloader'],check=True)
    for attempt in range(30):
        try:
            with urllib.request.urlopen('http://127.0.0.1:8188/indir/api/session',timeout=2) as response:
                assert response.status==200
            break
        except Exception:
            if attempt==29:raise
            time.sleep(.5)
except Exception:
    for relative in names:
        saved=backup/relative
        if saved.exists():shutil.copy2(saved,root/relative)
    subprocess.run(['systemctl','restart','video-downloader'],check=True)
    raise
print('Published options v35; backend HTTP 200. Backup:',backup)
