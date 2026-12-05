#!/usr/bin/python3
"""Encrypted, deduplicated Linkten backup to Google Drive using restic."""
import datetime as dt
import json
import os
import secrets
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

try:
    import fcntl
except ImportError:  # pragma: no cover - Windows test environments
    fcntl = None

try:
    import grp
except ImportError:  # pragma: no cover - Windows test environments
    grp = None

OUT = Path('/opt/backups/akis')
STAGE = OUT / 'staging'
CACHE = OUT / 'restic-cache'
PASSWORD = Path('/root/.config/restic/akis.password')
REPOSITORY = 'rclone:gdrive:ServerBackups/akis-restic'
STATUS = Path('/var/lib/akis-ops/backup-status.json')
STATUS_GROUP = os.environ.get('AKIS_STATUS_GROUP', 'videodl').strip() or 'videodl'
HOST = 'oracle-ardak'
RETENTION = ['--keep-daily', '14', '--keep-weekly', '8', '--keep-monthly', '6']
DEFAULT_WORKER_SSH_KEY = Path('/root/.ssh/akis-aws-worker-ed25519')
DEFAULT_WORKER_KNOWN_HOSTS = Path('/root/.ssh/known_hosts_akis_aws_worker')
MAX_WORKER_BACKUP_BYTES = int(os.environ.get('AKIS_BACKUP_WORKER_MAX_BYTES', str(512 * 1024 * 1024)))

REMOTE_BACKUP_PY = """
import io, json, os, sqlite3, sys, tarfile, tempfile

candidates = (
    "/etc/akis-worker.env",
    "/etc/akis-egress.nft",
    "/etc/systemd/system/akis-worker.service",
    "/etc/systemd/system/akis-worker.service.d/hardening.conf",
    "/opt/akis-worker/data/youtube-cookies.txt",
)
archived = []
skipped = []
db_p = "/opt/akis-worker/data/spotify_cache.sqlite3"

with tarfile.open(fileobj=sys.stdout.buffer, mode="w|gz") as tf:
    for p in candidates:
        if os.path.isfile(p):
            if os.access(p, os.R_OK):
                tf.add(p, arcname=os.path.basename(p))
                archived.append(p)
            else:
                skipped.append(p)
    if os.path.isfile(db_p):
        if os.access(db_p, os.R_OK):
            tmpdir = tempfile.TemporaryDirectory(prefix="akis-sp-bak-")
            try:
                os.chmod(tmpdir.name, 0o700)
                tmp = os.path.join(tmpdir.name, "spotify_cache.sqlite3")
                src = sqlite3.connect(f"file:{db_p}?mode=ro", uri=True)
                dst = sqlite3.connect(tmp)
                try:
                    src.backup(dst)
                finally:
                    dst.close()
                    src.close()
                tf.add(tmp, arcname="spotify_cache.sqlite3")
                archived.append(db_p)
            finally:
                tmpdir.cleanup()
        else:
            skipped.append(db_p)
    meta = json.dumps({"archived": archived, "skipped_unreadable": skipped}, indent=2).encode("utf-8")
    ti = tarfile.TarInfo("aws-backup-manifest.json")
    ti.size = len(meta)
    tf.addfile(ti, io.BytesIO(meta))
""".lstrip()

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


def _apply_group(fd, group):
    if not group or grp is None or not hasattr(os, 'fchown'):
        return
    if hasattr(os, 'geteuid') and os.geteuid() != 0:
        return
    try:
        gid = grp.getgrnam(group).gr_gid
    except KeyError:
        return
    os.fchown(fd, -1, gid)


def write_private_file(path, data, mode=0o600, *, exclusive=False):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = data.encode('utf-8') if isinstance(data, str) else data
    flags = (
        os.O_WRONLY
        | os.O_CREAT
        | (os.O_EXCL if exclusive else os.O_TRUNC)
        | getattr(os, 'O_NOFOLLOW', 0)
        | getattr(os, 'O_BINARY', 0)
    )
    fd = os.open(path, flags, mode)
    try:
        if hasattr(os, 'fchmod'):
            os.fchmod(fd, mode)
        with os.fdopen(fd, 'wb') as handle:
            fd = -1
            handle.write(payload)
    finally:
        if fd != -1:
            os.close(fd)
    if not hasattr(os, 'fchmod'):
        path.chmod(mode)


