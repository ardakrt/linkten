import json,re,subprocess
from pathlib import Path
root=Path('/home/opc/akis-instagram-photos')
args=['--ignore-config','--no-playlist','--no-warnings','--use-extractors',
    'youtube.*,twitter.*,tiktok.*,instagram.*,end','--socket-timeout','20','--retries','2',
    '--fragment-retries','2','--js-runtimes','deno:/opt/video-downloader/bin/deno',
    '--ffmpeg-location','/opt/video-downloader/bin','--max-filesize','500M',
    '--match-filter','!is_live & duration <=? 1800','--dump-single-json','--skip-download',
    '--ignore-no-formats-error','--','https://www.instagram.com/p/DedvoaAiS7y/']
result=subprocess.run(['/opt/video-downloader/bin/yt-dlp',*args],capture_output=True,text=True,timeout=60)
print(json.dumps(dict(cli_returncode=result.returncode,json_lines=sum(l.startswith('{') for l in result.stdout.splitlines()),stderr=re.sub(r'https?://\S+','[URL]',result.stderr))))
log=root/'worker-proof.log'
request=json.dumps(dict(args=args,log=str(log)))+'\n'
result=subprocess.run(['/opt/video-downloader/yt-runtime/bin/python','/opt/video-downloader/extractor_worker.py'],
    input=request,capture_output=True,text=True,timeout=60)
print(json.dumps(dict(worker_returncode=result.returncode,worker_reply=result.stdout,worker_stderr=re.sub(r'https?://\S+','[URL]',result.stderr))))
text=log.read_text(errors='replace')
print(json.dumps(dict(json_lines=sum(l.startswith('{') for l in text.splitlines()),
    error_lines=[re.sub(r'https?://\S+','[URL]',line) for line in text.splitlines() if not line.startswith('{')][-15:])))
import sys,tempfile
sys.path.insert(0,str(root))
from instagram_photos import photo_entries,prepare_images
info=json.loads(next(line for line in text.splitlines() if line.startswith('{')))
with tempfile.TemporaryDirectory(prefix='worker-photos-',dir=root) as folder:
    def run(argv):
        request=json.dumps(dict(args=argv[1:],log=str(log)))+'\n'
        result=subprocess.run(['/opt/video-downloader/yt-runtime/bin/python','/opt/video-downloader/extractor_worker.py'],input=request,capture_output=True,text=True,timeout=60)
        text=log.read_text(errors='replace')
        print(json.dumps(dict(prepare_reply=result.stdout,error_lines=[re.sub(r'https?://\S+','[URL]',line) for line in text.splitlines() if not line.startswith('{')][-15:])))
    prepare_images(photo_entries(info),Path(folder),['/opt/video-downloader/bin/yt-dlp',*args[:args.index('--dump-single-json')],'--','https://www.instagram.com/p/DedvoaAiS7y/'],'/opt/video-downloader/bin',run)
