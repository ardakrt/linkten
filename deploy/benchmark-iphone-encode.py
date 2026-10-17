"""Private media benchmark; reports no URLs or account data."""
import json, subprocess, time
from pathlib import Path

root = Path('/home/opc/akis-native-audit')
tools = Path('/opt/video-downloader/bin')
metadata = Path('/var/lib/video-downloader/71658da81a675f0794a55ff9d08e6a24/source.info.json')
source = root/'source-best.mp4'
def run(args, label, timeout=180):
    start = time.monotonic()
    with (root/(label+'.log')).open('wb') as log:
        subprocess.run(args, stdout=log, stderr=subprocess.STDOUT, timeout=timeout, check=True)
    return round(time.monotonic()-start, 3)
if not source.exists():
    run([str(tools/'yt-dlp'), '--ignore-config', '--no-playlist', '--no-progress',
         '--ffmpeg-location', str(tools), '--load-info-json', str(metadata),
         '-f', 'bv*+ba/b', '--merge-output-format', 'mp4', '-o', str(source)], 'source')
probe = json.loads(subprocess.check_output([str(tools/'ffprobe'), '-v', 'error',
    '-show_entries', 'stream=codec_type,codec_name,width,height,r_frame_rate',
    '-of', 'json', str(source)], text=True))
print(json.dumps(dict(source=probe)), flush=True)
results=[]
for preset in ('veryfast', 'superfast', 'ultrafast'):
    target=root/(preset+'.mp4')
    elapsed=run([str(tools/'ffmpeg'), '-nostdin', '-y', '-i', str(source), '-t', '12',
        '-map', '0:v:0', '-map', '0:a:0?', '-map_metadata', '-1',
        '-vf', 'pad=ceil(iw/2)*2:ceil(ih/2)*2', '-c:v', 'libx264', '-preset', preset,
        '-crf', '18', '-pix_fmt', 'yuv420p', '-threads', '2',
        '-c:a', 'copy', '-movflags', '+faststart', str(target)], preset)
    result=dict(preset=preset, seconds=elapsed, bytes=target.stat().st_size, sample_seconds=12)
    results.append(result);print(json.dumps(result), flush=True)
(root/'encode-results.json').write_text(json.dumps(results))
