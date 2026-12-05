/* Download preferences sync with the authenticated account DB and mirror locally for instant load. */
const DOWNLOAD_PREFS_KEY = 'akis-download-preferences';
function readStoredDownloadPreferences() {
  try {
    const raw = localStorage.getItem(DOWNLOAD_PREFS_KEY);
    if (!raw) return null;
    const value = JSON.parse(raw);
    return value && typeof value === 'object' ? value : null;
  } catch {
    return null;
  }
}
function downloadPreferences() {
  return readStoredDownloadPreferences() || {};
}
function writeLocalDownloadPreferences(prefs) {
  try {
    localStorage.setItem(DOWNLOAD_PREFS_KEY, JSON.stringify({
      mode: prefs.mode === 'audio' ? 'audio' : 'video',
      video: String(prefs.video || ''),
      audio: String(prefs.audio || ''),
    }));
    return true;
  } catch {
    return false;
  }
}
function favoriteQuality(mode) { return downloadPreferences()[mode] || ''; }
function markFavorite(button, quality, mode) {
  if (String(favoriteQuality(mode)) === String(quality)) {
    button.classList.add('favorite-quality');
    const hint = document.createElement('span');
    hint.className = 'favorite-label';
    hint.textContent = window.__t ? window.__t('js.your_favorite', 'Favorin') : 'Favorin';
    const top = button.querySelector('.quality-top');
    if (top) top.append(hint);
    else button.append(hint);
  }
}
function preferredMode(job) {
  const mode = downloadPreferences().mode;
  return mode === 'audio' && job.audio_available !== false ? 'audio' : 'video';
}
function createDownloadOptions(id, job) {
  const box = document.createElement('div');
  box.className = 'download-options';
  const label = document.createElement('label');
  const input = document.createElement('input');
  input.id = 'option-' + id + '-download_name';
  input.dataset.option = 'download_name';
  input.type = 'text';
  input.autocomplete = 'off';
  input.maxLength = 100;
  input.placeholder = (window.__t ? window.__t('js.uses_video_title_if_left_blank', 'Boş bırakırsan video adı kullanılır'):'Boş bırakırsan video adı kullanılır');
  input.value = job.download_name || '';
  label.htmlFor = input.id;
  label.textContent = (window.__t ? window.__t('js.file_name', 'Dosya adı'):'Dosya adı');
  box.append(label, input);
  return box;
}
function readDownloadOptions(container) {
  return Object.fromEntries([...container.querySelectorAll('[data-option]')].map(input => [input.dataset.option, input.value.trim()]));
}
function syncPowerOptionVisibility(mode, job) {
  const isAudio = mode === 'audio';
  const isPhotoPost = Boolean(job?.photo_post);
  const isYouTube = job?.platform === 'YouTube';
  const vidBox = document.getElementById('videoAdvancedControls');
  const clipFmtSel = document.getElementById('clipFormatSelect');
  const muteToggle = document.getElementById('muteAudioToggle');
  const clipHint = document.getElementById('clipFormatHint');
  const clipFmt = (!isAudio && !isPhotoPost && clipFmtSel?.value) ? clipFmtSel.value : 'mp4';
  const isAnim = clipFmt === 'gif' || clipFmt === 'webp';
  if (vidBox) vidBox.hidden = isAudio || isPhotoPost;
  if (muteToggle) {
    if (isAnim) {
      muteToggle.checked = true;
      muteToggle.disabled = true;
    } else {
      muteToggle.disabled = isAudio || isPhotoPost;
    }
  }
  if (clipHint) clipHint.hidden = !isAnim || isAudio || isPhotoPost;
  const sbRow = document.getElementById('sponsorblockRow');
  const sbToggle = document.getElementById('sponsorblockToggle');
  if (sbRow && sbToggle) {
    sbRow.hidden = !isYouTube;
    sbToggle.disabled = !isYouTube;
    if (!isYouTube) sbToggle.checked = false;
  }
  const audBox = document.getElementById('audioAdvancedControls');
  if (audBox) audBox.hidden = !isAudio;
  const subModeSel = document.getElementById('subtitleModeSelect');
  const subLangField = document.getElementById('subtitleLangField');
  const subLangSel = document.getElementById('subtitleLangSelect');
  if (subModeSel) {
    const embedOpt = subModeSel.querySelector('option[value="embed"]');
    const blockEmbed = isAudio || isAnim;
    if (embedOpt) embedOpt.disabled = blockEmbed;
    if (blockEmbed && subModeSel.value === 'embed') subModeSel.value = 'none';
    const showLang = subModeSel.value !== 'none' && Boolean(subLangSel && subLangSel.options.length);
    if (subLangField) subLangField.hidden = !showLang;
    if (subLangSel) subLangSel.disabled = subModeSel.value === 'none';
  }
  const trackBar = document.getElementById('audioTrackBar');
  const trackSel = document.getElementById('audioLangSelect');
  if (trackBar && trackSel) {
    const hasTracks = Array.isArray(job?.audio_tracks) && job.audio_tracks.length >= 2 && !isPhotoPost;
    const muted = !isAudio && (isAnim || Boolean(muteToggle?.checked));
    trackBar.hidden = !hasTracks || muted;
    trackSel.disabled = !hasTracks || muted;
  }
  if (typeof updateTrimSummary === 'function') updateTrimSummary();
}
function handleClipFormatChange(job) {
  const clipFmtSel = document.getElementById('clipFormatSelect');
  const muteToggle = document.getElementById('muteAudioToggle');
  const fmt = clipFmtSel?.value || 'mp4';
  const isAnim = fmt === 'gif' || fmt === 'webp';
  if (isAnim) {
    const trimOptions = document.getElementById('trimOptions');
    const clipStartEl = document.getElementById('clipStart');
    const clipEndEl = document.getElementById('clipEnd');
    const dur = trimTimelineDuration || Number(job?.duration) || 0;
    if (trimOptions && !trimOptions.hidden) trimOptions.open = true;
    if (dur > 20 && clipStartEl && clipEndEl) {
      const sVal = clipStartEl.value.trim() !== '' ? Math.max(0, Number(clipStartEl.value) || 0) : 0;
      const eVal = clipEndEl.value.trim() !== '' ? Number(clipEndEl.value) : 0;
      if (!(eVal > sVal && eVal - sVal <= 20)) {
        const nextStart = Math.min(Math.max(0, Math.floor(sVal)), Math.max(0, Math.floor(dur - 1)));
        const nextEnd = Math.min(Math.ceil(dur), nextStart + 10);
        clipStartEl.value = String(nextStart);
        clipEndEl.value = String(Math.max(nextStart + 1, nextEnd));
        renderTrimTimelineState();
      }
    }
  } else if (muteToggle && muteToggle.disabled) {
    muteToggle.disabled = false;
    muteToggle.checked = false;
  }
}
let trimTimelineDuration = 0;
let trimTimelineInitialized = false;

