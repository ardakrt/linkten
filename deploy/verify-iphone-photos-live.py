"""Verify automatic best-quality preparation through the live shortcut API."""
import http.cookiejar,json,secrets,subprocess,sys,time,urllib.request
from pathlib import Path
sys.path.insert(0,'/opt/video-downloader')
from accounts import Accounts
store=Accounts('/var/lib/video-downloader/members.sqlite3')
email='shortcut41-'+secrets.token_hex(5)+'@example.invalid';password=secrets.token_urlsafe(24)
uid=store.create(email,password,approved=True);token=store.rotate_shortcut(uid);key=None
client=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
base='https://video.ardakaratas.com.tr/indir/api/'
target=Path('/home/opc/akis-shortcut41/live-test.mp4')
def req(path,body=None):
    headers={'Content-Type':'application/json'}
    if path.startswith('shortcut/'):headers['Authorization']='Bearer '+token
    request=urllib.request.Request(base+path,data=None if body is None else json.dumps(body).encode(),headers=headers)
    with client.open(request,timeout=30) as response:return json.load(response)
try:
    req('login',dict(email=email,password=password))
    key=req('shortcut/inspect',dict(url='https://youtu.be/jNQXAC9IVRw',ios_compatible=True))['id']
    endpoint='shortcut/jobs/'+key;deadline=time.monotonic()+300;previous=None
    while time.monotonic()<deadline:
        data=req(endpoint);status=data['status']
        if status!=previous:print(status,flush=True);previous=status
        if status=='error':raise RuntimeError(data.get('error'))
        if status=='complete':break
        time.sleep(.5)
    else:raise TimeoutError('Automatic preparation timed out')
    details=req('jobs/'+key)
    assert details['quality']=='best' and details['mode']=='video'
    request=urllib.request.Request(base+endpoint+'/file',headers={'Authorization':'Bearer '+token})
    with client.open(request,timeout=60) as response:
        assert response.status==200 and 'attachment' in response.headers.get('Content-Disposition','')
        target.write_bytes(response.read())
    result=subprocess.run(['/opt/video-downloader/bin/ffprobe','-v','error','-show_entries','format=duration','-of','default=nw=1:nk=1',str(target)],capture_output=True,text=True,check=True)
    assert 18<float(result.stdout)<21
    codecs=subprocess.check_output(['/opt/video-downloader/bin/ffprobe','-v','error','-show_entries','stream=codec_name,pix_fmt,codec_type','-of','json',str(target)],text=True)
    from ios_media import photos_compatible
    assert photos_compatible(json.loads(codecs)['streams'])
    print('H264/yuv420p and AAC verified',flush=True)
    print('LIVE PASS: no quality/download POST needed; best MP4 completed and authenticated file downloaded, full duration',result.stdout.strip(),flush=True)
finally:
    if key:
        try:req('jobs/'+key+'/dismiss',{})
        except Exception:pass
    store.manage(uid,'delete');target.unlink(missing_ok=True)
    print('Disposable account and test file removed',flush=True)
