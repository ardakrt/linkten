"""Read recent failing platform jobs without printing media URLs or tokens."""
import json,re,sqlite3,time
from pathlib import Path
db=sqlite3.connect('file:/var/lib/video-downloader/jobs.sqlite3?mode=ro',uri=True)
rows=[json.loads(r[0]) for r in db.execute('SELECT body FROM snapshots')]
for job in sorted(rows,key=lambda j:j.get('updated',0),reverse=True)[:30]:
    if job.get('platform') not in ('YouTube','TikTok'):continue
    result={k:job.get(k) for k in ('id','platform','status','phase','ios_compatible','quality','timings')}
    result['error']=re.sub(r'https?://\S+','[URL]',str(job.get('error','')))
    log=Path('/var/lib/video-downloader')/job['id']/'process.log'
    if job['status']=='error' and log.exists():
        lines=[s for s in log.read_text(errors='replace').splitlines() if any(t in s.lower() for t in ('error','warning','failed','unavailable','403','429'))]
        result['diagnostic']=re.sub(r'https?://\S+','[URL]','\n'.join(lines[-5:]))
    print(json.dumps(result))
