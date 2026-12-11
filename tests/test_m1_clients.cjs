const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const { execFileSync } = require('node:child_process');

const ROOT = path.resolve(__dirname, '..');
const plain = (v) => JSON.parse(JSON.stringify(v));

function createMockElement(id = '', tag = 'div') {
  const listeners = {};
  const classes = new Set();
  const attrs = {};
  const el = {
    id,
    tagName: tag.toUpperCase(),
    hidden: false,
    disabled: false,
    checked: id === 'remember' || id === 'inPageToggle',
    value: '',
    textContent: '',
    placeholder: '',
    inputMode: '',
    src: '',
    type: '',
    className: '',
    dataset: {},
    style: {},
    children: [],
    classList: {
      add(c) {
        classes.add(c);
      },
      remove(c) {
        classes.delete(c);
      },
      toggle(c, force) {
        if (force === undefined) {
          if (classes.has(c)) classes.delete(c);
          else classes.add(c);
        } else if (force) {
          classes.add(c);
        } else {
          classes.delete(c);
        }
      },
      contains(c) {
        return classes.has(c);
      }
    },
    addEventListener(evt, fn) {
      if (!listeners[evt]) listeners[evt] = [];
      listeners[evt].push(fn);
    },
    async dispatch(evt, eventObj = {}) {
      const e = { preventDefault() {}, target: el, ...eventObj };
      for (const fn of listeners[evt] || []) {
        await fn(e);
      }
    },
    focus() {
      el._focused = true;
    },
    remove() {},
    append(...items) {
      el.children.push(...items);
    },
    replaceChildren(...items) {
      el.children = [...items];
    },
    getAttribute(k) {
      return k === 'src' ? el.src : attrs[k];
    },
    setAttribute(k, v) {
      attrs[k] = String(v);
    },
    querySelectorAll() {
      return [];
    }
  };
  return el;
}

function buildPopupHarness({ onFetch, onSendMessage, activeTabUrl = null } = {}) {
  const elements = new Map();
  const getEl = (id) => {
    if (!elements.has(id)) {
      elements.set(id, createMockElement(id));
    }
    return elements.get(id);
  };
  // Pre-populate elements mirroring popup.html initial hidden states
  for (const hiddenId of [
    'loginSection',
    'panelSection',
    'extFooter',
    'twoFactorForm',
    'twoFactorResendBtn',
    'detectedPlatform',
    'result',
    'busy',
    'video',
    'thumbnail',
    'completed',
    'retryButton',
    'videoEntries',
    'qualitySettings',
    'message',
    'recoveryCard',
    'recoveryStreams',
    'recoveryActions',
    'cancelButton',
    'vipBadge',
    'userPill',
    'clearUrlBtn',
    'userChip',
    'resultPlatformBadge',
    'photoReadyRow',
    'collectionBox',
    'audioFormatBar',
    'fineOptions',
    'extChapterList',
    'extSubtitleRow',
    'extAudioFlags',
    'activeJobsBox',
    'musicSearchBox',
    'shareJobBtn',
    'photoGrid',
    'recentHistoryBox'
  ]) {
    getEl(hiddenId).hidden = true;
  }
  getEl('authHeading').textContent = 'Giriş yap';
  getEl('authIntro').textContent = 'Devam etmek için Linkten hesabınla oturum aç.';

  const openedTabs = [];
  const storageLocal = { inPageButton: true };

  const sandbox = {
    URL,
    URLSearchParams,
    Intl,
    Set,
    Map,
    Math,
    String,
    Number,
    Boolean,
    Array,
    Object,
    Promise,
    JSON,
    Error,
    console,
    setTimeout: () => 1,
    clearTimeout: () => {},
    navigator: { clipboard: { readText: async () => '' } },
    document: {
      getElementById: (id) => getEl(id),
      createElement: (tag) => createMockElement('', tag),
      execCommand: () => false,
      body: createMockElement('body', 'body')
    },
    fetch: async (url, opts = {}) => {
      if (onFetch) return onFetch(url, opts);
      return { ok: true, status: 200, json: async () => ({ authenticated: false }) };
    },
    chrome: {
      runtime: {
        sendMessage(payload, cb) {
          Promise.resolve(onSendMessage ? onSendMessage(payload) : {}).then((res) => cb?.(res || {}));
        }
      },
      tabs: {
        async query() {
          return activeTabUrl ? [{ id: 42, url: activeTabUrl }] : [];
        },
        create(opts) {
          openedTabs.push(opts);
        }
      },
      storage: {
        local: {
          get(keys, cb) {
            cb?.(storageLocal);
          },
          set(obj) {
            Object.assign(storageLocal, obj);
          }
        }
      }
    }
  };

  const popupCode = fs.readFileSync(path.join(ROOT, 'eklenti', 'popup.js'), 'utf8');
  vm.runInNewContext(popupCode, sandbox);
  return { sandbox, getEl, openedTabs };
}

