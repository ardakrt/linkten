"""Public and preview HTML rendering for /@<username> social profile pages."""
import html
import os
from datetime import datetime, timezone

from flask import has_request_context, request

DEFAULT_ORIGIN = os.environ.get('PUBLIC_ORIGIN', 'https://linkten.app').rstrip('/')
STYLE_VERSION = '111'
THEME_VERSION = '37'
SVG_VERSION = '1'
PUBLIC_JS_VERSION = '2'

_MONTHS_TR = (
    'Ocak', 'Şubat', 'Mart', 'Nisan', 'Mayıs', 'Haziran',
    'Temmuz', 'Ağustos', 'Eylül', 'Ekim', 'Kasım', 'Aralık',
)


def _origin():
    if has_request_context() and request.host:
        return f'{request.scheme}://{request.host}'
    return os.environ.get('APP_ORIGIN', '').strip().rstrip('/') or DEFAULT_ORIGIN


def _format_joined_month(ts):
    if not ts:
        return ''
    dt = datetime.fromtimestamp(float(ts), tz=timezone.utc)
    return f'{_MONTHS_TR[dt.month - 1]} {dt.year}'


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


def _stats_section_html(stats):
    if not stats:
        return ''
    total = int(stats.get('total_downloads') or 0)
    total_bytes = _format_bytes(stats.get('total_bytes') or 0)
    d30 = int(stats.get('downloads_30d') or 0)
    active_days = int(stats.get('active_days_30d') or 0)
    streak = int(stats.get('streak_days') or 0)
    platforms = stats.get('platforms') or []
    top_platform = html.escape(platforms[0]['platform']) if platforms else '—'
    top_share = f"%{platforms[0]['share']} pay" if platforms else 'Henüz kayıt yok'

    video_c = int(stats.get('video_count') or 0)
    audio_c = int(stats.get('audio_count') or 0)
    image_c = int(stats.get('image_count') or 0)
    mix_total = max(1, video_c + audio_c + image_c)
    v_pct = round(video_c * 100 / mix_total)
    a_pct = round(audio_c * 100 / mix_total)
    i_pct = max(0, 100 - v_pct - a_pct) if total else 0

    daily = stats.get('daily_14d') or []
    max_day = max((int(d.get('count') or 0) for d in daily), default=0)
    bars_html = ''.join(
        f'<span class="spark-bar{" is-peak" if max_day and d["count"] == max_day else ""}" '
        f'style="height:{max(14, round(int(d["count"]) * 100 / max_day)) if max_day and d["count"] else 10}%" '
        f'title="{html.escape(d["label"])}: {int(d["count"])} indirme"></span>'
        for d in daily
    )

    plat_chips = ''.join(
        f'<div class="social-plat-row">'
        f'<span class="social-plat-name">{html.escape(str(p["platform"]))}</span>'
        f'<span class="social-plat-track"><span class="social-plat-fill" style="width:{max(6, int(p["share"]))}%"></span></span>'
        f'<span class="social-plat-pct">%{int(p["share"])}</span>'
        f'</div>'
        for p in platforms[:4]
    ) or '<p class="hint">Henüz platform verisi birikmedi.</p>'

    mix_bar = (
        f'<div class="mix-bar" role="img" aria-label="Medya dağılımı: Video %{v_pct}, Ses %{a_pct}, Görsel %{i_pct}">'
        + (f'<span class="mix-seg mix-video" style="width:{v_pct}%"></span>' if v_pct else '')
        + (f'<span class="mix-seg mix-audio" style="width:{a_pct}%"></span>' if a_pct else '')
        + (f'<span class="mix-seg mix-image" style="width:{i_pct}%"></span>' if i_pct else '')
        + '</div>'
    ) if total else '<div class="mix-bar is-empty"></div>'

    streak_label = f'{streak} gün seri' if streak > 0 else f'{active_days} aktif gün'
    return f"""    <section class="social-stats-grid" aria-label="Herkese açık aktivite özeti">
      <article class="glass social-stat-tile">
        <span class="social-stat-label">Toplam İndirme</span>
        <strong class="social-stat-value">{total}</strong>
        <span class="hint">Son 30 günde {d30}</span>
      </article>
      <article class="glass social-stat-tile">
        <span class="social-stat-label">Arşiv Hacmi</span>
        <strong class="social-stat-value">{html.escape(total_bytes)}</strong>
        <span class="hint">Toplam medya boyutu</span>
      </article>
      <article class="glass social-stat-tile">
        <span class="social-stat-label">Favori Kaynak</span>
        <strong class="social-stat-value">{top_platform}</strong>
        <span class="hint">{html.escape(top_share)}</span>
      </article>
      <article class="glass social-stat-tile">
        <span class="social-stat-label">Aktivite Ritmi</span>
        <strong class="social-stat-value">{html.escape(streak_label)}</strong>
        <span class="hint">Son 30 günde {active_days} gün</span>
      </article>
    </section>

    <section class="social-insights-grid" aria-label="Platform ve tempo özeti">
      <article class="glass social-insight-card">
        <div class="social-insight-head">
          <h2>Platform dağılımı</h2>
          <span class="hint">En sık kullanılanlar</span>
        </div>
        <div class="social-plat-list">{plat_chips}</div>
      </article>
      <article class="glass social-insight-card">
        <div class="social-insight-head">
          <h2>14 günlük ritim &amp; format</h2>
          <span class="hint">Video %{v_pct} · Ses %{a_pct} · Görsel %{i_pct}</span>
        </div>
        <div class="social-sparkline" aria-label="Son 14 gün indirme yoğunluğu">{bars_html}</div>
        {mix_bar}
      </article>
    </section>"""


