"""Deploy preference controls without restarting media workers or changing data."""
import hashlib
import json
from pathlib import Path
import shutil
import subprocess
import time

root=Path('/opt/video-downloader');stage=Path('/home/opc/akis-preferences38')
expected=json.loads((stage/'preferences38-expected.json').read_text())
for name,digest in expected.items():
    assert hashlib.sha256((root/name).read_bytes()).hexdigest()==digest,'Production changed: '+name
backup=Path('/opt/backups/akis-preferences38-'+time.strftime('%Y%m%d-%H%M%S'));backup.mkdir(mode=0o700)
for name in expected:
    dest=backup/name;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(root/name,dest)
for name in expected:
    subprocess.run(['install','-m','644',str(stage/name),str(root/name)],check=True)
    subprocess.run(['restorecon','-F',str(root/name)],check=True)
print('Preference controls installed; backup: '+str(backup))
