"""Media selection and explicit approximate-size estimates."""
import contextlib
import os
from pathlib import Path
import re
import secrets
import shutil
import threading
from urllib.parse import quote
import zipfile
from .ios_media import efg_duration
AUDIO_RATES=(128,192,320)
AUDIO_FORMATS=('mp3','m4a','opus','flac','wav')
AUDIO_QUALITIES=(128,192,320,'lossless')
AUDIO_MIMETYPES={'mp3':'audio/mpeg','m4a':'audio/mp4','opus':'audio/ogg','flac':'audio/flac','wav':'audio/wav'}
CLIP_FORMATS=('mp4','gif','webp')
VIDEO_MIMETYPES={'mp4':'video/mp4','gif':'image/gif','webp':'image/webp'}
_AUDIO_LANG_RE = re.compile(r'^[A-Za-z]{2,3}(?:-[A-Za-z0-9]{1,8}){0,2}$')
_AUDIO_LANG_NAMES = {
    'tr': 'Türkçe', 'en': 'English', 'de': 'Deutsch', 'es': 'Español', 'fr': 'Français',
    'pt': 'Português', 'ar': 'العربية', 'ru': 'Русский', 'ja': '日本語', 'ko': '한국어',
    'hi': 'हिन्दी', 'it': 'Italiano', 'nl': 'Nederlands', 'pl': 'Polski', 'id': 'Bahasa Indonesia',
    'vi': 'Tiếng Việt', 'zh': '中文', 'uk': 'Українська', 'az': 'Azərbaycanca', 'sv': 'Svenska',
    'th': 'ไทย', 'el': 'Ελληνικά', 'he': 'עברית', 'ro': 'Română', 'cs': 'Čeština',
    'hu': 'Magyar', 'fa': 'فارسی', 'bn': 'বাংলা', 'ur': 'اردو', 'ms': 'Bahasa Melayu',
    'fi': 'Suomi', 'no': 'Norsk', 'da': 'Dansk', 'bg': 'Български', 'sr': 'Српски',
    'ml': 'മലയാളം', 'ta': 'தமிழ்', 'te': 'తెలుగు', 'kn': 'ಕನ್ನಡ', 'gu': 'ગુજરાતી',
    'mr': 'मराठी', 'pa': 'ਪੰਜਾਬੀ', 'as': 'অসমীয়া', 'or': 'ଓଡ଼ିଆ', 'si': 'සිංහල',
    'ne': 'नेपाली', 'my': 'မြန်မာ', 'km': 'ខ្មែរ', 'lo': 'ລາວ', 'fil': 'Filipino',
    'tl': 'Filipino', 'sw': 'Kiswahili', 'am': 'አማርኛ', 'zu': 'isiZulu', 'af': 'Afrikaans',
    'ka': 'ქართული', 'hy': 'Հայերեն', 'kk': 'Қазақша', 'uz': 'Oʻzbekcha', 'ky': 'Кыргызча',
    'mn': 'Монгол', 'sk': 'Slovenčina', 'hr': 'Hrvatski', 'sl': 'Slovenščina', 'lt': 'Lietuvių',
    'lv': 'Latviešu', 'et': 'Eesti', 'ca': 'Català', 'gl': 'Galego', 'eu': 'Euskara',
    'is': 'Íslenska', 'mk': 'Македонски', 'sq': 'Shqip', 'bs': 'Bosanski', 'be': 'Беларуская',
    'yue': '粵語', 'nb': 'Norsk', 'nn': 'Norsk', 'yi': 'ייִדיש',
    'iw': 'עברית', 'in': 'Bahasa Indonesia', 'ji': 'ייִדיש',
    'ha': 'Hausa', 'yo': 'Yorùbá', 'ig': 'Igbo', 'so': 'Soomaali', 'ps': 'پښتو',
    'ku': 'Kurdî', 'tg': 'Тоҷикӣ', 'tk': 'Türkmençe', 'ga': 'Gaeilge', 'cy': 'Cymraeg',
    'mt': 'Malti', 'lb': 'Lëtzebuergesch', 'jv': 'Basa Jawa', 'su': 'Basa Sunda',
    'ceb': 'Cebuano', 'ht': 'Kreyòl ayisyen', 'xh': 'isiXhosa', 'st': 'Sesotho',
    'rw': 'Kinyarwanda', 'ny': 'Chichewa', 'mg': 'Malagasy', 'eo': 'Esperanto', 'la': 'Latina',
}
_AUDIO_LANG_SPECIAL_LABELS = {
    'zh-hans': '中文（简体）',
    'zh-hant': '中文（繁體）',
    'zh-cn': '中文（简体）',
    'zh-hans-cn': '中文（简体）',
    'zh-sg': '中文（简体·新加坡）',
    'zh-hans-sg': '中文（简体·新加坡）',
    'zh-tw': '中文（繁體·台灣）',
    'zh-hant-tw': '中文（繁體·台灣）',
    'zh-hk': '中文（香港）',
    'zh-hant-hk': '中文（香港）',
    'zh-mo': '中文（澳門）',
    'zh-hant-mo': '中文（澳門）',
    'es-419': 'Español (Latinoamérica)',
    'sr-latn': 'Srpski (Latinica)',
    'sr-cyrl': 'Српски (Ћирилица)',
}
_AUDIO_SCRIPT_NAMES = {
    'hans': '简体',
    'hant': '繁體',
    'latn': 'Latin',
    'cyrl': 'Cyrillic',
    'arab': 'Arabic',
}
MIN_FREE_BYTES = 9 * 1024 ** 3  # Matches quota_policy.MIN_FREE_BYTES
_PHOTOS_ZIP_LOCK_GUARD = threading.Lock()
_PHOTOS_ZIP_LOCKS = {}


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
    if job.get('mode') == 'audio':
        fmt = job.get('audio_format') or 'mp3'
        return fmt if fmt in AUDIO_FORMATS else 'mp3'
    clip_fmt = job.get('clip_format') or 'mp4'
    return clip_fmt if clip_fmt in CLIP_FORMATS else 'mp4'


