const {
  app,
  BrowserWindow,
  ipcMain,
  shell,
  clipboard,
  Tray,
  Menu,
  Notification,
  globalShortcut,
  nativeImage,
  session
} = require('electron');
const { autoUpdater } = require('electron-updater');
const fs = require('fs');
const path = require('path');
const { spawn } = require('child_process');
const {
  normalizeVideoUrl,
  detectPlatform,
  sanitizeFilename,
  getDownloadDir,
  isPathInsideDir,
  findFfmpeg,
  ensureYtDlpBinary,
  buildYtDlpArgs,
  parseYtDlpLine,
  killProcessTree
} = require('./local_fallback');

const APP_URL = 'https://linkten.app/';

let mainWindow = null;
let tray = null;
let isQuitting = false;
let manualUpdateCheck = false;
const activeLocalRuns = new Map();

function isTrustedOrigin(targetUrl) {
  return (
    targetUrl.startsWith('https://linkten.app') ||
    targetUrl.startsWith('https://video.ardakaratas.com.tr')
  );
}

function isTrustedSender(event) {
  try {
    const senderUrl = event?.senderFrame?.url || event?.sender?.getURL?.() || '';
    return isTrustedOrigin(senderUrl);
  } catch {
    return false;
  }
}

function emitLocalProgress(payload) {
  if (!mainWindow || mainWindow.isDestroyed()) return;
  mainWindow.webContents.send('akis:local-progress', payload);
}

function showAndFocusWindow() {
  if (!mainWindow || mainWindow.isDestroyed()) return;
  if (mainWindow.isMinimized()) mainWindow.restore();
  mainWindow.show();
  mainWindow.focus();
}

function pasteClipboardToWebUI() {
  showAndFocusWindow();
  const url = normalizeVideoUrl(clipboard.readText());
  if (!url || !mainWindow || mainWindow.isDestroyed()) return;
  mainWindow.webContents.send('akis:paste-url', url);
}

function setupPermissionsAndDownloads() {
  const ses = session.defaultSession;

  ses.setPermissionCheckHandler((webContents, permission, requestingOrigin) => {
    if (
      isTrustedOrigin(requestingOrigin) &&
      ['clipboard-read', 'clipboard-write', 'clipboard-sanitized-write'].includes(permission)
    ) {
      return true;
    }
    return false;
  });

  ses.setPermissionRequestHandler((webContents, permission, callback, details) => {
    const origin = details.requestingUrl || '';
    if (
      isTrustedOrigin(origin) &&
      ['clipboard-read', 'clipboard-write', 'clipboard-sanitized-write'].includes(permission)
    ) {
      callback(true);
      return;
    }
    callback(false);
  });

  ses.on('will-download', (_event, item) => {
    item.on('updated', (_e, state) => {
      if (!mainWindow || mainWindow.isDestroyed()) return;
      if (state === 'progressing' && !item.isPaused()) {
        const total = item.getTotalBytes();
        const received = item.getReceivedBytes();
        const ratio = total > 0 ? Math.min(1, received / total) : 0.5;
        mainWindow.setProgressBar(ratio);
      }
    });

    item.once('done', (_e, state) => {
      if (mainWindow && !mainWindow.isDestroyed()) {
        mainWindow.setProgressBar(-1);
      }
      if (state === 'completed' && Notification.isSupported()) {
        const savePath = item.getSavePath();
        const notif = new Notification({
          title: 'Linkten · İndirme tamamlandı',
          body: item.getFilename(),
          icon: path.join(__dirname, 'assets', 'icon.png')
        });
        notif.on('click', () => {
          if (savePath) shell.showItemInFolder(savePath);
        });
        notif.show();
      }
    });
  });
}

function sendUpdateStatus(payload) {
  if (!mainWindow || mainWindow.isDestroyed()) return;
  mainWindow.webContents.send('akis:update-status', payload);
}

function isNewerVersion(remote, current) {
  const r = String(remote || '').replace(/^v/i, '').split('.').map(Number);
  const c = String(current || '').replace(/^v/i, '').split('.').map(Number);
  for (let i = 0; i < 3; i++) {
    const rv = r[i] || 0;
    const cv = c[i] || 0;
    if (rv > cv) return true;
    if (rv < cv) return false;
  }
  return false;
}

const RELEASE_FEED_URL = 'https://linkten.app/static/releases';