def atomic(path, data, mode=0o600, *, group=None):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = json.dumps(data, ensure_ascii=False, indent=2).encode('utf-8')
    temp = path.parent / f'.{path.name}.{os.getpid()}.{secrets.token_hex(4)}.tmp'
    flags = (
        os.O_WRONLY
        | os.O_CREAT
        | os.O_EXCL
        | getattr(os, 'O_NOFOLLOW', 0)
        | getattr(os, 'O_BINARY', 0)
    )
    fd = os.open(temp, flags, mode)
    try:
        if hasattr(os, 'fchmod'):
            os.fchmod(fd, mode)
        _apply_group(fd, group)
        with os.fdopen(fd, 'wb') as handle:
            fd = -1
            handle.write(payload)
        if not hasattr(os, 'fchmod'):
            temp.chmod(mode)
        os.replace(temp, path)
    except BaseException:
        if fd != -1:
            os.close(fd)
        temp.unlink(missing_ok=True)
        raise


def status(state, started, **extra):
    payload = {'state': state, 'ok': state == 'complete', 'started_utc': started,
               'updated_utc': utc_now(), 'host': HOST}
    payload.update(extra)
    atomic(OUT / 'run.json', payload, 0o600)
    atomic(STATUS, payload, 0o640, group=STATUS_GROUP)


def run(*args, timeout=3600, cwd=None):
    proc = subprocess.run(CMD + list(args), env=ENV, cwd=cwd, capture_output=True, timeout=timeout)
    if proc.returncode:
        write_private_file(OUT / 'restic-error.log', proc.stderr[-20000:], mode=0o600)
        raise RuntimeError(f'Restic {args[0]} failed with exit code {proc.returncode}')
    return proc.stdout


def copy_file(source, destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, destination)
    stat = source.stat()
    if hasattr(os, 'chown'):
        os.chown(destination, stat.st_uid, stat.st_gid)
    os.chmod(destination, stat.st_mode & 0o777)


def copy_tree(source, destination, ignore=None):
    shutil.copytree(source, destination, ignore=ignore, symlinks=True)


def copy_sqlite(source, destination):
    destination.parent.mkdir(parents=True, exist_ok=True)
    write_private_file(destination, b'', mode=0o600)
    src = sqlite3.connect('file:' + str(source) + '?mode=ro', uri=True, timeout=30)
    dst = sqlite3.connect(destination)
    try:
        src.backup(dst, pages=2048, sleep=0.05)
        integrity = dst.execute('PRAGMA integrity_check').fetchone()[0]
    finally:
        dst.close()
        src.close()
    stat = source.stat()
    if hasattr(os, 'chown'):
        os.chown(destination, stat.st_uid, stat.st_gid)
    os.chmod(destination, stat.st_mode & 0o777)
    if integrity != 'ok':
        raise RuntimeError(f'SQLite integrity check failed for {source.name}: {integrity}')
    return integrity


def dump_to_file(snapshot, path, destination, timeout=180):
    destination = Path(destination)
    destination.parent.mkdir(parents=True, exist_ok=True)
    flags = (
        os.O_WRONLY
        | os.O_CREAT
        | os.O_TRUNC
        | getattr(os, 'O_NOFOLLOW', 0)
        | getattr(os, 'O_BINARY', 0)
    )
    fd = os.open(destination, flags, 0o600)
    try:
        if hasattr(os, 'fchmod'):
            os.fchmod(fd, 0o600)
        with os.fdopen(fd, 'wb') as stream:
            fd = -1
            proc = subprocess.run(CMD + ['dump', snapshot, path], env=ENV, cwd=STAGE,
                                  stdout=stream, stderr=subprocess.PIPE, timeout=timeout)
    finally:
        if fd != -1:
            os.close(fd)
    if not hasattr(os, 'fchmod'):
        destination.chmod(0o600)
    if proc.returncode:
        write_private_file(OUT / 'restic-error.log', proc.stderr[-20000:], mode=0o600)
        raise RuntimeError(f'Restic dump failed with exit code {proc.returncode}')


def resolve_worker_ssh_config():
    worker_ssh = os.environ.get('AKIS_BACKUP_WORKER_SSH', '').strip()
    key_override = os.environ.get('AKIS_BACKUP_WORKER_SSH_KEY', '').strip()
    kh_override = os.environ.get('AKIS_BACKUP_WORKER_KNOWN_HOSTS', '').strip()
    ssh_key = Path(key_override) if key_override else DEFAULT_WORKER_SSH_KEY
    known_hosts = Path(kh_override) if kh_override else DEFAULT_WORKER_KNOWN_HOSTS
    return worker_ssh, ssh_key, known_hosts


