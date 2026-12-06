use crate::api;
use crate::audio;
use crate::drag_drop;
use crate::state::{AudioFormat, SearchSource, SharedState, UiTab};
use crate::LinktenParams;
use nih_plug::prelude::*;
use nih_plug_egui::egui::{
    self, Align, Align2, Color32, CornerRadius, FontId, Frame, Layout, Margin, Pos2, Rect, Sense,
    Stroke, StrokeKind, Vec2,
};
use nih_plug_egui::{create_egui_editor, EguiState};
use std::sync::atomic::Ordering;
use std::sync::Arc;

// Linkten Akis Monochrome Obsidian-Glass Palette
const BG_CANVAS: Color32 = Color32::from_rgb(8, 9, 11);
const BG_SURFACE: Color32 = Color32::from_rgb(17, 18, 22);
const BG_ELEVATED: Color32 = Color32::from_rgb(24, 26, 32);
const BG_INPUT: Color32 = Color32::from_rgb(13, 14, 18);
const LINE_SOFT: Color32 = Color32::from_rgba_premultiplied(255, 255, 255, 24);
const LINE_STRONG: Color32 = Color32::from_rgba_premultiplied(255, 255, 255, 52);
const INK_PRIMARY: Color32 = Color32::from_rgb(246, 246, 247);
const INK_MUTED: Color32 = Color32::from_rgb(154, 157, 168);
const INK_DARK: Color32 = Color32::from_rgb(9, 10, 13);
const ERR_BG: Color32 = Color32::from_rgb(44, 18, 20);
const ERR_INK: Color32 = Color32::from_rgb(252, 165, 165);

pub fn default_state() -> Arc<EguiState> {
    EguiState::from_size(760, 540)
}

pub fn create(
    params: Arc<LinktenParams>,
    shared: Arc<SharedState>,
    editor_state: Arc<EguiState>,
) -> Option<Box<dyn Editor>> {
    create_egui_editor(
        editor_state,
        (),
        |ctx, _| {
            apply_akis_theme(ctx);
        },
        move |ctx, setter, _| {
            // Keep waveform playhead & active download progress animating smoothly
            let active_job = shared.ui.lock().job.active;
            let playing = shared.is_playing.load(Ordering::Acquire);
            if active_job || playing {
                ctx.request_repaint_after(std::time::Duration::from_millis(33));
            }

            egui::CentralPanel::default()
                .frame(Frame::NONE.fill(BG_CANVAS).inner_margin(Margin::same(16)))
                .show(ctx, |ui| {
                    render_header(ui, &shared);
                    ui.add_space(10.0);

                    let show_acct = shared.ui.lock().show_account_drawer;
                    if show_acct {
                        render_account_drawer(ui, &shared);
                        ui.add_space(10.0);
                    }

                    let tab = shared.ui.lock().tab;
                    match tab {
                        UiTab::Link => render_link_tab(ui, &shared),
                        UiTab::Search => render_search_tab(ui, &shared),
                        UiTab::Library => render_library_tab(ui, &shared),
                    }

                    ui.add_space(10.0);
                    render_status_banners(ui, &shared);
                    render_waveform_deck(ui, &params, setter, &shared);
                });
        },
    )
}

fn apply_akis_theme(ctx: &egui::Context) {
    let mut visuals = egui::Visuals::dark();
    visuals.panel_fill = BG_CANVAS;
    visuals.window_fill = BG_SURFACE;
    visuals.extreme_bg_color = BG_INPUT;
    visuals.faint_bg_color = BG_SURFACE;
    visuals.override_text_color = Some(INK_PRIMARY);
    visuals.widgets.noninteractive.bg_fill = BG_SURFACE;
    visuals.widgets.noninteractive.bg_stroke = Stroke::new(1.0_f32, LINE_SOFT);
    visuals.widgets.inactive.bg_fill = BG_ELEVATED;
    visuals.widgets.inactive.bg_stroke = Stroke::new(1.0_f32, LINE_SOFT);
    visuals.widgets.inactive.corner_radius = CornerRadius::same(10);
    visuals.widgets.hovered.bg_fill = Color32::from_rgb(36, 39, 48);
    visuals.widgets.hovered.bg_stroke = Stroke::new(1.0_f32, LINE_STRONG);
    visuals.widgets.hovered.corner_radius = CornerRadius::same(10);
    visuals.widgets.active.bg_fill = INK_PRIMARY;
    visuals.widgets.active.fg_stroke = Stroke::new(1.0_f32, INK_DARK);
    visuals.widgets.active.corner_radius = CornerRadius::same(10);
    visuals.selection.bg_fill = Color32::from_rgba_premultiplied(246, 246, 247, 50);
    visuals.selection.stroke = Stroke::new(1.0_f32, INK_PRIMARY);
    ctx.set_visuals(visuals);
}

