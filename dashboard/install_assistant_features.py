"""Hash-guarded, reversible rollout of the assistant extension and observer."""
import ast,datetime,hashlib,json,shutil,subprocess,time,urllib.request
from pathlib import Path

FILES={
 'panel_chat.py':'/opt/jellyfin/panel_chat.py','assistant_context.py':'/opt/jellyfin/assistant_context.py',
 'assistant_features.py':'/opt/jellyfin/assistant_features.py','library_catalog.py':'/opt/jellyfin/library_catalog.py',
 'gateway_core.py':'/opt/jellypanel-web/gateway_core.py',
 'ui/dashboard.html':'/opt/jellyfin/ui/dashboard.html','ui/dashboard.js':'/opt/jellyfin/ui/dashboard.js',
 'ui/dashboard.css':'/opt/jellyfin/ui/dashboard.css',
 'jellypanel-assistant.service':'/etc/systemd/system/jellypanel-assistant.service',
 'jellypanel-assistant.timer':'/etc/systemd/system/jellypanel-assistant.timer'}


def ready():
    for _ in range(40):
        try:
            with urllib.request.urlopen('http://127.0.0.1:8080/dashboard/login',timeout=2) as response:
                if response.status==200:return True
        except OSError:pass
        time.sleep(.3)
    return False


def main():
    source=Path(__file__).parent;expected=json.loads((source/'expected.json').read_text())
    for name,target in FILES.items():
        path=Path(target);actual=hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else None
        if actual!=expected[name]:raise SystemExit('Changed target: '+target)
        if name.endswith('.py'):ast.parse((source/name).read_text(encoding='utf-8-sig'))
    backup=Path('/opt/jellyfin/maintenance-backups')/('assistant-suite-'+datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ'))
    backup.mkdir(mode=0o700)
    for name,target in FILES.items():
        if Path(target).exists():
            saved=backup/name;saved.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(target,saved)
    Path('/var/lib/jellypanel-assistant').mkdir(mode=0o700,exist_ok=True)
    try:
        for name,target in FILES.items():
            path=Path(target);temp=path.with_suffix(path.suffix+'.new');temp.write_bytes((source/name).read_bytes());temp.chmod(0o644);temp.replace(path)
            subprocess.run(['restorecon',target],check=True)
        subprocess.run(['systemctl','daemon-reload'],check=True)
        subprocess.run(['systemctl','restart','jellypanel-admin.service'],check=True)
        if not ready():raise RuntimeError('Gateway readiness failed')
        subprocess.run(['systemctl','enable','--now','jellypanel-assistant.timer'],check=True)
        subprocess.run(['systemctl','start','jellypanel-assistant.service'],check=True)
    except Exception:
        subprocess.run(['systemctl','disable','--now','jellypanel-assistant.timer'])
        for name,target in FILES.items():
            if (backup/name).exists():shutil.copy2(backup/name,target)
            elif expected[name] is None:Path(target).unlink(missing_ok=True)
        subprocess.run(['systemctl','daemon-reload'])
        subprocess.run(['systemctl','restart','jellypanel-admin.service'])
        raise RuntimeError('Rolled back. Gateway ready='+str(ready())) from None
    print('Assistant extension ready; backup:',backup)


if __name__=='__main__':main()
