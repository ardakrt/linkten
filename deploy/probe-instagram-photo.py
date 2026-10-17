"""Probe photo metadata without logging signed CDN links."""
import json,subprocess
from pathlib import Path
root=Path('/home/opc/akis-instagram-photos');root.mkdir(mode=0o700,exist_ok=True)
with (root/'probe.log').open('wb') as log:
    result=subprocess.run(['/opt/video-downloader/bin/yt-dlp','--ignore-config','--no-playlist',
        '--ignore-no-formats-error','--dump-single-json','--skip-download','--socket-timeout','15',
        '--retries','1','--','https://www.instagram.com/p/DedvoaAiS7y/'],
        stdout=subprocess.PIPE,stderr=log,timeout=60)
if result.returncode:
    print('Probe failed:',result.returncode);raise SystemExit(1)
info=json.loads(result.stdout);(root/'metadata.json').write_bytes(result.stdout)
entries=info.get('entries') or [info]
print(json.dumps(dict(type=info.get('_type'),entries=[dict(id=e.get('id'),
    formats=len(e.get('formats') or []),thumbnails=len(e.get('thumbnails') or []),
    dimensions=[{k:t.get(k) for k in ('width','height','id')} for t in e.get('thumbnails',[])]) for e in entries])))
with (root/'download.log').open('wb') as log:
    subprocess.run(['/opt/video-downloader/bin/yt-dlp','--ignore-config','--ignore-no-formats-error',
        '--skip-download','--write-all-thumbnails','--convert-thumbnails','jpg',
        '--ffmpeg-location','/opt/video-downloader/bin','--load-info-json',str(root/'metadata.json'),
        '-o','thumbnail:'+str(root/'photo.%(ext)s')],stdout=log,stderr=subprocess.STDOUT,timeout=60,check=True)
for file in root.glob('photo*.jpg'):
    probe=subprocess.check_output(['/opt/video-downloader/bin/ffprobe','-v','error','-show_entries',
        'stream=codec_type,codec_name,width,height','-of','json',str(file)],text=True)
    print(json.dumps(dict(file=file.name,bytes=file.stat().st_size,probe=json.loads(probe))))
