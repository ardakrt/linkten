"""Compare compression changes without changing CRF, dimensions or frame rate."""
import json,re,subprocess,time
from pathlib import Path
root=Path('/home/opc/akis-native-audit');ffmpeg='/opt/video-downloader/bin/ffmpeg'
results=[]
for label,params in [('aq','cabac=1:bframes=2:aq-mode=1'),
        ('aq-subme','cabac=1:bframes=2:aq-mode=1:subme=1')]:
    target=root/(label+'.mp4');start=time.monotonic()
    with (root/(label+'.log')).open('wb') as log:
        subprocess.run([ffmpeg,'-nostdin','-y','-threads','1','-i',str(root/'source-best.mp4'),'-t','8',
            '-map','0:v:0','-map','0:a:0?','-map_metadata','-1','-c:v','libx264',
            '-preset','ultrafast','-crf','18','-pix_fmt','yuv420p','-threads','1',
            '-x264-params',params,'-c:a','copy','-movflags','+faststart',str(target)],
            stdout=log,stderr=subprocess.STDOUT,check=True,timeout=90)
    result=dict(profile=label,seconds=round(time.monotonic()-start,3),bytes=target.stat().st_size)
    results.append(result);print(json.dumps(result),flush=True)
for label in ('current','aq','aq-subme'):
    result=subprocess.run([ffmpeg,'-nostdin','-v','info','-threads','1','-i',str(root/'source-best.mp4'),
        '-threads','1','-i',str(root/(label+'.mp4')),'-filter_complex_threads','1','-lavfi','ssim=shortest=1',
        '-t','8','-an','-f','null','-'],stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,
        text=True,check=True,timeout=90)
    row=dict(profile=label,ssim=float(re.findall(r'All:([0-9.]+)',result.stderr)[-1]))
    results.append(row);print(json.dumps(row),flush=True)
(root/'transfer-results.json').write_text(json.dumps(results))
