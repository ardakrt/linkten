"""Restore buffered downloads, retaining current branding and membership data."""
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import time

root=Path('/opt/video-downloader')
prior=Path('/opt/backups/akis-stream32-20261015-190018')
stage=Path('/home/opc/akis-stream32')
expected=json.loads((stage/'remove-expected.json').read_text())
for name,digest in expected.items():
    assert hashlib.sha256((root/name).read_bytes()).hexdigest()==digest,'Production changed: '+name
with sqlite3.connect('/var/lib/video-downloader/jobs.sqlite3') as db:
    active=[json.loads(row[0])['id'] for row in db.execute('SELECT body FROM snapshots')
            if json.loads(row[0]).get('status') in ('queued','inspecting','downloading','cancelling')
            or json.loads(row[0]).get('_action')=='preview']
assert not active,'Active jobs: '+str(len(active))
backup=Path('/opt/backups/akis-remove-stream32-'+time.strftime('%Y%m%d-%H%M%S'));backup.mkdir(mode=0o700)
nginx=Path('/etc/nginx/conf.d/video-domain.conf')
for name in expected:
    dest=backup/name;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(root/name,dest)
shutil.copy2(nginx,backup/'video-domain.conf')
try:
    for name in expected:
        if name in ('static/index.html','static/sw.js'):continue
        shutil.copy2(prior/name,root/name)
    page=root/'static/index.html'
    page.write_text(page.read_text().replace('?v=32','?v=33')
        .replace('Kaliteyi seç; dosya oluşurken indirme başlasın.','Linki yapıştır, ardından videonun kalitesini seç.')
        .replace('Kaliteyi seçince indirme otomatik başlar. Tarayıcın sorarsa indirmeye izin ver.','Bir kalite seç; video hemen hazırlanmaya başlasın.'))
    sw=root/'static/sw.js'
    sw.write_text(sw.read_text().replace('akis-shell-v32','akis-shell-v33').replace('?v=32','?v=33'))
    nginx.write_text(nginx.read_text().replace('/[a-f0-9]+/(?:file|stream) 1;','/[a-f0-9]+/file 1;'))
    subprocess.run([str(root/'runtime-security/bin/python'),'-m','py_compile',str(root/'app.py'),str(root/'media.py')],check=True)
    subprocess.run(['nginx','-t'],check=True)
    for name in expected:subprocess.run(['restorecon','-F',str(root/name)],check=True)
    subprocess.run(['systemctl','reload','nginx'],check=True)
    subprocess.run(['systemctl','restart','video-downloader'],check=True)
except BaseException:
    for name in expected:shutil.copy2(backup/name,root/name)
    shutil.copy2(backup/'video-domain.conf',nginx)
    subprocess.run(['nginx','-t'],check=True)
    subprocess.run(['systemctl','reload','nginx'],check=True)
    subprocess.run(['systemctl','restart','video-downloader'],check=True)
    raise
worker=root/'stream_worker.py'
if worker.exists():shutil.move(str(worker),str(backup/'stream_worker.py'))
print('Buffered downloads restored. Backup: '+str(backup))