def render_public_profile(profile, *, is_owner=False, is_public=False):
    """Render an escaped server-side social profile page with zero private data."""
    username = str(profile['username'])
    display_name = str(profile.get('display_name') or '').strip()
    title_name = display_name or ('@' + username)
    bio = str(profile.get('bio') or '').strip()
    avatar_version = int(profile.get('avatar_version') or 0)
    stats = profile.get('stats')
    origin = _origin()

    page_title = html.escape(f'{title_name} (@{username}) · Linkten')
    og_desc_parts = [bio] if bio else [f'Linkten üzerinde @{username} profili.']
    if stats and int(stats.get('total_downloads') or 0) > 0:
        og_desc_parts.append(f"{int(stats['total_downloads'])} medya kaydı")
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
        og_image = html.escape(f'{origin}/static/og-cover.jpg?v=3')
        og_image_type = 'image/jpeg'
        og_image_w = '1200'
        og_image_h = '630'
        twitter_card = 'summary_large_image'

    joined_label = _format_joined_month(profile.get('created'))
    meta_badge = 'Herkese açık profil' if is_public else 'Gizli profil · Önizleme'
    preview_banner = ''
    if is_owner and not is_public:
        preview_banner = """    <div class="glass public-preview-banner" role="status">
      <div class="public-preview-copy">
        <strong>Önizleme modu</strong>
        <span>Profilin şu an gizli; bu sayfayı yalnızca sen görebiliyorsun.</span>
      </div>
      <a class="quiet" href="ayarlar#hesap">Gizlilik ayarını değiştir</a>
    </div>"""

    og_meta = ''
    if is_public:
        og_meta = f"""  <meta name="description" content="{og_desc}">
  <meta property="og:type" content="profile">
  <meta property="og:locale" content="tr_TR">
  <meta property="og:site_name" content="Linkten">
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
"""

    header_links = (
        '<a class="quiet" href="profil">Profilime dön</a>'
        if is_owner else
        '<a class="quiet" href="./">Uygulamaya dön</a>'
    )
    owner_edit = '<a class="quiet" href="ayarlar#hesap">Profili düzenle</a>' if is_owner else ''
    stats_html = _stats_section_html(stats)

    return f"""<!doctype html>
<html lang="tr">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="robots" content="noindex, nofollow">
  <meta name="theme-color" content="#08090b">
  <title>{page_title}</title>
{og_meta}  <link rel="icon" type="image/svg+xml" href="static/linkten.svg?v={SVG_VERSION}">
  <script src="static/theme.js?v={THEME_VERSION}"></script>
  <link rel="stylesheet" href="static/style.css?v={STYLE_VERSION}">
  <script src="static/public-profile.js?v={PUBLIC_JS_VERSION}" defer></script>
</head>
<body class="public-profile-page">
  <div class="ambient" aria-hidden="true">
    <div class="ambient-halo"></div>
    <div class="ambient-arc"></div>
  </div>
  <a class="skip-link" href="#main">İçeriğe geç</a>
  <header>
    <a class="brand" href="./" aria-label="Linkten ana sayfa">
      <img src="static/linkten.svg?v={SVG_VERSION}" width="36" height="36" alt="">Linkten
    </a>
    <div class="header-right">
      <button class="quiet theme-toggle" type="button" data-theme-toggle aria-label="Açık temaya geç" title="Açık temaya geç">
        <svg class="icon-sun" viewBox="0 0 24 24" width="17" height="17" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M4.93 4.93l1.41 1.41m11.32 11.32 1.41 1.41M2 12h2m16 0h2M4.93 19.07l1.41-1.41m11.32-11.32 1.41-1.41"/></svg>
        <svg class="icon-moon" viewBox="0 0 24 24" width="17" height="17" aria-hidden="true"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8Z"/></svg>
      </button>
      <nav class="header-actions" aria-label="Profil gezinme">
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
            <button id="publicShareBtn" class="quiet" type="button" data-label="Bağlantıyı paylaş">Bağlantıyı paylaş</button>
            {owner_edit}
            <a class="button" href="./">Linkten’ı aç</a>
          </div>
        </div>
        <div class="social-identity">
          <div class="social-name-row">
            <h1 id="publicProfileName">{html.escape(title_name)}</h1>
          </div>
          <p class="social-handle">@{html.escape(username)}</p>
{_bio_html(bio)}
          <div class="social-meta-row">
            <span>{html.escape(joined_label)} tarihinden beri üye</span>
            <span aria-hidden="true">·</span>
            <span>Linkten Profili</span>
          </div>
        </div>
      </div>
    </section>
{stats_html}
  </main>
  <footer>
    <span class="footer-brand">Linkten</span>
    <nav class="footer-links" aria-label="Alt bağlantılar">
      <a href="./">Linkten</a>
      <a href="gizlilik">Gizlilik</a>
      <a href="kullanim-sartlari">Kullanım Şartları</a>
    </nav>
  </footer>
</body>
</html>"""


