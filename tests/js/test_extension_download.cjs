const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const { test } = require('node:test');

function extension() {
  const elements = new Map();
  const downloads = [];
  let messageHandler;
  const event = () => ({ addListener() {} });
  const chrome = {
    runtime: {
      onInstalled: event(), onStartup: event(),
      onMessage: { addListener(handler) { messageHandler = handler; } },
      sendMessage(payload, callback) { messageHandler(payload, {}, callback); }
    },
    cookies: { async get() { return null; } },
    storage: { local: { get(keys, callback) { if (callback) callback({}); return Promise.resolve({}); } } },
    action: { async setBadgeBackgroundColor() {}, async setBadgeText() {} },
    tabs: { onUpdated: event(), onActivated: event(), async sendMessage() {} },
    contextMenus: { onClicked: event() },
    downloads: { async download(options) { downloads.push(options); return downloads.length; } }
  };
  const fetch = async (url) => ({
    ok: true,
    async json() {
      if (url.endsWith('/session')) return { authenticated: false };
      return { status: 'complete', size: 1024, mode: 'video' };
    }
  });
  const document = {
    getElementById(id) {
      if (!elements.has(id)) elements.set(id, {
        listeners: {}, style: {}, classList: { toggle() {} }, focus() {},
        addEventListener(type, handler) { this.listeners[type] = handler; }
      });
      return elements.get(id);
    }
  };
  const common = { chrome, fetch, URL, setTimeout() {}, clearTimeout() {} };
  const background = vm.createContext({ ...common });
  const popup = vm.createContext({ ...common, document });
  const source = (name) => fs.readFileSync(path.join(__dirname, '../../eklenti', name), 'utf8');
  vm.runInContext(source('background.js'), background);
  vm.runInContext(source('popup.js'), popup);
  vm.runInContext("currentJobId = 'test-job'", popup);
  return { popup, background, chrome, elements, downloads };
}

const settle = () => new Promise(setImmediate);

test('quality selection downloads once when popup and background both observe completion', async () => {
  const { popup, elements, downloads } = extension();
  await vm.runInContext('startDownload(720)', popup);
  await settle();
  assert.equal(downloads.length, 1);
  await vm.runInContext('pollJob(generation)', popup);
  assert.equal(downloads.length, 1);
  assert.equal(elements.get('completed').hidden, false);
  await elements.get('downloadFileBtn').listeners.click();
  await settle();
  assert.equal(downloads.length, 2, 'explicit download button still allows another copy');
});

test('retry delegates automatic download to background', async () => {
  const { elements, downloads } = extension();
  await elements.get('retryButton').listeners.click();
  await settle();
  assert.equal(downloads.length, 1);
});

test('overlapping menu setup calls create each menu only once and allow later setup', async () => {
  const { background, chrome } = extension();
  const menuIds = new Set();
  let removals = 0;
  let creations = 0;
  chrome.contextMenus.removeAll = async () => {
    removals++;
    await settle();
    menuIds.clear();
  };
  chrome.contextMenus.create = (properties, callback) => {
    assert.equal(menuIds.has(properties.id), false, 'duplicate menu ID');
    menuIds.add(properties.id);
    creations++;
    setImmediate(callback);
  };
  await vm.runInContext('Promise.all([setupContextMenus(), setupContextMenus()])', background);
  assert.equal(removals, 1);
  assert.equal(creations, 3);
  assert.equal(menuIds.size, 3);
  await vm.runInContext('setupContextMenus()', background);
  assert.equal(removals, 2);
  assert.equal(creations, 6);
  assert.equal(menuIds.size, 3);
});
