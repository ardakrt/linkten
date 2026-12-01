const { chromium } = require(
  process.env.PLAYWRIGHT_MODULE ||
    'C:/Users/ardak/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright'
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

  await page.addInitScript(() => {
    window.__desktopCalls = { start: [], opened: [], shown: [] };
    let progressCb = null;
    window.akisDesktop = {
      isDesktop: true,
      onLocalProgress(cb) {
        progressCb = cb;
        return () => {
          progressCb = null;
        };
      },
      async startLocalDownload(opts) {
        window.__desktopCalls.start.push(opts);
        progressCb?.({
          id: opts.id,
          statusText: 'Bilgisayardan indiriliyor…',
          details: 'Bilgisayardan indiriliyor · 2.5 / 5.0 MB',
          progress: 50
        });
        return {
          ok: true,
          filePath: 'C:\\Users\\ardak\\Downloads\\Linkten\\blocked-video.mp4',
          title: opts.title || 'Blocked X Video',
          platform: 'X',
          size: 5242880
        };
      },
      async cancelLocalDownload() {
        return { ok: true };
      },
      openLocalFile(p) {
        window.__desktopCalls.opened.push(p);
      },
      showLocalFolder(p) {
        window.__desktopCalls.shown.push(p);
      }
    };
  });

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
        const body = route.request().postDataJSON();
        mode = body.url.includes('1999999999999999999') ? 'blocked-x' : 'multi-x';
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
        if (mode === 'blocked-x') {
          return route.fulfill({
            json: {
              id: jobId,
              status: 'error',
              error_code: 'platform_blocked',
              error: 'Platform sunucu IP adresini engelledi.',
              platform: 'X',
              url: 'https://x.com/user/status/1999999999999999999',
              title: 'Blocked X Video'
            }
          });
        }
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

  // Blocked job inside Electron Desktop offers local fallback & completes cleanly
  await page.locator('#url').fill('https://x.com/user/status/1999999999999999999');
  await page.locator('#desktopFallbackButton').waitFor({ state: 'visible' });
  await page.locator('#desktopFallbackButton').click();
  await page.locator('#completed').waitFor({ state: 'visible' });
  assert.equal(await page.locator('#desktopCompletedActions').isVisible(), true);
  assert.equal(await page.locator('#file').isHidden(), true);
  assert.match(await page.locator('#size').innerText(), /Bilgisayarına kaydedildi/);
  await page.locator('#desktopOpenFile').click();
  await page.locator('#desktopShowFolder').click();

  const desktopCalls = await page.evaluate(() => window.__desktopCalls);
  assert.equal(desktopCalls.start.length, 1);
  assert.equal(desktopCalls.opened[0], 'C:\\Users\\ardak\\Downloads\\Linkten\\blocked-video.mp4');
  assert.equal(desktopCalls.shown[0], 'C:\\Users\\ardak\\Downloads\\Linkten\\blocked-video.mp4');

  // Mobile viewport overflow check
  await page.setViewportSize({ width: 390, height: 844 });
  assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), true);

  assert.deepEqual(errors, []);
  await browser.close();
  server.close();
  console.log('PASS: Facebook detection, X multi-video switcher & batch queue, Electron Desktop local fallback UI.');
})().catch((err) => {
  console.error(err);
  process.exit(1);
});
