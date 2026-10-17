const {chromium}=require('C:/Users/ardak/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
const fs=require('fs');const path=require('path');const assert=require('assert');
(async()=>{
 const browser=await chromium.launch({channel:'chrome',headless:true});
 const page=await browser.newPage({viewport:{width:1280,height:1000}});const errors=[];page.on('pageerror',e=>errors.push(e.message));
 const job={id:'a'.repeat(32),status:'ready',url:'https://youtu.be/jNQXAC9IVRw',title:'Kırpma denemesi',platform:'YouTube',duration:19,qualities:['best',360,720],audio_available:true,estimates:{}};
 let download=null,reprepared=false;
 await page.route('**/*',async route=>{
  const url=new URL(route.request().url());let body={},type='application/json';
  if(url.pathname.includes('/api/')){
   const endpoint=url.pathname.split('/api/')[1];
   if(endpoint.endsWith('/video-preview/file')){
    const data=fs.readFileSync('artifacts/preview37-fixture.mp4');const range=route.request().headers()['range'];
    if(range){const match=/bytes=(\d+)-(\d*)/.exec(range),start=Number(match[1]),end=match[2]?Math.min(Number(match[2]),data.length-1):data.length-1;
     return route.fulfill({status:206,contentType:'video/mp4',headers:{'Accept-Ranges':'bytes','Content-Range':`bytes ${start}-${end}/${data.length}`},body:data.subarray(start,end+1)});}
    return route.fulfill({status:200,contentType:'video/mp4',headers:{'Accept-Ranges':'bytes'},body:data});
   }
   if(endpoint.endsWith('/video-preview'))return route.fulfill({status:200,contentType:'application/json',body:JSON.stringify({status:'ready',duration:19})});
   if(endpoint==='session')body={authenticated:true,email:'test@example.invalid'};
   else if(endpoint==='profile')body={profile:{display_name:'Deneme',email:'test@example.invalid',created:Date.now()/1000}};
   else if(endpoint==='sessions')body={items:[]};
   else if(endpoint==='jobs')body={items:reprepared?[{...job,id:'b'.repeat(32),status:'complete',size:5000,mode:'video',quality:720}]:[]};
   else if(endpoint==='inspect')body={id:job.id};
   else if(endpoint===`jobs/${job.id}/download`){download=route.request().postDataJSON();body={ok:true};}
   else if(endpoint===`jobs/${job.id}`)body=download?{...job,...download,status:'complete',size:5000}:job;
   else if(endpoint==='history')body={items:[{...job,job_id:job.id,available:false,downloaded:Date.now()/1000,size:5000,quality:'720',mode:'video',download_name:'Tatil özeti',clip_start:2,clip_end:6}],has_more:false};
   else if(endpoint===`history/${job.id}/prepare`){reprepared=true;body={id:'b'.repeat(32)};}
   return route.fulfill({status:200,contentType:type,body:JSON.stringify(body)});
  }
  const name=url.pathname==='/indir/'?'index.html':path.basename(url.pathname);
  const file=path.join(process.cwd(),'static',name);if(!fs.existsSync(file))return route.fulfill({status:404,body:''});
  type=name.endsWith('.js')?'application/javascript':name.endsWith('.css')?'text/css':name.endsWith('.svg')?'image/svg+xml':name.endsWith('.png')?'image/png':'text/html';
  return route.fulfill({status:200,contentType:type,body:fs.readFileSync(file)});
 });
 await page.goto('https://akis.test/indir/');
 await page.locator('#sessionsButton').click();
 await page.locator('label').filter({has:page.locator('input[name="favorite-video"][value="720"]')}).click();
 await page.locator('label').filter({has:page.locator('input[name="favorite-audio"][value="192"]')}).click();
 assert.equal(await page.evaluate(()=>JSON.parse(localStorage.getItem('akis-download-preferences')).video),'720');
 await page.locator('#sessionsBack').click();
 await page.locator('#url').fill(job.url);await page.locator('#inspectButton').click();
 await page.locator('#qualitySettings').waitFor({state:'visible'});
 assert.equal(await page.locator('.favorite-quality strong').textContent(),'720p');
 assert.equal(await page.locator('video,input[type=range],[data-option=clip_start],[data-option=clip_end]').count(),0);
 assert.equal(await page.getByText('Videoyu kırp',{exact:true}).count(),0);
 await page.locator('[data-option=download_name]').fill('Tatil özeti');
 await page.screenshot({path:'artifacts/remove-trim40-desktop.png',fullPage:true});
 await page.setViewportSize({width:390,height:900});
 assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
 await page.setViewportSize({width:320,height:900});
 assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
 await page.setViewportSize({width:390,height:900});
 await page.screenshot({path:'artifacts/remove-trim40-mobile.png',fullPage:true});
 await page.locator('#qualityOptions button').filter({hasText:'720p'}).click();
 await page.locator('#completed').waitFor({state:'visible'});
 assert.deepEqual(download,{quality:720,mode:'video',download_name:'Tatil özeti'});
 await page.setViewportSize({width:1280,height:1000});await page.locator('#historyButton').click();
 await page.getByRole('button',{name:'Yeniden hazırla',exact:true}).click();
 await page.waitForFunction(()=>!document.getElementById('batchQueue').hidden);assert(reprepared);
 assert.deepEqual(errors,[]);console.log('BROWSER PASS: no trimming controls or video player; filename, favorite quality, history and mobile layout preserved');
 await browser.close();
})().catch(e=>{console.error(e);process.exit(1)});
