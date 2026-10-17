"""Exercise web and iPhone profiles on the same reel with a disposable account."""
import http.cookiejar,json,secrets,subprocess,sys,tempfile,time,urllib.request
from pathlib import Path
sys.path.insert(0,'/opt/video-downloader')
from accounts import Accounts
from ios_media import photos_compatible,inspect_streams
stage=Path('/home/opc/akis-iphone-throughput')
source=json.loads(Path('/var/lib/video-downloader/71658da81a675f0794a55ff9d08e6a24/source.info.json').read_text())
url=source['webpage_url']
store=Accounts('/var/lib/video-downloader/members.sqlite3')
email='throughput-'+secrets.token_hex(6)+'@example.invalid';password=secrets.token_urlsafe(24)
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
    for ios in ((True,) if '--iphone-only' in sys.argv else (False,True)):
        start=time.monotonic()
        key=req('shortcut/inspect',dict(url=url,ios_compatible=ios))['id'];keys.append(key)
        endpoint='shortcut/jobs/'+key;deadline=time.monotonic()+300;previous=None
        while time.monotonic()<deadline:
            data=req(endpoint)
            if data['status']!=previous:
                previous=data['status'];print(json.dumps(dict(ios=ios,status=previous)),flush=True)
            if data['status']=='error':raise RuntimeError(data.get('error'))
            if data['status']=='complete':break
            time.sleep(.5)
        else:raise TimeoutError('Live job timed out')
        prepared=round(time.monotonic()-start,3);details=req('jobs/'+key)
        assert details['quality']=='best' and details['mode']=='video'
        request=urllib.request.Request(base+endpoint+'/file',headers={'Authorization':'Bearer '+token})
        transfer=time.monotonic()
        with tempfile.TemporaryDirectory(prefix='live-proof-',dir=stage) as directory:
            target=Path(directory)/'video.mp4'
            with client.open(request,timeout=60) as response,target.open('wb') as file:
                assert response.status==200 and 'attachment' in response.headers.get('Content-Disposition','')
                while block:=response.read(1024*1024):file.write(block)
            transfer=round(time.monotonic()-transfer,3)
            probe=json.loads(subprocess.check_output(['/opt/video-downloader/bin/ffprobe','-v','error','-show_entries',
                'stream=codec_type,codec_name,width,height,r_frame_rate,nb_frames:format=duration',
                '-of','json',str(target)],text=True))
            video=next(s for s in probe['streams'] if s['codec_type']=='video')
            assert (video['width'],video['height'],video['r_frame_rate'],video['nb_frames'])==(1080,1920,'60/1','3320')
            assert abs(float(probe['format']['duration'])-55.335011)<0.1
            if ios:assert photos_compatible(inspect_streams(target,'/opt/video-downloader/bin'))
            row=dict(ios=ios,prepared_seconds=prepared,server_file_get_seconds=transfer,
                bytes=target.stat().st_size,streams=probe,timings=details.get('timings'))
            results.append(row);print(json.dumps(row),flush=True)
    (stage/('live-iphone-proof.json' if '--iphone-only' in sys.argv else 'live-proof.json')).write_text(json.dumps(results))
finally:
    for key in keys:
        try:req('jobs/'+key+'/dismiss',{})
        except Exception:pass
    store.manage(uid,'delete')
    print('Disposable account and jobs removed',flush=True)
