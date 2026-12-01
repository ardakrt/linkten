const BASE_URL = 'https://linkten.app';
const API_BASE = BASE_URL + '/api/';
const $ = (id) => document.getElementById(id);

let sessionToken = '';
let currentJobId = null;
let inspectedJob = null;
let outputMode = 'video';
let pollTimer = null;
let generation = 0;
let activeTabId = null;
let selectedVideoIndex = 1;
let activeEntry = null;
let lastFailedJob = null;
const stage1AttemptedJobs = new Set();
const RECOVERABLE_CODES = new Set(['platform_blocked', 'login_required', 'rate_limit', 'region']);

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
    if (['facebook.com', 'www.facebook.com', 'm.facebook.com', 'mbasic.facebook.com', 'web.facebook.com'].includes(host)) {
      if (path === '/watch' || path === '/watch/') {
        const v = (u.searchParams.get('v') || '').trim();
        if (/^\d+$/.test(v)) return { url: `https://www.facebook.com/watch/?v=${v}`, platform: 'Facebook' };
      }
      if (path === '/permalink.php') {
        const storyId = (u.searchParams.get('story_fbid') || '').trim();
        const fbId = (u.searchParams.get('id') || '').trim();
        if (storyId && fbId) {
          return {
            url: `https://www.facebook.com/permalink.php?story_fbid=${encodeURIComponent(storyId)}&id=${encodeURIComponent(fbId)}`,
            platform: 'Facebook'
          };
        }
      }
      const fm = path.match(/^\/(?:share\/(?:[rvp]\/)?[A-Za-z0-9_.-]+|reel\/\d+|reels\/\d+|[^/]+\/(?:videos|posts)\/(?:[^/]+\/)?\d+|video\.php)/);
      return fm ? { url: `https://www.facebook.com${path}${u.search}`, platform: 'Facebook' } : null;
    }
    if (host === 'fb.watch' || host === 'www.fb.watch') {
      const fwm = path.match(/^\/([A-Za-z0-9_-]+)/);
      return fwm ? { url: `https://fb.watch/${fwm[1]}/`, platform: 'Facebook' } : null;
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
  const headers = { 'X-Linkten-Client': 'chrome-extension' };
  if (sessionToken) {
    headers['X-Linkten-Session'] = sessionToken;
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

function hideRecoveryCard() {
  const card = $('recoveryCard');
  if (!card) return;
  card.hidden = true;
  const streams = $('recoveryStreams');
  if (streams) {
    if (typeof streams.replaceChildren === 'function') streams.replaceChildren();
    streams.hidden = true;
  }
  const actions = $('recoveryActions');
  if (actions) actions.hidden = true;
}

function selectVideoEntry(index) {
  const entries = Array.isArray(inspectedJob?.video_entries) ? inspectedJob.video_entries : [];
  const chosen = entries.find((item) => item.index === index) || entries[0] || null;
  if (!chosen) return;
  selectedVideoIndex = chosen.index;
  activeEntry = chosen;
  const tabs = $('videoEntryTabs');
  if (tabs && typeof tabs.querySelectorAll === 'function') {
    for (const btn of tabs.querySelectorAll('.video-entry-tab')) {
      btn.classList.toggle('is-active', Number(btn.dataset.videoIndex) === selectedVideoIndex);
    }
  }
  if (chosen.title) $('title').textContent = chosen.title;
  const metaParts = [inspectedJob?.platform, durationLabel(chosen.duration ?? inspectedJob?.duration), qualityLabel(inspectedJob)].filter(Boolean);
  $('metaSub').textContent = metaParts.join(' · ');
  if (chosen.thumbnail && /^https:\/\//.test(chosen.thumbnail)) {
    if ($('thumbnail').getAttribute?.('src') !== chosen.thumbnail) $('thumbnail').src = chosen.thumbnail;
    $('thumbnail').hidden = false;
  }
  const hasAudio = chosen.audio_available !== false;
  if ($('audioMode')) $('audioMode').disabled = !hasAudio;
  if ($('formatControls')) $('formatControls').hidden = !hasAudio;
  if (!hasAudio && outputMode === 'audio') outputMode = 'video';
  renderQualities(chosen.qualities || inspectedJob?.qualities || [], chosen.estimates || inspectedJob?.estimates);
}

function renderVideoEntries(job) {
  const box = $('videoEntries');
  const tabs = $('videoEntryTabs');
  const entries = Array.isArray(job?.video_entries) ? job.video_entries : [];
  if (!box || !tabs || entries.length <= 1) {
    if (box) box.hidden = true;
    selectedVideoIndex = job?.selected_video || 1;
    activeEntry = null;
    return false;
  }
  selectedVideoIndex = entries.some((e) => e.index === job.selected_video) ? job.selected_video : entries[0].index;
  if ($('videoEntriesHint')) {
    $('videoEntriesHint').textContent = `${entries.length} video bulundu`;
  }
  if ($('queueAllVideosButton')) {
    $('queueAllVideosButton').hidden = false;
    $('queueAllVideosButton').disabled = false;
  }
  if (typeof tabs.replaceChildren === 'function') {
    tabs.replaceChildren(
      ...entries.map((entry, idx) => {
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'video-entry-tab';
        btn.dataset.videoIndex = String(entry.index);
        btn.textContent = `Video ${idx + 1}`;
        btn.addEventListener('click', () => selectVideoEntry(entry.index));
        return btn;
      })
    );
  }
  box.hidden = false;
  selectVideoEntry(selectedVideoIndex);
  return true;
}

function renderQualities(values, estimatesOverride = null) {
  const heights = [...new Set((values || []).filter((v) => typeof v === 'number'))].sort((a, b) => b - a);
  const options = outputMode === 'audio' ? [320, 192, 128] : ['best', ...heights];
  const estimateMap = estimatesOverride || activeEntry?.estimates || inspectedJob?.estimates;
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
      const bytes = estimateMap?.[outputMode]?.[String(height)];
      sub.textContent = sizeLabel(bytes);
      btn.append(title, sub);
      btn.addEventListener('click', () => startDownload(height, outputMode));
      return btn;
    })
  );
}

