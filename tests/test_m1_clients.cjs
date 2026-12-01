const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const http = require('node:http');
const os = require('node:os');
const path = require('node:path');
const vm = require('node:vm');
const Module = require('node:module');
const { execFileSync } = require('node:child_process');

const { chromium } = require(
  process.env.PLAYWRIGHT_MODULE ||
    'C:/Users/ardak/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright'
);

const ROOT = path.resolve(__dirname, '..');

function loadElectronMainWithMocks() {
  const mainPath = path.join(ROOT, 'electron', 'main.js');
  delete require.cache[mainPath];

  const ipcOn = new Map();
  const ipcHandle = new Map();
  const openedExternal = [];
  const titleBarOverlays = [];
  const quitAndInstallCalls = [];
  const checkForUpdatesCalls = [];
  const winListeners = new Map();
  let windowOpenHandler = null;
  let readyResolve = null;
  const readyPromise = new Promise((resolve) => {
    readyResolve = resolve;
  });

  const mockWebContents = {
    setWindowOpenHandler(fn) {
      windowOpenHandler = fn;
    },
    on(evt, fn) {
      winListeners.set(evt, fn);
    },
    insertCSS: async () => {},
    send: () => {}
  };

  class MockBrowserWindow {
    constructor() {
      this.webContents = mockWebContents;
      this.destroyed = false;
    }
    loadURL() {}
    once() {}
    on() {}
    isDestroyed() {
      return this.destroyed;
    }
    isMinimized() {
      return false;
    }
    show() {}
    focus() {}
    setTitleBarOverlay(opts) {
      titleBarOverlays.push(opts);
    }
    setProgressBar() {}
  }

  const mockApp = {
    isPackaged: false,
    requestSingleInstanceLock: () => true,
    whenReady: () => readyPromise,
    on: () => {},
    setAppUserModelId: () => {},
    getVersion: () => '2.1.0',
    getPath: (name) => path.join(os.tmpdir(), 'linkten-test-' + name),
    quit: () => {}
  };

  const mockAutoUpdater = {
    autoDownload: false,
    autoInstallOnAppQuit: false,
    setFeedURL: () => {},
    on: () => {},
    checkForUpdates: async () => {
      checkForUpdatesCalls.push(true);
    },
    quitAndInstall: (...args) => {
      quitAndInstallCalls.push(args);
    }
  };

  const mockElectron = {
    app: mockApp,
    BrowserWindow: MockBrowserWindow,
    ipcMain: {
      on: (ch, fn) => ipcOn.set(ch, fn),
      handle: (ch, fn) => ipcHandle.set(ch, fn)
    },
    shell: {
      openExternal: (u) => {
        openedExternal.push(u);
        return Promise.resolve();
      },
      openPath: async () => '',
      showItemInFolder: () => {}
    },
    clipboard: { readText: () => '' },
    Tray: class {
      setToolTip() {}
      setContextMenu() {}
      on() {}
    },
    Menu: { buildFromTemplate: () => ({}) },
    Notification: Object.assign(class { show() {} on() {} }, { isSupported: () => false }),
    globalShortcut: { register: () => true, unregisterAll: () => {} },
    nativeImage: { createFromPath: () => ({}) },
    session: {
      defaultSession: {
        setPermissionCheckHandler: () => {},
        setPermissionRequestHandler: () => {},
        on: () => {}
      }
    }
  };

  const origLoad = Module._load;
  Module._load = function (request, parent, isMain) {
    if (request === 'electron') return mockElectron;
    if (request === 'electron-updater') return { autoUpdater: mockAutoUpdater };
    return origLoad.apply(this, arguments);
  };

  let exported;
  try {
    exported = require(mainPath);
  } finally {
    Module._load = origLoad;
  }

  return {
    exported,
    ipcOn,
    ipcHandle,
    openedExternal,
    titleBarOverlays,
    quitAndInstallCalls,
    checkForUpdatesCalls,
    mockApp,
    triggerReady: async () => {
      readyResolve();
      await readyPromise;
      await new Promise((r) => setImmediate(r));
      return { windowOpenHandler, winListeners };
    }
  };
}

