"""Verify a disposable member's real job list through a scoped idle restart."""
import http.cookiejar
import json
from pathlib import Path
import subprocess
import time
import urllib.request

credential=json.loads(Path('/tmp/glass-smoke.local').read_text(encoding='utf-8-sig'))
base='https://video.ardakaratas.com.tr/indir/'
client=urllib.request.build_opener(urllib.request.ProxyHandler({}),urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
def call(path,body=None):
    req=urllib.request.Request(base+'api/'+path,data=json.dumps(body).encode() if body is not None else None,
        headers={'Content-Type':'application/json','Origin':'https://video.ardakaratas.com.tr'})
    with client.open(req,timeout=15) as response:return json.load(response)
call('login',dict(email=credential['email'],password=credential['password']))
before=call('jobs')['items'];assert len(before)>=1
key=Path('/etc/video-downloader-members.key').read_text().strip()
req=urllib.request.Request('http://127.0.0.1:8188/internal/video-statistics',headers={'X-Members-Key':key})
with urllib.request.urlopen(req) as response:health=json.load(response)['health']
assert health['active']==0 and health['queue']==0,'Active work exists; restart skipped.'
subprocess.run(['systemctl','restart','video-downloader.service'],check=True)
for _ in range(30):
    try:after=call('jobs')['items'];break
    except Exception:time.sleep(.25)
else:raise AssertionError('Service did not return')
assert {j['id']:j['status'] for j in before}=={j['id']:j['status'] for j in after}
print(json.dumps(dict(idle_restart_list_restored=True,owned_results_preserved=len(after))))
