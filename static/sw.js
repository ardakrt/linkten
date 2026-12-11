const CACHE = 'linkten-shell-v7968910';
const BASE = new URL('./', self.registration.scope).pathname;
const OFFLINE_HOME = BASE + '?shell=1';
const OFFLINE_PAGE = BASE + 'offline';
const SHELL = [
  'static/product-flow.css?v=2003201',
  'static/i18n.js?v=4631434',
  'static/common.js?v=7685470',
  'static/theme.js?v=6229472',
  'static/style.css?v=1873762',
  'static/profile.css?v=6786581',
  'static/result.css?v=9656376',
  'static/home.css?v=7578328',
  'static/mobile.css?v=7643309',
  'static/grain.svg?v=2780108',
  'static/platforms.js?v=4063551',
  'static/enhancements.js?v=8586580',
  'static/app.js?v=8901817',
  'static/download-options.js?v=5870071',
  'static/preparation.js?v=2927451',
  'static/extras.js?v=5089857',
  'static/music-search.js?v=5313110',
  'static/home.js?v=7374617',
  'static/profile.js?v=7480416',
  'static/public-profile.js?v=7102657',
  'static/linkten.svg?v=1442673',
  'static/icon-192.png?v=2428916',
  'static/icon-512.png?v=1045619',
  'static/manifest.webmanifest?v=1080016',
].map((asset) => BASE + asset).concat(OFFLINE_HOME, OFFLINE_PAGE);
const SHELL_SET = new Set(SHELL.map((path) => new URL(path, self.location.origin).href));

self.addEventListener('install', (event) => {
  event.waitUntil(
    caches
      .open(CACHE)
      .then((cache) =>
        Promise.all(
          SHELL.map((path) => {
            const req = new Request(path, { credentials: 'omit', cache: 'reload' });
            return fetch(req).then((resp) => {
              if (!resp || resp.status !== 200 || resp.type !== 'basic' || resp.headers.get('Set-Cookie')) {
                throw new Error(`Precache failed for ${path}: ${resp ? resp.status : 'no-response'}`);
              }
              return cache.put(path, resp);
            });
          }),
        ),
      )
      .then(() => self.skipWaiting()),
  );
});

self.addEventListener('activate', (event) => {
  event.waitUntil(
    caches
      .keys()
      .then((keys) =>
        Promise.all(
          keys
            .filter((key) => (key.startsWith('akis-shell-') || key.startsWith('linkten-shell-')) && key !== CACHE)
            .map((key) => caches.delete(key)),
        ),
      )
      .then(() => self.clients.claim()),
  );
});

const SAFE_STATIC_EXT_RE = /\.(?:css|js|svg|png|webp|jpg|jpeg|ico|woff2|webmanifest|json)$/i;
const LOCALE_BUNDLE_RE = /\/static\/locales\/[a-z]{2,8}(?:\.client)?\.json$/;
const VALID_VERSION_RE = /^[A-Za-z0-9._-]{1,32}$/;
const MAX_CACHE_ENTRIES = 80;

function isSafeCacheableResponse(resp) {
  if (!resp || resp.status !== 200 || resp.type !== 'basic') return false;
  if (resp.headers.get('Set-Cookie')) return false;
  const cc = (resp.headers.get('Cache-Control') || '').toLowerCase();
  if (/\bno-store\b/.test(cc)) return false;
  return true;
}

async function putBoundedStatic(reqUrl, resp) {
  const cache = await caches.open(CACHE);
  const existing = await cache.keys();
  const target = new URL(reqUrl);
  // Evict stale ?v= revisions for the exact same static pathname.
  const stale = existing.filter((k) => {
    try {
      const ku = new URL(k.url);
      return ku.origin === target.origin && ku.pathname === target.pathname && ku.href !== target.href && !SHELL_SET.has(ku.href);
    } catch {
      return false;
    }
  });
  await Promise.all(stale.map((k) => cache.delete(k)));
  await cache.put(reqUrl, resp);
  const after = await cache.keys();
  const dynamicKeys = after.filter((k) => !SHELL_SET.has(k.url));
  const maxDynamic = Math.max(16, MAX_CACHE_ENTRIES - SHELL_SET.size);
  if (dynamicKeys.length > maxDynamic) {
    await Promise.all(dynamicKeys.slice(0, dynamicKeys.length - maxDynamic).map((k) => cache.delete(k)));
  }
}

self.addEventListener('fetch', (event) => {
  const url = new URL(event.request.url);
  if (
    event.request.method !== 'GET' ||
    url.origin !== self.location.origin ||
    url.pathname.startsWith(BASE + 'api/') ||
    url.pathname.startsWith('/indir/api/') ||
    url.pathname.startsWith('/api/')
  ) {
    return;
  }
  if (event.request.mode === 'navigate' && url.pathname.startsWith(BASE)) {
    event.respondWith(
      fetch(event.request).catch(() => caches.match(OFFLINE_PAGE).then((res) => res || caches.match(OFFLINE_HOME))),
    );
    return;
  }
  const inStaticDir = url.pathname.startsWith(BASE + 'static/') || url.pathname.startsWith('/static/');
  const versionParam = url.searchParams.get('v') || '';
  const isLocaleBundle = inStaticDir && LOCALE_BUNDLE_RE.test(url.pathname);
  const isVersionedStatic = inStaticDir
    && SAFE_STATIC_EXT_RE.test(url.pathname)
    && !url.pathname.endsWith('/sw.js')
    && VALID_VERSION_RE.test(versionParam);

  if (isLocaleBundle) {
    event.respondWith(
      caches.match(url.href).then((cached) => {
        if (cached && VALID_VERSION_RE.test(versionParam)) return cached;
        return fetch(new Request(url.href, { credentials: 'omit' }))
          .then((resp) => {
            if (isSafeCacheableResponse(resp)) {
              const copy = resp.clone();
              putBoundedStatic(url.href, copy).catch(() => {});
            }
            return resp;
          })
          .catch(() => cached || caches.match(url.href, { ignoreSearch: true }));
      }),
    );
    return;
  }

  if (SHELL_SET.has(url.href) || isVersionedStatic) {
    event.respondWith(
      caches.match(url.href).then((cached) => {
        if (cached) return cached;
        return fetch(new Request(url.href, { credentials: 'omit' })).then((resp) => {
          if (isSafeCacheableResponse(resp)) {
            const copy = resp.clone();
            putBoundedStatic(url.href, copy).catch(() => {});
          }
          return resp;
        });
      }),
    );
  }
});
