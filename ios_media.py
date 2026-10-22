"""Opt-in iPhone Photos output, preserving the downloaded resolution."""
import json
import re
from pathlib import Path
import subprocess


def native_format(info):
    """Prefer a separate H264 stream only at the selected SDR size and FPS.

    Keep the originally selected audio stream. Missing metadata, HDR, muxed
    alternatives and lower-resolution/FPS variants retain the original choice.
    IDs are validated before using them in yt-dlp's format expression syntax.
    """
    selected = info.get('requested_formats') or []
    videos = [f for f in selected if f.get('vcodec') not in (None, 'none')]
    audios = [f for f in selected if f.get('vcodec') == 'none']
    if len(videos) != 1 or len(audios) != 1:
        return None
    video = videos[0]
    if (video.get('vcodec') or '').startswith(('h264', 'avc1')):
        return None
    if video.get('dynamic_range') != 'SDR':
        return None
    dimensions = ('width', 'height', 'fps')
    if not all(isinstance(video.get(k), (int, float)) and video[k] > 0 for k in dimensions):
        return None
    alternatives = [f for f in info.get('formats', [])
        if (f.get('vcodec') or '').startswith(('h264', 'avc1')) and f.get('acodec') == 'none'
        and f.get('ext') == 'mp4' and f.get('dynamic_range') == 'SDR'
        and all(f.get(k) == video[k] for k in dimensions)]
    if not alternatives:
        return None
    ids = [alternatives[-1].get('format_id'), audios[0].get('format_id')]
    if not all(isinstance(value, str) and re.fullmatch(r'[A-Za-z0-9_.:-]+', value) for value in ids):
        return None
    return '+'.join(ids)


def native_format_for_height(info, max_height):
    """Select an H264+AAC stream pair at <= max_height when it matches the best available resolution."""
    if not isinstance(max_height, int):
        return None
    formats = info.get('formats') or []
    candidates = [f for f in formats if isinstance(f.get('height'), (int, float))
                  and f['height'] <= max_height and f.get('vcodec') not in (None, 'none')]
    if not candidates:
        return None
    target_h = max(int(f['height']) for f in candidates)
    h264 = [f for f in candidates if int(f['height']) == target_h
            and (f.get('vcodec') or '').startswith(('h264', 'avc1'))
            and f.get('acodec') == 'none' and f.get('ext') == 'mp4'
            and f.get('dynamic_range', 'SDR') in ('SDR', None)]
    audios = [f for f in formats if f.get('vcodec') == 'none'
              and (f.get('acodec') or '').startswith(('mp4a', 'aac')) and f.get('ext') == 'm4a']
    if not h264 or not audios:
        return None
    ids = [h264[-1].get('format_id'), audios[-1].get('format_id')]
    if not all(isinstance(value, str) and re.fullmatch(r'[A-Za-z0-9_.:-]+', value) for value in ids):
        return None
    return '+'.join(ids)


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


def prepare_photos(file, tools, run, platform=None):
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
        # Keep already-compatible streams bit-for-bit. In particular, AAC from
        # Instagram does not need another lossy audio encode.
        if video.get('codec_name') == 'h264' and video.get('pix_fmt') == 'yuv420p':
            video_options = ['-c:v', 'copy']
        else:
            odd_dims = (video.get('width') or 0) % 2 != 0 or (video.get('height') or 0) % 2 != 0
            vf = ['-vf', 'pad=ceil(iw/2)*2:ceil(ih/2)*2'] if odd_dims else []
            # Prioritize preparation latency on the two-core worker. Slower
            # presets save bytes but make long reels wait before transfer starts.
            video_options = [*vf, '-c:v', 'libx264', '-preset', 'ultrafast',
                             '-crf', '18', '-pix_fmt', 'yuv420p', '-threads', '0']
            if platform == 'Instagram':
                # Keep the fast encoder, resolution, FPS and CRF. A small motion
                # search avoids ultrafast's oversized files on noisy reels.
                video_options += ['-8x8dct', '1', '-subq', '1']
        audio = [s for s in streams if s.get('codec_type') == 'audio']
        audio_options = (['-c:a', 'copy'] if all(s.get('codec_name') == 'aac' for s in audio)
                         else ['-c:a', 'aac', '-b:a', '192k'])
        run([str(Path(tools)/'ffmpeg'), '-nostdin', '-y', '-threads', '0', '-i', str(file),
             '-map', '0:v:0', '-map', '0:a:0?', '-map_metadata', '-1',
             *video_options, *audio_options, '-movflags', '+faststart', str(temporary)])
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
