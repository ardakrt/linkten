"""Opt-in iPhone Photos output, preserving the downloaded resolution."""
import base64
import json
import os
import re
from pathlib import Path
import subprocess

from .process_runner import sanitized_child_env
from urllib.parse import parse_qs, urlparse


def _ffmpeg_threads():
    """Bound FFmpeg threads for 2-core ARM64 fairness while allowing explicit env overrides."""
    raw = str(os.environ.get('IOS_FFMPEG_THREADS', '2')).strip()
    try:
        value = int(raw)
        if 0 <= value <= 8:
            return str(value)
    except ValueError:
        pass
    return '2'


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


def _is_hevc(fmt):
    return (fmt.get('vcodec') or '').lower().startswith(('hevc', 'h265', 'hvc1', 'hev1'))


def _is_aac(fmt):
    return (fmt.get('acodec') or '').startswith(('mp4a', 'aac'))


def _aac_audio_formats(formats):
    m4a = [f for f in formats if f.get('vcodec') == 'none' and _is_aac(f) and f.get('ext') == 'm4a']
    return m4a or [f for f in formats if f.get('vcodec') == 'none' and _is_aac(f)]


def _fps_matches(candidate_fps, target_fps):
    return (isinstance(candidate_fps, (int, float))
            and isinstance(target_fps, (int, float))
            and abs(float(candidate_fps) - float(target_fps)) <= 0.15)


def _join_format_ids(ids):
    if not ids or not all(isinstance(value, str) and re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.:-]*', value) for value in ids):
        return None
    return '+'.join(ids)


def _same_geometry_matcher(video, formats, codec_check):
    explicit_dr = any(f.get('dynamic_range') is not None for f in formats) or video.get('dynamic_range') is not None
    if explicit_dr:
        if video.get('dynamic_range') != 'SDR':
            return None
        dimensions = ('width', 'height', 'fps')
        if not all(isinstance(video.get(k), (int, float)) and video[k] > 0 for k in dimensions):
            return None

        def matches(fmt):
            return (
                codec_check(fmt)
                and fmt.get('ext') == 'mp4'
                and fmt.get('dynamic_range') == 'SDR'
                and fmt.get('width') == video['width']
                and fmt.get('height') == video['height']
                and _fps_matches(fmt.get('fps'), video['fps'])
            )
        return matches

    if not (isinstance(video.get('width'), (int, float)) and video['width'] > 0
            and isinstance(video.get('height'), (int, float)) and video['height'] > 0):
        return None
    v_fps = video.get('fps')
    has_v_fps = isinstance(v_fps, (int, float)) and v_fps > 0

    def matches(fmt):
        if not (codec_check(fmt) and fmt.get('ext') == 'mp4'
                and fmt.get('dynamic_range') in ('SDR', None)
                and fmt.get('width') == video['width']
                and fmt.get('height') == video['height']):
            return False
        c_fps = fmt.get('fps')
        if has_v_fps and isinstance(c_fps, (int, float)) and c_fps > 0:
            return _fps_matches(c_fps, v_fps)
        if has_v_fps and v_fps > 35:
            return False
        return not (isinstance(c_fps, (int, float)) and c_fps > 35 and not has_v_fps)

    return matches


def _pick_split_or_muxed(formats, matcher, audios):
    if len(audios) == 1:
        alternatives = [f for f in formats if matcher(f) and f.get('acodec') == 'none']
        if not alternatives:
            return None
        chosen_audio = audios[0]
        if not _is_aac(chosen_audio):
            aac_list = _aac_audio_formats(formats)
            if aac_list:
                chosen_audio = aac_list[-1]
        return _join_format_ids([alternatives[-1].get('format_id'), chosen_audio.get('format_id')])
    muxed = [f for f in formats if matcher(f) and _is_aac(f)]
    if muxed:
        return _join_format_ids([muxed[-1].get('format_id')])
    alt_videos = [f for f in formats if matcher(f) and f.get('acodec') == 'none']
    alt_audios = _aac_audio_formats(formats)
    if alt_videos and alt_audios:
        return _join_format_ids([alt_videos[-1].get('format_id'), alt_audios[-1].get('format_id')])
    return None


