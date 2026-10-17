"""Scoped guarded deployment; refuse to interrupt active downloads."""
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import time

root=Path('/opt/video-downloader');stage=Path('/home/opc/akis-stream32')
expected={
    'app.py':'756b775bb5798b2d0855c87d6f4c231e2b9865260741310096c2c18e8e5c7657',
    'media.py':'eac91330c79553db5c8df497eaf1811604a7f14da8afbf074db158658361c595',
    'traffic_meter.py':'fd87137b6cfa5f1610a0eae73842e0c35a10d26d340d877bf4c4a83be169eb0e',
    'static/index.html':'278a433eafa45bc0c501a44e09af2f7ea88943a27c998cca0f23eb5d2f9d7492',
    'static/sw.js':'70e4f5b1c5f9c546c8023ce7dd30f23b7ec5e669ec1729c003a52fea94086384',
    'static/enhancements.js':'017d8f8ad816bd0f273aa586030f27f029d62bd128f8e62857682c5f5e854285',
    'static/app.js':'28d8788744975fc9acc28b3bb66e85735e46989e915cd0feb5c414a4a9dc00fa',
    'static/extras.js':'81e42382acecd19cc0e96cab5ce6a393ad2fa273b4cdd128350359256d18b840'}
nginx=Path('/etc/nginx/conf.d/video-domain.conf')
assert hashlib.sha256(nginx.read_bytes()).hexdigest()=='11e023086fbf85b4258a1dfc4f93db254cada42299a6ab0cb2304833aa1a6ee7','Nginx changed'
for name,digest in expected.items():
    assert hashlib.sha256((root/name).read_bytes()).hexdigest()==digest,'Production changed: '+name
with sqlite3.connect('/var/lib/video-downloader/jobs.sqlite3') as db:
    for row in db.execute('SELECT body FROM snapshots'):
        job=json.loads(row[0])
        if job.get('status') in ('queued','inspecting','downloading','cancelling') or job.get('_action')=='preview':
            raise SystemExit('Active job: deployment postponed')
backup=Path('/opt/backups/akis-stream32-'+time.strftime('%Y%m%d-%H%M%S'));backup.mkdir(mode=0o700)
for name in expected:
    dest=backup/name;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(root/name,dest)
shutil.copy2(nginx,backup/'video-domain.conf')
files=[*expected,'stream_worker.py']
try:
    for name in files:
        subprocess.run(['install','-m','644',str(stage/name),str(root/name)],check=True)
        subprocess.run(['restorecon','-F',str(root/name)],check=True)
    subprocess.run([str(root/'runtime-security/bin/python'),'-m','py_compile',*[str(root/name) for name in ('app.py','media.py','stream_worker.py','traffic_meter.py')]],check=True)
    nginx.write_text(nginx.read_text().replace('/[a-f0-9]+/file 1;','/[a-f0-9]+/(?:file|stream) 1;'))
    subprocess.run(['nginx','-t'],check=True)
    subprocess.run(['systemctl','reload','nginx'],check=True)
    subprocess.run(['systemctl','restart','video-downloader'],check=True)
except BaseException:
    for name in expected:shutil.copy2(backup/name,root/name)
    shutil.copy2(backup/'video-domain.conf',nginx)
    subprocess.run(['nginx','-t'],check=True)
    subprocess.run(['systemctl','reload','nginx'],check=True)
    subprocess.run(['systemctl','restart','video-downloader'],check=True)
    raise
print('Installed progressive downloads. Backup: '+str(backup))
