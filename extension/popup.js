const BASE_URL = 'https://video.ardakaratas.com.tr/indir';
const API_BASE = BASE_URL + '/api/';
const $ = (id) => document.getElementById(id);

let sessionToken = '';
let currentJobId = null;
let currentJob = null;
let inspectedJob = null;
let outputMode = 'video';
let pollTimer = null;
let generation = 0;
let activeTabInfo = null;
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
    chrome.runtime.sendMessage(payload, (res) => {
      resolve(res || {});
    });
  });
}

async function refreshToken() {
  const res = await sendBg({ type: 'AKIS_GET_TOKEN' });
  sessionToken = res.token || '';
  return sessionToken;
}

async function api(path, body) {
  await refreshToken();
  const headers = {
    'X-Akis-Client': 'chrome-extension'
  };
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
  if (!bytes) return 'Boyut bilinmiyor';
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
  if (job.eta && job.phase === 'download') {
    parts.push('~' + durationLabel(job.eta));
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

async function startInspect({ url, autoMode = null, autoQuality = null } = {}) {
  const raw = (url || $('url').value || '').trim();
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
  $('statusText').textContent = autoQuality ? 'Video hazırlanıyor…' : 'Video bilgileri alınıyor…';
  $('transferDetails').textContent = '';
  setProgress(null);

  try {
    const payload = { url: normalized.url };
    if (autoQuality !== null) {
      payload.mode = autoMode || 'video';
      payload.quality = autoQuality;
    }
    const res = await api('inspect', payload);
    if (token !== generation) return;
    currentJobId = res.id;
    $('cancelButton').disabled = false;
    if (autoQuality !== null) {
      await sendBg({
        type: 'AKIS_TRACK_JOB',
        jobId: currentJobId,
        tabId: activeTabInfo?.tabId || null,
        autoDownload: true
      });
    }
    pollJob(token, autoQuality !== null);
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
  $('chosenQuality').textContent = qualityLabel({ quality, mode });
  setProgress(null);

  const body = { quality, mode };
  const customName = $('customFilename').value.trim();
  if (customName) {
    body.download_name = customName;
  }

  try {
    await api(`jobs/${currentJobId}/download`, body);
    if (token !== generation) return;
    await sendBg({
      type: 'AKIS_TRACK_JOB',
      jobId: currentJobId,
      tabId: activeTabInfo?.tabId || null,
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
      $('busy').hidden = true;
      $('cancelButton').hidden = true;
      $('audioMode').disabled = job.audio_available === false;
      $('formatControls').hidden = job.audio_available === false;
      renderQualities(job.qualities || []);
      $('qualitySettings').hidden = false;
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
      if (shouldAutoDownload && !autoTriggeredIds.has(currentJobId)) {
        autoTriggeredIds.add(currentJobId);
        await sendBg({ type: 'AKIS_DOWNLOAD_FILE', jobId: currentJobId });
      }
      loadQueue();
      return;
    }

    if (job.status === 'cancelled') {
      $('busy').hidden = true;
      $('cancelButton').hidden = true;
      $('chosenQuality').textContent = 'İşlem iptal edildi.';
      loadQueue();
      return;
    }

    if (job.status === 'error') {
      $('busy').hidden = true;
      $('cancelButton').hidden = true;
      showMessage(job.error || 'Video hazırlanamadı.');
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
    pollTimer = setTimeout(() => pollJob(token, shouldAutoDownload), 700);
  } catch (err) {
    if (token !== generation) return;
    $('busy').hidden = true;
    showMessage(err.message);
  }
}

async function loadQueue() {
  try {
    const res = await api('jobs');
    const items = (res.items || []).filter((j) => j.id !== currentJobId).slice(0, 4);
    if (!items.length) {
      $('queueSection').hidden = true;
      return;
    }
    $('queueSection').hidden = false;
    $('queueCount').textContent = String(items.length);
    $('queueList').replaceChildren(
      ...items.map((item) => {
        const row = document.createElement('div');
        row.className = 'queue-item';
        const copy = document.createElement('div');
        copy.className = 'queue-item-copy';
        const title = document.createElement('div');
        title.className = 'queue-item-title';
        title.textContent = item.title || item.url || 'Video işlemi';
        const sub = document.createElement('div');
        sub.className = 'queue-item-sub';
        const statusMap = {
          queued: 'Sırada bekliyor',
          inspecting: 'İnceleniyor…',
          ready: 'Kalite seçimi bekliyor',
          downloading: `Hazırlanıyor ${typeof item.progress === 'number' ? '%' + Math.round(item.progress) : ''}`,
          complete: 'Hazır · ' + (item.mode === 'audio' ? 'MP3' : 'MP4'),
          error: 'Hata oluştu',
          cancelled: 'İptal edildi'
        };
        sub.textContent = `${item.platform || ''} · ${statusMap[item.status] || item.status}`;
        copy.append(title, sub);
        row.append(copy);

        if (item.status === 'complete') {
          const dlBtn = document.createElement('button');
          dlBtn.type = 'button';
          dlBtn.className = 'quiet';
          dlBtn.textContent = 'İndir';
          dlBtn.addEventListener('click', () => {
            sendBg({ type: 'AKIS_DOWNLOAD_FILE', jobId: item.id });
          });
          row.append(dlBtn);
        } else if (item.status === 'ready') {
          const pickBtn = document.createElement('button');
          pickBtn.type = 'button';
          pickBtn.className = 'quiet';
          pickBtn.textContent = 'Seç';
          pickBtn.addEventListener('click', () => {
            currentJobId = item.id;
            $('result').hidden = false;
            pollJob(++generation, false);
          });
          row.append(pickBtn);
        }
        return row;
      })
    );
  } catch {
    $('queueSection').hidden = true;
  }
}

async function detectActiveTab() {
  try {
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    if (!tab || !tab.url) return;
    const info = normalizeVideoUrl(tab.url);
    if (!info) {
      $('activeTabCard').hidden = true;
      return;
    }
    activeTabInfo = { ...info, tabId: tab.id, title: tab.title || info.url };
    $('activeTabBadge').textContent = `${info.platform} · Aktif Sekme`;
    $('activeTabTitle').textContent = (tab.title || info.url).replace(/\s*[-|]\s*(YouTube|X|TikTok|Instagram).*$/i, '');
    $('activeTabCard').hidden = false;
    $('url').value = info.url;
    updateDetectedPlatformBadge();
    startInspect({ url: info.url });
  } catch {
    $('activeTabCard').hidden = true;
  }
}

function showAuth(authenticated) {
  $('loginSection').hidden = authenticated;
  $('panelSection').hidden = !authenticated;
  $('openHistoryBtn').hidden = !authenticated;
  $('openSettingsBtn').hidden = !authenticated;
  $('logoutButton').hidden = !authenticated;
  if (authenticated) {
    detectActiveTab();
    loadQueue();
  } else {
    $('email').focus();
  }
}

// Event Listeners
$('openWebBtn').addEventListener('click', () => {
  chrome.tabs.create({ url: BASE_URL + '/' });
});

$('openHistoryBtn').addEventListener('click', () => {
  chrome.tabs.create({ url: BASE_URL + '/gecmis' });
});

$('openSettingsBtn').addEventListener('click', () => {
  chrome.tabs.create({ url: BASE_URL + '/ayarlar' });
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
  try {
    const text = (await navigator.clipboard.readText()).trim();
    if (!text) {
      showMessage('Panoda bağlantı bulunamadı.');
      return;
    }
    $('url').value = text;
    updateDetectedPlatformBadge();
    startInspect({ url: text });
  } catch {
    showMessage('Panoya erişilemedi. Ctrl+V ile yapıştırabilirsin.');
  }
});

$('quickMp4Btn').addEventListener('click', () => {
  if (!activeTabInfo) return;
  startInspect({ url: activeTabInfo.url, autoMode: 'video', autoQuality: 'best' });
});

$('quickMp3Btn').addEventListener('click', () => {
  if (!activeTabInfo) return;
  startInspect({ url: activeTabInfo.url, autoMode: 'audio', autoQuality: 320 });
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

$('refreshQueueBtn').addEventListener('click', () => loadQueue());

$('thumbnail').addEventListener('error', () => {
  $('thumbnail').hidden = true;
});

chrome.storage.local.get(['inPageButton'], (res) => {
  $('inPageToggle').checked = res.inPageButton !== false;
});

$('inPageToggle').addEventListener('change', () => {
  chrome.storage.local.set({ inPageButton: $('inPageToggle').checked });
});

// Initialize popup
api('session')
  .then((res) => showAuth(Boolean(res.authenticated)))
  .catch(() => {
    showAuth(false);
    showMessage('Akış sunucusuna bağlanılamadı.');
  });
