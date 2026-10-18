const BASE_URL = 'https://video.ardakaratas.com.tr/indir';
const API_BASE = BASE_URL + '/api/';
const $ = (id) => document.getElementById(id);

let sessionToken = '';
let currentJobId = null;
let inspectedJob = null;
let outputMode = 'video';
let pollTimer = null;
let generation = 0;
let activeTabId = null;
let autoTriggeredIds = new Set();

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

function sendBg(payload) {
  return new Promise((resolve) => {
    chrome.runtime.sendMessage(payload, (res) => resolve(res || {}));
  });
}

async function refreshToken() {
  const res = await sendBg({ type: 'AKIS_GET_TOKEN' });
  sessionToken = res.token || '';
  return sessionToken;
}

async function api(path, body) {
  await refreshToken();
  const headers = { 'X-Akis-Client': 'chrome-extension' };
  if (sessionToken) {
    headers['X-Akis-Session'] = sessionToken;
  }
  if (body !== undefined) {
    headers['Content-Type'] = 'application/json';
  }
  const response = await fetch(API_BASE + path, {
    method: body === undefined ? 'GET' : 'POST',
    headers,
    body: body === undefined ? undefined : JSON.stringify(body),
    credentials: 'include'
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    if (response.status === 401 && path !== 'login') {
      showAuth(false);
    }
    const err = new Error(data.error || 'İşlem tamamlanamadı. Tekrar dene.');
    err.status = response.status;
    throw err;
  }
  return data;
}

function showMessage(text = '') {
  $('message').textContent = text;
  $('message').hidden = !text;
}

function setProgress(value = null) {
  const known = typeof value === 'number' && Number.isFinite(value);
  $('progressTrack').classList.toggle('indeterminate', !known);
  if (!known) {
    $('percent').textContent = '';
    $('progressFill').style.transform = 'scaleX(0)';
    return;
  }
  const bounded = Math.max(0, Math.min(100, value));
  $('percent').textContent = Math.round(bounded) + '%';
  $('progressFill').style.transform = 'scaleX(' + (bounded / 100) + ')';
}

function durationLabel(seconds) {
  if (!seconds) return '';
  const total = Math.round(seconds);
  return `${Math.floor(total / 60)} dk ${total % 60} sn`;
}

function sizeLabel(bytes) {
  if (!bytes) return '—';
  const unit = bytes < 1048576 ? ' KB' : ' MB';
  const val = bytes / (bytes < 1048576 ? 1024 : 1048576);
  return '≈ ' + new Intl.NumberFormat('tr-TR', { maximumFractionDigits: 1 }).format(val) + unit;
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
  const phaseMap = {
    download: 'İndiriliyor',
    merge: 'Birleştiriliyor',
    convert: 'Dönüştürülüyor',
    verify: 'Kontrol ediliyor',
    retry: 'Yeniden deneniyor'
  };
  const parts = phaseMap[job.phase] ? [phaseMap[job.phase]] : [];
  if (job.downloaded_bytes) {
    parts.push(
      (job.downloaded_bytes / 1048576).toFixed(1) +
      (job.total_bytes ? ' / ' + (job.total_bytes / 1048576).toFixed(1) : '') +
      ' MB'
    );
  }
  if (job.speed) {
    parts.push((job.speed / 1048576).toFixed(1) + ' MB/sn');
  }
  return parts.join(' · ');
}

function updateDetectedPlatformBadge() {
  const info = normalizeVideoUrl($('url').value);
  if (info) {
    $('detectedPlatform').textContent = info.platform;
    $('detectedPlatform').hidden = false;
  } else {
    $('detectedPlatform').hidden = true;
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
      const title = document.createElement('strong');
      title.textContent =
        outputMode === 'audio'
          ? `${height} kbps`
          : height === 'best'
            ? 'Kaynak'
            : `${height}p`;
      const sub = document.createElement('span');
      sub.className = 'quality-size';
      const bytes = inspectedJob?.estimates?.[outputMode]?.[String(height)];
      sub.textContent = sizeLabel(bytes);
      btn.append(title, sub);
      btn.addEventListener('click', () => startDownload(height, outputMode));
      return btn;
    })
  );
}

