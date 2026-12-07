use crate::state::{DecodedSample, LibraryEntry, MusicalKey};
use directories::UserDirs;
use std::fs;
use std::path::{Path, PathBuf};
use std::time::UNIX_EPOCH;

/// Permanent folder where Linkten VST3 stores samples when "Klasöre Kaydet" is enabled.
pub fn samples_dir() -> PathBuf {
    let base = UserDirs::new()
        .and_then(|u| u.document_dir().map(|p| p.to_path_buf()))
        .or_else(|| UserDirs::new().map(|u| u.home_dir().to_path_buf()))
        .unwrap_or_else(std::env::temp_dir);
    let dir = base.join("Linkten Samples");
    let _ = fs::create_dir_all(&dir);
    dir
}

/// Silent temp cache used in "Sadece Sürükle" mode so `Documents\Linkten Samples\` stays clean.
pub fn temp_drag_dir() -> PathBuf {
    let dir = std::env::temp_dir().join("LinktenDAW");
    let _ = fs::create_dir_all(&dir);
    dir
}

/// Keep the temp drag cache tidy (retain newest `max_keep` files so active FL sessions keep references).
pub fn prune_temp_drag_cache(max_keep: usize) {
    let dir = temp_drag_dir();
    let Ok(rd) = fs::read_dir(&dir) else {
        return;
    };
    let mut files: Vec<(u64, PathBuf)> = rd
        .flatten()
        .filter_map(|e| {
            let p = e.path();
            if !p.is_file() {
                return None;
            }
            let m = e
                .metadata()
                .ok()?
                .modified()
                .ok()?
                .duration_since(UNIX_EPOCH)
                .ok()?
                .as_secs();
            Some((m, p))
        })
        .collect();
    if files.len() <= max_keep {
        return;
    }
    files.sort_by(|a, b| b.0.cmp(&a.0));
    for (_, old_path) in files.into_iter().skip(max_keep) {
        let _ = fs::remove_file(old_path);
    }
}

/// Config directory for persisted Linkten VST3 session & settings (`%LOCALAPPDATA%\Linkten`).
pub fn config_dir() -> PathBuf {
    let dir = directories::ProjectDirs::from("app", "Linkten", "Linkten")
        .map(|p| p.config_dir().to_path_buf())
        .unwrap_or_else(|| temp_drag_dir().join(".config"));
    let _ = fs::create_dir_all(&dir);
    dir
}

/// Produce a clean, Windows/macOS-safe filename stem for DAW projects.
pub fn sanitize_filename(raw: &str) -> String {
    let mut out = String::with_capacity(raw.len().min(84));
    for ch in raw.chars() {
        if out.len() >= 76 {
            break;
        }
        let invalid = matches!(
            ch,
            '<' | '>' | ':' | '"' | '/' | '\\' | '|' | '?' | '*' | '\0'..='\x1f'
        );
        if invalid {
            out.push(' ');
        } else {
            out.push(ch);
        }
    }
    let collapsed = out.split_whitespace().collect::<Vec<_>>().join(" ");
    let trimmed = collapsed.trim_matches(|c| c == '.' || c == ' ');
    if trimmed.is_empty() {
        "Linkten Sample".to_string()
    } else {
        trimmed.to_string()
    }
}

/// Choose a unique destination path inside either `Documents\Linkten Samples\` or `%TEMP%\LinktenDAW\`.
pub fn unique_sample_path(title: &str, ext: &str, save_to_folder: bool) -> PathBuf {
    let dir = if save_to_folder {
        samples_dir()
    } else {
        prune_temp_drag_cache(24);
        temp_drag_dir()
    };
    let stem = sanitize_filename(title);
    let clean_ext = ext.trim_start_matches('.').to_ascii_lowercase();
    let first = dir.join(format!("{stem}.{clean_ext}"));
    if !first.exists() {
        return first;
    }
    for n in 2..=999 {
        let candidate = dir.join(format!("{stem} ({n}).{clean_ext}"));
        if !candidate.exists() {
            return candidate;
        }
    }
    dir.join(format!("{stem}-{}.{}", std::process::id(), clean_ext))
}

