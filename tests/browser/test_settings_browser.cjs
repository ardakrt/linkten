const fs=require('node:fs'),os=require('node:os'),path=require('node:path'),assert=require('node:assert/strict');
const {launchBrowser}=require('./_playwright.cjs');
const REPO_ROOT=path.resolve(__dirname,'../..');
const ARTIFACT_DIR=process.env.AKIS_SAVE_ARTIFACTS==='1'?path.join(REPO_ROOT,'artifacts'):os.tmpdir();
(async()=>{
 const browser=await launchBrowser();
 try{
 const page=await browser.newPage({viewport:{width:1280,height:960}}),errors=[],posts=[];
 const profile={display_name:'Arda',email:'arda@example.invalid',created:1750000000};
 page.on('pageerror',e=>errors.push(e.message));
 await page.route('**/*',async route=>{
  const u=new URL(route.request().url());
  if(u.pathname.includes('/api/')){
   const endpoint=u.pathname.split('/api/')[1],body=route.request().method()==='POST'?route.request().postDataJSON():null;
   let data={};
   if(body)posts.push({endpoint,body});
   if(endpoint==='profile'){
    if(body?.action==='name')profile.display_name=body.display_name;
    if(body?.action==='email'){
     if(body.code!=='123456')return route.fulfill({status:400,json:{error:'Doğrulama kodu hatalı.'}});
     profile.email=body.email;
    }
    data={profile};
   }else if(endpoint==='auth/send-code'){assert.equal(body.purpose,'change-email');assert.equal(body.email,'new@example.invalid');data={ok:true};}
   else if(endpoint==='shortcut-key')data=body?{enabled:body.action==='create',token:body.action==='create'?'test-only-token':undefined}:{enabled:true};
   else if(endpoint==='sessions')data={items:[{id:'test-session',current:true,device:'Chrome · Windows',created:1750000000}]};
   return route.fulfill({json:data});
  }
  const file=u.pathname==='/indir/ayarlar'?'static/settings.html':u.pathname.replace('/indir/','');
  if(!file.startsWith('static/'))return route.abort();
  try{return await route.fulfill({path:path.resolve(REPO_ROOT,file)});}catch{return route.abort();}
 });
 await page.goto('http://127.0.0.1:8127/indir/ayarlar');await page.waitForFunction(()=>document.querySelector('#profileName').value==='Arda');
 if(process.argv.includes('--before')){
  await page.screenshot({path:path.join(ARTIFACT_DIR,'settings-current-before.png'),fullPage:true});console.log('Baseline captured');return;
 }
 assert.equal(await page.locator('.settings-pane:visible').count(),1);
 assert(await page.locator('#tercihler').isVisible());
 await page.locator('label').filter({has:page.locator('input[name="favorite-video"][value="720"]')}).click();
 assert.equal(await page.evaluate(()=>JSON.parse(localStorage.getItem('akis-download-preferences')).video),'720');
 await page.evaluate(()=>{for(const a of document.getAnimations())if(Number.isFinite(a.effect.getTiming().iterations))a.finish();});
 await page.screenshot({path:path.join(ARTIFACT_DIR,'settings-improved-desktop.png'),fullPage:true});
 await page.getByRole('link',{name:'Hesap Ad ve e-posta',exact:true}).click();
 await page.locator('#hesap').waitFor({state:'visible'});assert(await page.locator('#profileForm button[type=submit]').isDisabled());
 await page.locator('#profileName').fill('Yeni ad');await page.locator('#profileEmail').fill('new@example.invalid');
 assert(await page.locator('#profileForm button[type=submit]').isEnabled());
 await page.locator('#profileForm button[type=submit]').click();await page.waitForFunction(()=>document.querySelector('#profileNotice').textContent.includes('kaydedildi'));
 assert.equal(await page.locator('#profileEmail').inputValue(),'new@example.invalid','Saving name must preserve the email draft');
 assert(await page.locator('#profileForm button[type=submit]').isDisabled());
 await page.locator('#emailSendCode').click();await page.waitForFunction(()=>document.querySelector('#emailNotice').textContent.includes('gönderildi'));
 await page.locator('#emailPassword').fill('existing-password');await page.locator('#emailCode').fill('000000');
 await page.locator('#emailForm button[type=submit]').click();await page.waitForFunction(()=>document.querySelector('#emailNotice').textContent.includes('hatalı'));
 assert.equal(profile.email,'arda@example.invalid');
 await page.locator('#emailCode').fill('123456');await page.locator('#emailForm button[type=submit]').click();
 await page.waitForFunction(()=>document.querySelector('#emailNotice').textContent.includes('güncellendi'));
 assert.equal(profile.email,'new@example.invalid');assert.equal(await page.locator('#emailCode').inputValue(),'');
 await page.getByRole('link',{name:'Güvenlik Şifre ve oturumlar',exact:true}).click();
 await page.locator('#settingsCurrentPassword').fill('existing-password');await page.locator('#settingsNewPassword').fill('new-password-123');await page.locator('#settingsConfirmPassword').fill('different-password');
 await page.locator('#passwordForm button[type=submit]').click();assert.match(await page.locator('#passwordNotice').innerText(),/eşleşmiyor/);
 const toggle=page.locator('button[aria-controls="settingsNewPassword"]');await toggle.click();assert.equal(await page.locator('#settingsNewPassword').getAttribute('type'),'text');await toggle.click();
 await page.locator('#settingsConfirmPassword').fill('new-password-123');await page.locator('#passwordForm button[type=submit]').click();
 await page.waitForFunction(()=>document.querySelector('#passwordNotice').textContent.includes('değiştirildi'));
 assert.equal(await page.locator('#settingsNewPassword').inputValue(),'');assert(await page.locator('#passwordForm button[type=submit]').isDisabled());
 await page.getByRole('link',{name:'Bağlantılar iPhone ve tarayıcı',exact:true}).click();
 const count=posts.filter(p=>p.endpoint==='shortcut-key').length;
 await page.locator('#shortcutCreate').click();assert(await page.locator('#shortcutConfirm').isVisible());
 assert.equal(posts.filter(p=>p.endpoint==='shortcut-key').length,count,'Regeneration waits for confirmation');
 await page.locator('#shortcutConfirmCancel').click();assert(await page.locator('#shortcutConfirm').isHidden());
 await page.locator('#shortcutCreate').click();await page.locator('#shortcutConfirmAction').click();await page.locator('#shortcutToken').waitFor({state:'visible'});
 assert.equal(posts.filter(p=>p.endpoint==='shortcut-key').length,count+1);
 assert.equal(await page.locator('#shortcutToken').inputValue(),'test-only-token');
 assert(await page.locator('#shortcutCopy').isEnabled(),'Copy button must be enabled once a key is generated');
 await page.locator('#shortcutReveal').click();
 assert.equal(await page.locator('#shortcutToken').getAttribute('type'),'text');
 await page.locator('#shortcutReveal').click();
 assert.equal(await page.locator('#shortcutToken').getAttribute('type'),'password');
 await page.evaluate(()=>{
  window.__copied=[];
  Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText:async t=>{window.__copied.push(t);}}});
 });
 await page.locator('#shortcutCopy').click();
 await page.waitForFunction(()=>document.querySelector('#shortcutNotice').textContent.includes('Anahtar kopyalandı'));
 assert.deepEqual(await page.evaluate(()=>window.__copied),['test-only-token']);
 await page.evaluate(()=>{
  window.__execCalls=[];
  Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText:async()=>{throw new Error('denied');}}});
  document.execCommand=cmd=>{window.__execCalls.push({cmd,selected:document.getSelection()?.toString(),type:document.querySelector('#shortcutToken').type});return cmd==='copy';};
 });
 await page.locator('#shortcutCopy').click();
 await page.waitForFunction(()=>document.querySelector('#shortcutNotice').textContent.includes('Anahtar kopyalandı'));
 assert.deepEqual(await page.evaluate(()=>window.__execCalls),[{cmd:'copy',selected:'test-only-token',type:'text'}]);
 assert.equal(await page.locator('#shortcutToken').getAttribute('type'),'password','Successful fallback copy restores masked input');
 await page.evaluate(()=>{
  document.execCommand=()=>false;
 });
 await page.locator('#shortcutCopy').click();
 await page.waitForFunction(()=>document.querySelector('#shortcutNotice').textContent.includes('Kopyalanamadı'));
 assert.equal(await page.locator('#shortcutToken').getAttribute('type'),'text','Failed clipboard copy must reveal the key for manual copy');
 assert.equal(await page.locator('#shortcutReveal').innerText(),'Gizle');
 assert.match(await page.locator('.shortcut-install a').getAttribute('href'),/AKIS-v13\.shortcut$/);
 await page.getByRole('link',{name:'Hesap Ad ve e-posta',exact:true}).click();assert.equal(await page.locator('#profileEmail').inputValue(),'new@example.invalid');
 await page.setViewportSize({width:390,height:844});await page.screenshot({path:path.join(ARTIFACT_DIR,'settings-improved-mobile-account.png'),fullPage:true});
 for(const width of [320,390,740,1280]){
  await page.setViewportSize({width,height:960});
  for(const id of ['tercihler','hesap','guvenlik','baglantilar']){
   await page.locator('[data-settings-link="'+id+'"]').click();
   assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'Overflow: '+width+' '+id);
  }
 }
 await page.setViewportSize({width:390,height:844});await page.locator('[data-settings-link=tercihler]').click();
 await page.screenshot({path:path.join(ARTIFACT_DIR,'settings-improved-mobile.png'),fullPage:true});
 await page.emulateMedia({reducedMotion:'reduce'});
 await page.locator('label').filter({has:page.locator('input[name=appearance][value=light]')}).click();await page.waitForFunction(()=>document.documentElement.dataset.theme==='light');
 await page.screenshot({path:path.join(ARTIFACT_DIR,'settings-improved-mobile-light.png'),fullPage:true});
 await page.reload();assert.equal(await page.locator('input[name="favorite-video"][value="720"]').isChecked(),true);
 assert.equal(await page.evaluate(()=>document.documentElement.dataset.theme),'light');
 assert.equal(errors.length,0,errors.join('; '));
 console.log('PASS: four destinations, persisted preferences, independent drafts, dirty/save states, password validation/toggle/reset, key confirmation, shortcut link, 320–1280px no overflow, dark/light, no page errors.');
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
