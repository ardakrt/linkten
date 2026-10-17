"""Exercise the real native downloader/FFmpeg pipeline, without application jobs."""
import json
from pathlib import Path
import shutil
import subprocess
import sys
import time

stage=Path('/home/opc/akis-stream32')
root=Path('/var/lib/video-downloader/.stream-check32')
python='/opt/video-downloader/yt-runtime/bin/python'

if len(sys.argv)>1 and sys.argv[1]=='inspect':
    sys.path.insert(0,'/opt/video-downloader')
    from network_guard import install
    install()
    import yt_dlp
    with yt_dlp.YoutubeDL({'quiet':True,'no_warnings':True,'noplaylist':True,
        'socket_timeout':15,'retries':0}) as downloader:
        info=downloader.extract_info('https://www.tiktok.com/@scout2015/video/6718335390845095173',download=False)
        (root/'source.info.json').write_text(json.dumps(downloader.sanitize_info(info)))
    raise SystemExit()

root.mkdir(mode=0o700)
for name in ('stream_worker.py','media.py'):
    shutil.copyfile(stage/name,root/name)
shutil.copyfile('/opt/video-downloader/network_guard.py',root/'network_guard.py')
shutil.copyfile(__file__,root/'verify.py')
subprocess.run(['chown','-R','videodl:videodl',str(root)],check=True)
try:
    subprocess.run(['runuser','-u','videodl','--',python,str(root/'verify.py'),'inspect'],check=True,timeout=65)
    original=json.loads((root/'source.info.json').read_text())
    for label,mode,quality in [('video','video',720),('audio','audio',192),('split','video',720)]:
        metadata=root/'source.info.json'
        if label=='split':
            combined=next(item for item in original['formats'] if item.get('vcodec') not in (None,'none') and item.get('acodec') not in (None,'none') and item.get('protocol')=='https')
            split=dict(original)
            split['formats']=[dict(combined,format_id='stream32-video',acodec='none',ext='mp4',height=720),
                              dict(combined,format_id='stream32-audio',vcodec='none',ext='m4a',height=None)]
            metadata=root/'split.info.json';metadata.write_text(json.dumps(split));metadata.chmod(0o644)
        output=root/(label+'.'+('mp4' if mode=='video' else 'mp3'))
        config=root/'stream-config.json'
        config.write_text(json.dumps(dict(args=['--ignore-config','--no-playlist','--socket-timeout','15','--retries','0'],
            metadata=str(metadata),quality=quality,mode=mode,rate='384K',
            ffmpeg='/opt/video-downloader/bin/ffmpeg',output=str(output))))
        subprocess.run(['chown','videodl:videodl',str(config)],check=True)
        with (root/'pipeline.log').open('wb') as log:
            process=subprocess.Popen(['runuser','-u','videodl','--',python,str(root/'stream_worker.py'),'mux',str(config)],stdout=log,stderr=log)
            first=None;start=time.monotonic()
            while process.poll() is None and time.monotonic()-start<120:
                if first is None and output.is_file() and output.stat().st_size>0:first=time.monotonic()-start
                time.sleep(.05)
            if process.poll() is None:process.kill();process.wait();raise RuntimeError('Pipeline timed out')
        if process.returncode:
            print((root/'pipeline.log').read_text(errors='replace')[-2500:])
            raise RuntimeError('Pipeline failed')
        elapsed=time.monotonic()-start
        probe=subprocess.run(['/opt/video-downloader/bin/ffprobe','-v','error','-show_entries','format=duration','-of','json',str(output)],capture_output=True,text=True,check=True)
        assert float(json.loads(probe.stdout)['format']['duration'])>0
        assert first is not None and first<elapsed-.1
        print(json.dumps(dict(mode=label,first_bytes_seconds=round(first,2),finished_seconds=round(elapsed,2),bytes=output.stat().st_size,early_delivery=True)),flush=True)
finally:
    shutil.rmtree(root)
