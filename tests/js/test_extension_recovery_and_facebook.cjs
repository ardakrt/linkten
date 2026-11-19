const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const vm = require('node:vm');

function makeElement(id) {
  const el = {
    id,
    hidden: false,
    disabled: false,
    value: '',
    textContent: '',
    checked: true,
    dataset: {},
    style: {},
    children: [],
    listeners: {},
    attributes: {},
    classList: {
      classes: new Set(),
      toggle(name, force) {
        if (force === undefined) {
          if (this.classes.has(name)) this.classes.delete(name);
          else this.classes.add(name);
        } else if (force) {
          this.classes.add(name);
        } else {
          this.classes.delete(name);
        }
      },
      contains(name) {
        return this.classes.has(name);
      }
    },
    addEventListener(type, fn) {
      this.listeners[type] ||= [];
      this.listeners[type].push(fn);
    },
    dispatchEvent(event) {
      for (const fn of this.listeners[event.type] || []) fn(event);
    },
    append(...nodes) {
      this.children.push(...nodes);
    },
    replaceChildren(...nodes) {
      this.children = [...nodes];
    },
    querySelectorAll() {
      return this.children;
    },
    getAttribute(k) {
      return this.attributes[k] || null;
    },
    focus() {},
    remove() {}
  };
  return el;
}

test('capture.js collects progressive MP4 streams and filters HLS/DASH/byte-range/blob', () => {
  const code = fs.readFileSync(path.join(__dirname, '..', '..', 'eklenti', 'capture.js'), 'utf8');
  const videoEl = {
    currentSrc: 'https://video.twimg.com/ext_tw_video/111/pu/vid/avc1/1280x720/clean.mp4?tag=12',
    videoWidth: 1280,
    videoHeight: 720,
    getBoundingClientRect() {
      return { width: 480, height: 270 };
    },
    querySelectorAll() {
      return [
        { src: 'blob:https://x.com/abc-123' },
        { src: 'https://video.twimg.com/ext_tw_video/111/pl/stream.m3u8' },
        { src: 'https://video.fbcdn.net/v/video.mp4?bytestart=0&byteend=4095' },
        { src: 'https://video.twimg.com/ext_tw_video/111/pu/vid/avc1/640x360/low.mp4?tag=12' }
      ];
    }
  };
  const sandbox = {
    URL,
    location: new URL('https://x.com/user/status/111'),
    document: {
      title: 'Test Gönderi',
      querySelectorAll(sel) {
        return sel === 'video' ? [videoEl] : [];
      }
    },
    performance: {
      getEntriesByType() {
        return [
          { name: 'https://video.cdninstagram.com/o1/v/t2/f2/dash.mpd' },
          { name: 'https://video.xx.fbcdn.net/v/t42.1790-2/hd_video.mp4?efg=123' }
        ];
      }
    },
    globalThis: {}
  };
  vm.runInNewContext(code, sandbox);
  const res = sandbox.globalThis.__akisCollectPageMedia('https://x.com/user/status/111');
  assert.equal(res.title, 'Test Gönderi');
  const urls = res.streams.map((s) => s.url);
  assert.ok(urls.includes('https://video.twimg.com/ext_tw_video/111/pu/vid/avc1/1280x720/clean.mp4?tag=12'));
  assert.ok(urls.includes('https://video.xx.fbcdn.net/v/t42.1790-2/hd_video.mp4?efg=123'));
  assert.ok(!urls.some((u) => u.startsWith('blob:') || u.includes('.m3u8') || u.includes('.mpd') || u.includes('bytestart=')));
});