def native_format(info):
    """Prefer an H264 (or fallback SDR HEVC) stream at the selected SDR size and FPS.

    Prefer AAC audio so iOS Photos never needs Opus-to-AAC transcoding, and prefer
    H264 before HEVC when both exist at the exact same geometry.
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
    formats = info.get('formats') or []
    if _is_h264(video):
        if len(audios) == 1 and not _is_aac(audios[0]):
            aac_list = _aac_audio_formats(formats)
            if aac_list:
                return _join_format_ids([video.get('format_id'), aac_list[-1].get('format_id')])
        return None

    h264_matcher = _same_geometry_matcher(video, formats, _is_h264)
    if h264_matcher is not None:
        picked = _pick_split_or_muxed(formats, h264_matcher, audios)
        if picked:
            return picked
    if _is_hevc(video) and video.get('dynamic_range') in ('SDR', None):
        if len(audios) == 1 and not _is_aac(audios[0]):
            aac_list = _aac_audio_formats(formats)
            if aac_list:
                return _join_format_ids([video.get('format_id'), aac_list[-1].get('format_id')])
        return None
    hevc_matcher = _same_geometry_matcher(video, formats, _is_hevc)
    if hevc_matcher is not None:
        picked = _pick_split_or_muxed(formats, hevc_matcher, audios)
        if picked:
            return picked
    if (isinstance(video.get('width'), (int, float)) and isinstance(video.get('height'), (int, float))
            and video['width'] > 0 and video['height'] > 0):
        return _instagram_progressive_720(info, int(video['height']))
    return None


def _match_codec_at_height(candidates, formats, target_h, codec_check):
    matching = [f for f in candidates if int(f['height']) == target_h
                and codec_check(f) and f.get('ext') == 'mp4'
                and f.get('dynamic_range', 'SDR') in ('SDR', None)]
    split_videos = [f for f in matching if f.get('acodec') == 'none']
    audios = _aac_audio_formats(formats)
    if split_videos and audios:
        return _join_format_ids([split_videos[-1].get('format_id'), audios[-1].get('format_id')])
    muxed = [f for f in matching if _is_aac(f)]
    if muxed:
        return _join_format_ids([muxed[-1].get('format_id')])
    return None


def native_format_for_height(info, max_height):
    """Select an H264+AAC (or fallback SDR HEVC+AAC / IG progressive 720p) MP4 at <= max_height."""
    if not isinstance(max_height, int):
        return None
    formats = info.get('formats') or []
    candidates = [f for f in formats if isinstance(f.get('height'), (int, float))
                  and f['height'] <= max_height and f.get('vcodec') not in (None, 'none')]
    if not candidates:
        return None
    target_h = max(int(f['height']) for f in candidates)
    return (
        _match_codec_at_height(candidates, formats, target_h, _is_h264)
        or _instagram_progressive_720(info, target_h)
        or _match_codec_at_height(candidates, formats, target_h, _is_hevc)
    )


def _is_ios_native_selected(video, audios):
    audio_ok = all(_is_aac(a) for a in audios) if audios else _is_aac(video)
    if not audio_ok:
        return False
    if _is_h264(video):
        return True
    return _is_hevc(video) and video.get('dynamic_range') in ('SDR', None)


def fast_native_quality(info, qualities, labels_map=None):
    """Return 'best' if already iOS-native, else the highest resolution needing zero video transcode."""
    selected = info.get('requested_formats') or ([info] if info.get('vcodec') else [])
    videos = [f for f in selected if f.get('vcodec') not in (None, 'none')]
    audios = [f for f in selected if f.get('vcodec') == 'none']
    if (len(videos) == 1 and _is_ios_native_selected(videos[0], audios)) or native_format(info) is not None:
        return 'best'
    candidates = sorted(
        {int(h) for h in (list((labels_map or {}).values()) + [q for q in (qualities or ()) if isinstance(q, int)])
         if isinstance(h, int)},
        reverse=True,
    )
    for h in candidates:
        if native_format_for_height(info, h) is not None:
            return h
    return 'best'


def instant_qualities(info, qualities):
    """Return subset of qualities that skip CPU transcoding when mixed with transcode-bound ones."""
    selected = info.get('requested_formats') or ([info] if info.get('vcodec') else [])
    videos = [f for f in selected if f.get('vcodec') not in (None, 'none')]
    audios = [f for f in selected if f.get('vcodec') == 'none']
    best_native = bool(
        (len(videos) == 1 and _is_ios_native_selected(videos[0], audios))
        or native_format(info)
    )
    heights = [q for q in qualities if isinstance(q, int)]
    instant = (['best'] if best_native else []) + [
        h for h in heights if native_format_for_height(info, h) is not None
    ]
    total = (1 if 'best' in qualities else 0) + len(heights)
    if not instant or len(instant) >= total:
        return []
    return instant


def inspect_streams(file, tools):
    result = subprocess.run([
        str(Path(tools) / 'ffprobe'), '-v', 'error',
        '-protocol_whitelist', 'file,pipe',
        '-show_entries', 'stream=codec_type,codec_name,codec_tag_string,pix_fmt,width,height,bit_rate,duration:format=duration',
        '-of', 'json', str(file),
    ], capture_output=True, text=True, timeout=15, check=True, env=sanitized_child_env())
    parsed = json.loads(result.stdout)
    streams = parsed.get('streams') or []
    fmt_dur = (parsed.get('format') or {}).get('duration')
    if fmt_dur and streams:
        for stream in streams:
            if not stream.get('duration'):
                stream['duration'] = fmt_dur
    return streams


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


def _is_photos_video_stream(video):
    if video.get('pix_fmt') != 'yuv420p':
        return False
    codec = video.get('codec_name')
    if codec == 'h264':
        return True
    if codec == 'hevc':
        # Apple Photos natively imports 8-bit SDR HEVC when tagged as hvc1.
        return (video.get('codec_tag_string') or '').lower() in ('', 'hvc1')
    return False


def photos_compatible(streams):
    video = next((s for s in streams if s.get('codec_type') == 'video'), {})
    audio = [s for s in streams if s.get('codec_type') == 'audio']
    return _is_photos_video_stream(video) and all(s.get('codec_name') == 'aac' for s in audio)


def _record_stream_duration(streams, probed_out):
    if not isinstance(probed_out, dict):
        return
    for s in streams:
        try:
            dur = float(s.get('duration') or 0)
            if dur > 0:
                probed_out['duration'] = dur
                return
        except (TypeError, ValueError):
            continue


_WATERMARK_PKG_PATH = Path(__file__).resolve().parent.parent / 'static' / 'watermark-linkten.png'
_WATERMARK_FLAT_PATH = Path(__file__).resolve().parent / 'static' / 'watermark-linkten.png'
WATERMARK_PNG = (
    _WATERMARK_PKG_PATH
    if (_WATERMARK_PKG_PATH.is_file() or not _WATERMARK_FLAT_PATH.is_file())
    else _WATERMARK_FLAT_PATH
)


def prepare_photos(file, tools, run, platform=None, probed_out=None, watermark=False, watermark_path=None):
    """Use the application's cancellable worker runner, then atomically replace.

    Compatible files pass through without re-encoding unless `watermark=True` is
    explicitly requested. When watermarking, odd-dimension padding, H.264 yuv420p
    conversion, and responsive bottom-right Linkten badge overlay execute in a single pass.
    """
    streams = inspect_streams(file, tools)
    if not watermark and photos_compatible(streams):
        _record_stream_duration(streams, probed_out)
        return False
    video = next((s for s in streams if s.get('codec_type') == 'video'), None)
    if not video:
        raise ValueError('Dosyada iPhone için hazırlanabilecek video bulunamadı.')
    audio = [s for s in streams if s.get('codec_type') == 'audio']
    audio_options = (['-c:a', 'copy'] if all(s.get('codec_name') == 'aac' for s in audio)
                     else ['-c:a', 'aac', '-b:a', '192k'])
    temporary = file.with_name('iphone-ready.mp4')
    threads = _ffmpeg_threads()
    try:
        if watermark:
            wm_file = Path(watermark_path) if watermark_path else WATERMARK_PNG
            if not wm_file.is_file():
                raise ValueError('Filigran görseli sunucuda bulunamadı.')
            vw = int(video.get('width') or 1080)
            vh = int(video.get('height') or 1080)
            short_edge = max(240, min(vw, vh))
            ratio = short_edge / 1080.0
            target_h = max(32, round(82 * ratio))
            target_h += target_h % 2
            margin_x = max(10, round(28 * ratio))
            margin_y = max(12, round(32 * ratio))
            odd_dims = (vw % 2 != 0) or (vh % 2 != 0)
            base_chain = '[0:v:0]pad=ceil(iw/2)*2:ceil(ih/2)*2[base];' if odd_dims else ''
            base_ref = '[base]' if odd_dims else '[0:v:0]'
            filter_graph = (
                f'{base_chain}'
                f'[1:v:0]scale=-2:{target_h}:flags=lanczos,format=yuva420p[wm];'
                f'{base_ref}[wm]overlay=W-w-{margin_x}:H-h-{margin_y}:format=yuv420[vout]'
            )
            video_encode = [
                '-c:v', 'libx264', '-preset', 'ultrafast', '-crf', '23',
                '-coder', '1', '-deblock', '0:0',
                *_rate_cap_options(video, file),
                '-pix_fmt', 'yuv420p', '-threads', threads,
            ]
            run([str(Path(tools)/'ffmpeg'), '-nostdin', '-y', '-threads', threads,
                 '-protocol_whitelist', 'file,pipe', '-i', str(file),
                 '-protocol_whitelist', 'file,pipe', '-i', str(wm_file),
                 '-filter_complex', filter_graph,
                 '-map', '[vout]', '-map', '0:a:0?', '-map_metadata', '-1',
                 *video_encode, *audio_options, '-movflags', '+faststart', str(temporary)])
        else:
            if video.get('codec_name') == 'h264' and video.get('pix_fmt') == 'yuv420p':
                video_options = ['-c:v', 'copy']
            elif video.get('codec_name') == 'hevc' and video.get('pix_fmt') == 'yuv420p':
                video_options = ['-c:v', 'copy', '-tag:v', 'hvc1']
            else:
                odd_dims = (video.get('width') or 0) % 2 != 0 or (video.get('height') or 0) % 2 != 0
                vf = ['-vf', 'pad=ceil(iw/2)*2:ceil(ih/2)*2'] if odd_dims else []
                # Start from ultrafast (zero B-frames/lookahead, diamond ME) and restore CABAC +
                # deblocking for fast 2-core ARM encodes at >=0.98 SSIM and compact size.
                video_options = [*vf, '-c:v', 'libx264', '-preset', 'ultrafast', '-crf', '23',
                                 '-coder', '1', '-deblock', '0:0',
                                 *_rate_cap_options(video, file),
                                 '-pix_fmt', 'yuv420p', '-threads', threads]
            run([str(Path(tools)/'ffmpeg'), '-nostdin', '-y', '-threads', threads,
                 '-protocol_whitelist', 'file,pipe', '-i', str(file),
                 '-map', '0:v:0', '-map', '0:a:0?', '-map_metadata', '-1',
                 *video_options, *audio_options, '-movflags', '+faststart', str(temporary)])
        if not temporary.is_file() or not temporary.stat().st_size:
            raise ValueError('iPhone için video hazırlanamadı.')
        converted = inspect_streams(temporary, tools)
        if not photos_compatible(converted):
            raise ValueError('iPhone video biçimi doğrulanamadı.')
        output_video = next(s for s in converted if s.get('codec_type') == 'video')
        in_w = int(video.get('width') or 0)
        in_h = int(video.get('height') or 0)
        if in_w > 0 and in_h > 0:
            out_w = int(output_video.get('width') or 0)
            out_h = int(output_video.get('height') or 0)
            in_dims = sorted((in_w, in_h))
            out_dims = sorted((out_w, out_h))
            if any(abs(out_dims[idx] - in_dims[idx]) > 2 for idx in (0, 1)):
                raise ValueError(
                    'Filigranlı videonun çözünürlüğü doğrulanamadı.'
                    if watermark else
                    'iPhone videosunun çözünürlüğü doğrulanamadı.'
                )
        _record_stream_duration(converted, probed_out)
        if 'duration' not in (probed_out or {}):
            _record_stream_duration(streams, probed_out)
        temporary.replace(file)
        return True
    finally:
        temporary.unlink(missing_ok=True)
