"""Disposable-member smoke test, using credentials created by browser-member.py."""
import http.cookiejar,json,time,urllib.request,urllib.error,sys
from pathlib import Path
creds=json.loads(Path('/run/akis-browser-smoke.json').read_text())
base='https://video.ardakaratas.com.tr/indir/api/'
client=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
def req(path,body=None):
    request=urllib.request.Request(base+path,data=json.dumps(body).encode() if body is not None else None,headers={'Content-Type':'application/json'})
    with client.open(request,timeout=25) as response:return json.load(response)
req('login',dict(email=creds['email'],password=creds['password']))
job=req('inspect',dict(url=sys.argv[1] if len(sys.argv)>1 else 'https://youtu.be/jNQXAC9IVRw'))['id']
def wait(path,key,expected,seconds=110):
    end=time.monotonic()+seconds
    while time.monotonic()<end:
        data=req(path)
        if data[key]==expected:return data
        if data[key] in ('error','cancelled'):raise RuntimeError(data.get('error') or data[key])
        time.sleep(1)
    raise TimeoutError('Live check timed out')
data=wait('jobs/'+job,'status','ready')
assert data['estimates']['audio']['192']>0
req('jobs/'+job+'/preview',{})
wait('jobs/'+job+'/preview','status','ready')
with client.open(base+'jobs/'+job+'/preview/file',timeout=15) as response:
    audio=response.read();assert response.headers.get_content_type()=='audio/mpeg' and len(audio)>1000
assert not req('history')['items']
assert req('jobs/'+job)['status']=='ready'
Path('/run/akis-feature30-job').write_text(job)
print('LIVE PASS: source estimates, 15-second authenticated audio sample; source job remains ready; no download-history side effect')
for query in ('period=today&kind=audio&tz=-180','period=7&platform=YouTube&q=zoo','period=30&kind=video'):
    assert isinstance(req('history?'+query)['items'],list)
print('LIVE PASS: composed history filters')
