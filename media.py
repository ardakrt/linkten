"""Media selection and explicit approximate-size estimates."""
import os
import re
from urllib.parse import quote
from ios_media import efg_duration
AUDIO_RATES=(128,192,320)


def shortcut_quality_labels(formats):
    """Map conventional short-edge labels to the extractor's height selector."""
    labels={}
    for fmt in formats:
        height=fmt.get('height');width=fmt.get('width')
        if fmt.get('vcodec')=='none' or type(height) not in (int,float) or not 1<=height<=8640:
            continue
        height=int(height)
        short=min(int(width),height) if type(width) in (int,float) and width>=1 else height
        label=str(short)+'p'
        labels[label]=max(height,labels.get(label,0))
    return labels

def extension(job):
    return 'mp3' if job.get('mode')=='audio' else 'mp4'

def download_details(job, inline=False):
    ext = extension(job)
    mimetype = 'audio/mpeg' if ext == 'mp3' else 'video/mp4'
    title = re.sub(r'[^\w .-]', '', job.get('download_name') or job['title'])[:100].strip() or 'video'
    filename = f'{title}.{ext}'
    fallback = re.sub(r'[^A-Za-z0-9 ._-]', '', title).strip() or 'video'
    disposition = (
        f'{"inline" if inline else "attachment"}; '
        f'filename="{fallback}.{ext}"; filename*=UTF-8\'\'{quote(filename)}'
    )
    return mimetype, filename, disposition


def _short_edge(fmt):
    height = fmt.get('height')
    width = fmt.get('width')
    if type(height) not in (int, float) or height < 1:
        return int(width) if type(width) in (int, float) and width >= 1 else None
    height = int(height)
    if type(width) in (int, float) and width >= 1:
        return min(int(width), height)
    return height


def estimate_sizes(info, qualities, *, raw_height=False):
    seconds = info.get('duration') or efg_duration(info) or 0
    formats = info.get('formats') or []
    def size(f):
        return f.get('filesize') or f.get('filesize_approx') or ((f.get('tbr') or f.get('abr') or 0) * 1000 * seconds / 8)
    audio_formats = [f for f in formats if f.get('vcodec') == 'none' and f.get('acodec') not in (None, 'none')]
    # yt-dlp supplies formats in increasing preference order, including codec efficiency.
    compatible_audio = [f for f in audio_formats if f.get('ext') == 'm4a'] or audio_formats
    audio = size(compatible_audio[-1]) if compatible_audio else 0
    metric = (lambda f: int(f['height']) if f.get('height') else None) if raw_height else _short_edge
    result = {}
    for height in qualities:
        if not isinstance(height, int):
            continue
        choices = [
            f for f in formats
            if f.get('vcodec') not in (None, 'none') and (m := metric(f)) is not None and m <= height
        ]
        mp4 = [f for f in choices if f.get('ext') == 'mp4']
        if choices:
            chosen = sorted(mp4 or choices, key=lambda f: (metric(f) or 0, f.get('height') or 0))[-1]
            value = size(chosen) + (audio if chosen.get('acodec') == 'none' else 0)
            result[str(height)] = round(value) if value else None
    return {'video': result, 'audio': {str(rate): round(seconds * rate * 1000 / 8) if seconds else None for rate in AUDIO_RATES}}


def summarize_video_formats(info, select_quality=False):
    """Extract sorted resolutions, bitrate-aware estimates, audio availability, and thumbnail."""
    formats = info.get('formats') or []
    if select_quality:
        heights = sorted({int(f['height']) for f in formats if f.get('height') and f.get('vcodec') != 'none'})
        qualities = ['best'] + sorted(h for h in heights if 1 <= h <= 8640)
        maximum = max(heights) if heights else None
        estimates = estimate_sizes(info, qualities, raw_height=True)
    else:
        short_edges = sorted({s for f in formats if f.get('vcodec') != 'none' and (s := _short_edge(f)) and 1 <= s <= 8640})
        maximum = max(short_edges) if short_edges else None
        qualities = [h for h in (360, 480, 720, 1080, 1440, 2160) if maximum and maximum >= h]
        if maximum and maximum not in qualities:
            qualities.append(maximum)
        qualities = ['best'] + sorted(qualities)
        estimates = estimate_sizes(info, qualities, raw_height=False)
    return dict(
        title=info.get('title') or 'Video',
        duration=info.get('duration'),
        thumbnail=info.get('thumbnail'),
        qualities=qualities,
        max_height=maximum,
        estimates=estimates,
        audio_available=any(f.get('acodec') not in (None, 'none') for f in formats),
    )


