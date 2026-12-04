const BASE_ORIGIN = 'https://linkten.app';
const BASE_URL = BASE_ORIGIN;
const API_BASE = BASE_URL + '/api/';
const COOKIE_NAME = 'video_auth';
const LEGACY_COOKIE_NAME = 'video_member';
const RECOVERABLE_CODES = new Set(['platform_blocked', 'login_required', 'rate_limit', 'region']);

const PLATFORM_COOKIE_DOMAINS = {
  YouTube: ['youtube.com'],
  X: ['x.com', 'twitter.com'],
  Instagram: ['instagram.com'],
  Facebook: ['facebook.com', 'fb.com'],
  TikTok: ['tiktok.com'],
  Reddit: ['reddit.com'],
  SoundCloud: ['soundcloud.com'],
  Twitch: ['twitch.tv'],
  Pinterest: ['pinterest.com'],
  Threads: ['threads.net', 'threads.com', 'instagram.com'],
  Bluesky: ['bsky.app'],
  Vimeo: ['vimeo.com']
};

const PLATFORM_HOSTS = {
  YouTube: ['youtube.com', 'youtu.be'],
  Spotify: ['spotify.com'],
  X: ['x.com', 'twitter.com'],
  Instagram: ['instagram.com'],
  Facebook: ['facebook.com', 'fb.watch'],
  TikTok: ['tiktok.com'],
  Reddit: ['reddit.com', 'redd.it'],
  SoundCloud: ['soundcloud.com'],
  Twitch: ['twitch.tv'],
  Pinterest: ['pinterest.com', 'pin.it'],
  Threads: ['threads.net', 'threads.com'],
  Bluesky: ['bsky.app'],
  Vimeo: ['vimeo.com']
};

const BG_I18N = {
  tr: {
    menuMp4: 'Linkten ile MP4 İndir (Kaynak Kalitesi)',
    menuMp3: 'Linkten ile MP3 İndir (320 kbps)',
    menuPanel: 'Linkten Panelinde Aç'
  },
  en: {
    menuMp4: 'Download MP4 with Linkten (Source Quality)',
    menuMp3: 'Download MP3 with Linkten (320 kbps)',
    menuPanel: 'Open in Linkten Panel'
  },
  de: {
    menuMp4: 'Mit Linkten als MP4 laden (Originalqualität)',
    menuMp3: 'Mit Linkten als MP3 laden (320 kbps)',
    menuPanel: 'Im Linkten-Panel öffnen'
  },
  es: {
    menuMp4: 'Descargar MP4 con Linkten (Calidad original)',
    menuMp3: 'Descargar MP3 con Linkten (320 kbps)',
    menuPanel: 'Abrir en el panel de Linkten'
  },
  fr: {
    menuMp4: 'Télécharger en MP4 avec Linkten (Qualité source)',
    menuMp3: 'Télécharger en MP3 avec Linkten (320 kbps)',
    menuPanel: 'Ouvrir dans Linkten'
  },
  pt: {
    menuMp4: 'Baixar MP4 com Linkten (Qualidade original)',
    menuMp3: 'Baixar MP3 com Linkten (320 kbps)',
    menuPanel: 'Abrir no painel do Linkten'
  }
};

function getBgLocale() {
  try {
    const raw = (chrome?.i18n?.getUILanguage?.() || 'tr').toLowerCase().split(/[-_]/)[0];
    return BG_I18N[raw] ? raw : 'tr';
  } catch {
    return 'tr';
  }
}

const trackedJobs = new Map();

async function saveTrackedJobs() {
  try {
    if (typeof chrome !== 'undefined' && chrome.storage && chrome.storage.session) {
      await chrome.storage.session.set({
        akisTrackedJobs: Object.fromEntries(trackedJobs.entries())
      });
    }
  } catch {
    // Ignore storage.session unavailability in unit mocks
  }
}

async function armTrackedJobsAlarm() {
  try {
    await chrome.alarms?.create?.('akis-tracked-jobs', { delayInMinutes: 0.5, periodInMinutes: 0.5 });
  } catch {
    // Ignore alarms unavailability in unit mocks
  }
}

async function clearTrackedJobsAlarmIfIdle() {
  if (trackedJobs.size > 0) return;
  try {
    await chrome.alarms?.clear?.('akis-tracked-jobs');
  } catch {
    // Ignore alarms unavailability in unit mocks
  }
}

async function untrackJob(jobId) {
  trackedJobs.delete(jobId);
  await saveTrackedJobs();
  await clearTrackedJobsAlarmIfIdle();
}

