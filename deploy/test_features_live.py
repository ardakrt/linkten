"""Live smoke using an existing disposable test member from /tmp/glass-smoke.local."""
import http.cookiejar
import json
from pathlib import Path
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request

BASE='https://video.ardakaratas.com.tr/indir/'
DASH='https://dashboard.ardakaratas.com.tr'
credential=json.loads(Path('/tmp/glass-smoke.local').read_text(encoding='utf-8-sig'))
user=urllib.request.build_opener(urllib.request.ProxyHandler({}),urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
admin=urllib.request.build_opener(urllib.request.ProxyHandler({}),urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

def call(path,body=None,raw=False,headers=None,opener=user):
    url=path if path.startswith('http') else BASE+path
    extra={'Origin':'https://'+urllib.parse.urlsplit(url).netloc}
    if body is not None:extra['Content-Type']='application/json'
    extra.update(headers or {})
    request=urllib.request.Request(url,data=json.dumps(body).encode() if body is not None else None,headers=extra)
    try:
        with opener.open(request,timeout=25) as response:
            data=response.read();return response.status,data if raw else json.loads(data),response.headers
    except urllib.error.HTTPError as error:
        data=error.read();return error.code,data if raw else json.loads(data),error.headers

def wait(key,statuses,timeout=100):
    until=time.monotonic()+timeout
    while time.monotonic()<until:
        code,job,_=call('api/jobs/'+key);assert code==200,code
        if job['status'] in statuses:return job
        if job['status']=='error':raise AssertionError(job['error'])
        time.sleep(.2)
    raise AssertionError('Job timeout: '+job['status'])

results={}
assert call('api/login',dict(email=credential['email'],password=credential['password']))[0]==200
urls=['https://www.youtube.com/watch?v=jNQXAC9IVRw','https://www.youtube.com/watch?v=zExseVP7C6o']
code,data,_=call('api/batch',{'urls':urls});assert code==202,code
keys=[item['id'] for item in data['items']]
first=wait(keys[0],['ready']);second=wait(keys[1],['ready'])
assert first['estimates']['video'] and second['estimates']['audio']['192']>0
results['batch_inspection_and_estimates']=True
assert call('api/jobs/'+keys[0]+'/download',{'quality':240,'mode':'video'})[0]==202
assert call('api/jobs/'+keys[1]+'/download',{'quality':1080,'mode':'video'})[0]==202
first=wait(keys[0],['complete'])
wait(keys[1],['downloading'])
assert call('api/jobs/'+keys[1]+'/cancel',{})[0]==202
wait(keys[1],['cancelled'])
assert not (Path('/var/lib/video-downloader')/keys[1]).exists()
results['running_download_cancelled_and_partials_removed']=True
code,content,headers=call('api/jobs/'+keys[0]+'/file',raw=True,headers={'Range':'bytes=0-1023'})
assert code==206 and len(content)==1024 and headers.get_content_type()=='video/mp4'
results['mp4_nginx_range']=code
code,data,_=call('api/inspect',{'url':urls[0]});assert code==202,code
audio_key=data['id'];wait(audio_key,['ready'])
assert call('api/jobs/'+audio_key+'/download',{'mode':'audio','quality':192})[0]==202
audio=wait(audio_key,['complete']);assert audio['mode']=='audio'
code,content,headers=call('api/jobs/'+audio_key+'/file',raw=True)
assert code==200 and len(content)==audio['size'] and headers.get_content_type()=='audio/mpeg'
probe=subprocess.run(['/opt/video-downloader/bin/ffprobe','-v','error','-show_entries','stream=codec_name,codec_type','-of','json',
    '/var/lib/video-downloader/'+audio_key+'/video.mp3'],check=True,capture_output=True,text=True)
streams=json.loads(probe.stdout)['streams'];assert any(s['codec_name']=='mp3' and s['codec_type']=='audio' for s in streams)
assert all(s['codec_type']=='audio' for s in streams)
results['mp3_real_codec_and_worker_recovery']=True
code,history,_=call('api/history?platform=YouTube&q='+urllib.parse.quote('Me at the zoo'))
assert code==200 and {keys[0],audio_key}.issubset({row['job_id'] for row in history['items']})
assert call('api/history?platform=Instagram')[1]['items']==[]
assert call('api/history/delete',{'id':keys[0]})[0]==200
assert keys[0] not in {row['job_id'] for row in call('api/history')[1]['items']}
results['history_search_filter_and_scoped_delete']=True
params=urllib.parse.urlencode(dict(user='arda',pw=Path('/opt/jellyfin/admin.pass').read_text().strip())).encode()
with admin.open(urllib.request.Request(DASH+'/dashboard/login',data=params,headers={'Origin':DASH,'Content-Type':'application/x-www-form-urlencoded'}),timeout=20) as response:assert response.status==200
subprocess.run(['systemctl','start','akis-traffic.service'],check=True)
code,stats,_=call(DASH+'/dashboard/video-members/statistics',opener=admin);assert code==200,code
member=next(row for row in stats['users'] if row['id']==credential['id'])
assert member['downloads']>=2 and member['traffic_bytes']>=audio['size']+1024
results['authenticated_admin_stats_and_real_bytes']=True
results['measured_test_member_bytes']=member['traffic_bytes']
assert call(DASH+'/dashboard/video-members/statistics',opener=urllib.request.build_opener())[0]==401
code,manifest,_=call('static/manifest.webmanifest');assert code==200 and manifest['scope']=='/indir/'
for icon in manifest['icons']:assert call('static/'+icon['src'],raw=True)[0]==200
code,worker,headers=call('sw.js',raw=True);assert code==200 and headers.get_content_type()=='application/javascript'
assert b"url.pathname.startsWith('/indir/api/')" in worker
results['pwa_assets_scope_and_private_api_exclusion']=True
print(json.dumps(results,ensure_ascii=False,indent=2),flush=True)
