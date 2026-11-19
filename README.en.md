<p align="center"><a href="README.md" lang="tr">Türkçe</a> · <strong>English</strong></p>

<p align="center">
  <img src="docs/images/cover.png" alt="Akış — desktop and mobile views of the black-and-white web panel" width="100%">
</p>

<div align="center">
  <h1>Akış</h1>
  <p><strong>From link to file, in one panel.</strong></p>
  <p>A self-hosted personal media tool that brings video and audio downloads together.</p>
  <p><code>YouTube</code> &nbsp; <code>X</code> &nbsp; <code>TikTok</code> &nbsp; <code>Instagram</code></p>
  <p>
    <a href="#the-experience">Screenshots</a> ·
    <a href="#three-steps">How it works</a> ·
    <a href="docs/SETUP.md">Setup (Turkish)</a> ·
    <a href="#akış-on-every-screen">Clients</a>
  </p>
</div>

---

## Three steps

1. **Drop the link.** Paste a URL; the platform, video information, and available qualities are detected automatically.
2. **Choose the quality.** Select a resolution or audio quality to start preparing your file.
3. **Get your video.** Once it is ready, press **Download file**. The download starts only when you choose to begin.

You can add another link while a file is being prepared. Other jobs stay in a download list that keeps the main screen clear.

## The experience

### The same simplicity, two appearances

Black-and-white glass surfaces, light and dark themes, and clear quality choices. System appearance and reduced-motion preferences are supported too.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/quality-dark.png">
  <source media="(prefers-color-scheme: light)" srcset="docs/images/quality-light.png">
  <img src="docs/images/quality-dark.png" alt="Akış quality selection: MP4 and MP3 formats, resolutions, and estimated file sizes" width="100%">
</picture>

<p align="center"><sub><a href="docs/images/quality-dark.png">Dark appearance</a> · <a href="docs/images/quality-light.png">Light appearance</a></sub></p>

### On your phone, your way

A mobile layout and a dedicated settings area. Manage file format, favorite quality, appearance, and your account in one place.

<p align="center">
  <a href="docs/images/settings-dark.png"><img src="docs/images/settings-dark.png" alt="Akış settings: download preferences and appearance options" width="68%"></a>
  &nbsp;
  <a href="docs/images/mobile-dark.png"><img src="docs/images/mobile-dark.png" alt="Akış mobile layout: a prepared file and download button" width="27%"></a>
</p>

<sub>Screenshots were captured from the current application using sample account and media data. They contain no real user data and do not demonstrate successful live downloads from any platform.</sub>

## What's inside?

- **Video and audio.** Source-provided video qualities, MP4 output, and 128 / 192 / 320 kbps MP3 options.
- **Visible preparation progress.** Progress, speed and remaining time when available, cancellation, and retry controls.
- **Preview before downloading.** Play the prepared file in formats supported by your browser.
- **History and preferences.** Account-specific records, filtering, preparing files again, favorite quality, and custom filenames.
- **Personal access.** Email/password sign-in, administrator approval, profile editing, and active-session controls.
- **Mobile and PWA.** A phone layout, add-to-home-screen support, and an iOS sharing workflow.

## Akış on every screen

**[Web panel](static/)** — The main interface, built with HTML, CSS, and JavaScript. Access it in a browser without installing an additional client.

**[Desktop](electron/README.md)** — An Electron client for Windows/Linux, with local-folder saving, clipboard monitoring, and system-tray features. Documentation is in Turkish.

**[Browser extension](eklenti/)** — Send the current tab's URL to Akış from Chromium-based browsers.

**[iOS Shortcut](ios-shortcut/KURULUM.md)** — Choose a quality from the iPhone share sheet; the server's compatible MP4 is sent to Photos without another encoding step on the phone. Setup instructions are in Turkish.

Clients connect to a running Akış server with an authorized account.

## Run it on your server

**Python 3.11+ · Flask · SQLite · yt-dlp · FFmpeg · Deno**

```bash
git clone https://github.com/ardakrt/akis.git
cd akis
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt -r requirements-extractor.txt
```

Before starting, configure the session secret and media-tool paths (see `.env.example` for a template). The **[complete setup guide (Turkish) →](docs/SETUP.md)** covers environment variables, approving the first account, and HTTPS/Gunicorn deployment.

> **Platform access:** YouTube and other platforms may block downloads through IP, session, or bot checks. Metadata extraction and file preparation run on the server; this is not a browser-only download engine. Successful downloads cannot be guaranteed for every link.

## Development

<details>
<summary><strong>Project structure and tests</strong></summary>

```text
app.py                     Gunicorn/Flask WSGI entrypoint
manage.py                  Membership administration CLI entrypoint
extractor_worker.py        Media extraction worker entrypoint
photo_extract.py           Photo metadata extractor entrypoint
traffic_meter.py           Download traffic byte counter entrypoint
akis/                      Core Akış Python package (routes/, pipeline, accounts, etc.)
static/                    Web panel, PWA, and packaged extension assets
electron/                  Desktop client (Windows/Linux)
eklenti/                   Chromium browser extension source
ios-shortcut/              iPhone shortcut source and verification tools
scripts/                   Packaging and unified test runner utilities
dashboard/                 JellyPanel server control center extension
ops/                       Server operations (akis/, jellyfin/, infra/)
tests/                     Unit, browser, and subsystem suites (akis/, dashboard/, ops/, js/, browser/)
docs/                      Setup guide, operational docs, and product images
```

```bash
# Python unit tests + JS syntax and Node unit tests
python scripts/run_tests.py

# Akış Python suite only
python scripts/run_tests.py --suite akis

# Full run including Playwright browser scenarios
python scripts/run_tests.py --browser

# Rebuild static/akis-chrome-extension.zip from eklenti/
python scripts/build_extension_zip.py
```

Set `PLAYWRIGHT_MODULE` in browser tests to the location of your installed Playwright module when needed. Interface tests using mocked API responses do not verify real platform downloads.

To update the README screenshots, run `node docs/capture-readme.cjs` in an environment with Playwright and Chrome installed. The capture uses only local application files and sample API responses.

</details>

<details>
<summary><strong>Data, retention, and operating limits</strong></summary>

- The maximum file size is **2 GB**, and the maximum video duration is **30 minutes**.
- Prepared files are temporary; server copies are cleaned up after **1 hour**.
- Accounts and history are stored in SQLite. Include the data directory in your backup plan.
- Session secrets, cookies, private keys, and runtime files must not be committed to the repository.

</details>

---

<p align="center">
  <img src="static/akis.svg" alt="" width="28" height="28"><br>
  <sub><strong>Akış</strong> · Drop the link. Get your video.<br>For your own content or content you have permission to download.</sub>
</p>
