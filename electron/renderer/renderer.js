const $ = (id) => document.getElementById(id);
const desktop = window.akisDesktop;

let authenticated = false;
let registering = false;
let currentView = 'panel';
let jobId = null;
let currentJob = null;
let inspectedJob = null;
let outputMode = 'video';
let pollTimer = null;
let inputTimer = null;
let generation = 0;
let desktopConfig = {
  downloadDir: '',
  autoSaveToFolder: true,
  clipboardWatch: true,
  closeToTray: true,
  alwaysOnTop: false
};
const savedFilesByJob = new Map();
const autoSavingJobs = new Set();
let pendingClipboardUrl = '';

// Theme handling
const THEME_KEY = 'akis-theme';
const FAVORITE_KEYS = {
  mode: 'akis-favorite-mode',
  video: 'akis-favorite-video-quality',
  audio: 'akis-favorite-audio-quality'
};

function applyTheme(pref) {
  const effective =
    pref === 'light' || pref === 'dark'
      ? pref
      : window.matchMedia('(prefers-color-scheme: light)').matches
        ? 'light'
        : 'dark';
  document.documentElement.dataset.theme = effective;
  document.documentElement.dataset.themePreference = pref;
}

function initTheme() {
  const stored = localStorage.getItem(THEME_KEY) || 'dark';
  applyTheme(stored);
  const radio = document.querySelector(`input[name="appearance"][value="${stored}"]`);
  if (radio) radio.checked = true;
}

initTheme();

function normalizeVideoUrl(raw) {
  if (!raw || typeof raw !== 'string') return null;
  try {
    const u = new URL(raw.trim());
    if (u.protocol !== 'https:') return null;
    const host = u.hostname.toLowerCase();
    const path = u.pathname.replace(/\/+$/, '');

    if (host === 'youtu.be') {
      const m = path.match(/^\/([A-Za-z0-9_-]{11})$/);
      return m ? { url: `https://youtu.be/${m[1]}`, platform: 'YouTube' } : null;
    }
    if (['youtube.com', 'www.youtube.com', 'm.youtube.com', 'music.youtube.com'].includes(host)) {
      const v = u.searchParams.get('v') || '';
      if (path === '/watch' && /^[A-Za-z0-9_-]{11}$/.test(v)) {
        return { url: `https://www.youtube.com/watch?v=${v}`, platform: 'YouTube' };
      }
      const sm = path.match(/^\/(shorts|embed)\/([A-Za-z0-9_-]{11})$/);
      return sm ? { url: `https://www.youtube.com/${sm[1]}/${sm[2]}`, platform: 'YouTube' } : null;
    }
    if (['x.com', 'www.x.com', 'twitter.com', 'www.twitter.com', 'mobile.twitter.com'].includes(host)) {
      const xm = path.match(/^\/((?:[^/]+\/status|i\/(?:web\/)?status)\/\d+(?:\/video\/\d+)?)/);
      return xm ? { url: `https://x.com/${xm[1]}`, platform: 'X' } : null;
    }
    if (['instagram.com', 'www.instagram.com'].includes(host)) {
      const im = path.match(/^\/(p|reel|reels|tv)\/([A-Za-z0-9_-]+)/);
      return im ? { url: `https://www.instagram.com/${im[1]}/${im[2]}/`, platform: 'Instagram' } : null;
    }
    if (['tiktok.com', 'www.tiktok.com', 'm.tiktok.com'].includes(host)) {
      const tm = path.match(/^(\/@[\w.-]+\/video\/\d+|\/t\/[A-Za-z0-9_-]+)/);
      return tm ? { url: `https://www.tiktok.com${tm[1]}`, platform: 'TikTok' } : null;
    }
    if (['vm.tiktok.com', 'vt.tiktok.com'].includes(host)) {
      const vm = path.match(/^\/([A-Za-z0-9_-]+)$/);
      return vm ? { url: `https://${host}/${vm[1]}`, platform: 'TikTok' } : null;
    }
    return null;
  } catch {
    return null;
  }
}

async function api(path, body) {
  const res = await desktop.api(path, body);
  if (!res.ok) {
    if (res.status === 401 && path !== 'login') {
      showAuth(false);
    }
    const err = new Error(res.error || 'İşlem tamamlanamadı.');
    err.status = res.status;
    throw err;
  }
  return res.data;
}

function message(text = '') {
  $('message').textContent = text;
  $('message').hidden = !text;
}

function switchView(view) {
  if (!authenticated) return;
  currentView = view;
  message('');
  $('viewPanel').hidden = view !== 'panel';
  $('viewHistory').hidden = view !== 'history';
  $('viewSettings').hidden = view !== 'settings';
  document.querySelectorAll('.nav-tab').forEach((btn) => {
    btn.classList.toggle('is-active', btn.dataset.view === view);
  });
  if (view === 'history') {
    loadHistory(true);
  } else if (view === 'settings') {
    loadSettingsView();
  } else if (view === 'panel') {
    loadQueue();
  }
}

