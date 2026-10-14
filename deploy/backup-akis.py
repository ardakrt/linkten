import sqlite3
from pathlib import Path
from datetime import datetime
root=Path('/opt/backups')/('akis-history-'+datetime.now().strftime('%Y%m%d-%H%M%S'))
root.mkdir(mode=0o700)
import shutil
for name in ['app.py','accounts.py','static']:
    source=Path('/opt/video-downloader')/name
    if source.is_dir():shutil.copytree(source,root/name)
    else:shutil.copy2(source,root/name)
with sqlite3.connect('file:/var/lib/video-downloader/members.sqlite3?mode=ro',uri=True) as src:
    with sqlite3.connect(str(root/'members.sqlite3')) as dst:src.backup(dst)
print(root)
