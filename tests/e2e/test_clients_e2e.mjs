import assert from 'node:assert/strict';
import crypto from 'node:crypto';
import fs from 'node:fs';
import Module, { createRequire } from 'node:module';
import os from 'node:os';
import path from 'node:path';
import test from 'node:test';
import { fileURLToPath } from 'node:url';
import vm from 'node:vm';

const require = createRequire(import.meta.url);

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const ROOT = path.resolve(__dirname, '..', '..');

function loadExtensionHarness({ fetchImpl } = {}) {
  const cookiesSet = [];
  const cookiesRemoved = [];
  const downloads = [];
  const storageLocal = new Map();
  const storageSession = new Map();
  const alarms = new Map();
  const tabsCreated = [];
  let messageListener = null;
  let alarmListener = null;

  const event = () => ({ addListener() {} });
  const chrome = {
    runtime: {
      onInstalled: event(),
      onStartup: event(),
      onMessage: { addListener(fn) { messageListener = fn; } },
      lastError: null
    },
    cookies: {
      async get({ name }) {
        return storageLocal.has('cookie:' + name) ? { value: storageLocal.get('cookie:' + name) } : null;
      },
      async getAll() {
        return [];
      },
      async set(details) {
        cookiesSet.push(details);
        storageLocal.set('cookie:' + details.name, details.value);
      },
      async remove(details) {
        cookiesRemoved.push(details);
        storageLocal.delete('cookie:' + details.name);
      }
    },
    storage: {
      local: {
        get(keys, cb) {
          const out = {};
          const arr = Array.isArray(keys) ? keys : [keys];
          for (const k of arr) {
            if (storageLocal.has(k)) out[k] = storageLocal.get(k);
          }
          if (cb) cb(out);
          return Promise.resolve(out);
        },
        async set(obj) {
          for (const [k, v] of Object.entries(obj)) storageLocal.set(k, v);
        },
        async remove(keys) {
          for (const k of (Array.isArray(keys) ? keys : [keys])) storageLocal.delete(k);
        }
      },
      session: {
        async get(keys) {
          const out = {};
          if (keys == null) {
            for (const [k, v] of storageSession.entries()) out[k] = v;
            return out;
          }
          const arr = Array.isArray(keys) ? keys : [keys];
          for (const k of arr) {
            if (storageSession.has(k)) out[k] = storageSession.get(k);
          }
          return out;
        },
        async set(obj) {
          for (const [k, v] of Object.entries(obj)) storageSession.set(k, v);
        },
        async remove(keys) {
          for (const k of (Array.isArray(keys) ? keys : [keys])) storageSession.delete(k);
        }
      }
    },
    alarms: {
      onAlarm: { addListener(fn) { alarmListener = fn; } },
      create(name, info) { alarms.set(name, info); },
      async clear(name) { alarms.delete(name); }
    },
    action: { async setBadgeBackgroundColor() {}, async setBadgeText() {} },
    tabs: {
      onUpdated: event(),
      onActivated: event(),
      async create(opts) { tabsCreated.push(opts); return { id: tabsCreated.length }; },
      async get() { return null; },
      async sendMessage() {}
    },
    contextMenus: {
      onClicked: event(),
      async removeAll() {},
      create(_props, cb) { if (cb) cb(); }
    },
    downloads: {
      async download(opts) { downloads.push(opts); return downloads.length; }
    },
    scripting: { async executeScript() { return []; } }
  };

  const ctx = vm.createContext({
    chrome,
    fetch: fetchImpl || (async () => ({ ok: true, json: async () => ({}) })),
    URL,
    URLSearchParams,
    console,
    setTimeout() { return 1; },
    clearTimeout() {}
  });
  const bgSource = fs.readFileSync(path.join(ROOT, 'eklenti', 'background.js'), 'utf8');
  vm.runInContext(bgSource, ctx);

  const sendMessage = (msg, sender = {}) => new Promise((resolve) => {
    messageListener(msg, sender, resolve);
  });

  return {
    ctx,
    chrome,
    cookiesSet,
    cookiesRemoved,
    downloads,
    storageLocal,
    storageSession,
    alarms,
    tabsCreated,
    alarmListener,
    sendMessage
  };
}

