"""Verify photo extraction/download using the reported post, before deployment."""
import json,subprocess,sys,tempfile,time
from pathlib import Path
stage=Path('/home/opc/akis-instagram-photos');sys.path.insert(0,str(stage))
from instagram_photos import photo_entries,prepare_images
info=json.loads((stage/'metadata.json').read_text());entries=photo_entries(info)
assert len(entries)==1
with tempfile.TemporaryDirectory(prefix='prepare-proof-',dir=stage) as directory:
    start=time.monotonic()
    def run(args):
        with (stage/'prepare-proof.log').open('wb') as log:
            subprocess.run(args,stdout=log,stderr=subprocess.STDOUT,timeout=60,check=True)
    command=['/opt/video-downloader/bin/yt-dlp','--ignore-config','--no-playlist',
             '--ffmpeg-location','/opt/video-downloader/bin','--','https://www.instagram.com/p/DedvoaAiS7y/']
    items=prepare_images(entries,Path(directory),command,'/opt/video-downloader/bin',run)
    print(json.dumps(dict(items=items,seconds=round(time.monotonic()-start,3))))
