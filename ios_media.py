"""Opt-in iPhone Photos output, preserving the downloaded resolution."""
import base64
import json
import re
from pathlib import Path
import subprocess
from urllib.parse import parse_qs, urlparse


def _url_efg(fmt):
    """Decode Instagram's URL `efg` JSON payload when present."""
    url = fmt.get('url') or ''
    if not url:
        return {}
    try:
        encoded = parse_qs(urlparse(url).query).get('efg', ('',))[0]
        if not encoded:
            return {}
        padded = encoded + '=' * (-len(encoded) % 4)
        payload = json.loads(base64.urlsafe_b64decode(padded.encode('ascii')).decode('utf-8'))
        return payload if isinstance(payload, dict) else {}
    except (ValueError, UnicodeDecodeError, json.JSONDecodeError, TypeError):
        return {}


def _url_vencode_tag(fmt):
    """Decode Instagram's URL `efg` vencode_tag metadata when present."""
    return _url_efg(fmt).get('vencode_tag') or ''


def efg_duration(info):
    """Return fallback video duration in seconds from Instagram `efg` metadata."""
    for fmt in info.get('formats') or []:
        value = _url_efg(fmt).get('duration_s')
        if isinstance(value, (int, float)) and value > 0:
            return float(value)
    return None


def _instagram_progressive_720(info, target_h):
    """Return Instagram's progressive 720p H.264+AAC format ID for non-HFR 720p targets."""
    formats = info.get('formats') or []
    at_target = [f for f in formats if isinstance(f.get('height'), (int, float))
                 and int(f['height']) == target_h and f.get('vcodec') not in (None, 'none')]
    widths = [f for f in at_target if isinstance(f.get('width'), (int, float)) and f['width'] > 0]
    if not widths or any(min(int(f['width']), int(f['height'])) != 720 for f in widths):
        return None
    if any(f.get('dynamic_range', 'SDR') not in ('SDR', None) for f in at_target):
        return None
    if any('-hfr' in _url_vencode_tag(f).lower()
           or (isinstance(f.get('fps'), (int, float)) and f['fps'] > 35)
           for f in at_target):
        return None
    for fmt in formats:
        if fmt.get('ext') != 'mp4':
            continue
        tag = _url_vencode_tag(fmt)
        if tag.startswith('xpv_progressive.INSTAGRAM.') and re.search(r'(?:^|\.)720(?:\.|$)', tag):
            return _join_format_ids([fmt.get('format_id')])
    return None


def _is_h264(fmt):
    return (fmt.get('vcodec') or '').startswith(('h264', 'avc1'))


def _is_aac(fmt):
    return (fmt.get('acodec') or '').startswith(('mp4a', 'aac'))


def _fps_matches(candidate_fps, target_fps):
    return (isinstance(candidate_fps, (int, float))
            and isinstance(target_fps, (int, float))
            and abs(float(candidate_fps) - float(target_fps)) <= 0.15)


def _join_format_ids(ids):
    if not ids or not all(isinstance(value, str) and re.fullmatch(r'[A-Za-z0-9_.:-]+', value) for value in ids):
        return None
    return '+'.join(ids)


