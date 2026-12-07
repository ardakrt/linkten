use crate::api;
use crate::audio;
use crate::drag_drop;
use crate::state::{AudioFormat, DecodedSample, SearchSource, SharedState, UiTab};
use crate::win_focus::WinFocusBridge;
use crate::LinktenParams;
use nih_plug::prelude::*;
use nih_plug_egui::egui::{
    self, Align, Align2, Color32, CornerRadius, FontData, FontDefinitions, FontFamily, FontId,
    Frame, Layout, Margin, Pos2, Rect, Sense, Stroke, StrokeKind, Vec2,
};
use nih_plug_egui::{create_egui_editor, EguiState};
use std::sync::atomic::Ordering;
use std::sync::Arc;

// Linkten Akış Monochrome Obsidian-Glass Palette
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
const CHIP_ACCENT_BG: Color32 = Color32::from_rgb(31, 35, 44);

pub fn default_state() -> Arc<EguiState> {
    EguiState::from_size(790, 565)
}

pub fn create(
    params: Arc<LinktenParams>,
    shared: Arc<SharedState>,
    editor_state: Arc<EguiState>,
) -> Option<Box<dyn Editor>> {
    let focus_bridge = WinFocusBridge::new(shared.clone());
    create_egui_editor(
        editor_state,
        focus_bridge,
        |ctx, _| {
            install_turkish_fonts(ctx);
            apply_akis_theme(ctx);
        },
        move |ctx, setter, focus_bridge| {
            let pointer_clicked = ctx.input(|i| i.pointer.any_pressed());
            let wants_kb = ctx.wants_keyboard_input();
            focus_bridge.sync_frame(wants_kb, pointer_clicked);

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

/// Load Windows Segoe UI (falling back to Arial / egui default) so Turkish characters
/// (`ğ, Ğ, ş, Ş, ı, İ, ö, Ö, ü, Ü, ç, Ç`) render cleanly alongside egui's built-in symbol glyphs.
fn install_turkish_fonts(ctx: &egui::Context) {
    let mut fonts = FontDefinitions::default();
    let candidates = [
        r"C:\Windows\Fonts\segoeui.ttf",
        r"C:\Windows\Fonts\arial.ttf",
        r"C:\Windows\Fonts\tahoma.ttf",
    ];
    for path in candidates {
        if let Ok(bytes) = std::fs::read(path) {
            fonts
                .font_data
                .insert("linkten_tr".to_owned(), Arc::new(FontData::from_owned(bytes)));
            if let Some(list) = fonts.families.get_mut(&FontFamily::Proportional) {
                list.insert(0, "linkten_tr".to_owned());
            }
            if let Some(list) = fonts.families.get_mut(&FontFamily::Monospace) {
                list.push("linkten_tr".to_owned());
            }
            break;
        }
    }
    ctx.set_fonts(fonts);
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
    visuals.selection.bg_fill = Color32::from_rgba_premultiplied(246, 246, 247, 55);
    visuals.selection.stroke = Stroke::new(1.0_f32, INK_PRIMARY);
    ctx.set_visuals(visuals);
}

/// Apply Win32 Ctrl+V / Ctrl+C queued events + Turkish right-click context menu to any TextEdit.
fn handle_text_clipboard(
    resp: &egui::Response,
    buf: &mut String,
    shared: &Arc<SharedState>,
    replace_if_url: bool,
) {
    if resp.has_focus() {
        if let Some(clip) = shared.pending_paste.lock().take() {
            if replace_if_url
                && (clip.starts_with("http://") || clip.starts_with("https://") || buf.trim().is_empty())
            {
                *buf = clip;
            } else {
                buf.push_str(&clip);
            }
        }
        if shared.pending_copy_request.swap(false, Ordering::AcqRel) && !buf.is_empty() {
            let _ = drag_drop::write_clipboard_text(buf);
        }
    }

    resp.context_menu(|ui| {
        if ui.button("Yapıştır (Ctrl+V)").clicked() {
            if let Some(clip) = drag_drop::read_clipboard_text() {
                if replace_if_url
                    && (clip.starts_with("http://")
                        || clip.starts_with("https://")
                        || buf.trim().is_empty())
                {
                    *buf = clip;
                } else {
                    buf.push_str(&clip);
                }
            }
            ui.close_menu();
        }
        if ui.button("Kopyala").clicked() {
            if !buf.is_empty() {
                let _ = drag_drop::write_clipboard_text(buf);
            }
            ui.close_menu();
        }
        if ui.button("Temizle").clicked() {
            buf.clear();
            ui.close_menu();
        }
    });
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
            .inner_margin(Margin::symmetric(7, 2))
            .show(ui, |ui| {
                ui.label(egui::RichText::new("VST3").size(10.5).color(INK_MUTED));
            });

        ui.add_space(10.0);

        let (cur_tab, lib_count, acct, save_folder) = {
            let s = shared.ui.lock();
            (
                s.tab,
                s.library.len(),
                s.account.clone(),
                s.save_to_samples_folder,
            )
        };

        Frame::NONE
            .fill(BG_SURFACE)
            .stroke(Stroke::new(1.0_f32, LINE_SOFT))
            .corner_radius(CornerRadius::same(99))
            .inner_margin(Margin::symmetric(4, 3))
            .show(ui, |ui| {
                ui.horizontal(|ui| {
                    ui.spacing_mut().item_spacing.x = 3.0;
                    if pill_tab(ui, "Link Yapıştır", cur_tab == UiTab::Link).clicked() {
                        shared.ui.lock().tab = UiTab::Link;
                    }
                    if pill_tab(ui, "Şarkı Ara", cur_tab == UiTab::Search).clicked() {
                        shared.ui.lock().tab = UiTab::Search;
                    }
                    let lib_lbl = if lib_count > 0 {
                        format!("Kütüphane ({lib_count})")
                    } else {
                        "Kütüphane".to_string()
                    };
                    if pill_tab(ui, &lib_lbl, cur_tab == UiTab::Library).clicked() {
                        let mut s = shared.ui.lock();
                        s.tab = UiTab::Library;
                        s.library = audio::scan_library();
                    }
                });
            });

        ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
            let acct_label = if acct.signed_in {
                format!("{} · {}", acct.display_name, acct.plan)
            } else {
                "Giriş Yap".to_string()
            };
            if ghost_button(ui, &acct_label).clicked() {
                let mut s = shared.ui.lock();
                s.show_account_drawer = !s.show_account_drawer;
            }

            // Drag-Only vs Save-to-Folder toggle (Syrus's request!)
            let drag_only = !save_folder;
            let mode_lbl = if drag_only {
                "Sadece Sürükle"
            } else {
                "Klasöre Kaydet"
            };
            let mode_resp = toggle_chip(ui, mode_lbl, drag_only).on_hover_text(if drag_only {
                "Açık: Ses dosyası Belgeler\\Linkten Samples klasörüne kaydedilmez, geçici önbellekten direkt FL Studio'ya sürüklenir."
            } else {
                "Klasöre Kaydet açık: İndirilen sesler kalıcı olarak Belgeler\\Linkten Samples klasörüne kaydedilir."
            });
            if mode_resp.clicked() {
                {
                    let mut s = shared.ui.lock();
                    s.save_to_samples_folder = !s.save_to_samples_folder;
                    s.notice = Some(if s.save_to_samples_folder {
                        "Klasöre Kaydet açıldı — sesler Belgeler\\Linkten Samples klasörüne kaydedilecek.".to_string()
                    } else {
                        "Sadece Sürükle açıldı — klasöre kaydetmeden hızlıca FL Studio'ya sürükleyebilirsin.".to_string()
                    });
                }
                api::persist_preferences(shared);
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
            let (acct, busy) = {
                let s = shared.ui.lock();
                (s.account.clone(), s.login_busy)
            };
            if acct.signed_in {
                ui.horizontal(|ui| {
                    ui.label(
                        egui::RichText::new(format!(
                            "Oturum açık: {} ({}) · Plan: {}",
                            acct.display_name, acct.email, acct.plan
                        ))
                        .size(12.5)
                        .color(INK_PRIMARY),
                    );
                    ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                        if ghost_button(ui, "Çıkış Yap").clicked() {
                            api::logout(shared);
                        }
                    });
                });
            } else {
                ui.label(
                    egui::RichText::new(
                        "İsteğe bağlı: Daha yüksek işlem kotası için Linkten hesabınla giriş yap (misafir olarak da anında çalışır).",
                    )
                    .size(11.5)
                    .color(INK_MUTED),
                );
                ui.add_space(6.0);
                ui.horizontal(|ui| {
                    let (mut email, mut pass) = {
                        let s = shared.ui.lock();
                        (s.login_email.clone(), s.login_password.clone())
                    };
                    let r_email = ui.add(
                        egui::TextEdit::singleline(&mut email)
                            .hint_text("E-posta")
                            .desired_width(220.0),
                    );
                    handle_text_clipboard(&r_email, &mut email, shared, false);
                    let r_pass = ui.add(
                        egui::TextEdit::singleline(&mut pass)
                            .password(true)
                            .hint_text("Şifre")
                            .desired_width(180.0),
                    );
                    handle_text_clipboard(&r_pass, &mut pass, shared, false);
                    {
                        let mut s = shared.ui.lock();
                        s.login_email = email.clone();
                        s.login_password = pass.clone();
                    }
                    let enter = r_pass.lost_focus() && ui.input(|i| i.key_pressed(egui::Key::Enter));
                    let btn_txt = if busy { "Giriş yapılıyor..." } else { "Giriş Yap" };
                    if (primary_button(ui, btn_txt, !busy).clicked() || (enter && !busy))
                        && !email.trim().is_empty()
                        && !pass.is_empty()
                    {
                        api::login_async(shared.clone(), email, pass);
                    }
                });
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
            let (mut url_text, active, fmt, mut trim_on, mut t_start, mut t_end, mut loudnorm, mut sb) = {
                let s = shared.ui.lock();
                (
                    s.url_input.clone(),
                    s.job.active,
                    s.format,
                    s.trim_enabled,
                    s.trim_start.clone(),
                    s.trim_end.clone(),
                    s.loudnorm,
                    s.sponsorblock,
                )
            };

            let mut trigger_pull = false;

            ui.horizontal(|ui| {
                let avail = (ui.available_width() - 196.0).max(200.0);
                let resp = ui.add_sized(
                    [avail, 34.0],
                    egui::TextEdit::singleline(&mut url_text)
                        .hint_text("YouTube, Spotify, SoundCloud, TikTok veya Instagram linki yapıştır (Ctrl+V)...")
                        .margin(Margin::symmetric(10, 7)),
                );
                handle_text_clipboard(&resp, &mut url_text, shared, true);

                if resp.lost_focus() && ui.input(|i| i.key_pressed(egui::Key::Enter)) {
                    trigger_pull = true;
                }
                if ghost_button(ui, "Yapıştır").clicked() {
                    if let Some(clip) = drag_drop::read_clipboard_text() {
                        url_text = clip;
                    }
                }
                if active {
                    if ghost_button(ui, "İptal").clicked() {
                        api::cancel_active_job(shared.clone());
                    }
                } else if primary_button(ui, "DAW'a Çek", !url_text.trim().is_empty()).clicked() {
                    trigger_pull = true;
                }
            });

            ui.add_space(10.0);

            // Studio options row
            ui.horizontal_wrapped(|ui| {
                ui.spacing_mut().item_spacing.x = 6.0;
                for candidate in [AudioFormat::Wav, AudioFormat::Flac, AudioFormat::Mp3] {
                    if pill_choice(ui, candidate.label(), fmt == candidate).clicked() {
                        shared.ui.lock().format = candidate;
                    }
                }

                ui.add_space(6.0);
                if toggle_chip(ui, "Kırp", trim_on).clicked() {
                    trim_on = !trim_on;
                }
                if trim_on {
                    let rs = ui.add(
                        egui::TextEdit::singleline(&mut t_start)
                            .desired_width(48.0)
                            .hint_text("0:00"),
                    );
                    handle_text_clipboard(&rs, &mut t_start, shared, false);
                    ui.label(egui::RichText::new("–").color(INK_MUTED));
                    let re = ui.add(
                        egui::TextEdit::singleline(&mut t_end)
                            .desired_width(48.0)
                            .hint_text("0:15"),
                    );
                    handle_text_clipboard(&re, &mut t_end, shared, false);
                }

                if toggle_chip(ui, "Normalize", loudnorm)
                    .on_hover_text("Ses seviyesini -14 LUFS stüdyo standardına dengeler.")
                    .clicked()
                {
                    loudnorm = !loudnorm;
                }
                if toggle_chip(ui, "SponsorBlock", sb)
                    .on_hover_text("YouTube videolarındaki sponsor bölümlerini otomatik atlar.")
                    .clicked()
                {
                    sb = !sb;
                }
            });

            {
                let mut s = shared.ui.lock();
                s.url_input = url_text.clone();
                s.trim_enabled = trim_on;
                s.trim_start = t_start;
                s.trim_end = t_end;
                s.loudnorm = loudnorm;
                s.sponsorblock = sb;
            }

            if trigger_pull && !active && !url_text.trim().is_empty() {
                api::pull_sample_async(shared.clone(), url_text, None);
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
            let (mut query, mut src, busy, job_active, results) = {
                let s = shared.ui.lock();
                (
                    s.search_query.clone(),
                    s.search_source,
                    s.search_busy,
                    s.job.active,
                    s.search_results.clone(),
                )
            };

            let mut run_search = false;
            ui.horizontal(|ui| {
                let avail = (ui.available_width() - 270.0).max(180.0);
                let resp = ui.add_sized(
                    [avail, 34.0],
                    egui::TextEdit::singleline(&mut query)
                        .hint_text("Şarkı, sanatçı veya sample ara (örn. synthwave vocal)...")
                        .margin(Margin::symmetric(10, 7)),
                );
                handle_text_clipboard(&resp, &mut query, shared, false);

                if resp.lost_focus() && ui.input(|i| i.key_pressed(egui::Key::Enter)) {
                    run_search = true;
                }
                if ghost_button(ui, "Yapıştır").clicked() {
                    if let Some(clip) = drag_drop::read_clipboard_text() {
                        query = clip;
                    }
                }
                if pill_choice(ui, "YT Music", src == SearchSource::YouTubeMusic).clicked() {
                    src = SearchSource::YouTubeMusic;
                }
                if pill_choice(ui, "Spotify", src == SearchSource::Spotify).clicked() {
                    src = SearchSource::Spotify;
                }
                let btn = if busy { "Aranıyor..." } else { "Ara" };
                if primary_button(ui, btn, !busy && query.trim().len() >= 2).clicked() {
                    run_search = true;
                }
            });

            {
                let mut s = shared.ui.lock();
                s.search_query = query.clone();
                s.search_source = src;
            }

            if run_search && !busy && query.trim().len() >= 2 {
                api::search_music_async(shared.clone(), query, src);
            }

            ui.add_space(8.0);

            if results.is_empty() {
                ui.label(
                    egui::RichText::new(
                        "Yukarıdan istediğin şarkıyı aratıp tek tıkla Çek diyerek direkt FL Studio'ya aktarabilirsin.",
                    )
                    .size(11.5)
                    .color(INK_MUTED),
                );
            } else {
                egui::ScrollArea::vertical()
                    .max_height(118.0)
                    .show(ui, |ui| {
                        for track in &results {
                            Frame::NONE
                                .fill(BG_INPUT)
                                .stroke(Stroke::new(1.0_f32, LINE_SOFT))
                                .corner_radius(CornerRadius::same(10))
                                .inner_margin(Margin::symmetric(10, 6))
                                .show(ui, |ui| {
                                    ui.horizontal(|ui| {
                                        ui.vertical(|ui| {
                                            ui.label(
                                                egui::RichText::new(&track.title)
                                                    .size(12.5)
                                                    .strong()
                                                    .color(INK_PRIMARY),
                                            );
                                            let dur_txt = track
                                                .duration
                                                .map(|d| format!(" · {}", format_time(d as f32)))
                                                .unwrap_or_default();
                                            ui.label(
                                                egui::RichText::new(format!(
                                                    "{} · {}{}",
                                                    track.artist, track.platform, dur_txt
                                                ))
                                                .size(11.0)
                                                .color(INK_MUTED),
                                            );
                                        });
                                        ui.with_layout(
                                            Layout::right_to_left(Align::Center),
                                            |ui| {
                                                if primary_button(ui, "Çek", !job_active).clicked()
                                                {
                                                    api::pull_sample_async(
                                                        shared.clone(),
                                                        track.url.clone(),
                                                        Some(track.raw_json.clone()),
                                                    );
                                                }
                                            },
                                        );
                                    });
                                });
                            ui.add_space(4.0);
                        }
                    });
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
            let entries = shared.ui.lock().library.clone();
            ui.horizontal(|ui| {
                ui.label(
                    egui::RichText::new("Belgeler\\Linkten Samples (Çevrimdışı Kütüphane)")
                        .size(12.0)
                        .color(INK_MUTED),
                );
                ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                    if ghost_button(ui, "Klasörü Aç").clicked() {
                        drag_drop::reveal_in_explorer(&audio::samples_dir());
                    }
                    if ghost_button(ui, "Yenile").clicked() {
                        shared.ui.lock().library = audio::scan_library();
                    }
                });
            });
            ui.add_space(6.0);

            if entries.is_empty() {
                ui.label(
                    egui::RichText::new(
                        "Henüz klasöre kaydedilmiş sample yok. Sadece Sürükle modundayken klasör kirletilmez; istersen üstten Klasöre Kaydet'i açabilir veya indirdiğin parçada 'Klasöre Kaydet'e basabilirsin.",
                    )
                    .size(11.5)
                    .color(INK_MUTED),
                );
                return;
            }

            egui::ScrollArea::vertical()
                .max_height(132.0)
                .show(ui, |ui| {
                    for entry in &entries {
                        Frame::NONE
                            .fill(BG_INPUT)
                            .stroke(Stroke::new(1.0_f32, LINE_SOFT))
                            .corner_radius(CornerRadius::same(10))
                            .inner_margin(Margin::symmetric(10, 6))
                            .show(ui, |ui| {
                                ui.horizontal(|ui| {
                                    ui.label(
                                        egui::RichText::new(&entry.name)
                                            .size(12.0)
                                            .strong()
                                            .color(INK_PRIMARY),
                                    );
                                    ui.label(
                                        egui::RichText::new(format!(
                                            "{} · {:.1} MB",
                                            entry.ext.to_uppercase(),
                                            entry.size_bytes as f64 / (1024.0 * 1024.0)
                                        ))
                                        .size(10.5)
                                        .color(INK_MUTED),
                                    );
                                    ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                                        let drag_resp = ui.add(
                                            egui::Button::new(
                                                egui::RichText::new("⠿ Sürükle")
                                                    .size(11.0)
                                                    .strong()
                                                    .color(INK_DARK),
                                            )
                                            .fill(INK_PRIMARY)
                                            .corner_radius(CornerRadius::same(8))
                                            .sense(Sense::click_and_drag()),
                                        );
                                        if drag_resp.drag_started() {
                                            if let Err(e) =
                                                drag_drop::start_native_file_drag(&entry.path)
                                            {
                                                shared.ui.lock().error = Some(e);
                                            }
                                        }
                                        if ghost_button(ui, "Yükle").clicked() {
                                            let host_sr =
                                                shared.host_sample_rate.load(Ordering::Acquire);
                                            match audio::load_sample_from_disk(
                                                &entry.path,
                                                Some(entry.name.clone()),
                                                "Kütüphane".to_string(),
                                                host_sr,
                                                false,
                                            ) {
                                                Ok(sample) => {
                                                    shared.load_sample(Arc::new(sample), true);
                                                }
                                                Err(e) => {
                                                    shared.ui.lock().error = Some(e);
                                                }
                                            }
                                        }
                                    });
                                });
                            });
                        ui.add_space(4.0);
                    }
                });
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
            .stroke(Stroke::new(1.0_f32, LINE_SOFT))
            .corner_radius(CornerRadius::same(12))
            .inner_margin(Margin::symmetric(12, 8))
            .show(ui, |ui| {
                ui.horizontal(|ui| {
                    ui.label(
                        egui::RichText::new(&job.phase)
                            .size(12.0)
                            .strong()
                            .color(INK_PRIMARY),
                    );
                    if let Some(t) = &job.title {
                        ui.label(
                            egui::RichText::new(format!("· {t}"))
                                .size(11.5)
                                .color(INK_MUTED),
                        );
                    }
                    ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                        ui.label(
                            egui::RichText::new(&job.detail)
                                .size(11.0)
                                .color(INK_MUTED),
                        );
                    });
                });
                ui.add_space(6.0);
                let (bar_rect, _) = ui.allocate_exact_size(
                    Vec2::new(ui.available_width(), 5.0),
                    Sense::hover(),
                );
                let p = ui.painter();
                p.rect_filled(bar_rect, CornerRadius::same(99), BG_ELEVATED);
                let fill_w = (bar_rect.width() * job.progress.clamp(0.02, 1.0)).max(6.0);
                let fill_rect =
                    Rect::from_min_size(bar_rect.min, Vec2::new(fill_w, bar_rect.height()));
                p.rect_filled(fill_rect, CornerRadius::same(99), INK_PRIMARY);
            });
        ui.add_space(8.0);
    }

    if let Some(msg) = err {
        Frame::NONE
            .fill(ERR_BG)
            .stroke(Stroke::new(1.0_f32, Color32::from_rgb(120, 40, 46)))
            .corner_radius(CornerRadius::same(10))
            .inner_margin(Margin::symmetric(12, 7))
            .show(ui, |ui| {
                ui.horizontal(|ui| {
                    ui.label(egui::RichText::new(&msg).size(11.5).color(ERR_INK));
                    ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                        if ui
                            .add(
                                egui::Button::new(
                                    egui::RichText::new("✕").size(11.0).color(ERR_INK),
                                )
                                .fill(Color32::TRANSPARENT)
                                .stroke(Stroke::NONE),
                            )
                            .clicked()
                        {
                            shared.ui.lock().error = None;
                        }
                    });
                });
            });
        ui.add_space(8.0);
    } else if let Some(msg) = notice {
        Frame::NONE
            .fill(BG_ELEVATED)
            .stroke(Stroke::new(1.0_f32, LINE_SOFT))
            .corner_radius(CornerRadius::same(10))
            .inner_margin(Margin::symmetric(12, 6))
            .show(ui, |ui| {
                ui.horizontal(|ui| {
                    ui.label(egui::RichText::new(&msg).size(11.5).color(INK_PRIMARY));
                    ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                        if ui
                            .add(
                                egui::Button::new(
                                    egui::RichText::new("✕").size(11.0).color(INK_MUTED),
                                )
                                .fill(Color32::TRANSPARENT)
                                .stroke(Stroke::NONE),
                            )
                            .clicked()
                        {
                            shared.ui.lock().notice = None;
                        }
                    });
                });
            });
        ui.add_space(8.0);
    }
}