function loadElectronWithMocks() {
  const ipcHandlers = new Map();
  const ipcListeners = new Map();
  const exposedApis = new Map();
  const openedExternalUrls = [];
  const winLoadedUrls = [];
  const winEvents = new Map();
  const webContentsEvents = new Map();
  let windowOpenHandler = null;
  let browserWindowOpts = null;
  let readyPromise = null;

  const mockElectron = {
    app: {
      isPackaged: false,
      getVersion: () => '1.1.0',
      getPath: (name) => path.join(os.tmpdir(), 'linkten-e2e-' + name),
      requestSingleInstanceLock: () => true,
      setAppUserModelId() {},
      quit() {},
      on() {},
      whenReady: () => {
        readyPromise = Promise.resolve();
        return readyPromise;
      }
    },
    BrowserWindow: class MockBrowserWindow {
      constructor(opts) {
        browserWindowOpts = opts;
        this.webContents = {
          setWindowOpenHandler(fn) { windowOpenHandler = fn; },
          on(ev, fn) { webContentsEvents.set(ev, fn); },
          insertCSS: async () => {},
          send() {},
          getURL: () => 'https://linkten.app/'
        };
      }
      isDestroyed() { return false; }
      isMinimized() { return false; }
      isFocused() { return true; }
      isVisible() { return true; }
      restore() {}
      show() {}
      hide() {}
      focus() {}
      setProgressBar() {}
      setTitleBarOverlay() {}
      loadURL(u) { winLoadedUrls.push(u); }
      loadFile(p) { winLoadedUrls.push('file://' + p); }
      on(ev, fn) { winEvents.set(ev, fn); }
      once(ev, fn) { winEvents.set(ev, fn); }
    },
    ipcMain: {
      handle(ch, fn) { ipcHandlers.set(ch, fn); },
      on(ch, fn) { ipcListeners.set(ch, fn); }
    },
    ipcRenderer: {
      invoke: (ch, ...args) => ipcHandlers.get(ch)?.({ senderFrame: { url: 'https://linkten.app/' } }, ...args),
      on() {},
      send() {},
      removeListener() {}
    },
    contextBridge: {
      exposeInMainWorld(name, api) { exposedApis.set(name, api); }
    },
    shell: {
      openExternal: async (u) => { openedExternalUrls.push(u); },
      openPath: async () => '',
      showItemInFolder() {}
    },
    clipboard: { readText: () => '' },
    Tray: class { setToolTip() {} setContextMenu() {} on() {} },
    Menu: { buildFromTemplate: (t) => t },
    Notification: class { static isSupported() { return false; } on() {} show() {} },
    globalShortcut: { register() {}, unregisterAll() {} },
    nativeImage: { createFromPath: () => ({}) },
    session: {
      defaultSession: {
        setPermissionCheckHandler() {},
        setPermissionRequestHandler() {},
        on() {}
      }
    }
  };

  const mockUpdater = {
    autoUpdater: {
      setFeedURL() {},
      on() {},
      checkForUpdates: async () => {},
      quitAndInstall() {}
    }
  };

  const origLoad = Module._load;
  const mainPath = require.resolve(path.join(ROOT, 'electron', 'main.js'));
  const preloadPath = require.resolve(path.join(ROOT, 'electron', 'preload.js'));
  delete require.cache[mainPath];
  delete require.cache[preloadPath];

  Module._load = function (request, parent, isMain) {
    if (request === 'electron') return mockElectron;
    if (request === 'electron-updater') return mockUpdater;
    return origLoad.call(this, request, parent, isMain);
  };

  try {
    require(mainPath);
    // Provide minimal DOM globals for preload execution
    globalThis.window = { addEventListener() {} };
    globalThis.document = { documentElement: { dataset: {}, contains: () => false }, getElementById: () => null };
    globalThis.MutationObserver = class { observe() {} };
    require(preloadPath);
  } finally {
    Module._load = origLoad;
    delete globalThis.window;
    delete globalThis.document;
    delete globalThis.MutationObserver;
  }

  return {
    ipcHandlers,
    ipcListeners,
    exposedApis,
    openedExternalUrls,
    winLoadedUrls,
    winEvents,
    webContentsEvents,
    getWindowOpenHandler: () => windowOpenHandler,
    getBrowserWindowOpts: () => browserWindowOpts,
    waitReady: () => readyPromise
  };
}

