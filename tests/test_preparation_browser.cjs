/* Browser interaction checks with fixture APIs; live media tested separately. */
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'C:/Users/ardak/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
const path=require('node:path'),assert=require('node:assert/strict');
(async()=>{
 const server=require('node:http').createServer((req,res)=>{res.writeHead(200,{'Content-Type':'video/mp4','Content-Disposition':'attachment; filename=fixture.mp4'});res.end('fixture-download');});await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
 const browser=await chromium.launch({channel:'chrome',headless:true});
 const page=await browser.newPage({viewport:{width:1280,height:1000}});const errors=[];page.on('pageerror',e=>errors.push(e.message));
 let downloadCount=0;page.on('download',()=>downloadCount++);
 const id='a'.repeat(32);let posts=[],backgroundJobs=[],photo=false,spotify=false,completed=false,previewRequests=0,failCancel=false;
 const spotifySource={title:'Eşleşen kayıt',url:'https://www.youtube.com/watch?v=lYBUbBu4W08'};
 const job=()=>({id,status:completed?'complete':'ready',title:photo?'Fotoğraf gönderisi':'İndirme öncesi seçenekler',platform:spotify?'Spotify':'YouTube',duration:134,qualities:spotify?[]:['best',1080,720,480],
   ...(spotify?{spotify_kind:'track',spotify_source:spotifySource,audio_only:true}:{}),
   audio_available:true,best_source_bytes:3*1024**3,estimates:{video:{1080:40000000,720:1024**3},audio:{320:5300000,192:3200000,128:2100000}},
   media_type:photo?'image':'video',image_count:photo?2:0,items:photo?[{index:0,width:827,height:305,size:36630},{index:1,width:827,height:305,size:41000}]:[],size:24000000,quality:720,mode:'video'});
 await page.route('**/*',async route=>{
  const u=new URL(route.request().url());
  if(u.pathname.startsWith('/indir/api/')){
   let data={};
   if(u.pathname.includes('/items/')&&u.searchParams.get('inline')==='1')return route.fulfill({path:path.resolve('static/icon-512.png'),contentType:'image/png'});
   if(u.pathname.endsWith('/file'))return route.continue();
   if(u.pathname.endsWith('/session'))data={authenticated:true};
   else if(u.pathname.endsWith('/jobs'))data={items:backgroundJobs};
   else if(u.pathname.endsWith('/inspect')){const body=route.request().postDataJSON();assert.equal(body.include_photos,true);photo=body.url.includes('instagram');spotify=body.url.includes('spotify');completed=photo;data={id};}
   else if(u.pathname.endsWith('/download')){posts.push(route.request().postDataJSON());completed=true;data={ok:true};}
   else if(u.pathname.endsWith('/cancel')){
    if(failCancel)return route.fulfill({status:503,json:{error:'İptal isteği başarısız. Yeniden dene.'}});
    backgroundJobs=backgroundJobs.map(j=>({...j,status:'cancelling'}));data={ok:true};
   }
   else if(u.pathname.endsWith('/watch')){previewRequests++;return route.fulfill({status:404,json:{error:'Fixture media intentionally absent'}});}
   else if(u.pathname.includes('/items/'))return route.fulfill({status:404,body:''});
   else data=job();
   return route.fulfill({json:data});
  }
  const file=u.pathname==='/indir/'?'static/index.html':u.pathname.replace('/indir/','');
  if(!file.startsWith('static/'))return route.abort();
  try{return route.fulfill({path:path.resolve(file)});}catch{return route.abort();}
 });
 await page.goto('http://127.0.0.1:'+server.address().port+'/indir/');await page.locator('#url').fill('https://youtu.be/jNQXAC9IVRw');
 await page.locator('#qualitySettings').waitFor({state:'visible'});
 assert.equal(await page.locator('#prepareFile').count(),0);
 assert.equal(posts.length,0);assert.equal(downloadCount,0);
 await page.getByRole('button',{name:/Kaynak/}).click();
 assert.equal(posts.length,0);assert.match(await page.locator('#message').innerText(),/2 GB/);
 await page.getByRole('button',{name:/720p/}).click();
 await page.locator('#completed').waitFor({state:'visible'});
 assert.equal(downloadCount,0);assert(await page.locator('#file').isVisible());
 assert.equal(posts.length,1);assert.equal(posts[0].quality,720);assert.equal(posts[0].mode,'video');
 assert.equal(downloadCount,0);assert.equal(previewRequests,0);
 await page.evaluate(async()=>{await poll(generation);await poll(generation);});assert.equal(downloadCount,0);
 const manualDownload=page.waitForEvent('download');await page.locator('#file').click();const saved=await manualDownload;assert.equal(await saved.failure(),null);assert.equal(downloadCount,1);
 await page.setViewportSize({width:390,height:844});assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
 await page.locator('#previewFile').click();await page.locator('#previewContent video').waitFor();
 assert.match(await page.locator('video').getAttribute('src'),/\/watch$/);
 assert.equal(await page.locator('video').getAttribute('autoplay'),null);
 await page.waitForFunction(()=>document.getElementById('previewNotice').textContent.includes('oynatılamadı'));
 await page.locator('#previewFile').click();assert.equal(await page.locator('#previewContent video').count(),0);
 await page.locator('#url').fill('https://www.instagram.com/p/DedvoaAiS7y/');await page.locator('.photo-gallery').waitFor({state:'visible'});
 assert(await page.locator('#file').isHidden());assert(await page.locator('#previewFile').isHidden());
 assert.equal(await page.locator('.photo-gallery img').count(),2);
 await page.waitForFunction(()=>[...document.querySelectorAll('.photo-gallery img')].every(i=>i.complete&&i.naturalWidth>0));
 assert.match(await page.getByRole('link',{name:'2. görseli indir',exact:true}).last().getAttribute('href'),/\/items\/1\/file$/);
 assert.equal(downloadCount,1);
 await page.setViewportSize({width:1280,height:1000});await page.screenshot({path:'artifacts/photo-gallery-desktop.png',fullPage:true});
 await page.getByRole('button',{name:'1. görseli büyüt',exact:true}).click();await page.locator('dialog[open]').waitFor();
 assert.equal(await page.locator('#photoViewerTitle').innerText(),'1. görsel / 2');
 await page.keyboard.press('ArrowRight');assert.equal(await page.locator('#photoViewerTitle').innerText(),'2. görsel / 2');
 assert.match(await page.locator('#photoViewerSave').getAttribute('href'),/\/items\/1\/file$/);
 await page.screenshot({path:'artifacts/photo-gallery-viewer.png',fullPage:true});
 await page.keyboard.press('Escape');assert.equal(await page.locator('dialog[open]').count(),0);assert(await page.getByRole('button',{name:'1. görseli büyüt',exact:true}).evaluate(el=>el===document.activeElement));
 await page.setViewportSize({width:390,height:844});assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
 await page.screenshot({path:'artifacts/photo-gallery-mobile.png',fullPage:true});
 await page.evaluate(()=>{document.documentElement.dataset.theme='light';});await page.screenshot({path:'artifacts/photo-gallery-mobile-light.png',fullPage:true});
 await page.evaluate(()=>{document.documentElement.dataset.theme='dark';});
 await page.locator('#url').fill('');assert(await page.locator('#filePreview').isHidden());assert.equal(await page.locator('#previewContent').innerHTML(),'');assert.equal(await page.locator('#result.is-photo').count(),0);
 await page.locator('#url').fill('https://youtu.be/jNQXAC9IVRw');await page.locator('#qualitySettings').waitFor({state:'visible'});
 await page.locator('input[name=outputType][value=audio]').check();
 await page.getByRole('button',{name:/192 kbps/}).click();await page.locator('#completed').waitFor({state:'visible'});assert.equal(downloadCount,1);
 const audioDownload=page.waitForEvent('download');await page.locator('#file').click();await audioDownload;
 assert.equal(posts.length,2);assert.equal(posts[1].mode,'audio');assert.equal(posts[1].quality,192);
 const backgroundId='b'.repeat(32);backgroundJobs=[{...job(),id:backgroundId,status:'complete',media_type:'video'}];
 await page.evaluate(()=>{invalidateStatus();return syncQueue(batchVersion);});assert.equal(downloadCount,2);
 backgroundJobs=[{...job(),id:backgroundId,title:'İptal edilecek iş',status:'ready',media_type:'video'}];
 await page.evaluate(()=>{invalidateStatus();return syncQueue(batchVersion);});await page.locator('#downloadList').evaluate(el=>el.open=true);
 assert.equal(await page.evaluate(()=>batchTimer),null,'Ready jobs are not continuously polled');
 failCancel=true;await page.getByRole('button',{name:'İptal edilecek iş · İptal et',exact:true}).click();
 await page.locator('.queue-row-error').filter({hasText:'İptal isteği başarısız'}).waitFor();assert.equal(await page.locator('#listCount').innerText(),'1');
 failCancel=false;await page.getByRole('button',{name:'İptal edilecek iş · İptal et',exact:true}).click();
 await page.locator('#batchQueue').waitFor({state:'hidden'});assert.equal(await page.locator('#listCount').innerText(),'0');
 assert.equal(await page.locator('#batchItems .batch-entry').count(),0);assert.equal(await page.locator('#previousItems .batch-entry').count(),0);
 backgroundJobs[0].status='cancelled';await page.evaluate(()=>{invalidateStatus();return syncQueue(batchVersion);});assert(await page.locator('#batchQueue').isHidden());
 await page.locator('#url').fill('https://open.spotify.com/track/4cOdK2wGLETKBW3PvgPWqT');
 const sourceLink=page.getByRole('link',{name:spotifySource.title,exact:true});
 await sourceLink.waitFor();
 assert.equal(await sourceLink.getAttribute('href'),spotifySource.url);
 assert.equal(posts.length,2,'Source is visible before preparing the Spotify file');
 assert.deepEqual(errors,[]);await browser.close();server.close();console.log('PASS: one-click quality preparation, no automatic downloads, explicit MP4/MP3 download buttons, native preview fallback, photos, reset and mobile overflow.');
})().catch(e=>{console.error(e);process.exit(1);});
