"""Shortcut presentation and recovery data, without URLs or credentials."""
import re

from .ios_media import efg_duration
from .media import AUDIO_FORMATS, branded_stem

AUDIO_CHOICE_LABEL = 'Sadece Ses (MP3)'
WATERMARK_CHOICE_LABEL = 'En yüksek kalite - filigranlı'
PHOTO_CHOICE_LABEL = 'Fotoğraf'
PHOTO_VIDEO_MUSIC_LABEL = 'Video · Müzikli MP4'
PHOTO_VIDEO_LABEL = 'Video · MP4'

INSTANT_MENU_CHOICES = {
    'Instagram': ['En yüksek kalite', WATERMARK_CHOICE_LABEL, '1080p', '720p', '540p'],
    'TikTok': ['En yüksek kalite', WATERMARK_CHOICE_LABEL, '1080p', '720p', '540p'],
    'YouTube': ['En yüksek kalite', WATERMARK_CHOICE_LABEL, '2160p', '1440p', '1080p', '720p', '480p', '360p'],
    'X': ['En yüksek kalite', WATERMARK_CHOICE_LABEL, '1080p', '720p', '480p', '360p'],
    'Facebook': ['En yüksek kalite', WATERMARK_CHOICE_LABEL, '1080p', '720p', '480p', '360p'],
}


def shortcut_menu_prompt(job):
    """Build a concise Shortcut list prompt including the video/post title when available."""
    raw = str(job.get('title') or '').strip()
    title = re.sub(r'\s+', ' ', raw)
    suffix = 'Ne kaydedilsin?' if job.get('photo_post') else 'Kalite seç'
    if not title or title in ('Video', 'Fotoğraflar'):
        return suffix
    if len(title) > 54:
        title = title[:53].rstrip() + '…'
    return f'{title} · {suffix}'


def is_watermarked_choice(value):
    if value == 'best_watermarked':
        return True
    if not isinstance(value, str):
        return False
    return bool(re.match(r'^en\s+y[üu]ksek\s+kalite\s*[-·]\s*filigranl[ıi](?:\s*·.*)?$', value.strip(), re.I))


def instant_menu_choices(platform, client_version=13):
    choices = list(INSTANT_MENU_CHOICES.get(platform, INSTANT_MENU_CHOICES['YouTube']))
    if int(client_version or 0) >= 14:
        choices.append(AUDIO_CHOICE_LABEL)
    return choices


def clean_download_filename(job, ext):
    custom = str(job.get('download_name') or '').strip()
    raw = str(job.get('title') or '').strip()
    if not custom and not raw:
        return f"LINKTEN-{str(job.get('id', 'dosya'))[:8]}.{ext}"
    fallback = 'LINKTEN-' + str(job.get('id', 'dosya'))[:8]
    stem = branded_stem(
        raw,
        custom_name=custom,
        include_brand=(str(ext or '').lower() not in AUDIO_FORMATS),
        default_stem=fallback,
        max_len=80,
    )
    return f'{stem}.{ext}'


def parse_short_edge_choice(value):
    if is_watermarked_choice(value):
        return 'best_watermarked'
    if value == AUDIO_CHOICE_LABEL or value == 'audio':
        return 'audio'
    if value in (None, 'best', 'En yüksek kalite'):
        return 'best'
    if isinstance(value, str):
        matched = re.match(r'^(\d{3,4})p(?:\s*·.*)?$', value.strip())
        if matched:
            return int(matched.group(1))
    raise ValueError('Listeden bir kalite seç.')


def best_source_size(info):
    selected = info.get('requested_formats') or [info]
    seconds = info.get('duration') or efg_duration(info) or 0
    sizes = [
        f.get('filesize') or f.get('filesize_approx')
        or (((f.get('tbr') or f.get('abr') or 0) * 1000 * seconds / 8) if seconds else None)
        for f in selected
    ]
    return round(sum(sizes)) if sizes and all(type(n) in (int, float) and n > 0 for n in sizes) else None