def _stream_command_to_private_file(cmd, stdin_bytes, dest_path, *, max_bytes=MAX_WORKER_BACKUP_BYTES, timeout=30):
    dest_path = Path(dest_path)
    dest_path.parent.mkdir(parents=True, exist_ok=True)
    flags = (
        os.O_WRONLY
        | os.O_CREAT
        | os.O_TRUNC
        | getattr(os, 'O_NOFOLLOW', 0)
        | getattr(os, 'O_BINARY', 0)
    )
    fd = os.open(dest_path, flags, 0o600)
    timed_out = threading.Event()
    stderr_chunks = []
    stderr_total = 0

    def _drain_stderr(stream):
        nonlocal stderr_total
        try:
            while True:
                chunk = stream.read(4096)
                if not chunk:
                    break
                if stderr_total < 4096:
                    take = chunk[:4096 - stderr_total]
                    stderr_chunks.append(take)
                    stderr_total += len(take)
        except OSError:
            pass

    proc = None
    timer = None
    stderr_thread = None
    total = 0
    exceeded = False
    try:
        if hasattr(os, 'fchmod'):
            os.fchmod(fd, 0o600)
        with os.fdopen(fd, 'wb') as out_handle:
            fd = -1
            proc = subprocess.Popen(
                cmd,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )

            def _on_timeout():
                timed_out.set()
                try:
                    proc.kill()
                except OSError:
                    pass

            timer = threading.Timer(timeout, _on_timeout)
            timer.daemon = True
            timer.start()

            stderr_thread = threading.Thread(target=_drain_stderr, args=(proc.stderr,), daemon=True)
            stderr_thread.start()

            try:
                proc.stdin.write(stdin_bytes)
                proc.stdin.close()
            except OSError:
                pass

            while True:
                chunk = proc.stdout.read(65536)
                if not chunk:
                    break
                total += len(chunk)
                if total > max_bytes:
                    exceeded = True
                    try:
                        proc.kill()
                    except OSError:
                        pass
                    break
                out_handle.write(chunk)
            proc.stdout.close()
            proc.wait(timeout=5)
    except Exception:
        dest_path.unlink(missing_ok=True)
        raise
    finally:
        if timer is not None:
            timer.cancel()
        if fd != -1:
            os.close(fd)
        if proc is not None and proc.poll() is None:
            try:
                proc.kill()
                proc.wait(timeout=5)
            except Exception:
                pass
        if stderr_thread is not None:
            stderr_thread.join(timeout=2)
        if proc is not None and proc.stderr is not None:
            try:
                proc.stderr.close()
            except OSError:
                pass

    if not hasattr(os, 'fchmod') and dest_path.exists():
        dest_path.chmod(0o600)

    stderr_text = b''.join(stderr_chunks).decode('utf-8', 'replace')[:200]
    if timed_out.is_set():
        dest_path.unlink(missing_ok=True)
        return {'ok': False, 'error': 'TimeoutExpired'}
    if exceeded:
        dest_path.unlink(missing_ok=True)
        return {'ok': False, 'error': f'output-exceeded-{max_bytes}-bytes'}
    if proc.returncode != 0 or total == 0:
        dest_path.unlink(missing_ok=True)
        return {'ok': False, 'error': stderr_text or f'exit-{proc.returncode}'}
    return {'ok': True, 'bytes': total}


def backup_remote_worker(aws_stage, *, worker_ssh=None, ssh_key=None, known_hosts=None,
                         max_bytes=None, timeout=30):
    cfg_ssh, cfg_key, cfg_kh = resolve_worker_ssh_config()
    target = (cfg_ssh if worker_ssh is None else worker_ssh).strip()
    if not target:
        return {'ok': True, 'skipped': True, 'reason': 'worker-ssh-unconfigured'}
    if target.startswith('-') or any(ch.isspace() for ch in target):
        return {'ok': False, 'error': 'invalid-worker-ssh-target'}

    key_path = Path(cfg_key if ssh_key is None else ssh_key)
    kh_path = Path(cfg_kh if known_hosts is None else known_hosts)
    if not key_path.is_file() or not kh_path.is_file():
        return {'ok': False, 'error': 'ssh-credentials-missing'}

    aws_stage = Path(aws_stage)
    aws_stage.mkdir(mode=0o700, parents=True, exist_ok=True)
    tar_path = aws_stage / 'aws-worker-state.tar.gz'
    cmd = [
        'ssh', '-i', str(key_path),
        '-o', f'UserKnownHostsFile={kh_path}',
        '-o', 'StrictHostKeyChecking=yes',
        '-o', 'IdentitiesOnly=yes',
        '-o', 'BatchMode=yes',
        '-o', 'ConnectTimeout=10',
        '--',
        target,
        'python3', '-',
    ]
    limit = MAX_WORKER_BACKUP_BYTES if max_bytes is None else max_bytes
    try:
        return _stream_command_to_private_file(
            cmd,
            REMOTE_BACKUP_PY.encode('utf-8'),
            tar_path,
            max_bytes=limit,
            timeout=timeout,
        )
    except Exception as exc:
        return {'ok': False, 'error': type(exc).__name__}


