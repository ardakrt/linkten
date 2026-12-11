const { test } = require('node:test');
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const vm = require('node:vm');

test('large source estimates can reach server-side plan and output validation', () => {
  const source = readFileSync('static/app.js', 'utf8');
  const handler = source.slice(source.indexOf('function updatePrepareButton('), source.indexOf('function renderQualities('));
  for (const gb of [1, 2, 2.1, 3, 4]) {
    const button = { setAttribute() {} };
    const calls = [];
    const context = {
      $: id => id === 'quickDownloadButton' ? button : {},
      outputMode: 'video', selectedQuality: 2160, flowText: x => x,
      asksForQuality: () => true, prepare: quality => calls.push(quality),
      job: { estimates: { video: { 2160: gb * 1024 ** 3 } } },
    };
    vm.runInNewContext(handler + '\nupdatePrepareButton(job)', context);
    button.onclick();
    assert.deepEqual(calls, [2160]);
  }
});