fn perform_drag_to_daw(sample: &DecodedSample, shared: &Arc<SharedState>) {
    let sync_bpm = shared.ui.lock().sync_bpm_on_drag;
    let drag_path = audio::prepare_drag_file(sample, sync_bpm);

    // When BPM Eşitle is ON, also copy detected BPM to clipboard so changing FL Studio's
    // master tempo slider is a single Right-click -> Type in value -> Ctrl+V if desired.
    if sync_bpm {
        if let Some(bpm) = sample.estimated_bpm {
            let _ = drag_drop::write_clipboard_text(&bpm.to_string());
            let key_suffix = sample
                .estimated_key
                .as_ref()
                .map(|k| format!(" · {}", k.name))
                .unwrap_or_default();
            let host_x100 = shared.host_bpm_x100.load(Ordering::Relaxed);
            let host_hint = if host_x100 > 0 {
                let host_bpm = host_x100 as f32 / 100.0;
                if (host_bpm - bpm as f32).abs() >= 0.5 {
                    format!(
                        " — Proje BPM'i ({host_bpm:.0}) eşitlemek için üst BPM'e sağ tık → Yapıştır ({bpm})"
                    )
                } else {
                    " — Proje BPM'i zaten eşleşiyor!".to_string()
                }
            } else {
                format!(" — {bpm} panoya kopyalandı")
            };
            shared.ui.lock().notice = Some(format!(
                "{bpm} BPM{key_suffix} WAV'a gömüldü (ACID){host_hint}"
            ));
        }
    }

    if let Err(e) = drag_drop::start_native_file_drag(&drag_path) {
        shared.ui.lock().error = Some(e);
    }
}