function formatTrimClock(secs) {
  const safe = Math.max(0, Math.round(Number(secs) || 0));
  const hrs = Math.floor(safe / 3600);
  const mins = Math.floor((safe % 3600) / 60);
  const rem = safe % 60;
  if (hrs > 0) return `${hrs}:${String(mins).padStart(2, '0')}:${String(rem).padStart(2, '0')}`;
  return `${mins}:${String(rem).padStart(2, '0')}`;
}

function syncTrimChapterHighlight(startVal, endVal) {
  const chList = document.getElementById('chapterList');
  if (!chList) return;
  for (const chip of chList.children) {
    const cs = Number(chip.dataset.start);
    const ce = Number(chip.dataset.end);
    const match = startVal !== null && endVal !== null && Math.abs(cs - startVal) < 0.6 && Math.abs(ce - endVal) < 0.6;
    chip.setAttribute('aria-pressed', String(match));
  }
}

function renderTrimTimelineState() {
  if (typeof updateTrimSummary==='function') updateTrimSummary();
  const wrap = document.getElementById('trimTimelineWrap');
  if (!wrap) return;
  const dur = trimTimelineDuration;
  if (!(dur > 0)) {
    wrap.hidden = true;
    return;
  }
  wrap.hidden = false;
  const clipStartEl = document.getElementById('clipStart');
  const clipEndEl = document.getElementById('clipEnd');
  const rawS = (clipStartEl?.value || '').trim();
  const rawE = (clipEndEl?.value || '').trim();
  const hasTrim = rawS !== '' || rawE !== '';
  const startSec = Math.max(0, Math.min(dur - 1, rawS !== '' ? Number(rawS) || 0 : 0));
  const endSec = Math.max(startSec + 1, Math.min(dur, rawE !== '' ? Number(rawE) || dur : dur));

  const startPct = (startSec / dur) * 100;
  const endPct = (endSec / dur) * 100;
  const fill = document.getElementById('trimTrackFill');
  const hStart = document.getElementById('trimHandleStart');
  const hEnd = document.getElementById('trimHandleEnd');
  const summary = document.getElementById('trimRangeSummary');
  const resetBtn = document.getElementById('trimResetButton');

  if (fill) {
    fill.style.left = `${startPct}%`;
    fill.style.width = `${Math.max(0, endPct - startPct)}%`;
  }
  if (hStart) {
    hStart.style.left = `${startPct}%`;
    hStart.setAttribute('aria-valuemax', String(Math.max(0, Math.floor(endSec - 1))));
    hStart.setAttribute('aria-valuenow', String(Math.round(startSec)));
    hStart.setAttribute('aria-valuetext', formatTrimClock(startSec));
  }
  if (hEnd) {
    hEnd.style.left = `${endPct}%`;
    hEnd.setAttribute('aria-valuemin', String(Math.ceil(startSec + 1)));
    hEnd.setAttribute('aria-valuemax', String(Math.ceil(dur)));
    hEnd.setAttribute('aria-valuenow', String(Math.round(endSec)));
    hEnd.setAttribute('aria-valuetext', formatTrimClock(endSec));
  }
  if (summary) {
    if (hasTrim && (startSec > 0 || endSec < dur)) {
      const span = Math.max(1, Math.round(endSec - startSec));
      const secLbl = window.__t ? window.__t('js.s', 'sn') : 'sn';
      summary.textContent = `${formatTrimClock(startSec)} – ${formatTrimClock(endSec)} · ${span} ${secLbl}`;
    } else {
      const allLbl = window.__t ? window.__t('js.full', 'Tamamı') : 'Tamamı';
      summary.textContent = `${allLbl} · ${formatTrimClock(dur)}`;
    }
  }
  if (resetBtn) {
    resetBtn.hidden = !hasTrim || (startSec <= 0 && endSec >= dur);
  }
  syncTrimChapterHighlight(hasTrim ? startSec : null, hasTrim ? endSec : null);
}

