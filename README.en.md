<p align="center"><a href="README.md" lang="tr">Türkçe</a> · <strong>English</strong></p>

<p align="center">
  <a href="docs/images/linkten-desktop.jpg"><img src="docs/images/linkten-cover.jpg" alt="Linkten on desktop and on an iPhone with Dynamic Island and the supported platforms list open" width="100%"></a>
</p>

# Linkten

A self-hostable media downloader for **video, audio, photos, and playlists**. Open a link to see its download options, or search for a song by name.

[Open Linkten](https://linkten.app/) · [Self-hosting guide](docs/SETUP.md) · [Desktop releases](https://github.com/ardakrt/linkten/releases)

## From link to file

1. **Paste a link** and choose **See options**. To find a track by name, switch to **Find a song**.
2. **Choose a format and quality.** Depending on the source, Linkten offers MP4, audio, photos, or playlist options. Supported media also has trim and subtitle settings.
3. **Download the file.** Follow preparation in the queue. Find past downloads in your history and prepare them again when needed.

YouTube, YouTube Music, Spotify, X, TikTok, and Instagram are among the supported sources. See the full list in the app. Available formats and qualities depend on the source, the content, and the server’s access to the platform.

## On your phone

<p>
  <a href="docs/images/linkten-mobile.jpg"><img src="docs/images/linkten-mobile.jpg" alt="Linkten mobile home screen with a two-column supported platforms list" width="260"></a>
  <a href="docs/images/linkten-settings.jpg"><img src="docs/images/linkten-settings.jpg" alt="Mobile settings with a section picker and preferred download quality" width="260"></a>
</p>

The link form, music search, queue, profile, settings, and history adapt to touch screens. Settings lets you choose a preferred format and quality, change the theme, and manage your account.

<sub>The home screens come from the live site. The settings screen uses sample account data.</sub>

## Clients

- **Web and PWA.** Use Linkten in your browser or add it to your home screen. [Web app](https://linkten.app/)
- **Browser extension.** Send the current tab’s link to Linkten. [Chromium extension](eklenti/)
- **iPhone shortcut.** Open download options from the iOS share sheet. [Setup guide](ios-shortcut/KURULUM.md)
- **Desktop.** Send links from the system tray or clipboard and save files locally with the Electron client. [Desktop client](electron/README.md)

## Self-hosting

Linkten uses **Flask and SQLite** for the web app and **yt-dlp and FFmpeg** to inspect links and prepare files on the server. Setup requires Python 3.11+, FFmpeg, and Deno.

With access to the repository, clone it and install the dependencies.

```bash
gh repo clone ardakrt/linkten
cd linkten
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt -r requirements-extractor.txt
```

Set the environment variables before starting the local app. The guide also covers HTTPS, the first account, photo extraction, and production deployment. [Setup guide in Turkish](docs/SETUP.md)

## Development

- [Web interface and PWA](static/)
- [Python and browser tests](tests/)
- [Deployment and service files](deploy/)
- [Operations guide](ops/README.en.md)

```bash
python -m unittest discover -s tests -v
```

Use Linkten for content you own or have permission to download.
