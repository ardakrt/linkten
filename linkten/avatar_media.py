"""Safe server-side avatar validation, square cropping, metadata stripping, and storage."""
from io import BytesIO
import os
from pathlib import Path
import re
import secrets
import shutil
import subprocess
import tempfile
import threading

from .process_runner import sanitized_child_env

AVATAR_MAX_BYTES = 5 * 1024 * 1024
AVATAR_OUTPUT_MAX_BYTES = 512 * 1024
AVATAR_SIZE = 256
COVER_WIDTH = 1200
COVER_HEIGHT = 400
COVER_OUTPUT_MAX_BYTES = 1024 * 1024
AVATAR_MAX_DIMENSION = 6000
AVATAR_MAX_PIXELS = 16_000_000
_MEMBER_ID_RE = re.compile(r'^[a-f0-9]{32}$')
_AVATAR_FFMPEG_SEM = threading.Semaphore(2)
_FORMAT_TO_DEMUXER = {
    'jpg': 'mjpeg',
    'png': 'png_pipe',
    'webp': 'webp_pipe',
    'gif': 'gif',
}


def avatar_path(data_dir, member_id):
    """Return the validated storage path for a member's WebP avatar."""
    if not isinstance(member_id, str) or not _MEMBER_ID_RE.fullmatch(member_id):
        raise ValueError('Geçersiz hesap kimliği.')
    return Path(data_dir) / 'avatars' / (member_id + '.webp')


def avatar_exists(data_dir, member_id):
    """Return True when a stored avatar file exists for member_id."""
    try:
        return avatar_path(data_dir, member_id).is_file()
    except ValueError:
        return False


def cover_path(data_dir, member_id):
    """Return the validated storage path for a member's WebP profile cover."""
    if not isinstance(member_id, str) or not _MEMBER_ID_RE.fullmatch(member_id):
        raise ValueError('Geçersiz hesap kimliği.')
    return Path(data_dir) / 'covers' / (member_id + '.webp')


def cover_exists(data_dir, member_id):
    """Return True when a stored cover file exists for member_id."""
    try:
        return cover_path(data_dir, member_id).is_file()
    except ValueError:
        return False


def _detect_format(raw):
    if len(raw) < 12:
        return None
    if raw[:3] == b'\xff\xd8\xff':
        return 'jpg'
    if raw[:8] == b'\x89PNG\r\n\x1a\n':
        return 'png'
    if raw[:4] == b'RIFF' and raw[8:12] == b'WEBP':
        return 'webp'
    if raw[:6] in (b'GIF87a', b'GIF89a'):
        return 'gif'
    return None


def _encode_with_pillow(raw, target_size=(AVATAR_SIZE, AVATAR_SIZE), quality=84):
    from PIL import Image, ImageOps

    Image.MAX_IMAGE_PIXELS = AVATAR_MAX_PIXELS
    try:
        with Image.open(BytesIO(raw), formats=['JPEG', 'PNG', 'WEBP', 'GIF']) as img:
            w, h = img.width, img.height
            if (
                not isinstance(w, int) or isinstance(w, bool)
                or not isinstance(h, int) or isinstance(h, bool)
                or w <= 0 or h <= 0
                or w > AVATAR_MAX_DIMENSION
                or h > AVATAR_MAX_DIMENSION
                or w * h > AVATAR_MAX_PIXELS
            ):
                raise ValueError('Görsel boyutları çok büyük. Daha küçük bir görsel seç.')
            img.load()
            img = ImageOps.exif_transpose(img)
            if img.mode not in ('RGB', 'RGBA'):
                has_alpha = 'A' in img.getbands() or (img.mode == 'P' and 'transparency' in img.info)
                img = img.convert('RGBA' if has_alpha else 'RGB')
            fitted = ImageOps.fit(img, target_size, method=Image.Resampling.LANCZOS)
            out = BytesIO()
            fitted.save(out, format='WEBP', quality=quality, method=4)
            return out.getvalue()
    except ValueError:
        raise
    except Exception as exc:
        raise ValueError('Görsel okunamadı. Farklı bir JPG, PNG veya WebP dosyası seç.') from exc