const CANONICAL_SAMPLES = [
  ['https://www.youtube.com/watch?v=jNQXAC9IVRw', 'YouTube'],
  ['https://youtu.be/jNQXAC9IVRw', 'YouTube'],
  ['https://music.youtube.com/watch?v=jNQXAC9IVRw', 'YouTube Music'],
  ['https://open.spotify.com/track/4cOdK2wGLETKBW3PvgPWqT', 'Spotify'],
  ['https://www.instagram.com/reel/C0abc123/', 'Instagram'],
  ['https://www.tiktok.com/@creator/video/7123456789012345678', 'TikTok'],
  ['https://x.com/user/status/1234567890', 'X'],
  ['https://www.facebook.com/watch/?v=1234567890', 'Facebook'],
  ['https://www.reddit.com/r/videos/comments/abc123/sample_title/', 'Reddit'],
  ['https://soundcloud.com/artist/sample-track', 'SoundCloud'],
  ['https://clips.twitch.tv/HandsomeSpotlessClip', 'Twitch'],
  ['https://www.pinterest.com/pin/123456789012345/', 'Pinterest'],
  ['https://www.threads.net/@user/post/C9abc123', 'Threads'],
  ['https://bsky.app/profile/user.bsky.social/post/3kabcdef', 'Bluesky'],
  ['https://vimeo.com/123456789', 'Vimeo']
];

// =========================================================================
// Chrome Extension (eklenti/) E2E Contracts
// =========================================================================

test('F11-ext: eklenti/background.js uses COOKIE_NAME=video_auth, path=/, and clears legacy video_member', async () => {
  const h = loadExtensionHarness();
  assert.equal(vm.runInContext('COOKIE_NAME', h.ctx), 'video_auth');

  await h.sendMessage({ type: 'AKIS_SET_TOKEN', token: 'tok-abc-123', remember: true });
  assert.ok(h.cookiesSet.length >= 1);
  assert.equal(h.cookiesSet[0].name, 'video_auth');
  assert.equal(h.cookiesSet[0].path, '/');

  await h.sendMessage({ type: 'AKIS_CLEAR_TOKEN' });
  const removedNames = new Set(h.cookiesRemoved.map((c) => c.name));
  assert.equal(removedNames.has('video_auth'), true, 'must clear video_auth');
  assert.equal(removedNames.has('video_member'), true, 'must clear legacy video_member');
});

test('F11-ext: eklenti/background.js persists tracked jobs in chrome.storage.session and uses chrome.alarms', async () => {
  const src = fs.readFileSync(path.join(ROOT, 'eklenti', 'background.js'), 'utf8');
  assert.match(src, /chrome\.storage\.session/, 'tracked jobs must persist in chrome.storage.session');
  assert.match(src, /chrome\.alarms/, 'polling must survive MV3 service worker sleep via chrome.alarms');
  const manifest = JSON.parse(fs.readFileSync(path.join(ROOT, 'eklenti', 'manifest.json'), 'utf8'));
  assert.equal(manifest.permissions.includes('alarms'), true, 'manifest.json must declare alarms permission');
});

test('F11-ext: image job (media_type === "image") triggers /archive instead of /file', async () => {
  const h = loadExtensionHarness({
    fetchImpl: async (url) => ({
      ok: true,
      async json() {
        if (url.endsWith('/session')) return { authenticated: true };
        if (url.endsWith('/inspect')) return { id: 'jobimg01' };
        return { id: 'jobimg01', status: 'complete', media_type: 'image', title: 'Gallery' };
      }
    })
  });
  await h.sendMessage({ type: 'AKIS_TRACK_JOB', jobId: 'jobimg01', autoDownload: true });
  await new Promise((r) => setImmediate(r));
  assert.equal(h.downloads.length, 1);
  assert.match(h.downloads[0].url, /\/jobs\/jobimg01\/archive$/, 'image jobs must download /archive');
});