/// Copy an existing temporary sample permanently into `Documents\Linkten Samples\`.
pub fn save_sample_to_folder(sample: &DecodedSample) -> Result<PathBuf, String> {
    let ext = sample
        .path
        .extension()
        .and_then(|e| e.to_str())
        .unwrap_or("wav");
    let tagged_title = format_tagged_title(&sample.title, sample.estimated_bpm, sample.estimated_key.as_ref());
    let dest = unique_sample_path(&tagged_title, ext, true);
    fs::copy(&sample.path, &dest).map_err(|e| format!("Klasöre kaydedilemedi: {e}"))?;
    Ok(dest)
}

pub fn format_tagged_title(
    title: &str,
    bpm: Option<u16>,
    key: Option<&MusicalKey>,
) -> String {
    let clean = sanitize_filename(title);
    match (bpm, key) {
        (Some(b), Some(k)) => format!("{clean} [{b} BPM - {}]", k.short),
        (Some(b), None) => format!("{clean} [{b} BPM]"),
        (None, Some(k)) => format!("{clean} [{}]", k.short),
        (None, None) => clean,
    }
}

/// Prepare the exact file path to hand to FL Studio's Win32 OLE drag-and-drop.
/// When `embed_acid_bpm` is true and the file is a WAV with a detected BPM, injects a valid
/// RIFF `acid` + `smpl` chunk (tempo, beats, musical root key) so FL Studio immediately reads
/// the exact BPM & Key and locks the clip on-grid.
pub fn prepare_drag_file(sample: &DecodedSample, embed_acid_bpm: bool) -> PathBuf {
    let ext = sample
        .path
        .extension()
        .and_then(|e| e.to_str())
        .unwrap_or("")
        .to_ascii_lowercase();
    if !embed_acid_bpm || ext != "wav" {
        return sample.path.clone();
    }
    let Some(bpm) = sample.estimated_bpm else {
        return sample.path.clone();
    };
    let tagged = format_tagged_title(&sample.title, Some(bpm), sample.estimated_key.as_ref());
    let out_dir = if sample.is_temp {
        temp_drag_dir()
    } else {
        sample
            .path
            .parent()
            .map(Path::to_path_buf)
            .unwrap_or_else(temp_drag_dir)
    };
    let target = out_dir.join(format!("{}.wav", sanitize_filename(&tagged)));
    let root_midi = sample
        .estimated_key
        .as_ref()
        .map(|k| k.root_midi)
        .unwrap_or(60);
    if write_wav_with_acid_metadata(
        &sample.path,
        &target,
        bpm as f32,
        sample.duration_secs,
        root_midi,
    )
    .is_ok()
    {
        target
    } else {
        sample.path.clone()
    }
}

