"""Multi-language SEO metadata, canonical/hreflang helpers, JSON-LD schemas, and sitemap builder."""
import html as _html
import json
import os
import re

from . import i18n
from . import landing_pages

PUBLIC_ORIGIN = 'https://linkten.app'
SITEMAP_LASTMOD = '2026-12-04'
INDEXNOW_KEY = os.environ.get('INDEXNOW_KEY', '4e8c9a1f7b2d6053c8e4a91b3f6d207a').strip() or '4e8c9a1f7b2d6053c8e4a91b3f6d207a'
_TAG_RE = re.compile(r'<[^>]+>')
_WS_RE = re.compile(r'\s+')

_HOME_FEATURES = {
    'tr': [
        '14 platformdan video, ses ve fotoğraf indirme (YouTube, YouTube Music, Instagram, TikTok, X, Spotify ve daha fazlası)',
        'MP4, MP3, M4A, Opus ve kayıpsız FLAC çıktı seçenekleri',
        'Bölüm destekli görsel kırpma ve altyazı indirme',
        'Chrome eklentisi ve iOS Kestirme entegrasyonu',
    ],
    'en': [
        'Video, audio, and photo downloads from 14 platforms (YouTube, YouTube Music, Instagram, TikTok, X, Spotify, and more)',
        'MP4, MP3, M4A, Opus, and lossless FLAC output formats',
        'Visual clip trimming with chapters and subtitle downloads',
        'Chrome extension and iOS Shortcut integration',
    ],
    'de': [
        'Video-, Audio- und Foto-Downloads von 14 Plattformen (YouTube, YouTube Music, Instagram, TikTok, X, Spotify und mehr)',
        'MP4, MP3, M4A, Opus und verlustfreies FLAC',
        'Visuelles Zuschneiden mit Kapiteln und Untertiteln',
        'Chrome-Erweiterung und iOS-Kurzbefehl',
    ],
    'es': [
        'Descargas de video, audio y fotos desde 14 plataformas (YouTube, YouTube Music, Instagram, TikTok, X, Spotify y más)',
        'Formatos MP4, MP3, M4A, Opus y FLAC sin pérdida',
        'Recorte visual con capítulos y descarga de subtítulos',
        'Extensión de Chrome y Atajo de iOS',
    ],
    'fr': [
        'Téléchargement vidéo, audio et photo depuis 14 plateformes (YouTube, YouTube Music, Instagram, TikTok, X, Spotify et plus)',
        'Formats MP4, MP3, M4A, Opus et FLAC sans perte',
        'Découpe visuelle avec chapitres et sous-titres',
        'Extension Chrome et Raccourci iOS',
    ],
    'pt': [
        'Download de vídeo, áudio e fotos de 14 plataformas (YouTube, YouTube Music, Instagram, TikTok, X, Spotify e mais)',
        'Formatos MP4, MP3, M4A, Opus e FLAC sem perdas',
        'Corte visual com capítulos e download de legendas',
        'Extensão do Chrome e Atalho do iOS',
    ],
}


def _clean_slug(slug: str) -> str:
    return str(slug or '').strip().strip('/')


def page_url_for(slug: str, lang: str | None = None) -> str:
    clean_slug = _clean_slug(slug)
    base = f'{PUBLIC_ORIGIN}/' if not clean_slug else f'{PUBLIC_ORIGIN}/{clean_slug}'
    norm = i18n.normalize_lang(lang)
    if norm and norm != i18n.DEFAULT_LANG:
        return f'{base}?lang={norm}'
    return base


def canonical_url_for(slug: str, explicit_lang: str | None = None) -> str:
    norm = i18n.normalize_lang(explicit_lang)
    return page_url_for(slug, norm)


def hreflang_links_html(slug: str) -> str:
    codes = i18n.supported_codes()
    lines = [f'  <link rel="alternate" hreflang="x-default" href="{_html.escape(page_url_for(slug))}">']
    for code in codes:
        href = page_url_for(slug, code)
        lines.append(f'  <link rel="alternate" hreflang="{_html.escape(code)}" href="{_html.escape(href)}">')
    return '\n'.join(lines)


