"""Public and preview HTML rendering for /@<username> social profile pages."""
import html
import json
import os
from datetime import datetime, timezone
from urllib.parse import urlparse

from flask import has_request_context, request

from . import i18n, seo, totp

DEFAULT_ORIGIN = seo.PUBLIC_ORIGIN.rstrip('/')
STYLE_VERSION = '1873762'
PROFILE_CSS_VERSION = '6786581'
THEME_VERSION = '6229472'
I18N_VERSION = '4631434'
SVG_VERSION = '1442673'
ICON_192_VERSION = '2428916'
PUBLIC_JS_VERSION = '7102657'
MOBILE_VERSION = '7643309'

_MONTHS = {
    'tr': ('Ocak', 'Şubat', 'Mart', 'Nisan', 'Mayıs', 'Haziran', 'Temmuz', 'Ağustos', 'Eylül', 'Ekim', 'Kasım', 'Aralık'),
    'en': ('January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'),
}

_PLATFORM_SVGS = {
    'YouTube': '<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true" class="pf-plat-svg fill"><path d="M23.5 6.2a3 3 0 0 0-2.1-2.1C19.5 3.6 12 3.6 12 3.6s-7.5 0-9.4.5A3 3 0 0 0 .5 6.2 31 31 0 0 0 0 12a31 31 0 0 0 .5 5.8 3 3 0 0 0 2.1 2.1c1.9.5 9.4.5 9.4.5s7.5 0 9.4-.5a3 3 0 0 0 2.1-2.1A31 31 0 0 0 24 12a31 31 0 0 0-.5-5.8ZM9.6 15.6V8.4l6.3 3.6Z"/></svg>',
    'YouTube Music': '<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true" class="pf-plat-svg"><circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="5"/><path d="M10.5 9.5 15 12l-4.5 2.5Z" fill="currentColor" stroke="none"/></svg>',
    'X': '<svg viewBox="0 0 24 24" width="14" height="14" aria-hidden="true" class="pf-plat-svg fill"><path fill-rule="evenodd" d="M18.244 2.25h3.308l-7.227 8.26 8.502 11.24H16.17l-5.214-6.817L4.99 21.75H1.68l7.73-8.835L1.254 2.25H8.08l4.713 6.231zm-1.161 17.52h1.833L7.084 4.126H5.117z"/></svg>',
    'TikTok': '<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true" class="pf-plat-svg fill"><path d="M16.6 1c.4 3.2 2.2 5.1 5.4 5.3v4.1a10 10 0 0 1-5.3-1.6v7.7a7.5 7.5 0 1 1-6.4-7.4v4.2a3.4 3.4 0 1 0 2.3 3.2V1Z"/></svg>',
    'Instagram': '<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true" class="pf-plat-svg"><rect x="3" y="3" width="18" height="18" rx="5"/><circle cx="12" cy="12" r="4"/><circle cx="17.5" cy="6.5" r="1" fill="currentColor" stroke="none"/></svg>',
    'Facebook': '<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true" class="pf-plat-svg fill"><path d="M22 12a10 10 0 1 0-11.6 9.9v-7h-2.5V12h2.5V9.8c0-2.5 1.5-3.9 3.8-3.9 1.1 0 2.2.2 2.2.2v2.4H15c-1.2 0-1.6.8-1.6 1.6V12h2.8l-.4 2.9h-2.4v7A10 10 0 0 0 22 12Z"/></svg>',
    'Spotify': '<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true" class="pf-plat-svg fill"><path d="M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20Zm4.59 14.42a.62.62 0 0 1-.86.21c-2.35-1.44-5.31-1.76-8.8-.96a.62.62 0 1 1-.28-1.22c3.81-.87 7.09-.5 9.73 1.11a.62.62 0 0 1 .21.86Zm1.22-2.72a.78.78 0 0 1-1.07.26c-2.69-1.65-6.79-2.13-9.97-1.17a.78.78 0 1 1-.45-1.49c3.64-1.1 8.15-.57 11.24 1.33a.78.78 0 0 1 .25 1.07Zm.11-2.84c-3.22-1.91-8.54-2.09-11.62-1.15a.94.94 0 1 1-.54-1.8c3.53-1.07 9.41-.86 13.12 1.34a.94.94 0 0 1-.96 1.61Z"/></svg>',
    'SoundCloud': '<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true" class="pf-plat-svg"><path d="M5 17a3 3 0 0 1 0-6 4 4 0 0 1 7.6-1.5A4.5 4.5 0 0 1 19 17Z"/></svg>',
    'Reddit': '<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true" class="pf-plat-svg"><circle cx="12" cy="13" r="6"/><circle cx="9.8" cy="12.5" r=".8" fill="currentColor" stroke="none"/><circle cx="14.2" cy="12.5" r=".8" fill="currentColor" stroke="none"/><path d="M12 7 14 4l3 .8"/></svg>',
    'Twitch': '<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true" class="pf-plat-svg"><path d="M4 3h16v11l-4 4h-4l-3 3v-3H4Z"/><path d="M10 8v4m4-4v4"/></svg>',
    'GitHub': '<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true" class="pf-plat-svg fill"><path d="M12 2a10 10 0 0 0-3.16 19.49c.5.09.68-.22.68-.48v-1.7c-2.78.6-3.37-1.34-3.37-1.34-.45-1.16-1.11-1.47-1.11-1.47-.91-.62.07-.61.07-.61 1 .07 1.53 1.03 1.53 1.03.9 1.53 2.35 1.09 2.92.83.09-.65.35-1.09.63-1.34-2.22-.25-4.55-1.11-4.55-4.95 0-1.09.39-1.99 1.03-2.69-.1-.25-.45-1.27.1-2.65 0 0 .84-.27 2.75 1.02a9.56 9.56 0 0 1 5 0c1.91-1.29 2.75-1.02 2.75-1.02.55 1.38.2 2.4.1 2.65.64.7 1.03 1.6 1.03 2.69 0 3.85-2.34 4.7-4.57 4.95.36.31.68.92.68 1.85v2.75c0 .27.18.58.69.48A10 10 0 0 0 12 2Z"/></svg>',
    'Website': '<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true" class="pf-plat-svg"><circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18"/></svg>',
}

_SOCIAL_LINK_META = (
    ('instagram', 'Instagram', _PLATFORM_SVGS['Instagram']),
    ('x', 'X', _PLATFORM_SVGS['X']),
    ('youtube', 'YouTube', _PLATFORM_SVGS['YouTube']),
    ('spotify', 'Spotify', _PLATFORM_SVGS['Spotify']),
    ('github', 'GitHub', _PLATFORM_SVGS['GitHub']),
    ('website', 'Web', _PLATFORM_SVGS['Website']),
)

_PLUS_SPARKLE_SVG = '<svg class="plus-mark" viewBox="0 0 24 24" width="11" height="11" aria-hidden="true"><path d="M12 2.5 14.3 9.7 21.5 12 14.3 14.3 12 21.5 9.7 14.3 2.5 12 9.7 9.7Z"/></svg>'
_QR_ICON_SVG = '<svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><rect x="3" y="3" width="7" height="7" rx="1.5"/><rect x="14" y="3" width="7" height="7" rx="1.5"/><rect x="3" y="14" width="7" height="7" rx="1.5"/><path d="M14 14h3v3h-3Zm4 4h3v3h-3Zm0-4h3m-7 7h3"/></svg>'
_CALENDAR_ICON_SVG = '<svg viewBox="0 0 24 24" width="13" height="13" aria-hidden="true"><rect x="3" y="5" width="18" height="16" rx="3"/><path d="M16 3v4M8 3v4M3 10h18"/></svg>'
_EXTERNAL_ARROW_SVG = '<svg viewBox="0 0 24 24" width="11" height="11" aria-hidden="true"><path d="M7 17 17 7M9 7h8v8"/></svg>'