/// Losslessly copy all RIFF chunks of a WAV file (without touching PCM audio bytes),
/// strip any old `acid`/`smpl` chunks, and append spec-compliant `acid` (24-byte tempo/beats/key)
/// and `smpl` (36-byte MIDI unity root note) chunks recognized natively by FL Studio.
pub fn write_wav_with_acid_metadata(
    src_path: &Path,
    dst_path: &Path,
    bpm: f32,
    duration_secs: f32,
    root_midi: u8,
) -> Result<(), String> {
    let data = fs::read(src_path).map_err(|e| format!("WAV okunamadı: {e}"))?;
    if data.len() < 12 || &data[0..4] != b"RIFF" || &data[8..12] != b"WAVE" {
        return Err("Geçerli bir RIFF WAVE dosyası değil.".to_string());
    }

    let mut out = Vec::with_capacity(data.len() + 96);
    out.extend_from_slice(b"RIFF");
    out.extend_from_slice(&0u32.to_le_bytes()); // patched at end
    out.extend_from_slice(b"WAVE");

    let mut pos = 12usize;
    while pos + 8 <= data.len() {
        let id = &data[pos..pos + 4];
        let size = u32::from_le_bytes([
            data[pos + 4],
            data[pos + 5],
            data[pos + 6],
            data[pos + 7],
        ]) as usize;
        let padded = size + (size & 1);
        let end = (pos + 8 + size).min(data.len());
        if id != b"acid" && id != b"smpl" {
            out.extend_from_slice(id);
            let actual_size = (end - (pos + 8)) as u32;
            out.extend_from_slice(&actual_size.to_le_bytes());
            out.extend_from_slice(&data[pos + 8..end]);
            if (actual_size & 1) == 1 {
                out.push(0);
            }
        }
        let next = pos.saturating_add(8).saturating_add(padded);
        if next <= pos {
            break;
        }
        pos = next;
    }

    // Build 24-byte ACID chunk:
    // flags: 0x00 (stretchable beatmapped loop -> FL Studio reads tempo!)
    // root_note: MIDI note (e.g. 60=C4, 69=A4)
    // unknown1: 0x8000, unknown2: 0.0f32
    // num_beats: rounded beat count from duration * bpm / 60
    // meter_denom: 4, meter_num: 4, tempo: f32 BPM
    let clamped_bpm = bpm.clamp(40.0, 260.0);
    let beats = ((duration_secs.max(0.25) * clamped_bpm) / 60.0)
        .round()
        .clamp(1.0, 100_000.0) as u32;
    let mut acid = Vec::with_capacity(24);
    acid.extend_from_slice(&0u32.to_le_bytes()); // flags: stretchable loop
    acid.extend_from_slice(&(root_midi as u16).to_le_bytes());
    acid.extend_from_slice(&0x8000u16.to_le_bytes());
    acid.extend_from_slice(&0.0f32.to_le_bytes());
    acid.extend_from_slice(&beats.to_le_bytes());
    acid.extend_from_slice(&4u16.to_le_bytes()); // meter_denom
    acid.extend_from_slice(&4u16.to_le_bytes()); // meter_num
    acid.extend_from_slice(&clamped_bpm.to_le_bytes());
    out.extend_from_slice(b"acid");
    out.extend_from_slice(&(acid.len() as u32).to_le_bytes());
    out.extend_from_slice(&acid);

    // Build 36-byte `smpl` chunk (sets MIDI unity root note for Sampler / Channel Rack)
    let mut smpl = [0u8; 36];
    // sample_period in ns (~22675 for 44.1kHz)
    smpl[8..12].copy_from_slice(&22675u32.to_le_bytes());
    smpl[12..16].copy_from_slice(&(root_midi as u32).to_le_bytes()); // midi_unity_note
    out.extend_from_slice(b"smpl");
    out.extend_from_slice(&(smpl.len() as u32).to_le_bytes());
    out.extend_from_slice(&smpl);

    let riff_size = (out.len().saturating_sub(8)) as u32;
    out[4..8].copy_from_slice(&riff_size.to_le_bytes());

    // Atomic write via temp sibling when overwriting in-place
    if src_path == dst_path {
        let tmp = dst_path.with_extension("wav.tmp");
        fs::write(&tmp, &out).map_err(|e| format!("WAV yazılamadı: {e}"))?;
        fs::rename(&tmp, dst_path).map_err(|e| format!("WAV değiştirilemedi: {e}"))?;
    } else {
        fs::write(dst_path, &out).map_err(|e| format!("WAV yazılamadı: {e}"))?;
    }
    Ok(())
}

/// Scan `Linkten Samples/` sorted newest-first for the Library tab.
pub fn scan_library() -> Vec<LibraryEntry> {
    let dir = samples_dir();
    let mut entries = Vec::new();
    let Ok(rd) = fs::read_dir(&dir) else {
        return entries;
    };
    for item in rd.flatten() {
        let path = item.path();
        if !path.is_file() {
            continue;
        }
        let ext = path
            .extension()
            .and_then(|e| e.to_str())
            .unwrap_or("")
            .to_ascii_lowercase();
        if !matches!(ext.as_str(), "wav" | "flac" | "mp3" | "m4a" | "opus") {
            continue;
        }
        let meta = match item.metadata() {
            Ok(m) => m,
            Err(_) => continue,
        };
        let modified_epoch = meta
            .modified()
            .ok()
            .and_then(|t| t.duration_since(UNIX_EPOCH).ok())
            .map(|d| d.as_secs())
            .unwrap_or(0);
        let name = path
            .file_stem()
            .and_then(|s| s.to_str())
            .unwrap_or("Sample")
            .to_string();
        entries.push(LibraryEntry {
            name,
            path,
            size_bytes: meta.len(),
            ext,
            modified_epoch,
        });
    }
    entries.sort_by(|a, b| b.modified_epoch.cmp(&a.modified_epoch));
    entries.truncate(120);
    entries
}

