import json,urllib.request
from pathlib import Path
key=Path('/etc/video-downloader-members.key').read_text().strip()
req=urllib.request.Request('http://127.0.0.1:8188/internal/video-statistics',headers={'X-Members-Key':key})
with urllib.request.urlopen(req) as r:data=json.load(r)
assert data['health']['worker_alive']
print(json.dumps({'health':data['health'],'platforms':data['platforms']}))