def _origin():
    return seo.PUBLIC_ORIGIN.rstrip('/')


def _localized_months(lang):
    months_str = i18n.t('profile_view.months', lang, default='')
    months = [m.strip() for m in months_str.split(',') if m.strip()]
    if len(months) == 12:
        return months
    return list(_MONTHS.get(lang, _MONTHS['en']))


def _format_joined_month(ts, lang='tr'):
    if not ts:
        return ''
    dt = datetime.fromtimestamp(float(ts), tz=timezone.utc)
    months = _localized_months(lang)
    return f'{months[dt.month - 1]} {dt.year}'


def _format_iso_short_day(iso_day, fallback_label, lang='tr'):
    if not iso_day or len(iso_day) < 10:
        return fallback_label
    try:
        m = int(iso_day[5:7])
        d = int(iso_day[8:10])
        months = _localized_months(lang)
        m_name = months[m - 1]
        short = m_name[:3] if len(m_name) > 4 else m_name
        return f'{d} {short}'
    except Exception:
        return fallback_label


def _format_bytes(size):
    val = float(size or 0)
    if val <= 0:
        return '0 B'
    units = ('B', 'KB', 'MB', 'GB', 'TB')
    idx = 0
    while val >= 1024 and idx < len(units) - 1:
        val /= 1024
        idx += 1
    return f'{val:.1f} {units[idx]}' if idx >= 2 else f'{round(val)} {units[idx]}'


def _initial_letter(display_name, username):
    source = (display_name or username or 'L').strip()
    return source[0].upper() if source else 'L'


def _bio_html(bio):
    if not bio:
        return ''
    escaped = html.escape(bio)
    return '<p class="pf-bio">' + escaped.replace('\n', '<br>') + '</p>'


def _platform_icon(name):
    return _PLATFORM_SVGS.get(str(name or ''), _PLATFORM_SVGS['Website'])


def _social_links_html(links):
    if not isinstance(links, dict) or not links:
        return ''
    items = []
    for key, label, svg in _SOCIAL_LINK_META:
        url = links.get(key)
        if not isinstance(url, str) or not (url.startswith('https://') or url.startswith('http://')):
            continue
        display = label
        if key == 'website':
            try:
                host = (urlparse(url).hostname or '').lower()
                if host.startswith('www.'):
                    host = host[4:]
                display = host or label
            except Exception:
                display = label
        items.append(
            f'<a class="pf-social-chip" href="{html.escape(url)}" target="_blank" rel="noopener noreferrer nofollow" title="{html.escape(url)}">'
            f'<span class="pf-social-chip-icon">{svg}</span>'
            f'<span class="pf-social-chip-label">{html.escape(display)}</span>'
            f'<span class="pf-social-chip-ext">{_EXTERNAL_ARROW_SVG}</span>'
            f'</a>'
        )
    if not items:
        return ''
    return f'<div class="pf-social-links">{"".join(items)}</div>'


def _milestones_html(stats, *, is_vip=False, lang='tr'):
    pills = []
    if is_vip:
        pills.append(
            f'<span class="pf-milestone is-plus">{_PLUS_SPARKLE_SVG}<span>Linkten+</span></span>'
        )
    if stats:
        total = int(stats.get('total_downloads') or 0)
        total_bytes = int(stats.get('total_bytes') or 0)
        pcount = int(stats.get('platform_count') or len(stats.get('platforms') or []))
        streak = int(stats.get('streak_days') or 0)
        longest = int(stats.get('longest_streak') or 0)
        active30 = int(stats.get('active_days_30d') or 0)
        audio_c = int(stats.get('audio_count') or 0)
        video_c = int(stats.get('video_count') or 0)

        for threshold in (1000, 500, 100, 25):
            if total >= threshold:
                lbl = i18n.t('profile_view.badge_archive', lang, default='{n}+ Arşiv', n=threshold)
                pills.append(f'<span class="pf-milestone">{html.escape(lbl)}</span>')
                break
        gb = total_bytes / (1024 ** 3)
        for gb_th in (25, 10, 5, 1):
            if gb >= gb_th:
                lbl = i18n.t('profile_view.badge_volume', lang, default='{size}+ Koleksiyon', size=f'{gb_th} GB')
                pills.append(f'<span class="pf-milestone">{html.escape(lbl)}</span>')
                break
        if pcount >= 4 and len(pills) < 4:
            lbl = i18n.t('profile_view.badge_multi_platform', lang, default='Çoklu Platform')
            pills.append(f'<span class="pf-milestone">{html.escape(lbl)}</span>')
        if (max(streak, longest) >= 7 or active30 >= 20) and len(pills) < 4:
            lbl = i18n.t('profile_view.badge_steady', lang, default='Sürekli Ritim')
            pills.append(f'<span class="pf-milestone">{html.escape(lbl)}</span>')
        if total >= 20 and len(pills) < 4:
            if audio_c / max(1, total) >= 0.6:
                lbl = i18n.t('profile_view.badge_audio', lang, default='Ses Koleksiyoneri')
                pills.append(f'<span class="pf-milestone">{html.escape(lbl)}</span>')
            elif video_c / max(1, total) >= 0.7:
                lbl = i18n.t('profile_view.badge_video', lang, default='Video Arşivcisi')
                pills.append(f'<span class="pf-milestone">{html.escape(lbl)}</span>')
    if not pills:
        return ''
    return f'<div class="pf-milestones">{"".join(pills[:4])}</div>'


def _qr_svg_html(matrix):
    if not matrix:
        return ''
    n = len(matrix)
    pad = 2
    size = n + pad * 2
    rects = []
    for y, row in enumerate(matrix):
        x = 0
        while x < n:
            if row[x] == '1':
                start = x
                while x < n and row[x] == '1':
                    x += 1
                rects.append(f'<rect x="{start + pad}" y="{y + pad}" width="{x - start}" height="1"/>')
            else:
                x += 1
    return (
        f'<svg class="pf-qr-svg" viewBox="0 0 {size} {size}" width="216" height="216" '
        f'shape-rendering="crispEdges" role="img" aria-hidden="true">'
        f'<rect width="{size}" height="{size}" fill="#ffffff"/>'
        f'<g fill="#08090b">{"".join(rects)}</g></svg>'
    )


def _format_quality_label(raw_q, lang='tr'):
    q = str(raw_q or '').strip()
    if not q:
        return ''
    if q == 'best':
        return i18n.t('js.source', lang, default='Kaynak')
    if q == 'lossless':
        return i18n.t('js.lossless', lang, default='Kayıpsız')
    if q.isdigit():
        num = int(q)
        return f'{num} kbps' if num in (128, 192, 256, 320) else f'{num}p'
    return q