/// Load a downloaded sample from disk. WAV files are decoded to interleaved stereo f32 PCM
/// for instant audition through FL Studio's mixer + real waveform + BPM & Musical Key detection.
pub fn load_sample_from_disk(
    path: &Path,
    title_override: Option<String>,
    platform: String,
    host_sample_rate: u32,
    is_temp: bool,
) -> Result<DecodedSample, String> {
    let meta = fs::metadata(path).map_err(|e| format!("Sample dosyası okunamadı: {e}"))?;
    let title = title_override.unwrap_or_else(|| {
        path.file_stem()
            .and_then(|s| s.to_str())
            .unwrap_or("Sample")
            .to_string()
    });
    let ext = path
        .extension()
        .and_then(|e| e.to_str())
        .unwrap_or("")
        .to_ascii_lowercase();

    if ext != "wav" {
        return Ok(DecodedSample {
            title,
            platform,
            path: path.to_path_buf(),
            file_size: meta.len(),
            sample_rate: host_sample_rate,
            duration_secs: 0.0,
            estimated_bpm: None,
            estimated_key: None,
            is_temp,
            stereo_pcm: Vec::new(),
            pcm_sample_rate: host_sample_rate,
            waveform_peaks: vec![0.18; 180],
            playable: false,
        });
    }

    let reader = hound::WavReader::open(path).map_err(|e| format!("WAV açılamadı: {e}"))?;
    let spec = reader.spec();
    let channels = spec.channels.max(1) as usize;
    let src_rate = spec.sample_rate.max(8000);

    // Cap decoded audition RAM to ~12 minutes stereo (~125 MB max) so giant files never OOM the DAW.
    let max_frames = (src_rate as usize) * 60 * 12;
    let mut raw_interleaved: Vec<f32> = Vec::new();
    match (spec.sample_format, spec.bits_per_sample) {
        (hound::SampleFormat::Float, _) => {
            for s in reader.into_samples::<f32>().take(max_frames * channels) {
                raw_interleaved.push(s.unwrap_or(0.0).clamp(-1.0, 1.0));
            }
        }
        (hound::SampleFormat::Int, bits) => {
            let scale = ((1i64 << (bits.saturating_sub(1).min(31))) as f32).max(1.0);
            for s in reader.into_samples::<i32>().take(max_frames * channels) {
                raw_interleaved.push((s.unwrap_or(0) as f32 / scale).clamp(-1.0, 1.0));
            }
        }
    }

    let src_frames = raw_interleaved.len() / channels;
    let duration_secs = src_frames as f32 / src_rate as f32;

    // Mix / expand to stereo interleaved [L, R, ...]
    let mut stereo_src = Vec::with_capacity(src_frames * 2);
    for f in 0..src_frames {
        let base = f * channels;
        let l = raw_interleaved[base];
        let r = if channels >= 2 {
            raw_interleaved[base + 1]
        } else {
            l
        };
        stereo_src.push(l);
        stereo_src.push(r);
    }

    let waveform_peaks = build_waveform_peaks(&stereo_src, 180);
    let estimated_bpm = estimate_bpm(&stereo_src, src_rate);
    let estimated_key = estimate_key(&stereo_src, src_rate);

    let target_rate = if host_sample_rate >= 8000 {
        host_sample_rate
    } else {
        src_rate
    };
    let stereo_pcm = if target_rate != src_rate && src_frames > 1 {
        resample_stereo_linear(&stereo_src, src_rate, target_rate)
    } else {
        stereo_src
    };

    Ok(DecodedSample {
        title,
        platform,
        path: path.to_path_buf(),
        file_size: meta.len(),
        sample_rate: src_rate,
        duration_secs,
        estimated_bpm,
        estimated_key,
        is_temp,
        stereo_pcm,
        pcm_sample_rate: target_rate,
        waveform_peaks,
        playable: true,
    })
}

