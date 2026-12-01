const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const {chromium}=require('C:/Users/ardak/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/playwright');
(async()=>{
 const browser=await chromium.launch({channel:'chrome',headless:true});
 try{
 const page=await browser.newPage({viewport:{width:1280,height:960}}),errors=[],posts=[];
 const profile={
  display_name:'Arda',email:'arda@example.invalid',created:1750000000,
  username:'',bio:'',profile_public:false,public_stats:true,
  avatar_version:0,avatar_url:null,
  preferences:{theme:'dark',mode:'video',video:'',audio:'',configured:false}
 };
 const tinyPng=Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+X2dIAAAAASUVORK5CYII=','base64');
 page.on('pageerror',e=>errors.push(e.message));
 await page.route('**/*',async route=>{
  const u=new URL(route.request().url());
  if(u.pathname.includes('/api/')){
   const endpoint=u.pathname.split('/api/')[1];
   if(endpoint==='profile/avatar'){
    const method=route.request().method();
    if(method==='POST'){
     profile.avatar_version++;
     profile.avatar_url='api/profile/avatar?v='+profile.avatar_version;
     posts.push({endpoint,method});
     return route.fulfill({json:{ok:true,profile}});
    }
    if(method==='DELETE'){
     profile.avatar_version=0;profile.avatar_url=null;
     posts.push({endpoint,method});
     return route.fulfill({json:{ok:true,profile}});
    }
    return profile.avatar_version?route.fulfill({status:200,contentType:'image/png',body:tinyPng}):route.fulfill({status:404,json:{error:'Yok'}});
   }
   const body=route.request().method()==='POST'?route.request().postDataJSON():null;
   let data={};
   if(body)posts.push({endpoint,body});
   if(endpoint==='profile'){
    if(body?.action==='name'){
     profile.display_name=body.display_name;
     if(body.username!==undefined)profile.username=String(body.username).trim().replace(/^@/,'').toLowerCase();
     if(body.bio!==undefined)profile.bio=String(body.bio).trim();
    }
    if(body?.action==='visibility')profile.profile_public=Boolean(body.profile_public);
    if(body?.action==='email'){
     if(body.code!=='123456')return route.fulfill({status:400,json:{error:'Doğrulama kodu hatalı.'}});
     profile.email=body.email;
    }
    if(body?.action==='preferences'){
     for(const k of ['theme','mode','video','audio'])if(body[k]!==undefined)profile.preferences[k]=String(body[k]);
     profile.preferences.configured=true;
    }
    data={profile};
   }else if(endpoint==='auth/send-code'){assert.equal(body.purpose,'change-email');assert.equal(body.email,'new@example.invalid');data={ok:true};}
   else if(endpoint==='shortcut-key')data=body?(body.action==='mode'?{enabled:true,quality_mode:body.quality_mode}:{enabled:body.action==='create',quality_mode:'ask',token:body.action==='create'?'test-only-token':undefined}):{enabled:true,quality_mode:'ask'};
   else if(endpoint==='sessions')data={items:[{id:'test-session',current:true,device:'Chrome · Windows',created:1750000000}]};
   return route.fulfill({json:data});
  }
  const file=u.pathname==='/indir/ayarlar'?'static/settings.html':u.pathname.replace('/indir/','');
  if(!file.startsWith('static/'))return route.abort();
  try{return await route.fulfill({path:path.resolve(file)});}catch{return route.abort();}
 });
 await page.goto('http://127.0.0.1:8127/indir/ayarlar');await page.waitForFunction(()=>document.querySelector('#profileName').value==='Arda');
 if(process.argv.includes('--before')){
  await page.screenshot({path:'artifacts/settings-current-before.png',fullPage:true});console.log('Baseline captured');return;
 }
 assert.equal(await page.locator('.settings-pane:visible').count(),1);
 assert(await page.locator('#tercihler').isVisible());
 await page.locator('label').filter({has:page.locator('input[name="favorite-video"][value="720"]')}).click();
 assert.equal(await page.evaluate(()=>JSON.parse(localStorage.getItem('akis-download-preferences')).video),'720');
 await page.evaluate(()=>{for(const a of document.getAnimations())if(Number.isFinite(a.effect.getTiming().iterations))a.finish();});
 await page.screenshot({path:'artifacts/settings-improved-desktop.png',fullPage:true});
 await page.locator('[data-settings-link=hesap]').click();
 await page.locator('#hesap').waitFor({state:'visible'});assert(await page.locator('#profileForm button[type=submit]').isDisabled());
 assert(await page.locator('#emailDisclosureBody').isHidden(),'Email form starts collapsed for calm layout');
 await page.locator('#emailDisclosureToggle').click();
 await page.locator('#emailDisclosureBody').waitFor({state:'visible'});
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
 await page.locator('[data-settings-link=guvenlik]').click();
 assert(await page.locator('#passwordDisclosureBody').isHidden(),'Password form starts collapsed');
 await page.locator('#passwordDisclosureToggle').click();
 await page.locator('#settingsCurrentPassword').fill('existing-password');await page.locator('#settingsNewPassword').fill('new-password-123');await page.locator('#settingsConfirmPassword').fill('different-password');
 await page.locator('#passwordForm button[type=submit]').click();assert.match(await page.locator('#passwordNotice').innerText(),/eşleşmiyor/);
 const toggle=page.locator('button[aria-controls="settingsNewPassword"]');await toggle.click();assert.equal(await page.locator('#settingsNewPassword').getAttribute('type'),'text');await toggle.click();
 await page.locator('#settingsConfirmPassword').fill('new-password-123');await page.locator('#passwordForm button[type=submit]').click();
 await page.waitForFunction(()=>document.querySelector('#passwordNotice').textContent.includes('değiştirildi'));
 assert.equal(await page.locator('#settingsNewPassword').inputValue(),'');assert(await page.locator('#passwordForm button[type=submit]').isDisabled());
 assert(await page.locator('#deleteDisclosureBody').isHidden(),'Delete account form starts collapsed');
 await page.locator('#deleteDisclosureToggle').click();
 assert(await page.locator('button[aria-controls="deletePassword"]').isVisible(),'Delete password must have show/hide toggle');
 await page.locator('[data-settings-link=baglantilar]').click();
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
 await page.waitForFunction(()=>document.querySelector('#shortcutNotice').textContent.includes('kopyalandı'));
 assert.deepEqual(await page.evaluate(()=>window.__copied),['test-only-token']);
 await page.evaluate(()=>{
  window.__execCalls=[];
  Object.defineProperty(navigator,'clipboard',{configurable:true,value:{writeText:async()=>{throw new Error('denied');}}});
  document.execCommand=cmd=>{window.__execCalls.push({cmd,selected:document.getSelection()?.toString(),type:document.querySelector('#shortcutToken').type});return cmd==='copy';};
 });
 await page.locator('#shortcutCopy').click();
 await page.waitForFunction(()=>document.querySelector('#shortcutNotice').textContent.includes('kopyalandı'));
 assert.equal(await page.evaluate(()=>window.__execCalls.some(c=>c.cmd==='copy')),true);
 assert.equal(await page.locator('#shortcutToken').getAttribute('type'),'password','Successful fallback copy restores masked input');
 await page.evaluate(()=>{
  document.execCommand=()=>false;
 });
 await page.locator('#shortcutCopy').click();
 await page.waitForFunction(()=>document.querySelector('#shortcutNotice').textContent.includes('kopyalanamadı'));
 assert.equal(await page.locator('#shortcutToken').getAttribute('type'),'text','Failed clipboard copy must reveal the key for manual copy');
 assert.equal(await page.locator('#shortcutReveal').innerText(),'Gizle');
 assert.match(await page.locator('.shortcut-install a').getAttribute('href'),/LINKTEN-v16\.shortcut$/);
 await page.locator('#shortcutModeTrigger').click();
 await page.locator('#shortcutModeMenu .shortcut-mode-option[data-value="720"]').click();
 await page.waitForFunction(()=>document.querySelector('#shortcutModeTriggerText').textContent==='Sormadan 720p');
 assert(posts.some(p=>p.endpoint==='shortcut-key'&&p.body.action==='mode'&&p.body.quality_mode==='720'),'Shortcut mode dropdown must POST mode update');
 await page.locator('[data-settings-link=hesap]').click();assert.equal(await page.locator('#profileEmail').inputValue(),'new@example.invalid');
 await page.locator('#avatarInput').setInputFiles({name:'avatar.png',mimeType:'image/png',buffer:tinyPng});
 await page.waitForFunction(()=>document.querySelector('#profileAvatarSlot img.avatar-img')&&document.querySelector('#profileInitial img.avatar-img')&&document.querySelector('#accountMenuToggle img.avatar-img')&&!document.querySelector('#avatarRemoveBtn').hidden);
 await page.locator('#accountMenuToggle').click();
 await page.waitForFunction(()=>document.querySelector('#accountNav').classList.contains('is-open'));
 assert.equal(await page.evaluate(()=>getComputedStyle(document.getElementById('accountNav')).position),'absolute','Account dropdown must float without shifting header');
 assert.equal(await page.locator('#accountMenuToggle .account-trigger-name').textContent(),'Yeni ad');
 assert.equal(await page.locator('#profileNavButton').getAttribute('href'),'profil');
 assert.equal(await page.locator('#sessionsButton').getAttribute('aria-current'),'page');
 await page.locator('#accountMenuToggle').click();
 await page.locator('#avatarRemoveBtn').click();
 await page.waitForFunction(()=>!document.querySelector('#profileAvatarSlot img.avatar-img')&&!document.querySelector('#accountMenuToggle img.avatar-img')&&document.querySelector('#avatarRemoveBtn').hidden);
 await page.locator('#profileUsername').fill('arda_test');
 await page.locator('#profileBio').fill('Kısa test biyografisi.');
 assert(await page.locator('#profileForm button[type=submit]').isEnabled(),'Username/bio edit enables save button');
 await page.locator('#profileForm button[type=submit]').click();
 await page.waitForFunction(()=>document.querySelector('#profileNotice').textContent.includes('kaydedildi'));
 assert.equal(await page.locator('#visibilityStatusPill').textContent(),'Gizli');
 await page.locator('#profileVisibilityGroup label').filter({has:page.locator('input[value="public"]')}).click();
 await page.waitForFunction(()=>document.querySelector('#visibilityStatusPill').textContent==='Herkese açık');
 await page.waitForFunction(()=>!document.querySelector('#publicUrlPreviewRow').hidden);
 await page.setViewportSize({width:390,height:844});await page.screenshot({path:'artifacts/settings-improved-mobile-account.png',fullPage:true});
 for(const width of [320,390,740,1280,1440]){
  await page.setViewportSize({width,height:960});
  for(const id of ['tercihler','hesap','guvenlik','baglantilar','hakkinda']){
   await page.locator('[data-settings-link="'+id+'"]').click();
   assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'Overflow: '+width+' '+id);
  }
 }
 assert.equal(await page.locator('#aboutClient').textContent(),'Web uygulaması');
 assert.equal(await page.locator('#aboutVersionBadge').textContent(),'Web');
 await page.setViewportSize({width:390,height:844});await page.locator('[data-settings-link=tercihler]').click();
 await page.screenshot({path:'artifacts/settings-improved-mobile.png',fullPage:true});
 await page.emulateMedia({reducedMotion:'reduce'});
 await page.locator('label').filter({has:page.locator('input[name=appearance][value=light]')}).click();await page.waitForFunction(()=>document.documentElement.dataset.theme==='light');
 await page.waitForFunction(()=>document.querySelector('#themeNotice').textContent.includes('hesabına kaydedildi'));
 await page.screenshot({path:'artifacts/settings-improved-mobile-light.png',fullPage:true});
 // Clear browser localStorage before reload to prove preferences come back from the server DB!
 await page.evaluate(()=>localStorage.clear());
 await page.reload();await page.waitForFunction(()=>document.documentElement.dataset.theme==='light'&&document.querySelector('input[name="favorite-video"][value="720"]').checked);
 assert.equal(await page.locator('input[name="favorite-video"][value="720"]').isChecked(),true);
 assert.equal(await page.evaluate(()=>document.documentElement.dataset.theme),'light');
 assert(posts.some(p=>p.endpoint==='profile'&&p.body?.action==='preferences'&&p.body.video==='720'),'Download prefs must POST to DB');
 assert(posts.some(p=>p.endpoint==='profile'&&p.body?.action==='preferences'&&p.body.theme==='light'),'Theme pref must POST to DB');
 assert.equal(errors.length,0,errors.join('; '));
 console.log('PASS: four destinations, persisted preferences, independent drafts, dirty/save states, password validation/toggle/reset, key confirmation, shortcut link, 320–1280px no overflow, dark/light, no page errors.');
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
