"""Read byte counts only; nginx never logs cookies or query bodies here."""
import hashlib
import re
import sqlite3
from pathlib import Path

LOG = Path('/var/log/nginx/akis-downloads.bytes')
DB = Path('/var/lib/video-downloader/members.sqlite3')
PATTERN = re.compile(
    rb'^(\d+(?:\.\d+)?) (200|206|302) (\d+) GET '
    rb'(?:/indir)?(?:'
    rb'/api/(?:shortcut/)?jobs/([a-f0-9]{32})/(?:file|archive|items/\d+/file|preview/file)'
    rb'|/s/([A-Za-z0-9_-]{12,80})/file'
    rb'|/api/queue/archive'
    rb')(?:\?([^\s]*))?\s*$'
)
_ARCHIVE_IDS_RE = re.compile(rb'(?:^|&)ids=([a-f0-9]{32})(?:[,&%]|$)')


def consume(log=LOG, database=DB, jobs_database=None):
    log = Path(log)
    database = Path(database)
    if not log.exists():
        return
    jobs_db_path = Path(jobs_database) if jobs_database is not None else database.with_name('jobs.sqlite3')
    db = sqlite3.connect(str(database), timeout=15)
    jobs_db = None
    try:
        db.execute('PRAGMA busy_timeout=5000')
        db.execute('PRAGMA journal_mode=WAL')
        db.execute('PRAGMA synchronous=NORMAL')
        db.execute('PRAGMA temp_store=MEMORY')
        db.execute('PRAGMA foreign_keys=ON')
        if jobs_db_path.is_file():
            try:
                jobs_db = sqlite3.connect(str(jobs_db_path), timeout=5)
                jobs_db.execute('PRAGMA busy_timeout=3000')
            except sqlite3.Error:
                jobs_db = None
        checkpoint = db.execute('SELECT inode,offset FROM traffic_checkpoint WHERE source=?', (str(log),)).fetchone()
        current = str(log.stat().st_ino)
        paths = []
        if checkpoint and checkpoint[0] != current:
            rotated = Path(str(log) + '.1')
            if rotated.exists() and str(rotated.stat().st_ino) == checkpoint[0]:
                paths.append((rotated, checkpoint[1]))
        paths.append((log, checkpoint[1] if checkpoint and checkpoint[0] == current else 0))
        member_cache = {}
        share_cache = {}
        with db:
            for path, offset in paths:
                stat = path.stat()
                inode = str(stat.st_ino)
                if offset > stat.st_size:
                    offset = 0
                with path.open('rb') as stream:
                    stream.seek(offset)
                    limit = offset + 2 * 1024 * 1024
                    while stream.tell() < limit:
                        position = stream.tell()
                        line = stream.readline()
                        if not line:
                            break
                        if not line.endswith(b'\n'):
                            stream.seek(position)
                            break
                        match = PATTERN.match(line)
                        if not match:
                            continue
                        stamp, status, size, job_bytes, share_bytes, query_bytes = match.groups()
                        job_id = None
                        member_id = None
                        if job_bytes:
                            job_id = job_bytes.decode()
                        elif share_bytes:
                            token = share_bytes.decode()
                            if token not in share_cache:
                                resolved = (None, None)
                                if jobs_db is not None:
                                    try:
                                        srow = jobs_db.execute(
                                            'SELECT job_id, owner FROM share_links WHERE token=?',
                                            (token,),
                                        ).fetchone()
                                        if srow:
                                            s_jid, s_owner = srow[0], str(srow[1] or '')
                                            s_mid = s_owner.removeprefix('member:') if s_owner.startswith('member:') else None
                                            resolved = (s_jid, s_mid)
                                    except sqlite3.Error:
                                        pass
                                share_cache[token] = resolved
                            job_id, member_id = share_cache[token]
                        elif query_bytes:
                            id_match = _ARCHIVE_IDS_RE.search(query_bytes)
                            if id_match:
                                job_id = id_match.group(1).decode()
                        if not job_id:
                            continue
                        if not member_id:
                            if job_id not in member_cache:
                                member = db.execute('SELECT member_id FROM job_metrics WHERE job_id=?', (job_id,)).fetchone()
                                if not member:
                                    member = db.execute('SELECT member_id FROM download_history WHERE job_id=?', (job_id,)).fetchone()
                                member_cache[job_id] = member[0] if member else None
                            member_id = member_cache[job_id]
                        if member_id:
                            event = hashlib.sha256((inode + ':' + str(position) + ':').encode() + line).hexdigest()
                            try:
                                db.execute(
                                    'INSERT OR IGNORE INTO transfer_events VALUES (?,?,?,?,?)',
                                    (event, member_id, job_id, int(size), float(stamp)),
                                )
                            except sqlite3.IntegrityError:
                                pass
                    end = stream.tell()
                db.execute('INSERT OR REPLACE INTO traffic_checkpoint VALUES (?,?,?)', (str(log), inode, end))
                if end < stat.st_size:
                    break
    finally:
        if jobs_db is not None:
            jobs_db.close()
        db.close()

if __name__=='__main__':consume()