def og_locale_alternates_html(active_lang: str) -> str:
    clean = i18n.normalize_lang(active_lang) or i18n.DEFAULT_LANG
    lines = []
    for item in i18n.supported_languages():
        if item['code'] == clean:
            continue
        loc = item.get('og_locale')
        if loc:
            lines.append(f'  <meta property="og:locale:alternate" content="{_html.escape(loc)}">')
    return '\n'.join(lines)


def _jsonld_script(data: dict) -> str:
    raw = (
        json.dumps(data, ensure_ascii=False, separators=(',', ':'))
        .replace('&', r'\u0026')
        .replace('<', r'\u003c')
        .replace('>', r'\u003e')
    )
    return f'  <script type="application/ld+json">{raw}</script>'


def home_jsonld_tag(lang: str, canonical: str, description: str) -> str:
    clean = i18n.normalize_lang(lang) or i18n.DEFAULT_LANG
    graph = [
        {
            '@type': 'WebSite',
            '@id': f'{PUBLIC_ORIGIN}/#website',
            'name': 'Linkten',
            'alternateName': 'Linkten App',
            'url': f'{PUBLIC_ORIGIN}/',
            'inLanguage': list(i18n.supported_codes()),
        },
        {
            '@type': 'WebApplication',
            '@id': f'{PUBLIC_ORIGIN}/#app',
            'name': 'Linkten',
            'url': canonical,
            'applicationCategory': 'MultimediaApplication',
            'operatingSystem': 'Web, iOS, Android, Windows, macOS',
            'browserRequirements': 'Requires JavaScript',
            'inLanguage': clean,
            'description': description,
            'image': f'{PUBLIC_ORIGIN}/static/og-cover.jpg',
            'offers': {
                '@type': 'Offer',
                'price': '0',
                'priceCurrency': 'USD',
            },
            'featureList': _HOME_FEATURES.get(clean) or _HOME_FEATURES['en'],
            'publisher': {'@id': f'{PUBLIC_ORIGIN}/#org'},
        },
        {
            '@type': 'Organization',
            '@id': f'{PUBLIC_ORIGIN}/#org',
            'name': 'Linkten',
            'url': f'{PUBLIC_ORIGIN}/',
            'logo': f'{PUBLIC_ORIGIN}/static/icon-512.png',
            'contactPoint': {
                '@type': 'ContactPoint',
                'contactType': 'customer support',
                'email': 'destek@linkten.app',
                'url': f'{PUBLIC_ORIGIN}/destek',
                'availableLanguage': list(i18n.supported_codes()),
            },
        },
    ]
    return _jsonld_script({'@context': 'https://schema.org', '@graph': graph})


def _plain_text(fragment: str) -> str:
    text = _TAG_RE.sub(' ', str(fragment or ''))
    text = _html.unescape(text)
    return _WS_RE.sub(' ', text).strip()


def legal_jsonld_tag(
    *,
    slug: str,
    title: str,
    description: str,
    lang: str,
    canonical: str,
    faqs=None,
    contact: str = 'destek@linkten.app',
) -> str:
    clean = i18n.normalize_lang(lang) or i18n.DEFAULT_LANG
    graph = [
        {
            '@type': 'WebPage',
            '@id': f'{canonical}#webpage',
            'name': f'{title} · Linkten',
            'description': description,
            'url': canonical,
            'inLanguage': clean,
            'isPartOf': {'@id': f'{PUBLIC_ORIGIN}/#website'},
        },
        {
            '@type': 'BreadcrumbList',
            'itemListElement': [
                {
                    '@type': 'ListItem',
                    'position': 1,
                    'name': 'Linkten',
                    'item': f'{PUBLIC_ORIGIN}/',
                },
                {
                    '@type': 'ListItem',
                    'position': 2,
                    'name': title,
                    'item': canonical,
                },
            ],
        },
    ]
    if faqs:
        entities = []
        for question, answer_html in faqs:
            q_text = _plain_text(question)
            a_text = _plain_text(str(answer_html).replace('{contact}', contact))
            if q_text and a_text:
                entities.append({
                    '@type': 'Question',
                    'name': q_text,
                    'acceptedAnswer': {
                        '@type': 'Answer',
                        'text': a_text,
                    },
                })
        if entities:
            graph.append({
                '@type': 'FAQPage',
                '@id': f'{canonical}#faq',
                'mainEntity': entities,
            })
    return _jsonld_script({'@context': 'https://schema.org', '@graph': graph})