function showAuth(isAuth) {
  authenticated = isAuth;
  document.body.classList.toggle('authenticated', isAuth);
  $('login').hidden = isAuth;
  $('desktopNav').hidden = !isAuth;
  $('openFolderQuickBtn').hidden = !isAuth;
  $('logoutTopBtn').hidden = !isAuth;
  if (!isAuth) {
    $('viewPanel').hidden = true;
    $('viewHistory').hidden = true;
    $('viewSettings').hidden = true;
    $('email').focus();
  } else {
    switchView('panel');
  }
}

// Window Controls
$('winMinBtn').addEventListener('click', () => desktop.windowAction('minimize'));
$('winMaxBtn').addEventListener('click', () => desktop.windowAction('toggle-maximize'));
$('winCloseBtn').addEventListener('click', () => desktop.windowAction('close'));
$('openFolderQuickBtn').addEventListener('click', () => desktop.openFolder());
$('brandHome').addEventListener('click', (e) => {
  e.preventDefault();
  if (authenticated) switchView('panel');
});

document.querySelectorAll('.nav-tab').forEach((btn) => {
  btn.addEventListener('click', () => switchView(btn.dataset.view));
});
document.querySelectorAll('[data-nav="panel"]').forEach((btn) => {
  btn.addEventListener('click', () => switchView('panel'));
});

// Login & Register
function setAuthMode(create) {
  registering = create;
  message('');
  $('authNotice').hidden = true;
  $('authTitle').textContent = create ? 'Üyeliğini oluştur.' : 'Tekrar hoş geldin.';
  $('authIntro').textContent = create
    ? 'Kayıt ol; yönetici onayından sonra videolarını hazırlamaya başla.'
    : 'Videolarını hazırlamak için e-posta adresin ve şifrenle giriş yap.';
  $('confirmGroup').hidden = !create;
  $('confirmPassword').required = create;
  $('rememberGroup').hidden = create;
  $('approvalHint').hidden = !create;
  $('loginButton').firstChild.textContent = create ? 'Üyelik oluştur ' : 'Giriş yap ';
  $('authSwitchHint').textContent = create ? 'Zaten üye misin?' : 'Hesabın yok mu?';
  $('authSwitch').textContent = create ? 'Giriş yap' : 'Üyelik oluştur';
}

$('authSwitch').addEventListener('click', () => {
  setAuthMode(!registering);
  $('email').focus();
});

$('loginForm').addEventListener('submit', async (e) => {
  e.preventDefault();
  message('');
  $('authNotice').hidden = true;
  if (registering && $('password').value !== $('confirmPassword').value) {
    message('Şifreler eşleşmiyor. Tekrar kontrol et.');
    return;
  }
  $('loginButton').disabled = true;
  try {
    const res = await api(registering ? 'register' : 'login', {
      email: $('email').value.trim(),
      password: $('password').value,
      remember: $('remember').checked
    });
    $('password').value = '';
    $('confirmPassword').value = '';
    if (registering) {
      setAuthMode(false);
      $('authNotice').textContent = res.message;
      $('authNotice').hidden = false;
    } else {
      showAuth(true);
    }
  } catch (err) {
    message(err.message);
  } finally {
    $('loginButton').disabled = false;
  }
});

$('logoutTopBtn').addEventListener('click', async () => {
  try {
    await api('logout', {});
  } catch {
    // Ignore
  }
  showAuth(false);
});

// Downloader Helpers
function durationLabel(seconds) {
  if (!seconds) return '';
  const total = Math.round(seconds);
  return `${Math.floor(total / 60)} dk ${total % 60} sn`;
}

function sizeLabel(value) {
  if (!value) return 'Boyut bilinmiyor';
  const unit = value < 1048576 ? ' KB' : ' MB';
  const num = value / (value < 1048576 ? 1024 : 1048576);
  return '≈ ' + new Intl.NumberFormat('tr-TR', { maximumFractionDigits: 1 }).format(num) + unit;
}

function qualityLabel(item) {
  if (!item || item.quality === undefined || item.quality === null) return '';
  return item.mode === 'audio'
    ? `MP3 · ${item.quality} kbps`
    : item.quality === 'best'
      ? 'Kaynak kalitesi'
      : `${item.quality}p`;
}

function transferDetails(job) {
  const phase = {
    download: 'İndiriliyor',
    merge: 'Ses ve video birleştiriliyor',
    convert: 'Dosya dönüştürülüyor',
    verify: 'Dosya kontrol ediliyor',
    retry: 'Bağlantı kesildi · otomatik yeniden deneniyor'
  }[job.phase];
  const parts = phase ? [phase] : [];
  if (job.downloaded_bytes) {
    parts.push(
      (job.downloaded_bytes / 1048576).toFixed(1) +
      (job.total_bytes ? ' / ' + (job.total_bytes / 1048576).toFixed(1) : '') +
      ' MB'
    );
  }
  if (job.speed) parts.push((job.speed / 1048576).toFixed(1) + ' MB/sn');
  if (job.eta && job.phase === 'download') parts.push('yaklaşık ' + durationLabel(job.eta) + ' kaldı');
  return parts.join(' · ');
}