fn resample_stereo_linear(src: &[f32], src_rate: u32, dst_rate: u32) -> Vec<f32> {
    let src_frames = src.len() / 2;
    if src_frames < 2 {
        return src.to_vec();
    }
    let ratio = src_rate as f64 / dst_rate as f64;
    let dst_frames = ((src_frames as f64) / ratio).round().max(1.0) as usize;
    let mut out = Vec::with_capacity(dst_frames * 2);
    for i in 0..dst_frames {
        let pos = i as f64 * ratio;
        let idx = (pos as usize).min(src_frames - 1);
        let next = (idx + 1).min(src_frames - 1);
        let frac = (pos - idx as f64) as f32;
        let l = src[idx * 2] * (1.0 - frac) + src[next * 2] * frac;
        let r = src[idx * 2 + 1] * (1.0 - frac) + src[next * 2 + 1] * frac;
        out.push(l);
        out.push(r);
    }
    out
}

fn build_waveform_peaks(stereo: &[f32], bins: usize) -> Vec<f32> {
    let frames = stereo.len() / 2;
    if frames == 0 || bins == 0 {
        return vec![0.08; bins];
    }
    let mut peaks = vec![0.0f32; bins];
    let mut global_max = 0.001f32;
    for b in 0..bins {
        let start = b * frames / bins;
        let end = ((b + 1) * frames / bins).max(start + 1).min(frames);
        let step = ((end - start) / 256).max(1);
        let mut peak = 0.0f32;
        let mut f = start;
        while f < end {
            let amp = stereo[f * 2].abs().max(stereo[f * 2 + 1].abs());
            if amp > peak {
                peak = amp;
            }
            f += step;
        }
        peaks[b] = peak;
        if peak > global_max {
            global_max = peak;
        }
    }
    for p in &mut peaks {
        *p = (*p / global_max).clamp(0.05, 1.0);
    }
    peaks
}

