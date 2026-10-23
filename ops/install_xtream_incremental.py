"""Install the incremental timer without changing or restarting existing services."""
import argparse,datetime,hashlib,os,shutil,subprocess
from pathlib import Path


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--expected-sync-sha256',required=True);args=parser.parse_args()
    root=Path('/opt/jellyfin');sync=root/'xtream-sync.py'
    assert hashlib.sha256(sync.read_bytes()).hexdigest()==args.expected_sync_sha256,'Existing importer changed'
    backup=root/'maintenance-backups'/('incremental-'+datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ'))
    backup.mkdir(mode=0o700)
    for name,directory,mode in [('xtream_incremental.py',root,0o640),('xtream-incremental.service',Path('/etc/systemd/system'),0o644),('xtream-incremental.timer',Path('/etc/systemd/system'),0o644)]:
        source=Path(__file__).with_name(name);target=directory/name
        if target.exists():
            assert target.read_bytes()==source.read_bytes(),'Refusing to overwrite a different existing incremental install'
            shutil.copy2(target,backup/name)
        target.write_bytes(source.read_bytes());target.chmod(mode);os.chown(target,0,0)
        subprocess.run(['restorecon',str(target)],check=True)
    subprocess.run(['systemd-analyze','verify','/etc/systemd/system/xtream-incremental.service','/etc/systemd/system/xtream-incremental.timer'],check=True)
    subprocess.run(['systemctl','daemon-reload'],check=True)
    subprocess.run(['systemctl','enable','--now','xtream-incremental.timer'],check=True)
    subprocess.run(['systemctl','start','--no-block','xtream-incremental.service'],check=True)
    print('Installed; rollback: disable xtream-incremental.timer. Backup:',backup)


if __name__=='__main__':main()
