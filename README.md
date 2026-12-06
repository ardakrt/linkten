<p align="center">
  <img src="static/linkten.svg" alt="Linkten" width="64" height="64">
</p>

<h1 align="center">Linkten</h1>

<p align="center">
  <strong>Drop the link. Get your file.</strong><br>
  A fast, self-hostable monochrome glass media downloader for video, audio, playlists, clips, and photo galleries across 14 platforms.
</p>

<p align="center">
  <a href="https://linkten.app"><img src="https://img.shields.io/badge/Live-linkten.app-111114?style=flat-square" alt="Live App"></a>
  <a href="https://github.com/ardakrt/linkten/actions/workflows/test.yml"><img src="https://img.shields.io/github/actions/workflow/status/ardakrt/linkten/test.yml?style=flat-square&label=tests" alt="CI Tests"></a>
  <img src="https://img.shields.io/badge/Python-3.11%2B-111114?style=flat-square" alt="Python 3.11+">
  <img src="https://img.shields.io/badge/Engine-yt--dlp%20%2B%20FFmpeg-111114?style=flat-square" alt="yt-dlp + FFmpeg">
  <img src="https://img.shields.io/badge/Locales-6%20Languages-111114?style=flat-square" alt="6 Languages">
</p>

<p align="center">
  <a href="https://linkten.app"><strong>Open Linkten</strong></a> ·
  <a href="#features">Features</a> ·
  <a href="#screenshots">Screenshots</a> ·
  <a href="#quick-start">Quick Start</a> ·
  <a href="docs/SETUP.md">Self-Hosting Guide</a> ·
  <a href="CHANGELOG.md">Changelog</a>
</p>

<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/images/hero-dark.png">
    <source media="(prefers-color-scheme: light)" srcset="docs/images/hero-light.png">
    <img src="docs/images/hero-dark.png" alt="Linkten monochrome liquid-glass interface" width="100%">
  </picture>
</p>

---

## Features

### Media Studio & Formats
- **Video & Zero-Reencode Mute MP4:** Inspect available resolutions up to 4K/Source, or strip audio instantly (`-c:v copy -an`) for clean silent B-roll.
- **Clip → GIF & Animated WebP Stickers:** Trim any segment up to 20 seconds and export crisp 2-pass `palettegen`/`paletteuse` GIFs or `libwebp_anim` stickers for Discord, X, and WhatsApp.
- **YouTube Multi-Language Audio Picker:** Automatically detects multi-dub YouTube videos and surfaces a custom liquid-glass language selector covering 105 BCP-47 languages.
- **Playlist & Album Batch Picker:** Inspect Spotify & YouTube Music playlists/albums with track thumbnails and export selected tracks in one ZIP as **MP3, M4A, Opus, or lossless FLAC** — complete with square-cropped cover art, ID3/Vorbis metadata, and optional loudness normalization (`loudnorm`).
- **One-Click High-Res Cover Art:** Fetches and upgrades video/track artwork (`maxresdefault`, 640px Spotify, 1200px YouTube Music) through an SSRF-safe proxy.
- **Subtitles & SponsorBlock:** Download standalone `SRT`/`VTT` captions, embed subtitles into MP4, or automatically skip sponsor/intro segments.

### Instant Capture Everywhere
- **URL Prefix Shortcut:** Prepend `linkten.app/` to any supported URL in your browser address bar (`https://linkten.app/https://youtu.be/...`) to jump straight into inspection — zero installation required.
- **Android PWA Share Target:** Install Linkten as a PWA and share directly from YouTube, Instagram, or TikTok via **Share → Linkten**.
- **Chromium Extension (`eklenti/`):** MV3 extension for Chrome, Edge, and Brave with one-click tab capture and live queue tracking.
- **iOS Shortcut (`ios-shortcut/`):** Native Share Sheet integration for iPhone and iPad.

### Temporary Share Links & Optical-Glass Cinema Player
- Share prepared files via **24-hour expiring links** (`/s/<token>`) featuring a custom **clear optical-glass video player** with floating capsules, hover-expanding volume control, live frame-cached timeline thumbnails, adaptive 5s/10s skip HUD, playback speed & ambient glow controls.

### Architecture & Security
- **Real-Time SSE Queue:** Multi-item background queue with live Server-Sent Events progress, cancellation, cache reuse, and ZIP archive streaming.
- **Hardened Media Pipeline:** DNS-pinned SSRF protection, FFmpeg `-protocol_whitelist file,pipe`, bounded concurrency semaphores, ephemeral `tmpfs` cookie handling, per-IP/member rate limits, and Cloudflare + Nginx production templates (`deploy/`).
- **6 Built-In Locales:** English, Turkish, German, Spanish, French, and Portuguese (`static/locales/`), plus Dark & Light themes with zero external UI frameworks.

---

## Screenshots

### Video Studio — Quality, Multi-Dubbing, Trim, GIF/WebP & Mute MP4
<p align="center">
  <img src="docs/images/studio-dark.png" alt="Linkten Video Studio options panel" width="100%">
</p>

### Light Mode & Mobile PWA
<table>
  <tr>
    <td width="73%" valign="top">
      <img src="docs/images/hero-light.png" alt="Linkten desktop light theme" width="100%">
    </td>
    <td width="27%" valign="top">
      <img src="docs/images/mobile-dark.png" alt="Linkten mobile PWA dark theme" width="100%">
    </td>
  </tr>
</table>

---

## Supported Platforms

| Video & Streams | Social & Short-Form | Audio & Music |
| --- | --- | --- |
| YouTube | X (Twitter) | Spotify |
| Vimeo | Instagram | YouTube Music |
| Twitch | TikTok | SoundCloud |
| Reddit | Facebook | |
| | Threads · Bluesky · Pinterest | |

---

## Quick Start

### Prerequisites
- **Python 3.11+**
- **FFmpeg** & **FFprobe** in `PATH` (or pointed to via `FFMPEG_BIN` / `FFPROBE_BIN`)
- **Node.js 18+** (optional, for running client/extension tests)

### Run Locally

```bash
git clone https://github.com/ardakrt/linkten.git
cd linkten

python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -r requirements.txt

python app.py
```

Open `http://127.0.0.1:8000` in your browser.

### Run Tests

```bash
python -m unittest discover -s tests -p "test_*.py"
node --test tests/*.cjs
```

### Production & Self-Hosting
For full production deployment (Waitress, systemd, Nginx, Cloudflare rate limiting, optional remote worker offload, OCI Object Storage, and scheduled backups), see **[docs/SETUP.md](docs/SETUP.md)** and **[deploy/README.md](deploy/README.md)**.

---

## Project Structure

```text
linkten/
├── app.py                  # WSGI entrypoint & Waitress runner
├── linkten/                # Core Flask application, media pipeline, auth, quotas, i18n
├── static/                 # Vanilla JS/CSS frontend, PWA service worker, 6 locale bundles
├── admin_assets/           # Built-in monochrome glass Admin Control Center
├── eklenti/                # Chromium MV3 browser extension
├── ios-shortcut/           # iOS Share Sheet shortcut templates & verification scripts
├── deploy/                 # Nginx, systemd, and logrotate production templates
├── ops/                    # Healthcheck, alerting, backup, and worker sync scripts
├── scripts/                # Asset cache-busting & gzip pre-compression tooling
└── tests/                  # Python unit/security/E2E tests & Node client test suite
```

---

<p align="center">
  Built with Python, Flask, <code>yt-dlp</code>, FFmpeg, and pure HTML/CSS/JS.
</p>
