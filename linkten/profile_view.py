"""Public and preview HTML rendering for /@<username> social profile pages."""
import html
import os
from datetime import datetime, timezone

from flask import has_request_context, request

from . import i18n, seo

DEFAULT_ORIGIN = seo.PUBLIC_ORIGIN.rstrip('/')
STYLE_VERSION = '5512136'
THEME_VERSION = '7419219'
I18N_VERSION = '2626874'
SVG_VERSION = '1442673'
PUBLIC_JS_VERSION = '2035265'
MOBILE_VERSION = '9571504'

_MONTHS = {
    'tr': ('Ocak', 'Şubat', 'Mart', 'Nisan', 'Mayıs', 'Haziran', 'Temmuz', 'Ağustos', 'Eylül', 'Ekim', 'Kasım', 'Aralık'),
    'en': ('January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'),
}


def _origin():
    return seo.PUBLIC_ORIGIN.rstrip('/')


def _format_joined_month(ts, lang='tr'):
    if not ts:
        return ''
    dt = datetime.fromtimestamp(float(ts), tz=timezone.utc)
    months_str = i18n.t('profile_view.months', lang, default='')
    months = [m.strip() for m in months_str.split(',') if m.strip()]
    if len(months) == 12:
        return f'{months[dt.month - 1]} {dt.year}'
    return f'{dt.month:02d}/{dt.year}'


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
    return '<p class="social-bio">' + escaped.replace('\n', '<br>') + '</p>'


