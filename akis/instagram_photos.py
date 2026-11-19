"""Opt-in Instagram still-image posts; video jobs keep the existing pipeline."""
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess

MAX_PHOTOS = 20
MAX_PHOTO_BYTES = 20 * 1024 * 1024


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


def _verify_photo(tools, target, index, run=None):
    result = subprocess.run([str(Path(tools)/'ffprobe'), '-v', 'error', '-show_entries',
        'stream=codec_name,width,height', '-of', 'json', str(target)],
        capture_output=True, text=True, check=True, timeout=15)
    streams = json.loads(result.stdout).get('streams', [])
    if len(streams) != 1 or not all(
            0 < streams[0].get(k, 0) <= 30000 for k in ('width', 'height')):
        raise ValueError('İndirilen fotoğraf doğrulanamadı.')
    codec=streams[0].get('codec_name')
    if codec!='mjpeg':
        # Extensionless CDN URLs can contain PNG/WebP/AVIF bytes even when
        # yt-dlp names them .jpg and consequently skips thumbnail conversion.
        # Trust the probed content, and use the cancellable job runner.
        if run is None or codec not in ('png','webp','av1'):
            raise ValueError('İndirilen fotoğraf doğrulanamadı.')
        normalized=target.with_name(target.stem+'-normalized.jpg')
        try:
            run([str(Path(tools)/'ffmpeg'),'-nostdin','-y','-v','error','-i',str(target),
                 '-map','0:v:0','-frames:v','1','-c:v','mjpeg','-q:v','2',
                 '-pix_fmt','yuvj444p',str(normalized)])
            if not normalized.is_file() or not 0<normalized.stat().st_size<=MAX_PHOTO_BYTES:
                raise ValueError('Fotoğraf indirilemedi veya 20 MB sınırını aşıyor.')
            result=_verify_photo(tools,normalized,index)
            if (result['width'],result['height'])!=(streams[0]['width'],streams[0]['height']):
                raise ValueError('İndirilen fotoğraf doğrulanamadı.')
            normalized.replace(target)
            return result
        finally:
            normalized.unlink(missing_ok=True)
    return dict(index=index,kind='image',width=streams[0]['width'],height=streams[0]['height'],size=target.stat().st_size)


def prepare_images(entries, directory, command, tools, run):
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
                   '--convert-thumbnails', 'jpg', '--load-info-json', str(metadata),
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

    if len(entries) <= 1:
        return [_verify_photo(tools, download_one(index, entry), index, run) for index, entry in enumerate(entries)]
    with ThreadPoolExecutor(max_workers=min(4, len(entries))) as pool:
        futures = [pool.submit(_verify_photo, tools, download_one(index, entry), index, run)
                   for index, entry in enumerate(entries)]
        return [future.result() for future in futures]
