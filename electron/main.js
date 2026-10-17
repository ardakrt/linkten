const {
  app,
  BrowserWindow,
  ipcMain,
  dialog,
  shell,
  clipboard,
  Tray,
  Menu,
  Notification,
  globalShortcut,
  safeStorage,
  nativeImage
} = require('electron');
const fs = require('fs');
const path = require('path');
const { Readable } = require('stream');
const { pipeline } = require('stream/promises');

const BASE_ORIGIN = 'https://video.ardakaratas.com.tr';
const BASE_URL = BASE_ORIGIN + '/indir';
const API_BASE = BASE_URL + '/api/';

let mainWindow = null;
let tray = null;
let isQuitting = false;
let clipboardTimer = null;
let lastClipboardUrl = '';
let stateCache = null;

function normalizeVideoUrl(raw) {
  if (!raw || typeof raw !== 'string') return null;
  try {
    const u = new URL(raw.trim());
    if (u.protocol !== 'https:') return null;
    const host = u.hostname.toLowerCase();
    const cleanPath = u.pathname.replace(/\/+$/, '');

    if (host === 'youtu.be') {
      const m = cleanPath.match(/^\/([A-Za-z0-9_-]{11})$/);
      return m ? { url: `https://youtu.be/${m[1]}`, platform: 'YouTube' } : null;
    }
    if (['youtube.com', 'www.youtube.com', 'm.youtube.com', 'music.youtube.com'].includes(host)) {
      const v = u.searchParams.get('v') || '';
      if (cleanPath === '/watch' && /^[A-Za-z0-9_-]{11}$/.test(v)) {
        return { url: `https://www.youtube.com/watch?v=${v}`, platform: 'YouTube' };
      }
      const sm = cleanPath.match(/^\/(shorts|embed)\/([A-Za-z0-9_-]{11})$/);
      return sm ? { url: `https://www.youtube.com/${sm[1]}/${sm[2]}`, platform: 'YouTube' } : null;
    }
    if (['x.com', 'www.x.com', 'twitter.com', 'www.twitter.com', 'mobile.twitter.com'].includes(host)) {
      const xm = cleanPath.match(/^\/((?:[^/]+\/status|i\/(?:web\/)?status)\/\d+(?:\/video\/\d+)?)/);
      return xm ? { url: `https://x.com/${xm[1]}`, platform: 'X' } : null;
    }
    if (['instagram.com', 'www.instagram.com'].includes(host)) {
      const im = cleanPath.match(/^\/(p|reel|reels|tv)\/([A-Za-z0-9_-]+)/);
      return im ? { url: `https://www.instagram.com/${im[1]}/${im[2]}/`, platform: 'Instagram' } : null;
    }
    if (['tiktok.com', 'www.tiktok.com', 'm.tiktok.com'].includes(host)) {
      const tm = cleanPath.match(/^(\/@[\w.-]+\/video\/\d+|\/t\/[A-Za-z0-9_-]+)/);
      return tm ? { url: `https://www.tiktok.com${tm[1]}`, platform: 'TikTok' } : null;
    }
    if (['vm.tiktok.com', 'vt.tiktok.com'].includes(host)) {
      const vm = cleanPath.match(/^\/([A-Za-z0-9_-]+)$/);
      return vm ? { url: `https://${host}/${vm[1]}`, platform: 'TikTok' } : null;
    }
    return null;
  } catch {
    return null;
  }
}

function getConfigPath() {
  return path.join(app.getPath('userData'), 'akis-desktop-config.json');
}

function loadState() {
  if (stateCache) return stateCache;
  const defaultDir = path.join(app.getPath('downloads'), 'Akış');
  const defaults = {
    downloadDir: defaultDir,
    autoSaveToFolder: true,
    clipboardWatch: true,
    closeToTray: true,
    alwaysOnTop: false,
    encryptedToken: '',
    plainToken: ''
  };
  try {
    const raw = fs.readFileSync(getConfigPath(), 'utf8');
    const parsed = JSON.parse(raw);
    stateCache = { ...defaults, ...parsed };
  } catch {
    stateCache = { ...defaults };
  }
  return stateCache;
}

