#!/usr/bin/env python3
"""Stark Monochrome Swiss Editorial OpenGraph Card Generator for Linkten (1200x630).

Zero pill soup, zero colored blobs, zero toy widgets — pure #08090b Linkten restraint.
Renders all 96 localized OG cards in one fast Chromium pass (~15s).
"""
from __future__ import annotations

import argparse
import base64
import html as _html
import io
import sys
import time
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
STATIC_DIR = ROOT / "static"
OG_DIR = STATIC_DIR / "og"

sys.path.insert(0, str(ROOT))
from linkten.landing_pages import LANDING_PAGES  # noqa: E402

LANGS = ("tr", "en", "de", "es", "fr", "pt")

# Official Linkten mark from static/linkten.svg
LINKTEN_LOGO_SVG = (
    '<svg viewBox="0 0 1024 1024" width="38" height="38" aria-hidden="true">'
    '<g transform="scale(1.4124137931034482) translate(1.5 0)">'
    '<rect x="0" y="0" width="722" height="725" rx="196" fill="#FFFFFF"/>'
    '<g transform="translate(-265 -264)" fill="#08090B">'
    '<path d="M 455,485 C 455,430 493,383 546,383 C 581,383 606,410 606,445 '
    'L 606,633 C 606,650 585,656 560,669 C 503,699 455,739 462,784 '
    'C 463,793 465,799 468,805 C 458,790 455,775 455,751 Z"/>'
    '<path d="M 606,646 C 604,681 569,710 538,738 C 510,762 489,787 490,810 '
    'C 492,831 512,846 540,846 L 791,846 C 831,846 862,814 862,777 '
    'C 862,737 830,708 791,708 L 644,708 C 621,708 606,693 606,672 Z"/>'
    '</g></g></svg>'
)

