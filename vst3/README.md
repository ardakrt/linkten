# Linkten VST3 / CLAP — DAW Sampler Plugin

Pull, trim, audition, and drag studio-quality **WAV / FLAC / MP3** samples from **14 platforms** (YouTube, YouTube Music, Spotify, SoundCloud, TikTok, Instagram, X, Reddit, Vimeo, Twitch, and more) directly inside **FL Studio, Ableton Live, Reaper, Cubase, or Bitwig**.

## What It Does
- **Paste Link or Search Songs Inside Your DAW:** Paste any supported media link or search YouTube Music / Spotify directly inside the plugin window.
- **Lossless WAV + Trim:** Grab just the section you want (`Start – End` seconds) as uncompressed **16-bit PCM WAV**, **FLAC**, or **320 kbps MP3**, with optional `-14 LUFS` loudness normalization and SponsorBlock skip.
- **Live Mixer Audition + Waveform + BPM Estimate:** Click or scrub the monochrome waveform to audition samples **directly through your FL Studio Mixer track** (complete with your live EQ, reverb, or sidechain!) plus automatic BPM estimation (`~124 BPM`) and DAW-automatable Gain & Loop controls.
- **Native FL Studio Drag & Drop:** Grab **`⠿ Drag to FL Studio`** to drop the `.wav` sample straight onto the Playlist, Channel Rack, Sampler, Edison, or Slicex (identical to dragging from File Explorer).
- **Persistent Offline Library:** Every downloaded sample is saved permanently to `Documents\Linkten Samples\` so saved `.flp` projects never lose their audio files, and your **Library** tab works offline anytime.
- **Guest or Linkten Member Sign-In:** Works immediately in guest mode, or sign in with your Linkten account inside the plugin to unlock member / Linkten+ / VIP quotas.

## Install in FL Studio (Windows)
1. Download `Linkten-VST3-Windows-x64.zip` (or build from source below).
2. Copy the `Linkten.vst3` folder into:
   ```text
   C:\Program Files\Common Files\VST3\Linkten.vst3
   ```
3. Open **FL Studio** → **Options** → **Manage plugins** → **Find installed plugins**.
4. Load **Linkten** on any **Mixer Insert** (recommended so you can audition samples through mixer FX) or Master track!

## Build from Source (Rust + MSVC)
Requires Rust (`rustup`) and Visual Studio C++ Build Tools on Windows:

```bash
cd vst3
cargo xtask bundle linkten_vst3 --release
```

The ready-to-install VST3 and CLAP bundles will be generated at:
- `target/bundled/Linkten.vst3`
- `target/bundled/Linkten.clap`