test('Group 1: Chrome extension uses video_auth on path=/, clears dual cookies, and zip matches eklenti/', async () => {
  let msgHandler = null;
  const cookieCalls = { get: [], set: [], remove: [] };
  const storageStore = { sessionToken: 'tok-ext-123' };
  const downloads = [];

  const sandbox = {
    URL,
    Set,
    Map,
    Math,
    String,
    Number,
    Array,
    Promise,
    JSON,
    console,
    setTimeout,
    clearTimeout,
    fetch: async () => ({ ok: true, status: 200, json: async () => ({ ok: true }) }),
    chrome: {
      storage: {
        local: {
          async get(keys) {
            const out = {};
            for (const k of keys) {
              if (k in storageStore) out[k] = storageStore[k];
            }
            return out;
          },
          async set(obj) {
            Object.assign(storageStore, obj);
          },
          async remove(keys) {
            for (const k of keys) delete storageStore[k];
          }
        }
      },
      cookies: {
        async get(opts) {
          cookieCalls.get.push(opts);
          return { value: 'cookie-auth-val' };
        },
        async set(opts) {
          cookieCalls.set.push(opts);
        },
        async remove(opts) {
          cookieCalls.remove.push(opts);
        },
        async getAll() {
          return [];
        }
      },
      downloads: {
        async download(opts) {
          downloads.push(opts);
          return 1;
        }
      },
      action: { setBadgeText: async () => {}, setBadgeBackgroundColor: async () => {} },
      contextMenus: { removeAll: (cb) => cb?.(), create: () => {}, onClicked: { addListener: () => {} } },
      runtime: {
        onInstalled: { addListener: () => {} },
        onStartup: { addListener: () => {} },
        onMessage: {
          addListener(fn) {
            msgHandler = fn;
          }
        }
      },
      tabs: {
        onUpdated: { addListener: () => {} },
        onActivated: { addListener: () => {} },
        sendMessage: async () => {}
      }
    }
  };

  const bgCode = fs.readFileSync(path.join(ROOT, 'eklenti', 'background.js'), 'utf8');
  vm.runInNewContext(bgCode, sandbox);
  assert.equal(typeof msgHandler, 'function');

  const sendMsg = (msg) =>
    new Promise((resolve) => {
      msgHandler(msg, {}, resolve);
    });

  // AKIS_SET_TOKEN writes video_auth on path=/
  const setRes = await sendMsg({ type: 'AKIS_SET_TOKEN', token: 'new-token-xyz', remember: true });
  assert.equal(setRes.ok, true);
  assert.equal(cookieCalls.set.length, 1);
  assert.deepEqual(
    {
      url: cookieCalls.set[0].url,
      name: cookieCalls.set[0].name,
      value: cookieCalls.set[0].value,
      path: cookieCalls.set[0].path,
      secure: cookieCalls.set[0].secure,
      httpOnly: cookieCalls.set[0].httpOnly
    },
    {
      url: 'https://linkten.app/',
      name: 'video_auth',
      value: 'new-token-xyz',
      path: '/',
      secure: true,
      httpOnly: true
    }
  );

  // AKIS_GET_TOKEN reads video_auth
  const getRes = await sendMsg({ type: 'AKIS_GET_TOKEN' });
  assert.equal(getRes.token, 'cookie-auth-val');
  assert.deepEqual(JSON.parse(JSON.stringify(cookieCalls.get[0])), { url: 'https://linkten.app/', name: 'video_auth' });

  // AKIS_DOWNLOAD_FILE syncs video_auth on path=/ before downloading
  const dlRes = await sendMsg({ type: 'AKIS_DOWNLOAD_FILE', jobId: 'a'.repeat(32) });
  assert.equal(dlRes.ok, true);
  assert.equal(cookieCalls.set.length, 2);
  assert.equal(cookieCalls.set[1].name, 'video_auth');
  assert.equal(cookieCalls.set[1].path, '/');
  assert.equal(downloads[0].url, `https://linkten.app/api/jobs/${'a'.repeat(32)}/file`);

  // AKIS_CLEAR_TOKEN removes both video_auth and legacy video_member on / and /indir
  const clearRes = await sendMsg({ type: 'AKIS_CLEAR_TOKEN' });
  assert.equal(clearRes.ok, true);
  assert.equal(storageStore.sessionToken, undefined);
  const removedPairs = cookieCalls.remove.map((r) => `${r.url}|${r.name}`).sort();
  assert.deepEqual(removedPairs, [
    'https://linkten.app/indir|video_auth',
    'https://linkten.app/indir|video_member',
    'https://linkten.app/|video_auth',
    'https://linkten.app/|video_member'
  ]);

  // Verify zip package parity against eklenti/
  const pyBin = process.platform === 'win32' ? 'python' : 'python3';
  const zipReport = execFileSync(
    pyBin,
    [
      '-c',
      [
        'import hashlib, json, pathlib, zipfile',
        "z = zipfile.ZipFile('static/linkten-chrome-extension.zip')",
        "root = pathlib.Path('eklenti')",
        'names = z.namelist()',
        'diffs = [n for n in names if hashlib.sha256(z.read(n)).digest() != hashlib.sha256((root / n).read_bytes()).digest()]',
        'print(json.dumps({"names": names, "diffs": diffs}))'
      ].join('; ')
    ],
    { cwd: ROOT, encoding: 'utf8' }
  );
  const parsedZip = JSON.parse(zipReport);
  assert.equal(parsedZip.names.length, 12);
  assert.deepEqual(parsedZip.diffs, []);
  assert.ok(!parsedZip.names.some((n) => n.includes('.DS_Store') || n.includes('Thumbs.db') || n.includes('.git')));
});

