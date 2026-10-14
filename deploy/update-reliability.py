"""Narrow release: wait for media to finish, back up, migrate legacy results, install."""
from pathlib import Path
from datetime import datetime
import importlib.util
import json
import os
import pwd
import re
import shutil
import sqlite3
import subprocess
import sys
import time

stage=Path(sys.argv[1]).resolve();root=Path('/opt/video-downloader');data=Path('/var/lib/video-downloader')
spec=importlib.util.spec_from_file_location('idle',stage/'deploy/update-link-queue.py')
# Keep the idle probe independent of the older installer's module side effects.
def busy():
    cgroup=Path('/sys/fs/cgroup/system.slice/video-downloader.service/cgroup.procs')
    for pid in cgroup.read_text().split():
        proc=Path('/proc')/pid
        try:
            if proc.joinpath('comm').read_text().strip() in ('ffmpeg','ffprobe'):return True
            for fd in proc.joinpath('fd').iterdir():
                try:
                    if re.fullmatch(r'/var/lib/video-downloader/[a-f0-9]{32}/process\.log',str(fd.readlink())):return True
                except (FileNotFoundError,PermissionError):pass
        except FileNotFoundError:pass
    return False

idle=0
for _ in range(120):
    idle=0 if busy() else idle+1
    if idle>=3:break
    time.sleep(1)
else:raise SystemExit('Current preparation is still running; release left staged.')

backup=Path('/opt/backups')/('akis-reliability-'+datetime.now().strftime('%Y%m%d-%H%M%S'))
backup.mkdir(mode=0o700)
targets=['app.py','accounts.py','media.py','job_state.py','progress_info.py','static/index.html','static/app.js','static/extras.js','static/style.css','static/sw.js']
admin=['video-members.html','video-members.js','video-members.css']
for name in targets:
    if (root/name).exists():
        dest=backup/name;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(root/name,dest)
for name in admin:shutil.copy2('/opt/jellyfin/ui/'+name,backup/name)
for name in ('members.sqlite3','jobs.sqlite3'):
    if (data/name).exists():
        src=sqlite3.connect('file:'+str(data/name)+'?mode=ro',uri=True);dst=sqlite3.connect(str(backup/name))
        try:src.backup(dst)
        finally:src.close();dst.close()
print('Backup:',backup,flush=True)
subprocess.run(['systemctl','stop','video-downloader.service'],check=True)
try:
    # First-release bridge: preserve recent ready/complete results from the old in-memory app.
    sys.path.insert(0,str(stage))
    from job_state import JobState
    from media import estimate_sizes
    state=JobState(data/'jobs.sqlite3');existing={j['id'] for j in state.load()}
    db=sqlite3.connect(str(data/'members.sqlite3'));db.row_factory=sqlite3.Row
    rows=db.execute('''SELECT j.*,h.quality AS history_quality FROM job_metrics j
        JOIN members m ON m.id=j.member_id LEFT JOIN download_history h ON h.job_id=j.job_id''').fetchall();db.close()
    migrated=0
    for row in rows:
        key=row['job_id'];folder=data/key;source=folder/'source.info.json'
        if key in existing or not re.fullmatch('[a-f0-9]{32}',key) or not source.is_file():continue
        if time.time()-source.stat().st_mtime>3600:continue
        info=json.loads(source.read_text());url=info.get('webpage_url') or info.get('original_url')
        if not url or row['status'] in ('error','cancelled'):continue
        heights=sorted({int(f['height']) for f in info.get('formats',[]) if f.get('height') and f.get('vcodec')!='none'})
        maximum=max(heights) if heights else None
        qualities=sorted({h for h in (360,480,720,1080,1440,2160) if maximum and h<=maximum}|({maximum} if maximum else set()))
        mode=row['mode'];file=folder/('video.mp3' if mode=='audio' else 'video.mp4')
        job=dict(id=key,owner='member:'+row['member_id'],url=url,platform=row['platform'],title=info.get('title') or 'Video',
            status='complete' if file.is_file() else 'ready',updated=source.stat().st_mtime,progress=100 if file.is_file() else 0,
            mode=mode,qualities=['best']+qualities,max_height=maximum,duration=info.get('duration'),thumbnail=info.get('thumbnail'),
            audio_available=True,estimates=estimate_sizes(info,qualities),timings={},auto_prepare=False,requested_quality=None,_order=time.time_ns())
        if file.is_file():
            quality=row['history_quality'] or ('192' if mode=='audio' else 'best')
            job.update(size=file.stat().st_size,quality=int(quality) if quality.isdigit() else quality)
        state.save(job);migrated+=1
    for path in data.glob('jobs.sqlite3*'):
        identity=pwd.getpwnam('videodl');os.chown(path,identity.pw_uid,identity.pw_gid);path.chmod(0o600)
    for name in targets:
        dest=root/name;shutil.copyfile(stage/name,dest);dest.chmod(0o644)
        subprocess.run(['restorecon',str(dest)],check=True)
    for name in admin:
        dest=Path('/opt/jellyfin/ui')/name;shutil.copyfile(stage/'deploy/dashboard'/name,dest)
        subprocess.run(['restorecon',str(dest)],check=True)
    print('Legacy results preserved:',migrated,flush=True)
finally:
    subprocess.run(['systemctl','start','video-downloader.service'],check=True)
print('Reliability release installed.',flush=True)
