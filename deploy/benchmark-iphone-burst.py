"""One low-priority encoding probe; the caller supplies a cgroup quota."""
import json,subprocess,sys,time
from pathlib import Path
root=Path('/home/opc/akis-native-audit');label=sys.argv[1]
target=root/(label+'.mp4');start=time.monotonic()
with (root/(label+'.log')).open('wb') as log:
    subprocess.run(['/opt/video-downloader/bin/ffmpeg','-nostdin','-y','-threads','2',
        '-i',str(root/'source-best.mp4'),'-t','8','-map','0:v:0','-map','0:a:0?',
        '-map_metadata','-1','-vf','pad=ceil(iw/2)*2:ceil(ih/2)*2','-c:v','libx264',
        '-preset','ultrafast','-crf','18','-pix_fmt','yuv420p','-threads','2',
        '-x264-params','cabac=1:bframes=2:aq-mode=1:subme=1','-c:a','copy',
        '-movflags','+faststart',str(target)],stdout=log,stderr=subprocess.STDOUT,timeout=90,check=True)
print(json.dumps(dict(profile=label,seconds=round(time.monotonic()-start,3),bytes=target.stat().st_size)),flush=True)