def size_text(size):
    if not size:
        return 'boyut bilinmiyor'
    if size < 1024 * 1024:
        return '≈ ' + str(max(1, round(size / 1024))) + ' KB'
    return '≈ ' + str(round(size / 1024 / 1024, 1)).replace('.', ',') + ' MB'


def quality_options(job, limit):
    labels = job.get('quality_labels') or {str(h) + 'p': h for h in job.get('qualities', []) if type(h) is int}
    values = [('En yüksek kalite', 'best')] + [
        (k, labels[k]) for k in sorted(labels, key=lambda k: int(k[:-1]), reverse=True)
    ]
    instant = set(job.get('instant_qualities') or ())
    result = []
    for label, value in values:
        size = job.get('best_source_bytes') if value == 'best' else job.get('estimates', {}).get('video', {}).get(str(value))
        oversized = bool(size and size > limit)
        fast_tag = ' · Anında' if (value in instant and not oversized) else ''
        display = label + ' · ' + size_text(size) + fast_tag + (' · sınırı aşabilir' if oversized else '')
        menu_display = label + fast_tag + (' · sınırı aşabilir' if oversized else '')
        result.append(dict(
            label=label, value=value, display=display, menu_display=menu_display,
            estimated_bytes=size, over_limit=oversized,
        ))
    return result


def shortcut_menu_options(job, limit):
    """Build clean Shortcut menu options without MB clutter, including watermarked best quality."""
    if job.get('photo_post'):
        count = int(job.get('mixed_photo_count') or 1)
        photo_label = PHOTO_CHOICE_LABEL if count <= 1 else f'Fotoğraf ({count} görsel)'
        video_label = PHOTO_VIDEO_MUSIC_LABEL if job.get('photo_music') else PHOTO_VIDEO_LABEL
        v14 = int(job.get('_client_version') or 0) >= 14
        opts = [
            dict(
                label=photo_label, value='photos', kind='photos',
                display=photo_label, full_display=photo_label,
                estimated_bytes=None, over_limit=False,
            ),
            dict(
                label=video_label, value='best', kind='video', watermark=False,
                display=video_label, full_display=video_label,
                estimated_bytes=None, over_limit=False,
            ),
        ]
        if v14 and job.get('photo_music'):
            opts.append(dict(
                label=AUDIO_CHOICE_LABEL, value=320, kind='audio',
                display=AUDIO_CHOICE_LABEL, full_display=AUDIO_CHOICE_LABEL,
                estimated_bytes=None, over_limit=False,
            ))
        return opts
    entries = job.get('video_entries') or []
    v14 = int(job.get('_client_version') or 0) >= 14
    options = []
    if len(entries) > 1:
        for entry in entries:
            idx = entry.get('index', 1)
            prefix = f"{idx}. Video · "
            for opt in quality_options(entry, limit):
                options.append(dict(
                    label=prefix + opt['label'],
                    value=opt['value'],
                    watermark=False,
                    video_index=idx,
                    display=prefix + opt['menu_display'],
                    full_display=prefix + opt['display'],
                    estimated_bytes=opt['estimated_bytes'],
                    over_limit=opt['over_limit'],
                ))
                if opt['value'] == 'best':
                    wm_disp = prefix + WATERMARK_CHOICE_LABEL + (' · sınırı aşabilir' if opt['over_limit'] else '')
                    options.append(dict(
                        label=prefix + WATERMARK_CHOICE_LABEL,
                        value='best',
                        watermark=True,
                        video_index=idx,
                        display=wm_disp,
                        full_display=wm_disp,
                        estimated_bytes=opt['estimated_bytes'],
                        over_limit=opt['over_limit'],
                    ))
            if v14 and entry.get('audio_available', True):
                aud_label = prefix + AUDIO_CHOICE_LABEL
                options.append(dict(
                    label=aud_label,
                    value=320,
                    kind='audio',
                    video_index=idx,
                    display=aud_label,
                    full_display=aud_label,
                    estimated_bytes=None,
                    over_limit=False,
                ))
    else:
        for opt in quality_options(job, limit):
            options.append({
                **opt,
                'watermark': False,
                'display': opt['menu_display'],
                'full_display': opt['display'],
            })
            if opt['value'] == 'best':
                wm_disp = WATERMARK_CHOICE_LABEL + (' · sınırı aşabilir' if opt['over_limit'] else '')
                options.append(dict(
                    label=WATERMARK_CHOICE_LABEL,
                    value='best',
                    watermark=True,
                    display=wm_disp,
                    full_display=wm_disp,
                    estimated_bytes=opt['estimated_bytes'],
                    over_limit=opt['over_limit'],
                ))
        if v14 and job.get('audio_available', True):
            options.append(dict(
                label=AUDIO_CHOICE_LABEL,
                value=320,
                kind='audio',
                display=AUDIO_CHOICE_LABEL,
                full_display=AUDIO_CHOICE_LABEL,
                estimated_bytes=job.get('estimates', {}).get('audio', {}).get('320'),
                over_limit=False,
            ))
    mixed_count = int(job.get('mixed_photo_count') or 0)
    if mixed_count > 0:
        photo_label = f'Tüm fotoğrafları kaydet ({mixed_count} fotoğraf)'
        options.append(dict(
            label=photo_label,
            value='photos',
            kind='photos',
            display=photo_label,
            full_display=photo_label,
            estimated_bytes=None,
            over_limit=False,
        ))
    return options


