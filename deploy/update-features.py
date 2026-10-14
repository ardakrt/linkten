"""Scoped, backed-up update. Run as root with the extracted release directory."""
import grp
import os
from pathlib import Path
import pwd
import shutil
import sqlite3
import subprocess
import sys
from datetime import datetime

stage=Path(sys.argv[1]).resolve()
root=Path('/opt/video-downloader')
backup=Path('/opt/backups')/('akis-features-'+datetime.now().strftime('%Y%m%d-%H%M%S'))
backup.mkdir(mode=0o700)
targets=['app.py','accounts.py','media.py','traffic_meter.py','static']
external=['/etc/nginx/conf.d/video-domain.conf','/opt/jellyfin/video_members.py',
          '/opt/jellyfin/ui/video-members.html','/opt/jellyfin/ui/video-members.js','/opt/jellyfin/ui/video-members.css',
          '/etc/systemd/system/akis-traffic.service','/etc/systemd/system/akis-traffic.timer','/etc/logrotate.d/akis-traffic']
for name in targets:
    source=root/name
    if source.is_dir():shutil.copytree(source,backup/name)
    elif source.exists():shutil.copy2(source,backup/name)
for name in external:
    source=Path(name)
    if source.exists():
        dest=backup/'host'/source.relative_to('/');dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(source,dest)
with sqlite3.connect('file:/var/lib/video-downloader/members.sqlite3?mode=ro',uri=True) as src:
    with sqlite3.connect(str(backup/'members.sqlite3')) as dst:src.backup(dst)
print('Backup:',backup,flush=True)

def install(source,dest):
    dest=Path(dest);shutil.copyfile(stage/source,dest);os.chown(dest,0,0);os.chmod(dest,0o644)
    subprocess.run(['restorecon',str(dest)],check=True)

for name in targets:
    source=stage/name
    if source.is_dir():
        for file in source.iterdir():install(str(file.relative_to(stage)),root/name/file.name)
    else:install(name,root/name)
for name in ['video_members.py','video-members.html','video-members.js','video-members.css']:
    install('deploy/dashboard/'+name,('/opt/jellyfin/' if name.endswith('.py') else '/opt/jellyfin/ui/')+name)
for name in ['akis-traffic.service','akis-traffic.timer']:install('deploy/'+name,'/etc/systemd/system/'+name)
install('deploy/akis-logrotate','/etc/logrotate.d/akis-traffic')
log=Path('/var/log/nginx/akis-downloads.bytes')
if not log.exists():log.touch(mode=0o640)
os.chown(log,pwd.getpwnam('nginx').pw_uid,grp.getgrnam('videodl').gr_gid);os.chmod(log,0o640)
install('deploy/video-domain.conf','/etc/nginx/conf.d/video-domain.conf')
try:subprocess.run(['nginx','-t'],check=True)
except subprocess.CalledProcessError:
    shutil.copy2(backup/'host/etc/nginx/conf.d/video-domain.conf','/etc/nginx/conf.d/video-domain.conf')
    raise
subprocess.run(['systemctl','daemon-reload'],check=True)
subprocess.run(['systemctl','restart','video-downloader.service','dashboard.service'],check=True)
subprocess.run(['systemctl','reload','nginx.service'],check=True)
subprocess.run(['systemctl','enable','--now','akis-traffic.timer'],check=True)
print('Scoped update installed.',flush=True)
