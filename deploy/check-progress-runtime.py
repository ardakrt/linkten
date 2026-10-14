"""Exercise actual yt-dlp progress output against a temporary local HTTP file."""
import functools
import http.server
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import threading

sys.path.insert(0,'/opt/video-downloader')
from media import output_options
from progress_info import update_progress

with tempfile.TemporaryDirectory(prefix='akis-progress-') as temp:
    root=Path(temp)
    subprocess.run(['/opt/video-downloader/bin/ffmpeg','-hide_banner','-loglevel','error',
        '-f','lavfi','-i','testsrc2=size=640x360:rate=24','-t','3','-c:v','libx264','-preset','ultrafast',str(root/'sample.mp4')],check=True)
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self,*args):pass
    server=http.server.ThreadingHTTPServer(('127.0.0.1',0),functools.partial(Quiet,directory=temp))
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    try:
        output=root/'result';output.mkdir()
        args=output_options(output,'best','video','64K')
        result=subprocess.run(['/opt/video-downloader/yt-runtime/bin/python','-m','yt_dlp','--ignore-config',
            '--ffmpeg-location','/opt/video-downloader/bin']+args+['http://127.0.0.1:'+str(server.server_port)+'/sample.mp4'],
            capture_output=True,text=True,timeout=45)
        assert result.returncode==0,result.stderr[-1000:]
        records=[line for line in result.stdout.splitlines() if line.startswith('AKIS_PROGRESS ')]
        assert len(records)>1,result.stdout[-1000:]
        speed_seen=False;eta_seen=False;job={'progress':0}
        for line in records:
            update_progress(job,line)
            speed_seen|=bool(job.get('speed'));eta_seen|=bool(job.get('eta'))
        assert job['downloaded_bytes']==(root/'sample.mp4').stat().st_size
        assert speed_seen and eta_seen,job
        print(json.dumps(dict(actual_progress_records=len(records),speed_measured=speed_seen,eta_measured=eta_seen,bytes=job['downloaded_bytes'])))
    finally:server.shutdown();server.server_close()
