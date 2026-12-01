#!/usr/bin/python3
"""Encrypted, deduplicated Akış backup to Google Drive using restic."""
import datetime as dt
import fcntl
import json
import os
import secrets
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

OUT = Path('/opt/backups/akis')
STAGE = OUT / 'staging'
CACHE = OUT / 'restic-cache'
PASSWORD = Path('/root/.config/restic/akis.password')
REPOSITORY = 'rclone:gdrive:ServerBackups/akis-restic'
STATUS = Path('/var/lib/akis-ops/backup-status.json')
HOST = 'oracle-ardak'
RETENTION = ['--keep-daily', '14', '--keep-weekly', '8', '--keep-monthly', '6']

ENV = dict(
    os.environ,
    RESTIC_REPOSITORY=REPOSITORY,
    RESTIC_PASSWORD_FILE=str(PASSWORD),
    RESTIC_CACHE_DIR=str(CACHE),
    RCLONE_CONFIG='/root/.config/rclone/rclone.conf',
    RCLONE_CACHE_DIR=str(OUT / 'rclone-cache'),
    GOMAXPROCS='1',
    GOMEMLIMIT='256MiB',
)
CMD = [
    '/usr/local/bin/restic',
    '-o', 'rclone.program=/usr/local/bin/rclone',
    '-o', 'rclone.args=serve restic --stdio --config /root/.config/rclone/rclone.conf '
          '--tpslimit 3 --bwlimit 4M --transfers 1 --checkers 2',
]
APP = Path('/opt/video-downloader')
DATA = Path('/var/lib/video-downloader')


def utc_now():
    return dt.datetime.now(dt.timezone.utc).isoformat()


def atomic(path, data, mode=0o600):
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + '.tmp')
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding='utf-8')
    temp.chmod(mode)
    temp.replace(path)


def status(state, started, **extra):
    payload = {'state': state, 'ok': state == 'complete', 'started_utc': started,
               'updated_utc': utc_now(), 'host': HOST}
    payload.update(extra)
    atomic(OUT / 'run.json', payload, 0o600)
    atomic(STATUS, payload, 0o644)


def run(*args, timeout=3600, cwd=None):
    proc = subprocess.run(CMD + list(args), env=ENV, cwd=cwd, capture_output=True, timeout=timeout)
    if proc.returncode:
        error_log = OUT / 'restic-error.log'
        error_log.write_bytes(proc.stderr[-20000:])
        error_log.chmod(0o600)
        raise RuntimeError(f'Restic {args[0]} failed with exit code {proc.returncode}')
    return proc.stdout


def copy_file(source, destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination)
    stat = source.stat()
    os.chown(destination, stat.st_uid, stat.st_gid)
    os.chmod(destination, stat.st_mode & 0o777)


def copy_tree(source, destination, ignore=None):
    shutil.copytree(source, destination, ignore=ignore, symlinks=True)