function setProgress(value = null) {
  const known = typeof value === 'number' && Number.isFinite(value);
  $('progressTrack').classList.toggle('indeterminate', !known);
  if (!known) {
    $('percent').textContent = '';
    $('progressFill').style.transform = 'scaleX(0)';
    desktop.setTaskbarProgress(-1);
    return;
  }
  const bounded = Math.max(0, Math.min(100, value));
  $('percent').textContent = Math.round(bounded) + '%';
  $('progressFill').style.transform = 'scaleX(' + bounded / 100 + ')';
  desktop.setTaskbarProgress(bounded / 100);
}

function updateDetectedPlatform() {
  const info = normalizeVideoUrl($('url').value);
  if (info) {
    $('detectedPlatform').textContent = info.platform;
    $('detectedPlatform').hidden = false;
  } else {
    $('detectedPlatform').hidden = true;
  }
}

function preferredMode(job) {
  if (job && job.audio_available === false) return 'video';
  const stored = localStorage.getItem(FAVORITE_KEYS.mode);
  return stored === 'audio' ? 'audio' : 'video';
}

function markFavorite(button, height, mode) {
  const fav = localStorage.getItem(mode === 'audio' ? FAVORITE_KEYS.audio : FAVORITE_KEYS.video);
  if (fav && String(height) === fav) {
    button.classList.add('is-favorite');
    const badge = document.createElement('span');
    badge.className = 'favorite-pill';
    badge.textContent = 'Favorin';
    button.append(badge);
  }
}

function renderQualities(values) {
  const heights = [...new Set((values || []).filter((v) => typeof v === 'number'))].sort((a, b) => b - a);
  const options = outputMode === 'audio' ? [320, 192, 128] : ['best', ...heights];
  $('qualityOptions').replaceChildren(
    ...options.map((height) => {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'quality-option';
      const strong = document.createElement('strong');
      strong.textContent =
        outputMode === 'audio'
          ? `${height} kbps`
          : height === 'best'
            ? 'Kaynak kalitesi'
            : `${height}p`;
      btn.append(strong);
      markFavorite(btn, height, outputMode);
      const bytes = inspectedJob?.estimates?.[outputMode]?.[String(height)];
      const est = document.createElement('span');
      est.className = 'quality-size';
      est.textContent = sizeLabel(bytes);
      btn.append(est);
      btn.addEventListener('click', () => prepareDownload(height));
      return btn;
    })
  );
}

$('formatControls').addEventListener('change', (e) => {
  if (e.target.name === 'outputType' && inspectedJob) {
    outputMode = e.target.value;
    renderQualities(inspectedJob.qualities || []);
  }
});

async function startInspect(urlOverride) {
  const raw = (urlOverride || $('url').value || '').trim();
  const normalized = normalizeVideoUrl(raw);
  if (!normalized) {
    message('Geçerli bir YouTube, X, TikTok veya Instagram bağlantısı gir.');
    return;
  }
  $('url').value = normalized.url;
  updateDetectedPlatform();
  $('clipboardBanner').hidden = true;
  message('');
  clearTimeout(pollTimer);
  const token = ++generation;

  $('fileOptions').open = false;
  $('customDownloadName').value = '';
  $('result').hidden = false;
  $('busy').hidden = false;
  $('video').hidden = true;
  $('completed').hidden = true;
  $('qualitySettings').hidden = true;
  $('retryButton').hidden = true;
  $('cancelButton').hidden = false;
  $('cancelButton').disabled = true;
  $('statusText').textContent = 'Video bilgileri alınıyor…';
  $('transferDetails').textContent = '';
  setProgress(null);

  try {
    const res = await api('inspect', { url: normalized.url });
    if (token !== generation) return;
    jobId = res.id;
    $('cancelButton').disabled = false;
    pollJob(token);
    loadQueue();
  } catch (err) {
    if (token !== generation) return;
    $('busy').hidden = true;
    message(err.message);
  }
}

async function prepareDownload(quality) {
  if (!jobId) return;
  const token = ++generation;
  message('');
  $('qualitySettings').hidden = true;
  $('busy').hidden = false;
  $('cancelButton').hidden = false;
  $('cancelButton').disabled = false;
  $('chosenQuality').textContent = qualityLabel({ quality, mode: outputMode });
  $('statusText').textContent = outputMode === 'audio' ? 'MP3 hazırlanıyor…' : 'Video hazırlanıyor…';
  setProgress(null);

  const payload = { quality, mode: outputMode };
  const customName = $('customDownloadName').value.trim();
  if (customName) payload.download_name = customName;

  try {
    await api(`jobs/${jobId}/download`, payload);
    if (token !== generation) return;
    pollJob(token);
  } catch (err) {
    if (token !== generation) return;
    $('busy').hidden = true;
    $('qualitySettings').hidden = false;
    message(err.message);
  }
}

async function triggerLocalSave(targetJob) {
  if (!targetJob || !targetJob.id) return;
  const id = targetJob.id;
  if (autoSavingJobs.has(id)) return;
  autoSavingJobs.add(id);

  $('saveFileBtn').disabled = true;
  $('completedTitle').textContent = 'Bilgisayara kaydediliyor…';

  try {
    const ext = targetJob.mode === 'audio' ? 'mp3' : 'mp4';
    const title = targetJob.download_name || targetJob.title || 'video';
    const res = await desktop.downloadFile({ jobId: id, title, ext });
    if (!res.ok) throw new Error(res.error);
    savedFilesByJob.set(id, res.filePath);
    if (jobId === id) {
      $('completedTitle').textContent = `İndirme klasörüne kaydedildi (${res.fileName})`;
      $('showInFolderBtn').hidden = false;
      $('openSavedFileBtn').hidden = false;
    }
  } catch (err) {
    if (jobId === id) {
      $('completedTitle').textContent = 'Dosyan hazır.';
      message(err.message);
    }
  } finally {
    autoSavingJobs.delete(id);
    $('saveFileBtn').disabled = false;
  }
}

