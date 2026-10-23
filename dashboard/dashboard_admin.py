"""No HTTP listener: privileged operations behind a peer-UID checked Unix socket."""
import concurrent.futures
import json
import os
import pwd
import shutil
import socket
import struct
import subprocess
from pathlib import Path
import sys

sys.path.insert(0,'/opt/jellyfin')
import dashboard as core
import control_center
from dashboard_rpc import SOCKET


def start_unit(unit):
    if unit not in ('xtream-sync.service','jellyfin-backup.service'):
        raise ValueError('İzin verilmeyen servis.')
    subprocess.run(['/usr/bin/systemctl','start','--no-block',unit],check=True,timeout=5)
    return {'ok':True}


def clear_cache():
    directory=Path('/var/cache/nginx/jellyfin_images')
    if directory.is_dir():
        for entry in directory.iterdir():
            if entry.is_dir() and not entry.is_symlink():shutil.rmtree(entry)
            else:entry.unlink()
    return {'ok':True}


def collect_with_incidents():
    data=core.collect_all_data()
    try:control_center.observe_panel(data.get('alerts',[]))
    except Exception as error:print('Panel observation failed: '+type(error).__name__,flush=True)
    return data


OPERATIONS={
    'control.query':control_center.query,
    'control.mutate':control_center.mutate,
    'control.audit':control_center.audit,
    'collect':collect_with_incidents,
    'logs':core.telemetry.logs,
    'review.listing':core.review.listing,'review.search':core.review.search,'review.decide':core.review.decide,
    'ai.status':core.ai_tmdb.status,'ai.start':core.ai_tmdb.start,'ai.stop':core.ai_tmdb.stop,
    'chat.respond':lambda session,body:core.panel_chat.respond(session,body,core),
    'chat.confirm':lambda session,body:core.panel_chat.confirm(session,body,core),
    'insights.playback':lambda:core.insights.playback(core),
    'insights.backups':lambda:core.insights.backups(core),
    'insights.history':core.insights.history,'insights.undo':core.insights.undo_action,
    'unit.start':start_unit,'cache.clear':clear_cache,
}


def serve(client, expected_uid):
    with client:
        client.settimeout(8)
        _,uid,_=struct.unpack('3i',client.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))
        if uid!=expected_uid:return
        try:
            with client.makefile('rb') as stream:line=stream.readline(32770)
            if len(line)>32769 or not line.endswith(b'\n'):raise ValueError('Geçersiz istek.')
            request=json.loads(line)
            action=OPERATIONS.get(request.get('operation'))
            if action is None:raise ValueError('İzin verilmeyen işlem.')
            args=request.get('args',[]);kwargs=request.get('kwargs',{})
            if not isinstance(args,list) or not isinstance(kwargs,dict):raise ValueError('Geçersiz istek.')
            result=dict(result=action(*args,**kwargs))
        except (ValueError,TypeError) as error:
            result=dict(error=str(error)[:300])
        except Exception:
            result=dict(error='Yönetim işlemi tamamlanamadı.')
        try:client.sendall(json.dumps(result,ensure_ascii=False).encode()+b'\n')
        except (BrokenPipeError,TimeoutError):pass


def main():
    user=pwd.getpwnam('jellypanel-web')
    path=Path(SOCKET)
    path.unlink(missing_ok=True)
    with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as server:
        server.bind(SOCKET);os.chown(SOCKET,0,user.pw_gid);os.chmod(SOCKET,0o660)
        server.listen(8)
        # At most four running requests and eight waiting connections.
        import threading
        slots=threading.BoundedSemaphore(4)
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            while True:
                slots.acquire()
                client,_=server.accept()
                future=pool.submit(serve,client,user.pw_uid)
                future.add_done_callback(lambda _:slots.release())


if __name__=='__main__':main()
