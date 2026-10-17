const $ = id => document.getElementById(id);
function closeAccountMenu(restoreFocus=false){
  $('accountMenuToggle').setAttribute('aria-expanded','false');
  $('accountNav').classList.remove('is-open');
  if(restoreFocus)$('accountMenuToggle').focus();
}
$('accountMenuToggle').addEventListener('click',()=>{
  const open=$('accountMenuToggle').getAttribute('aria-expanded')!=='true';
  $('accountMenuToggle').setAttribute('aria-expanded',String(open));
  $('accountNav').classList.toggle('is-open',open);
});
$('accountNav').addEventListener('click',event=>{if(event.target.closest('button'))closeAccountMenu();});
document.addEventListener('click',event=>{if(!event.target.closest('.account-controls'))closeAccountMenu();});
document.addEventListener('keydown',event=>{if(event.key==='Escape'&&$('accountMenuToggle').getAttribute('aria-expanded')==='true'){closeAccountMenu(true);event.preventDefault();}});
window.matchMedia('(max-width:740px)').addEventListener('change',()=>closeAccountMenu());
let jobId = null, timer = null, inputTimer = null, active = false, generation = 0;
let jobQuality = null, registering = false, readyForSelection = false;
let historyVersion=0, historyOffset=0, historyLoading=false;
let inspectedJob=null,outputMode='video',authVersion=0,addingLinks=false;
let currentJob=null,currentUrl='';
async function api(path, body) {
  const response = await fetch('api/' + path, {method:body === undefined ? 'GET' : 'POST',headers:body === undefined ? {} : {'Content-Type':'application/json'},body:body === undefined ? undefined : JSON.stringify(body)});
  const result = await response.json();
  if (!response.ok) { if(response.status === 401 && path !== 'login') showAuth(false); const error=new Error(result.error || 'İşlem tamamlanamadı. Tekrar dene.');error.status=response.status;throw error; }
  return result;
}
function message(text='') { $('message').textContent=text; $('message').hidden=!text; }
function announce(text) { $('announce').textContent=text; }
function setProgress(value=null) {
  const known=typeof value==='number'&&Number.isFinite(value);
  $('progressTrack').classList.toggle('indeterminate',!known);
  if(!known){
    $('progress').removeAttribute('value'); $('percent').textContent='';
    $('progressFill').style.transform='scaleX(0)';
    return;
  }
  const bounded=Math.max(0,Math.min(100,value));
  $('progress').value=bounded;
  $('percent').textContent=Math.round(bounded)+'%';
  $('progressFill').style.transform='scaleX('+(bounded/100)+')';
}
function setActive(value) {
  active=value; $('cancelButton').hidden=!value; $('cancelButton').disabled=!jobId; $('result').setAttribute('aria-busy',String(value)); $('inspectButton').disabled=addingLinks; $('url').disabled=false; $('qualitySettings').disabled=value;
  $('inspectButton').firstChild.textContent=value?'Sıraya ekle ':'Kaliteleri bul ';
}
function reset() { stopAllAudioPreviews();generation++; clearTimeout(timer); clearTimeout(inputTimer); jobId=null; currentJob=null;currentUrl='';jobQuality=null; readyForSelection=false; setActive(false); $('qualitySettings').hidden=true; $('result').hidden=true;$('retryButton').hidden=true;announce(''); }
function showAuth(authenticated) {
  closeAccountMenu();$('accountMenuToggle').hidden=!authenticated;
  if(typeof clearProfile==='function')clearProfile();
  resetSessionConfirmation();
  authVersion++;
  document.body.classList.toggle('authenticated', authenticated);
  $('login').hidden=authenticated; $('panel').hidden=!authenticated; $('logout').hidden=!authenticated;
  $('historyButton').hidden=!authenticated; $('history').hidden=true; $('historyButton').setAttribute('aria-expanded','false');
  $('sessionsButton').hidden=!authenticated; $('sessionsPanel').hidden=true; $('sessionsButton').setAttribute('aria-expanded','false');
  historyVersion++; historyLoading=false; $('historyList').replaceChildren();
  if(!authenticated&&typeof resetBatch==='function')resetBatch();
  if(!authenticated){reset(); $('email').focus();}
  else if(typeof restoreQueue==='function')restoreQueue();
}
function sizeLabel(value){return value?'≈ '+new Intl.NumberFormat('tr-TR',{maximumFractionDigits:1}).format(value/(value<1048576?1024:1048576))+(value<1048576?' KB':' MB'):'Boyut bilinmiyor';}
function qualityLabel(item){return item.mode==='audio'?'MP3 · '+item.quality+' kbps':item.quality==='best'?'Kaynak kalitesi':item.quality+'p';}
function renderQualities(values) {
  const heights=[...new Set(values.filter(value=>typeof value==='number'))].sort((a,b)=>b-a);
  const options=outputMode==='audio'?[320,192,128]:heights.length?heights:['best'];
  $('qualityOptions').replaceChildren(...options.map(height=>{
    const button=document.createElement('button');button.type='button';button.className='quality-option';
    const name=document.createElement('strong');name.textContent=outputMode==='audio'?height+' kbps':height==='best'?'Kaynak kalitesi':height+'p';
    button.append(name);
    const bytes=inspectedJob?.estimates?.[outputMode]?.[String(height)];
    if(bytes){const estimate=document.createElement('span');estimate.className='quality-size';estimate.textContent=sizeLabel(bytes);button.append(estimate);}
    else{const estimate=document.createElement('span');estimate.className='quality-size';estimate.textContent='Boyut bilinmiyor';button.append(estimate);}
    button.addEventListener('click',()=>prepare(height));return button;
  }));
  renderAudioPreview($('qualitySettings'),jobId,inspectedJob,outputMode);
}
$('formatControls').addEventListener('change',event=>{if(event.target.name==='outputType'){outputMode=event.target.value;renderQualities(inspectedJob.qualities||[]);}});
async function prepare(quality) {
  if(active||!readyForSelection||!jobId)return;
  const token=generation, selectedId=jobId;
  readyForSelection=false; jobQuality=quality; message(); setActive(true);
  $('chosenQuality').textContent=qualityLabel({quality,mode:outputMode});
  $('busy').hidden=false; $('statusText').textContent='Video hazırlanıyor…';
  setProgress();
  try {
    await api('jobs/'+selectedId+'/download',{quality,mode:outputMode});
    if(token!==generation)return;
    $('qualitySettings').hidden=true;stopAllAudioPreviews();
    announce('Seçtiğin kalitede video hazırlanıyor.');
    poll(token);
  }catch(e){
    if(token!==generation)return;
    readyForSelection=true; setActive(false); $('busy').hidden=true; message(e.message);
  }
}
function authMode(create) {
  registering=create; $('login').classList.toggle('registering',create); message(); $('authNotice').hidden=true;
  $('authTitle').textContent=create?'Üyeliğini oluştur.':'Tekrar hoş geldin.';
  $('authIntro').textContent=create?'Kayıt ol; yönetici onayından sonra videolarını hazırlamaya başla.':'Videolarını hazırlamak için e-posta adresin ve şifrenle giriş yap.';
  $('confirmGroup').hidden=!create; $('confirmPassword').required=create;
  $('rememberGroup').hidden=create; $('approvalHint').hidden=!create;
  $('password').autocomplete=create?'new-password':'current-password';
  $('password').minLength=create?10:1;
  $('loginButton').firstChild.textContent=create?'Üyelik oluştur ':'Giriş yap ';
  $('authSwitchHint').textContent=create?'Zaten üye misin?':'Hesabın yok mu?';
  $('authSwitch').textContent=create?'Giriş yap':'Üyelik oluştur';
}
$('authSwitch').addEventListener('click',()=>{authMode(!registering);$('email').focus();});
$('loginForm').addEventListener('submit', async event => {
  event.preventDefault();message();$('authNotice').hidden=true;
  if(registering&&$('password').value!==$('confirmPassword').value){message('Şifreler eşleşmiyor. Tekrar kontrol et.');$('confirmPassword').focus();return;}
  $('loginButton').disabled=true;$('authSwitch').disabled=true;
  try {
    const result=await api(registering?'register':'login',{email:$('email').value.trim(),password:$('password').value,remember:$('remember').checked});
    $('password').value='';$('confirmPassword').value='';
    if(registering){authMode(false);$('authNotice').textContent=result.message;$('authNotice').hidden=false;}
    else{showAuth(true);$('url').focus();}
  }catch(e){message(e.message);}finally{$('loginButton').disabled=false;$('authSwitch').disabled=false;}
});
$('logout').addEventListener('click', async()=>{try{await api('logout',{});showAuth(false);}catch(e){message(e.message);}});
function supportedLink(value) {
  try {
    const u=new URL(value), host=u.hostname.toLowerCase(), path=u.pathname.replace(/\/$/,'');
    if(u.protocol!=='https:')return false;
    if(host==='youtu.be')return /^\/[\w-]{11}$/.test(path);
    if(['youtube.com','www.youtube.com','m.youtube.com','music.youtube.com'].includes(host))return (path==='/watch'&&/^[\w-]{11}$/.test(u.searchParams.get('v')||''))||/^\/(shorts|embed)\/[\w-]{11}$/.test(path);
    if(['x.com','www.x.com','twitter.com','www.twitter.com','mobile.twitter.com'].includes(host))return /^\/(?:[^/]+\/status|i\/(?:web\/)?status)\/\d+(?:\/video\/\d+)?$/.test(path);
    if(['instagram.com','www.instagram.com'].includes(host))return /^\/(p|reel|reels|tv)\/[\w-]+$/.test(path);
    if(['tiktok.com','www.tiktok.com','m.tiktok.com'].includes(host))return /^\/@[\w.-]+\/video\/\d+$|^\/t\/[\w-]+$/.test(path);
    return ['vm.tiktok.com','vt.tiktok.com'].includes(host)&&/^\/[\w-]+$/.test(path);
  }catch{return false;}
}
$('url').addEventListener('input',()=>{
  clearTimeout(inputTimer);
  const value=$('url').value.trim();
  if(supportedLink(value))inputTimer=setTimeout(start,400);
});
$('linkForm').addEventListener('submit',event=>{event.preventDefault();clearTimeout(inputTimer);start();});
$('pasteButton').addEventListener('click',async()=>{
  const button=$('pasteButton');button.disabled=true;
  try{
    if(!navigator.clipboard?.readText)throw new Error('clipboard-unavailable');
    const text=(await navigator.clipboard.readText()).trim();
    if($('panel').hidden)return;
    if(!text){message('Panoda bir bağlantı yok. Önce video bağlantısını kopyala.');$('url').focus();return;}
    $('url').value=text;$('url').focus();
    $('url').dispatchEvent(new Event('input',{bubbles:true}));
  }catch{
    if(!$('panel').hidden){message('Panoya erişilemedi. Bağlantı alanına basılı tutarak veya Ctrl+V ile yapıştırabilirsin.');$('url').focus();}
  }finally{button.disabled=false;}
});
async function start(){
  if(addingLinks)return;
  const url=$('url').value.trim();updateDetectedPlatform(); if(!url)return;
  if(active){
    const authToken=authVersion;message();
    try{
      const added=await addQueuedLinks([url]);if(authToken!==authVersion||!added)return;
      if($('url').value.trim()===url)$('url').value='';
      else if(supportedLink($('url').value.trim())){clearTimeout(inputTimer);inputTimer=setTimeout(start,400);}
    }catch(e){if(authToken===authVersion)message(e.message);}
    return;
  }
  if(jobId&&currentJob){try{keepMainJob(jobId,currentUrl,currentJob);}catch(e){message(e.message);return;}}
  currentJob=null;currentUrl=url;
  $('retryButton').hidden=true;$('transferDetails').textContent='';
  const token=++generation;jobId=null; message(); clearTimeout(timer); setActive(true);
  jobQuality=null; readyForSelection=false; $('qualitySettings').hidden=true;
  $('result').hidden=false; $('video').hidden=true; $('completed').hidden=true; $('busy').hidden=false;
  setProgress(); $('statusText').textContent='Video bilgileri alınıyor…';
  try {const result=await api('inspect',{url}); if(token!==generation)return; jobId=result.id;$('cancelButton').disabled=false; poll(token);}
  catch(e){if(token===generation){message(e.message);$('busy').hidden=true;setActive(false);announce('Video hazırlanamadı.');}}
}
function duration(seconds){if(!seconds)return '';const total=Math.round(seconds);return `${Math.floor(total/60)} dk ${total%60} sn`;}
function transferDetails(job){
  const phase={download:'İndiriliyor',merge:'Ses ve video birleştiriliyor',convert:'Ses dosyası dönüştürülüyor',verify:'Dosya kontrol ediliyor',retry:'Bağlantı kesildi · otomatik yeniden deneniyor'}[job.phase];
  const parts=phase?[phase]:[];
  if(job.downloaded_bytes)parts.push((job.downloaded_bytes/1024/1024).toFixed(1)+(job.total_bytes?' / '+(job.total_bytes/1024/1024).toFixed(1):'')+' MB');
  if(job.speed)parts.push((job.speed/1024/1024).toFixed(1)+' MB/sn');
  if(job.eta&&job.phase==='download')parts.push('yaklaşık '+duration(job.eta)+' kaldı');
  return parts.join(' · ');
}
async function poll(token){
  if(token!==generation||!jobId)return;
  try {
    const job=await api('jobs/'+jobId); if(token!==generation)return;
    currentJob=job;
    $('retryButton').hidden=!['error','cancelled'].includes(job.status);
    $('transferDetails').textContent=transferDetails(job);
    if(job.title){
      $('video').hidden=false; $('title').textContent=job.title; $('platform').textContent=job.platform; $('duration').textContent=duration(job.duration);
      if(job.thumbnail&&/^https:\/\//.test(job.thumbnail)){if($('thumbnail').getAttribute('src')!==job.thumbnail)$('thumbnail').src=job.thumbnail;$('thumbnail').hidden=false;}else{$('thumbnail').hidden=true;}
    }
    if(job.quality!==undefined&&job.quality!==null){
      $('chosenQuality').textContent=qualityLabel(job);
    }else{$('chosenQuality').textContent='';}
    if(job.status==='ready'){
      inspectedJob=job;outputMode='video';document.querySelector('input[name=outputType][value=video]').checked=true;
      $('audioMode').disabled=job.audio_available===false;renderQualities(job.qualities||[]);
      readyForSelection=true; setActive(false); $('busy').hidden=true; $('qualitySettings').hidden=false;
      announce('Kaliteler bulundu. Hazırlamak için bir kalite seç.');
      return;
    } else if(job.status==='complete'){
      $('busy').hidden=true; $('completed').hidden=false; setActive(false);
      $('file').href='api/jobs/'+jobId+'/file'; $('size').textContent=(job.size/1024/1024).toFixed(1)+' MB · '+(job.mode==='audio'?'MP3':'MP4'); announce('Video hazır. Dosyayı indirebilirsin.'); return;
    } else if(job.status==='cancelled'){
      $('busy').hidden=true;setActive(false);$('chosenQuality').textContent='İşlem iptal edildi.';announce('İşlem iptal edildi.');return;
    } else if(job.status==='error'){
      $('busy').hidden=true; setActive(false); message(job.error); announce('Video hazırlanamadı.'); return;
    } else {
      $('statusText').textContent=job.status==='cancelling'?'İptal ediliyor…':job.status==='queued'?'Sırada bekliyor…':job.status==='inspecting'?'Video bilgileri alınıyor…':'Video hazırlanıyor…';
      setProgress(job.status==='downloading'?job.progress:null);
    }
    timer=setTimeout(()=>poll(token),650);
  }catch(e){if(token===generation){message(e.message);setActive(false);$('busy').hidden=true;}}
}
$('thumbnail').addEventListener('error',()=>{$('thumbnail').hidden=true;});
api('session').then(result=>showAuth(result.authenticated)).catch(()=>{showAuth(false);message(navigator.onLine?'Panele erişilemiyor. Sayfayı yenile.':'Giriş yapmak için internet bağlantısı gerekiyor.');});

function closeHistory() {
  historyVersion++; historyLoading=false;
  $('history').hidden=true; $('panel').hidden=false;
  $('historyButton').setAttribute('aria-expanded','false');
}
function historyRow(item) {
  const row=document.createElement('article'); row.className='history-row';
  if(item.thumbnail&&/^https:\/\//.test(item.thumbnail)){
    const image=document.createElement('img'); image.src=item.thumbnail; image.alt=''; image.loading='lazy'; image.referrerPolicy='no-referrer';
    image.addEventListener('error',()=>image.hidden=true); row.append(image);
  }
  const content=document.createElement('div'); content.className='history-copy';
  const source=document.createElement('span'); source.className='source'; source.textContent=item.platform;
  const title=document.createElement('h2'); title.textContent=item.title;
  const metadata=document.createElement('p'); metadata.className='hint';
  const date=new Intl.DateTimeFormat('tr-TR',{dateStyle:'medium',timeStyle:'short'}).format(new Date(item.downloaded*1000));
  metadata.textContent=qualityLabel(item)+' · '+(item.size/1024/1024).toFixed(1)+' MB · '+date;
  content.append(source,title,metadata); row.append(content);
  if(item.available){
    const link=document.createElement('a'); link.className='button history-action'; link.textContent='Tekrar indir'; link.href='api/jobs/'+encodeURIComponent(item.job_id)+'/file'; row.append(link);
  }else{
    const button=document.createElement('button'); button.type='button'; button.className='quiet history-action'; button.textContent='Yeniden hazırla';
    button.addEventListener('click',()=>{closeHistory();$('url').value=item.url;start();}); row.append(button);
  }
  const actions=document.createElement('div');actions.className='history-actions';actions.append(row.lastElementChild);
  const remove=document.createElement('button');remove.type='button';remove.className='quiet history-remove';remove.textContent='Kaldır';remove.setAttribute('aria-label',item.title+' kaydını kaldır');
  remove.addEventListener('click',async()=>{
    if(remove.dataset.confirm!=='yes'){remove.dataset.confirm='yes';remove.textContent='Evet, kaldır';return;}
    remove.disabled=true;
    try{await api('history/delete',{id:item.job_id});await loadHistory();}catch(e){$('historyNotice').textContent=e.message;remove.disabled=false;}
  });actions.append(remove);row.append(actions);
  return row;
}
async function loadHistory(append=false) {
  if(historyLoading&&append)return;
  const version=++historyVersion; historyLoading=true;
  if(!append){historyOffset=0;$('historyList').replaceChildren();}
  $('historyMore').hidden=true; $('historyRefresh').disabled=true;
  $('historyNotice').textContent='Geçmiş yükleniyor…';
  try{
    const result=await api('history?'+new URLSearchParams({offset:historyOffset,q:$('historySearch').value,platform:$('historyPlatform').value,period:$('historyPeriod').value,kind:$('historyKind').value,tz:new Date().getTimezoneOffset()}));
    if(version!==historyVersion)return;
    $('historyList').append(...result.items.map(historyRow)); historyOffset+=result.items.length;
    $('historyNotice').textContent=historyOffset?'İndirmelerin, en yeniden eskiye.':($('historySearch').value||$('historyPlatform').value!=='all'||$('historyPeriod').value!=='all'||$('historyKind').value!=='all'?'Bu aramaya uygun indirme yok.':'Henüz bir indirme yok. İlk videonu indirdiğinde burada görünecek.');
    $('historyMore').hidden=!result.has_more;
  }catch(e){if(version===historyVersion)$('historyNotice').textContent=e.message;}
  finally{if(version===historyVersion){historyLoading=false;$('historyRefresh').disabled=false;}}
}
$('historyButton').addEventListener('click',()=>{
  $('sessionsPanel').hidden=true;$('sessionsButton').setAttribute('aria-expanded','false');
  if(!$('history').hidden){closeHistory();$('url').focus();return;}
  $('panel').hidden=true;$('history').hidden=false;$('historyButton').setAttribute('aria-expanded','true');
  $('historyTitle').focus();loadHistory();
});
$('historyBack').addEventListener('click',()=>{closeHistory();$('url').focus();});
$('historyRefresh').addEventListener('click',()=>loadHistory());
$('historyMore').addEventListener('click',()=>loadHistory(true));

let historySearchTimer;
$('historySearch').addEventListener('input',()=>{clearTimeout(historySearchTimer);historySearchTimer=setTimeout(()=>loadHistory(),250);});
for(const id of ['historyPlatform','historyPeriod','historyKind'])$(id).addEventListener('change',()=>loadHistory());

let sessionsVersion=0;
async function loadSessions(){
  const version=++sessionsVersion,auth=authVersion;
  $('sessionsNotice').textContent='Oturumlar yükleniyor…';$('sessionsList').replaceChildren();
  try{
    const data=await api('sessions');
    if(version!==sessionsVersion||auth!==authVersion||$('sessionsPanel').hidden)return;
    for(const item of data.items){
      const row=document.createElement('article');row.className='history-row';
      const copy=document.createElement('div');copy.className='history-copy';
      const title=document.createElement('h2');title.textContent=item.current?'Bu cihaz':'Diğer oturum';
      const device=document.createElement('p');device.className='hint';device.textContent=item.device;
      const date=document.createElement('p');date.className='hint';date.textContent='Giriş: '+new Intl.DateTimeFormat('tr-TR',{dateStyle:'medium',timeStyle:'short'}).format(new Date(item.created*1000));
      const button=document.createElement('button');button.type='button';button.className='quiet';button.textContent=item.current?'Bu oturumu kapat':'Oturumu kapat';
      button.addEventListener('click',async()=>{
        button.disabled=true;
        try{const result=await api('sessions/revoke',{id:item.id});if(result.logged_out)showAuth(false);else await loadSessions();}
        catch(e){$('sessionsNotice').textContent=e.message;button.disabled=false;}
      });
      copy.append(title,device,date);row.append(copy,button);$('sessionsList').append(row);
    }
    $('sessionsNotice').textContent=data.items.length+' açık oturum';
  }catch(e){if(auth===authVersion)$('sessionsNotice').textContent=e.message;}
}
$('sessionsButton').addEventListener('click',()=>{
  if(!$('sessionsPanel').hidden){$('sessionsBack').click();return;}
  $('history').hidden=true;$('historyButton').setAttribute('aria-expanded','false');$('panel').hidden=true;
  resetSessionConfirmation();$('sessionsPanel').hidden=false;$('sessionsButton').setAttribute('aria-expanded','true');$('sessionsTitle').focus();loadSessions();
});
$('sessionsBack').addEventListener('click',()=>{sessionsVersion++;$('sessionsPanel').hidden=true;$('sessionsButton').setAttribute('aria-expanded','false');$('panel').hidden=false;$('sessionsButton').focus();});
function resetSessionConfirmation(){
  $('logoutAllQuestion').hidden=true;$('logoutAllCancel').hidden=true;
  $('logoutAll').textContent='Tüm cihazlardan çıkış yap';
}
$('logoutAllCancel').addEventListener('click',()=>{resetSessionConfirmation();$('logoutAll').focus();});
$('logoutAll').addEventListener('click',async()=>{
  if($('logoutAllQuestion').hidden){
    $('logoutAllQuestion').hidden=false;$('logoutAllCancel').hidden=false;
    $('logoutAll').textContent='Evet, tüm cihazlardan çıkış yap';return;
  }
  $('logoutAll').disabled=true;
  try{await api('sessions/revoke',{id:'all'});showAuth(false);}catch(e){$('sessionsNotice').textContent=e.message;}
  finally{$('logoutAll').disabled=false;}
});
$('cancelButton').addEventListener('click',async()=>{
  if(!jobId)return;const current=jobId,token=generation;$('cancelButton').disabled=true;
  try{await api('jobs/'+current+'/cancel',{});if(token!==generation)return;clearTimeout(timer);poll(token);}
  catch(e){if(token===generation){message(e.message);$('cancelButton').disabled=false;}}
});
$('retryButton').addEventListener('click',async()=>{
  if(!jobId)return;const token=generation;$('retryButton').disabled=true;
  try{await api('jobs/'+jobId+'/retry',{});if(token!==generation)return;message();setActive(true);$('retryButton').hidden=true;$('busy').hidden=false;poll(token);}
  catch(e){if(token===generation)message(e.message);}finally{$('retryButton').disabled=false;}
});