async function handleRecoverableError(job, token) {
  const card = $('recoveryCard');
  if (!card) {
    showMessage(job.error || 'Video hazırlanamadı.');
    return;
  }
  lastFailedJob = job;
  const streamsBox = $('recoveryStreams');
  const actionsBox = $('recoveryActions');
  const confirmBtn = $('recoveryConfirmCookiesBtn');
  if (streamsBox && typeof streamsBox.replaceChildren === 'function') {
    streamsBox.replaceChildren();
    streamsBox.hidden = true;
  }
  if (actionsBox) actionsBox.hidden = true;
  if (confirmBtn) confirmBtn.disabled = false;

  if (job.used_ephemeral_cookies) {
    $('recoveryTitle').textContent = 'Geçici oturumla da indirilemedi';
    $('recoveryDesc').textContent = job.error || 'Platform isteği yine reddetti. Başka bir bağlantı dene.';
    card.hidden = false;
    return;
  }

  let cap = null;
  if (!stage1AttemptedJobs.has(job.id) && activeTabId) {
    stage1AttemptedJobs.add(job.id);
    $('recoveryTitle').textContent = 'Sekmede doğrudan akış aranıyor…';
    $('recoveryDesc').textContent = 'Çerez paylaşmadan açık sekmedeki oynatılan video akışı kontrol ediliyor.';
    card.hidden = false;
    cap = await sendBg({
      type: 'AKIS_CAPTURE_TAB_MEDIA',
      tabId: activeTabId,
      url: job.url || $('url')?.value || '',
      platform: job.platform || ''
    }).catch(() => null);
    if (token !== generation) return;
  }

  const streams = Array.isArray(cap?.streams) ? cap.streams : [];
  if (streams.length > 0 && streamsBox && typeof streamsBox.replaceChildren === 'function') {
    $('recoveryTitle').textContent = 'Tarayıcıda oynatılan akış bulundu';
    $('recoveryDesc').textContent = 'Çerez göndermeden doğrudan bu sekmeden indirebilirsin. MP3 veya farklı işlem için tek seferlik oturum izni verebilirsin.';
    streamsBox.replaceChildren(
      ...streams.slice(0, 4).map((stream) => {
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'recovery-stream-btn';
        const left = document.createElement('span');
        const streamLabel = stream.label || stream.qualityLabel;
        left.textContent = streamLabel ? `Doğrudan indir (${streamLabel})` : 'Tarayıcıdan doğrudan MP4 indir';
        const right = document.createElement('span');
        right.className = 'hint';
        right.textContent = 'Çerezsiz';
        btn.append(left, right);
        btn.addEventListener('click', async () => {
          btn.disabled = true;
          try {
            const dl = await sendBg({
              type: 'AKIS_DOWNLOAD_DIRECT',
              url: stream.url,
              title: cap?.title || job.title || 'linkten-video'
            });
            if (!dl.ok) throw new Error(dl.error || 'Doğrudan indirme başlatılamadı.');
            $('recoveryDesc').textContent = 'Sekmeden doğrudan indiriliyor ✓';
            showMessage('');
          } catch (err) {
            showMessage(err.message);
          } finally {
            btn.disabled = false;
          }
        });
        return btn;
      })
    );
    streamsBox.hidden = false;
    if (actionsBox) actionsBox.hidden = false;
    card.hidden = false;
    return;
  }

  $('recoveryTitle').textContent = 'Doğrudan akış bulunamadı';
  $('recoveryDesc').textContent = 'Onaylarsan bu tarayıcıdaki aktif oturum çerezlerin tek seferlik okunur; sunucuda ve veritabanında saklanmaz, işlem bitince anında silinir.';
  if (actionsBox) actionsBox.hidden = false;
  card.hidden = false;
}

