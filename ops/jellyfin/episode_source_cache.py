"""Read episode/season originals into the existing rclone VFS cache in small batches.

Only the private progress database is written. Source artwork and rclone's cache
metadata are never modified, and no second rclone process is started.
"""
import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import sqlite3
import stat
import subprocess
import sys
import time
import urllib.request

ROOT = Path('/var/lib/jellyfin-episode-source-cache')
DB = Path('/opt/jellyfin/config/data/jellyfin.db')
MOUNT = Path('/mnt/jellyfin-metadata')
VFS_CACHE = Path('/var/cache/rclone-jellyfin')
TOKEN = Path('/var/lib/jellyfin-artwork-warm/api-token')
GIB = 1024 ** 3
MAX_FILE = 6 * 1024 ** 2
MAX_BATCH_BYTES = 64 * 1024 ** 2
MAX_FILES = 120
MAX_SECONDS = 145
DAILY_LIMIT = 20000
REVISIT = 5 * 86400
SYNC_INTERVAL = 6 * 3600
MAX_CATALOG_ROWS = 200000
CATALOG_SECONDS = 30
IMAGE_SUFFIXES = {'.jpg', '.jpeg', '.png', '.webp'}
PREFIXES = ('/config/metadata/library/', '/metadata/library/')


def relative_image(source):
    """Validate the database path before any filesystem lookup or child process."""
    if not isinstance(source, str) or '\\' in source or any(ord(c) < 32 for c in source):
        raise ValueError('Invalid image path')
    prefix = next((p for p in PREFIXES if source.startswith(p)), None)
    if not prefix or any(part in ('', '.', '..') for part in source[1:].split('/')):
        raise ValueError('Image is outside the metadata library')
    relative = PurePosixPath('library') / source[len(prefix):]
    if len(relative.parts) < 3 or relative.suffix.lower() not in IMAGE_SUFFIXES:
        raise ValueError('Unsupported artwork path')
    return relative


def read_image(source, limit=MAX_FILE, mount=MOUNT):
    """Runs in an isolated child so even a hung FUSE lookup has a time limit."""
    count = 0
    try:
        relative = relative_image(source)
        root = Path(mount).resolve(strict=True)
        image = (root / str(relative)).resolve(strict=True)
        if not image.is_relative_to(root):
            raise ValueError('Image symlink escapes the metadata mount')
        # Do not follow a final-component symlink introduced after resolve().
        descriptor = os.open(str(image), os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0))
        with os.fdopen(descriptor, 'rb') as handle:
            initial = os.fstat(handle.fileno())
            if not stat.S_ISREG(initial.st_mode) or initial.st_size <= 0:
                return {'ready': False, 'bytes': 0, 'reason': 'invalid_file'}
            if initial.st_size > limit:
                return {'ready': False, 'bytes': 0, 'reason': 'oversize'}
            signature = b''
            while count < initial.st_size:
                block = handle.read(min(128 * 1024, initial.st_size - count))
                if not block:
                    return {'ready': False, 'bytes': count, 'reason': 'partial'}
                if not signature:
                    signature = block[:12]
                count += len(block)
            final = os.fstat(handle.fileno())
            if final.st_size != initial.st_size or final.st_mtime_ns != initial.st_mtime_ns:
                return {'ready': False, 'bytes': count, 'reason': 'changed_during_read'}
            valid = (signature.startswith(b'\xff\xd8') or signature.startswith(b'\x89PNG\r\n\x1a\n')
                     or (signature.startswith(b'RIFF') and signature[8:12] == b'WEBP'))
            return {'ready': bool(valid), 'bytes': count,
                    'reason': 'ready' if valid else 'invalid_image'}
    except FileNotFoundError:
        return {'ready': False, 'bytes': count, 'reason': 'missing'}
    except (OSError, ValueError):
        return {'ready': False, 'bytes': count, 'reason': 'read_error'}


