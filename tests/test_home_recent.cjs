const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const { test } = require('node:test');

const HOME_JS = fs.readFileSync(path.join(__dirname, '../static/home.js'), 'utf8');
const settle = () => new Promise(setImmediate);

function createClassList() {
  const classes = new Set();
  return {
    add: (...names) => names.forEach((n) => classes.add(n)),
    remove: (...names) => names.forEach((n) => classes.delete(n)),
    contains: (name) => classes.has(name),
    toggle: (name, force) => {
      if (force === undefined) {
        if (classes.has(name)) { classes.delete(name); return false; }
        classes.add(name); return true;
      }
      if (force) classes.add(name);
      else classes.delete(name);
      return Boolean(force);
    }
  };
}

function createHarness({ initialAuthenticated = false } = {}) {
  const createdArticles = [];
  const pendingFetches = [];
  let now = 10000;

  function createElement(tag, id = '') {
    const attributes = {};
    const listeners = {};
    const el = {
      tagName: tag.toUpperCase(),
      id,
      children: [],
      parentNode: null,
      dataset: {},
      style: {},
      hidden: false,
      textContent: '',
      innerHTML: '',
      classList: createClassList(),
      attributes,
      listeners,
      mutations: { replaceChildren: 0, insertBefore: 0, remove: 0 },
      setAttribute(name, value) { attributes[name] = String(value); },
      getAttribute(name) { return attributes[name] ?? null; },
      removeAttribute(name) { delete attributes[name]; },
      addEventListener(type, fn) {
        if (!listeners[type]) listeners[type] = [];
        listeners[type].push(fn);
      },
      querySelector() { return null; },
      remove() {
        el.mutations.remove++;
        if (el.parentNode) {
          const idx = el.parentNode.children.indexOf(el);
          if (idx !== -1) el.parentNode.children.splice(idx, 1);
          el.parentNode = null;
        }
      },
      append(...nodes) {
        for (const node of nodes) {
          if (typeof node === 'string') continue;
          if (node.parentNode) node.remove();
          node.parentNode = el;
          el.children.push(node);
        }
      },
      replaceChildren(...nodes) {
        el.mutations.replaceChildren++;
        for (const child of el.children) child.parentNode = null;
        el.children.length = 0;
        el.append(...nodes);
      },
      insertBefore(node, refNode) {
        el.mutations.insertBefore++;
        if (node.parentNode) node.remove();
        node.parentNode = el;
        if (!refNode) {
          el.children.push(node);
          return node;
        }
        const idx = el.children.indexOf(refNode);
        if (idx === -1) el.children.push(node);
        else el.children.splice(idx, 0, node);
        return node;
      }
    };
    if (tag === 'article') createdArticles.push(el);
    return el;
  }

  const elements = new Map();
  const homeRecent = createElement('section', 'homeRecent');
  const allLink = createElement('a');
  homeRecent.querySelector = (sel) => (sel === 'a' ? allLink : null);
  elements.set('homeRecent', homeRecent);
  elements.set('homeRecentList', createElement('div', 'homeRecentList'));
  elements.set('homeRecentNotice', createElement('p', 'homeRecentNotice'));
  elements.set('file', createElement('a', 'file'));

  const body = createElement('body');
  if (initialAuthenticated) body.classList.add('authenticated');

  const document = {
    hidden: false,
    body,
    createElement,
    getElementById(id) {
      if (!elements.has(id)) elements.set(id, createElement('div', id));
      return elements.get(id);
    }
  };

  const windowListeners = new Map();
  const windowObj = {
    addEventListener(type, fn) {
      if (!windowListeners.has(type)) windowListeners.set(type, []);
      windowListeners.get(type).push(fn);
    },
    dispatchEvent(event) {
      for (const fn of windowListeners.get(event.type) || []) fn(event);
    }
  };

  function fetch(url, init = {}) {
    return new Promise((resolve, reject) => {
      const entry = {
        url,
        init,
        aborted: false,
        resolveItems(items) {
          resolve({ ok: true, async json() { return { items }; } });
        },
        resolveStatus(ok = false) {
          resolve({ ok, async json() { return {}; } });
        },
        rejectWith(err) {
          reject(err);
        }
      };
      if (init.signal) {
        init.signal.addEventListener('abort', () => {
          entry.aborted = true;
          const abortErr = new Error('Aborted');
          abortErr.name = 'AbortError';
          reject(abortErr);
        });
      }
      pendingFetches.push(entry);
    });
  }

  const FakeDate = class extends Date {
    static now() { return now; }
  };

  const context = vm.createContext({
    document,
    window: windowObj,
    fetch,
    AbortController,
    Date: FakeDate,
    URL,
    setTimeout,
    clearTimeout,
    Map,
    Set,
    Array,
    JSON
  });
  vm.runInContext(HOME_JS, context);

  return {
    section: elements.get('homeRecent'),
    list: elements.get('homeRecentList'),
    notice: elements.get('homeRecentNotice'),
    allLink,
    body,
    document,
    windowObj,
    createdArticles,
    pendingFetches,
    advanceTime(ms) { now += ms; }
  };
}

