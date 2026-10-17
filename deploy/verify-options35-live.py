"""Disposable account: verify real clipped MP4/MP3, filenames and history reprepare."""
import http.cookiejar
import json
from pathlib import Path
import secrets
import subprocess
import sys
import time
import urllib.error
import urllib.request

sys.path.insert(0,'/opt/video-downloader')
from accounts import Accounts

store=Accounts('/var/lib/video-downloader/members.sqlite3')
email='options35-'+secrets.token_hex(5)+'@example.invalid'
password=secrets.token_urlsafe(24)
uid=store.create(email,password,approved=True)
base='https://video.ardakaratas.com.tr/indir/api/'
client=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
created=[]
def req(path,body=None):
    request=urllib.request.Request(base+path,data=None if body is None else json.dumps(body).encode(),headers={'Content-Type':'application/json'})
    try:
        with client.open(request,timeout=30) as response:return json.load(response)
    except urllib.error.HTTPError as error:
        raise RuntimeError(str(error.code)+' '+error.read().decode()) from error

def wait(key,status):
    deadline=time.monotonic()+180
    previous=None
    while time.monotonic()<deadline:
        job=req('jobs/'+key)
        if job['status']!=previous:print('Job',key[:8],job['status'],flush=True);previous=job['status']
        if job['status']==status:return job
        if job['status']=='error':raise RuntimeError(job.get('error'))
        time.sleep(.5)
    raise TimeoutError('Job timeout')

def verify_file(key,mode):
    ext='mp3' if mode=='audio' else 'mp4'
    target=Path('/home/opc/akis-features35-mbFlSBQT')/('verified-'+key+'.'+ext)
    with client.open(base+'jobs/'+key+'/file',timeout=30) as response:
        data=response.read()
        assert len(data)>1000
        assert 'Kesit%20denemesi' in response.headers['Content-Disposition']
        assert response.headers.get_content_type()==('audio/mpeg' if mode=='audio' else 'video/mp4')
    target.write_bytes(data)
    result=subprocess.run(['/opt/video-downloader/bin/ffprobe','-v','error','-show_entries','format=duration','-of','default=nw=1:nk=1',str(target)],capture_output=True,text=True,check=True)
    duration=float(result.stdout.strip())
    assert 3.5<=duration<=4.6, duration
    target.unlink()
    print('LIVE PASS:',ext,'named file,',len(data),'bytes, duration',duration,flush=True)

try:
    req('login',dict(email=email,password=password))
    key=req('inspect',{'url':'https://youtu.be/jNQXAC9IVRw'})['id'];created.append(key)
    ready=wait(key,'ready')
    heights=[q for q in ready['qualities'] if isinstance(q,int) and q<=720]
    quality=max(heights) if heights else 'best'
    try:req('jobs/'+key+'/download',dict(quality=quality,clip_start=0,clip_end=999))
    except RuntimeError as error:assert str(error).startswith('400 ')
    else:raise AssertionError('Invalid clip accepted')
    req('jobs/'+key+'/download',dict(quality=quality,mode='video',download_name='Kesit denemesi',clip_start='00:02',clip_end='00:06'))
    done=wait(key,'complete');verify_file(key,'video')
    row=next(row for row in req('history')['items'] if row['job_id']==key)
    assert row['clip_start']==2 and row['clip_end']==6 and row['download_name']=='Kesit denemesi'
    req('jobs/'+key+'/dismiss',{})
    row=next(row for row in req('history')['items'] if row['job_id']==key);assert not row['available']
    again=req('history/'+key+'/prepare',{})['id'];created.append(again)
    repeated=wait(again,'complete')
    assert (repeated['quality'],repeated['mode'],repeated['clip_start'],repeated['clip_end'],repeated['download_name'])==(quality,'video',2,6,'Kesit denemesi')
    verify_file(again,'video')
    print('LIVE PASS: removed source recreated from persistent history with identical quality/name/clip',flush=True)
    audio=req('inspect',dict(url='https://youtu.be/jNQXAC9IVRw',quality=192,mode='audio',download_name='Kesit denemesi',clip_start=2,clip_end=6))['id'];created.append(audio)
    wait(audio,'complete');verify_file(audio,'audio')
    print('LIVE PASS: clip validation, MP4, MP3 and history restoration',flush=True)
finally:
    for key in created:
        try:req('jobs/'+key+'/dismiss',{})
        except Exception:pass
    store.manage(uid,'delete')
    print('Disposable account removed',flush=True)
