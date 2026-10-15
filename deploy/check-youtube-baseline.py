"""Compare the unchanged CLI with the same configured proxy; never print secrets/log URLs."""
import json
import os
from pathlib import Path
import shlex
import subprocess

config={}
for line in Path('/etc/video-downloader.env').read_text().splitlines():
    if line.strip() and not line.lstrip().startswith('#') and '=' in line:
        name,value=line.split('=',1)
        words=shlex.split(value)
        config[name]=words[0] if words else ''
args=[config.get('YTDLP','/opt/video-downloader/bin/yt-dlp'),'--ignore-config','--no-playlist','--no-warnings','--socket-timeout','15','--retries','0','--dump-single-json','--skip-download']
if config.get('YOUTUBE_PROXY'):args+=['--proxy',config['YOUTUBE_PROXY']]
cookies=Path(config.get('YOUTUBE_COOKIES_FILE','/var/lib/video-downloader/youtube-cookies.txt'))
if cookies.is_file():args+=['--cookies',str(cookies)]
args+=['--','https://www.youtube.com/watch?v=zExseVP7C6o']
completed=subprocess.run(['/usr/sbin/runuser','-u','videodl','--']+args,capture_output=True,text=True,timeout=60)
print(json.dumps(dict(unchanged_cli_returncode=completed.returncode,unchanged_cli_bot_challenge='not a bot' in completed.stderr.lower(),configured_proxy=bool(config.get('YOUTUBE_PROXY')))))
