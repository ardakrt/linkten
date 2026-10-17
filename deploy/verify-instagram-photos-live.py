"""Real shortcut API checks using a disposable account and no embedded key."""
import base64,hashlib,http.cookiejar,json,secrets,subprocess,sys,tempfile,time,urllib.error,urllib.request
from pathlib import Path
sys.path.insert(0,'/opt/video-downloader')
from accounts import Accounts
stage=Path('/home/opc/akis-instagram-photos')
store=Accounts('/var/lib/video-downloader/members.sqlite3')
email='photos-'+secrets.token_hex(6)+'@example.invalid';password=secrets.token_urlsafe(24)
uid=store.create(email,password,approved=True);token=store.rotate_shortcut(uid);keys=[]
client=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
base='https://video.ardakaratas.com.tr/indir/api/'
def req(path,body=None):
    headers={'Content-Type':'application/json'}
    if path.startswith('shortcut/'):headers['Authorization']='Bearer '+token
    request=urllib.request.Request(base+path,data=None if body is None else json.dumps(body).encode(),headers=headers)
    with client.open(request,timeout=30) as response:return json.load(response)
results=[]
try:
    req('login',dict(email=email,password=password))
    for kind,url in [('image','https://www.instagram.com/p/DedvoaAiS7y/'),('video','https://youtu.be/jNQXAC9IVRw')]:
        start=time.monotonic();body=dict(url=url,ios_compatible=True,include_photos=True)
        key=req('shortcut/inspect',body)['id'];keys.append(key);endpoint='shortcut/jobs/'+key
        deadline=time.monotonic()+180
        while time.monotonic()<deadline:
            data=req(endpoint)
            if data['status']=='error':
                log=Path('/var/lib/video-downloader')/key/'process.log'
                if log.exists():(stage/'live-error.log').write_bytes(log.read_bytes())
                raise RuntimeError(data.get('error'))
            if data['status']=='complete':break
            time.sleep(.3)
        else:raise TimeoutError('Live photo/video preparation timed out')
        assert data['media_type']==kind
        if kind=='image':
            assert data['image_count']==1 and len(data['items'])==1
            path=endpoint+'/items/0/file';mime='image/jpeg'
            assert req('shortcut/inspect',body)['id']==key
        else:path=endpoint+'/file';mime='video/mp4'
        try:
            urllib.request.urlopen(base+path,timeout=10)
        except urllib.error.HTTPError as error:assert error.code==401
        else:raise AssertionError('Anonymous file access must fail')
        with tempfile.TemporaryDirectory(prefix='live-proof-',dir=stage) as directory:
            target=Path(directory)/('image.jpg' if kind=='image' else 'video.mp4')
            request=urllib.request.Request(base+path,headers={'Authorization':'Bearer '+token})
            with client.open(request,timeout=30) as response:
                assert response.status==200 and response.headers.get_content_type()==mime
                target.write_bytes(response.read())
            transport_proof=None
            if kind=='image':
                payload=req(path+'?encoding=base64')
                decoded=base64.b64decode(payload['content_base64'],validate=True)
                assert decoded==target.read_bytes() and decoded[:3]==b'\xff\xd8\xff'
                assert payload['mime_type']=='image/jpeg' and payload['filename'].endswith('.jpg')
                transport_proof=dict(base64_roundtrip_matches_raw=True,sha256=hashlib.sha256(decoded).hexdigest())
            probe=json.loads(subprocess.check_output(['/opt/video-downloader/bin/ffprobe','-v','error',
                '-show_entries','stream=codec_type,codec_name,width,height:format=duration',
                '-of','json',str(target)],text=True))
            if kind=='image':assert probe['streams'][0]['codec_name']=='mjpeg'
            else:assert 18<float(probe['format']['duration'])<21
            row=dict(kind=kind,seconds=round(time.monotonic()-start,3),bytes=target.stat().st_size,probe=probe)
            if transport_proof:row['transport']=transport_proof
            results.append(row);print(json.dumps(row),flush=True)
    (stage/'live-proof.json').write_text(json.dumps(results))
finally:
    for key in keys:
        try:req('jobs/'+key+'/dismiss',{})
        except Exception:pass
    store.manage(uid,'delete')
    print('Disposable account, key and jobs removed',flush=True)
