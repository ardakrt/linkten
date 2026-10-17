const {chromium}=require('C:/Users/ardak/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
const fs=require('fs'),path=require('path'),assert=require('assert');
(async()=>{
 const browser=await chromium.launch({channel:'chrome',headless:true});
 for(const loginRequired of [false,true]){
  const context=await browser.newContext({viewport:{width:390,height:844}});
  const page=await context.newPage(),errors=[],inspections=[];
  page.on('pageerror',e=>errors.push(e.message));
  let loggedIn=!loginRequired,statusPolls=0;
  await page.route('**/*',async route=>{
   const url=new URL(route.request().url());
   if(url.pathname.includes('/api/')){
    const endpoint=url.pathname.split('/api/')[1];let data={};
    if(endpoint==='session')data={authenticated:loggedIn};
    else if(endpoint==='login'){loggedIn=true;data={authenticated:true};}
    else if(endpoint==='jobs')data={items:[]};
    else if(endpoint==='inspect'){inspections.push(route.request().postDataJSON());data={id:'a'.repeat(32)};}
    else if(endpoint.endsWith('/file'))return route.fulfill({status:200,headers:{'Content-Type':'video/mp4','Content-Disposition':'attachment; filename="test.mp4"'},body:'test'});
    else if(endpoint.startsWith('jobs/'))data={id:'a'.repeat(32),status:statusPolls++===0?'ready':'complete',auto_prepare:true,title:'Test',platform:'YouTube',quality:'best',mode:'video',size:1024};
    return route.fulfill({status:200,contentType:'application/json',body:JSON.stringify(data)});
   }
   const name=url.pathname==='/indir/'?'index.html':path.basename(url.pathname),file=path.join('static',name);
   if(!fs.existsSync(file))return route.fulfill({status:404,body:''});
   const type=name.endsWith('.js')?'application/javascript':name.endsWith('.css')?'text/css':name.endsWith('.svg')?'image/svg+xml':'text/html';
   return route.fulfill({status:200,contentType:type,body:fs.readFileSync(file)});
  });
  const download=page.waitForEvent('download');
  await page.goto('https://akis.test/indir/#url='+encodeURIComponent('https://youtu.be/jNQXAC9IVRw'));
  if(loginRequired){
   await page.locator('#login').waitFor({state:'visible'});assert.equal(inspections.length,0);
   await page.locator('#email').fill('test@example.invalid');await page.locator('#password').fill('test-password');await page.locator('#loginButton').click();
  }
  const file=await download;assert.equal(file.suggestedFilename(),'test.mp4');
  assert.deepEqual(inspections,[{url:'https://youtu.be/jNQXAC9IVRw',quality:'best',mode:'video'}]);
  assert.equal(new URL(page.url()).hash,'');assert(await page.locator('#qualitySettings').isHidden());
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));assert.deepEqual(errors,[]);
  await context.close();
 }
 await browser.close();console.log('PASS: shared link automatically requests best MP4, starts download, survives login, clears hash and skips quality selection; mocked API in Chrome.');
})().catch(e=>{console.error(e);process.exit(1)});