async function startInspect(urlOverride) {
  const raw = (urlOverride || $('url').value || '').trim();
  const normalized = normalizeVideoUrl(raw);
  if (!normalized) {
    showMessage('Geçerli bir YouTube, X, TikTok veya Instagram video bağlantısı gir.');
    return;
  }
  $('url').value = normalized.url;
  updateDetectedPlatformBadge();
  showMessage('');
  clearTimeout(pollTimer);
  const token = ++generation;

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
    currentJobId = res.id;
    $('cancelButton').disabled = false;
    pollJob(token, false);
  } catch (err) {
    if (token !== generation) return;
    $('busy').hidden = true;
    showMessage(err.message);
  }
}

async function startDownload(quality, mode = outputMode) {
  if (!currentJobId) return;
  const token = ++generation;
  showMessage('');
  $('qualitySettings').hidden = true;
  $('busy').hidden = false;
  $('cancelButton').hidden = false;
  $('cancelButton').disabled = false;
  $('statusText').textContent = mode === 'audio' ? 'MP3 hazırlanıyor…' : 'Video hazırlanıyor…';
  setProgress(null);

  try {
    await api(`jobs/${currentJobId}/download`, { quality, mode });
    if (token !== generation) return;
    await sendBg({
      type: 'AKIS_TRACK_JOB',
      jobId: currentJobId,
      tabId: activeTabId,
      autoDownload: true
    });
    pollJob(token, true);
  } catch (err) {
    if (token !== generation) return;
    $('busy').hidden = true;
    $('qualitySettings').hidden = false;
    showMessage(err.message);
  }
}