function initTrimTimelineEvents() {
  if (trimTimelineInitialized) return;
  const scrubber = document.getElementById('trimScrubber');
  const hStart = document.getElementById('trimHandleStart');
  const hEnd = document.getElementById('trimHandleEnd');
  const clipStartEl = document.getElementById('clipStart');
  const clipEndEl = document.getElementById('clipEnd');
  const resetBtn = document.getElementById('trimResetButton');
  if (!scrubber || !hStart || !hEnd || !clipStartEl || !clipEndEl) return;
  trimTimelineInitialized = true;

  const applyRange = (nextStart, nextEnd) => {
    const dur = trimTimelineDuration;
    if (!(dur > 0)) return;
    const s = Math.max(0, Math.min(dur - 1, Math.round(nextStart)));
    const e = Math.max(s + 1, Math.min(dur, Math.round(nextEnd)));
    if (s <= 0 && e >= dur) {
      clipStartEl.value = '';
      clipEndEl.value = '';
    } else {
      clipStartEl.value = String(s);
      clipEndEl.value = String(e);
    }
    renderTrimTimelineState();
  };

  const secFromClientX = (clientX) => {
    const rect = scrubber.getBoundingClientRect();
    if (!rect.width || !(trimTimelineDuration > 0)) return 0;
    const ratio = Math.max(0, Math.min(1, (clientX - rect.left) / rect.width));
    return Math.round(ratio * trimTimelineDuration);
  };

  let activeDrag = null;
  const startDrag = (which, pointerId, targetEl) => {
    activeDrag = which;
    targetEl.classList.add('is-dragging');
    try { targetEl.setPointerCapture(pointerId); } catch {}
  };
  const moveDrag = (clientX) => {
    if (!activeDrag || !(trimTimelineDuration > 0)) return;
    const dur = trimTimelineDuration;
    const curS = Math.max(0, Math.min(dur - 1, Number(clipStartEl.value || 0) || 0));
    const curE = Math.max(curS + 1, Math.min(dur, clipEndEl.value ? Number(clipEndEl.value) : dur));
    const sec = secFromClientX(clientX);
    if (activeDrag === 'start') {
      applyRange(Math.min(sec, curE - 1), curE);
    } else {
      applyRange(curS, Math.max(sec, curS + 1));
    }
  };
  const stopDrag = (e) => {
    if (!activeDrag) return;
    hStart.classList.remove('is-dragging');
    hEnd.classList.remove('is-dragging');
    try { e.currentTarget.releasePointerCapture(e.pointerId); } catch {}
    activeDrag = null;
  };

  for (const [which, handle] of [['start', hStart], ['end', hEnd]]) {
    handle.addEventListener('pointerdown', (e) => {
      if (e.button !== 0 && e.pointerType === 'mouse') return;
      e.preventDefault();
      e.stopPropagation();
      handle.focus();
      startDrag(which, e.pointerId, handle);
      moveDrag(e.clientX);
    });
    handle.addEventListener('pointermove', (e) => {
      if (activeDrag === which) moveDrag(e.clientX);
    });
    handle.addEventListener('pointerup', stopDrag);
    handle.addEventListener('pointercancel', stopDrag);
    handle.addEventListener('keydown', (e) => {
      const dur = trimTimelineDuration;
      if (!(dur > 0)) return;
      const step = e.shiftKey ? 5 : 1;
      const curS = Math.max(0, Math.min(dur - 1, Number(clipStartEl.value || 0) || 0));
      const curE = Math.max(curS + 1, Math.min(dur, clipEndEl.value ? Number(clipEndEl.value) : dur));
      if (e.key === 'ArrowLeft' || e.key === 'ArrowDown') {
        e.preventDefault();
        if (which === 'start') applyRange(curS - step, curE);
        else applyRange(curS, curE - step);
      } else if (e.key === 'ArrowRight' || e.key === 'ArrowUp') {
        e.preventDefault();
        if (which === 'start') applyRange(curS + step, curE);
        else applyRange(curS, curE + step);
      } else if (e.key === 'Home') {
        e.preventDefault();
        if (which === 'start') applyRange(0, curE);
      } else if (e.key === 'End') {
        e.preventDefault();
        if (which === 'end') applyRange(curS, dur);
      }
    });
  }

  scrubber.addEventListener('pointerdown', (e) => {
    if (e.target === hStart || e.target === hEnd || !(trimTimelineDuration > 0)) return;
    const dur = trimTimelineDuration;
    const sec = secFromClientX(e.clientX);
    const curS = Math.max(0, Math.min(dur - 1, Number(clipStartEl.value || 0) || 0));
    const curE = Math.max(curS + 1, Math.min(dur, clipEndEl.value ? Number(clipEndEl.value) : dur));
    if (Math.abs(sec - curS) <= Math.abs(sec - curE)) {
      applyRange(Math.min(sec, curE - 1), curE);
      hStart.focus();
    } else {
      applyRange(curS, Math.max(sec, curS + 1));
      hEnd.focus();
    }
  });

  clipStartEl.addEventListener('input', renderTrimTimelineState);
  clipEndEl.addEventListener('input', renderTrimTimelineState);
  resetBtn?.addEventListener('click', () => {
    clipStartEl.value = '';
    clipEndEl.value = '';
    renderTrimTimelineState();
  });
}