# Official platform vector glyphs matching static/index.html (24x24)
PLATFORM_ICONS: dict[str, str] = {
    "youtube-video-indir": (
        '<path fill="currentColor" d="M23.5 6.2a3 3 0 0 0-2.1-2.1C19.5 3.6 12 3.6 12 3.6s-7.5 0-9.4.5'
        'A3 3 0 0 0 .5 6.2 31 31 0 0 0 0 12a31 31 0 0 0 .5 5.8 3 3 0 0 0 2.1 2.1c1.9.5 9.4.5 9.4.5'
        's7.5 0 9.4-.5a3 3 0 0 0 2.1-2.1A31 31 0 0 0 24 12a31 31 0 0 0-.5-5.8ZM9.6 15.6V8.4l6.3 3.6Z"/>'
    ),
    "youtube-mp3-indir": (
        '<path fill="currentColor" fill-rule="evenodd" d="M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20Zm0 2.9'
        'a7.1 7.1 0 1 0 0 14.2 7.1 7.1 0 0 0 0-14.2Zm0 1.5a5.6 5.6 0 1 0 0 11.2 5.6 5.6 0 0 0 0-11.2Z'
        'm-1.8 2.7L15.1 12l-4.9 2.9Z"/>'
    ),
    "x-video-indir": (
        '<path fill="currentColor" fill-rule="evenodd" d="M18.244 2.25h3.308l-7.227 8.26 8.502 11.24'
        'H16.17l-5.214-6.817L4.99 21.75H1.68l7.73-8.835L1.254 2.25H8.08l4.713 6.231zm-1.161 17.52'
        'h1.833L7.084 4.126H5.117z"/>'
    ),
    "tiktok-video-indir": (
        '<path fill="currentColor" d="M16.6 1c.4 3.2 2.2 5.1 5.4 5.3v4.1a10 10 0 0 1-5.3-1.6v7.7'
        'a7.5 7.5 0 1 1-6.4-7.4v4.2a3.4 3.4 0 1 0 2.3 3.2V1Z"/>'
    ),
    "instagram-video-indir": (
        '<g fill="none" stroke="currentColor" stroke-width="2">'
        '<rect x="3" y="3" width="18" height="18" rx="5"/>'
        '<circle cx="12" cy="12" r="4"/>'
        '</g><circle fill="currentColor" cx="17.5" cy="6.5" r="1.25"/>'
    ),
    "facebook-video-indir": (
        '<path fill="currentColor" d="M22 12a10 10 0 1 0-11.6 9.9v-7h-2.5V12h2.5V9.8c0-2.5 1.5-3.9 3.8-3.9'
        ' 1.1 0 2.2.2 2.2.2v2.4H15c-1.2 0-1.6.8-1.6 1.6V12h2.8l-.4 2.9h-2.4v7A10 10 0 0 0 22 12Z"/>'
    ),
    "spotify-muzik-indir": (
        '<path fill="currentColor" d="M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20Zm4.59 14.42a.62.62 0 0 1-.86.21'
        'c-2.35-1.44-5.31-1.76-8.8-.96a.62.62 0 1 1-.28-1.22c3.81-.87 7.09-.5 9.73 1.11a.62.62 0 0 1 .21.86Z'
        'm1.22-2.72a.78.78 0 0 1-1.07.26c-2.69-1.65-6.79-2.13-9.97-1.17a.78.78 0 1 1-.45-1.49'
        'c3.64-1.1 8.15-.57 11.24 1.33a.78.78 0 0 1 .25 1.07Zm.11-2.84c-3.22-1.91-8.54-2.09-11.62-1.15'
        'a.94.94 0 1 1-.54-1.8c3.53-1.07 9.41-.86 13.12 1.34a.94.94 0 0 1-.96 1.61Z"/>'
    ),
    "reddit-video-indir": (
        '<g fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round">'
        '<ellipse cx="12" cy="14.5" rx="7" ry="5"/>'
        '<path d="M12 9.5 13.4 4.8l3.6.8"/>'
        '<circle cx="18.5" cy="5.8" r="1.35"/>'
        '<path d="M9.6 16.5c1.5.9 3.3.9 4.8 0"/>'
        '</g><circle fill="currentColor" cx="9.6" cy="13.6" r="1.15"/>'
        '<circle fill="currentColor" cx="14.4" cy="13.6" r="1.15"/>'
    ),
    "soundcloud-muzik-indir": (
        '<path fill="currentColor" d="M12.7 6.8a5.2 5.2 0 0 1 5 3.6 3.5 3.5 0 0 1 1.8 6.8H12V6.85'
        'c.23-.03.46-.05.7-.05ZM9.2 8.7h1.4v8.5H9.2V8.7Zm-2.7 2h1.4v6.5H6.5v-6.5Zm-2.7 1.6h1.4v4.9H3.8v-4.9Z'
        'M1.2 14h1.3v3.2H1.2V14Z"/>'
    ),
    "pinterest-indir": (
        '<path fill="currentColor" fill-rule="evenodd" d="M12 2a10 10 0 0 0-3.64 19.31c-.05-.83-.01-1.83.21-2.73'
        'l1.56-6.6s-.39-.77-.39-1.92c0-1.8 1.04-3.14 2.34-3.14 1.1 0 1.64.83 1.64 1.82 0 1.11-.71 2.77-1.07 4.31'
        '-.31 1.29.65 2.34 1.92 2.34 2.3 0 3.85-2.95 3.85-6.45 0-2.66-1.79-4.65-5.05-4.65-3.68 0-5.98 2.75-5.98 5.82'
        ' 0 1.06.31 1.81.8 2.39.22.27.26.37.17.68l-.26 1.04c-.09.33-.35.45-.65.33-1.82-.74-2.67-2.74-2.67-4.98'
        ' 0-3.7 3.12-8.14 9.31-8.14 4.97 0 8.24 3.6 8.24 7.46 0 5.11-2.84 8.93-7.03 8.93-1.41 0-2.73-.76-3.18-1.62'
        'l-.89 3.53c-.32 1.17-.95 2.33-1.51 3.24A10 10 0 1 0 12 2Z"/>'
    ),
    "threads-video-indir": (
        '<g fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round">'
        '<path d="M19.5 11.2c-.3-4.6-3.5-7.4-7.5-7.4C7.3 3.8 4 7.3 4 12s3.3 8.2 8 8.2c3.1 0 5.5-1.3 6.8-3.6"/>'
        '<path d="M15.6 12.3c0 2.1-1.3 3.4-3.3 3.4-1.8 0-3.1-1.2-3.1-2.9 0-1.8 1.3-3 3.2-3 1.5 0 2.6.8 3.1 2.1.3-2.5-.8-4.1-3.3-4.1-1.4 0-2.5.5-3.3 1.3"/>'
        '</g>'
    ),
    "bluesky-video-indir": (
        '<path fill="currentColor" d="M12 10.8C9.8 6.6 5 3.6 3.2 5c-1.5 1.1-.8 5.9.1 7.6.8 1.5 3.1 2.2 5.4 1.9'
        '-2.8.5-5.3 2-3.4 4.9 1.8 2.8 5.2-.3 6.7-3.4 1.5 3.1 4.9 6.2 6.7 3.4 1.9-2.9-.6-4.4-3.4-4.9'
        ' 2.3.3 4.6-.4 5.4-1.9.9-1.7 1.6-6.5.1-7.6-1.8-1.4-6.6 1.6-8.8 5.8Z"/>'
    ),
    "twitch-klip-indir": (
        '<path fill="currentColor" fill-rule="evenodd" d="M4.3 2 3 5.5v13.2h4.6V22l3.3-3.3h2.9l6.2-6.2V2H4.3Z'
        'm14 9.7-2.6 2.6h-4l-2.6 2.6v-2.6H5.7V3.7h12.6v8Zm-5-4.4v4.3h1.7V7.3h-1.7Zm-4.2 0v4.3h1.7V7.3H9.1Z"/>'
    ),
    "vimeo-video-indir": (
        '<path fill="currentColor" d="M21.5 7.4c-.1 2.2-1.6 5.2-4.6 9-3 3.9-5.6 5.8-7.7 5.8-1.3 0-2.4-1.2-3.3-3.6'
        'l-1.8-6.6c-.7-2.4-1.4-3.6-2.2-3.6-.2 0-.8.3-1.8 1L0 8.1c1.2-1 2.3-2 3.4-3C5 3.8 6.2 3.1 7 3'
        'c1.8-.2 2.9 1.1 3.3 3.8.5 3 .8 4.9 1 5.6.5 2.4 1.1 3.6 1.8 3.6.5 0 1.3-.8 2.4-2.5 1.1-1.7 1.6-3 1.7-3.9'
        '.2-1.5-.4-2.2-1.7-2.2-.6 0-1.2.1-1.9.4 1.3-4.1 3.7-6.1 7.3-6 2.6.1 3.9 1.8 3.6 5.6Z"/>'
    ),
    "iphone-video-indir": (
        '<rect x="6.5" y="2.5" width="11" height="19" rx="2.6" fill="none" stroke="currentColor" stroke-width="1.75"/>'
        '<path fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" d="M10.5 5.2h3M11 18.2h2"/>'
    ),
    "youtube-altyazi-indir": (
        '<rect x="2.5" y="4.5" width="19" height="15" rx="2.6" fill="none" stroke="currentColor" stroke-width="1.75"/>'
        '<path fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" d="M6.8 10.2h5.2M14 10.2h3.2M6.8 13.8h3.4M12.2 13.8h5"/>'
    ),
    "youtube-video-kirpma": (
        '<circle cx="6.2" cy="6.8" r="2.6" fill="none" stroke="currentColor" stroke-width="1.75"/>'
        '<circle cx="6.2" cy="17.2" r="2.6" fill="none" stroke="currentColor" stroke-width="1.75"/>'
        '<path fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" d="M8.5 8.2 20 16M8.5 15.8 20 8"/>'
    ),
    "video-gif-yap": (
        '<rect x="3" y="4" width="18" height="16" rx="3" fill="none" stroke="currentColor" stroke-width="1.75"/>'
        '<path fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" d="m10 9 5.5 3L10 15V9Z"/>'
    ),
    "chrome-video-indirme-eklentisi": (
        '<rect x="3" y="4" width="18" height="16" rx="2.8" fill="none" stroke="currentColor" stroke-width="1.75"/>'
        '<path fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" d="M3.5 9h17M7.5 6.5h.01M10.8 6.5h.01"/>'
    ),
    "video-whatsapp-cikartma-yap": (
        '<path fill="none" stroke="currentColor" stroke-width="1.75" stroke-linejoin="round" '
        'd="M5 4h10l5 5v9a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2Z"/>'
        '<path fill="none" stroke="currentColor" stroke-width="1.75" stroke-linejoin="round" d="M15 4v5h5"/>'
        '<path fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" d="M8 14.2c1 1.4 2.4 2.1 4 2.1s3-.7 4-2.1"/>'
    ),
    "tiktok-fotograf-slayt-indir": (
        '<rect x="3" y="5" width="13.5" height="13.5" rx="2.4" fill="none" stroke="currentColor" stroke-width="1.75"/>'
        '<path fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" '
        'd="M7.5 2.8h10.5A2.5 2.5 0 0 1 20.5 5.3v10.5M5.5 15.2l3.2-3.2 2.4 2.2 2.8-2.8 2.6 2.8"/>'
    ),
    "reddit-sesli-video-indir": (
        '<g fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">'
        '<path d="M11 5 6.5 9H3.5a1 1 0 0 0-1 1v4a1 1 0 0 0 1 1h3L11 19V5Z"/>'
        '<path d="M15.2 8.8a4.8 4.8 0 0 1 0 6.4M18 6.2a8.2 8.2 0 0 1 0 11.6"/>'
        '</g>'
    ),
    "instagram-karusel-indir": (
        '<rect x="3" y="4.5" width="14" height="14" rx="2.6" fill="none" stroke="currentColor" stroke-width="1.75"/>'
        '<path fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" '
        'd="M20.5 8v9.2a3.3 3.3 0 0 1-3.3 3.3H8"/>'
        '<circle cx="8" cy="9.2" r="1.3" fill="currentColor"/>'
        '<path fill="none" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round" d="m5.5 15.8 3.2-3.2 2.5 2.4 2.4-2.4 3.2 3.2"/>'
    ),
    "x-gif-indir": (
        '<path fill="currentColor" fill-rule="evenodd" d="M18.244 2.25h3.308l-7.227 8.26 8.502 11.24'
        'H16.17l-5.214-6.817L4.99 21.75H1.68l7.73-8.835L1.254 2.25H8.08l4.713 6.231zm-1.161 17.52'
        'h1.833L7.084 4.126H5.117z"/>'
    ),
}