async function startInspect(urlOverride) {
  const raw = (urlOverride || $('url').value || '').trim();
  const normalized = normalizeVideoUrl(raw);
  if (!normalized) {
    showMessage('Geçerli bir YouTube, X, Instagram, TikTok veya Facebook video bağlantısı gir.');
    return;
  }
  $('url').value = normalized.url;
  updateDetectedPlatformBadge();
  showMessage('');
  hideRecoveryCard();
  clearTimeout(pollTimer);
  const token = ++generation;
  inspectedJob = null;
  activeEntry = null;
  selectedVideoIndex = 1;

  $('result').hidden = false;
  $('busy').hidden = false;
  $('video').hidden = true;
  $('completed').hidden = true;
  $('qualitySettings').hidden = true;
  if ($('videoEntries')) $('videoEntries').hidden = true;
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
    pollJob(token);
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
  hideRecoveryCard();
  if ($('videoEntries')) $('videoEntries').hidden = true;
  $('qualitySettings').hidden = true;
  $('busy').hidden = false;
  $('cancelButton').hidden = false;
  $('cancelButton').disabled = false;
  $('statusText').textContent = mode === 'audio' ? 'MP3 hazırlanıyor…' : 'Video hazırlanıyor…';
  setProgress(null);

  try {
    const payload = { quality, mode };
    if (inspectedJob?.video_entries?.length > 1) {
      payload.video_index = selectedVideoIndex;
    }
    await api(`jobs/${currentJobId}/download`, payload);
    if (token !== generation) return;
    await sendBg({
      type: 'AKIS_TRACK_JOB',
      jobId: currentJobId,
      tabId: activeTabId,
      autoDownload: true
    });
    pollJob(token);
  } catch (err) {
    if (token !== generation) return;
    $('busy').hidden = true;
    $('qualitySettings').hidden = false;
    showMessage(err.message);
  }
}