fn render_waveform_deck(
    ui: &mut egui::Ui,
    params: &Arc<LinktenParams>,
    setter: &ParamSetter,
    shared: &Arc<SharedState>,
) {
    let sample_opt = shared.active_sample.read().clone();
    let sync_bpm = shared.ui.lock().sync_bpm_on_drag;
    let host_bpm_x100 = shared.host_bpm_x100.load(Ordering::Relaxed);

    Frame::NONE
        .fill(BG_SURFACE)
        .stroke(Stroke::new(1.0_f32, LINE_SOFT))
        .corner_radius(CornerRadius::same(16))
        .inner_margin(Margin::same(14))
        .show(ui, |ui| {
            let Some(sample) = sample_opt else {
                let (rect, _) = ui.allocate_exact_size(
                    Vec2::new(ui.available_width(), 168.0),
                    Sense::hover(),
                );
                let p = ui.painter();
                p.rect_filled(rect, CornerRadius::same(12), BG_INPUT);
                p.rect_stroke(
                    rect,
                    CornerRadius::same(12),
                    Stroke::new(1.0_f32, LINE_SOFT),
                    StrokeKind::Inside,
                );
                p.text(
                    Pos2::new(rect.center().x, rect.center().y - 10.0),
                    Align2::CENTER_CENTER,
                    "Yukarıdan bir link yapıştır veya şarkı arat — anında FL Studio'ya sürükle",
                    FontId::proportional(13.5),
                    INK_PRIMARY,
                );
                p.text(
                    Pos2::new(rect.center().x, rect.center().y + 13.0),
                    Align2::CENTER_CENTER,
                    "YouTube · Spotify · SoundCloud · TikTok · Instagram · Oto BPM & Key · Kayıpsız WAV",
                    FontId::proportional(11.0),
                    INK_MUTED,
                );
                return;
            };

            // Sample metadata header row (Title + Format + Duration + Auto BPM + Auto Key + Save button)
            ui.horizontal(|ui| {
                ui.label(
                    egui::RichText::new(&sample.title)
                        .size(13.5)
                        .strong()
                        .color(INK_PRIMARY),
                );
                let ext = sample
                    .path
                    .extension()
                    .and_then(|e| e.to_str())
                    .unwrap_or("wav")
                    .to_uppercase();
                meta_chip(ui, &ext);
                if sample.duration_secs > 0.0 {
                    meta_chip(ui, &format_time(sample.duration_secs));
                }
                if let Some(bpm) = sample.estimated_bpm {
                    let bpm_btn = ui
                        .add(
                            egui::Button::new(
                                egui::RichText::new(format!("{bpm} BPM"))
                                    .size(11.0)
                                    .strong()
                                    .color(INK_PRIMARY),
                            )
                            .fill(CHIP_ACCENT_BG)
                            .stroke(Stroke::new(1.0_f32, LINE_STRONG))
                            .corner_radius(CornerRadius::same(99)),
                        )
                        .on_hover_text("BPM değerini panoya kopyalamak için tıkla.");
                    if bpm_btn.clicked() {
                        let _ = drag_drop::write_clipboard_text(&bpm.to_string());
                        shared.ui.lock().notice = Some(format!(
                            "{bpm} BPM panoya kopyalandı — FL Studio BPM'ine sağ tık → Type in value → Ctrl+V."
                        ));
                    }
                }
                if let Some(key) = &sample.estimated_key {
                    let key_btn = ui
                        .add(
                            egui::Button::new(
                                egui::RichText::new(&key.name)
                                    .size(11.0)
                                    .strong()
                                    .color(INK_PRIMARY),
                            )
                            .fill(CHIP_ACCENT_BG)
                            .stroke(Stroke::new(1.0_f32, LINE_STRONG))
                            .corner_radius(CornerRadius::same(99)),
                        )
                        .on_hover_text("Otomatik tespit edilen tonalite (Key). Kopyalamak için tıkla.");
                    if key_btn.clicked() {
                        let _ = drag_drop::write_clipboard_text(&key.name);
                        shared.ui.lock().notice =
                            Some(format!("{} tonu panoya kopyalandı.", key.name));
                    }
                }
                if host_bpm_x100 > 0 {
                    let h_bpm = host_bpm_x100 as f32 / 100.0;
                    meta_chip(ui, &format!("Proje {h_bpm:.0}"));
                }

                ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                    if sample.is_temp {
                        if ghost_button(ui, "+ Klasöre Kaydet")
                            .on_hover_text("Bu geçici sample'ı kalıcı olarak Belgeler\\Linkten Samples klasörüne kaydet.")
                            .clicked()
                        {
                            match audio::save_sample_to_folder(&sample) {
                                Ok(saved) => {
                                    let mut s = shared.ui.lock();
                                    s.library = audio::scan_library();
                                    s.notice = Some(format!(
                                        "Klasöre kaydedildi: {}",
                                        saved.file_name().unwrap_or_default().to_string_lossy()
                                    ));
                                }
                                Err(e) => {
                                    shared.ui.lock().error = Some(e);
                                }
                            }
                        }
                    } else if ghost_button(ui, "Klasörde Göster").clicked() {
                        drag_drop::reveal_in_explorer(&sample.path);
                    }
                });
            });

            ui.add_space(8.0);

            // Interactive painted waveform with live playhead scrub
            let wave_h = 88.0;
            let (rect, resp) = ui.allocate_exact_size(
                Vec2::new(ui.available_width(), wave_h),
                Sense::click_and_drag(),
            );
            let total_frames = (sample.stereo_pcm.len() / 2).max(1);
            let cur_frame = shared.playhead_frame.load(Ordering::Acquire);
            let progress = if sample.playable {
                (cur_frame as f32 / total_frames as f32).clamp(0.0, 1.0)
            } else {
                0.0
            };

            if sample.playable && (resp.clicked() || resp.dragged()) {
                if let Some(pos) = resp.interact_pointer_pos() {
                    let ratio = ((pos.x - rect.left()) / rect.width().max(1.0)).clamp(0.0, 1.0);
                    shared.set_playhead_ratio(ratio);
                }
            }

            let p = ui.painter();
            p.rect_filled(rect, CornerRadius::same(12), BG_INPUT);
            p.rect_stroke(
                rect,
                CornerRadius::same(12),
                Stroke::new(1.0_f32, LINE_SOFT),
                StrokeKind::Inside,
            );

            // Center hairline
            let mid_y = rect.center().y;
            p.line_segment(
                [
                    Pos2::new(rect.left() + 8.0, mid_y),
                    Pos2::new(rect.right() - 8.0, mid_y),
                ],
                Stroke::new(1.0_f32, Color32::from_rgba_premultiplied(255, 255, 255, 12)),
            );

            // Waveform bars
            let inner = rect.shrink2(Vec2::new(10.0, 8.0));
            let bins = sample.waveform_peaks.len().max(1);
            let step_x = inner.width() / bins as f32;
            let bar_w = (step_x * 0.62).clamp(1.5, 4.5);
            for (idx, &peak) in sample.waveform_peaks.iter().enumerate() {
                let frac = idx as f32 / bins as f32;
                let x = inner.left() + idx as f32 * step_x + step_x * 0.5;
                let half_h = (peak * inner.height() * 0.48).max(2.0);
                let col = if frac <= progress && sample.playable {
                    INK_PRIMARY
                } else {
                    Color32::from_rgb(86, 90, 102)
                };
                p.rect_filled(
                    Rect::from_center_size(Pos2::new(x, mid_y), Vec2::new(bar_w, half_h * 2.0)),
                    CornerRadius::same(2),
                    col,
                );
            }

            if sample.playable {
                let play_x = inner.left() + inner.width() * progress;
                p.line_segment(
                    [
                        Pos2::new(play_x, rect.top() + 5.0),
                        Pos2::new(play_x, rect.bottom() - 5.0),
                    ],
                    Stroke::new(2.0_f32, INK_PRIMARY),
                );
            } else {
                p.text(
                    rect.center(),
                    Align2::CENTER_CENTER,
                    "FLAC / MP3 hazır — aşağıdaki tutamaçtan direkt FL Studio'ya sürükle (canlı önizleme için WAV seç)",
                    FontId::proportional(11.5),
                    INK_MUTED,
                );
            }

            ui.add_space(10.0);

            // Transport + BPM Eşitle + Native Win32 Drag Handle row
            ui.horizontal(|ui| {
                let playing = shared.is_playing.load(Ordering::Acquire);
                let play_label = if playing { "■ Durdur" } else { "▶ Dinle" };
                if primary_button(ui, play_label, sample.playable).clicked() {
                    shared.toggle_play();
                }

                let mut loop_val = params.loop_playback.value();
                if toggle_chip(ui, "Döngü", loop_val).clicked() {
                    loop_val = !loop_val;
                    setter.begin_set_parameter(&params.loop_playback);
                    setter.set_parameter(&params.loop_playback, loop_val);
                    setter.end_set_parameter(&params.loop_playback);
                }

                // Audition Gain slider
                ui.add_space(4.0);
                let mut gain_db = util::gain_to_db(params.gain.value()).clamp(-24.0, 6.0);
                ui.label(egui::RichText::new("Ses").size(11.0).color(INK_MUTED));
                let slider = ui.add(
                    egui::Slider::new(&mut gain_db, -24.0..=6.0)
                        .show_value(false)
                        .max_decimals(1),
                );
                if slider.changed() {
                    setter.begin_set_parameter(&params.gain);
                    setter.set_parameter(&params.gain, util::db_to_gain(gain_db));
                    setter.end_set_parameter(&params.gain);
                }
                ui.label(
                    egui::RichText::new(format!("{gain_db:+.0} dB"))
                        .size(10.5)
                        .color(INK_MUTED),
                );

                ui.with_layout(Layout::right_to_left(Align::Center), |ui| {
                    // Native Win32 OLE Drag-to-DAW handle
                    let drag_btn = ui
                        .add(
                            egui::Button::new(
                                egui::RichText::new("⠿  FL Studio'ya Sürükle")
                                    .size(12.5)
                                    .strong()
                                    .color(INK_DARK),
                            )
                            .fill(INK_PRIMARY)
                            .corner_radius(CornerRadius::same(10))
                            .min_size(Vec2::new(168.0, 34.0))
                            .sense(Sense::click_and_drag()),
                        )
                        .on_hover_text(
                            "Basılı tutup doğrudan FL Studio Playlist, Channel Rack, Edison veya Slicex içine bırak.",
                        );

                    if drag_btn.drag_started() {
                        perform_drag_to_daw(&sample, shared);
                    } else if drag_btn.clicked() {
                        shared.ui.lock().notice = Some(
                            "Basılı tutup sürükle ve doğrudan FL Studio Playlist'ine bırak!".to_string(),
                        );
                    }

                    // BPM Eşitle toggle button (Syrus's request!)
                    let bpm_sync_lbl = if sync_bpm {
                        "BPM Eşitle: Açık"
                    } else {
                        "BPM Eşitle"
                    };
                    let bpm_sync_resp = toggle_chip(ui, bpm_sync_lbl, sync_bpm).on_hover_text(
                        "Açıksa sürüklenen WAV dosyasına tespit edilen BPM + Key (ACID) verisini gömer (FL Studio bırakınca tempo grid'ine oturtur) ve BPM değerini panoya kopyalar.",
                    );
                    if bpm_sync_resp.clicked() {
                        {
                            let mut s = shared.ui.lock();
                            s.sync_bpm_on_drag = !s.sync_bpm_on_drag;
                        }
                        api::persist_preferences(shared);
                    }
                });
            });
        });
}

