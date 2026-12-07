use parking_lot::{Mutex, RwLock};
use std::path::PathBuf;
use std::sync::atomic::{AtomicBool, AtomicU32, AtomicUsize, Ordering};
use std::sync::Arc;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum AudioFormat {
    Wav,
    Flac,
    Mp3,
}

impl AudioFormat {
    pub fn as_api_str(self) -> &'static str {
        match self {
            AudioFormat::Wav => "wav",
            AudioFormat::Flac => "flac",
            AudioFormat::Mp3 => "mp3",
        }
    }

    pub fn ext(self) -> &'static str {
        self.as_api_str()
    }

    pub fn label(self) -> &'static str {
        match self {
            AudioFormat::Wav => "WAV · Stüdyo",
            AudioFormat::Flac => "FLAC · Kayıpsız",
            AudioFormat::Mp3 => "MP3 · 320k",
        }
    }

    pub fn is_lossless(self) -> bool {
        matches!(self, AudioFormat::Wav | AudioFormat::Flac)
    }
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum UiTab {
    Link,
    Search,
    Library,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum SearchSource {
    YouTubeMusic,
    Spotify,
}

impl SearchSource {
    pub fn as_api_str(self) -> &'static str {
        match self {
            SearchSource::YouTubeMusic => "ytm",
            SearchSource::Spotify => "spotify",
        }
    }
}

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct MusicalKey {
    /// Human-readable label, e.g. `"A min"` or `"C# maj"`.
    pub name: String,
    /// Compact filename-safe tag, e.g. `"Am"` or `"C#maj"`.
    pub short: String,
    /// MIDI root note around C4..B4 (`60..=71`) for WAV ACID/smpl chunks.
    pub root_midi: u8,
    #[allow(dead_code)]
    pub is_minor: bool,
}

#[derive(Clone, Debug)]
pub struct DecodedSample {
    pub title: String,
    #[allow(dead_code)]
    pub platform: String,
    pub path: PathBuf,
    pub file_size: u64,
    pub sample_rate: u32,
    pub duration_secs: f32,
    pub estimated_bpm: Option<u16>,
    pub estimated_key: Option<MusicalKey>,
    /// True when stored in the silent temp drag cache rather than `Documents\Linkten Samples\`.
    pub is_temp: bool,
    /// Interleaved stereo [L, R, L, R, ...] resampled to host sample rate (or native if not yet set).
    pub stereo_pcm: Vec<f32>,
    /// Native sample rate of `stereo_pcm` before host playback ratio.
    #[allow(dead_code)]
    pub pcm_sample_rate: u32,
    /// Normalized 0.0..=1.0 amplitude peaks across 180 horizontal bins for waveform drawing.
    pub waveform_peaks: Vec<f32>,
    /// True if decoded PCM is playable directly through FL Studio's mixer (WAV).
    pub playable: bool,
}

#[derive(Clone, Debug)]
pub struct SearchTrack {
    pub title: String,
    pub artist: String,
    pub duration: Option<f64>,
    pub url: String,
    #[allow(dead_code)]
    pub platform: String,
    pub raw_json: serde_json::Value,
}

#[derive(Clone, Debug)]
pub struct LibraryEntry {
    pub name: String,
    pub path: PathBuf,
    pub size_bytes: u64,
    pub ext: String,
    pub modified_epoch: u64,
}

#[derive(Clone, Debug)]
pub struct JobProgress {
    pub active: bool,
    pub job_id: Option<String>,
    pub phase: String,
    pub progress: f32,
    pub title: Option<String>,
    pub detail: String,
}

impl Default for JobProgress {
    fn default() -> Self {
        Self {
            active: false,
            job_id: None,
            phase: String::new(),
            progress: 0.0,
            title: None,
            detail: String::new(),
        }
    }
}

#[derive(Clone, Debug, Default)]
pub struct AccountState {
    pub signed_in: bool,
    pub display_name: String,
    pub email: String,
    pub plan: String,
}

#[derive(Clone, Debug)]
pub struct UiSnapshot {
    pub server_url: String,
    pub url_input: String,
    pub format: AudioFormat,
    pub trim_enabled: bool,
    pub trim_start: String,
    pub trim_end: String,
    pub loudnorm: bool,
    pub sponsorblock: bool,
    /// When false ("Sadece Sürükle"), downloads go to silent temp cache instead of Documents\Linkten Samples\.
    pub save_to_samples_folder: bool,
    /// When true ("BPM Eşitle"), embeds ACID tempo/key metadata in WAV + copies BPM on drag.
    pub sync_bpm_on_drag: bool,
    pub tab: UiTab,
    pub search_query: String,
    pub search_source: SearchSource,
    pub search_busy: bool,
    pub search_results: Vec<SearchTrack>,
    pub library: Vec<LibraryEntry>,
    pub job: JobProgress,
    pub error: Option<String>,
    pub notice: Option<String>,
    pub account: AccountState,
    pub show_account_drawer: bool,
    pub login_email: String,
    pub login_password: String,
    pub login_busy: bool,
}