async function pollJob(token) {
  if (token !== generation || !jobId) return;
  try {
    const job = await api(`jobs/${jobId}`);
    if (token !== generation) return;
    currentJob = job;
    $('retryButton').hidden = !['error', 'cancelled'].includes(job.status);
    $('transferDetails').textContent = transferDetails(job);

    if (job.title) {
      $('video').hidden = false;
      $('title').textContent = job.title;
      $('platform').textContent = job.platform || '';
      $('duration').textContent = durationLabel(job.duration);
      if (job.thumbnail && /^https:\/\//.test(job.thumbnail)) {
        if ($('thumbnail').getAttribute('src') !== job.thumbnail) {
          $('thumbnail').src = job.thumbnail;
        }
        $('thumbnail').hidden = false;
      } else {
        $('thumbnail').hidden = true;
      }
    }

    $('chosenQuality').textContent = qualityLabel(job);

    if (job.status === 'ready' && !job.auto_prepare) {
      inspectedJob = job;
      outputMode = preferredMode(job);
      const radio = document.querySelector(`input[name="outputType"][value="${outputMode}"]`);
      if (radio) radio.checked = true;
      $('audioMode').disabled = job.audio_available === false;
      $('formatControls').hidden = job.audio_available === false;
      renderQualities(job.qualities || []);
      $('busy').hidden = true;
      $('cancelButton').hidden = true;
      $('qualitySettings').hidden = false;
      desktop.setTaskbarProgress(-1);
      loadQueue();
      return;
    }

    if (job.status === 'complete') {
      $('busy').hidden = true;
      $('cancelButton').hidden = true;
      $('qualitySettings').hidden = true;
      $('completed').hidden = false;
      $('size').textContent =
        ((job.size || 0) / 1048576).toFixed(1) + ' MB · ' + (job.mode === 'audio' ? 'MP3' : 'MP4');
      desktop.setTaskbarProgress(-1);

      const existingPath = savedFilesByJob.get(jobId);
      if (existingPath) {
        $('completedTitle').textContent = 'İndirme klasörüne kaydedildi.';
        $('showInFolderBtn').hidden = false;
        $('openSavedFileBtn').hidden = false;
      } else {
        $('completedTitle').textContent = 'Dosyan hazır.';
        $('showInFolderBtn').hidden = true;
        $('openSavedFileBtn').hidden = true;
        if (desktopConfig.autoSaveToFolder) {
          triggerLocalSave(job);
        }
      }
      loadQueue();
      return;
    }

    if (job.status === 'cancelled') {
      $('busy').hidden = true;
      $('cancelButton').hidden = true;
      $('chosenQuality').textContent = 'İşlem iptal edildi.';
      desktop.setTaskbarProgress(-1);
      loadQueue();
      return;
    }

    if (job.status === 'error') {
      $('busy').hidden = true;
      $('cancelButton').hidden = true;
      message(job.error || 'Video hazırlanamadı.');
      desktop.setTaskbarProgress(-1);
      loadQueue();
      return;
    }

    $('statusText').textContent =
      job.status === 'cancelling'
        ? 'İptal ediliyor…'
        : job.status === 'queued'
          ? 'Sırada bekliyor…'
          : job.status === 'inspecting'
            ? 'Video bilgileri alınıyor…'
            : 'Video hazırlanıyor…';
    setProgress(job.status === 'downloading' ? job.progress : null);
    pollTimer = setTimeout(() => pollJob(token), 650);
  } catch (err) {
    if (token !== generation) return;
    $('busy').hidden = true;
    desktop.setTaskbarProgress(-1);
    message(err.message);
  }
}

$('url').addEventListener('input', () => {
  clearTimeout(inputTimer);
  updateDetectedPlatform();
  const info = normalizeVideoUrl($('url').value);
  if (info) {
    inputTimer = setTimeout(() => startInspect(info.url), 400);
  }
});

$('linkForm').addEventListener('submit', (e) => {
  e.preventDefault();
  clearTimeout(inputTimer);
  startInspect();
});

$('pasteButton').addEventListener('click', async () => {
  const text = (await desktop.readClipboard()).trim();
  if (!text) {
    message('Panoda bir bağlantı yok.');
    return;
  }
  $('url').value = text;
  updateDetectedPlatform();
  startInspect(text);
});

$('saveFileBtn').addEventListener('click', () => {
  if (currentJob) triggerLocalSave(currentJob);
});

$('showInFolderBtn').addEventListener('click', () => {
  const saved = savedFilesByJob.get(jobId);
  desktop.openFolder(saved);
});