fn pill_tab(ui: &mut egui::Ui, label: &str, active: bool) -> egui::Response {
    let (fill, ink) = if active {
        (INK_PRIMARY, INK_DARK)
    } else {
        (Color32::TRANSPARENT, INK_MUTED)
    };
    ui.add(
        egui::Button::new(egui::RichText::new(label).size(11.5).strong().color(ink))
            .fill(fill)
            .stroke(Stroke::NONE)
            .corner_radius(CornerRadius::same(99))
            .min_size(Vec2::new(0.0, 24.0)),
    )
}

fn pill_choice(ui: &mut egui::Ui, label: &str, active: bool) -> egui::Response {
    let (fill, ink, stroke) = if active {
        (INK_PRIMARY, INK_DARK, Stroke::NONE)
    } else {
        (BG_ELEVATED, INK_MUTED, Stroke::new(1.0_f32, LINE_SOFT))
    };
    ui.add(
        egui::Button::new(egui::RichText::new(label).size(11.0).strong().color(ink))
            .fill(fill)
            .stroke(stroke)
            .corner_radius(CornerRadius::same(99))
            .min_size(Vec2::new(0.0, 25.0)),
    )
}

fn toggle_chip(ui: &mut egui::Ui, label: &str, active: bool) -> egui::Response {
    let (fill, ink, stroke) = if active {
        (
            Color32::from_rgb(38, 42, 52),
            INK_PRIMARY,
            Stroke::new(1.0_f32, LINE_STRONG),
        )
    } else {
        (BG_INPUT, INK_MUTED, Stroke::new(1.0_f32, LINE_SOFT))
    };
    ui.add(
        egui::Button::new(egui::RichText::new(label).size(11.0).color(ink))
            .fill(fill)
            .stroke(stroke)
            .corner_radius(CornerRadius::same(99))
            .min_size(Vec2::new(0.0, 25.0)),
    )
}

