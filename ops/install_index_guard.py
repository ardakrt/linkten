"""Scoped installer for the existing Oracle Xtream indexing bridge (run as root)."""
import argparse
import ast
import datetime as dt
import hashlib
import os
from pathlib import Path
import shutil
import subprocess


def patch_sync(source):
    if 'import jellyfin_index\n' in source:return source
    anchor='import argparse\n'
    assert source.count(anchor)==1,'Unexpected sync import layout'
    source=source.replace(anchor,anchor+'import jellyfin_index\n',1)
    anchor='        save_state(state)\n        if pending_paths or pending_posters:'
    assert source.count(anchor)==1,'Unexpected notification producer'
    source=source.replace(anchor,'        save_state(state)\n        jellyfin_index.queue(pending_paths)\n        if pending_paths or pending_posters:',1)
    start=source.index('                    targets_file = Path("/opt/jellyfin/index-repair-targets.json")')
    end=source.index('                    subprocess.run(',start)
    source=source[:start]+'                    jellyfin_index.queue(missing)\n'+source[end:]
    ast.parse(source)
    return source


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--expected-sha256',required=True);args=parser.parse_args()
    root=Path('/opt/jellyfin');sync=root/'xtream-sync.py';raw=sync.read_bytes()
    assert hashlib.sha256(raw).hexdigest()==args.expected_sha256,'Live sync changed; refusing overwrite'
    if subprocess.run(['systemctl','is-active','--quiet','xtream-sync.service']).returncode==0:
        raise SystemExit('Sync is active; retry after it completes')
    updated=patch_sync(raw.decode('utf-8-sig'))
    backup=root/'maintenance-backups'/('index-guard-'+dt.datetime.now(dt.timezone.utc).strftime('%Y%m%dT%H%M%SZ'))
    backup.mkdir(mode=0o700)
    for name in ['xtream-sync.py','resume_after_scan.py']:
        shutil.copy2(root/name,backup/name)
    shutil.copy2(Path(__file__).with_name('jellyfin_index.py'),root/'jellyfin_index.py')
    (root/'jellyfin_index.py').chmod(0o640)
    temp=sync.with_suffix('.new');temp.write_text(updated);temp.chmod(0o600);temp.replace(sync)
    wrapper=root/'resume_after_scan.py'
    wrapper.write_text('from jellyfin_index import main\nif __name__ == "__main__": main()\n');wrapper.chmod(0o600)
    shutil.copy2(Path(__file__).with_name('media-index-repair.timer'),'/etc/systemd/system/media-index-repair.timer')
    timer=Path('/etc/systemd/system/media-index-repair.timer');timer.chmod(0o644);os.chown(timer,0,0)
    subprocess.run(['restorecon',str(timer),str(root/'jellyfin_index.py'),str(sync),str(wrapper)],check=True)
    subprocess.run(['systemctl','daemon-reload'],check=True)
    # Stop only the old wait-loop, not Jellyfin, playback or any library scan.
    subprocess.run(['systemctl','stop','media-index-repair.service'],check=True)
    subprocess.run(['systemctl','enable','--now','media-index-repair.timer'],check=True)
    subprocess.run(['systemctl','start','--no-block','media-index-repair.service'],check=True)
    print('Backup:',backup)


if __name__=='__main__':main()
