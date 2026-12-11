#!/usr/bin/env python3
"""Sync shared Linkten media modules and cookies from Oracle to AWS worker."""
import hashlib
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import urllib.request

ORACLE_APP = Path('/opt/video-downloader')
ORACLE_PKG = ORACLE_APP / 'linkten'
ORACLE_COOKIES = Path('/var/lib/video-downloader/youtube-cookies.txt')
ORACLE_WATERMARK = ORACLE_APP / 'static' / 'watermark-linkten.png'
ORACLE_ENV = Path('/etc/video-downloader.env')
AWS_APP = '/opt/akis-worker/app'
AWS_COOKIES = '/opt/akis-worker/data/youtube-cookies.txt'
AWS_WATERMARK = '/opt/akis-worker/app/static/watermark-linkten.png'
SSH_CFG = os.environ.get('WORKER_SSH_CONFIG', '/etc/linkten/worker-ssh.conf')

SHARED_MODULES = [
    'download_errors.py',
    'download_settings.py',
    'ephemeral_cookies.py',
    'extractor_worker.py',
    'instagram_photos.py',
    'ios_media.py',
    'media.py',
    'media_pipeline.py',
    'network_guard.py',
    'photo_extract.py',
    'process_runner.py',
    'progress_info.py',
    'quota_policy.py',
    'remote_worker.py',
    'reuse.py',
    'shortcut_details.py',
    'shortcut_pipeline.py',
    'spotify_media.py',
    'subscriptions.py',
    'threads_media.py',
    'url_rules.py',
]


def md5_bytes(data: bytes) -> str:
    return hashlib.md5(data).hexdigest()


def flatten_for_worker(mod: str) -> bytes:
    src_path = ORACLE_PKG / mod if (ORACLE_PKG / mod).is_file() else ORACLE_APP / mod
    text = src_path.read_text(encoding='utf-8')
    text = re.sub(r'^([ 	]*)from \. import ', r'\1import ', text, flags=re.MULTILINE)
    text = re.sub(r'^([ 	]*)from \.([a-zA-Z0-9_]+) import ', r'\1from \2 import ', text, flags=re.MULTILINE)
    if mod == 'remote_worker.py':
        text = text.replace('ROOT = Path(__file__).resolve().parent.parent', 'ROOT = Path(__file__).resolve().parent')
    compile(text, mod, 'exec')
    return text.encode('utf-8')


def read_env_value(key: str) -> str:
    if not ORACLE_ENV.is_file():
        return ''
    for line in ORACLE_ENV.read_text(encoding='utf-8').splitlines():
        line = line.strip()
        if not line or line.startswith('#'):
            continue
        if line.startswith(key + '='):
            val = line.split('=', 1)[1].strip()
            if len(val) >= 2 and val[0] == val[-1] and val[0] in ('"', "'"):
                val = val[1:-1]
            return val
    return ''


def ssh_run(cmd: str, input_bytes=None, timeout: int = 60) -> subprocess.CompletedProcess:
    ssh_cmd = [
        'ssh',
        '-F', SSH_CFG,
        '-o', 'StrictHostKeyChecking=yes',
        '-o', 'IdentitiesOnly=yes',
        '-o', 'BatchMode=yes',
        '-o', 'ConnectTimeout=10',
        '--',
        'akis-aws-worker',
        cmd,
    ]
    env = {
        k: v for k, v in os.environ.items()
        if k in ('PATH', 'HOME', 'LANG', 'LC_ALL', 'USER', 'LOGNAME', 'TERM')
    }
    ssh_user = ''
    if hasattr(os, 'geteuid') and os.geteuid() == 0:
        ssh_user = os.environ.get('WORKER_SSH_USER', '').strip()
    if ssh_user:
        if not re.fullmatch(r'[a-z_][a-z0-9_-]{0,31}', ssh_user):
            raise ValueError(f'Invalid WORKER_SSH_USER: {ssh_user!r}')
        ssh_cmd = ['sudo', '-n', '-u', ssh_user, '--'] + ssh_cmd
    return subprocess.run(
        ssh_cmd,
        input=input_bytes,
        capture_output=True,
        check=True,
        env=env,
        timeout=timeout,
    )


def main() -> int:
    prepared = {mod: flatten_for_worker(mod) for mod in SHARED_MODULES}

    remote_hashes_raw = ssh_run(
        f'md5sum {AWS_APP}/' + f' {AWS_APP}/'.join(SHARED_MODULES) + f' {AWS_COOKIES} {AWS_WATERMARK} 2>/dev/null || true'
    ).stdout.decode('utf-8', 'replace')
    remote_hashes = {}
    for line in remote_hashes_raw.splitlines():
        parts = line.strip().split(None, 1)
        if len(parts) == 2:
            remote_hashes[parts[1].strip()] = parts[0].strip()

    code_changed = [
        mod for mod, data in prepared.items()
        if remote_hashes.get(f'{AWS_APP}/{mod}') != md5_bytes(data)
    ]

    cookies_changed = False
    if ORACLE_COOKIES.is_file():
        cdata = ORACLE_COOKIES.read_bytes()
        if remote_hashes.get(AWS_COOKIES) != md5_bytes(cdata):
            ssh_run(
                'umask 077 && tmp=$(mktemp /opt/akis-worker/data/.youtube-cookies.XXXXXX) '
                '&& trap \'rm -f -- "$tmp"\' EXIT && cat > "$tmp" && chmod 600 -- "$tmp" '
                f'&& mv -f -- "$tmp" {AWS_COOKIES}',
                cdata,
            )
            cookies_changed = True

    watermark_changed = False
    if ORACLE_WATERMARK.is_file():
        wdata = ORACLE_WATERMARK.read_bytes()
        if remote_hashes.get(AWS_WATERMARK) != md5_bytes(wdata):
            ssh_run(
                f'mkdir -p {AWS_APP}/static && tmp=$(mktemp {AWS_APP}/static/.watermark.XXXXXX) '
                '&& trap \'rm -f -- "$tmp"\' EXIT && cat > "$tmp" && chmod 644 -- "$tmp" '
                f'&& mv -f -- "$tmp" {AWS_WATERMARK}',
                wdata,
            )
            watermark_changed = True

    if code_changed:
        for mod in code_changed:
            data = prepared[mod]
            ssh_run(f'cat > {AWS_APP}/{mod}.stage && chmod 644 {AWS_APP}/{mod}.stage', data)
        mv_cmds = ' && '.join(f'mv -f {AWS_APP}/{mod}.stage {AWS_APP}/{mod}' for mod in code_changed)
        ssh_run(mv_cmds)
        print('Updated AWS modules:', ', '.join(code_changed))
        ssh_run('sudo -n systemctl restart akis-worker.service')
        time.sleep(2.0)
    else:
        print('AWS modules already in sync.')

    if cookies_changed:
        print('Updated AWS youtube-cookies.txt')
    if watermark_changed:
        print('Updated AWS static/watermark-linkten.png')

    token = read_env_value('AKIS_REMOTE_WORKER_TOKEN')
    url = read_env_value('AKIS_REMOTE_WORKER_URL').rstrip('/')
    if token and url:
        req = urllib.request.Request(f'{url}/health', headers={'Authorization': f'Bearer {token}'})
        for attempt in range(5):
            try:
                with urllib.request.urlopen(req, timeout=4) as resp:
                    print('AWS worker health:', resp.read().decode('utf-8', 'replace'))
                return 0
            except Exception as exc:
                if attempt == 4:
                    print('Health check failed:', exc, file=sys.stderr)
                    return 1
                time.sleep(1.5)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