fn draw_linkten_mark(ui: &mut egui::Ui) {
    let (rect, _) = ui.allocate_exact_size(Vec2::splat(26.0), Sense::hover());
    let p = ui.painter();
    p.rect_filled(rect, CornerRadius::same(7), INK_PRIMARY);
    let stroke = Stroke::new(3.0_f32, INK_DARK);
    let x1 = rect.left() + 8.5;
    let y1 = rect.top() + 6.5;
    let y2 = rect.bottom() - 7.5;
    let x2 = rect.right() - 7.5;
    p.line_segment([Pos2::new(x1, y1), Pos2::new(x1, y2)], stroke);
    p.line_segment([Pos2::new(x1 - 1.2, y2), Pos2::new(x2, y2)], stroke);
}

fn render_header(ui: &mut egui::Ui, shared: &Arc<SharedState>) {
    ui.horizontal(|ui| {
        draw_linkten_mark(ui);
        ui.add_space(6.0);
        ui.label(
            egui::RichText::new("Linkten")
                .size(17.0)
                .strong()
                .color(INK_PRIMARY),
        );
        Frame::NONE
            .fill(BG_ELEVATED)
            .stroke(Stroke::new(1.0_f32, LINE_SOFT))
            .corner_radius(CornerRadius::same(99))
            .inner_margin(Margin::symmetric(8, 2))
            .show(ui, |ui| {
                ui.label(
                    egui::RichText::new("VST3 · DAW")
                        .size(10.5)
                        .color(INK_MUTED),
                );
            });

        ui.add_space(14.0);

        let (cur_tab, lib_count, acct) = {
            let s = shared.ui.lock();
            (s.tab, s.library.len(), s.account.clone())
        };

        // Segmented Tabs: Link | Find Song | Library
        Frame::NONE
            .fill(BG_SURFACE)
            .stroke(Stroke::new(1.0_f32, LINE_SOFT))
            .corner_radius(CornerRadius::same(99))
            .inner_margin(Margin::same(3))
            .show(ui, |ui| {
                ui.horizontal(|ui| {
                    ui.spacing_mut().item_spacing.x = 2.0;
                    for (tab, label) in [
                        (UiTab::Link, "Paste Link".to_string()),
                        (UiTab::Search, "Find Song".to_string()),
                        (UiTab::Library, format!("Library ({lib_count})")),
                    ] {
                        let selected = cur_tab == tab;
                        let btn = egui::Button::new(
                            egui::RichText::new(label)
                                .size(12.0)
                                .strong()
                                .color(if selected { INK_DARK } else { INK_MUTED }),
                        )
                        .fill(if selected {
                            INK_PRIMARY
                        } else {
                            Color32::TRANSPARENT
                        })
                        .stroke(Stroke::NONE)
                        .corner_radius(CornerRadius::same(99));
                        if ui.add(btn).clicked() {
                            let mut s = shared.ui.lock();
                            s.tab = tab;
                            if tab == UiTab::Library {
                                s.library = audio::scan_library();
                            }
                        }
                    }
                });
            });

        ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
            if ui
                .add(
                    egui::Button::new(egui::RichText::new("Samples Folder").size(11.5))
                        .fill(BG_SURFACE)
                        .stroke(Stroke::new(1.0_f32, LINE_SOFT))
                        .corner_radius(CornerRadius::same(99)),
                )
                .clicked()
            {
                drag_drop::reveal_in_explorer(&audio::samples_dir());
            }

            let acct_label = if acct.signed_in {
                format!("{} · {}", acct.display_name, acct.plan)
            } else {
                "Sign In".to_string()
            };
            if ui
                .add(
                    egui::Button::new(egui::RichText::new(acct_label).size(11.5))
                        .fill(BG_SURFACE)
                        .stroke(Stroke::new(1.0_f32, LINE_SOFT))
                        .corner_radius(CornerRadius::same(99)),
                )
                .clicked()
            {
                let mut s = shared.ui.lock();
                s.show_account_drawer = !s.show_account_drawer;
            }
        });
    });
}

