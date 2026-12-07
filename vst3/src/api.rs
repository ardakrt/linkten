use crate::audio;
use crate::state::{AccountState, AudioFormat, SearchSource, SearchTrack, SharedState};
use serde::{Deserialize, Serialize};
use serde_json::{json, Value};
use std::fs;
use std::io::Write;
use std::sync::atomic::Ordering;
use std::sync::Arc;
use std::time::Duration;

#[derive(Serialize, Deserialize, Default)]
struct StoredConfig {
    server_url: Option<String>,
    video_auth: Option<String>,
    save_to_samples_folder: Option<bool>,
    sync_bpm_on_drag: Option<bool>,
}

fn config_file_path() -> std::path::PathBuf {
    audio::config_dir().join("vst3_session.json")
}

fn save_stored_config(
    server_url: &str,
    cookie: Option<&str>,
    save_to_samples_folder: bool,
    sync_bpm_on_drag: bool,
) {
    let cfg = StoredConfig {
        server_url: Some(server_url.to_string()),
        video_auth: cookie.map(str::to_string),
        save_to_samples_folder: Some(save_to_samples_folder),
        sync_bpm_on_drag: Some(sync_bpm_on_drag),
    };
    if let Ok(raw) = serde_json::to_string_pretty(&cfg) {
        let _ = fs::write(config_file_path(), raw);
    }
}

pub fn persist_preferences(state: &SharedState) {
    let (base, save_folder, sync_bpm) = {
        let ui = state.ui.lock();
        (
            base_url_from_str(&ui.server_url),
            ui.save_to_samples_folder,
            ui.sync_bpm_on_drag,
        )
    };
    let cookie = state.session_cookie.lock().clone();
    save_stored_config(&base, cookie.as_deref(), save_folder, sync_bpm);
}

fn load_stored_config() -> StoredConfig {
    fs::read_to_string(config_file_path())
        .ok()
        .and_then(|s| serde_json::from_str(&s).ok())
        .unwrap_or_default()
}

fn make_no_redirect_agent() -> ureq::Agent {
    ureq::AgentBuilder::new()
        .timeout_connect(Duration::from_secs(12))
        .timeout_read(Duration::from_secs(90))
        .timeout_write(Duration::from_secs(15))
        .redirects(0)
        .user_agent("Linkten-VST3/1.1")
        .build()
}

fn apply_auth_header(
    mut req: ureq::Request,
    cookie_opt: &Option<String>,
) -> ureq::Request {
    req = req.set("Accept-Language", "tr");
    if let Some(tok) = cookie_opt {
        if !tok.is_empty() {
            req = req.set("Cookie", &format!("video_auth={tok}"));
        }
    }
    req
}

fn extract_video_auth(resp: &ureq::Response) -> Option<String> {
    for val in resp.all("set-cookie") {
        for part in val.split(';') {
            let trimmed = part.trim();
            if let Some(tok) = trimmed.strip_prefix("video_auth=") {
                if !tok.is_empty() {
                    return Some(tok.to_string());
                }
            }
        }
    }
    None
}

fn extract_error_msg(err: ureq::Error) -> String {
    match err {
        ureq::Error::Status(code, resp) => {
            if let Ok(v) = resp.into_json::<Value>() {
                if let Some(msg) = v.get("error").and_then(|e| e.as_str()) {
                    return msg.to_string();
                }
            }
            format!("Sunucu hatası (HTTP {code})")
        }
        ureq::Error::Transport(t) => format!("Bağlantı hatası: {t}"),
    }
}

fn base_url_from_str(raw: &str) -> String {
    let trimmed = raw.trim().trim_end_matches('/');
    if trimmed.starts_with("http://") || trimmed.starts_with("https://") {
        trimmed.to_string()
    } else {
        "https://linkten.app".to_string()
    }
}

fn base_url(state: &SharedState) -> String {
    let raw = state.ui.lock().server_url.clone();
    base_url_from_str(&raw)
}

