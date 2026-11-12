const CACHE='akis-shell-v69';
const SHELL=['/indir/static/home.css?v=1','/indir/static/home.js?v=2','/indir/static/result.css?v=59','/indir/static/preparation.js?v=59','/indir/static/download-options.js?v=47','/indir/static/enhancements.js?v=34','/indir/static/theme.js?v=33','/indir/','/indir/static/style.css?v=58','/indir/static/history.js?v=49','/indir/static/settings.js?v=53','/indir/static/app.js?v=63','/indir/static/extras.js?v=60','/indir/static/akis.svg?v=33'];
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
