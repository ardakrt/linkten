// Run with node tests/test_login_recovery.cjs. APIs use isolated fixtures.
const { chromium } = require(process.env.PLAYWRIGHT_MODULE || 'C:/Users/ardak/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
const path = require('node:path');
const fs = require('node:fs/promises');
const assert = require('node:assert/strict');

(async () => {
  const browser = await chromium.launch({ channel: 'chrome', headless: true });
  try {
    const page = await browser.newPage({ serviceWorkers: 'block' });
    const errors = [];
    page.on('pageerror', error => errors.push(error.message));
    let authenticated = false, jobRequests = 0, releaseStale, sessionGate, historyGate, avatarGate;
    let avatarVersion = 0;
    let bootstrapHome = false, sessionRequests = 0, historyRequests = 0;
    await page.route('**/*', async route => {
      const url = new URL(route.request().url());
      if (url.pathname.startsWith('/api/')) {
        if (url.pathname === '/api/session') {
          sessionRequests++;
          if (sessionGate) await sessionGate;
          const account = authenticated ? { display_name: 'Arda', avatar_url: '/api/profile/avatar?v=' + avatarVersion } : {};
          return route.fulfill({ json: { authenticated, ...account } });
        }
        if (url.pathname === '/api/profile/avatar') {
          if (avatarGate) await avatarGate;
          return route.fulfill({ path: path.resolve('static/icon-192.png'), contentType: 'image/png' });
        }
        if (url.pathname === '/api/history') {
          historyRequests++;
          if (historyGate) await historyGate;
          const items = Array.from({ length: 3 }, (_, index) => ({
            job_id: String(index), title: 'Örnek dosya ' + index, platform: 'YouTube',
            mode: 'video', quality: 720, downloaded: 1780000000, available: true,
          }));
          return route.fulfill({ json: { items } });
        }
        if (url.pathname === '/api/login') {
          authenticated = true;
          return route.fulfill({ json: { ok: true } });
        }
        if (url.pathname === '/api/stale') {
          await new Promise(resolve => { releaseStale = resolve; });
          return route.fulfill({ status: 401, json: { error: 'Old session expired' } });
        }
        if (url.pathname === '/api/jobs') {
          jobRequests++;
          // Reproduce a background response arriving after the login panel opens.
          await new Promise(resolve => setTimeout(resolve, 100));
          if (!authenticated) return route.fulfill({ status: 401, json: { error: 'Oturumun sonlandı. Tekrar giriş yap.' } });
          return route.fulfill({ json: { items: [] } });
        }
        return route.fulfill({ json: { items: [] } });
      }
      if (url.origin !== 'http://akis.test') return route.abort();
      const file = url.pathname === '/' ? 'static/index.html' : url.pathname.slice(1);
      if (!file.startsWith('static/')) return route.abort();
      if (file === 'static/index.html' && bootstrapHome) {
        const account = {authenticated:true,display_name:'Arda',is_vip:true,preferences:{configured:true,theme:'light'}};
        const items = [{job_id:'aa',title:'İlk görünümde hazır',platform:'YouTube',mode:'video',quality:720,downloaded:1780000000,available:true}];
        const html = (await fs.readFile(file, 'utf8'))
          .replace('class="home-page"', 'class="home-page" data-home-initial data-account-theme="light"')
          .replace('<!-- akis-home-data -->', '<script id="akisHomeData" type="application/json">' + JSON.stringify({account,items}) + '</script>');
        return route.fulfill({contentType:'text/html',body:html});
      }
      return route.fulfill({ path: path.resolve(file) });
    });

    await page.goto('http://akis.test/');
    await page.locator('#panel').waitFor({ state: 'visible' });
    assert(await page.locator('#homeRecent').isHidden(), 'guests should not see the history section');
    await page.locator('#homeConnectionAccess').waitFor({ state: 'visible' });
    await page.locator('#guestLoginNav').click();
    await page.waitForTimeout(500);
    assert(await page.locator('#login').isVisible(), 'background 401 must not close login');
    assert.equal(jobRequests, 1, 'guest 401 must not recursively restart queue requests');
    assert.equal(await page.evaluate(() => batchTimer), null, 'unauthorized queue must stop polling');

    // An initial session response must also preserve a login panel already opened.
    await page.evaluate(() => showAuth(false));
    assert(await page.locator('#login').isVisible());
    await page.locator('#email').fill('fixture@example.invalid');
    await page.locator('#password').fill('fixture-password');
    await page.locator('#loginButton').click();
    await page.waitForFunction(() => document.body.classList.contains('authenticated'));
    assert(await page.locator('#panel').isVisible(), 'successful login reaches the panel');
    await page.locator('#homeRecent').waitFor({ state: 'visible' });
    assert(await page.locator('#homeConnectionAccess').isHidden());

    const initialGeometry = () => page.evaluate(() => {
      const form = document.querySelector('#linkForm').getBoundingClientRect();
      return [form.x, form.y, form.width];
    });
    for (const [width, height] of [[1280, 900], [390, 844], [320, 720]]) {
      await page.setViewportSize({ width, height });
      let finishSession, finishHistory, finishAvatar;
      avatarVersion++;
      sessionGate = new Promise(resolve => { finishSession = resolve; });
      historyGate = new Promise(resolve => { finishHistory = resolve; });
      avatarGate = new Promise(resolve => { finishAvatar = resolve; });
      const historyRequest = page.waitForRequest('**/api/history?*', { timeout: 5000 });
      historyRequest.catch(() => {});
      const avatarRequest = page.waitForRequest('**/api/profile/avatar?*', { timeout: 5000 });
      avatarRequest.catch(() => {});
      await page.reload({ waitUntil: 'load' });
      try {
        assert(await page.locator('#panel').isVisible(), 'the shared form stays visible while checking the session');
        assert(await page.locator('#guestAuthActions').isHidden());
        assert(await page.locator('#homeConnectionAccess').isHidden(), 'a refresh must not flash the guest installation hint');
        assert(await page.locator('#login').isHidden());
        const initial = await initialGeometry();
        finishSession();
        await Promise.all([historyRequest, avatarRequest]);
        assert(await page.locator('.header-right').isHidden(), 'the account controls must not appear before the first data batch');
        assert.deepEqual(await initialGeometry(), initial, `account data shifted the form at ${width}px`);
        assert(await page.locator('#homeRecent').isHidden(), 'history first appears with its rows');
        assert(await page.locator('.home-connections').isHidden(), 'installation links wait for their final position');
        assert(await page.locator('footer').isHidden(), 'footer waits for its final position');
        finishHistory();
        await page.waitForFunction(() => document.querySelectorAll('#homeRecent article').length === 3);
        assert(await page.locator('.header-right').isHidden(), 'the account photo must not pop into an already visible empty slot');
        finishAvatar();
        await page.locator('#accountMenuToggle img').waitFor({ state: 'visible' });
        const buttonGap = await page.locator('#accountMenuToggle').evaluate(button => {
          const range = document.createRange();
          range.selectNodeContents(button.querySelector('.account-trigger-name'));
          return button.querySelector('.account-chevron').getBoundingClientRect().left - range.getBoundingClientRect().right;
        });
        assert(buttonGap <= 12, `excess space after the account name: ${buttonGap}px`);
        await page.locator('#homeRecent article').last().waitFor({ state: 'visible' });
        await page.locator('.home-connections').waitFor({ state: 'visible' });
        await page.locator('footer').waitFor({ state: 'visible' });
        assert.deepEqual(await initialGeometry(), initial, `recent files shifted the controls at ${width}px`);
        assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
      } finally {
        finishSession();
        finishHistory();
        finishAvatar();
        sessionGate = null;
        historyGate = null;
        avatarGate = null;
      }
    }

    // A delayed response from the previous session cannot revoke a newer login.
    await page.evaluate(() => { window.staleRequest = rawApi('stale').catch(() => {}); });
    while (!releaseStale) await page.waitForTimeout(10);
    await page.evaluate(() => showAuth(true));
    releaseStale();
    await page.evaluate(() => window.staleRequest);
    assert(await page.evaluate(() => document.body.classList.contains('authenticated')));

    // Expiring an active session switches to guest once, then permits recovery.
    authenticated = false;
    const before = jobRequests;
    await page.evaluate(() => rawApi('jobs').catch(() => {}));
    await page.waitForTimeout(400);
    assert.equal(await page.evaluate(() => document.body.classList.contains('authenticated')), false);
    assert(jobRequests - before <= 2, 'expiry must not produce a request loop');
    await page.locator('#guestLoginNav').click();
    await page.waitForTimeout(250);
    assert(await page.locator('#login').isVisible());
    bootstrapHome = true;
    authenticated = true;
    const originalRequests = [sessionRequests, historyRequests];
    await page.reload();
    await page.getByRole('heading', {name:'İlk görünümde hazır'}).waitFor();
    assert(await page.locator('#accountMenuToggle').isVisible());
    assert(await page.locator('#homeRecent').isVisible());
    assert(await page.locator('footer').isVisible());
    assert(await page.locator('.brand-plus').isVisible());
    assert.equal(await page.locator('html').getAttribute('data-theme'), 'light');
    assert.deepEqual([sessionRequests, historyRequests], originalRequests, 'first paint must use the data in the navigation response');
    const entryAnimations = () => page.locator('body > :is(header, main, footer)').evaluateAll(
      elements => elements.map(element => getComputedStyle(element).animationName),
    );
    assert.deepEqual(await entryAnimations(), Array(3).fill('home-fade-in'));
    await page.emulateMedia({ reducedMotion: 'reduce' });
    await page.reload();
    await page.getByRole('heading', {name:'İlk görünümde hazır'}).waitFor();
    assert.deepEqual(await entryAnimations(), Array(3).fill('none'));
    assert.deepEqual(errors, []);
    console.log('PASS: login recovery, stale responses and stable refresh layout at 1280px, 390px and 320px.');
  } finally {
    await browser.close();
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