test('Group 1: Chrome extension uses video_auth on path=/, restricts privileged messages, persists MV3 jobs, and zip matches eklenti/', async () => {
  let msgHandler = null;
  let installedHandler = null;
  const cookieCalls = { get: [], set: [], remove: [] };
  const storageStore = { sessionToken: 'tok-ext-123' };
  const sessionStore = {};
  const downloads = [];
  const alarmsCreated = [];
  const alarmsCleared = [];
  const menusCreated = [];
  const fetchQueue = [];

  const manifest = JSON.parse(fs.readFileSync(path.join(ROOT, 'eklenti', 'manifest.json'), 'utf8'));
  assert.ok(!manifest.permissions.includes('clipboardRead'), 'manifest.json must not request unused clipboardRead');
  assert.ok(manifest.content_scripts[0].matches.includes('https://open.spotify.com/*'), 'manifest.json must include Spotify content_scripts match');
  assert.ok(!manifest.host_permissions.includes('https://open.spotify.com/*'), 'manifest.json host_permissions must stay least-privilege (no unused Spotify host permission)');

  const sandbox = {
    URL,
    URLSearchParams,
    Set,
    Map,
    Math,
    String,
    Number,
    Boolean,
    Array,
    Object,
    Promise,
    JSON,
    Error,
    console,
    setTimeout: () => 1,
    clearTimeout: () => {},
    fetch: async (url, opts) => {
      if (fetchQueue.length > 0) {
        return fetchQueue.shift()(url, opts);
      }
      return { ok: true, status: 200, json: async () => ({ ok: true }) };
    },
    chrome: {
      alarms: {
        async create(name, info) {
          alarmsCreated.push({ name, info });
        },
        async clear(name) {
          alarmsCleared.push(name);
          return true;
        },
        onAlarm: { addListener: () => {} }
      },
      storage: {
        local: {
          async get(keys, cb) {
            const out = {};
            for (const k of keys) {
              if (k in storageStore) out[k] = storageStore[k];
            }
            cb?.(out);
            return out;
          },
          async set(obj) {
            Object.assign(storageStore, obj);
          },
          async remove(keys) {
            for (const k of keys) delete storageStore[k];
          }
        },
        session: {
          async get(keys) {
            const out = {};
            for (const k of keys) {
              if (k in sessionStore) out[k] = sessionStore[k];
            }
            return out;
          },
          async set(obj) {
            Object.assign(sessionStore, obj);
          },
          async remove(keys) {
            for (const k of keys) delete sessionStore[k];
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
          return [{ domain: '.x.com', name: 'auth_token', value: 'sec', path: '/', secure: true, expirationDate: 1900000000 }];
        }
      },
      downloads: {
        async download(opts) {
          downloads.push(opts);
          return 1;
        }
      },
      action: { setBadgeText: async () => {}, setBadgeBackgroundColor: async () => {} },
      contextMenus: {
        removeAll: async () => {},
        create(props, cb) {
          menusCreated.push(props);
          cb?.();
        },
        onClicked: { addListener: () => {} }
      },
      runtime: {
        id: 'test-ext-id',
        onInstalled: {
          addListener(fn) {
            installedHandler = fn;
          }
        },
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

  installedHandler?.();
  await new Promise((r) => setImmediate(r));
  assert.ok(menusCreated.length >= 3);
  for (const menu of menusCreated) {
    assert.ok(menu.documentUrlPatterns.includes('https://open.spotify.com/*'));
  }

  const sendMsg = (msg, sender = { id: 'test-ext-id' }) =>
    new Promise((resolve) => {
      msgHandler(msg, sender, resolve);
    });

  // Content script (sender.tab present) cannot call privileged token/download actions
  const csRes = await sendMsg({ type: 'AKIS_GET_TOKEN' }, { id: 'test-ext-id', tab: { id: 7 } });
  assert.equal(csRes.ok, false);
  const extRes = await sendMsg({ type: 'AKIS_GET_TOKEN' }, { id: 'other-ext' });
  assert.equal(extRes.ok, false);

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

  // AKIS_SET_TOKEN with remember=false stores token in session storage, not local storage
  const sessRes = await sendMsg({ type: 'AKIS_SET_TOKEN', token: 'temp-tok', remember: false });
  assert.equal(sessRes.ok, true);
  assert.equal(sessionStore.sessionToken, 'temp-tok');
  assert.equal(storageStore.sessionToken, undefined);

  // AKIS_GET_TOKEN reads video_auth
  const getRes = await sendMsg({ type: 'AKIS_GET_TOKEN' });
  assert.equal(getRes.token, 'cookie-auth-val');
  assert.deepEqual(JSON.parse(JSON.stringify(cookieCalls.get[0])), { url: 'https://linkten.app/', name: 'video_auth' });

  // Invalid jobId is rejected
  const badJobRes = await sendMsg({ type: 'AKIS_DOWNLOAD_FILE', jobId: '../admin' });
  assert.equal(badJobRes.ok, false);

  // AKIS_DOWNLOAD_FILE supports file, archive, and individual photo item kinds
  const dlRes = await sendMsg({ type: 'AKIS_DOWNLOAD_FILE', jobId: 'a'.repeat(32) });
  assert.equal(dlRes.ok, true);
  assert.equal(downloads[0].url, `https://linkten.app/api/jobs/${'a'.repeat(32)}/file`);

  const dlZipRes = await sendMsg({ type: 'AKIS_DOWNLOAD_FILE', jobId: 'b'.repeat(32), kind: 'archive' });
  assert.equal(dlZipRes.ok, true);
  assert.equal(downloads[1].url, `https://linkten.app/api/jobs/${'b'.repeat(32)}/archive`);

  const dlItemRes = await sendMsg({ type: 'AKIS_DOWNLOAD_FILE', jobId: 'c'.repeat(32), kind: 'item', itemIndex: 2 });
  assert.equal(dlItemRes.ok, true);
  assert.equal(downloads[2].url, `https://linkten.app/api/jobs/${'c'.repeat(32)}/items/2/file`);

  const badItemIdxRes = await sendMsg({ type: 'AKIS_DOWNLOAD_FILE', jobId: 'c'.repeat(32), kind: 'item', itemIndex: 99 });
  assert.equal(badItemIdxRes.ok, false);

  // MV3 persistence in startQuickDownload + cleanup on completion
  fetchQueue.push(
    async () => ({ ok: true, status: 200, json: async () => ({ authenticated: true }) }),
    async () => ({ ok: true, status: 200, json: async () => ({ id: 'job_quick_01' }) }),
    async () => ({ ok: true, status: 200, json: async () => ({ id: 'job_quick_01', status: 'downloading', progress: 40 }) })
  );
  const quickRes = await sendMsg(
    { type: 'AKIS_QUICK_DOWNLOAD', url: 'https://open.spotify.com/track/4cOdK2wGLETKBW3PvgPWqT', mode: 'audio' },
    { id: 'test-ext-id', tab: { id: 9, url: 'https://open.spotify.com/track/4cOdK2wGLETKBW3PvgPWqT' } }
  );
  assert.equal(quickRes.ok, true);
  assert.equal(quickRes.platform, 'Spotify');
  assert.ok(sessionStore.akisTrackedJobs && sessionStore.akisTrackedJobs.job_quick_01);
  assert.deepEqual(plain(alarmsCreated.at(-1)), {
    name: 'akis-tracked-jobs',
    info: { delayInMinutes: 0.5, periodInMinutes: 0.5 }
  });

  // MV3 persistence in AKIS_RETRY_WITH_COOKIES and untrack + alarm clear when finished
  fetchQueue.push(
    async () => ({ ok: true, status: 200, json: async () => ({ ok: true }) }),
    async () => ({ ok: true, status: 200, json: async () => ({ id: 'job_retry_01', status: 'complete', media_type: 'video' }) })
  );
  // First clear previous tracked job so completion empties trackedJobs
  fetchQueue.unshift(
    async () => ({ ok: true, status: 200, json: async () => ({ id: 'job_quick_01', status: 'cancelled' }) })
  );
  await sandbox.pollTrackedJob('job_quick_01');
  assert.equal(sessionStore.akisTrackedJobs.job_quick_01, undefined);
  assert.ok(alarmsCleared.includes('akis-tracked-jobs'));

  const retryRes = await sendMsg({
    type: 'AKIS_RETRY_WITH_COOKIES',
    jobId: 'job_retry_01',
    platform: 'X',
    confirm: true,
    autoDownload: true,
    tabId: 9,
    url: 'https://x.com/user/status/1234567890'
  });
  assert.equal(retryRes.ok, true);
  await new Promise((r) => setImmediate(r));
  assert.deepEqual(plain(sessionStore.akisTrackedJobs), {});

  // AKIS_CLEAR_TOKEN removes both video_auth and legacy video_member on / and /indir
  const clearRes = await sendMsg({ type: 'AKIS_CLEAR_TOKEN' });
  assert.equal(clearRes.ok, true);
  assert.equal(storageStore.sessionToken, undefined);
  assert.equal(sessionStore.sessionToken, undefined);
  const removedPairs = cookieCalls.remove.map((r) => `${r.url}|${r.name}`).sort();
  assert.deepEqual(removedPairs, [
    'https://linkten.app/indir|video_auth',
    'https://linkten.app/indir|video_member',
    'https://linkten.app/|video_auth',
    'https://linkten.app/|video_member'
  ]);

  // Verify zip package parity against eklenti/ (18 files including 6 _locales/*/messages.json)
  const pyBin = process.platform === 'win32'
    ? (fs.existsSync('C:\\Users\\ardak\\AppData\\Local\\Python\\pythoncore-3.14-64\\python.exe')
      ? 'C:\\Users\\ardak\\AppData\\Local\\Python\\pythoncore-3.14-64\\python.exe'
      : 'python')
    : 'python3';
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
  assert.equal(parsedZip.names.length, 18);
  assert.deepEqual(parsedZip.diffs, []);
  assert.ok(!parsedZip.names.some((n) => n.includes('.DS_Store') || n.includes('Thumbs.db') || n.includes('.git') || n.includes('\\')));
});

test('Group 2: popup.js handles 2FA email/TOTP/recovery challenge, requires authenticated+session_token, and offers Google/Web handoff', async () => {
  const apiCalls = [];
  const bgMessages = [];
  let loginHandler = async () => ({
    ok: true,
    authenticated: false,
    requires_2fa: true,
    step: 'email',
    challenge_token: 'chal-email-1',
    masked_email: 'ar***@linkten.app'
  });
  let verifyHandler = async () => ({
    ok: true,
    authenticated: false,
    requires_2fa: true,
    step: 'totp',
    challenge_token: 'chal-totp-2',
    masked_email: 'ar***@linkten.app',
    message: 'Şimdi Authenticator kodunu gir.'
  });

  const { getEl, openedTabs } = buildPopupHarness({
    async onFetch(url, opts) {
      const endpoint = url.replace('https://linkten.app/api/', '');
      const body = opts.body ? JSON.parse(opts.body) : undefined;
      apiCalls.push({ endpoint, body });
      if (endpoint === 'session') {
        return { ok: true, status: 200, json: async () => ({ authenticated: false }) };
      }
      if (endpoint === 'login') {
        const data = await loginHandler(body);
        return { ok: true, status: 200, json: async () => data };
      }
      if (endpoint === 'auth/2fa/resend') {
        return {
          ok: true,
          status: 200,
          json: async () => ({
            ok: true,
            step: 'email',
            challenge_token: 'chal-email-resent',
            masked_email: 'ar***@linkten.app',
            message: 'Kod yeniden gönderildi.'
          })
        };
      }
      if (endpoint === 'auth/2fa/verify') {
        const data = await verifyHandler(body);
        return { ok: true, status: 200, json: async () => data };
      }
      return { ok: true, status: 200, json: async () => ({ ok: true }) };
    },
    async onSendMessage(payload) {
      bgMessages.push(payload);
      return { ok: true, token: '' };
    }
  });

  await new Promise((r) => setImmediate(r));
  assert.equal(getEl('loginSection').hidden, false);
  assert.equal(getEl('panelSection').hidden, true);

  // Google/Web sign-in handoff opens https://linkten.app/?auth=1 directly
  await getEl('googleWebLoginBtn').dispatch('click');
  assert.deepEqual(plain(openedTabs), [{ url: 'https://linkten.app/?auth=1' }]);

  // Guard: response missing session_token or authenticated=false must NOT authenticate
  loginHandler = async () => ({ ok: true, authenticated: false, session_token: 'should-not-save' });
  getEl('email').value = 'user@linkten.app';
  getEl('password').value = 'Secret123!';
  await getEl('loginForm').dispatch('submit');
  assert.equal(getEl('panelSection').hidden, true);
  assert.ok(!bgMessages.some((m) => m.type === 'AKIS_SET_TOKEN'));

  loginHandler = async () => ({ ok: true, authenticated: true });
  getEl('password').value = 'Secret123!';
  await getEl('loginForm').dispatch('submit');
  assert.equal(getEl('panelSection').hidden, true);
  assert.ok(!bgMessages.some((m) => m.type === 'AKIS_SET_TOKEN'));

  // 2FA challenge flow: email OTP -> resend -> verify email -> chained TOTP recovery code -> authenticated
  loginHandler = async () => ({
    ok: true,
    authenticated: false,
    requires_2fa: true,
    step: 'email',
    challenge_token: 'chal-email-1',
    masked_email: 'ar***@linkten.app'
  });
  getEl('password').value = 'Secret123!';
  await getEl('loginForm').dispatch('submit');

  // Must NOT call showAuth(true); must switch #authView to email 2FA step
  assert.equal(getEl('panelSection').hidden, true);
  assert.equal(getEl('loginForm').hidden, true);
  assert.equal(getEl('twoFactorForm').hidden, false);
  assert.equal(getEl('twoFactorResendBtn').hidden, false);
  assert.match(getEl('authIntro').textContent, /ar\*\*\*@linkten\.app/);
  assert.ok(!bgMessages.some((m) => m.type === 'AKIS_SET_TOKEN'));

  // Geri button returns to credentials step cleanly, then re-enter 2FA
  await getEl('twoFactorBackBtn').dispatch('click');
  assert.equal(getEl('loginForm').hidden, false);
  assert.equal(getEl('twoFactorForm').hidden, true);
  getEl('password').value = 'Secret123!';
  await getEl('loginForm').dispatch('submit');
  assert.equal(getEl('twoFactorForm').hidden, false);

  // Resend email code updates challenge_token
  await getEl('twoFactorResendBtn').dispatch('click');
  assert.deepEqual(plain(apiCalls.at(-1)), {
    endpoint: 'auth/2fa/resend',
    body: { challenge_token: 'chal-email-1' }
  });

  // Submit 6-digit email OTP -> transitions to TOTP step
  getEl('twoFactorCode').value = '123456';
  await getEl('twoFactorForm').dispatch('submit');
  assert.deepEqual(plain(apiCalls.at(-1)), {
    endpoint: 'auth/2fa/verify',
    body: { challenge_token: 'chal-email-resent', code: '123456' }
  });
  assert.equal(getEl('panelSection').hidden, true);
  assert.equal(getEl('twoFactorForm').hidden, false);
  assert.equal(getEl('twoFactorResendBtn').hidden, true);
  assert.equal(getEl('authView').dataset.step, 'totp');

  // Submit recovery code (ABCD-EFGH) -> sends recovery_code & code, completes login when authenticated && session_token
  verifyHandler = async () => ({
    ok: true,
    authenticated: true,
    session_token: 'verified-2fa-session-tok'
  });
  getEl('twoFactorCode').value = 'ABCD-EFGH';
  await getEl('twoFactorForm').dispatch('submit');
  assert.deepEqual(plain(apiCalls.at(-1)), {
    endpoint: 'auth/2fa/verify',
    body: { challenge_token: 'chal-totp-2', code: 'ABCD-EFGH', recovery_code: 'ABCD-EFGH' }
  });
  assert.equal(getEl('panelSection').hidden, false);
  assert.equal(getEl('loginSection').hidden, true);
  assert.ok(bgMessages.some((m) => m.type === 'AKIS_SET_TOKEN' && m.token === 'verified-2fa-session-tok'));
});

test('Group 3: popup.js downloads photo galleries as kind=archive ZIP and videos as kind=file', async () => {
  const bgMessages = [];
  let nextJobPayload = {
    id: 'job_photo_99',
    status: 'complete',
    media_type: 'image',
    size: 2097152,
    items: [{ index: 0 }, { index: 1 }, { index: 2 }]
  };

  const { getEl } = buildPopupHarness({
    async onFetch(url) {
      const endpoint = url.replace('https://linkten.app/api/', '');
      if (endpoint === 'session') {
        return { ok: true, status: 200, json: async () => ({ authenticated: true }) };
      }
      if (endpoint === 'inspect') {
        return { ok: true, status: 200, json: async () => ({ id: nextJobPayload.id }) };
      }
      if (endpoint.startsWith('jobs/')) {
        return { ok: true, status: 200, json: async () => nextJobPayload };
      }
      return { ok: true, status: 200, json: async () => ({ ok: true }) };
    },
    async onSendMessage(payload) {
      bgMessages.push(payload);
      return { ok: true, token: 'tok-active' };
    }
  });

  await new Promise((r) => setImmediate(r));
  getEl('url').value = 'https://www.tiktok.com/@creator/photo/7399887766554433221';
  await getEl('linkForm').dispatch('submit');
  await new Promise((r) => setImmediate(r));
  await new Promise((r) => setImmediate(r));

  assert.equal(getEl('completed').hidden, false);
  assert.match(getEl('size').textContent, /3 fotoğraf.*\(ZIP\)/);

  await getEl('downloadFileBtn').dispatch('click');
  const photoDl = bgMessages.find((m) => m.type === 'AKIS_DOWNLOAD_FILE' && m.jobId === 'job_photo_99');
  assert.deepEqual(plain(photoDl), {
    type: 'AKIS_DOWNLOAD_FILE',
    jobId: 'job_photo_99',
    kind: 'archive'
  });

  // Video job uses kind='file'
  nextJobPayload = {
    id: 'job_video_100',
    status: 'complete',
    media_type: 'video',
    mode: 'video',
    size: 5242880
  };
  getEl('url').value = 'https://youtu.be/dQw4w9WgXcQ';
  await getEl('linkForm').dispatch('submit');
  await new Promise((r) => setImmediate(r));
  await new Promise((r) => setImmediate(r));

  await getEl('downloadFileBtn').dispatch('click');
  const videoDl = bgMessages.find((m) => m.type === 'AKIS_DOWNLOAD_FILE' && m.jobId === 'job_video_100');
  assert.deepEqual(plain(videoDl), {
    type: 'AKIS_DOWNLOAD_FILE',
    jobId: 'job_video_100',
    kind: 'file'
  });
});

test('Group 4: 14-platform URL normalization parity across popup.js, background.js, content.js + Light Mode CSS & throttled observer', async () => {
  const { sandbox: popupSandbox } = buildPopupHarness();

  const bgSandbox = {
    URL,
    URLSearchParams,
    Set,
    Map,
    Math,
    String,
    Number,
    Boolean,
    Array,
    Object,
    Promise,
    JSON,
    console,
    setTimeout: () => 1,
    clearTimeout: () => {},
    fetch: async () => ({ ok: true, status: 200, json: async () => ({}) }),
    chrome: {
      storage: { local: { get: async () => ({}), set: async () => {}, remove: async () => {} } },
      cookies: { get: async () => null, set: async () => {}, remove: async () => {} },
      downloads: { download: async () => 1 },
      action: { setBadgeText: async () => {}, setBadgeBackgroundColor: async () => {} },
      contextMenus: { removeAll: async () => {}, create: (_, cb) => cb?.(), onClicked: { addListener: () => {} } },
      runtime: { id: 'ext', onInstalled: { addListener: () => {} }, onStartup: { addListener: () => {} }, onMessage: { addListener: () => {} } },
      tabs: { onUpdated: { addListener: () => {} }, onActivated: { addListener: () => {} }, sendMessage: async () => {} }
    }
  };
  vm.runInNewContext(fs.readFileSync(path.join(ROOT, 'eklenti', 'background.js'), 'utf8'), bgSandbox);

  const cases = [
    ['https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=15', 'YouTube', 'https://www.youtube.com/watch?v=dQw4w9WgXcQ'],
    ['https://www.youtube.com/shorts/dQw4w9WgXcQ', 'YouTube', 'https://www.youtube.com/shorts/dQw4w9WgXcQ'],
    ['https://www.youtube.com/playlist?list=PL1234567890ABCDEF', 'YouTube', 'https://www.youtube.com/playlist?list=PL1234567890ABCDEF'],
    ['https://music.youtube.com/watch?v=dQw4w9WgXcQ', 'YouTube', 'https://www.youtube.com/watch?v=dQw4w9WgXcQ'],
    ['https://open.spotify.com/intl-tr/track/4cOdK2wGLETKBW3PvgPWqT', 'Spotify', 'https://open.spotify.com/track/4cOdK2wGLETKBW3PvgPWqT'],
    ['https://open.spotify.com/album/1DFixLWuPkv3KT3TnV35m3', 'Spotify', 'https://open.spotify.com/album/1DFixLWuPkv3KT3TnV35m3'],
    ['https://open.spotify.com/playlist/37i9dQZF1DXcBWIGoYBM5M', 'Spotify', 'https://open.spotify.com/playlist/37i9dQZF1DXcBWIGoYBM5M'],
    ['https://x.com/nasa/status/1800000000000000000', 'X', 'https://x.com/nasa/status/1800000000000000000'],
    ['https://www.instagram.com/reel/C8abcDEF_12/?igsh=xyz', 'Instagram', 'https://www.instagram.com/reel/C8abcDEF_12/'],
    ['https://www.tiktok.com/@user.name/video/7300000000000000001', 'TikTok', 'https://www.tiktok.com/@user.name/video/7300000000000000001'],
    ['https://www.tiktok.com/@user.name/photo/7300000000000000002', 'TikTok', 'https://www.tiktok.com/@user.name/photo/7300000000000000002'],
    ['https://www.facebook.com/groups/devs/posts/10159999999999999/', 'Facebook', 'https://www.facebook.com/groups/devs/posts/10159999999999999'],
    ['https://www.reddit.com/r/videos/comments/1abcde/cool_clip/', 'Reddit', 'https://www.reddit.com/r/videos/comments/1abcde/cool_clip/'],
    ['https://soundcloud.com/artist-name/track-title', 'SoundCloud', 'https://soundcloud.com/artist-name/track-title'],
    ['https://www.twitch.tv/streamer/clip/FunnyClipSlug-1234', 'Twitch', 'https://www.twitch.tv/streamer/clip/FunnyClipSlug-1234'],
    ['https://tr.pinterest.com/pin/123456789012345678/', 'Pinterest', 'https://tr.pinterest.com/pin/123456789012345678/'],
    ['https://www.threads.net/@creator/post/C9xyz123', 'Threads', 'https://www.threads.net/@creator/post/C9xyz123'],
    ['https://bsky.app/profile/alice.bsky.social/post/3kxyz123abc', 'Bluesky', 'https://bsky.app/profile/alice.bsky.social/post/3kxyz123abc'],
    ['https://vimeo.com/123456789', 'Vimeo', 'https://vimeo.com/123456789']
  ];

  for (const [input, expectedPlatform, expectedUrl] of cases) {
    const pRes = popupSandbox.normalizeVideoUrl(input);
    const bRes = bgSandbox.normalizeVideoUrl(input);
    assert.ok(pRes, `popup.js failed to normalize ${input}`);
    assert.equal(pRes.platform, expectedPlatform, `popup.js platform mismatch for ${input}`);
    assert.equal(pRes.url, expectedUrl, `popup.js url mismatch for ${input}`);
    assert.deepEqual(JSON.parse(JSON.stringify(pRes)), JSON.parse(JSON.stringify(bRes)), `parity mismatch for ${input}`);
  }

  // Verify popup.css Light Mode contrast overrides replace .card with .surface.glass
  const css = fs.readFileSync(path.join(ROOT, 'eklenti', 'popup.css'), 'utf8');
  const lightBlock = css.slice(css.indexOf('@media (prefers-color-scheme: light)'));
  assert.ok(!lightBlock.includes('.card,'), 'popup.css light mode must not reference nonexistent .card');
  for (const requiredSelector of [
    '.surface.glass',
    'button, .button',
    '.quiet',
    '.auth-form input',
    '.input-row',
    '.user-pill',
    '#message',
    '.quality-option',
    '.quality-option[aria-pressed="true"]',
    '.video-entry-tab',
    '.recovery-card'
  ]) {
    assert.ok(lightBlock.includes(requiredSelector), `popup.css light mode missing ${requiredSelector}`);
  }

  // Verify content.js Navigation API hook and 250ms MutationObserver throttle fallback
  const contentCode = fs.readFileSync(path.join(ROOT, 'eklenti', 'content.js'), 'utf8');
  let scheduledTimers = [];
  let mutationCb = null;
  const loc = { href: 'https://www.tiktok.com/@u/photo/7399887766554433221' };
  const dockEl = createMockElement('dock');
  dockEl.hidden = true;
  const shadowChildren = {
    actionGroup: createMockElement('actionGroup'),
    statusLabel: createMockElement('statusLabel'),
    btnMp4: createMockElement('btnMp4'),
    btnMp3: createMockElement('btnMp3'),
    btnDismiss: createMockElement('btnDismiss')
  };
  const contentSandbox = {
    URL,
    URLSearchParams,
    location: loc,
    setTimeout(fn, ms) {
      scheduledTimers.push({ fn, ms });
      return scheduledTimers.length;
    },
    clearTimeout() {},
    MutationObserver: class {
      constructor(cb) {
        mutationCb = cb;
      }
      observe() {}
    },
    document: {
      documentElement: {
        contains: () => true,
        appendChild: () => {}
      },
      createElement(tag) {
        if (tag === 'div') {
          const d = createMockElement('', 'div');
          d.attachShadow = () => ({
            append() {},
            getElementById: (id) => shadowChildren[id] || createMockElement(id),
            querySelector: () => dockEl
          });
          return d;
        }
        return createMockElement('', tag);
      }
    },
    chrome: {
      storage: {
        local: { get: (_, cb) => cb({ inPageButton: true }) },
        onChanged: { addListener: () => {} }
      },
      runtime: {
        sendMessage: () => {},
        onMessage: { addListener: () => {} }
      }
    },
    window: {
      addEventListener: () => {}
    }
  };
  contentSandbox.window.window = contentSandbox.window;
  vm.runInNewContext(contentCode, contentSandbox);

  // TikTok /photo/ URL detected by content.js and unhid the quick-download dock
  assert.equal(dockEl.hidden, false);
  assert.equal(typeof mutationCb, 'function');

  // 100 rapid DOM mutations schedule only ONE 250ms timer
  scheduledTimers = [];
  for (let i = 0; i < 100; i++) mutationCb();
  assert.equal(scheduledTimers.length, 1);
  assert.equal(scheduledTimers[0].ms, 250);
});

test('Group 5: v2.0 Studio upgrades — 6 locales, 14-platform permissions, include_photos, tracked-job reconnect, FLAC/trim/subtitles, and Spotify batch queue', async () => {
  // 1. Validate 6 _locales and 14-platform manifest coverage
  const manifest = JSON.parse(fs.readFileSync(path.join(ROOT, 'eklenti', 'manifest.json'), 'utf8'));
  assert.equal(manifest.default_locale, 'tr');
  const csMatches = manifest.content_scripts[0].matches.join(' ');
  for (const hostFrag of [
    'youtube.com', 'open.spotify.com', 'instagram.com', 'tiktok.com',
    'x.com', 'facebook.com', 'reddit.com', 'soundcloud.com',
    'twitch.tv', 'pinterest.com', 'threads.net', 'bsky.app', 'vimeo.com'
  ]) {
    assert.ok(csMatches.includes(hostFrag), `content_scripts missing ${hostFrag}`);
  }
  const locales = ['tr', 'en', 'de', 'es', 'fr', 'pt'];
  let baseKeys = null;
  for (const loc of locales) {
    const msgPath = path.join(ROOT, 'eklenti', '_locales', loc, 'messages.json');
    assert.ok(fs.existsSync(msgPath), `Missing locale ${loc}`);
    const parsed = JSON.parse(fs.readFileSync(msgPath, 'utf8'));
    const keys = Object.keys(parsed).sort();
    if (!baseKeys) baseKeys = keys;
    else assert.deepEqual(keys, baseKeys, `Locale key mismatch in ${loc}`);
  }

  // 2. Active tab job reconnection via AKIS_GET_TRACKED_JOBS (no duplicate inspect!) + #activeJobsBox
  const reconnectCalls = [];
  const { getEl: getReconnectEl } = buildPopupHarness({
    activeTabUrl: 'https://www.youtube.com/watch?v=dQw4w9WgXcQ',
    async onFetch(url) {
      const endpoint = url.replace('https://linkten.app/api/', '');
      reconnectCalls.push(endpoint);
      if (endpoint === 'session') {
        return { ok: true, status: 200, json: async () => ({ authenticated: true, display_name: 'Alex Rivera', email: 'member@example.com', is_vip: true }) };
      }
      if (endpoint === 'jobs/job_running_42') {
        return {
          ok: true,
          status: 200,
          json: async () => ({
            id: 'job_running_42',
            status: 'downloading',
            phase: 'download',
            progress: 54,
            title: 'Active Tab Download'
          })
        };
      }
      return { ok: true, status: 200, json: async () => ({ ok: true }) };
    },
    async onSendMessage(payload) {
      if (payload.type === 'AKIS_GET_TOKEN') return { ok: true, token: 'tok-v2' };
      if (payload.type === 'AKIS_GET_TRACKED_JOBS') {
        return {
          ok: true,
          jobs: {
            job_running_42: { tabId: 42, url: 'https://www.youtube.com/watch?v=dQw4w9WgXcQ', status: 'downloading', progress: 54, title: 'Active Tab Download' },
            job_other_99: { tabId: 99, url: 'https://vimeo.com/123456', status: 'converting', progress: 88, title: 'Background Vimeo' }
          }
        };
      }
      return { ok: true };
    }
  });
  await new Promise((r) => setImmediate(r));
  await new Promise((r) => setImmediate(r));
  await new Promise((r) => setImmediate(r));
  assert.ok(!reconnectCalls.includes('inspect'), 'Reopening popup on a tab with an active job must NOT call inspect again');
  assert.ok(reconnectCalls.includes('jobs/job_running_42'), 'Must reconnect directly to jobs/job_running_42');
  assert.equal(getReconnectEl('userPill').textContent, 'Alex Rivera');
  assert.equal(getReconnectEl('vipBadge').hidden, false);
  assert.equal(getReconnectEl('activeJobsBox').hidden, false);

  // 3. Inspect sends include_photos: true; FLAC + trim + subtitle options flow into /download; Spotify tracks batch queue
  const studioApiCalls = [];
  let currentMockJob = {
    id: 'job_studio_1',
    status: 'ready',
    title: 'Studio Master Video',
    platform: 'YouTube',
    duration: 180,
    video_qualities: [1080, 720],
    audio_qualities: [320, 192],
    subtitles: [{ lang: 'tr', name: 'Türkçe' }]
  };
  const { getEl: getStudioEl } = buildPopupHarness({
    async onFetch(url, opts) {
      const endpoint = url.replace('https://linkten.app/api/', '');
      const body = opts.body ? JSON.parse(opts.body) : undefined;
      studioApiCalls.push({ endpoint, body });
      if (endpoint === 'session') {
        return { ok: true, status: 200, json: async () => ({ authenticated: true }) };
      }
      if (endpoint === 'inspect') {
        return { ok: true, status: 200, json: async () => ({ id: currentMockJob.id }) };
      }
      if (endpoint.startsWith('jobs/') && endpoint.endsWith('/download')) {
        currentMockJob = { ...currentMockJob, status: 'complete', size: 10485760 };
        return { ok: true, status: 202, json: async () => ({ ok: true }) };
      }
      if (endpoint === 'batch') {
        return { ok: true, status: 202, json: async () => ({ items: [{ id: 'batch_sp_1', title: 'Track 1' }, { id: 'batch_sp_2', title: 'Track 2' }] }) };
      }
      if (endpoint.startsWith('jobs/')) {
        return { ok: true, status: 200, json: async () => currentMockJob };
      }
      return { ok: true, status: 200, json: async () => ({ ok: true }) };
    },
    async onSendMessage(payload) {
      if (payload.type === 'AKIS_GET_TOKEN') return { ok: true, token: 'tok-studio' };
      if (payload.type === 'AKIS_GET_TRACKED_JOBS') return { ok: true, jobs: {} };
      return { ok: true };
    }
  });
  await new Promise((r) => setImmediate(r));
  // Paste event on #url auto-inspects immediately with include_photos: true & photo_choice: true
  await getStudioEl('url').dispatch('paste', {
    clipboardData: { getData: () => 'https://www.youtube.com/watch?v=dQw4w9WgXcQ' }
  });
  await new Promise((r) => setImmediate(r));
  await new Promise((r) => setImmediate(r));

  const inspectCall = studioApiCalls.find((c) => c.endpoint === 'inspect');
  assert.equal(inspectCall.body.include_photos, true, 'inspect must send include_photos: true');
  assert.equal(inspectCall.body.photo_choice, true, 'inspect must send photo_choice: true for web cache parity');

  // Switch to audio + select FLAC + set clip start/end & subtitle
  getStudioEl('extClipStart').value = '10';
  getStudioEl('extClipEnd').value = '45';
  getStudioEl('extSubtitleLang').value = 'tr';
  await getStudioEl('formatControls').dispatch('change', {
    target: { name: 'outputType', value: 'audio' }
  });
  const flacPill = createMockElement('', 'button');
  flacPill.dataset.audioFmt = 'flac';
  await getStudioEl('audioFormatBar').dispatch('click', {
    target: { closest: () => flacPill }
  });
  const losslessBtn = getStudioEl('qualityOptions').children[0];
  assert.equal(losslessBtn.dataset.quality, 'lossless');
  await losslessBtn.dispatch('click');
  await new Promise((r) => setImmediate(r));

  const dlCall = studioApiCalls.find((c) => c.endpoint === 'jobs/job_studio_1/download');
  assert.equal(dlCall.body.mode, 'audio');
  assert.equal(dlCall.body.audio_format, 'flac');
  assert.equal(dlCall.body.quality, 'lossless');
  assert.equal(dlCall.body.clip_start, 10);
  assert.equal(dlCall.body.clip_end, 45);

  // Spotify playlist collection batch download
  currentMockJob = {
    id: 'job_sp_99',
    status: 'ready',
    title: 'Synthwave Mix',
    platform: 'Spotify',
    video_qualities: [],
    audio_qualities: [320],
    spotify_tracks: [
      { title: 'Track 1', url: 'https://open.spotify.com/track/111' },
      { title: 'Track 2', url: 'https://open.spotify.com/track/222' }
    ]
  };
  getStudioEl('url').value = 'https://open.spotify.com/playlist/37i9dQZF1DXcBWIGoYBM5M';
  await getStudioEl('linkForm').dispatch('submit');
  await new Promise((r) => setImmediate(r));
  await new Promise((r) => setImmediate(r));
  assert.equal(getStudioEl('collectionBox').hidden, false);
  await getStudioEl('collectionQueueBtn').dispatch('click');
  await new Promise((r) => setImmediate(r));
  const batchCall = studioApiCalls.find((c) => c.endpoint === 'batch');
  assert.deepEqual(plain(batchCall.body), {
    urls: ['https://open.spotify.com/track/111', 'https://open.spotify.com/track/222'],
    mode: 'audio',
    quality: 320
  });
});

test('Group 6: v2.3 Studio features — omnibox song search, 1-click share link, photo choice/grid, and recent downloads drawer', async () => {
  const apiCalls = [];
  const bgMessages = [];
  const copiedTexts = [];
  let jobState = {};

  const signedTrack = {
    source: 'ytm',
    platform: 'YouTube Music',
    title: 'Veridis Quo',
    artist: 'Daft Punk',
    duration: 345,
    url: 'https://music.youtube.com/watch?v=TCd6PfxOy0Y',
    thumbnail: 'https://i.ytimg.com/vi/TCd6PfxOy0Y/hqdefault.jpg',
    sig: 'hmac_sig_demo',
    sig_exp: 9999999999
  };

  const { sandbox, getEl } = buildPopupHarness({
    async onFetch(url, opts = {}) {
      const endpoint = url.replace('https://linkten.app/api/', '');
      const body = opts.body ? JSON.parse(opts.body) : undefined;
      apiCalls.push({ endpoint, body });
      if (endpoint === 'session') {
        return { ok: true, status: 200, json: async () => ({ authenticated: true, display_name: 'Arda' }) };
      }
      if (endpoint === 'history') {
        return {
          ok: true,
          status: 200,
          json: async () => ({
            items: [
              { job_id: 'hist_avail_1', title: 'Ready Song', platform: 'Spotify', mode: 'audio', available: true, thumbnail: 'https://i.scdn.co/image/ab67616d0000b2731111' },
              { job_id: 'hist_exp_2', title: 'Expired Clip', platform: 'YouTube', mode: 'video', quality: 1080, available: false, url: 'https://www.youtube.com/watch?v=dQw4w9WgXcQ' }
            ]
          })
        };
      }
      if (endpoint === 'history/hist_exp_2/prepare') {
        jobState = { id: 'reprepared_job_2', status: 'complete', media_type: 'video', mode: 'video', size: 8388608 };
        return { ok: true, status: 202, json: async () => ({ id: 'reprepared_job_2' }) };
      }
      if (endpoint === 'music/search') {
        return { ok: true, status: 200, json: async () => ({ items: [signedTrack], spotify_configured: true }) };
      }
      if (endpoint === 'inspect') {
        if (body?.track) {
          jobState = { id: 'job_music_320', status: 'complete', media_type: 'audio', mode: 'audio', audio_format: 'mp3', size: 6291456, title: 'Daft Punk - Veridis Quo' };
          return { ok: true, status: 200, json: async () => ({ id: 'job_music_320' }) };
        }
        jobState = {
          id: 'job_photo_choice_1',
          status: 'ready',
          photo_post: true,
          photo_music: true,
          mixed_photo_count: 3,
          title: 'TikTok Carousel',
          platform: 'TikTok'
        };
        return { ok: true, status: 200, json: async () => ({ id: 'job_photo_choice_1' }) };
      }
      if (endpoint === 'jobs/job_photo_choice_1/download') {
        jobState = {
          id: 'job_photo_choice_1',
          status: 'complete',
          media_type: 'image',
          size: 3145728,
          items: [{ index: 0 }, { index: 1 }, { index: 2 }]
        };
        return { ok: true, status: 202, json: async () => ({ ok: true }) };
      }
      if (endpoint === 'jobs/job_music_320/share') {
        return { ok: true, status: 200, json: async () => ({ ok: true, token: 'shr_abc123', url: '/indir/s/shr_abc123' }) };
      }
      if (endpoint.startsWith('jobs/')) {
        return { ok: true, status: 200, json: async () => jobState };
      }
      return { ok: true, status: 200, json: async () => ({ ok: true }) };
    },
    async onSendMessage(payload) {
      bgMessages.push(payload);
      if (payload.type === 'AKIS_GET_TOKEN') return { ok: true, token: 'tok-v23' };
      if (payload.type === 'AKIS_GET_TRACKED_JOBS') return { ok: true, jobs: {} };
      return { ok: true };
    }
  });
  sandbox.navigator.clipboard.writeText = async (txt) => {
    copiedTexts.push(txt);
  };

  // Verify 6-locale dictionary parity inside popup.js
  const dict = vm.runInContext('EXT_STRINGS', sandbox);
  const trKeys = Object.keys(dict.tr).sort();
  for (const lang of ['en', 'de', 'es', 'fr', 'pt']) {
    assert.deepEqual(Object.keys(dict[lang]).sort(), trKeys, `EXT_STRINGS.${lang} keys mismatch with tr`);
  }

  await new Promise((r) => setImmediate(r));
  await new Promise((r) => setImmediate(r));

  // 1. Recent History Drawer renders in idle view with İndir ↓ and Hazırla ↻
  assert.equal(getEl('recentHistoryBox').hidden, false);
  assert.equal(getEl('recentHistoryList').children.length, 2);
  const [availRow, expRow] = getEl('recentHistoryList').children;
  const availBtn = availRow.children[2];
  const expBtn = expRow.children[2];
  assert.match(availBtn.textContent, /İndir/);
  assert.match(expBtn.textContent, /Hazırla/);

  await availBtn.dispatch('click');
  assert.ok(bgMessages.some((m) => m.type === 'AKIS_DOWNLOAD_FILE' && m.jobId === 'hist_avail_1' && m.kind === 'file'));

  // 2. Omnibox Music Search & 1-Click 320k MP3 Download (preserves exact HMAC-signed URL)
  getEl('url').value = 'Daft Punk Veridis Quo';
  await getEl('linkForm').dispatch('submit');
  await new Promise((r) => setImmediate(r));

  const searchCall = apiCalls.find((c) => c.endpoint === 'music/search');
  assert.deepEqual(plain(searchCall.body), { query: 'Daft Punk Veridis Quo', source: 'all' });
  assert.equal(getEl('musicSearchBox').hidden, false);
  assert.equal(getEl('recentHistoryBox').hidden, true, 'Recent history must hide while search results are open');
  assert.equal(getEl('musicSearchList').children.length, 1);

  const trackRow = getEl('musicSearchList').children[0];
  const quickMp3Btn = trackRow.children[2];
  await quickMp3Btn.dispatch('click', { stopPropagation() {} });
  await new Promise((r) => setImmediate(r));
  await new Promise((r) => setImmediate(r));

  const musicInspect = apiCalls.find((c) => c.endpoint === 'inspect' && c.body?.track);
  assert.equal(musicInspect.body.url, 'https://music.youtube.com/watch?v=TCd6PfxOy0Y', 'Must preserve signed YTM URL');
  assert.equal(musicInspect.body.mode, 'audio');
  assert.equal(musicInspect.body.quality, 320);

  // 3. 1-Click 24h Share Link on completed audio/video job
  assert.equal(getEl('completed').hidden, false);
  assert.equal(getEl('shareJobBtn').hidden, false);
  await getEl('shareJobBtn').dispatch('click');
  await new Promise((r) => setImmediate(r));
  assert.deepEqual(copiedTexts, ['https://linkten.app/s/shr_abc123']);
  assert.equal(getEl('shareJobLabel').textContent, 'Kopyalandı ✓');

  // 4. Photo Post Choice Cards -> mode='photos' -> Interactive #photoGrid + individual item download
  getEl('url').value = 'https://www.tiktok.com/@creator/photo/7399887766554433221';
  await getEl('linkForm').dispatch('submit');
  await new Promise((r) => setImmediate(r));
  await new Promise((r) => setImmediate(r));

  assert.equal(getEl('qualitySettings').hidden, false);
  const choiceBtns = getEl('qualityOptions').children;
  assert.equal(choiceBtns.length, 3, 'Photo post with music must show Photos, Video MP4, and Audio MP3 cards');
  assert.equal(choiceBtns[0].dataset.photoChoice, 'photos');
  assert.equal(choiceBtns[1].dataset.photoChoice, 'video');
  assert.equal(choiceBtns[2].dataset.photoChoice, 'audio');

  await choiceBtns[0].dispatch('click');
  await new Promise((r) => setImmediate(r));
  await new Promise((r) => setImmediate(r));

  const photoDlApi = apiCalls.find((c) => c.endpoint === 'jobs/job_photo_choice_1/download');
  assert.deepEqual(plain(photoDlApi.body), { mode: 'photos' });
  assert.equal(getEl('shareJobBtn').hidden, true, 'Image gallery must hide share link button');
  assert.equal(getEl('photoGrid').hidden, false);
  assert.equal(getEl('photoGrid').children.length, 3);

  const secondTileDlBtn = getEl('photoGrid').children[1].children[2];
  await secondTileDlBtn.dispatch('click', { stopPropagation() {} });
  assert.ok(
    bgMessages.some((m) => m.type === 'AKIS_DOWNLOAD_FILE' && m.jobId === 'job_photo_choice_1' && m.kind === 'item' && m.itemIndex === 1),
    'Clicking individual photo tile download must request kind=item with itemIndex=1'
  );

  // 5. Clicking Hazırla ↻ on expired recent item calls POST /api/history/<id>/prepare
  await getEl('clearUrlBtn').dispatch('click');
  assert.equal(getEl('recentHistoryBox').hidden, false);
  await expBtn.dispatch('click');
  await new Promise((r) => setImmediate(r));
  assert.ok(apiCalls.some((c) => c.endpoint === 'history/hist_exp_2/prepare'), 'Expired history row must trigger /prepare');
});
