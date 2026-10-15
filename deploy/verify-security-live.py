"""Small authenticated smoke test. Credentials stay in memory; test members are deleted."""
import http.cookiejar
import importlib.metadata
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request

KEY=Path('/etc/video-downloader-members.key').read_text().strip()
BASE='https://video.ardakaratas.com.tr/indir/'
result={}
def request(url,payload=None,opener=None,headers=None,raw=False):
    headers=dict(headers or {})
    data=None
    if payload is not None:
        headers['Content-Type']='application/json';data=json.dumps(payload).encode()
    req=urllib.request.Request(url,data=data,headers=headers)
    try:
        with (opener or urllib.request.build_opener()).open(req,timeout=55) as response:
            data=response.read()
            return response.status,(data if raw else json.loads(data))
    except urllib.error.HTTPError as error:
        return error.code,{}

def internal(payload=None,endpoint='video-members'):
    return request('http://127.0.0.1:8188/internal/'+endpoint,payload,headers={'X-Members-Key':KEY})


email='security-smoke-'+secrets.token_hex(5)+'@example.invalid'
password=secrets.token_urlsafe(24)
uid=None
try:
    code,data=internal(dict(action='create',email=email,password=password));assert code==201
    uid=data['id']
    jar=http.cookiejar.CookieJar();client=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    code,_=request(BASE+'api/login',dict(email=email,password=password,remember=True),client);assert code==200
    code,data=request(BASE+'api/sessions',opener=client);assert code==200 and len(data['items'])==1 and data['items'][0]['current']
    result['live_login_sessions']=True
    code,data=request(BASE+'api/inspect',dict(url='https://www.youtube.com/watch?v=zExseVP7C6o'),client);assert code==202
    job=data['id'];start=time.monotonic()
    for _ in range(120):
        code,data=request(BASE+'api/jobs/'+job,opener=client);assert code==200
        if data['status'] in ('ready','error'):break
        time.sleep(1)
    result['youtube_inspect_seconds']=round(time.monotonic()-start,1)
    result['youtube_status']=data['status']
    if data['status']=='ready':
        qualities=[q for q in data['qualities'] if isinstance(q,int)]
        quality=min(qualities) if qualities else 'best'
        code,_=request(BASE+'api/jobs/'+job+'/download',dict(quality=quality),client);assert code==202
        for _ in range(150):
            code,data=request(BASE+'api/jobs/'+job,opener=client);assert code==200
            if data['status'] in ('complete','error'):break
            time.sleep(1)
        assert data['status']=='complete', 'YouTube download did not finish: '+data['status']
        result['youtube_complete_bytes']=data['size']
        code,body=request(BASE+'api/jobs/'+job+'/file',opener=client,raw=True);assert code==200 and len(body)==data['size']
        result['https_authenticated_file_download']=True
    code,data=request(BASE+'api/sessions/revoke',dict(id='all'),client);assert code==200 and data['logged_out']
    code,_=request(BASE+'api/jobs',opener=client);assert code==401
    result['logout_all_invalidates_session']=True
finally:
    if uid:internal(dict(action='delete',id=uid))

# Existing dashboard credentials are read locally, used once, and never printed or saved.
jar=http.cookiejar.CookieJar();dashboard=urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
form=urllib.parse.urlencode(dict(user='arda',pw=Path('/opt/jellyfin/admin.pass').read_text().strip())).encode()
req=urllib.request.Request('https://dashboard.ardakaratas.com.tr/dashboard/login',data=form)
with dashboard.open(req,timeout=20) as response:assert response.status==200
checks={}
for path in ('status','video-members/data','video-members/statistics','review','ai-status','playback','history','backups'):
    code,data=request('https://dashboard.ardakaratas.com.tr/dashboard/'+path,opener=dashboard)
    checks[path]=code
    assert code==200,'Dashboard read endpoint failed: '+path
result['dashboard_authenticated_read_endpoints']=checks
with dashboard.open('https://dashboard.ardakaratas.com.tr/dashboard/logout',timeout=15) as response:pass

probe='import socket; s=socket.socket();s.settimeout(3);print(s.connect_ex(("127.0.0.1",8080)));s.close()'
status=subprocess.check_output(['/usr/sbin/runuser','-u','videodl','--','/usr/bin/python3','-c',probe],text=True).strip()
assert status!='0';result['downloader_local_admin_connection_blocked']=True
result['dashboard_user']=subprocess.check_output(['systemctl','show','dashboard','-p','User','--value'],text=True).strip()
assert result['dashboard_user']=='jellypanel-web'
print(json.dumps(result,indent=2))