async function fallbackCheckGitHubRelease(manual) {
  try {
    const res = await fetch(`${RELEASE_FEED_URL}/latest.yml`, {
      headers: { 'Cache-Control': 'no-cache' }
    });
    if (!res.ok) throw new Error('status ' + res.status);
    const text = await res.text();
    const m = text.match(/^version:\s*([^\s#]+)/m);
    const latestVer = m ? m[1].replace(/^['"]|['"]$/g, '') : app.getVersion();
    if (isNewerVersion(latestVer, app.getVersion())) {
      sendUpdateStatus({ state: 'available', version: latestVer });
    } else {
      sendUpdateStatus({ state: 'up-to-date', version: app.getVersion(), manual });
    }
  } catch {
    if (manual) {
      sendUpdateStatus({
        state: 'error',
        message: 'Güncelleme sunucusuna ulaşılamadı.',
        manual: true
      });
    }
  }
}

function checkForUpdates(manual = false) {
  manualUpdateCheck = manual;
  if (!app.isPackaged) {
    if (manual) {
      sendUpdateStatus({
        state: 'up-to-date',
        version: app.getVersion(),
        manual: true
      });
    }
    return;
  }
  autoUpdater.checkForUpdates().catch(() => {});
}

function setupAutoUpdater() {
  try {
    autoUpdater.setFeedURL({
      provider: 'generic',
      url: RELEASE_FEED_URL
    });
  } catch {
    // Ignore feed init error
  }
  autoUpdater.autoDownload = true;
  autoUpdater.autoInstallOnAppQuit = true;

  autoUpdater.on('update-available', (info) => {
    sendUpdateStatus({
      state: 'available',
      version: info?.version || ''
    });
  });

  autoUpdater.on('download-progress', (progress) => {
    sendUpdateStatus({
      state: 'progress',
      percent: progress?.percent || 0
    });
  });

  autoUpdater.on('update-downloaded', (info) => {
    manualUpdateCheck = false;
    sendUpdateStatus({
      state: 'downloaded',
      version: info?.version || ''
    });
    if (Notification.isSupported() && (!mainWindow || !mainWindow.isFocused())) {
      const notif = new Notification({
        title: `Linkten v${info?.version || ''} hazır`,
        body: 'Uygulamayı yeniden başlatarak yeni sürüme geçebilirsin.',
        icon: path.join(__dirname, 'assets', 'icon.png')
      });
      notif.on('click', () => showAndFocusWindow());
      notif.show();
    }
  });

  autoUpdater.on('update-not-available', () => {
    sendUpdateStatus({
      state: 'up-to-date',
      version: app.getVersion(),
      manual: manualUpdateCheck
    });
    manualUpdateCheck = false;
  });

  autoUpdater.on('error', () => {
    const wasManual = manualUpdateCheck;
    manualUpdateCheck = false;
    fallbackCheckGitHubRelease(wasManual);
  });

  if (app.isPackaged) {
    setTimeout(() => checkForUpdates(false), 4500);
    setInterval(() => checkForUpdates(false), 4 * 60 * 60 * 1000);
  }
}

function createTray() {
  try {
    const iconPath = path.join(
      __dirname,
      'assets',
      process.platform === 'win32' ? 'icon.ico' : 'tray.png'
    );
    tray = new Tray(nativeImage.createFromPath(iconPath));
    tray.setToolTip('Linkten');

    const menu = Menu.buildFromTemplate([
      {
        label: 'Linkten Penceresini Aç',
        click: () => showAndFocusWindow()
      },
      {
        label: 'Panodaki Bağlantıyı İndir',
        click: () => pasteClipboardToWebUI()
      },
      {
        label: 'İndirilenler Klasörünü Aç',
        click: () => shell.openPath(app.getPath('downloads'))
      },
      {
        label: 'Güncellemeleri Denetle',
        click: () => {
          showAndFocusWindow();
          checkForUpdates(true);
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
    tray.on('click', () => {
      if (mainWindow && mainWindow.isVisible() && mainWindow.isFocused()) {
        mainWindow.hide();
      } else {
        showAndFocusWindow();
      }
    });
  } catch {
    // Ignore tray error
  }
}

function createWindow() {
  mainWindow = new BrowserWindow({
    width: 1200,
    height: 840,
    minWidth: 780,
    minHeight: 560,
    backgroundColor: '#08090b',
    title: 'Linkten',
    icon: path.join(
      __dirname,
      'assets',
      process.platform === 'win32' ? 'icon.ico' : 'icon.png'
    ),
    titleBarStyle: 'hidden',
    titleBarOverlay: {
      color: '#08090b',
      symbolColor: '#f6f6f7',
      height: 36
    },
    autoHideMenuBar: true,
    show: false,
    webPreferences: {
      preload: path.join(__dirname, 'preload.js'),
      contextIsolation: true,
      nodeIntegration: false,
      sandbox: true
    }
  });

  mainWindow.webContents.setWindowOpenHandler(({ url }) => {
    if (isTrustedOrigin(url)) {
      return { action: 'allow' };
    }
    shell.openExternal(url);
    return { action: 'deny' };
  });

  mainWindow.webContents.on('did-finish-load', () => {
    mainWindow.webContents
      .insertCSS(`
        body::before {
          content: "";
          position: fixed;
          top: 0;
          left: 0;
          width: 100vw;
          height: 36px;
          background: var(--paper, #08090b);
          border-bottom: 1px solid rgba(255, 255, 255, .05);
          -webkit-app-region: drag;
          z-index: 9998;
          pointer-events: none;
        }
        body {
          padding-top: 20px !important;
        }
        .install-area {
          display: none !important;
        }
      `)
      .catch(() => {});
  });

  mainWindow.loadURL(APP_URL);

  mainWindow.once('ready-to-show', () => {
    mainWindow.show();
  });

  mainWindow.on('close', (event) => {
    if (!isQuitting && tray) {
      event.preventDefault();
      mainWindow.hide();
    }
  });
}

ipcMain.on('akis:theme-changed', (_event, theme) => {
  if (!mainWindow || mainWindow.isDestroyed() || typeof mainWindow.setTitleBarOverlay !== 'function') {
    return;
  }
  const isLight = theme === 'light';
  try {
    mainWindow.setTitleBarOverlay({
      color: isLight ? '#f4f4f6' : '#08090b',
      symbolColor: isLight ? '#111216' : '#f6f6f7',
      height: 36
    });
  } catch {
    // Ignore
  }
});

ipcMain.on('akis:install-update', () => {
  isQuitting = true;
  autoUpdater.quitAndInstall(false, true);
});

ipcMain.on('akis:check-updates', () => {
  checkForUpdates(true);
});

ipcMain.handle('akis:get-app-info', () => ({
  version: app.getVersion(),
  platform: process.platform
}));

ipcMain.handle('akis:start-local-download', async (event, opts = {}) => {
  if (!isTrustedSender(event)) {
    return { ok: false, error: 'Yetkisiz istek kaynağı.' };
  }
  const runId = String(opts?.id || '').trim();
  const normalizedUrl = normalizeVideoUrl(opts?.url);
  if (!runId || !normalizedUrl) {
    return { ok: false, error: 'Geçerli bir video bağlantısı bulunamadı.' };
  }

  const runState = { cancelled: false, child: null };
  activeLocalRuns.set(runId, runState);

  try {
    const outputDir = getDownloadDir(app.getPath('downloads'));
    fs.mkdirSync(outputDir, { recursive: true });

    const ytDlpCmd = await ensureYtDlpBinary({
      userDataDir: app.getPath('userData'),
      resourcesPath: process.resourcesPath || '',
      onStatus: (status) => emitLocalProgress({ id: runId, ...status })
    });
    if (runState.cancelled) {
      return { ok: false, cancelled: true, error: 'İndirme iptal edildi.' };
    }

    const ffmpegLocation = findFfmpeg({
      userDataDir: app.getPath('userData'),
      resourcesPath: process.resourcesPath || ''
    });

    const baseName = opts?.downloadName || opts?.title
      ? sanitizeFilename(opts.downloadName || opts.title)
      : '%(title).80B [%(id)s]';
    const outputTemplate = path.join(outputDir, `${baseName}.%(ext)s`);

    const args = buildYtDlpArgs({
      url: normalizedUrl,
      outputTemplate,
      mode: opts?.mode,
      quality: opts?.quality,
      videoIndex: opts?.videoIndex,
      ffmpegLocation
    });

    emitLocalProgress({
      id: runId,
      statusText: 'Bilgisayardan indiriliyor…',
      details: 'Yerel ağ üzerinden bağlantı kuruluyor',
      progress: null
    });

    return await new Promise((resolve) => {
      const child = spawn(ytDlpCmd, args, {
        shell: false,
        windowsHide: true,
        stdio: ['ignore', 'pipe', 'pipe']
      });
      runState.child = child;
      let capturedFile = '';
      let lastErrLine = '';
      let stdoutBuf = '';
      let stderrBuf = '';

      const handleLine = (rawLine, isErr) => {
        const line = String(rawLine || '').trim();
        if (!line) return;
        const parsed = parseYtDlpLine(line);
        if (parsed?.type === 'file') {
          capturedFile = parsed.filePath;
          return;
        }
        if (parsed?.type === 'progress') {
          if (typeof parsed.progress === 'number' && mainWindow && !mainWindow.isDestroyed()) {
            mainWindow.setProgressBar(Math.max(0.02, Math.min(1, parsed.progress / 100)));
          }
          emitLocalProgress({
            id: runId,
            statusText: parsed.statusText,
            details: parsed.details,
            progress: parsed.progress
          });
          return;
        }
        if (isErr && !line.startsWith('WARNING:')) {
          lastErrLine = line;
        }
      };

      const consumeChunk = (buf, chunk, isErr) => {
        const merged = buf + chunk.toString('utf8');
        const lines = merged.split(/\r?\n/);
        const tail = lines.pop() || '';
        for (const l of lines) handleLine(l, isErr);
        return tail;
      };

      child.stdout.on('data', (chunk) => {
        stdoutBuf = consumeChunk(stdoutBuf, chunk, false);
      });
      child.stderr.on('data', (chunk) => {
        stderrBuf = consumeChunk(stderrBuf, chunk, true);
      });

      child.on('error', (err) => {
        resolve({ ok: false, error: err?.message || 'Yerel motor başlatılamadı.' });
      });

      child.on('close', (code) => {
        if (stdoutBuf) handleLine(stdoutBuf, false);
        if (stderrBuf) handleLine(stderrBuf, true);
        if (mainWindow && !mainWindow.isDestroyed()) {
          mainWindow.setProgressBar(-1);
        }
        if (runState.cancelled) {
          resolve({ ok: false, cancelled: true, error: 'İndirme iptal edildi.' });
          return;
        }
        if (code !== 0 || !capturedFile || !isPathInsideDir(capturedFile, outputDir) || !fs.existsSync(capturedFile)) {
          resolve({
            ok: false,
            error: lastErrLine || 'Bilgisayardan yerel indirme tamamlanamadı.'
          });
          return;
        }
        const stat = fs.statSync(capturedFile);
        if (Notification.isSupported()) {
          const notif = new Notification({
            title: 'Linkten · Yerel indirme tamamlandı',
            body: path.basename(capturedFile),
            icon: path.join(__dirname, 'assets', 'icon.png')
          });
          notif.on('click', () => shell.showItemInFolder(capturedFile));
          notif.show();
        }
        resolve({
          ok: true,
          filePath: capturedFile,
          title: opts?.title || path.basename(capturedFile, path.extname(capturedFile)),
          platform: detectPlatform(normalizedUrl),
          size: stat.size
        });
      });
    });
  } catch (err) {
    return { ok: false, error: err?.message || 'Bilgisayardan yerel indirme başarısız oldu.' };
  } finally {
    activeLocalRuns.delete(runId);
    if (mainWindow && !mainWindow.isDestroyed()) {
      mainWindow.setProgressBar(-1);
    }
  }
});

ipcMain.handle('akis:cancel-local-download', (event, runId) => {
  if (!isTrustedSender(event)) return { ok: false };
  const runState = activeLocalRuns.get(String(runId || '').trim());
  if (!runState) return { ok: false };
  runState.cancelled = true;
  if (runState.child) {
    killProcessTree(runState.child);
  }
  return { ok: true };
});

ipcMain.handle('akis:open-local-file', async (event, filePath) => {
  if (!isTrustedSender(event)) return { ok: false };
  const downloadDir = getDownloadDir(app.getPath('downloads'));
  if (!isPathInsideDir(filePath, downloadDir) || !fs.existsSync(filePath)) {
    return { ok: false };
  }
  await shell.openPath(path.resolve(filePath));
  return { ok: true };
});

ipcMain.handle('akis:show-local-folder', (event, filePath) => {
  if (!isTrustedSender(event)) return { ok: false };
  const downloadDir = getDownloadDir(app.getPath('downloads'));
  if (!isPathInsideDir(filePath, downloadDir) || !fs.existsSync(filePath)) {
    return { ok: false };
  }
  shell.showItemInFolder(path.resolve(filePath));
  return { ok: true };
});

const gotLock = app.requestSingleInstanceLock();
if (!gotLock) {
  app.quit();
} else {
  app.on('second-instance', () => {
    showAndFocusWindow();
  });

  app.whenReady().then(() => {
    app.setAppUserModelId('app.linkten.desktop');
    setupPermissionsAndDownloads();
    createWindow();
    createTray();
    setupAutoUpdater();

    try {
      globalShortcut.register('CommandOrControl+Shift+A', () => {
        pasteClipboardToWebUI();
      });
    } catch {
      // Ignore shortcut error
    }
  });
}

app.on('before-quit', () => {
  isQuitting = true;
  for (const runState of activeLocalRuns.values()) {
    runState.cancelled = true;
    if (runState.child) killProcessTree(runState.child);
  }
  activeLocalRuns.clear();
  globalShortcut.unregisterAll();
});

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') {
    app.quit();
  }
});
