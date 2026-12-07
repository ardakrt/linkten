mod api;
mod audio;
mod drag_drop;
mod editor;
mod state;
mod win_focus;

use nih_plug::prelude::*;
use nih_plug_egui::EguiState;
use state::SharedState;
use std::sync::atomic::Ordering;
use std::sync::Arc;

pub struct LinktenPlugin {
    params: Arc<LinktenParams>,
    shared: Arc<SharedState>,
}

#[derive(Params)]
pub struct LinktenParams {
    #[persist = "editor-state"]
    editor_state: Arc<EguiState>,

    #[id = "gain"]
    pub gain: FloatParam,

    #[id = "loop"]
    pub loop_playback: BoolParam,
}

impl Default for LinktenParams {
    fn default() -> Self {
        Self {
            editor_state: editor::default_state(),
            gain: FloatParam::new(
                "Audition Gain",
                util::db_to_gain(0.0),
                FloatRange::Skewed {
                    min: util::db_to_gain(-24.0),
                    max: util::db_to_gain(6.0),
                    factor: FloatRange::gain_skew_factor(-24.0, 6.0),
                },
            )
            .with_smoother(SmoothingStyle::Logarithmic(20.0))
            .with_unit(" dB")
            .with_value_to_string(formatters::v2s_f32_gain_to_db(1))
            .with_string_to_value(formatters::s2v_f32_gain_to_db()),
            loop_playback: BoolParam::new("Loop Sample", false),
        }
    }
}

impl Default for LinktenPlugin {
    fn default() -> Self {
        let shared = SharedState::new();
        api::restore_session_async(shared.clone());
        Self {
            params: Arc::new(LinktenParams::default()),
            shared,
        }
    }
}

impl Plugin for LinktenPlugin {
    const NAME: &'static str = "Linkten";
    const VENDOR: &'static str = "Linkten";
    const URL: &'static str = "https://linkten.app";
    const EMAIL: &'static str = "support@linkten.app";
    const VERSION: &'static str = env!("CARGO_PKG_VERSION");

    // Works both on FL Studio Mixer FX inserts (2-in/2-out pass-through + mix)
    // and as a standalone generator/instrument (0-in/2-out)!
    const AUDIO_IO_LAYOUTS: &'static [AudioIOLayout] = &[
        AudioIOLayout {
            main_input_channels: NonZeroU32::new(2),
            main_output_channels: NonZeroU32::new(2),
            ..AudioIOLayout::const_default()
        },
        AudioIOLayout {
            main_input_channels: None,
            main_output_channels: NonZeroU32::new(2),
            ..AudioIOLayout::const_default()
        },
    ];

    const MIDI_INPUT: MidiConfig = MidiConfig::None;
    const SAMPLE_ACCURATE_AUTOMATION: bool = true;

    type SysExMessage = ();
    type BackgroundTask = ();

    fn params(&self) -> Arc<dyn Params> {
        self.params.clone()
    }

    fn editor(&mut self, _async_executor: AsyncExecutor<Self>) -> Option<Box<dyn Editor>> {
        editor::create(
            self.params.clone(),
            self.shared.clone(),
            self.params.editor_state.clone(),
        )
    }

    fn initialize(
        &mut self,
        _audio_io_layout: &AudioIOLayout,
        buffer_config: &BufferConfig,
        _context: &mut impl InitContext<Self>,
    ) -> bool {
        let sr = buffer_config.sample_rate.round().max(8000.0) as u32;
        self.shared.host_sample_rate.store(sr, Ordering::Release);
        true
    }

    fn reset(&mut self) {
        self.shared.is_playing.store(false, Ordering::Release);
        self.shared.playhead_frame.store(0, Ordering::Release);
    }

    fn process(
        &mut self,
        buffer: &mut Buffer,
        _aux: &mut AuxiliaryBuffers,
        context: &mut impl ProcessContext<Self>,
    ) -> ProcessStatus {
        if let Some(tempo) = context.transport().tempo {
            if tempo.is_finite() && (20.0..=999.0).contains(&tempo) {
                let encoded = (tempo * 100.0).round() as u32;
                self.shared.host_bpm_x100.store(encoded, Ordering::Relaxed);
            }
        }
        if !self.shared.is_playing.load(Ordering::Acquire) {
            return ProcessStatus::Normal;
        }

        // Wait-free read on audio thread: never blocks if UI swaps a new sample.
        let Some(guard) = self.shared.active_sample.try_read() else {
            return ProcessStatus::Normal;
        };
        let Some(sample) = guard.as_ref() else {
            return ProcessStatus::Normal;
        };
        if !sample.playable || sample.stereo_pcm.len() < 2 {
            return ProcessStatus::Normal;
        }

        let total_frames = sample.stereo_pcm.len() / 2;
        let loop_on = self.params.loop_playback.value();
        let mut frame = self.shared.playhead_frame.load(Ordering::Acquire);

        for mut channel_samples in buffer.iter_samples() {
            let gain = self.params.gain.smoothed.next();
            if frame >= total_frames {
                if loop_on {
                    frame = 0;
                } else {
                    self.shared.is_playing.store(false, Ordering::Release);
                    frame = 0;
                    break;
                }
            }
            let base = frame * 2;
            let l = sample.stereo_pcm[base] * gain;
            let r = sample.stereo_pcm[base + 1] * gain;
            frame += 1;

            let mut ch = channel_samples.iter_mut();
            if let Some(out_l) = ch.next() {
                *out_l += l;
            }
            if let Some(out_r) = ch.next() {
                *out_r += r;
            }
        }

        self.shared.playhead_frame.store(frame, Ordering::Release);
        ProcessStatus::Normal
    }
}

impl ClapPlugin for LinktenPlugin {
    const CLAP_ID: &'static str = "app.linkten.vst3";
    const CLAP_DESCRIPTION: Option<&'static str> =
        Some("Pull, trim, audition, and drag WAV/FLAC/MP3 samples from 14 platforms into your DAW");
    const CLAP_MANUAL_URL: Option<&'static str> = Some("https://linkten.app");
    const CLAP_SUPPORT_URL: Option<&'static str> = Some("https://github.com/ardakrt/linkten");
    const CLAP_FEATURES: &'static [ClapFeature] = &[
        ClapFeature::AudioEffect,
        ClapFeature::Utility,
        ClapFeature::Stereo,
    ];
}

impl Vst3Plugin for LinktenPlugin {
    const VST3_CLASS_ID: [u8; 16] = *b"LinktenDAWPlug01";
    const VST3_SUBCATEGORIES: &'static [Vst3SubCategory] = &[
        Vst3SubCategory::Fx,
        Vst3SubCategory::Tools,
    ];
}

nih_export_clap!(LinktenPlugin);
nih_export_vst3!(LinktenPlugin);