BRAND_FILENAME_TAG = '[linkten.app]'


def branded_stem(raw_title, *, custom_name='', include_brand=True, default_stem='video', max_len=100):
    """Sanitize a filename stem and optionally append the [linkten.app] signature."""
    custom = str(custom_name or '').strip()
    source = custom or str(raw_title or '')
    base = re.sub(r'[^\w .\[\]-]', '', source)[:max_len].strip() or default_stem
    if include_brand and not custom and 'linkten.app' not in base.lower():
        return f'{base} {BRAND_FILENAME_TAG}'
    return base


def build_content_disposition(stem, ext, *, inline=False, default_stem='video'):
    """Build an RFC 5987 Content-Disposition header alongside a safe ASCII fallback."""
    filename = f'{stem}.{ext}'
    fallback = re.sub(r'[^A-Za-z0-9 ._\[\]-]', '', stem).strip() or default_stem
    disposition = (
        f'{"inline" if inline else "attachment"}; '
        f'filename="{fallback}.{ext}"; filename*=UTF-8\'\'{quote(filename)}'
    )
    return filename, disposition


def download_details(job, inline=False):
    ext = extension(job)
    is_audio = job.get('mode') == 'audio'
    mimetype = AUDIO_MIMETYPES.get(ext, 'audio/mpeg') if is_audio else VIDEO_MIMETYPES.get(ext, 'video/mp4')
    stem = branded_stem(
        job.get('title'),
        custom_name=job.get('download_name') or '',
        include_brand=not is_audio,
        default_stem='video',
        max_len=100,
    )
    filename, disposition = build_content_disposition(stem, ext, inline=inline, default_stem='video')
    return mimetype, filename, disposition


def extract_chapters(info):
    """Normalize yt-dlp video chapters into JSON-safe dicts."""
    raw = info.get('chapters') if isinstance(info, dict) else None
    if not isinstance(raw, list):
        return []
    out = []
    for item in raw[:200]:
        if not isinstance(item, dict):
            continue
        start = item.get('start_time')
        end = item.get('end_time')
        if type(start) not in (int, float) or type(end) not in (int, float) or end <= start:
            continue
        title = str(item.get('title') or '').strip()[:120] or f'Bölüm {len(out) + 1}'
        out.append({'title': title, 'start_time': round(float(start), 3), 'end_time': round(float(end), 3)})
    return out