def stage():
    OUT.mkdir(parents=True, exist_ok=True, mode=0o700)
    if shutil.disk_usage(OUT).free < 2 * 1024 ** 3:
        raise RuntimeError('Need at least 2 GiB free before backup')
    if STAGE.exists():
        shutil.rmtree(STAGE)
    STAGE.mkdir(mode=0o700)
    try:
        (OUT / 'rclone-cache').mkdir(mode=0o700, exist_ok=True)
        CACHE.mkdir(mode=0o700, exist_ok=True)

        integrity = {}
        copy_file(Path('/etc/video-downloader.env'), STAGE / 'etc/video-downloader.env')
        if Path('/etc/akis-oci-downloads.env').exists():
            copy_file(Path('/etc/akis-oci-downloads.env'), STAGE / 'etc/akis-oci-downloads.env')
        if Path('/etc/video-downloader-members.key').exists():
            copy_file(Path('/etc/video-downloader-members.key'), STAGE / 'etc/video-downloader-members.key')
        if Path('/etc/linkten/download-probe.json').exists():
            copy_file(Path('/etc/linkten/download-probe.json'), STAGE / 'etc/linkten/download-probe.json')

        for name in ('members.sqlite3', 'jobs.sqlite3', 'spotify_cache.sqlite3'):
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
            '.venv', 'runtime-security', 'bin', 'yt-runtime', 'photo-runtime', 'data',
            '__pycache__', '*.pyc', '.git', 'node_modules', '.pytest_cache',
            'artifacts', '.backups', '.env', 'tests',
        )
        copy_tree(APP, STAGE / 'opt/video-downloader', ignore=ignore)
        if Path('/opt/akis-ops').exists():
            copy_tree(Path('/opt/akis-ops'), STAGE / 'opt/akis-ops', ignore=shutil.ignore_patterns('__pycache__', '*.pyc'))
        for wrapper in ('akis-members', 'akis-restore', 'akis-worker-tunnel'):
            source = Path('/usr/local/bin') / wrapper
            if source.exists():
                copy_file(source, STAGE / 'usr/local/bin' / wrapper)
        if Path('/etc/akis-egress.nft').exists():
            copy_file(Path('/etc/akis-egress.nft'), STAGE / 'etc/akis-egress.nft')

        units = Path('/etc/systemd/system')
        unit_dir = STAGE / 'etc/systemd/system'
        for pattern in ('video-downloader.service', 'akis-*.service', 'akis-*.timer', 'akis-*.path', 'linkten-*.service', 'linkten-*.timer'):
            for item in units.glob(pattern):
                if item.is_file() and not item.is_symlink():
                    copy_file(item, unit_dir / item.name)
        for dropin_name in ('video-downloader.service.d', 'akis-oci-downloads.service.d', 'akis-traffic.timer.d'):
            dropins = units / dropin_name
            if dropins.exists():
                for item in dropins.glob('*.conf'):
                    if item.is_file() and not item.is_symlink():
                        copy_file(item, unit_dir / dropin_name / item.name)

        nginx = Path('/etc/nginx')
        if (nginx / 'nginx.conf').exists():
            copy_file(nginx / 'nginx.conf', STAGE / 'etc/nginx/nginx.conf')
        for name in ('00-linkten-limits.conf', '00-security-tokens.conf', 'video-domain.conf', 'video-downloader.conf', 'cloudflare-ips.conf'):
            source = nginx / 'conf.d' / name
            if source.exists():
                copy_file(source, STAGE / 'etc/nginx/conf.d' / name)
        snippet = nginx / 'snippets' / 'linkten-api-locations.conf'
        if snippet.exists():
            copy_file(snippet, STAGE / 'etc/nginx/snippets/linkten-api-locations.conf')

        if Path('/etc/letsencrypt').exists():
            copy_tree(Path('/etc/letsencrypt'), STAGE / 'etc/letsencrypt')

        rclone_config = Path('/root/.config/rclone/rclone.conf')
        if rclone_config.exists():
            copy_file(rclone_config, STAGE / 'root/.config/rclone/rclone.conf')

        for pattern in ('akis*', 'video-downloader*', 'linkten*'):
            for item in Path('/etc/logrotate.d').glob(pattern):
                if item.is_file():
                    copy_file(item, STAGE / 'etc/logrotate.d' / item.name)

        remote_worker_url = ''
        try:
            for raw_line in Path('/etc/video-downloader.env').read_text(encoding='utf-8').splitlines():
                s = raw_line.strip()
                if s and not s.startswith('#') and s.startswith('AKIS_REMOTE_WORKER_URL='):
                    remote_worker_url = s.split('=', 1)[1].strip().strip('"').strip("'")
                    break
        except OSError:
            remote_worker_url = ''

        worker_ssh, _, _ = resolve_worker_ssh_config()
        if not remote_worker_url:
            aws_backup = {'ok': True, 'skipped': True, 'reason': 'local-oracle-mode'}
        elif not worker_ssh:
            aws_backup = {'ok': True, 'skipped': True, 'reason': 'worker-ssh-unconfigured'}
        else:
            aws_backup = backup_remote_worker(STAGE / 'aws-worker', worker_ssh=worker_ssh)

        service_active = subprocess.run(
            ['systemctl', 'is-active', 'video-downloader'], capture_output=True, text=True
        ).stdout.strip()
        manifest = {
            'created_utc': utc_now(),
            'host': HOST,
            'scope': 'Linkten kodu, üyelik ve iş veritabanları, ortam ayarları, üyelik anahtarı, YouTube çerezleri, '
                     'nginx/systemd yapılandırmaları, TLS sertifikaları, yedek/izleme betikleri ve rclone yapılandırması.',
            'excluded': ['indirme dosyaları', 'loglar', 'venv', 'yt-dlp/ffmpeg çalışma zamanları', 'rclone önbelleği'],
            'service_active': service_active,
            'aws_backup': aws_backup,
            'sqlite_integrity': integrity,
            'repository': REPOSITORY,
            'retention': {'daily': 14, 'weekly': 8, 'monthly': 6},
            'restore_note': 'sudo akis-restore --apply (önce dry-run ile kontrol et)',
        }
        write_private_file(STAGE / 'manifest.json', json.dumps(manifest, ensure_ascii=False, indent=2), mode=0o600)
        return manifest
    except BaseException:
        shutil.rmtree(STAGE, ignore_errors=True)
        raise