def _resolve_tool(name, ffmpeg_dir=''):
    candidates = []
    exe = f'{name}.exe' if os.name == 'nt' else name
    if ffmpeg_dir:
        base = Path(ffmpeg_dir)
        candidates.append(base / exe)
        if base.is_file():
            if base.name.lower() == exe.lower():
                candidates.append(base)
            else:
                candidates.append(base.with_name(exe))
    found = shutil.which(name)
    if found:
        candidates.append(Path(found))
    for path in candidates:
        if path.is_file() and os.access(path, os.X_OK):
            return str(path)
    return None


def _resolve_ffmpeg(ffmpeg_dir=''):
    return _resolve_tool('ffmpeg', ffmpeg_dir=ffmpeg_dir)


def _check_dimensions_with_ffprobe(src, ffmpeg_dir='', ext=''):
    ffprobe = _resolve_tool('ffprobe', ffmpeg_dir=ffmpeg_dir)
    if not ffprobe:
        raise ValueError('Görsel boyutları doğrulanamadı.')
    demuxer = _FORMAT_TO_DEMUXER.get((ext or '').lower())
    cmd = [
        ffprobe, '-v', 'error', '-protocol_whitelist', 'file,pipe',
        '-max_pixels', str(AVATAR_MAX_PIXELS),
        '-max_streams', '1',
        '-probesize', '1M',
        '-analyzeduration', '1000000',
    ]
    if demuxer:
        cmd.extend(['-f', demuxer])
    cmd.extend(['-select_streams', 'v:0', '-show_entries', 'stream=width,height', '-of', 'csv=p=0:s=x', str(src)])
    try:
        res = subprocess.run(cmd, capture_output=True, text=True, timeout=5, check=False, env=sanitized_child_env())
    except subprocess.TimeoutExpired as exc:
        raise ValueError('Görsel işleme zaman aşımına uğradı. Daha küçük bir görsel dene.') from exc
    except OSError as exc:
        raise ValueError('Görsel boyutları doğrulanamadı.') from exc
    if res.returncode != 0:
        raise ValueError('Görsel boyutları doğrulanamadı.')
    for line in (res.stdout or '').splitlines():
        line = line.strip()
        if 'x' not in line:
            continue
        w_str, _, h_str = line.partition('x')
        try:
            w, h = int(w_str.strip()), int(h_str.strip())
        except ValueError:
            continue
        if w <= 0 or h <= 0 or w > AVATAR_MAX_DIMENSION or h > AVATAR_MAX_DIMENSION or w * h > AVATAR_MAX_PIXELS:
            raise ValueError('Görsel boyutları çok büyük. Daha küçük bir görsel seç.')
        return (w, h)
    raise ValueError('Görsel boyutları doğrulanamadı.')


def _encode_with_ffmpeg(raw, ext, ffmpeg_dir='', target_size=(AVATAR_SIZE, AVATAR_SIZE), quality=84):
    ffmpeg = _resolve_ffmpeg(ffmpeg_dir)
    if not ffmpeg:
        raise RuntimeError('Görsel işleyici hazır değil.')
    demuxer = _FORMAT_TO_DEMUXER.get((ext or '').lower())
    if not demuxer:
        raise ValueError('Yalnızca JPG, PNG, WebP veya GIF görselleri yüklenebilir.')
    tw, th = target_size
    vf = (
        f'crop=min(iw\\,ih):min(iw\\,ih),scale={tw}:{th}:flags=lanczos'
        if tw == th else
        f'scale={tw}:{th}:force_original_aspect_ratio=increase:flags=lanczos,crop={tw}:{th}'
    )
    with tempfile.TemporaryDirectory(prefix='akis-avatar-') as tmp:
        src = Path(tmp) / ('input.' + ext)
        dst = Path(tmp) / 'image.webp'
        src.write_bytes(raw)
        cmd = [
            ffmpeg, '-nostdin', '-hide_banner', '-loglevel', 'error', '-y',
            '-protocol_whitelist', 'file,pipe',
            '-max_pixels', str(AVATAR_MAX_PIXELS),
            '-max_streams', '1',
            '-probesize', '1M',
            '-analyzeduration', '1000000',
            '-f', demuxer,
            '-i', str(src),
            '-threads', '1',
            '-vf', vf,
            '-frames:v', '1',
            '-map_metadata', '-1',
            '-c:v', 'libwebp',
            '-quality', str(quality),
            str(dst),
        ]
        try:
            with _AVATAR_FFMPEG_SEM:
                _check_dimensions_with_ffprobe(src, ffmpeg_dir=ffmpeg_dir, ext=ext)
                res = subprocess.run(cmd, capture_output=True, timeout=12, check=False, env=sanitized_child_env())
        except subprocess.TimeoutExpired as exc:
            raise ValueError('Görsel işleme zaman aşımına uğradı. Daha küçük bir görsel dene.') from exc
        if res.returncode != 0 or not dst.is_file():
            raise ValueError('Görsel işlenemedi. Geçerli bir JPG, PNG veya WebP dosyası seç.')
        return dst.read_bytes()


