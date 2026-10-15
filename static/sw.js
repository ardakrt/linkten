const CACHE='akis-shell-v27';
const SHELL=['/indir/static/theme.js?v=27','/indir/','/indir/static/style.css?v=27','/indir/static/settings.js?v=27','/indir/static/app.js?v=27','/indir/static/extras.js?v=27','/indir/static/akis.svg?v=27'];
self.addEventListener('install',event=>{event.waitUntil(caches.open(CACHE).then(cache=>cache.addAll(SHELL)).then(()=>self.skipWaiting()));});
self.addEventListener('activate',event=>{event.waitUntil(caches.keys().then(keys=>Promise.all(keys.filter(key=>key.startsWith('akis-shell-')&&key!==CACHE).map(key=>caches.delete(key)))).then(()=>self.clients.claim()));});
self.addEventListener('fetch',event=>{
  const url=new URL(event.request.url);
  if(event.request.method!=='GET'||url.origin!==self.location.origin||url.pathname.startsWith('/indir/api/'))return;
  if(event.request.mode==='navigate'&&url.pathname.startsWith('/indir/')){
    event.respondWith(fetch(event.request).catch(()=>caches.match('/indir/')));return;
  }
  if(SHELL.some(path=>new URL(path,self.location.origin).href===url.href))event.respondWith(caches.match(event.request).then(cached=>cached||fetch(event.request)));
});