def resolve_quality(job, value, limit):
    if value in (None, 'best', 'En yüksek kalite'):
        return 'best'
    for option in quality_options(job, limit):
        if value in (option['label'], option['display'], option.get('menu_display')):
            return option['value']
    # Old jobs retain their original raw height choices.
    raise ValueError('Listeden bir kalite seç.')


def resolve_shortcut_choice(job, value, limit):
    """Resolve a Shortcut menu choice into video quality (+ optional watermark/video_index), MP3 audio, or mixed photos."""
    if job.get('photo_post'):
        if isinstance(value, str) and (value.startswith('Fotoğraf') or value.startswith('Tüm fotoğrafları kaydet') or value == 'photos'):
            return dict(kind='photos', option=dict(value='photos', over_limit=False))
        if value in (AUDIO_CHOICE_LABEL, 'audio'):
            if not job.get('audio_available', False):
                raise ValueError('Bu gönderide indirilebilen bir ses kanalı bulunamadı.')
            return dict(kind='audio', video_index=None, quality=320, watermark=False, entry=job, option=dict(value=320, over_limit=False))
        if value in (PHOTO_VIDEO_MUSIC_LABEL, PHOTO_VIDEO_LABEL, 'Video', 'En yüksek kalite', 'best', None) or (isinstance(value, str) and value.startswith('Video')):
            return dict(kind='video', video_index=None, quality='best', watermark=False, entry=job, option=dict(value='best', over_limit=False))
        if is_watermarked_choice(value):
            return dict(kind='video', video_index=None, quality='best', watermark=True, entry=job, option=dict(value='best', over_limit=False))
        raise ValueError('Listeden bir seçenek seç.')
    mixed_count = int(job.get('mixed_photo_count') or 0)
    if mixed_count > 0 and isinstance(value, str) and value.startswith('Tüm fotoğrafları kaydet'):
        return dict(kind='photos', option=dict(value='photos', over_limit=False))
    if value in (AUDIO_CHOICE_LABEL, 'audio'):
        if not job.get('audio_available', True):
            raise ValueError('Bu videoda indirilebilen bir ses kanalı bulunamadı.')
        return dict(kind='audio', video_index=None, quality=320, watermark=False, entry=job, option=dict(value=320, over_limit=False))
    if is_watermarked_choice(value):
        opts = quality_options(job, limit)
        return dict(kind='video', video_index=None, quality='best', watermark=True, entry=job, option=opts[0])
    entries = job.get('video_entries') or []
    if len(entries) > 1 and isinstance(value, str):
        matched = re.match(r'^(\d+)\. Video · (.+)$', value)
        if matched:
            idx = int(matched.group(1))
            rest = matched.group(2)
            if 1 <= idx <= len(entries):
                entry = entries[idx - 1]
                if rest in (AUDIO_CHOICE_LABEL, 'audio'):
                    if not entry.get('audio_available', True):
                        raise ValueError('Bu videoda indirilebilen bir ses kanalı bulunamadı.')
                    return dict(kind='audio', video_index=idx, quality=320, watermark=False, entry=entry, option=dict(value=320, over_limit=False))
                if is_watermarked_choice(rest):
                    sub_opts = quality_options(entry, limit)
                    return dict(kind='video', video_index=idx, quality='best', watermark=True, entry=entry, option=sub_opts[0])
                resolved_q = resolve_quality(entry, rest, limit)
                chosen = next(o for o in quality_options(entry, limit) if o['value'] == resolved_q)
                return dict(kind='video', video_index=idx, quality=resolved_q, watermark=False, entry=entry, option=chosen)
    try:
        resolved_q = resolve_quality(job, value, limit)
    except ValueError:
        if not job.get('_instant_menu'):
            raise
        short_edge = parse_short_edge_choice(value)
        if short_edge == 'audio':
            return dict(kind='audio', video_index=None, quality=320, watermark=False, entry=job, option=dict(value=320, over_limit=False))
        if short_edge == 'best_watermarked':
            opts = quality_options(job, limit)
            return dict(kind='video', video_index=None, quality='best', watermark=True, entry=job, option=opts[0])
        labels = job.get('quality_labels') or {str(h) + 'p': h for h in job.get('qualities', []) if type(h) is int}
        if short_edge == 'best' or not labels:
            resolved_q = 'best'
        else:
            below = [(int(k[:-1]), h) for k, h in labels.items() if int(k[:-1]) <= short_edge]
            resolved_q = max(below)[1] if below else min(labels.values())
    opts = quality_options(job, limit)
    chosen = next((o for o in opts if o['value'] == resolved_q), opts[0])
    return dict(kind='video', video_index=None, quality=resolved_q, watermark=False, entry=job, option=chosen)