test('popup.js supports Facebook normalization, X multi-video switcher, and Stage 1 -> Stage 2 consented recovery', async () => {
  const elements = new Map();
  const getEl = (id) => {
    if (!elements.has(id)) elements.set(id, makeElement(id));
    return elements.get(id);
  };
  const bgMessages = [];
  const fetchCalls = [];
  let stage1CapResponse = {
    ok: true,
    matchedTab: true,
    title: 'Sekme Videosu',
    streams: [{ url: 'https://video.twimg.com/vid/720.mp4', qualityLabel: '720p' }]
  };
  let nextJobResponse = {
    id: 'job-err-1',
    status: 'error',
    error_code: 'platform_blocked',
    error: 'Platform sunucudan gelen isteği engelledi.',
    platform: 'X',
    url: 'https://x.com/user/status/123',
    phase: 'inspect'
  };

  const sandbox = {
    URL,
    Math,
    Set,
    Map,
    Array,
    Number,
    String,
    Boolean,
    Promise,
    Intl,
    encodeURIComponent,
    setTimeout(fn) {
      fn._scheduled = true;
      return 1;
    },
    clearTimeout() {},
    document: {
      getElementById: getEl,
      createElement: (tag) => makeElement(tag),
      execCommand: () => false
    },
    navigator: {},
    chrome: {
      runtime: {
        sendMessage(payload, cb) {
          bgMessages.push(payload);
          if (payload.type === 'AKIS_GET_TOKEN') return cb({ token: 'tok-ext' });
          if (payload.type === 'AKIS_CAPTURE_TAB_MEDIA') return cb(stage1CapResponse);
          if (payload.type === 'AKIS_DOWNLOAD_DIRECT') return cb({ ok: true });
          if (payload.type === 'AKIS_RETRY_WITH_COOKIES') return cb({ ok: true });
          cb({ ok: true });
        }
      },
      tabs: {
        query(_q, cb) {
          const rows = [{ id: 77, url: 'https://example.com/' }];
          if (cb) cb(rows);
          return Promise.resolve(rows);
        }
      },
      storage: {
        local: {
          get(_k, cb) {
            const val = { inPageButton: true };
            if (cb) cb(val);
            return Promise.resolve(val);
          },
          set(_d, cb) {
            if (cb) cb();
            return Promise.resolve();
          }
        }
      }
    },
    fetch: async (url, init) => {
      const body = init?.body ? JSON.parse(init.body) : null;
      fetchCalls.push({ url, method: init?.method || 'GET', body });
      if (url.endsWith('/session')) return { ok: true, status: 200, json: async () => ({ authenticated: true }) };
      if (url.endsWith('/inspect')) return { ok: true, status: 200, json: async () => ({ id: nextJobResponse.id }) };
      if (url.endsWith('/download')) return { ok: true, status: 200, json: async () => ({ ok: true }) };
      if (url.endsWith('/batch')) return { ok: true, status: 202, json: async () => ({ items: body.urls }) };
      if (url.includes('/jobs/')) return { ok: true, status: 200, json: async () => nextJobResponse };
      return { ok: true, status: 200, json: async () => ({}) };
    }
  };
  const code = fs.readFileSync(path.join(__dirname, '..', '..', 'eklenti', 'popup.js'), 'utf8');
  const ctx = vm.createContext(sandbox);
  vm.runInContext(code, ctx);
  await new Promise((r) => setTimeout(r, 25));

  // Facebook URL normalization
  assert.equal(ctx.normalizeVideoUrl('https://fb.watch/clip99/')?.platform, 'Facebook');
  assert.equal(ctx.normalizeVideoUrl('https://m.facebook.com/watch/?v=998877')?.url, 'https://www.facebook.com/watch/?v=998877');
  assert.equal(ctx.normalizeVideoUrl('https://www.facebook.com/share/r/ab12/')?.platform, 'Facebook');
  assert.equal(ctx.normalizeVideoUrl('http://www.facebook.com/reel/123'), null);

  // Recoverable error Stage 1 capture runs cookie-free and offers direct download
  await ctx.startInspect('https://x.com/user/status/123');
  await new Promise((r) => setTimeout(r, 25));
  assert.equal(getEl('recoveryCard').hidden, false);
  assert.equal(getEl('recoveryStreams').children.length, 1);
  assert.ok(bgMessages.some((m) => m.type === 'AKIS_CAPTURE_TAB_MEDIA' && !m.confirm));
  assert.ok(!bgMessages.some((m) => m.type === 'AKIS_RETRY_WITH_COOKIES'), 'Must NOT send cookies automatically');

  // Stage 1 direct button triggers AKIS_DOWNLOAD_DIRECT
  getEl('recoveryStreams').children[0].listeners.click[0]();
  await new Promise((r) => setTimeout(r, 15));
  assert.ok(bgMessages.some((m) => m.type === 'AKIS_DOWNLOAD_DIRECT' && m.url === 'https://video.twimg.com/vid/720.mp4'));

  // Explicit Stage 2 click sends confirm: true
  await getEl('recoveryConfirmCookiesBtn').listeners.click[0]();
  const cookieRetry = bgMessages.find((m) => m.type === 'AKIS_RETRY_WITH_COOKIES');
  assert.equal(cookieRetry.confirm, true);
  assert.equal(cookieRetry.platform, 'X');

  // Multi-video X inspect & Video 2 download + Queue all
  nextJobResponse = {
    id: 'job-multi-x',
    status: 'ready',
    platform: 'X',
    url: 'https://x.com/user/status/999',
    title: 'İki klip',
    qualities: ['best', 720],
    video_entries: [
      { index: 1, title: 'Video 1', duration: 10, qualities: ['best', 720], audio_available: true },
      { index: 2, title: 'Video 2', duration: 20, qualities: ['best', 1080], audio_available: true }
    ]
  };
  await ctx.startInspect('https://x.com/user/status/999');
  await new Promise((r) => setTimeout(r, 25));
  assert.equal(getEl('videoEntries').hidden, false);
  assert.equal(getEl('videoEntryTabs').children.length, 2);
  getEl('videoEntryTabs').children[1].listeners.click[0]();
  await ctx.startDownload(1080, 'video');
  const dlCall = fetchCalls.find((c) => c.url.endsWith('/download'));
  assert.equal(dlCall.body.video_index, 2);

  await getEl('queueAllVideosButton').listeners.click[0]();
  const batchCall = fetchCalls.find((c) => c.url.endsWith('/batch'));
  assert.deepEqual(batchCall.body.urls, [{ url: 'https://x.com/user/status/999', video_index: 1 }]);
});