/// Multi-band (low kick/bass + full-band) onset-flux comb autocorrelation BPM estimator (75..=168 BPM).
fn estimate_bpm(stereo: &[f32], sample_rate: u32) -> Option<u16> {
    let frames = stereo.len() / 2;
    let sr = sample_rate as usize;
    if frames < sr * 3 {
        return None;
    }
    // Skip very first 1.5s if track is long enough (avoids silence/fade-in skew)
    let start_frame = if frames > sr * 20 { (sr * 3) / 2 } else { 0 };
    let analyze_frames = (frames - start_frame).min(sr * 42);
    let hop = (sr / 120).max(1); // ~8.3ms frames (~120 Hz envelope resolution)
    let env_len = analyze_frames / hop;
    if env_len < 240 {
        return None;
    }

    // 1-pole lowpass (~180 Hz) isolates kick drum transients alongside full-band onset energy
    let lp_alpha = (2.0 * std::f32::consts::PI * 180.0 / sample_rate as f32).clamp(0.005, 0.25);
    let mut lp_state = 0.0f32;
    let mut env_full = Vec::with_capacity(env_len);
    let mut env_low = Vec::with_capacity(env_len);

    for i in 0..env_len {
        let s = start_frame + i * hop;
        let e = (s + hop).min(start_frame + analyze_frames);
        let mut sum_full = 0.0f32;
        let mut sum_low = 0.0f32;
        for f in s..e {
            let m = 0.5 * (stereo[f * 2] + stereo[f * 2 + 1]);
            lp_state += lp_alpha * (m - lp_state);
            sum_full += m * m;
            sum_low += lp_state * lp_state;
        }
        let n = (e - s).max(1) as f32;
        env_full.push((sum_full / n).sqrt());
        env_low.push((sum_low / n).sqrt());
    }

    // Half-wave rectified onset strength weighted toward low-end beats + full-band transients
    let mut onset = vec![0.0f32; env_len];
    let mut mean = 0.0f32;
    for i in 1..env_len {
        let df = (env_full[i] - env_full[i - 1]).max(0.0);
        let dl = (env_low[i] - env_low[i - 1]).max(0.0);
        let v = df * 0.45 + dl * 0.55;
        onset[i] = v;
        mean += v;
    }
    mean /= env_len as f32;
    for v in &mut onset {
        *v = (*v - mean * 0.35).max(0.0);
    }

    let env_rate = sample_rate as f32 / hop as f32;
    let min_lag = ((60.0 / 172.0) * env_rate).round() as usize;
    let max_lag = ((60.0 / 72.0) * env_rate).round() as usize;
    if min_lag == 0 || max_lag >= env_len / 2 {
        return None;
    }

    // Compute raw autocorrelation for all lags up to max_lag * 2
    let ac_limit = (max_lag * 2).min(env_len / 2);
    let mut ac = vec![0.0f32; ac_limit + 1];
    for lag in (min_lag / 2).max(1)..=ac_limit {
        let mut acc = 0.0f32;
        let n = env_len - lag;
        for i in 0..n {
            acc += onset[i] * onset[i + lag];
        }
        ac[lag] = acc / n as f32;
    }

    // Comb-weighted score with mild perceptual prior centered around 118 BPM
    let mut best_lag = 0usize;
    let mut best_score = 0.0f32;
    let mut scores = vec![0.0f32; max_lag + 1];
    for lag in min_lag..=max_lag {
        let bpm = 60.0 * env_rate / lag as f32;
        let prior = (-0.5 * ((bpm / 118.0).ln() / 0.52).powi(2)).exp();
        let h2 = if lag * 2 <= ac_limit { ac[lag * 2] } else { 0.0 };
        let half = ac[lag / 2];
        let score = (ac[lag] + 0.50 * h2 + 0.20 * half) * (0.75 + 0.25 * prior);
        scores[lag] = score;
        if score > best_score {
            best_score = score;
            best_lag = lag;
        }
    }

    if best_lag == 0 || best_score <= 1e-7 {
        return None;
    }

    // Parabolic interpolation around peak lag for sub-frame precision
    let refined_lag = if best_lag > min_lag && best_lag < max_lag {
        let y0 = scores[best_lag - 1];
        let y1 = scores[best_lag];
        let y2 = scores[best_lag + 1];
        let denom = y0 - 2.0 * y1 + y2;
        if denom.abs() > 1e-9 {
            best_lag as f32 + (0.5 * (y0 - y2) / denom).clamp(-0.5, 0.5)
        } else {
            best_lag as f32
        }
    } else {
        best_lag as f32
    };

    let mut bpm = (60.0 * env_rate) / refined_lag;
    while bpm < 74.0 {
        bpm *= 2.0;
    }
    while bpm > 170.0 {
        bpm *= 0.5;
    }
    Some(bpm.round() as u16)
}