def alternatives(job, limit, below=None):
    return [
        o['display'] for o in quality_options(job, limit)
        if o['value'] != 'best' and not o['over_limit'] and (below in (None, 'best') or o['value'] < below)
    ]


def stage_details(job):
    phase = job.get('phase') or job.get('status', 'queued')
    if job.get('status') in ('ready', 'queued', 'complete', 'cancelled', 'error'):
        phase = job['status']
    messages = {
        'queued': 'İşlem sırada',
        'inspect': 'Video bilgileri alınıyor',
        'inspecting': 'Video bilgileri alınıyor',
        'ready': 'Kalite seçimi bekleniyor',
        'iphone': 'iPhone için hazırlanıyor',
        'merge': 'Görüntü ve ses birleştiriliyor',
        'verify': 'Dosya kontrol ediliyor',
        'photos': 'Fotoğraflar hazırlanıyor',
        'complete': 'Dosya hazır',
        'cancelled': 'İşlem iptal edildi',
        'error': 'İşlem tamamlanamadı',
    }
    if phase == 'download':
        message = 'Video indiriliyor · %' + str(round(min(95, max(0, job.get('progress') or 0))))
    elif phase == 'retry':
        message = 'Bağlantı yeniden deneniyor (' + str(job.get('retry_count', 0)) + '/2)'
    else:
        message = messages.get(phase, 'Video hazırlanıyor')
    key = phase + (':' + str(job.get('retry_count', 0)) if phase == 'retry' else '')
    return key, message
