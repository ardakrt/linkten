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
const crypto = require('crypto');
const fs = require('fs');
const http = require('http');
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
const TRUSTED_ORIGINS = new Set(['https://linkten.app']);

let mainWindow = null;
let tray = null;
let isQuitting = false;
let manualUpdateCheck = false;
let activeAuthFlow = null;
const activeLocalRuns = new Map();

function isTrustedOrigin(targetUrl) {
  if (typeof targetUrl !== 'string' || !targetUrl) return false;
  try {
    return TRUSTED_ORIGINS.has(new URL(targetUrl).origin);
  } catch {
    return false;
  }
}

function isTrustedSender(event) {
  try {
    if (!event) return false;
    const senderUrl = event.senderFrame
      ? String(event.senderFrame.url || '')
      : String(event.sender?.getURL?.() || '');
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
        click: () => {
          const targetDir = getDownloadDir(app.getPath('downloads'));
          fs.mkdirSync(targetDir, { recursive: true });
          shell.openPath(targetDir);
        }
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
  const usesCustomTitleBar = process.platform === 'win32' || process.platform === 'darwin';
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
    ...(usesCustomTitleBar
      ? {
          titleBarStyle: 'hidden',
          titleBarOverlay: {
            color: '#08090b',
            symbolColor: '#f6f6f7',
            height: 36
          }
        }
      : {}),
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
    try {
      const parsed = new URL(String(url || ''));
      if (parsed.protocol === 'https:' || parsed.protocol === 'http:') {
        shell.openExternal(parsed.href);
      }
    } catch {
      // Ignore invalid external URL
    }
    return { action: 'deny' };
  });

  mainWindow.webContents.on('will-navigate', (event, targetUrl) => {
    if (!isTrustedOrigin(targetUrl)) {
      event.preventDefault();
    }
  });

  mainWindow.webContents.on('did-finish-load', () => {
    const dragBarCss =
      process.platform === 'win32' || process.platform === 'darwin'
        ? `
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
        }`
        : '';
    mainWindow.webContents
      .insertCSS(`
        ${dragBarCss}
        .install-area {
          display: none !important;
        }
      `)
      .catch(() => {});
  });

  mainWindow.webContents.on('did-fail-load', (_event, errorCode, _desc, validatedURL, isMainFrame) => {
    if (!isMainFrame || errorCode === -3) return;
    if (String(validatedURL || '').startsWith('data:')) return;
    const offlineHtml = `<!doctype html><html lang="tr"><head><meta charset="utf-8"><title>Bağlantı Yok · Linkten</title><style>body{margin:0;min-height:100vh;display:grid;place-items:center;background:#08090b;color:#f6f6f7;font-family:-apple-system,Segoe UI,sans-serif;padding:24px}.card{max-width:420px;padding:28px;border-radius:20px;border:1px solid rgba(255,255,255,.14);background:rgba(255,255,255,.04);text-align:center}h1{margin:0 0 10px;font-size:20px}p{margin:0 0 18px;color:#a9abb3;font-size:13.5px;line-height:1.55}button{border:0;border-radius:10px;padding:10px 18px;background:#f6f6f7;color:#08090b;font-weight:600;cursor:pointer}</style></head><body><div class="card"><h1>Linkten’e ulaşılamıyor</h1><p>İnternet bağlantını kontrol et veya sunucu geçici olarak kapalıysa birkaç saniye sonra tekrar dene.</p><button onclick="location.href='${APP_URL}'">Tekrar dene</button></div></body></html>`;
    mainWindow.loadURL('data:text/html;charset=utf-8,' + encodeURIComponent(offlineHtml));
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

ipcMain.on('akis:theme-changed', (event, theme) => {
  if (!isTrustedSender(event)) return;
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

ipcMain.on('akis:install-update', (event) => {
  if (!isTrustedSender(event)) return;
  isQuitting = true;
  autoUpdater.quitAndInstall(false, true);
});

ipcMain.on('akis:check-updates', (event) => {
  if (!isTrustedSender(event)) return;
  checkForUpdates(true);
});

ipcMain.handle('akis:get-app-info', (event) => {
  if (!isTrustedSender(event)) return null;
  return {
    version: app.getVersion(),
    platform: process.platform
  };
});

function statesEqual(expected, actual) {
  if (typeof expected !== 'string' || typeof actual !== 'string' || !expected) return false;
  const a = Buffer.from(expected, 'utf8');
  const b = Buffer.from(actual, 'utf8');
  return a.length === b.length && crypto.timingSafeEqual(a, b);
}

function normalizeLoopbackToken(body) {
  const credential =
    typeof body?.credential === 'string' && body.credential.length > 0 && body.credential.length <= 4096
      ? body.credential
      : '';
  const accessToken =
    typeof body?.access_token === 'string' &&
    body.access_token.length > 0 &&
    body.access_token.length <= 4096 &&
    /^[\x21-\x7e]+$/.test(body.access_token)
      ? body.access_token
      : '';
  if (!credential && !accessToken) return null;
  const out = { ok: true };
  if (credential) out.credential = credential;
  if (accessToken) out.access_token = accessToken;
  return out;
}

function buildCallbackBridgeHtml(nonce) {
  return `<!doctype html>
<html lang="tr">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Linkten · Oturum Doğrulanıyor</title>
  <style nonce="${nonce}">
    :root { color-scheme: dark; }
    body {
      margin: 0; min-height: 100vh; display: grid; place-items: center;
      background: #08090b; color: #f6f6f7;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
    }
    .card {
      max-width: 420px; padding: 28px 26px; border-radius: 18px;
      background: rgba(255,255,255,.04); border: 1px solid rgba(255,255,255,.12);
      text-align: center; line-height: 1.5;
    }
    h1 { margin: 0 0 8px; font-size: 18px; font-weight: 650; }
    p { margin: 0; font-size: 13.5px; color: #a9abb3; }
  </style>
</head>
<body>
  <div class="card">
    <h1 id="title">Oturum doğrulanıyor…</h1>
    <p id="msg">Linkten masaüstü uygulamasına dönülüyor.</p>
  </div>
  <script nonce="${nonce}">
    (async () => {
      const title = document.getElementById('title');
      const msg = document.getElementById('msg');
      const hashParams = new URLSearchParams(location.hash ? location.hash.slice(1) : '');
      const queryParams = new URLSearchParams(location.search || '');
      const state = hashParams.get('state') || queryParams.get('state') || '';
      const credential = hashParams.get('credential') || queryParams.get('credential') || '';
      const access_token = hashParams.get('access_token') || queryParams.get('access_token') || '';
      try { history.replaceState(null, '', '/callback'); } catch {}
      if (!state || (!credential && !access_token)) {
        title.textContent = 'Oturum tamamlanamadı';
        msg.textContent = 'Eksik kimlik bilgisi. Lütfen Linkten uygulamasından tekrar dene.';
        return;
      }
      try {
        const res = await fetch('/callback', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ state, credential, access_token })
        });
        if (!res.ok) throw new Error('HTTP ' + res.status);
        title.textContent = 'Giriş tamamlandı';
        msg.textContent = 'Bu sekmeyi kapatıp Linkten masaüstü uygulamasına dönebilirsin.';
      } catch {
        title.textContent = 'Bağlantı doğrulanamadı';
        msg.textContent = 'Lütfen Linkten uygulamasından giriş işlemini yeniden başlat.';
      }
    })();
  </script>
</body>
</html>`;
}

function buildCallbackDoneHtml(nonce) {
  return `<!doctype html>
<html lang="tr">
<head>
  <meta charset="utf-8">
  <title>Linkten · Giriş Tamamlandı</title>
  <style nonce="${nonce}">
    body { margin: 0; min-height: 100vh; display: grid; place-items: center; background: #08090b; color: #f6f6f7; font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif; }
    .card { max-width: 420px; padding: 28px 26px; border-radius: 18px; background: rgba(255,255,255,.04); border: 1px solid rgba(255,255,255,.12); text-align: center; }
  </style>
</head>
<body>
  <div class="card"><h1>Giriş tamamlandı</h1><p>Bu sekmeyi kapatıp Linkten uygulamasına dönebilirsin.</p></div>
</body>
</html>`;
}

function cancelActiveAuthFlow(reason = 'Google oturumu iptal edildi.') {
  if (!activeAuthFlow) return;
  const current = activeAuthFlow;
  activeAuthFlow = null;
  current.finish({ ok: false, cancelled: true, error: reason });
}

function startGoogleAuthFlow() {
  if (activeAuthFlow) {
    cancelActiveAuthFlow('Yeni bir Google giriş isteği başlatıldı.');
  }

  const expectedState = crypto.randomBytes(24).toString('base64url');
  return new Promise((resolve) => {
    let settled = false;
    let timer = null;
    let server = null;

    const cleanup = () => {
      if (timer) {
        clearTimeout(timer);
        timer = null;
      }
      if (activeAuthFlow && activeAuthFlow.server === server) {
        activeAuthFlow = null;
      }
      if (server) {
        try {
          server.close();
          server.closeAllConnections?.();
        } catch {
          // Ignore close errors
        }
      }
    };

    const finish = (result) => {
      if (settled) return;
      settled = true;
      cleanup();
      if (result.ok) {
        showAndFocusWindow();
      }
      resolve(result);
    };

    const sendJson = (res, status, payload, onDone) => {
      if (res.writableEnded) return;
      const headers = { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store' };
      if (status === 413) headers.Connection = 'close';
      res.writeHead(status, headers);
      res.end(JSON.stringify(payload), onDone);
    };

    server = http.createServer((req, res) => {
      let urlObj;
      try {
        urlObj = new URL(req.url || '/', 'http://127.0.0.1');
      } catch {
        res.writeHead(400, { 'Content-Type': 'text/plain; charset=utf-8' });
        res.end('Bad Request');
        return;
      }

      if (urlObj.pathname !== '/callback') {
        res.writeHead(404, { 'Content-Type': 'text/plain; charset=utf-8' });
        res.end('Not Found');
        return;
      }

      if (req.method === 'GET') {
        const qState = urlObj.searchParams.get('state') || '';
        const qCred = urlObj.searchParams.get('credential') || '';
        const qAccess = urlObj.searchParams.get('access_token') || '';
        if (qCred || qAccess) {
          if (!statesEqual(expectedState, qState)) {
            res.writeHead(403, { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store' });
            res.end(JSON.stringify({ ok: false, error: 'Geçersiz oturum durumu.' }));
            return;
          }
          const tokenPayload = normalizeLoopbackToken({ credential: qCred, access_token: qAccess });
          if (!tokenPayload) {
            res.writeHead(400, { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store' });
            res.end(JSON.stringify({ ok: false, error: 'Geçersiz kimlik bilgisi.' }));
            return;
          }
          if (settled) {
            res.writeHead(409, { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store' });
            res.end(JSON.stringify({ ok: false, error: 'Oturum zaten tamamlandı.' }));
            return;
          }
          const nonce = crypto.randomBytes(16).toString('hex');
          res.writeHead(200, {
            'Content-Type': 'text/html; charset=utf-8',
            'Cache-Control': 'no-store',
            'Content-Security-Policy': `default-src 'none'; style-src 'nonce-${nonce}'; base-uri 'none'; form-action 'none'`
          });
          res.end(buildCallbackDoneHtml(nonce));
          finish(tokenPayload);
          return;
        }

        const nonce = crypto.randomBytes(16).toString('hex');
        res.writeHead(200, {
          'Content-Type': 'text/html; charset=utf-8',
          'Cache-Control': 'no-store',
          'Content-Security-Policy': `default-src 'none'; script-src 'nonce-${nonce}'; style-src 'nonce-${nonce}'; connect-src 'self'; base-uri 'none'; form-action 'none'`
        });
        res.end(buildCallbackBridgeHtml(nonce));
        return;
      }

      if (req.method === 'POST') {
        const chunks = [];
        let total = 0;
        let tooLarge = false;
        req.on('error', () => {});
        req.on('data', (chunk) => {
          if (tooLarge || settled) return;
          total += chunk.length;
          if (total > 16384) {
            tooLarge = true;
            req.pause();
            sendJson(res, 413, { ok: false, error: 'İstek boyutu çok büyük.' }, () => {
              req.destroy();
            });
            return;
          }
          chunks.push(chunk);
        });
        req.on('end', () => {
          if (tooLarge || settled) return;
          let body;
          try {
            body = JSON.parse(Buffer.concat(chunks).toString('utf8'));
          } catch {
            res.writeHead(400, { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store' });
            res.end(JSON.stringify({ ok: false, error: 'Geçersiz JSON.' }));
            return;
          }
          if (!statesEqual(expectedState, body?.state)) {
            res.writeHead(403, { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store' });
            res.end(JSON.stringify({ ok: false, error: 'Geçersiz oturum durumu.' }));
            return;
          }
          const tokenPayload = normalizeLoopbackToken(body);
          if (!tokenPayload) {
            res.writeHead(400, { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store' });
            res.end(JSON.stringify({ ok: false, error: 'Geçersiz Google kimlik bilgisi.' }));
            return;
          }
          if (settled) {
            res.writeHead(409, { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store' });
            res.end(JSON.stringify({ ok: false, error: 'Oturum zaten tamamlandı.' }));
            return;
          }
          res.writeHead(200, { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store' });
          res.end(JSON.stringify({ ok: true }));
          finish(tokenPayload);
        });
        return;
      }

      res.writeHead(405, { 'Content-Type': 'text/plain; charset=utf-8' });
      res.end('Method Not Allowed');
    });

    server.on('error', () => {
      finish({ ok: false, error: 'Yerel Google oturum sunucusu başlatılamadı.' });
    });

    server.listen(0, '127.0.0.1', () => {
      if (settled) {
        cleanup();
        return;
      }
      const address = server.address();
      const port = address && typeof address === 'object' ? address.port : 0;
      if (!port) {
        finish({ ok: false, error: 'Yerel Google oturum portu alınamadı.' });
        return;
      }
      activeAuthFlow = { server, finish };
      timer = setTimeout(() => {
        finish({ ok: false, error: 'Google ile giriş zaman aşımına uğradı. Tekrar dene.' });
      }, 5 * 60 * 1000);
      if (typeof timer.unref === 'function') timer.unref();

      const authUrl = `${APP_URL}desktop-auth?port=${encodeURIComponent(String(port))}&state=${encodeURIComponent(expectedState)}`;
      Promise.resolve(shell.openExternal(authUrl)).catch(() => {
        finish({ ok: false, error: 'Tarayıcı açılamadı.' });
      });
    });
  });
}

ipcMain.handle('akis:start-google-auth', async (event) => {
  if (!isTrustedSender(event)) {
    return { ok: false, error: 'Yetkisiz istek kaynağı.' };
  }
  return startGoogleAuthFlow();
});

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
  cancelActiveAuthFlow('Uygulama kapatıldı.');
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

module.exports = {
  isTrustedOrigin,
  isTrustedSender,
  startGoogleAuthFlow
};
