from pathlib import Path
import hashlib,shutil,sqlite3,subprocess,time
root=Path('/opt/video-downloader');stage=Path('/home/opc/akis-features30-20261015')
expected={'app.py': '077b2ba452686de108e6aeda011dce66ad1fe2fd8bab3f375e6906e8361610c9', 'accounts.py': '8bbadddbc1cfe007ce9ea4ce6eba4ea214cdaa09f4912a7842f2729ccd24185b', 'static/index.html': '52d07222123d3a29f94ccc810f852b20f2ab25b39e54c335795c573a570cb10d', 'static/style.css': 'd2155a6a7f29e49c333a098764c08314c25ef53631fddf44f30ea99294dd2c8c', 'static/app.js': '8f7b590e2ab4e067490a04491bd73e1ef94e2726a2a66ffde1b69a17fa829798', 'static/extras.js': '4f94fa6a48afd6a410804b3a250c07d1b778f629544698e45843ba027721819d', 'static/sw.js': 'f6ddef7d0acdc1f4a1b6cd1b5b2ce462e9b5a795278f391b0b17beed460ba03e'}
for name,digest in expected.items():
    if hashlib.sha256((root/name).read_bytes()).hexdigest()!=digest:raise SystemExit('Production changed: '+name)
import json
with sqlite3.connect('/var/lib/video-downloader/jobs.sqlite3') as db:
    active=[json.loads(row[0])['id'] for row in db.execute('SELECT body FROM snapshots') if json.loads(row[0]).get('status') in ('queued','inspecting','downloading','cancelling') or json.loads(row[0]).get('_action')=='preview']
if active:raise SystemExit('Active video jobs: deployment postponed')
backup=Path('/opt/backups/akis-features30-'+time.strftime('%Y%m%d-%H%M%S'));backup.mkdir(mode=0o700)
for name in expected:
    dest=backup/name;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(root/name,dest)
with sqlite3.connect('/var/lib/video-downloader/members.sqlite3') as source,sqlite3.connect(str(backup/'members.sqlite3')) as dest:source.backup(dest)
(backup/'members.sqlite3').chmod(0o600)
for name in [*expected,'static/enhancements.js']:
    subprocess.run(['install','-m','644',str(stage/name),str(root/name)],check=True)
    subprocess.run(['restorecon','-F',str(root/name)],check=True)
subprocess.run([str(root/'runtime-security/bin/python'),'-m','py_compile',str(root/'accounts.py'),str(root/'app.py')],check=True)
subprocess.run(['systemctl','restart','video-downloader.service'],check=True)
print('Installed media improvements; backup: '+str(backup))