fn render_account_drawer(ui: &mut egui::Ui, shared: &Arc<SharedState>) {
    Frame::NONE
        .fill(BG_SURFACE)
        .stroke(Stroke::new(1.0_f32, LINE_SOFT))
        .corner_radius(CornerRadius::same(14))
        .inner_margin(Margin::same(12))
        .show(ui, |ui| {
            let mut s = shared.ui.lock();
            if s.account.signed_in {
                ui.horizontal(|ui| {
                    ui.label(
                        egui::RichText::new(format!(
                            "Signed in as {} ({}) — {} tier active",
                            s.account.display_name, s.account.email, s.account.plan
                        ))
                        .size(12.0)
                        .color(INK_PRIMARY),
                    );
                    ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                        if ui.button("Sign out").clicked() {
                            drop(s);
                            api::logout(shared);
                        }
                    });
                });
                return;
            }
            ui.horizontal(|ui| {
                ui.label(
                    egui::RichText::new("Linkten Account (optional — unlocks member/VIP limits)")
                        .size(11.5)
                        .color(INK_MUTED),
                );
            });
            ui.add_space(6.0);
            let mut trigger_login = false;
            ui.horizontal(|ui| {
                ui.add(
                    egui::TextEdit::singleline(&mut s.login_email)
                        .desired_width(210.0)
                        .hint_text("Email"),
                );
                let pw_resp = ui.add(
                    egui::TextEdit::singleline(&mut s.login_password)
                        .password(true)
                        .desired_width(180.0)
                        .hint_text("Password"),
                );
                if pw_resp.lost_focus() && ui.input(|i| i.key_pressed(egui::Key::Enter)) {
                    trigger_login = true;
                }
                let sign_btn = egui::Button::new(
                    egui::RichText::new(if s.login_busy { "Signing in..." } else { "Sign In" })
                        .strong()
                        .color(INK_DARK),
                )
                .fill(INK_PRIMARY)
                .corner_radius(CornerRadius::same(9));
                if ui.add_enabled(!s.login_busy, sign_btn).clicked() {
                    trigger_login = true;
                }
            });
            let email = s.login_email.clone();
            let password = s.login_password.clone();
            drop(s);
            if trigger_login && !email.trim().is_empty() && !password.is_empty() {
                api::login_async(shared.clone(), email, password);
            }
        });
}

fn render_link_tab(ui: &mut egui::Ui, shared: &Arc<SharedState>) {
    Frame::NONE
        .fill(BG_SURFACE)
        .stroke(Stroke::new(1.0_f32, LINE_SOFT))
        .corner_radius(CornerRadius::same(16))
        .inner_margin(Margin::same(14))
        .show(ui, |ui| {
            let mut do_pull = false;
            let mut pull_url = String::new();

            {
                let mut s = shared.ui.lock();
                let busy = s.job.active;

                // Row 1: URL Input + Paste + Primary Grab Button
                ui.horizontal(|ui| {
                    let edit = ui.add_sized(
                        Vec2::new((ui.available_width() - 208.0).max(200.0), 34.0),
                        egui::TextEdit::singleline(&mut s.url_input)
                            .hint_text("Paste YouTube, Spotify, SoundCloud, TikTok, Instagram link...")
                            .margin(Margin::symmetric(10, 8)),
                    );
                    if edit.lost_focus() && ui.input(|i| i.key_pressed(egui::Key::Enter)) && !busy {
                        do_pull = true;
                    }

                    if ui
                        .add_sized(
                            Vec2::new(66.0, 34.0),
                            egui::Button::new(egui::RichText::new("Paste").size(12.5))
                                .fill(BG_ELEVATED)
                                .stroke(Stroke::new(1.0_f32, LINE_SOFT))
                                .corner_radius(CornerRadius::same(10)),
                        )
                        .clicked()
                    {
                        if let Some(clip) = drag_drop::read_clipboard_text() {
                            s.url_input = clip;
                        }
                    }

                    let cta_text = format!("Grab {} →", s.format.ext().to_uppercase());
                    let grab_btn = egui::Button::new(
                        egui::RichText::new(cta_text)
                            .size(12.5)
                            .strong()
                            .color(INK_DARK),
                    )
                    .fill(INK_PRIMARY)
                    .stroke(Stroke::NONE)
                    .corner_radius(CornerRadius::same(10));
                    if ui
                        .add_enabled(!busy, grab_btn)
                        .on_hover_text("Download, decode, and load sample directly into FL Studio")
                        .clicked()
                    {
                        do_pull = true;
                    }
                });

                ui.add_space(10.0);

                // Row 2: Format Pills + Trim Range + Normalize / SponsorBlock
                ui.horizontal_wrapped(|ui| {
                    ui.spacing_mut().item_spacing = Vec2::new(6.0, 6.0);

                    for fmt in [AudioFormat::Wav, AudioFormat::Flac, AudioFormat::Mp3] {
                        let active = s.format == fmt;
                        let pill = egui::Button::new(
                            egui::RichText::new(fmt.label())
                                .size(11.5)
                                .strong()
                                .color(if active { INK_DARK } else { INK_MUTED }),
                        )
                        .fill(if active { INK_PRIMARY } else { BG_ELEVATED })
                        .stroke(Stroke::new(1.0_f32, if active { INK_PRIMARY } else { LINE_SOFT }))
                        .corner_radius(CornerRadius::same(99));
                        if ui.add_enabled(!busy, pill).clicked() {
                            s.format = fmt;
                        }
                    }

                    ui.separator();

                    ui.checkbox(&mut s.trim_enabled, egui::RichText::new("Trim").size(12.0));
                    if s.trim_enabled {
                        ui.add(
                            egui::TextEdit::singleline(&mut s.trim_start)
                                .desired_width(44.0)
                                .hint_text("0:00"),
                        );
                        ui.label(egui::RichText::new("–").color(INK_MUTED));
                        ui.add(
                            egui::TextEdit::singleline(&mut s.trim_end)
                                .desired_width(44.0)
                                .hint_text("0:15"),
                        );
                    }

                    ui.separator();
                    ui.checkbox(
                        &mut s.loudnorm,
                        egui::RichText::new("Normalize").size(12.0),
                    );
                    ui.checkbox(
                        &mut s.sponsorblock,
                        egui::RichText::new("Skip Sponsors").size(12.0),
                    );
                });

                if do_pull {
                    pull_url = s.url_input.clone();
                }
            }

            if do_pull {
                api::pull_sample_async(shared.clone(), pull_url, None);
            }
        });
}