$('openSavedFileBtn').addEventListener('click', () => {
  const saved = savedFilesByJob.get(jobId);
  if (saved) desktop.openFile(saved);
});

$('cancelButton').addEventListener('click', async () => {
  if (!jobId) return;
  $('cancelButton').disabled = true;
  try {
    await api(`jobs/${jobId}/cancel`, {});
    clearTimeout(pollTimer);
    pollJob(generation);
  } catch (err) {
    message(err.message);
    $('cancelButton').disabled = false;
  }
});

$('retryButton').addEventListener('click', async () => {
  if (!jobId) return;
  $('retryButton').disabled = true;
  try {
    await api(`jobs/${jobId}/retry`, {});
    message('');
    $('retryButton').hidden = true;
    $('busy').hidden = false;
    pollJob(++generation);
  } catch (err) {
    message(err.message);
  } finally {
    $('retryButton').disabled = false;
  }
});

// Batch & Queue
$('batchForm').addEventListener('submit', async (e) => {
  e.preventDefault();
  const lines = $('batchUrls')
    .value.split(/\r?\n/)
    .map((s) => s.trim())
    .filter(Boolean);
  if (!lines.length) return;
  const normalized = lines.map((l) => normalizeVideoUrl(l)?.url).filter(Boolean);
  if (normalized.length !== lines.length || normalized.length > 10) {
    message('Listedeki tüm bağlantılar geçerli YouTube, X, TikTok veya Instagram bağlantısı olmalı (en fazla 10).');
    return;
  }
  $('batchSubmitBtn').disabled = true;
  try {
    await api('batch', { urls: normalized });
    $('batchUrls').value = '';
    $('batchComposer').open = false;
    loadQueue();
  } catch (err) {
    message(err.message);
  } finally {
    $('batchSubmitBtn').disabled = false;
  }
});

async function loadQueue() {
  try {
    const res = await api('jobs');
    const items = (res.items || []).filter((j) => j.id !== jobId);
    if (!items.length) {
      $('batchQueue').hidden = true;
      return;
    }
    $('batchQueue').hidden = false;
    $('listCount').textContent = String(items.length);

    const activeItems = items.filter((j) => ['queued', 'inspecting', 'downloading', 'ready'].includes(j.status));
    const finishedItems = items.filter((j) => ['complete', 'error', 'cancelled'].includes(j.status));

    $('otherCount').textContent = String(activeItems.length);
    $('previousCount').textContent = String(finishedItems.length);
    $('cancelWaiting').hidden = !activeItems.some((j) => j.status === 'queued');
    $('clearFinished').hidden = !finishedItems.length;

    const renderQueueRow = (item) => {
      const row = document.createElement('div');
      row.className = 'history-row';
      const copy = document.createElement('div');
      copy.className = 'history-copy';
      const h2 = document.createElement('h2');
      h2.textContent = item.title || item.url || 'Video işlemi';
      const p = document.createElement('p');
      p.className = 'hint';
      const statusText = {
        queued: 'Sırada bekliyor',
        inspecting: 'Bilgiler alınıyor…',
        ready: 'Kalite seçimi bekliyor',
        downloading: `İndiriliyor ${typeof item.progress === 'number' ? '%' + Math.round(item.progress) : ''}`,
        complete: 'Hazır · ' + (item.mode === 'audio' ? 'MP3' : 'MP4'),
        error: item.error || 'Hata oluştu',
        cancelled: 'İptal edildi'
      }[item.status] || item.status;
      p.textContent = [item.platform, statusText].filter(Boolean).join(' · ');
      copy.append(h2, p);

      const actions = document.createElement('div');
      actions.className = 'history-actions';

      if (item.status === 'complete') {
        const dlBtn = document.createElement('button');
        dlBtn.type = 'button';
        dlBtn.className = 'quiet history-action';
        dlBtn.textContent = 'Bilgisayara kaydet';
        dlBtn.addEventListener('click', async () => {
          dlBtn.disabled = true;
          const ext = item.mode === 'audio' ? 'mp3' : 'mp4';
          const out = await desktop.downloadFile({
            jobId: item.id,
            title: item.download_name || item.title || 'video',
            ext
          });
          dlBtn.disabled = false;
          if (out.ok) {
            dlBtn.textContent = 'Klasörde göster';
            dlBtn.onclick = () => desktop.openFolder(out.filePath);
          }
        });
        actions.append(dlBtn);
      } else if (item.status === 'ready') {
        const pickBtn = document.createElement('button');
        pickBtn.type = 'button';
        pickBtn.className = 'quiet history-action';
        pickBtn.textContent = 'Kalite seç';
        pickBtn.addEventListener('click', () => {
          jobId = item.id;
          $('result').hidden = false;
          pollJob(++generation);
        });
        actions.append(pickBtn);
      }
      row.append(copy, actions);
      return row;
    };

    $('batchItems').replaceChildren(...activeItems.map(renderQueueRow));
    $('previousItems').replaceChildren(...finishedItems.map(renderQueueRow));
  } catch {
    // Ignore queue load errors
  }
}

$('queueRefresh').addEventListener('click', () => loadQueue());
$('cancelWaiting').addEventListener('click', async () => {
  await api('queue/cancel', {});
  loadQueue();
});
$('clearFinished').addEventListener('click', async () => {
  await api('queue/clear', {});
  loadQueue();
});

