const $ = id => document.getElementById(id);
const accountMenu = AkisCommon.bindAccountMenu();
function closeAccountMenu(restoreFocus = false) { accountMenu.close(restoreFocus); }
function setButtonLabel(button, text) {
  if (!button) return;
  const label = button.querySelector('.btn-label');
  if (label) { label.textContent = text; return; }
  if (button.firstChild && button.firstChild.nodeType === Node.TEXT_NODE) {
    button.firstChild.textContent = text + ' ';
    return;
  }
  button.textContent = text;
}
let jobId = null, timer = null, inputTimer = null, active = false, generation = 0;
let pollFailures = 0, pollingGeneration;
let sseSource = null, sseLive = false, sseErrorCount = 0, lastCompletedToastId = null, lastSseJobs = null;
let jobQuality = null, registering = false, readyForSelection = false;
let inspectedJob=null,outputMode='video',authVersion=0,addingLinks=false,upgradePending=false,plusUpgradePending=false;
let currentJob=null,currentUrl='',selectedVideoIndex=1,localDownloadId=null,localCompletedPath=null,autoDownloadJobId=null;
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
function isSafeAmbientUrl(url){
  return Boolean(url&&(/^https:\/\//.test(url)||/^api\/jobs\/[a-f0-9]{32}\/items\/\d+\/file\?inline=1$/.test(url)));
}
function setAmbientSource(url){
  const ambient=$('resultAmbient'),pageAmbient=$('pageAmbientImg'),resultBox=$('result');
  if(isSafeAmbientUrl(url)){
    if(ambient){
      if(ambient.getAttribute('src')!==url)ambient.src=url;
      ambient.hidden=false;
    }
    if(pageAmbient){
      if(pageAmbient.getAttribute('src')!==url)pageAmbient.src=url;
      pageAmbient.hidden=false;
    }
    resultBox?.classList.add('has-ambient');
    document.body.classList.add('has-scene-ambient');
  }else{
    if(ambient){
      ambient.hidden=true;
      ambient.removeAttribute('src');
    }
    if(pageAmbient){
      pageAmbient.hidden=true;
      pageAmbient.removeAttribute('src');
    }
    resultBox?.classList.remove('has-ambient');
    document.body.classList.remove('has-scene-ambient');
  }
}
function setResultThumbnail(url){
  const thumb=$('thumbnail');
  if(url&&/^https:\/\//.test(url)){
    if(thumb.getAttribute('src')!==url)thumb.src=url;
    thumb.hidden=false;
    setAmbientSource(url);
  }else{
    thumb.hidden=true;
    setAmbientSource(null);
  }
}
function applyEntryMetadata(entry){
  if(!entry)return;
  $('title').textContent=entry.title||'Video';
  $('duration').textContent=duration(entry.duration);
  setResultThumbnail(entry.thumbnail);
  const audioOnly=entry.audio_only===true;
  $('audioMode').disabled=entry.audio_available===false;
  $('formatControls').hidden=audioOnly||entry.audio_available===false;
  const heading=document.querySelector('#qualitySettings .quality-heading-title');
  if(heading)heading.textContent=audioOnly?'Ses kalitesini seç (MP3)':'Kaliteyi seç';
  if(audioOnly){
    outputMode='audio';
    const audioRadio=document.querySelector('input[name=outputType][value=audio]');
    if(audioRadio)audioRadio.checked=true;
  }else if(entry.audio_available===false&&outputMode==='audio'){
    outputMode='video';
    const videoRadio=document.querySelector('input[name=outputType][value=video]');
    if(videoRadio)videoRadio.checked=true;
  }
  renderQualities(entry.qualities||[]);
}

function formatTrackClock(seconds){
  if(!seconds||!Number.isFinite(seconds))return '';
  const total=Math.round(seconds);
  const m=Math.floor(total/60),s=total%60;
  return m+':'+String(s).padStart(2,'0');
}

function renderSpotifyCollection(job){
  const box=$('spotifyCollection');
  const resCard=$('result');
  if(!box)return;
  const tracks=Array.isArray(job?.spotify_tracks)?job.spotify_tracks:[];
  if(!tracks.length){
    box.hidden=true;box.replaceChildren();
    resCard?.classList.remove('is-spotify-wide','is-spotify-xl');
    return;
  }
  resCard?.classList.toggle('is-spotify-wide',tracks.length>=8);
  resCard?.classList.toggle('is-spotify-xl',tracks.length>=18);
  const MAX_SELECT=100;
  const isVideoCol=Boolean(job?.collection_video_allowed||(job?.collection_platform&&job.collection_platform!=='Spotify'));
  const colPlatform=job?.collection_platform||job?.platform||'Spotify';
  const audioRates=[320,192,128];
  const videoRates=['best',1080,720,480,360];
  const favAudio=Number(typeof favoriteQuality==='function'?favoriteQuality('audio'):0);
  const favVideoRaw=typeof favoriteQuality==='function'?favoriteQuality('video'):'';
  const favVideo=favVideoRaw==='best'?'best':Number(favVideoRaw);
  let chosenMode=isVideoCol&&job?.mode==='video'?'video':'audio';
  let chosenAudioRate=audioRates.includes(favAudio)?favAudio:320;
  let chosenVideoRate=videoRates.includes(favVideo)?favVideo:720;
  let chosenRate=chosenMode==='audio'?chosenAudioRate:chosenVideoRate;
  const selected=new Set(tracks.slice(0,Math.min(tracks.length,5)).map(t=>t.url));
  let filterText='';
  let enqueuing=false;

  box.replaceChildren();
  box.hidden=false;

  const head=document.createElement('div');head.className='spotify-col-head';
  const searchWrap=document.createElement('div');searchWrap.className='spotify-col-search';
  searchWrap.innerHTML='<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>';
  const searchInput=document.createElement('input');
  searchInput.type='search';searchInput.placeholder=isVideoCol?'Video, şarkı veya kanal ara…':'Şarkı veya sanatçı ara…';searchInput.setAttribute('aria-label','Liste içinde ara');
  const searchClear=document.createElement('button');
  searchClear.type='button';searchClear.className='spotify-search-clear';searchClear.hidden=true;
  searchClear.setAttribute('aria-label','Aramayı temizle');
  searchClear.innerHTML='<svg viewBox="0 0 16 16" width="12" height="12" aria-hidden="true"><path d="M4 4l8 8M12 4l-8 8"/></svg>';
  searchClear.addEventListener('click',()=>{searchInput.value='';filterText='';searchClear.hidden=true;renderRows();searchInput.focus();});
  searchWrap.append(searchInput,searchClear);

  const controls=document.createElement('div');controls.className='spotify-col-controls';
  if(isVideoCol){
    const modeWrap=document.createElement('div');modeWrap.className='spotify-rate-pills spotify-mode-pills';modeWrap.setAttribute('role','group');modeWrap.setAttribute('aria-label','Dosya türü');
    const modeButtons=[];
    for(const [mKey,mText] of [['audio','Ses · MP3'],['video','Video · MP4']]){
      const mb=document.createElement('button');mb.type='button';mb.className='spotify-rate-pill';
      mb.textContent=mText;mb.dataset.mode=mKey;
      mb.setAttribute('aria-pressed',String(mKey===chosenMode));
      mb.addEventListener('click',()=>{
        chosenMode=mKey;
        chosenRate=chosenMode==='audio'?chosenAudioRate:chosenVideoRate;
        for(const b of modeButtons)b.setAttribute('aria-pressed',String(b.dataset.mode===chosenMode));
        rebuildRatePills();
        syncFooter();
      });
      modeButtons.push(mb);
      modeWrap.append(mb);
    }
    controls.append(modeWrap);
  }
  const rateWrap=document.createElement('div');rateWrap.className='spotify-rate-pills';rateWrap.setAttribute('role','group');rateWrap.setAttribute('aria-label','Kalite');
  function rebuildRatePills(){
    const choices=chosenMode==='audio'?audioRates:videoRates;
    rateWrap.replaceChildren();
    const btns=[];
    for(const r of choices){
      const b=document.createElement('button');b.type='button';b.className='spotify-rate-pill';
      b.textContent=chosenMode==='audio'?r+' kbps':(r==='best'?'Kaynak':r+'p');
      b.dataset.rate=String(r);
      b.setAttribute('aria-pressed',String(r===chosenRate));
      b.addEventListener('click',()=>{
        if(chosenMode==='audio'){chosenAudioRate=r;chosenRate=r;}
        else{chosenVideoRate=r;chosenRate=r;}
        for(const rb of btns)rb.setAttribute('aria-pressed',String(rb.dataset.rate===String(chosenRate)));
        syncFooter();
      });
      btns.push(b);
      rateWrap.append(b);
    }
  }
  rebuildRatePills();
  const toggleAll=document.createElement('button');toggleAll.type='button';toggleAll.className='quiet spotify-toggle-all';
  controls.append(rateWrap,toggleAll);
  head.append(searchWrap,controls);

  const list=document.createElement('div');list.className='spotify-track-list';
  const emptyNote=document.createElement('p');emptyNote.className='hint spotify-empty-note';emptyNote.hidden=true;emptyNote.textContent='Aramayla eşleşen içerik bulunamadı.';

  const foot=document.createElement('div');foot.className='spotify-col-foot';
  const summary=document.createElement('p');summary.className='hint spotify-col-summary';
  const footActions=document.createElement('div');footActions.className='spotify-foot-actions';
  const addAllBtn=document.createElement('button');addAllBtn.type='button';addAllBtn.className='quiet spotify-add-all-btn';
  const enqueueBtn=document.createElement('button');enqueueBtn.type='button';enqueueBtn.className='button spotify-enqueue-btn';
  footActions.append(addAllBtn,enqueueBtn);
  foot.append(summary,footActions);

  box.append(head,list,emptyNote,foot);

  const trackLabelByUrl=Object.fromEntries(tracks.map(t=>[t.url,(t.artist&&colPlatform==='Spotify')?t.artist+' - '+t.title:t.title]));

  async function queueTracks(urls,triggerBtn,{openSingle=false}={}){
    if(enqueuing||!urls.length)return;
    enqueuing=true;
    if(triggerBtn)triggerBtn.disabled=true;
    addAllBtn.disabled=true;
    enqueueBtn.disabled=true;
    message();
    const rateLabel=chosenMode==='audio'?'MP3 ('+chosenRate+' kbps)':'MP4 ('+(chosenRate==='best'?'Kaynak':chosenRate+'p')+')';
    try{
      if(openSingle&&urls.length===1){
        const trackUrl=urls[0];
        if(jobId){keepMainJob(jobId,currentUrl,currentJob||{status:'inspecting'});}
        clearFilePreview();resetLocalDownloadUi();selectedQuality=null;selectedVideoIndex=1;currentJob=null;currentUrl=trackUrl;
        $('url').value=trackUrl;updateDetectedPlatform();
        if($('spotifyCollection')){$('spotifyCollection').hidden=true;$('spotifyCollection').replaceChildren();}
        $('result')?.classList.remove('is-spotify-wide','is-spotify-xl');
        const token=++generation;jobId=null;clearTimeout(timer);setActive(true);
        arrangeQueue();jobQuality=chosenRate;outputMode=chosenMode;readyForSelection=false;
        $('qualitySettings').hidden=true;$('result').hidden=false;$('video').hidden=true;$('completed').hidden=true;$('busy').hidden=false;
        setProgress();$('statusText').textContent=(chosenMode==='audio'?'MP3':'Video')+' hazırlanıyor…';
        const res=await api('inspect',{url:trackUrl,mode:chosenMode,quality:chosenRate});
        if(token!==generation)return;
        jobId=res.id;autoDownloadJobId=res.id;arrangeQueue();$('cancelButton').disabled=false;
        announce('İçerik doğrudan '+rateLabel+' olarak hazırlanıyor, bitince otomatik indirilecek.');
        poll(token);
        return;
      }
      if(urls.length>=2&&typeof setQueueArchiveName==='function'){
        setQueueArchiveName(job.title||'Oynatma-Listesi');
      }
      const batchPayload={urls:urls.slice(0,MAX_SELECT),mode:chosenMode,quality:chosenRate};
      if(job?.id)batchPayload.collection_id=job.id;
      const result=await api('batch',batchPayload);
      if(result.items.length>=2&&typeof registerAutoZipBatch==='function'){
        registerAutoZipBatch(result.items.map(i=>i.id),job.title||'Oynatma-Listesi');
      }
      if(typeof appendBatchItems==='function'){
        const itemWord=colPlatform==='Spotify'?'Spotify şarkısı':'parça';
        const note=result.items.length>=2
          ?result.items.length+' '+itemWord+' '+rateLabel+' olarak sıraya eklendi. Hazırlama bitince ZIP otomatik indirilecek.'
          :itemWord+' '+rateLabel+' olarak sıraya eklendi.';
        appendBatchItems(result.items,note,chosenMode,trackLabelByUrl);
      }
      if($('downloadList'))$('downloadList').open=true;
      const batchQ=$('batchQueue');
      if(batchQ&&!batchQ.hidden){
        const reduced=window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches;
        batchQ.scrollIntoView({block:'nearest',behavior:reduced?'instant':'smooth'});
      }
    }catch(e){
      message(e.message||'İçerikler sıraya eklenemedi.');
    }finally{
      enqueuing=false;
      if(triggerBtn)triggerBtn.disabled=false;
      syncFooter();
    }
  }

  function filteredTracks(){
    const q=filterText.trim().toLowerCase();
    if(!q)return tracks;
    return tracks.filter(t=>(t.title||'').toLowerCase().includes(q)||(t.artist||'').toLowerCase().includes(q));
  }

  function syncFooter(){
    const count=selected.size;
    const totalShown=tracks.length;
    const totalAll=Number(job.spotify_total||totalShown);
    const capNote=totalAll>totalShown?' · '+totalShown+'/'+totalAll+' parça':'';
    const selectedSecs=tracks.reduce((sum,t)=>selected.has(t.url)?sum+(Number(t.duration)||0):sum,0);
    const estKbps=chosenMode==='audio'?Number(chosenRate):({best:4000,1080:3200,720:1700,480:900,360:450}[chosenRate]||1700);
    const estBytes=selectedSecs>0?Math.round(selectedSecs*estKbps*1000/8):0;
    const estNote=estBytes&&typeof AkisCommon!=='undefined'?(' · ~'+AkisCommon.formatBytes(estBytes)):'';
    const fmtLabel=chosenMode==='audio'?('MP3 '+chosenRate+' kbps'):('MP4 · '+(chosenRate==='best'?'Kaynak':chosenRate+'p'));
    const unitWord=isVideoCol?'öğe':'şarkı';
    summary.textContent=count
      ?count+' '+unitWord+' seçildi · '+fmtLabel+estNote+capNote
      :'Satıra dokunarak seç · '+fmtLabel+capNote;
    const visible=filteredTracks();
    const visibleSelected=visible.filter(t=>selected.has(t.url)).length;
    const allVisibleSelected=visible.length>0&&visibleSelected===Math.min(MAX_SELECT,visible.length);
    const allTracksSelected=count===Math.min(MAX_SELECT,totalShown);
    addAllBtn.hidden=allTracksSelected||totalShown<=1;
    addAllBtn.disabled=enqueuing;
    addAllBtn.textContent='Tümünü ZIP indir ('+Math.min(MAX_SELECT,totalShown)+')';
    enqueueBtn.disabled=enqueuing||count===0;
    enqueueBtn.textContent=count===1
      ?(chosenMode==='audio'?'MP3 indir →':'Videoyu indir →')
      :count>=2
        ?(allTracksSelected?'Tümünü ZIP indir ('+count+') →':'ZIP olarak indir ('+count+') →')
        :(isVideoCol?'Öğe seç':'Şarkı seç');
    toggleAll.textContent=allVisibleSelected?'Seçimi temizle':'Tümünü seç ('+Math.min(MAX_SELECT,visible.length)+')';
  }

  function renderRows(){
    const visible=filteredTracks();
    list.replaceChildren();
    emptyNote.hidden=visible.length>0;
    for(const track of visible){
      const row=document.createElement('div');
      row.className='spotify-track-row'+(selected.has(track.url)?' is-selected':'');

      const checkWrap=document.createElement('label');checkWrap.className='spotify-track-check';
      const cb=document.createElement('input');cb.type='checkbox';cb.className='spotify-check-input';cb.checked=selected.has(track.url);
      cb.setAttribute('aria-label',track.title+' seç');
      const applyToggle=(checked)=>{
        if(checked){
          if(selected.size>=MAX_SELECT){
            cb.checked=false;
            announce('Tek seferde en fazla '+MAX_SELECT+' şarkı seçebilirsin.');
            return;
          }
          selected.add(track.url);
        }else selected.delete(track.url);
        row.classList.toggle('is-selected',cb.checked);
        syncFooter();
      };
      cb.addEventListener('change',()=>applyToggle(cb.checked));
      const checkBox=document.createElement('span');checkBox.className='spotify-check-box';checkBox.setAttribute('aria-hidden','true');
      checkBox.innerHTML='<svg viewBox="0 0 16 16" width="12" height="12"><path d="M3.4 8.3 6.5 11.4 12.6 4.8"/></svg>';
      const num=document.createElement('span');num.className='spotify-track-num';num.textContent=String(track.index).padStart(2,'0');
      checkWrap.append(cb,checkBox,num);

      const copy=document.createElement('div');copy.className='spotify-track-copy';
      const titleBtn=document.createElement('button');titleBtn.type='button';titleBtn.className='spotify-track-title';
      titleBtn.textContent=track.title;titleBtn.title=track.title+' · Tek şarkı olarak aç';
      titleBtn.addEventListener('click',e=>{
        e.stopPropagation();
        $('url').value=track.url;
        updateDetectedPlatform();
        start();
      });
      const artist=document.createElement('span');artist.className='spotify-track-artist';artist.textContent=track.artist||'';
      copy.append(titleBtn,artist);

      const dur=document.createElement('span');dur.className='spotify-track-dur';dur.textContent=formatTrackClock(track.duration);

      const dlBtn=document.createElement('button');dlBtn.type='button';dlBtn.className='quiet spotify-track-dl';
      dlBtn.innerHTML='<svg viewBox="0 0 24 24" width="14" height="14" aria-hidden="true"><path d="M12 4v11m0 0-4-4m4 4 4-4M5 20h14"/></svg>';
      dlBtn.title='Sadece bu şarkıyı indir';
      dlBtn.setAttribute('aria-label',track.title+' · Tekli MP3 indir');
      dlBtn.addEventListener('click',e=>{e.stopPropagation();queueTracks([track.url],dlBtn);});

      row.addEventListener('click',e=>{
        if(e.target.closest('button,label,input,a'))return;
        cb.checked=!cb.checked;
        applyToggle(cb.checked);
      });

      row.append(checkWrap,copy,dur,dlBtn);
      list.append(row);
    }
    syncFooter();
  }

  searchInput.addEventListener('input',()=>{filterText=searchInput.value;searchClear.hidden=!filterText;renderRows();});
  toggleAll.addEventListener('click',()=>{
    const visible=filteredTracks();
    const targetCount=Math.min(MAX_SELECT,visible.length);
    const visSel=visible.filter(t=>selected.has(t.url)).length;
    if(visSel>=targetCount&&targetCount>0){
      for(const t of visible)selected.delete(t.url);
    }else{
      for(const t of visible){
        if(selected.size>=MAX_SELECT)break;
        selected.add(t.url);
      }
    }
    renderRows();
  });
  addAllBtn.addEventListener('click',()=>{
    for(const t of tracks.slice(0,MAX_SELECT))selected.add(t.url);
    renderRows();
    queueTracks(tracks.slice(0,MAX_SELECT).map(t=>t.url),addAllBtn);
  });
  enqueueBtn.addEventListener('click',()=>{
    const picked=[...selected];
    queueTracks(picked,enqueueBtn,{openSingle:picked.length===1});
  });
  renderRows();
}
function renderVideoEntries(job){
  const box=$('videoEntries'),tabs=$('videoEntryTabs'),hint=$('videoEntriesHint'),queueAll=$('queueAllVideosButton');
  if(!box||!tabs)return;
  const entries=Array.isArray(job?.video_entries)?job.video_entries:[];
  if(entries.length<=1){box.hidden=true;tabs.replaceChildren();selectedVideoIndex=job?.selected_video||1;return;}
  if(!entries.some(e=>e.index===selectedVideoIndex))selectedVideoIndex=job.selected_video||entries[0].index||1;
  box.hidden=false;
  hint.textContent='Bu gönderide '+entries.length+' video bulundu';
  if(queueAll){
    queueAll.textContent=entries.length===2?'Diğer videoyu sıraya ekle':'Diğer '+(entries.length-1)+' videoyu sıraya ekle';
    queueAll.hidden=false;
    queueAll.disabled=active;
  }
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
let sharedLinkPending = new URLSearchParams(location.hash.slice(1)).get('url') || '';
let focusQueuePending = location.hash === '#queue';
function extractShareTargetUrl(params) {
  const rawUrl = params.get('url');
  if (rawUrl && supportedLink(rawUrl)) return rawUrl.trim();
  const rawText = params.get('text') || '';
  const m = rawText.match(/https:\/\/[^\s<>"]+/);
  if (m && supportedLink(m[0])) return m[0];
  return '';
}
const ALLOWED_NEXT_PAGES = new Set(['gecmis', 'ayarlar', 'profil']);
const startParams = new URLSearchParams(location.search);
let authRedirectPending = startParams.get('auth') === '1';
const rawNextParam = startParams.get('next');
let nextRedirectPending = rawNextParam && ALLOWED_NEXT_PAGES.has(rawNextParam) ? rawNextParam : '';
const shareTargetUrl = extractShareTargetUrl(startParams);
if (shareTargetUrl && $('url') && !$('url').value) {
  $('url').value = shareTargetUrl;
  if (typeof updateDetectedPlatform === 'function') updateDetectedPlatform();
}
const hadShareQuery = ['url', 'text', 'title'].some(k => startParams.has(k));
if (authRedirectPending) startParams.delete('auth');
if (rawNextParam !== null) startParams.delete('next');
for (const k of ['url', 'text', 'title']) startParams.delete(k);
if (sharedLinkPending || focusQueuePending || authRedirectPending || rawNextParam !== null || hadShareQuery) {
  const nextSearch = startParams.toString();
  const nextHash = (sharedLinkPending || focusQueuePending) ? '' : location.hash;
  history.replaceState(null, '', location.pathname + (nextSearch ? '?' + nextSearch : '') + nextHash);
}
function maybeRedirectNext() {
  if (!nextRedirectPending) return false;
  const target = nextRedirectPending;
  nextRedirectPending = '';
  location.assign(target);
  return true;
}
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
  const requestAuthVersion = authVersion;
  const statusRequest = body === undefined && (path === 'jobs' || /^jobs\/[a-f0-9]{32}$/.test(path));
  const options = body === undefined ? {} : {
    method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify(body),
  };
  if ((statusRequest || path === 'session') && typeof AbortSignal.timeout === 'function') {
    options.signal = AbortSignal.timeout(15000);
  }
  let response;
  try {
    response = await fetch('api/' + path, options);
  } catch (error) {
    if (!statusRequest) throw error;
    throw Object.assign(new Error('Bağlantı kurulamadı. Tekrar dene.'), {retryable: true});
  }
  const result = await AkisCommon.parseJsonSafe(response);
  if (!response.ok) {
    upgradePending=result.upgrade===true;
    plusUpgradePending=result.plus_upgrade===true;
    // A guest 401 must not reopen the home screen or restart queue polling.
    // Responses started before a newer login must not end that new session.
    if(response.status === 401 && path !== 'login' && requestAuthVersion === authVersion && document.body.classList.contains('authenticated')){
      invalidateStatus();showAuth(false);
    }
    const error=new Error(result.error || 'İşlem tamamlanamadı. Tekrar dene.');error.status=response.status;throw error;
  }
  if(path === 'jobs' && result.authenticated === false && requestAuthVersion === authVersion && document.body.classList.contains('authenticated')){
    showAuth(false);
    throw Object.assign(new Error('Oturumun sonlandı. Tekrar giriş yap.'), {status:401});
  }
  return result;
}
function setAuthNotice(text='', state='') {
  const box = $('authNotice');
  if (!box) return;
  box.textContent = text;
  box.dataset.state = text ? state : '';
  box.setAttribute('role', state === 'error' ? 'alert' : 'status');
  box.hidden = !text;
  if (text && state === 'error' && $('login') && !$('login').hidden) {
    const reduced = window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches;
    box.scrollIntoView({ block: 'nearest', behavior: reduced ? 'instant' : 'smooth' });
  }
}
function syncGuestNavState() {
  const loginOpen = $('login') && !$('login').hidden;
  const mode = window.currentAuthMode || (registering ? 'register' : 'login');
  const loginBtn = $('guestLoginNav');
  const regBtn = $('guestRegisterNav');
  if (loginBtn) {
    if (loginOpen && mode !== 'register') loginBtn.setAttribute('aria-current', 'page');
    else loginBtn.removeAttribute('aria-current');
  }
  if (regBtn) {
    if (loginOpen && mode === 'register') regBtn.setAttribute('aria-current', 'page');
    else regBtn.removeAttribute('aria-current');
  }
}
function message(text='') {
  const box=$('message');box.replaceChildren();
  if(!text){box.hidden=true;upgradePending=false;plusUpgradePending=false;return;}
  if($('login')&&!$('login').hidden){
    upgradePending=false;
    plusUpgradePending=false;
    setAuthNotice(text,'error');
    return;
  }
  box.append(document.createTextNode(text));
  if(upgradePending){
    upgradePending=false;
    const action=document.createElement('button');
    action.type='button';action.className='message-action';action.textContent='Kayıt ol';
    action.addEventListener('click',()=>{message();openLoginPanel(true);});
    box.append(' ',action);
  } else if(plusUpgradePending){
    plusUpgradePending=false;
    const action=document.createElement('a');
    action.className='message-action message-action-plus';
    action.href='ayarlar#abonelik';
    action.textContent='Linkten+’a geç (Ücretsiz)';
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
  if (!value) {
    pollFailures = 0;
    $('pollNotice').hidden = true;
  }
  active=value; $('cancelButton').hidden=!value; $('cancelButton').disabled=!jobId; $('result').setAttribute('aria-busy',String(value)); $('inspectButton').disabled=addingLinks; $('url').disabled=false; $('qualitySettings').disabled=value;
}
function reset() { clearFilePreview(); resetLocalDownloadUi(); setResultThumbnail(null); selectedQuality=null; selectedVideoIndex=1; stopAllAudioPreviews();generation++; clearTimeout(timer); clearTimeout(inputTimer); jobId=null; autoDownloadJobId=null; currentJob=null;currentUrl='';jobQuality=null; readyForSelection=false; setActive(false); if($('videoEntries'))$('videoEntries').hidden=true; if($('spotifyCollection')){$('spotifyCollection').hidden=true;$('spotifyCollection').replaceChildren();} $('result')?.classList.remove('is-spotify-wide','is-spotify-xl'); $('qualitySettings').hidden=true; $('result').hidden=true;$('retryButton').hidden=true;announce(''); }
function hasActiveSse() {
  return Boolean(sseSource && sseSource.readyState !== EventSource.CLOSED);
}
function closeJobStream() {
  if (sseSource) {
    try { sseSource.close(); } catch {}
    sseSource = null;
  }
  sseLive = false;
  lastSseJobs = null;
}
function openJobStream() {
  if (typeof EventSource !== 'function') return;
  if (sseSource && sseSource.readyState !== EventSource.CLOSED) return;
  closeJobStream();
  sseErrorCount = 0;
  try {
    const src = new EventSource('api/jobs/stream');
    sseSource = src;
    src.addEventListener('open', () => {
      sseLive = true;
      clearTimeout(timer);
      clearTimeout(batchTimer);
    });
    src.addEventListener('jobs', (event) => {
      let data;
      try { data = JSON.parse(event.data); } catch { return; }
      if (!data || !Array.isArray(data.items)) return;
      sseLive = true;
      sseErrorCount = 0;
      clearTimeout(timer);
      clearTimeout(batchTimer);
      lastSseJobs = data.items;
      statusSnapshot = { at: performance.now(), data };
      if (pollFailures) {
        pollFailures = 0;
        if ($('pollNotice')) $('pollNotice').hidden = true;
        announce('Bağlantı yeniden kuruldu.');
      }
      if (active && jobId) {
        const match = data.items.find((item) => item.id === jobId);
        if (match) applyMainJobState(match, generation, statusRenderVersion);
      }
      if (typeof applyQueueSnapshot === 'function') {
        applyQueueSnapshot(data, batchVersion);
      }
    });
    src.onerror = () => {
      const wasLive = sseLive;
      sseLive = false;
      sseErrorCount++;
      if (src.readyState === EventSource.CLOSED || (!wasLive && sseErrorCount >= 1)) {
        closeJobStream();
      }
      if (active && jobId && !timer) poll(generation);
      if (typeof batchEntries !== 'undefined' && batchEntries.length && !batchTimer && typeof pollBatch === 'function') {
        pollBatch(++batchVersion);
      }
    };
  } catch {
    sseLive = false;
  }
}

function showAuth(authenticated, account = null, initialItems = null) {
  const keepLoginOpen = !authenticated && !$('login').hidden;
  document.documentElement.classList.remove('auth-redirect');
  invalidateStatus();
  closeAccountMenu();
  $('accountMenuToggle').hidden=!authenticated || !account;
  if($('guestAuthActions'))$('guestAuthActions').hidden=authenticated;
  $('homeConnectionAccess').hidden=authenticated;
  if(!authenticated)document.body.removeAttribute('data-home-pending');
  authVersion++;
  document.body.classList.toggle('authenticated', authenticated);
  $('login').hidden=!keepLoginOpen;
  $('panel').hidden=keepLoginOpen;
  syncGuestNavState();
  $('logout').hidden=!authenticated;
  $('historyButton').hidden=!authenticated;
  $('sessionsButton').hidden=!authenticated;
  if(!authenticated){
    AkisCommon.renderAccountMeta(null);
    AkisCommon.renderAvatars(null);
  }else{
    if(account){
      AkisCommon.hydrateAccount(account);
    }else{
      const ver=authVersion;
      api('session').then(res=>{
        if(ver!==authVersion)return;
        if(res.authenticated)AkisCommon.hydrateAccount(res);
        else showAuth(false);
      }).catch(()=>{}).finally(()=>{
        if(ver===authVersion)$('accountMenuToggle').hidden=false;
      });
    }
  }
  const hasInitial = authenticated && Array.isArray(initialItems) && typeof applyQueueSnapshot === 'function';
  if (authenticated) openJobStream();
  else closeJobStream();
  const restored = hasInitial
    ? (applyQueueSnapshot({ items: initialItems, authenticated: true }, ++batchVersion), null)
    : (typeof restoreQueue === 'function' ? restoreQueue(!hasActiveSse()) : null);
  window.dispatchEvent(new CustomEvent('akis:session', {detail:{items:initialItems,queue:restored}}));
  if(!authenticated){
    Promise.resolve(restored).catch(()=>{});
  }else{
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
function sizeLabel(value){return AkisCommon.formatBytes(value,{approx:true,fallback:'Boyut bilinmiyor'});}
function qualityLabel(item){
  if(item.mode==='audio'){
    const fmt=String(item.audio_format||'mp3').toUpperCase();
    return fmt+' · '+(item.quality==='lossless'?'Kayıpsız':item.quality+' kbps');
  }
  return item.quality==='best'?'Kaynak kalitesi':item.quality+'p';
}
function renderPhotoPostChoices(job) {
  const count = Number(job.mixed_photo_count || 1);
  const photoSub = count > 1 ? count + ' fotoğraf · JPG' : 'Tek fotoğraf · JPG';
  const videoSub = job.photo_music ? 'Arkadaki müzikle MP4' : 'Fotoğraftan MP4';
  const makeOption = (title, sub, onPick) => {
    const button = document.createElement('button');
    button.type = 'button';
    button.className = 'quality-option';
    const strong = document.createElement('strong');
    strong.textContent = title;
    const hint = document.createElement('span');
    hint.className = 'quality-size';
    hint.textContent = sub;
    button.append(strong, hint);
    button.addEventListener('click', onPick);
    return button;
  };
  const items = [
    makeOption('Fotoğraf', photoSub, () => preparePhotoPost('photos', count > 1 ? count + ' fotoğraf' : 'Fotoğraf')),
    makeOption('Video · MP4', videoSub, () => {
      outputMode = 'video';
      prepare('best');
    }),
  ];
  if (job.photo_music) {
    items.push(makeOption('Ses · MP3', 'Arkadaki müzik · 320 kbps', () => {
      outputMode = 'audio';
      prepare(320);
    }));
  }
  $('qualityOptions').replaceChildren(...items);
  $('formatControls').hidden = true;
  if ($('qualityHint')) $('qualityHint').textContent = 'Fotoğrafı doğrudan kaydedebilir veya müzikli video olarak indirebilirsin.';
}
async function preparePhotoPost(mode, labelText) {
  if (active || !readyForSelection || !jobId) return;
  const token = generation, selectedId = jobId;
  readyForSelection = false; jobQuality = 'best'; message(); setActive(true);
  $('chosenQuality').textContent = labelText;
  $('busy').hidden = false; $('statusText').textContent = 'Fotoğraflar hazırlanıyor…';
  setProgress();
  try {
    await api('jobs/' + selectedId + '/download', {mode, ...readDownloadOptions($('mainDownloadOptions'))});
    if (token !== generation) return;
    if ($('videoEntries')) $('videoEntries').hidden = true;
    $('qualitySettings').hidden = true; stopAllAudioPreviews();
    announce('Fotoğraflar hazırlanıyor.');
    poll(token);
  } catch (e) {
    if (token !== generation) return;
    readyForSelection = true; setActive(false); $('busy').hidden = true; message(e.message);
  }
}
function qualityTierBadge(height, mode) {
  if (mode === 'audio') return height >= 320 ? 'HQ' : height >= 192 ? 'STD' : 'HAFİF';
  if (height === 'best') return 'MAX';
  if (height >= 2160) return '4K';
  if (height >= 1440) return 'QHD';
  if (height >= 1080) return 'FHD';
  if (height >= 720) return 'HD';
  return '';
}
function renderQualities(values) {
  const source=activeEntrySource(inspectedJob);
  const audioOnly=source?.audio_only===true;
  $('formatControls').hidden=audioOnly||source?.audio_available===false;
  if ($('qualityHint')) $('qualityHint').textContent = audioOnly ? 'Seçtiğin ses kalitesi hemen hazırlanır.' : 'İndirmek istediğin kaliteyi seç.';
  const heights=[...new Set(values.filter(value=>typeof value==='number'))].sort((a,b)=>b-a);
  const audioFmt=document.getElementById('audioFormatSelect')?.value||'mp3';
  const options=outputMode==='audio'?(audioFmt==='flac'?['lossless',320,192,128]:[320,192,128]):['best',...heights];
  $('qualityOptions').replaceChildren(...options.map(height=>{
    const button=document.createElement('button');button.type='button';button.className='quality-option';
    const top=document.createElement('span');top.className='quality-top';
    const name=document.createElement('strong');name.textContent=outputMode==='audio'?(height==='lossless'?'Kayıpsız':height+' kbps'):height==='best'?'Kaynak':height+'p';
    top.append(name);
    button.append(top);
    markFavorite(button,height,outputMode);
    if(!button.classList.contains('favorite-quality')){
      const tier=height==='lossless'?'FLAC':qualityTierBadge(height,outputMode);
      if(tier){const badge=document.createElement('span');badge.className='quality-tier';badge.textContent=tier;top.append(badge);}
    }
    const bytes=height==='best'?source?.best_source_bytes:source?.estimates?.[outputMode]?.[String(height)];
    const estimate=document.createElement('span');estimate.className='quality-size';
    estimate.textContent=bytes?sizeLabel(bytes):height==='lossless'?'Kayıpsız FLAC':'Boyut hesaplanacak';
    button.append(estimate);
    button.setAttribute('aria-pressed',String(selectedQuality===height));
    button.addEventListener('click',()=>selectQuality(height));return button;
  }));
  if(typeof syncPowerOptionVisibility==='function')syncPowerOptionVisibility(outputMode,source||inspectedJob);
}
$('formatControls').addEventListener('change',event=>{if(event.target.name==='outputType'){outputMode=event.target.value;selectedQuality=null;renderQualities(activeEntrySource(inspectedJob)?.qualities||[]);}});
async function prepare(quality) {
  if(active||!readyForSelection||!jobId)return;
  const token=generation, selectedId=jobId;
  readyForSelection=false; jobQuality=quality; message(); setActive(true);
  const extraPower=typeof readPowerDownloadOptions==='function'?readPowerDownloadOptions(outputMode,inspectedJob?.platform):{};
  $('chosenQuality').textContent=qualityLabel({quality,mode:outputMode,audio_format:extraPower.audio_format});
  $('busy').hidden=false; $('statusText').textContent='Video hazırlanıyor…';
  setProgress();
  try {
    const extraVideo=(inspectedJob?.video_entries?.length>1)?{video_index:selectedVideoIndex}:{};
    await api('jobs/'+selectedId+'/download',{quality,mode:outputMode,...extraVideo,...readDownloadOptions($('mainDownloadOptions')),...extraPower});
    if(token!==generation)return;
    if($('videoEntries'))$('videoEntries').hidden=true;
    $('qualitySettings').hidden=true;stopAllAudioPreviews();
    announce('Seçtiğin kalitede video hazırlanıyor.');
    const sseDl=Array.isArray(lastSseJobs)?lastSseJobs.find(item=>item.id===selectedId):null;
    const dlDone=(sseDl&&(sseDl.status==='complete'||sseDl.status==='error'||sseDl.status==='cancelled'))?applyMainJobState(sseDl,token):false;
    if(!dlDone&&!hasActiveSse())poll(token);
  }catch(e){
    if(token!==generation)return;
    readyForSelection=true; setActive(false); $('busy').hidden=true; message(e.message);
  }
}
let codeCountdown = null;
let registerStep = 'details';
let lastSentRegisterEmail = '';

function resetCodeCountdown() {
  if (codeCountdown) {
    clearInterval(codeCountdown);
    codeCountdown = null;
  }
  if ($('sendCodeButton')) {
    $('sendCodeButton').disabled = false;
    $('sendCodeButton').textContent = 'Kod gönder';
  }
  if ($('registerResendCode')) {
    $('registerResendCode').disabled = false;
    $('registerResendCode').textContent = 'Tekrar gönder';
  }
}

function startCodeCountdown(button, seconds = 60) {
  resetCodeCountdown();
  if (!button) return;
  let remaining = seconds;
  button.disabled = true;
  button.textContent = remaining + 's';
  codeCountdown = setInterval(() => {
    remaining--;
    if (remaining <= 0) {
      clearInterval(codeCountdown);
      codeCountdown = null;
      button.disabled = false;
      button.textContent = 'Tekrar gönder';
    } else {
      button.textContent = remaining + 's';
    }
  }, 1000);
}

function setAuthControlsDisabled(disabled) {
  if ($('loginButton')) $('loginButton').disabled = disabled;
  if ($('googleSignInBtn')) $('googleSignInBtn').disabled = disabled;
  if ($('authSwitch')) $('authSwitch').disabled = disabled;
  if ($('authTabLogin')) $('authTabLogin').disabled = disabled;
  if ($('authTabRegister')) $('authTabRegister').disabled = disabled;
}

function applyRegisterView() {
  const isVerify = registering && registerStep === 'verify';
  const emailVal = $('email')?.value.trim() || '';
  if ($('registerVerifyBar')) $('registerVerifyBar').hidden = !isVerify;
  if ($('registerVerifyEmail')) $('registerVerifyEmail').textContent = emailVal;
  if ($('authCapsule')) $('authCapsule').hidden = isVerify;
  if ($('authModeTabs')) $('authModeTabs').hidden = isVerify;
  if ($('authPerks')) $('authPerks').hidden = isVerify;
  if ($('emailGroup')) $('emailGroup').hidden = isVerify;
  if ($('email')) $('email').required = !isVerify;
  if ($('sendCodeButton')) $('sendCodeButton').hidden = true;
  if ($('codeGroup')) $('codeGroup').hidden = !isVerify;
  if ($('authCode')) {
    $('authCode').required = isVerify;
    if (!isVerify) {
      $('authCode').value = '';
      AkisCommon.syncOtpInputs($('loginForm'));
    }
  }
  if ($('codeHint')) $('codeHint').hidden = isVerify;
  if ($('registerResendCode')) $('registerResendCode').hidden = !isVerify;
  if ($('passwordGroup')) $('passwordGroup').hidden = isVerify;
  if ($('password')) {
    $('password').required = !isVerify;
    $('password').autocomplete = 'new-password';
    $('password').minLength = 10;
    $('password').placeholder = 'Şifre (en az 10 karakter)';
  }
  if ($('confirmGroup')) $('confirmGroup').hidden = isVerify;
  if ($('confirmPassword')) $('confirmPassword').required = !isVerify;
  syncRegisterPwMeter('register');
  const oauthSection = document.querySelector('.oauth-section');
  if (oauthSection) oauthSection.hidden = isVerify || !googleClientId;
  $('authTitle').textContent = isVerify ? 'E-postanı doğrula' : 'Hesabını oluştur';
  $('authIntro').textContent = isVerify
    ? 'E-postana gelen 6 haneli kodu gir.'
    : 'Birkaç saniyede ücretsiz katıl.';
  setButtonLabel($('loginButton'), isVerify ? 'Doğrula ve tamamla' : 'Devam et');
}

function authMode(create) {
  let mode = typeof create === 'string' ? create : (create ? 'register' : 'login');
  registering = (mode === 'register');
  registerStep = 'details';
  lastSentRegisterEmail = '';
  window.currentAuthMode = mode;
  $('login').classList.toggle('registering', registering);
  $('login').classList.toggle('forgot-mode', mode === 'forgot');
  if ($('authModeTabs')) $('authModeTabs').hidden = (mode === 'forgot');
  if ($('authTabLogin')) {
    $('authTabLogin').setAttribute('aria-selected', String(mode === 'login'));
    $('authTabLogin').tabIndex = mode === 'login' ? 0 : -1;
  }
  if ($('authTabRegister')) {
    $('authTabRegister').setAttribute('aria-selected', String(mode === 'register'));
    $('authTabRegister').tabIndex = mode === 'register' ? 0 : -1;
  }
  if ($('showcaseTitle')) {
    $('showcaseTitle').innerHTML = mode === 'forgot'
      ? 'Hesabına<br><span>güvenle dön.</span>'
      : (registering
        ? 'Ücretsiz katıl.<br><span>Sınırları genişlet.</span>'
        : 'Tek bağlantı.<br><span>Tüm dosyaların.</span>');
  }
  if ($('showcaseDesc')) {
    $('showcaseDesc').textContent = mode === 'forgot'
      ? 'E-postana gönderilen tek kullanımlık 6 haneli kodla şifreni saniyeler içinde yenile.'
      : (registering
        ? 'Hesabınla 45 dk video, 2 GB dosya kotası, iPhone Kestirmesi ve senkron geçmişe ücretsiz eriş.'
        : 'Video, müzik ve fotoğraf albümlerini reklamsız, orijinal kalitede hazırla; tüm cihazlarından ulaş.');
  }
  if (typeof setAuthQuotaTier === 'function') {
    setAuthQuotaTier(registering ? 'member' : 'member', { animate: registering });
  }
  syncRegisterPwMeter(mode);
  const legalNote = $('login')?.querySelector('.auth-legal');
  if (legalNote) legalNote.hidden = (mode === 'forgot');
  resetCodeCountdown();
  message();
  setAuthNotice();
  $('password').value = '';
  $('confirmPassword').value = '';
  if ($('authCode')) $('authCode').value = '';
  AkisCommon.resetPasswordToggles($('loginForm'));
  AkisCommon.syncOtpInputs($('loginForm'));
  if ($('passwordLabel')) {
    $('passwordLabel').textContent = mode === 'forgot' ? 'Yeni şifre' : 'Şifre';
    const pwToggle = $('loginForm')?.querySelector('button.password-toggle[aria-controls="password"]');
    if (pwToggle) pwToggle.setAttribute('aria-label', $('passwordLabel').textContent + ' görünürlüğü');
  }
  if ($('codeHint')) {
    $('codeHint').hidden = false;
    $('codeHint').textContent = mode === 'forgot' ? 'Şifre sıfırlama için gönderilen 6 haneli kodu gir.' : 'E-postana gelen 6 haneli güvenlik kodunu gir.';
  }
  if (mode === 'register') {
    applyRegisterView();
  } else {
    const isForgot = (mode === 'forgot');
    if ($('registerVerifyBar')) $('registerVerifyBar').hidden = true;
    if ($('authCapsule')) $('authCapsule').hidden = false;
    if ($('emailGroup')) $('emailGroup').hidden = false;
    if ($('email')) $('email').required = true;
    if ($('passwordGroup')) $('passwordGroup').hidden = false;
    if ($('password')) {
      $('password').required = true;
      $('password').placeholder = isForgot ? 'Yeni şifre (en az 10 karakter)' : 'Şifre';
    }
    if ($('registerResendCode')) $('registerResendCode').hidden = true;
    if ($('sendCodeButton')) $('sendCodeButton').hidden = !isForgot;
    if ($('codeGroup')) {
      $('codeGroup').hidden = !isForgot;
      $('authCode').required = isForgot;
      if (!isForgot) $('authCode').value = '';
    }
    $('confirmGroup').hidden = !isForgot; $('confirmPassword').required = isForgot;
    const oauthSection = document.querySelector('.oauth-section');
    if (oauthSection) oauthSection.hidden = isForgot || !googleClientId;
    $('password').autocomplete = isForgot ? 'new-password' : 'current-password';
    $('password').minLength = isForgot ? 10 : 1;
    $('authTitle').textContent = isForgot ? 'Şifreni sıfırla' : 'Linkten’e giriş yap';
    $('authIntro').textContent = isForgot
      ? 'Doğrulama koduyla yeni şifreni belirle.'
      : 'Kaldığın yerden devam et.';
    setButtonLabel($('loginButton'), isForgot ? 'Şifreyi güncelle' : 'Giriş yap');
  }
  const needsConfirm = (mode === 'register' || mode === 'forgot');
  if ($('loginActionsRow')) $('loginActionsRow').hidden = needsConfirm;
  if ($('forgotPasswordBtn')) $('forgotPasswordBtn').hidden = needsConfirm;
  $('rememberGroup').hidden = needsConfirm;
  const switchRow = $('authSwitch')?.parentElement;
  if (switchRow) switchRow.hidden = (mode === 'forgot');
  if ($('forgotBackRow')) $('forgotBackRow').hidden = (mode !== 'forgot');
  if ($('authSwitchHint')) $('authSwitchHint').textContent = registering ? 'Zaten üye misin?' : 'Hesabın yok mu?';
  if ($('authSwitch')) $('authSwitch').textContent = registering ? 'Giriş yap' : 'Üyelik oluştur';
  if ($('googleSignInBtn')) setButtonLabel($('googleSignInBtn'), 'Google ile devam et');
  syncGuestNavState();
}
$('authSwitch')?.addEventListener('click',()=>{authMode(registering ? 'login' : 'register');$('email').focus();});
$('authTabLogin')?.addEventListener('click',()=>{if(window.currentAuthMode!=='login')authMode('login');$('email')?.focus();});
$('authTabRegister')?.addEventListener('click',()=>{if(window.currentAuthMode!=='register')authMode('register');$('email')?.focus();});
$('authModeTabs')?.addEventListener('keydown',event=>{
  if(event.key!=='ArrowLeft'&&event.key!=='ArrowRight')return;
  event.preventDefault();
  const nextRegister = window.currentAuthMode !== 'register';
  authMode(nextRegister ? 'register' : 'login');
  $(nextRegister ? 'authTabRegister' : 'authTabLogin')?.focus();
});
$('forgotPasswordBtn')?.addEventListener('click',()=>{authMode('forgot');$('email').focus();});
$('forgotBack')?.addEventListener('click',()=>{authMode('login');$('email').focus();});
$('registerEditBtn')?.addEventListener('click', () => {
  if (!registering) return;
  registerStep = 'details';
  setAuthNotice();
  applyRegisterView();
  $('email')?.focus();
});

async function sendAuthCode(purpose, button) {
  const email = $('email').value.trim();
  if (!email || !email.includes('@')) {
    setAuthNotice('Lütfen geçerli bir e-posta adresi gir.', 'error');
    $('email').focus();
    return false;
  }
  message(); setAuthNotice();
  if (button) button.disabled = true;
  try {
    const res = await api('auth/send-code', { email, purpose });
    if (purpose === 'register') lastSentRegisterEmail = email.toLowerCase();
    setAuthNotice(res.message || 'Doğrulama kodu e-postana gönderildi.', 'saved');
    startCodeCountdown(button, 60);
    return true;
  } catch (e) {
    setAuthNotice(e.message, 'error');
    if (button && !codeCountdown) button.disabled = false;
    return false;
  }
}

$('sendCodeButton')?.addEventListener('click', async () => {
  const purpose = (window.currentAuthMode === 'forgot') ? 'reset' : 'register';
  if (await sendAuthCode(purpose, $('sendCodeButton'))) $('authCode')?.focus();
});

$('registerResendCode')?.addEventListener('click', async () => {
  if (await sendAuthCode('register', $('registerResendCode'))) $('authCode')?.focus();
});

AkisCommon.attachPasswordToggles('#password, #confirmPassword');
AkisCommon.enhanceOtpInputs('#authCode');

$('loginForm').addEventListener('submit', async event => {
  event.preventDefault();message();setAuthNotice();
  const mode = window.currentAuthMode || (registering ? 'register' : 'login');
  const email = $('email').value.trim();
  const password = $('password').value;

  if (mode === 'register' && registerStep === 'details') {
    if (password.length < 10) {
      setAuthNotice('Şifre en az 10 karakter olmalı.', 'error');
      $('password').focus();
      return;
    }
    if (password !== $('confirmPassword').value) {
      setAuthNotice('Şifreler eşleşmiyor. Tekrar kontrol et.', 'error');
      $('confirmPassword').focus();
      return;
    }
    if (codeCountdown && lastSentRegisterEmail === email.toLowerCase()) {
      registerStep = 'verify';
      applyRegisterView();
      $('authCode')?.focus();
      return;
    }
    AkisCommon.resetPasswordToggles($('loginForm'));
    setAuthControlsDisabled(true);
    setButtonLabel($('loginButton'), 'Kod gönderiliyor…');
    try {
      const sent = await sendAuthCode('register', $('registerResendCode'));
      if (sent) {
        registerStep = 'verify';
        applyRegisterView();
        $('authCode')?.focus();
      } else {
        setButtonLabel($('loginButton'), 'Devam et');
      }
    } finally {
      setAuthControlsDisabled(false);
    }
    return;
  }

  if (mode === 'forgot' && password !== $('confirmPassword').value) {
    setAuthNotice('Şifreler eşleşmiyor. Tekrar kontrol et.', 'error');
    $('confirmPassword').focus();
    return;
  }
  const code = $('authCode')?.value.trim() || '';
  if ((mode === 'register' || mode === 'forgot') && !/^\d{6}$/.test(code)) {
    setAuthNotice('Lütfen e-postana gelen 6 haneli doğrulama kodunu gir.', 'error');
    $('authCode').focus();
    return;
  }
  AkisCommon.resetPasswordToggles($('loginForm'));
  setAuthControlsDisabled(true);
  if ($('sendCodeButton')) $('sendCodeButton').disabled = true;
  try {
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
    AkisCommon.resetPasswordToggles($('loginForm'));
    AkisCommon.syncOtpInputs($('loginForm'));
    if (mode === 'register' && result.authenticated) {
      resetCodeCountdown();
      registerStep = 'details';
      lastSentRegisterEmail = '';
      setAuthNotice();
      if (maybeRedirectNext()) return;
      showAuth(true);
      $('login').hidden = true;
      $('panel').hidden = false;
      syncGuestNavState();
      announce(result.message || 'Hesabın oluşturuldu ve giriş yapıldı.');
      $('url').focus();
    } else if (mode === 'register' || mode === 'forgot') {
      authMode('login');
      setAuthNotice(result.message, 'saved');
    } else {
      resetCodeCountdown();
      setAuthNotice();
      if (maybeRedirectNext()) return;
      showAuth(true);
      $('login').hidden = true;
      $('panel').hidden = false;
      syncGuestNavState();
      $('url').focus();
    }
  } catch (e) {
    setAuthNotice(e.message, 'error');
  } finally {
    setAuthControlsDisabled(false);
    if ($('sendCodeButton') && !codeCountdown) $('sendCodeButton').disabled = false;
  }
});
$('logout').addEventListener('click', async()=>{try{await api('logout',{});showAuth(false);}catch(e){message(e.message);}});
function openLoginPanel(create=false, noticeText=''){
  stopAllAudioPreviews();
  document.documentElement.classList.remove('auth-redirect');
  authMode(create);
  if (noticeText) setAuthNotice(noticeText);
  $('panel').hidden=true;
  $('login').hidden=false;
  syncGuestNavState();
  window.scrollTo({top:0,behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth'});
  $('email').focus({preventScroll:true});
  if (googleClientId) ensureGoogleScript();
}
function closeLoginPanel(){
  resetCodeCountdown();
  message();
  setAuthNotice();
  $('password').value='';$('confirmPassword').value='';
  if ($('authCode')) $('authCode').value = '';
  AkisCommon.resetPasswordToggles($('loginForm'));
  AkisCommon.syncOtpInputs($('loginForm'));
  $('login').hidden=true;
  $('panel').hidden=false;
  syncGuestNavState();
  $('url').focus();
}
$('authBack')?.addEventListener('click',()=>closeLoginPanel());
$('guestLoginNav')?.addEventListener('click',()=>openLoginPanel(false));
$('guestRegisterNav')?.addEventListener('click',()=>openLoginPanel(true));
for (const trigger of [$('guestLoginNav'), $('guestRegisterNav')]) {
  trigger?.addEventListener('pointerenter', () => { if (googleClientId) ensureGoogleScript(); }, { passive: true });
  trigger?.addEventListener('focus', () => { if (googleClientId) ensureGoogleScript(); }, { passive: true });
}
function supportedLink(value) {
  if (window.LinktenPlatforms?.supportedLink) return window.LinktenPlatforms.supportedLink(value);
  try {
    const trimmed=String(value||'').trim();
    if(!trimmed||trimmed.length>2048)return false;
    const u=new URL(trimmed), host=u.hostname.toLowerCase(), path=u.pathname.replace(/\/+$/,'');
    if(u.protocol!=='https:'||u.username||u.password||(u.port&&u.port!=='443'))return false;
    if(host==='youtu.be')return /^\/[\w-]{11}$/.test(path);
    if(['youtube.com','www.youtube.com','m.youtube.com','music.youtube.com'].includes(host))return (path==='/watch'&&/^[\w-]{11}$/.test(u.searchParams.get('v')||''))||/^\/(shorts|embed)\/[\w-]{11}$/.test(path)||(path==='/playlist'&&/^(?!WL$|LL$)[\w-]{10,120}$/.test(u.searchParams.get('list')||''));
    return false;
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
  if(!supportedLink(url)){
    message('Geçerli, herkese açık ve desteklenen bir HTTPS bağlantısı gir.');
    $('url').focus();
    return;
  }
  if(url===currentUrl&&(active||readyForSelection||currentJob?.status==='complete'))return;
  if(jobId){keepMainJob(jobId,currentUrl,currentJob||{status:'inspecting'});}
  clearFilePreview();resetLocalDownloadUi();selectedQuality=null;selectedVideoIndex=1;currentJob=null;currentUrl=url;
  $('fileOptions').open=false;
  $('retryButton').hidden=true;$('transferDetails').textContent='';
  if($('videoEntries'))$('videoEntries').hidden=true;
  if($('spotifyCollection')){$('spotifyCollection').hidden=true;$('spotifyCollection').replaceChildren();}
  $('result')?.classList.remove('is-spotify-wide','is-spotify-xl');
  const token=++generation;jobId=null; autoDownloadJobId=null; message(); clearTimeout(timer); setActive(true);
  arrangeQueue();
  jobQuality=null; readyForSelection=false; $('qualitySettings').hidden=true;
  $('result').hidden=false; $('video').hidden=true; $('completed').hidden=true; $('busy').hidden=false;
  setProgress(); $('statusText').textContent='Video bilgileri alınıyor…';
  try {const result=await api('inspect',automaticBest?{url,quality:'best',mode:'video',include_photos:true}:{url,include_photos:true,photo_choice:true}); if(token!==generation)return; jobId=result.id;arrangeQueue();$('cancelButton').disabled=false; const sseMatch=Array.isArray(lastSseJobs)?lastSseJobs.find(item=>item.id===jobId):null; const finished=sseMatch?applyMainJobState(sseMatch,token):false; if(!finished&&!hasActiveSse())poll(token);}
  catch(e){if(token===generation){message(e.message);$('busy').hidden=true;$('result').hidden=true;setActive(false);announce('Video hazırlanamadı.');}}
}
function duration(seconds){if(!seconds)return '';const total=Math.round(seconds);return `${Math.floor(total/60)} dk ${total%60} sn`;}
function transferDetails(job){
  const phase={match:'Ses kaynağı eşleştiriliyor',download:'İndiriliyor',merge:'Ses ve video birleştiriliyor',convert:'Dosya dönüştürülüyor',verify:'Dosya kontrol ediliyor',retry:'Bağlantı kesildi · otomatik yeniden deneniyor'}[job.phase];
  const parts=phase?[phase]:[];
  const downloaded=AkisCommon.formatBytes(job.downloaded_bytes);
  const total=AkisCommon.formatBytes(job.total_bytes);
  if(downloaded)parts.push(total?downloaded+' / '+total:downloaded);
  const speed=AkisCommon.formatBytes(job.speed);
  if(speed)parts.push(speed+'/sn');
  if(job.eta&&job.phase==='download')parts.push('yaklaşık '+duration(job.eta)+' kaldı');
  return parts.join(' · ');
}
function renderSpotifySource(job) {
  const row = $('spotifySource');
  const link = row.querySelector('a');
  const source = job.spotify_source;
  row.hidden = job.platform !== 'Spotify' || !/^https:\/\/www\.youtube\.com\/watch\?v=[A-Za-z0-9_-]{11}$/.test(source?.url || '');
  if (row.hidden) {
    link.removeAttribute('href');
    link.textContent = '';
  } else {
    link.href = source.url;
    link.textContent = source.title || 'Eşleşen kaydı aç';
  }
}
function applyMainJobState(job, token){
  if(token!==generation||!job)return true;
  currentJob=job;
  $('retryButton').hidden=!['error','cancelled'].includes(job.status);
  if($('desktopFallbackButton'))$('desktopFallbackButton').hidden=!canDesktopFallback(job);
  $('transferDetails').textContent=transferDetails(job);
  renderSpotifySource(job);
  if(job.title){
    $('video').hidden=false; $('title').textContent=job.title;
    if(typeof setPlatformBadge==='function')setPlatformBadge($('platform'),job.platform,job.url||currentUrl);
    else $('platform').textContent=job.platform||'';
    document.querySelector('#video .video-layout')?.classList.toggle('is-square-cover',job.platform==='Spotify');
    const isCol=job.spotify_kind==='playlist'||job.spotify_kind==='album';
    const colPlatform=job.collection_platform||job.platform||'Spotify';
    let colInfo=duration(job.duration);
    if(isCol){
      const owner=(job.spotify_owner||'').trim();
      const showOwner=owner&&owner.toLowerCase()!=='spotify'&&owner.toLowerCase()!==colPlatform.toLowerCase();
      const colTracks=job.spotify_tracks||[];
      const totalDur=colTracks.reduce((s,t)=>s+(Number(t.duration)||0),0);
      const durText=totalDur>=3600?Math.floor(totalDur/3600)+' sa '+Math.round((totalDur%3600)/60)+' dk':totalDur>0?Math.round(totalDur/60)+' dk':'';
      const unitWord=colPlatform==='Spotify'?'şarkı':'öğe';
      colInfo=[job.spotify_kind==='album'?'Albüm':'Çalma listesi',showOwner?owner:'',((job.spotify_total||colTracks.length)+' '+unitWord),durText].filter(Boolean).join(' · ');
    }
    $('duration').textContent=colInfo;
    setResultThumbnail(job.thumbnail);
  }
  if(job.quality!==undefined&&job.quality!==null){
    $('chosenQuality').textContent=qualityLabel(job);
  }else{$('chosenQuality').textContent='';}
  if(job.status==='ready'&&!job.auto_prepare){
    resetLocalDownloadUi();
    selectedQuality=null;inspectedJob=job;selectedVideoIndex=job.selected_video||1;
    if(job.spotify_kind==='playlist'||job.spotify_kind==='album'){
      if($('videoEntries'))$('videoEntries').hidden=true;
      $('qualitySettings').hidden=true;
      renderSpotifyCollection(job);
      readyForSelection=true;setActive(false);$('busy').hidden=true;
      const listPlat=job.collection_platform||job.platform||'Spotify';
      announce((listPlat==='Spotify'?'Spotify listesi':listPlat+' çalma listesi')+' yüklendi. İndirmek istediğin içerikleri seç.');
      return true;
    }
    if($('spotifyCollection')){$('spotifyCollection').hidden=true;$('spotifyCollection').replaceChildren();}
    $('result')?.classList.remove('is-spotify-wide','is-spotify-xl');
    outputMode=job.audio_only?'audio':preferredMode(activeEntrySource(job));document.querySelector('input[name=outputType][value='+outputMode+']').checked=true;
    showMainDownloadOptions(job);
    if(job.photo_post){
      if($('videoEntries'))$('videoEntries').hidden=true;
      renderPhotoPostChoices(job);
    }else{
      renderVideoEntries(job);
      applyEntryMetadata(activeEntrySource(job));
    }
    if(typeof configurePowerOptions==='function')configurePowerOptions(job,outputMode);
    readyForSelection=true; setActive(false); $('busy').hidden=true; $('qualitySettings').hidden=false;
    if($('queueAllVideosButton'))$('queueAllVideosButton').disabled=false;
    announce(job.photo_post?'Fotoğraf veya video seçeneğini seç.':job.audio_only?'Ses kalitesini seç.':'Kaliteler bulundu. Kaliteyi seç; dosya hazır olduğunda indirme düğmesi görünecek.');
    return true;
  } else if(job.status==='complete'){
    resetLocalDownloadUi();
    if($('videoEntries'))$('videoEntries').hidden=true;
    $('busy').hidden=true; $('completed').hidden=false; setActive(false);
    renderCompletedMedia(job);$('file').href='api/jobs/'+jobId+'/file';
    const completedSize=AkisCommon.formatBytes(job.size);
    const completedKind=job.media_type==='image'?job.image_count+' fotoğraf':job.mode==='audio'?String(job.audio_format||'mp3').toUpperCase():'MP4';
    $('size').textContent=[completedSize,completedKind].filter(Boolean).join(' · ');
    if(lastCompletedToastId!==jobId){
      lastCompletedToastId=jobId;
      window.AkisCommon?.toast?.('Dosyan hazır',job.title||'Dosyanı hemen indirebilirsin.');
    }
    if(autoDownloadJobId&&autoDownloadJobId===jobId){
      autoDownloadJobId=null;
      if(typeof triggerAutoDownload==='function')triggerAutoDownload('api/jobs/'+jobId+'/file');
      announce('Dosya hazır, indirme başlatıldı.');
    }else{
      announce('Video hazır. Dosyayı indirebilirsin.');
    }
    return true;
  } else if(job.status==='cancelled'){
    if($('videoEntries'))$('videoEntries').hidden=true;
    $('busy').hidden=true;setActive(false);$('chosenQuality').textContent='İşlem iptal edildi.';announce('İşlem iptal edildi.');return true;
  } else if(job.status==='error'){
    if($('videoEntries'))$('videoEntries').hidden=true;
    $('busy').hidden=true; setActive(false); if(job.upgrade)upgradePending=true; message(job.error); announce('Video hazırlanamadı.'); return true;
  } else {
    if($('videoEntries'))$('videoEntries').hidden=true;
    $('statusText').textContent=job.status==='cancelling'?'İptal ediliyor…':job.status==='queued'?'Sırada bekliyor…':job.status==='inspecting'?'Video bilgileri alınıyor…':'Video hazırlanıyor…';
    setProgress(job.status==='downloading'?job.progress:null);
    return false;
  }
}
async function poll(token){
  if(token!==generation||!jobId)return;
  const notice = $('pollNotice');
  if (pollingGeneration !== token) {
    pollingGeneration = token;
    pollFailures = 0;
    notice.hidden = true;
  }
  clearTimeout(timer);
  const renderVersion=++statusRenderVersion;
  try {
    const job=await api('jobs/'+jobId); if(token!==generation||renderVersion!==statusRenderVersion)return;
    if (pollFailures) announce('Bağlantı yeniden kuruldu.');
    pollFailures = 0;
    notice.hidden = true;
    const finished = applyMainJobState(job, token);
    if(finished) return;
    if(!hasActiveSse()) timer=setTimeout(()=>poll(token),document.hidden?5000:job.status==='inspecting'?750:1000);
  }catch(e){
    if(token!==generation||renderVersion!==statusRenderVersion)return;
    if(e.retryable || e.status===408 || e.status===429 || e.status>=500){
      if(!pollFailures) announce(notice.textContent);
      pollFailures = Math.min(pollFailures + 1, 5);
      notice.hidden = false;
      timer = setTimeout(()=>poll(token), Math.min(1000 * 2 ** (pollFailures - 1), 15000));
      return;
    }
    message(e.message);setActive(false);$('busy').hidden=true;
    if($('video').hidden&&$('retryButton').hidden&&(!$('desktopFallbackButton')||$('desktopFallbackButton').hidden))$('result').hidden=true;
  }
}
window.addEventListener('online',()=>{
  if(document.body.classList.contains('authenticated'))openJobStream();
  if(active&&jobId&&pollFailures&&!sseLive){invalidateStatus();poll(generation);}
});
window.addEventListener('pagehide', closeJobStream);
window.addEventListener('beforeunload', closeJobStream);
document.addEventListener('visibilitychange',()=>{
  if(!document.hidden&&!$('panel').hidden&&!hasActiveSse()){
    invalidateStatus();
    if(active&&jobId)poll(generation);
    if(typeof restoreQueue==='function')restoreQueue(false);
  }
});
$('thumbnail').addEventListener('error',()=>setResultThumbnail(null));
$('resultAmbient')?.addEventListener('error',()=>setAmbientSource(null));
$('pageAmbientImg')?.addEventListener('error',()=>{const el=$('pageAmbientImg');if(el){el.hidden=true;el.removeAttribute('src');}document.body.classList.remove('has-scene-ambient');});
let googleClientId = null;
let googleInitializedId = null;
let googleTokenClient = null;
let googleScriptPromise = null;
function resetGoogleButtonState() {
  setAuthControlsDisabled(false);
  if ($('googleSignInBtn')) setButtonLabel($('googleSignInBtn'), 'Google ile devam et');
}
function ensureGoogleScript() {
  if (!googleClientId || document.body.classList.contains('authenticated')) return Promise.resolve();
  if (window.google?.accounts?.oauth2) {
    initGoogleAuth(googleClientId);
    return Promise.resolve();
  }
  if (googleScriptPromise) return googleScriptPromise;
  const existing = document.querySelector('script[src="https://accounts.google.com/gsi/client"]');
  if (existing) {
    googleScriptPromise = new Promise(resolve => {
      existing.addEventListener('load', () => {
        if (!document.body.classList.contains('authenticated') && googleClientId) initGoogleAuth(googleClientId);
        resolve();
      }, { once: true });
      existing.addEventListener('error', () => { googleScriptPromise = null; resolve(); }, { once: true });
    });
    return googleScriptPromise;
  }
  googleScriptPromise = new Promise(resolve => {
    const script = document.createElement('script');
    script.src = 'https://accounts.google.com/gsi/client';
    script.async = true;
    script.defer = true;
    script.addEventListener('load', () => {
      if (!document.body.classList.contains('authenticated') && googleClientId) initGoogleAuth(googleClientId);
      resolve();
    }, { once: true });
    script.addEventListener('error', () => {
      googleScriptPromise = null;
      script.remove();
      resolve();
    }, { once: true });
    document.head.append(script);
  });
  return googleScriptPromise;
}
function initGoogleAuth(clientId) {
  if (!clientId || !window.google?.accounts?.oauth2) return;
  try {
    if (googleInitializedId !== clientId || !googleTokenClient) {
      googleTokenClient = google.accounts.oauth2.initTokenClient({
        client_id: clientId,
        scope: 'openid email profile',
        callback: async response => {
          if (!response || response.error) {
            resetGoogleButtonState();
            if (response?.error && response.error !== 'access_denied') {
              setAuthNotice('Google oturumu tamamlanamadı. Tekrar dene.', 'error');
            }
            return;
          }
          message(); setAuthNotice();
          setButtonLabel($('googleSignInBtn'), 'Doğrulanıyor…');
          try {
            await api('auth/google', { access_token: response.access_token });
            resetCodeCountdown();
            setAuthNotice();
            if (maybeRedirectNext()) return;
            showAuth(true);
            $('login').hidden = true;
            $('panel').hidden = false;
            syncGuestNavState();
            $('url').focus();
          } catch (e) {
            setAuthNotice(e.message || 'Google ile giriş başarısız oldu.', 'error');
          } finally {
            resetGoogleButtonState();
          }
        },
        error_callback: err => {
          resetGoogleButtonState();
          if (err?.type === 'popup_failed_to_open') {
            setAuthNotice('Tarayıcı açılır pencereyi engelledi. İzin verip tekrar dene.', 'error');
          }
        }
      });
      googleInitializedId = clientId;
    }
  } catch (e) {
    console.warn('Google Auth init error:', e);
  }
}
$('googleSignInBtn')?.addEventListener('click', async () => {
  if (!googleClientId) return;
  message();
  setAuthNotice();
  if (window.akisDesktop?.isDesktop && typeof window.akisDesktop.startGoogleAuth === 'function') {
    setAuthControlsDisabled(true);
    setButtonLabel($('googleSignInBtn'), 'Tarayıcıda Google bekleniyor…');
    try {
      const authResult = await window.akisDesktop.startGoogleAuth();
      if (!authResult || !authResult.ok || (!authResult.credential && !authResult.access_token)) {
        if (authResult?.error && !authResult?.cancelled) {
          setAuthNotice(authResult.error, 'error');
        }
        return;
      }
      setButtonLabel($('googleSignInBtn'), 'Doğrulanıyor…');
      const payload = authResult.credential
        ? { credential: authResult.credential }
        : { access_token: authResult.access_token };
      await api('auth/google', payload);
      resetCodeCountdown();
      setAuthNotice();
      if (maybeRedirectNext()) return;
      showAuth(true);
      $('login').hidden = true;
      $('panel').hidden = false;
      syncGuestNavState();
      $('url').focus();
    } catch (e) {
      setAuthNotice(e.message || 'Google ile giriş başarısız oldu.', 'error');
    } finally {
      resetGoogleButtonState();
    }
    return;
  }
  if (googleTokenClient) {
    setAuthControlsDisabled(true);
    setButtonLabel($('googleSignInBtn'), 'Google bekleniyor…');
    googleTokenClient.requestAccessToken({ prompt: 'select_account' });
    return;
  }
  setAuthControlsDisabled(true);
  setButtonLabel($('googleSignInBtn'), 'Hazırlanıyor…');
  await ensureGoogleScript();
  if (googleTokenClient) {
    setButtonLabel($('googleSignInBtn'), 'Google bekleniyor…');
    googleTokenClient.requestAccessToken({ prompt: 'select_account' });
  } else {
    resetGoogleButtonState();
    setAuthNotice('Google servisine bağlanılamadı. Sayfayı yenileyip tekrar dene.', 'error');
  }
});
function applyInitialSession(result, items = null) {
  googleClientId = result.google_client_id || null;
  const oauthSection = document.querySelector('.oauth-section');
  if (oauthSection && !googleClientId) oauthSection.hidden = true;
  if (result.authenticated && maybeRedirectNext()) return;
  showAuth(Boolean(result.authenticated), result.authenticated ? result : null, items);
  if (!result.authenticated) {
    if (authRedirectPending) {
      authRedirectPending = false;
      openLoginPanel(false, 'Bu sayfaya erişmek için hesabına giriş yap veya ücretsiz kayıt ol.');
    } else if (googleClientId && !$('login').hidden) {
      ensureGoogleScript();
    }
  } else {
    authRedirectPending = false;
  }
}
const homeDataElement = $('akisHomeData');
let initialHomeData;
if (homeDataElement) {
  try { initialHomeData = JSON.parse(homeDataElement.textContent); } catch {}
  homeDataElement.remove();
}
if (initialHomeData?.account?.authenticated && Array.isArray(initialHomeData.items)) {
  document.addEventListener('DOMContentLoaded', () => {
    applyInitialSession(initialHomeData.account, initialHomeData.items);
    initialHomeData = null;
  }, {once:true});
} else {
  api('session').then(result => applyInitialSession(result)).catch(() => {
  showAuth(false);
  if (authRedirectPending) {
    authRedirectPending = false;
    openLoginPanel(false, 'Bu sayfaya erişmek için hesabına giriş yap veya ücretsiz kayıt ol.');
  }
  message(navigator.onLine ? 'Panele erişilemiyor. Sayfayı yenile.' : 'Giriş yapmak için internet bağlantısı gerekiyor.');
  });
}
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
  const existingIndexes=new Set(
    (typeof batchEntries!=='undefined'?batchEntries:[])
      .filter(entry=>entry.url===currentUrl&&!['cancelled','cancelling','error'].includes(entry.job?.status))
      .map(entry=>Number(entry.job?.selected_video||entry.videoIndex||1))
  );
  const remaining=entries.filter(item=>item.index!==selectedVideoIndex&&!existingIndexes.has(Number(item.index)));
  if(!remaining.length){
    announce('Diğer videolar zaten indirme listesinde.');
    if($('downloadList'))$('downloadList').open=true;
    return;
  }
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
    if(!$('platform').textContent&&result.platform){
      if(typeof setPlatformBadge==='function')setPlatformBadge($('platform'),result.platform,currentUrl);
      else $('platform').textContent=result.platform;
    }
    $('chosenQuality').textContent=(outputMode==='audio'?'MP3':'MP4')+' · Yerel indirme';
    $('file').hidden=true;$('previewFile').hidden=true;
    if($('desktopCompletedActions'))$('desktopCompletedActions').hidden=!localCompletedPath;
    const localSize=AkisCommon.formatBytes(result.size);
    $('size').textContent=(localSize?localSize+' · ':'')+'Bilgisayarına kaydedildi.';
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

function syncRegisterPwMeter(mode) {
  const meter = $('registerPwMeter');
  if (!meter) return;
  const activeMode = mode || window.currentAuthMode || (registering ? 'register' : 'login');
  const show = (activeMode === 'register' && registerStep !== 'verify') || activeMode === 'forgot';
  meter.hidden = !show;
  if (!show) return;
  const len = ($('password')?.value || '').length;
  const step = len === 0 ? 0 : (len < 4 ? 1 : (len < 7 ? 2 : (len < 10 ? 3 : 4)));
  const pct = Math.min(100, Math.round((len / 10) * 100));
  meter.dataset.step = String(step);
  if ($('registerPwFill')) $('registerPwFill').style.width = pct + '%';
  const ready = len >= 10;
  meter.classList.toggle('is-ready', ready);
  if ($('registerPwLabel')) {
    $('registerPwLabel').textContent = ready ? '10+ karakter ✓' : `${len}/10 karakter`;
  }
}
$('password')?.addEventListener('input', () => syncRegisterPwMeter());

/* NumberFlow-style rolling digit odometer & auth craft interactions */
const AUTH_QUOTA_TIERS = {
  guest: {
    duration: { value: '15', unit: 'dk' },
    file: { value: '300', unit: 'MB' },
    space: { value: '300', unit: 'MB' },
    caption: '1 eşzamanlı işlem · Hesap açmadan hızlı deneme; indirme geçmişi, kestirme ve eklenti kapalı.',
  },
  member: {
    duration: { value: '45', unit: 'dk' },
    file: { value: '2', unit: 'GB' },
    space: { value: '8', unit: 'GB' },
    caption: '4 eşzamanlı ve saatte 60 işlem; iPhone Kestirmesi v16, Chrome eklentisi ve senkron geçmiş dahil.',
  },
  plus: {
    duration: { value: '45', unit: 'dk' },
    file: { value: '2', unit: 'GB' },
    space: { value: '20', unit: 'GB' },
    caption: '12 eşzamanlı ve saatte 200 işlem, 20 GB alan, Linkten+ rozeti, profil kartı ve iris ambiyansı (ücretsiz).',
  },
};

function renderNumberFlowValue(el, nextStr, { animate = true } = {}) {
  if (!el) return;
  const digits = String(nextStr).split('');
  const prevStr = String(el.dataset.value || '');
  el.dataset.value = String(nextStr);
  const reduced = !animate || window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches;
  const existingSlots = Array.from(el.querySelectorAll('.nf-slot'));
  const canReuse = existingSlots.length === digits.length && existingSlots.every(s => s.querySelector('.nf-reel'));
  if (!canReuse) {
    el.replaceChildren();
    const sr = document.createElement('span');
    sr.className = 'sr-only nf-sr';
    sr.textContent = String(nextStr);
    el.append(sr);
    digits.forEach((ch, idx) => {
      const slot = document.createElement('span');
      slot.className = 'nf-slot';
      slot.setAttribute('aria-hidden', 'true');
      const reel = document.createElement('span');
      reel.className = 'nf-reel';
      for (let d = 0; d <= 9; d++) {
        const cell = document.createElement('span');
        cell.textContent = String(d);
        reel.append(cell);
      }
      const targetDigit = /^\d$/.test(ch) ? Number(ch) : 0;
      const startDigit = (!reduced && prevStr) ? ((targetDigit + 7) % 10) : targetDigit;
      reel.style.setProperty('--digit', String(startDigit));
      slot.append(reel);
      el.append(slot);
      if (!reduced && startDigit !== targetDigit) {
        requestAnimationFrame(() => {
          reel.style.transitionDelay = (idx * 35) + 'ms';
          reel.style.setProperty('--digit', String(targetDigit));
        });
      }
    });
    return;
  }
  const sr = el.querySelector('.nf-sr');
  if (sr) sr.textContent = String(nextStr);
  digits.forEach((ch, idx) => {
    const reel = existingSlots[idx].querySelector('.nf-reel');
    if (!reel) return;
    reel.style.transitionDelay = reduced ? '0ms' : (idx * 35) + 'ms';
    reel.style.setProperty('--digit', /^\d$/.test(ch) ? ch : '0');
  });
}

let activeAuthQuotaTier = 'member';
function setAuthQuotaTier(tier, { animate = true } = {}) {
  const deck = $('authQuotaDeck');
  if (!deck) return;
  const next = tier === 'guest' || tier === 'plus' ? tier : 'member';
  const changed = next !== activeAuthQuotaTier;
  activeAuthQuotaTier = next;
  deck.dataset.tier = next;
  const spec = AUTH_QUOTA_TIERS[next];
  const buttons = {
    guest: $('quotaTierGuest'),
    member: $('quotaTierMember'),
    plus: $('quotaTierPlus'),
  };
  for (const [key, btn] of Object.entries(buttons)) {
    if (!btn) continue;
    btn.setAttribute('aria-selected', String(next === key));
    btn.tabIndex = next === key ? 0 : -1;
  }
  for (const key of ['duration', 'file', 'space']) {
    const valEl = deck.querySelector(`[data-nf-metric="${key}"]`);
    const unitEl = deck.querySelector(`[data-nf-unit="${key}"]`);
    renderNumberFlowValue(valEl, spec[key].value, { animate: animate && changed });
    if (unitEl) unitEl.textContent = spec[key].unit;
  }
  if ($('authQuotaCaption')) $('authQuotaCaption').textContent = spec.caption;
}

$('quotaTierGuest')?.addEventListener('click', () => setAuthQuotaTier('guest', { animate: true }));
$('quotaTierMember')?.addEventListener('click', () => setAuthQuotaTier('member', { animate: true }));
$('quotaTierPlus')?.addEventListener('click', () => setAuthQuotaTier('plus', { animate: true }));
$('authQuotaDeck')?.querySelector('.auth-tier-switch')?.addEventListener('keydown', (event) => {
  if (event.key !== 'ArrowLeft' && event.key !== 'ArrowRight') return;
  event.preventDefault();
  const order = ['guest', 'member', 'plus'];
  const idx = order.indexOf(activeAuthQuotaTier);
  const next = order[(idx + (event.key === 'ArrowRight' ? 1 : -1) + order.length) % order.length];
  setAuthQuotaTier(next, { animate: true });
  $(next === 'guest' ? 'quotaTierGuest' : next === 'plus' ? 'quotaTierPlus' : 'quotaTierMember')?.focus();
});

// Initialize NumberFlow reels on load without initial jump
setAuthQuotaTier('member', { animate: false });

// Whisper-quiet pointer specular tracking on desktop fine pointer
const authSheetEl = $('authSheet');
if (authSheetEl && window.matchMedia?.('(hover: hover) and (pointer: fine)')?.matches) {
  let specularRaf = 0;
  let lastX = 0, lastY = 0;
  authSheetEl.addEventListener('pointermove', (event) => {
    const rect = authSheetEl.getBoundingClientRect();
    lastX = Math.round(event.clientX - rect.left);
    lastY = Math.round(event.clientY - rect.top);
    if (specularRaf) return;
    specularRaf = requestAnimationFrame(() => {
      specularRaf = 0;
      authSheetEl.style.setProperty('--mx', lastX + 'px');
      authSheetEl.style.setProperty('--my', lastY + 'px');
    });
  }, { passive: true });
}

// Escape closes login back to guest panel when not in forgot/verify step
document.addEventListener('keydown', (event) => {
  if (event.key !== 'Escape') return;
  const loginSection = $('login');
  if (!loginSection || loginSection.hidden) return;
  if (window.currentAuthMode === 'forgot') {
    authMode('login');
    $('email')?.focus();
    return;
  }
  if (registering && registerStep === 'verify') return;
  closeLoginPanel();
});