def native_format(info):
    """Prefer an H264 stream only at the selected SDR size and FPS.

    Keep the originally selected audio stream for split formats, or pick an
    equivalent SDR H264+AAC muxed/split option for single muxed non-H264 picks.
    Missing metadata, HDR, and lower-resolution/FPS variants retain the original
    choice. IDs are validated before using them in yt-dlp's format syntax.
    """
    selected = info.get('requested_formats') or ([info] if info.get('vcodec') else [])
    videos = [f for f in selected if f.get('vcodec') not in (None, 'none')]
    audios = [f for f in selected if f.get('vcodec') == 'none']
    if len(videos) != 1 or len(audios) > 1:
        return None
    video = videos[0]
    muxed_source = len(audios) == 0 and video.get('acodec') not in (None, 'none')
    if len(audios) == 0 and not muxed_source:
        return None
    if _is_h264(video):
        return None
    if video.get('dynamic_range') != 'SDR':
        return None
    dimensions = ('width', 'height', 'fps')
    if not all(isinstance(video.get(k), (int, float)) and video[k] > 0 for k in dimensions):
        if isinstance(video.get('width'), (int, float)) and isinstance(video.get('height'), (int, float)) and video['width'] > 0 and video['height'] > 0:
            return _instagram_progressive_720(info, int(video['height']))
        return None

    def same_video_geometry(fmt):
        return (
            _is_h264(fmt)
            and fmt.get('ext') == 'mp4'
            and fmt.get('dynamic_range') == 'SDR'
            and fmt.get('width') == video['width']
            and fmt.get('height') == video['height']
            and _fps_matches(fmt.get('fps'), video['fps'])
        )

    formats = info.get('formats', [])
    if len(audios) == 1:
        alternatives = [f for f in formats if same_video_geometry(f) and f.get('acodec') == 'none']
        if not alternatives:
            return _instagram_progressive_720(info, int(video['height']))
        ids = [alternatives[-1].get('format_id'), audios[0].get('format_id')]
    else:
        muxed = [f for f in formats if same_video_geometry(f) and _is_aac(f)]
        if muxed:
            ids = [muxed[-1].get('format_id')]
        else:
            alt_videos = [f for f in formats if same_video_geometry(f) and f.get('acodec') == 'none']
            alt_audios = [f for f in formats if f.get('vcodec') == 'none' and _is_aac(f) and f.get('ext') == 'm4a']
            if not alt_videos or not alt_audios:
                return _instagram_progressive_720(info, int(video['height']))
            ids = [alt_videos[-1].get('format_id'), alt_audios[-1].get('format_id')]
    return _join_format_ids(ids)


def native_format_for_height(info, max_height):
    """Select an H264+AAC split pair or muxed MP4 at <= max_height for the best resolution."""
    if not isinstance(max_height, int):
        return None
    formats = info.get('formats') or []
    candidates = [f for f in formats if isinstance(f.get('height'), (int, float))
                  and f['height'] <= max_height and f.get('vcodec') not in (None, 'none')]
    if not candidates:
        return None
    target_h = max(int(f['height']) for f in candidates)
    matching = [f for f in candidates if int(f['height']) == target_h
                and _is_h264(f) and f.get('ext') == 'mp4'
                and f.get('dynamic_range', 'SDR') in ('SDR', None)]
    h264 = [f for f in matching if f.get('acodec') == 'none']
    audios = [f for f in formats if f.get('vcodec') == 'none' and _is_aac(f) and f.get('ext') == 'm4a']
    if h264 and audios:
        return _join_format_ids([h264[-1].get('format_id'), audios[-1].get('format_id')])
    muxed = [f for f in matching if _is_aac(f)]
    if muxed:
        return _join_format_ids([muxed[-1].get('format_id')])
    return _instagram_progressive_720(info, target_h)


def inspect_streams(file, tools):
    result = subprocess.run([str(Path(tools)/'ffprobe'), '-v', 'error',
        '-show_entries', 'stream=codec_type,codec_name,pix_fmt,width,height,bit_rate,duration',
        '-of', 'json', str(file)], capture_output=True, text=True, timeout=15, check=True)
    return json.loads(result.stdout)['streams']


def _source_kbps(video, file):
    """Estimate source video bitrate in kbps from probe metadata or file size."""
    try:
        bps = float(video.get('bit_rate') or 0)
    except (TypeError, ValueError):
        bps = 0
    if bps > 0:
        return bps / 1000.0
    try:
        duration = float(video.get('duration') or 0)
        if duration > 0 and file.is_file():
            return file.stat().st_size * 8.0 / duration / 1000.0
    except (OSError, TypeError, ValueError):
        pass
    return None


def _rate_cap_options(video, file):
    """Bound H.264 peak rate relative to the source so compressed clips do not bloat 5x."""
    kbps = _source_kbps(video, file)
    if not kbps:
        return []
    cap = min(max(round(kbps * 1.65), 2200), 24000)
    return ['-maxrate', f'{cap}k', '-bufsize', f'{cap * 2}k']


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
            # Start from ultrafast (zero B-frames/lookahead, diamond ME) and restore CABAC +
            # deblocking for ~20% faster 2-core ARM encodes at >=0.98 SSIM and compact size.
            video_options = [*vf, '-c:v', 'libx264', '-preset', 'ultrafast', '-crf', '23',
                             '-coder', '1', '-deblock', '0:0',
                             *_rate_cap_options(video, file),
                             '-pix_fmt', 'yuv420p', '-threads', '0']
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
