"""Read-only recent photo-file diagnostics; no user URLs or credentials printed."""
import json, sqlite3, subprocess
from pathlib import Path
db=sqlite3.connect('file:/var/lib/video-downloader/jobs.sqlite3?mode=ro',uri=True)
rows=[json.loads(row[0]) for row in db.execute('SELECT body FROM snapshots')]
rows=[r for r in rows if r.get('media_type')=='image']
for row in sorted(rows,key=lambda r:r.get('created',0),reverse=True)[:5]:
    items=[]
    for item in row.get('items',[]):
        path=Path('/var/lib/video-downloader')/row['id']/('photo-'+str(item['index'])+'.jpg')
        result=dict(index=item['index'],exists=path.is_file())
        if path.is_file():
            with path.open('rb') as stream: result['magic']=stream.read(12).hex()
            result['bytes']=path.stat().st_size
            result['probe']=json.loads(subprocess.check_output(['/opt/video-downloader/bin/ffprobe','-v','error','-show_entries','stream=codec_name,width,height','-of','json',str(path)],text=True))
        items.append(result)
    print(json.dumps(dict(id=row['id'],status=row['status'],items=items)))