function configurePowerOptions(job, mode) {
  initTrimTimelineEvents();
  const chWrap = document.getElementById('chapterWrap');
  const chList = document.getElementById('chapterList');
  const clipStartEl = document.getElementById('clipStart');
  const clipEndEl = document.getElementById('clipEnd');
  const ticksWrap = document.getElementById('trimChapterTicks');
  const totalDur = (!job?.photo_post && Number(job?.duration) > 1) ? Math.ceil(Number(job.duration)) : 0;
  trimTimelineDuration = totalDur;
  if (clipStartEl) clipStartEl.value = job?.clip_start ?? '';
  if (clipEndEl) {
    clipEndEl.value = job?.clip_end ?? '';
    if (totalDur) clipEndEl.max = String(totalDur);
    else clipEndEl.removeAttribute('max');
  }
  if (ticksWrap) ticksWrap.replaceChildren();
  if (chWrap && chList) {
    const chapters = Array.isArray(job?.chapters) ? job.chapters : [];
    chList.replaceChildren();
    chWrap.hidden = !chapters.length;
    chapters.forEach((ch, idx) => {
      if (ticksWrap && totalDur > 0 && Number(ch.start_time) > 0) {
        const tick = document.createElement('span');
        tick.className = 'trim-chapter-tick';
        tick.style.left = `${Math.max(0, Math.min(100, (Number(ch.start_time) / totalDur) * 100))}%`;
        ticksWrap.append(tick);
      }
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'chapter-chip';
      btn.dataset.chapterIndex = String(idx);
      btn.dataset.start = String(ch.start_time ?? 0);
      btn.dataset.end = String(ch.end_time ?? 0);
      const s = Math.floor(Number(ch.start_time || 0));
      const e = Math.ceil(Number(ch.end_time || 0));
      const chFallback = (window.__t ? window.__t('js.chapter', 'Bölüm ') : 'Bölüm ') + (idx + 1);
      btn.textContent = `${ch.title || chFallback} (${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}–${Math.floor(e / 60)}:${String(e % 60).padStart(2, '0')})`;
      btn.addEventListener('click', () => {
        const alreadyActive = btn.getAttribute('aria-pressed') === 'true';
        if (alreadyActive) {
          if (clipStartEl) clipStartEl.value = '';
          if (clipEndEl) clipEndEl.value = '';
        } else {
          if (clipStartEl) clipStartEl.value = String(ch.start_time ?? 0);
          if (clipEndEl) clipEndEl.value = String(ch.end_time ?? 0);
        }
        renderTrimTimelineState();
      });
      chList.append(btn);
    });
  }
  renderTrimTimelineState();
  const subLangSel = document.getElementById('subtitleLangSelect');
  const subModeSel = document.getElementById('subtitleModeSelect');
  const subsControls = document.getElementById('subtitleControls');
  if (subLangSel && subModeSel) {
    const subs = Array.isArray(job?.subtitles) ? job.subtitles : [];
    subLangSel.replaceChildren();
    for (const s of subs) {
      if (!s?.lang) continue;
      const opt = document.createElement('option');
      opt.value = s.lang;
      opt.textContent = s.name ? `${s.name} (${s.lang})` : s.lang;
      subLangSel.append(opt);
    }
    const hasSubtitles=subLangSel.options.length>0&&!job?.photo_post;
    subModeSel.value=hasSubtitles?(job?.subtitle_mode||'none'):'none';
    if (job?.subtitle_lang && [...subLangSel.options].some(o => o.value === job.subtitle_lang)) {
      subLangSel.value = job.subtitle_lang;
    }
    if (subsControls) subsControls.hidden = !hasSubtitles;
  }
  const clipFmtSel = document.getElementById('clipFormatSelect');
  if (clipFmtSel) {
    clipFmtSel.value = (job?.clip_format === 'gif' || job?.clip_format === 'webp') ? job.clip_format : 'mp4';
  }
  const muteToggle = document.getElementById('muteAudioToggle');
  if (muteToggle) {
    muteToggle.disabled = false;
    muteToggle.checked = Boolean(job?.mute_audio);
  }
  const trackSel = document.getElementById('audioLangSelect');
  if (trackSel) {
    const tracks = Array.isArray(job?.audio_tracks) ? job.audio_tracks : [];
    trackSel.replaceChildren();
    if (tracks.length >= 2) {
      const autoOpt = document.createElement('option');
      autoOpt.value = '';
      autoOpt.textContent = window.__t ? window.__t('js.audio_lang_auto', 'Otomatik (Orijinal)') : 'Otomatik (Orijinal)';
      trackSel.append(autoOpt);
      const origSuffix = window.__t ? window.__t('js.audio_lang_original_tag', 'Orijinal') : 'Orijinal';
      for (const tr of tracks) {
        if (!tr?.lang) continue;
        const opt = document.createElement('option');
        opt.value = tr.lang;
        opt.textContent = tr.is_original ? `${tr.label || tr.lang} · ${origSuffix}` : (tr.label || tr.lang);
        trackSel.append(opt);
      }
      if (job?.audio_lang && [...trackSel.options].some(o => o.value === job.audio_lang)) {
        trackSel.value = job.audio_lang;
      } else {
        trackSel.value = '';
      }
    }
  }
  const trimOptions = document.getElementById('trimOptions');
  if (trimOptions) {
    trimOptions.hidden = Boolean(job?.photo_post || !(Number(job?.duration)>1));
    if (trimOptions.hidden) trimOptions.open = false;
  }
  if (typeof updateTrimSummary==='function') updateTrimSummary();
  syncPowerOptionVisibility(mode, job);
}
function readPowerDownloadOptions(mode, platform) {
  const out = {};
  const csRaw = (document.getElementById('clipStart')?.value || '').trim();
  const ceRaw = (document.getElementById('clipEnd')?.value || '').trim();
  if (csRaw !== '' || ceRaw !== '') {
    out.clip_start = csRaw === '' ? '' : Number(csRaw);
    out.clip_end = ceRaw === '' ? '' : Number(ceRaw);
  }
  const subMode = document.getElementById('subtitleModeSelect')?.value || 'none';
  out.subtitle_mode = subMode;
  if (subMode !== 'none') {
    const subLang = document.getElementById('subtitleLangSelect')?.value || '';
    if (subLang) out.subtitle_lang = subLang;
  }
  if (platform === 'YouTube') {
    out.sponsorblock = Boolean(document.getElementById('sponsorblockToggle')?.checked);
  }
  if (mode === 'audio') {
    out.audio_format = document.getElementById('audioFormatSelect')?.value || 'mp3';
    out.loudnorm = Boolean(document.getElementById('loudnormToggle')?.checked);
    out.embed_cover = Boolean(document.getElementById('embedCoverToggle')?.checked);
    const audLang = document.getElementById('audioLangSelect')?.value || '';
    if (audLang) out.audio_lang = audLang;
  } else {
    const clipFmt = document.getElementById('clipFormatSelect')?.value || 'mp4';
    if (clipFmt === 'gif' || clipFmt === 'webp') {
      out.clip_format = clipFmt;
      out.mute_audio = true;
    } else {
      out.clip_format = 'mp4';
      const muted = Boolean(document.getElementById('muteAudioToggle')?.checked);
      if (muted) out.mute_audio = true;
      const audLang = document.getElementById('audioLangSelect')?.value || '';
      if (!muted && audLang) out.audio_lang = audLang;
    }
  }
  return out;
}
function showMainDownloadOptions(job) {
  const container = $('mainDownloadOptions');
  container.replaceChildren(createDownloadOptions(jobId, job));
}
function preferenceChoice(name) {
  return document.querySelector('input[name="favorite-' + name + '"]:checked')?.value || '';
}