test('background.js enforces HTTPS for direct streams and explicit confirmation for cookie retries', async () => {
  let msgHandler = null;
  const downloads = [];
  const posted = [];
  const bgSandbox = {
    URL,
    Set,
    Map,
    Math,
    String,
    Number,
    Array,
    Promise,
    JSON,
    chrome: {
      storage: {
        local: {
          get(_k, cb) {
            const val = { sessionToken: 'tok-bg' };
            if (cb) cb(val);
            return Promise.resolve(val);
          },
          set(_d, cb) {
            if (cb) cb();
            return Promise.resolve();
          },
          remove(_k, cb) {
            if (cb) cb();
            return Promise.resolve();
          }
        }
      },
      cookies: {
        get() { return Promise.resolve({ value: 'tok-bg' }); },
        set() { return Promise.resolve(); },
        remove() { return Promise.resolve(); },
        async getAll({ domain }) {
          return [
            { domain, name: 'c_user', value: '12345', path: '/', secure: true, expirationDate: 1999999999 }
          ];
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
        onMessage: { addListener(fn) { msgHandler = fn; } }
      },
      tabs: {
        onUpdated: { addListener: () => {} },
        onActivated: { addListener: () => {} },
        sendMessage: async () => {}
      }
    },
    setTimeout,
    clearTimeout,
    fetch: async (url, init) => {
      posted.push({ url, method: init?.method || 'GET', body: init?.body ? JSON.parse(init.body) : null });
      return { ok: true, status: 202, json: async () => ({ ok: true }) };
    }
  };
  const code = fs.readFileSync(path.join(__dirname, '..', '..', 'eklenti', 'background.js'), 'utf8');
  vm.runInNewContext(code, bgSandbox);
  assert.equal(typeof msgHandler, 'function');

  const sendMsg = (msg) =>
    new Promise((resolve) => {
      msgHandler(msg, {}, resolve);
    });

  // Reject non-HTTPS direct stream
  const badDirect = await sendMsg({ type: 'AKIS_DOWNLOAD_DIRECT', url: 'http://cdn.example/video.mp4', title: 'Bad' });
  assert.equal(badDirect.ok, false);

  // Accept HTTPS direct stream with sanitized filename
  const goodDirect = await sendMsg({ type: 'AKIS_DOWNLOAD_DIRECT', url: 'https://video.fbcdn.net/v/clip.mp4', title: 'Test: Video?' });
  assert.equal(goodDirect.ok, true);
  assert.equal(downloads[0].url, 'https://video.fbcdn.net/v/clip.mp4');
  assert.equal(downloads[0].filename, 'Test Video .mp4'.replace(' .mp4', '.mp4'));

  // Reject AKIS_RETRY_WITH_COOKIES without confirm: true
  const rejectedCookie = await sendMsg({ type: 'AKIS_RETRY_WITH_COOKIES', jobId: 'j1', platform: 'Facebook', confirm: false });
  assert.equal(rejectedCookie.ok, false);

  // Accept confirmed retry with Facebook cookies
  const okCookie = await sendMsg({ type: 'AKIS_RETRY_WITH_COOKIES', jobId: 'j1', platform: 'Facebook', confirm: true });
  assert.equal(okCookie.ok, true);
  const retryReq = posted.find((r) => r.url.endsWith('jobs/j1/retry'));
  assert.equal(retryReq.body.ephemeral_confirm, true);
  assert.ok(retryReq.body.ephemeral_cookies.includes('c_user\t12345'));
});
