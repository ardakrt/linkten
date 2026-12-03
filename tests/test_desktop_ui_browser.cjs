const { chromium } = require(
  process.env.PLAYWRIGHT_MODULE || 'playwright'
);
const path = require('node:path');
const assert = require('node:assert/strict');

(async () => {
  const server = require('node:http').createServer((req, res) => {
    res.writeHead(200, { 'Content-Type': 'text/plain' });
    res.end('ok');
  });
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));

  const browser = await chromium.launch({ channel: 'chrome', headless: true });
  const page = await browser.newPage({ viewport: { width: 1280, height: 900 } });
  const errors = [];
  page.on('pageerror', (e) => errors.push(e.message));

  const jobId = 'e'.repeat(32);
  let mode = 'multi-x';
  const batchRequests = [];
  const downloadRequests = [];

  await page.route('**/*', async (route) => {
    const u = new URL(route.request().url());
    if (u.pathname.startsWith('/indir/api/')) {
      if (u.pathname.endsWith('/session')) return route.fulfill({ json: { authenticated: true } });
      if (u.pathname.endsWith('/jobs')) return route.fulfill({ json: { items: [] } });
      if (u.pathname.endsWith('/inspect')) {
        mode = 'multi-x';
        return route.fulfill({ json: { id: jobId } });
      }
      if (u.pathname.endsWith('/download')) {
        downloadRequests.push(route.request().postDataJSON());
        mode = 'multi-x-complete';
        return route.fulfill({ json: { ok: true } });
      }
      if (u.pathname.endsWith('/batch')) {
        batchRequests.push(route.request().postDataJSON());
        return route.fulfill({ json: { items: [{ id: 'b'.repeat(32) }] } });
      }
      if (u.pathname.endsWith('/' + jobId)) {
        return route.fulfill({
          json: {
            id: jobId,
            status: mode === 'multi-x-complete' ? 'complete' : 'ready',
            size: 4000000,
            quality: 1080,
            mode: 'video',
            platform: 'X',
            url: 'https://x.com/user/status/1888888888888888888',
            title: 'İki klip gönderi',
            duration: 12,
            qualities: ['best', 720],
            audio_available: true,
            video_entries: [
              { index: 1, title: 'Birinci Klip', duration: 12, qualities: ['best', 720], audio_available: true },
              { index: 2, title: 'İkinci Klip', duration: 28, qualities: ['best', 1080, 480], audio_available: true }
            ]
          }
        });
      }
      return route.fulfill({ json: {} });
    }
    const file = u.pathname === '/indir/' ? 'static/index.html' : u.pathname.replace('/indir/', '');
    if (!file.startsWith('static/')) return route.abort();
    return route.fulfill({ path: path.resolve(file) });
  });

  await page.goto('http://127.0.0.1:' + server.address().port + '/indir/');

  // Facebook platform badge check
  await page.locator('#url').fill('https://fb.watch/demoVideo123/');
  assert.equal(await page.locator('#detectedPlatform').innerText(), 'Facebook');

  // Multi-video X flow
  await page.locator('#url').fill('https://x.com/user/status/1888888888888888888');
  await page.locator('#videoEntries').waitFor({ state: 'visible' });
  assert.equal(await page.locator('.video-entry-tab').count(), 2);
  await page.locator('.video-entry-tab', { hasText: 'Video 2' }).click();
  assert.equal(await page.locator('#title').innerText(), 'İkinci Klip');
  await page.locator('#queueAllVideosButton').click();
  assert.equal(batchRequests.length, 1);
  assert.deepEqual(batchRequests[0].urls, [
    { url: 'https://x.com/user/status/1888888888888888888', video_index: 1 }
  ]);
  await page.getByRole('button', { name: /1080p/ }).click();
  await page.locator('#completed').waitFor({ state: 'visible' });
  assert.equal(downloadRequests[0].video_index, 2);

  // Mobile viewport overflow check
  await page.setViewportSize({ width: 390, height: 844 });
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), true);

  assert.deepEqual(errors, []);
  await browser.close();
  server.close();
  console.log('PASS: Facebook detection, X multi-video switcher & batch queue.');
})().catch((err) => {
  console.error(err);
  process.exit(1);
});