function saveState(patch = {}) {
  const current = loadState();
  stateCache = { ...current, ...patch };
  try {
    fs.mkdirSync(path.dirname(getConfigPath()), { recursive: true });
    fs.writeFileSync(getConfigPath(), JSON.stringify(stateCache, null, 2), 'utf8');
  } catch {
    // Ignore write errors
  }
  return stateCache;
}

function getSessionToken() {
  const s = loadState();
  if (s.encryptedToken && safeStorage.isEncryptionAvailable()) {
    try {
      return safeStorage.decryptString(Buffer.from(s.encryptedToken, 'base64'));
    } catch {
      return '';
    }
  }
  return s.plainToken || '';
}

function setSessionToken(token) {
  if (!token) {
    saveState({ encryptedToken: '', plainToken: '' });
    return;
  }
  if (safeStorage.isEncryptionAvailable()) {
    try {
      const enc = safeStorage.encryptString(token).toString('base64');
      saveState({ encryptedToken: enc, plainToken: '' });
      return;
    } catch {
      // Fallback
    }
  }
  saveState({ encryptedToken: '', plainToken: token });
}

function publicConfig() {
  const s = loadState();
  return {
    downloadDir: s.downloadDir,
    autoSaveToFolder: Boolean(s.autoSaveToFolder),
    clipboardWatch: Boolean(s.clipboardWatch),
    closeToTray: Boolean(s.closeToTray),
    alwaysOnTop: Boolean(s.alwaysOnTop)
  };
}

function extractCookieToken(headers) {
  try {
    const setCookies = typeof headers.getSetCookie === 'function'
      ? headers.getSetCookie()
      : [headers.get('set-cookie')].filter(Boolean);
    for (const entry of setCookies) {
      const m = entry.match(/video_member=([^;]+)/);
      if (m && m[1]) return m[1];
    }
  } catch {
    // Ignore
  }
  return '';
}

async function apiRequest(endpoint, body) {
  const token = getSessionToken();
  const headers = {
    'X-Akis-Client': 'chrome-extension',
    'User-Agent': `AkisDesktop/${app.getVersion()} (Electron)`
  };
  if (token) {
    headers['X-Akis-Session'] = token;
  }
  if (body !== undefined) {
    headers['Content-Type'] = 'application/json';
  }
  const response = await fetch(API_BASE + endpoint, {
    method: body === undefined ? 'GET' : 'POST',
    headers,
    body: body === undefined ? undefined : JSON.stringify(body)
  });

  const cookieToken = extractCookieToken(response.headers);
  if (cookieToken && endpoint !== 'logout') {
    setSessionToken(cookieToken);
  }

  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    if (response.status === 401 && endpoint !== 'login') {
      setSessionToken('');
    }
    const err = new Error(data.error || 'İşlem tamamlanamadı. Tekrar dene.');
    err.status = response.status;
    throw err;
  }

  if (endpoint === 'login' && data.session_token) {
    setSessionToken(data.session_token);
  } else if (endpoint === 'logout' || (endpoint === 'sessions/revoke' && data.logged_out)) {
    setSessionToken('');
  }
  return data;
}