function sampleItem(jobId, title = `Video ${jobId}`, available = true) {
  return {
    job_id: jobId,
    title,
    platform: 'X',
    mode: 'video',
    quality: 'Kaynak kalitesi',
    thumbnail: `https://cdn.example/${jobId}.jpg`,
    available,
    downloaded: '12 Kas'
  };
}

test('waits for session resolution before rendering guest state and avoids initial flash', async () => {
  const h = createHarness({ initialAuthenticated: false });
  assert.equal(h.list.children.length, 0, 'does not flash guest box while session check is pending');
  assert.equal(h.allLink.hidden, true);
  assert.equal(h.pendingFetches.length, 0);

  h.body.classList.add('authenticated');
  h.windowObj.dispatchEvent({ type: 'akis:session' });
  assert.equal(h.pendingFetches.length, 1);

  h.pendingFetches.shift().resolveItems([sampleItem('a'), sampleItem('b')]);
  await settle();

  assert.equal(h.list.children.length, 2);
  assert.equal(h.createdArticles.length, 2);
  assert.equal(h.allLink.hidden, false);
});

test('does not clear or recreate DOM rows on focus refresh when items are unchanged', async () => {
  const h = createHarness({ initialAuthenticated: true });
  assert.equal(h.pendingFetches.length, 1);
  const items = [sampleItem('1'), sampleItem('2'), sampleItem('3')];
  h.pendingFetches.shift().resolveItems(items);
  await settle();

  const initialNodes = [...h.list.children];
  const initialReplaceCount = h.list.mutations.replaceChildren;
  assert.equal(initialNodes.length, 3);

  h.advanceTime(1000);
  h.windowObj.dispatchEvent({ type: 'focus' });
  assert.equal(h.pendingFetches.length, 1);
  assert.equal(h.list.children.length, 3, 'keeps existing items visible while fetch is in flight');
  assert.equal(h.list.getAttribute('aria-busy'), null, 'avoids aria-busy flicker during background refresh');

  h.pendingFetches.shift().resolveItems(items);
  await settle();

  assert.equal(h.list.mutations.replaceChildren, initialReplaceCount);
  assert.equal(h.createdArticles.length, 3, 'no articles recreated for unchanged items');
  h.list.children.forEach((node, idx) => assert.equal(node, initialNodes[idx]));
});

test('reuses unchanged article nodes when a new download shifts positions', async () => {
  const h = createHarness({ initialAuthenticated: true });
  const item1 = sampleItem('1');
  const item2 = sampleItem('2');
  const item3 = sampleItem('3');
  h.pendingFetches.shift().resolveItems([item1, item2, item3]);
  await settle();

  const origFirst = h.list.children[0];
  const origSecond = h.list.children[1];

  h.advanceTime(1000);
  h.windowObj.dispatchEvent({ type: 'focus' });
  h.pendingFetches.shift().resolveItems([sampleItem('4'), item1, item2]);
  await settle();

  assert.equal(h.list.children.length, 3);
  assert.equal(h.createdArticles.length, 4, 'only the new top item created a new <article>');
  assert.equal(h.list.children[1], origFirst);
  assert.equal(h.list.children[2], origSecond);
});

test('preserves rendered items on transient background fetch failure', async () => {
  const h = createHarness({ initialAuthenticated: true });
  h.pendingFetches.shift().resolveItems([sampleItem('1')]);
  await settle();

  const existingRow = h.list.children[0];
  h.advanceTime(1000);
  h.windowObj.dispatchEvent({ type: 'focus' });
  h.pendingFetches.shift().rejectWith(new Error('network blip'));
  await settle();

  assert.equal(h.list.children.length, 1);
  assert.equal(h.list.children[0], existingRow);
  assert.equal(h.notice.textContent, 'Son indirmeler güncellenemedi.');
});

test('clears rows immediately on logout and aborts in-flight authenticated fetch', async () => {
  const h = createHarness({ initialAuthenticated: true });
  const firstFetch = h.pendingFetches[0];
  firstFetch.resolveItems([sampleItem('1')]);
  await settle();
  assert.equal(h.list.children.length, 1);

  h.advanceTime(1000);
  h.windowObj.dispatchEvent({ type: 'focus' });
  const secondFetch = h.pendingFetches[1];

  h.body.classList.remove('authenticated');
  h.windowObj.dispatchEvent({ type: 'akis:session' });
  await settle();

  assert.equal(secondFetch.aborted, true);
  assert.equal(h.section.hidden, true);
  assert.equal(h.allLink.hidden, true);
  assert.equal(h.list.children.length, 0);
});
