"""Run from the staged source tree as root. No Minecraft/Jellyfin service changes."""
import hashlib
import json
import os
from pathlib import Path
import pwd
import shutil
import sqlite3
import subprocess
import sys
import time

SOURCE=Path(__file__).resolve().parents[1]
BACKUP=Path('/opt/backups/akis-security-20261015')
APP=Path('/opt/video-downloader')
WEB=Path('/opt/jellypanel-web')
RUNTIME=APP/'runtime-security'

def run(*args,**kwargs):return subprocess.run(args,check=True,**kwargs)

def backup(path):
    target=BACKUP/str(path).lstrip('/')
    target.parent.mkdir(parents=True,exist_ok=True)
    if path.exists() and not target.exists():shutil.copy2(path,target)

def write(path,body,mode=0o644):
    backup(path);path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(body);path.chmod(mode)

def copy(source,target):
    backup(target);target.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(source,target)
    target.chmod(0o644);os.chown(target,0,0)
    run('/usr/sbin/restorecon','-F',str(target))

def prepare():
    if not RUNTIME.exists():run('/usr/bin/python3.11','-m','venv',str(RUNTIME))
    run(str(RUNTIME/'bin/pip'),'install','-q','-r',str(SOURCE/'requirements.txt'))
    run(str(RUNTIME/'bin/pip'),'check')
    run(str(RUNTIME/'bin/python'),'-m','compileall','-q',str(SOURCE))
    # Test code with fresh temporary databases and without any production environment file.
    run(str(RUNTIME/'bin/python'),'-m','unittest','discover','-s','tests','-p','test_security.py','-q',cwd=SOURCE)

def deploy():
    write(Path('/etc/tmpfiles.d/akis-security-backup.conf'),'d /opt/backups/akis-security-20261015 0700 root root 7d -\n')
    # Existing work is persisted. Brief restart resumes it using the authorization checks.
    for name in ('app.py','accounts.py','job_state.py','extractor_worker.py','network_guard.py','requirements.txt'):
        copy(SOURCE/name,APP/name)
    for name in ('index.html','app.js','sw.js'):
        copy(SOURCE/'static'/name,APP/'static'/name)
    write(Path('/etc/systemd/system/video-downloader.service.d/security.conf'),
          '[Unit]\nRequires=akis-egress.service\nAfter=akis-egress.service\n[Service]\nExecStart=\nExecStart='+str(RUNTIME/'bin/gunicorn')+' --bind 127.0.0.1:8188 --workers 1 --threads 4 --timeout 120 --access-logfile /dev/null app:app\n')
    # Nginx preserves the internal file route; all dashboard response paths get headers.
    copy(SOURCE/'deploy/video-domain.conf',Path('/etc/nginx/conf.d/video-domain.conf'))
    path=Path('/etc/nginx/conf.d/dashboard-https.conf')
    body=path.read_text()
    additions='''    add_header Strict-Transport-Security "max-age=31536000" always;
    add_header X-Frame-Options DENY always;
    add_header Content-Security-Policy "frame-ancestors 'none'; object-src 'none'; base-uri 'self'" always;
    add_header Permissions-Policy "camera=(), microphone=(), geolocation=()" always;
'''
    body=body.replace('    ssl_protocols TLSv1.2 TLSv1.3;','    ssl_protocols TLSv1.2 TLSv1.3;\n    server_tokens off;')
    body=body.replace('    add_header Referrer-Policy same-origin always;','    add_header Referrer-Policy same-origin always;\n'+additions)
    body=body.replace('        add_header Cache-Control "no-store" always;', '        add_header Cache-Control "no-store" always;\n        add_header X-Content-Type-Options nosniff always;\n        add_header Referrer-Policy same-origin always;\n'+additions)
    write(path,body)
    run('/usr/sbin/nginx','-t')

    # Network restrictions apply only to the downloader UID, not to other services.
    uid=pwd.getpwnam('videodl').pw_uid
    rules=f'''table inet akis_egress {{
 chain output {{
  type filter hook output priority 0; policy accept;
  meta skuid {uid} ct state new ip daddr 127.0.0.1 tcp dport 40000 accept
  meta skuid {uid} ct state new ip daddr 169.254.169.254 udp dport 53 accept
  meta skuid {uid} ct state new ip daddr 169.254.169.254 tcp dport 53 accept
  meta skuid {uid} ct state new ip daddr {{ 0.0.0.0/8, 10.0.0.0/8, 100.64.0.0/10, 127.0.0.0/8, 169.254.0.0/16, 172.16.0.0/12, 192.0.0.0/24, 192.168.0.0/16, 198.18.0.0/15, 224.0.0.0/4, 240.0.0.0/4 }} reject
  meta skuid {uid} ct state new ip6 daddr {{ ::/128, ::1/128, fc00::/7, fe80::/10, ff00::/8 }} reject
 }}
}}
'''
    write(Path('/etc/akis-egress.nft'),rules)
    run('/usr/sbin/nft','-c','-f','/etc/akis-egress.nft')
    write(Path('/etc/systemd/system/akis-egress.service'),'''[Unit]
Description=Private-network egress protection for Akis downloader only
After=firewalld.service
Before=video-downloader.service
[Service]
Type=oneshot
ExecStart=/usr/sbin/nft -f /etc/akis-egress.nft
RemainAfterExit=yes
[Install]
WantedBy=multi-user.target
''')

    # HTTP service gets no root privileges and cannot modify code or server data.
    if subprocess.run(['/usr/bin/getent','passwd','jellypanel-web'],capture_output=True).returncode:
        run('/usr/sbin/useradd','--system','--no-create-home','--shell','/sbin/nologin','jellypanel-web')
    WEB.mkdir(mode=0o755,exist_ok=True)
    for name in ('dashboard_rpc.py','dashboard_admin.py','dashboard_gateway.py'):
        copy(SOURCE/'deploy/dashboard'/name,WEB/name)
    original=Path('/opt/jellyfin/dashboard.py').read_text()
    original=original.replace('import video_members','import video_members\nfrom dashboard_rpc import call')
    original=original.replace('subprocess.run(["systemctl", "start", "--no-block", "xtream-sync.service"], check=True, timeout=5)',"call('unit.start','xtream-sync.service')")
    original=original.replace("subprocess.run(['systemctl', 'start', '--no-block', 'jellyfin-backup.service'], check=True, timeout=5)","call('unit.start','jellyfin-backup.service')")
    start=original.index('            cache_dir = Path("/var/cache/nginx/jellyfin_images")')
    end=original.index('            res = json.dumps(',start)
    original=original[:start]+"            call('cache.clear')\n"+original[end:]
    write(WEB/'gateway_core.py',original)
    run('/usr/bin/setfacl','-R','-m','u:jellypanel-web:rX','/opt/jellyfin/ui')
    copy(SOURCE/'deploy/dashboard/jellypanel-admin.service',Path('/etc/systemd/system/jellypanel-admin.service'))
    copy(SOURCE/'deploy/dashboard/dashboard-security.conf',Path('/etc/systemd/system/dashboard.service.d/security.conf'))
    run('/usr/bin/python3','-m','compileall','-q',str(WEB))
    run('/usr/bin/systemctl','daemon-reload')
    run('/usr/bin/systemctl','enable','--now','akis-egress.service','jellypanel-admin.service')
    run('/usr/bin/systemctl','restart','video-downloader.service','dashboard.service')
    run('/usr/bin/systemctl','reload','nginx.service')
    time.sleep(2)
    run('/usr/bin/systemctl','is-active','video-downloader.service','dashboard.service','jellypanel-admin.service')