async function pollJob(token) {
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
      hideRecoveryCard();
      $('busy').hidden = true;
      $('cancelButton').hidden = true;
      const hasMultiple = renderVideoEntries(job);
      if (!hasMultiple) {
        $('audioMode').disabled = job.audio_available === false;
        $('formatControls').hidden = job.audio_available === false;
        renderQualities(job.qualities || []);
      }
      $('qualitySettings').hidden = false;
      return;
    }

    if (job.status === 'complete') {
      hideRecoveryCard();
      if ($('videoEntries')) $('videoEntries').hidden = true;
      $('busy').hidden = true;
      $('cancelButton').hidden = true;
      $('qualitySettings').hidden = true;
      $('completed').hidden = false;
      const isImage = job.media_type === 'image';
      const photoCount = Array.isArray(job.items) ? job.items.length : (job.image_count || 0);
      const mb = ((job.size || 0) / 1048576).toFixed(1);
      $('size').textContent = isImage
        ? `Hazır · ${photoCount || 1} fotoğraf · ${mb} MB (ZIP)`
        : `Hazır · ${mb} MB (${job.mode === 'audio' ? 'MP3' : 'MP4'})`;
      return;
    }

    if (job.status === 'cancelled') {
      hideRecoveryCard();
      $('busy').hidden = true;
      $('cancelButton').hidden = true;
      $('metaSub').textContent = 'İşlem iptal edildi.';
      return;
    }

    if (job.status === 'error') {
      $('busy').hidden = true;
      $('cancelButton').hidden = true;
      showMessage(job.error || 'Video hazırlanamadı.');
      if (RECOVERABLE_CODES.has(job.error_code)) {
        await handleRecoverableError(job, token);
      } else {
        hideRecoveryCard();
      }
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
    pollTimer = setTimeout(() => pollJob(token), job.status === 'inspecting' ? 250 : 380);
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
      renderQualities(activeEntry?.qualities || inspectedJob.qualities || [], activeEntry?.estimates || inspectedJob.estimates);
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
    pollJob(generation);
  } catch (err) {
    showMessage(err.message);
    $('cancelButton').disabled = false;
  }
});

$('queueAllVideosButton')?.addEventListener('click', async () => {
  const entries = Array.isArray(inspectedJob?.video_entries) ? inspectedJob.video_entries : [];
  if (entries.length <= 1) return;
  const remaining = entries.filter((entry) => entry.index !== selectedVideoIndex);
  const targets = remaining.length > 0 ? remaining : entries;
  const btn = $('queueAllVideosButton');
  btn.disabled = true;
  try {
    const res = await api('batch', {
      urls: targets.map((entry) => ({ url: inspectedJob.url, video_index: entry.index }))
    });
    const count = Array.isArray(res.items) ? res.items.length : targets.length;
    if ($('videoEntriesHint')) {
      $('videoEntriesHint').textContent = `${count} video sıraya eklendi`;
    }
  } catch (err) {
    showMessage(err.message);
    btn.disabled = false;
  }
});

$('recoveryConfirmCookiesBtn')?.addEventListener('click', async () => {
  if (!currentJobId) return;
  const btn = $('recoveryConfirmCookiesBtn');
  btn.disabled = true;
  const detected = normalizeVideoUrl($('url')?.value || '');
  const platform = lastFailedJob?.platform || detected?.platform || '';
  const shouldAutoDownload = Boolean(
    lastFailedJob?.auto_prepare || (lastFailedJob?.phase && lastFailedJob.phase !== 'inspect')
  );
  try {
    const res = await sendBg({
      type: 'AKIS_RETRY_WITH_COOKIES',
      jobId: currentJobId,
      platform,
      confirm: true,
      autoDownload: shouldAutoDownload,
      tabId: activeTabId,
      url: lastFailedJob?.url || $('url')?.value || ''
    });
    if (!res.ok) {
      throw new Error(res.error || 'Oturum izniyle yeniden denenemedi.');
    }
    showMessage('');
    hideRecoveryCard();
    $('retryButton').hidden = true;
    $('busy').hidden = false;
    $('cancelButton').hidden = false;
    $('cancelButton').disabled = false;
    $('statusText').textContent = 'Oturum izniyle yeniden deneniyor…';
    setProgress(null);
    pollJob(++generation);
  } catch (err) {
    showMessage(err.message);
    btn.disabled = false;
  }
});

$('retryButton').addEventListener('click', async () => {
  if (!currentJobId) return;
  $('retryButton').disabled = true;
  try {
    await api(`jobs/${currentJobId}/retry`, {});
    await sendBg({
      type: 'AKIS_TRACK_JOB',
      jobId: currentJobId,
      tabId: activeTabId,
      autoDownload: true
    });
    showMessage('');
    hideRecoveryCard();
    $('retryButton').hidden = true;
    $('busy').hidden = false;
    pollJob(++generation);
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
    showMessage('Linkten sunucusuna bağlanılamadı.');
  });