# Restrained 28px monochrome outline icons for utility/fallback cards
UTILITY_ICONS = {
    "privacy": (
        '<path fill="none" stroke="currentColor" stroke-width="1.65" stroke-linejoin="round" '
        'd="M12 2.6 4.8 5.6v5.7c0 4.9 3.1 8.9 7.2 10.1 4.1-1.2 7.2-5.2 7.2-10.1V5.6L12 2.6Z"/>'
        '<path fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" '
        'd="m9.2 12.2 1.9 1.9 3.8-4"/>'
    ),
    "terms": (
        '<rect x="5" y="3" width="14" height="18" rx="2.6" fill="none" stroke="currentColor" stroke-width="1.65"/>'
        '<path fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" '
        'd="M8.6 8.4h6.8M8.6 12h6.8M8.6 15.6h4.2"/>'
    ),
    "support": (
        '<path fill="none" stroke="currentColor" stroke-width="1.65" stroke-linejoin="round" '
        'd="M4.5 6.8A3 3 0 0 1 7.5 3.8h9a3 3 0 0 1 3 3v6.4a3 3 0 0 1-3 3h-5.3L7 19.8'
        'a.6.6 0 0 1-1-.46V16.2a2.9 2.9 0 0 1-1.5-2.6V6.8Z"/>'
        '<path fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" d="M8.8 9.2h6.4M8.8 12.4h4.2"/>'
    ),
    "share": (
        '<path fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" '
        'd="M10 13.5a4.5 4.5 0 0 0 6.4 0l2.8-2.8a4.5 4.5 0 0 0-6.4-6.4L11.2 6"/>'
        '<path fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" '
        'd="M14 10.5a4.5 4.5 0 0 0-6.4 0l-2.8 2.8a4.5 4.5 0 0 0 6.4 6.4l1.6-1.6"/>'
    ),
    "profile": (
        '<circle cx="12" cy="8.4" r="3.6" fill="none" stroke="currentColor" stroke-width="1.65"/>'
        '<path fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" '
        'd="M5.2 19.6c1.2-3.3 3.7-5 6.8-5s5.6 1.7 6.8 5"/>'
    ),
}

HOME_COPY: dict[str, dict[str, str]] = {
    "tr": {
        "line1": "Linki bırak.",
        "line2": "Dosyanı al.",
        "lead": "14 platformdan video, müzik ve fotoğraf galerilerini reklamsız indir.",
        "v2_line1": "Tek bağlantıdan",
        "v2_line2": "video, ses ve fotoğraf.",
        "v2_lead": "YouTube, Spotify, Instagram, TikTok ve X dahil 14 platform — reklamsız.",
        "v3_foot": "14 platform · Video, müzik, fotoğraf ve dublaj",
        "specs": "4K MP4 · FLAC · MP3",
    },
    "en": {
        "line1": "Drop the link.",
        "line2": "Get your file.",
        "lead": "Download videos, music, and photo galleries from 14 platforms, ad-free.",
        "v2_line1": "From one link,",
        "v2_line2": "video, audio & photos.",
        "v2_lead": "YouTube, Spotify, Instagram, TikTok, X and 9 more — ad-free.",
        "v3_foot": "14 platforms · Video, music, photos & dubbing",
        "specs": "4K MP4 · FLAC · MP3",
    },
    "de": {
        "line1": "Link einfügen.",
        "line2": "Datei holen.",
        "lead": "Videos, Musik und Fotogalerien von 14 Plattformen — werbefrei.",
        "v2_line1": "Über einen Link:",
        "v2_line2": "Video, Audio & Fotos.",
        "v2_lead": "YouTube, Spotify, Instagram, TikTok, X und 9 weitere — werbefrei.",
        "v3_foot": "14 Plattformen · Video, Musik, Fotos & Tonspuren",
        "specs": "4K MP4 · FLAC · MP3",
    },
    "es": {
        "line1": "Pega el enlace.",
        "line2": "Obtén tu archivo.",
        "lead": "Descarga videos, música y galerías de fotos de 14 plataformas sin anuncios.",
        "v2_line1": "Con un enlace:",
        "v2_line2": "video, audio y fotos.",
        "v2_lead": "YouTube, Spotify, Instagram, TikTok, X y 9 más — sin anuncios.",
        "v3_foot": "14 plataformas · Video, música, fotos y doblaje",
        "specs": "4K MP4 · FLAC · MP3",
    },
    "fr": {
        "line1": "Collez le lien.",
        "line2": "Récupérez votre fichier.",
        "lead": "Téléchargez vidéos, musiques et galeries photo depuis 14 plateformes.",
        "v2_line1": "D’un seul lien :",
        "v2_line2": "vidéo, audio et photos.",
        "v2_lead": "YouTube, Spotify, Instagram, TikTok, X et 9 autres — sans pub.",
        "v3_foot": "14 plateformes · Vidéo, musique, photos & doublage",
        "specs": "4K MP4 · FLAC · MP3",
    },
    "pt": {
        "line1": "Cole o link.",
        "line2": "Obtenha seu arquivo.",
        "lead": "Baixe vídeos, músicas e galerias de fotos de 14 plataformas sem anúncios.",
        "v2_line1": "De um só link:",
        "v2_line2": "vídeo, áudio e fotos.",
        "v2_lead": "YouTube, Spotify, Instagram, TikTok, X e mais 9 — sem anúncios.",
        "v3_foot": "14 plataformas · Vídeo, música, fotos e dublagem",
        "specs": "4K MP4 · FLAC · MP3",
    },
}