// Clipboard Watcher Banner
desktop.onClipboardVideo((info) => {
  if (!authenticated || !info || !info.url) return;
  if (info.forceInspect) {
    switchView('panel');
    $('url').value = info.url;
    updateDetectedPlatform();
    startInspect(info.url);
    return;
  }
  if ($('url').value.trim() === info.url) return;
  pendingClipboardUrl = info.url;
  $('clipboardBannerTitle').textContent = `Panoda ${info.platform} bağlantısı algılandı`;
  $('clipboardBannerUrl').textContent = info.url;
  $('clipboardBanner').hidden = false;
});

$('clipboardUseBtn').addEventListener('click', () => {
  if (!pendingClipboardUrl) return;
  const target = pendingClipboardUrl;
  pendingClipboardUrl = '';
  $('clipboardBanner').hidden = true;
  $('url').value = target;
  updateDetectedPlatform();
  startInspect(target);
});

$('clipboardDismissBtn').addEventListener('click', () => {
  $('clipboardBanner').hidden = true;
});

// Custom Monochrome Glass Dropdowns for History View
const FILTER_ICONS = {
  platform: '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="4" width="18" height="14" rx="3"/><path d="m10 8.5 5 2.5-5 2.5Z"/><path d="M8 21h8"/></svg>',
  calendar: '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="5" width="18" height="16" rx="3"/><path d="M16 3v4M8 3v4M3 10h18"/></svg>',
  kind: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 7h16M4 12h10M4 17h7"/><circle cx="17" cy="15" r="3"/></svg>'
};

const OPTION_ICONS = {
  YouTube: '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="2.5" y="5" width="19" height="14" rx="4"/><path d="m10 9.5 5 2.5-5 2.5Z"/></svg>',
  X: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 4l16 16M20 4 4 20"/></svg>',
  TikTok: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M14 4v10.5a3.5 3.5 0 1 1-2.5-3.35"/><path d="M14 4c1 2.5 3 4 5 4"/></svg>',
  Instagram: '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3.5" y="3.5" width="17" height="17" rx="5"/><circle cx="12" cy="12" r="4"/></svg>',
  video: '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="5" width="18" height="14" rx="3"/><path d="m10 9.5 5 2.5-5 2.5Z"/></svg>',
  audio: '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 17V6l10-2v11"/><circle cx="6.5" cy="17.5" r="2.5"/><circle cx="16.5" cy="15.5" r="2.5"/></svg>'
};

function setupGlassSelects() {
  document.querySelectorAll('.history-filters select').forEach((select) => {
    if (select.closest('.filter-select')) return;
    const wrapper = document.createElement('div');
    wrapper.className = 'filter-select';
    select.parentNode.insertBefore(wrapper, select);
    wrapper.appendChild(select);
    select.classList.add('filter-native');
    select.tabIndex = -1;

    const trigger = document.createElement('button');
    trigger.type = 'button';
    trigger.className = 'filter-trigger';
    trigger.setAttribute('aria-haspopup', 'listbox');
    trigger.setAttribute('aria-expanded', 'false');

    const iconSpan = document.createElement('span');
    iconSpan.className = 'filter-trigger-icon';
    iconSpan.innerHTML = FILTER_ICONS[select.dataset.icon] || FILTER_ICONS.kind;

    const labelSpan = document.createElement('span');
    labelSpan.className = 'filter-trigger-label';

    const chevronSpan = document.createElement('span');
    chevronSpan.className = 'filter-trigger-chevron';
    chevronSpan.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m6 9 6 6 6-6"/></svg>';

    trigger.append(iconSpan, labelSpan, chevronSpan);

    const menu = document.createElement('div');
    menu.className = 'filter-menu';
    menu.setAttribute('role', 'listbox');

    const syncUI = () => {
      const selectedOption = select.options[select.selectedIndex] || select.options[0];
      labelSpan.textContent = selectedOption ? selectedOption.textContent : '';
      wrapper.classList.toggle('is-filtered', select.value !== 'all');
      menu.querySelectorAll('.filter-option').forEach((btn) => {
        const active = btn.dataset.value === select.value;
        btn.classList.toggle('is-selected', active);
        btn.setAttribute('aria-selected', String(active));
      });
    };

    Array.from(select.options).forEach((opt) => {
      const item = document.createElement('button');
      item.type = 'button';
      item.className = 'filter-option';
      item.setAttribute('role', 'option');
      item.dataset.value = opt.value;

      const textWrap = document.createElement('span');
      textWrap.className = 'filter-option-label';
      if (OPTION_ICONS[opt.value]) {
        const optIcon = document.createElement('span');
        optIcon.className = 'filter-option-icon';
        optIcon.innerHTML = OPTION_ICONS[opt.value];
        textWrap.appendChild(optIcon);
      }
      const textNode = document.createElement('span');
      textNode.textContent = opt.textContent;
      textWrap.appendChild(textNode);

      const checkSpan = document.createElement('span');
      checkSpan.className = 'filter-option-check';
      checkSpan.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="m5 12.5 4.5 4.5L19 7.5"/></svg>';

      item.append(textWrap, checkSpan);
      item.addEventListener('click', () => {
        if (select.value !== opt.value) {
          select.value = opt.value;
          select.dispatchEvent(new Event('change', { bubbles: true }));
        }
        syncUI();
        wrapper.classList.remove('is-open');
        trigger.setAttribute('aria-expanded', 'false');
      });
      menu.appendChild(item);
    });

    trigger.addEventListener('click', (e) => {
      e.stopPropagation();
      const willOpen = !wrapper.classList.contains('is-open');
      document.querySelectorAll('.filter-select.is-open').forEach((el) => {
        el.classList.remove('is-open');
        el.querySelector('.filter-trigger')?.setAttribute('aria-expanded', 'false');
      });
      wrapper.classList.toggle('is-open', willOpen);
      trigger.setAttribute('aria-expanded', String(willOpen));
    });

    wrapper.append(trigger, menu);
    syncUI();
  });

  document.addEventListener('click', (e) => {
    if (!e.target.closest('.filter-select')) {
      document.querySelectorAll('.filter-select.is-open').forEach((el) => {
        el.classList.remove('is-open');
        el.querySelector('.filter-trigger')?.setAttribute('aria-expanded', 'false');
      });
    }
  });
}

