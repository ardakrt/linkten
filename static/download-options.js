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
  }
  syncAudioLangPickerState();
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
      opt.dataset.langName = s.name ? String(s.name).trim() : '';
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

/* Bespoke Inline SVG Country Flags + Unified Ultra-Clear Optical Liquid-Glass Select Hub */
const glassSelectHub = (() => {
  const MOBILE_MQ = window.matchMedia ? window.matchMedia('(max-width: 620px)') : { matches: false, addEventListener: null };
  const SEARCH_THRESHOLD = 6;
  const VIEWPORT_MARGIN = 12;
  const POPOVER_GAP = 8;
  const MAX_POPOVER_HEIGHT = 404;

  /* --- 1. Crisp Inline SVG Country Flag Renderer (Zero Windows Flag Emojis, Zero CDN) --- */
  const h3 = (a, b, c) => `<rect width="24" height="5.4" fill="${a}"/><rect y="5.3" width="24" height="5.4" fill="${b}"/><rect y="10.6" width="24" height="5.4" fill="${c}"/>`;
  const h2 = (a, b) => `<rect width="24" height="8" fill="${a}"/><rect y="8" width="24" height="8" fill="${b}"/>`;
  const v3 = (a, b, c) => `<rect width="8" height="16" fill="${a}"/><rect x="8" width="8" height="16" fill="${b}"/><rect x="16" width="8" height="16" fill="${c}"/>`;
  const nordic = (bg, cr, inn) =>
    `<rect width="24" height="16" fill="${bg}"/><path d="M9 0v16M0 8h24" stroke="${cr}" stroke-width="${inn ? 4.4 : 3.2}"/>` +
    (inn ? `<path d="M9 0v16M0 8h24" stroke="${inn}" stroke-width="2"/>` : '');

  const FLAG_SPECS = {
    TR: '<rect width="24" height="16" fill="#E30A17"/><circle cx="9.6" cy="8" r="3.9" fill="#fff"/><circle cx="10.8" cy="8" r="3.1" fill="#E30A17"/><polygon points="16.4,8 14.6,8.6 14.6,10.4 13.5,8.9 11.8,9.5 12.9,8 11.8,6.5 13.5,7.1 14.6,5.6 14.6,7.4" fill="#fff"/>',
    US: '<rect width="24" height="16" fill="#fff"/><path d="M0 1.2h24M0 3.7h24M0 6.2h24M0 8.7h24M0 11.2h24M0 13.7h24M0 15.4h24" stroke="#B22234" stroke-width="1.35"/><rect width="10.8" height="8.8" fill="#3C3B6E"/><g fill="#fff"><circle cx="2.3" cy="2.1" r=".65"/><circle cx="5.4" cy="2.1" r=".65"/><circle cx="8.5" cy="2.1" r=".65"/><circle cx="3.85" cy="4.4" r=".65"/><circle cx="6.95" cy="4.4" r=".65"/><circle cx="2.3" cy="6.7" r=".65"/><circle cx="5.4" cy="6.7" r=".65"/><circle cx="8.5" cy="6.7" r=".65"/></g>',
    GB: '<rect width="24" height="16" fill="#012169"/><path d="M0 0 24 16M24 0 0 16" stroke="#fff" stroke-width="3.1"/><path d="M0 0 24 16M24 0 0 16" stroke="#C8102E" stroke-width="1.4"/><path d="M12 0v16M0 8h24" stroke="#fff" stroke-width="4.6"/><path d="M12 0v16M0 8h24" stroke="#C8102E" stroke-width="2.6"/>',
    AU: '<rect width="24" height="16" fill="#012169"/><g transform="scale(0.5)"><rect width="24" height="16" fill="#012169"/><path d="M0 0 24 16M24 0 0 16" stroke="#fff" stroke-width="3.2"/><path d="M12 0v16M0 8h24" stroke="#fff" stroke-width="4.6"/><path d="M12 0v16M0 8h24" stroke="#C8102E" stroke-width="2.6"/></g><g fill="#fff"><circle cx="6" cy="12" r="1.4"/><circle cx="18" cy="4.5" r=".9"/><circle cx="20.6" cy="7.5" r=".9"/><circle cx="16.2" cy="8.2" r=".8"/><circle cx="18.2" cy="12" r="1.05"/></g>',
    NZ: '<rect width="24" height="16" fill="#012169"/><g transform="scale(0.5)"><rect width="24" height="16" fill="#012169"/><path d="M0 0 24 16M24 0 0 16" stroke="#fff" stroke-width="3.2"/><path d="M12 0v16M0 8h24" stroke="#fff" stroke-width="4.6"/><path d="M12 0v16M0 8h24" stroke="#C8102E" stroke-width="2.6"/></g><g fill="#C8102E" stroke="#fff" stroke-width=".45"><circle cx="18" cy="4.2" r="1"/><circle cx="20.6" cy="7.5" r="1"/><circle cx="15.8" cy="7.9" r=".9"/><circle cx="18" cy="12" r="1.1"/></g>',
    CA: '<rect width="24" height="16" fill="#fff"/><rect width="6.2" height="16" fill="#D80621"/><rect x="17.8" width="6.2" height="16" fill="#D80621"/><path d="M12 3.2 13 6l2-.8-.7 2.2 1.7.7-1.5 1.3.4 1.3-2.5-.3v2.5h-.8v-2.5l-2.5.3.4-1.3L8 8.1l1.7-.7L9 5.2l2 .8Z" fill="#D80621"/>',
    DE: h3('#141518', '#DD0000', '#FFCE00'),
    AT: h3('#ED2939', '#fff', '#ED2939'),
    CH: '<rect width="24" height="16" fill="#D52B1E"/><path d="M12 3.6v8.8M7.6 8h8.8" stroke="#fff" stroke-width="3"/>',
    ES: '<rect width="24" height="16" fill="#AA151B"/><rect y="4" width="24" height="8" fill="#F1BF00"/><rect x="5.5" y="6.2" width="2.8" height="3.6" rx=".9" fill="#AA151B"/>',
    MX: v3('#006847', '#fff', '#CE1126') + '<circle cx="12" cy="8" r="1.7" fill="#8C5A2B"/>',
    AR: h3('#74ACDF', '#fff', '#74ACDF') + '<circle cx="12" cy="8" r="1.7" fill="#F6B40E"/>',
    CO: '<rect width="24" height="8" fill="#FCD116"/><rect y="8" width="24" height="4" fill="#003893"/><rect y="12" width="24" height="4" fill="#CE1126"/>',
    CL: '<rect width="24" height="8" fill="#fff"/><rect y="8" width="24" height="8" fill="#D52B1E"/><rect width="8.5" height="8" fill="#0039A6"/><circle cx="4.25" cy="4" r="1.5" fill="#fff"/>',
    PE: v3('#D91023', '#fff', '#D91023'),
    FR: v3('#002395', '#fff', '#ED2939'),
    BE: v3('#141518', '#FDDA24', '#EF3340'),
    IT: v3('#009246', '#fff', '#CE2B37'),
    PT: '<rect width="9.5" height="16" fill="#006600"/><rect x="9.5" width="14.5" height="16" fill="#FF0000"/><circle cx="9.5" cy="8" r="2.7" fill="#FFCC00"/><circle cx="9.5" cy="8" r="1.4" fill="#D80621"/>',
    BR: '<rect width="24" height="16" fill="#009C3B"/><polygon points="12,2 21.5,8 12,14 2.5,8" fill="#FFDF00"/><circle cx="12" cy="8" r="3.2" fill="#002776"/><path d="M9.1 7.4c1.9-.8 4.1-.5 5.8.7" fill="none" stroke="#fff" stroke-width=".85" stroke-linecap="round"/>',
    PL: h2('#fff', '#DC143C'),
    RU: h3('#fff', '#0039A6', '#D52B1E'),
    UA: h2('#0057B7', '#FFD700'),
    NL: h3('#AE1C28', '#fff', '#21468B'),
    LU: h3('#EA141D', '#fff', '#51ADDA'),
    SE: nordic('#006AA7', '#FECC00'),
    NO: nordic('#BA0C2F', '#fff', '#00205B'),
    DK: nordic('#C8102E', '#fff'),
    FI: nordic('#fff', '#003580'),
    IS: nordic('#02529C', '#fff', '#DC1E35'),
    GR: '<rect width="24" height="16" fill="#0D5EAF"/><path d="M0 2.7h24M0 6.2h24M0 9.8h24M0 13.3h24" stroke="#fff" stroke-width="1.75"/><rect width="9.5" height="8.9" fill="#0D5EAF"/><path d="M4.75 0v8.9M0 4.45h9.5" stroke="#fff" stroke-width="1.8"/>',
    IL: '<rect width="24" height="16" fill="#fff"/><rect y="2" width="24" height="2.2" fill="#0038B8"/><rect y="11.8" width="24" height="2.2" fill="#0038B8"/><polygon points="12,5.3 14.3,9.6 9.7,9.6" fill="none" stroke="#0038B8" stroke-width=".95"/><polygon points="12,10.7 14.3,6.4 9.7,6.4" fill="none" stroke="#0038B8" stroke-width=".95"/>',
    SA: '<rect width="24" height="16" fill="#006C35"/><path d="M5.5 6.4h13M6.8 8.4h10.4M6.5 11h11" stroke="#fff" stroke-width="1.25" stroke-linecap="round"/>',
    CN: '<rect width="24" height="16" fill="#DE2910"/><polygon points="5.2,2.6 5.9,4.7 8.1,4.7 6.3,6 7,8.1 5.2,6.8 3.4,8.1 4.1,6 2.3,4.7 4.5,4.7" fill="#FFDE00"/><g fill="#FFDE00"><circle cx="9.8" cy="2.6" r=".6"/><circle cx="11.2" cy="4.2" r=".6"/><circle cx="11.2" cy="6.2" r=".6"/><circle cx="9.8" cy="7.8" r=".6"/></g>',
    TW: '<rect width="24" height="16" fill="#FE0000"/><rect width="12" height="8.5" fill="#000095"/><circle cx="6" cy="4.25" r="2.2" fill="#fff"/>',
    HK: '<rect width="24" height="16" fill="#DE2910"/><g fill="#fff" transform="translate(12 8)"><circle cy="-2.4" r="1.45"/><circle cx="2.3" cy="-.7" r="1.45"/><circle cx="1.4" cy="2" r="1.45"/><circle cx="-1.4" cy="2" r="1.45"/><circle cx="-2.3" cy="-.7" r="1.45"/></g><circle cx="12" cy="8" r="1.1" fill="#DE2910"/>',
    SG: h2('#ED2939', '#fff') + '<circle cx="5.2" cy="4" r="2.4" fill="#fff"/><circle cx="6.2" cy="4" r="2" fill="#ED2939"/><g fill="#fff"><circle cx="8.3" cy="2.9" r=".55"/><circle cx="9.6" cy="3.8" r=".55"/><circle cx="9.1" cy="5.2" r=".55"/><circle cx="7.6" cy="5.2" r=".55"/><circle cx="7.2" cy="3.8" r=".55"/></g>',
    JP: '<rect width="24" height="16" fill="#fff"/><circle cx="12" cy="8" r="4.3" fill="#BC002D"/>',
    KR: '<rect width="24" height="16" fill="#fff"/><circle cx="12" cy="8" r="3.8" fill="#CD2E3A"/><path d="M8.2 8a3.8 3.8 0 0 0 7.6 0 1.9 1.9 0 0 1-3.8 0 1.9 1.9 0 0 0-3.8 0Z" fill="#0047A0"/><path d="M4.2 4.6 6.4 2.8M19.8 4.6 17.6 2.8M4.2 11.4 6.4 13.2M19.8 11.4 17.6 13.2" stroke="#141518" stroke-width="1.3" stroke-linecap="round"/>',
    IN: h3('#FF9933', '#fff', '#138808') + '<circle cx="12" cy="8" r="1.8" fill="none" stroke="#000080" stroke-width=".95"/>',
    BD: '<rect width="24" height="16" fill="#006A4E"/><circle cx="10.6" cy="8" r="4.2" fill="#F42A41"/>',
    PK: '<rect width="6.2" height="16" fill="#fff"/><rect x="6.2" width="17.8" height="16" fill="#01411C"/><circle cx="15.1" cy="8" r="3.6" fill="#fff"/><circle cx="16.4" cy="7.2" r="3" fill="#01411C"/><circle cx="17.2" cy="6.2" r=".9" fill="#fff"/>',
    TH: '<rect width="24" height="16" fill="#A51931"/><rect y="2.7" width="24" height="10.6" fill="#fff"/><rect y="5.3" width="24" height="5.4" fill="#2D2A4A"/>',
    VN: '<rect width="24" height="16" fill="#DA251D"/><polygon points="12,3.4 13.3,7.3 17.4,7.3 14.1,9.7 15.3,13.6 12,11.2 8.7,13.6 9.9,9.7 6.6,7.3 10.7,7.3" fill="#FFFF00"/>',
    ID: h2('#CE1126', '#fff'),
    MY: '<rect width="24" height="16" fill="#fff"/><path d="M0 1.2h24M0 3.7h24M0 6.2h24M0 8.7h24M0 11.2h24M0 13.7h24M0 15.4h24" stroke="#CC0001" stroke-width="1.3"/><rect width="11.5" height="9" fill="#010066"/><circle cx="4.8" cy="4.5" r="2.4" fill="#FFCC00"/><circle cx="5.8" cy="4.5" r="1.95" fill="#010066"/><circle cx="7.9" cy="4.5" r="1.15" fill="#FFCC00"/>',
    PH: h2('#0038A8', '#CE1126') + '<polygon points="0,0 10.5,8 0,16" fill="#fff"/><circle cx="3.8" cy="8" r="1.7" fill="#FCD116"/>',
    RO: v3('#002B7F', '#FCD116', '#CE1126'),
    IE: v3('#169B62', '#fff', '#FF883E'),
    CZ: h2('#fff', '#D7141A') + '<polygon points="0,0 11,8 0,16" fill="#11457E"/>',
    HU: h3('#CD2A3E', '#fff', '#436F4D'),
    BG: h3('#fff', '#00966E', '#D62612'),
    IR: h3('#239F40', '#fff', '#DA0000') + '<circle cx="12" cy="8" r="1.35" fill="#DA0000"/>',
    RS: h3('#C6363C', '#0C4076', '#fff') + '<rect x="6.5" y="5.6" width="2.6" height="4.2" rx=".7" fill="#F5C443"/>',
    HR: h3('#FF0000', '#fff', '#171796') + '<rect x="10.2" y="5.4" width="3.6" height="4.2" rx=".6" fill="#FF0000"/>',
    SK: h3('#fff', '#0B4EA2', '#EE1C25') + '<rect x="5.4" y="5.2" width="3.2" height="4.8" rx="1" fill="#EE1C25"/>',
    SI: h3('#fff', '#005DA4', '#ED1C24') + '<rect x="5.4" y="4" width="2.6" height="3.2" rx=".7" fill="#005DA4"/>',
    LT: h3('#FDB913', '#006A44', '#C1272D'),
    LV: '<rect width="24" height="16" fill="#9E3039"/><rect y="6.2" width="24" height="3.6" fill="#fff"/>',
    EE: h3('#0072CE', '#141518', '#fff'),
    AZ: h3('#00B5E2', '#EF3340', '#509E2F') + '<circle cx="11.4" cy="8" r="1.9" fill="#fff"/><circle cx="12.1" cy="8" r="1.5" fill="#EF3340"/><circle cx="13.7" cy="8" r=".6" fill="#fff"/>',
    GE: '<rect width="24" height="16" fill="#fff"/><path d="M12 0v16M0 8h24" stroke="#FF0000" stroke-width="3.2"/><g fill="#FF0000"><rect x="4.6" y="2.8" width="2" height="2"/><rect x="17.4" y="2.8" width="2" height="2"/><rect x="4.6" y="11.2" width="2" height="2"/><rect x="17.4" y="11.2" width="2" height="2"/></g>',
    AM: h3('#D90012', '#0033A0', '#F2A800'),
    KZ: '<rect width="24" height="16" fill="#00AFCA"/><circle cx="12.5" cy="7.5" r="2.7" fill="#FEC50C"/><rect x="2" y="1.5" width="1.6" height="13" fill="#FEC50C"/>',
    UZ: h3('#0099B5', '#fff', '#1EB53A') + '<rect y="5" width="24" height=".8" fill="#CE1126"/><rect y="10.2" width="24" height=".8" fill="#CE1126"/><circle cx="4.5" cy="2.6" r="1.3" fill="#fff"/>',
    KE: '<rect width="24" height="16" fill="#fff"/><rect width="24" height="4.8" fill="#141518"/><rect y="5.6" width="24" height="4.8" fill="#BB0000"/><rect y="11.2" width="24" height="4.8" fill="#006600"/><ellipse cx="12" cy="8" rx="2" ry="3.2" fill="#BB0000" stroke="#fff" stroke-width=".6"/>',
    ZA: '<rect width="24" height="8" fill="#E03C31"/><rect y="8" width="24" height="8" fill="#001489"/><path d="M0 0 11 8 0 16" fill="#141518" stroke="#FFB81C" stroke-width="1.6"/><path d="M0 0 11 8h13M0 16 11 8" fill="none" stroke="#fff" stroke-width="3.6"/><path d="M0 0 11 8h13M0 16 11 8" fill="none" stroke="#007749" stroke-width="2.2"/>',
    ET: h3('#078930', '#FCDD09', '#DA121A') + '<circle cx="12" cy="8" r="3" fill="#0F47AF"/><circle cx="12" cy="8" r="1.3" fill="#FCDD09"/>',
    MM: h3('#FECB00', '#34B233', '#EA2839') + '<polygon points="12,4 13.1,7.1 16.4,7.1 13.7,9.1 14.7,12.2 12,10.3 9.3,12.2 10.3,9.1 7.6,7.1 10.9,7.1" fill="#fff"/>',
    KH: '<rect width="24" height="16" fill="#032EA1"/><rect y="4" width="24" height="8" fill="#E00025"/><path d="M8.2 10.5h7.6V8.6l-1.5-.8-.7-1.6-1.6-.9-1.6.9-.7 1.6-1.5.8Z" fill="#fff"/>',
    LA: '<rect width="24" height="16" fill="#CE1126"/><rect y="4" width="24" height="8" fill="#002868"/><circle cx="12" cy="8" r="2.9" fill="#fff"/>',
    NP: '<rect width="24" height="16" fill="#003893"/><polygon points="2,1 16,8 8.5,8 17,15 2,15" fill="#DC143C" stroke="#fff" stroke-width=".6"/><circle cx="6.2" cy="11.5" r="1.4" fill="#fff"/>',
    LK: '<rect width="24" height="16" fill="#FFBE29"/><rect x="1.5" y="1.5" width="3.2" height="13" fill="#00534E"/><rect x="4.7" y="1.5" width="3.2" height="13" fill="#EB7400"/><rect x="9.2" y="1.5" width="13.3" height="13" fill="#8D153A"/><circle cx="15.8" cy="8" r="2.5" fill="#FFBE29"/>',
    AL: '<rect width="24" height="16" fill="#E41E20"/><path d="M12 4.2 14.8 6l-1.2 2 1.8 1.4-2.1 1.6-1.3-1.4-1.3 1.4-2.1-1.6L10.4 8 9.2 6Z" fill="#141518"/>',
    MK: '<rect width="24" height="16" fill="#D20000"/><path d="M0 0 24 16M24 0 0 16M12 0v16M0 8h24" stroke="#FFE600" stroke-width="1.9"/><circle cx="12" cy="8" r="2.8" fill="#FFE600" stroke="#D20000" stroke-width=".9"/>',
    BA: '<rect width="24" height="16" fill="#002395"/><polygon points="7,0 18.5,0 18.5,14.5" fill="#FECB00"/><g fill="#fff"><circle cx="6" cy="2.6" r=".8"/><circle cx="8.5" cy="5.6" r=".8"/><circle cx="11" cy="8.6" r=".8"/><circle cx="13.5" cy="11.6" r=".8"/></g>',
    BY: '<rect width="24" height="10.5" fill="#CF101A"/><rect y="10.5" width="24" height="5.5" fill="#007C30"/><rect width="3.6" height="16" fill="#fff"/><path d="M1.8 1.5v13" stroke="#CF101A" stroke-width="1.5" stroke-dasharray="1.8 1.4"/>',
    MN: v3('#C4272F', '#015197', '#C4272F') + '<rect x="3.1" y="4.2" width="1.8" height="7.6" rx=".6" fill="#F9CF02"/>',
    MT: '<rect width="12" height="16" fill="#fff"/><rect x="12" width="12" height="16" fill="#CF142B"/><path d="M3.6 2.5v2.4M2.4 3.7h2.4" stroke="#9EA2AA" stroke-width="1"/>',
    AF: v3('#141518', '#BF0000', '#009900') + '<circle cx="12" cy="8" r="1.7" fill="#fff"/>',
    IQ: h3('#CE1126', '#fff', '#141518') + '<rect x="8.8" y="7" width="6.4" height="2" rx=".8" fill="#007A3D"/>',
    TJ: h3('#CC0000', '#fff', '#006600') + '<circle cx="12" cy="8" r="1.4" fill="#F8C300"/>',
    KG: '<rect width="24" height="16" fill="#E8112D"/><circle cx="12" cy="8" r="3.4" fill="#FFEF00"/><circle cx="12" cy="8" r="2.1" fill="#E8112D"/>',
    TM: '<rect width="24" height="16" fill="#00843D"/><rect x="3.5" width="3.6" height="16" fill="#D22630"/><circle cx="10.8" cy="5.4" r="1.8" fill="#fff"/><circle cx="11.6" cy="5.1" r="1.5" fill="#00843D"/>',
    HT: h2('#00209F', '#D21034') + '<rect x="9.5" y="5.8" width="5" height="4.4" fill="#fff"/>',
  };

  const LANG_TO_COUNTRY = {
    tr: 'TR', en: 'US', de: 'DE', es: 'ES', fr: 'FR', it: 'IT', pt: 'PT', pl: 'PL',
    ru: 'RU', uk: 'UA', ar: 'SA', hi: 'IN', ta: 'IN', te: 'IN', ml: 'IN', kn: 'IN',
    gu: 'IN', mr: 'IN', pa: 'IN', as: 'IN', or: 'IN', bn: 'BD', ur: 'PK', ja: 'JP',
    ko: 'KR', th: 'TH', vi: 'VN', id: 'ID', in: 'ID', jv: 'ID', su: 'ID', ms: 'MY',
    nl: 'NL', sv: 'SE', no: 'NO', nb: 'NO', nn: 'NO', da: 'DK', fi: 'FI', el: 'GR',
    he: 'IL', iw: 'IL', ro: 'RO', cs: 'CZ', hu: 'HU', fa: 'IR', bg: 'BG', sr: 'RS',
    hr: 'HR', sk: 'SK', sl: 'SI', lt: 'LT', lv: 'LV', et: 'EE', az: 'AZ', ka: 'GE',
    hy: 'AM', kk: 'KZ', uz: 'UZ', fil: 'PH', tl: 'PH', ceb: 'PH', sw: 'KE', af: 'ZA',
    zu: 'ZA', xh: 'ZA', am: 'ET', my: 'MM', km: 'KH', lo: 'LA', ne: 'NP', si: 'LK',
    is: 'IS', sq: 'AL', mk: 'MK', bs: 'BA', be: 'BY', mn: 'MN', ca: 'ES', gl: 'ES',
    eu: 'ES', ga: 'IE', cy: 'GB', gd: 'GB', mt: 'MT', lb: 'LU', ps: 'AF', ku: 'IQ',
    tg: 'TJ', ky: 'KG', tk: 'TM', ht: 'HT', zh: 'CN', yue: 'HK',
  };

  const flagNodeCache = new Map();

  function resolveFlagCountry(rawLang) {
    const clean = String(rawLang || '').trim().replace(/_/g, '-').toLowerCase();
    if (!clean || clean === 'auto' || clean === 'und' || clean === 'mul' || clean === 'zxx') return null;
    const parts = clean.split('-').filter(Boolean);
    const base = parts[0] || '';
    // UN M.49 numeric regions (e.g. es-419 Latin America, ar-001 World) & es-LA use clean monochrome globe
    if (parts.slice(1).some((p) => /^\d{3}$/.test(p))) return null;
    if (base === 'es' && parts.includes('la')) return null;
    // Chinese script & regional precision
    if (base === 'zh' || base === 'yue') {
      if (parts.includes('hk') || base === 'yue') return 'HK';
      if (parts.includes('tw') || parts.includes('hant')) return 'TW';
      if (parts.includes('sg')) return 'SG';
      return 'CN';
    }
    // Region subtag wins first (en-GB, pt-BR, es-MX, fr-CA, de-AT, de-CH, en-AU, etc.)
    for (let i = 1; i < parts.length; i++) {
      const cand = parts[i].toUpperCase();
      if (/^[A-Z]{2}$/.test(cand) && Object.prototype.hasOwnProperty.call(FLAG_SPECS, cand)) {
        return cand;
      }
    }
    const mapped = LANG_TO_COUNTRY[base];
    return mapped && Object.prototype.hasOwnProperty.call(FLAG_SPECS, mapped) ? mapped : null;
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

  function createLangFlagNode(rawLang) {
    const cc = resolveFlagCountry(rawLang);
    if (!cc) {
      const wrap = document.createElement('span');
      wrap.className = 'glass-flag-globe';
      wrap.setAttribute('aria-hidden', 'true');
      wrap.append(createSvg('0 0 24 24', 14, 14, 'glass-flag-globe-svg', [
        { tag: 'circle', cx: '12', cy: '12', r: '9' },
        { d: 'M3.6 9h16.8M3.6 15h16.8M12 3a13.5 13.5 0 0 0 0 18M12 3a13.5 13.5 0 0 1 0 18' },
      ]));
      return wrap;
    }
    let tpl = flagNodeCache.get(cc);
    if (!tpl) {
      tpl = document.createElement('span');
      tpl.className = 'glass-flag-frame';
      tpl.setAttribute('aria-hidden', 'true');
      const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
      svg.setAttribute('viewBox', '0 0 24 16');
      svg.setAttribute('width', '19');
      svg.setAttribute('height', '13');
      svg.setAttribute('aria-hidden', 'true');
      svg.setAttribute('class', 'glass-flag-svg');
      svg.innerHTML = FLAG_SPECS[cc];
      tpl.append(svg);
      flagNodeCache.set(cc, tpl);
    }
    return tpl.cloneNode(true);
  }

  /* --- 2. i18n, Intl.DisplayNames & Turkish-Aware Search Helpers --- */
  const displayNamesCache = new Map();

  function t(key, fallback, params) {
    if (typeof window.__t === 'function') return window.__t(key, fallback, params);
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

  /* --- 3. Shared Body-Portal Popover + Mobile Native <dialog> Bottom Sheet --- */
  const registry = new Map();
  let activeOwner = null;
  let isOpen = false;
  let openMode = null; // 'desktop' | 'mobile' | null
  let searchQuery = '';
  let activeIndex = -1;
  let visibleOptions = [];
  let typeAheadBuffer = '';
  let typeAheadTimer = 0;
  let lastPointerPos = null;
  let hubBound = false;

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

  function ensurePortalDom() {
    if (panelInner) return;

    panelInner = document.createElement('div');
    panelInner.className = 'audio-lang-panel-inner';

    searchWrap = document.createElement('div');
    searchWrap.className = 'audio-lang-search-wrap';
    const searchField = document.createElement('div');
    searchField.className = 'audio-lang-search-field';

    searchField.append(createSvg('0 0 24 24', 15, 15, 'audio-lang-search-icon', [
      { tag: 'circle', cx: '11', cy: '11', r: '7' },
      { d: 'm20 20-3.6-3.6' },
    ]));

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

    searchField.append(searchInput, searchClearBtn);
    searchWrap.append(searchField);

    listboxEl = document.createElement('div');
    listboxEl.id = 'audioLangListbox';
    listboxEl.className = 'audio-lang-list glass-select-list';
    listboxEl.setAttribute('role', 'listbox');
    listboxEl.tabIndex = -1;

    panelInner.append(searchWrap, listboxEl);

    popover = document.createElement('div');
    popover.id = 'audioLangPopover';
    popover.className = 'audio-lang-popover glass-select-popover';
    popover.setAttribute('role', 'region');
    popover.hidden = true;
    document.body.append(popover);

    sheet = document.createElement('dialog');
    sheet.id = 'audioLangSheet';
    sheet.className = 'audio-lang-sheet glass-select-sheet';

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
      renderActiveOptions({ resetActiveToSelected: false, scrollActive: false });
      if (openMode === 'desktop') positionDesktopPopover();
    });

    searchClearBtn.addEventListener('click', (e) => {
      e.preventDefault();
      e.stopPropagation();
      searchQuery = '';
      searchInput.value = '';
      searchClearBtn.hidden = true;
      renderActiveOptions({ resetActiveToSelected: true, scrollActive: true });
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
  }

  function syncPortalChrome() {
    if (!panelInner || !activeOwner) return;
    const title = activeOwner.getTitle();
    const countText = activeOwner.getCountText ? activeOwner.getCountText() : '';
    const ph = t('js.audio_lang_search', 'Dil ara…');
    if (searchInput) {
      searchInput.placeholder = ph;
      searchInput.setAttribute('aria-label', ph);
    }
    if (searchClearBtn) searchClearBtn.setAttribute('aria-label', t('index.close', 'Kapat'));
    if (sheetTitleEl) sheetTitleEl.textContent = title;
    if (sheetCountEl) {
      sheetCountEl.textContent = countText;
      sheetCountEl.hidden = !countText;
    }
    if (sheetCloseBtn) sheetCloseBtn.setAttribute('aria-label', t('index.close', 'Kapat'));
    if (sheet) sheet.setAttribute('aria-label', title);
    if (popover) popover.setAttribute('aria-label', title);
    if (listboxEl) listboxEl.setAttribute('aria-label', title);
  }

  function findNextEnabledIndex(startIdx, step) {
    const total = visibleOptions.length;
    if (!total) return -1;
    let idx = startIdx;
    for (let i = 0; i < total; i++) {
      idx = ((idx % total) + total) % total;
      if (!visibleOptions[idx].disabled) return idx;
      idx += step;
    }
    return -1;
  }

  function setActiveIndex(nextIndex, { scroll = true, focusOption = false, step = 1 } = {}) {
    if (!visibleOptions.length) {
      activeIndex = -1;
      searchInput?.removeAttribute('aria-activedescendant');
      return;
    }
    const resolved = findNextEnabledIndex(nextIndex, step);
    activeIndex = resolved;
    visibleOptions.forEach((btn, idx) => {
      btn.classList.toggle('is-focused', idx === activeIndex);
    });
    const activeBtn = activeIndex >= 0 ? visibleOptions[activeIndex] : null;
    if (activeBtn) {
      if (searchInput && !searchWrap?.hidden) {
        searchInput.setAttribute('aria-activedescendant', activeBtn.id);
      }
      if (scroll) {
        try { activeBtn.scrollIntoView({ block: 'nearest' }); } catch {}
      }
      if (focusOption) activeBtn.focus({ preventScroll: true });
    } else {
      searchInput?.removeAttribute('aria-activedescendant');
    }
  }

  function selectValue(nextValue) {
    if (!activeOwner) return;
    const owner = activeOwner;
    const sel = owner.selectEl;
    if (sel) {
      const normalized = String(nextValue ?? '');
      const changed = sel.value !== normalized;
      sel.value = normalized;
      if (changed) {
        sel.dispatchEvent(new Event('change', { bubbles: true }));
      }
    }
    close(true);
    syncAll();
  }

  function createOptionButton(item, optSeq, currentValue) {
    const selected = currentValue === item.value;
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.id = `audioLangOpt-${optSeq}`;
    btn.className = item.isAuto ? 'audio-lang-option is-auto' : 'audio-lang-option';
    btn.setAttribute('role', 'option');
    btn.setAttribute('aria-selected', String(selected));
    btn.dataset.value = item.value;
    btn.classList.toggle('is-selected', selected);
    if (item.disabled) {
      btn.disabled = true;
      btn.setAttribute('aria-disabled', 'true');
      btn.classList.add('is-disabled');
    }

    if (item.flagLang !== undefined) {
      btn.append(createLangFlagNode(item.flagLang));
    }

    const main = document.createElement('span');
    main.className = 'audio-lang-opt-main';

    const primary = document.createElement('span');
    primary.className = 'audio-lang-opt-primary';

    if (item.isAuto) {
      primary.append(createSvg('0 0 24 24', 14, 14, 'audio-lang-auto-icon', [
        { d: 'M12 3.2 14.1 9.9 20.8 12l-6.7 2.1L12 20.8l-2.1-6.7L3.2 12l6.7-2.1Z' },
      ]));
    } else if (item.iconKind === 'off') {
      primary.append(createSvg('0 0 24 24', 14, 14, 'audio-lang-auto-icon', [
        { tag: 'circle', cx: '12', cy: '12', r: '8.5' },
        { d: 'm6.5 6.5 11 11' },
      ]));
    }

    const nameEl = document.createElement('span');
    nameEl.className = 'audio-lang-opt-name';
    nameEl.textContent = item.label;
    primary.append(nameEl);

    if (item.origTag) {
      const origPill = document.createElement('span');
      origPill.className = 'audio-lang-opt-orig';
      origPill.textContent = item.origTag;
      primary.append(origPill);
    }

    main.append(primary);

    if (item.subtitle) {
      const subEl = document.createElement('span');
      subEl.className = 'audio-lang-opt-sub';
      subEl.textContent = item.subtitle;
      main.append(subEl);
    }

    const meta = document.createElement('span');
    meta.className = 'audio-lang-opt-meta';

    if (item.badge) {
      const codeEl = document.createElement('span');
      codeEl.className = 'audio-lang-opt-code';
      codeEl.textContent = item.badge;
      meta.append(codeEl);
    }

    meta.append(createSvg('0 0 24 24', 15, 15, 'audio-lang-opt-check', [
      { d: 'm5 13 4 4L19 7' },
    ]));

    btn.append(main, meta);

    if (!item.disabled) {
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
        selectValue(item.value);
      });
    }

    return btn;
  }

  function renderActiveOptions({ resetActiveToSelected = true, scrollActive = false, highlightLast = false } = {}) {
    if (!listboxEl || !activeOwner) return;
    const currentValue = activeOwner.selectEl?.value ?? '';
    const allItems = activeOwner.getItems();
    const tokens = foldSearch(searchQuery).split(/\s+/).filter(Boolean);
    const nonAutoCount = allItems.filter((it) => !it.isAuto).length;
    const showSearch = Boolean(activeOwner.searchable && nonAutoCount >= SEARCH_THRESHOLD);
    if (searchWrap) searchWrap.hidden = !showSearch;

    const matched = tokens.length
      ? allItems.filter((it) => tokens.every((tok) => (it.haystack || foldSearch(it.label)).includes(tok)))
      : allItems;

    const frag = document.createDocumentFragment();
    visibleOptions = [];
    let optSeq = 0;

    matched.forEach((item, idx) => {
      if (item.dividerBefore && idx > 0) {
        const sep = document.createElement('div');
        sep.className = 'audio-lang-sep';
        sep.setAttribute('role', 'separator');
        sep.setAttribute('aria-hidden', 'true');
        frag.append(sep);
      }
      const btn = createOptionButton(item, optSeq++, currentValue);
      visibleOptions.push(btn);
      frag.append(btn);
      if (item.dividerAfter && idx < matched.length - 1) {
        const sep = document.createElement('div');
        sep.className = 'audio-lang-sep';
        sep.setAttribute('role', 'separator');
        sep.setAttribute('aria-hidden', 'true');
        frag.append(sep);
      }
    });

    if (!visibleOptions.length) {
      const empty = document.createElement('div');
      empty.className = 'audio-lang-empty';
      empty.setAttribute('role', 'status');
      empty.textContent = t(activeOwner.emptyKey || 'js.lang_no_match', activeOwner.emptyFallback || 'Eşleşen dil bulunamadı.');
      frag.append(empty);
    }

    listboxEl.replaceChildren(frag);

    if (!visibleOptions.length) {
      activeIndex = -1;
      searchInput?.removeAttribute('aria-activedescendant');
      return;
    }

    let nextIdx = 0;
    let step = 1;
    if (highlightLast) {
      nextIdx = visibleOptions.length - 1;
      step = -1;
    } else if (resetActiveToSelected) {
      const selIdx = visibleOptions.findIndex((btn) => btn.dataset.value === currentValue && !btn.disabled);
      nextIdx = selIdx >= 0 ? selIdx : 0;
    }
    setActiveIndex(nextIdx, { scroll: scrollActive, focusOption: false, step });
  }

  function positionDesktopPopover() {
    if (!popover || openMode !== 'desktop' || !activeOwner) return;
    const trigger = activeOwner.triggerEl;
    if (!trigger) return;
    const rect = trigger.getBoundingClientRect();
    const vw = window.innerWidth;
    const vh = window.innerHeight;

    if (rect.width === 0 || rect.height === 0 || rect.bottom < 0 || rect.top > vh) {
      close(false);
      return;
    }

    const isCompact = Boolean(activeOwner.compactWidth);
    const desiredMax = isCompact
      ? Math.max(320, Math.min(440, Math.round(rect.width)))
      : Math.max(348, Math.min(420, Math.round(rect.width)));
    const maxW = Math.min(desiredMax, vw - VIEWPORT_MARGIN * 2);
    const minW = Math.min(isCompact ? 256 : 332, maxW);
    const targetW = Math.max(minW, Math.min(maxW, Math.round(rect.width)));
    popover.style.width = `${targetW}px`;
    const popW = popover.offsetWidth || targetW;

    let left;
    if (activeOwner.align === 'right') {
      left = rect.right - popW;
      if (left < VIEWPORT_MARGIN) left = rect.left;
    } else {
      left = rect.left;
      if (left + popW > vw - VIEWPORT_MARGIN) left = rect.right - popW;
    }
    left = Math.max(VIEWPORT_MARGIN, Math.min(left, vw - popW - VIEWPORT_MARGIN));

    const spaceBelow = vh - rect.bottom - POPOVER_GAP - VIEWPORT_MARGIN;
    const spaceAbove = rect.top - POPOVER_GAP - VIEWPORT_MARGIN;
    const totalCount = Math.max(1, activeOwner.getTotalCount ? activeOwner.getTotalCount() : visibleOptions.length);
    const desired = Math.min(MAX_POPOVER_HEIGHT, (searchWrap && !searchWrap.hidden ? 58 : 14) + totalCount * 48 + 16);
    const flipUp = spaceBelow < Math.min(desired, 300) && spaceAbove > spaceBelow;
    const available = flipUp ? spaceAbove : spaceBelow;
    const maxHeight = Math.max(140, Math.min(MAX_POPOVER_HEIGHT, Math.floor(available)));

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
    if (!isOpen || openMode !== 'desktop' || !activeOwner) return;
    const target = e.target;
    if (
      (popover && popover.contains(target)) ||
      (activeOwner.triggerEl && activeOwner.triggerEl.contains(target)) ||
      (activeOwner.labelEl && activeOwner.labelEl.contains(target))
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
      setActiveIndex(activeIndex + 1, { scroll: true, focusOption: focusOpt, step: 1 });
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      setActiveIndex(activeIndex - 1, { scroll: true, focusOption: focusOpt, step: -1 });
    } else if (e.key === 'Home') {
      if (visibleOptions.length) {
        e.preventDefault();
        setActiveIndex(0, { scroll: true, focusOption: focusOpt, step: 1 });
      }
    } else if (e.key === 'End') {
      if (visibleOptions.length) {
        e.preventDefault();
        setActiveIndex(visibleOptions.length - 1, { scroll: true, focusOption: focusOpt, step: -1 });
      }
    } else if (e.key === 'Enter') {
      if (e.target === searchClearBtn || e.target === sheetCloseBtn) return;
      if (activeIndex >= 0 && visibleOptions[activeIndex] && !visibleOptions[activeIndex].disabled) {
        e.preventDefault();
        selectValue(visibleOptions[activeIndex].dataset.value ?? '');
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
        if (btn.disabled) return false;
        const val = btn.dataset.value || '';
        const text = foldSearch(btn.textContent || '');
        return text.includes(typeAheadBuffer) || foldSearch(val).startsWith(typeAheadBuffer);
      });
      if (hit >= 0) setActiveIndex(hit, { scroll: true, focusOption: true });
    }
  }

  function isOwnerBlocked(owner) {
    const sel = owner.selectEl;
    const trigger = owner.triggerEl;
    const fieldset = document.getElementById('qualitySettings');
    if (!sel || !trigger) return true;
    if (sel.disabled || trigger.disabled || fieldset?.disabled) return true;
    if (trigger.closest('[hidden]')) return true;
    return typeof owner.isBlocked === 'function' ? owner.isBlocked() : false;
  }

  function open(owner, { highlightLast = false, viaKeyboard = false } = {}) {
    if (!owner || isOwnerBlocked(owner)) return;
    if (isOpen && activeOwner !== owner) close(false);
    ensurePortalDom();

    activeOwner = owner;
    syncPortalChrome();
    searchQuery = '';
    if (searchInput) searchInput.value = '';
    if (searchClearBtn) searchClearBtn.hidden = true;
    lastPointerPos = null;

    renderActiveOptions({ resetActiveToSelected: !highlightLast, scrollActive: false, highlightLast });

    const useMobileSheet = Boolean(
      MOBILE_MQ.matches &&
      typeof HTMLDialogElement !== 'undefined' &&
      typeof sheet.showModal === 'function'
    );

    isOpen = true;
    openMode = useMobileSheet ? 'mobile' : 'desktop';
    owner.triggerEl.setAttribute('aria-expanded', 'true');
    owner.hostEl?.classList.add('is-open');

    if (useMobileSheet) {
      popover.hidden = true;
      popover.classList.remove('is-open');
      sheetBodyEl.append(panelInner);
      if (!sheet.open) sheet.showModal();
      requestAnimationFrame(() => {
        const activeBtn = activeIndex >= 0 ? visibleOptions[activeIndex] : null;
        if (activeBtn) {
          try { activeBtn.scrollIntoView({ block: 'nearest' }); } catch {}
        }
        if (viaKeyboard && activeBtn) activeBtn.focus({ preventScroll: true });
        else listboxEl?.focus({ preventScroll: true });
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
        const activeBtn = activeIndex >= 0 ? visibleOptions[activeIndex] : null;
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
    const prevOwner = activeOwner;

    isOpen = false;
    openMode = null;
    activeOwner = null;
    detachDesktopListeners();
    clearTimeout(typeAheadTimer);
    typeAheadBuffer = '';

    if (popover) {
      popover.classList.remove('is-open', 'is-upward');
      popover.hidden = true;
    }
    if (sheet?.open) sheet.close();
    if (prevOwner?.triggerEl) prevOwner.triggerEl.setAttribute('aria-expanded', 'false');
    if (prevOwner?.hostEl) prevOwner.hostEl.classList.remove('is-open');

    if (restoreFocus && prevOwner?.triggerEl && !prevOwner.triggerEl.disabled && !prevOwner.triggerEl.closest('[hidden]')) {
      prevOwner.triggerEl.focus();
    }
  }

  function bindGlobalListeners() {
    if (hubBound) return;
    hubBound = true;
    const tuningEl = document.getElementById('downloadTuning');
    tuningEl?.addEventListener('toggle', () => {
      if (!tuningEl.open && isOpen) close(false);
    });
    if (typeof MOBILE_MQ.addEventListener === 'function') {
      MOBILE_MQ.addEventListener('change', () => {
        if (isOpen) close(true);
      });
    }
  }

  function register(owner) {
    bindGlobalListeners();
    registry.set(owner.id, owner);
    owner.triggerEl.addEventListener('click', (e) => {
      e.preventDefault();
      e.stopPropagation();
      if (isOpen && activeOwner === owner) close(false);
      else open(owner);
    });
    owner.triggerEl.addEventListener('keydown', (e) => {
      if (e.key === 'ArrowDown' || e.key === 'Enter' || e.key === ' ') {
        e.preventDefault();
        open(owner, { highlightLast: false, viaKeyboard: true });
      } else if (e.key === 'ArrowUp') {
        e.preventDefault();
        open(owner, { highlightLast: true, viaKeyboard: true });
      }
    });
    owner.selectEl.addEventListener('change', () => {
      syncAll();
    });
  }

  function syncAll() {
    for (const owner of registry.values()) {
      owner.syncTrigger();
    }
    if (isOpen && activeOwner && isOwnerBlocked(activeOwner)) {
      close(false);
    } else if (isOpen && activeOwner) {
      syncPortalChrome();
      renderActiveOptions({ resetActiveToSelected: true, scrollActive: false });
      if (openMode === 'desktop') positionDesktopPopover();
    }
  }

  function refreshAll() {
    for (const owner of registry.values()) {
      owner.refresh?.();
    }
    syncAll();
  }

  /* --- 4. Audio Language Picker Controller (#audioLangSelect) --- */
  let rawAudioTracks = [];
  let enrichedAudioTracks = [];
  let audioBound = false;

  function buildEnrichedAudioTracks() {
    const uiLang = getUiLang();
    const uiLocale = getUiBcp47();
    const origTag = t('js.audio_lang_original_tag', 'Orijinal');
    enrichedAudioTracks = rawAudioTracks.map((tr) => {
      const lang = String(tr.lang || '').trim();
      const nativeLabel = String(tr.label || lang).trim();
      const code = lang.toUpperCase();
      const uiName = resolveLocalizedName(lang, uiLocale) || resolveLocalizedName(lang, uiLang);
      const enName = uiLang === 'en' ? uiName : resolveLocalizedName(lang, 'en');
      const subtitle = uiName && uiName.trim().toLowerCase() !== nativeLabel.trim().toLowerCase() ? uiName : '';
      const haystack = foldSearch([
        nativeLabel,
        uiName,
        enName,
        lang,
        lang.replace(/[-_]/g, ' '),
        tr.is_original ? `${origTag} original orijinal` : '',
      ].join(' '));
      return { lang, code, nativeLabel, subtitle, isOriginal: Boolean(tr.is_original), haystack };
    });
  }

  function syncHiddenAudioSelect(preserveValue = true) {
    const sel = document.getElementById('audioLangSelect');
    if (!sel) return;
    const prevValue = preserveValue ? sel.value : '';
    sel.replaceChildren();
    if (rawAudioTracks.length >= 2) {
      const autoOpt = document.createElement('option');
      autoOpt.value = '';
      autoOpt.textContent = t('js.audio_lang_auto', 'Otomatik (Orijinal)');
      sel.append(autoOpt);
      const origSuffix = t('js.audio_lang_original_tag', 'Orijinal');
      for (const tr of rawAudioTracks) {
        const opt = document.createElement('option');
        opt.value = tr.lang;
        opt.textContent = tr.is_original ? `${tr.label || tr.lang} · ${origSuffix}` : (tr.label || tr.lang);
        sel.append(opt);
      }
      sel.value = prevValue && [...sel.options].some((o) => o.value === prevValue) ? prevValue : '';
    }
  }

  function bindAudioLangPicker() {
    if (audioBound) return;
    const sel = document.getElementById('audioLangSelect');
    const trigger = document.getElementById('audioLangTrigger');
    const bar = document.getElementById('audioTrackBar');
    if (!sel || !trigger) return;
    audioBound = true;

    const owner = {
      id: 'audioLangSelect',
      selectEl: sel,
      triggerEl: trigger,
      labelEl: document.getElementById('audioTrackLabel'),
      hostEl: bar,
      align: 'right',
      searchable: true,
      compactWidth: false,
      emptyKey: 'js.audio_lang_no_match',
      emptyFallback: 'Eşleşen ses dili bulunamadı.',
      isBlocked: () => rawAudioTracks.length < 2 || Boolean(bar?.hidden),
      getTitle: () => t('index.audio_language', 'Ses dili'),
      getCountText: () => (rawAudioTracks.length >= 2 ? formatTrackCount(rawAudioTracks.length) : ''),
      getTotalCount: () => rawAudioTracks.length + 1,
      getItems: () => {
        buildEnrichedAudioTracks();
        const autoLabel = t('js.audio_lang_auto', 'Otomatik (Orijinal)');
        const origTag = t('js.audio_lang_original_tag', 'Orijinal');
        const origTrack = enrichedAudioTracks.find((item) => item.isOriginal);
        const autoItem = {
          value: '',
          isAuto: true,
          dividerAfter: true,
          label: autoLabel,
          subtitle: '',
          badge: '',
          origTag: '',
          haystack: foldSearch([autoLabel, 'auto automatic otomatik original orijinal default', origTrack ? origTrack.haystack : ''].join(' ')),
        };
        const trackItems = enrichedAudioTracks.map((tr) => ({
          value: tr.lang,
          flagLang: tr.lang,
          label: tr.nativeLabel,
          subtitle: tr.subtitle,
          badge: tr.code,
          origTag: tr.isOriginal ? origTag : '',
          haystack: tr.haystack,
        }));
        return [autoItem, ...trackItems];
      },
      refresh: () => {
        buildEnrichedAudioTracks();
        syncHiddenAudioSelect(true);
      },
      syncTrigger: () => {
        const labelEl = document.getElementById('audioLangTriggerLabel');
        const flagSlot = document.getElementById('audioLangTriggerFlag');
        const origEl = document.getElementById('audioLangTriggerOrig');
        const codeEl = document.getElementById('audioLangTriggerCode');
        const countEl = document.getElementById('audioTrackCount');
        const fieldset = document.getElementById('qualitySettings');
        const count = rawAudioTracks.length;
        if (countEl) {
          countEl.textContent = count >= 2 ? formatTrackCount(count) : '';
          countEl.hidden = count < 2;
        }
        const val = sel.value || '';
        const match = val ? enrichedAudioTracks.find((item) => item.lang === val) : null;
        if (match) {
          if (flagSlot) {
            flagSlot.replaceChildren(createLangFlagNode(match.lang));
            flagSlot.hidden = false;
          }
          if (labelEl) labelEl.textContent = match.nativeLabel;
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
          if (flagSlot) {
            flagSlot.replaceChildren();
            flagSlot.hidden = true;
          }
          if (labelEl) labelEl.textContent = t('js.audio_lang_auto', 'Otomatik (Orijinal)');
          if (origEl) { origEl.textContent = ''; origEl.hidden = true; }
          if (codeEl) { codeEl.textContent = ''; codeEl.hidden = true; }
          trigger.classList.remove('is-custom');
        }
        trigger.disabled = Boolean(sel.disabled || bar?.hidden || fieldset?.disabled || count < 2);
      },
    };
    register(owner);
    owner.syncTrigger();
  }

  /* --- 5. Progressive Enhancement for ALL #downloadTuning Selects --- */
  function enhancePowerSelect(selectId, config) {
    const sel = document.getElementById(selectId);
    if (!sel || sel.dataset.glassEnhanced === '1') return;
    sel.dataset.glassEnhanced = '1';

    const field = sel.closest('.power-field');
    const labelEl = field?.querySelector(`label[for="${selectId}"]`) || field?.querySelector('label') || null;
    const triggerId = `${selectId}Trigger`;
    if (labelEl) {
      if (!labelEl.id) labelEl.id = `${selectId}Label`;
      labelEl.setAttribute('for', triggerId);
    }

    sel.classList.add('sr-only');
    sel.tabIndex = -1;
    sel.setAttribute('aria-hidden', 'true');

    const trigger = document.createElement('button');
    trigger.id = triggerId;
    trigger.type = 'button';
    trigger.className = 'audio-lang-trigger glass-select-trigger';
    trigger.setAttribute('aria-haspopup', 'listbox');
    trigger.setAttribute('aria-expanded', 'false');
    trigger.setAttribute('aria-controls', 'audioLangListbox');

    const main = document.createElement('span');
    main.className = 'audio-lang-trigger-main';

    const flagSlot = document.createElement('span');
    flagSlot.className = 'glass-flag-slot';
    flagSlot.setAttribute('aria-hidden', 'true');
    flagSlot.hidden = true;

    const labelSpan = document.createElement('span');
    labelSpan.id = `${triggerId}Text`;
    labelSpan.className = 'audio-lang-trigger-label';

    const badgeSpan = document.createElement('span');
    badgeSpan.className = 'audio-lang-trigger-code';
    badgeSpan.hidden = true;

    main.append(flagSlot, labelSpan, badgeSpan);

    const chev = createSvg('0 0 24 24', 15, 15, 'audio-lang-chevron', [
      { d: 'm7 10 5 5 5-5' },
    ]);

    trigger.append(main, chev);
    if (labelEl?.id) {
      trigger.setAttribute('aria-labelledby', `${labelEl.id} ${labelSpan.id}`);
    }
    sel.after(trigger);

    const owner = {
      id: selectId,
      selectEl: sel,
      triggerEl: trigger,
      labelEl,
      hostEl: field,
      align: 'left',
      searchable: Boolean(config.searchable),
      compactWidth: !config.searchable,
      emptyKey: config.emptyKey || 'js.lang_no_match',
      emptyFallback: config.emptyFallback || 'Eşleşen dil bulunamadı.',
      isBlocked: () => sel.options.length === 0,
      getTitle: () => labelEl?.textContent?.trim() || config.fallbackTitle || '',
      getCountText: () => (config.showCount && sel.options.length >= 2 ? formatTrackCount(sel.options.length) : ''),
      getTotalCount: () => sel.options.length,
      getItems: () => Array.from(sel.options).map((opt) => config.mapOption(opt)),
      syncTrigger: () => {
        const fieldset = document.getElementById('qualitySettings');
        const activeOpt = sel.selectedOptions?.[0] || sel.options[0] || null;
        if (!activeOpt) {
          flagSlot.replaceChildren();
          flagSlot.hidden = true;
          labelSpan.textContent = '';
          badgeSpan.textContent = '';
          badgeSpan.hidden = true;
          trigger.disabled = true;
          trigger.classList.remove('is-custom');
          return;
        }
        const info = config.mapOption(activeOpt);
        if (info.flagLang !== undefined) {
          flagSlot.replaceChildren(createLangFlagNode(info.flagLang));
          flagSlot.hidden = false;
        } else {
          flagSlot.replaceChildren();
          flagSlot.hidden = true;
        }
        labelSpan.textContent = info.triggerLabel || info.label;
        if (info.badge) {
          badgeSpan.textContent = info.badge;
          badgeSpan.hidden = false;
        } else {
          badgeSpan.textContent = '';
          badgeSpan.hidden = true;
        }
        const isDefaultVal = config.defaultValue !== undefined && activeOpt.value === config.defaultValue;
        trigger.classList.toggle('is-custom', !isDefaultVal && Boolean(activeOpt.value));
        trigger.disabled = Boolean(sel.disabled || fieldset?.disabled || sel.options.length === 0);
      },
    };
    register(owner);
    owner.syncTrigger();
  }

  function bindAllPowerSelects() {
    bindAudioLangPicker();

    // 1. Output format (#clipFormatSelect): MP4 / GIF / WebP
    enhancePowerSelect('clipFormatSelect', {
      searchable: false,
      defaultValue: 'mp4',
      fallbackTitle: 'Çıktı biçimi',
      mapOption: (opt) => {
        const raw = (opt.textContent || '').trim();
        const badgeMap = { mp4: 'MP4', gif: 'GIF', webp: 'WEBP' };
        const badge = badgeMap[opt.value] || String(opt.value || '').toUpperCase();
        const parts = raw.split(/\s*·\s*/);
        const detail = parts.length >= 2 ? parts.slice(1).join(' · ') : raw;
        const parenMatch = detail.match(/^(.+?)\s*\(([^)]+)\)$/);
        const label = parenMatch ? parenMatch[1].trim() : detail;
        const subtitle = parenMatch ? parenMatch[2].trim() : '';
        return {
          value: opt.value,
          disabled: Boolean(opt.disabled),
          label,
          triggerLabel: label || detail || raw,
          subtitle,
          badge,
          haystack: foldSearch(`${raw} ${badge} ${opt.value}`),
        };
      },
    });

    // 2. Subtitle mode (#subtitleModeSelect): None / Embed MP4 / SRT / VTT
    enhancePowerSelect('subtitleModeSelect', {
      searchable: false,
      defaultValue: 'none',
      fallbackTitle: 'Altyazı',
      mapOption: (opt) => {
        const raw = (opt.textContent || '').trim();
        const badgeMap = { none: '', embed: 'MP4', srt: 'SRT', vtt: 'VTT' };
        const badge = Object.prototype.hasOwnProperty.call(badgeMap, opt.value) ? badgeMap[opt.value] : '';
        const cleanLabel = opt.value === 'embed' ? raw.replace(/\s*\(MP4\)\s*$/i, '').trim() || raw : raw;
        return {
          value: opt.value,
          disabled: Boolean(opt.disabled),
          iconKind: opt.value === 'none' ? 'off' : '',
          label: cleanLabel,
          triggerLabel: cleanLabel,
          subtitle: '',
          badge,
          haystack: foldSearch(`${raw} ${badge} ${opt.value}`),
        };
      },
    });

    // 3. Subtitle language (#subtitleLangSelect): Full searchable picker with SVG Country Flags!
    enhancePowerSelect('subtitleLangSelect', {
      searchable: true,
      showCount: true,
      fallbackTitle: 'Altyazı dili',
      emptyKey: 'js.lang_no_match',
      emptyFallback: 'Eşleşen dil bulunamadı.',
      mapOption: (opt) => {
        const lang = String(opt.value || '').trim();
        const uiLang = getUiLang();
        const uiLocale = getUiBcp47();
        const rawName = (opt.dataset.langName || '').trim()
          || (opt.textContent || '').replace(/\s*\([^)]+\)\s*$/, '').trim()
          || lang;
        const uiName = resolveLocalizedName(lang, uiLocale) || resolveLocalizedName(lang, uiLang);
        const enName = uiLang === 'en' ? uiName : resolveLocalizedName(lang, 'en');
        const label = (rawName && rawName.toLowerCase() !== lang.toLowerCase()) ? rawName : (uiName || rawName || lang);
        const subtitle = uiName && uiName.trim().toLowerCase() !== label.trim().toLowerCase() ? uiName : '';
        return {
          value: lang,
          disabled: Boolean(opt.disabled),
          flagLang: lang,
          label,
          triggerLabel: label,
          subtitle,
          badge: lang.toUpperCase(),
          haystack: foldSearch([label, rawName, uiName, enName, lang, lang.replace(/[-_]/g, ' ')].join(' ')),
        };
      },
    });

    // 4. Audio format (#audioFormatSelect): MP3 / M4A / OPUS / FLAC
    enhancePowerSelect('audioFormatSelect', {
      searchable: false,
      defaultValue: 'mp3',
      fallbackTitle: 'Ses biçimi',
      mapOption: (opt) => {
        const raw = (opt.textContent || '').trim();
        const parts = raw.split(/\s*·\s*/);
        const label = parts[0] || raw;
        const rest = parts.length >= 2 ? parts.slice(1).join(' · ') : '';
        const isCodecBadge = opt.value === 'm4a';
        return {
          value: opt.value,
          disabled: Boolean(opt.disabled),
          label,
          triggerLabel: isCodecBadge ? label : raw,
          subtitle: isCodecBadge ? '' : rest,
          badge: isCodecBadge ? (rest || 'AAC') : '',
          haystack: foldSearch(`${raw} ${opt.value}`),
        };
      },
    });
  }

  function setAudioTracks(tracks, initialLang = '') {
    bindAllPowerSelects();
    rawAudioTracks = Array.isArray(tracks)
      ? tracks
          .filter((tr) => tr && tr.lang)
          .map((tr) => ({
            lang: String(tr.lang).trim(),
            label: String(tr.label || tr.lang).trim(),
            is_original: Boolean(tr.is_original),
            is_default: Boolean(tr.is_default),
          }))
      : [];
    buildEnrichedAudioTracks();
    syncHiddenAudioSelect(false);
    const sel = document.getElementById('audioLangSelect');
    if (sel) {
      sel.value = initialLang && [...sel.options].some((o) => o.value === initialLang) ? initialLang : '';
    }
    syncAll();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', bindAllPowerSelects, { once: true });
  } else {
    bindAllPowerSelects();
  }

  return { setAudioTracks, close, refreshAll, syncAll, bindAllPowerSelects, createLangFlagNode };
})();

function setAudioLangTracks(tracks, initialLang = '') {
  glassSelectHub.setAudioTracks(tracks, initialLang);
}
function closeAudioLangPicker(restoreFocus = false) {
  glassSelectHub.close(restoreFocus);
}
function refreshAudioLangPicker() {
  glassSelectHub.refreshAll();
}
function syncAudioLangPickerState() {
  glassSelectHub.syncAll();
}

window.closeAudioLangPicker = closeAudioLangPicker;
window.refreshAudioLangPicker = refreshAudioLangPicker;
window.syncAudioLangPickerState = syncAudioLangPickerState;
