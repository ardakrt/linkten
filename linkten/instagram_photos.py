"""Opt-in Instagram still-image posts; video jobs keep the existing pipeline."""
from concurrent.futures import ThreadPoolExecutor
import json
import math
from pathlib import Path
import shutil
import subprocess

from .process_runner import sanitized_child_env

MAX_PHOTOS = 20
MAX_PHOTO_BYTES = 20 * 1024 * 1024
MAX_PHOTO_DIMENSION = 12000
MAX_PHOTO_PIXELS = 40_000_000
MAX_PHOTO_MUSIC_BYTES = 50 * 1024 * 1024


def photo_entries(info):
    entries = info.get('entries') if info.get('_type') in ('playlist', 'multi_video') else [info]
    if not isinstance(entries, list) or not entries:
        return None
    if len(entries) > MAX_PHOTOS:
        raise ValueError('Bir gönderide en fazla 20 fotoğraf indirilebilir.')
    images = [entry for entry in entries if isinstance(entry, dict) and not entry.get('formats')
              and not entry.get('duration')
              and any((t.get('url') or '').startswith('https://') for t in (entry.get('thumbnails') or []))]
    if not images:
        return None
    if len(images) != len(entries):
        raise ValueError('Fotoğraf ve video karışık albümler henüz desteklenmiyor. Tek bir fotoğraf gönderisi paylaş.')
    return images


def _verify_photo(tools, target, index, run=None, *, ctx=None, ffmpeg_semaphore=None):
    result = subprocess.run([
        str(Path(tools) / 'ffprobe'), '-v', 'error',
        '-protocol_whitelist', 'file,pipe',
        '-max_pixels', str(MAX_PHOTO_PIXELS),
        '-show_entries', 'stream=codec_name,width,height',
        '-of', 'json', str(target),
    ], capture_output=True, text=True, check=True, timeout=15, env=sanitized_child_env())
    streams = json.loads(result.stdout).get('streams', [])
    if len(streams) != 1:
        raise ValueError('İndirilen fotoğraf doğrulanamadı.')
    width = streams[0].get('width')
    height = streams[0].get('height')
    if (
        not isinstance(width, int) or isinstance(width, bool)
        or not isinstance(height, int) or isinstance(height, bool)
        or not (0 < width <= MAX_PHOTO_DIMENSION and 0 < height <= MAX_PHOTO_DIMENSION)
        or width * height > MAX_PHOTO_PIXELS
    ):
        raise ValueError('İndirilen fotoğraf doğrulanamadı.')
    codec=streams[0].get('codec_name')
    if codec!='mjpeg':
        # Extensionless CDN URLs can contain PNG/WebP/AVIF bytes even when
        # yt-dlp names them .jpg and consequently skips thumbnail conversion.
        # Trust the probed content, and use the cancellable job runner.
        if run is None or codec not in ('png','webp','av1'):
            raise ValueError('İndirilen fotoğraf doğrulanamadı.')
        normalized=target.with_name(target.stem+'-normalized.jpg')
        sem = ffmpeg_semaphore if ffmpeg_semaphore is not None else getattr(ctx, 'ffmpeg_semaphore', None)
        norm_cmd = [
            str(Path(tools) / 'ffmpeg'), '-nostdin', '-y', '-v', 'error',
            '-max_pixels', str(MAX_PHOTO_PIXELS), '-protocol_whitelist', 'file,pipe',
            '-i', str(target),
            '-map', '0:v:0', '-frames:v', '1', '-c:v', 'mjpeg', '-q:v', '2',
            '-pix_fmt', 'yuvj444p', str(normalized),
        ]
        try:
            if sem is not None:
                with sem:
                    run(norm_cmd)
            else:
                run(norm_cmd)
            if not normalized.is_file() or not 0<normalized.stat().st_size<=MAX_PHOTO_BYTES:
                raise ValueError('Fotoğraf indirilemedi veya 20 MB sınırını aşıyor.')
            result=_verify_photo(tools,normalized,index)
            if (result['width'],result['height'])!=(width,height):
                raise ValueError('İndirilen fotoğraf doğrulanamadı.')
            normalized.replace(target)
            return result
        finally:
            normalized.unlink(missing_ok=True)
    return dict(index=index,kind='image',width=width,height=height,size=target.stat().st_size)