pub fn restore_session_async(state: Arc<SharedState>) {
    let cfg = load_stored_config();
    {
        let mut ui = state.ui.lock();
        if let Some(srv) = cfg.server_url.filter(|s| s.starts_with("http")) {
            ui.server_url = srv;
        }
        if let Some(save_f) = cfg.save_to_samples_folder {
            ui.save_to_samples_folder = save_f;
        }
        if let Some(sync_b) = cfg.sync_bpm_on_drag {
            ui.sync_bpm_on_drag = sync_b;
        }
        // Load local library immediately (works offline)
        ui.library = audio::scan_library();
    }
    if let Some(tok) = cfg.video_auth.filter(|s| !s.is_empty()) {
        *state.session_cookie.lock() = Some(tok);
    }

    std::thread::spawn(move || {
        let cookie = state.session_cookie.lock().clone();
        if cookie.is_none() {
            return;
        }
        let base = base_url(&state);
        let agent = state.http_agent.clone();
        let req = apply_auth_header(agent.get(&format!("{base}/api/session")), &cookie);
        if let Ok(resp) = req.call() {
            if let Ok(v) = resp.into_json::<Value>() {
                if v.get("authenticated").and_then(|b| b.as_bool()) == Some(true) {
                    let mut ui = state.ui.lock();
                    ui.account = AccountState {
                        signed_in: true,
                        display_name: v
                            .get("display_name")
                            .and_then(|s| s.as_str())
                            .or_else(|| v.get("email").and_then(|s| s.as_str()))
                            .unwrap_or("Üye")
                            .to_string(),
                        email: v
                            .get("email")
                            .and_then(|s| s.as_str())
                            .unwrap_or("")
                            .to_string(),
                        plan: if v.get("is_vip").and_then(|b| b.as_bool()) == Some(true) {
                            "VIP".to_string()
                        } else if v.get("plan").and_then(|s| s.as_str()) == Some("plus") {
                            "Linkten+".to_string()
                        } else {
                            "Üye".to_string()
                        },
                    };
                }
            }
        }
    });
}

pub fn login_async(state: Arc<SharedState>, email: String, password: String) {
    {
        let mut ui = state.ui.lock();
        ui.login_busy = true;
        ui.error = None;
        ui.notice = None;
    }
    std::thread::spawn(move || {
        let base = base_url(&state);
        let agent = state.http_agent.clone();
        let res = agent
            .post(&format!("{base}/api/login"))
            .set("Accept-Language", "tr")
            .send_json(json!({
                "email": email.trim(),
                "password": password,
                "remember": true,
            }));
        match res {
            Ok(resp) => {
                let tok = extract_video_auth(&resp);
                let body = resp.into_json::<Value>().unwrap_or(Value::Null);
                let token = tok.or_else(|| {
                    body.get("session_token")
                        .and_then(|s| s.as_str())
                        .map(str::to_string)
                });
                if let Some(t) = token {
                    *state.session_cookie.lock() = Some(t.clone());
                    let (save_f, sync_b) = {
                        let mut ui = state.ui.lock();
                        ui.login_busy = false;
                        ui.login_password.clear();
                        ui.show_account_drawer = false;
                        ui.account = AccountState {
                            signed_in: true,
                            display_name: body
                                .get("display_name")
                                .and_then(|s| s.as_str())
                                .unwrap_or_else(|| email.trim())
                                .to_string(),
                            email: email.trim().to_string(),
                            plan: "Üye".to_string(),
                        };
                        ui.notice = Some("Linkten hesabına giriş yapıldı.".to_string());
                        (ui.save_to_samples_folder, ui.sync_bpm_on_drag)
                    };
                    save_stored_config(&base, Some(&t), save_f, sync_b);
                    restore_session_async(state);
                } else {
                    let mut ui = state.ui.lock();
                    ui.login_busy = false;
                    ui.error = Some(
                        body.get("error")
                            .and_then(|s| s.as_str())
                            .unwrap_or("Giriş 2FA gerektiriyor veya oturum döndürmedi.")
                            .to_string(),
                    );
                }
            }
            Err(err) => {
                let mut ui = state.ui.lock();
                ui.login_busy = false;
                ui.error = Some(extract_error_msg(err));
            }
        }
    });
}

