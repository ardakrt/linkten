"""Read only one job's non-sensitive diagnostic fields."""
import json
import sqlite3

job_id = 'd641600604fa8fe6a9ae13f03cc0fb7b'
db = sqlite3.connect('file:/var/lib/video-downloader/jobs.sqlite3?mode=ro', uri=True)
row = db.execute('SELECT body FROM snapshots WHERE id=?', (job_id,)).fetchone()
if row:
    job = json.loads(row[0])
    print(json.dumps({k:job.get(k) for k in ('id','status','error','progress','quality','mode')},ensure_ascii=False))
else:
    print('No persisted snapshot (may have expired).')
db.close()