def _process_image(raw, *, target_size, max_output_bytes, size_err, ffmpeg_dir='', quality=84):
    if not isinstance(raw, (bytes, bytearray)) or not raw:
        raise ValueError('Bir görsel dosyası seç.')
    raw = bytes(raw)
    if len(raw) > AVATAR_MAX_BYTES:
        raise ValueError(size_err)
    ext = _detect_format(raw)
    if not ext:
        raise ValueError('Yalnızca JPG, PNG, WebP veya GIF görselleri yüklenebilir.')

    try:
        out = _encode_with_pillow(raw, target_size=target_size, quality=quality)
    except ImportError:
        out = _encode_with_ffmpeg(raw, ext, ffmpeg_dir=ffmpeg_dir, target_size=target_size, quality=quality)

    if len(out) < 16 or len(out) > max_output_bytes or out[:4] != b'RIFF' or out[8:12] != b'WEBP':
        raise ValueError('Görsel işlenemedi. Farklı bir görsel dene.')
    return out


def process_avatar(raw, ffmpeg_dir=''):
    """Validate, center-crop to 256x256, strip metadata, and re-encode an avatar as WebP."""
    return _process_image(
        raw,
        target_size=(AVATAR_SIZE, AVATAR_SIZE),
        max_output_bytes=AVATAR_OUTPUT_MAX_BYTES,
        size_err='Profil fotoğrafı en fazla 5 MB olabilir.',
        ffmpeg_dir=ffmpeg_dir,
        quality=84,
    )


def process_cover(raw, ffmpeg_dir=''):
    """Validate, center-crop to 1200x400 (3:1), strip metadata, and re-encode a profile cover as WebP."""
    return _process_image(
        raw,
        target_size=(COVER_WIDTH, COVER_HEIGHT),
        max_output_bytes=COVER_OUTPUT_MAX_BYTES,
        size_err='Kapak görseli en fazla 5 MB olabilir.',
        ffmpeg_dir=ffmpeg_dir,
        quality=82,
    )


def _atomic_write(dst, payload):
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.with_name(f'.{dst.name}.{os.getpid()}.{secrets.token_hex(4)}.tmp')
    try:
        tmp.write_bytes(payload)
        if os.name != 'nt':
            os.chmod(tmp, 0o640)
        os.replace(tmp, dst)
    finally:
        if tmp.exists():
            tmp.unlink(missing_ok=True)
    return dst


def save_avatar(data_dir, member_id, raw, ffmpeg_dir=''):
    """Sanitize and atomically store a member's avatar on disk."""
    webp = process_avatar(raw, ffmpeg_dir=ffmpeg_dir)
    return _atomic_write(avatar_path(data_dir, member_id), webp)


def save_cover(data_dir, member_id, raw, ffmpeg_dir=''):
    """Sanitize and atomically store a member's profile cover on disk."""
    webp = process_cover(raw, ffmpeg_dir=ffmpeg_dir)
    return _atomic_write(cover_path(data_dir, member_id), webp)


def delete_avatar(data_dir, member_id):
    """Remove a member's stored avatar file if present."""
    try:
        path = avatar_path(data_dir, member_id)
    except ValueError:
        return
    path.unlink(missing_ok=True)


def delete_cover(data_dir, member_id):
    """Remove a member's stored profile cover file if present."""
    try:
        path = cover_path(data_dir, member_id)
    except ValueError:
        return
    path.unlink(missing_ok=True)