UTILITY_COPY: dict[str, dict[str, dict[str, str]]] = {
    "privacy": {
        "tr": {
            "path": "linkten.app/gizlilik",
            "line1": "Gizlilik",
            "line2": "Politikası.",
            "sub": "Verilerinin nasıl korunduğu, saklama süreleri ve hakların.",
            "facts": "Reklam ve takip yok · En fazla 1 saat geçici medya · Tam veri kontrolü",
        },
        "en": {
            "path": "linkten.app/gizlilik",
            "line1": "Privacy",
            "line2": "Policy.",
            "sub": "How your data is protected, retention windows, and your rights.",
            "facts": "No ads or tracking · 1h temporary media · Full data control",
        },
        "de": {
            "path": "linkten.app/gizlilik",
            "line1": "Datenschutz-",
            "line2": "richtlinie.",
            "sub": "Wie deine Daten geschützt werden, Speicherfristen und Rechte.",
            "facts": "Kein Tracking · 1 Std. temporäre Medien · Volle Kontrolle",
        },
        "es": {
            "path": "linkten.app/gizlilik",
            "line1": "Política de",
            "line2": "privacidad.",
            "sub": "Cómo protegemos tus datos, plazos de conservación y derechos.",
            "facts": "Sin anuncios ni rastreo · Media temporal 1 h · Control total",
        },
        "fr": {
            "path": "linkten.app/gizlilik",
            "line1": "Politique de",
            "line2": "confidentialité.",
            "sub": "Protection de vos données, durée de conservation et vos droits.",
            "facts": "Sans pub ni suivi · Média temporaire 1 h · Contrôle total",
        },
        "pt": {
            "path": "linkten.app/gizlilik",
            "line1": "Política de",
            "line2": "Privacidade.",
            "sub": "Como seus dados são protegidos, retenção e seus direitos.",
            "facts": "Sem anúncios ou rastreio · Mídia temporária 1 h · Controle total",
        },
    },
    "terms": {
        "tr": {
            "path": "linkten.app/kullanim-sartlari",
            "line1": "Kullanım",
            "line2": "Şartları.",
            "sub": "Hizmet kuralları, Ücretsiz ve Linkten+ kotaları ile sorumluluklar.",
            "facts": "Ücretsiz & Linkten+ · Adil kullanım kotaları · Şeffaf kurallar",
        },
        "en": {
            "path": "linkten.app/kullanim-sartlari",
            "line1": "Terms of",
            "line2": "Service.",
            "sub": "Service rules, Free and Linkten+ quotas, and responsibilities.",
            "facts": "Free & Linkten+ · Fair usage quotas · Transparent rules",
        },
        "de": {
            "path": "linkten.app/kullanim-sartlari",
            "line1": "Nutzungs-",
            "line2": "bedingungen.",
            "sub": "Service-Regeln, Gratis- und Linkten+-Quoten auf einen Blick.",
            "facts": "Gratis & Linkten+ · Faire Quoten · Klare Regeln",
        },
        "es": {
            "path": "linkten.app/kullanim-sartlari",
            "line1": "Términos de",
            "line2": "servicio.",
            "sub": "Reglas del servicio, cuotas Gratis y Linkten+ y responsabilidades.",
            "facts": "Gratis y Linkten+ · Cuotas justas · Reglas claras",
        },
        "fr": {
            "path": "linkten.app/kullanim-sartlari",
            "line1": "Conditions",
            "line2": "d’utilisation.",
            "sub": "Règles du service, quotas Gratuit et Linkten+ et engagements.",
            "facts": "Gratuit & Linkten+ · Quotas équitables · Règles claires",
        },
        "pt": {
            "path": "linkten.app/kullanim-sartlari",
            "line1": "Termos de",
            "line2": "Serviço.",
            "sub": "Regras do serviço, cotas Grátis e Linkten+ e responsabilidades.",
            "facts": "Grátis e Linkten+ · Cotas justas · Regras transparentes",
        },
    },
    "support": {
        "tr": {
            "path": "linkten.app/destek",
            "line1": "Destek &",
            "line2": "Yardım Merkezi.",
            "sub": "Sıkça sorulan sorular, hızlı talep formu ve doğrudan iletişim.",
            "facts": "SSS · Hızlı yanıt · destek@linkten.app",
        },
        "en": {
            "path": "linkten.app/destek",
            "line1": "Support &",
            "line2": "Help Center.",
            "sub": "Frequently asked questions, quick request form, and direct contact.",
            "facts": "FAQ · Fast reply · destek@linkten.app",
        },
        "de": {
            "path": "linkten.app/destek",
            "line1": "Support &",
            "line2": "Hilfe-Center.",
            "sub": "Häufige Fragen, kurzes Formular und direkter E-Mail-Kontakt.",
            "facts": "FAQ · Schnelle Antwort · destek@linkten.app",
        },
        "es": {
            "path": "linkten.app/destek",
            "line1": "Soporte y",
            "line2": "Centro de Ayuda.",
            "sub": "Preguntas frecuentes, formulario rápido y contacto directo.",
            "facts": "FAQ · Respuesta rápida · destek@linkten.app",
        },
        "fr": {
            "path": "linkten.app/destek",
            "line1": "Assistance &",
            "line2": "Centre d’aide.",
            "sub": "Questions fréquentes, formulaire rapide et contact direct.",
            "facts": "FAQ · Réponse rapide · destek@linkten.app",
        },
        "pt": {
            "path": "linkten.app/destek",
            "line1": "Suporte e",
            "line2": "Central de Ajuda.",
            "sub": "Dúvidas frequentes, formulário rápido e contato direto.",
            "facts": "FAQ · Resposta rápida · destek@linkten.app",
        },
    },
    "share": {
        "tr": {
            "path": "linkten.app/s/...",
            "line1": "Linkten ile",
            "line2": "paylaşıldı.",
            "sub": "Tarayıcıda önizle veya dosyayı doğrudan cihazına indir.",
            "facts": "24 saat geçerli · Doğrudan indirme · Reklamsız",
        },
        "en": {
            "path": "linkten.app/s/...",
            "line1": "Shared via",
            "line2": "Linkten.",
            "sub": "Preview directly in your browser or download the file cleanly.",
            "facts": "Valid 24 hours · Direct download · Ad-free",
        },
        "de": {
            "path": "linkten.app/s/...",
            "line1": "Geteilt über",
            "line2": "Linkten.",
            "sub": "Direkt im Browser ansehen oder die Datei sofort herunterladen.",
            "facts": "24 Std. gültig · Direkter Download · Werbefrei",
        },
        "es": {
            "path": "linkten.app/s/...",
            "line1": "Compartido con",
            "line2": "Linkten.",
            "sub": "Previsualiza en el navegador o descarga el archivo al instante.",
            "facts": "Válido 24 horas · Descarga directa · Sin anuncios",
        },
        "fr": {
            "path": "linkten.app/s/...",
            "line1": "Partagé via",
            "line2": "Linkten.",
            "sub": "Prévisualisez dans le navigateur ou téléchargez directement.",
            "facts": "Valable 24 h · Téléchargement direct · Sans pub",
        },
        "pt": {
            "path": "linkten.app/s/...",
            "line1": "Compartilhado",
            "line2": "via Linkten.",
            "sub": "Visualize no navegador ou baixe o arquivo diretamente.",
            "facts": "Válido por 24 h · Download direto · Sem anúncios",
        },
    },
    "profile": {
        "tr": {
            "path": "linkten.app/@",
            "line1": "Linkten",
            "line2": "Profili.",
            "sub": "Herkese açık üye profili ve paylaşılan medya alanı.",
            "facts": "Herkese açık profil · 14 Platform · Reklamsız",
        },
        "en": {
            "path": "linkten.app/@",
            "line1": "Linkten",
            "line2": "Profile.",
            "sub": "Public Linkten member profile and shared media space.",
            "facts": "Public profile · 14 Platforms · Ad-free",
        },
        "de": {
            "path": "linkten.app/@",
            "line1": "Linkten",
            "line2": "Profil.",
            "sub": "Öffentliches Mitgliederprofil und geteilte Inhalte.",
            "facts": "Öffentliches Profil · 14 Plattformen · Werbefrei",
        },
        "es": {
            "path": "linkten.app/@",
            "line1": "Perfil de",
            "line2": "Linkten.",
            "sub": "Perfil público de miembro y espacio multimedia.",
            "facts": "Perfil público · 14 Plataformas · Sin anuncios",
        },
        "fr": {
            "path": "linkten.app/@",
            "line1": "Profil",
            "line2": "Linkten.",
            "sub": "Profil public de membre et espace média partagé.",
            "facts": "Profil public · 14 Plateformes · Sans pub",
        },
        "pt": {
            "path": "linkten.app/@",
            "line1": "Perfil",
            "line2": "Linkten.",
            "sub": "Perfil público de membro e espaço de mídia.",
            "facts": "Perfil público · 14 Plataformas · Sem anúncios",
        },
    },
}