def apply_home_seo(html_text: str, *, lang: str, explicit_lang: str | None = None) -> str:
    """Inject canonical, 6-language hreflang alternates, og:locale:alternate, and JSON-LD into index.html."""
    clean = i18n.normalize_lang(lang) or i18n.DEFAULT_LANG
    canonical = canonical_url_for('', explicit_lang)
    desc = i18n.t(
        'index.view_download_options_for_videos',
        clean,
        default='Video, müzik, fotoğraf ve çalma listeleri için indirme seçeneklerini gör.',
    )
    html_text = html_text.replace(
        '<link rel="canonical" href="https://linkten.app/">',
        f'<link rel="canonical" href="{_html.escape(canonical)}">\n{hreflang_links_html("")}',
        1,
    )
    html_text = html_text.replace(
        '<meta property="og:url" content="https://linkten.app/">',
        f'<meta property="og:url" content="{_html.escape(canonical)}">',
        1,
    )
    alt_locales = og_locale_alternates_html(clean)
    if alt_locales and 'og:locale:alternate' not in html_text:
        html_text = re.sub(
            r'(<meta property="og:locale" content="[^"]+">)',
            r'\1\n' + alt_locales,
            html_text,
            count=1,
        )
    if 'application/ld+json' not in html_text:
        jsonld = home_jsonld_tag(clean, canonical, desc)
        if '<!-- akis-home-data -->' in html_text:
            html_text = html_text.replace('<!-- akis-home-data -->', f'{jsonld}\n  <!-- akis-home-data -->', 1)
        elif '</head>' in html_text:
            html_text = html_text.replace('</head>', f'{jsonld}\n</head>', 1)
    return html_text


def landing_jsonld_tag(*, slug: str, lang: str, canonical: str) -> str:
    clean = i18n.normalize_lang(lang) or i18n.DEFAULT_LANG
    data = landing_pages.get_landing_copy(slug, clean)
    if not data:
        return ''
    graph = [
        {
            '@type': 'WebApplication',
            '@id': f'{canonical}#app',
            'name': f'Linkten — {data["platform"]}',
            'url': canonical,
            'applicationCategory': 'MultimediaApplication',
            'operatingSystem': 'Web, iOS, Android, Windows, macOS',
            'browserRequirements': 'Requires JavaScript',
            'inLanguage': clean,
            'description': data['desc'],
            'image': f'{PUBLIC_ORIGIN}/static/og-cover.jpg',
            'offers': {
                '@type': 'Offer',
                'price': '0',
                'priceCurrency': 'USD',
            },
            'publisher': {'@id': f'{PUBLIC_ORIGIN}/#org'},
        },
        {
            '@type': 'BreadcrumbList',
            'itemListElement': [
                {
                    '@type': 'ListItem',
                    'position': 1,
                    'name': 'Linkten',
                    'item': f'{PUBLIC_ORIGIN}/',
                },
                {
                    '@type': 'ListItem',
                    'position': 2,
                    'name': data['h1'].rstrip('.'),
                    'item': canonical,
                },
            ],
        },
        {
            '@type': 'FAQPage',
            '@id': f'{canonical}#faq',
            'mainEntity': [
                {
                    '@type': 'Question',
                    'name': q,
                    'acceptedAnswer': {'@type': 'Answer', 'text': a},
                }
                for q, a in data['faqs']
            ],
        },
    ]
    return _jsonld_script({'@context': 'https://schema.org', '@graph': graph})


