use crate::state::{DecodedSample, LibraryEntry};
use directories::UserDirs;
use std::fs;
use std::path::{Path, PathBuf};
use std::time::UNIX_EPOCH;

/// Permanent folder where Linkten VST3 stores downloaded samples so FL Studio `.flp`
/// projects never lose sample references across reboots.
pub fn samples_dir() -> PathBuf {
    let base = UserDirs::new()
        .and_then(|u| u.document_dir().map(|p| p.to_path_buf()))
        .or_else(|| UserDirs::new().map(|u| u.home_dir().to_path_buf()))
        .unwrap_or_else(std::env::temp_dir);
    let dir = base.join("Linkten Samples");
    let _ = fs::create_dir_all(&dir);
    dir
}

/// Config directory for persisted Linkten VST3 session token (`%LOCALAPPDATA%\Linkten`).
pub fn config_dir() -> PathBuf {
    let dir = directories::ProjectDirs::from("app", "Linkten", "Linkten")
        .map(|p| p.config_dir().to_path_buf())
        .unwrap_or_else(|| samples_dir().join(".config"));
    let _ = fs::create_dir_all(&dir);
    dir
}

/// Produce a clean, Windows/macOS-safe filename stem for DAW projects.
pub fn sanitize_filename(raw: &str) -> String {
    let mut out = String::with_capacity(raw.len().min(84));
    for ch in raw.chars() {
        if out.len() >= 80 {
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

/// Choose a unique destination path inside `Linkten Samples/` without clobbering older saves.
pub fn unique_sample_path(title: &str, ext: &str) -> PathBuf {
    let dir = samples_dir();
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
/// for instant audition through FL Studio's mixer + real waveform + BPM estimation.
/// Non-WAV files (FLAC/MP3) still load as drag-ready sample cards!
pub fn load_sample_from_disk(
    path: &Path,
    title_override: Option<String>,
    platform: String,
    host_sample_rate: u32,
) -> Result<DecodedSample, String> {
    let meta = fs::metadata(path).map_err(|e| format!("Cannot read sample file: {e}"))?;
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
            stereo_pcm: Vec::new(),
            pcm_sample_rate: host_sample_rate,
            waveform_peaks: vec![0.18; 180],
            playable: false,
        });
    }

    let reader = hound::WavReader::open(path).map_err(|e| format!("WAV decode failed: {e}"))?;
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

/// Lightweight onset-energy autocorrelation BPM estimator (75..=170 BPM) over up to 35 seconds.
fn estimate_bpm(stereo: &[f32], sample_rate: u32) -> Option<u16> {
    let frames = stereo.len() / 2;
    let sr = sample_rate as usize;
    if frames < sr * 4 {
        return None;
    }
    let analyze_frames = frames.min(sr * 35);
    let hop = (sr / 100).max(1); // ~10 ms energy frames (~100 Hz envelope)
    let env_len = analyze_frames / hop;
    if env_len < 300 {
        return None;
    }

    let mut env = Vec::with_capacity(env_len);
    for i in 0..env_len {
        let s = i * hop;
        let e = (s + hop).min(analyze_frames);
        let mut sum = 0.0f32;
        for f in s..e {
            let m = 0.5 * (stereo[f * 2] + stereo[f * 2 + 1]);
            sum += m * m;
        }
        env.push((sum / (e - s).max(1) as f32).sqrt());
    }

    // Half-wave rectified onset flux
    let mut onset = vec![0.0f32; env_len];
    for i in 1..env_len {
        onset[i] = (env[i] - env[i - 1]).max(0.0);
    }

    let env_rate = sample_rate as f32 / hop as f32;
    let min_lag = ((60.0 / 172.0) * env_rate).round() as usize;
    let max_lag = ((60.0 / 74.0) * env_rate).round() as usize;
    if min_lag == 0 || max_lag >= env_len / 2 {
        return None;
    }

    let mut best_lag = 0usize;
    let mut best_score = 0.0f32;
    for lag in min_lag..=max_lag {
        let mut acc = 0.0f32;
        for i in 0..(env_len - lag) {
            acc += onset[i] * onset[i + lag];
        }
        if acc > best_score {
            best_score = acc;
            best_lag = lag;
        }
    }

    if best_lag == 0 || best_score <= 1e-6 {
        return None;
    }
    let bpm = (60.0 * env_rate / best_lag as f32).round() as u16;
    if (74..=174).contains(&bpm) {
        Some(bpm)
    } else {
        None
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn decodes_wav_resamples_builds_peaks_and_detects_120_bpm() {
        let tmp = std::env::temp_dir().join("linkten_vst3_unit_120bpm.wav");
        let spec = hound::WavSpec {
            channels: 2,
            sample_rate: 44100,
            bits_per_sample: 16,
            sample_format: hound::SampleFormat::Int,
        };
        let mut writer = hound::WavWriter::create(&tmp, spec).unwrap();
        // 8 seconds with crisp 120 BPM kick impulses (every 0.5s = 22050 samples)
        let total = 44100 * 8;
        for i in 0..total {
            let phase = i % 22050;
            let amp = if phase < 1200 {
                let env = 1.0 - (phase as f32 / 1200.0);
                let tone = (2.0 * std::f32::consts::PI * 90.0 * phase as f32 / 44100.0).sin();
                (tone * env * 28000.0) as i16
            } else {
                0
            };
            writer.write_sample(amp).unwrap();
            writer.write_sample(amp).unwrap();
        }
        writer.finalize().unwrap();

        let sample = load_sample_from_disk(&tmp, Some("Test Beat".into()), "YouTube".into(), 48000)
            .expect("WAV decode should succeed");
        let _ = std::fs::remove_file(&tmp);

        assert!(sample.playable);
        assert_eq!(sample.sample_rate, 44100);
        assert_eq!(sample.waveform_peaks.len(), 180);
        assert!((sample.duration_secs - 8.0).abs() < 0.05);
        // Resampled 44.1k -> 48k stereo
        let expected_frames = (8.0 * 48000.0) as usize;
        assert!((sample.stereo_pcm.len() / 2).abs_diff(expected_frames) < 16);
        let bpm = sample.estimated_bpm.expect("BPM should be detected");
        assert!((118..=122).contains(&bpm), "Expected ~120 BPM, got {bpm}");
    }
}

