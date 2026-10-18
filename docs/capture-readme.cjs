/* Capture the shipped interface using synthetic data; no server, account or media access. */
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
const fs=require('node:fs/promises'),path=require('node:path'),assert=require('node:assert/strict');
const root=path.resolve(__dirname,'..'),out=path.join(__dirname,'images');
(async()=>{
 await fs.mkdir(out,{recursive:true});
 const browser=await chromium.launch({channel:'chrome',headless:true});
 const context=await browser.newContext({viewport:{width:1440,height:900},deviceScaleFactor:1,serviceWorkers:'block',reducedMotion:'reduce'});
 const errors=[];let completed=false;
 const job={id:'a'.repeat(32),status:'ready',title:'Akış ile tanış · Örnek video',platform:'YouTube',duration:152,
  qualities:['best',1080,720,480,360],audio_available:true,best_source_bytes:58000000,
  estimates:{video:{1080:58000000,720:29000000,480:16000000,360:11000000}},media_type:'video',mode:'video',size:58000000};
 await context.route('**/*',async route=>{
  const url=new URL(route.request().url());
  if(url.hostname!=='akis.example')throw new Error('Unexpected network access: '+url.href);
  if(url.pathname.startsWith('/indir/api/')){
   let data={};
   if(url.pathname.endsWith('/session'))data={authenticated:true};
   else if(url.pathname.endsWith('/jobs'))data={items:[]};
   else if(url.pathname.endsWith('/inspect')){completed=false;data={id:job.id};}
   else if(url.pathname.endsWith('/download')){completed=true;data={ok:true};}
   else if(url.pathname.endsWith('/profile'))data={profile:{display_name:'Örnek Kullanıcı',email:'demo@example.com',created:1767225600}};
   else if(url.pathname.endsWith('/sessions'))data={items:[]};
   else if(url.pathname.endsWith('/shortcut-key'))data={enabled:false};
   else data={...job,status:completed?'complete':'ready',quality:completed?1080:null};
   return route.fulfill({json:data});
  }
  const relative=url.pathname==='/indir/'?'static/index.html':url.pathname==='/indir/ayarlar'?'static/settings.html':url.pathname.replace('/indir/','');
  const file=path.resolve(root,relative);
  if(!file.startsWith(root+path.sep)||!relative.startsWith('static/'))return route.abort();
  return route.fulfill({path:file});
 });
 const page=await context.newPage();page.on('pageerror',e=>errors.push(e.message));
 async function capture(name,fullPage=true){
  await page.evaluate(()=>{for(const a of document.getAnimations())if(Number.isFinite(a.effect.getTiming().iterations))a.finish();});
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'Horizontal overflow');
  await page.screenshot({path:path.join(out,name),fullPage});
 }
 await page.goto('https://akis.example/indir/');await page.locator('#panel').waitFor({state:'visible'});
 await page.locator('#url').fill('https://www.youtube.com/watch?v=akisDemo001');
 await page.locator('#qualitySettings').waitFor({state:'visible'});
 await capture('quality-dark.png');
 await page.evaluate(()=>document.documentElement.dataset.theme='light');await capture('quality-light.png');
 await page.evaluate(()=>document.documentElement.dataset.theme='dark');
 await page.getByRole('button',{name:/1080p/}).click();await page.locator('#completed').waitFor({state:'visible'});
 await capture('desktop-dark.png');
 await page.setViewportSize({width:390,height:844});await capture('mobile-dark.png');
 await page.setViewportSize({width:1440,height:1000});
 await page.goto('https://akis.example/indir/ayarlar');await page.locator('#profileHeading').filter({hasText:'Örnek Kullanıcı'}).waitFor();
 await capture('settings-dark.png');
 assert.deepEqual(errors,[]);
 const image=async name=>'data:image/png;base64,'+(await fs.readFile(path.join(out,name))).toString('base64');
 const logo='data:image/svg+xml;base64,'+(await fs.readFile(path.join(root,'static/akis.svg'))).toString('base64');
 const cover=await context.newPage();await cover.setViewportSize({width:1600,height:1060});
 await cover.setContent(`<!doctype html><html lang="tr"><meta charset="utf-8"><style>
 *{box-sizing:border-box}body{margin:0;background:#0b0c0f;color:#f5f5f6;font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',sans-serif}
 .wordmark{position:absolute;top:58px;left:76px;display:flex;align-items:center;gap:20px;font-size:46px;font-weight:650;letter-spacing:-1.5px}.wordmark img{width:60px;height:60px}
 h1{position:absolute;left:76px;top:146px;margin:0;font-size:62px;font-weight:600;letter-spacing:-2px;line-height:1.15}h1 span{color:#9699a3}
 .meta{position:absolute;right:76px;top:76px;color:#aeb0b8;font-size:16px;letter-spacing:.3px}
 .desktop{position:absolute;left:76px;top:278px;width:1120px;border-radius:18px;box-shadow:0 30px 70px #0008}
 .mobile{position:absolute;right:76px;top:354px;width:260px;border-radius:26px;box-shadow:0 24px 60px #000a;outline:6px solid #292b30}
 .footer{position:absolute;left:76px;bottom:38px;font-size:14px;letter-spacing:1.5px;color:#aeb0b8}
 </style><div class="wordmark"><img src="${logo}">Akış</div><div class="meta">Kendi sunucunda. Tek bir panelde.</div><h1>Linki bırak. <span>Videonu al.</span></h1><img class="desktop" src="${await image('desktop-dark.png')}"><img class="mobile" src="${await image('mobile-dark.png')}"><div class="footer">YOUTUBE · X · TIKTOK · INSTAGRAM</div></html>`);
 await cover.locator('.mobile').evaluate(img=>img.decode());await cover.locator('.desktop').evaluate(img=>img.decode());
 await cover.screenshot({path:path.join(out,'cover.png')});
 await browser.close();console.log('PASS: five interface captures and cover generated; synthetic data; no external requests or console errors.');
})().catch(error=>{console.error(error);process.exit(1);});
