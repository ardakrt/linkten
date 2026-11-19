"""Guarded install of the artwork preparer; never restarts Jellyfin or its mount."""
import argparse
import datetime
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile

TARGET = Path('/usr/local/sbin/jellyfin-artwork-warm.py')
TIMER = Path('/etc/systemd/system/jellyfin-artwork-warm.timer.d/override.conf')
NEW_TIMER = '''[Timer]
OnBootSec=
OnStartupSec=
OnUnitActiveSec=
OnUnitInactiveSec=
OnCalendar=
AccuracySec=
OnCalendar=*:0/5
AccuracySec=30s
RandomizedDelaySec=20s
'''


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run(*args, check=True):
    return subprocess.run(args, check=check, capture_output=True, text=True)


def replace(path, data, mode):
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
    parser.add_argument('--expected-script-sha256', required=True)
    parser.add_argument('--expected-timer-sha256', required=True)
    parser.add_argument('--source-sha256', required=True)
    args = parser.parse_args()
    source = Path(__file__).with_name('artwork_hotset.py')
    if sha(TARGET) != args.expected_script_sha256 or sha(TIMER) != args.expected_timer_sha256:
        raise SystemExit('Live preparer changed; installation refused.')
    if sha(source) != args.source_sha256:
        raise SystemExit('Staged source checksum mismatch.')
    compile(source.read_text(), str(source), 'exec')
    run('python3', str(source), '--preflight')
    # Only this timer is paused. An existing batch is allowed to finish.
    timer_was_active = run('systemctl', 'is-active', 'jellyfin-artwork-warm.timer', check=False).stdout.strip() == 'active'
    run('systemctl', 'stop', 'jellyfin-artwork-warm.timer')
    backup = Path('/opt/jellyfin/maintenance-backups') / ('artwork-hotset-' +
        datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%dT%H%M%SZ'))
    installed = False
    try:
        state = run('systemctl', 'show', 'jellyfin-artwork-warm.service',
                    '-p', 'ActiveState', '--value').stdout.strip()
        if state not in ('inactive', 'failed'):
            raise RuntimeError('Artwork batch still running; left unchanged.')
        if sha(TARGET) != args.expected_script_sha256 or sha(TIMER) != args.expected_timer_sha256:
            raise RuntimeError('Live files changed during preflight.')
        backup.mkdir(mode=0o700)
        shutil.copy2(TARGET, backup / 'jellyfin-artwork-warm.py')
        shutil.copy2(TIMER, backup / 'timer-override.conf')
        shutil.copy2('/var/lib/jellyfin-artwork-warm/status.json', backup / 'status.json')
        installed = True
        replace(TARGET, source.read_bytes(), 0o755)
        replace(TIMER, NEW_TIMER.encode(), 0o644)
        run('systemctl', 'daemon-reload')
        run('python3', str(TARGET), '--preflight')
        print(json.dumps({'installed': True, 'backup': str(backup),
                          'script_sha256': sha(TARGET), 'interval_minutes': 5}))
    except Exception:
        if installed:
            replace(TARGET, (backup / 'jellyfin-artwork-warm.py').read_bytes(), 0o755)
            replace(TIMER, (backup / 'timer-override.conf').read_bytes(), 0o644)
            replace(Path('/var/lib/jellyfin-artwork-warm/status.json'),
                    (backup / 'status.json').read_bytes(), 0o600)
            run('systemctl', 'daemon-reload')
        raise
    finally:
        if timer_was_active:
            run('systemctl', 'start', 'jellyfin-artwork-warm.timer')


if __name__ == '__main__':
    main()