/// Fast Goertzel Pitch-Class Profile (Chroma) + Krumhansl-Schmuckler / Temperley
/// 24-key correlation detector (`C maj`..`B maj`, `C min`..`B min`).
fn estimate_key(stereo: &[f32], sample_rate: u32) -> Option<MusicalKey> {
    let frames = stereo.len() / 2;
    let sr = sample_rate as usize;
    if frames < sr / 2 {
        return None;
    }

    // Analyze up to 45 seconds (skip initial 1.5s intro if long track)
    let start_frame = if frames > sr * 20 { (sr * 3) / 2 } else { 0 };
    let analyze_frames = (frames - start_frame).min(sr * 45);

    // Downsample to ~11025 Hz mono (4x decimation at 44.1/48kHz) — covers C2..B5 (65..988 Hz) cleanly & fast!
    let decim = (sr / 11025).max(1);
    let eff_sr = sample_rate as f64 / decim as f64;
    let mono_len = analyze_frames / decim;
    let win_len = 2048usize; // ~186 ms window -> ~5.4 Hz resolution (resolves C2=65.4 vs C#2=69.3 Hz!)
    if mono_len < win_len {
        return None;
    }

    let mut mono = Vec::with_capacity(mono_len);
    for i in 0..mono_len {
        let f = start_frame + i * decim;
        mono.push(0.5 * (stereo[f * 2] + stereo[f * 2 + 1]));
    }

    // Precompute Hann window
    let hann: Vec<f32> = (0..win_len)
        .map(|n| {
            0.5 * (1.0 - (2.0 * std::f32::consts::PI * n as f32 / (win_len - 1) as f32).cos())
        })
        .collect();

    // Precompute Goertzel coefficients for 48 musical notes: MIDI 36 (C2) .. MIDI 83 (B5)
    let mut coeffs = [0.0f32; 48];
    for (idx, c) in coeffs.iter_mut().enumerate() {
        let midi = 36 + idx as i32;
        let freq = 440.0 * 2.0f64.powf((midi - 69) as f64 / 12.0);
        let omega = 2.0 * std::f64::consts::PI * freq / eff_sr;
        *c = (2.0 * omega.cos()) as f32;
    }

    // Sample up to 64 evenly-spaced analysis frames across the audio
    let max_windows = 64usize;
    let hop = ((mono_len - win_len) / max_windows).max(win_len / 2);
    let mut chroma = [0.0f64; 12];
    let mut windowed = vec![0.0f32; win_len];

    let mut pos = 0usize;
    while pos + win_len <= mono_len {
        // Check frame RMS to skip near-silent gaps
        let mut energy = 0.0f32;
        for i in 0..win_len {
            let s = mono[pos + i] * hann[i];
            windowed[i] = s;
            energy += s * s;
        }
        if energy > 1e-5 {
            for (note_idx, &coeff) in coeffs.iter().enumerate() {
                let mut s1 = 0.0f32;
                let mut s2 = 0.0f32;
                for &x in &windowed {
                    let s0 = x + coeff * s1 - s2;
                    s2 = s1;
                    s1 = s0;
                }
                let power = (s1 * s1 + s2 * s2 - coeff * s1 * s2).max(0.0) as f64;
                // Slightly emphasize bass/midrange fundamentals (C2..B4)
                let octave_weight = match note_idx / 12 {
                    0 => 1.05,
                    1 => 1.25,
                    2 => 1.15,
                    _ => 0.85,
                };
                chroma[note_idx % 12] += power.sqrt() * octave_weight;
            }
        }
        pos += hop;
    }

    let chroma_norm: f64 = chroma.iter().map(|v| v * v).sum::<f64>().sqrt();
    if chroma_norm <= 1e-6 {
        return None;
    }
    for v in &mut chroma {
        *v /= chroma_norm;
    }

    // Temperley / Krumhansl-Kessler perceptual major & minor key profiles
    const MAJOR_PROFILE: [f64; 12] = [
        6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88,
    ];
    const MINOR_PROFILE: [f64; 12] = [
        6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17,
    ];
    const NOTE_NAMES: [&str; 12] = [
        "C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B",
    ];

    let mut best_pc = 0usize;
    let mut best_minor = false;
    let mut best_corr = f64::NEG_INFINITY;

    for pc in 0..12 {
        let mut rotated = [0.0f64; 12];
        for i in 0..12 {
            rotated[i] = chroma[(pc + i) % 12];
        }
        let maj_r = pearson_12(&rotated, &MAJOR_PROFILE);
        if maj_r > best_corr {
            best_corr = maj_r;
            best_pc = pc;
            best_minor = false;
        }
        let min_r = pearson_12(&rotated, &MINOR_PROFILE);
        if min_r > best_corr {
            best_corr = min_r;
            best_pc = pc;
            best_minor = true;
        }
    }

    if best_corr < 0.15 {
        return None;
    }

    let note = NOTE_NAMES[best_pc];
    let (name, short) = if best_minor {
        (format!("{note} min"), format!("{note}m"))
    } else {
        (format!("{note} maj"), format!("{note}maj"))
    };
    Some(MusicalKey {
        name,
        short,
        root_midi: 60 + best_pc as u8,
        is_minor: best_minor,
    })
}