def _canonical_bcp47(tag):
    parts = tag.split('-')
    out = [parts[0].lower()]
    for sub in parts[1:]:
        if len(sub) == 4 and sub.isalpha():
            out.append(sub.title())
        elif len(sub) == 2 and sub.isalpha():
            out.append(sub.upper())
        else:
            out.append(sub.lower())
    return '-'.join(out)


def _format_audio_lang_label(raw_lang):
    parts = raw_lang.split('-')
    norm_full = '-'.join(p.lower() for p in parts)
    special = _AUDIO_LANG_SPECIAL_LABELS.get(norm_full)
    if special:
        return special
    base_code = parts[0].lower()
    subtags = parts[1:]
    if base_code == 'zh' and subtags:
        s0 = subtags[0].lower()
        if s0 in ('hans', 'hant'):
            script_zh = '简体' if s0 == 'hans' else '繁體'
            if len(subtags) >= 2:
                return f'中文（{script_zh}·{subtags[1].upper()}）'
            return f'中文（{script_zh}）'
    if base_code == 'sr' and subtags:
        s0 = subtags[0].lower()
        if s0 == 'latn':
            return f'Srpski (Latinica, {subtags[1].upper()})' if len(subtags) >= 2 else 'Srpski (Latinica)'
        if s0 == 'cyrl':
            return f'Српски (Ћирилица, {subtags[1].upper()})' if len(subtags) >= 2 else 'Српски (Ћирилица)'
    pretty = _AUDIO_LANG_NAMES.get(base_code)
    if not pretty:
        return raw_lang.upper()
    if not subtags:
        return pretty
    script = None
    region = None
    extras = []
    for sub in subtags:
        if script is None and len(sub) == 4 and sub.isalpha():
            script = _AUDIO_SCRIPT_NAMES.get(sub.lower(), sub.title())
        elif region is None and ((len(sub) == 2 and sub.isalpha()) or (len(sub) == 3 and sub.isdigit())):
            region = 'Latinoamérica' if sub == '419' else sub.upper()
        else:
            extras.append(sub.upper() if len(sub) <= 3 else sub)
    qualifiers = [q for q in (script, region, *extras) if q]
    return f'{pretty} ({", ".join(qualifiers)})' if qualifiers else pretty


def extract_subtitles(info):
    """Collect available manual and automatic subtitle tracks."""
    if not isinstance(info, dict):
        return []
    seen = {}
    for is_auto, bucket in ((False, info.get('subtitles')), (True, info.get('automatic_captions'))):
        if not isinstance(bucket, dict):
            continue
        for raw_key, tracks in bucket.items():
            if not isinstance(raw_key, str):
                continue
            lang = raw_key.strip()
            if not lang or lang == 'live_chat' or len(lang) > 20:
                continue
            if not _AUDIO_LANG_RE.fullmatch(lang):
                continue
            dedup_key = lang.lower()
            if dedup_key in seen:
                continue
            raw_name = ''
            if isinstance(tracks, list):
                for tr in tracks:
                    if isinstance(tr, dict) and tr.get('name'):
                        raw_name = str(tr['name']).strip()[:60]
                        break
            base_code = lang.split('-', 1)[0].lower()
            if base_code in _AUDIO_LANG_NAMES or dedup_key in _AUDIO_LANG_SPECIAL_LABELS:
                name = _format_audio_lang_label(lang)
            elif raw_name and raw_name.lower() != dedup_key:
                name = raw_name
            else:
                name = lang.upper()
            seen[dedup_key] = {'lang': lang, 'name': name, 'auto': is_auto}
            if len(seen) >= 50:
                break
        if len(seen) >= 50:
            break
    name_counts = {}
    for entry in seen.values():
        key_name = entry['name'].casefold()
        name_counts[key_name] = name_counts.get(key_name, 0) + 1
    for entry in seen.values():
        if name_counts[entry['name'].casefold()] > 1:
            entry['name'] = f"{entry['name']} ({entry['lang']})"
    return list(seen.values())


