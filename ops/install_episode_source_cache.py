"""Install a guarded, read-only episode source-cache preparer without restarts."""
import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

SCRIPT = Path('/usr/local/sbin/jellyfin-episode-source-cache.py')
SERVICE = Path('/etc/systemd/system/jellyfin-episode-source-cache.service')
TIMER = Path('/etc/systemd/system/jellyfin-episode-source-cache.timer')
UNIT = '''[Unit]
Description=Prepare Jellyfin episode and season source images in the existing disk cache
After=network-online.target jellyfin.service jellyfin-metadata-mount.service
ConditionPathIsMountPoint=/mnt/jellyfin-metadata
ConditionPathExists=/opt/jellyfin/config/data/jellyfin.db
[Service]
Type=oneshot
ExecStart=/usr/bin/python3 /usr/local/sbin/jellyfin-episode-source-cache.py
StateDirectory=jellyfin-episode-source-cache
StateDirectoryMode=0700
Nice=19
IOSchedulingClass=idle
CPUQuota=10%
MemoryMax=192M
TimeoutStartSec=200
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ReadWritePaths=/var/lib/jellyfin-episode-source-cache
ProtectHome=true
UMask=0077
'''
SCHEDULE = '''[Unit]
Description=Prepare episode source images between foreground artwork batches
[Timer]
OnCalendar=*:2/5
AccuracySec=15s
RandomizedDelaySec=10s
Unit=jellyfin-episode-source-cache.service
[Install]
WantedBy=timers.target
'''


def run(*args):
    return subprocess.run(args, check=True, capture_output=True, text=True)


def install(path, data, mode):
    fd, temporary = tempfile.mkstemp(prefix='.' + path.name, dir=str(path.parent))
    try:
        with os.fdopen(fd, 'wb') as handle:
            os.fchmod(handle.fileno(), mode)
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
        run('restorecon', '-F', str(path))
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--source-sha256', required=True)
    args = parser.parse_args()
    source = Path(__file__).with_name('episode_source_cache.py')
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    if digest != args.source_sha256:
        raise SystemExit('Staged source checksum mismatch')
    if any(p.exists() for p in (SCRIPT, SERVICE, TIMER)):
        raise SystemExit('Source-cache service already exists; review before updating')
    compile(source.read_text(), str(source), 'exec')
    run('python3', str(source), '--preflight')
    backup = Path('/opt/jellyfin/maintenance-backups') / ('episode-source-cache-' +
        datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ'))
    backup.mkdir(mode=0o700)
    (backup / 'manifest.json').write_text(json.dumps({'new_files': [str(p) for p in (SCRIPT, SERVICE, TIMER)],
        'source_sha256': digest, 'rollback': 'Stop and disable only jellyfin-episode-source-cache.timer; originals and existing cache are unchanged.'}))
    created = []
    try:
        for path, data, mode in ((SCRIPT, source.read_bytes(), 0o755),
                                 (SERVICE, UNIT.encode(), 0o644),
                                 (TIMER, SCHEDULE.encode(), 0o644)):
            created.append(path)
            install(path, data, mode)
        run('systemd-analyze', 'verify', str(SERVICE), str(TIMER))
        run('systemctl', 'daemon-reload')
        run('systemctl', 'enable', '--now', TIMER.name)
    except Exception:
        subprocess.run(['systemctl', 'disable', '--now', TIMER.name], capture_output=True)
        for path in reversed(created):
            path.unlink(missing_ok=True)
        run('systemctl', 'daemon-reload')
        raise
    print(json.dumps({'installed': True, 'backup': str(backup),
                      'source_sha256': digest, 'application_restarts': False}))


if __name__ == '__main__':
    main()