async function restoreTrackedJobs() {
  try {
    const res = (typeof chrome !== 'undefined' && chrome.storage && chrome.storage.session)
      ? await chrome.storage.session.get(['akisTrackedJobs'])
      : null;
    const saved = res && res.akisTrackedJobs;
    if (saved && typeof saved === 'object') {
      for (const [id, entry] of Object.entries(saved)) {
        if (!trackedJobs.has(id) && entry && typeof entry === 'object') {
          trackedJobs.set(id, entry);
          pollTrackedJob(id);
        }
      }
    }
    await clearTrackedJobsAlarmIfIdle();
  } catch {
    // Ignore
  }
}

if (typeof chrome !== 'undefined' && chrome.alarms && chrome.alarms.onAlarm) {
  chrome.alarms.onAlarm.addListener((alarm) => {
    if (alarm?.name === 'akis-tracked-jobs') {
      restoreTrackedJobs();
    }
  });
}

function normalizeVideoUrl(raw) {
  if (!raw || typeof raw !== 'string') return null;
  try {
    const u = new URL(raw.trim());
    if (u.protocol !== 'https:') return null;
    const host = u.hostname.toLowerCase();
    const path = u.pathname.replace(/\/+$/, '');

    if (host === 'youtu.be') {
      const m = path.match(/^\/([A-Za-z0-9_-]{11})$/);
      if (m) return { url: `https://youtu.be/${m[1]}`, platform: 'YouTube' };
      return null;
    }

    if (['youtube.com', 'www.youtube.com', 'm.youtube.com', 'music.youtube.com'].includes(host)) {
      const v = u.searchParams.get('v') || '';
      if (path === '/watch' && /^[A-Za-z0-9_-]{11}$/.test(v)) {
        return { url: `https://www.youtube.com/watch?v=${v}`, platform: 'YouTube' };
      }
      const sm = path.match(/^\/(shorts|embed)\/([A-Za-z0-9_-]{11})$/);
      if (sm) {
        return { url: `https://www.youtube.com/${sm[1]}/${sm[2]}`, platform: 'YouTube' };
      }
      const list = u.searchParams.get('list') || '';
      if (path === '/playlist' && /^(?!WL$|LL$)[A-Za-z0-9_-]{10,120}$/.test(list)) {
        return { url: `https://www.youtube.com/playlist?list=${list}`, platform: 'YouTube' };
      }
      return null;
    }

    if (['open.spotify.com', 'play.spotify.com'].includes(host)) {
      const sp = path.match(/^(?:\/intl-[a-z]{2}(?:-[a-z]{2})?)?\/(track|playlist|album)\/([A-Za-z0-9]{10,32})$/i);
      return sp ? { url: `https://open.spotify.com/${sp[1].toLowerCase()}/${sp[2]}`, platform: 'Spotify' } : null;
    }

    if (['x.com', 'www.x.com', 'twitter.com', 'www.twitter.com', 'mobile.twitter.com'].includes(host)) {
      const xm = path.match(/^\/((?:[^/]+\/status|i\/(?:web\/)?status)\/\d+(?:\/video\/\d+)?)/);
      if (xm) {
        return { url: `https://x.com/${xm[1]}`, platform: 'X' };
      }
      return null;
    }

    if (['instagram.com', 'www.instagram.com'].includes(host)) {
      const im = path.match(/^\/(p|reel|reels|tv)\/([A-Za-z0-9_-]+)/);
      if (im) {
        return { url: `https://www.instagram.com/${im[1]}/${im[2]}/`, platform: 'Instagram' };
      }
      return null;
    }

    if (['fb.watch', 'www.fb.watch'].includes(host)) {
      const fbw = path.match(/^\/([A-Za-z0-9._-]+)$/);
      return fbw ? { url: `https://${host}/${fbw[1]}`, platform: 'Facebook' } : null;
    }

    if (['facebook.com', 'www.facebook.com', 'm.facebook.com', 'web.facebook.com', 'mbasic.facebook.com'].includes(host)) {
      if (['/watch', '/watch/live', '/video.php', '/video/video.php'].includes(path)) {
        const vid = u.searchParams.get('v') || u.searchParams.get('video_id') || '';
        if (/^[A-Za-z0-9._-]+$/.test(vid)) {
          const param = u.searchParams.get('v') ? 'v' : 'video_id';
          return { url: `https://www.facebook.com${path}?${param}=${encodeURIComponent(vid)}`, platform: 'Facebook' };
        }
        return null;
      }
      if (path === '/video/embed') {
        const vid = u.searchParams.get('video_id') || '';
        return /^[A-Za-z0-9._-]+$/.test(vid)
          ? { url: `https://www.facebook.com/video/embed?video_id=${encodeURIComponent(vid)}`, platform: 'Facebook' }
          : null;
      }
      if (['/permalink.php', '/story.php'].includes(path)) {
        const story = u.searchParams.get('story_fbid') || u.searchParams.get('v') || '';
        if (/^[A-Za-z0-9._-]+$/.test(story)) {
          const p = new URLSearchParams();
          if (u.searchParams.get('story_fbid')) p.set('story_fbid', story);
          else p.set('v', story);
          if (u.searchParams.get('id')) p.set('id', u.searchParams.get('id'));
          return { url: `https://www.facebook.com${path}?${p.toString()}`, platform: 'Facebook' };
        }
        return null;
      }
      const fm = path.match(/^\/((?:reel|reels)\/[A-Za-z0-9._-]+|share\/(?:[rvp]\/)?[A-Za-z0-9._-]+|[^/]+\/videos\/(?:[^/]+\/)?[A-Za-z0-9._-]+|[^/]+\/posts\/[A-Za-z0-9._-]+|groups\/[^/]+\/(?:permalink|posts)\/[A-Za-z0-9._-]+(?:\/[A-Za-z0-9._-]+)?|events\/[A-Za-z0-9._-]+(?:\/posts\/[A-Za-z0-9._-]+)?)$/);
      return fm ? { url: `https://www.facebook.com/${fm[1]}`, platform: 'Facebook' } : null;
    }

    if (['tiktok.com', 'www.tiktok.com', 'm.tiktok.com'].includes(host)) {
      const tm = path.match(/^(\/@[\w.-]+\/(?:video|photo)\/\d+|\/t\/[A-Za-z0-9_-]+)$/);
      if (tm) {
        return { url: `https://www.tiktok.com${tm[1]}`, platform: 'TikTok' };
      }
      return null;
    }

    if (['vm.tiktok.com', 'vt.tiktok.com'].includes(host)) {
      const vm = path.match(/^\/([A-Za-z0-9_-]+)$/);
      if (vm) {
        return { url: `https://${host}/${vm[1]}`, platform: 'TikTok' };
      }
      return null;
    }

    if (host === 'v.redd.it' && /^\/[A-Za-z0-9]+$/.test(path)) {
      return { url: raw.trim(), platform: 'Reddit' };
    }
    if (['reddit.com', 'www.reddit.com', 'old.reddit.com', 'new.reddit.com', 'np.reddit.com'].includes(host)
      && /^\/(?:r\/[^/]+\/(?:comments|s)|user\/[^/]+\/comments|comments)\/[A-Za-z0-9]+(?:\/[^/]+)*$/.test(path)) {
      return { url: raw.trim(), platform: 'Reddit' };
    }
    if ((host === 'on.soundcloud.com' && /^\/[A-Za-z0-9_-]+$/.test(path))
      || (['soundcloud.com', 'www.soundcloud.com', 'm.soundcloud.com'].includes(host)
        && /^\/[A-Za-z0-9_.-]+\/(?:sets\/)?[A-Za-z0-9_.-]+$/.test(path))) {
      return { url: raw.trim(), platform: 'SoundCloud' };
    }
    if ((host === 'clips.twitch.tv' && /^\/[A-Za-z0-9_-]+$/.test(path))
      || (['twitch.tv', 'www.twitch.tv', 'm.twitch.tv'].includes(host)
        && /^\/(?:[A-Za-z0-9_]+\/clip\/[A-Za-z0-9_-]+|videos\/\d+)$/.test(path))) {
      return { url: raw.trim(), platform: 'Twitch' };
    }
    if ((host === 'pin.it' && /^\/[A-Za-z0-9_-]+$/.test(path))
      || ((host === 'pinterest.com' || /^[a-z0-9-]+\.pinterest\.com$/.test(host))
        && /^\/pin\/[A-Za-z0-9_-]+$/.test(path))) {
      return { url: raw.trim(), platform: 'Pinterest' };
    }
    if (['threads.net', 'www.threads.net', 'threads.com', 'www.threads.com'].includes(host)
      && /^\/(?:@[^/]+\/post\/[A-Za-z0-9_-]+(?:\/media)?|t\/[A-Za-z0-9_-]+)$/.test(path)) {
      return { url: raw.trim(), platform: 'Threads' };
    }
    if (['bsky.app', 'www.bsky.app'].includes(host)
      && /^\/profile\/[^/]+\/post\/[A-Za-z0-9_-]+$/.test(path)) {
      return { url: raw.trim(), platform: 'Bluesky' };
    }
    if ((host === 'player.vimeo.com' && /^\/video\/\d+$/.test(path))
      || (['vimeo.com', 'www.vimeo.com'].includes(host)
        && /^\/(?:\d+(?:\/[A-Za-z0-9]+)?|channels\/[^/]+\/\d+)$/.test(path))) {
      return { url: raw.trim(), platform: 'Vimeo' };
    }

    return null;
  } catch {
    return null;
  }
}

