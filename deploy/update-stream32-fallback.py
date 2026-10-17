"""Guarded follow-up for sources that cannot be muxed from pipes."""
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import time

target=Path('/opt/video-downloader/app.py')
assert hashlib.sha256(target.read_bytes()).hexdigest()=='b3664fb447029031df1fd726c88098738deacd77722371d9e5cad83eb820dec8'
with sqlite3.connect('/var/lib/video-downloader/jobs.sqlite3') as db:
    assert not any(json.loads(row[0]).get('status') in ('queued','inspecting','downloading','cancelling')
                   or json.loads(row[0]).get('_action')=='preview' for row in db.execute('SELECT body FROM snapshots')),'Active job'
source=Path('/home/opc/akis-stream32/app.py')
subprocess.run(['/opt/video-downloader/runtime-security/bin/python','-m','py_compile',str(source)],check=True)
backup=Path('/opt/backups/akis-stream32-fallback-'+time.strftime('%Y%m%d-%H%M%S'))
backup.mkdir(mode=0o700);shutil.copy2(target,backup/'app.py')
subprocess.run(['install','-m','644',str(source),str(target)],check=True)
subprocess.run(['restorecon','-F',str(target)],check=True)
subprocess.run(['systemctl','restart','video-downloader'],check=True)
print('Buffered compatibility fallback installed; backup: '+str(backup))
