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
    const hidden = !hasTracks || muted;
    trackBar.hidden = hidden;
    trackSel.disabled = hidden;
    if (hidden) closeAudioLangPicker();
    syncAudioLangPickerState();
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
    closeAudioLangPicker();
    const tracks = Array.isArray(job?.audio_tracks) ? job.audio_tracks : [];
    setAudioLangTracks(tracks, job?.audio_lang || '');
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

/* Bespoke monochrome liquid-glass Audio Language selector (desktop body-portal popover + mobile native modal sheet). */
const audioLangPicker = (() => {
  const MOBILE_MQ = window.matchMedia ? window.matchMedia('(max-width: 620px)') : { matches: false, addEventListener: null };
  const SEARCH_THRESHOLD = 6;
  const VIEWPORT_MARGIN = 12;
  const POPOVER_GAP = 8;
  const MAX_POPOVER_HEIGHT = 404;

  const displayNamesCache = new Map();
  let rawTracks = [];
  let enrichedTracks = [];
  let isOpen = false;
  let openMode = null; // 'desktop' | 'mobile' | null
  let searchQuery = '';
  let activeIndex = 0;
  let visibleOptions = [];
  let domBound = false;
  let typeAheadBuffer = '';
  let typeAheadTimer = 0;
  let lastPointerPos = null;

  // Lazy-mounted portal & modal sheet elements
  let popover = null;
  let sheet = null;
  let sheetTitleEl = null;
  let sheetCountEl = null;
  let sheetCloseBtn = null;
  let sheetBodyEl = null;
  let panelInner = null;
  let searchWrap = null;
  let searchInput = null;
  let searchClearBtn = null;
  let listboxEl = null;

  function t(key, fallback, params) {
    if (typeof window.__t === 'function') {
      return window.__t(key, fallback, params);
    }
    let out = String(fallback ?? key);
    if (params && typeof params === 'object') {
      out = out.replace(/\{([a-zA-Z0-9_]+)\}/g, (m, k) => (
        Object.prototype.hasOwnProperty.call(params, k) && params[k] !== undefined && params[k] !== null
          ? String(params[k])
          : m
      ));
    }
    return out;
  }

  function getUiLang() {
    return (window.LinktenI18n?.getLang?.() || document.documentElement.lang || 'tr')
      .toLowerCase()
      .split(/[-_]/)[0] || 'tr';
  }

  function getUiBcp47() {
    return window.LinktenI18n?.getLocale?.() || getUiLang();
  }

  function getDisplayNames(locale) {
    const key = String(locale || 'en').toLowerCase();
    if (displayNamesCache.has(key)) return displayNamesCache.get(key);
    let dn = null;
    try {
      if (typeof Intl !== 'undefined' && typeof Intl.DisplayNames === 'function') {
        dn = new Intl.DisplayNames([locale], { type: 'language' });
      }
    } catch {
      dn = null;
    }
    displayNamesCache.set(key, dn);
    return dn;
  }

  function capitalizeFirst(str, locale) {
    const text = String(str || '').trim();
    if (!text) return '';
    try {
      return text.charAt(0).toLocaleUpperCase(locale) + text.slice(1);
    } catch {
      return text.charAt(0).toUpperCase() + text.slice(1);
    }
  }

  function resolveLocalizedName(rawLang, locale) {
    const dn = getDisplayNames(locale);
    if (!dn || !rawLang) return '';
    const clean = String(rawLang).trim().replace(/_/g, '-');
    if (!clean) return '';
    const parts = clean.split('-');
    const candidates = parts.length > 1 && parts[0] ? [clean, parts[0]] : [clean];
    for (const tag of candidates) {
      try {
        const name = dn.of(tag);
        if (
          name &&
          name.trim() &&
          name.trim().toLowerCase() !== tag.toLowerCase() &&
          name.trim().toLowerCase() !== clean.toLowerCase()
        ) {
          return capitalizeFirst(name, locale);
        }
      } catch {}
    }
    return '';
  }

  function foldSearch(text) {
    return String(text || '')
      .replace(/İ/g, 'i')
      .replace(/I/g, 'i')
      .replace(/ı/g, 'i')
      .normalize('NFD')
      .replace(/[\u0300-\u036f]/g, '')
      .toLowerCase()
      .trim();
  }

  function formatTrackCount(count) {
    return t('js.audio_lang_count', '{count} dil', { count });
  }

  function createSvg(viewBox, width, height, className, paths) {
    const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    svg.setAttribute('viewBox', viewBox);
    svg.setAttribute('width', String(width));
    svg.setAttribute('height', String(height));
    svg.setAttribute('aria-hidden', 'true');
    if (className) svg.setAttribute('class', className);
    for (const def of paths) {
      const node = document.createElementNS('http://www.w3.org/2000/svg', def.tag || 'path');
      for (const [k, v] of Object.entries(def)) {
        if (k !== 'tag') node.setAttribute(k, String(v));
      }
      svg.append(node);
    }
    return svg;
  }

  function buildEnrichedTracks() {
    const uiLang = getUiLang();
    const uiLocale = getUiBcp47();
    const origTag = t('js.audio_lang_original_tag', 'Orijinal');
    enrichedTracks = rawTracks.map((tr) => {
      const lang = String(tr.lang || '').trim();
      const nativeLabel = String(tr.label || lang).trim();
      const code = lang.toUpperCase();
      const uiName = resolveLocalizedName(lang, uiLocale) || resolveLocalizedName(lang, uiLang);
      const enName = uiLang === 'en' ? uiName : resolveLocalizedName(lang, 'en');
      const subtitle = uiName && uiName.trim().toLowerCase() !== nativeLabel.trim().toLowerCase()
        ? uiName
        : '';
      const haystack = foldSearch([
        nativeLabel,
        uiName,
        enName,
        lang,
        lang.replace(/[-_]/g, ' '),
        tr.is_original ? `${origTag} original orijinal` : '',
      ].join(' '));
      return {
        lang,
        code,
        nativeLabel,
        subtitle,
        isOriginal: Boolean(tr.is_original),
        isDefault: Boolean(tr.is_default),
        haystack,
      };
    });
  }

  function syncHiddenSelect(preserveValue = true) {
    const sel = document.getElementById('audioLangSelect');
    if (!sel) return;
    const prevValue = preserveValue ? sel.value : '';
    sel.replaceChildren();
    if (rawTracks.length >= 2) {
      const autoOpt = document.createElement('option');
      autoOpt.value = '';
      autoOpt.textContent = t('js.audio_lang_auto', 'Otomatik (Orijinal)');
      sel.append(autoOpt);
      const origSuffix = t('js.audio_lang_original_tag', 'Orijinal');
      for (const tr of rawTracks) {
        const opt = document.createElement('option');
        opt.value = tr.lang;
        opt.textContent = tr.is_original ? `${tr.label || tr.lang} · ${origSuffix}` : (tr.label || tr.lang);
        sel.append(opt);
      }
      if (prevValue && [...sel.options].some((o) => o.value === prevValue)) {
        sel.value = prevValue;
      } else {
        sel.value = '';
      }
    }
  }

  function syncTriggerUi() {
    const sel = document.getElementById('audioLangSelect');
    const trigger = document.getElementById('audioLangTrigger');
    const labelEl = document.getElementById('audioLangTriggerLabel');
    const origEl = document.getElementById('audioLangTriggerOrig');
    const codeEl = document.getElementById('audioLangTriggerCode');
    const countEl = document.getElementById('audioTrackCount');
    if (!sel || !trigger || !labelEl) return;

    const count = rawTracks.length;
    if (countEl) {
      countEl.textContent = count >= 2 ? formatTrackCount(count) : '';
      countEl.hidden = count < 2;
    }

    const val = sel.value || '';
    const match = val ? enrichedTracks.find((item) => item.lang === val) : null;
    if (match) {
      labelEl.textContent = match.nativeLabel;
      if (origEl) {
        origEl.textContent = match.isOriginal ? t('js.audio_lang_original_tag', 'Orijinal') : '';
        origEl.hidden = !match.isOriginal;
      }
      if (codeEl) {
        codeEl.textContent = match.code;
        codeEl.hidden = false;
      }
      trigger.classList.add('is-custom');
    } else {
      labelEl.textContent = t('js.audio_lang_auto', 'Otomatik (Orijinal)');
      if (origEl) {
        origEl.textContent = '';
        origEl.hidden = true;
      }
      if (codeEl) {
        codeEl.textContent = '';
        codeEl.hidden = true;
      }
      trigger.classList.remove('is-custom');
    }

    syncState();
  }

  function syncState() {
    const sel = document.getElementById('audioLangSelect');
    const bar = document.getElementById('audioTrackBar');
    const trigger = document.getElementById('audioLangTrigger');
    const fieldset = document.getElementById('qualitySettings');
    if (!trigger) return;
    const isDisabled = Boolean(sel?.disabled || bar?.hidden || fieldset?.disabled || rawTracks.length < 2);
    trigger.disabled = isDisabled;
    if (isDisabled && isOpen) close(false);
  }

  function syncPortalLabels() {
    if (searchInput) {
      const ph = t('js.audio_lang_search', 'Dil ara…');
      searchInput.placeholder = ph;
      searchInput.setAttribute('aria-label', ph);
    }
    if (searchClearBtn) {
      searchClearBtn.setAttribute('aria-label', t('index.close', 'Kapat'));
    }
    if (sheetTitleEl) {
      sheetTitleEl.textContent = t('index.audio_language', 'Ses dili');
    }
    if (sheetCountEl) {
      const count = rawTracks.length;
      sheetCountEl.textContent = count >= 2 ? formatTrackCount(count) : '';
      sheetCountEl.hidden = count < 2;
    }
    if (sheetCloseBtn) {
      sheetCloseBtn.setAttribute('aria-label', t('index.close', 'Kapat'));
    }
    if (sheet) {
      sheet.setAttribute('aria-label', t('index.audio_language', 'Ses dili'));
    }
    if (popover) {
      popover.setAttribute('aria-label', t('index.audio_language', 'Ses dili'));
    }
  }

  function ensurePortalDom() {
    if (panelInner) return;

    panelInner = document.createElement('div');
    panelInner.className = 'audio-lang-panel-inner';

    searchWrap = document.createElement('div');
    searchWrap.className = 'audio-lang-search-wrap';
    const searchField = document.createElement('div');
    searchField.className = 'audio-lang-search-field';

    const searchIcon = createSvg('0 0 24 24', 15, 15, 'audio-lang-search-icon', [
      { tag: 'circle', cx: '11', cy: '11', r: '7' },
      { d: 'm20 20-3.6-3.6' },
    ]);

    searchInput = document.createElement('input');
    searchInput.id = 'audioLangSearchInput';
    searchInput.type = 'search';
    searchInput.autocomplete = 'off';
    searchInput.spellcheck = false;
    searchInput.setAttribute('role', 'combobox');
    searchInput.setAttribute('aria-expanded', 'true');
    searchInput.setAttribute('aria-autocomplete', 'list');
    searchInput.setAttribute('aria-controls', 'audioLangListbox');

    searchClearBtn = document.createElement('button');
    searchClearBtn.type = 'button';
    searchClearBtn.className = 'audio-lang-search-clear';
    searchClearBtn.hidden = true;
    searchClearBtn.append(createSvg('0 0 24 24', 13, 13, '', [
      { d: 'm6 6 12 12M18 6 6 18' },
    ]));

    searchField.append(searchIcon, searchInput, searchClearBtn);
    searchWrap.append(searchField);

    listboxEl = document.createElement('div');
    listboxEl.id = 'audioLangListbox';
    listboxEl.className = 'audio-lang-list';
    listboxEl.setAttribute('role', 'listbox');
    listboxEl.setAttribute('aria-labelledby', 'audioTrackLabel');
    listboxEl.tabIndex = -1;

    panelInner.append(searchWrap, listboxEl);

    // Desktop portal popover on document.body (escapes #result overflow/isolation/backdrop-filter & #qualitySettings transform)
    popover = document.createElement('div');
    popover.id = 'audioLangPopover';
    popover.className = 'audio-lang-popover';
    popover.setAttribute('role', 'region');
    popover.hidden = true;
    document.body.append(popover);

    // Mobile native modal bottom sheet (<dialog>)
    sheet = document.createElement('dialog');
    sheet.id = 'audioLangSheet';
    sheet.className = 'audio-lang-sheet';

    const grab = document.createElement('div');
    grab.className = 'audio-lang-sheet-grab';
    grab.setAttribute('aria-hidden', 'true');

    const head = document.createElement('div');
    head.className = 'audio-lang-sheet-head';

    const titleWrap = document.createElement('div');
    titleWrap.className = 'audio-lang-sheet-title-wrap';
    titleWrap.append(createSvg('0 0 24 24', 16, 16, 'audio-lang-sheet-icon', [
      { tag: 'circle', cx: '12', cy: '12', r: '9' },
      { d: 'M3.6 9h16.8M3.6 15h16.8M12 3a13.5 13.5 0 0 0 0 18M12 3a13.5 13.5 0 0 1 0 18' },
    ]));

    sheetTitleEl = document.createElement('h2');
    sheetTitleEl.className = 'audio-lang-sheet-title';

    sheetCountEl = document.createElement('span');
    sheetCountEl.className = 'audio-track-count audio-lang-sheet-count';
    sheetCountEl.hidden = true;

    titleWrap.append(sheetTitleEl, sheetCountEl);

    sheetCloseBtn = document.createElement('button');
    sheetCloseBtn.type = 'button';
    sheetCloseBtn.className = 'audio-lang-sheet-close';
    sheetCloseBtn.append(createSvg('0 0 24 24', 18, 18, '', [
      { d: 'm6 6 12 12M18 6 6 18' },
    ]));

    head.append(titleWrap, sheetCloseBtn);

    sheetBodyEl = document.createElement('div');
    sheetBodyEl.className = 'audio-lang-sheet-body';

    sheet.append(grab, head, sheetBodyEl);
    document.body.append(sheet);

    searchInput.addEventListener('input', () => {
      searchQuery = searchInput.value || '';
      searchClearBtn.hidden = searchQuery.length === 0;
      renderOptions({ resetActiveToSelected: false, scrollActive: false });
      if (openMode === 'desktop') positionDesktopPopover();
    });

    searchClearBtn.addEventListener('click', (e) => {
      e.preventDefault();
      e.stopPropagation();
      searchQuery = '';
      searchInput.value = '';
      searchClearBtn.hidden = true;
      renderOptions({ resetActiveToSelected: true, scrollActive: true });
      searchInput.focus();
      if (openMode === 'desktop') positionDesktopPopover();
    });

    sheetCloseBtn.addEventListener('click', () => close(true));
    sheet.addEventListener('cancel', (e) => {
      e.preventDefault();
      close(true);
    });
    sheet.addEventListener('click', (e) => {
      if (e.target === sheet) close(true);
    });

    panelInner.addEventListener('keydown', handleKeydown);
    sheet.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') {
        e.preventDefault();
        e.stopPropagation();
        close(true);
      }
    });

    syncPortalLabels();
  }

  function setActiveIndex(nextIndex, { scroll = true, focusOption = false } = {}) {
    if (!visibleOptions.length) {
      activeIndex = -1;
      searchInput?.removeAttribute('aria-activedescendant');
      return;
    }
    const total = visibleOptions.length;
    activeIndex = ((nextIndex % total) + total) % total;
    visibleOptions.forEach((btn, idx) => {
      btn.classList.toggle('is-focused', idx === activeIndex);
    });
    const activeBtn = visibleOptions[activeIndex];
    if (activeBtn) {
      if (searchInput && !searchWrap?.hidden) {
        searchInput.setAttribute('aria-activedescendant', activeBtn.id);
      }
      if (scroll) {
        try { activeBtn.scrollIntoView({ block: 'nearest' }); } catch {}
      }
      if (focusOption) {
        activeBtn.focus({ preventScroll: true });
      }
    }
  }

  function selectValue(nextValue) {
    const sel = document.getElementById('audioLangSelect');
    if (sel) {
      const normalized = String(nextValue || '');
      const changed = sel.value !== normalized;
      sel.value = normalized;
      if (changed) {
        sel.dispatchEvent(new Event('change', { bubbles: true }));
      }
    }
    syncTriggerUi();
    close(true);
  }

  function createOptionButton({ value, id, selected, isAuto, nativeLabel, subtitle, isOriginal, code }) {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.id = id;
    btn.className = isAuto ? 'audio-lang-option is-auto' : 'audio-lang-option';
    btn.setAttribute('role', 'option');
    btn.setAttribute('aria-selected', String(selected));
    btn.dataset.value = value;
    btn.classList.toggle('is-selected', selected);

    const main = document.createElement('span');
    main.className = 'audio-lang-opt-main';

    const primary = document.createElement('span');
    primary.className = 'audio-lang-opt-primary';

    if (isAuto) {
      primary.append(createSvg('0 0 24 24', 14, 14, 'audio-lang-auto-icon', [
        { d: 'M12 3.2 14.1 9.9 20.8 12l-6.7 2.1L12 20.8l-2.1-6.7L3.2 12l6.7-2.1Z' },
      ]));
    }

    const nameEl = document.createElement('span');
    nameEl.className = 'audio-lang-opt-name';
    nameEl.textContent = nativeLabel;
    primary.append(nameEl);

    if (isOriginal) {
      const origPill = document.createElement('span');
      origPill.className = 'audio-lang-opt-orig';
      origPill.textContent = t('js.audio_lang_original_tag', 'Orijinal');
      primary.append(origPill);
    }

    main.append(primary);

    if (subtitle) {
      const subEl = document.createElement('span');
      subEl.className = 'audio-lang-opt-sub';
      subEl.textContent = subtitle;
      main.append(subEl);
    }

    const meta = document.createElement('span');
    meta.className = 'audio-lang-opt-meta';

    if (code) {
      const codeEl = document.createElement('span');
      codeEl.className = 'audio-lang-opt-code';
      codeEl.textContent = code;
      meta.append(codeEl);
    }

    meta.append(createSvg('0 0 24 24', 15, 15, 'audio-lang-opt-check', [
      { d: 'm5 13 4 4L19 7' },
    ]));

    btn.append(main, meta);

    btn.addEventListener('pointermove', (e) => {
      if (e.pointerType !== 'mouse') return;
      if (lastPointerPos && lastPointerPos.x === e.clientX && lastPointerPos.y === e.clientY) return;
      lastPointerPos = { x: e.clientX, y: e.clientY };
      const idx = visibleOptions.indexOf(btn);
      if (idx !== -1 && idx !== activeIndex) {
        setActiveIndex(idx, { scroll: false, focusOption: false });
      }
    });

    btn.addEventListener('click', (e) => {
      e.preventDefault();
      e.stopPropagation();
      selectValue(value);
    });

    return btn;
  }

  function renderOptions({ resetActiveToSelected = true, scrollActive = false, highlightLast = false } = {}) {
    if (!listboxEl) return;
    const sel = document.getElementById('audioLangSelect');
    const currentValue = sel?.value || '';
    const tokens = foldSearch(searchQuery).split(/\s+/).filter(Boolean);
    const autoLabel = t('js.audio_lang_auto', 'Otomatik (Orijinal)');
    const origTrack = enrichedTracks.find((item) => item.isOriginal);
    const autoHaystack = foldSearch([
      autoLabel,
      'auto automatic otomatik original orijinal default',
      origTrack ? origTrack.haystack : '',
    ].join(' '));

    const showAuto = !tokens.length || tokens.every((tok) => autoHaystack.includes(tok));
    const matchedTracks = tokens.length
      ? enrichedTracks.filter((item) => tokens.every((tok) => item.haystack.includes(tok)))
      : enrichedTracks;

    const showSearch = enrichedTracks.length >= SEARCH_THRESHOLD;
    if (searchWrap) searchWrap.hidden = !showSearch;

    const frag = document.createDocumentFragment();
    visibleOptions = [];
    let optSeq = 0;

    if (showAuto) {
      const autoBtn = createOptionButton({
        value: '',
        id: `audioLangOpt-${optSeq++}`,
        selected: currentValue === '',
        isAuto: true,
        nativeLabel: autoLabel,
        subtitle: '',
        isOriginal: false,
        code: '',
      });
      visibleOptions.push(autoBtn);
      frag.append(autoBtn);
    }

    if (showAuto && matchedTracks.length > 0) {
      const sep = document.createElement('div');
      sep.className = 'audio-lang-sep';
      sep.setAttribute('role', 'separator');
      sep.setAttribute('aria-hidden', 'true');
      frag.append(sep);
    }

    for (const tr of matchedTracks) {
      const btn = createOptionButton({
        value: tr.lang,
        id: `audioLangOpt-${optSeq++}`,
        selected: currentValue === tr.lang,
        isAuto: false,
        nativeLabel: tr.nativeLabel,
        subtitle: tr.subtitle,
        isOriginal: tr.isOriginal,
        code: tr.code,
      });
      visibleOptions.push(btn);
      frag.append(btn);
    }

    if (!visibleOptions.length) {
      const empty = document.createElement('div');
      empty.className = 'audio-lang-empty';
      empty.setAttribute('role', 'status');
      empty.textContent = t('js.audio_lang_no_match', 'Eşleşen ses dili bulunamadı.');
      frag.append(empty);
    }

    listboxEl.replaceChildren(frag);

    if (!visibleOptions.length) {
      activeIndex = -1;
      searchInput?.removeAttribute('aria-activedescendant');
      return;
    }

    let nextIdx = 0;
    if (highlightLast) {
      nextIdx = visibleOptions.length - 1;
    } else if (resetActiveToSelected) {
      const selIdx = visibleOptions.findIndex((btn) => btn.dataset.value === currentValue);
      nextIdx = selIdx >= 0 ? selIdx : 0;
    }
    setActiveIndex(nextIdx, { scroll: scrollActive, focusOption: false });
  }

  function positionDesktopPopover() {
    if (!popover || openMode !== 'desktop') return;
    const trigger = document.getElementById('audioLangTrigger');
    if (!trigger) return;
    const rect = trigger.getBoundingClientRect();
    const vw = window.innerWidth;
    const vh = window.innerHeight;

    if (rect.width === 0 || rect.height === 0 || rect.bottom < 0 || rect.top > vh) {
      close(false);
      return;
    }

    const popW = popover.offsetWidth || Math.min(340, Math.max(290, vw - VIEWPORT_MARGIN * 2));
    let left = rect.right - popW;
    if (left < VIEWPORT_MARGIN) left = rect.left;
    left = Math.max(VIEWPORT_MARGIN, Math.min(left, vw - popW - VIEWPORT_MARGIN));

    const spaceBelow = vh - rect.bottom - POPOVER_GAP - VIEWPORT_MARGIN;
    const spaceAbove = rect.top - POPOVER_GAP - VIEWPORT_MARGIN;
    const totalCount = rawTracks.length + 1;
    const desired = Math.min(MAX_POPOVER_HEIGHT, (searchWrap && !searchWrap.hidden ? 58 : 12) + Math.max(1, totalCount) * 48 + 16);
    const flipUp = spaceBelow < Math.min(desired, 300) && spaceAbove > spaceBelow;
    const available = flipUp ? spaceAbove : spaceBelow;
    const maxHeight = Math.max(160, Math.min(MAX_POPOVER_HEIGHT, Math.floor(available)));

    popover.classList.toggle('is-upward', flipUp);
    popover.style.setProperty('--audio-lang-max-h', `${maxHeight}px`);
    popover.style.maxHeight = `${maxHeight}px`;
    popover.style.left = `${Math.round(left)}px`;
    if (flipUp) {
      popover.style.top = '';
      popover.style.bottom = `${Math.round(vh - rect.top + POPOVER_GAP)}px`;
    } else {
      popover.style.bottom = '';
      popover.style.top = `${Math.round(rect.bottom + POPOVER_GAP)}px`;
    }
  }

  function onOutsidePointerDown(e) {
    if (!isOpen || openMode !== 'desktop') return;
    const trigger = document.getElementById('audioLangTrigger');
    const labelEl = document.getElementById('audioTrackLabel');
    const target = e.target;
    if (
      (popover && popover.contains(target)) ||
      (trigger && trigger.contains(target)) ||
      (labelEl && labelEl.contains(target))
    ) {
      return;
    }
    close(false);
  }

  function onViewportScroll(e) {
    if (!isOpen || openMode !== 'desktop') return;
    if (e.target && popover && popover.contains(e.target)) return;
    positionDesktopPopover();
  }

  function onViewportResize() {
    if (!isOpen || openMode !== 'desktop') return;
    positionDesktopPopover();
  }

  function onDocumentKeydown(e) {
    if (!isOpen) return;
    if (e.key === 'Escape') {
      e.preventDefault();
      e.stopPropagation();
      close(true);
    }
  }

  function attachDesktopListeners() {
    document.addEventListener('pointerdown', onOutsidePointerDown, true);
    document.addEventListener('keydown', onDocumentKeydown, true);
    window.addEventListener('scroll', onViewportScroll, { passive: true, capture: true });
    window.addEventListener('resize', onViewportResize, { passive: true });
  }

  function detachDesktopListeners() {
    document.removeEventListener('pointerdown', onOutsidePointerDown, true);
    document.removeEventListener('keydown', onDocumentKeydown, true);
    window.removeEventListener('scroll', onViewportScroll, true);
    window.removeEventListener('resize', onViewportResize);
  }

  function handleKeydown(e) {
    if (!isOpen) return;
    const searchActive = document.activeElement === searchInput;
    const focusOpt = !searchActive;

    if (e.key === 'ArrowDown') {
      e.preventDefault();
      setActiveIndex(activeIndex + 1, { scroll: true, focusOption: focusOpt });
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      setActiveIndex(activeIndex - 1, { scroll: true, focusOption: focusOpt });
    } else if (e.key === 'Home') {
      if (visibleOptions.length) {
        e.preventDefault();
        setActiveIndex(0, { scroll: true, focusOption: focusOpt });
      }
    } else if (e.key === 'End') {
      if (visibleOptions.length) {
        e.preventDefault();
        setActiveIndex(visibleOptions.length - 1, { scroll: true, focusOption: focusOpt });
      }
    } else if (e.key === 'Enter') {
      if (e.target === searchClearBtn || e.target === sheetCloseBtn) return;
      if (activeIndex >= 0 && visibleOptions[activeIndex]) {
        e.preventDefault();
        selectValue(visibleOptions[activeIndex].dataset.value || '');
      }
    } else if (e.key === 'Escape') {
      e.preventDefault();
      e.stopPropagation();
      close(true);
    } else if (e.key === 'Tab' && openMode === 'desktop') {
      close(true);
    } else if (
      !searchActive &&
      searchWrap?.hidden &&
      e.key.length === 1 &&
      !e.ctrlKey &&
      !e.metaKey &&
      !e.altKey
    ) {
      typeAheadBuffer += foldSearch(e.key);
      clearTimeout(typeAheadTimer);
      typeAheadTimer = setTimeout(() => { typeAheadBuffer = ''; }, 650);
      const hit = visibleOptions.findIndex((btn) => {
        const val = btn.dataset.value || '';
        const text = foldSearch(btn.textContent || '');
        return text.includes(typeAheadBuffer) || foldSearch(val).startsWith(typeAheadBuffer);
      });
      if (hit >= 0) {
        setActiveIndex(hit, { scroll: true, focusOption: true });
      }
    }
  }

  function open({ highlightLast = false, viaKeyboard = false } = {}) {
    const sel = document.getElementById('audioLangSelect');
    const bar = document.getElementById('audioTrackBar');
    const trigger = document.getElementById('audioLangTrigger');
    const fieldset = document.getElementById('qualitySettings');
    if (!sel || !bar || !trigger) return;
    if (bar.hidden || sel.disabled || trigger.disabled || fieldset?.disabled || rawTracks.length < 2) return;

    ensurePortalDom();
    buildEnrichedTracks();
    syncPortalLabels();

    searchQuery = '';
    if (searchInput) searchInput.value = '';
    if (searchClearBtn) searchClearBtn.hidden = true;
    lastPointerPos = null;

    renderOptions({ resetActiveToSelected: !highlightLast, scrollActive: false, highlightLast });

    const useMobileSheet = Boolean(
      MOBILE_MQ.matches &&
      typeof HTMLDialogElement !== 'undefined' &&
      typeof sheet.showModal === 'function'
    );

    isOpen = true;
    openMode = useMobileSheet ? 'mobile' : 'desktop';
    trigger.setAttribute('aria-expanded', 'true');
    bar.classList.add('is-open');

    if (useMobileSheet) {
      popover.hidden = true;
      popover.classList.remove('is-open');
      sheetBodyEl.append(panelInner);
      if (!sheet.open) sheet.showModal();
      requestAnimationFrame(() => {
        const activeBtn = visibleOptions[activeIndex];
        if (activeBtn) {
          try { activeBtn.scrollIntoView({ block: 'nearest' }); } catch {}
        }
        if (viaKeyboard && activeBtn) {
          activeBtn.focus({ preventScroll: true });
        } else {
          listboxEl?.focus({ preventScroll: true });
        }
      });
    } else {
      if (sheet.open) sheet.close();
      popover.append(panelInner);
      popover.classList.remove('is-open');
      popover.hidden = false;
      positionDesktopPopover();
      void popover.offsetWidth;
      popover.classList.add('is-open');
      attachDesktopListeners();
      requestAnimationFrame(() => {
        const activeBtn = visibleOptions[activeIndex];
        if (activeBtn) {
          try { activeBtn.scrollIntoView({ block: 'nearest' }); } catch {}
        }
        if (searchWrap && !searchWrap.hidden && searchInput) {
          searchInput.focus({ preventScroll: true });
        } else if (activeBtn) {
          activeBtn.focus({ preventScroll: true });
        } else {
          listboxEl?.focus({ preventScroll: true });
        }
      });
    }
  }

  function close(restoreFocus = false) {
    if (!isOpen) return;
    const trigger = document.getElementById('audioLangTrigger');
    const bar = document.getElementById('audioTrackBar');

    isOpen = false;
    openMode = null;
    detachDesktopListeners();
    clearTimeout(typeAheadTimer);
    typeAheadBuffer = '';

    if (popover) {
      popover.classList.remove('is-open', 'is-upward');
      popover.hidden = true;
    }
    if (sheet?.open) {
      sheet.close();
    }
    if (trigger) trigger.setAttribute('aria-expanded', 'false');
    if (bar) bar.classList.remove('is-open');

    if (restoreFocus && trigger && !trigger.disabled && !trigger.closest('[hidden]')) {
      trigger.focus();
    }
  }

  function setTracks(tracks, initialLang = '') {
    rawTracks = Array.isArray(tracks)
      ? tracks
          .filter((tr) => tr && tr.lang)
          .map((tr) => ({
            lang: String(tr.lang).trim(),
            label: String(tr.label || tr.lang).trim(),
            is_original: Boolean(tr.is_original),
            is_default: Boolean(tr.is_default),
          }))
      : [];
    buildEnrichedTracks();
    syncHiddenSelect(false);
    const sel = document.getElementById('audioLangSelect');
    if (sel && initialLang && [...sel.options].some((o) => o.value === initialLang)) {
      sel.value = initialLang;
    } else if (sel) {
      sel.value = '';
    }
    syncTriggerUi();
    syncPortalLabels();
  }

  function refresh() {
    buildEnrichedTracks();
    syncHiddenSelect(true);
    syncTriggerUi();
    syncPortalLabels();
    if (isOpen) {
      renderOptions({ resetActiveToSelected: true, scrollActive: false });
      if (openMode === 'desktop') positionDesktopPopover();
    }
  }

  function bindStaticDom() {
    if (domBound) return;
    const trigger = document.getElementById('audioLangTrigger');
    const sel = document.getElementById('audioLangSelect');
    if (!trigger || !sel) return;
    domBound = true;

    trigger.addEventListener('click', (e) => {
      e.preventDefault();
      e.stopPropagation();
      if (isOpen) close(false);
      else open();
    });

    trigger.addEventListener('keydown', (e) => {
      if (e.key === 'ArrowDown' || e.key === 'Enter' || e.key === ' ') {
        e.preventDefault();
        open({ highlightLast: false, viaKeyboard: true });
      } else if (e.key === 'ArrowUp') {
        e.preventDefault();
        open({ highlightLast: true, viaKeyboard: true });
      }
    });

    sel.addEventListener('change', () => {
      syncTriggerUi();
    });

    const tuningEl = document.getElementById('downloadTuning');
    tuningEl?.addEventListener('toggle', () => {
      if (!tuningEl.open && isOpen) close(false);
    });

    if (typeof MOBILE_MQ.addEventListener === 'function') {
      MOBILE_MQ.addEventListener('change', () => {
        if (isOpen) close(true);
      });
    }

    syncTriggerUi();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', bindStaticDom, { once: true });
  } else {
    bindStaticDom();
  }

  return { setTracks, open, close, refresh, syncState, bindStaticDom };
})();

function setAudioLangTracks(tracks, initialLang = '') {
  audioLangPicker.bindStaticDom();
  audioLangPicker.setTracks(tracks, initialLang);
}
function closeAudioLangPicker(restoreFocus = false) {
  audioLangPicker.close(restoreFocus);
}
function refreshAudioLangPicker() {
  audioLangPicker.refresh();
}
function syncAudioLangPickerState() {
  audioLangPicker.syncState();
}

window.closeAudioLangPicker = closeAudioLangPicker;
window.refreshAudioLangPicker = refreshAudioLangPicker;
window.syncAudioLangPickerState = syncAudioLangPickerState;
