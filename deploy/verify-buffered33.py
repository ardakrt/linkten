"""Disposable-member regression for the restored complete-file download flow."""
import http.cookiejar
import json
from pathlib import Path
import time
import urllib.error
import urllib.request

base='https://video.ardakaratas.com.tr/indir/api/'
creds=json.loads(Path('/run/akis-browser-smoke.json').read_text())
client=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
def req(path,body=None):
    request=urllib.request.Request(base+path,data=None if body is None else json.dumps(body).encode(),headers={'Content-Type':'application/json'})
    with client.open(request,timeout=25) as response:return json.load(response)
def wait(job,status):
    end=time.monotonic()+100
    while time.monotonic()<end:
        item=req('jobs/'+job)
        if item['status']==status:return item
        if item['status']=='error':raise RuntimeError(item['error'])
        time.sleep(.25)
    raise TimeoutError('Job did not finish')
req('login',dict(email=creds['email'],password=creds['password']))
job=req('inspect',dict(url='https://www.tiktok.com/@scout2015/video/6718335390845095173'))['id']
wait(job,'ready')
# A stale browser cannot re-enable the removed pipeline.
req('jobs/'+job+'/download',dict(quality='best',mode='video',progressive=True))
done=wait(job,'complete')
assert not done.get('progressive') and 'stream_ready' not in done
try:client.open(base+'jobs/'+job+'/stream')
except urllib.error.HTTPError as error:assert error.code==404
else:raise AssertionError('Removed stream route still exists')
with client.open(base+'jobs/'+job+'/file',timeout=30) as response:
    data=response.read()
    assert response.headers.get_content_type()=='video/mp4'
    assert 'attachment' in response.headers['Content-Disposition']
assert len(data)==done['size'] and len(data)>1000
print('LIVE PASS: full MP4 prepared and served; progressive request ignored; removed stream route returns 404')