function sanitizeFileName(name, ext) {
  const cleaned = String(name || 'video')
    .replace(/[<>:"/\\|?*\x00-\x1F]/g, ' ')
    .replace(/\s+/g, ' ')
    .trim()
    .slice(0, 110) || 'video';
  const suffix = '.' + (ext || 'mp4').replace(/^\.+/, '');
  return cleaned.toLowerCase().endsWith(suffix.toLowerCase()) ? cleaned : cleaned + suffix;
}

function uniqueFilePath(dir, filename) {
  const ext = path.extname(filename);
  const base = path.basename(filename, ext);
  let candidate = path.join(dir, filename);
  let counter = 1;
  while (fs.existsSync(candidate)) {
    candidate = path.join(dir, `${base} (${counter})${ext}`);
    counter += 1;
  }
  return candidate;
}

function parseDispositionFilename(disposition) {
  if (!disposition) return '';
  const utf8Match = disposition.match(/filename\*=UTF-8''([^;]+)/i);
  if (utf8Match && utf8Match[1]) {
    try {
      return decodeURIComponent(utf8Match[1]);
    } catch {
      // Fallback
    }
  }
  const quotedMatch = disposition.match(/filename="([^"]+)"/i);
  return quotedMatch ? quotedMatch[1] : '';
}

async function downloadJobToDisk({ jobId, title, ext }) {
  const token = getSessionToken();
  const s = loadState();
  const targetDir = s.downloadDir || path.join(app.getPath('downloads'), 'Akış');
  fs.mkdirSync(targetDir, { recursive: true });

  const response = await fetch(`${API_BASE}jobs/${jobId}/file`, {
    method: 'GET',
    headers: {
      'X-Akis-Client': 'chrome-extension',
      ...(token ? { 'X-Akis-Session': token } : {})
    }
  });

  if (!response.ok) {
    const errData = await response.json().catch(() => ({}));
    throw new Error(errData.error || 'Dosya sunucudan indirilemedi.');
  }

  const serverFilename = parseDispositionFilename(response.headers.get('content-disposition'));
  const finalName = sanitizeFileName(serverFilename || title || 'video', ext || 'mp4');
  const destPath = uniqueFilePath(targetDir, finalName);
  const totalBytes = Number(response.headers.get('content-length')) || 0;

  let received = 0;
  const nodeStream = Readable.fromWeb(response.body);
  nodeStream.on('data', (chunk) => {
    received += chunk.length;
    if (mainWindow && !mainWindow.isDestroyed()) {
      const ratio = totalBytes > 0 ? Math.min(1, received / totalBytes) : 0.5;
      mainWindow.setProgressBar(ratio);
      mainWindow.webContents.send('akis:local-download-progress', {
        jobId,
        received,
        total: totalBytes
      });
    }
  });

  try {
    await pipeline(nodeStream, fs.createWriteStream(destPath));
  } finally {
    if (mainWindow && !mainWindow.isDestroyed()) {
      mainWindow.setProgressBar(-1);
    }
  }

  if (Notification.isSupported()) {
    const notif = new Notification({
      title: 'Akış · İndirme tamamlandı',
      body: path.basename(destPath),
      icon: path.join(__dirname, 'assets', 'icon.png')
    });
    notif.on('click', () => {
      shell.showItemInFolder(destPath);
    });
    notif.show();
  }

  return {
    filePath: destPath,
    fileName: path.basename(destPath),
    size: received
  };
}

function showAndFocusWindow() {
  if (!mainWindow || mainWindow.isDestroyed()) return;
  if (mainWindow.isMinimized()) mainWindow.restore();
  mainWindow.show();
  mainWindow.focus();
}

function createTray() {
  try {
    const iconPath = path.join(__dirname, 'assets', process.platform === 'win32' ? 'icon.ico' : 'tray.png');
    const trayIcon = nativeImage.createFromPath(iconPath);
    tray = new Tray(trayIcon);
    tray.setToolTip('Akış · Masaüstü İstemcisi');

    const updateTrayMenu = () => {
      const menu = Menu.buildFromTemplate([
        {
          label: 'Akış Penceresini Aç',
          click: () => showAndFocusWindow()
        },
        {
          label: 'Panodaki Bağlantıyı İncele',
          click: () => {
            showAndFocusWindow();
            const text = clipboard.readText().trim();
            const info = normalizeVideoUrl(text);
            if (info && mainWindow && !mainWindow.isDestroyed()) {
              mainWindow.webContents.send('akis:clipboard-video', { ...info, forceInspect: true });
            }
          }
        },
        {
          label: 'İndirme Klasörünü Aç',
          click: () => {
            const dir = loadState().downloadDir;
            fs.mkdirSync(dir, { recursive: true });
            shell.openPath(dir);
          }
        },
        { type: 'separator' },
        {
          label: 'Çıkış',
          click: () => {
            isQuitting = true;
            app.quit();
          }
        }
      ]);
      tray.setContextMenu(menu);
    };

    updateTrayMenu();
    tray.on('click', () => {
      if (mainWindow && mainWindow.isVisible() && mainWindow.isFocused()) {
        mainWindow.hide();
      } else {
        showAndFocusWindow();
      }
    });
  } catch {
    // Tray not supported in headless environments
  }
}

function startClipboardWatcher() {
  clearInterval(clipboardTimer);
  const initial = normalizeVideoUrl(clipboard.readText());
  if (initial) {
    lastClipboardUrl = initial.url;
  }
  clipboardTimer = setInterval(() => {
    const s = loadState();
    if (!s.clipboardWatch || !mainWindow || mainWindow.isDestroyed()) return;
    const raw = clipboard.readText();
    if (!raw || raw.length > 2048) return;
    const info = normalizeVideoUrl(raw);
    if (!info || info.url === lastClipboardUrl) return;
    lastClipboardUrl = info.url;
    mainWindow.webContents.send('akis:clipboard-video', { ...info, forceInspect: false });
  }, 1200);
}

function createWindow() {
  const s = loadState();
  mainWindow = new BrowserWindow({
    width: 1120,
    height: 780,
    minWidth: 820,
    minHeight: 560,
    frame: false,
    backgroundColor: '#08090b',
    title: 'Akış',
    icon: path.join(__dirname, 'assets', process.platform === 'win32' ? 'icon.ico' : 'icon.png'),
    alwaysOnTop: Boolean(s.alwaysOnTop),
    show: false,
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true
    }
  });

  mainWindow.loadFile(path.join(__dirname, 'renderer', 'index.html'));

  mainWindow.once('ready-to-show', () => {
    mainWindow.show();
  });

  mainWindow.on('maximize', () => {
    mainWindow.webContents.send('akis:window-state', { maximized: true });
  });

  mainWindow.on('unmaximize', () => {
    mainWindow.webContents.send('akis:window-state', { maximized: false });
  });

  mainWindow.on('close', (event) => {
    if (!isQuitting && loadState().closeToTray && tray) {
      event.preventDefault();
      mainWindow.hide();
    }
  });
}

