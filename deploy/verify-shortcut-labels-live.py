"""Live portrait label -> height selector -> downloaded pixels verification."""
import http.cookiejar,json,secrets,sqlite3,subprocess,sys,tempfile,time,urllib.request
from pathlib import Path
sys.path.insert(0,'/opt/video-downloader')
from accounts import Accounts
stage=Path('/home/opc/akis-shortcut-labels')
db=sqlite3.connect('file:/var/lib/video-downloader/jobs.sqlite3?mode=ro',uri=True)
url=json.loads(db.execute('SELECT body FROM snapshots WHERE id=?',('ee7bdeb9c258cf91facf78ad0216d454',)).fetchone()[0])['url']
store=Accounts('/var/lib/video-downloader/members.sqlite3')
email='labels-'+secrets.token_hex(6)+'@example.invalid';password=secrets.token_urlsafe(24)
uid=store.create(email,password,approved=True);token=store.rotate_shortcut(uid);key=None
client=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
base='https://video.ardakaratas.com.tr/indir/api/'
def req(path,body=None):
    headers={'Content-Type':'application/json'}
    if path.startswith('shortcut/'):headers['Authorization']='Bearer '+token
    with client.open(urllib.request.Request(base+path,data=None if body is None else json.dumps(body).encode(),headers=headers),timeout=30) as response:return json.load(response)
try:
    req('login',dict(email=email,password=password))
    key=req('shortcut/inspect',dict(url=url,ios_compatible=True,include_photos=True,select_quality=True))['id']
    endpoint='shortcut/jobs/'+key;selected=False;started=time.monotonic();choices=None
    while time.monotonic()-started<90:
        data=req(endpoint)
        if data['status']=='error':raise RuntimeError(data.get('error'))
        if data['status']=='ready' and not selected:
            choices=data['choices'];assert '720p' in choices and '1280p' not in choices
            assert req(endpoint+'/download',dict(quality='720p'))['ok'];selected=True
        if data['status']=='complete':break
        time.sleep(.3)
    else:raise TimeoutError('Portrait test timed out')
    with tempfile.TemporaryDirectory(prefix='proof-',dir=stage) as directory:
        target=Path(directory)/'video.mp4'
        with client.open(urllib.request.Request(base+endpoint+'/file',headers={'Authorization':'Bearer '+token}),timeout=30) as response:target.write_bytes(response.read())
        probe=json.loads(subprocess.check_output(['/opt/video-downloader/bin/ffprobe','-v','error','-show_entries','stream=codec_type,codec_name,width,height','-of','json',str(target)],text=True))
        video=next(s for s in probe['streams'] if s['codec_type']=='video')
        assert video['width']==720 and video['height']==1280 and video['codec_name']=='h264'
    proof=dict(choices=choices,selected='720p',probe=probe,seconds=round(time.monotonic()-started,2),physical_iphone_tested=False)
    (stage/'live-proof.json').write_text(json.dumps(proof,indent=2));print(json.dumps(proof),flush=True)
finally:
    if key:
        try:
            status=req('shortcut/jobs/'+key)['status']
            req('jobs/'+key+('/cancel' if status in ('queued','inspecting','downloading') else '/dismiss'),{})
        except Exception:pass
    store.manage(uid,'delete');print('Disposable account and key removed',flush=True)