SHELL_HTML = """<!doctype html>
<html lang="tr">
<head>
<meta charset="utf-8">
<style>
  :root {
    --bg: #08090b;
    --ink: #f6f6f7;
    --ink-2: #7f8491;
    --muted: #6e727e;
    --muted-hi: #9ca0ab;
    --line: rgba(255, 255, 255, 0.09);
    --font-display: 'Segoe UI Variable Display', 'Segoe UI Variable', -apple-system, 'Segoe UI', Inter, system-ui, sans-serif;
    --font-text: 'Segoe UI Variable Text', 'Segoe UI Variable', -apple-system, 'Segoe UI', Inter, system-ui, sans-serif;
  }
  *, *::before, *::after { box-sizing: border-box; margin: 0; padding: 0; }
  html, body {
    width: 1200px;
    height: 630px;
    overflow: hidden;
    background: var(--bg);
    color: var(--ink);
    font-family: var(--font-text);
    -webkit-font-smoothing: antialiased;
    text-rendering: geometricPrecision;
  }

  .card {
    position: relative;
    width: 1200px;
    height: 630px;
    padding: 68px 76px 58px;
    background:
      radial-gradient(ellipse 72% 46% at 50% 0%, rgba(255, 255, 255, 0.055) 0%, transparent 72%),
      var(--bg);
    display: flex;
    flex-direction: column;
    justify-content: space-between;
  }
  /* Subtle 1px inner top rim so the obsidian edge stays crisp on Discord #2b2d31 */
  .card::after {
    content: '';
    position: absolute;
    inset: 0;
    pointer-events: none;
    box-shadow: inset 0 1px 0 rgba(255, 255, 255, 0.10), inset 0 0 0 1px rgba(255, 255, 255, 0.045);
  }

  /* Top architectural header */
  .top-bar {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 24px;
  }
  .brand {
    display: inline-flex;
    align-items: center;
    gap: 14px;
  }
  .brand svg {
    display: block;
    width: 38px;
    height: 38px;
    border-radius: 10px;
  }
  .brand-name {
    font-family: var(--font-display);
    font-size: 26px;
    font-weight: 650;
    letter-spacing: -0.03em;
    color: var(--ink);
    line-height: 1;
  }
  .path-text {
    font-size: 21px;
    font-weight: 500;
    letter-spacing: -0.015em;
    color: #747884;
    white-space: nowrap;
  }

  /* Middle focal stage */
  .middle {
    display: flex;
    flex-direction: column;
    justify-content: center;
    gap: 0;
  }

  .display-title {
    font-family: var(--font-display);
    font-weight: 720;
    line-height: 1.04;
    letter-spacing: -0.044em;
    font-style: normal;
  }
  .d-line {
    display: block;
    white-space: nowrap;
  }
  .d-line-1 { color: #ffffff; }
  .d-line-2 { color: var(--ink-2); }

  /* Homepage bare monochrome glyph strip (zero boxes/borders) */
  .bare-glyph-row {
    display: flex;
    align-items: center;
    gap: 22px;
    color: #8e93a0;
    margin-bottom: 26px;
  }
  .bare-glyph-row svg {
    width: 24px;
    height: 24px;
    display: block;
    flex: none;
  }

  /* Variant C: Swiss Architectural Split Typographic Flow */
  .split-flow {
    display: flex;
    flex-direction: column;
    gap: 26px;
    width: 100%;
  }
  .split-top {
    font-family: var(--font-display);
    font-size: 84px;
    font-weight: 720;
    line-height: 1.0;
    letter-spacing: -0.046em;
    color: #ffffff;
    white-space: nowrap;
  }
  .split-connector {
    display: flex;
    align-items: center;
    gap: 0;
    width: 100%;
    color: rgba(255, 255, 255, 0.28);
  }
  .split-rule {
    flex: 1;
    height: 1px;
    background: linear-gradient(90deg, rgba(255, 255, 255, 0.08) 0%, rgba(255, 255, 255, 0.34) 100%);
  }
  .split-arrow {
    flex: none;
    margin-left: -4px;
    display: block;
  }
  .split-bottom {
    font-family: var(--font-display);
    font-size: 84px;
    font-weight: 720;
    line-height: 1.0;
    letter-spacing: -0.046em;
    color: #8a8f9d;
    text-align: right;
    white-space: nowrap;
  }

  /* Platform icon mark (clean floating monochrome glyph, zero container box) */
  .platform-glyph {
    width: 44px;
    height: 44px;
    color: var(--ink);
    display: block;
    margin-bottom: 24px;
  }

  /* Restrained outline icon for Legal / Support / Share / Profile */
  .utility-glyph {
    width: 32px;
    height: 32px;
    color: rgba(255, 255, 255, 0.56);
    display: block;
    margin-bottom: 20px;
  }

  .statement {
    margin-top: 22px;
    font-size: 25px;
    font-weight: 440;
    line-height: 1.35;
    letter-spacing: -0.015em;
    color: #8e93a0;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }

  /* Bottom 1px architectural hairline footer */
  .foot-bar {
    padding-top: 24px;
    border-top: 1px solid var(--line);
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 24px;
  }
  .foot-left {
    font-size: 20px;
    font-weight: 500;
    letter-spacing: -0.01em;
    color: var(--muted);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }
  .foot-left.is-bright {
    color: #8a8f9c;
  }
  .foot-right {
    font-size: 20px;
    font-weight: 550;
    letter-spacing: -0.01em;
    color: var(--muted-hi);
    white-space: nowrap;
    flex: none;
  }
  .foot-right.is-ink {
    color: var(--ink);
    font-weight: 600;
  }
</style>
</head>
<body><div id="root"></div></body>
</html>
"""


def _esc(val: str) -> str:
    return _html.escape(str(val or ""), quote=True)


