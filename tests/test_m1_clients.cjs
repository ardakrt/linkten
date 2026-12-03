const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const { execFileSync } = require('node:child_process');

const ROOT = path.resolve(__dirname, '..');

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
