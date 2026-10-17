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
const path = require('path');

const APP_URL = 'https://video.ardakaratas.com.tr/indir/';

let mainWindow = null;
let tray = null;
let isQuitting = false;
let manualUpdateCheck = false;

function normalizeVideoUrl(raw) {
  if (!raw || typeof raw !== 'string') return null;
  try {
    const u = new URL(raw.trim());
    if (u.protocol !== 'https:') return null;
    const host = u.hostname.toLowerCase();
    const cleanPath = u.pathname.replace(/\/+$/, '');

    if (host === 'youtu.be') {
      const m = cleanPath.match(/^\/([A-Za-z0-9_-]{11})$/);
      return m ? `https://youtu.be/${m[1]}` : null;
    }
    if (['youtube.com', 'www.youtube.com', 'm.youtube.com', 'music.youtube.com'].includes(host)) {
      const v = u.searchParams.get('v') || '';
      if (cleanPath === '/watch' && /^[A-Za-z0-9_-]{11}$/.test(v)) {
        return `https://www.youtube.com/watch?v=${v}`;
      }
      const sm = cleanPath.match(/^\/(shorts|embed)\/([A-Za-z0-9_-]{11})$/);
      return sm ? `https://www.youtube.com/${sm[1]}/${sm[2]}` : null;
    }
    if (['x.com', 'www.x.com', 'twitter.com', 'www.twitter.com', 'mobile.twitter.com'].includes(host)) {
      const xm = cleanPath.match(/^\/((?:[^/]+\/status|i\/(?:web\/)?status)\/\d+(?:\/video\/\d+)?)/);
      return xm ? `https://x.com/${xm[1]}` : null;
    }
    if (['instagram.com', 'www.instagram.com'].includes(host)) {
      const im = cleanPath.match(/^\/(p|reel|reels|tv)\/([A-Za-z0-9_-]+)/);
      return im ? `https://www.instagram.com/${im[1]}/${im[2]}/` : null;
    }
    if (['tiktok.com', 'www.tiktok.com', 'm.tiktok.com'].includes(host)) {
      const tm = cleanPath.match(/^(\/@[\w.-]+\/video\/\d+|\/t\/[A-Za-z0-9_-]+)/);
      return tm ? `https://www.tiktok.com${tm[1]}` : null;
    }
    if (['vm.tiktok.com', 'vt.tiktok.com'].includes(host)) {
      const vm = cleanPath.match(/^\/([A-Za-z0-9_-]+)$/);
      return vm ? `https://${host}/${vm[1]}` : null;
    }
    return null;
  } catch {
    return null;
  }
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
      requestingOrigin.startsWith('https://video.ardakaratas.com.tr') &&
      ['clipboard-read', 'clipboard-sanitized-write'].includes(permission)
    ) {
      return true;
    }
    return false;
  });

  ses.setPermissionRequestHandler((webContents, permission, callback, details) => {
    const origin = details.requestingUrl || '';
    if (
      origin.startsWith('https://video.ardakaratas.com.tr') &&
      ['clipboard-read', 'clipboard-sanitized-write'].includes(permission)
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
          title: 'Akış · İndirme tamamlandı',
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

const RELEASE_FEED_URL = 'https://video.ardakaratas.com.tr/indir/static/releases';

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
        title: `Akış v${info?.version || ''} hazır`,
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
    tray.setToolTip('Akış');

    const menu = Menu.buildFromTemplate([
      {
        label: 'Akış Penceresini Aç',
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
    title: 'Akış',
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
    if (url.startsWith('https://video.ardakaratas.com.tr/')) {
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

const gotLock = app.requestSingleInstanceLock();
if (!gotLock) {
  app.quit();
} else {
  app.on('second-instance', () => {
    showAndFocusWindow();
  });

  app.whenReady().then(() => {
    app.setAppUserModelId('tr.com.ardakaratas.akis');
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
  globalShortcut.unregisterAll();
});

app.on('window-all-closed', () => {
  if (process.platform !== 'darwin') {
    app.quit();
  }
});