def apply_landing_seo(html_text: str, *, slug: str, lang: str, explicit_lang: str | None = None) -> str:
    """Apply platform landing copy, canonical, 6-language hreflang, og:locale:alternate, and JSON-LD."""
    clean = i18n.normalize_lang(lang) or i18n.DEFAULT_LANG
    canonical = canonical_url_for(slug, explicit_lang)
    html_text = landing_pages.transform_landing_html(html_text, slug=slug, lang=clean)
    html_text = html_text.replace(
        '<link rel="canonical" href="https://linkten.app/">',
        f'<link rel="canonical" href="{_html.escape(canonical)}">\n{hreflang_links_html(slug)}',
        1,
    )
    html_text = html_text.replace(
        '<meta property="og:url" content="https://linkten.app/">',
        f'<meta property="og:url" content="{_html.escape(canonical)}">',
        1,
    )
    alt_locales = og_locale_alternates_html(clean)
    if alt_locales and 'og:locale:alternate' not in html_text:
        html_text = re.sub(
            r'(<meta property="og:locale" content="[^"]+">)',
            r'\1\n' + alt_locales,
            html_text,
            count=1,
        )
    if 'application/ld+json' not in html_text:
        jsonld = landing_jsonld_tag(slug=slug, lang=clean, canonical=canonical)
        if jsonld:
            if '<!-- akis-home-data -->' in html_text:
                html_text = html_text.replace('<!-- akis-home-data -->', f'{jsonld}\n  <!-- akis-home-data -->', 1)
            elif '</head>' in html_text:
                html_text = html_text.replace('</head>', f'{jsonld}\n</head>', 1)
    return html_text


def all_sitemap_urls() -> list[str]:
    codes = i18n.supported_codes()
    urls: list[str] = []
    for code in codes:
        urls.append(page_url_for('', code))
    for slug in landing_pages.landing_slugs():
        for code in codes:
            urls.append(page_url_for(slug, code))
    for slug in ('destek', 'gizlilik', 'kullanim-sartlari'):
        urls.append(page_url_for(slug))
    return urls


def build_sitemap_xml(lastmod: str = SITEMAP_LASTMOD) -> str:
    codes = i18n.supported_codes()

    def _alt_lines(slug: str) -> str:
        out = [f'    <xhtml:link rel="alternate" hreflang="x-default" href="{page_url_for(slug)}"/>']
        for code in codes:
            out.append(f'    <xhtml:link rel="alternate" hreflang="{code}" href="{page_url_for(slug, code)}"/>')
        return '\n'.join(out)

    entries = []
    home_alts = _alt_lines('')
    for code in codes:
        loc = page_url_for('', code)
        prio = '1.0' if code == i18n.DEFAULT_LANG else '0.9'
        entries.append(
            f'  <url>\n'
            f'    <loc>{loc}</loc>\n'
            f'{home_alts}\n'
            f'    <lastmod>{lastmod}</lastmod>\n'
            f'    <changefreq>weekly</changefreq>\n'
            f'    <priority>{prio}</priority>\n'
            f'  </url>'
        )

    for slug in landing_pages.landing_slugs():
        slug_alts = _alt_lines(slug)
        for code in codes:
            loc = page_url_for(slug, code)
            prio = '0.8' if code == i18n.DEFAULT_LANG else '0.7'
            entries.append(
                f'  <url>\n'
                f'    <loc>{loc}</loc>\n'
                f'{slug_alts}\n'
                f'    <lastmod>{lastmod}</lastmod>\n'
                f'    <changefreq>weekly</changefreq>\n'
                f'    <priority>{prio}</priority>\n'
                f'  </url>'
            )

    for slug, prio in (('destek', '0.7'), ('gizlilik', '0.5'), ('kullanim-sartlari', '0.5')):
        alts = _alt_lines(slug)
        entries.append(
            f'  <url>\n'
            f'    <loc>{page_url_for(slug)}</loc>\n'
            f'{alts}\n'
            f'    <lastmod>{lastmod}</lastmod>\n'
            f'    <changefreq>monthly</changefreq>\n'
            f'    <priority>{prio}</priority>\n'
            f'  </url>'
        )

    body = '\n'.join(entries)
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"\n'
        '        xmlns:xhtml="http://www.w3.org/1999/xhtml">\n'
        f'{body}\n'
        '</urlset>\n'
    )