const SAFE_JOB_ID_RE = /^[a-zA-Z0-9_-]{6,64}$/;

function isExtensionPopupSender(sender) {
  return Boolean(sender && sender.id === chrome.runtime.id && !sender.tab);
}

function assertValidJobId(jobId) {
  const value = String(jobId || '').trim();
  if (!SAFE_JOB_ID_RE.test(value)) {
    throw new Error('Geçersiz iş kimliği.');
  }
  return value;
}

async function getSessionToken() {
  try { await chrome.storage.local.remove(['sessionToken']); } catch {}
  try {
    const cookie = await chrome.cookies.get({ url: BASE_URL + '/', name: COOKIE_NAME });
    if (cookie && cookie.value) {
      if (chrome.storage.session) {
        try { await chrome.storage.session.set({ sessionToken: cookie.value }); } catch {}
      }
      return cookie.value;
    }
  } catch {
    // Fallback to ephemeral session storage if cookies API is unavailable
  }
  try {
    if (chrome.storage.session) {
      const sess = await chrome.storage.session.get(['sessionToken']);
      if (sess && sess.sessionToken) return sess.sessionToken;
    }
  } catch {}
  return '';
}

async function syncBrowserCookie(token, remember = true) {
  if (!token) return;
  try { await chrome.storage.local.remove(['sessionToken']); } catch {}
  if (chrome.storage.session) {
    try { await chrome.storage.session.set({ sessionToken: token }); } catch {}
  }
  try {
    const details = {
      url: BASE_URL + '/',
      name: COOKIE_NAME,
      value: token,
      path: '/',
      secure: true,
      httpOnly: true,
      sameSite: 'strict'
    };
    if (remember) {
      details.expirationDate = Math.floor(Date.now() / 1000) + 400 * 86400;
    }
    await chrome.cookies.set(details);
  } catch {
    // Ignore cookie sync errors
  }
}

