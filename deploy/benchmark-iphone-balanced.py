"""Compare fast H264 encoders with entropy coding retained."""
import json,subprocess,time
from pathlib import Path
root=Path('/home/opc/akis-native-audit');ffmpeg='/opt/video-downloader/bin/ffmpeg'
results=[]
for label,params in [('ultra-cabac','cabac=1'),('ultra-cabac-b','cabac=1:bframes=2')]:
    target=root/(label+'.mp4');start=time.monotonic()
    with (root/(label+'.log')).open('wb') as log:
        subprocess.run([ffmpeg,'-nostdin','-y','-i',str(root/'source-best.mp4'),'-t','12',
            '-map','0:v:0','-map','0:a:0?','-map_metadata','-1','-c:v','libx264',
            '-preset','ultrafast','-crf','18','-pix_fmt','yuv420p','-threads','2',
            '-x264-params',params,'-c:a','copy','-movflags','+faststart',str(target)],
            stdout=log,stderr=subprocess.STDOUT,check=True,timeout=120)
    result=dict(preset=label,seconds=round(time.monotonic()-start,3),bytes=target.stat().st_size,sample_seconds=12)
    results.append(result);print(json.dumps(result),flush=True)
(root/'balanced-results.json').write_text(json.dumps(results))
