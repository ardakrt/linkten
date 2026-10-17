"""Real private preview, HTTP Range and subsequent clipped download, disposable member."""
import http.cookiejar,json,secrets,subprocess,sys,time,urllib.request
from pathlib import Path
sys.path.insert(0,'/opt/video-downloader')
from accounts import Accounts

store=Accounts('/var/lib/video-downloader/members.sqlite3')
email='preview37-'+secrets.token_hex(5)+'@example.invalid';password=secrets.token_urlsafe(24)
uid=store.create(email,password,approved=True);key=None
client=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
base='https://video.ardakaratas.com.tr/indir/api/'
def req(path,body=None):
    request=urllib.request.Request(base+path,data=None if body is None else json.dumps(body).encode(),headers={'Content-Type':'application/json'})
    with client.open(request,timeout=30) as response:return json.load(response)
def wait(path,target):
    deadline=time.monotonic()+300;previous=None
    while time.monotonic()<deadline:
        data=req(path);status=data['status']
        if status!=previous:print(path.split('/')[-1],status,flush=True);previous=status
        if status==target:return data
        if status=='error':raise RuntimeError(data.get('error'))
        time.sleep(.5)
    raise TimeoutError('Preview timeout')
def probe(path):
    result=subprocess.run(['/opt/video-downloader/bin/ffprobe','-v','error','-show_streams','-show_format','-of','json',str(path)],capture_output=True,text=True,check=True)
    return json.loads(result.stdout)
try:
    req('login',dict(email=email,password=password))
    key=req('inspect',dict(url='https://youtu.be/jNQXAC9IVRw'))['id'];source=wait('jobs/'+key,'ready')
    endpoint='jobs/'+key+'/video-preview'
    req(endpoint,{})
    wait(endpoint,'ready')
    with client.open(base+endpoint+'/file',timeout=30) as response:
        data=response.read();assert response.headers.get_content_type()=='video/mp4';assert 'attachment' not in response.headers.get('Content-Disposition','')
    target=Path('/home/opc/akis-preview37-GP97uh4S/live-preview.mp4');target.write_bytes(data)
    info=probe(target);length=float(info['format']['duration']);assert abs(length-source['duration'])<=2
    assert next(s for s in info['streams'] if s['codec_type']=='video')['codec_name']=='h264'
    request=urllib.request.Request(base+endpoint+'/file',headers={'Range':'bytes=0-1023'})
    with client.open(request,timeout=30) as response:
        assert response.status==206 and len(response.read())==1024
    assert req('history')['items']==[]
    print('LIVE PASS: full H264 preview',len(data),'bytes, duration',length,'HTTP Range 206, no history side effect',flush=True)
    req('jobs/'+key+'/download',dict(quality='best',mode='video',clip_start=2,clip_end=6))
    wait('jobs/'+key,'complete')
    with client.open(base+'jobs/'+key+'/file',timeout=30) as response:target.write_bytes(response.read())
    assert abs(float(probe(target)['format']['duration'])-4)<.5
    target.unlink()
    print('LIVE PASS: ordinary clipped MP4 still downloads after preview',flush=True)
finally:
    if key:
        try:req('jobs/'+key+'/dismiss',{})
        except Exception:pass
    store.manage(uid,'delete');print('Disposable preview test account removed',flush=True)