test('Group 2: Electron isTrustedOrigin, isTrustedSender, navigation guards, and all 9 IPC handlers', async () => {
  const ctx = loadElectronMainWithMocks();
  const { windowOpenHandler, winListeners } = await ctx.triggerReady();
  const { isTrustedOrigin, isTrustedSender } = ctx.exported;

  // isTrustedOrigin strict checks
  assert.equal(isTrustedOrigin('https://linkten.app'), true);
  assert.equal(isTrustedOrigin('https://linkten.app/'), true);
  assert.equal(isTrustedOrigin('https://linkten.app/ayarlar'), true);
  for (const bad of [
    'https://linkten.app.attacker.com',
    'https://linkten.app.attacker.com/',
    'https://linkten.app:8443',
    'https://linkten.app@evil.com',
    'http://linkten.app',
    'https://evil.example',
    'about:blank',
    'file:///etc/passwd',
    '',
    null,
    undefined,
    123
  ]) {
    assert.equal(isTrustedOrigin(bad), false, `Expected false for ${String(bad)}`);
  }

  // isTrustedSender checks (must NOT fall back to sender.getURL when senderFrame.url is '')
  assert.equal(
    isTrustedSender({ senderFrame: { url: '' }, sender: { getURL: () => 'https://linkten.app/' } }),
    false
  );
  assert.equal(
    isTrustedSender({ senderFrame: { url: 'https://linkten.app.attacker.com/' }, sender: { getURL: () => 'https://linkten.app/' } }),
    false
  );
  assert.equal(isTrustedSender(null), false);
  assert.equal(
    isTrustedSender({ senderFrame: { url: 'https://linkten.app/' }, sender: { getURL: () => 'https://linkten.app/' } }),
    true
  );

  // will-navigate guard
  const navHandler = winListeners.get('will-navigate');
  assert.equal(typeof navHandler, 'function');
  let preventedBad = false;
  navHandler({ preventDefault: () => { preventedBad = true; } }, 'https://linkten.app.attacker.com/');
  assert.equal(preventedBad, true);
  let preventedGood = false;
  navHandler({ preventDefault: () => { preventedGood = true; } }, 'https://linkten.app/profil');
  assert.equal(preventedGood, false);

  // setWindowOpenHandler protocol restriction
  assert.equal(typeof windowOpenHandler, 'function');
  assert.deepEqual(windowOpenHandler({ url: 'javascript:alert(1)' }), { action: 'deny' });
  assert.deepEqual(windowOpenHandler({ url: 'file:///etc/passwd' }), { action: 'deny' });
  assert.equal(ctx.openedExternal.length, 0);
  assert.deepEqual(windowOpenHandler({ url: 'https://accounts.google.com/o/oauth2/v2/auth' }), { action: 'deny' });
  assert.equal(ctx.openedExternal.length, 1);

  // Test all 9 IPC handlers against untrusted sender
  const untrusted = { senderFrame: { url: 'https://linkten.app.attacker.com/' }, sender: { getURL: () => 'https://linkten.app/' } };
  const trusted = { senderFrame: { url: 'https://linkten.app/' }, sender: { getURL: () => 'https://linkten.app/' } };

  ctx.ipcOn.get('akis:theme-changed')(untrusted, 'light');
  assert.equal(ctx.titleBarOverlays.length, 0);
  ctx.ipcOn.get('akis:theme-changed')(trusted, 'light');
  assert.equal(ctx.titleBarOverlays.length, 1);

  ctx.ipcOn.get('akis:install-update')(untrusted);
  assert.equal(ctx.quitAndInstallCalls.length, 0);
  ctx.ipcOn.get('akis:install-update')(trusted);
  assert.equal(ctx.quitAndInstallCalls.length, 1);

  ctx.mockApp.isPackaged = true;
  ctx.ipcOn.get('akis:check-updates')(untrusted);
  assert.equal(ctx.checkForUpdatesCalls.length, 0);
  ctx.ipcOn.get('akis:check-updates')(trusted);
  assert.equal(ctx.checkForUpdatesCalls.length, 1);

  assert.equal(ctx.ipcHandle.get('akis:get-app-info')(untrusted), null);
  assert.deepEqual(ctx.ipcHandle.get('akis:get-app-info')(trusted), {
    version: '2.1.0',
    platform: process.platform
  });

  const startDlBad = await ctx.ipcHandle.get('akis:start-local-download')(untrusted, { id: '1', url: 'https://youtu.be/dQw4w9WgXcQ' });
  assert.equal(startDlBad.ok, false);
  const cancelDlBad = await ctx.ipcHandle.get('akis:cancel-local-download')(untrusted, '1');
  assert.equal(cancelDlBad.ok, false);
  const openFileBad = await ctx.ipcHandle.get('akis:open-local-file')(untrusted, 'C:\\temp\\a.mp4');
  assert.equal(openFileBad.ok, false);
  const showFolderBad = await ctx.ipcHandle.get('akis:show-local-folder')(untrusted, 'C:\\temp\\a.mp4');
  assert.equal(showFolderBad.ok, false);
  const startAuthBad = await ctx.ipcHandle.get('akis:start-google-auth')(untrusted);
  assert.equal(startAuthBad.ok, false);

  // Verify preload exposes startGoogleAuth
  const preloadCode = fs.readFileSync(path.join(ROOT, 'electron', 'preload.js'), 'utf8');
  assert.match(preloadCode, /startGoogleAuth:\s*\(\)\s*=>\s*ipcRenderer\.invoke\(['"]akis:start-google-auth['"]\)/);
});

function httpRequest(url, options = {}) {
  return new Promise((resolve, reject) => {
    const req = http.request(url, options, (res) => {
      const chunks = [];
      res.on('data', (c) => chunks.push(c));
      res.on('end', () => {
        resolve({
          status: res.statusCode,
          headers: res.headers,
          body: Buffer.concat(chunks).toString('utf8')
        });
      });
    });
    req.on('error', reject);
    if (options.body) req.write(options.body);
    req.end();
  });
}

test('Group 3: Electron OAuth loopback server, desktop-auth fragment bridge, and app.js browser integration', async () => {
  const ctx = loadElectronMainWithMocks();
  await ctx.triggerReady();
  const trusted = { senderFrame: { url: 'https://linkten.app/' }, sender: { getURL: () => 'https://linkten.app/' } };
  const startAuthHandler = ctx.ipcHandle.get('akis:start-google-auth');

  // 1) Wrong state returns 403 and keeps server alive; valid credential completes once and closes server
  {
    const flowPromise = startAuthHandler(trusted);
    await new Promise((r) => setTimeout(r, 40));
    const opened = ctx.openedExternal.pop();
    const authUrl = new URL(opened);
    assert.equal(authUrl.origin, 'https://linkten.app');
    assert.equal(authUrl.pathname, '/desktop-auth');
    const port = Number(authUrl.searchParams.get('port'));
    const state = authUrl.searchParams.get('state');
    assert.ok(port >= 1024 && port <= 65535);
    assert.match(state, /^[A-Za-z0-9_-]{16,128}$/);

    // Wrong state via POST and GET -> 403, server stays open
    const wrongPost = await httpRequest(`http://127.0.0.1:${port}/callback`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ state: 'wrong-state', credential: 'tok' })
    });
    assert.equal(wrongPost.status, 403);

    const wrongGet = await httpRequest(`http://127.0.0.1:${port}/callback?state=wrong-state&credential=tok`);
    assert.equal(wrongGet.status, 403);

    // Fragment bridge HTML served cleanly with nonce CSP
    const bridgeHtml = await httpRequest(`http://127.0.0.1:${port}/callback`);
    assert.equal(bridgeHtml.status, 200);
    assert.match(bridgeHtml.headers['content-security-policy'], /script-src 'nonce-[a-f0-9]+'/);
    assert.match(bridgeHtml.body, /fetch\('\/callback'/);

    // Oversized POST (>16,384 bytes) returns HTTP 413 JSON (not ECONNRESET) and keeps server alive
    const oversizedPost = await httpRequest(`http://127.0.0.1:${port}/callback`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ state, credential: 'x'.repeat(32768) })
    });
    assert.equal(oversizedPost.status, 413);
    assert.deepEqual(JSON.parse(oversizedPost.body), {
      ok: false,
      error: 'İstek boyutu çok büyük.'
    });

    // Valid state + credential -> 200 & resolves & closes server
    const okPost = await httpRequest(`http://127.0.0.1:${port}/callback`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ state, credential: 'id-token-123' })
    });
    assert.equal(okPost.status, 200);

    const result = await flowPromise;
    assert.deepEqual(result, { ok: true, credential: 'id-token-123' });

    // Port must be closed immediately (single-use)
    await assert.rejects(() => httpRequest(`http://127.0.0.1:${port}/callback`), /ECONNREFUSED/);
  }

  // 2) access_token via loopback POST works equally cleanly
  {
    const flowPromise = startAuthHandler(trusted);
    await new Promise((r) => setTimeout(r, 40));
    const authUrl = new URL(ctx.openedExternal.pop());
    const port = Number(authUrl.searchParams.get('port'));
    const state = authUrl.searchParams.get('state');

    const okPost = await httpRequest(`http://127.0.0.1:${port}/callback`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ state, access_token: 'ya29.access-token-abc' })
    });
    assert.equal(okPost.status, 200);
    const result = await flowPromise;
    assert.deepEqual(result, { ok: true, access_token: 'ya29.access-token-abc' });
  }

  // 3) Playwright end-to-end: (a) desktop-auth.html -> real loopback server; (b) index.html + app.js -> /api/auth/google
  const staticMime = {
    '.html': 'text/html; charset=utf-8',
    '.js': 'application/javascript; charset=utf-8',
    '.css': 'text/css; charset=utf-8',
    '.svg': 'image/svg+xml',
    '.png': 'image/png',
    '.webmanifest': 'application/manifest+json'
  };

  const staticServer = http.createServer((req, res) => {
    const u = new URL(req.url || '/', 'http://127.0.0.1');
    if (u.pathname === '/indir/api/session') {
      res.writeHead(200, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ authenticated: false, google_client_id: 'cid-playwright-test' }));
      return;
    }
    let rel = u.pathname === '/indir/desktop-auth'
      ? 'static/desktop-auth.html'
      : u.pathname === '/indir/'
        ? 'static/index.html'
        : u.pathname.replace(/^\/indir\//, '');
    const filePath = path.join(ROOT, rel);
    if (!filePath.startsWith(path.join(ROOT, 'static')) || !fs.existsSync(filePath)) {
      res.writeHead(404);
      res.end('Not found');
      return;
    }
    const ext = path.extname(filePath);
    res.writeHead(200, { 'Content-Type': staticMime[ext] || 'application/octet-stream' });
    fs.createReadStream(filePath).pipe(res);
  });
  await new Promise((resolve) => staticServer.listen(0, '127.0.0.1', resolve));
  const staticPort = staticServer.address().port;

  const browser = await chromium.launch({ channel: 'chrome', headless: true });
  try {
    // (a) Real desktop-auth.html -> real electron/main.js loopback HTTP server
    const flowPromise = startAuthHandler(trusted);
    await new Promise((r) => setTimeout(r, 40));
    const opened = new URL(ctx.openedExternal.pop());
    const loopPort = opened.searchParams.get('port');
    const loopState = opened.searchParams.get('state');

    const deskPage = await browser.newPage();
    const deskErrors = [];
    deskPage.on('pageerror', (e) => deskErrors.push(e.message));
    await deskPage.addInitScript(() => {
      window.google = {
        accounts: {
          id: {
            initialize(cfg) {
              window.__gsiCallback = cfg.callback;
            },
            renderButton(el) {
              el.innerHTML = '<button id="stubGsiBtn" type="button">Google</button>';
            },
            prompt() {}
          }
        }
      };
    });
    await deskPage.route('https://accounts.google.com/**', (route) => route.abort());
    await deskPage.goto(
      `http://127.0.0.1:${staticPort}/indir/desktop-auth?port=${encodeURIComponent(loopPort)}&state=${encodeURIComponent(loopState)}`,
      { waitUntil: 'domcontentloaded' }
    );
    await deskPage.waitForFunction(() => typeof window.__gsiCallback === 'function');
    await deskPage.evaluate(() => window.__gsiCallback({ credential: 'id-tok-playwright' }));
    const loopResult = await flowPromise;
    assert.deepEqual(loopResult, { ok: true, credential: 'id-tok-playwright' });
    await deskPage.waitForFunction(() => document.getElementById('title')?.textContent?.includes('tamamlandı'));
    assert.deepEqual(deskErrors, []);
    await deskPage.close();

    // (b) index.html + app.js desktop Google button with both credential and access_token
    for (const tokenCase of [
      { ok: true, credential: 'id-tok-appjs' },
      { ok: true, access_token: 'ya29.access-tok-appjs' }
    ]) {
      const appPage = await browser.newPage();
      const appErrors = [];
      let popupOpened = false;
      appPage.on('pageerror', (e) => appErrors.push(e.message));
      appPage.on('popup', () => {
        popupOpened = true;
      });
      await appPage.addInitScript((ret) => {
        window.__startGoogleCalls = 0;
        window.akisDesktop = {
          isDesktop: true,
          async startGoogleAuth() {
            window.__startGoogleCalls += 1;
            return ret;
          }
        };
      }, tokenCase);

      let authed = false;
      const googlePosts = [];
      await appPage.route('https://accounts.google.com/**', (route) => route.abort());
      await appPage.route('**/*', async (route) => {
        const u = new URL(route.request().url());
        if (u.pathname === '/indir/api/session') {
          return route.fulfill({
            json: { authenticated: authed, email: authed ? 'u@example.com' : null, google_client_id: 'cid-app-test' }
          });
        }
        if (u.pathname === '/indir/api/auth/google') {
          googlePosts.push(route.request().postDataJSON());
          authed = true;
          return route.fulfill({ json: { ok: true } });
        }
        if (u.pathname === '/indir/api/jobs') {
          return route.fulfill({ json: { items: [], authenticated: authed } });
        }
        return route.continue();
      });

      await appPage.goto(`http://127.0.0.1:${staticPort}/indir/`, { waitUntil: 'networkidle' });
      // Ensure v2 #login editorial layout is preserved and clickable
      await appPage.click('#guestLoginNav');
      await appPage.waitForSelector('#googleSignInBtn', { state: 'visible' });
      await appPage.click('#googleSignInBtn');
      await appPage.waitForFunction(() => !document.getElementById('panel').hidden);

      const calls = await appPage.evaluate(() => window.__startGoogleCalls);
      assert.equal(calls, 1);
      assert.equal(popupOpened, false);
      assert.equal(googlePosts.length, 1);
      if (tokenCase.credential) {
        assert.deepEqual(googlePosts[0], { credential: 'id-tok-appjs' });
      } else {
        assert.deepEqual(googlePosts[0], { access_token: 'ya29.access-tok-appjs' });
      }
      assert.deepEqual(appErrors, []);
      await appPage.close();
    }
  } finally {
    await browser.close();
    staticServer.close();
  }
});