test('F11-ext: eklenti supports all 14 canonical platforms, TikTok /photo/, Spotify, YT playlist, and rejects unknown URLs', () => {
  const h = loadExtensionHarness();
  for (const [url, expected] of CANONICAL_SAMPLES) {
    const res = vm.runInContext(`normalizeVideoUrl(${JSON.stringify(url)})`, h.ctx);
    assert.ok(res, `eklenti must accept ${expected} URL: ${url}`);
    if (expected === 'YouTube Music') {
      assert.ok(['YouTube', 'YouTube Music'].includes(res.platform));
    } else {
      assert.equal(res.platform, expected);
    }
  }
  const tkPhoto = vm.runInContext(`normalizeVideoUrl('https://www.tiktok.com/@creator/photo/7123456789012345678')`, h.ctx);
  assert.equal(tkPhoto?.platform, 'TikTok', 'TikTok photo URL must be supported');

  const ytPl = vm.runInContext(`normalizeVideoUrl('https://www.youtube.com/playlist?list=PLrAXtmErZgOeiKm4sgNOknGvNjby9efdf')`, h.ctx);
  assert.equal(ytPl?.platform, 'YouTube', 'YouTube playlist URL must be supported');

  const unknown = vm.runInContext(`normalizeVideoUrl('https://unknown-site.example/video/123')`, h.ctx);
  assert.equal(unknown, null, 'Unknown URL must return null');
});

const AKIS_BRAND_RE = /(?<![\p{L}\p{N}_])Akış(?![\p{L}\p{N}_])/u;

test('F11-ext: eklenti zero Akış/old-domain branding and popup.css accessibility rules', () => {
  const manifest = fs.readFileSync(path.join(ROOT, 'eklenti', 'manifest.json'), 'utf8');
  const bg = fs.readFileSync(path.join(ROOT, 'eklenti', 'background.js'), 'utf8');
  const popupJs = fs.readFileSync(path.join(ROOT, 'eklenti', 'popup.js'), 'utf8');
  const popupCss = fs.readFileSync(path.join(ROOT, 'eklenti', 'popup.css'), 'utf8');

  for (const [name, txt] of [['manifest.json', manifest], ['background.js', bg], ['popup.js', popupJs]]) {
    assert.equal(txt.includes('video.ardakaratas.com.tr'), false, `${name} still references video.ardakaratas.com.tr`);
    assert.equal(AKIS_BRAND_RE.test(txt), false, `${name} still contains user-facing Akış branding`);
  }
  assert.match(popupCss, /:focus-visible/, 'popup.css must include :focus-visible');
  assert.match(popupCss, /prefers-reduced-motion/, 'popup.css must support prefers-reduced-motion');
});

test('F11-ext-boundary: rejects http:// direct streams and requires confirm === true for ephemeral cookie retry', async () => {
  const h = loadExtensionHarness();
  const resDirect = await h.sendMessage({ type: 'AKIS_DOWNLOAD_DIRECT', url: 'http://cdn.example/v.mp4', title: 'bad' });
  assert.equal(resDirect.ok, false);
  const resCookies = await h.sendMessage({ type: 'AKIS_RETRY_WITH_COOKIES', jobId: 'j1', platform: 'X', confirm: false });
  assert.equal(resCookies.ok, false);
});

// =========================================================================
// Electron Desktop (electron/) E2E Contracts
// =========================================================================

test('F11-electron: isTrustedOrigin strictly validates URL origin (blocks linkten.app.evil.com and legacy domain)', async () => {
  const env = loadElectronWithMocks();
  await env.waitReady();
  const openHandler = env.getWindowOpenHandler();
  assert.equal(typeof openHandler, 'function');

  assert.equal(openHandler({ url: 'https://linkten.app/ayarlar' }).action, 'allow');
  assert.equal(openHandler({ url: 'https://linkten.app.evil.com/' }).action, 'deny', 'prefix attack must be denied');
  assert.equal(openHandler({ url: 'https://video.ardakaratas.com.tr/' }).action, 'deny', 'legacy origin must be denied');
  assert.equal(openHandler({ url: 'http://linkten.app/' }).action, 'deny', 'insecure http must be denied');
});

