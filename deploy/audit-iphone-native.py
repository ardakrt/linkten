"""Probe saved source alternatives, reporting codecs/quality/timing, never CDN URLs."""
import json,subprocess,time
from pathlib import Path
root=Path('/home/opc/akis-native-audit');root.mkdir(mode=0o700,exist_ok=True)
metadata=Path('/var/lib/video-downloader/71658da81a675f0794a55ff9d08e6a24/source.info.json')
info=json.loads(metadata.read_text())
formats=[f for f in info['formats'] if f.get('ext')=='mp4' and not f.get('vcodec')][:3]
results=[]
for index,fmt in enumerate(formats):
    target=root/('candidate-'+str(index)+'.mp4');start=time.monotonic()
    args=['/opt/video-downloader/bin/yt-dlp','--ignore-config','--no-playlist','--no-progress',
        '--ffmpeg-location','/opt/video-downloader/bin','--max-filesize','500M',
        '--load-info-json',str(metadata),'-f',fmt['format_id'],'-o',str(target)]
    with (root/('candidate-'+str(index)+'.log')).open('wb') as log:
        result=subprocess.run(args,stdout=log,stderr=subprocess.STDOUT,timeout=60)
    if result.returncode:
        results.append(dict(format_id=fmt['format_id'],failed=True));continue
    probe=subprocess.check_output(['/opt/video-downloader/bin/ffprobe','-v','error','-show_entries',
        'stream=codec_type,codec_name,width,height,pix_fmt,r_frame_rate:format=duration','-of','json',str(target)],text=True)
    result=json.loads(probe);result.update(format_id=fmt['format_id'],bytes=target.stat().st_size,
        elapsed=round(time.monotonic()-start,2));results.append(result)
    print(json.dumps(result),flush=True)
(root/'results.json').write_text(json.dumps(results))