def transfer_profile(platform):
    """Bounded, independently tunable profiles; preserve proven defaults until measured."""
    key = {'YouTube': 'YOUTUBE', 'Instagram': 'INSTAGRAM', 'TikTok': 'TIKTOK', 'X': 'X', 'Facebook': 'FACEBOOK', 'Spotify': 'YOUTUBE'}.get(platform, 'DEFAULT')
    def bounded(name, default, low, high):
        try:return max(low, min(high, int(os.environ.get('DOWNLOAD_' + key + '_' + name, default))))
        except ValueError:return default
    return bounded('FRAGMENTS', 10, 1, 16), bounded('CHUNK_MIB', 10, 1, 10)


def _bound_filters(quality, *, raw_height=False):
    if raw_height:
        return (f'[height<={quality}]',)
    return (f'[width<={quality}][aspect_ratio<1]', f'[height<={quality}]')


def tiktok_video_format(quality, mirror='-0', *, raw_height=False):
    """Prefer a specific TikTok CDN mirror suffix first while retaining generic fallback."""
    if quality == 'best':
        return f'bv*[format_id$={mirror}]+ba/b[format_id$={mirror}]/bv*+ba/b'
    bounds = _bound_filters(quality, raw_height=raw_height)
    parts = []
    for cond in bounds:
        parts.append(f'bv*{cond}[format_id$={mirror}][ext=mp4]+ba[ext=m4a]')
    for cond in bounds:
        parts.append(f'b{cond}[format_id$={mirror}][ext=mp4]')
    for cond in bounds:
        parts.append(f'bv*{cond}[format_id$={mirror}]+ba')
    for cond in bounds:
        parts.append(f'b{cond}[format_id$={mirror}]')
    for cond in bounds:
        parts.append(f'bv*{cond}[ext=mp4]+ba[ext=m4a]')
    for cond in bounds:
        parts.append(f'b{cond}[ext=mp4]')
    for cond in bounds:
        parts.append(f'bv*{cond}+ba')
    for cond in bounds:
        parts.append(f'b{cond}')
    parts.append('b')
    return '/'.join(parts)


def output_options(directory, quality, mode, rate, platform=None, *, raw_height=False):
    template = 'download:AKIS_PROGRESS {"format":%(info.format_id)j,"progress":{"downloaded_bytes":%(progress.downloaded_bytes|0)s,"total_bytes":%(progress.total_bytes|0)s,"total_bytes_estimate":%(progress.total_bytes_estimate|0)s,"speed":%(progress.speed|0)s}}'
    fragments, chunk = transfer_profile(platform)
    common = ['--newline', '--progress', '--progress-delta', '0.5', '--progress-template', template, '--no-colors', '--limit-rate', rate,
              '--concurrent-fragments', str(fragments), '--buffer-size', '64K']
    if platform != 'TikTok':
        common.extend(['--http-chunk-size', str(chunk) + 'M'])
    if mode == 'audio':
        return common + ['-f', 'ba[ext=m4a]/ba/b', '-x', '--audio-format', 'mp3', '--audio-quality', str(quality) + 'K',
                         '--postprocessor-args', 'ExtractAudio+ffmpeg:-threads 1', '-o', str(directory / 'video.%(ext)s')]
    if platform == 'TikTok':
        fmt = tiktok_video_format(quality, raw_height=raw_height)
    elif quality == 'best':
        fmt = 'bv*+ba/b'
    else:
        bounds = _bound_filters(quality, raw_height=raw_height)
        parts = [f'bv*{c}[ext=mp4]+ba[ext=m4a]' for c in bounds]
        parts += [f'b{c}[ext=mp4]' for c in bounds]
        parts += [f'bv*{c}+ba' for c in bounds]
        parts += [f'b{c}' for c in bounds]
        parts.append('b')
        fmt = '/'.join(parts)
    return common + ['-f', fmt, '--merge-output-format', 'mp4', '--remux-video', 'mp4',
                     '--postprocessor-args', 'Merger+ffmpeg:-threads 2', '-o', str(directory / 'video.%(ext)s')]