setupGlassSelects();

// History Loading
let historyOffset = 0;
let historyTimer = null;

async function loadHistory(resetList = false) {
  if (resetList) {
    historyOffset = 0;
    $('historyList').replaceChildren();
  }
  $('historyNotice').textContent = 'Geçmiş yükleniyor…';
  try {
    const params = new URLSearchParams({
      offset: String(historyOffset),
      q: $('historySearch').value.trim(),
      platform: $('historyPlatform').value,
      period: $('historyPeriod').value,
      kind: $('historyKind').value,
      tz: String(-new Date().getTimezoneOffset())
    });
    const res = await api(`history?${params.toString()}`);
    const items = res.items || [];
    if (resetList && !items.length) {
      $('historyNotice').textContent = 'Henüz eşleşen bir indirme kaydı yok.';
      $('historyMore').hidden = true;
      return;
    }
    $('historyNotice').textContent = '';
    items.forEach((item) => {
      const row = document.createElement('article');
      row.className = 'history-row';
      if (item.thumbnail && /^https:\/\//.test(item.thumbnail)) {
        const img = document.createElement('img');
        img.src = item.thumbnail;
        img.alt = '';
        img.referrerPolicy = 'no-referrer';
        img.addEventListener('error', () => {
          img.hidden = true;
        });
        row.append(img);
      }
      const copy = document.createElement('div');
      copy.className = 'history-copy';
      const src = document.createElement('span');
      src.className = 'source';
      src.textContent = item.platform || '';
      const h2 = document.createElement('h2');
      h2.textContent = item.title || 'Video';
      const meta = document.createElement('p');
      meta.className = 'hint';
      const dateStr = item.downloaded_at
        ? new Intl.DateTimeFormat('tr-TR', { dateStyle: 'medium', timeStyle: 'short' }).format(
            new Date(item.downloaded_at * 1000)
          )
        : '';
      const sizeStr = item.size ? (item.size / 1048576).toFixed(1) + ' MB' : '';
      meta.textContent = [qualityLabel(item), sizeStr, dateStr].filter(Boolean).join(' · ');
      copy.append(src, h2, meta);

      const actions = document.createElement('div');
      actions.className = 'history-actions';
      const mainBtn = document.createElement('button');
      mainBtn.type = 'button';
      mainBtn.className = 'quiet history-action';
      mainBtn.textContent = item.available ? 'Bilgisayara kaydet' : 'Yeniden hazırla';
      mainBtn.addEventListener('click', async () => {
        mainBtn.disabled = true;
        try {
          if (item.available) {
            const ext = item.mode === 'audio' ? 'mp3' : 'mp4';
            const out = await desktop.downloadFile({
              jobId: item.job_id,
              title: item.download_name || item.title || 'video',
              ext
            });
            if (out.ok) {
              mainBtn.textContent = 'Klasörde göster';
              mainBtn.onclick = () => desktop.openFolder(out.filePath);
            }
          } else {
            const prep = await api(`history/${item.job_id}/prepare`, {});
            switchView('panel');
            jobId = prep.id;
            $('result').hidden = false;
            $('busy').hidden = false;
            pollJob(++generation);
          }
        } catch (err) {
          message(err.message);
        } finally {
          mainBtn.disabled = false;
        }
      });

      const delBtn = document.createElement('button');
      delBtn.type = 'button';
      delBtn.className = 'quiet history-action history-delete';
      delBtn.textContent = 'Sil';
      delBtn.addEventListener('click', async () => {
        await api('history/delete', { id: item.job_id });
        row.remove();
      });

      actions.append(mainBtn, delBtn);
      row.append(copy, actions);
      $('historyList').append(row);
    });
    historyOffset += items.length;
    $('historyMore').hidden = !res.has_more;
  } catch (err) {
    $('historyNotice').textContent = err.message;
  }
}

