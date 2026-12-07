# Linkten VST3 / CLAP — DAW Sampler Plugin

Pull, trim, detect **BPM & Musical Key**, audition, and drag studio-quality **WAV / FLAC / MP3** samples from **14 platforms** (YouTube, YouTube Music, Spotify, SoundCloud, TikTok, Instagram, X, Reddit, Vimeo, Twitch, and more) directly inside **FL Studio, Ableton Live, Reaper, Cubase, or Bitwig**.

## What It Does
- **Turkish UI (`Türkçe Arayüz`) & Native FL Studio Keyboard Focus:** Built-in Win32 native edit-focus proxy prevents FL Studio's *Typing Keyboard to Piano* and Spacebar from stealing keystrokes while typing, with full **`Ctrl+V`** paste and right-click menu support.
- **Auto BPM & Musical Key Detection:** Automatically analyzes pulled WAV audio to detect tempo (e.g. `124 BPM`) and tonal key (`A min`, `F# min`, `C maj`, etc.) with one-click copy.
- **Drag-Only Mode (`Sadece Sürükle`) vs Save to Folder:** Enabled by default — downloads quickly to a managed temp cache without cluttering `Documents\Linkten Samples\`, ready to drag immediately. Switch to `Klasöre Kaydet` anytime (or click `+ Klasöre Kaydet` on a single sample) to keep it in your offline Library.
- **BPM Sync (`BPM Eşitle` — ACIDized WAV):** When enabled, embeds spec-compliant RIFF **`acid`** (BPM + beat count + loop flags) and **`smpl`** (MIDI root key) chunks into the dragged WAV so FL Studio locks it to the tempo grid automatically, and copies the exact BPM to the clipboard.
- **Live Mixer Audition + Waveform:** Scrub and audition WAV samples directly through your FL Studio Mixer insert with DAW-automatable Gain & Loop controls.
- **Native FL Studio Drag & Drop:** Grab **`⠿ FL Studio'ya Sürükle`** to drop the sample straight onto the Playlist, Channel Rack, Sampler, Edison, or Slicex.
- **Guest or Linkten Member Sign-In:** Works immediately in guest mode, or sign in with your Linkten account inside the plugin for higher quotas.

## Install in FL Studio (Windows)
1. Download `Linkten-VST3-Windows-x64.zip` from [GitHub Releases](https://github.com/ardakrt/linkten/releases).
2. Copy the `Linkten.vst3` folder into:
   ```text
   C:\Program Files\Common Files\VST3\Linkten.vst3
   ```
3. Open **FL Studio** → **Options** → **Manage plugins** → **Find installed plugins**.
4. Load **Linkten** on any **Mixer Insert** (Effect slot).

## Build from Source (Rust + MSVC)
Requires Rust (`rustup`) and Visual Studio C++ Build Tools on Windows:

```bash
cd vst3
cargo xtask bundle linkten_vst3 --release
```

The ready-to-install VST3 and CLAP bundles will be generated at:
- `target/bundled/Linkten.vst3`
- `target/bundled/Linkten.clap`
