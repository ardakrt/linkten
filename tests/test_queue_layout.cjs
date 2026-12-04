/* Run with node --test tests/test_queue_layout.cjs or node tests/test_queue_layout.cjs. */
const test = require('node:test');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const assert = require('node:assert/strict');

const ROOT = path.resolve(__dirname, '..');

test('arrangeQueue groups active/previous items, computes ZIP archive links, and hides empty queue', () => {
  const source = fs.readFileSync(path.join(ROOT, 'static', 'extras.js'), 'utf8');
  const arrangement = source.slice(source.indexOf('function arrangeQueue()'), source.indexOf('function resetBatch()'));

  const nodes = {};
  const makeLabelNode = () => ({ textContent: '' });

  for (const id of [
    'batchItems',
    'previousItems',
    'activeQueue',
    'previousQueue',
    'activeQueueHead',
    'previousQueueHead',
    'queueActions',
    'previousCount',
    'otherCount',
    'batchQueue',
    'listCount',
    'listHint',
    'retryFailed',
    'queueDownloadZip',
    'clearFinished'
  ]) {
    const classes = new Set();
    const childLabels = {
      '.queue-retry-label': makeLabelNode(),
      '.queue-zip-label': makeLabelNode(),
      '.queue-clear-label': makeLabelNode()
    };
    nodes[id] = {
      id,
      children: [],
      dataset: {},
      hidden: false,
      href: '',
      textContent: '',
      parentElement: null,
      classList: {
        toggle(cls, force) {
          if (force) classes.add(cls);
          else classes.delete(cls);
        },
        contains(cls) {
          return classes.has(cls);
        }
      },
      querySelector(sel) {
        return childLabels[sel] || null;
      },
      append(el) {
        if (el.parentElement && el.parentElement.children) {
          el.parentElement.children = el.parentElement.children.filter((c) => c !== el);
        }
        el.parentElement = this;
        this.children.push(el);
      },
      insertBefore(el, before) {
        for (const parent of Object.values(nodes)) {
          parent.children = parent.children.filter((child) => child !== el);
        }
        el.parentElement = this;
        const index = before ? this.children.indexOf(before) : -1;
        this.children.splice(index < 0 ? this.children.length : index, 0, el);
      }
    };
  }

  const entries = ['complete', 'ready', 'downloading', 'error', 'queued', 'cancelled', 'cancelling'].map(
    (status, i) => ({
      id: String(i),
      job: { status, size: status === 'complete' ? 5 * 1048576 : 0 },
      element: {
        hidden: false,
        remove() {
          for (const parent of Object.values(nodes)) {
            parent.children = parent.children.filter((child) => child !== this);
          }
        }
      }
    })
  );

  const context = vm.createContext({
    $: (id) => nodes[id],
    window: {},
    URLSearchParams,
    AkisCommon: {
      formatBytes(bytes) {
        return `${(bytes / 1048576).toFixed(1)} MB`;
      }
    },
    queueArchiveName: 'Mix List',
    batchEntries: entries,
    jobId: '2'
  });

  vm.runInContext(arrangement + ';arrangeQueue()', context);

  assert.equal(nodes.otherCount.textContent, '2'); // ready + queued, excluding main download
  assert.equal(nodes.previousCount.textContent, '1 hazır · 1 hata'); // complete + failed; cancellations removed
  assert.equal(nodes.listCount.textContent, '4');
  assert.equal(context.batchEntries.length, 5);
  assert.equal(nodes.listHint.textContent, '1 hazırlanıyor · 1 kalite bekliyor · 1 hazır · 1 başarısız');
  assert.equal(entries[2].element.hidden, true);
  assert(!nodes.batchItems.children.includes(entries[2].element));
  assert.equal(nodes.queueDownloadZip.hidden, true);
  assert.equal(nodes.retryFailed.hidden, false);
  assert.equal(nodes.retryFailed.querySelector('.queue-retry-label').textContent, 'Hatalıları tekrar dene (1)');

  context.jobId = '1';
  vm.runInContext('arrangeQueue()', context);
  assert.equal(entries[2].element.hidden, false); // old main returns to the other list
  assert.equal(entries[1].element.hidden, true);

  entries[2].job.status = 'complete';
  entries[2].job.size = 3 * 1048576;
  vm.runInContext('arrangeQueue()', context);
  assert.equal(nodes.previousCount.textContent, '2 hazır · 1 hata');
  assert(nodes.previousItems.children.includes(entries[2].element));
  assert.equal(nodes.listHint.textContent, '1 hazırlanıyor · 2 hazır (ZIP) · 1 başarısız');
  assert.equal(nodes.queueDownloadZip.hidden, false);
  assert.equal(nodes.queueDownloadZip.href, 'api/queue/archive?name=Mix+List&exclude_id=1');
  assert.equal(nodes.queueDownloadZip.querySelector('.queue-zip-label').textContent, 'ZIP indir (2 · 8.0 MB)');
  assert.equal(nodes.batchQueue.classList.contains('has-zip-pack'), true);

  context.batchEntries = [];
  vm.runInContext('arrangeQueue()', context);
  assert.equal(nodes.batchQueue.hidden, true);
});
