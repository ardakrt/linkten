const CACHE = 'linkten-shell-v9233121';
const BASE = new URL('./', self.registration.scope).pathname;
const OFFLINE_HOME = BASE + '?shell=1';
const OFFLINE_PAGE = BASE + 'offline';
const SHELL = [
  'static/product-flow.css?v=7932308',
  'static/i18n.js?v=2626874',
  'static/common.js?v=7685470',
  'static/theme.js?v=7419219',
  'static/style.css?v=3029615',
  'static/result.css?v=1673025',
  'static/home.css?v=7799329',
  'static/mobile.css?v=9571504',
  'static/grain.svg?v=2780108',
  'static/platforms.js?v=4063551',
  'static/enhancements.js?v=8586580',
  'static/app.js?v=5671130',
  'static/download-options.js?v=4016076',
  'static/preparation.js?v=6597348',
  'static/extras.js?v=5089857',
  'static/music-search.js?v=3125527',
  'static/home.js?v=7083561',
  'static/profile.js?v=5775727',
  'static/public-profile.js?v=2035265',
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
      .then((cache) => cache.addAll(SHELL))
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
      caches.match(event.request).then((cached) => {
        if (cached && VALID_VERSION_RE.test(versionParam)) return cached;
        return fetch(event.request)
          .then((resp) => {
            if (resp && resp.ok && resp.type === 'basic') {
              const copy = resp.clone();
              caches.open(CACHE).then((cache) => cache.put(event.request, copy));
            }
            return resp;
          })
          .catch(() => cached || caches.match(event.request, { ignoreSearch: true }));
      }),
    );
    return;
  }

  if (SHELL_SET.has(url.href) || isVersionedStatic) {
    event.respondWith(
      caches.match(event.request).then((cached) => {
        if (cached) return cached;
        return fetch(event.request).then((resp) => {
          if (resp && resp.ok && resp.type === 'basic') {
            const copy = resp.clone();
            caches.open(CACHE).then((cache) => cache.put(event.request, copy));
          }
          return resp;
        });
      }),
    );
  }
});