fn render_search_tab(ui: &mut egui::Ui, shared: &Arc<SharedState>) {
    Frame::NONE
        .fill(BG_SURFACE)
        .stroke(Stroke::new(1.0_f32, LINE_SOFT))
        .corner_radius(CornerRadius::same(16))
        .inner_margin(Margin::same(14))
        .show(ui, |ui| {
            let mut run_search = None;
            let mut pick_track: Option<(String, serde_json::Value)> = None;

            {
                let mut s = shared.ui.lock();
                ui.horizontal(|ui| {
                    let edit = ui.add_sized(
                        Vec2::new((ui.available_width() - 256.0).max(160.0), 32.0),
                        egui::TextEdit::singleline(&mut s.search_query)
                            .hint_text("Search song, artist, or sample (e.g. synthwave vocal)...")
                            .margin(Margin::symmetric(10, 7)),
                    );
                    if edit.lost_focus() && ui.input(|i| i.key_pressed(egui::Key::Enter)) {
                        run_search = Some((s.search_query.clone(), s.search_source));
                    }

                    for (src, lbl) in [
                        (SearchSource::YouTubeMusic, "YT Music"),
                        (SearchSource::Spotify, "Spotify"),
                    ] {
                        let active = s.search_source == src;
                        if ui
                            .add(
                                egui::Button::new(
                                    egui::RichText::new(lbl)
                                        .size(11.5)
                                        .color(if active { INK_DARK } else { INK_MUTED }),
                                )
                                .fill(if active { INK_PRIMARY } else { BG_ELEVATED })
                                .corner_radius(CornerRadius::same(99)),
                            )
                            .clicked()
                        {
                            s.search_source = src;
                        }
                    }

                    let search_btn = egui::Button::new(
                        egui::RichText::new(if s.search_busy { "..." } else { "Search" })
                            .size(12.0)
                            .strong()
                            .color(INK_DARK),
                    )
                    .fill(INK_PRIMARY)
                    .corner_radius(CornerRadius::same(10));
                    if ui.add_enabled(!s.search_busy, search_btn).clicked() {
                        run_search = Some((s.search_query.clone(), s.search_source));
                    }
                });

                ui.add_space(8.0);
                let busy = s.job.active;
                let fmt_ext = s.format.ext().to_uppercase();
                egui::ScrollArea::vertical()
                    .max_height(138.0)
                    .show(ui, |ui| {
                        if s.search_results.is_empty() {
                            ui.label(
                                egui::RichText::new(
                                    "Search any song above and click Grab to pull it straight into your DAW.",
                                )
                                .size(12.0)
                                .color(INK_MUTED),
                            );
                        }
                        for track in &s.search_results {
                            ui.horizontal(|ui| {
                                let dur_str = track
                                    .duration
                                    .map(|d| format_clock(d as f32))
                                    .unwrap_or_default();
                                let label = if track.artist.is_empty() {
                                    track.title.clone()
                                } else {
                                    format!("{} — {}", track.artist, track.title)
                                };
                                ui.add(
                                    egui::Label::new(
                                        egui::RichText::new(label).size(12.0).color(INK_PRIMARY),
                                    )
                                    .truncate(),
                                );
                                ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                                    let btn = egui::Button::new(
                                        egui::RichText::new(format!("Grab {fmt_ext}"))
                                            .size(11.0)
                                            .strong()
                                            .color(INK_DARK),
                                    )
                                    .fill(INK_PRIMARY)
                                    .corner_radius(CornerRadius::same(8));
                                    if ui.add_enabled(!busy, btn).clicked() {
                                        pick_track =
                                            Some((track.url.clone(), track.raw_json.clone()));
                                    }
                                    if !dur_str.is_empty() {
                                        ui.label(
                                            egui::RichText::new(dur_str)
                                                .size(11.0)
                                                .color(INK_MUTED),
                                        );
                                    }
                                });
                            });
                            ui.add_space(3.0);
                        }
                    });
            }

            if let Some((q, src)) = run_search {
                if !q.trim().is_empty() {
                    api::search_music_async(shared.clone(), q, src);
                }
            }
            if let Some((url, raw)) = pick_track {
                api::pull_sample_async(shared.clone(), url, Some(raw));
            }
        });
}