def prepare_images(entries, directory, command, tools, run, *, ctx=None, ffmpeg_semaphore=None):
    """Use the existing guarded downloader and cancellable worker runner."""
    def download_one(index, entry):
        entry=dict(entry)
        # Instagram's candidates are returned reversed by the pinned extractor.
        # With unknown dimensions, lexical thumbnail IDs put '9' after '11',
        # incorrectly selecting 480px over 720px. Preserve provider order.
        entry['thumbnails']=[{**thumb,'preference':rank} for rank,thumb in enumerate(entry['thumbnails'])]
        entry.pop('thumbnail',None)
        metadata = directory / ('photo-source-'+str(index)+'.json')
        metadata.write_text(json.dumps(entry), encoding='utf-8');metadata.chmod(0o600)
        target = directory / ('photo-'+str(index)+'.jpg')
        options = ['--ignore-no-formats-error', '--skip-download', '--write-thumbnail',
                   '--convert-thumbnails', 'jpg',
                   '--postprocessor-args', f'ffmpeg_i:-protocol_whitelist file,pipe -max_pixels {MAX_PHOTO_PIXELS}',
                   '--load-info-json', str(metadata),
                   '-o', str(target.with_suffix('.%(ext)s')),
                   '-o', 'thumbnail:'+str(target.with_suffix('.%(ext)s'))]
        run(command[:-2]+options)
        # yt-dlp leaves an existing JPEG's .jpeg suffix unchanged even when
        # --convert-thumbnails jpg is requested. Canonicalize before validation.
        jpeg=target.with_suffix('.jpeg')
        if not target.exists() and jpeg.is_file():jpeg.replace(target)
        if not target.is_file() or not 0 < target.stat().st_size <= MAX_PHOTO_BYTES:
            raise ValueError('Fotoğraf indirilemedi veya 20 MB sınırını aşıyor.')
        return target

    def process_one(index, entry):
        return _verify_photo(
            tools, download_one(index, entry), index, run,
            ctx=ctx, ffmpeg_semaphore=ffmpeg_semaphore,
        )

    if len(entries) <= 1:
        return [process_one(index, entry) for index, entry in enumerate(entries)]
    with ThreadPoolExecutor(max_workers=min(4, len(entries))) as pool:
        futures = [pool.submit(process_one, index, entry)
                   for index, entry in enumerate(entries)]
        return [future.result() for future in futures]


def _probe_audio_duration(tools, path):
    try:
        result = subprocess.run(
            [str(Path(tools) / 'ffprobe'), '-v', 'error',
             '-protocol_whitelist', 'file,pipe',
             '-show_entries', 'format=duration',
             '-of', 'default=nw=1:nk=1', str(path)],
            capture_output=True, text=True, timeout=15, check=True, env=sanitized_child_env(),
        )
    except (OSError, subprocess.SubprocessError) as exc:
        raise ValueError('Müzik süresi doğrulanamadı.') from exc
    raw = (result.stdout or '').strip()
    if not raw or raw.upper() == 'N/A':
        raise ValueError('Müzik süresi doğrulanamadı.')
    try:
        val = float(raw)
    except ValueError as exc:
        raise ValueError('Müzik süresi doğrulanamadı.') from exc
    if not (val == val and val != float('inf') and val != float('-inf')):
        raise ValueError('Müzik süresi doğrulanamadı.')
    return val


def _extract_tools_from_command(command):
    if not isinstance(command, (list, tuple)):
        return None
    for idx, token in enumerate(command):
        if token == '--ffmpeg-location' and idx + 1 < len(command):
            return command[idx + 1]
    return None


def _verify_photo_music(path, tools=None):
    """Validate downloaded background music size and audio streams via guarded ffprobe."""
    if not path.is_file():
        raise ValueError('Fotoğraf müziği doğrulanamadı.')
    size = path.stat().st_size
    if not 0 < size <= MAX_PHOTO_MUSIC_BYTES:
        raise ValueError('Fotoğraf müziği boyut sınırını aşıyor.')
    ffprobe_bin = str(Path(tools) / 'ffprobe') if tools else shutil.which('ffprobe')
    if not ffprobe_bin:
        raise ValueError('Fotoğraf müziği doğrulanamadı.')
    try:
        result = subprocess.run(
            [ffprobe_bin, '-v', 'error',
             '-protocol_whitelist', 'file,pipe',
             '-show_entries', 'stream=codec_type,codec_name:format=duration',
             '-of', 'json', str(path)],
            capture_output=True, text=True, timeout=15, check=True, env=sanitized_child_env(),
        )
        parsed = json.loads(result.stdout or '{}')
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        raise ValueError('Fotoğraf müziği doğrulanamadı.') from exc
    streams = parsed.get('streams') or []
    audio_streams = [s for s in streams if isinstance(s, dict) and s.get('codec_type') == 'audio']
    if not audio_streams:
        raise ValueError('Fotoğraf müziği doğrulanamadı.')
    raw_dur = (parsed.get('format') or {}).get('duration')
    if raw_dur is not None and str(raw_dur).strip().upper() not in ('', 'N/A'):
        try:
            dur = float(raw_dur)
        except ValueError as exc:
            raise ValueError('Müzik süresi doğrulanamadı.') from exc
        if not math.isfinite(dur) or not 0 < dur <= 7200:
            raise ValueError('Müzik süresi geçersiz.')
    return path


