"""Install the narrow JellyPanel adapter; run as root from the staged source tree."""
from pathlib import Path
import os
import secrets
import shutil
import subprocess
import time

stage = Path(__file__).resolve().parents[2]
stamp = time.strftime('%Y%m%d-%H%M%S')
backup = Path('/opt/backups/video-members-' + stamp)
backup.mkdir(mode=0o700)
targets = ['/opt/jellyfin/dashboard.py', '/opt/jellyfin/ui/dashboard.html',
           '/opt/video-downloader/app.py', '/opt/video-downloader/static/index.html',
           '/opt/video-downloader/static/app.js', '/opt/video-downloader/static/style.css',
           '/etc/video-downloader.env']
for name in targets:
    dest = backup / name.lstrip('/')
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(name, dest)

p = Path('/opt/jellyfin/dashboard.py')
s = p.read_text()
if 'import video_members' not in s:
    s = s.replace('import panel_insights as insights', 'import panel_insights as insights\nimport video_members')
    marker = '        path = self.path.split("?", 1)[0].rstrip("/")\n'
    assert s.count(marker) == 2
    s = s.replace(marker, marker + '''
        if path == '/dashboard/video-members' or path.startswith('/dashboard/video-members/'):
            if not check_login(self.headers):
                if path == '/dashboard/video-members':
                    self.send_body(302, b'', 'text/plain', [('Location', '/dashboard/login')])
                else:
                    self.send_body(401, b'{"error":"unauthorized"}', 'application/json')
                return
            video_members.get(self, path)
            return
''', 1)
    marker = "        if path=='/dashboard/api/history-undo':"
    assert marker in s
    s = s.replace(marker, '''        if path == '/dashboard/api/video-members':
            video_members.post(self, body)
            return

''' + marker, 1)
    compile(s, str(p), 'exec')
    p.write_text(s)

p = Path('/opt/jellyfin/ui/dashboard.html')
s = p.read_text()
if 'href="/dashboard/video-members"' not in s:
    marker = '<a href="/vpn/"'
    assert marker in s
    s = s.replace(marker, '<a href="/dashboard/video-members" class="sidebar-link">Video üyeliklerini yönet <svg><use href="#i-arrow"/></svg></a>' + marker, 1)
    marker = '<div class="mobile-more-links">'
    assert marker in s
    s = s.replace(marker, marker + '<a class="nav-item" href="/dashboard/video-members"><svg><use href="#i-film"/></svg><span>Video üyelikleri</span></a>', 1)
    p.write_text(s)

keyfile = Path('/etc/video-downloader-members.key')
if not keyfile.exists():
    fd = os.open(str(keyfile), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w') as out:
        out.write(secrets.token_urlsafe(48))
env = Path('/etc/video-downloader.env')
lines = [line for line in env.read_text().splitlines() if not line.startswith('MEMBERS_ADMIN_KEY=')]
env.write_text('\n'.join(lines) + '\nMEMBERS_ADMIN_KEY=' + keyfile.read_text().strip() + '\n')
env.chmod(0o600)

for name in ('app.py', 'accounts.py', 'static/index.html', 'static/app.js', 'static/style.css'):
    dest = Path('/opt/video-downloader') / name
    shutil.copyfile(stage / name, dest)
    dest.chmod(0o644)
for name in ('video_members.py',):
    dest = Path('/opt/jellyfin') / name
    shutil.copyfile(stage / 'deploy/dashboard' / name, dest)
    dest.chmod(0o644)
for name in ('video-members.html', 'video-members.css', 'video-members.js'):
    dest = Path('/opt/jellyfin/ui') / name
    shutil.copyfile(stage / 'deploy/dashboard' / name, dest)
    dest.chmod(0o644)
print('Backup:', backup)
print('Files installed; restart video-downloader and dashboard after checks.')