fn primary_button(ui: &mut egui::Ui, label: &str, enabled: bool) -> egui::Response {
    let fill = if enabled {
        INK_PRIMARY
    } else {
        Color32::from_rgb(46, 48, 56)
    };
    let ink = if enabled { INK_DARK } else { INK_MUTED };
    ui.add_enabled(
        enabled,
        egui::Button::new(egui::RichText::new(label).size(12.0).strong().color(ink))
            .fill(fill)
            .stroke(Stroke::NONE)
            .corner_radius(CornerRadius::same(10))
            .min_size(Vec2::new(0.0, 32.0)),
    )
}

fn ghost_button(ui: &mut egui::Ui, label: &str) -> egui::Response {
    ui.add(
        egui::Button::new(egui::RichText::new(label).size(11.5).color(INK_PRIMARY))
            .fill(BG_ELEVATED)
            .stroke(Stroke::new(1.0_f32, LINE_SOFT))
            .corner_radius(CornerRadius::same(99))
            .min_size(Vec2::new(0.0, 26.0)),
    )
}

fn meta_chip(ui: &mut egui::Ui, label: &str) {
    Frame::NONE
        .fill(BG_ELEVATED)
        .stroke(Stroke::new(1.0_f32, LINE_SOFT))
        .corner_radius(CornerRadius::same(99))
        .inner_margin(Margin::symmetric(8, 2))
        .show(ui, |ui| {
            ui.label(egui::RichText::new(label).size(10.5).color(INK_MUTED));
        });
}

fn format_time(secs: f32) -> String {
    let total = secs.max(0.0).round() as u32;
    let m = total / 60;
    let s = total % 60;
    format!("{m}:{s:02}")
}
