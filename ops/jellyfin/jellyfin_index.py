"""Verify Xtream imports, refresh their parents, and recover stalled notifications.

Only reads Jellyfin's database. All indexing mutations go through its local API.
The full-scan fallback is serialized, persisted and rate limited.
"""
import argparse
from contextlib import closing, contextmanager
import datetime as dt
import json
import os
from pathlib import Path, PurePosixPath
import sqlite3
import subprocess
import sys
import time
import urllib.request

BASE=Path('/opt/jellyfin')
TARGETS=BASE/'index-repair-targets.json'
STATUS=BASE/'index-repair-status.json'
RECOVERY=BASE/'index-recovery-state.json'
DB=BASE/'config/data/jellyfin.db'
ROOTS=('/media/shows','/media/xamarin/shows','/media/movies','/media/xamarin/movies')
API='http://127.0.0.1:8097'


def read(path,default):
    try:return json.loads(path.read_text())
    except (OSError,ValueError):return default


@contextmanager
def lock(path,blocking=True):
    path.parent.mkdir(parents=True,exist_ok=True)
    with path.open('a') as handle:
        if os.name!='nt':
            import fcntl
            fcntl.flock(handle,fcntl.LOCK_EX | (0 if blocking else fcntl.LOCK_NB))
        yield


def atomic(path,value):
    temporary=path.with_suffix('.tmp')
    with temporary.open('w',encoding='utf-8') as handle:
        os.chmod(temporary,0o600)
        json.dump(value,handle,ensure_ascii=False)
        handle.flush();os.fsync(handle.fileno())
    temporary.replace(path)


def allowed(path):
    if not isinstance(path,str):return False
    value=PurePosixPath(path)
    return ('..' not in value.parts and value.suffix.lower()=='.strm'
            and any(value.is_relative_to(root) and len(value.parts)>len(PurePosixPath(root).parts)+1 for root in ROOTS))


def queue(paths):
    with lock(TARGETS.with_suffix('.lock')):
        previous=read(TARGETS,[])
        atomic(TARGETS,list(dict.fromkeys([p for p in previous+list(paths) if allowed(p)])))


def remove_verified(paths):
    with lock(TARGETS.with_suffix('.lock')):
        # Re-read under the same lock as the producer; retain concurrent additions.
        atomic(TARGETS,[p for p in read(TARGETS,[]) if p not in paths])


def missing(paths):
    with closing(sqlite3.connect('file:'+str(DB)+'?mode=ro',uri=True,timeout=5)) as con:
        return [p for p in paths if con.execute('SELECT 1 FROM BaseItems WHERE Path=? LIMIT 1',(p,)).fetchone() is None]


def parent_items(paths):
    """Nearest indexed folder, never a library root: new seasons need their series."""
    result={}
    with closing(sqlite3.connect('file:'+str(DB)+'?mode=ro',uri=True,timeout=5)) as con:
        for path in paths:
            parent=PurePosixPath(path).parent
            while str(parent) not in ROOTS and str(parent) not in ('/','.'):
                row=con.execute("SELECT Id FROM BaseItems WHERE Path=? AND (Type LIKE '%TV.Series' OR Type LIKE '%TV.Season' OR Type LIKE '%Movies.Movie') LIMIT 1",(str(parent),)).fetchone()
                if row:
                    result[row[0]]=str(parent);break
                parent=parent.parent
    return result


class Client:
    def __init__(self,token):
        self.headers={'Content-Type':'application/json','Authorization':'MediaBrowser Client="xtream-sync", Device="vm", DeviceId="xtream-sync", Version="1.0.0", Token="'+token+'"'}

    def call(self,path,body=None):
        request=urllib.request.Request(API+path,headers=self.headers,data=None if body is None else json.dumps(body).encode())
        with urllib.request.urlopen(request,timeout=30) as response:
            raw=response.read();return json.loads(raw) if raw else None


def fallback(client,state,now,grace=120,cooldown=3600):
    task=next((t for t in client.call('/ScheduledTasks') if t.get('Key')=='RefreshLibrary'),None)
    if not task:raise RuntimeError('Jellyfin library scan task is unavailable')
    if task.get('State')!='Idle':
        state['last_fallback']=now
        atomic(RECOVERY,state)
        return 'scan_running'
    if now-state.get('first_missing',now)<grace:return 'targeted_grace'
    if state.get('last_fallback') and now-state['last_fallback']<cooldown:return 'cooldown'
    if any(s.get('NowPlayingItem') for s in client.call('/Sessions')):return 'waiting_playback'
    if __import__('shutil').disk_usage('/').free<5*1024**3:return 'waiting_disk'
    client.call('/Library/Refresh',{})
    state['last_fallback']=now
    atomic(RECOVERY,state)
    return 'fallback_started'


def report(**values):
    values['updated_utc']=dt.datetime.now(dt.timezone.utc).isoformat()
    atomic(STATUS,values)
    print(json.dumps(values,ensure_ascii=False),flush=True)


def run():
    import importlib.util
    spec=importlib.util.spec_from_file_location('xtream_sync',BASE/'xtream-sync.py')
    sync=importlib.util.module_from_spec(spec);spec.loader.exec_module(sync)
    state=sync.load_state()
    queue(state.get('pending_notifications',[]))
    targets=read(TARGETS,[])
    if not targets:return
    todo=missing(targets)
    recovery=read(RECOVERY,{})
    now=time.time()
    if todo:
        recovery.setdefault('first_missing',now)
        # Persist before slow HTTP work or a process interruption.
        atomic(RECOVERY,recovery)
        token=sync.get_jf_auth_token()
        if not token:raise RuntimeError('Jellyfin maintenance authentication unavailable')
        client=Client(token)
        if now-recovery.get('last_targeted',0)>=300:
            if sync.notify_jellyfin(token,todo):raise RuntimeError('Jellyfin rejected media notifications')
            for item in parent_items(todo):
                client.call('/Items/'+item.replace('-','')+'/Refresh?metadataRefreshMode=Default&imageRefreshMode=None&replaceAllMetadata=false&replaceAllImages=false',{})
            recovery['last_targeted']=now
            atomic(RECOVERY,recovery)
        phase=fallback(client,recovery,now)
        # A 204 only means queued. Never mark the import completed from HTTP.
        todo=missing(targets)
        if todo:
            report(stage='indexing',state='Running',phase=phase,total=len(targets),remaining=len(todo),progress=100*(len(targets)-len(todo))/len(targets))
            return
    remove_verified(set(targets))
    recovery.pop('first_missing',None);recovery.pop('last_targeted',None)
    atomic(RECOVERY,recovery)
    report(stage='indexing_complete',state='Completed',scope='verified media indexing',indexed_backlog=len(targets),remaining=0,pending_posters=len(state.get('pending_posters',{})))
    # Preserve the previous bridge's poster completion after verified indexing.
    if state.get('pending_posters'):
        subprocess.run([sys.executable,str(BASE/'download_pending_posters.py')],check=True,timeout=1200)


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--run',action='store_true');parser.parse_args()
    try:
        with lock(Path('/run/lock/jellyfin-index.lock'),blocking=False):run()
    except BlockingIOError:return
    except Exception as error:
        # Error class only: urllib exceptions may contain a credential-bearing URL.
        report(stage='repair_failed',state='Failed',error='Index verification failed: '+type(error).__name__)
        raise SystemExit(1)


if __name__=='__main__':main()
