"""Authenticated public-origin bytes must arrive before the job completes."""
import hashlib
import http.cookiejar
import json
from pathlib import Path
import time
import urllib.request

base='https://video.ardakaratas.com.tr/indir/api/'
creds=json.loads(Path('/run/akis-browser-smoke.json').read_text())
client=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

def req(path,body=None):
    request=urllib.request.Request(base+path,data=None if body is None else json.dumps(body).encode(),headers={'Content-Type':'application/json'})
    with client.open(request,timeout=25) as response:return json.load(response)

req('login',dict(email=creds['email'],password=creds['password']))
job=req('inspect',dict(url='https://www.tiktok.com/@scout2015/video/6718335390845095173'))['id']
deadline=time.monotonic()+100
while time.monotonic()<deadline:
    item=req('jobs/'+job)
    if item['status']=='ready':break
    if item['status']=='error':raise RuntimeError(item['error'])
    time.sleep(.1)
else:raise TimeoutError('Inspection timed out')
req('jobs/'+job+'/download',dict(quality='best',mode='video',progressive=True))
started=time.monotonic()
while time.monotonic()-started<100:
    item=req('jobs/'+job)
    if item.get('stream_ready'):break
    if item['status'] in ('complete','error'):raise RuntimeError('No progressive window: '+item['status'])
    time.sleep(.05)
else:raise TimeoutError('Preparation timed out')
with client.open(base+'jobs/'+job+'/stream',timeout=30) as response:
    first=response.read(1024)
    state=req('jobs/'+job)['status']
    early=time.monotonic()-started
    assert first and state=='downloading',state
    received=first+response.read()
assert req('jobs/'+job)['status']=='complete'
with client.open(base+'jobs/'+job+'/file',timeout=30) as response:finished=response.read()
assert hashlib.sha256(received).digest()==hashlib.sha256(finished).digest()
Path('/run/akis-stream32-job').write_text(job)
print(json.dumps(dict(public_origin=True,first_bytes_seconds=round(early,2),status_at_first_bytes=state,
    bytes=len(received),matches_finished_file=True,job=job)),flush=True)