impl Default for UiSnapshot {
    fn default() -> Self {
        Self {
            server_url: "https://linkten.app".to_string(),
            url_input: String::new(),
            format: AudioFormat::Wav,
            trim_enabled: false,
            trim_start: "0".to_string(),
            trim_end: "15".to_string(),
            loudnorm: false,
            sponsorblock: false,
            save_to_samples_folder: false,
            sync_bpm_on_drag: true,
            tab: UiTab::Link,
            search_query: String::new(),
            search_source: SearchSource::YouTubeMusic,
            search_busy: false,
            search_results: Vec::new(),
            library: Vec::new(),
            job: JobProgress::default(),
            error: None,
            notice: None,
            account: AccountState::default(),
            show_account_drawer: false,
            login_email: String::new(),
            login_password: String::new(),
            login_busy: false,
        }
    }
}

pub struct SharedState {
    /// Active decoded sample read by the audio thread via wait-free `try_read`.
    pub active_sample: RwLock<Option<Arc<DecodedSample>>>,
    /// Current playback frame index inside `active_sample.stereo_pcm` (stereo frames, not samples).
    pub playhead_frame: AtomicUsize,
    /// True while auditioning through the DAW mixer.
    pub is_playing: AtomicBool,
    /// Current DAW host sample rate (stored as u32 Hz).
    pub host_sample_rate: AtomicU32,
    /// Current DAW host project tempo * 100 (e.g. 13000 = 130.00 BPM, 0 = unknown).
    pub host_bpm_x100: AtomicU32,
    /// Cancel signal for active HTTP/download job.
    pub cancel_flag: AtomicBool,
    /// UI state synchronized between background worker and egui editor.
    pub ui: Mutex<UiSnapshot>,
    /// Persistent session cookie value (`video_auth=<token>`) when signed in.
    pub session_cookie: Mutex<Option<String>>,
    /// Shared HTTP agent (keeps guest session cookies across inspect/poll/download/cancel).
    pub http_agent: ureq::Agent,
    /// Clipboard text queued by our Win32 Ctrl+V hook for immediate insertion into the active TextEdit.
    pub pending_paste: Mutex<Option<String>>,
    /// Signals that the focused text input should be copied to clipboard (Ctrl+C backup).
    pub pending_copy_request: AtomicBool,
}

impl SharedState {
    pub fn new() -> Arc<Self> {
        let http_agent = ureq::AgentBuilder::new()
            .timeout_connect(std::time::Duration::from_secs(12))
            .timeout_read(std::time::Duration::from_secs(90))
            .timeout_write(std::time::Duration::from_secs(15))
            .user_agent("Linkten-VST3/1.1")
            .build();
        Arc::new(Self {
            active_sample: RwLock::new(None),
            playhead_frame: AtomicUsize::new(0),
            is_playing: AtomicBool::new(false),
            host_sample_rate: AtomicU32::new(44100),
            host_bpm_x100: AtomicU32::new(0),
            cancel_flag: AtomicBool::new(false),
            ui: Mutex::new(UiSnapshot::default()),
            session_cookie: Mutex::new(None),
            http_agent,
            pending_paste: Mutex::new(None),
            pending_copy_request: AtomicBool::new(false),
        })
    }

    pub fn load_sample(&self, sample: Arc<DecodedSample>, auto_play: bool) {
        self.is_playing.store(false, Ordering::Release);
        self.playhead_frame.store(0, Ordering::Release);
        let playable = sample.playable;
        *self.active_sample.write() = Some(sample);
        if auto_play && playable {
            self.is_playing.store(true, Ordering::Release);
        }
    }

    pub fn set_playhead_ratio(&self, ratio: f32) {
        let guard = self.active_sample.read();
        if let Some(sample) = guard.as_ref() {
            let total_frames = sample.stereo_pcm.len() / 2;
            if total_frames > 0 {
                let target = ((ratio.clamp(0.0, 1.0)) * (total_frames - 1) as f32) as usize;
                self.playhead_frame.store(target, Ordering::Release);
            }
        }
    }

    pub fn toggle_play(&self) {
        let playable = self
            .active_sample
            .read()
            .as_ref()
            .map(|s| s.playable && !s.stereo_pcm.is_empty())
            .unwrap_or(false);
        if !playable {
            self.is_playing.store(false, Ordering::Release);
            return;
        }
        let currently = self.is_playing.load(Ordering::Acquire);
        if !currently {
            let total = self
                .active_sample
                .read()
                .as_ref()
                .map(|s| s.stereo_pcm.len() / 2)
                .unwrap_or(0);
            if total > 0 && self.playhead_frame.load(Ordering::Acquire) + 32 >= total {
                self.playhead_frame.store(0, Ordering::Release);
            }
            self.is_playing.store(true, Ordering::Release);
        } else {
            self.is_playing.store(false, Ordering::Release);
        }
    }
}
