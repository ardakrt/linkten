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
let inspectedJob=null,outputMode='video',authVersion=0,addingLinks=false,upgradePending=false;
let currentJob=null,currentUrl='',selectedVideoIndex=1,localDownloadId=null,localCompletedPath=null;
const LOCAL_FALLBACK_CODES=new Set(['platform_blocked','login_required','rate_limit','region','network','processing_failed','unknown']);
function canDesktopFallback(job){
  return Boolean(window.akisDesktop?.isDesktop&&typeof window.akisDesktop.startLocalDownload==='function'&&job?.status==='error'&&(!job.error_code||LOCAL_FALLBACK_CODES.has(job.error_code)));
}
function resetLocalDownloadUi(){
  localCompletedPath=null;
  if($('desktopCompletedActions'))$('desktopCompletedActions').hidden=true;
  if($('desktopFallbackButton')){$('desktopFallbackButton').hidden=true;$('desktopFallbackButton').disabled=false;}
  if($('file'))$('file').hidden=false;
  if($('previewFile'))$('previewFile').hidden=false;
}
function activeEntrySource(job){
  if(Array.isArray(job?.video_entries)&&job.video_entries.length>1){
    return job.video_entries.find(item=>item.index===selectedVideoIndex)||job.video_entries[0];
  }
  return job;
}
function applyEntryMetadata(entry){
  if(!entry)return;
  $('title').textContent=entry.title||'Video';
  $('duration').textContent=duration(entry.duration);
  if(entry.thumbnail&&/^https:\/\//.test(entry.thumbnail)){
    if($('thumbnail').getAttribute('src')!==entry.thumbnail)$('thumbnail').src=entry.thumbnail;
    $('thumbnail').hidden=false;
  }else{$('thumbnail').hidden=true;}
  $('audioMode').disabled=entry.audio_available===false;
  $('formatControls').hidden=entry.audio_available===false;
  if(entry.audio_available===false&&outputMode==='audio'){
    outputMode='video';
    const videoRadio=document.querySelector('input[name=outputType][value=video]');
    if(videoRadio)videoRadio.checked=true;
  }
  renderQualities(entry.qualities||[]);
}
function renderVideoEntries(job){
  const box=$('videoEntries'),tabs=$('videoEntryTabs'),hint=$('videoEntriesHint'),queueAll=$('queueAllVideosButton');
  if(!box||!tabs)return;
  const entries=Array.isArray(job?.video_entries)?job.video_entries:[];
  if(entries.length<=1){box.hidden=true;tabs.replaceChildren();selectedVideoIndex=job?.selected_video||1;return;}
  if(!entries.some(e=>e.index===selectedVideoIndex))selectedVideoIndex=job.selected_video||entries[0].index||1;
  box.hidden=false;
  hint.textContent='Bu gönderide '+entries.length+' video bulundu';
  if(queueAll){queueAll.hidden=false;queueAll.disabled=active;}
  tabs.replaceChildren(...entries.map(entry=>{
    const btn=document.createElement('button');
    btn.type='button';btn.className='video-entry-tab';btn.setAttribute('role','tab');
    btn.setAttribute('aria-selected',String(entry.index===selectedVideoIndex));
    btn.classList.toggle('is-active',entry.index===selectedVideoIndex);
    const dur=duration(entry.duration);
    btn.textContent='Video '+entry.index+(dur?' · '+dur:'');
    btn.addEventListener('click',()=>{
      if(active||!readyForSelection||selectedVideoIndex===entry.index)return;
      selectedVideoIndex=entry.index;
      selectedQuality=null;
      renderVideoEntries(inspectedJob||job);
      applyEntryMetadata(entry);
    });
    return btn;
  }));
}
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
  if (!response.ok) { upgradePending=result.upgrade===true; if(response.status === 401 && path !== 'login'){invalidateStatus();showAuth(false);} const error=new Error(result.error || 'İşlem tamamlanamadı. Tekrar dene.');error.status=response.status;throw error; }
  return result;
}
function message(text='') {
  const box=$('message');box.replaceChildren();
  if(!text){box.hidden=true;upgradePending=false;return;}
  box.append(document.createTextNode(text));
  if(upgradePending){
    upgradePending=false;
    const action=document.createElement('button');
    action.type='button';action.className='message-action';action.textContent='Kayıt ol';
    action.addEventListener('click',()=>{message();openLoginPanel(true);});
    box.append(' ',action);
  }
  box.hidden=false;
}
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
function reset() { clearFilePreview(); resetLocalDownloadUi(); selectedQuality=null; selectedVideoIndex=1; stopAllAudioPreviews();generation++; clearTimeout(timer); clearTimeout(inputTimer); jobId=null; currentJob=null;currentUrl='';jobQuality=null; readyForSelection=false; setActive(false); if($('videoEntries'))$('videoEntries').hidden=true; $('qualitySettings').hidden=true; $('result').hidden=true;$('retryButton').hidden=true;announce(''); }
function showAuth(authenticated) {
  invalidateStatus();
  closeAccountMenu();
  $('accountMenuToggle').hidden=!authenticated;
  if($('guestAuthActions'))$('guestAuthActions').hidden=authenticated;
  authVersion++;
  document.body.classList.toggle('authenticated', authenticated);
  $('login').hidden=true;
  $('panel').hidden=false;
  $('logout').hidden=!authenticated;
  $('historyButton').hidden=!authenticated;
  $('sessionsButton').hidden=!authenticated;
  window.dispatchEvent(new Event('akis:session'));
  if(!authenticated){
    const restored=typeof restoreQueue==='function'?restoreQueue():null;
    Promise.resolve(restored).catch(()=>{});
  }else{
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
  const source=activeEntrySource(inspectedJob);
  const heights=[...new Set(values.filter(value=>typeof value==='number'))].sort((a,b)=>b-a);
  const options=outputMode==='audio'?[320,192,128]:['best',...heights];
  $('qualityOptions').replaceChildren(...options.map(height=>{
    const button=document.createElement('button');button.type='button';button.className='quality-option';
    const name=document.createElement('strong');name.textContent=outputMode==='audio'?height+' kbps':height==='best'?'Kaynak kalitesi':height+'p';
    button.append(name);
    markFavorite(button,height,outputMode);
    const bytes=height==='best'?source?.best_source_bytes:source?.estimates?.[outputMode]?.[String(height)];
    if(bytes){const estimate=document.createElement('span');estimate.className='quality-size';estimate.textContent=sizeLabel(bytes);button.append(estimate);}
    else{const estimate=document.createElement('span');estimate.className='quality-size';estimate.textContent='Boyut bilinmiyor';button.append(estimate);}
    button.setAttribute('aria-pressed',String(selectedQuality===height));
    button.addEventListener('click',()=>selectQuality(height));return button;
  }));
  renderAudioPreview($('qualitySettings'),jobId,source,outputMode);
}
$('formatControls').addEventListener('change',event=>{if(event.target.name==='outputType'){outputMode=event.target.value;selectedQuality=null;renderQualities(activeEntrySource(inspectedJob)?.qualities||[]);}});
async function prepare(quality) {
  if(active||!readyForSelection||!jobId)return;
  const token=generation, selectedId=jobId;
  readyForSelection=false; jobQuality=quality; message(); setActive(true);
  $('chosenQuality').textContent=qualityLabel({quality,mode:outputMode});
  $('busy').hidden=false; $('statusText').textContent='Video hazırlanıyor…';
  setProgress();
  try {
    const extraVideo=(inspectedJob?.video_entries?.length>1)?{video_index:selectedVideoIndex}:{};
    await api('jobs/'+selectedId+'/download',{quality,mode:outputMode,...extraVideo,...readDownloadOptions($('mainDownloadOptions'))});
    if(token!==generation)return;
    if($('videoEntries'))$('videoEntries').hidden=true;
    $('qualitySettings').hidden=true;stopAllAudioPreviews();
    announce('Seçtiğin kalitede video hazırlanıyor.');
    poll(token);
  }catch(e){
    if(token!==generation)return;
    readyForSelection=true; setActive(false); $('busy').hidden=true; message(e.message);
  }
}
function authMode(create) {
  let mode = typeof create === 'string' ? create : (create ? 'register' : 'login');
  registering = (mode === 'register');
  window.currentAuthMode = mode;
  $('login').classList.toggle('registering', registering);
  $('login').classList.toggle('forgot-mode', mode === 'forgot');
  message(); $('authNotice').hidden = true;
  if (mode === 'forgot') {
    $('authTitle').textContent = 'Şifreni sıfırla.';
    $('authIntro').textContent = 'E-posta adresine kod göndererek yeni şifreni belirleyebilirsin.';
  } else {
    $('authTitle').textContent = registering ? 'Üyeliğini oluştur.' : 'Tekrar hoş geldin.';
    $('authIntro').textContent = registering ? 'E-postanı doğrula; hemen videolarını hazırlamaya başla.' : 'Videolarını hazırlamak için e-posta adresin ve şifrenle giriş yap.';
  }
  if($('storyTitle')){
    $('storyTitle').innerHTML=registering?'Ayrıcalıkları aç.<br><span>Sınırsız indir.</span>':'Bir bağlantı.<br><span>Hepsi sende.</span>';
  }
  if($('storyDesc')){
    $('storyDesc').innerHTML=registering?'Hesabını oluşturarak ekstra özelliklerin ve sınırların kilidini aç:':'YouTube, X, TikTok, Instagram ve Facebook.<br>Sevdiğin videolar, tek bir yerde.';
  }
  if($('storyBenefits')){
    $('storyBenefits').hidden=!registering;
  }
  const needsCode = (mode === 'register' || mode === 'forgot');
  if ($('sendCodeButton')) $('sendCodeButton').hidden = !needsCode;
  if ($('codeGroup')) {
    $('codeGroup').hidden = !needsCode;
    $('authCode').required = needsCode;
    if (!needsCode) $('authCode').value = '';
  }
  if ($('codeHint')) {
    $('codeHint').textContent = mode === 'forgot' ? 'Şifre sıfırlama için gönderilen 6 haneli kodu gir.' : 'E-postana gelen 6 haneli güvenlik kodunu gir.';
  }
  if ($('passwordLabel')) {
    $('passwordLabel').textContent = mode === 'forgot' ? 'Yeni Şifre' : 'Şifre';
  }
  const needsConfirm = (mode === 'register' || mode === 'forgot');
  $('confirmGroup').hidden = !needsConfirm; $('confirmPassword').required = needsConfirm;
  if ($('loginActionsRow')) $('loginActionsRow').hidden = needsConfirm;
  $('rememberGroup').hidden = needsConfirm;
  const oauthSection = document.querySelector('.oauth-section');
  if (oauthSection) oauthSection.hidden = (mode === 'forgot');
  if($('approvalHint'))$('approvalHint').hidden=true;
  $('password').autocomplete = needsConfirm ? 'new-password' : 'current-password';
  $('password').minLength = needsConfirm ? 10 : 1;
  $('loginButton').firstChild.textContent = mode === 'forgot' ? 'Şifreyi Güncelle ' : (registering ? 'Üyelik oluştur ' : 'Giriş yap ');
  const switchRow = $('authSwitch')?.parentElement;
  if (switchRow) switchRow.hidden = (mode === 'forgot');
  if ($('forgotBackRow')) $('forgotBackRow').hidden = (mode !== 'forgot');
  $('authSwitchHint').textContent = registering ? 'Zaten üye misin?' : 'Hesabın yok mu?';
  $('authSwitch').textContent = registering ? 'Giriş yap' : 'Üyelik oluştur';
}
$('authSwitch').addEventListener('click',()=>{authMode(registering ? 'login' : 'register');$('email').focus();});
$('forgotPasswordBtn')?.addEventListener('click',()=>{authMode('forgot');$('email').focus();});
$('forgotBack')?.addEventListener('click',()=>{authMode('login');$('email').focus();});

let codeCountdown = null;
$('sendCodeButton')?.addEventListener('click', async () => {
  const email = $('email').value.trim();
  if (!email || !email.includes('@')) {
    message('Lütfen geçerli bir e-posta adresi gir.');
    $('email').focus();
    return;
  }
  message(); $('authNotice').hidden = true;
  $('sendCodeButton').disabled = true;
  try {
    const purpose = (window.currentAuthMode === 'forgot') ? 'reset' : 'register';
    const res = await api('auth/send-code', { email, purpose });
    $('authNotice').textContent = res.message || 'Doğrulama kodu e-postana gönderildi.';
    $('authNotice').hidden = false;
    $('authCode').focus();
    let seconds = 60;
    $('sendCodeButton').textContent = seconds + 's';
    if (codeCountdown) clearInterval(codeCountdown);
    codeCountdown = setInterval(() => {
      seconds--;
      if (seconds <= 0) {
        clearInterval(codeCountdown);
        codeCountdown = null;
        $('sendCodeButton').disabled = false;
        $('sendCodeButton').textContent = 'Tekrar Gönder';
      } else {
        $('sendCodeButton').textContent = seconds + 's';
      }
    }, 1000);
  } catch (e) {
    message(e.message);
    $('sendCodeButton').disabled = false;
  }
});

$('loginForm').addEventListener('submit', async event => {
  event.preventDefault();message();$('authNotice').hidden=true;
  const mode = window.currentAuthMode || (registering ? 'register' : 'login');
  if ((mode === 'register' || mode === 'forgot') && $('password').value !== $('confirmPassword').value) {
    message('Şifreler eşleşmiyor. Tekrar kontrol et.');
    $('confirmPassword').focus();
    return;
  }
  if ((mode === 'register' || mode === 'forgot') && !$('authCode').value.trim()) {
    message('Lütfen e-postana gelen 6 haneli doğrulama kodunu gir.');
    $('authCode').focus();
    return;
  }
  $('loginButton').disabled=true;$('authSwitch').disabled=true;
  if ($('sendCodeButton')) $('sendCodeButton').disabled = true;
  try {
    const email = $('email').value.trim();
    const password = $('password').value;
    const code = $('authCode')?.value.trim();
    let result;
    if (mode === 'register') {
      result = await api('register', { email, password, code, remember: $('remember').checked });
    } else if (mode === 'forgot') {
      result = await api('auth/reset-password', { email, code, new_password: password });
    } else {
      result = await api('login', { email, password, remember: $('remember').checked });
    }
    $('password').value='';$('confirmPassword').value='';
    if ($('authCode')) $('authCode').value = '';
    if (mode === 'register' || mode === 'forgot') {
      authMode('login');
      $('authNotice').textContent = result.message;
      $('authNotice').hidden = false;
    } else {
      showAuth(true);
      $('login').hidden = true;
      $('panel').hidden = false;
      $('url').focus();
    }
  } catch (e) {
    message(e.message);
  } finally {
    $('loginButton').disabled = false;
    $('authSwitch').disabled = false;
    if ($('sendCodeButton') && !codeCountdown) $('sendCodeButton').disabled = false;
  }
});
$('logout').addEventListener('click', async()=>{try{await api('logout',{});showAuth(false);}catch(e){message(e.message);}});
function openLoginPanel(create=false){
  authMode(create);
  $('panel').hidden=true;
  $('login').hidden=false;
  $('email').focus();
  $('login').scrollIntoView({behavior:'smooth'});
  if (googleClientId && window.google) {
    renderGoogleButton();
  }
}
function closeLoginPanel(){
  $('login').hidden=true;
  $('panel').hidden=false;
  $('url').focus();
}
$('authBack')?.addEventListener('click',()=>closeLoginPanel());
$('guestLoginNav')?.addEventListener('click',()=>openLoginPanel(false));
$('guestRegisterNav')?.addEventListener('click',()=>openLoginPanel(true));
function supportedLink(value) {
  try {
    const u=new URL(value), host=u.hostname.toLowerCase(), path=u.pathname.replace(/\/$/,'');
    if(u.protocol!=='https:')return false;
    if(host==='youtu.be')return /^\/[\w-]{11}$/.test(path);
    if(['youtube.com','www.youtube.com','m.youtube.com','music.youtube.com'].includes(host))return (path==='/watch'&&/^[\w-]{11}$/.test(u.searchParams.get('v')||''))||/^\/(shorts|embed)\/[\w-]{11}$/.test(path);
    if(['x.com','www.x.com','twitter.com','www.twitter.com','mobile.twitter.com'].includes(host))return /^\/(?:[^/]+\/status|i\/(?:web\/)?status)\/\d+(?:\/video\/\d+)?$/.test(path);
    if(['instagram.com','www.instagram.com'].includes(host))return /^\/(p|reel|reels|tv)\/[\w-]+$/.test(path);
    if(['fb.watch','www.fb.watch'].includes(host))return /^\/[A-Za-z0-9._-]+$/.test(path);
    if(['facebook.com','www.facebook.com','m.facebook.com','web.facebook.com','mbasic.facebook.com'].includes(host)){
      if(['/watch','/watch/live','/video.php','/video/video.php'].includes(path))return /^[A-Za-z0-9._-]+$/.test(u.searchParams.get('v')||u.searchParams.get('video_id')||'');
      if(path==='/video/embed')return /^[A-Za-z0-9._-]+$/.test(u.searchParams.get('video_id')||'');
      if(['/permalink.php','/story.php'].includes(path))return /^[A-Za-z0-9._-]+$/.test(u.searchParams.get('story_fbid')||u.searchParams.get('v')||'');
      return /^\/(?:(?:reel|reels)\/[A-Za-z0-9._-]+|share\/(?:[rvp]\/)?[A-Za-z0-9._-]+|[^/]+\/videos\/(?:[^/]+\/)?[A-Za-z0-9._-]+|[^/]+\/posts\/[A-Za-z0-9._-]+|groups\/[^/]+\/(?:permalink|posts)\/[A-Za-z0-9._-]+(?:\/[A-Za-z0-9._-]+)?|events\/[A-Za-z0-9._-]+(?:\/posts\/[A-Za-z0-9._-]+)?)$/.test(path);
    }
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
  clearFilePreview();resetLocalDownloadUi();selectedQuality=null;selectedVideoIndex=1;currentJob=null;currentUrl=url;
  $('fileOptions').open=false;
  $('retryButton').hidden=true;$('transferDetails').textContent='';
  if($('videoEntries'))$('videoEntries').hidden=true;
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
    if($('desktopFallbackButton'))$('desktopFallbackButton').hidden=!canDesktopFallback(job);
    $('transferDetails').textContent=transferDetails(job);
    if(job.title){
      $('video').hidden=false; $('title').textContent=job.title; $('platform').textContent=job.platform; $('duration').textContent=duration(job.duration);
      if(job.thumbnail&&/^https:\/\//.test(job.thumbnail)){if($('thumbnail').getAttribute('src')!==job.thumbnail)$('thumbnail').src=job.thumbnail;$('thumbnail').hidden=false;}else{$('thumbnail').hidden=true;}
    }
    if(job.quality!==undefined&&job.quality!==null){
      $('chosenQuality').textContent=qualityLabel(job);
    }else{$('chosenQuality').textContent='';}
    if(job.status==='ready'&&!job.auto_prepare){
      resetLocalDownloadUi();
      selectedQuality=null;inspectedJob=job;selectedVideoIndex=job.selected_video||1;
      outputMode=preferredMode(activeEntrySource(job));document.querySelector('input[name=outputType][value='+outputMode+']').checked=true;
      showMainDownloadOptions(job);
      renderVideoEntries(job);
      applyEntryMetadata(activeEntrySource(job));
      readyForSelection=true; setActive(false); $('busy').hidden=true; $('qualitySettings').hidden=false;
      if($('queueAllVideosButton'))$('queueAllVideosButton').disabled=false;
      announce('Kaliteler bulundu. Kaliteyi seç; dosya hazır olduğunda indirme düğmesi görünecek.');
      return;
    } else if(job.status==='complete'){
      resetLocalDownloadUi();
      if($('videoEntries'))$('videoEntries').hidden=true;
      $('busy').hidden=true; $('completed').hidden=false; setActive(false);
      renderCompletedMedia(job);$('file').href='api/jobs/'+jobId+'/file'; $('size').textContent=(job.size/1024/1024).toFixed(1)+' MB · '+(job.media_type==='image'?job.image_count+' fotoğraf':job.mode==='audio'?'MP3':'MP4'); announce('Video hazır. Dosyayı indirebilirsin.');
      return;
    } else if(job.status==='cancelled'){
      if($('videoEntries'))$('videoEntries').hidden=true;
      $('busy').hidden=true;setActive(false);$('chosenQuality').textContent='İşlem iptal edildi.';announce('İşlem iptal edildi.');return;
    } else if(job.status==='error'){
      if($('videoEntries'))$('videoEntries').hidden=true;
      $('busy').hidden=true; setActive(false); if(job.upgrade)upgradePending=true; message(job.error); announce('Video hazırlanamadı.'); return;
    } else {
      if($('videoEntries'))$('videoEntries').hidden=true;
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
let googleClientId = null;
function initGoogleAuth(clientId) {
  if (!clientId || !window.google || !window.google.accounts) return;
  try {
    google.accounts.id.initialize({
      client_id: clientId,
      callback: async response => {
        message();
        try {
          await api('auth/google', { credential: response.credential });
          showAuth(true);
          $('login').hidden = true;
          $('panel').hidden = false;
          $('url').focus();
        } catch (e) {
          message(e.message || 'Google ile giriş başarısız oldu.');
        }
      }
    });
    renderGoogleButton();
  } catch (e) {
    console.warn('Google Auth init error:', e);
  }
}
function renderGoogleButton() {
  const wrapper = $('googleBtnWrapper');
  if (!wrapper || !window.google || !window.google.accounts) return;
  wrapper.replaceChildren();
  google.accounts.id.renderButton(wrapper, {
    type: 'standard',
    shape: 'pill',
    theme: document.documentElement.getAttribute('data-theme') === 'light' ? 'outline' : 'filled_black',
    text: 'continue_with',
    size: 'large',
    locale: 'tr',
    width: 280
  });
}
window.addEventListener('load', () => { if (googleClientId) initGoogleAuth(googleClientId); });
api('session').then(result => {
  googleClientId = result.google_client_id;
  if (window.google) initGoogleAuth(googleClientId);
  showAuth(result.authenticated);
}).catch(() => {
  showAuth(false);
  message(navigator.onLine ? 'Panele erişilemiyor. Sayfayı yenile.' : 'Giriş yapmak için internet bağlantısı gerekiyor.');
});
$('cancelButton').addEventListener('click',async()=>{
  if(localDownloadId&&window.akisDesktop?.cancelLocalDownload){
    const activeLocal=localDownloadId;$('cancelButton').disabled=true;
    try{await window.akisDesktop.cancelLocalDownload(activeLocal);}finally{if(localDownloadId===activeLocal)localDownloadId=null;$('busy').hidden=true;setActive(false);}
    return;
  }
  if(!jobId)return;const current=jobId,token=generation;$('cancelButton').disabled=true;
  try{await api('jobs/'+current+'/cancel',{});if(token!==generation)return;clearTimeout(timer);poll(token);}
  catch(e){if(token===generation){message(e.message);$('cancelButton').disabled=false;}}
});
$('retryButton').addEventListener('click',async()=>{
  if(!jobId)return;const token=generation;$('retryButton').disabled=true;if($('desktopFallbackButton'))$('desktopFallbackButton').disabled=true;
  try{await api('jobs/'+jobId+'/retry',{});if(token!==generation)return;message();setActive(true);$('retryButton').hidden=true;if($('desktopFallbackButton'))$('desktopFallbackButton').hidden=true;$('busy').hidden=false;poll(token);}
  catch(e){if(token===generation)message(e.message);}finally{$('retryButton').disabled=false;if($('desktopFallbackButton'))$('desktopFallbackButton').disabled=false;}
});
$('queueAllVideosButton')?.addEventListener('click',async()=>{
  const entries=inspectedJob?.video_entries;
  if(!Array.isArray(entries)||entries.length<=1||!currentUrl)return;
  const remaining=entries.filter(item=>item.index!==selectedVideoIndex);
  if(!remaining.length)return;
  const button=$('queueAllVideosButton');button.disabled=true;message();
  try{
    const result=await api('batch',{urls:remaining.map(item=>({url:currentUrl,video_index:item.index}))});
    if(typeof appendBatchItems==='function')appendBatchItems(result.items,'Diğer '+result.items.length+' video indirme listesine eklendi.');
    if($('downloadList'))$('downloadList').open=true;
  }catch(e){message(e.message||'Videolar sıraya eklenemedi.');}
  finally{button.disabled=false;}
});
$('desktopFallbackButton')?.addEventListener('click',async()=>{
  if(!currentUrl||!window.akisDesktop?.startLocalDownload||localDownloadId)return;
  const token=generation,runId='local-'+Date.now();
  localDownloadId=runId;localCompletedPath=null;message();
  $('desktopFallbackButton').disabled=true;$('desktopFallbackButton').hidden=true;$('retryButton').hidden=true;
  $('completed').hidden=true;$('busy').hidden=false;
  $('statusText').textContent='Bilgisayarda hazırlanıyor…';
  $('transferDetails').textContent='Yerel ağdan indiriliyor…';
  setActive(true);$('cancelButton').disabled=false;setProgress();
  const stopProgress=typeof window.akisDesktop.onLocalProgress==='function'
    ?window.akisDesktop.onLocalProgress(data=>{
      if(!data||data.id!==runId||token!==generation)return;
      if(data.statusText)$('statusText').textContent=data.statusText;
      if(data.details!==undefined)$('transferDetails').textContent=data.details;
      if(typeof data.progress==='number')setProgress(data.progress);
    }):null;
  try{
    const result=await window.akisDesktop.startLocalDownload({
      id:runId,
      url:currentUrl,
      mode:outputMode||currentJob?.mode||'video',
      quality:jobQuality||currentJob?.quality||'best',
      videoIndex:selectedVideoIndex||currentJob?.selected_video||1,
      title:currentJob?.title||'',
      downloadName:typeof readDownloadOptions==='function'?(readDownloadOptions($('mainDownloadOptions')).download_name||currentJob?.download_name||''):''
    });
    if(token!==generation)return;
    if(!result?.ok)throw new Error(result?.error||'Bilgisayardan yerel indirme tamamlanamadı.');
    localCompletedPath=result.filePath||'';
    $('busy').hidden=true;$('completed').hidden=false;setActive(false);
    $('video').hidden=false;
    if(!$('title').textContent)$('title').textContent=result.title||'Video';
    if(!$('platform').textContent&&result.platform)$('platform').textContent=result.platform;
    $('chosenQuality').textContent=(outputMode==='audio'?'MP3':'MP4')+' · Yerel indirme';
    $('file').hidden=true;$('previewFile').hidden=true;
    if($('desktopCompletedActions'))$('desktopCompletedActions').hidden=!localCompletedPath;
    const mb=result.size?(result.size/1024/1024).toFixed(1)+' MB · ':'';
    $('size').textContent=mb+'Bilgisayarına kaydedildi.';
    announce('Video bilgisayarına kaydedildi.');
  }catch(e){
    if(token!==generation)return;
    $('busy').hidden=true;setActive(false);
    $('retryButton').hidden=!jobId;
    $('desktopFallbackButton').hidden=!window.akisDesktop?.isDesktop;
    message(e.message||'Bilgisayardan yerel indirme başarısız oldu.');
  }finally{
    if(localDownloadId===runId)localDownloadId=null;
    $('desktopFallbackButton').disabled=false;
    stopProgress?.();
  }
});
$('desktopOpenFile')?.addEventListener('click',()=>{if(localCompletedPath)window.akisDesktop?.openLocalFile?.(localCompletedPath);});
$('desktopShowFolder')?.addEventListener('click',()=>{if(localCompletedPath)window.akisDesktop?.showLocalFolder?.(localCompletedPath);});