def read_one(source, limit=MAX_FILE, runner=subprocess.run):
    relative_image(source)
    if not 1 <= limit <= MAX_FILE:
        raise ValueError('Invalid byte limit')
    try:
        completed = runner([sys.executable, str(Path(__file__).resolve()), '--read', source,
                            '--read-limit', str(limit)], capture_output=True, text=True,
                           timeout=10, check=True)
        value = json.loads(completed.stdout)
        if (not isinstance(value, dict) or type(value.get('ready')) is not bool
                or type(value.get('bytes')) is not int or not 0 <= value['bytes'] <= limit):
            raise ValueError('Invalid child result')
        return value
    except subprocess.TimeoutExpired:
        # A killed child may have read bytes without reporting them. Charge the
        # whole reservation so timeouts cannot bypass the batch byte budget.
        return {'ready': False, 'bytes': limit, 'reason': 'timeout'}
    except (OSError, subprocess.SubprocessError, ValueError):
        return {'ready': False, 'bytes': limit, 'reason': 'child_error'}


def source_catalog(database=DB, seconds=CATALOG_SECONDS, clock=time.monotonic):
    """Read source paths and revisions only; no mutable Jellyfin connection."""
    deadline = clock() + seconds
    con = sqlite3.connect('file:' + str(database) + '?mode=ro', uri=True, timeout=2)
    try:
        con.execute('PRAGMA query_only=ON')
        # GROUP BY may otherwise spill to a temporary file. The service has a
        # read-only root namespace; sorting these bounded image-path rows in
        # memory also avoids unnecessary temporary disk IO under a CPU quota.
        con.execute('PRAGMA temp_store=MEMORY')
        con.set_progress_handler(lambda: int(clock() >= deadline), 2000)
        # Avoid SQLite's large GROUP BY sorter under the worker's CPU quota.
        # Stream bounded rows and coalesce duplicate paths in Python instead.
        rows = con.execute("""SELECT i.Path, COALESCE(i.DateModified,''),
            COALESCE(b.DateCreated,'') FROM BaseItems b
            JOIN BaseItemImageInfos i ON b.Id=i.ItemId
            WHERE i.ImageType=0 AND b.Type IN
            ('MediaBrowser.Controller.Entities.TV.Episode',
             'MediaBrowser.Controller.Entities.TV.Season') LIMIT ?""", (MAX_CATALOG_ROWS + 1,))
        unique = {}
        count = 0
        while True:
            batch = rows.fetchmany(4096)
            if not batch:
                break
            count += len(batch)
            if count > MAX_CATALOG_ROWS:
                raise ValueError('Source catalog row budget exceeded')
            if clock() >= deadline:
                raise sqlite3.OperationalError('interrupted')
            for path, revision, created in batch:
                previous = unique.get(path)
                if previous is None:
                    try:
                        relative_image(path)
                    except ValueError:
                        continue
                revision, created = str(revision), str(created)
                if previous is None:
                    unique[path] = (revision, created)
                else:
                    unique[path] = (max(previous[0], revision), max(previous[1], created))
        return [(path, revision, created) for path, (revision, created) in unique.items()]
    finally:
        con.close()


def open_state(path):
    con = sqlite3.connect(str(path), timeout=3)
    con.execute('PRAGMA journal_mode=WAL')
    con.execute('PRAGMA temp_store=MEMORY')
    con.execute('CREATE TABLE IF NOT EXISTS catalog (path TEXT PRIMARY KEY, revision TEXT, '
                'created TEXT, done REAL NOT NULL DEFAULT 0, retry REAL NOT NULL DEFAULT 0)')
    con.execute('CREATE INDEX IF NOT EXISTS catalog_recent ON catalog(created DESC,path)')
    con.execute('CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY,value TEXT)')
    con.execute('CREATE TABLE IF NOT EXISTS budget (day TEXT PRIMARY KEY,attempts INTEGER)')
    con.commit()
    return con


def meta(con, key, default=''):
    row = con.execute('SELECT value FROM metadata WHERE key=?', (key,)).fetchone()
    return row[0] if row else default


def set_meta(con, key, value):
    con.execute('INSERT OR REPLACE INTO metadata VALUES (?,?)', (key, str(value)))


