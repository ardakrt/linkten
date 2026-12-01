const CACHE = 'linkten-shell-v173';
const BASE = new URL('./', self.registration.scope).pathname;
const OFFLINE_HOME = BASE + '?shell=1';
const OFFLINE_PAGE = BASE + 'offline';
const SHELL = [
  'static/common.js?v=12',
  'static/theme.js?v=37',
  'static/style.css?v=110',
  'static/result.css?v=80',
  'static/home.css?v=36',
  'static/grain.svg?v=1',
  'static/platforms.js?v=1',
  'static/enhancements.js?v=47',
  'static/app.js?v=102',
  'static/download-options.js?v=51',
  'static/preparation.js?v=65',
  'static/extras.js?v=75',
  'static/home.js?v=19',
  'static/profile.js?v=7',
  'static/public-profile.js?v=2',
  'static/linkten.svg?v=1',
  'static/icon-192.png?v=34',
  'static/icon-512.png?v=34',
  'static/manifest.webmanifest?v=36',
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
  const isVersionedStatic = (url.pathname.startsWith(BASE + 'static/') || url.pathname.startsWith('/static/')) && url.searchParams.has('v');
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
