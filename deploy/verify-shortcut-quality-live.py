"""Live inspect -> select -> download -> file checks on prior failed URLs.

Uses a disposable account, never prints tokens or user media URLs.
"""
import base64,http.cookiejar,json,secrets,sqlite3,subprocess,sys,tempfile,time,urllib.request
from pathlib import Path
sys.path.insert(0,'/opt/video-downloader')
from accounts import Accounts
stage=Path('/home/opc/akis-quality-deploy')
db=sqlite3.connect('file:/var/lib/video-downloader/jobs.sqlite3?mode=ro',uri=True)
old={r[0]:json.loads(r[1]) for r in db.execute('SELECT id,body FROM snapshots')}
store=Accounts('/var/lib/video-downloader/members.sqlite3')
email='quality-'+secrets.token_hex(6)+'@example.invalid';password=secrets.token_urlsafe(24)
uid=store.create(email,password,approved=True);token=store.rotate_shortcut(uid);keys=[];proof=[]
client=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
base='https://video.ardakaratas.com.tr/indir/api/'
def req(path,body=None):
    headers={'Content-Type':'application/json'}
    if path.startswith('shortcut/'):headers['Authorization']='Bearer '+token
    request=urllib.request.Request(base+path,data=None if body is None else json.dumps(body).encode(),headers=headers)
    with client.open(request,timeout=30) as response:return json.load(response)
try:
    req('login',dict(email=email,password=password))
    cases=[('TikTok',old['ee7bdeb9c258cf91facf78ad0216d454']['url'],'720p'),
           ('YouTube',old['7477357e071d5601ea341887a2e06bfd']['url'],'360p'),
           ('Instagram photo','https://www.instagram.com/p/DedvoaAiS7y/',None)]
    for platform,url,quality in cases:
        started=time.monotonic();selected=False
        key=req('shortcut/inspect',dict(url=url,ios_compatible=True,include_photos=True,select_quality=True))['id']
        keys.append(key);endpoint='shortcut/jobs/'+key;deadline=time.monotonic()+360
        while time.monotonic()<deadline:
            data=req(endpoint)
            if data['status']=='error':raise RuntimeError(platform+': '+data.get('error',''))
            if data['status']=='ready' and not selected:
                assert quality is not None,'Photo unexpectedly needs quality selection'
                assert data['choices'][0]=='En yüksek kalite'
                if platform=='TikTok':quality=data['choices'][-1]
                assert quality in data['choices']
                print(json.dumps(dict(platform=platform,stage='quality menu',choices=data['choices'],selected=quality)),flush=True)
                assert req(endpoint+'/download',dict(quality=quality))['ok'];selected=True
            if data['status']=='complete':break
            time.sleep(.5)
        else:raise TimeoutError(platform+' timed out')
        if quality:
            assert selected
            request=urllib.request.Request(base+endpoint+'/file',headers={'Authorization':'Bearer '+token})
            with tempfile.TemporaryDirectory(prefix='proof-',dir=stage) as directory:
                target=Path(directory)/'video.mp4'
                with client.open(request,timeout=60) as response:
                    assert response.headers.get_content_type()=='video/mp4';target.write_bytes(response.read())
                probe=json.loads(subprocess.check_output(['/opt/video-downloader/bin/ffprobe','-v','error','-show_entries',
                      'stream=codec_type,codec_name,width,height:format=duration','-of','json',str(target)],text=True))
                video=next(s for s in probe['streams'] if s['codec_type']=='video');assert video['codec_name']=='h264'
                assert video['height']<=int(quality[:-1]);size=target.stat().st_size
            result=dict(platform=platform,quality=quality,seconds=round(time.monotonic()-started,2),bytes=size,probe=probe)
        else:
            assert not selected and data['media_type']=='image'
            payload=req(endpoint+'/items/0/file?encoding=base64')
            content=base64.b64decode(payload['content_base64'],validate=True);assert content[:3]==b'\xff\xd8\xff'
            result=dict(platform=platform,seconds=round(time.monotonic()-started,2),bytes=len(content),no_quality_prompt=True)
        proof.append(result);print(json.dumps(result),flush=True)
    (stage/'live-proof.json').write_text(json.dumps(proof,indent=2))
finally:
    for key in keys:
        try:
            state=req('shortcut/jobs/'+key)
            if state['status'] in ('queued','inspecting','downloading'):req('jobs/'+key+'/cancel',{})
            else:req('jobs/'+key+'/dismiss',{})
        except Exception:pass
    store.manage(uid,'delete')
    print('Disposable account and key removed',flush=True)