pub fn logout(state: &SharedState) {
    let base = base_url(state);
    *state.session_cookie.lock() = None;
    let (save_f, sync_b) = {
        let mut ui = state.ui.lock();
        ui.account = AccountState::default();
        ui.notice = Some("Çıkış yapıldı — misafir modundasın.".to_string());
        (ui.save_to_samples_folder, ui.sync_bpm_on_drag)
    };
    save_stored_config(&base, None, save_f, sync_b);
}

pub fn search_music_async(state: Arc<SharedState>, query: String, source: SearchSource) {
    {
        let mut ui = state.ui.lock();
        ui.search_busy = true;
        ui.error = None;
    }
    std::thread::spawn(move || {
        let base = base_url(&state);
        let cookie = state.session_cookie.lock().clone();
        let agent = state.http_agent.clone();
        let req = apply_auth_header(
            agent.post(&format!("{base}/api/music/search")),
            &cookie,
        );
        match req.send_json(json!({
            "query": query.trim(),
            "source": source.as_api_str(),
        })) {
            Ok(resp) => {
                let body = resp.into_json::<Value>().unwrap_or(Value::Null);
                let mut tracks = Vec::new();
                if let Some(arr) = body.get("items").and_then(|v| v.as_array()) {
                    for item in arr {
                        let title = item
                            .get("title")
                            .and_then(|s| s.as_str())
                            .unwrap_or("Parça")
                            .to_string();
                        let artist = item
                            .get("artist")
                            .and_then(|s| s.as_str())
                            .unwrap_or("")
                            .to_string();
                        let url = item
                            .get("url")
                            .and_then(|s| s.as_str())
                            .unwrap_or("")
                            .to_string();
                        if url.is_empty() {
                            continue;
                        }
                        let platform = item
                            .get("source_label")
                            .or_else(|| item.get("platform"))
                            .and_then(|s| s.as_str())
                            .unwrap_or("YouTube Music")
                            .to_string();
                        let duration = item.get("duration").and_then(|d| d.as_f64());
                        tracks.push(SearchTrack {
                            title,
                            artist,
                            duration,
                            url,
                            platform,
                            raw_json: item.clone(),
                        });
                    }
                }
                let mut ui = state.ui.lock();
                ui.search_busy = false;
                ui.search_results = tracks;
                if ui.search_results.is_empty() {
                    ui.notice = Some("Aramayla eşleşen parça bulunamadı.".to_string());
                }
            }
            Err(err) => {
                let mut ui = state.ui.lock();
                ui.search_busy = false;
                ui.error = Some(extract_error_msg(err));
            }
        }
    });
}

fn parse_trim(enabled: bool, start_s: &str, end_s: &str) -> Result<Option<(f64, f64)>, String> {
    if !enabled {
        return Ok(None);
    }
    let s: f64 = parse_timecode(start_s)
        .ok_or("Geçersiz başlangıç süresi (örn. 0 veya 0:15).")?;
    let e: f64 =
        parse_timecode(end_s).ok_or("Geçersiz bitiş süresi (örn. 15 veya 0:30).")?;
    if !s.is_finite() || !e.is_finite() || s < 0.0 || e <= s {
        return Err("Bitiş süresi başlangıçtan büyük olmalı.".to_string());
    }
    if e - s < 1.0 {
        return Err("Kırpılan kesit en az 1 saniye olmalı.".to_string());
    }
    Ok(Some((s, e)))
}

fn parse_timecode(raw: &str) -> Option<f64> {
    let t = raw.trim();
    if t.is_empty() {
        return None;
    }
    if !t.contains(':') {
        return t.replace(',', ".").parse::<f64>().ok();
    }
    let parts: Vec<&str> = t.split(':').collect();
    if parts.len() == 2 {
        let m: f64 = parts[0].parse().ok()?;
        let s: f64 = parts[1].replace(',', ".").parse().ok()?;
        Some(m * 60.0 + s)
    } else if parts.len() == 3 {
        let h: f64 = parts[0].parse().ok()?;
        let m: f64 = parts[1].parse().ok()?;
        let s: f64 = parts[2].replace(',', ".").parse().ok()?;
        Some(h * 3600.0 + m * 60.0 + s)
    } else {
        None
    }
}