def extract_audio_tracks(info):
    """Return selectable dubbed/original audio tracks when >= 2 distinct audio languages exist."""
    if not isinstance(info, dict):
        return []
    formats = info.get('formats') or []
    if not isinstance(formats, list):
        return []
    by_lang = {}
    for fmt in formats:
        if not isinstance(fmt, dict):
            continue
        if fmt.get('acodec') in (None, 'none'):
            continue
        raw_lang = str(fmt.get('language') or '').strip()
        if not raw_lang or len(raw_lang) > 20 or not _AUDIO_LANG_RE.fullmatch(raw_lang):
            continue
        note = str(fmt.get('format_note') or '').strip()
        low_note = note.lower()
        pref = fmt.get('language_preference')
        is_orig = ('original' in low_note) or (isinstance(pref, (int, float)) and pref >= 10)
        is_def = ('default' in low_note) or is_orig
        dedup_key = raw_lang.lower()
        entry = by_lang.get(dedup_key)
        if entry is None:
            by_lang[dedup_key] = {
                'lang': raw_lang,
                'label': _format_audio_lang_label(raw_lang),
                'is_original': bool(is_orig),
                'is_default': bool(is_def),
            }
        else:
            if raw_lang == _canonical_bcp47(raw_lang) and entry['lang'] != _canonical_bcp47(entry['lang']):
                entry['lang'] = raw_lang
            if is_orig:
                entry['is_original'] = True
                entry['is_default'] = True
            elif is_def:
                entry['is_default'] = True
    if len(by_lang) < 2:
        return []
    label_counts = {}
    for entry in by_lang.values():
        key_lbl = entry['label'].casefold()
        label_counts[key_lbl] = label_counts.get(key_lbl, 0) + 1
    for entry in by_lang.values():
        if label_counts[entry['label'].casefold()] > 1:
            entry['label'] = f"{entry['label']} ({entry['lang']})"
    tracks = sorted(
        by_lang.values(),
        key=lambda t: (not t['is_original'], not t['is_default'], t['label'].casefold(), t['lang'].casefold()),
    )
    return tracks[:50]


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
    """Bounded, independently tunable profiles; optimize YouTube WARP vs direct CDN transfers."""
    key = {'YouTube': 'YOUTUBE', 'Instagram': 'INSTAGRAM', 'TikTok': 'TIKTOK', 'X': 'X', 'Facebook': 'FACEBOOK', 'Spotify': 'YOUTUBE'}.get(platform, 'DEFAULT')
    default_fragments = 8 if key == 'YOUTUBE' else 12
    def bounded(name, default, low, high):
        try:return max(low, min(high, int(os.environ.get('DOWNLOAD_' + key + '_' + name, default))))
        except ValueError:return default
    return bounded('FRAGMENTS', default_fragments, 1, 16), bounded('CHUNK_MIB', 10, 1, 10)


@contextlib.contextmanager
def _photos_zip_lock(key):
    with _PHOTOS_ZIP_LOCK_GUARD:
        entry = _PHOTOS_ZIP_LOCKS.get(key)
        if entry is None:
            entry = [threading.Lock(), 0]
            _PHOTOS_ZIP_LOCKS[key] = entry
        entry[1] += 1
        lock = entry[0]
    try:
        with lock:
            yield
    finally:
        with _PHOTOS_ZIP_LOCK_GUARD:
            entry[1] -= 1
            if entry[1] <= 0 and _PHOTOS_ZIP_LOCKS.get(key) is entry:
                _PHOTOS_ZIP_LOCKS.pop(key, None)


def prepack_photos_zip(job_dir, count, *, grant_acl=None, min_free_bytes=None):
    """Build or reuse an uncompressed store-mode ZIP archive for Shortcut photo galleries."""
    job_dir = Path(job_dir)
    if not 1 <= int(count or 0) <= 20:
        return None
    zip_path = job_dir / 'photos.zip'
    if zip_path.is_file() and zip_path.stat().st_size > 0:
        return zip_path
    lock_key = str(job_dir.resolve()) if job_dir.exists() else str(job_dir)
    with _photos_zip_lock(lock_key):
        if zip_path.is_file() and zip_path.stat().st_size > 0:
            return zip_path
        photos = [job_dir / f'photo-{idx}.jpg' for idx in range(count)]
        if not all(p.is_file() for p in photos):
            return None
        required_free = MIN_FREE_BYTES if min_free_bytes is None else int(min_free_bytes)
        try:
            photos_total = sum(p.stat().st_size for p in photos)
            if shutil.disk_usage(job_dir).free < required_free + photos_total:
                return None
        except OSError:
            return None
        tmp_zip = job_dir / f'photos.zip.{secrets.token_hex(6)}.tmp'
        try:
            with zipfile.ZipFile(tmp_zip, 'w', compression=zipfile.ZIP_STORED) as zf:
                for idx, p in enumerate(photos, start=1):
                    zf.write(p, arcname=f'LINKTEN-{idx:02d}.jpg')
            tmp_zip.chmod(0o640)
            tmp_zip.replace(zip_path)
        except Exception:
            tmp_zip.unlink(missing_ok=True)
            raise
        if grant_acl is not None:
            grant_acl(job_dir, zip_path)
        return zip_path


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