def _render_home(lang: str, variant: str = "b") -> str:
    c = HOME_COPY[lang]
    if variant == "b":
        return f"""
        <div class="card">
          <div class="top-bar">
            <div class="brand">{LINKTEN_LOGO_SVG}<span class="brand-name">Linkten</span></div>
            <div class="path-text">linkten.app</div>
          </div>
          <div class="middle">
            <svg class="utility-glyph" viewBox="0 0 24 24" aria-hidden="true" style="width:34px;height:34px;color:#f6f6f7;margin-bottom:22px">
              <path fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" d="M12 4v13m-5.5-5.5L12 17l5.5-5.5M5 20.5h14"/>
            </svg>
            <div class="display-title" style="font-size:78px;line-height:1.03;letter-spacing:-0.045em">
              <span class="d-line d-line-1">{_esc(c["v2_line1"])}</span>
              <span class="d-line d-line-2">{_esc(c["v2_line2"])}</span>
            </div>
            <p class="statement">{_esc(c["v2_lead"])}</p>
          </div>
          <div class="foot-bar">
            <div class="foot-left is-bright">4K MP4 · 320 kbps MP3 · FLAC · ZIP</div>
            <div class="foot-right">linkten.app</div>
          </div>
        </div>
        """

    if variant == "c":
        return f"""
        <div class="card">
          <div class="top-bar">
            <div class="brand">{LINKTEN_LOGO_SVG}<span class="brand-name">Linkten</span></div>
            <div class="path-text">linkten.app</div>
          </div>
          <div class="middle">
            <div class="split-flow">
              <div class="split-top d-line">{_esc(c["line1"])}</div>
              <div class="split-connector" aria-hidden="true">
                <div class="split-rule"></div>
                <svg class="split-arrow" viewBox="0 0 24 24" width="24" height="24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M5 12h14m-6-6 6 6-6 6"/></svg>
              </div>
              <div class="split-bottom d-line">{_esc(c["line2"])}</div>
            </div>
          </div>
          <div class="foot-bar">
            <div class="foot-left is-bright">{_esc(c["v3_foot"])}</div>
            <div class="foot-right">{_esc(c["specs"])}</div>
          </div>
        </div>
        """

    # Default Variant A: Unified Swiss Editorial Series
    bare_keys = (
        "youtube-video-indir",
        "spotify-muzik-indir",
        "instagram-video-indir",
        "tiktok-video-indir",
        "x-video-indir",
        "soundcloud-muzik-indir",
    )
    bare_glyphs = "".join(
        f'<svg viewBox="0 0 24 24" aria-hidden="true">{PLATFORM_ICONS[k]}</svg>'
        for k in bare_keys
    )
    return f"""
    <div class="card">
      <div class="top-bar">
        <div class="brand">{LINKTEN_LOGO_SVG}<span class="brand-name">Linkten</span></div>
        <div class="path-text">linkten.app</div>
      </div>
      <div class="middle">
        <div class="bare-glyph-row">{bare_glyphs}</div>
        <div class="display-title" style="font-size:84px;line-height:1.02;letter-spacing:-0.046em">
          <span class="d-line d-line-1">{_esc(c["line1"])}</span>
          <span class="d-line d-line-2">{_esc(c["line2"])}</span>
        </div>
        <p class="statement">{_esc(c["lead"])}</p>
      </div>
      <div class="foot-bar">
        <div class="foot-left is-bright">YouTube · Spotify · Instagram · TikTok · X · +9</div>
        <div class="foot-right">Web · iOS · Chrome</div>
      </div>
    </div>
    """


def _render_platform(slug: str, lang: str) -> str:
    page = LANDING_PAGES[slug]
    copy = page["copy"][lang]
    line1 = copy["h1"]
    line2 = copy["h1_sub"]
    specs = " · ".join(h[0].strip() for h in copy["highlights"][:3])
    glyph = PLATFORM_ICONS.get(slug) or UTILITY_ICONS["share"]
    platform = page["platform"]

    return f"""
    <div class="card">
      <div class="top-bar">
        <div class="brand">{LINKTEN_LOGO_SVG}<span class="brand-name">Linkten</span></div>
        <div class="path-text">linkten.app/{_esc(slug)}</div>
      </div>
      <div class="middle">
        <svg class="platform-glyph" viewBox="0 0 24 24" aria-hidden="true">{glyph}</svg>
        <div class="display-title" style="font-size:68px">
          <span class="d-line d-line-1">{_esc(line1)}</span>
          <span class="d-line d-line-2">{_esc(line2)}</span>
        </div>
      </div>
      <div class="foot-bar">
        <div class="foot-left is-bright">{_esc(specs)}</div>
        <div class="foot-right is-ink">{_esc(platform)}</div>
      </div>
    </div>
    """


def _render_utility(kind: str, lang: str) -> str:
    c = UTILITY_COPY[kind][lang]
    glyph = UTILITY_ICONS[kind]
    return f"""
    <div class="card">
      <div class="top-bar">
        <div class="brand">{LINKTEN_LOGO_SVG}<span class="brand-name">Linkten</span></div>
        <div class="path-text">{_esc(c["path"])}</div>
      </div>
      <div class="middle">
        <svg class="utility-glyph" viewBox="0 0 24 24" aria-hidden="true">{glyph}</svg>
        <div class="display-title" style="font-size:70px">
          <span class="d-line d-line-1">{_esc(c["line1"])}</span>
          <span class="d-line d-line-2">{_esc(c["line2"])}</span>
        </div>
        <p class="statement">{_esc(c["sub"])}</p>
      </div>
      <div class="foot-bar">
        <div class="foot-left">{_esc(c["facts"])}</div>
        <div class="foot-right">linkten.app</div>
      </div>
    </div>
    """


def build_manifest(home_variant: str = "b") -> list[tuple[Path, str]]:
    items: list[tuple[Path, str]] = []

    # A. Homepage (6)
    items.append((STATIC_DIR / "og-cover.jpg", _render_home("tr", home_variant)))
    for lang in ("en", "de", "es", "fr", "pt"):
        items.append((OG_DIR / f"cover-{lang}.jpg", _render_home(lang, home_variant)))

    # B. 10 Platform landing pages x 6 languages (60)
    for slug in LANDING_PAGES.keys():
        for lang in LANGS:
            items.append((OG_DIR / f"p-{slug}-{lang}.jpg", _render_platform(slug, lang)))

    # C. Privacy, Terms, Support (18)
    for kind in ("privacy", "terms", "support"):
        items.append((STATIC_DIR / f"og-{kind}.jpg", _render_utility(kind, "tr")))
        for lang in ("en", "de", "es", "fr", "pt"):
            items.append((OG_DIR / f"{kind}-{lang}.jpg", _render_utility(kind, lang)))

    # D. Share fallback (6)
    for lang in LANGS:
        items.append((OG_DIR / f"share-{lang}.jpg", _render_utility("share", lang)))

    # E. Profile fallback (6)
    for lang in LANGS:
        items.append((OG_DIR / f"profile-{lang}.jpg", _render_utility("profile", lang)))

    return items


