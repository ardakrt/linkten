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
$('accountNav').addEventListener('click',event=>{if(event.target.closest('button,a'))closeAccountMenu();});
document.addEventListener('click',event=>{if(!event.target.closest('.account-controls'))closeAccountMenu();});
document.addEventListener('keydown',event=>{if(event.key==='Escape'&&$('accountMenuToggle').getAttribute('aria-expanded')==='true'){closeAccountMenu(true);event.preventDefault();}});
window.matchMedia('(max-width:740px)').addEventListener('change',()=>closeAccountMenu());
let jobId = null, timer = null, inputTimer = null, active = false, generation = 0;
let jobQuality = null, registering = false, readyForSelection = false;
let inspectedJob=null,outputMode='video',authVersion=0,addingLinks=false;
let currentJob=null,currentUrl='';
// Shared links stay pending through login; no account key is placed in the URL.
let sharedLinkPending=new URLSearchParams(location.hash.slice(1)).get('url')||'';
let focusQueuePending=location.hash==='#queue';
if(sharedLinkPending||focusQueuePending)history.replaceState(null,'',location.pathname+location.search);
async function resumeSharedDownload(){
  if(!sharedLinkPending||!document.body.classList.contains('authenticated'))return;
  const url=sharedLinkPending;sharedLinkPending='';
  if(!supportedLink(url)){message('Paylaşılan video bağlantısı desteklenmiyor.');return;}
  $('url').value=url;await start({automaticBest:true});
}
// A short-lived account snapshot serves both the current card and the queue.
// Mutations and authentication changes invalidate it; nothing is stored offline.
let statusSnapshot=null,statusFlight=null,statusEpoch=0,statusRenderVersion=0;
function invalidateStatus(){statusEpoch++;statusSnapshot=null;statusFlight=null;}
async function jobSnapshot(){
  if(statusSnapshot&&performance.now()-statusSnapshot.at<650)return statusSnapshot.data;
  if(statusFlight)return statusFlight;
  const epoch=statusEpoch;
  const flight=rawApi('jobs').then(data=>{if(epoch===statusEpoch)statusSnapshot={at:performance.now(),data};return data;});
  statusFlight=flight;
  try{return await flight;}finally{if(statusFlight===flight)statusFlight=null;}
}
async function api(path, body) {
  if(body!==undefined)invalidateStatus();
  if(body===undefined&&(path==='jobs'||/^jobs\/[a-f0-9]{32}$/.test(path))){
    const result=await jobSnapshot();
    if(path==='jobs')return result;
    const job=result.items.find(item=>item.id===path.slice(5));
    if(job)return job;
  }
  if(body!==undefined){try{return await rawApi(path,body);}finally{invalidateStatus();}}
  return rawApi(path,body);
}
async function rawApi(path, body) {
  const response = await fetch('api/' + path, {method:body === undefined ? 'GET' : 'POST',headers:body === undefined ? {} : {'Content-Type':'application/json'},body:body === undefined ? undefined : JSON.stringify(body)});
  const result = await response.json();
  if (!response.ok) { if(response.status === 401 && path !== 'login'){invalidateStatus();showAuth(false);} const error=new Error(result.error || 'İşlem tamamlanamadı. Tekrar dene.');error.status=response.status;throw error; }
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
  $('inspectButton').firstChild.textContent='Kaliteleri bul ';
}
function reset() { clearFilePreview(); selectedQuality=null; stopAllAudioPreviews();generation++; clearTimeout(timer); clearTimeout(inputTimer); jobId=null; currentJob=null;currentUrl='';jobQuality=null; readyForSelection=false; setActive(false); $('qualitySettings').hidden=true; $('result').hidden=true;$('retryButton').hidden=true;announce(''); }
function showAuth(authenticated) {
  invalidateStatus();
  closeAccountMenu();$('accountMenuToggle').hidden=!authenticated;
  authVersion++;
  document.body.classList.toggle('authenticated', authenticated);
  $('login').hidden=authenticated; $('panel').hidden=!authenticated; $('logout').hidden=!authenticated;
  $('historyButton').hidden=!authenticated;
  $('sessionsButton').hidden=!authenticated;
  if(!authenticated&&typeof resetBatch==='function')resetBatch();
  if(!authenticated){reset(); $('email').focus();}
  else{
    const restored=typeof restoreQueue==='function'?restoreQueue():null;
    Promise.resolve(restored).then(()=>{
      if(focusQueuePending){
        focusQueuePending=false;
        if($('downloadList'))$('downloadList').open=true;
        announce('Kayıtlı kalite ve seçeneklerle yeniden hazırlanıyor.');
        $('batchQueue')?.scrollIntoView({block:'nearest',behavior:'smooth'});
      }
      return resumeSharedDownload();
    }).catch(error=>message(error.message));
  }
}
function sizeLabel(value){return value?'≈ '+new Intl.NumberFormat('tr-TR',{maximumFractionDigits:1}).format(value/(value<1048576?1024:1048576))+(value<1048576?' KB':' MB'):'Boyut bilinmiyor';}
function qualityLabel(item){return item.mode==='audio'?'MP3 · '+item.quality+' kbps':item.quality==='best'?'Kaynak kalitesi':item.quality+'p';}
function renderQualities(values) {
  const heights=[...new Set(values.filter(value=>typeof value==='number'))].sort((a,b)=>b-a);
  const options=outputMode==='audio'?[320,192,128]:['best',...heights];
  $('qualityOptions').replaceChildren(...options.map(height=>{
    const button=document.createElement('button');button.type='button';button.className='quality-option';
    const name=document.createElement('strong');name.textContent=outputMode==='audio'?height+' kbps':height==='best'?'Kaynak kalitesi':height+'p';
    button.append(name);
    markFavorite(button,height,outputMode);
    const bytes=height==='best'?inspectedJob?.best_source_bytes:inspectedJob?.estimates?.[outputMode]?.[String(height)];
    if(bytes){const estimate=document.createElement('span');estimate.className='quality-size';estimate.textContent=sizeLabel(bytes);button.append(estimate);}
    else{const estimate=document.createElement('span');estimate.className='quality-size';estimate.textContent='Boyut bilinmiyor';button.append(estimate);}
    button.setAttribute('aria-pressed',String(selectedQuality===height));
    button.addEventListener('click',()=>selectQuality(height));return button;
  }));
  renderAudioPreview($('qualitySettings'),jobId,inspectedJob,outputMode);
}
$('formatControls').addEventListener('change',event=>{if(event.target.name==='outputType'){outputMode=event.target.value;selectedQuality=null;renderQualities(inspectedJob.qualities||[]);}});
async function prepare(quality) {
  if(active||!readyForSelection||!jobId)return;
  const token=generation, selectedId=jobId;
  readyForSelection=false; jobQuality=quality; message(); setActive(true);
  $('chosenQuality').textContent=qualityLabel({quality,mode:outputMode});
  $('busy').hidden=false; $('statusText').textContent='Video hazırlanıyor…';
  setProgress();
  try {
    await api('jobs/'+selectedId+'/download',{quality,mode:outputMode,...readDownloadOptions($('mainDownloadOptions'))});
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
  if(!value){
    if(jobId)keepMainJob(jobId,currentUrl,currentJob||{status:'inspecting'});
    reset();message();updateDetectedPlatform();arrangeQueue();
    return;
  }
  if(supportedLink(value))inputTimer=setTimeout(start,150);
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
    if(supportedLink(text)){clearTimeout(inputTimer);start();}
  }catch{
    if(!$('panel').hidden){message('Panoya erişilemedi. Bağlantı alanına basılı tutarak veya Ctrl+V ile yapıştırabilirsin.');$('url').focus();}
  }finally{button.disabled=false;}
});
async function start(options={}){
  const automaticBest=options.automaticBest===true;
  if(addingLinks)return;
  const url=$('url').value.trim();updateDetectedPlatform(); if(!url)return;
  if(url===currentUrl&&(active||readyForSelection||currentJob?.status==='complete'))return;
  if(jobId){keepMainJob(jobId,currentUrl,currentJob||{status:'inspecting'});}
  clearFilePreview();selectedQuality=null;currentJob=null;currentUrl=url;
  $('fileOptions').open=false;
  $('retryButton').hidden=true;$('transferDetails').textContent='';
  const token=++generation;jobId=null; message(); clearTimeout(timer); setActive(true);
  arrangeQueue();
  jobQuality=null; readyForSelection=false; $('qualitySettings').hidden=true;
  $('result').hidden=false; $('video').hidden=true; $('completed').hidden=true; $('busy').hidden=false;
  setProgress(); $('statusText').textContent='Video bilgileri alınıyor…';
  try {const result=await api('inspect',automaticBest?{url,quality:'best',mode:'video',include_photos:true}:{url,include_photos:true}); if(token!==generation)return; jobId=result.id;arrangeQueue();$('cancelButton').disabled=false; poll(token);}
  catch(e){if(token===generation){message(e.message);$('busy').hidden=true;setActive(false);announce('Video hazırlanamadı.');}}
}
function duration(seconds){if(!seconds)return '';const total=Math.round(seconds);return `${Math.floor(total/60)} dk ${total%60} sn`;}
function transferDetails(job){
  const phase={download:'İndiriliyor',merge:'Ses ve video birleştiriliyor',convert:'Dosya dönüştürülüyor',verify:'Dosya kontrol ediliyor',retry:'Bağlantı kesildi · otomatik yeniden deneniyor'}[job.phase];
  const parts=phase?[phase]:[];
  if(job.downloaded_bytes)parts.push((job.downloaded_bytes/1024/1024).toFixed(1)+(job.total_bytes?' / '+(job.total_bytes/1024/1024).toFixed(1):'')+' MB');
  if(job.speed)parts.push((job.speed/1024/1024).toFixed(1)+' MB/sn');
  if(job.eta&&job.phase==='download')parts.push('yaklaşık '+duration(job.eta)+' kaldı');
  return parts.join(' · ');
}
async function poll(token){
  if(token!==generation||!jobId)return;
  clearTimeout(timer);
  const renderVersion=++statusRenderVersion;
  try {
    const job=await api('jobs/'+jobId); if(token!==generation||renderVersion!==statusRenderVersion)return;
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
    if(job.status==='ready'&&!job.auto_prepare){
      selectedQuality=null;inspectedJob=job;outputMode=preferredMode(job);document.querySelector('input[name=outputType][value='+outputMode+']').checked=true;
      showMainDownloadOptions(job);
      $('audioMode').disabled=job.audio_available===false;$('formatControls').hidden=job.audio_available===false;renderQualities(job.qualities||[]);
      readyForSelection=true; setActive(false); $('busy').hidden=true; $('qualitySettings').hidden=false;
      announce('Kaliteler bulundu. Kaliteyi seç; dosya hazır olduğunda indirme düğmesi görünecek.');
      return;
    } else if(job.status==='complete'){
      $('busy').hidden=true; $('completed').hidden=false; setActive(false);
      renderCompletedMedia(job);$('file').href='api/jobs/'+jobId+'/file'; $('size').textContent=(job.size/1024/1024).toFixed(1)+' MB · '+(job.media_type==='image'?job.image_count+' fotoğraf':job.mode==='audio'?'MP3':'MP4'); announce('Video hazır. Dosyayı indirebilirsin.');
      return;
    } else if(job.status==='cancelled'){
      $('busy').hidden=true;setActive(false);$('chosenQuality').textContent='İşlem iptal edildi.';announce('İşlem iptal edildi.');return;
    } else if(job.status==='error'){
      $('busy').hidden=true; setActive(false); message(job.error); announce('Video hazırlanamadı.'); return;
    } else {
      $('statusText').textContent=job.status==='cancelling'?'İptal ediliyor…':job.status==='queued'?'Sırada bekliyor…':job.status==='inspecting'?'Video bilgileri alınıyor…':'Video hazırlanıyor…';
      setProgress(job.status==='downloading'?job.progress:null);
    }
    timer=setTimeout(()=>poll(token),document.hidden?5000:job.status==='inspecting'?750:1000);
  }catch(e){if(token===generation&&renderVersion===statusRenderVersion){message(e.message);setActive(false);$('busy').hidden=true;}}
}
document.addEventListener('visibilitychange',()=>{
  if(!document.hidden&&document.body.classList.contains('authenticated')){
    invalidateStatus();
    if(active&&jobId)poll(generation);
    restoreQueue(false);
  }
});
$('thumbnail').addEventListener('error',()=>{$('thumbnail').hidden=true;});
api('session').then(result=>showAuth(result.authenticated)).catch(()=>{showAuth(false);message(navigator.onLine?'Panele erişilemiyor. Sayfayı yenile.':'Giriş yapmak için internet bağlantısı gerekiyor.');});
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