def _stats_section_html(stats, lang='tr'):
    if not stats:
        return ''
    total = int(stats.get('total_downloads') or 0)
    total_bytes = _format_bytes(stats.get('total_bytes') or 0)
    d30 = int(stats.get('downloads_30d') or 0)
    active_days = int(stats.get('active_days_30d') or 0)
    streak = int(stats.get('streak_days') or 0)
    platforms = stats.get('platforms') or []
    top_platform = html.escape(platforms[0]['platform']) if platforms else '—'
    if platforms:
        top_share = i18n.t('profile_view.top_share', lang, share=platforms[0]['share'])
    else:
        top_share = i18n.t('profile_view.no_records', lang)

    video_c = int(stats.get('video_count') or 0)
    audio_c = int(stats.get('audio_count') or 0)
    image_c = int(stats.get('image_count') or 0)
    mix_total = max(1, video_c + audio_c + image_c)
    v_pct = round(video_c * 100 / mix_total)
    a_pct = round(audio_c * 100 / mix_total)
    i_pct = max(0, 100 - v_pct - a_pct) if total else 0

    daily = stats.get('daily_14d') or []
    max_day = max((int(d.get('count') or 0) for d in daily), default=0)
    unit_dl = i18n.t('profile_view.unit_downloads', lang)
    bars_html = ''.join(
        f'<span class="spark-bar{" is-peak" if max_day and d["count"] == max_day else ""}" '
        f'style="height:{(100 if int(d["count"]) == max_day else max(18, round(18 + 82 * ((int(d["count"]) / max_day) ** 0.5)))) if max_day and d["count"] else 8}%" '
        f'title="{html.escape(d["label"])}: {int(d["count"])} {html.escape(unit_dl)}"></span>'
        for d in daily
    )

    no_plat_txt = html.escape(i18n.t('profile_view.no_platform_data', lang))
    plat_chips = ''.join(
        f'<div class="social-plat-row">'
        f'<span class="social-plat-name">{html.escape(str(p["platform"]))}</span>'
        f'<span class="social-plat-track"><span class="social-plat-fill" style="width:{max(6, int(p["share"]))}%"></span></span>'
        f'<span class="social-plat-pct">{int(p["share"])}%</span>'
        f'</div>'
        for p in platforms[:4]
    ) or f'<p class="hint">{no_plat_txt}</p>'

    mix_aria = html.escape(i18n.t('profile_view.mix_aria', lang, v=v_pct, a=a_pct, i=i_pct))
    mix_bar = (
        f'<div class="mix-bar" role="img" aria-label="{mix_aria}">'
        + (f'<span class="mix-seg mix-video" style="width:{v_pct}%"></span>' if v_pct else '')
        + (f'<span class="mix-seg mix-audio" style="width:{a_pct}%"></span>' if a_pct else '')
        + (f'<span class="mix-seg mix-image" style="width:{i_pct}%"></span>' if i_pct else '')
        + '</div>'
    ) if total else '<div class="mix-bar is-empty"></div>'

    streak_label = (
        i18n.t('profile_view.streak_days', lang, n=streak)
        if streak > 0 else
        i18n.t('profile_view.active_days', lang, n=active_days)
    )
    s_aria = html.escape(i18n.t('profile_view.stats_aria', lang))
    s_total_lbl = html.escape(i18n.t('profile_view.total_downloads', lang))
    s_total_sub = html.escape(i18n.t('profile_view.last_30d_count', lang, n=d30))
    s_arch_lbl = html.escape(i18n.t('profile_view.archive_volume', lang))
    s_arch_sub = html.escape(i18n.t('profile_view.total_media_size', lang))
    s_src_lbl = html.escape(i18n.t('profile_view.top_source', lang))
    s_act_lbl = html.escape(i18n.t('profile_view.activity_rhythm', lang))
    s_act_sub = html.escape(i18n.t('profile_view.last_30d_days', lang, n=active_days))
    s_ins_aria = html.escape(i18n.t('profile_view.insights_aria', lang))
    s_plat_h = html.escape(i18n.t('profile_view.platform_breakdown', lang))
    s_plat_sub = html.escape(i18n.t('profile_view.most_used', lang))
    s_pace_h = html.escape(i18n.t('profile_view.pace_title', lang))
    s_pace_sub = html.escape(i18n.t('profile_view.pace_sub', lang, v=v_pct, a=a_pct, i=i_pct))
    s_spark_aria = html.escape(i18n.t('profile_view.spark_aria', lang))

    return f"""    <section class="social-stats-grid" aria-label="{s_aria}">
      <article class="glass social-stat-tile">
        <span class="social-stat-label">{s_total_lbl}</span>
        <strong class="social-stat-value">{total}</strong>
        <span class="hint">{s_total_sub}</span>
      </article>
      <article class="glass social-stat-tile">
        <span class="social-stat-label">{s_arch_lbl}</span>
        <strong class="social-stat-value">{html.escape(total_bytes)}</strong>
        <span class="hint">{s_arch_sub}</span>
      </article>
      <article class="glass social-stat-tile">
        <span class="social-stat-label">{s_src_lbl}</span>
        <strong class="social-stat-value">{top_platform}</strong>
        <span class="hint">{html.escape(top_share)}</span>
      </article>
      <article class="glass social-stat-tile">
        <span class="social-stat-label">{s_act_lbl}</span>
        <strong class="social-stat-value">{html.escape(streak_label)}</strong>
        <span class="hint">{s_act_sub}</span>
      </article>
    </section>

    <section class="social-insights-grid" aria-label="{s_ins_aria}">
      <article class="glass social-insight-card">
        <div class="social-insight-head">
          <h2>{s_plat_h}</h2>
          <span class="hint">{s_plat_sub}</span>
        </div>
        <div class="social-plat-list">{plat_chips}</div>
      </article>
      <article class="glass social-insight-card">
        <div class="social-insight-head">
          <h2>{s_pace_h}</h2>
          <span class="hint">{s_pace_sub}</span>
        </div>
        <div class="social-sparkline" aria-label="{s_spark_aria}">{bars_html}</div>
        {mix_bar}
      </article>
    </section>"""


