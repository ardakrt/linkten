"""Bounded private reproduction using stored failed URLs, no credentials output."""
import json,re,shlex,sqlite3,subprocess,time
from pathlib import Path
from urllib.parse import urlsplit
from yt_dlp.extractor import gen_extractors
stage=Path('/home/opc/akis-quality-platforms');stage.mkdir(mode=0o700,exist_ok=True)
db=sqlite3.connect('file:/var/lib/video-downloader/jobs.sqlite3?mode=ro',uri=True)
jobs={r[0]:json.loads(r[1]) for r in db.execute('SELECT id,body FROM snapshots')}
options={}
for line in Path('/etc/video-downloader.env').read_text().splitlines():
    if '=' in line and line.split('=',1)[0] in ('YOUTUBE_PROXY','YOUTUBE_COOKIES_FILE'):
        key,value=line.split('=',1);words=shlex.split(value);options[key]=words[0] if words else ''
for key in ('ee7bdeb9c258cf91facf78ad0216d454','7477357e071d5601ea341887a2e06bfd'):
    job=jobs[key];url=job['url'];platform=job['platform']
    suitable=[ie.ie_key() for ie in gen_extractors() if ie.suitable(url)]
    print(json.dumps(dict(platform=platform,host=urlsplit(url).hostname,path_shape=re.sub(r'[A-Za-z0-9_-]{8,}','[id]',urlsplit(url).path),suitable=suitable)),flush=True)
    args=['/opt/video-downloader/yt-runtime/bin/python','-m','yt_dlp','--ignore-config','--no-playlist',
          '--use-extractors','youtube.*,twitter.*,tiktok.*,vm.tiktok,instagram.*,end',
          '--socket-timeout','12','--retries','0','--js-runtimes','deno:/opt/video-downloader/bin/deno',
          '--skip-download','--dump-single-json']
    if platform=='YouTube':
        if options.get('YOUTUBE_PROXY'):args+=['--proxy',options['YOUTUBE_PROXY']]
        cookies=options.get('YOUTUBE_COOKIES_FILE','/var/lib/video-downloader/youtube-cookies.txt')
        if Path(cookies).is_file():args+=['--cookies',cookies]
    start=time.monotonic()
    try:
        result=subprocess.run(args+['--',url],capture_output=True,text=True,timeout=65)
        (stage/(platform+'.stderr')).write_text(result.stderr)
        report=dict(platform=platform,returncode=result.returncode,seconds=round(time.monotonic()-start,2))
        if result.returncode==0:
            info=json.loads(result.stdout);(stage/(platform+'.json')).write_text(result.stdout)
            report.update(duration=info.get('duration'),formats=len(info.get('formats',[])))
            report['selected']=[{k:f.get(k) for k in ('format_id','vcodec','acodec','height','filesize','filesize_approx','ext')} for f in info.get('requested_formats',[]) or [info]]
        else:report['errors']=re.sub(r'https?://\S+','[URL]',result.stderr[-1700:])
        print(json.dumps(report),flush=True)
    except subprocess.TimeoutExpired:print(json.dumps(dict(platform=platform,timeout=True)),flush=True)