// Single instance lock
const gotLock = app.requestSingleInstanceLock();
if (!gotLock) {
  app.quit();
} else {
  app.on('second-instance', () => {
    showAndFocusWindow();
  });

  app.whenReady().then(() => {
    app.setAppUserModelId('tr.com.ardakaratas.akis');
    createWindow();
    createTray();
    startClipboardWatcher();

    try {
      globalShortcut.register('CommandOrControl+Shift+A', () => {
        showAndFocusWindow();
        const info = normalizeVideoUrl(clipboard.readText());
        if (info && mainWindow && !mainWindow.isDestroyed()) {
          mainWindow.webContents.send('akis:clipboard-video', { ...info, forceInspect: true });
        }
      });
    } catch {
      // Ignore shortcut registration failure
    }
  });
}

app.on('before-quit', () => {
  isQuitting = true;
  clearInterval(clipboardTimer);
  globalShortcut.unregisterAll();
});

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') {
    app.quit();
  }
});

// IPC Handlers
ipcMain.handle('akis:window-action', (event, action) => {
  if (!mainWindow || mainWindow.isDestroyed()) return { maximized: false };
  if (action === 'minimize') mainWindow.minimize();
  else if (action === 'toggle-maximize') {
    if (mainWindow.isMaximized()) mainWindow.unmaximize();
    else mainWindow.maximize();
  } else if (action === 'close') {
    mainWindow.close();
  }
  return { maximized: mainWindow.isMaximized() };
});

