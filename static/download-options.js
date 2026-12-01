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
    hint.textContent = 'Favorin';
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
  input.placeholder = 'Boş bırakırsan video adı kullanılır';
  input.value = job.download_name || '';
  label.htmlFor = input.id;
  label.textContent = 'Dosya adı';
  box.append(label, input);
  return box;
}
function readDownloadOptions(container) {
  return Object.fromEntries([...container.querySelectorAll('[data-option]')].map(input => [input.dataset.option, input.value.trim()]));
}
function syncPowerOptionVisibility(mode, job) {
  const isAudio = mode === 'audio';
  const isYouTube = job?.platform === 'YouTube';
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
    if (embedOpt) embedOpt.disabled = isAudio;
    if (isAudio && subModeSel.value === 'embed') subModeSel.value = 'none';
    const showLang = subModeSel.value !== 'none' && Boolean(subLangSel && subLangSel.options.length);
    if (subLangField) subLangField.hidden = !showLang;
    if (subLangSel) subLangSel.disabled = subModeSel.value === 'none';
  }
}
function configurePowerOptions(job, mode) {
  const chWrap = document.getElementById('chapterWrap');
  const chList = document.getElementById('chapterList');
  const clipStartEl = document.getElementById('clipStart');
  const clipEndEl = document.getElementById('clipEnd');
  if (clipStartEl) clipStartEl.value = job?.clip_start ?? '';
  if (clipEndEl) {
    clipEndEl.value = job?.clip_end ?? '';
    if (job?.duration) clipEndEl.max = String(Math.ceil(job.duration));
    else clipEndEl.removeAttribute('max');
  }
  if (chWrap && chList) {
    const chapters = Array.isArray(job?.chapters) ? job.chapters : [];
    chList.replaceChildren();
    chWrap.hidden = !chapters.length;
    chapters.forEach((ch, idx) => {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'chapter-chip';
      btn.dataset.chapterIndex = String(idx);
      btn.dataset.start = String(ch.start_time ?? 0);
      btn.dataset.end = String(ch.end_time ?? 0);
      const s = Math.floor(Number(ch.start_time || 0));
      const e = Math.ceil(Number(ch.end_time || 0));
      btn.textContent = `${ch.title || 'Bölüm ' + (idx + 1)} (${Math.floor(s / 60)}:${String(s % 60).padStart(2, '0')}–${Math.floor(e / 60)}:${String(e % 60).padStart(2, '0')})`;
      btn.addEventListener('click', () => {
        if (clipStartEl) clipStartEl.value = String(ch.start_time ?? 0);
        if (clipEndEl) clipEndEl.value = String(ch.end_time ?? 0);
        for (const chip of chList.children) chip.setAttribute('aria-pressed', 'false');
        btn.setAttribute('aria-pressed', 'true');
      });
      chList.append(btn);
    });
  }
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
    if (!subs.length) {
      const fallback = document.createElement('option');
      fallback.value = 'tr';
      fallback.textContent = 'Türkçe (tr)';
      subLangSel.append(fallback);
    }
    subModeSel.value = job?.subtitle_mode || 'none';
    if (job?.subtitle_lang && [...subLangSel.options].some(o => o.value === job.subtitle_lang)) {
      subLangSel.value = job.subtitle_lang;
    }
    if (subsControls) subsControls.hidden = Boolean(job?.photo_post);
  }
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
      ? (secondaryVal ? secondaryVal + ' kbps' : 'Tercihim yok')
      : (secondaryVal === 'best' ? 'Kaynak kalitesi' : secondaryVal ? secondaryVal + 'p' : 'Tercihim yok');
    secondaryToggle.hidden = false;
    secondaryToggle.textContent = showSecondary
      ? (isVideo ? 'Ses kalitesi ayarını gizle' : 'Video kalitesi ayarını gizle')
      : (isVideo ? 'Ses kalitesi tercihi · ' + secondaryLabel : 'Video kalitesi tercihi · ' + secondaryLabel);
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
          if (notice) { notice.textContent = 'Tercihlerin hesabına kaydedildi.'; notice.dataset.state = 'saved'; }
        })
        .catch(error => {
          if (notice) { notice.textContent = error?.message || 'Tercihlerin hesabına kaydedilemedi.'; notice.dataset.state = 'error'; }
        });
      return;
    }
    if (notice) {
      notice.textContent = localSaved ? 'Tercihlerin bu tarayıcıda kaydedildi.' : 'Tarayıcı tercihleri kaydetmeye izin vermedi.';
      notice.dataset.state = localSaved ? 'saved' : 'error';
    }
  });
}