fn render_library_tab(ui: &mut egui::Ui, shared: &Arc<SharedState>) {
    Frame::NONE
        .fill(BG_SURFACE)
        .stroke(Stroke::new(1.0_f32, LINE_SOFT))
        .corner_radius(CornerRadius::same(16))
        .inner_margin(Margin::same(14))
        .show(ui, |ui| {
            ui.horizontal(|ui| {
                ui.label(
                    egui::RichText::new(format!(
                        "Saved in {}",
                        audio::samples_dir().display()
                    ))
                    .size(11.5)
                    .color(INK_MUTED),
                );
                ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                    if ui
                        .add(
                            egui::Button::new(egui::RichText::new("Refresh").size(11.0))
                                .fill(BG_ELEVATED)
                                .corner_radius(CornerRadius::same(8)),
                        )
                        .clicked()
                    {
                        shared.ui.lock().library = audio::scan_library();
                    }
                });
            });
            ui.add_space(6.0);

            let entries = shared.ui.lock().library.clone();
            let mut load_path: Option<(std::path::PathBuf, String)> = None;
            let mut drag_path: Option<std::path::PathBuf> = None;

            egui::ScrollArea::vertical()
                .max_height(150.0)
                .show(ui, |ui| {
                    if entries.is_empty() {
                        ui.label(
                            egui::RichText::new(
                                "No samples downloaded yet. Pull a link or song to build your offline sample library.",
                            )
                            .size(12.0)
                            .color(INK_MUTED),
                        );
                    }
                    for item in &entries {
                        ui.horizontal(|ui| {
                            let badge = item.ext.to_uppercase();
                            ui.label(
                                egui::RichText::new(format!("[{badge}]"))
                                    .size(10.5)
                                    .color(INK_MUTED),
                            );
                            if ui
                                .add(
                                    egui::Button::new(
                                        egui::RichText::new(&item.name)
                                            .size(12.0)
                                            .color(INK_PRIMARY),
                                    )
                                    .fill(Color32::TRANSPARENT)
                                    .stroke(Stroke::NONE),
                                )
                                .on_hover_text("Click to audition through FL Studio mixer")
                                .clicked()
                            {
                                load_path = Some((item.path.clone(), item.name.clone()));
                            }
                            ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                                let drag_btn = ui.add(
                                    egui::Button::new(
                                        egui::RichText::new("Drag to DAW")
                                            .size(11.0)
                                            .strong()
                                            .color(INK_DARK),
                                    )
                                    .fill(INK_PRIMARY)
                                    .corner_radius(CornerRadius::same(8))
                                    .sense(Sense::drag()),
                                );
                                if drag_btn.drag_started() {
                                    drag_path = Some(item.path.clone());
                                }
                                ui.label(
                                    egui::RichText::new(format_size(item.size_bytes))
                                        .size(11.0)
                                        .color(INK_MUTED),
                                );
                            });
                        });
                    }
                });

            if let Some((path, name)) = load_path {
                let sr = shared.host_sample_rate.load(Ordering::Acquire).max(44100);
                match audio::load_sample_from_disk(&path, Some(name), "Library".to_string(), sr) {
                    Ok(sample) => shared.load_sample(Arc::new(sample), true),
                    Err(e) => shared.ui.lock().error = Some(e),
                }
            }
            if let Some(path) = drag_path {
                if let Err(e) = drag_drop::start_native_file_drag(&path) {
                    shared.ui.lock().error = Some(e);
                }
            }
        });
}