def sync_catalog(con, entries, now):
    # Changed source revisions reset completed/retry state. Retired paths are
    # removed from this private index, never from Jellyfin or cloud storage.
    con.execute('CREATE TEMP TABLE current_paths(path TEXT PRIMARY KEY)')
    try:
        for path, revision, created in entries:
            relative_image(path)
            con.execute('INSERT OR IGNORE INTO current_paths VALUES (?)', (path,))
            con.execute('''INSERT INTO catalog(path,revision,created) VALUES (?,?,?)
                ON CONFLICT(path) DO UPDATE SET revision=excluded.revision,
                created=excluded.created,done=CASE WHEN catalog.revision!=excluded.revision
                THEN 0 ELSE catalog.done END,retry=CASE WHEN catalog.revision!=excluded.revision
                THEN 0 ELSE catalog.retry END
                WHERE catalog.revision!=excluded.revision OR catalog.created!=excluded.created''',
                (path, revision, created))
        con.execute('DELETE FROM catalog WHERE path NOT IN (SELECT path FROM current_paths)')
        set_meta(con, 'last_sync', now)
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.execute('DROP TABLE current_paths')


def select_batch(con, now, limit=MAX_FILES):
    cutoff = now - REVISIT
    recent_limit = max(1, limit // 2)
    recent = con.execute('SELECT path,revision FROM catalog WHERE done<=? AND retry<=? '
                         'ORDER BY created DESC,path LIMIT ?', (cutoff, now, recent_limit)).fetchall()
    cursor = meta(con, 'cursor')
    sweep_limit = limit - recent_limit
    sweep = con.execute('SELECT path,revision FROM catalog WHERE done<=? AND retry<=? AND path>? '
                        'ORDER BY path LIMIT ?', (cutoff, now, cursor, sweep_limit)).fetchall()
    if len(sweep) < sweep_limit:
        sweep += con.execute('SELECT path,revision FROM catalog WHERE done<=? AND retry<=? AND path<=? '
                             'ORDER BY path LIMIT ?',
                             (cutoff, now, cursor, sweep_limit - len(sweep))).fetchall()
    selected, seen = [], set()
    for i in range(max(len(recent), len(sweep))):
        for rows, source in ((recent, 'recent'), (sweep, 'sweep')):
            if i >= len(rows):
                continue
            path, revision = rows[i]
            if path in seen:
                # Even a duplicate advances the sweep cursor after its recent
                # counterpart is attempted, retaining forward progress.
                for row in selected:
                    if row['path'] == path:
                        row['sweep'] = True
                        break
                continue
            selected.append({'path': path, 'revision': revision, 'sweep': source == 'sweep'})
            seen.add(path)
    return selected[:limit]


def resource_reason(load, available, free, cache_bytes):
    if free < 20 * GIB:
        return 'paused_disk'
    if cache_bytes >= 7 * GIB:
        return 'paused_cache_budget'
    if load > 1.5 or available < 2500 * 1024 ** 2:
        return 'paused_resources'
    return None


def local_pressure(cache_bytes):
    mem = {k: int(v.split()[0]) for k, v in
           (line.split(':', 1) for line in Path('/proc/meminfo').read_text().splitlines())}
    return resource_reason(os.getloadavg()[0], mem.get('MemAvailable', 0) * 1024,
                           shutil.disk_usage('/').free, cache_bytes)


def sessions():
    token = TOKEN.read_text().strip()
    if not re.fullmatch('[a-fA-F0-9]{32}', token):
        raise ValueError('Invalid local artwork credential')
    auth = ('MediaBrowser Client="ArtworkWarm", Device="Server", '
            'DeviceId="jellypanel-artwork-warm", Version="1.0", Token="' + token + '"')
    request = urllib.request.Request('http://127.0.0.1:8097/Sessions',
                                     headers={'Authorization': auth})
    with urllib.request.urlopen(request, timeout=5) as response:
        value = json.load(response)
    if not isinstance(value, list):
        raise ValueError('Invalid session response')
    return any(s.get('NowPlayingItem') and not s.get('PlayState', {}).get('IsPaused', False)
               for s in value)


def error_summary(stage, error):
    """Report a useful failure category without paths, requests or credentials."""
    result = {'error_stage': stage, 'last_error': type(error).__name__}
    if isinstance(error, sqlite3.Error):
        reasons = {'interrupted': 'sqlite_query_deadline',
                   'disk I/O error': 'sqlite_io',
                   'attempt to write a readonly database': 'sqlite_readonly',
                   'unable to open database file': 'sqlite_open_failed',
                   'database is locked': 'sqlite_locked',
                   'database or disk is full': 'sqlite_full'}
        result['error_reason'] = reasons.get(str(error), 'sqlite_error')
        if isinstance(getattr(error, 'sqlite_errorcode', None), int):
            result['sqlite_code'] = error.sqlite_errorcode
    elif isinstance(error, OSError) and isinstance(getattr(error, 'errno', None), int):
        result['errno'] = error.errno
    elif isinstance(error, subprocess.TimeoutExpired):
        result['error_reason'] = 'operation_timeout'
    if isinstance(getattr(error, 'code', None), int):
        result['http_code'] = error.code
    return result


def process_batch(con, entries, pressure, status, save, reader=read_one, max_files=MAX_FILES,
                  seconds=MAX_SECONDS, now=time.time, clock=time.monotonic):
    started = clock()
    day = time.strftime('%Y-%m-%d', time.gmtime(now()))
    con.execute('INSERT OR IGNORE INTO budget VALUES (?,0)', (day,))
    used = con.execute('SELECT attempts FROM budget WHERE day=?', (day,)).fetchone()[0]
    con.commit()
    status.update(daily_attempts=used, selected=len(entries))
    errors = 0
    for item in entries[:max_files]:
        if clock() - started >= seconds:
            status['state'] = 'batch_complete'
            break
        reason = pressure()
        if reason:
            status['state'] = reason
            break
        if used >= DAILY_LIMIT:
            status['state'] = 'daily_budget'
            break
        remaining = MAX_BATCH_BYTES - status['bytes_read']
        # Reserve the full per-file allowance. A small batch remainder must not
        # misclassify an otherwise valid larger image as permanently oversize.
        if remaining < MAX_FILE:
            status['state'] = 'batch_byte_budget'
            break
        reservation = MAX_FILE
        con.execute('UPDATE budget SET attempts=attempts+1 WHERE day=?', (day,))
        con.commit()
        used += 1
        result = reader(item['path'], reservation)
        status['attempted'] += 1
        status['daily_attempts'] = used
        amount = result.get('bytes', reservation)
        if type(amount) is not int or not 0 <= amount <= reservation:
            amount = reservation
            result = {'ready': False, 'reason': 'invalid_child_result'}
        status['bytes_read'] += amount
        if result.get('ready') is True:
            con.execute('UPDATE catalog SET done=?,retry=0 WHERE path=? AND revision=?',
                        (now(), item['path'], item['revision']))
            status['ready'] += 1
            errors = 0
        else:
            reason = result.get('reason', 'read_error')
            delay = 86400 if reason in ('missing', 'oversize', 'invalid_image', 'invalid_file') else 3600
            con.execute('UPDATE catalog SET done=0,retry=? WHERE path=? AND revision=?',
                        (now() + delay, item['path'], item['revision']))
            status['failed'] += 1
            status['last_error'] = reason
            errors = 0 if delay == 86400 else errors + 1
        if item['sweep']:
            set_meta(con, 'cursor', item['path'])
        con.commit()
        save()
        if errors >= 3:
            status['state'] = 'paused_errors'
            break
    else:
        status['state'] = 'batch_complete'
    status.update(total_ready=con.execute('SELECT count(*) FROM catalog WHERE done>0').fetchone()[0],
                  remaining=con.execute('SELECT count(*) FROM catalog WHERE done<=? AND retry<=?',
                                        (now() - REVISIT, now())).fetchone()[0])
    save()


@contextmanager
def locks(root):
    import fcntl
    handles = []
    try:
        for path, mode in ((root / 'lock', 'a'),
                           (Path('/var/lib/jellyfin-artwork-warm/lock'), 'r'),
                           (Path('/var/lib/jellyfin-poster-warm/lock'), 'r')):
            if mode == 'r' and not path.exists():
                continue
            handle = path.open(mode)
            handles.append(handle)
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield
    finally:
        for handle in reversed(handles):
            handle.close()


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--preflight', action='store_true')
    parser.add_argument('--plan', action='store_true')
    parser.add_argument('--max-files', type=int, default=MAX_FILES)
    parser.add_argument('--read', help=argparse.SUPPRESS)
    parser.add_argument('--read-limit', type=int, default=MAX_FILE, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.read is not None:
        if not 1 <= args.read_limit <= MAX_FILE:
            parser.error('Invalid read limit')
        print(json.dumps(read_image(args.read, args.read_limit)))
        return
    if not 1 <= args.max_files <= MAX_FILES:
        parser.error('max-files must be between 1 and 120')
    started = time.monotonic()
    status = {'state': 'running', 'attempted': 0, 'ready': 0, 'failed': 0, 'bytes_read': 0}
    ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)

    def save():
        status.update(updated=time.time(), elapsed=round(time.monotonic() - started, 2))
        temporary = ROOT / 'status.tmp'
        with temporary.open('w') as handle:
            os.chmod(temporary, 0o600)
            json.dump(status, handle)
        temporary.replace(ROOT / 'status.json')

    stage = 'mount_check'
    try:
        if not MOUNT.is_mount():
            raise OSError('Metadata mount unavailable')
        stage = 'cache_size'
        cache_size = int(subprocess.check_output(['du', '-s', '-B1', str(VFS_CACHE)],
                                                text=True, timeout=15).split()[0])
        reason = local_pressure(cache_size)
        stage = 'session_check'
        if sessions():
            reason = 'paused_playback'
        if args.preflight:
            print(json.dumps({'auth': True, 'pause_reason': reason, 'cache_bytes': cache_size,
                              'source_database': DB.is_file()}))
            return
        if args.plan:
            stage = 'catalog_read'
            catalog = source_catalog()
            print(json.dumps({'eligible_source_images': len(catalog), 'pause_reason': reason,
                              'max_files': args.max_files, 'daily_limit': DAILY_LIMIT,
                              'max_batch_bytes': MAX_BATCH_BYTES}))
            return
        stage = 'lock'
        with locks(ROOT):
            stage = 'state_open'
            with open_state(ROOT / 'progress.sqlite3') as con:
                status['total_ready'] = con.execute('SELECT count(*) FROM catalog WHERE done>0').fetchone()[0]
                if reason:
                    status['state'] = reason
                    save()
                    return
                if time.time() - float(meta(con, 'last_sync', '0')) >= SYNC_INTERVAL:
                    stage = 'catalog_read'
                    catalog = source_catalog()
                    stage = 'catalog_sync'
                    sync_catalog(con, catalog, time.time())
                stage = 'batch_select'
                entries = select_batch(con, time.time(), args.max_files)
                last_sessions = [time.monotonic()]

                def pressure():
                    value = local_pressure(cache_size + status['bytes_read'])
                    if value:
                        return value
                    if time.monotonic() - last_sessions[0] >= 10:
                        try:
                            if sessions():
                                return 'paused_playback'
                        except (OSError, ValueError):
                            return 'paused_health'
                        last_sessions[0] = time.monotonic()
                    return None

                stage = 'batch_read'
                process_batch(con, entries, pressure, status, save, max_files=args.max_files,
                              seconds=max(1, MAX_SECONDS - (time.monotonic() - started)))
    except BlockingIOError:
        status['state'] = 'paused_other_warmer'
        save()
    except (OSError, ValueError, sqlite3.Error, subprocess.SubprocessError) as error:
        status['state'] = 'paused_health'
        status.update(error_summary(stage, error))
        if args.preflight or args.plan:
            print(json.dumps(status))
            raise SystemExit(1)
        save()
    print(json.dumps(status), flush=True)


if __name__ == '__main__':
    main()
