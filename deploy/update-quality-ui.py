"""Publish static quality controls without interrupting downloads."""
from pathlib import Path
from datetime import datetime
import shutil
import subprocess
import sys
stage=Path(sys.argv[1]);root=Path('/opt/video-downloader/static')
backup=Path('/opt/backups')/('akis-quality-ui-'+datetime.now().strftime('%Y%m%d-%H%M%S'))
backup.mkdir(mode=0o700)
for name in ['index.html','app.js','extras.js','style.css','sw.js']:
    shutil.copy2(root/name,backup/name)
    shutil.copyfile(stage/'static'/name,root/name)
    subprocess.run(['restorecon',str(root/name)],check=True)
print('Static UI updated. Backup:',backup)