def copy_sqlite(source, destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    src = sqlite3.connect('file:' + str(source) + '?mode=ro', uri=True, timeout=30)
    dst = sqlite3.connect(destination)
    try:
        src.backup(dst, pages=2048, sleep=0.05)
        integrity = dst.execute('PRAGMA integrity_check').fetchone()[0]
    finally:
        dst.close()
        src.close()
    stat = source.stat()
    os.chown(destination, stat.st_uid, stat.st_gid)
    os.chmod(destination, stat.st_mode & 0o777)
    if integrity != 'ok':
        raise RuntimeError(f'SQLite integrity check failed for {source.name}: {integrity}')
    return integrity


def dump_to_file(snapshot, path, destination, timeout=180):
    with destination.open('wb') as stream:
        proc = subprocess.run(CMD + ['dump', snapshot, path], env=ENV, cwd=STAGE,
                              stdout=stream, stderr=subprocess.PIPE, timeout=timeout)
    if proc.returncode:
        error_log = OUT / 'restic-error.log'
        error_log.write_bytes(proc.stderr[-20000:])
        error_log.chmod(0o600)
        raise RuntimeError(f'Restic dump failed with exit code {proc.returncode}')


def stage():
    OUT.mkdir(parents=True, exist_ok=True, mode=0o700)
    if shutil.disk_usage(OUT).free < 2 * 1024 ** 3:
        raise RuntimeError('Need at least 2 GiB free before backup')
    if STAGE.exists():
        shutil.rmtree(STAGE)
    STAGE.mkdir(mode=0o700)
    (OUT / 'rclone-cache').mkdir(mode=0o700, exist_ok=True)
    CACHE.mkdir(mode=0o700, exist_ok=True)

    integrity = {}
    copy_file(Path('/etc/video-downloader.env'), STAGE / 'etc/video-downloader.env')
    if Path('/etc/video-downloader-members.key').exists():
        copy_file(Path('/etc/video-downloader-members.key'), STAGE / 'etc/video-downloader-members.key')

    for name in ('members.sqlite3', 'jobs.sqlite3'):
        source = DATA / name
        if source.exists():
            integrity[name] = copy_sqlite(source, STAGE / 'var/lib/video-downloader' / name)
    cookies = DATA / 'youtube-cookies.txt'
    if cookies.exists():
        copy_file(cookies, STAGE / 'var/lib/video-downloader/youtube-cookies.txt')
    avatars = DATA / 'avatars'
    if avatars.is_dir():
        copy_tree(avatars, STAGE / 'var/lib/video-downloader/avatars')

    ignore = shutil.ignore_patterns(
        '.venv', 'bin', 'yt-runtime', 'photo-runtime', 'data', '__pycache__', '*.pyc',
        '.git', 'node_modules', '.pytest_cache', 'artifacts', '.env', 'tests',
    )
    copy_tree(APP, STAGE / 'opt/video-downloader', ignore=ignore)
    if Path('/opt/akis-ops').exists():
        copy_tree(Path('/opt/akis-ops'), STAGE / 'opt/akis-ops')
    for wrapper in ('akis-members', 'akis-restore'):
        source = Path('/usr/local/bin') / wrapper
        if source.exists():
            copy_file(source, STAGE / 'usr/local/bin' / wrapper)

    units = Path('/etc/systemd/system')
    unit_dir = STAGE / 'etc/systemd/system'
    for pattern in ('video-downloader.service', 'akis-*.service', 'akis-*.timer'):
        for item in units.glob(pattern):
            if item.is_file() and not item.is_symlink():
                copy_file(item, unit_dir / item.name)
    dropins = units / 'video-downloader.service.d'
    if dropins.exists():
        for item in dropins.glob('*.conf'):
            if item.is_file() and not item.is_symlink():
                copy_file(item, unit_dir / 'video-downloader.service.d' / item.name)

    nginx = Path('/etc/nginx')
    if (nginx / 'nginx.conf').exists():
        copy_file(nginx / 'nginx.conf', STAGE / 'etc/nginx/nginx.conf')
    for name in ('video-domain.conf', 'video-downloader.conf', 'cloudflare-ips.conf'):
        source = nginx / 'conf.d' / name
        if source.exists():
            copy_file(source, STAGE / 'etc/nginx/conf.d' / name)

    if Path('/etc/letsencrypt').exists():
        copy_tree(Path('/etc/letsencrypt'), STAGE / 'etc/letsencrypt')

    rclone_config = Path('/root/.config/rclone/rclone.conf')
    if rclone_config.exists():
        copy_file(rclone_config, STAGE / 'root/.config/rclone/rclone.conf')

    for pattern in ('akis*', 'video-downloader*'):
        for item in Path('/etc/logrotate.d').glob(pattern):
            if item.is_file():
                copy_file(item, STAGE / 'etc/logrotate.d' / item.name)

    service_active = subprocess.run(
        ['systemctl', 'is-active', 'video-downloader'], capture_output=True, text=True
    ).stdout.strip()
    manifest = {
        'created_utc': utc_now(),
        'host': HOST,
        'scope': 'Akış kodu, üyelik ve iş veritabanları, ortam ayarları, üyelik anahtarı, YouTube çerezleri, '
                 'nginx/systemd yapılandırmaları, TLS sertifikaları, yedek/izleme betikleri ve rclone yapılandırması.',
        'excluded': ['indirme dosyaları', 'loglar', 'venv', 'yt-dlp/ffmpeg çalışma zamanları', 'rclone önbelleği'],
        'service_active': service_active,
        'sqlite_integrity': integrity,
        'repository': REPOSITORY,
        'retention': {'daily': 14, 'weekly': 8, 'monthly': 6},
        'restore_note': 'sudo akis-restore --apply (önce dry-run ile kontrol et)',
    }
    (STAGE / 'manifest.json').write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    (STAGE / 'manifest.json').chmod(0o600)
    return manifest


def main():
    started = utc_now()
    started_monotonic = time.monotonic()
    OUT.mkdir(parents=True, exist_ok=True, mode=0o700)
    lock = (OUT / 'backup.lock').open('w')
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    status('preparing', started)
    try:
        PASSWORD.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if not PASSWORD.exists():
            PASSWORD.write_text(secrets.token_urlsafe(48) + '\n', encoding='utf-8')
            PASSWORD.chmod(0o600)
        manifest = stage()
        status('uploading', started)
        probe = subprocess.run(CMD + ['cat', 'config'], env=ENV, capture_output=True, timeout=120)
        if probe.returncode:
            run('init', timeout=180)
        result = run(
            'backup', 'var', 'etc', 'opt', 'usr/local/bin', 'root/.config/rclone', 'manifest.json',
            '--tag', 'akis', '--host', HOST, '--compression', 'auto', '--json', cwd=STAGE,
        )
        summary = None
        for line in reversed(result.decode('utf-8', 'replace').splitlines()):
            try:
                item = json.loads(line)
            except ValueError:
                continue
            if item.get('message_type') == 'summary':
                summary = item
                break
        if not summary or not summary.get('snapshot_id'):
            raise RuntimeError('Restic backup summary is missing')
        snapshot = summary['snapshot_id']
        status('checking', started, snapshot_id=snapshot)
        run('check', '--read-data-subset=5%', timeout=1200)
        with tempfile.NamedTemporaryFile(dir=OUT, suffix='.sqlite3', delete=False) as restored:
            restored_path = Path(restored.name)
        try:
            dump_to_file(snapshot, 'var/lib/video-downloader/members.sqlite3', restored_path)
            check = sqlite3.connect(restored_path)
            try:
                integrity = check.execute('PRAGMA integrity_check').fetchone()[0]
                members = check.execute('SELECT COUNT(*) FROM members').fetchone()[0]
            finally:
                check.close()
        finally:
            restored_path.unlink(missing_ok=True)
        marker = (STAGE / 'manifest.json').read_bytes()
        if run('dump', snapshot, 'manifest.json', timeout=120, cwd=STAGE) != marker:
            raise RuntimeError('Restored manifest differs from the local manifest')
        if integrity != 'ok':
            raise RuntimeError('Restored members database failed integrity check')
        completed = utc_now()
        latest = {
            'snapshot_id': snapshot,
            'started_utc': started,
            'completed_utc': completed,
            'repository': REPOSITORY,
            'encrypted': True,
            'sqlite_consistent': True,
            'sqlite_integrity': manifest['sqlite_integrity'],
            'restored_members': members,
            'repository_checked': True,
            'sample_restore_verified': True,
            'files': summary.get('total_files_processed'),
            'bytes': summary.get('total_bytes_processed'),
            'added_bytes': summary.get('data_added'),
            'duration_seconds': round(time.monotonic() - started_monotonic, 1),
            'retention': manifest['retention'],
            'scope': manifest['scope'],
        }
        atomic(OUT / 'latest.json', latest, 0o600)
        status('complete', started, snapshot_id=snapshot, completed_utc=completed,
               duration_seconds=latest['duration_seconds'], files=latest['files'],
               bytes=latest['bytes'], sqlite_integrity=latest['sqlite_integrity'],
               sample_restore_verified=True, repository_checked=True)
        run('forget', '--tag', 'akis', '--host', HOST, *RETENTION, timeout=300)
        if dt.datetime.now(dt.timezone.utc).weekday() == 6:
            run('prune', '--max-unused', '10%', '--max-repack-size', '256M', timeout=1800)
        shutil.rmtree(STAGE, ignore_errors=True)
        print(json.dumps(latest, ensure_ascii=False), flush=True)
    except Exception as error:
        status('failed', started, error=str(error), duration_seconds=round(time.monotonic() - started_monotonic, 1))
        print(f'Backup failed: {error}', file=sys.stderr, flush=True)
        raise
    finally:
        lock.close()


if __name__ == '__main__':
    main()
