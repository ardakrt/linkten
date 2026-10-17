"""Compare decoder and encoder thread costs inside the existing CPU budget."""
import json,subprocess,time
from pathlib import Path
root=Path('/home/opc/akis-native-audit');tools=Path('/opt/video-downloader/bin')
source=root/'source-best.mp4'
if not source.exists():
    metadata='/var/lib/video-downloader/71658da81a675f0794a55ff9d08e6a24/source.info.json'
    with (root/'source-refresh.log').open('wb') as log:
        subprocess.run([str(tools/'yt-dlp'),'--ignore-config','--no-playlist','--no-progress',
            '--ffmpeg-location',str(tools),'--load-info-json',metadata,'-f','bv*+ba/b',
            '--merge-output-format','mp4','-o',str(source)],stdout=log,stderr=subprocess.STDOUT,timeout=90,check=True)
results=[]
for name,decoder,threads in [('current',[],2),('native-one',['-threads','1'],1),
        ('native-two',['-threads','2'],2),('vpx-two',['-c:v','libvpx-vp9','-threads','2'],2)]:
    target=root/(name+'.mp4');start=time.monotonic()
    with (root/(name+'.log')).open('wb') as log:
        subprocess.run([str(tools/'ffmpeg'),'-nostdin','-y',*decoder,'-i',str(source),'-t','8',
            '-map','0:v:0','-map','0:a:0?','-map_metadata','-1','-vf','pad=ceil(iw/2)*2:ceil(ih/2)*2',
            '-c:v','libx264','-preset','ultrafast','-crf','18','-pix_fmt','yuv420p','-threads',str(threads),
            '-x264-params','cabac=1:bframes=2','-c:a','copy','-movflags','+faststart',str(target)],
            stdout=log,stderr=subprocess.STDOUT,timeout=90,check=True)
    result=dict(profile=name,seconds=round(time.monotonic()-start,3),bytes=target.stat().st_size)
    results.append(result);print(json.dumps(result),flush=True)
(root/'threads-results.json').write_text(json.dumps(results))