pub fn cancel_active_job(state: Arc<SharedState>) {
    state.cancel_flag.store(true, Ordering::Release);
    let job_id = state.ui.lock().job.job_id.clone();
    if let Some(jid) = job_id {
        let base = base_url(&state);
        let cookie = state.session_cookie.lock().clone();
        let agent = state.http_agent.clone();
        std::thread::spawn(move || {
            let req = apply_auth_header(
                agent.post(&format!("{base}/api/jobs/{jid}/cancel")),
                &cookie,
            );
            let _ = req.send_json(json!({}));
        });
    }
}

pub fn pull_sample_async(
    state: Arc<SharedState>,
    url: String,
    signed_track: Option<Value>,
) {
    let (base, format, trim_res, loudnorm, sponsorblock, save_to_folder) = {
        let mut ui = state.ui.lock();
        if ui.job.active {
            return;
        }
        let trim_res = parse_trim(ui.trim_enabled, &ui.trim_start, &ui.trim_end);
        if let Err(msg) = &trim_res {
            ui.error = Some(msg.clone());
            return;
        }
        ui.error = None;
        ui.notice = None;
        ui.job.active = true;
        ui.job.job_id = None;
        ui.job.phase = "Bağlantı inceleniyor...".to_string();
        ui.job.progress = 0.06;
        ui.job.title = None;
        ui.job.detail = "Linkten'e bağlanılıyor".to_string();
        (
            base_url(&state),
            ui.format,
            trim_res.unwrap(),
            ui.loudnorm,
            ui.sponsorblock,
            ui.save_to_samples_folder,
        )
    };

    state.cancel_flag.store(false, Ordering::Release);

    std::thread::spawn(move || {
        let res = run_pull_pipeline(
            &state,
            &base,
            url.trim(),
            format,
            trim_res,
            loudnorm,
            sponsorblock,
            save_to_folder,
            signed_track,
        );
        let mut ui = state.ui.lock();
        ui.job.active = false;
        match res {
            Ok((title, meta_hint)) => {
                ui.job.phase = "Hazır".to_string();
                ui.job.progress = 1.0;
                if save_to_folder {
                    ui.library = audio::scan_library();
                }
                ui.notice = Some(if meta_hint.is_empty() {
                    format!("Hazır — \"{title}\" direkt FL Studio'ya sürüklenebilir!")
                } else {
                    format!("Hazır ({meta_hint}) — \"{title}\" direkt FL Studio'ya sürükle!")
                });
            }
            Err(msg) => {
                if !state.cancel_flag.load(Ordering::Acquire) {
                    ui.error = Some(msg);
                } else {
                    ui.notice = Some("İptal edildi.".to_string());
                }
            }
        }
    });
}