async function clearSessionToken() {
  await chrome.storage.local.remove(['sessionToken']);
  try { await chrome.storage.session?.remove?.(['sessionToken']); } catch {}
  const removals = [];
  for (const url of [BASE_URL + '/', BASE_URL + '/indir']) {
    for (const name of [COOKIE_NAME, LEGACY_COOKIE_NAME]) {
      removals.push(Promise.resolve().then(() => chrome.cookies.remove({ url, name })).catch(() => {}));
    }
  }
  await Promise.allSettled(removals);
}

async function apiRequest(path, body) {
  const token = await getSessionToken();
  const headers = {
    'X-Linkten-Client': 'chrome-extension'
  };
  if (token) {
    headers['X-Linkten-Session'] = token;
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
    const err = new Error(data.error || 'İşlem tamamlanamadı. Tekrar dene.');
    err.status = response.status;
    throw err;
  }
  return data;
}

async function updateBadgeForTab(tabId, url) {
  if (trackedJobs.size > 0) return;
  const info = normalizeVideoUrl(url);
  try {
    if (info) {
      await chrome.action.setBadgeBackgroundColor({ tabId, color: '#262830' });
      await chrome.action.setBadgeText({ tabId, text: '•' });
    } else {
      await chrome.action.setBadgeText({ tabId, text: '' });
    }
  } catch {
    // Tab may have closed
  }
}

async function setGlobalBadge(text, color = '#262830') {
  try {
    await chrome.action.setBadgeBackgroundColor({ color });
    await chrome.action.setBadgeText({ text });
  } catch {
    // Ignore
  }
}

async function triggerFileDownload(jobId, kind = 'file') {
  const token = await getSessionToken();
  if (token) {
    await syncBrowserCookie(token, true);
  }
  const suffix = kind === 'archive' ? 'archive' : kind === 'subtitle' ? 'subtitle' : 'file';
  const fileUrl = `${API_BASE}jobs/${jobId}/${suffix}`;
  await chrome.downloads.download({
    url: fileUrl,
    saveAs: false
  });
}