def main():
    started = utc_now()
    started_monotonic = time.monotonic()
    OUT.mkdir(parents=True, exist_ok=True, mode=0o700)
    lock_fd = os.open(
        OUT / 'backup.lock',
        os.O_WRONLY | os.O_CREAT | getattr(os, 'O_NOFOLLOW', 0),
        0o600,
    )
    if hasattr(os, 'fchmod'):
        os.fchmod(lock_fd, 0o600)
    lock = os.fdopen(lock_fd, 'w')
    if fcntl is not None:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    status('preparing', started)
    try:
        PASSWORD.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        if not PASSWORD.exists():
            try:
                write_private_file(PASSWORD, secrets.token_urlsafe(48) + '\n', mode=0o600, exclusive=True)
            except FileExistsError:
                pass
        manifest = stage()
        status('uploading', started)
        probe = subprocess.run(CMD + ['cat', 'config'], env=ENV, capture_output=True, timeout=120)
        if probe.returncode:
            run('init', timeout=180)
        staged_paths = [
            rel for rel in ('var', 'etc', 'opt', 'usr/local/bin', 'root/.config/rclone', 'aws-worker', 'manifest.json')
            if (STAGE / rel).exists()
        ]
        result = run(
            'backup', *staged_paths,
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
            'aws_backup': manifest['aws_backup'],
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
               aws_backup=latest['aws_backup'],
               sample_restore_verified=True, repository_checked=True)
        run('forget', '--tag', 'akis', '--host', HOST, *RETENTION, timeout=300)
        if dt.datetime.now(dt.timezone.utc).weekday() == 6:
            run('prune', '--max-unused', '10%', '--max-repack-size', '256M', timeout=1800)
        print(json.dumps(latest, ensure_ascii=False), flush=True)
    except Exception as error:
        status('failed', started, error=str(error), duration_seconds=round(time.monotonic() - started_monotonic, 1))
        print(f'Backup failed: {error}', file=sys.stderr, flush=True)
        raise
    finally:
        shutil.rmtree(STAGE, ignore_errors=True)
        lock.close()


if __name__ == '__main__':
    main()
