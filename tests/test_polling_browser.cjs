/* Account-scoped request sharing, adaptive cadence and immediate foreground refresh. */
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'C:/Users/ardak/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
const path=require('node:path'),assert=require('node:assert/strict');
(async()=>{
 const browser=await chromium.launch({channel:'chrome',headless:true});
 try{
  const page=await browser.newPage();const errors=[];page.on('pageerror',error=>errors.push(error.message));
  const id='a'.repeat(32),otherId='b'.repeat(32);let started=false,requests=0,individual=0,status='downloading',progress=25,failStatus=false;
  const job=()=>({id,url:'https://www.youtube.com/watch?v=jNQXAC9IVRw',status,title:'Polling fixture',platform:'YouTube',progress,duration:19,quality:720,mode:'video'});
  await page.route('**/*',async route=>{
   const u=new URL(route.request().url());
   if(u.pathname.startsWith('/indir/api/')){
    let data={};
    if(u.pathname.endsWith('/session'))data={authenticated:true};
    else if(u.pathname.endsWith('/inspect')){started=true;data={id};}
    else if(u.pathname.endsWith('/cancel')){status='cancelled';data={ok:true};}
    else if(u.pathname.endsWith('/jobs')){
     requests++;await new Promise(resolve=>setTimeout(resolve,40));
     if(failStatus)return route.fulfill({status:503,json:{error:'Temporary outage'}});
     data={items:started?[job(),{...job(),id:otherId,title:'Background fixture'}]:[]};
    }else if(u.pathname.endsWith('/jobs/'+id)){individual++;data=job();}
    return route.fulfill({json:data});
   }
   const file=u.pathname==='/indir/'?'static/index.html':u.pathname.replace('/indir/','');
   if(!file.startsWith('static/'))return route.abort();
   return route.fulfill({path:path.resolve(file)});
  });
  await page.goto('https://akis.example/indir/');
  await page.locator('#url').fill('https://www.youtube.com/watch?v=jNQXAC9IVRw');
  await page.locator('#percent').filter({hasText:'25%'}).waitFor();
  await page.waitForTimeout(2600);
  assert(requests<=6,`Too many visible requests: ${requests}`);assert.equal(individual,0);
  // Both loops run, but share the same account snapshot rather than fetching per card.
  await page.evaluate(()=>{Object.defineProperty(document,'hidden',{configurable:true,get:()=>true});document.dispatchEvent(new Event('visibilitychange'));});
  const beforeHidden=requests;
  await page.waitForTimeout(5500);
  assert(requests-beforeHidden<=3,`Background requests: ${requests-beforeHidden}`);
  progress=80;const beforeResume=requests;
  await page.evaluate(()=>{Object.defineProperty(document,'hidden',{configurable:true,get:()=>false});document.dispatchEvent(new Event('visibilitychange'));});
  await page.locator('#percent').filter({hasText:'80%'}).waitFor();
  assert.equal(requests-beforeResume,1,'Foreground refresh must be shared');
  failStatus=true;
  await page.locator('#pollNotice').waitFor({state:'visible'});
  assert.equal(await page.locator('#percent').innerText(),'80%');
  assert(await page.locator('#busy').isVisible());
  failStatus=false;
  progress=92;
  await page.locator('#percent').filter({hasText:'92%'}).waitFor();
  assert(await page.locator('#pollNotice').isHidden());
  await page.locator('#cancelButton').click();
  await page.locator('#chosenQuality').filter({hasText:'İşlem iptal edildi.'}).waitFor();
  assert.deepEqual(errors,[]);
  console.log(`PASS: shared status requests (${requests} list requests, ${individual} per-job); hidden cadence; immediate foreground refresh; cancellation invalidates snapshots.`);
 }finally{await browser.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