def output_options(
    directory, quality, mode, rate, platform=None, *, raw_height=False,
    clip_start=None, clip_end=None, subtitle_lang=None, subtitle_mode='none',
    sponsorblock=False, audio_format='mp3', loudnorm=False, embed_cover=False,
    extract_audio=True, mute_audio=False, audio_lang=None, clip_format='mp4',
):
    template = 'download:AKIS_PROGRESS {"format":%(info.format_id)j,"progress":{"downloaded_bytes":%(progress.downloaded_bytes|0)s,"total_bytes":%(progress.total_bytes|0)s,"total_bytes_estimate":%(progress.total_bytes_estimate|0)s,"speed":%(progress.speed|0)s}}'
    fragments, chunk = transfer_profile(platform)
    common = ['--newline', '--progress', '--progress-delta', '0.5', '--progress-template', template, '--no-colors', '--limit-rate', rate,
              '--concurrent-fragments', str(fragments), '--buffer-size', '256K',
              '--downloader-args', 'ffmpeg_i:-protocol_whitelist file,pipe',
              '--postprocessor-args', 'ffmpeg_i:-protocol_whitelist file,pipe']
    if platform in ('YouTube', 'Spotify') and mode != 'audio':
        common.extend(['--http-chunk-size', str(chunk) + 'M'])
    has_clip = clip_start is not None and clip_end is not None
    start_s = end_s = dur_s = None
    if has_clip:
        s_val = float(clip_start)
        e_val = float(clip_end)
        start_s = f'{s_val:.3f}'.rstrip('0').rstrip('.') or '0'
        end_s = f'{e_val:.3f}'.rstrip('0').rstrip('.') or '0'
        dur_s = f'{max(0.1, e_val - s_val):.3f}'.rstrip('0').rstrip('.') or '0.1'
        # Video clips are trimmed locally post-download via guarded FFmpeg instead of
        # --download-sections (which would invoke native FFmpeg directly on remote URLs).
    if sponsorblock and platform == 'YouTube':
        common.extend(['--sponsorblock-remove', 'sponsor,selfpromo'])
    safe_audio_lang = audio_lang if (isinstance(audio_lang, str) and len(audio_lang) <= 20 and _AUDIO_LANG_RE.fullmatch(audio_lang)) else None
    if mode == 'audio':
        audio_sel = (
            f'ba[language={safe_audio_lang}][ext=m4a]/ba[language={safe_audio_lang}]/ba[ext=m4a]/ba/b'
            if safe_audio_lang else 'ba[ext=m4a]/ba/b'
        )
        if not extract_audio:
            return common + ['-f', audio_sel, '-o', str(directory / 'raw.%(ext)s')]
        fmt_name = audio_format if audio_format in AUDIO_FORMATS else 'mp3'
        q_arg = '0' if (quality == 'lossless' or fmt_name in ('flac', 'wav')) else (str(quality) + 'K')
        extra = []
        ffmpeg_flags = ['-threads', '1']
        if fmt_name == 'mp3':
            ffmpeg_flags.extend(['-compression_level', '7'])
        elif fmt_name == 'wav':
            ffmpeg_flags.extend(['-c:a', 'pcm_s16le'])
        if has_clip and loudnorm:
            ffmpeg_flags.extend(['-af', f'atrim=start={start_s}:end={end_s},asetpts=PTS-STARTPTS,loudnorm=I=-14:TP=-1.5:LRA=11'])
        else:
            if has_clip:
                ffmpeg_flags.extend(['-ss', start_s, '-t', dur_s])
            if loudnorm:
                ffmpeg_flags.extend(['-af', 'loudnorm=I=-14:TP=-1.5:LRA=11'])
        ffmpeg_flags.extend(['-metadata', 'comment=linkten.app'])
        extra.extend(['--postprocessor-args', 'ExtractAudio+ffmpeg:' + ' '.join(ffmpeg_flags)])
        if embed_cover:
            extra.append('--add-metadata')
            if fmt_name not in ('opus', 'wav'):
                extra.append('--embed-thumbnail')
                extra.extend(['--postprocessor-args', 'ThumbnailsConvertor+ffmpeg_i:-protocol_whitelist file,pipe -max_pixels 36000000'])
                extra.extend(['--postprocessor-args', "ThumbnailsConvertor+ffmpeg_o:-vf crop='min(iw,ih)':'min(iw,ih)'"])
                extra.extend(['--postprocessor-args', 'EmbedThumbnail+ffmpeg:-metadata comment=linkten.app'])
        if subtitle_mode in ('srt', 'vtt') and subtitle_lang:
            extra.extend([
                '--write-subs', '--write-auto-subs', '--sub-langs', subtitle_lang,
                '--sub-format', f'{subtitle_mode}/best', '--convert-subs', subtitle_mode,
            ])
        return common + ['-f', audio_sel, '-x', '--audio-format', fmt_name, '--audio-quality', q_arg,
                         *extra, '-o', str(directory / 'video.%(ext)s')]
    strip_audio = bool(mute_audio or clip_format in ('gif', 'webp'))
    if platform == 'TikTok':
        fmt = tiktok_video_format(quality, raw_height=raw_height)
    elif strip_audio:
        if quality == 'best':
            fmt = 'bv*[ext=mp4]/bv*/b[ext=mp4]/b'
        else:
            bounds = _bound_filters(quality, raw_height=raw_height)
            parts = [f'bv*{c}[ext=mp4]' for c in bounds]
            parts += [f'bv*{c}' for c in bounds]
            parts += [f'b{c}[ext=mp4]' for c in bounds]
            parts += [f'b{c}' for c in bounds]
            parts.append('b')
            fmt = '/'.join(parts)
    elif quality == 'best':
        fmt = (
            f'bv*+ba[language={safe_audio_lang}][ext=m4a]/bv*+ba[language={safe_audio_lang}]/bv*+ba/b'
            if safe_audio_lang else 'bv*+ba/b'
        )
    else:
        bounds = _bound_filters(quality, raw_height=raw_height)
        parts = []
        if safe_audio_lang:
            parts += [f'bv*{c}[ext=mp4]+ba[language={safe_audio_lang}][ext=m4a]' for c in bounds]
            parts += [f'bv*{c}+ba[language={safe_audio_lang}]' for c in bounds]
        parts += [f'bv*{c}[ext=mp4]+ba[ext=m4a]' for c in bounds]
        parts += [f'b{c}[ext=mp4]' for c in bounds]
        parts += [f'bv*{c}+ba' for c in bounds]
        parts += [f'b{c}' for c in bounds]
        parts.append('b')
        fmt = '/'.join(parts)
    sub_args = []
    if subtitle_mode in ('srt', 'vtt') and subtitle_lang:
        sub_args.extend([
            '--write-subs', '--write-auto-subs', '--sub-langs', subtitle_lang,
            '--sub-format', f'{subtitle_mode}/best', '--convert-subs', subtitle_mode,
        ])
    elif subtitle_mode == 'embed' and subtitle_lang and clip_format == 'mp4':
        sub_args.extend([
            '--write-subs', '--write-auto-subs', '--sub-langs', subtitle_lang, '--embed-subs',
        ])
    return common + ['-f', fmt, '--merge-output-format', 'mp4', '--remux-video', 'mp4', *sub_args,
                     '--postprocessor-args', 'Merger+ffmpeg:-threads 2 -movflags +faststart -map_metadata -1',
                     '--postprocessor-args', 'VideoRemuxer+ffmpeg:-threads 2 -movflags +faststart -map_metadata -1',
                     '-o', str(directory / 'video.%(ext)s')]