fn render_status_banners(ui: &mut egui::Ui, shared: &Arc<SharedState>) {
    let (job, err, notice) = {
        let s = shared.ui.lock();
        (s.job.clone(), s.error.clone(), s.notice.clone())
    };

    if job.active {
        Frame::NONE
            .fill(BG_SURFACE)
            .stroke(Stroke::new(1.0_f32, LINE_STRONG))
            .corner_radius(CornerRadius::same(12))
            .inner_margin(Margin::symmetric(12, 9))
            .show(ui, |ui| {
                ui.horizontal(|ui| {
                    ui.label(
                        egui::RichText::new(&job.phase)
                            .size(12.0)
                            .strong()
                            .color(INK_PRIMARY),
                    );
                    if let Some(t) = &job.title {
                        ui.add(
                            egui::Label::new(egui::RichText::new(t).size(11.5).color(INK_MUTED))
                                .truncate(),
                        );
                    }
                    ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                        if ui
                            .add(
                                egui::Button::new(egui::RichText::new("Cancel").size(11.0))
                                    .fill(BG_ELEVATED)
                                    .corner_radius(CornerRadius::same(8)),
                            )
                            .clicked()
                        {
                            api::cancel_active_job(shared.clone());
                        }
                    });
                });
                ui.add_space(6.0);
                let (bar_rect, _) = ui.allocate_exact_size(
                    Vec2::new(ui.available_width(), 5.0),
                    Sense::hover(),
                );
                let p = ui.painter();
                p.rect_filled(bar_rect, CornerRadius::same(99), BG_ELEVATED);
                let fill_w = (bar_rect.width() * job.progress.clamp(0.03, 1.0)).max(8.0);
                let fill_rect = Rect::from_min_size(bar_rect.min, Vec2::new(fill_w, bar_rect.height()));
                p.rect_filled(fill_rect, CornerRadius::same(99), INK_PRIMARY);
            });
        ui.add_space(8.0);
    }

    if let Some(e) = err {
        Frame::NONE
            .fill(ERR_BG)
            .stroke(Stroke::new(1.0_f32, Color32::from_rgb(120, 42, 46)))
            .corner_radius(CornerRadius::same(10))
            .inner_margin(Margin::symmetric(12, 7))
            .show(ui, |ui| {
                ui.horizontal(|ui| {
                    ui.label(egui::RichText::new(e).size(12.0).color(ERR_INK));
                    ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                        if ui.small_button("×").clicked() {
                            shared.ui.lock().error = None;
                        }
                    });
                });
            });
        ui.add_space(8.0);
    } else if let Some(note) = notice {
        ui.label(egui::RichText::new(note).size(11.5).color(INK_MUTED));
        ui.add_space(4.0);
    }
}