test('F11-electron: all IPC handlers reject untrusted sender origin', async () => {
  const env = loadElectronWithMocks();
  await env.waitReady();

  const evilEvent = { senderFrame: { url: 'https://evil.example/pwn.html' }, sender: { getURL: () => 'https://evil.example/pwn.html' } };
  for (const ch of ['akis:start-local-download', 'akis:cancel-local-download', 'akis:open-local-file', 'akis:show-local-folder', 'akis:get-app-info']) {
    const handler = env.ipcHandlers.get(ch);
    assert.ok(handler, `missing IPC handler ${ch}`);
    const out = await handler(evilEvent, { id: '1', url: 'https://youtu.be/jNQXAC9IVRw' });
    if (out && typeof out === 'object' && 'ok' in out) {
      assert.equal(out.ok, false, `${ch} must reject untrusted sender`);
    } else {
      assert.equal(out, null, `${ch} must reject untrusted sender`);
    }
  }

  // Check ipcMain.on handlers enforce isTrustedSender in source
  const mainSrc = fs.readFileSync(path.join(ROOT, 'electron', 'main.js'), 'utf8');
  for (const onCh of ['akis:theme-changed', 'akis:install-update', 'akis:check-updates']) {
    const idx = mainSrc.indexOf(`ipcMain.on('${onCh}'`);
    assert.ok(idx !== -1, `missing listener ${onCh}`);
    const slice = mainSrc.slice(idx, idx + 300);
    assert.match(slice, /isTrustedSender\(/, `${onCh} must check isTrustedSender(event)`);
  }
});

test('F11-electron: preload exposes startGoogleAuth() and main.js supports single-use 127.0.0.1 OAuth loopback', async () => {
  const env = loadElectronWithMocks();
  await env.waitReady();
  const api = env.exposedApis.get('akisDesktop');
  assert.ok(api, 'akisDesktop bridge must be exposed');
  assert.equal(typeof api.startGoogleAuth, 'function', 'preload.js must expose startGoogleAuth()');

  const mainSrc = fs.readFileSync(path.join(ROOT, 'electron', 'main.js'), 'utf8');
  assert.match(mainSrc, /127\.0\.0\.1/, 'loopback OAuth must bind 127.0.0.1');
  assert.match(mainSrc, /desktop-auth/, 'loopback OAuth must open /desktop-auth');
});

test('F11-electron: offline fallback, Downloads/Linkten, zero Akış branding, and GitHub updater alignment', () => {
  const mainSrc = fs.readFileSync(path.join(ROOT, 'electron', 'main.js'), 'utf8');
  const preloadSrc = fs.readFileSync(path.join(ROOT, 'electron', 'preload.js'), 'utf8');
  const pkg = JSON.parse(fs.readFileSync(path.join(ROOT, 'electron', 'package.json'), 'utf8'));

  assert.equal(AKIS_BRAND_RE.test(preloadSrc), false, 'preload.js must not contain user-facing Akış branding');
  assert.equal(AKIS_BRAND_RE.test(mainSrc), false, 'main.js must not contain user-facing Akış branding');
  assert.match(mainSrc, /did-fail-load/, 'main.js must handle did-fail-load offline fallback');
  const fallback = require(path.join(ROOT, 'electron', 'local_fallback.js'));
  assert.equal(path.basename(fallback.getDownloadDir('/tmp/Downloads')), 'Linkten');
  assert.ok(pkg.build?.publish, 'electron/package.json must define publish config');
});

test('F11-electron: local_fallback.js supports all 14 canonical platforms and returns empty/null for unknown URLs', () => {
  const fallback = require(path.join(ROOT, 'electron', 'local_fallback.js'));
  for (const [url, expected] of CANONICAL_SAMPLES) {
    const det = fallback.detectPlatform(url);
    if (expected === 'YouTube Music') {
      assert.ok(['YouTube', 'YouTube Music'].includes(det), `detectPlatform failed for ${url}: ${det}`);
    } else {
      assert.equal(det, expected, `detectPlatform mismatch for ${url}: got ${det}`);
    }
    const norm = fallback.normalizeVideoUrl(url);
    assert.ok(norm, `normalizeVideoUrl returned null for ${url}`);
  }
  assert.equal(fallback.detectPlatform('https://unknown-site.example/video/1'), '', 'unknown URL must not default to X');
  assert.equal(fallback.normalizeVideoUrl('https://unknown-site.example/video/1'), null);
});

test('F11-electron-boundary: local_fallback path traversal guard & yt-dlp SHA-256 rejection', async () => {
  const fallback = require(path.join(ROOT, 'electron', 'local_fallback.js'));
  const dir = fallback.getDownloadDir(path.join(os.tmpdir(), 'Downloads'));
  assert.equal(fallback.isPathInsideDir(path.join(dir, '..', 'evil.exe'), dir), false);
  const args = fallback.buildYtDlpArgs({
    url: 'https://vimeo.com/123456789',
    outputTemplate: path.join(dir, 'clip.%(ext)s'),
    mode: 'video',
    quality: 720,
    ffmpegLocation: 'ffmpeg'
  });
  assert.ok(args.includes('--no-config'));
  assert.equal(args[args.indexOf('--') + 1], 'https://vimeo.com/123456789');

  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), 'linkten-e2e-sha-'));
  try {
    const asset = fallback.ytDlpAssetName(process.platform, process.arch);
    const payload = Buffer.alloc(120 * 1024, 0x42);
    await assert.rejects(
      () => fallback.ensureYtDlpBinary({
        userDataDir: tmpDir,
        fetchImpl: async () => ({
          ok: true,
          status: 200,
          text: async () => `${'f'.repeat(64)}  ${asset}\n`,
          arrayBuffer: async () => payload
        })
      }),
      /SHA-256/
    );
  } finally {
    fs.rmSync(tmpDir, { recursive: true, force: true });
  }
});