def download_photo_music(music, directory, command, run, *, tools=None):
    """Download background music safely through the guarded downloader."""
    if not isinstance(music, dict) or not isinstance(music.get('url'), str) or not music['url'].startswith('https://'):
        return None
    resolved_tools = tools or _extract_tools_from_command(command)
    for existing in directory.glob('photo-music.*'):
        if existing.suffix not in ('.json', '.part', '.ytdl') and existing.is_file() and existing.stat().st_size > 0:
            return _verify_photo_music(existing, tools=resolved_tools)
    ext = music.get('ext') if music.get('ext') in ('mp3', 'm4a', 'aac', 'ogg', 'opus') else 'mp3'
    headers = music.get('http_headers') if isinstance(music.get('http_headers'), dict) else {'Referer': command[-1]}
    info = {
        'id': 'music',
        'title': 'Audio',
        'formats': [{
            'format_id': 'music',
            'url': music['url'],
            'ext': ext,
            'vcodec': 'none',
            'acodec': ext,
            'http_headers': headers,
        }],
    }
    meta = directory / 'photo-music-source.json'
    meta.write_text(json.dumps(info), encoding='utf-8')
    meta.chmod(0o600)
    options = ['--load-info-json', str(meta), '-f', 'music', '--no-playlist',
               '--max-filesize', str(MAX_PHOTO_MUSIC_BYTES),
               '-o', str(directory / 'photo-music.%(ext)s')]
    run(command[:-2] + options)
    candidates = [p for p in directory.glob('photo-music.*')
                  if p.suffix not in ('.json', '.part', '.ytdl') and p.is_file() and p.stat().st_size > 0]
    if not candidates:
        raise ValueError('Fotoğraf müziği indirilemedi.')
    chosen = candidates[0]
    try:
        return _verify_photo_music(chosen, tools=resolved_tools)
    except ValueError:
        chosen.unlink(missing_ok=True)
        raise