#[allow(clippy::too_many_arguments)]
fn run_pull_pipeline(
    state: &SharedState,
    base: &str,
    url: &str,
    format: AudioFormat,
    trim: Option<(f64, f64)>,
    loudnorm: bool,
    sponsorblock: bool,
    save_to_folder: bool,
    signed_track: Option<Value>,
) -> Result<(String, String), String> {
    if url.is_empty() {
        return Err("Önce bir medya bağlantısı yapıştır.".to_string());
    }

    let cookie = state.session_cookie.lock().clone();
    let agent = state.http_agent.clone();

    let quality_val: Value = if format.is_lossless() {
        json!("lossless")
    } else {
        json!(320)
    };

    let mut inspect_body = json!({
        "url": url,
        "mode": "audio",
        "quality": quality_val,
        "audio_format": format.as_api_str(),
        "loudnorm": loudnorm,
        "embed_cover": false,
    });
    if sponsorblock && (url.contains("youtube.com") || url.contains("youtu.be")) {
        inspect_body["sponsorblock"] = json!(true);
    }
    if let Some((s, e)) = trim {
        inspect_body["clip_start"] = json!(s);
        inspect_body["clip_end"] = json!(e);
    }
    if let Some(track) = signed_track {
        inspect_body["track"] = track;
    }

    let inspect_resp = apply_auth_header(agent.post(&format!("{base}/api/inspect")), &cookie)
        .send_json(inspect_body)
        .map_err(extract_error_msg)?;
    let inspect_json: Value = inspect_resp
        .into_json()
        .map_err(|e| format!("Sunucu yanıtı okunamadı: {e}"))?;

    let job_id = inspect_json
        .get("id")
        .or_else(|| inspect_json.get("job").and_then(|j| j.get("id")))
        .and_then(|v| v.as_str())
        .ok_or("Sunucu işlem kimliği döndürmedi.")?
        .to_string();

    {
        let mut ui = state.ui.lock();
        ui.job.job_id = Some(job_id.clone());
        ui.job.phase = "Medya analiz ediliyor...".to_string();
        ui.job.progress = 0.14;
    }

    let mut download_triggered = false;
    let mut final_title = String::from("Linkten Sample");
    let mut final_platform = String::from("Medya");

    for poll_idx in 0..720 {
        if state.cancel_flag.load(Ordering::Acquire) {
            return Err("İptal edildi".to_string());
        }
        // Fast 180ms poll at the start so quick pulls land in FL Studio almost instantly
        let wait_ms = if poll_idx < 35 { 180 } else { 300 };
        std::thread::sleep(Duration::from_millis(wait_ms));

        let poll_resp = apply_auth_header(
            agent.get(&format!("{base}/api/jobs/{job_id}")),
            &cookie,
        )
        .call()
        .map_err(extract_error_msg)?;
        let job: Value = poll_resp
            .into_json()
            .map_err(|e| format!("İşlem durumu okunamadı: {e}"))?;

        let status = job.get("status").and_then(|s| s.as_str()).unwrap_or("");
        let phase = job.get("phase").and_then(|s| s.as_str()).unwrap_or(status);
        let pct = job.get("progress").and_then(|p| p.as_f64()).unwrap_or(0.0) as f32;
        if let Some(t) = job.get("title").and_then(|s| s.as_str()) {
            if !t.is_empty() {
                final_title = t.to_string();
            }
        }
        if let Some(p) = job.get("platform").and_then(|s| s.as_str()) {
            if !p.is_empty() {
                final_platform = p.to_string();
            }
        }

        {
            let mut ui = state.ui.lock();
            ui.job.title = Some(final_title.clone());
            ui.job.phase = match phase {
                "queued" => "Sırada...".to_string(),
                "inspect" | "inspecting" => "Kaynak inceleniyor...".to_string(),
                "match" => "Stüdyo sesi eşleştiriliyor...".to_string(),
                "download" | "downloading" => {
                    format!("İndiriliyor (%{:.0})...", pct.clamp(0.0, 100.0))
                }
                "convert" | "merge" => format!("{} hazırlanıyor...", format.ext().to_uppercase()),
                _ => format!("Hazırlanıyor (%{:.0})...", pct.clamp(0.0, 100.0)),
            };
            ui.job.progress =
                (0.15 + (pct.clamp(0.0, 100.0) / 100.0) * 0.72).clamp(0.15, 0.90);
            ui.job.detail = final_platform.clone();
        }

        match status {
            "error" => {
                let err = job
                    .get("error")
                    .and_then(|s| s.as_str())
                    .unwrap_or("Linkten tarafında hazırlama başarısız oldu.");
                return Err(err.to_string());
            }
            "cancelled" => return Err("İptal edildi".to_string()),
            "ready" => {
                if !download_triggered {
                    download_triggered = true;
                    let dur = job.get("duration").and_then(|d| d.as_f64());
                    let mut dl_body = json!({
                        "mode": "audio",
                        "quality": quality_val,
                        "audio_format": format.as_api_str(),
                        "loudnorm": loudnorm,
                        "embed_cover": false,
                    });
                    if sponsorblock && final_platform == "YouTube" {
                        dl_body["sponsorblock"] = json!(true);
                    }
                    if let Some((s, e)) = trim {
                        let clamped_end = dur.map(|d| e.min(d)).unwrap_or(e);
                        if clamped_end > s + 0.99 {
                            dl_body["clip_start"] = json!(s);
                            dl_body["clip_end"] = json!(clamped_end);
                        }
                    }
                    let _ = apply_auth_header(
                        agent.post(&format!("{base}/api/jobs/{job_id}/download")),
                        &cookie,
                    )
                    .send_json(dl_body)
                    .map_err(extract_error_msg)?;
                }
            }
            "complete" => {
                break;
            }
            _ => {}
        }
    }

    if state.cancel_flag.load(Ordering::Acquire) {
        return Err("İptal edildi".to_string());
    }

    {
        let mut ui = state.ui.lock();
        ui.job.phase = "Ses DAW'a aktarılıyor...".to_string();
        ui.job.progress = 0.91;
    }

    let file_url = format!("{base}/api/jobs/{job_id}/file");
    let file_resp = if cookie.is_some() {
        let no_redir = make_no_redirect_agent();
        let first = apply_auth_header(no_redir.get(&file_url), &cookie)
            .call()
            .map_err(extract_error_msg)?;
        if (300..400).contains(&first.status()) {
            let loc = first
                .header("Location")
                .ok_or("Dosya yönlendirme adresi eksik.")?
                .to_string();
            ureq::AgentBuilder::new()
                .timeout_connect(Duration::from_secs(12))
                .timeout_read(Duration::from_secs(120))
                .user_agent("Linkten-VST3/1.1")
                .build()
                .get(&loc)
                .call()
                .map_err(extract_error_msg)?
        } else {
            first
        }
    } else {
        agent
            .get(&file_url)
            .set("Accept-Language", "tr")
            .call()
            .map_err(extract_error_msg)?
    };

    let dest_path = audio::unique_sample_path(&final_title, format.ext(), save_to_folder);
    let mut reader = file_resp.into_reader();
    let mut out_file =
        fs::File::create(&dest_path).map_err(|e| format!("Dosya oluşturulamadı: {e}"))?;
    let mut buf = [0u8; 65536];
    let mut total_written = 0u64;
    loop {
        if state.cancel_flag.load(Ordering::Acquire) {
            drop(out_file);
            let _ = fs::remove_file(&dest_path);
            return Err("İptal edildi".to_string());
        }
        let n = std::io::Read::read(&mut reader, &mut buf)
            .map_err(|e| format!("İndirme okuma hatası: {e}"))?;
        if n == 0 {
            break;
        }
        out_file
            .write_all(&buf[..n])
            .map_err(|e| format!("Disk yazma hatası: {e}"))?;
        total_written += n as u64;
        if total_written > 400 * 1024 * 1024 {
            drop(out_file);
            let _ = fs::remove_file(&dest_path);
            return Err("İndirilen ses 400 MB güvenlik sınırını aştı.".to_string());
        }
    }
    drop(out_file);

    {
        let mut ui = state.ui.lock();
        ui.job.phase = "BPM & Key analiz ediliyor...".to_string();
        ui.job.progress = 0.97;
    }

    let host_sr = state.host_sample_rate.load(Ordering::Acquire).max(44100);
    let sample = audio::load_sample_from_disk(
        &dest_path,
        Some(final_title.clone()),
        final_platform,
        host_sr,
        !save_to_folder,
    )?;

    let meta_hint = match (sample.estimated_bpm, sample.estimated_key.as_ref()) {
        (Some(b), Some(k)) => format!("{b} BPM · {}", k.name),
        (Some(b), None) => format!("{b} BPM"),
        (None, Some(k)) => k.name.clone(),
        (None, None) => String::new(),
    };
    state.load_sample(Arc::new(sample), true);

    Ok((final_title, meta_hint))
}