fn pearson_12(x: &[f64; 12], y: &[f64; 12]) -> f64 {
    let mx: f64 = x.iter().sum::<f64>() / 12.0;
    let my: f64 = y.iter().sum::<f64>() / 12.0;
    let mut num = 0.0;
    let mut dx2 = 0.0;
    let mut dy2 = 0.0;
    for i in 0..12 {
        let dx = x[i] - mx;
        let dy = y[i] - my;
        num += dx * dy;
        dx2 += dx * dx;
        dy2 += dy * dy;
    }
    let denom = (dx2 * dy2).sqrt();
    if denom <= 1e-12 {
        0.0
    } else {
        num / denom
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn decodes_wav_detects_bpm_key_and_writes_acid_metadata() {
        let tmp = std::env::temp_dir().join("linkten_vst3_unit_test_v11.wav");
        let acid_out = std::env::temp_dir().join("linkten_vst3_unit_test_v11_acid.wav");
        let spec = hound::WavSpec {
            channels: 2,
            sample_rate: 44100,
            bits_per_sample: 16,
            sample_format: hound::SampleFormat::Int,
        };
        let mut writer = hound::WavWriter::create(&tmp, spec).unwrap();
        let total = 44100 * 6;
        let beat_samples = 44100 / 2; // 120 BPM (0.5 s per beat)
        // A minor triad: A3 (220 Hz), C4 (261.63 Hz), E4 (329.63 Hz), A2 (110 Hz)
        for i in 0..total {
            let phase_in_beat = i % beat_samples;
            let env = if phase_in_beat < 1600 {
                1.0 - (phase_in_beat as f32 / 1600.0)
            } else {
                0.28
            };
            let t = i as f32 / 44100.0;
            let chord = 0.35 * (2.0 * std::f32::consts::PI * 110.0 * t).sin()
                + 0.30 * (2.0 * std::f32::consts::PI * 220.0 * t).sin()
                + 0.25 * (2.0 * std::f32::consts::PI * 261.6256 * t).sin()
                + 0.25 * (2.0 * std::f32::consts::PI * 329.6276 * t).sin();
            let s = (chord * env * 0.7 * i16::MAX as f32) as i16;
            writer.write_sample(s).unwrap();
            writer.write_sample(s).unwrap();
        }
        writer.finalize().unwrap();

        let sample =
            load_sample_from_disk(&tmp, Some("Test Beat".into()), "YouTube".into(), 48000, true)
                .unwrap();
        assert!(sample.playable);
        assert_eq!(sample.waveform_peaks.len(), 180);
        assert!((sample.duration_secs - 6.0).abs() < 0.05);
        assert!(
            sample.estimated_bpm.map(|b| (b as i32 - 120).abs() <= 2).unwrap_or(false),
            "expected ~120 BPM, got {:?}",
            sample.estimated_bpm
        );
        let key = sample.estimated_key.as_ref().expect("expected A min key");
        assert_eq!(key.name, "A min", "expected A min, got {:?}", key);
        assert_eq!(key.root_midi, 69);

        // Verify ACID + smpl chunk writer produces valid decodable WAV with exact tempo
        write_wav_with_acid_metadata(&tmp, &acid_out, 120.0, sample.duration_secs, key.root_midi)
            .unwrap();
        let bytes = fs::read(&acid_out).unwrap();
        assert_eq!(&bytes[0..4], b"RIFF");
        assert_eq!(&bytes[8..12], b"WAVE");
        let acid_pos = bytes
            .windows(4)
            .position(|w| w == b"acid")
            .expect("acid chunk missing");
        let tempo_offset = acid_pos + 8 + 20;
        let tempo_f32 = f32::from_le_bytes([
            bytes[tempo_offset],
            bytes[tempo_offset + 1],
            bytes[tempo_offset + 2],
            bytes[tempo_offset + 3],
        ]);
        assert!((tempo_f32 - 120.0).abs() < 0.01);
        assert!(bytes.windows(4).any(|w| w == b"smpl"));
        // Hound must still cleanly read the ACIDized WAV
        let reread = hound::WavReader::open(&acid_out).unwrap();
        assert_eq!(reread.spec().sample_rate, 44100);

        let _ = fs::remove_file(&tmp);
        let _ = fs::remove_file(&acid_out);
    }
}
