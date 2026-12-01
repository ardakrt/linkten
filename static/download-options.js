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