def generate_qa_sheets(qa_dir: Path, browser) -> list[Path]:
    qa_dir.mkdir(parents=True, exist_ok=True)
    generated: list[Path] = []

    def _b64(p: Path) -> str:
        return "data:image/jpeg;base64," + base64.b64encode(p.read_bytes()).decode("ascii")

    discord_samples = [
        ("Linkten", "Linkten — Linki bırak. Dosyanı al.", "14 platformdan 4K video, 320 kbps MP3, FLAC ve fotoğraf indir.", STATIC_DIR / "og-cover.jpg"),
        ("Linkten", "Linkten — Drop the link. Get your file.", "Download 4K video, FLAC & MP3 audio, photos, and dubs from 14 platforms.", OG_DIR / "cover-en.jpg"),
        ("Linkten", "YouTube Video İndir — 4K, 1080p MP4 · Linkten", "YouTube videolarını 4K, 1080p MP4 olarak indir; kırpma ve altyazı desteği.", OG_DIR / "p-youtube-video-indir-tr.jpg"),
        ("Linkten", "Spotify Track, Album & Playlist Downloader · Linkten", "Download Spotify tracks, albums, and playlists in 320 kbps MP3 or FLAC.", OG_DIR / "p-spotify-muzik-indir-en.jpg"),
        ("Linkten", "Destek · Linkten", "Linkten destek merkezi: doğrudan iletişim, hızlı talep formu ve SSS.", STATIC_DIR / "og-support.jpg"),
        ("Linkten", "Linkten ile paylaşıldı", "24 saat geçerli geçici medya bağlantısı — tarayıcıda önizle veya indir.", OG_DIR / "share-tr.jpg"),
    ]

    cards_html = "".join(
        f'<div class="d-embed"><div class="d-site">{_esc(site)}</div>'
        f'<div class="d-title">{_esc(title)}</div><div class="d-desc">{_esc(desc)}</div>'
        f'<img class="d-img" src="{_b64(path)}" alt=""></div>'
        for site, title, desc, path in discord_samples
    )

    discord_html = f"""<!doctype html>
    <html><head><meta charset="utf-8"><style>
      * {{ box-sizing:border-box; margin:0; padding:0; }}
      body {{
        width: 1360px; background: #313338; color: #dbdee1;
        font-family: 'Segoe UI Variable Text', 'Segoe UI', system-ui, sans-serif;
        padding: 28px 32px;
      }}
      .hdr {{ font-size: 15px; font-weight: 650; color: #f2f3f5; margin-bottom: 18px; display: flex; justify-content: space-between; }}
      .grid {{ display: grid; grid-template-columns: repeat(3, 412px); gap: 24px 28px; }}
      .d-embed {{
        width: 412px; background: #2b2d31; border-left: 4px solid #1e1f22;
        border-radius: 4px; padding: 12px 16px 14px 14px;
        display: flex; flex-direction: column; gap: 6px;
      }}
      .d-site {{ font-size: 12px; color: #b5bac1; }}
      .d-title {{ font-size: 15px; font-weight: 650; color: #00a8fc; line-height: 1.3; }}
      .d-desc {{ font-size: 13px; color: #dbdee1; line-height: 1.38; margin-bottom: 4px; }}
      .d-img {{ width: 380px; height: 199.5px; border-radius: 4px; display: block; object-fit: cover; }}
    </style></head><body>
      <div class="hdr"><span>Discord Dark-Mode Embed Simulation (~380px Real Scale)</span><span>Stark Monochrome Swiss Redesign</span></div>
      <div class="grid">{cards_html}</div>
    </body></html>"""

    page = browser.new_page(viewport={"width": 1360, "height": 760}, device_scale_factor=2)
    page.set_content(discord_html, wait_until="load")
    h = page.evaluate("() => document.body.scrollHeight")
    page.set_viewport_size({"width": 1360, "height": int(h)})
    out_discord = qa_dir / "discord-sim-sheet.png"
    page.screenshot(path=str(out_discord))
    page.close()
    generated.append(out_discord)

    grids = [
        (
            "full-cards-grid.png",
            [
                ("Homepage (TR)", STATIC_DIR / "og-cover.jpg"),
                ("Homepage (EN)", OG_DIR / "cover-en.jpg"),
                ("YouTube (TR)", OG_DIR / "p-youtube-video-indir-tr.jpg"),
                ("Spotify (EN)", OG_DIR / "p-spotify-muzik-indir-en.jpg"),
                ("TikTok (DE)", OG_DIR / "p-tiktok-video-indir-de.jpg"),
                ("Instagram (FR)", OG_DIR / "p-instagram-video-indir-fr.jpg"),
            ],
        ),
        (
            "full-cards-grid-2.png",
            [
                ("Privacy (TR)", STATIC_DIR / "og-privacy.jpg"),
                ("Terms (TR)", STATIC_DIR / "og-terms.jpg"),
                ("Support (TR)", STATIC_DIR / "og-support.jpg"),
                ("Share Fallback (TR)", OG_DIR / "share-tr.jpg"),
                ("Profile Fallback (TR)", OG_DIR / "profile-tr.jpg"),
                ("YouTube MP3 (ES)", OG_DIR / "p-youtube-mp3-indir-es.jpg"),
            ],
        ),
    ]

    for fname, entries in grids:
        tile_w, tile_h = 600, 315
        pad, gap, lbl_h = 24, 18, 28
        sheet = Image.new("RGB", (pad * 2 + 3 * tile_w + 2 * gap, pad * 2 + 2 * (tile_h + lbl_h) + gap), (14, 15, 19))
        draw = ImageDraw.Draw(sheet)
        try:
            font = ImageFont.truetype("C:/Windows/Fonts/segoeuib.ttf", 16)
        except Exception:
            font = ImageFont.load_default()
        for idx, (label, path) in enumerate(entries):
            r, c_idx = divmod(idx, 3)
            x = pad + c_idx * (tile_w + gap)
            y = pad + r * (tile_h + lbl_h + gap)
            draw.text((x + 2, y + 3), label, fill=(200, 204, 214), font=font)
            with Image.open(path) as im:
                sheet.paste(im.resize((tile_w, tile_h), Image.LANCZOS), (x, y + lbl_h))
        out_p = qa_dir / fname
        sheet.save(out_p, format="PNG", optimize=True)
        generated.append(out_p)

    return generated