def render_photo_video(entries, music, directory, command, tools, run, *, ctx=None, ffmpeg_semaphore=None):
    """Combine photo(s) and background music into an H.264/AAC MP4 video."""
    sem = ffmpeg_semaphore if ffmpeg_semaphore is not None else getattr(ctx, 'ffmpeg_semaphore', None)

    def _run_ffmpeg(cmd):
        if sem is not None:
            with sem:
                return run(cmd)
        return run(cmd)

    missing = [i for i in range(len(entries)) if not (directory / f'photo-{i}.jpg').is_file()
               or (directory / f'photo-{i}.jpg').stat().st_size == 0]
    if missing:
        items = prepare_images(entries, directory, command, tools, run, ctx=ctx, ffmpeg_semaphore=ffmpeg_semaphore)
    else:
        items = [_verify_photo(tools, directory / f'photo-{i}.jpg', i) for i in range(len(entries))]
    if not items:
        raise ValueError('Videoya dönüştürülecek fotoğraf bulunamadı.')

    max_w = max(int(i['width']) for i in items)
    max_h = max(int(i['height']) for i in items)
    long_edge = max(max_w, max_h)
    if long_edge > 1920:
        scale = 1920.0 / long_edge
        max_w = round(max_w * scale)
        max_h = round(max_h * scale)
    out_w = max(240, max_w - (max_w % 2))
    out_h = max(240, max_h - (max_h % 2))

    music_file = download_photo_music(music, directory, command, run, tools=tools)
    start_sec = 0.0
    if music_file:
        probed = _probe_audio_duration(tools, music_file)
        if not 0 < probed <= 7200:
            raise ValueError('Müzik süresi geçersiz.')
        start_sec = max(0.0, float((music or {}).get('start_ms') or 0) / 1000.0)
        if start_sec >= probed:
            start_sec = 0.0
        avail = probed - start_sec
        dur_ms = (music or {}).get('duration_ms')
        total_dur = min(avail, float(dur_ms) / 1000.0) if isinstance(dur_ms, (int, float)) and dur_ms > 0 else min(avail, 180.0)
        if total_dur < 1.0:
            total_dur = min(probed, 15.0)
    else:
        total_dur = max(4.0, len(items) * 3.0)

    count = len(items)
    per_slide = total_dur / count
    slide_paths = []
    temp_slides = []
    concat_file = directory / 'slides.txt'
    target = directory / 'video.mp4'
    temporary = directory / 'photo-video.tmp.mp4'
    try:
        for idx, item in enumerate(items):
            src_img = directory / f'photo-{idx}.jpg'
            if int(item['width']) == out_w and int(item['height']) == out_h:
                slide_paths.append(src_img)
            else:
                norm_img = directory / f'slide-{idx}.jpg'
                _run_ffmpeg([
                    str(Path(tools) / 'ffmpeg'), '-nostdin', '-y', '-threads', '1', '-filter_threads', '1',
                    '-protocol_whitelist', 'file,pipe', '-i', str(src_img),
                    '-vf', f'scale={out_w}:{out_h}:force_original_aspect_ratio=decrease,pad={out_w}:{out_h}:(ow-iw)/2:(oh-ih)/2:black,setsar=1',
                    '-frames:v', '1', '-q:v', '2', str(norm_img),
                ])
                slide_paths.append(norm_img)
                temp_slides.append(norm_img)

        cmd = [str(Path(tools) / 'ffmpeg'), '-nostdin', '-y', '-threads', '2', '-filter_threads', '1', '-filter_complex_threads', '1']
        if count == 1:
            cmd.extend(['-loop', '1', '-framerate', '24', '-t', f'{total_dur:.3f}', '-protocol_whitelist', 'file,pipe', '-i', str(slide_paths[0])])
            vf_opts = ['-vf', 'fps=24,format=yuv420p']
        else:
            lines = ['ffconcat version 1.0']
            for sp in slide_paths:
                escaped = str(sp.resolve()).replace("'", "'\\''")
                lines.append(f"file '{escaped}'")
                lines.append(f'duration {per_slide:.4f}')
            escaped_last = str(slide_paths[-1].resolve()).replace("'", "'\\''")
            lines.append(f"file '{escaped_last}'")
            concat_file.write_text('\n'.join(lines) + '\n', encoding='utf-8')
            cmd.extend(['-f', 'concat', '-safe', '0', '-protocol_whitelist', 'file,pipe', '-i', str(concat_file)])
            vf_opts = ['-vf', 'fps=24,format=yuv420p']

        if music_file:
            if start_sec > 0:
                cmd.extend(['-ss', f'{start_sec:.3f}'])
            cmd.extend(['-t', f'{total_dur:.3f}', '-protocol_whitelist', 'file,pipe', '-i', str(music_file)])
            audio_opts = ['-map', '1:a:0', '-c:a', 'aac', '-b:a', '192k']
        else:
            cmd.extend(['-f', 'lavfi', '-t', f'{total_dur:.3f}', '-i', 'anullsrc=channel_layout=stereo:sample_rate=44100'])
            audio_opts = ['-map', '1:a:0', '-c:a', 'aac', '-b:a', '128k']

        cmd.extend([
            '-map', '0:v:0', *audio_opts, *vf_opts, '-map_metadata', '-1',
            '-c:v', 'libx264', '-preset', 'ultrafast', '-crf', '23', '-pix_fmt', 'yuv420p',
            '-shortest', '-movflags', '+faststart', str(temporary),
        ])
        _run_ffmpeg(cmd)
        if not temporary.is_file() or temporary.stat().st_size == 0:
            raise ValueError('Fotoğraftan video oluşturulamadı.')
        temporary.replace(target)
        return {'width': out_w, 'height': out_h, 'duration': round(total_dur, 3), 'size': target.stat().st_size}
    finally:
        temporary.unlink(missing_ok=True)
        concat_file.unlink(missing_ok=True)
        for ts in temp_slides:
            ts.unlink(missing_ok=True)
