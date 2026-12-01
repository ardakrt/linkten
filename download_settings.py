"""Validate custom download names and media processing options safely."""
import math
import re

AUDIO_FORMATS = ('mp3', 'm4a', 'opus', 'flac')
SUBTITLE_MODES = ('none', 'srt', 'vtt', 'embed')
SUBTITLE_LANG_RE = re.compile(r'^[A-Za-z]{2,3}(?:-[A-Za-z0-9]{1,8})?$')


def _parse_bool_flag(payload, key, label):
    if key not in payload or payload[key] is None:
        return False
    val = payload[key]
    if type(val) is not bool:
        raise ValueError(f'{label} seçeneği geçersiz.')
    return val


def settings(payload, duration=None, *, mode=None, platform=None):
    """Validate and normalize download customization options from an API payload."""
    name = payload.get('download_name', '')
    if not isinstance(name, str) or len(name) > 100:
        raise ValueError('Dosya adı en fazla 100 karakter olabilir.')
    name = name.strip().rstrip('.')
    if re.search(r'[<>:"/\\|?*\x00-\x1f\x7f]', name) or re.fullmatch(r'(?i:CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?', name):
        raise ValueError('Dosya adında özel işaret veya ayrılmış sistem adı kullanma.')

    raw_mode = mode if mode is not None else payload.get('mode', 'video')

    raw_sub_mode = payload.get('subtitle_mode')
    if raw_sub_mode is None:
        subtitle_mode = 'none'
    elif isinstance(raw_sub_mode, str) and raw_sub_mode in SUBTITLE_MODES:
        subtitle_mode = raw_sub_mode
    else:
        raise ValueError('Geçerli bir altyazı modu seç.')

    raw_sub_lang = payload.get('subtitle_lang')
    if raw_sub_lang is None or (raw_sub_lang == '' and subtitle_mode == 'none'):
        subtitle_lang = None
    elif isinstance(raw_sub_lang, str) and len(raw_sub_lang.strip()) <= 16 and SUBTITLE_LANG_RE.fullmatch(raw_sub_lang.strip()):
        subtitle_lang = raw_sub_lang.strip()
    else:
        raise ValueError('Geçerli bir altyazı dili seç.')
    if subtitle_mode != 'none' and not subtitle_lang:
        raise ValueError('Altyazı indirmek için dil seçmelisin.')
    if raw_mode == 'audio' and subtitle_mode == 'embed':
        raise ValueError('Ses modunda videoya gömülü altyazı kullanılamaz.')

    sponsorblock = _parse_bool_flag(payload, 'sponsorblock', 'SponsorBlock')
    if sponsorblock and platform and platform != 'YouTube':
        raise ValueError('SponsorBlock yalnızca YouTube videoları için kullanılabilir.')

    if 'audio_format' in payload and payload.get('audio_format') is not None:
        raw_fmt = payload.get('audio_format')
        if not isinstance(raw_fmt, str) or raw_fmt not in AUDIO_FORMATS:
            raise ValueError('Desteklenmeyen ses biçimi. MP3, M4A, Opus veya FLAC seç.')
        audio_format = raw_fmt
    else:
        audio_format = 'mp3'

    loudnorm = _parse_bool_flag(payload, 'loudnorm', 'Ses seviyesi eşitleme')
    embed_cover = _parse_bool_flag(payload, 'embed_cover', 'Kapak görseli')

    result = dict(
        download_name=name,
        subtitle_mode=subtitle_mode,
        subtitle_lang=subtitle_lang,
        sponsorblock=sponsorblock,
        audio_format=audio_format,
        loudnorm=loudnorm,
        embed_cover=embed_cover,
    )
    if payload.get('watermark') is True:
        result['watermark'] = True

    raw_start = payload.get('clip_start')
    raw_end = payload.get('clip_end')
    if raw_start is not None or raw_end is not None:
        if raw_start is None or raw_end is None:
            raise ValueError('Kırpma için başlangıç ve bitiş saniyelerini birlikte belirt.')
        if type(raw_start) not in (int, float) or type(raw_end) not in (int, float):
            raise ValueError('Kırpma saniyeleri sayısal olmalı.')
        start = float(raw_start)
        end = float(raw_end)
        if not (math.isfinite(start) and math.isfinite(end)) or start < 0 or end <= start:
            raise ValueError('Bitiş saniyesi başlangıçtan büyük ve sıfırdan büyük/eşit olmalı.')
        if end - start < 1.0:
            raise ValueError('Kırpılacak bölüm en az 1 saniye olmalı.')
        if duration is not None and type(duration) in (int, float) and float(duration) > 0 and end > float(duration):
            raise ValueError('Kırpma bitiş süresi video süresini aşamaz.')
        result['clip_start'] = round(start, 3)
        result['clip_end'] = round(end, 3)

    return result
