"""Deploy bounded conversation memory and grounded read handling."""
import argparse,ast,datetime,hashlib,shutil,subprocess,time,urllib.request
from pathlib import Path


def ready():
    deadline=time.monotonic()+12
    while time.monotonic()<deadline:
        try:
            with urllib.request.urlopen('http://127.0.0.1:8080/dashboard/login',timeout=2) as response:
                if response.status==200:return True
        except OSError:pass
        time.sleep(.3)
    return False


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--expected-sha256',required=True);args=parser.parse_args()
    root=Path('/opt/jellyfin');source=Path(__file__).parent;target=root/'panel_chat.py'
    assert hashlib.sha256(target.read_bytes()).hexdigest()==args.expected_sha256,'Assistant changed; refusing overwrite'
    for name in ('panel_chat.py','assistant_context.py'):ast.parse((source/name).read_text(encoding='utf-8-sig'))
    backup=root/'maintenance-backups'/('assistant-dialogue-'+datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ'))
    backup.mkdir(mode=0o700);shutil.copy2(target,backup/target.name)
    helper=root/'assistant_context.py'
    if helper.exists():shutil.copy2(helper,backup/helper.name)
    for name in ('assistant_context.py','panel_chat.py'):
        temporary=(root/name).with_suffix('.new');temporary.write_bytes((source/name).read_bytes());temporary.chmod(0o644);temporary.replace(root/name)
        subprocess.run(['restorecon',str(root/name)],check=True)
    restarted=subprocess.run(['systemctl','restart','jellypanel-admin.service']).returncode==0
    if not restarted or not ready():
        shutil.copy2(backup/'panel_chat.py',target)
        if (backup/helper.name).exists():shutil.copy2(backup/helper.name,helper)
        subprocess.run(['restorecon',str(target)],check=True)
        subprocess.run(['systemctl','restart','jellypanel-admin.service'],check=True)
        recovered=ready()
        raise SystemExit('Deployment rolled back; gateway recovered='+str(recovered))
    print('Assistant and gateway ready. Backup:',backup)


if __name__=='__main__':main()