let syncPreferenceVisibilityFn = () => {};
function applyPreferencesToDom(prefs) {
  for (const name of ['mode', 'video', 'audio']) {
    const choices = [...document.querySelectorAll('input[name="favorite-' + name + '"]')];
    if (!choices.length) continue;
    const value = String(prefs[name] ?? (name === 'mode' ? 'video' : ''));
    (choices.find(input => input.value === value) || choices[0]).checked = true;
  }
  syncPreferenceVisibilityFn();
  if (typeof readyForSelection !== 'undefined' && readyForSelection && typeof inspectedJob !== 'undefined' && inspectedJob) {
    renderQualities(inspectedJob.qualities || []);
  }
  if (typeof batchEntries !== 'undefined') {
    for (const entry of batchEntries) if (entry.job.status === 'ready') renderBatchEntry(entry, true);
  }
}

window.AkisPreferences = {
  read: downloadPreferences,
  readStored: readStoredDownloadPreferences,
  hydrate(prefs) {
    if (!prefs || typeof prefs !== 'object') return;
    const normalized = {
      mode: prefs.mode === 'audio' ? 'audio' : 'video',
      video: String(prefs.video || ''),
      audio: String(prefs.audio || ''),
    };
    writeLocalDownloadPreferences(normalized);
    applyPreferencesToDom(normalized);
  },
};