def _stats_stage_html(stats, *, is_owner=False, lang='tr'):
    if not stats:
        return ''
    total = int(stats.get('total_downloads') or 0)
    total_bytes_raw = int(stats.get('total_bytes') or 0)
    total_bytes = _format_bytes(total_bytes_raw)
    avg_bytes_raw = int(stats.get('avg_bytes') or (total_bytes_raw // total if total else 0))
    d30 = int(stats.get('downloads_30d') or 0)
    active_days = int(stats.get('active_days_30d') or 0)
    streak = int(stats.get('streak_days') or 0)
    longest_streak = int(stats.get('longest_streak') or streak)
    platforms = stats.get('platforms') or []
    platform_count = int(stats.get('platform_count') or len(platforms))
    top_platform_raw = platforms[0]['platform'] if platforms else ''
    top_platform = html.escape(top_platform_raw) if top_platform_raw else '—'
    if platforms:
        top_share = i18n.t('profile_view.top_share', lang, share=platforms[0]['share'])
    else:
        top_share = i18n.t('profile_view.no_records', lang)

    video_c = int(stats.get('video_count') if stats.get('video_count') is not None else stats.get('video_downloads') or 0)
    audio_c = int(stats.get('audio_count') if stats.get('audio_count') is not None else stats.get('audio_downloads') or 0)
    image_c = int(stats.get('image_count') or 0)
    mix_total = max(1, video_c + audio_c + image_c)
    v_pct = round(video_c * 100 / mix_total) if total else 0
    a_pct = round(audio_c * 100 / mix_total) if total else 0
    i_pct = max(0, 100 - v_pct - a_pct) if total else 0

    # 14-day interactive bars
    daily_14 = stats.get('daily_14d') or []
    max_14 = max((int(d.get('count') or 0) for d in daily_14), default=0)
    total_14 = sum(int(d.get('count') or 0) for d in daily_14)
    bars_14_items = []
    for d in daily_14:
        cnt = int(d.get('count') or 0)
        lbl = _format_iso_short_day(d.get('day', ''), d.get('label', ''), lang=lang)
        is_peak = max_14 > 0 and cnt == max_14
        if cnt > 0 and max_14 > 0:
            pct = 100 if cnt == max_14 else max(16, round(16 + 84 * ((cnt / max_14) ** 0.5)))
            bar_cls = 'pf-bar-fill'
            bar_style = f'height:{pct}%'
        else:
            bar_cls = 'pf-bar-fill is-zero'
            bar_style = 'height:4px'
        aria_lbl = (
            i18n.t('profile_view.day_downloads', lang, default='{label} · {count} indirme', label=lbl, count=cnt)
            if cnt > 0 else
            i18n.t('profile_view.day_no_downloads', lang, default='{label} · İndirme yok', label=lbl)
        )
        bars_14_items.append(
            f'<button type="button" class="pf-bar-col{" is-peak" if is_peak else ""}" '
            f'data-day-label="{html.escape(lbl)}" data-day-count="{cnt}" '
            f'title="{html.escape(aria_lbl)}" aria-label="{html.escape(aria_lbl)}">'
            f'<span class="pf-bar-val">{cnt}</span>'
            f'<span class="{bar_cls}" style="{bar_style}"></span>'
            f'</button>'
        )
    bars_14_start = _format_iso_short_day(daily_14[0].get('day', ''), daily_14[0].get('label', ''), lang=lang) if daily_14 else ''
    bars_14_end = i18n.t('profile_view.today', lang, default='Bugün')

    # 90-day interactive heatmap (13 weeks x 7 days, column-flow)
    daily_90 = stats.get('daily_90d') or []
    total_90 = int(stats.get('total_90d') or sum(int(d.get('count') or 0) for d in daily_90))
    active_90 = int(stats.get('active_days_90d') or sum(1 for d in daily_90 if int(d.get('count') or 0) > 0))
    hm_cells = []
    for d in daily_90:
        cnt = int(d.get('count') or 0)
        lvl = int(d.get('level') or 0)
        lbl = _format_iso_short_day(d.get('day', ''), d.get('label', ''), lang=lang)
        aria_lbl = (
            i18n.t('profile_view.day_downloads', lang, default='{label} · {count} indirme', label=lbl, count=cnt)
            if cnt > 0 else
            i18n.t('profile_view.day_no_downloads', lang, default='{label} · İndirme yok', label=lbl)
        )
        hm_cells.append(
            f'<button type="button" class="pf-hm-cell" data-level="{lvl}" '
            f'data-day-label="{html.escape(lbl)}" data-day-count="{cnt}" '
            f'title="{html.escape(aria_lbl)}" aria-label="{html.escape(aria_lbl)}"></button>'
        )
    hm_start = _format_iso_short_day(daily_90[0].get('day', ''), daily_90[0].get('label', ''), lang=lang) if daily_90 else ''
    hm_end = _format_iso_short_day(daily_90[-1].get('day', ''), daily_90[-1].get('label', ''), lang=lang) if daily_90 else bars_14_end
    wd_short = [w.strip() for w in i18n.t('profile_view.weekdays_short', lang, default='Pzt,Sal,Çar,Per,Cum,Cmt,Paz').split(',')]
    if len(wd_short) != 7:
        wd_short = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
    wd_full = [w.strip() for w in i18n.t('profile_view.weekdays_full', lang, default='Pazartesi,Salı,Çarşamba,Perşembe,Cuma,Cumartesi,Pazar').split(',')]
    if len(wd_full) != 7:
        wd_full = ['Monday', 'Tuesday', 'Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday']

    # Time rhythm hairline footer
    rhythm = stats.get('rhythm') or {}
    top_wd = rhythm.get('top_weekday')
    top_period = rhythm.get('top_period') or ''
    peak_day = stats.get('peak_day')
    rhythm_items = []
    if top_wd is not None and 0 <= int(top_wd) < 7 and top_period:
        period_lbl = i18n.t(
            f'profile_view.period_{top_period}',
            lang,
            default={'morning': 'Sabah aktif', 'afternoon': 'Öğleden sonra aktif', 'evening': 'Akşam aktif', 'night': 'Gece kuşu'}.get(top_period, ''),
        )
        rhythm_items.append(
            f'<div class="pf-rhythm-item">'
            f'<span class="pf-rhythm-k">{html.escape(i18n.t("profile_view.rhythm_label", lang, default="Zaman ritmi"))}</span>'
            f'<strong class="pf-rhythm-v">{html.escape(wd_full[int(top_wd)])} · {html.escape(period_lbl)}</strong>'
            f'</div>'
        )
    if peak_day and int(peak_day.get('count') or 0) > 0:
        p_lbl = _format_iso_short_day(peak_day.get('day', ''), peak_day.get('label', ''), lang=lang)
        p_val = i18n.t('profile_view.day_downloads', lang, default='{label} · {count} indirme', label=p_lbl, count=int(peak_day['count']))
        rhythm_items.append(
            f'<div class="pf-rhythm-item">'
            f'<span class="pf-rhythm-k">{html.escape(i18n.t("profile_view.peak_day_label", lang, default="En yoğun gün"))}</span>'
            f'<strong class="pf-rhythm-v">{html.escape(p_val)}</strong>'
            f'</div>'
        )
    if longest_streak > 0:
        ls_val = i18n.t('profile_view.days_unit', lang, default='{n} gün', n=longest_streak)
        rhythm_items.append(
            f'<div class="pf-rhythm-item">'
            f'<span class="pf-rhythm-k">{html.escape(i18n.t("profile_view.longest_streak_label", lang, default="En uzun seri"))}</span>'
            f'<strong class="pf-rhythm-v">{html.escape(ls_val)}</strong>'
            f'</div>'
        )
    rhythm_strip_html = f'<div class="pf-rhythm-strip">{"".join(rhythm_items)}</div>' if rhythm_items else ''

    # Summary text defaults for 90d & 14d
    summary_90_text = (
        i18n.t('profile_view.summary_90d', lang, default='Son 90 günde {total} indirme · {days} aktif gün', total=total_90, days=active_90)
        if total_90 > 0 else
        i18n.t('profile_view.no_activity_90d', lang, default='Son 90 günde kayıtlı aktivite yok')
    )
    summary_14_text = (
        i18n.t('profile_view.summary_14d', lang, default='Son 14 günde {total} indirme · Zirve {peak}/gün', total=total_14, peak=max_14)
        if total_14 > 0 else
        i18n.t('profile_view.no_activity_90d', lang, default='Son 90 günde kayıtlı aktivite yok')
    )

    # Platform rows with real SVG icons + share + byte volume
    no_plat_txt = html.escape(i18n.t('profile_view.no_platform_data', lang))
    plat_rows_parts = []
    for p in platforms[:5]:
        pname = str(p.get('platform') or 'Medya')
        share = int(p.get('share') or 0)
        pbytes = int(p.get('bytes') or 0)
        meta_txt = f'%{share} · {_format_bytes(pbytes)}' if pbytes > 0 else f'%{share}'
        plat_rows_parts.append(
            f'<div class="pf-plat-row">'
            f'<span class="pf-plat-label"><span class="pf-plat-icon">{_platform_icon(pname)}</span>'
            f'<span class="pf-plat-name">{html.escape(pname)}</span></span>'
            f'<span class="pf-plat-track"><span class="pf-plat-fill" style="width:{max(5, share)}%"></span></span>'
            f'<span class="pf-plat-meta">{html.escape(meta_txt)}</span>'
            f'</div>'
        )
    plat_rows_html = ''.join(plat_rows_parts) or f'<p class="hint">{no_plat_txt}</p>'

    # Media format balance ledger
    mix_aria = html.escape(i18n.t('profile_view.mix_aria', lang, v=v_pct, a=a_pct, i=i_pct))
    mix_bar = (
        f'<div class="pf-mix-bar" role="img" aria-label="{mix_aria}">'
        + (f'<span class="pf-mix-seg is-video" style="width:{v_pct}%"></span>' if v_pct else '')
        + (f'<span class="pf-mix-seg is-audio" style="width:{a_pct}%"></span>' if a_pct else '')
        + (f'<span class="pf-mix-seg is-image" style="width:{i_pct}%"></span>' if i_pct else '')
        + '</div>'
    ) if total else '<div class="pf-mix-bar is-empty"></div>'

    video_lbl = html.escape(i18n.t('profile_view.video_label', lang, default='Video'))
    audio_lbl = html.escape(i18n.t('profile_view.audio_label', lang, default='Ses'))
    image_lbl = html.escape(i18n.t('profile_view.image_label', lang, default='Görsel'))
    v_cnt_lbl = html.escape(i18n.t('profile_view.items_count', lang, default='{n} kayıt', n=video_c))
    a_cnt_lbl = html.escape(i18n.t('profile_view.items_count', lang, default='{n} kayıt', n=audio_c))
    i_cnt_lbl = html.escape(i18n.t('profile_view.items_count', lang, default='{n} kayıt', n=image_c))

    top_q_fmt = _format_quality_label(stats.get('top_quality'), lang=lang)
    top_q_pill = (
        f'<span class="pf-pill">{html.escape(i18n.t("profile_view.most_frequent_q", lang, default="En sık: {q}", q=top_q_fmt))}</span>'
        if top_q_fmt else ''
    )
    plat_count_pill = (
        f'<span class="pf-pill">{html.escape(i18n.t("profile_view.platform_count", lang, default="{n} platform", n=platform_count))}</span>'
        if platform_count > 0 else
        f'<span class="hint">{html.escape(i18n.t("profile_view.most_used", lang))}</span>'
    )

    streak_label = (
        i18n.t('profile_view.streak_days', lang, n=streak)
        if streak > 0 else
        i18n.t('profile_view.active_days', lang, n=active_days)
    )
    s_aria = html.escape(i18n.t('profile_view.stats_aria', lang))
    s_total_lbl = html.escape(i18n.t('profile_view.total_downloads', lang))
    s_total_sub = html.escape(i18n.t('profile_view.last_30d_count', lang, n=d30))
    s_arch_lbl = html.escape(i18n.t('profile_view.archive_volume', lang))
    s_arch_sub = html.escape(
        i18n.t('profile_view.avg_per_file', lang, default='Ort. {size} / dosya', size=_format_bytes(avg_bytes_raw))
        if total and avg_bytes_raw > 0 else
        i18n.t('profile_view.total_media_size', lang)
    )
    s_src_lbl = html.escape(i18n.t('profile_view.top_source', lang))
    s_act_lbl = html.escape(i18n.t('profile_view.activity_rhythm', lang))
    s_act_sub = html.escape(i18n.t('profile_view.last_30d_days', lang, n=active_days))
    s_ins_aria = html.escape(i18n.t('profile_view.insights_aria', lang))
    s_act_map = html.escape(i18n.t('profile_view.activity_map', lang, default='Aktivite haritası'))
    s_r90 = html.escape(i18n.t('profile_view.range_90d', lang, default='90 gün'))
    s_r14 = html.escape(i18n.t('profile_view.range_14d', lang, default='14 gün'))
    s_less = html.escape(i18n.t('profile_view.less', lang, default='Az'))
    s_more = html.escape(i18n.t('profile_view.more', lang, default='Çok'))
    s_plat_h = html.escape(i18n.t('profile_view.platform_breakdown', lang))
    s_bal_h = html.escape(i18n.t('profile_view.media_balance', lang, default='Medya dengesi'))
    s_spark_aria = html.escape(i18n.t('profile_view.spark_aria', lang))

    has_90 = bool(daily_90)
    top_src_icon = f'<span class="pf-summary-icon">{_platform_icon(top_platform_raw)}</span>' if top_platform_raw else ''

    activity_section = ''
    if has_90 or daily_14:
        activity_section = f"""      <section class="glass pf-panel pf-activity-panel" aria-labelledby="pfActivityHeading">
        <div class="pf-panel-head">
          <div class="pf-panel-title-wrap">
            <h2 id="pfActivityHeading">{s_act_map}</h2>
            <p id="pfActivityReadout" class="hint" data-summary-90="{html.escape(summary_90_text)}" data-summary-14="{html.escape(summary_14_text)}">{html.escape(summary_90_text if has_90 else summary_14_text)}</p>
          </div>
          {f'<div class="pf-seg" role="group" aria-label="{s_act_map}"><button type="button" class="pf-seg-btn is-active" data-pf-range="90" aria-pressed="true">{s_r90}</button><button type="button" class="pf-seg-btn" data-pf-range="14" aria-pressed="false">{s_r14}</button></div>' if (has_90 and daily_14) else ''}
        </div>
        {f'''<div id="pfHeatmapView" class="pf-heatmap-wrap">
          <div class="pf-heatmap-body">
            <div class="pf-hm-weekdays" aria-hidden="true">
              <span>{html.escape(wd_short[0])}</span>
              <span></span>
              <span>{html.escape(wd_short[2])}</span>
              <span></span>
              <span>{html.escape(wd_short[4])}</span>
              <span></span>
              <span>{html.escape(wd_short[6])}</span>
            </div>
            <div class="pf-hm-grid" role="group" aria-label="{s_act_map}">{"".join(hm_cells)}</div>
          </div>
          <div class="pf-hm-foot">
            <span class="hint">{html.escape(hm_start)} – {html.escape(hm_end)}</span>
            <div class="pf-hm-legend" aria-hidden="true">
              <span>{s_less}</span>
              <i data-level="0"></i><i data-level="1"></i><i data-level="2"></i><i data-level="3"></i><i data-level="4"></i>
              <span>{s_more}</span>
            </div>
          </div>
        </div>''' if has_90 else ''}
        {f'''<div id="pfBarsView" class="pf-bars-wrap"{' hidden' if has_90 else ''}>
          <div class="pf-bars-chart" role="group" aria-label="{s_spark_aria}">{"".join(bars_14_items)}</div>
          <div class="pf-bars-foot">
            <span class="hint">{html.escape(bars_14_start)}</span>
            <span class="hint">{html.escape(bars_14_end)}</span>
          </div>
        </div>''' if daily_14 else ''}
        {rhythm_strip_html}
      </section>"""

    return f"""      <section class="glass pf-summary-strip" aria-label="{s_aria}">
        <div class="pf-summary-cell">
          <span class="pf-summary-label">{s_total_lbl}</span>
          <strong class="pf-summary-value">{total}</strong>
          <span class="hint">{s_total_sub}</span>
        </div>
        <div class="pf-summary-cell">
          <span class="pf-summary-label">{s_arch_lbl}</span>
          <strong class="pf-summary-value">{html.escape(total_bytes)}</strong>
          <span class="hint">{s_arch_sub}</span>
        </div>
        <div class="pf-summary-cell">
          <span class="pf-summary-label">{s_src_lbl}</span>
          <strong class="pf-summary-value pf-summary-platform">{top_src_icon}<span>{top_platform}</span></strong>
          <span class="hint">{html.escape(top_share)}</span>
        </div>
        <div class="pf-summary-cell">
          <span class="pf-summary-label">{s_act_lbl}</span>
          <strong class="pf-summary-value">{html.escape(streak_label)}</strong>
          <span class="hint">{s_act_sub}</span>
        </div>
      </section>
{activity_section}
      <section class="pf-studio-grid" aria-label="{s_ins_aria}">
        <article class="glass pf-panel">
          <div class="pf-panel-head">
            <h2>{s_plat_h}</h2>
            {plat_count_pill}
          </div>
          <div class="pf-plat-list">{plat_rows_html}</div>
        </article>
        <article class="glass pf-panel">
          <div class="pf-panel-head">
            <h2>{s_bal_h}</h2>
            {top_q_pill}
          </div>
          {mix_bar}
          <div class="pf-mix-ledger">
            <div class="pf-mix-row">
              <span class="pf-mix-key"><i class="pf-mix-dot is-video"></i>{video_lbl}</span>
              <span class="pf-mix-count">{v_cnt_lbl}</span>
              <strong class="pf-mix-pct">%{v_pct}</strong>
            </div>
            <div class="pf-mix-row">
              <span class="pf-mix-key"><i class="pf-mix-dot is-audio"></i>{audio_lbl}</span>
              <span class="pf-mix-count">{a_cnt_lbl}</span>
              <strong class="pf-mix-pct">%{a_pct}</strong>
            </div>
            <div class="pf-mix-row">
              <span class="pf-mix-key"><i class="pf-mix-dot is-image"></i>{image_lbl}</span>
              <span class="pf-mix-count">{i_cnt_lbl}</span>
              <strong class="pf-mix-pct">%{i_pct}</strong>
            </div>
          </div>
        </article>
      </section>"""


def render_public_profile(profile, *, is_owner=False, is_public=False, is_authenticated=False, lang=None):
    """Render an escaped server-side social profile page with zero private data."""
    lang = i18n.normalize_lang(lang) or i18n.get_request_lang()
    meta = i18n.lang_meta(lang)
    username = str(profile['username'])
    display_name = str(profile.get('display_name') or '').strip()
    title_name = display_name or ('@' + username)
    bio = str(profile.get('bio') or '').strip()
    avatar_version = int(profile.get('avatar_version') or 0)
    cover_version = int(profile.get('cover_version') or 0)
    accent = str(profile.get('profile_accent') or 'auto').strip().lower()
    if accent not in ('auto', 'obsidian', 'iris', 'ocean', 'emerald', 'amber'):
        accent = 'auto'
    profile_links = profile.get('profile_links') or {}
    is_vip = bool(profile.get('is_vip'))
    stats = profile.get('stats')
    origin = _origin()

    page_title = html.escape(f'{title_name} (@{username}) · Linkten')
    if bio:
        og_desc_parts = [bio]
    else:
        og_desc_parts = [i18n.t('profile_view.og_desc', lang, username=username)]
    if stats and int(stats.get('total_downloads') or 0) > 0:
        og_desc_parts.append(i18n.t('profile_view.og_media_items', lang, n=int(stats['total_downloads'])))
    og_desc = html.escape(' · '.join(og_desc_parts))
    raw_og_url = f'{origin}/@{username}'
    og_url = html.escape(raw_og_url)

    if avatar_version > 0:
        avatar_rel = html.escape(f'@{username}/avatar?v={avatar_version}')
        avatar_inner = f'<img src="{avatar_rel}" alt="{html.escape(title_name)}">'
        og_image = html.escape(f'{origin}/@{username}/avatar?v={avatar_version}')
        og_image_type = 'image/webp'
        og_image_w = '256'
        og_image_h = '256'
        twitter_card = 'summary'
    else:
        avatar_rel = ''
        avatar_inner = f'<span>{html.escape(_initial_letter(display_name, username))}</span>'
        og_image = html.escape(seo.profile_og_image(lang))
        og_image_type = 'image/jpeg'
        og_image_w = '1200'
        og_image_h = '630'
        twitter_card = 'summary_large_image'

    if cover_version > 0:
        cover_rel = html.escape(f'@{username}/cover?v={cover_version}')
        cover_media_class = ' has-custom-cover'
        cover_media_html = f'\n          <div class="pf-cover-custom" aria-hidden="true"><img src="{cover_rel}" alt="" decoding="async"></div>'
    elif avatar_version > 0 and accent == 'auto':
        cover_media_class = ' has-ambient'
        cover_media_html = f'\n          <div class="pf-cover-ambient" aria-hidden="true"><img src="{avatar_rel}" alt="" decoding="async"></div>'
    else:
        cover_media_class = ''
        cover_media_html = ''

    joined_label = _format_joined_month(profile.get('created') or profile.get('created_at'), lang=lang)
    meta_badge = i18n.t('profile_view.badge_public' if is_public else 'profile_view.badge_private', lang)
    prev_title = html.escape(i18n.t('profile_view.preview_title', lang))
    prev_desc = html.escape(i18n.t('profile_view.preview_desc', lang))
    prev_btn = html.escape(i18n.t('profile_view.change_privacy', lang))
    preview_banner = (
        f"""    <div class="glass public-preview-banner" role="status">
      <div class="public-preview-copy">
        <strong>{prev_title}</strong>
        <span>{prev_desc}</span>
      </div>
      <a class="quiet" href="ayarlar#hesap">{prev_btn}</a>
    </div>"""
        if (is_owner and not is_public) else ''
    )
    back_my = html.escape(i18n.t('profile_view.back_my_profile', lang))
    back_app = html.escape(i18n.t('profile_view.back_app', lang))
    header_links = f'<a class="quiet" href="profil">{back_my}</a>' if is_owner else f'<a class="quiet" href="./">{back_app}</a>'
    edit_lbl = html.escape(i18n.t('profile_view.edit_profile', lang))
    owner_edit = f'<a class="quiet pf-action-full" href="ayarlar#hesap">{edit_lbl}</a>' if is_owner else ''
    skip_txt = html.escape(i18n.t('common.skip_to_content', lang))
    home_aria = html.escape(i18n.t('common.linkten_home', lang))
    theme_aria = html.escape(i18n.t('common.switch_to_light_theme', lang))
    nav_aria = html.escape(i18n.t('profile_view.nav_aria', lang))
    share_lbl = html.escape(i18n.t('profile_view.share_link', lang))
    qr_aria = html.escape(i18n.t('profile_view.show_qr', lang, default='QR kodu göster'))
    qr_title = html.escape(i18n.t('profile_view.qr_title', lang, default='Profili paylaş'))
    qr_hint = html.escape(i18n.t('profile_view.qr_hint', lang, default='Kamerayla okutarak profile doğrudan ulaş.'))
    copy_lbl = html.escape(i18n.t('profile_view.copy_link', lang, default='Bağlantıyı kopyala'))
    dl_qr_lbl = html.escape(i18n.t('profile_view.download_qr', lang, default='QR indir (PNG)'))
    close_lbl = html.escape(i18n.t('profile_view.close', lang, default='Kapat'))
    open_lbl = html.escape(i18n.t('profile_view.open_linkten', lang))
    joined_line = html.escape(i18n.t('profile_view.member_since', lang, date=joined_label))
    foot_aria = html.escape(i18n.t('profile_view.footer_links', lang))
    priv_lbl = html.escape(i18n.t('common.privacy', lang))
    terms_lbl = html.escape(i18n.t('common.terms_of_service', lang))
    supp_lbl = html.escape(i18n.t('common.support', lang))
    cta_title = html.escape(i18n.t('profile_view.visitor_cta_title', lang, default='Linkten ile reklamsız indir, kendi profilini oluştur.'))
    cta_btn = html.escape(i18n.t('profile_view.visitor_cta_btn', lang, default='Ücretsiz başla'))

    visitor_cta_html = (
        f"""      <aside class="glass pf-visitor-cta">
        <p>{cta_title}</p>
        <a class="button" href="./"><span>{cta_btn}</span><span aria-hidden="true">→</span></a>
      </aside>"""
        if (not is_owner and not is_authenticated) else ''
    )

    try:
        qr_mat = totp.qr_matrix(raw_og_url)
    except Exception:
        qr_mat = []
    qr_svg = _qr_svg_html(qr_mat)
    qr_matrix_attr = html.escape(json.dumps(qr_mat, separators=(',', ':')))

    og_meta = ''
    if is_public:
        og_alt_block = seo.og_locale_alternates_html(lang)
        og_alt_lines = (og_alt_block + '\n') if og_alt_block else ''
        og_meta = f"""  <link rel="canonical" href="{og_url}">
  <meta name="description" content="{og_desc}">
  <meta property="og:type" content="profile">
  <meta property="profile:username" content="{html.escape(username)}">
  <meta property="og:locale" content="{html.escape(meta['og_locale'])}">
{og_alt_lines}  <meta property="og:site_name" content="Linkten">
  <meta property="og:title" content="{page_title}">
  <meta property="og:description" content="{og_desc}">
  <meta property="og:url" content="{og_url}">
  <meta property="og:image" content="{og_image}">
  <meta property="og:image:secure_url" content="{og_image}">
  <meta property="og:image:type" content="{og_image_type}">
  <meta property="og:image:width" content="{og_image_w}">
  <meta property="og:image:height" content="{og_image_h}">
  <meta property="og:image:alt" content="{page_title}">
  <meta name="twitter:card" content="{twitter_card}">
  <meta name="twitter:title" content="{page_title}">
  <meta name="twitter:description" content="{og_desc}">
  <meta name="twitter:image" content="{og_image}">
  <meta name="twitter:image:alt" content="{page_title}">
"""

    social_links_markup = _social_links_html(profile_links)
    milestones_markup = _milestones_html(stats, is_vip=is_vip, lang=lang)
    stats_stage = _stats_stage_html(stats, is_owner=is_owner, lang=lang)
    has_stage = bool(stats_stage)
    layout_class = 'pf-layout' if has_stage else 'pf-layout is-identity-only'
    stage_block = (
        f"""      <div class="pf-stage">
{stats_stage}
{visitor_cta_html}
      </div>"""
        if has_stage else visitor_cta_html
    )
    watermark_html = (
        f'<span class="pf-cover-mark" aria-hidden="true">{_PLUS_SPARKLE_SVG}<span>linkten+</span></span>'
        if is_vip else
        f'<span class="pf-cover-mark" aria-hidden="true">@{html.escape(username)}</span>'
    )

    pref = i18n.normalize_lang_choice(request.cookies.get(i18n.LANG_COOKIE)) if has_request_context() else 'auto'
    footer_lang_html = i18n.footer_lang_select_html(lang, pref)
    if is_public:
        profile_indexable = seo.is_indexable_query(request.args, allow_en=False) if has_request_context() else True
        profile_robots = 'index, follow' if profile_indexable else 'noindex, follow'
    else:
        profile_robots = 'noindex, nofollow'
    raw = f"""<!doctype html>
<html lang="{html.escape(lang)}">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="robots" content="{profile_robots}">
  <meta name="theme-color" content="#08090b">
  <title>{page_title}</title>
{og_meta}  <link rel="icon" href="/favicon.ico" sizes="48x48">
  <link rel="icon" type="image/png" sizes="192x192" href="static/icon-192.png?v={ICON_192_VERSION}">
  <link rel="icon" type="image/svg+xml" href="static/linkten.svg?v={SVG_VERSION}">
  <script src="static/i18n.js?v={I18N_VERSION}"></script>
  <script src="static/theme.js?v={THEME_VERSION}"></script>
  <link rel="stylesheet" href="static/style.css?v={STYLE_VERSION}">
  <link rel="stylesheet" href="static/profile.css?v={PROFILE_CSS_VERSION}">
  <link rel="stylesheet" href="static/mobile.css?v={MOBILE_VERSION}">
  <script src="static/public-profile.js?v={PUBLIC_JS_VERSION}" defer></script>
</head>
<body class="public-profile-page">
  <div class="ambient" aria-hidden="true">
    <div class="ambient-halo"></div>
    <div class="ambient-arc"></div>
  </div>
  <a class="skip-link" href="#main">{skip_txt}</a>
  <header>
    <a class="brand" href="./" aria-label="{home_aria}">
      <img src="static/linkten.svg?v={SVG_VERSION}" width="36" height="36" alt="">Linkten
    </a>
    <div class="header-right">
      <button class="quiet theme-toggle" type="button" data-theme-toggle aria-label="{theme_aria}" title="{theme_aria}">
        <svg class="icon-sun" viewBox="0 0 24 24" width="17" height="17" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M4.93 4.93l1.41 1.41m11.32 11.32 1.41 1.41M2 12h2m16 0h2M4.93 19.07l1.41-1.41m11.32-11.32 1.41-1.41"/></svg>
        <svg class="icon-moon" viewBox="0 0 24 24" width="17" height="17" aria-hidden="true"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8Z"/></svg>
      </button>
      <nav class="header-actions" aria-label="{nav_aria}">
        {header_links}
      </nav>
    </div>
  </header>
  <main id="main" class="pf-main">
{preview_banner}
    <div class="{layout_class}">
      <aside class="glass pf-identity-card{' is-plus' if is_vip else ''}" data-accent="{html.escape(accent)}" aria-labelledby="publicProfileName">
        <div class="pf-cover{cover_media_class}">{cover_media_html}
          <span class="profile-visibility-pill" data-public="{'true' if is_public else 'false'}">{html.escape(meta_badge)}</span>
          {watermark_html}
        </div>
        <div class="pf-identity-body">
          <div class="pf-avatar avatar-frame">{avatar_inner}</div>
          <div class="pf-identity-copy">
            <h1 id="publicProfileName">{html.escape(title_name)}</h1>
            <p class="pf-handle">@{html.escape(username)}</p>
{_bio_html(bio)}
          </div>
          {social_links_markup}
          {milestones_markup}
          <div class="pf-actions">
            <div class="pf-actions-row">
              <button id="publicShareBtn" class="quiet pf-action-grow" type="button" data-label="{share_lbl}">{share_lbl}</button>
              <button id="publicQrBtn" class="quiet pf-qr-trigger" type="button" aria-label="{qr_aria}" title="{qr_aria}">{_QR_ICON_SVG}</button>
            </div>
            {owner_edit}
            <a class="button pf-action-full" href="./">{open_lbl}</a>
          </div>
          <div class="pf-identity-foot">
            {_CALENDAR_ICON_SVG}
            <span>{joined_line}</span>
          </div>
        </div>
      </aside>
{stage_block}
    </div>
  </main>
  <dialog id="pfQrDialog" class="glass pf-qr-dialog" aria-labelledby="pfQrTitle" data-share-url="{og_url}" data-handle="@{html.escape(username)}" data-qr-matrix="{qr_matrix_attr}">
    <div class="pf-qr-head">
      <div>
        <h2 id="pfQrTitle">{qr_title}</h2>
        <p class="hint">{qr_hint}</p>
      </div>
      <button id="pfQrClose" class="pf-icon-close" type="button" aria-label="{close_lbl}">
        <svg viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path d="M18 6 6 18M6 6l12 12"/></svg>
      </button>
    </div>
    <div class="pf-qr-card">{qr_svg}</div>
    <p class="pf-qr-url">{html.escape(raw_og_url.replace('https://', ''))}</p>
    <div class="pf-qr-actions">
      <button id="pfQrCopy" class="quiet" type="button" data-label="{copy_lbl}">{copy_lbl}</button>
      <button id="pfQrDownload" class="button" type="button">{dl_qr_lbl}</button>
    </div>
  </dialog>
  <footer>
    <span class="footer-brand">Linkten</span>
    <div class="footer-center">
      <nav class="footer-links" aria-label="{foot_aria}">
        <a href="./">Linkten</a>
        <a href="gizlilik">{priv_lbl}</a>
        <a href="kullanim-sartlari">{terms_lbl}</a>
        <a href="destek">{supp_lbl}</a>
      </nav>
      {footer_lang_html}
    </div>
  </footer>
</body>
</html>"""
    return i18n.inject_html_bundle(raw, lang, preference=pref)


_STATUS_EMBLEMS = {
    'share': (
        '<svg viewBox="0 0 24 24" aria-hidden="true">'
        '<path d="M9 17H7A5 5 0 0 1 7 7h2"/>'
        '<path d="M15 7h2a5 5 0 0 1 0 10h-2"/>'
        '<path d="M10 3v3"/><path d="M14 18v3"/>'
        '</svg>'
    ),
    'profile': (
        '<svg viewBox="0 0 24 24" aria-hidden="true">'
        '<circle cx="10" cy="8" r="4"/>'
        '<path d="M2.5 20a7.5 7.5 0 0 1 11.2-6.5"/>'
        '<path d="m17 15 4 4m0-4-4 4"/>'
        '</svg>'
    ),
    'not_found': (
        '<svg viewBox="0 0 24 24" aria-hidden="true">'
        '<circle cx="12" cy="12" r="9"/>'
        '<path d="m16.24 7.76-2.12 6.36-6.36 2.12 2.12-6.36Z"/>'
        '</svg>'
    ),
    'maintenance': (
        '<svg viewBox="0 0 24 24" aria-hidden="true">'
        '<path d="M14.7 6.3a1 1 0 0 0 0 1.4l1.6 1.6a1 1 0 0 0 1.4 0l3.77-3.77a6 6 0 0 1-7.94 7.94l-6.91 6.91a2.12 2.12 0 0 1-3-3l6.91-6.91a6 6 0 0 1 7.94-7.94l-3.76 3.76Z"/>'
        '</svg>'
    ),
}


def render_not_found(
    title=None,
    heading=None,
    description=None,
    base_href='/',
    lang=None,
    *,
    kind='not_found',
    status_code='404',
):
    """Return a branded localized status/404 page matching Linkten monochrome glass aesthetics."""
    lang = i18n.normalize_lang(lang) or i18n.get_request_lang()
    if title is None:
        title = i18n.t('profile_view.not_found_title', lang)
    if heading is None:
        heading = i18n.t('profile_view.not_found_heading', lang)
    if description is None:
        description = i18n.t('profile_view.not_found_desc', lang)
    skip_txt = html.escape(i18n.t('common.skip_to_content', lang))
    home_aria = html.escape(i18n.t('common.linkten_home', lang))
    theme_aria = html.escape(i18n.t('common.switch_to_light_theme', lang))
    back_lbl = html.escape(i18n.t('profile_view.back_app', lang))
    home_lbl = html.escape(i18n.t('profile_view.back_home', lang))
    foot_aria = html.escape(i18n.t('profile_view.footer_links', lang))
    priv_lbl = html.escape(i18n.t('common.privacy', lang))
    terms_lbl = html.escape(i18n.t('common.terms_of_service', lang))
    supp_lbl = html.escape(i18n.t('common.support', lang))
    emblem_svg = _STATUS_EMBLEMS.get(kind, _STATUS_EMBLEMS['not_found'])
    code_meta = (
        f'\n      <div class="status-code-meta" aria-hidden="true">'
        f'<span class="status-code-dot"></span><span>HTTP {html.escape(str(status_code))}</span>'
        f'</div>'
        if status_code else ''
    )

    prefix = str(base_href or '/').rstrip('/')
    if prefix.startswith('//') or '://' in prefix:
        prefix = ''
    elif prefix and not prefix.startswith('/'):
        prefix = '/' + prefix
    safe_prefix = html.escape(prefix)
    root_link = html.escape((prefix + '/') if prefix else '/')
    raw = f"""<!doctype html>
<html lang="{html.escape(lang)}">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="robots" content="noindex, nofollow">
  <meta name="theme-color" content="#08090b">
  <title>{html.escape(title)}</title>
  <link rel="icon" type="image/svg+xml" href="{safe_prefix}/static/linkten.svg?v={SVG_VERSION}">
  <script src="{safe_prefix}/static/i18n.js?v={I18N_VERSION}"></script>
  <script src="{safe_prefix}/static/theme.js?v={THEME_VERSION}"></script>
  <link rel="stylesheet" href="{safe_prefix}/static/style.css?v={STYLE_VERSION}">
  <link rel="stylesheet" href="{safe_prefix}/static/mobile.css?v={MOBILE_VERSION}">
</head>
<body class="status-page public-profile-page">
  <div class="ambient" aria-hidden="true">
    <div class="ambient-halo"></div>
    <div class="ambient-arc"></div>
  </div>
  <a class="skip-link" href="#main">{skip_txt}</a>
  <header>
    <a class="brand" href="{root_link}" aria-label="{home_aria}">
      <img src="{safe_prefix}/static/linkten.svg?v={SVG_VERSION}" width="36" height="36" alt="">Linkten
    </a>
    <div class="header-right">
      <button class="quiet theme-toggle" type="button" data-theme-toggle aria-label="{theme_aria}" title="{theme_aria}">
        <svg class="icon-sun" viewBox="0 0 24 24" width="17" height="17" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M4.93 4.93l1.41 1.41m11.32 11.32 1.41 1.41M2 12h2m16 0h2M4.93 19.07l1.41-1.41m11.32-11.32 1.41-1.41"/></svg>
        <svg class="icon-moon" viewBox="0 0 24 24" width="17" height="17" aria-hidden="true"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8Z"/></svg>
      </button>
      <a class="quiet" href="{root_link}">{back_lbl}</a>
    </div>
  </header>
  <main id="main" class="status-main">
    <section class="glass not-found-card" aria-labelledby="notFoundTitle">
      <div class="status-emblem" aria-hidden="true">{emblem_svg}</div>
      <h1 id="notFoundTitle">{html.escape(heading)}</h1>
      <p class="intro">{html.escape(description)}</p>
      <div class="not-found-actions">
        <a class="button" href="{root_link}"><span>{home_lbl}</span><svg class="status-arrow" viewBox="0 0 24 24" width="15" height="15" aria-hidden="true"><path d="M5 12h14m-5-5 5 5-5 5" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg></a>
      </div>{code_meta}
    </section>
  </main>
  <footer>
    <span class="footer-brand">Linkten</span>
    <div class="footer-center">
      <nav class="footer-links" aria-label="{foot_aria}">
        <a href="{root_link}gizlilik">{priv_lbl}</a>
        <a href="{root_link}kullanim-sartlari">{terms_lbl}</a>
        <a href="{root_link}destek">{supp_lbl}</a>
      </nav>
    </div>
  </footer>
</body>
</html>"""
    return i18n.inject_html_bundle(raw, lang)


def render_maintenance(
    message='',
    eta='',
    base_href='/',
    lang=None,
):
    """Return a branded localized HTTP 503 maintenance page matching Linkten monochrome glass aesthetics."""
    lang = i18n.normalize_lang(lang) or i18n.get_request_lang()
    title = i18n.t('maintenance.title', lang, default='Bakım çalışması · Linkten')
    heading = i18n.t('maintenance.heading', lang, default='Bakım çalışması yapılıyor')
    description = (message or '').strip() or i18n.t(
        'maintenance.desc',
        lang,
        default='Linkten şu an kısa bir güncelleme ve bakım sürecinde. En kısa sürede tekrar erişime açılacak.',
    )
    skip_txt = html.escape(i18n.t('common.skip_to_content', lang))
    home_aria = html.escape(i18n.t('common.linkten_home', lang))
    theme_aria = html.escape(i18n.t('common.switch_to_light_theme', lang))
    refresh_lbl = html.escape(i18n.t('maintenance.refresh_btn', lang, default='Sayfayı yenile'))
    eta_lbl = html.escape(i18n.t('maintenance.eta_label', lang, default='Tahmini dönüş:'))
    status_lbl = html.escape(i18n.t('maintenance.status_label', lang, default='Bakım modu'))
    foot_aria = html.escape(i18n.t('profile_view.footer_links', lang))
    priv_lbl = html.escape(i18n.t('common.privacy', lang))
    terms_lbl = html.escape(i18n.t('common.terms_of_service', lang))
    supp_lbl = html.escape(i18n.t('common.support', lang))
    emblem_svg = _STATUS_EMBLEMS['maintenance']

    eta_clean = (eta or '').strip()
    eta_html = (
        f'\n      <div class="status-eta-pill">'
        f'<svg viewBox="0 0 24 24" width="14" height="14" aria-hidden="true">'
        f'<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>'
        f'</svg>'
        f'<span>{eta_lbl}</span><strong>{html.escape(eta_clean)}</strong>'
        f'</div>'
        if eta_clean else ''
    )

    prefix = str(base_href or '/').rstrip('/')
    if prefix.startswith('//') or '://' in prefix:
        prefix = ''
    elif prefix and not prefix.startswith('/'):
        prefix = '/' + prefix
    safe_prefix = html.escape(prefix)
    root_link = html.escape((prefix + '/') if prefix else '/')
    raw = f"""<!doctype html>
<html lang="{html.escape(lang)}">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="robots" content="noindex, nofollow">
  <meta name="theme-color" content="#08090b">
  <title>{html.escape(title)}</title>
  <link rel="icon" type="image/svg+xml" href="{safe_prefix}/static/linkten.svg?v={SVG_VERSION}">
  <script src="{safe_prefix}/static/i18n.js?v={I18N_VERSION}"></script>
  <script src="{safe_prefix}/static/theme.js?v={THEME_VERSION}"></script>
  <link rel="stylesheet" href="{safe_prefix}/static/style.css?v={STYLE_VERSION}">
  <link rel="stylesheet" href="{safe_prefix}/static/mobile.css?v={MOBILE_VERSION}">
</head>
<body class="status-page maintenance-page">
  <div class="ambient" aria-hidden="true">
    <div class="ambient-halo"></div>
    <div class="ambient-arc"></div>
  </div>
  <a class="skip-link" href="#main">{skip_txt}</a>
  <header>
    <a class="brand" href="{root_link}" aria-label="{home_aria}">
      <img src="{safe_prefix}/static/linkten.svg?v={SVG_VERSION}" width="36" height="36" alt="">Linkten
    </a>
    <div class="header-right">
      <button class="quiet theme-toggle" type="button" data-theme-toggle aria-label="{theme_aria}" title="{theme_aria}">
        <svg class="icon-sun" viewBox="0 0 24 24" width="17" height="17" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M4.93 4.93l1.41 1.41m11.32 11.32 1.41 1.41M2 12h2m16 0h2M4.93 19.07l1.41-1.41m11.32-11.32 1.41-1.41"/></svg>
        <svg class="icon-moon" viewBox="0 0 24 24" width="17" height="17" aria-hidden="true"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8Z"/></svg>
      </button>
    </div>
  </header>
  <main id="main" class="status-main">
    <section class="glass not-found-card maintenance-card" aria-labelledby="maintenanceTitle">
      <div class="status-emblem is-maintenance" aria-hidden="true">{emblem_svg}</div>
      <h1 id="maintenanceTitle">{html.escape(heading)}</h1>
      <p class="intro">{html.escape(description)}</p>{eta_html}
      <div class="not-found-actions">
        <a class="button" href=""><svg class="status-refresh" viewBox="0 0 24 24" width="15" height="15" aria-hidden="true"><path d="M21 12a9 9 0 1 1-2.64-6.36L21 8m0-5v5h-5" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg><span>{refresh_lbl}</span></a>
      </div>
      <div class="status-code-meta" role="status">
        <span class="status-code-dot is-maintenance" aria-hidden="true"></span>
        <span>HTTP 503 · {status_lbl}</span>
      </div>
    </section>
  </main>
  <footer>
    <span class="footer-brand">Linkten</span>
    <div class="footer-center">
      <nav class="footer-links" aria-label="{foot_aria}">
        <a href="{root_link}gizlilik">{priv_lbl}</a>
        <a href="{root_link}kullanim-sartlari">{terms_lbl}</a>
        <a href="{root_link}destek">{supp_lbl}</a>
      </nav>
    </div>
  </footer>
</body>
</html>"""
    return i18n.inject_html_bundle(raw, lang)