async function pollJob(token, shouldAutoDownload = false) {
  if (token !== generation || !currentJobId) return;
  try {
    const job = await api(`jobs/${currentJobId}`);
    if (token !== generation) return;
    $('retryButton').hidden = !['error', 'cancelled'].includes(job.status);
    $('transferDetails').textContent = transferDetails(job);

    if (job.title) {
      $('video').hidden = false;
      $('title').textContent = job.title;
      const metaParts = [job.platform, durationLabel(job.duration), qualityLabel(job)].filter(Boolean);
      $('metaSub').textContent = metaParts.join(' · ');
      if (job.thumbnail && /^https:\/\//.test(job.thumbnail)) {
        if ($('thumbnail').getAttribute('src') !== job.thumbnail) {
          $('thumbnail').src = job.thumbnail;
        }
        $('thumbnail').hidden = false;
      } else {
        $('thumbnail').hidden = true;
      }
    }

    if (job.status === 'ready' && !job.auto_prepare) {
      inspectedJob = job;
      $('busy').hidden = true;
      $('cancelButton').hidden = true;
      $('audioMode').disabled = job.audio_available === false;
      $('formatControls').hidden = job.audio_available === false;
      renderQualities(job.qualities || []);
      $('qualitySettings').hidden = false;
      return;
    }

    if (job.status === 'complete') {
      $('busy').hidden = true;
      $('cancelButton').hidden = true;
      $('qualitySettings').hidden = true;
      $('completed').hidden = false;
      $('size').textContent =
        'Hazır · ' + ((job.size || 0) / 1048576).toFixed(1) + ' MB (' + (job.mode === 'audio' ? 'MP3' : 'MP4') + ')';
      if (shouldAutoDownload && !autoTriggeredIds.has(currentJobId)) {
        autoTriggeredIds.add(currentJobId);
        await sendBg({ type: 'AKIS_DOWNLOAD_FILE', jobId: currentJobId });
      }
      return;
    }

    if (job.status === 'cancelled') {
      $('busy').hidden = true;
      $('cancelButton').hidden = true;
      $('metaSub').textContent = 'İşlem iptal edildi.';
      return;
    }

    if (job.status === 'error') {
      $('busy').hidden = true;
      $('cancelButton').hidden = true;
      showMessage(job.error || 'Video hazırlanamadı.');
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
    pollTimer = setTimeout(() => pollJob(token, shouldAutoDownload), job.status === 'inspecting' ? 250 : 380);
  } catch (err) {
    if (token !== generation) return;
    $('busy').hidden = true;
    showMessage(err.message);
  }
}

async function readClipboardText() {
  if (navigator.clipboard && navigator.clipboard.readText) {
    try {
      const txt = await navigator.clipboard.readText();
      if (txt) return txt.trim();
    } catch {
      // Fallback to execCommand('paste')
    }
  }
  const area = document.createElement('textarea');
  area.style.position = 'fixed';
  area.style.opacity = '0';
  document.body.appendChild(area);
  area.focus();
  document.execCommand('paste');
  const val = area.value.trim();
  area.remove();
  return val;
}

async function detectActiveTab() {
  try {
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    if (!tab || !tab.url) return;
    activeTabId = tab.id;
    const info = normalizeVideoUrl(tab.url);
    if (!info) return;
    $('url').value = info.url;
    updateDetectedPlatformBadge();
    startInspect(info.url);
  } catch {
    // Ignore
  }
}

function showAuth(authenticated) {
  $('loginSection').hidden = authenticated;
  $('panelSection').hidden = !authenticated;
  $('extFooter').hidden = !authenticated;
  if (authenticated) {
    detectActiveTab();
  } else {
    $('email').focus();
  }
}

$('openWebBtn').addEventListener('click', () => {
  chrome.tabs.create({ url: BASE_URL + '/' });
});

$('loginForm').addEventListener('submit', async (e) => {
  e.preventDefault();
  showMessage('');
  $('loginButton').disabled = true;
  try {
    const remember = $('remember').checked;
    const res = await api('login', {
      email: $('email').value.trim(),
      password: $('password').value,
      remember
    });
    $('password').value = '';
    if (res.session_token) {
      sessionToken = res.session_token;
      await sendBg({ type: 'AKIS_SET_TOKEN', token: res.session_token, remember });
    }
    showAuth(true);
  } catch (err) {
    showMessage(err.message);
  } finally {
    $('loginButton').disabled = false;
  }
});

$('logoutButton').addEventListener('click', async () => {
  try {
    await api('logout', {});
  } catch {
    // Ignore
  }
  await sendBg({ type: 'AKIS_CLEAR_TOKEN' });
  sessionToken = '';
  showAuth(false);
});

$('url').addEventListener('input', () => {
  updateDetectedPlatformBadge();
});

$('linkForm').addEventListener('submit', (e) => {
  e.preventDefault();
  startInspect();
});

$('pasteButton').addEventListener('click', async () => {
  showMessage('');
  const text = await readClipboardText();
  if (!text) {
    showMessage('Panoda bir bağlantı bulunamadı.');
    $('url').focus();
    return;
  }
  $('url').value = text;
  updateDetectedPlatformBadge();
  startInspect(text);
});

$('formatControls').addEventListener('change', (e) => {
  if (e.target.name === 'outputType') {
    outputMode = e.target.value;
    if (inspectedJob) {
      renderQualities(inspectedJob.qualities || []);
    }
  }
});

$('downloadFileBtn').addEventListener('click', () => {
  if (!currentJobId) return;
  sendBg({ type: 'AKIS_DOWNLOAD_FILE', jobId: currentJobId });
});

$('cancelButton').addEventListener('click', async () => {
  if (!currentJobId) return;
  $('cancelButton').disabled = true;
  try {
    await api(`jobs/${currentJobId}/cancel`, {});
    clearTimeout(pollTimer);
    pollJob(generation, false);
  } catch (err) {
    showMessage(err.message);
    $('cancelButton').disabled = false;
  }
});

$('retryButton').addEventListener('click', async () => {
  if (!currentJobId) return;
  $('retryButton').disabled = true;
  try {
    await api(`jobs/${currentJobId}/retry`, {});
    showMessage('');
    $('retryButton').hidden = true;
    $('busy').hidden = false;
    pollJob(++generation, true);
  } catch (err) {
    showMessage(err.message);
  } finally {
    $('retryButton').disabled = false;
  }
});

$('thumbnail').addEventListener('error', () => {
  $('thumbnail').hidden = true;
});

chrome.storage.local.get(['inPageButton'], (res) => {
  $('inPageToggle').checked = res.inPageButton !== false;
});

$('inPageToggle').addEventListener('change', () => {
  chrome.storage.local.set({ inPageButton: $('inPageToggle').checked });
});

api('session')
  .then((res) => showAuth(Boolean(res.authenticated)))
  .catch(() => {
    showAuth(false);
    showMessage('Akış sunucusuna bağlanılamadı.');
  });