def generate_home_comparison(out_path: Path, browser, page) -> Path:
    """Render side-by-side comparison PNG of Homepage Variants 1, 2, 3 (full + Discord embed)."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    variant_meta = [
        ("a", "Varyant 1 · Birleşik Swiss (Aktif)", "Linki bırak. / Dosyanı al. + sade platform ikon satırı"),
        ("b", "Varyant 2 · Tekrarsız Başlık", "Discord mavi başlığını tekrarlamayan değer odaklı başlık"),
        ("c", "Varyant 3 · Çapraz Tipografi Akışı", "Linki bırak. ──→ Dosyanı al. mimari akış"),
    ]
    data_uris: list[tuple[str, str, str]] = []
    for key, label, note in variant_meta:
        markup = _render_home("tr", key)
        page.evaluate(
            """(htmlStr) => {
              const root = document.getElementById('root');
              root.innerHTML = htmlStr;
              const maxW = 1048;
              const titleBox = root.querySelector('.display-title');
              const lines = Array.from(root.querySelectorAll('.d-line'));
              if (titleBox && lines.length) {
                let fs = parseFloat(getComputedStyle(titleBox).fontSize) || 78;
                while (lines.some(el => el.scrollWidth > maxW) && fs > 44) {
                  fs -= 1;
                  titleBox.style.fontSize = fs + 'px';
                }
              }
            }""",
            markup,
        )
        raw_png = page.screenshot(type="png")
        buf = io.BytesIO()
        with Image.open(io.BytesIO(raw_png)) as im:
            im.convert("RGB").resize((1200, 630), Image.LANCZOS).save(buf, format="JPEG", quality=90, subsampling=0)
        uri = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
        data_uris.append((label, note, uri))

    cols_html = ""
    for label, note, uri in data_uris:
        cols_html += f"""
        <div class="v-col">
          <div class="v-head"><strong>{_esc(label)}</strong><span>{_esc(note)}</span></div>
          <img class="v-full" src="{uri}" alt="">
          <div class="d-embed">
            <div class="d-site">Linkten</div>
            <div class="d-title">Linkten — Linki bırak. Dosyanı al.</div>
            <div class="d-desc">14 platformdan 4K video, 320 kbps MP3, FLAC ve fotoğraf indir.</div>
            <img class="d-img" src="{uri}" alt="">
          </div>
        </div>
        """

    cmp_html = f"""<!doctype html>
    <html><head><meta charset="utf-8"><style>
      * {{ box-sizing:border-box; margin:0; padding:0; }}
      body {{
        width: 1480px; background: #1e1f22; color: #f2f3f5;
        font-family: 'Segoe UI Variable Text', 'Segoe UI', system-ui, sans-serif;
        padding: 28px 32px 34px;
      }}
      .top {{ font-size: 16px; font-weight: 700; margin-bottom: 20px; display:flex; justify-content:space-between; color:#dbdee1; }}
      .grid {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 24px; }}
      .v-col {{ display: flex; flex-direction: column; gap: 14px; }}
      .v-head {{ display: flex; flex-direction: column; gap: 3px; }}
      .v-head strong {{ font-size: 15px; color: #ffffff; }}
      .v-head span {{ font-size: 12.5px; color: #949ba4; }}
      .v-full {{ width: 100%; aspect-ratio: 1200/630; border-radius: 8px; display: block; box-shadow: 0 12px 32px rgba(0,0,0,0.45); }}
      .d-embed {{
        background: #2b2d31; border-left: 4px solid #111214; border-radius: 4px;
        padding: 12px 14px 14px; display: flex; flex-direction: column; gap: 5px;
      }}
      .d-site {{ font-size: 12px; color: #b5bac1; }}
      .d-title {{ font-size: 14.5px; font-weight: 650; color: #00a8fc; line-height: 1.3; }}
      .d-desc {{ font-size: 12.5px; color: #dbdee1; line-height: 1.36; margin-bottom: 4px; }}
      .d-img {{ width: 380px; height: 199.5px; border-radius: 4px; display: block; object-fit: cover; }}
    </style></head><body>
      <div class="top"><span>Ana Sayfa OG Kartı — 3 Alternatif (Tam Boyut + Discord Önizleme)</span><span>Stark Monochrome Swiss</span></div>
      <div class="grid">{cols_html}</div>
    </body></html>"""

    cpage = browser.new_page(viewport={"width": 1480, "height": 780}, device_scale_factor=2)
    cpage.set_content(cmp_html, wait_until="load")
    ch = cpage.evaluate("() => document.body.scrollHeight")
    cpage.set_viewport_size({"width": 1480, "height": int(ch)})
    cpage.screenshot(path=str(out_path))
    cpage.close()
    return out_path


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate Linkten 1200x630 monochrome OpenGraph cards.")
    parser.add_argument("--only", default="", help="Render only paths containing substring.")
    parser.add_argument("--home-variant", choices=("a", "b", "c"), default="b", help="Homepage card layout variant (default: b).")
    parser.add_argument("--qa", default="", help="Optional directory for Discord & grid QA sheets.")
    parser.add_argument("--compare-home", default="", help="Optional PNG path for 3-variant Homepage comparison sheet.")
    parser.add_argument("--quality", type=int, default=88, help="JPEG quality (default: 88).")
    args = parser.parse_args()

    OG_DIR.mkdir(parents=True, exist_ok=True)
    manifest = build_manifest(args.home_variant)
    if args.only:
        needle = args.only.lower()
        manifest = [(p, h) for p, h in manifest if needle in str(p).lower()]
        if not manifest:
            print(f"No cards matched --only={args.only!r}", file=sys.stderr)
            return 1

    t0 = time.perf_counter()
    sizes: list[int] = []
    warnings: list[str] = []

    with sync_playwright() as pw:
        try:
            browser = pw.chromium.launch(channel="chrome")
        except Exception:
            browser = pw.chromium.launch(channel="msedge")

        page = browser.new_page(viewport={"width": 1200, "height": 630}, device_scale_factor=1.5)
        page.set_content(SHELL_HTML, wait_until="load")

        for out_path, markup in manifest:
            out_path.parent.mkdir(parents=True, exist_ok=True)
            check = page.evaluate(
                """(htmlStr) => {
                  const root = document.getElementById('root');
                  root.innerHTML = htmlStr;
                  const maxW = 1048;
                  const titleBox = root.querySelector('.display-title');
                  const lines = Array.from(root.querySelectorAll('.d-line'));
                  if (titleBox && lines.length) {
                    let fs = parseFloat(getComputedStyle(titleBox).fontSize) || 68;
                    while (lines.some(el => el.scrollWidth > maxW) && fs > 44) {
                      fs -= 1;
                      titleBox.style.fontSize = fs + 'px';
                    }
                  }
                  const stmt = root.querySelector('.statement');
                  if (stmt) {
                    let sfs = parseFloat(getComputedStyle(stmt).fontSize) || 25;
                    while (stmt.scrollWidth > maxW && sfs > 19) {
                      sfs -= 1;
                      stmt.style.fontSize = sfs + 'px';
                    }
                  }
                  const fl = root.querySelector('.foot-left');
                  const fr = root.querySelector('.foot-right');
                  const footMax = fr ? (maxW - fr.offsetWidth - 28) : maxW;
                  if (fl && fl.scrollWidth > footMax) {
                    let ffs = parseFloat(getComputedStyle(fl).fontSize) || 20;
                    while (fl.scrollWidth > footMax && ffs > 17) {
                      ffs -= 0.5;
                      fl.style.fontSize = ffs + 'px';
                    }
                  }
                  const overflow = lines.some(el => el.scrollWidth > maxW + 1);
                  const mid = root.querySelector('.middle');
                  const foot = root.querySelector('.foot-bar');
                  const overlap = Boolean(mid && foot && mid.getBoundingClientRect().bottom > foot.getBoundingClientRect().top - 8);
                  return { overflow, overlap };
                }""",
                markup,
            )
            if check["overflow"] or check["overlap"]:
                warnings.append(f"{out_path.relative_to(ROOT)}: {check}")

            raw_png = page.screenshot(type="png")
            with Image.open(io.BytesIO(raw_png)) as im:
                im.convert("RGB").resize((1200, 630), Image.LANCZOS).save(
                    out_path,
                    format="JPEG",
                    quality=args.quality,
                    optimize=True,
                    progressive=True,
                    subsampling=0,
                )

            raw_jpg = out_path.read_bytes()
            assert raw_jpg[:2] == b"\xff\xd8", f"Invalid JPEG: {out_path}"
            sizes.append(len(raw_jpg))

        if args.compare_home:
            cmp_p = generate_home_comparison(Path(args.compare_home), browser, page)
            print(f"Home comparison: {cmp_p}")

        page.close()

        qa_paths: list[Path] = []
        if args.qa:
            qa_paths = generate_qa_sheets(Path(args.qa), browser)

        browser.close()

    elapsed = time.perf_counter() - t0
    print(
        f"Generated {len(sizes)} cards (1200x630) in {elapsed:.1f}s | "
        f"Total: {sum(sizes)/(1024*1024):.2f} MB | "
        f"min {min(sizes)/1024:.1f} KB, avg {(sum(sizes)/len(sizes))/1024:.1f} KB, max {max(sizes)/1024:.1f} KB"
    )
    print(f"Layout warnings: {len(warnings)}")
    for w in warnings:
        print("  !", w)
    for qp in qa_paths:
        print(f"QA sheet: {qp}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
