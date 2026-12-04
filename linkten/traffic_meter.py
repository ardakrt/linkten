"""Read byte counts only; nginx never logs cookies or query bodies here."""
import hashlib
import re
import sqlite3
from pathlib import Path

LOG=Path('/var/log/nginx/akis-downloads.bytes')
DB=Path('/var/lib/video-downloader/members.sqlite3')
PATTERN=re.compile(rb'^(\d+(?:\.\d+)?) (200|206|302) (\d+) GET (?:/indir)?/api/(?:shortcut/)?jobs/([a-f0-9]{32})/(?:file|archive)(?:\?[^\s]*)?\s*$')

def consume(log=LOG,database=DB):
    if not log.exists():return
    db=sqlite3.connect(str(database),timeout=15)
    db.execute('PRAGMA busy_timeout=5000')
    db.execute('PRAGMA journal_mode=WAL')
    db.execute('PRAGMA synchronous=NORMAL')
    db.execute('PRAGMA temp_store=MEMORY')
    db.execute('PRAGMA foreign_keys=ON')
    checkpoint=db.execute('SELECT inode,offset FROM traffic_checkpoint WHERE source=?',(str(log),)).fetchone()
    current=str(log.stat().st_ino)
    paths=[]
    if checkpoint and checkpoint[0]!=current:
        rotated=Path(str(log)+'.1')
        if rotated.exists() and str(rotated.stat().st_ino)==checkpoint[0]:paths.append((rotated,checkpoint[1]))
    paths.append((log,checkpoint[1] if checkpoint and checkpoint[0]==current else 0))
    member_cache={}
    with db:
        for path,offset in paths:
            stat=path.stat();inode=str(stat.st_ino)
            if offset>stat.st_size:offset=0
            with path.open('rb') as stream:
                stream.seek(offset);limit=offset+2*1024*1024
                while stream.tell()<limit:
                    position=stream.tell();line=stream.readline()
                    if not line:break
                    if not line.endswith(b'\n'):
                        stream.seek(position);break
                    match=PATTERN.match(line)
                    if not match:continue
                    stamp,status,size,job_id=match.groups();job_id=job_id.decode()
                    if job_id not in member_cache:
                        member=db.execute('SELECT member_id FROM job_metrics WHERE job_id=?',(job_id,)).fetchone()
                        if not member:member=db.execute('SELECT member_id FROM download_history WHERE job_id=?',(job_id,)).fetchone()
                        member_cache[job_id]=member[0] if member else None
                    member_id=member_cache[job_id]
                    if member_id:
                        event=hashlib.sha256((inode+':'+str(position)+':').encode()+line).hexdigest()
                        db.execute('INSERT OR IGNORE INTO transfer_events VALUES (?,?,?,?,?)',(event,member_id,job_id,int(size),float(stamp)))
                end=stream.tell()
            db.execute('INSERT OR REPLACE INTO traffic_checkpoint VALUES (?,?,?)',(str(log),inode,end))
            if end<stat.st_size:break
    db.close()

if __name__=='__main__':consume()