def render_public_profile(profile, *, is_owner=False, is_public=False, lang=None):
    """Render an escaped server-side social profile page with zero private data."""
    lang = i18n.normalize_lang(lang) or i18n.get_request_lang()
    meta = i18n.lang_meta(lang)
    username = str(profile['username'])
    display_name = str(profile.get('display_name') or '').strip()
    title_name = display_name or ('@' + username)
    bio = str(profile.get('bio') or '').strip()
    avatar_version = int(profile.get('avatar_version') or 0)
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
    og_url = html.escape(f'{origin}/@{username}')

    if avatar_version > 0:
        avatar_rel = html.escape(f'@{username}/avatar?v={avatar_version}')
        avatar_inner = f'<img src="{avatar_rel}" alt="{html.escape(title_name)}">'
        cover_ambient_class = ' has-ambient'
        cover_ambient_html = f'\n        <div class="social-cover-ambient" aria-hidden="true"><img src="{avatar_rel}" alt="" decoding="async"></div>'
        og_image = html.escape(f'{origin}/@{username}/avatar?v={avatar_version}')
        og_image_type = 'image/webp'
        og_image_w = '256'
        og_image_h = '256'
        twitter_card = 'summary'
    else:
        avatar_inner = f'<span>{html.escape(_initial_letter(display_name, username))}</span>'
        cover_ambient_class = ''
        cover_ambient_html = ''
        og_image = html.escape(seo.profile_og_image(lang))
        og_image_type = 'image/jpeg'
        og_image_w = '1200'
        og_image_h = '630'
        twitter_card = 'summary_large_image'

    joined_label = _format_joined_month(profile.get('created'), lang=lang)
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
    owner_edit = f'<a class="quiet" href="ayarlar#hesap">{edit_lbl}</a>' if is_owner else ''
    skip_txt = html.escape(i18n.t('common.skip_to_content', lang))
    home_aria = html.escape(i18n.t('common.linkten_home', lang))
    theme_aria = html.escape(i18n.t('common.switch_to_light_theme', lang))
    nav_aria = html.escape(i18n.t('profile_view.nav_aria', lang))
    share_lbl = html.escape(i18n.t('profile_view.share_link', lang))
    open_lbl = html.escape(i18n.t('profile_view.open_linkten', lang))
    joined_line = html.escape(i18n.t('profile_view.member_since', lang, date=joined_label))
    profile_lbl = html.escape(i18n.t('profile_view.brand_profile', lang))
    foot_aria = html.escape(i18n.t('profile_view.footer_links', lang))
    priv_lbl = html.escape(i18n.t('common.privacy', lang))
    terms_lbl = html.escape(i18n.t('common.terms_of_service', lang))
    supp_lbl = html.escape(i18n.t('common.support', lang))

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

    stats_html = _stats_section_html(stats, lang=lang)
    pref = i18n.normalize_lang_choice(request.cookies.get(i18n.LANG_COOKIE)) if has_request_context() else 'auto'
    footer_lang_html = i18n.footer_lang_select_html(lang, pref)
    raw = f"""<!doctype html>
<html lang="{html.escape(lang)}">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="robots" content="{'index, follow' if is_public else 'noindex, nofollow'}">
  <meta name="theme-color" content="#08090b">
  <title>{page_title}</title>
{og_meta}  <link rel="icon" type="image/svg+xml" href="static/linkten.svg?v={SVG_VERSION}">
  <script src="static/i18n.js?v={I18N_VERSION}"></script>
  <script src="static/theme.js?v={THEME_VERSION}"></script>
  <link rel="stylesheet" href="static/style.css?v={STYLE_VERSION}">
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
  <main id="main" class="public-profile-main">
{preview_banner}
    <section class="glass social-hero-card{' is-plus' if profile.get('is_vip') else ''}" aria-labelledby="publicProfileName">
      <div class="social-cover{cover_ambient_class}">{cover_ambient_html}
        <span class="profile-visibility-pill" data-public="{'true' if is_public else 'false'}">{html.escape(meta_badge)}</span>
        {('<span class="social-cover-watermark" aria-hidden="true"><svg class="plus-mark" viewBox="0 0 24 24" width="11" height="11" aria-hidden="true"><path d="M12 2.5 14.3 9.7 21.5 12 14.3 14.3 12 21.5 9.7 14.3 2.5 12 9.7 9.7Z"/></svg><span>linkten+</span></span>' if profile.get('is_vip') else f'<span class="social-cover-watermark" aria-hidden="true">@{html.escape(username)}</span>')}
      </div>
      <div class="social-hero-body">
        <div class="social-hero-top">
          <div class="social-avatar avatar-frame">{avatar_inner}</div>
          <div class="social-hero-actions">
            <button id="publicShareBtn" class="quiet" type="button" data-label="{share_lbl}">{share_lbl}</button>
            {owner_edit}
            <a class="button" href="./">{open_lbl}</a>
          </div>
        </div>
        <div class="social-identity">
          <div class="social-name-row">
            <h1 id="publicProfileName">{html.escape(title_name)}</h1>
          </div>
          <p class="social-handle">@{html.escape(username)}</p>
{_bio_html(bio)}
          <div class="social-meta-row">
            <span>{joined_line}</span>
            <span aria-hidden="true">·</span>
            <span>{profile_lbl}</span>
          </div>
        </div>
      </div>
    </section>
{stats_html}
  </main>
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
    if prefix and not prefix.startswith('/'):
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
    if prefix and not prefix.startswith('/'):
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