$('historyRefresh').addEventListener('click', () => loadHistory(true));
$('historyMore').addEventListener('click', () => loadHistory(false));
['historyPlatform', 'historyPeriod', 'historyKind'].forEach((id) => {
  $(id).addEventListener('change', () => loadHistory(true));
});
$('historySearch').addEventListener('input', () => {
  clearTimeout(historyTimer);
  historyTimer = setTimeout(() => loadHistory(true), 260);
});

// Settings View
async function loadSettingsView() {
  desktopConfig = await desktop.getConfig();
  $('downloadDirDisplay').textContent = desktopConfig.downloadDir;
  $('autoSaveToggle').checked = desktopConfig.autoSaveToFolder;
  $('clipboardWatchToggle').checked = desktopConfig.clipboardWatch;
  $('closeToTrayToggle').checked = desktopConfig.closeToTray;
  $('alwaysOnTopToggle').checked = desktopConfig.alwaysOnTop;

  // Favorite preferences
  const favMode = localStorage.getItem(FAVORITE_KEYS.mode) || 'video';
  const favVideo = localStorage.getItem(FAVORITE_KEYS.video) || '';
  const favAudio = localStorage.getItem(FAVORITE_KEYS.audio) || '';
  const modeRadio = document.querySelector(`input[name="favorite-mode"][value="${favMode}"]`);
  if (modeRadio) modeRadio.checked = true;
  const videoRadio = document.querySelector(`input[name="favorite-video"][value="${favVideo}"]`);
  if (videoRadio) videoRadio.checked = true;
  const audioRadio = document.querySelector(`input[name="favorite-audio"][value="${favAudio}"]`);
  if (audioRadio) audioRadio.checked = true;

  try {
    const [{ profile }, { items }] = await Promise.all([api('profile'), api('sessions')]);
    $('profileName').value = profile.name || '';
    $('profileHeading').textContent = profile.name || profile.email || 'Profilin';
    $('profileInitial').textContent = ((profile.name || profile.email || 'A').trim()[0] || 'A').toLocaleUpperCase('tr-TR');
    $('profileJoined').textContent = profile.email || '';

    $('sessionsList').replaceChildren(
      ...(items || []).map((s) => {
        const row = document.createElement('div');
        row.className = 'history-row';
        const copy = document.createElement('div');
        copy.className = 'history-copy';
        const h2 = document.createElement('h2');
        h2.textContent = (s.device || 'Oturum') + (s.current ? ' · Bu cihaz' : '');
        const p = document.createElement('p');
        p.className = 'hint';
        p.textContent = s.agent || '';
        copy.append(h2, p);

        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'quiet history-action';
        btn.textContent = s.current ? 'Çıkış yap' : 'Oturumu kapat';
        btn.addEventListener('click', async () => {
          const out = await api('sessions/revoke', { id: s.id });
          if (out.logged_out) showAuth(false);
          else loadSettingsView();
        });
        row.append(copy, btn);
        return row;
      })
    );
  } catch (err) {
    $('sessionsNotice').textContent = err.message;
  }
}

$('chooseFolderBtn').addEventListener('click', async () => {
  desktopConfig = await desktop.chooseFolder();
  $('downloadDirDisplay').textContent = desktopConfig.downloadDir;
});

$('openFolderBtn').addEventListener('click', () => desktop.openFolder());

['autoSaveToggle', 'clipboardWatchToggle', 'closeToTrayToggle', 'alwaysOnTopToggle'].forEach((id) => {
  $(id).addEventListener('change', async () => {
    desktopConfig = await desktop.updateConfig({
      autoSaveToFolder: $('autoSaveToggle').checked,
      clipboardWatch: $('clipboardWatchToggle').checked,
      closeToTray: $('closeToTrayToggle').checked,
      alwaysOnTop: $('alwaysOnTopToggle').checked
    });
  });
});

document.querySelectorAll('input[name="appearance"]').forEach((input) => {
  input.addEventListener('change', () => {
    localStorage.setItem(THEME_KEY, input.value);
    applyTheme(input.value);
  });
});

$('downloadPreferences').addEventListener('change', (e) => {
  const { name, value } = e.target;
  if (name === 'favorite-mode') localStorage.setItem(FAVORITE_KEYS.mode, value);
  else if (name === 'favorite-video') localStorage.setItem(FAVORITE_KEYS.video, value);
  else if (name === 'favorite-audio') localStorage.setItem(FAVORITE_KEYS.audio, value);
  $('favoriteNotice').textContent = 'Tercihin kaydedildi.';
});

$('profileForm').addEventListener('submit', async (e) => {
  e.preventDefault();
  try {
    const res = await api('profile', { action: 'name', name: $('profileName').value.trim() });
    $('profileHeading').textContent = res.profile.name || res.profile.email;
    $('profileNotice').textContent = 'Profil adı kaydedildi.';
  } catch (err) {
    $('profileNotice').textContent = err.message;
  }
});

$('thumbnail').addEventListener('error', () => {
  $('thumbnail').hidden = true;
});

// Startup
(async () => {
  desktopConfig = await desktop.getConfig();
  try {
    const res = await api('session');
    showAuth(Boolean(res.authenticated));
  } catch {
    showAuth(false);
    message('Akış sunucusuna erişilemiyor. İnternet bağlantını kontrol et.');
  }
})();
