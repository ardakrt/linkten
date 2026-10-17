"""Opt-in iPhone Photos output, preserving the downloaded resolution."""
import json
from pathlib import Path
import subprocess


def inspect_streams(file, tools):
    result = subprocess.run([str(Path(tools)/'ffprobe'), '-v', 'error',
        '-show_entries', 'stream=codec_type,codec_name,pix_fmt,width,height',
        '-of', 'json', str(file)], capture_output=True, text=True, timeout=15, check=True)
    return json.loads(result.stdout)['streams']


def photos_compatible(streams):
    video = next((s for s in streams if s.get('codec_type') == 'video'), {})
    audio = [s for s in streams if s.get('codec_type') == 'audio']
    return (video.get('codec_name') == 'h264' and video.get('pix_fmt') == 'yuv420p'
            and all(s.get('codec_name') == 'aac' for s in audio))


def prepare_photos(file, tools, run):
    """Use the application's cancellable worker runner, then atomically replace.

    Compatible files pass through without re-encoding. The original survives
    any encoder or validation failure. Only opt-in shortcut jobs call this.
    """
    streams = inspect_streams(file, tools)
    if photos_compatible(streams):
        return False
    video = next((s for s in streams if s.get('codec_type') == 'video'), None)
    if not video:
        raise ValueError('Dosyada iPhone için hazırlanabilecek video bulunamadı.')
    temporary = file.with_name('iphone-ready.mp4')
    try:
        run([str(Path(tools)/'ffmpeg'), '-nostdin', '-y', '-i', str(file),
             '-map', '0:v:0', '-map', '0:a:0?', '-map_metadata', '-1',
             '-vf', 'pad=ceil(iw/2)*2:ceil(ih/2)*2', '-c:v', 'libx264',
             '-preset', 'veryfast', '-crf', '18', '-pix_fmt', 'yuv420p',
             '-threads', '2', '-c:a', 'aac', '-b:a', '192k',
             '-movflags', '+faststart', str(temporary)])
        if not temporary.is_file() or not temporary.stat().st_size:
            raise ValueError('iPhone için video hazırlanamadı.')
        converted = inspect_streams(temporary, tools)
        if not photos_compatible(converted):
            raise ValueError('iPhone video biçimi doğrulanamadı.')
        output_video = next(s for s in converted if s.get('codec_type') == 'video')
        if any(abs(output_video[k]-video[k]) > 1 for k in ('width','height')):
            raise ValueError('iPhone videosunun çözünürlüğü doğrulanamadı.')
        temporary.replace(file)
        return True
    finally:
        temporary.unlink(missing_ok=True)
