"""Back up and update only Akis, after the current media process is idle."""
from pathlib import Path
from datetime import datetime
import re
import shutil
import subprocess
import sys
import time

stage=Path(sys.argv[1]);root=Path('/opt/video-downloader')
cgroup=Path('/sys/fs/cgroup/system.slice/video-downloader.service/cgroup.procs')
def busy():
    for pid in cgroup.read_text().split():
        try:
            proc=Path('/proc')/pid
            if proc.joinpath('comm').read_text().strip() in ('ffmpeg','ffprobe'):return True
            for descriptor in proc.joinpath('fd').iterdir():
                try:
                    if re.fullmatch(r'/var/lib/video-downloader/[a-f0-9]{32}/process\.log',str(descriptor.readlink())):return True
                except (FileNotFoundError,PermissionError):pass
        except FileNotFoundError:pass
    return False

idle=0
for _ in range(120):
    idle=0 if busy() else idle+1
    if idle>=3:break
    time.sleep(1)
else:raise SystemExit('Active preparation still running; update left staged without restarting.')

backup=Path('/opt/backups')/('akis-link-queue-'+datetime.now().strftime('%Y%m%d-%H%M%S'))
backup.mkdir(mode=0o700)
for name in ['app.py','static/index.html','static/app.js','static/extras.js','static/sw.js']:
    dest=backup/name;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(root/name,dest)
    shutil.copyfile(stage/name,root/name)
    subprocess.run(['restorecon',str(root/name)],check=True)
subprocess.run(['systemctl','restart','video-downloader.service'],check=True)
print('Queue update installed. Backup:',backup,flush=True)