def render_not_found(
    title='Profil bulunamadı · Linkten',
    heading='Profil gizli veya bulunamadı',
    description='Bu kullanıcı adı henüz alınmamış olabilir ya da hesap sahibi profilini yalnızca kendisine açık tutuyor.',
    base_href='/',
):
    """Return a branded Turkish 404 page matching Linkten aesthetics."""
    prefix = str(base_href or '/').rstrip('/')
    if prefix and not prefix.startswith('/'):
        prefix = '/' + prefix
    safe_prefix = html.escape(prefix)
    root_link = html.escape((prefix + '/') if prefix else '/')
    return f"""<!doctype html>
<html lang="tr">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="robots" content="noindex, nofollow">
  <meta name="theme-color" content="#08090b">
  <title>{html.escape(title)}</title>
  <link rel="icon" type="image/svg+xml" href="{safe_prefix}/static/linkten.svg?v={SVG_VERSION}">
  <script src="{safe_prefix}/static/theme.js?v={THEME_VERSION}"></script>
  <link rel="stylesheet" href="{safe_prefix}/static/style.css?v={STYLE_VERSION}">
</head>
<body class="public-profile-page">
  <div class="ambient" aria-hidden="true">
    <div class="ambient-halo"></div>
    <div class="ambient-arc"></div>
  </div>
  <a class="skip-link" href="#main">İçeriğe geç</a>
  <header>
    <a class="brand" href="{root_link}" aria-label="Linkten ana sayfa">
      <img src="{safe_prefix}/static/linkten.svg?v={SVG_VERSION}" width="36" height="36" alt="">Linkten
    </a>
    <div class="header-right">
      <button class="quiet theme-toggle" type="button" data-theme-toggle aria-label="Açık temaya geç" title="Açık temaya geç">
        <svg class="icon-sun" viewBox="0 0 24 24" width="17" height="17" aria-hidden="true"><circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M4.93 4.93l1.41 1.41m11.32 11.32 1.41 1.41M2 12h2m16 0h2M4.93 19.07l1.41-1.41m11.32-11.32 1.41-1.41"/></svg>
        <svg class="icon-moon" viewBox="0 0 24 24" width="17" height="17" aria-hidden="true"><path d="M21 12.8A9 9 0 1 1 11.2 3a7 7 0 0 0 9.8 9.8Z"/></svg>
      </button>
      <a class="quiet" href="{root_link}">Uygulamaya dön</a>
    </div>
  </header>
  <main id="main" tabindex="-1" class="public-profile-main">
    <section class="glass public-profile-card public-profile-missing" aria-labelledby="missingTitle">
      <h1 id="missingTitle">{html.escape(heading)}</h1>
      <p class="hint">{html.escape(description)}</p>
      <div class="public-profile-actions">
        <a class="button" href="{root_link}">Ana sayfaya dön</a>
      </div>
    </section>
  </main>
</body>
</html>"""