ipcMain.handle('akis:api', async (event, { path: endpoint, body }) => {
  try {
    const data = await apiRequest(endpoint, body);
    return { ok: true, data };
  } catch (err) {
    return { ok: false, error: err.message, status: err.status || 500 };
  }
});

ipcMain.handle('akis:download-file', async (event, payload) => {
  try {
    const result = await downloadJobToDisk(payload);
    return { ok: true, ...result };
  } catch (err) {
    return { ok: false, error: err.message || 'Dosya kaydedilemedi.' };
  }
});

ipcMain.handle('akis:preview-audio', async (event, jobId) => {
  try {
    const token = getSessionToken();
    const response = await fetch(`${API_BASE}jobs/${jobId}/preview/file`, {
      headers: {
        'X-Akis-Client': 'chrome-extension',
        ...(token ? { 'X-Akis-Session': token } : {})
      }
    });
    if (!response.ok) throw new Error('Önizleme alınamadı.');
    const buf = Buffer.from(await response.arrayBuffer());
    return { ok: true, dataUrl: `data:audio/mpeg;base64,${buf.toString('base64')}` };
  } catch (err) {
    return { ok: false, error: err.message };
  }
});

ipcMain.handle('akis:get-config', () => publicConfig());

ipcMain.handle('akis:update-config', (event, patch) => {
  const allowed = {};
  if (typeof patch.autoSaveToFolder === 'boolean') allowed.autoSaveToFolder = patch.autoSaveToFolder;
  if (typeof patch.clipboardWatch === 'boolean') allowed.clipboardWatch = patch.clipboardWatch;
  if (typeof patch.closeToTray === 'boolean') allowed.closeToTray = patch.closeToTray;
  if (typeof patch.alwaysOnTop === 'boolean') {
    allowed.alwaysOnTop = patch.alwaysOnTop;
    if (mainWindow && !mainWindow.isDestroyed()) {
      mainWindow.setAlwaysOnTop(patch.alwaysOnTop);
    }
  }
  saveState(allowed);
  return publicConfig();
});

ipcMain.handle('akis:choose-folder', async () => {
  if (!mainWindow) return publicConfig();
  const res = await dialog.showOpenDialog(mainWindow, {
    title: 'İndirme klasörünü seç',
    defaultPath: loadState().downloadDir,
    properties: ['openDirectory', 'createDirectory']
  });
  if (!res.canceled && res.filePaths && res.filePaths[0]) {
    saveState({ downloadDir: res.filePaths[0] });
  }
  return publicConfig();
});

ipcMain.handle('akis:open-folder', async (event, targetPath) => {
  if (targetPath && fs.existsSync(targetPath)) {
    shell.showItemInFolder(targetPath);
    return { ok: true };
  }
  const dir = loadState().downloadDir;
  fs.mkdirSync(dir, { recursive: true });
  await shell.openPath(dir);
  return { ok: true };
});

ipcMain.handle('akis:open-file', async (event, filePath) => {
  if (filePath && fs.existsSync(filePath)) {
    await shell.openPath(filePath);
    return { ok: true };
  }
  return { ok: false, error: 'Dosya diskte bulunamadı.' };
});

ipcMain.handle('akis:read-clipboard', () => {
  return clipboard.readText() || '';
});

ipcMain.handle('akis:set-progress', (event, value) => {
  if (!mainWindow || mainWindow.isDestroyed()) return;
  if (typeof value === 'number' && value >= 0 && value <= 1) {
    mainWindow.setProgressBar(value);
  } else {
    mainWindow.setProgressBar(-1);
  }
});
