"""Read recent Instagram status without URLs, members or credentials."""
import json,sqlite3
db=sqlite3.connect('file:/var/lib/video-downloader/jobs.sqlite3?mode=ro',uri=True)
jobs=[json.loads(row[0]) for row in db.execute('SELECT body FROM snapshots')]
db.close()
members=sqlite3.connect('file:/var/lib/video-downloader/members.sqlite3?mode=ro',uri=True)
for job in sorted((j for j in jobs if j.get('platform')=='Instagram'),key=lambda j:j.get('updated',0),reverse=True)[:3]:
    result={k:job.get(k) for k in ('id','status','phase','progress','error','ios_compatible','iphone_transcoded','updated')}
    row=members.execute('SELECT downloaded FROM job_metrics WHERE job_id=?',(job['id'],)).fetchone()
    result['file_request_recorded']=bool(row and row[0])
    print(json.dumps(result))
members.close()