fn render_waveform_deck(
    ui: &mut egui::Ui,
    params: &Arc<LinktenParams>,
    setter: &ParamSetter,
    shared: &Arc<SharedState>,
) {
    let sample_opt = shared.active_sample.read().clone();

    Frame::NONE
        .fill(BG_SURFACE)
        .stroke(Stroke::new(1.0_f32, LINE_SOFT))
        .corner_radius(CornerRadius::same(18))
        .inner_margin(Margin::same(16))
        .show(ui, |ui| {
            let Some(sample) = sample_opt else {
                // Clean Empty Cinema Deck
                let desired = Vec2::new(ui.available_width(), 170.0);
                let (rect, _) = ui.allocate_exact_size(desired, Sense::hover());
                let p = ui.painter();
                p.rect_filled(rect, CornerRadius::same(12), BG_INPUT);
                p.rect_stroke(rect, CornerRadius::same(12), Stroke::new(1.0_f32, LINE_SOFT), StrokeKind::Inside);
                p.text(
                    Pos2::new(rect.center().x, rect.center().y - 10.0),
                    Align2::CENTER_CENTER,
                    "Drop any link above to audition & drag into FL Studio",
                    FontId::proportional(14.0),
                    INK_PRIMARY,
                );
                p.text(
                    Pos2::new(rect.center().x, rect.center().y + 14.0),
                    Align2::CENTER_CENTER,
                    "YouTube · Spotify · SoundCloud · TikTok · Instagram · 14 platforms · Lossless WAV",
                    FontId::proportional(11.5),
                    INK_MUTED,
                );
                return;
            };

            // Metadata Top Line
            ui.horizontal(|ui| {
                ui.add(
                    egui::Label::new(
                        egui::RichText::new(&sample.title)
                            .size(14.5)
                            .strong()
                            .color(INK_PRIMARY),
                    )
                    .truncate(),
                );
                ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                    if let Some(bpm) = sample.estimated_bpm {
                        meta_chip(ui, &format!("~{bpm} BPM"));
                    }
                    meta_chip(ui, &format_size(sample.file_size));
                    if sample.duration_secs > 0.0 {
                        meta_chip(ui, &format_clock(sample.duration_secs));
                    }
                    if sample.playable {
                        meta_chip(ui, &format!("{:.1} kHz", sample.sample_rate as f32 / 1000.0));
                    }
                    meta_chip(ui, &sample.platform);
                });
            });

            ui.add_space(10.0);

            // Interactive Monochrome Waveform Canvas
            let total_frames = (sample.stereo_pcm.len() / 2).max(1);
            let cur_frame = shared.playhead_frame.load(Ordering::Acquire).min(total_frames);
            let progress_ratio = if sample.playable {
                cur_frame as f32 / total_frames as f32
            } else {
                0.0
            };

            let wave_size = Vec2::new(ui.available_width(), 96.0);
            let (wave_rect, wave_resp) = ui.allocate_exact_size(wave_size, Sense::click_and_drag());
            if sample.playable && (wave_resp.clicked() || wave_resp.dragged()) {
                if let Some(pos) = wave_resp.interact_pointer_pos() {
                    let ratio = ((pos.x - wave_rect.left()) / wave_rect.width()).clamp(0.0, 1.0);
                    shared.set_playhead_ratio(ratio);
                    if wave_resp.clicked() && !shared.is_playing.load(Ordering::Acquire) {
                        shared.is_playing.store(true, Ordering::Release);
                    }
                }
            }

            let painter = ui.painter();
            painter.rect_filled(wave_rect, CornerRadius::same(12), BG_INPUT);
            painter.rect_stroke(
                wave_rect,
                CornerRadius::same(12),
                Stroke::new(1.0_f32, LINE_SOFT),
                StrokeKind::Inside,
            );

            // Center hairline
            painter.line_segment(
                [
                    Pos2::new(wave_rect.left() + 10.0, wave_rect.center().y),
                    Pos2::new(wave_rect.right() - 10.0, wave_rect.center().y),
                ],
                Stroke::new(1.0_f32, Color32::from_rgba_premultiplied(255, 255, 255, 16)),
            );

            let bins = sample.waveform_peaks.len().max(1);
            let pad_x = 12.0;
            let usable_w = (wave_rect.width() - pad_x * 2.0).max(20.0);
            let bar_step = usable_w / bins as f32;
            let bar_w = (bar_step * 0.62).clamp(1.5, 4.0);
            let max_half_h = wave_rect.height() * 0.42;

            for (i, &peak) in sample.waveform_peaks.iter().enumerate() {
                let frac = i as f32 / bins as f32;
                let x = wave_rect.left() + pad_x + i as f32 * bar_step;
                let half_h = (peak * max_half_h).max(2.0);
                let color = if sample.playable && frac <= progress_ratio {
                    INK_PRIMARY
                } else {
                    Color32::from_rgba_premultiplied(246, 246, 247, 72)
                };
                let bar = Rect::from_center_size(
                    Pos2::new(x + bar_w * 0.5, wave_rect.center().y),
                    Vec2::new(bar_w, half_h * 2.0),
                );
                painter.rect_filled(bar, CornerRadius::same(2), color);
            }

            if sample.playable {
                let px = wave_rect.left() + pad_x + progress_ratio * usable_w;
                painter.line_segment(
                    [
                        Pos2::new(px, wave_rect.top() + 8.0),
                        Pos2::new(px, wave_rect.bottom() - 8.0),
                    ],
                    Stroke::new(2.0_f32, INK_PRIMARY),
                );
            } else {
                painter.text(
                    wave_rect.center(),
                    Align2::CENTER_CENTER,
                    "Drag file to FL Studio below (choose WAV format for live mixer audition)",
                    FontId::proportional(11.5),
                    INK_MUTED,
                );
            }

            ui.add_space(12.0);

            // Bottom Transport + Native FL Studio Drag Handle
            ui.horizontal(|ui| {
                let playing = shared.is_playing.load(Ordering::Acquire);
                let play_btn = egui::Button::new(
                    egui::RichText::new(if playing { "❚❚ Pause" } else { "▶ Audition" })
                        .size(12.5)
                        .strong()
                        .color(if playing { INK_DARK } else { INK_PRIMARY }),
                )
                .fill(if playing { INK_PRIMARY } else { BG_ELEVATED })
                .stroke(Stroke::new(1.0_f32, LINE_STRONG))
                .corner_radius(CornerRadius::same(99));

                if ui
                    .add_enabled(sample.playable, play_btn)
                    .on_hover_text("Play sample directly through FL Studio's mixer track")
                    .clicked()
                {
                    shared.toggle_play();
                }

                // Loop Toggle (DAW automatable param!)
                let loop_on = params.loop_playback.value();
                let loop_btn = egui::Button::new(
                    egui::RichText::new("↻ Loop")
                        .size(12.0)
                        .color(if loop_on { INK_DARK } else { INK_MUTED }),
                )
                .fill(if loop_on { INK_PRIMARY } else { BG_ELEVATED })
                .stroke(Stroke::new(1.0_f32, LINE_SOFT))
                .corner_radius(CornerRadius::same(99));
                if ui.add(loop_btn).clicked() {
                    setter.begin_set_parameter(&params.loop_playback);
                    setter.set_parameter(&params.loop_playback, !loop_on);
                    setter.end_set_parameter(&params.loop_playback);
                }

                // Output Gain Slider (DAW automatable param!)
                ui.add_space(6.0);
                ui.label(egui::RichText::new("Gain").size(11.5).color(INK_MUTED));
                let mut gain_db = util::gain_to_db(params.gain.value()).clamp(-24.0, 6.0);
                let slider_resp = ui.add(
                    egui::Slider::new(&mut gain_db, -24.0..=6.0)
                        .show_value(true)
                        .suffix(" dB")
                        .max_decimals(1),
                );
                if slider_resp.changed() {
                    setter.begin_set_parameter(&params.gain);
                    setter.set_parameter(&params.gain, util::db_to_gain(gain_db));
                    setter.end_set_parameter(&params.gain);
                }

                // Right-aligned Big Native FL Studio Drag Handle + Reveal button
                ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                    if ui
                        .add(
                            egui::Button::new(egui::RichText::new("Show File").size(11.5))
                                .fill(BG_ELEVATED)
                                .stroke(Stroke::new(1.0_f32, LINE_SOFT))
                                .corner_radius(CornerRadius::same(99)),
                        )
                        .clicked()
                    {
                        drag_drop::reveal_in_explorer(&sample.path);
                    }

                    let drag_btn = ui
                        .add_sized(
                            Vec2::new(172.0, 34.0),
                            egui::Button::new(
                                egui::RichText::new("⠿ Drag to FL Studio")
                                    .size(12.5)
                                    .strong()
                                    .color(INK_DARK),
                            )
                            .fill(INK_PRIMARY)
                            .stroke(Stroke::NONE)
                            .corner_radius(CornerRadius::same(99))
                            .sense(Sense::drag()),
                        )
                        .on_hover_text(
                            "Click & drag straight onto FL Studio Playlist, Channel Rack, Edison, or Slicex",
                        );

                    if drag_btn.drag_started() {
                        if let Err(e) = drag_drop::start_native_file_drag(&sample.path) {
                            shared.ui.lock().error = Some(e);
                        }
                    }
                });
            });
        });
}

fn meta_chip(ui: &mut egui::Ui, text: &str) {
    Frame::NONE
        .fill(BG_ELEVATED)
        .stroke(Stroke::new(1.0_f32, LINE_SOFT))
        .corner_radius(CornerRadius::same(99))
        .inner_margin(Margin::symmetric(8, 2))
        .show(ui, |ui| {
            ui.label(egui::RichText::new(text).size(11.0).color(INK_MUTED));
        });
}

fn format_clock(secs: f32) -> String {
    let total = secs.max(0.0).floor() as u32;
    let m = total / 60;
    let s = total % 60;
    format!("{m}:{s:02}")
}

fn format_size(bytes: u64) -> String {
    if bytes >= 1024 * 1024 {
        format!("{:.1} MB", bytes as f64 / (1024.0 * 1024.0))
    } else if bytes >= 1024 {
        format!("{} KB", bytes / 1024)
    } else {
        format!("{bytes} B")
    }
}