function sanitizeDownloadFilename(rawTitle) {
  const cleaned = String(rawTitle || 'linkten-video')
    .replace(/[\\/:*?"<>|\x00-\x1f]+/g, ' ')
    .replace(/\s+/g, ' ')
    .trim()
    .slice(0, 96);
  return (cleaned || 'linkten-video') + '.mp4';
}

async function downloadDirectStream(url, title) {
  let parsed;
  try {
    parsed = new URL(String(url || '').trim());
  } catch {
    throw new Error('Doğrudan video adresi geçerli değil.');
  }
  if (parsed.protocol !== 'https:') {
    throw new Error('Yalnızca HTTPS medya akışları indirilebilir.');
  }
  await chrome.downloads.download({
    url: parsed.href,
    filename: sanitizeDownloadFilename(title),
    saveAs: false
  });
}

function hostMatchesPlatform(host, platform) {
  const roots = PLATFORM_HOSTS[platform] || [];
  const lower = String(host || '').toLowerCase();
  return roots.some((root) => lower === root || lower.endsWith('.' + root));
}

async function captureTabMedia({ tabId, expectedUrl, platform }) {
  if (!tabId || !chrome.scripting?.executeScript || !chrome.tabs?.get) {
    return { matchedTab: false, ok: false, streams: [] };
  }
  const tab = await chrome.tabs.get(tabId).catch(() => null);
  if (!tab || !tab.url) {
    return { matchedTab: false, ok: false, streams: [] };
  }
  let tabUrl;
  try {
    tabUrl = new URL(tab.url);
  } catch {
    return { matchedTab: false, ok: false, streams: [] };
  }
  const expectedNorm = normalizeVideoUrl(expectedUrl);
  const resolvedPlatform = platform || expectedNorm?.platform;
  if (tabUrl.protocol !== 'https:' || (resolvedPlatform && !hostMatchesPlatform(tabUrl.hostname, resolvedPlatform))) {
    return { matchedTab: false, ok: false, streams: [] };
  }
  await chrome.scripting.executeScript({
    target: { tabId },
    world: 'MAIN',
    files: ['capture.js']
  });
  const results = await chrome.scripting.executeScript({
    target: { tabId },
    world: 'MAIN',
    func: (url) => (typeof globalThis.__akisCollectPageMedia === 'function' ? globalThis.__akisCollectPageMedia(url) : null),
    args: [expectedNorm?.url || expectedUrl || '']
  });
  const payload = results?.[0]?.result;
  if (!payload || !Array.isArray(payload.streams)) {
    return { matchedTab: true, ok: false, streams: [] };
  }
  return { matchedTab: true, ...payload };
}

async function collectNetscapeCookies(platform) {
  const domains = PLATFORM_COOKIE_DOMAINS[platform];
  if (!domains || !chrome.cookies?.getAll) {
    throw new Error('Bu platform için tarayıcı çerezleri okunamadı.');
  }
  const seen = new Set();
  const lines = ['# Netscape HTTP Cookie File'];
  let totalBytes = lines[0].length + 1;
  for (const domain of domains) {
    const list = await chrome.cookies.getAll({ domain });
    for (const item of list || []) {
      const dom = String(item.domain || '').trim();
      const name = String(item.name || '').replace(/[\r\n\t\x00]/g, '');
      const value = String(item.value || '').replace(/[\r\n\t\x00]/g, '');
      const cookiePath = String(item.path || '/').replace(/[\r\n\t\x00]/g, '') || '/';
      if (!dom || !name) continue;
      const key = `${dom}|${cookiePath}|${name}`;
      if (seen.has(key)) continue;
      seen.add(key);
      const subFlag = dom.startsWith('.') ? 'TRUE' : 'FALSE';
      const secureFlag = item.secure ? 'TRUE' : 'FALSE';
      const expires = item.expirationDate ? Math.max(0, Math.floor(item.expirationDate)) : 0;
      const row = [dom, subFlag, cookiePath, secureFlag, String(expires), name, value].join('\t');
      if (totalBytes + row.length + 1 > 44 * 1024) break;
      lines.push(row);
      totalBytes += row.length + 1;
    }
  }
  if (lines.length <= 1) {
    throw new Error(`Bu tarayıcıda aktif ${platform} çerezi bulunamadı. Önce tarayıcıda oturum aç.`);
  }
  return lines.join('\n') + '\n';
}

function notifyTab(tabId, payload) {
  if (!tabId) return;
  chrome.tabs.sendMessage(tabId, payload).catch(() => {});
}

function isCollectionMediaUrl(url) {
  return /open\.spotify\.com\/(?:playlist|album)\/|youtube\.com\/playlist\?list=/i.test(String(url || ''));
}

async function pollTrackedJob(jobId) {
  const entry = trackedJobs.get(jobId);
  if (!entry) return;
  try {
    const job = await apiRequest(`jobs/${jobId}`);
    if (job.title) entry.title = job.title;
    if (job.platform) entry.platform = job.platform;
    entry.status = job.status;
    entry.phase = job.phase || '';
    if (typeof job.progress === 'number') entry.progress = job.progress;

    if (job.status === 'complete') {
      await untrackJob(jobId);
      await setGlobalBadge('✓', '#1f2421');
      notifyTab(entry.tabId, { type: 'AKIS_JOB_UPDATE', jobId, status: 'complete', title: job.title });
      if (entry.autoDownload) {
        await triggerFileDownload(jobId, job.media_type === 'image' ? 'archive' : 'file');
        if (job.subtitle_file) {
          try { await triggerFileDownload(jobId, 'subtitle'); } catch {}
        }
      }
      setTimeout(() => {
        if (trackedJobs.size === 0) setGlobalBadge('');
      }, 4500);
      return;
    }
    if (job.status === 'error' || job.status === 'cancelled') {
      if (
        job.status === 'error' &&
        entry.autoDownload &&
        entry.mode !== 'audio' &&
        !entry.triedStage1 &&
        RECOVERABLE_CODES.has(job.error_code) &&
        entry.tabId
      ) {
        entry.triedStage1 = true;
        try {
          const cap = await captureTabMedia({
            tabId: entry.tabId,
            expectedUrl: entry.url,
            platform: job.platform || entry.platform
          });
          if (cap.streams && cap.streams.length > 0) {
            await downloadDirectStream(cap.streams[0].url, cap.title || job.title || 'linkten-video');
            await untrackJob(jobId);
            await setGlobalBadge('✓', '#1f2421');
            notifyTab(entry.tabId, {
              type: 'AKIS_JOB_UPDATE',
              jobId,
              status: 'complete',
              stage1: true,
              title: cap.title || job.title
            });
            setTimeout(() => {
              if (trackedJobs.size === 0) setGlobalBadge('');
            }, 4500);
            return;
          }
        } catch {
          // Fall through cleanly to blocked status prompt
        }
      }
      await untrackJob(jobId);
      await setGlobalBadge('!', '#382024');
      const errMsg = RECOVERABLE_CODES.has(job.error_code)
        ? `${job.error || 'Platform engelledi.'} Çerezle denemek için Linkten eklentisini aç.`
        : job.error || 'İşlem iptal edildi.';
      notifyTab(entry.tabId, {
        type: 'AKIS_JOB_UPDATE',
        jobId,
        status: job.status,
        error: errMsg
      });
      setTimeout(() => {
        if (trackedJobs.size === 0) setGlobalBadge('');
      }, 5000);
      return;
    }
    await saveTrackedJobs();
    const pct = job.status === 'downloading' && typeof job.progress === 'number'
      ? `${Math.round(job.progress)}%`
      : '…';
    await setGlobalBadge(pct, '#262830');
    notifyTab(entry.tabId, {
      type: 'AKIS_JOB_UPDATE',
      jobId,
      status: job.status,
      progress: job.progress,
      phase: job.phase
    });
    setTimeout(() => pollTrackedJob(jobId), 800);
  } catch (err) {
    await untrackJob(jobId);
    await setGlobalBadge('!', '#382024');
    notifyTab(entry.tabId, { type: 'AKIS_JOB_UPDATE', jobId, status: 'error', error: err.message });
    setTimeout(() => {
      if (trackedJobs.size === 0) setGlobalBadge('');
    }, 5000);
  }
}

async function startQuickDownload({ rawUrl, mode = 'video', quality = 'best', tabId = null }) {
  const normalized = normalizeVideoUrl(rawUrl);
  if (!normalized) {
    throw new Error('Bu sayfada desteklenen bir medya bağlantısı bulunamadı.');
  }
  if (isCollectionMediaUrl(normalized.url)) {
    await chrome.tabs.create({ url: `${BASE_URL}/#url=${encodeURIComponent(normalized.url)}` });
    return { openedPanel: true, platform: normalized.platform, url: normalized.url };
  }
  const session = await apiRequest('session');
  if (!session.authenticated) {
    await chrome.tabs.create({ url: `${BASE_URL}/?auth=1#url=${encodeURIComponent(normalized.url)}` });
    return { openedPanel: true };
  }
  const forceAudio = normalized.platform === 'Spotify' || normalized.platform === 'SoundCloud';
  const effectiveMode = forceAudio ? 'audio' : mode;
  const effectiveQuality = effectiveMode === 'audio'
    ? (typeof quality === 'number' ? quality : 320)
    : (quality || 'best');
  const inspectBody = {
    url: normalized.url,
    mode: effectiveMode,
    quality: effectiveQuality,
    ...(effectiveMode === 'video' ? { include_photos: true } : {})
  };
  const result = await apiRequest('inspect', inspectBody);
  trackedJobs.set(result.id, {
    tabId,
    autoDownload: true,
    url: normalized.url,
    mode: effectiveMode,
    platform: normalized.platform,
    triedStage1: false
  });
  await saveTrackedJobs();
  await armTrackedJobsAlarm();
  await setGlobalBadge('…', '#262830');
  pollTrackedJob(result.id);
  return { id: result.id, platform: normalized.platform, url: normalized.url };
}

let contextMenuSetupRunning = false;

function createContextMenu(properties) {
  return new Promise((resolve, reject) => {
    chrome.contextMenus.create(properties, () => {
      const error = chrome.runtime.lastError;
      if (error) reject(new Error(error.message));
      else resolve();
    });
  });
}

async function setupContextMenus() {
  if (contextMenuSetupRunning) return;
  contextMenuSetupRunning = true;
  try {
    await chrome.contextMenus.removeAll();
    const copy = BG_I18N[getBgLocale()] || BG_I18N.tr;
    const patterns = [
      'https://*.youtube.com/*',
      'https://youtu.be/*',
      'https://open.spotify.com/*',
      'https://play.spotify.com/*',
      'https://*.x.com/*',
      'https://*.twitter.com/*',
      'https://*.tiktok.com/*',
      'https://*.instagram.com/*',
      'https://*.facebook.com/*',
      'https://*.fb.watch/*',
      'https://*.reddit.com/*',
      'https://v.redd.it/*',
      'https://*.soundcloud.com/*',
      'https://soundcloud.com/*',
      'https://*.twitch.tv/*',
      'https://*.pinterest.com/*',
      'https://pin.it/*',
      'https://*.threads.net/*',
      'https://*.threads.com/*',
      'https://bsky.app/*',
      'https://*.bsky.app/*',
      'https://*.vimeo.com/*',
      'https://vimeo.com/*'
    ];
    await createContextMenu({
      id: 'akis-quick-mp4',
      title: copy.menuMp4,
      contexts: ['page', 'link', 'video'],
      documentUrlPatterns: patterns
    });
    await createContextMenu({
      id: 'akis-quick-mp3',
      title: copy.menuMp3,
      contexts: ['page', 'link', 'video'],
      documentUrlPatterns: patterns
    });
    await createContextMenu({
      id: 'akis-open-panel',
      title: copy.menuPanel,
      contexts: ['page', 'link'],
      documentUrlPatterns: patterns
    });
  } catch (err) {
    console.error('Linkten menüleri oluşturulamadı:', err.message);
  } finally {
    contextMenuSetupRunning = false;
  }
}

chrome.runtime.onInstalled.addListener(() => {
  setupContextMenus();
  chrome.storage.local.get(['inPageButton'], (res) => {
    if (res.inPageButton === undefined) {
      chrome.storage.local.set({ inPageButton: true });
    }
  });
});

chrome.runtime.onStartup.addListener(() => {
  setupContextMenus();
  restoreTrackedJobs();
});

chrome.contextMenus.onClicked.addListener(async (info, tab) => {
  const candidate = info.linkUrl || info.pageUrl || (tab && tab.url) || '';
  const normalized = normalizeVideoUrl(candidate) || normalizeVideoUrl(tab && tab.url);
  if (info.menuItemId === 'akis-open-panel') {
    const targetUrl = normalized
      ? `${BASE_URL}/#url=${encodeURIComponent(normalized.url)}`
      : `${BASE_URL}/`;
    chrome.tabs.create({ url: targetUrl });
    return;
  }
  const mode = info.menuItemId === 'akis-quick-mp3' ? 'audio' : 'video';
  const quality = mode === 'audio' ? 320 : 'best';
  try {
    await startQuickDownload({
      rawUrl: normalized ? normalized.url : candidate,
      mode,
      quality,
      tabId: tab ? tab.id : null
    });
  } catch (err) {
    if (tab && tab.id) {
      notifyTab(tab.id, { type: 'AKIS_JOB_UPDATE', status: 'error', error: err.message });
    }
  }
});

chrome.tabs.onUpdated.addListener((tabId, changeInfo, tab) => {
  if (changeInfo.url || changeInfo.status === 'complete') {
    updateBadgeForTab(tabId, tab.url);
  }
});

chrome.tabs.onActivated.addListener(async ({ tabId }) => {
  try {
    const tab = await chrome.tabs.get(tabId);
    updateBadgeForTab(tabId, tab.url);
  } catch {
    // Ignore
  }
});

chrome.runtime.onMessage.addListener((msg, sender, sendResponse) => {
  (async () => {
    if (!msg || typeof msg !== 'object') return;
    if (!sender || sender.id !== chrome.runtime.id) {
      sendResponse({ ok: false, error: 'Yetkisiz istek kaynağı.' });
      return;
    }
    if (msg.type === 'AKIS_QUICK_DOWNLOAD') {
      const data = await startQuickDownload({
        rawUrl: msg.url,
        mode: msg.mode || 'video',
        quality: msg.quality || (msg.mode === 'audio' ? 320 : 'best'),
        tabId: sender.tab ? sender.tab.id : msg.tabId || null
      });
      sendResponse({ ok: true, ...data });
      return;
    }
    if (!isExtensionPopupSender(sender)) {
      sendResponse({ ok: false, error: 'Bu işlem yalnızca eklenti penceresinden yapılabilir.' });
      return;
    }
    if (msg.type === 'AKIS_GET_TOKEN') {
      const token = await getSessionToken();
      sendResponse({ token });
      return;
    }
    if (msg.type === 'AKIS_SET_TOKEN') {
      await syncBrowserCookie(msg.token, msg.remember !== false);
      sendResponse({ ok: true });
      return;
    }
    if (msg.type === 'AKIS_CLEAR_TOKEN') {
      await clearSessionToken();
      sendResponse({ ok: true });
      return;
    }
    if (msg.type === 'AKIS_GET_TRACKED_JOBS') {
      await restoreTrackedJobs();
      const jobs = [...trackedJobs.entries()].map(([jobId, meta]) => ({
        jobId,
        ...(meta || {})
      }));
      sendResponse({ ok: true, jobs });
      return;
    }
    if (msg.type === 'AKIS_TRACK_JOB') {
      const jobId = assertValidJobId(msg.jobId);
      trackedJobs.set(jobId, {
        tabId: msg.tabId || null,
        autoDownload: msg.autoDownload !== false,
        url: msg.url || '',
        title: msg.title || '',
        platform: msg.platform || '',
        mode: msg.mode || 'video'
      });
      await saveTrackedJobs();
      await armTrackedJobsAlarm();
      pollTrackedJob(jobId);
      sendResponse({ ok: true });
      return;
    }
    if (msg.type === 'AKIS_UNTRACK_JOB') {
      const jobId = assertValidJobId(msg.jobId);
      await untrackJob(jobId);
      if (trackedJobs.size === 0) await setGlobalBadge('');
      sendResponse({ ok: true });
      return;
    }
    if (msg.type === 'AKIS_DOWNLOAD_FILE') {
      const jobId = assertValidJobId(msg.jobId);
      const kind = msg.kind === 'archive' ? 'archive' : msg.kind === 'subtitle' ? 'subtitle' : 'file';
      await triggerFileDownload(jobId, kind);
      sendResponse({ ok: true });
      return;
    }
    if (msg.type === 'AKIS_CAPTURE_TAB_MEDIA') {
      const cap = await captureTabMedia({
        tabId: msg.tabId,
        expectedUrl: msg.url,
        platform: msg.platform
      });
      sendResponse({ ok: true, ...cap });
      return;
    }
    if (msg.type === 'AKIS_DOWNLOAD_DIRECT') {
      await downloadDirectStream(msg.url, msg.title);
      sendResponse({ ok: true });
      return;
    }
    if (msg.type === 'AKIS_RETRY_WITH_COOKIES') {
      if (msg.confirm !== true) {
        throw new Error('Çerez paylaşımı için onay gerekiyor.');
      }
      const jobId = assertValidJobId(msg.jobId);
      const ephemeralCookies = await collectNetscapeCookies(msg.platform);
      await apiRequest(`jobs/${jobId}/retry`, {
        ephemeral_cookies: ephemeralCookies,
        ephemeral_confirm: true
      });
      if (msg.autoDownload) {
        trackedJobs.set(jobId, {
          tabId: msg.tabId || null,
          autoDownload: true,
          url: msg.url || '',
          platform: msg.platform || ''
        });
        await saveTrackedJobs();
        await armTrackedJobsAlarm();
        pollTrackedJob(jobId);
      }
      sendResponse({ ok: true });
      return;
    }
  })().catch((err) => {
    sendResponse({ ok: false, error: err.message || 'İşlem başarısız oldu.' });
  });
  return true;
});
