"""Apply the verified small follow-up without restarting the admin dashboard."""
from pathlib import Path
from datetime import datetime
import shutil
import subprocess
import sys
stage=Path(sys.argv[1]);root=Path('/opt/video-downloader')
backup=Path('/opt/backups')/('akis-features-final-'+datetime.now().strftime('%Y%m%d-%H%M%S'))
backup.mkdir(mode=0o700)
for name in ['media.py','static/index.html','static/app.js','static/extras.js','static/sw.js']:
    dest=backup/name;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(root/name,dest)
    shutil.copyfile(stage/name,root/name)
    subprocess.run(['restorecon',str(root/name)],check=True)
subprocess.run(['systemctl','restart','video-downloader.service'],check=True)
print('Follow-up backup:',backup)