applyPreferencesToDom(downloadPreferences());

if (document.getElementById('downloadPreferences')) {
  const videoGroup = document.getElementById('videoPrefGroup');
  const audioGroup = document.getElementById('audioPrefGroup');
  const secondaryToggle = document.getElementById('secondaryPrefToggle');
  let showSecondary = false;
  syncPreferenceVisibilityFn = function syncPreferenceVisibility() {
    if (!videoGroup || !audioGroup || !secondaryToggle) return;
    const mode = preferenceChoice('mode') || 'video';
    const isVideo = mode !== 'audio';
    videoGroup.hidden = !isVideo && !showSecondary;
    audioGroup.hidden = isVideo && !showSecondary;
    const secondaryVal = isVideo ? preferenceChoice('audio') : preferenceChoice('video');
    const secondaryLabel = isVideo
      ? (secondaryVal ? secondaryVal + ' kbps' : (window.__t ? window.__t('js.no_preference', 'Tercihim yok'):'Tercihim yok'))
      : (secondaryVal === 'best' ? (window.__t ? window.__t('js.source_quality', 'Kaynak kalitesi'):'Kaynak kalitesi') : secondaryVal ? secondaryVal + 'p' : (window.__t ? window.__t('js.no_preference', 'Tercihim yok'):'Tercihim yok'));
    secondaryToggle.hidden = false;
    secondaryToggle.textContent = showSecondary
      ? (isVideo ? (window.__t ? window.__t('js.hide_audio_quality_preference', 'Ses kalitesi ayarını gizle'):'Ses kalitesi ayarını gizle') : (window.__t ? window.__t('js.hide_video_quality_preference', 'Video kalitesi ayarını gizle'):'Video kalitesi ayarını gizle'))
      : (isVideo ? (window.__t ? window.__t('js.audio_quality_preference', 'Ses kalitesi tercihi · '):'Ses kalitesi tercihi · ') + secondaryLabel : (window.__t ? window.__t('js.video_quality_preference', 'Video kalitesi tercihi · '):'Video kalitesi tercihi · ') + secondaryLabel);
    secondaryToggle.setAttribute('aria-expanded', String(showSecondary));
  };
  secondaryToggle?.addEventListener('click', () => {
    showSecondary = !showSecondary;
    syncPreferenceVisibilityFn();
  });
  syncPreferenceVisibilityFn();
  document.getElementById('downloadPreferences').addEventListener('change', event => {
    if (event.target?.name === 'favorite-mode') showSecondary = false;
    syncPreferenceVisibilityFn();
    const next = {
      mode: preferenceChoice('mode') || 'video',
      video: preferenceChoice('video'),
      audio: preferenceChoice('audio'),
    };
    const localSaved = writeLocalDownloadPreferences(next);
    const notice = document.getElementById('favoriteNotice');
    if (typeof readyForSelection !== 'undefined' && readyForSelection && typeof inspectedJob !== 'undefined' && inspectedJob) {
      renderQualities(inspectedJob.qualities || []);
    }
    if (typeof batchEntries !== 'undefined') {
      for (const entry of batchEntries) if (entry.job.status === 'ready') renderBatchEntry(entry, true);
    }
    if (document.body.classList.contains('authenticated') && window.AkisCommon?.savePreferences) {
      if (notice) { notice.textContent = 'Kaydediliyor…'; notice.dataset.state = ''; }
      window.AkisCommon.savePreferences(next)
        .then(() => {
          if (notice) { notice.textContent = (window.__t ? window.__t('js.preferences_saved_to_your_account', 'Tercihlerin hesabına kaydedildi.'):'Tercihlerin hesabına kaydedildi.'); notice.dataset.state = 'saved'; }
        })
        .catch(error => {
          if (notice) { notice.textContent = error?.message || (window.__t ? window.__t('js.could_not_save_preferences_to_your', 'Tercihlerin hesabına kaydedilemedi.'):'Tercihlerin hesabına kaydedilemedi.'); notice.dataset.state = 'error'; }
        });
      return;
    }
    if (notice) {
      notice.textContent = localSaved ? (window.__t ? window.__t('js.preferences_saved_in_this_browser', 'Tercihlerin bu tarayıcıda kaydedildi.'):'Tercihlerin bu tarayıcıda kaydedildi.') : (window.__t ? window.__t('js.browser_did_not_allow_saving_preferences', 'Tarayıcı tercihleri kaydetmeye izin vermedi.'):'Tarayıcı tercihleri kaydetmeye izin vermedi.');
      notice.dataset.state = localSaved ? 'saved' : 'error';
    }
  });
}
