"""Measure encoder fidelity against the exact downloaded source."""
import json,re,subprocess,time
from pathlib import Path
root=Path('/home/opc/akis-native-audit');ffmpeg='/opt/video-downloader/bin/ffmpeg'
target=root/'ultra-balanced23.mp4';start=time.monotonic()
with (root/'ultra-balanced23.log').open('wb') as log:
    subprocess.run([ffmpeg,'-nostdin','-y','-i',str(root/'source-best.mp4'),'-t','12',
        '-map','0:v:0','-map','0:a:0?','-map_metadata','-1','-c:v','libx264',
        '-preset','ultrafast','-crf','23','-pix_fmt','yuv420p','-threads','2',
        '-x264-params','cabac=1:bframes=2','-c:a','copy','-movflags','+faststart',str(target)],
        stdout=log,stderr=subprocess.STDOUT,check=True,timeout=120)
print(json.dumps(dict(preset='ultra-balanced23',seconds=round(time.monotonic()-start,3),bytes=target.stat().st_size,sample_seconds=12)),flush=True)
results=[]
for label in ('veryfast','ultra-cabac-b','ultra-balanced23'):
    result=subprocess.run([ffmpeg,'-nostdin','-v','info','-i',str(root/'source-best.mp4'),
        '-i',str(root/(label+'.mp4')),'-filter_complex_threads','1','-lavfi','ssim=shortest=1',
        '-t','4','-an','-f','null','-'],stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,
        text=True,check=True,timeout=120)
    score=float(re.findall(r'All:([0-9.]+)',result.stderr)[-1])
    row=dict(preset=label,ssim=score);results.append(row);print(json.dumps(row),flush=True)
(root/'quality-results.json').write_text(json.dumps(results))