def rollback():
    # Restore code/config only: never roll back live membership/session databases.
    for root in ('opt/video-downloader','etc/nginx/conf.d'):
        directory=BACKUP/root
        if directory.exists():
            for file in directory.rglob('*'):
                if file.is_file():shutil.copy2(file,Path('/')/file.relative_to(BACKUP))
    for file in ('/etc/systemd/system/video-downloader.service.d/security.conf','/etc/systemd/system/dashboard.service.d/security.conf'):
        path=Path(file)
        if (BACKUP/file.lstrip('/')).exists():shutil.copy2(BACKUP/file.lstrip('/'),path)
        else:path.unlink(missing_ok=True)
    # New optional session columns remain in place. Keep the old INSERT compatible
    # without deleting any current user/session data or reversing schema migrations.
    accounts_file=APP/'accounts.py'
    body=accounts_file.read_text().replace('INSERT INTO browser_sessions VALUES (?,?,?,?,?)',
        'INSERT INTO browser_sessions(token_hash,member_id,remember,expires,created) VALUES (?,?,?,?,?)')
    accounts_file.write_text(body)
    run('/usr/bin/systemctl','daemon-reload')
    run('/usr/bin/systemctl','restart','video-downloader.service','dashboard.service')
    run('/usr/sbin/nginx','-t');run('/usr/bin/systemctl','reload','nginx.service')
    subprocess.run(['/usr/bin/systemctl','disable','--now','jellypanel-admin.service','akis-egress.service'])
    subprocess.run(['/usr/sbin/nft','delete','table','inet','akis_egress'])


if __name__=='__main__':
    if sys.argv[1]=='prepare':prepare()
    elif sys.argv[1]=='rollback':rollback()
    elif sys.argv[1]=='apply':
        # Validate and back up before replacing anything.
        if hashlib.sha256((APP/'app.py').read_bytes()).hexdigest()!='f591599e4a9c6b376ac2f47755451f08976346d3b5374d0dd84a2f47be6a84bf':raise RuntimeError('Production changed')
        BACKUP.mkdir(mode=0o700,parents=True,exist_ok=True)
        for file in ('members.sqlite3','jobs.sqlite3'):
            with sqlite3.connect('/var/lib/video-downloader/'+file) as src,sqlite3.connect(str(BACKUP/file)) as dst:src.backup(dst)
            (BACKUP/file).chmod(0o600)
        deploy()