// =========================================================================
// Centralized static/platforms.js Parity Contract (F9 / M6)
// =========================================================================

test('F9-platforms: static/platforms.js exists, detects all 14 platforms, and never defaults unknown URLs to X', () => {
  const platformsFile = path.join(ROOT, 'static', 'platforms.js');
  assert.equal(fs.existsSync(platformsFile), true, 'static/platforms.js must exist as canonical source of truth');
  const code = fs.readFileSync(platformsFile, 'utf8');
  const ctx = vm.createContext({ window: {}, globalThis: {}, URL, URLSearchParams, module: { exports: {} } });
  vm.runInContext(code, ctx);
  const topDetect = typeof ctx.detectPlatform === 'function'
    ? ctx.detectPlatform
    : vm.runInContext('typeof detectPlatform === "function" ? detectPlatform : null', ctx);
  const candidates = [
    ctx.window?.LinktenPlatforms,
    ctx.globalThis?.LinktenPlatforms,
    ctx.LinktenPlatforms,
    ctx.window?.AkisPlatforms,
    ctx.globalThis?.AkisPlatforms,
    ctx.AkisPlatforms,
    ctx.module?.exports,
    typeof topDetect === 'function' ? { detectPlatform: topDetect } : null,
    typeof ctx.window?.detectPlatform === 'function' ? { detectPlatform: ctx.window.detectPlatform } : null,
    typeof ctx.globalThis?.detectPlatform === 'function' ? { detectPlatform: ctx.globalThis.detectPlatform } : null,
  ];
  const api = candidates.find((c) => c && typeof c.detectPlatform === 'function');
  assert.ok(api && typeof api.detectPlatform === 'function', 'static/platforms.js must expose detectPlatform');

  for (const [url, expected] of CANONICAL_SAMPLES) {
    const got = api.detectPlatform(url);
    assert.equal(got, expected, `platforms.js failed for ${url}: expected ${expected}, got ${got}`);
  }
  assert.ok(!api.detectPlatform('https://unknown-site.example/watch?v=1'), 'unknown URL must return falsy/null, never X');
});
