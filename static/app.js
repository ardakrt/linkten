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
let pollFailures = 0, pollingGeneration, pollInFlight = 0;
let sseSource = null, sseLive = false, sseErrorCount = 0, sseRetryTimer = null, lastCompletedToastId = null;
let inspectAbortController = null;
let jobQuality = null, registering = false, readyForSelection = false;
let inspectedJob=null,outputMode='video',authVersion=0,addingLinks=false,upgradePending=false,plusUpgradePending=false;
let currentJob=null,currentUrl='',selectedVideoIndex=1,autoDownloadJobId=null;
function resetDownloadedFileState(){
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
  const linkAmbient=$('linkAmbient');
  const hasAmbient=isSafeAmbientUrl(url);
  for(const image of [$('resultAmbient'),$('pageAmbientImg'),linkAmbient]){
    if(!image)continue;
    image.hidden=!hasAmbient;
    if(hasAmbient){
      if(image.getAttribute('src')!==url)image.src=url;
    }else{
      image.removeAttribute('src');
    }
  }
  $('result')?.classList.toggle('has-ambient',hasAmbient);
  linkAmbient?.closest('.workspace')?.classList.toggle('has-ambient',hasAmbient);
  document.body.classList.toggle('has-scene-ambient',hasAmbient);
}
function syncCoverDownloadButton(url){
  const btn=$('coverDownloadButton');
  if(!btn)return;
  const ok=Boolean(jobId&&url&&/^https:\/\//.test(url));
  btn.hidden=!ok;
  if(ok){
    const idxSuffix=(inspectedJob?.video_entries?.length>1&&selectedVideoIndex>1)?('?video_index='+selectedVideoIndex):'';
    btn.href='api/jobs/'+encodeURIComponent(jobId)+'/cover'+idxSuffix;
  }else{
    btn.removeAttribute('href');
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
  syncCoverDownloadButton(url);
}
function applyEntryMetadata(entry){
  if(!entry)return;
  $('title').textContent=entry.title||'Video';
  $('duration').textContent=entry.duration?fileClock(entry.duration):'';
  setResultThumbnail(entry.thumbnail);
  const audioOnly=entry.audio_only===true;
  $('audioMode').disabled=entry.audio_available===false;
  $('formatControls').hidden=audioOnly||entry.audio_available===false;
  const heading=document.querySelector('#qualitySettings .quality-heading-title');
  if(heading)heading.textContent=audioOnly?(window.__t ? window.__t('js.select_audio_quality_mp3', 'Ses kalitesini seç (MP3)'):'Ses kalitesini seç (MP3)'):(window.__t ? window.__t('js.select_quality', 'Kaliteyi seç'):'Kaliteyi seç');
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
  if(typeof configurePowerOptions==='function')configurePowerOptions(entry,outputMode);
}

function formatTrackClock(seconds){
  if(!seconds||!Number.isFinite(seconds))return '';
  const total=Math.round(seconds);
  const m=Math.floor(total/60),s=total%60;
  return m+':'+String(s).padStart(2,'0');
}

async function prepareSingleMusicTrack(trackUrl,trackMeta=null,chosenRate=320,{chosenMode='audio',audioFormat='mp3',embedCover=true,loudnorm=false}={}){
  if(jobId){keepMainJob(jobId,currentUrl,currentJob||{status:'inspecting'});}
  clearFilePreview();resetDownloadedFileState();selectedQuality=null;selectedVideoIndex=1;currentJob=null;currentUrl=trackUrl;
  $('url').value=trackUrl;updateDetectedPlatform();
  if($('spotifyCollection')){$('spotifyCollection').hidden=true;$('spotifyCollection').replaceChildren();}
  $('result')?.classList.remove('is-spotify-wide','is-spotify-xl');
  const token=++generation;jobId=null;clearTimeout(timer);setActive(true);
  arrangeQueue();jobQuality=chosenRate;outputMode=chosenMode;readyForSelection=false;
  $('qualitySettings').hidden=true;$('result').hidden=false;$('video').hidden=true;$('completed').hidden=true;$('busy').hidden=false;
  const fmtUpper=chosenMode==='audio'?String(audioFormat||'mp3').toUpperCase():'Video';
  setProgress();$('statusText').textContent=(window.__t ? window.__t('js.preparing_mode', '{mode} hazırlanıyor…',{mode:fmtUpper}):fmtUpper+' hazırlanıyor…');
  if(trackMeta?.title){
    $('title').textContent=trackMeta.artist&&!trackMeta.title.toLowerCase().includes(trackMeta.artist.toLowerCase())?trackMeta.artist+' - '+trackMeta.title:trackMeta.title;
    if(trackMeta.thumbnail)setResultThumbnail(trackMeta.thumbnail);
  }
  const payload={url:trackUrl,mode:chosenMode,quality:chosenMode==='audio'&&audioFormat==='flac'?'lossless':chosenRate};
  if(chosenMode==='audio'){
    payload.audio_format=audioFormat||'mp3';
    payload.embed_cover=Boolean(embedCover);
    if(loudnorm)payload.loudnorm=true;
  }
  if(trackMeta&&typeof trackMeta==='object')payload.track=trackMeta;
  const rateLabel=chosenMode==='audio'
    ?(audioFormat==='flac'?'FLAC ('+(window.__t ? window.__t('js.lossless', 'Kayıpsız'):'Kayıpsız')+')':fmtUpper+' ('+chosenRate+' kbps)')
    :'MP4 ('+(chosenRate==='best'?(window.__t ? window.__t('js.source', 'Kaynak'):'Kaynak'):chosenRate+'p')+')';
  try{
    const res=await api('inspect',payload);
    if(token!==generation)return;
    jobId=res.id;autoDownloadJobId=res.id;arrangeQueue();$('cancelButton').disabled=false;
    announce(window.__t ? window.__t('js.preparing_content_directly_at_rate_it', 'İçerik doğrudan {rate} olarak hazırlanıyor, bitince otomatik indirilecek.',{rate:rateLabel}):'İçerik doğrudan '+rateLabel+' olarak hazırlanıyor, bitince otomatik indirilecek.');
    watchJobProgress(token);
  }catch(e){
    if(token===generation){
      $('busy').hidden=true;$('result').hidden=true;setActive(false);
    }
    throw e;
  }
}
window.LinktenSingleTrack=prepareSingleMusicTrack;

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
  const DEFAULT_MAX_SELECT=100;
  const FLAC_MAX_SELECT=10;
  const isVideoCol=Boolean(job?.collection_video_allowed||(job?.collection_platform&&job.collection_platform!=='Spotify'));
  const colPlatform=job?.collection_platform||job?.platform||'Spotify';
  const audioFormats=['mp3','m4a','opus','flac'];
  const audioRates=[320,192,128];
  const videoRates=['best',1080,720,480,360];
  const favAudio=Number(typeof favoriteQuality==='function'?favoriteQuality('audio'):0);
  const favVideoRaw=typeof favoriteQuality==='function'?favoriteQuality('video'):'';
  const favVideo=favVideoRaw==='best'?'best':Number(favVideoRaw);
  let chosenMode=isVideoCol&&job?.mode==='video'?'video':'audio';
  let chosenAudioFormat='mp3';
  let chosenAudioRate=audioRates.includes(favAudio)?favAudio:320;
  let chosenVideoRate=videoRates.includes(favVideo)?favVideo:720;
  let chosenRate=chosenMode==='audio'?chosenAudioRate:chosenVideoRate;
  let embedCover=true;
  let loudnorm=false;
  const effectiveMax=()=>chosenMode==='audio'&&chosenAudioFormat==='flac'?FLAC_MAX_SELECT:DEFAULT_MAX_SELECT;
  const selected=new Set(tracks.slice(0,Math.min(tracks.length,5)).map(t=>t.url));
  let filterText='';
  let enqueuing=false;

  box.replaceChildren();
  box.hidden=false;

  const head=document.createElement('div');head.className='spotify-col-head';
  const searchWrap=document.createElement('div');searchWrap.className='spotify-col-search';
  searchWrap.innerHTML='<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>';
  const searchInput=document.createElement('input');
  searchInput.type='search';searchInput.placeholder=isVideoCol?(window.__t ? window.__t('js.search_video_song_or_channel', 'Video, şarkı veya kanal ara…'):'Video, şarkı veya kanal ara…'):(window.__t ? window.__t('js.search_song_or_artist', 'Şarkı veya sanatçı ara…'):'Şarkı veya sanatçı ara…');searchInput.setAttribute('aria-label',(window.__t ? window.__t('js.search_in_playlist', 'Liste içinde ara'):'Liste içinde ara'));
  const searchClear=document.createElement('button');
  searchClear.type='button';searchClear.className='spotify-search-clear';searchClear.hidden=true;
  searchClear.setAttribute('aria-label',(window.__t ? window.__t('js.clear_search', 'Aramayı temizle'):'Aramayı temizle'));
  searchClear.innerHTML='<svg viewBox="0 0 16 16" width="12" height="12" aria-hidden="true"><path d="M4 4l8 8M12 4l-8 8"/></svg>';
  searchClear.addEventListener('click',()=>{clearTimeout(filterTimer);searchInput.value='';filterText='';searchClear.hidden=true;applyFilter();searchInput.focus();});
  searchWrap.append(searchInput,searchClear);

  const controls=document.createElement('div');controls.className='spotify-col-controls';
  if(isVideoCol){
    const modeWrap=document.createElement('div');modeWrap.className='spotify-rate-pills spotify-mode-pills';modeWrap.setAttribute('role','group');modeWrap.setAttribute('aria-label',(window.__t ? window.__t('js.file_type', 'Dosya türü'):'Dosya türü'));
    const modeButtons=[];
    for(const [mKey,mText] of [['audio',(window.__t ? window.__t('js.audio_short', 'Ses'):'Ses')],['video',(window.__t ? window.__t('js.video_mp4', 'Video · MP4'):'Video · MP4')]]){
      const mb=document.createElement('button');mb.type='button';mb.className='spotify-rate-pill';
      mb.textContent=mText;mb.dataset.mode=mKey;
      mb.setAttribute('aria-pressed',String(mKey===chosenMode));
      mb.addEventListener('click',()=>{
        chosenMode=mKey;
        chosenRate=chosenMode==='audio'?(chosenAudioFormat==='flac'?'lossless':chosenAudioRate):chosenVideoRate;
        for(const b of modeButtons)b.setAttribute('aria-pressed',String(b.dataset.mode===chosenMode));
        syncAudioFormatUI();
        rebuildRatePills();
        syncFooter();
      });
      modeButtons.push(mb);
      modeWrap.append(mb);
    }
    controls.append(modeWrap);
  }
  const fmtWrap=document.createElement('div');fmtWrap.className='spotify-rate-pills spotify-fmt-pills';fmtWrap.setAttribute('role','group');fmtWrap.setAttribute('aria-label',(window.__t ? window.__t('index.audio_format', 'Ses biçimi'):'Ses biçimi'));
  const fmtButtons=[];
  for(const fKey of audioFormats){
    const fb=document.createElement('button');fb.type='button';fb.className='spotify-rate-pill';
    fb.textContent=fKey.toUpperCase();fb.dataset.fmt=fKey;
    fb.setAttribute('aria-pressed',String(fKey===chosenAudioFormat));
    fb.addEventListener('click',()=>{
      chosenAudioFormat=fKey;
      chosenRate=fKey==='flac'?'lossless':chosenAudioRate;
      for(const b of fmtButtons)b.setAttribute('aria-pressed',String(b.dataset.fmt===chosenAudioFormat));
      const maxCap=effectiveMax();
      if(selected.size>maxCap){
        const keep=[...selected].slice(0,maxCap);
        selected.clear();
        for(const u of keep)selected.add(u);
        syncSelectionVisuals();
        announce(window.__t ? window.__t('js.flac_max_10_tracks', 'FLAC kayıpsız indirmede tek seferde en fazla 10 parça seçilebilir.'):'FLAC kayıpsız indirmede tek seferde en fazla 10 parça seçilebilir.');
      }
      syncAudioFormatUI();
      rebuildRatePills();
      syncFooter();
    });
    fmtButtons.push(fb);
    fmtWrap.append(fb);
  }
  const rateWrap=document.createElement('div');rateWrap.className='spotify-rate-pills';rateWrap.setAttribute('role','group');rateWrap.setAttribute('aria-label','Kalite');
  const audioOptsWrap=document.createElement('div');audioOptsWrap.className='spotify-audio-opts';
  const coverPill=document.createElement('button');coverPill.type='button';coverPill.className='quiet spotify-opt-pill';
  coverPill.innerHTML='<svg viewBox="0 0 24 24" width="13" height="13" aria-hidden="true"><rect x="3" y="4" width="18" height="16" rx="2.5"/><circle cx="8.5" cy="9.5" r="1.5"/><path d="m21 15-4.5-4.5L7 20"/></svg><span>'+(window.__t ? window.__t('js.square_cover_id3', 'Kare kapak + ID3'):'Kare kapak + ID3')+'</span>';
  coverPill.setAttribute('aria-pressed',String(embedCover));
  coverPill.addEventListener('click',()=>{
    embedCover=!embedCover;
    coverPill.setAttribute('aria-pressed',String(embedCover));
  });
  const loudPill=document.createElement('button');loudPill.type='button';loudPill.className='quiet spotify-opt-pill';
  loudPill.innerHTML='<svg viewBox="0 0 24 24" width="13" height="13" aria-hidden="true"><path d="M4 14h2v4H4zm5-6h2v10H9zm5-3h2v13h-2zm5 5h2v8h-2z"/></svg><span>'+(window.__t ? window.__t('js.normalize_loudness_short', 'Ses eşitle'):'Ses eşitle')+'</span>';
  loudPill.setAttribute('aria-pressed',String(loudnorm));
  loudPill.addEventListener('click',()=>{
    loudnorm=!loudnorm;
    loudPill.setAttribute('aria-pressed',String(loudnorm));
  });
  audioOptsWrap.append(coverPill,loudPill);

  function syncAudioFormatUI(){
    const isAud=chosenMode==='audio';
    fmtWrap.hidden=!isAud;
    audioOptsWrap.hidden=!isAud;
    rateWrap.hidden=isAud&&chosenAudioFormat==='flac';
    const opusSelected=isAud&&chosenAudioFormat==='opus';
    coverPill.disabled=opusSelected;
    coverPill.title=opusSelected?(window.__t ? window.__t('js.opus_no_cover_note', 'Opus dosyalarına kapak görseli gömülemez'):'Opus dosyalarına kapak görseli gömülemez'):'';
  }
  function rebuildRatePills(){
    const choices=chosenMode==='audio'?audioRates:videoRates;
    rateWrap.replaceChildren();
    const btns=[];
    for(const r of choices){
      const b=document.createElement('button');b.type='button';b.className='spotify-rate-pill';
      b.textContent=chosenMode==='audio'?r+' kbps':(r==='best'?(window.__t ? window.__t('js.source', 'Kaynak') : 'Kaynak'):r+'p');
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
  syncAudioFormatUI();
  rebuildRatePills();
  const toggleAll=document.createElement('button');toggleAll.type='button';toggleAll.className='quiet spotify-toggle-all';
  controls.append(fmtWrap,rateWrap,audioOptsWrap,toggleAll);
  head.append(searchWrap,controls);

  const list=document.createElement('div');list.className='spotify-track-list';
  const emptyNote=document.createElement('p');emptyNote.className='hint spotify-empty-note';emptyNote.hidden=true;emptyNote.textContent=(window.__t ? window.__t('js.no_content_found_matching_your_search', 'Aramayla eşleşen içerik bulunamadı.'):'Aramayla eşleşen içerik bulunamadı.');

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
    const maxCap=effectiveMax();
    const fmtUpper=chosenAudioFormat.toUpperCase();
    const rateLabel=chosenMode==='audio'
      ?(chosenAudioFormat==='flac'?'FLAC ('+(window.__t ? window.__t('js.lossless', 'Kayıpsız'):'Kayıpsız')+')':fmtUpper+' ('+chosenRate+' kbps)')
      :'MP4 ('+(chosenRate==='best'?(window.__t ? window.__t('js.source', 'Kaynak'):'Kaynak'):chosenRate+'p')+')';
    try{
      if(openSingle&&urls.length===1){
        await prepareSingleMusicTrack(urls[0],null,chosenRate,{chosenMode,audioFormat:chosenAudioFormat,embedCover,loudnorm});
        return;
      }
      if(urls.length>=2&&typeof setQueueArchiveName==='function'){
        setQueueArchiveName(job.title||(window.__t ? window.__t('js.playlist', 'Oynatma-Listesi'):'Oynatma-Listesi'));
      }
      const batchPayload={urls:urls.slice(0,maxCap),mode:chosenMode,quality:chosenMode==='audio'&&chosenAudioFormat==='flac'?'lossless':chosenRate};
      if(chosenMode==='audio'){
        batchPayload.audio_format=chosenAudioFormat;
        batchPayload.embed_cover=Boolean(embedCover&&chosenAudioFormat!=='opus');
        if(loudnorm)batchPayload.loudnorm=true;
      }
      if(job?.id)batchPayload.collection_id=job.id;
      const result=await api('batch',batchPayload);
      if(result.items.length>=2&&typeof registerAutoZipBatch==='function'){
        registerAutoZipBatch(result.items.map(i=>i.id),job.title||(window.__t ? window.__t('js.playlist', 'Oynatma-Listesi'):'Oynatma-Listesi'));
      }
      if(typeof appendBatchItems==='function'){
        const itemWord=colPlatform==='Spotify'?(window.__t ? window.__t('js.spotify_track', 'Spotify şarkısı'):'Spotify şarkısı'):(window.__t ? window.__t('js.tracks', 'parça'):'parça');
        const note=result.items.length>=2
          ?(window.__t ? window.__t('js.count_item_queued_as_rate_zip', '{count} {item} {rate} olarak sıraya eklendi. Hazırlama bitince ZIP otomatik indirilecek.',{count:result.items.length,item:itemWord,rate:rateLabel}):`${result.items.length} ${itemWord} ${rateLabel} olarak sıraya eklendi. Hazırlama bitince ZIP otomatik indirilecek.`)
          :(window.__t ? window.__t('js.item_queued_as_rate', '{item} {rate} olarak sıraya eklendi.',{item:itemWord,rate:rateLabel}):`${itemWord} ${rateLabel} olarak sıraya eklendi.`);
        appendBatchItems(result.items,note,chosenMode,trackLabelByUrl);
      }
      if($('downloadList'))$('downloadList').open=true;
      const batchQ=$('batchQueue');
      if(batchQ&&!batchQ.hidden){
        const reduced=window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches;
        batchQ.scrollIntoView({block:'nearest',behavior:reduced?'instant':'smooth'});
      }
    }catch(e){
      message(e.message||(window.__t ? window.__t('js.could_not_queue_items', 'İçerikler sıraya eklenemedi.'):'İçerikler sıraya eklenemedi.'));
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
    const maxCap=effectiveMax();
    const count=selected.size;
    const totalShown=tracks.length;
    const totalAll=Number(job.spotify_total||totalShown);
    const capNote=totalAll>totalShown?' · '+totalShown+'/'+totalAll+' '+(window.__t ? window.__t('js.tracks', 'parça'):'parça'):'';
    const selectedSecs=tracks.reduce((sum,t)=>selected.has(t.url)?sum+(Number(t.duration)||0):sum,0);
    const estKbps=chosenMode==='audio'?(chosenAudioFormat==='flac'?920:Number(chosenRate)):({best:4000,1080:3200,720:1700,480:900,360:450}[chosenRate]||1700);
    const estBytes=selectedSecs>0?Math.round(selectedSecs*estKbps*1000/8):0;
    const estNote=estBytes&&typeof AkisCommon!=='undefined'?(' · ~'+AkisCommon.formatBytes(estBytes)):'';
    const fmtUpper=chosenAudioFormat.toUpperCase();
    const fmtLabel=chosenMode==='audio'
      ?(chosenAudioFormat==='flac'?('FLAC '+(window.__t ? window.__t('js.lossless', 'Kayıpsız'):'Kayıpsız')):(fmtUpper+' '+chosenRate+' kbps'))
      :('MP4 · '+(chosenRate==='best'?(window.__t ? window.__t('js.source', 'Kaynak'):'Kaynak'):chosenRate+'p'));
    const unitWord=isVideoCol?(window.__t ? window.__t('js.item_s', 'öğe'):'öğe'):(window.__t ? window.__t('js.tracks_2', 'şarkı'):'şarkı');
    const flacCapHint=(chosenMode==='audio'&&chosenAudioFormat==='flac'&&totalShown>FLAC_MAX_SELECT)?(' · '+(window.__t ? window.__t('js.max_10_flac', 'maks. 10'):'maks. 10')):'';
    summary.textContent=count
      ?(window.__t ? window.__t('js.count_unit_selected', '{count} {unit} seçildi · ',{count,unit:unitWord}):`${count} ${unitWord} seçildi · `)+fmtLabel+estNote+flacCapHint+capNote
      :(window.__t ? window.__t('js.tap_row_to_select', 'Satıra dokunarak seç · '):'Satıra dokunarak seç · ')+fmtLabel+flacCapHint+capNote;
    const visible=filteredTracks();
    const visibleSelected=visible.filter(t=>selected.has(t.url)).length;
    const allVisibleSelected=visible.length>0&&visibleSelected===Math.min(maxCap,visible.length);
    const allTracksSelected=count===Math.min(maxCap,totalShown);
    addAllBtn.hidden=allTracksSelected||totalShown<=1;
    addAllBtn.disabled=enqueuing;
    addAllBtn.textContent=(window.__t ? window.__t('js.download_all_as_zip', 'Tümünü ZIP indir ('):'Tümünü ZIP indir (')+Math.min(maxCap,totalShown)+')';
    enqueueBtn.disabled=enqueuing||count===0;
    enqueueBtn.textContent=count===1
      ?(chosenMode==='audio'?(fmtUpper+' '+(window.__t ? window.__t('js.download_arrow', 'indir →'):'indir →')):(window.__t ? window.__t('js.download_video', 'Videoyu indir →'):'Videoyu indir →'))
      :count>=2
        ?(allTracksSelected?(window.__t ? window.__t('js.download_all_as_zip', 'Tümünü ZIP indir ('):'Tümünü ZIP indir (')+count+') →':'ZIP olarak indir ('+count+') →')
        :(isVideoCol?(window.__t ? window.__t('js.select_item', 'Öğe seç'):'Öğe seç'):(window.__t ? window.__t('js.select_track', 'Şarkı seç'):'Şarkı seç'));
    toggleAll.textContent=allVisibleSelected?(window.__t ? window.__t('js.clear_selection', 'Seçimi temizle'):'Seçimi temizle'):(window.__t ? window.__t('js.select_all', 'Tümünü seç ('):'Tümünü seç (')+Math.min(maxCap,visible.length)+')';
  }

  const rowEntries=[];
  let filterTimer=null;

  function syncSelectionVisuals(){
    for(const entry of rowEntries){
      const isSel=selected.has(entry.track.url);
      entry.cb.checked=isSel;
      entry.row.classList.toggle('is-selected',isSel);
    }
    syncFooter();
  }

  function applyFilter(){
    const q=filterText.trim().toLowerCase();
    let visibleCount=0;
    for(const entry of rowEntries){
      const show=!q||entry.haystack.includes(q);
      entry.row.hidden=!show;
      if(show)visibleCount++;
    }
    emptyNote.hidden=visibleCount>0;
    syncFooter();
  }

  function renderRows(){
    rowEntries.length=0;
    const frag=document.createDocumentFragment();
    for(const track of tracks){
      const row=document.createElement('div');
      row.className='spotify-track-row'+(selected.has(track.url)?' is-selected':'');

      const checkWrap=document.createElement('label');checkWrap.className='spotify-track-check';
      const cb=document.createElement('input');cb.type='checkbox';cb.className='spotify-check-input';cb.checked=selected.has(track.url);
      cb.setAttribute('aria-label',track.title+(window.__t ? window.__t('js.select', ' seç'):' seç'));
      const applyToggle=(checked)=>{
        const maxCap=effectiveMax();
        if(checked){
          if(selected.size>=maxCap){
            cb.checked=false;
            announce(window.__t ? window.__t('js.you_can_select_up_to_max', 'Tek seferde en fazla {max} şarkı seçebilirsin.',{max:maxCap}):'Tek seferde en fazla '+maxCap+' şarkı seçebilirsin.');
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

      const thumbWrap=document.createElement('span');thumbWrap.className='spotify-track-thumb';thumbWrap.setAttribute('aria-hidden','true');
      const thumbSrc=track.thumbnail||job.thumbnail||'';
      if(thumbSrc&&/^https:\/\//.test(thumbSrc)){
        const img=document.createElement('img');
        img.src=thumbSrc;img.alt='';img.loading='lazy';img.decoding='async';img.referrerPolicy='no-referrer';
        img.addEventListener('error',()=>{thumbWrap.innerHTML='<svg viewBox="0 0 24 24" width="15" height="15"><path d="M9 17V6l10-2v11"/><circle cx="6" cy="17" r="2.5"/><circle cx="16" cy="15" r="2.5"/></svg>';});
        thumbWrap.append(img);
      }else{
        thumbWrap.innerHTML='<svg viewBox="0 0 24 24" width="15" height="15"><path d="M9 17V6l10-2v11"/><circle cx="6" cy="17" r="2.5"/><circle cx="16" cy="15" r="2.5"/></svg>';
      }

      const copy=document.createElement('div');copy.className='spotify-track-copy';
      const titleBtn=document.createElement('button');titleBtn.type='button';titleBtn.className='spotify-track-title';
      titleBtn.textContent=track.title;titleBtn.title=track.title+(window.__t ? window.__t('js.open_as_single_track', ' · Tek şarkı olarak aç'):' · Tek şarkı olarak aç');
      titleBtn.addEventListener('click',e=>{
        e.stopPropagation();
        $('url').value=track.url;
        updateDetectedPlatform();
        start({force:true});
      });
      const artist=document.createElement('span');artist.className='spotify-track-artist';artist.textContent=track.artist||'';
      copy.append(titleBtn,artist);

      const dur=document.createElement('span');dur.className='spotify-track-dur';dur.textContent=formatTrackClock(track.duration);

      const dlBtn=document.createElement('button');dlBtn.type='button';dlBtn.className='quiet spotify-track-dl';
      dlBtn.innerHTML='<svg viewBox="0 0 24 24" width="14" height="14" aria-hidden="true"><path d="M12 4v11m0 0-4-4m4 4 4-4M5 20h14"/></svg>';
      dlBtn.title=(window.__t ? window.__t('js.download_this_track_only', 'Sadece bu şarkıyı indir'):'Sadece bu şarkıyı indir');
      dlBtn.setAttribute('aria-label',window.__t ? window.__t('js.title_download_single_mp3', '{title} · Tekli indir',{title:track.title}):track.title+' · Tekli indir');
      dlBtn.addEventListener('click',e=>{e.stopPropagation();queueTracks([track.url],dlBtn);});

      row.addEventListener('click',e=>{
        if(e.target.closest('button,label,input,a'))return;
        cb.checked=!cb.checked;
        applyToggle(cb.checked);
      });

      row.append(checkWrap,thumbWrap,copy,dur,dlBtn);
      frag.append(row);
      rowEntries.push({
        track,
        row,
        cb,
        haystack:((track.title||'')+' '+(track.artist||'')).toLowerCase(),
      });
    }
    list.replaceChildren(frag);
    applyFilter();
  }

  searchInput.addEventListener('input',()=>{
    filterText=searchInput.value;
    searchClear.hidden=!filterText;
    clearTimeout(filterTimer);
    filterTimer=setTimeout(applyFilter,120);
  });
  toggleAll.addEventListener('click',()=>{
    const maxCap=effectiveMax();
    const visible=filteredTracks();
    const targetCount=Math.min(maxCap,visible.length);
    const visSel=visible.filter(t=>selected.has(t.url)).length;
    if(visSel>=targetCount&&targetCount>0){
      for(const t of visible)selected.delete(t.url);
    }else{
      for(const t of visible){
        if(selected.size>=maxCap)break;
        selected.add(t.url);
      }
    }
    syncSelectionVisuals();
  });
  addAllBtn.addEventListener('click',()=>{
    const maxCap=effectiveMax();
    selected.clear();
    for(const t of tracks.slice(0,maxCap))selected.add(t.url);
    syncSelectionVisuals();
    queueTracks(tracks.slice(0,maxCap).map(t=>t.url),addAllBtn);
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
  hint.textContent=window.__t ? window.__t('js.found_count_videos_in_this_post', 'Bu gönderide {count} video bulundu',{count:entries.length}):'Bu gönderide '+entries.length+' video bulundu';
  if(queueAll){
    queueAll.textContent=entries.length===2?(window.__t ? window.__t('js.queue_the_other_video', 'Diğer videoyu sıraya ekle'):'Diğer videoyu sıraya ekle'):(window.__t ? window.__t('js.add_the_other_count_videos_to', 'Diğer {count} videoyu sıraya ekle',{count:entries.length-1}):'Diğer '+(entries.length-1)+' videoyu sıraya ekle');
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
  for (const field of ['url', 'text', 'title']) {
    const text = params.get(field) || '';
    for (const match of text.matchAll(/https?:\/\/[^\s<>"']+/gi)) {
      const candidate = match[0].replace(/^http:\/\//i, 'https://').replace(/[.,;:!?)\]}>]+$/, '');
      if (supportedLink(candidate)) return candidate;
    }
  }
  return '';
}
const ALLOWED_NEXT_PAGES = new Set(['gecmis', 'ayarlar', 'profil']);
const startParams = new URLSearchParams(location.search);
let authRedirectPending = startParams.get('auth') === '1';
let resetTokenPending = (startParams.get('reset') || '').trim();
const rawNextParam = startParams.get('next');
let nextRedirectPending = rawNextParam && ALLOWED_NEXT_PAGES.has(rawNextParam) ? rawNextParam : '';
const shareTargetUrl = extractShareTargetUrl(startParams);
let shareTargetPending = shareTargetUrl || '';
if (shareTargetUrl && $('url') && !$('url').value) {
  $('url').value = shareTargetUrl;
  if (typeof updateDetectedPlatform === 'function') updateDetectedPlatform();
}
const hadShareQuery = ['url', 'text', 'title'].some(k => startParams.has(k));
if (authRedirectPending) startParams.delete('auth');
if (resetTokenPending) startParams.delete('reset');
if (rawNextParam !== null) startParams.delete('next');
for (const k of ['url', 'text', 'title']) startParams.delete(k);
if (sharedLinkPending || focusQueuePending || authRedirectPending || resetTokenPending || rawNextParam !== null || hadShareQuery) {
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
  if ($('login') && !$('login').hidden) return;
  const url = shareTargetPending || sharedLinkPending;
  if (!url) return;
  shareTargetPending = '';
  sharedLinkPending = '';
  if(!supportedLink(url)){message((window.__t ? window.__t('js.shared_video_link_is_not_supported', 'Paylaşılan video bağlantısı desteklenmiyor.'):'Paylaşılan video bağlantısı desteklenmiyor.'));return;}
  $('url').value=url;
  if(typeof updateDetectedPlatform==='function')updateDetectedPlatform();
  await start({automaticBest:false});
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
async function rawApi(path, body, requestOptions = {}) {
  const requestAuthVersion = authVersion;
  const statusRequest = body === undefined && (path === 'jobs' || /^jobs\/[a-f0-9]{32}$/.test(path));
  const options = body === undefined ? {} : {
    method: 'POST', headers: {'Content-Type':'application/json'}, body: JSON.stringify(body),
  };
  if (requestOptions.signal) {
    options.signal = requestOptions.signal;
  } else if ((statusRequest || path === 'session') && typeof AbortSignal.timeout === 'function') {
    options.signal = AbortSignal.timeout(15000);
  } else if (body !== undefined && typeof AbortSignal.timeout === 'function') {
    options.signal = AbortSignal.timeout(30000);
  }
  let response;
  try {
    response = await fetch('api/' + path, options);
  } catch (error) {
    if (error?.name === 'AbortError') throw error;
    if (!statusRequest) throw error;
    throw Object.assign(new Error((window.__t ? window.__t('js.could_not_connect_try_again', 'Bağlantı kurulamadı. Tekrar dene.'):'Bağlantı kurulamadı. Tekrar dene.')), {retryable: true});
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
    const error=new Error(result.error || (window.__t ? window.__t('js.task_could_not_be_completed_try', 'İşlem tamamlanamadı. Tekrar dene.'):'İşlem tamamlanamadı. Tekrar dene.'));error.status=response.status;throw error;
  }
  if(path === 'jobs' && result.authenticated === false && requestAuthVersion === authVersion && document.body.classList.contains('authenticated')){
    showAuth(false);
    throw Object.assign(new Error((window.__t ? window.__t('js.your_session_ended_sign_in_again', 'Oturumun sonlandı. Tekrar giriş yap.'):'Oturumun sonlandı. Tekrar giriş yap.')), {status:401});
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
    action.type='button';action.className='message-action';action.textContent=(window.__t ? window.__t('js.sign_up', 'Kayıt ol'):'Kayıt ol');
    action.addEventListener('click',()=>{message();openLoginPanel(true);});
    box.append(' ',action);
  } else if(plusUpgradePending){
    plusUpgradePending=false;
    const action=document.createElement('a');
    action.className='message-action message-action-plus';
    action.href='ayarlar#abonelik';
    action.textContent=flowText('Linkten+ ile daha yüksek sınırları gör','See higher limits with Linkten+');
    box.append(' ',action);
  }
  box.hidden=false;
}
function queueRecoveryText(){
  return document.documentElement.lang.toLowerCase().startsWith('tr')
    ? 'Sunucu yeniden başladı. İndirme tekrar sıraya alındı.'
    : 'The server restarted. Your download is back in the queue.';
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
  if (value) window.closeAudioLangPicker?.();
  window.syncAudioLangPickerState?.();
}
function reset() {
  window.closeAudioLangPicker?.();
  if (inspectAbortController) { inspectAbortController.abort(); inspectAbortController = null; }
  clearFilePreview(); resetDownloadedFileState(); setResultThumbnail(null); selectedQuality=null; selectedVideoIndex=1; stopAllAudioPreviews();generation++; clearTimeout(timer); clearTimeout(inputTimer); jobId=null; autoDownloadJobId=null; currentJob=null;currentUrl='';jobQuality=null; readyForSelection=false; setActive(false);
  if($('shareLinkBox')){$('shareLinkBox').hidden=true;delete $('shareLinkBox').dataset.token;}
  if($('shareLinkInput'))$('shareLinkInput').value='';
  if($('videoEntries'))$('videoEntries').hidden=true;
  if($('spotifyCollection')){$('spotifyCollection').hidden=true;$('spotifyCollection').replaceChildren();}
  $('result')?.classList.remove('is-spotify-wide','is-spotify-xl'); $('qualitySettings').hidden=true; $('result').hidden=true;$('retryButton').hidden=true;announce('');
}
function hasActiveSse() {
  return Boolean(sseSource && sseLive && sseSource.readyState === EventSource.OPEN);
}
function closeJobStream() {
  clearTimeout(sseRetryTimer);
  sseRetryTimer = null;
  if (sseSource) {
    try { sseSource.close(); } catch {}
    sseSource = null;
  }
  sseLive = false;
}
// An open EventSource can miss the last update while a POST response is in flight.
function watchJobProgress(token){
  clearTimeout(timer);
  timer=null;
  if(!active||!jobId||generation!==token)return;
  if(!hasActiveSse()){poll(token);return;}
  timer=setTimeout(()=>{
    if(active&&jobId&&generation===token)poll(token);
  },5000);
}
function openJobStream() {
  if (typeof EventSource !== 'function') return;
  if (sseSource && sseSource.readyState !== EventSource.CLOSED) return;
  closeJobStream();
  try {
    const src = new EventSource('api/jobs/stream');
    sseSource = src;
    src.addEventListener('open', () => {
      sseLive = true;
      sseErrorCount = 0;
      watchJobProgress(generation);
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
      statusSnapshot = { at: performance.now(), data };
      if (pollFailures) {
        pollFailures = 0;
        if ($('pollNotice')) $('pollNotice').hidden = true;
        announce((window.__t ? window.__t('js.reconnected', 'Bağlantı yeniden kuruldu.'):'Bağlantı yeniden kuruldu.'));
      }
      if (active && jobId) {
        const match = data.items.find((item) => item.id === jobId);
        if (match) {
          ++statusRenderVersion;
          applyMainJobState(match, generation, statusRenderVersion);
          if(active)watchJobProgress(generation);
        } else if (!pollInFlight) poll(generation);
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
        if (document.body.classList.contains('authenticated') && sseErrorCount <= 4) {
          const delay = Math.min(30000, 3000 * Math.pow(2, sseErrorCount - 1));
          sseRetryTimer = setTimeout(() => {
            if (!document.hidden && document.body.classList.contains('authenticated')) {
              openJobStream();
            }
          }, delay);
        }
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

function showAuth(authenticated, account = null, initialHome = null) {
  const wasAuthenticated = document.body.classList.contains('authenticated');
  const keepLoginOpen = !authenticated && !$('login').hidden;
  document.documentElement.classList.remove('auth-redirect');
  invalidateStatus();
  closeAccountMenu();
  $('accountMenuToggle').hidden=!authenticated || !account;
  if($('guestAuthActions'))$('guestAuthActions').hidden=authenticated;
  if($('homeConnectionAccess'))$('homeConnectionAccess').hidden=authenticated;
  if(!authenticated){
    document.body.removeAttribute('data-home-pending');
    document.documentElement.removeAttribute('data-home-initial');
  }
  authVersion++;
  document.body.classList.toggle('authenticated', authenticated);
  if(!authenticated && wasAuthenticated){
    if(typeof closeBulkComposer==='function')closeBulkComposer();
    reset();
    if(typeof resetBatch==='function')resetBatch();
  }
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
  const isSplitInitial = Boolean(initialHome && !Array.isArray(initialHome) && typeof initialHome === 'object');
  const initialQueue = isSplitInitial && Array.isArray(initialHome.queueItems) ? initialHome.queueItems : null;
  const initialRecent = isSplitInitial
    ? (Array.isArray(initialHome.recentItems) ? initialHome.recentItems : null)
    : (Array.isArray(initialHome) ? initialHome : null);
  const hasInitialQueue = authenticated && Array.isArray(initialQueue) && typeof applyQueueSnapshot === 'function';
  if (authenticated) openJobStream();
  else closeJobStream();
  const restored = hasInitialQueue
    ? (applyQueueSnapshot({ items: initialQueue, authenticated: true }, ++batchVersion), null)
    : (typeof restoreQueue === 'function' ? restoreQueue(!hasActiveSse()) : null);
  window.dispatchEvent(new CustomEvent('akis:session', {detail:{items:initialRecent,recentItems:initialRecent,queueItems:initialQueue,queue:restored}}));
  if(!authenticated){
    Promise.resolve(restored).then(()=>resumeSharedDownload()).catch(()=>{});
  }else{
    Promise.resolve(restored).then(()=>{
      if(focusQueuePending){
        focusQueuePending=false;
        if($('downloadList'))$('downloadList').open=true;
        announce((window.__t ? window.__t('js.re_preparing_with_saved_quality_and', 'Kayıtlı kalite ve seçeneklerle yeniden hazırlanıyor.'):'Kayıtlı kalite ve seçeneklerle yeniden hazırlanıyor.'));
        $('batchQueue')?.scrollIntoView({block:'nearest',behavior:'smooth'});
      }
      return resumeSharedDownload();
    }).catch(error=>message(error.message));
  }
}
function sizeLabel(value){return AkisCommon.formatBytes(value,{approx:true,fallback:'Boyut bilinmiyor'});}
function qualityLabel(item){
  const parts=[];
  if(item.mode==='audio'){
    parts.push(String(item.audio_format||'mp3').toUpperCase()+' · '+(item.quality==='lossless'?(window.__t ? window.__t('js.lossless', 'Kayıpsız'):'Kayıpsız'):item.quality+' kbps'));
  }else{
    const clipFmt=item.clip_format||'mp4';
    if(clipFmt==='gif'||clipFmt==='webp')parts.push(clipFmt.toUpperCase());
    parts.push(item.quality==='best'?(window.__t ? window.__t('js.source_quality', 'Kaynak kalitesi'):'Kaynak kalitesi'):item.quality+'p');
    if(clipFmt==='mp4'&&item.mute_audio)parts.push(window.__t ? window.__t('js.muted_short', 'Sessiz'):'Sessiz');
  }
  if(item.audio_lang)parts.push(String(item.audio_lang).toUpperCase());
  if(item.sponsorblock)parts.push('SponsorBlock');
  return parts.join(' · ');
}
function formatRemovedSeconds(totalSec){
  const sec=Math.max(0,Math.round(Number(totalSec)||0));
  if(sec<60)return sec+' sn';
  const min=Math.floor(sec/60),rem=sec%60;
  return rem?min+' dk '+rem+' sn':min+' dk';
}
function sponsorblockSummaryText(job){
  if(!job?.sponsorblock)return '';
  const seg=job.sponsorblock_segments,cut=job.sponsorblock_removed_seconds;
  if(typeof seg==='number'&&seg>0){
    const dur=typeof cut==='number'&&cut>0?' ('+formatRemovedSeconds(cut)+' kesildi)':'';
    return 'SponsorBlock: '+seg+(window.__t ? window.__t('js.sponsor_intro_segment_s_skipped', ' sponsor/tanıtım bölümü atlandı'):' sponsor/tanıtım bölümü atlandı')+dur+'.';
  }
  if(seg===0)return (window.__t ? window.__t('js.sponsorblock_active_no_sponsor_segments', 'SponsorBlock etkin: bu videoda atlanacak sponsor bölümü bulunamadı.'):'SponsorBlock etkin: bu videoda atlanacak sponsor bölümü bulunamadı.');
  return (window.__t ? window.__t('js.prepared_with_sponsorblock', 'SponsorBlock ile hazırlandı.'):'SponsorBlock ile hazırlandı.');
}
function renderPhotoPostChoices(job) {
  $('quickDownload').hidden=true;
  resetFileOptions();
  placeQualityPicker(true);
  const count = Number(job.mixed_photo_count || 1);
  const photoSub = count > 1 ? count + (window.__t ? window.__t('js.photos_jpg', ' fotoğraf · JPG'):' fotoğraf · JPG') : (window.__t ? window.__t('js.single_photo_jpg', 'Tek fotoğraf · JPG'):'Tek fotoğraf · JPG');
  const videoSub = job.photo_music ? (window.__t ? window.__t('js.mp4_with_background_music', 'Arkadaki müzikle MP4'):'Arkadaki müzikle MP4') : (window.__t ? window.__t('js.mp4_from_photos', 'Fotoğraftan MP4'):'Fotoğraftan MP4');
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
    makeOption((window.__t ? window.__t('js.photo', 'Fotoğraf'):'Fotoğraf'), photoSub, () => preparePhotoPost('photos', count > 1 ? count + (window.__t ? window.__t('js.photos', ' fotoğraf'):' fotoğraf') : (window.__t ? window.__t('js.photo', 'Fotoğraf'):'Fotoğraf'))),
    makeOption((window.__t ? window.__t('js.video_mp4', 'Video · MP4'):'Video · MP4'), videoSub, () => {
      outputMode = 'video';
      prepare('best');
    }),
  ];
  if (job.photo_music) {
    items.push(makeOption((window.__t ? window.__t('js.audio_mp3', 'Ses · MP3'):'Ses · MP3'), (window.__t ? window.__t('js.background_music_320_kbps', 'Arkadaki müzik · 320 kbps'):'Arkadaki müzik · 320 kbps'), () => {
      outputMode = 'audio';
      prepare(320);
    }));
  }
  $('qualityOptions').replaceChildren(...items);
  $('formatControls').hidden = true;
}
async function preparePhotoPost(mode, labelText) {
  if (active || !readyForSelection || !jobId) return;
  const token = generation, selectedId = jobId;
  readyForSelection = false; jobQuality = 'best'; message(); setActive(true);
  $('chosenQuality').textContent = labelText;
  $('busy').hidden = false; $('statusText').textContent = (window.__t ? window.__t('js.preparing_photos', 'Fotoğraflar hazırlanıyor…'):'Fotoğraflar hazırlanıyor…');
  setProgress();
  try {
    await api('jobs/' + encodeURIComponent(selectedId) + '/download', {mode, ...readDownloadOptions($('mainDownloadOptions'))});
    if (token !== generation) return;
    if ($('videoEntries')) $('videoEntries').hidden = true;
    $('qualitySettings').hidden = true; stopAllAudioPreviews();
    announce((window.__t ? window.__t('js.preparing_photos_2', 'Fotoğraflar hazırlanıyor.'):'Fotoğraflar hazırlanıyor.'));
    poll(token);
  } catch (e) {
    if (token !== generation) return;
    readyForSelection = true; setActive(false); $('busy').hidden = true; message(e.message);
  }
}
function flowText(turkish,english){
  return document.documentElement.lang.toLowerCase().startsWith('tr')?turkish:english;
}

function fileClock(seconds){
  const total=Math.max(0,Math.round(Number(seconds)||0));
  const minutes=Math.floor(total/60);
  const remainder=String(total%60).padStart(2,'0');
  return minutes>=60?Math.floor(minutes/60)+':'+String(minutes%60).padStart(2,'0')+':'+remainder:minutes+':'+remainder;
}

function updateTrimSummary(){
  const start=$('clipStart')?.value;
  const end=$('clipEnd')?.value;
  const range=start!==''&&end!==''&&Number(end)>Number(start)?fileClock(start)+'–'+fileClock(end):'';
  if($('trimOptionsStatus'))$('trimOptionsStatus').textContent=range;
  const extras=[];
  if(range)extras.push(range);
  if(outputMode!=='audio'){
    const clipFmt=$('clipFormatSelect')?.value||'mp4';
    if(clipFmt==='gif')extras.push('GIF');
    else if(clipFmt==='webp')extras.push('WebP');
    else if($('muteAudioToggle')?.checked)extras.push(window.__t ? window.__t('js.muted_short', 'Sessiz'):'Sessiz');
  }
  if($('downloadTuningStatus'))$('downloadTuningStatus').textContent=extras.join(' · ');
}

function resetFileOptions(){
  const tuning=$('downloadTuning');
  if(tuning.dataset.job!==jobId){
    tuning.dataset.job=jobId;
    tuning.open=false;
    $('trimOptions').open=false;
  }
  $('downloadTuningLabel').textContent=flowText('Dosyayı özelleştir','Customize file');
  $('trimOptionsLabel').textContent=flowText('Kırp','Trim');
}

function asksForQuality(source){
  const platform=source?.platform||inspectedJob?.platform;
  return platform==='YouTube'||platform==='YouTube Music';
}

function placeQualityPicker(visible){
  const picker=$('qualityPicker');
  const tuning=$('downloadTuning');
  const action=$('quickDownload');
  $('qualitySettings').classList.toggle('compact-download',!visible);
  const target=visible?tuning:tuning.querySelector('summary');
  if(visible&&picker.nextElementSibling!==target)target.before(picker);
  if(!visible&&picker.previousElementSibling!==target)target.after(picker);
  if(visible&&tuning.nextElementSibling!==action)tuning.after(action);
  if(!visible&&action.nextElementSibling!==tuning)tuning.before(action);
}

function updatePrepareButton(source){
  const button=$('quickDownloadButton');
  const audio=outputMode==='audio';
  const quality=selectedQuality;
  const clipFmt=!audio?($('clipFormatSelect')?.value||'mp4'):'mp4';
  const muted=!audio&&clipFmt==='mp4'&&Boolean($('muteAudioToggle')?.checked);
  const bytes=quality==='best'?source?.best_source_bytes:source?.estimates?.[outputMode]?.[String(quality)];
  const label=quality==='lossless'?flowText('Kayıpsız','Lossless'):quality==='best'?flowText('Kaynak','Source'):quality+(audio?' kbps':'p');
  const media=audio?flowText('sesi hazırla','audio'):flowText('videoyu hazırla','video');
  if(clipFmt==='gif')button.textContent=window.__t ? window.__t('js.prepare_gif', 'GIF hazırla'):'GIF hazırla';
  else if(clipFmt==='webp')button.textContent=window.__t ? window.__t('js.prepare_webp_sticker', 'WebP çıkartması hazırla'):'WebP çıkartması hazırla';
  else if(muted)button.textContent=window.__t ? window.__t('js.prepare_muted_mp4', 'Sessiz MP4 hazırla'):'Sessiz MP4 hazırla';
  else if(!asksForQuality(source))button.textContent=flowText('İndir','Download');
  else if(quality==='best')button.textContent=flowText('Videoyu kaynak kalitesinde hazırla','Prepare source-quality video');
  else button.textContent=flowText(label+' '+media,'Prepare '+label+' '+media);
  // Estimates describe the source, not necessarily a trimmed or converted output.
  // The server validates the effective guest, Free or Plus quota at preparation time.
  button.onclick=()=>prepare(selectedQuality);
  button.setAttribute('aria-describedby','quickDownloadHint');
  $('quickDownloadHint').textContent=!asksForQuality(source)&&bytes&&clipFmt==='mp4'?sizeLabel(bytes):'';
}

function renderQualities(values) {
  const source=activeEntrySource(inspectedJob);
  const audioOnly=source?.audio_only===true;
  $('formatControls').hidden=audioOnly||source?.audio_available===false;
  const heights=[...new Set(values.filter(value=>typeof value==='number'))].sort((a,b)=>b-a);
  resetFileOptions();
  const visible=asksForQuality(source);
  placeQualityPicker(visible);
  $('quickDownload').hidden=false;
  const audioFmt=document.getElementById('audioFormatSelect')?.value||'mp3';
  const audio=outputMode==='audio';
  const options=audio?((audioFmt==='flac'||audioFmt==='wav')?['lossless',320,192,128]:[320,192,128]):['best',...heights];
  if(!options.includes(selectedQuality)){
    if(audio)selectedQuality=(audioFmt==='flac'||audioFmt==='wav')?'lossless':(visible?192:options[0]);
    else selectedQuality=visible?(heights.find(height=>height<=1080)??heights.at(-1)??'best'):'best';
  }
  const estimateFor=quality=>quality==='best'?source?.best_source_bytes:source?.estimates?.[outputMode]?.[String(quality)];
  $('qualityOptions').replaceChildren(...options.map(height=>{
    const button=document.createElement('button');button.type='button';button.className='quality-option';
    const top=document.createElement('span');top.className='quality-top';
    const name=document.createElement('strong');name.textContent=outputMode==='audio'?(height==='lossless'?(window.__t ? window.__t('js.lossless', 'Kayıpsız'):'Kayıpsız'):height+' kbps'):height==='best'?(window.__t ? window.__t('js.source', 'Kaynak'):'Kaynak'):height+'p';
    top.append(name);
    button.append(top);
    const bytes=estimateFor(height);
    const estimate=document.createElement('span');estimate.className='quality-size';
    estimate.textContent=bytes?sizeLabel(bytes):height==='lossless'?(audioFmt==='wav'?(window.__t ? window.__t('js.lossless_wav', 'Kayıpsız WAV (PCM)'):'Kayıpsız WAV (PCM)'):(window.__t ? window.__t('js.lossless_flac', 'Kayıpsız FLAC'):'Kayıpsız FLAC')):(window.__t?.('js.output_size_unknown','Boyut henüz bilinmiyor')||'Boyut henüz bilinmiyor');
    button.append(estimate);
    button.setAttribute('aria-pressed',String(selectedQuality===height));
    button.addEventListener('click',()=>{
      selectedQuality=height;
      for(const option of $('qualityOptions').children)option.setAttribute('aria-pressed',String(option===button));
      updatePrepareButton(source);
    });
    return button;
  }));
  updatePrepareButton(source);
  if(typeof syncPowerOptionVisibility==='function')syncPowerOptionVisibility(outputMode,source||inspectedJob);
}
$('formatControls').addEventListener('change',event=>{if(event.target.name==='outputType'){outputMode=event.target.value;selectedQuality=null;renderQualities(activeEntrySource(inspectedJob)?.qualities||[]);}});
async function prepare(quality) {
  if(active||!readyForSelection||!jobId)return;
  const token=generation, selectedId=jobId;
  readyForSelection=false; jobQuality=quality; message(); setActive(true);
  const extraPower=typeof readPowerDownloadOptions==='function'?readPowerDownloadOptions(outputMode,inspectedJob?.platform):{};
  $('chosenQuality').textContent=qualityLabel({quality,mode:outputMode,audio_format:extraPower.audio_format,sponsorblock:extraPower.sponsorblock,clip_format:extraPower.clip_format,mute_audio:extraPower.mute_audio,audio_lang:extraPower.audio_lang});
  $('busy').hidden=false; $('statusText').textContent=(window.__t ? window.__t('js.preparing_video', 'Video hazırlanıyor…'):'Video hazırlanıyor…');
  setProgress();
  try {
    const extraVideo=(inspectedJob?.video_entries?.length>1)?{video_index:selectedVideoIndex}:{};
    await api('jobs/'+encodeURIComponent(selectedId)+'/download',{quality,mode:outputMode,...extraVideo,...readDownloadOptions($('mainDownloadOptions')),...extraPower});
    if(token!==generation)return;
    if($('videoEntries'))$('videoEntries').hidden=true;
    $('qualitySettings').hidden=true;stopAllAudioPreviews();
    announce((window.__t ? window.__t('js.preparing_video_in_selected_quality', 'Seçtiğin kalitede video hazırlanıyor.'):'Seçtiğin kalitede video hazırlanıyor.'));
    watchJobProgress(token);
  }catch(e){
    if(token!==generation)return;
    readyForSelection=true; setActive(false); $('busy').hidden=true; message(e.message);
  }
}
let codeCountdown = null;
let registerStep = 'details';
let forgotStep = 'request';
let lastSentRegisterEmail = '';
let lastSentResetEmail = '';
let pendingResetToken = '';
let pendingResetEmail = '';
let pendingResetVerifying = false;
let pendingTwoFa = null;
let usingRecoveryCode = false;

function setVerifyBarLabel(text) {
  const lbl = $('registerVerifyBar')?.querySelector('.auth-verify-copy > span');
  if (lbl) lbl.textContent = text;
}

function setRecoveryMode(useRecovery) {
  usingRecoveryCode = Boolean(useRecovery);
  if ($('otpBoxWrap')) $('otpBoxWrap').hidden = usingRecoveryCode;
  if ($('recoveryCodeWrap')) $('recoveryCodeWrap').hidden = !usingRecoveryCode;
  if ($('authCode')) $('authCode').required = ((window.currentAuthMode === 'register' && registerStep === 'verify') || (window.currentAuthMode === 'login-2fa' && !usingRecoveryCode));
  if ($('recoveryCodeInput')) {
    $('recoveryCodeInput').required = (window.currentAuthMode === 'login-2fa' && usingRecoveryCode);
    if (!usingRecoveryCode) $('recoveryCodeInput').value = '';
  }
  if ($('authCodeLabel')) $('authCodeLabel').textContent = usingRecoveryCode ? 'Kurtarma kodu' : (window.__t ? window.__t('js.verification_code', 'Doğrulama kodu'):'Doğrulama kodu');
  if ($('toggleRecoveryModeBtn')) {
    $('toggleRecoveryModeBtn').textContent = usingRecoveryCode ? (window.__t ? window.__t('js.back_to_6_digit_authenticator_code', '6 haneli Authenticator koduna dön'):'6 haneli Authenticator koduna dön') : (window.__t ? window.__t('js.use_a_recovery_code', 'Kurtarma kodu kullan'):'Kurtarma kodu kullan');
  }
  if ($('codeHint') && window.currentAuthMode === 'login-2fa' && pendingTwoFa?.step === 'totp') {
    $('codeHint').textContent = usingRecoveryCode
      ? (window.__t ? window.__t('js.enter_a_previously_saved_8_character', 'Daha önce kaydettiğin 8 haneli tek kullanımlık kurtarma kodunu gir.'):'Daha önce kaydettiğin 8 haneli tek kullanımlık kurtarma kodunu gir.')
      : 'Authenticator uygulamandaki 6 haneli kodu gir.';
  }
}

function resetCodeCountdown() {
  if (codeCountdown) {
    clearInterval(codeCountdown);
    codeCountdown = null;
  }
  if ($('sendCodeButton')) {
    $('sendCodeButton').disabled = false;
    $('sendCodeButton').textContent = (window.__t ? window.__t('js.send_code', 'Kod gönder'):'Kod gönder');
  }
  if ($('registerResendCode')) {
    $('registerResendCode').disabled = false;
    $('registerResendCode').textContent = (window.__t ? window.__t('js.resend', 'Tekrar gönder'):'Tekrar gönder');
  }
  if ($('loginButton') && window.currentAuthMode === 'forgot' && forgotStep === 'sent') {
    $('loginButton').disabled = false;
    setButtonLabel($('loginButton'), (window.__t ? window.__t('js.resend', 'Tekrar gönder'):'Tekrar gönder'));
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
      button.textContent = (window.__t ? window.__t('js.resend', 'Tekrar gönder'):'Tekrar gönder');
    } else {
      button.textContent = remaining + 's';
    }
  }, 1000);
}

function startResetLinkCountdown(seconds = 60) {
  resetCodeCountdown();
  const btn = $('loginButton');
  if (!btn) return;
  let remaining = seconds;
  btn.disabled = true;
  const formatWait = (s) => (window.__t ? window.__t('js.resend_in_seconds', 'Tekrar gönder ({seconds}s)', { seconds: s }) : `Tekrar gönder (${s}s)`);
  setButtonLabel(btn, formatWait(remaining));
  codeCountdown = setInterval(() => {
    remaining--;
    if (window.currentAuthMode !== 'forgot' || forgotStep !== 'sent') {
      resetCodeCountdown();
      return;
    }
    if (remaining <= 0) {
      clearInterval(codeCountdown);
      codeCountdown = null;
      btn.disabled = false;
      setButtonLabel(btn, (window.__t ? window.__t('js.resend', 'Tekrar gönder'):'Tekrar gönder'));
    } else {
      setButtonLabel(btn, formatWait(remaining));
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
  setVerifyBarLabel(window.__t ? window.__t('index.verification_address', 'Doğrulama adresi') : 'Doğrulama adresi');
  if ($('registerEditBtn')) $('registerEditBtn').hidden = !isVerify;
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
    $('password').placeholder = (window.__t ? window.__t('js.password_min_10_chars', 'Şifre (en az 10 karakter)'):'Şifre (en az 10 karakter)');
  }
  if ($('confirmGroup')) $('confirmGroup').hidden = isVerify;
  if ($('confirmPassword')) $('confirmPassword').required = !isVerify;
  syncRegisterPwMeter('register');
  const oauthSection = document.querySelector('.oauth-section');
  if (oauthSection) oauthSection.hidden = isVerify || !googleClientId;
  $('authTitle').textContent = isVerify ? (window.__t ? window.__t('js.verify_your_email', 'E-postanı doğrula'):'E-postanı doğrula') : (window.__t ? window.__t('js.create_your_account', 'Hesabını oluştur'):'Hesabını oluştur');
  $('authIntro').textContent = isVerify
    ? (window.__t ? window.__t('js.enter_the_6_digit_code_sent', 'E-postana gelen 6 haneli kodu gir.'):'E-postana gelen 6 haneli kodu gir.')
    : (window.__t ? window.__t('js.join_free_in_seconds', 'Birkaç saniyede ücretsiz katıl.'):'Birkaç saniyede ücretsiz katıl.');
  setButtonLabel($('loginButton'), isVerify ? (window.__t ? window.__t('js.verify_complete', 'Doğrula ve tamamla'):'Doğrula ve tamamla') : (window.__t ? window.__t('js.continue', 'Devam et'):'Devam et'));
}

function applyForgotView() {
  const isSent = forgotStep === 'sent';
  const lt = (k, txt, p) => (window.__t ? window.__t(k, txt, p) : txt);
  const emailVal = lastSentResetEmail || $('email')?.value.trim() || '';
  setVerifyBarLabel(lt('js.reset_email_label', 'E-posta adresi'));
  if ($('registerVerifyBar')) $('registerVerifyBar').hidden = !isSent;
  if ($('registerVerifyEmail')) $('registerVerifyEmail').textContent = emailVal;
  if ($('registerEditBtn')) $('registerEditBtn').hidden = !isSent;
  if ($('authCapsule')) $('authCapsule').hidden = isSent;
  if ($('emailGroup')) $('emailGroup').hidden = isSent;
  if ($('email')) $('email').required = !isSent;
  if ($('passwordGroup')) $('passwordGroup').hidden = true;
  if ($('password')) {
    $('password').required = false;
    $('password').minLength = 1;
  }
  if ($('confirmGroup')) $('confirmGroup').hidden = true;
  if ($('confirmPassword')) $('confirmPassword').required = false;
  if ($('sendCodeButton')) $('sendCodeButton').hidden = true;
  if ($('codeGroup')) $('codeGroup').hidden = true;
  if ($('authCode')) {
    $('authCode').required = false;
    $('authCode').value = '';
  }
  if ($('registerResendCode')) $('registerResendCode').hidden = true;
  const oauthSection = document.querySelector('.oauth-section');
  if (oauthSection) oauthSection.hidden = true;
  syncRegisterPwMeter('forgot');
  if ($('authTitle')) {
    $('authTitle').textContent = isSent
      ? lt('js.reset_link_sent_title', 'Bağlantı gönderildi')
      : lt('js.reset_your_password', 'Şifreni sıfırla');
  }
  if ($('authIntro')) {
    $('authIntro').textContent = isSent
      ? lt('js.reset_link_sent_intro', 'E-postandaki bağlantıya tıklayarak yeni şifreni belirle.')
      : lt('js.forgot_email_intro', 'E-posta adresini gir, sana şifre sıfırlama bağlantısı gönderelim.');
  }
  if (!isSent) {
    if ($('loginButton')) $('loginButton').disabled = false;
    setButtonLabel($('loginButton'), lt('js.send_reset_link', 'Sıfırlama bağlantısı gönder'));
  } else if (!codeCountdown) {
    if ($('loginButton')) $('loginButton').disabled = false;
    setButtonLabel($('loginButton'), lt('js.resend', 'Tekrar gönder'));
  }
}

function applyResetPasswordView() {
  const lt = (k, txt, p) => (window.__t ? window.__t(k, txt, p) : txt);
  setVerifyBarLabel(lt('js.reset_account_label', 'Hesap'));
  if ($('registerVerifyBar')) $('registerVerifyBar').hidden = !pendingResetEmail;
  if ($('registerVerifyEmail')) $('registerVerifyEmail').textContent = pendingResetEmail;
  if ($('registerEditBtn')) $('registerEditBtn').hidden = true;
  if ($('authCapsule')) $('authCapsule').hidden = pendingResetVerifying;
  if ($('emailGroup')) $('emailGroup').hidden = true;
  if ($('email')) $('email').required = false;
  if ($('passwordGroup')) $('passwordGroup').hidden = pendingResetVerifying;
  if ($('password')) {
    $('password').required = !pendingResetVerifying;
    $('password').autocomplete = 'new-password';
    $('password').minLength = 10;
    $('password').placeholder = lt('js.new_password_min_10_chars', 'Yeni şifre (en az 10 karakter)');
  }
  if ($('confirmGroup')) $('confirmGroup').hidden = pendingResetVerifying;
  if ($('confirmPassword')) $('confirmPassword').required = !pendingResetVerifying;
  if ($('sendCodeButton')) $('sendCodeButton').hidden = true;
  if ($('codeGroup')) $('codeGroup').hidden = true;
  if ($('authCode')) {
    $('authCode').required = false;
    $('authCode').value = '';
  }
  if ($('registerResendCode')) $('registerResendCode').hidden = true;
  const oauthSection = document.querySelector('.oauth-section');
  if (oauthSection) oauthSection.hidden = true;
  syncRegisterPwMeter(pendingResetVerifying ? 'login' : 'reset-password');
  if ($('authTitle')) $('authTitle').textContent = lt('js.set_new_password_title', 'Yeni şifreni belirle');
  if ($('authIntro')) {
    $('authIntro').textContent = pendingResetVerifying
      ? lt('js.reset_verify_loading', 'Bağlantı doğrulanıyor…')
      : lt('js.set_new_password_intro', 'Hesabın için en az 10 karakterli yeni bir şifre oluştur.');
  }
  setButtonLabel($('loginButton'), pendingResetVerifying
    ? lt('js.reset_verify_loading', 'Bağlantı doğrulanıyor…')
    : lt('js.update_password', 'Şifreyi güncelle'));
  if ($('loginButton')) $('loginButton').disabled = pendingResetVerifying;
}

function authMode(create) {
  let mode = typeof create === 'string' ? create : (create ? 'register' : 'login');
  const isLogin2fa = (mode === 'login-2fa');
  const isForgot = (mode === 'forgot');
  const isResetPw = (mode === 'reset-password');
  const isRecoveryFlow = (isForgot || isResetPw);
  if (!isLogin2fa) pendingTwoFa = null;
  if (!isResetPw) {
    pendingResetToken = '';
    pendingResetEmail = '';
    pendingResetVerifying = false;
  }
  setRecoveryMode(false);
  if ($('toggleRecoveryModeBtn')) $('toggleRecoveryModeBtn').hidden = true;
  registering = (mode === 'register');
  registerStep = 'details';
  if (!isForgot) {
    forgotStep = 'request';
    lastSentResetEmail = '';
  } else {
    forgotStep = 'request';
  }
  lastSentRegisterEmail = '';
  window.currentAuthMode = mode;
  $('login').classList.toggle('registering', registering);
  $('login').classList.toggle('forgot-mode', isRecoveryFlow || isLogin2fa);
  if ($('authModeTabs')) $('authModeTabs').hidden = (isRecoveryFlow || isLogin2fa);
  if ($('authPerks')) $('authPerks').hidden = isLogin2fa;
  if ($('registerEditBtn')) $('registerEditBtn').hidden = (isLogin2fa || isResetPw);
  if ($('authTabLogin')) {
    $('authTabLogin').setAttribute('aria-selected', String(mode === 'login'));
    $('authTabLogin').tabIndex = mode === 'login' ? 0 : -1;
  }
  if ($('authTabRegister')) {
    $('authTabRegister').setAttribute('aria-selected', String(mode === 'register'));
    $('authTabRegister').tabIndex = mode === 'register' ? 0 : -1;
  }
  if ($('showcaseTitle')) {
    const lt = (k, txt, p) => (window.__t ? window.__t(k, txt, p) : txt);
    $('showcaseTitle').innerHTML = isLogin2fa
      ? lt('js.verify_your_account', 'Hesabını<br><span>doğrula.</span>')
      : (isRecoveryFlow
        ? lt('js.return_safely_to_your_account', 'Hesabına<br><span>güvenle dön.</span>')
        : (registering
          ? lt('js.join_free_expand_your_limits', 'Ücretsiz katıl.<br><span>Sınırları genişlet.</span>')
          : lt('js.one_link_all_your_files', 'Tek bağlantı.<br><span>Tüm dosyaların.</span>')));
  }
  if ($('showcaseDesc')) {
    $('showcaseDesc').textContent = isLogin2fa
      ? (window.__t ? window.__t('js.two_factor_authentication_is_on_enter', 'İki aşamalı doğrulama açık. E-postana gönderilen tek seferlik 6 haneli kodla girişini tamamla.'):'İki aşamalı doğrulama açık. E-postana gönderilen tek seferlik 6 haneli kodla girişini tamamla.')
      : (isRecoveryFlow
        ? (window.__t ? window.__t('js.reset_your_password_in_seconds_with', 'E-postana gönderilen tek kullanımlık sıfırlama bağlantısıyla şifreni güvenle yenile.'):'E-postana gönderilen tek kullanımlık sıfırlama bağlantısıyla şifreni güvenle yenile.')
        : (registering
          ? (window.__t ? window.__t('js.get_45_min_videos_2_gb', 'Hesabınla 45 dk video, 2 GB dosya kotası, iPhone için Linkten ve senkron geçmişe ücretsiz eriş.'):'Hesabınla 45 dk video, 2 GB dosya kotası, iPhone için Linkten ve senkron geçmişe ücretsiz eriş.')
          : (window.__t ? window.__t('js.prepare_video_music_and_photo_albums', 'Video, müzik ve fotoğraf albümlerini reklamsız, orijinal kalitede hazırla; tüm cihazlarından ulaş.'):'Video, müzik ve fotoğraf albümlerini reklamsız, orijinal kalitede hazırla; tüm cihazlarından ulaş.')));
  }
  if (typeof setAuthQuotaTier === 'function') {
    setAuthQuotaTier(registering ? 'member' : 'member', { animate: registering });
  }
  syncRegisterPwMeter(mode);
  const legalNote = $('login')?.querySelector('.auth-legal');
  if (legalNote) legalNote.hidden = (isRecoveryFlow || isLogin2fa);
  resetCodeCountdown();
  message();
  setAuthNotice();
  $('password').value = '';
  $('confirmPassword').value = '';
  if ($('authCode')) $('authCode').value = '';
  AkisCommon.resetPasswordToggles($('loginForm'));
  AkisCommon.syncOtpInputs($('loginForm'));
  if ($('passwordLabel')) {
    $('passwordLabel').textContent = isResetPw ? (window.__t ? window.__t('js.new_pw_label', 'Yeni şifre'):'Yeni şifre') : (window.__t ? window.__t('js.password', 'Şifre'):'Şifre');
    const pwToggle = $('loginForm')?.querySelector('button.password-toggle[aria-controls="password"]');
    if (pwToggle) pwToggle.setAttribute('aria-label', $('passwordLabel').textContent + (window.__t ? window.__t('js.visibility', ' görünürlüğü'):' görünürlüğü'));
  }
  if ($('codeHint')) {
    $('codeHint').hidden = false;
    $('codeHint').textContent = isLogin2fa
      ? (window.__t ? window.__t('js.enter_the_6_digit_sign_in', 'E-postana gönderilen 6 haneli giriş kodunu gir.'):'E-postana gönderilen 6 haneli giriş kodunu gir.')
      : (window.__t ? window.__t('js.enter_the_6_digit_security_code', 'E-postana gelen 6 haneli güvenlik kodunu gir.'):'E-postana gelen 6 haneli güvenlik kodunu gir.');
  }
  if (mode === 'register') {
    applyRegisterView();
  } else if (isForgot) {
    applyForgotView();
  } else if (isResetPw) {
    applyResetPasswordView();
  } else if (isLogin2fa) {
    setVerifyBarLabel(window.__t ? window.__t('index.verification_address', 'Doğrulama adresi') : 'Doğrulama adresi');
    if ($('registerVerifyBar')) $('registerVerifyBar').hidden = false;
    if ($('registerVerifyEmail')) $('registerVerifyEmail').textContent = pendingTwoFa?.masked_email || '';
    if ($('authCapsule')) $('authCapsule').hidden = true;
    if ($('emailGroup')) $('emailGroup').hidden = true;
    if ($('email')) $('email').required = false;
    if ($('passwordGroup')) $('passwordGroup').hidden = true;
    if ($('password')) {
      $('password').required = false;
      $('password').minLength = 1;
    }
    if ($('confirmGroup')) $('confirmGroup').hidden = true;
    if ($('confirmPassword')) $('confirmPassword').required = false;
    if ($('sendCodeButton')) $('sendCodeButton').hidden = true;
    if ($('codeGroup')) {
      $('codeGroup').hidden = false;
      $('authCode').required = true;
      $('authCode').value = '';
      AkisCommon.syncOtpInputs($('loginForm'));
    }
    if ($('registerResendCode')) $('registerResendCode').hidden = false;
    const oauthSection = document.querySelector('.oauth-section');
    if (oauthSection) oauthSection.hidden = true;
    $('authTitle').textContent = (window.__t ? window.__t('js.two_factor_authentication', 'İki aşamalı doğrulama'):'İki aşamalı doğrulama');
    $('authIntro').textContent = (window.__t ? window.__t('js.enter_the_6_digit_code_sent_3', 'E-postana gönderilen 6 haneli kodu girerek girişi tamamla.'):'E-postana gönderilen 6 haneli kodu girerek girişi tamamla.');
    setButtonLabel($('loginButton'), (window.__t ? window.__t('js.verify_sign_in', 'Doğrula ve giriş yap'):'Doğrula ve giriş yap'));
  } else {
    if ($('registerVerifyBar')) $('registerVerifyBar').hidden = true;
    if ($('authCapsule')) $('authCapsule').hidden = false;
    if ($('emailGroup')) $('emailGroup').hidden = false;
    if ($('email')) $('email').required = true;
    if ($('passwordGroup')) $('passwordGroup').hidden = false;
    if ($('password')) {
      $('password').required = true;
      $('password').placeholder = (window.__t ? window.__t('js.password', 'Şifre'):'Şifre');
    }
    if ($('registerResendCode')) $('registerResendCode').hidden = true;
    if ($('sendCodeButton')) $('sendCodeButton').hidden = true;
    if ($('codeGroup')) {
      $('codeGroup').hidden = true;
      $('authCode').required = false;
      $('authCode').value = '';
    }
    $('confirmGroup').hidden = true; $('confirmPassword').required = false;
    const oauthSection = document.querySelector('.oauth-section');
    if (oauthSection) oauthSection.hidden = !googleClientId;
    $('password').autocomplete = 'current-password';
    $('password').minLength = 1;
    $('authTitle').textContent = (window.__t ? window.__t('js.sign_in_to_linkten', 'Linkten’e giriş yap'):'Linkten’e giriş yap');
    $('authIntro').textContent = (window.__t ? window.__t('js.pick_up_where_you_left_off', 'Kaldığın yerden devam et.'):'Kaldığın yerden devam et.');
    if ($('loginButton')) $('loginButton').disabled = false;
    setButtonLabel($('loginButton'), (window.__t ? window.__t('js.sign_in', 'Giriş yap'):'Giriş yap'));
  }
  const needsConfirm = (mode === 'register' || isRecoveryFlow || isLogin2fa);
  if ($('loginActionsRow')) $('loginActionsRow').hidden = needsConfirm;
  if ($('forgotPasswordBtn')) $('forgotPasswordBtn').hidden = needsConfirm;
  $('rememberGroup').hidden = needsConfirm;
  const switchRow = $('authSwitch')?.parentElement;
  if (switchRow) switchRow.hidden = (isRecoveryFlow || isLogin2fa);
  if ($('forgotBackRow')) $('forgotBackRow').hidden = (!isRecoveryFlow && !isLogin2fa);
  if ($('authSwitchHint')) $('authSwitchHint').textContent = registering ? (window.__t ? window.__t('js.already_a_member', 'Zaten üye misin?'):'Zaten üye misin?') : (window.__t ? window.__t('js.don_t_have_an_account', 'Hesabın yok mu?'):'Hesabın yok mu?');
  if ($('authSwitch')) $('authSwitch').textContent = registering ? (window.__t ? window.__t('js.sign_in', 'Giriş yap'):'Giriş yap') : (window.__t ? window.__t('js.create_account', 'Üyelik oluştur'):'Üyelik oluştur');
  if ($('googleSignInBtn')) setButtonLabel($('googleSignInBtn'), (window.__t ? window.__t('js.continue_with_google', 'Google ile devam et'):'Google ile devam et'));
  syncGuestNavState();
}

function applyAuthMode(modeArg) {
  const mode = typeof modeArg === 'string' ? modeArg : (window.currentAuthMode || (registering ? 'register' : 'login'));
  const isLogin2fa = (mode === 'login-2fa');
  const isForgot = (mode === 'forgot');
  const isResetPw = (mode === 'reset-password');
  const isRecoveryFlow = (isForgot || isResetPw);
  const isReg = (mode === 'register');
  const lt = (k, txt, p) => (window.__t ? window.__t(k, txt, p) : txt);
  if ($('showcaseTitle')) {
    $('showcaseTitle').innerHTML = isLogin2fa
      ? lt('js.verify_your_account', 'Hesabını<br><span>doğrula.</span>')
      : (isRecoveryFlow
        ? lt('js.return_safely_to_your_account', 'Hesabına<br><span>güvenle dön.</span>')
        : (isReg
          ? lt('js.join_free_expand_your_limits', 'Ücretsiz katıl.<br><span>Sınırları genişlet.</span>')
          : lt('js.one_link_all_your_files', 'Tek bağlantı.<br><span>Tüm dosyaların.</span>')));
  }
  if ($('showcaseDesc')) {
    $('showcaseDesc').textContent = isLogin2fa
      ? lt('js.two_factor_authentication_is_on_enter', 'İki aşamalı doğrulama açık. E-postana gönderilen tek seferlik 6 haneli kodla girişini tamamla.')
      : (isRecoveryFlow
        ? lt('js.reset_your_password_in_seconds_with', 'E-postana gönderilen tek kullanımlık sıfırlama bağlantısıyla şifreni güvenle yenile.')
        : (isReg
          ? lt('js.get_45_min_videos_2_gb', 'Hesabınla 45 dk video, 2 GB dosya kotası, iPhone için Linkten ve senkron geçmişe ücretsiz eriş.')
          : lt('js.prepare_video_music_and_photo_albums', 'Video, müzik ve fotoğraf albümlerini reklamsız, orijinal kalitede hazırla; tüm cihazlarından ulaş.')));
  }
  syncRegisterPwMeter(mode);
  if ($('passwordLabel')) {
    $('passwordLabel').textContent = isResetPw ? lt('js.new_pw_label', 'Yeni şifre') : lt('js.password', 'Şifre');
    const pwToggle = $('loginForm')?.querySelector('button.password-toggle[aria-controls="password"]');
    if (pwToggle) pwToggle.setAttribute('aria-label', $('passwordLabel').textContent + lt('js.visibility', ' görünürlüğü'));
  }
  if ($('codeHint') && !$('codeHint').hidden) {
    $('codeHint').textContent = isLogin2fa
      ? lt('js.enter_the_6_digit_sign_in', 'E-postana gönderilen 6 haneli giriş kodunu gir.')
      : lt('js.enter_the_6_digit_security_code', 'E-postana gelen 6 haneli güvenlik kodunu gir.');
  }
  if (isReg) {
    const isVerify = registerStep === 'verify';
    setVerifyBarLabel(lt('index.verification_address', 'Doğrulama adresi'));
    if ($('password')) $('password').placeholder = lt('js.password_min_10_chars', 'Şifre (en az 10 karakter)');
    if ($('authTitle')) $('authTitle').textContent = isVerify ? lt('js.verify_your_email', 'E-postanı doğrula') : lt('js.create_your_account', 'Hesabını oluştur');
    if ($('authIntro')) $('authIntro').textContent = isVerify ? lt('js.enter_the_6_digit_code_sent', 'E-postana gelen 6 haneli kodu gir.') : lt('js.join_free_in_seconds', 'Birkaç saniyede ücretsiz katıl.');
    setButtonLabel($('loginButton'), isVerify ? lt('js.verify_complete', 'Doğrula ve tamamla') : lt('js.continue', 'Devam et'));
  } else if (isForgot) {
    applyForgotView();
  } else if (isResetPw) {
    applyResetPasswordView();
  } else if (isLogin2fa) {
    setVerifyBarLabel(lt('index.verification_address', 'Doğrulama adresi'));
    if ($('authTitle')) $('authTitle').textContent = lt('js.two_factor_authentication', 'İki aşamalı doğrulama');
    if ($('authIntro')) $('authIntro').textContent = lt('js.enter_the_6_digit_code_sent_3', 'E-postana gönderilen 6 haneli kodu girerek girişi tamamla.');
    setButtonLabel($('loginButton'), lt('js.verify_sign_in', 'Doğrula ve giriş yap'));
  } else {
    if ($('password')) $('password').placeholder = lt('js.password', 'Şifre');
    if ($('authTitle')) $('authTitle').textContent = lt('js.sign_in_to_linkten', 'Linkten’e giriş yap');
    if ($('authIntro')) $('authIntro').textContent = lt('js.pick_up_where_you_left_off', 'Kaldığın yerden devam et.');
    setButtonLabel($('loginButton'), lt('js.sign_in', 'Giriş yap'));
  }
  if ($('authSwitchHint')) $('authSwitchHint').textContent = isReg ? lt('js.already_a_member', 'Zaten üye misin?') : lt('js.don_t_have_an_account', 'Hesabın yok mu?');
  if ($('authSwitch')) $('authSwitch').textContent = isReg ? lt('js.sign_in', 'Giriş yap') : lt('js.create_account', 'Üyelik oluştur');
  if ($('googleSignInBtn')) setButtonLabel($('googleSignInBtn'), lt('js.continue_with_google', 'Google ile devam et'));
}

function enterLoginTwoFa(result) {
  const step = result.step === 'totp' ? 'totp' : 'email';
  pendingTwoFa = {
    challenge_token: result.challenge_token,
    masked_email: result.masked_email || $('email')?.value.trim() || '',
    step,
  };
  authMode('login-2fa');
  const isTotp = step === 'totp';
  if ($('showcaseTitle')) {
    const lt = (k, txt, p) => (window.__t ? window.__t(k, txt, p) : txt);
    $('showcaseTitle').innerHTML = isTotp ? lt('js.authenticator_verification', 'Authenticator<br><span>doğrulaması.</span>') : lt('js.new_ip_verification', 'Yeni IP<br><span>doğrulaması.</span>');
  }
  if ($('showcaseDesc')) {
    $('showcaseDesc').textContent = isTotp
      ? (window.__t ? window.__t('js.two_factor_authentication_is_on_enter_2', 'İki aşamalı doğrulama açık. Authenticator uygulaman tarafından üretilen 6 haneli kodu gir.'):'İki aşamalı doğrulama açık. Authenticator uygulaman tarafından üretilen 6 haneli kodu gir.')
      : (window.__t ? window.__t('js.sign_in_from_a_new_ip', 'Farklı bir IP adresinden giriş algılandı. Güvenliğin için e-postana gönderilen 6 haneli kodu gir.'):'Farklı bir IP adresinden giriş algılandı. Güvenliğin için e-postana gönderilen 6 haneli kodu gir.');
  }
  if ($('authTitle')) $('authTitle').textContent = isTotp ? (window.__t ? window.__t('js.authenticator_code', 'Authenticator kodu'):'Authenticator kodu') : (window.__t ? window.__t('js.new_ip_verification_2', 'Yeni IP doğrulaması'):'Yeni IP doğrulaması');
  if ($('authIntro')) {
    $('authIntro').textContent = isTotp
      ? (window.__t ? window.__t('js.enter_the_6_digit_code_from', 'Doğrulayıcı uygulamandaki 6 haneli kodu girerek girişi tamamla.'):'Doğrulayıcı uygulamandaki 6 haneli kodu girerek girişi tamamla.')
      : (window.__t ? window.__t('js.enter_the_6_digit_security_code_2', 'E-postana gönderilen 6 haneli güvenlik kodunu gir.'):'E-postana gönderilen 6 haneli güvenlik kodunu gir.');
  }
  if ($('codeHint')) {
    $('codeHint').textContent = isTotp
      ? 'Authenticator uygulamandaki 6 haneli kodu gir.'
      : (window.__t ? window.__t('js.enter_the_6_digit_sign_in', 'E-postana gönderilen 6 haneli giriş kodunu gir.'):'E-postana gönderilen 6 haneli giriş kodunu gir.');
  }
  if ($('registerResendCode')) $('registerResendCode').hidden = isTotp;
  if ($('registerVerifyBar')) $('registerVerifyBar').hidden = isTotp || !pendingTwoFa.masked_email;
  if ($('toggleRecoveryModeBtn')) $('toggleRecoveryModeBtn').hidden = !isTotp;
  setRecoveryMode(false);
  resetCodeCountdown();
  if (!isTotp) {
    const wait = Number(result.retry_after || 0);
    startCodeCountdown($('registerResendCode'), wait > 0 ? wait : 60);
  }
  setAuthNotice(
    result.message || (isTotp ? (window.__t ? window.__t('js.enter_the_6_digit_code_from_2', 'Authenticator uygulamasındaki 6 haneli kodu gir.'):'Authenticator uygulamasındaki 6 haneli kodu gir.') : (window.__t ? window.__t('js.verification_code_sent_to_your_email', 'Doğrulama kodu e-postana gönderildi.'):'Doğrulama kodu e-postana gönderildi.')),
    isTotp ? '' : (Number(result.retry_after || 0) > 0 ? '' : 'saved'),
  );
  $('authCode')?.focus();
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
  if (window.currentAuthMode === 'forgot' && forgotStep === 'sent') {
    forgotStep = 'request';
    resetCodeCountdown();
    setAuthNotice();
    if ($('email') && lastSentResetEmail) $('email').value = lastSentResetEmail;
    applyForgotView();
    $('email')?.focus();
    return;
  }
  if (!registering) return;
  registerStep = 'details';
  setAuthNotice();
  applyRegisterView();
  $('email')?.focus();
});

async function requestPasswordResetLink(rawEmail) {
  const email = String(rawEmail || '').trim();
  if (!email || !email.includes('@')) {
    setAuthNotice((window.__t ? window.__t('js.please_enter_a_valid_email_address', 'Lütfen geçerli bir e-posta adresi gir.'):'Lütfen geçerli bir e-posta adresi gir.'), 'error');
    if (forgotStep === 'request') $('email')?.focus();
    return false;
  }
  message();
  setAuthNotice();
  setAuthControlsDisabled(true);
  setButtonLabel($('loginButton'), (window.__t ? window.__t('js.sending_reset_link', 'Bağlantı gönderiliyor…'):'Bağlantı gönderiliyor…'));
  try {
    const res = await api('auth/request-password-reset', { email });
    lastSentResetEmail = email;
    forgotStep = 'sent';
    applyForgotView();
    setAuthNotice(
      res.message || (window.__t ? window.__t('js.reset_link_sent_notice', 'Eğer bu adrese ait aktif bir hesap varsa şifre sıfırlama bağlantısı gönderildi.'):'Eğer bu adrese ait aktif bir hesap varsa şifre sıfırlama bağlantısı gönderildi.'),
      'saved',
    );
    startResetLinkCountdown(60);
    return true;
  } catch (e) {
    setAuthNotice(e.message, 'error');
    if (forgotStep === 'request') {
      setButtonLabel($('loginButton'), (window.__t ? window.__t('js.send_reset_link', 'Sıfırlama bağlantısı gönder'):'Sıfırlama bağlantısı gönder'));
    } else if (!codeCountdown) {
      setButtonLabel($('loginButton'), (window.__t ? window.__t('js.resend', 'Tekrar gönder'):'Tekrar gönder'));
    }
    return false;
  } finally {
    if (!codeCountdown) setAuthControlsDisabled(false);
    else {
      if ($('googleSignInBtn')) $('googleSignInBtn').disabled = false;
      if ($('authSwitch')) $('authSwitch').disabled = false;
      if ($('authTabLogin')) $('authTabLogin').disabled = false;
      if ($('authTabRegister')) $('authTabRegister').disabled = false;
    }
  }
}

async function openResetPasswordFlow(token) {
  stopAllAudioPreviews();
  document.documentElement.classList.remove('auth-redirect');
  authMode('reset-password');
  pendingResetToken = token;
  pendingResetEmail = '';
  pendingResetVerifying = true;
  applyResetPasswordView();
  $('panel').hidden = true;
  $('login').hidden = false;
  syncGuestNavState();
  window.scrollTo({ top: 0, behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth' });
  try {
    const res = await api('auth/verify-reset-token', { token });
    if (window.currentAuthMode !== 'reset-password' || pendingResetToken !== token) return;
    pendingResetEmail = res.masked_email || '';
    pendingResetVerifying = false;
    applyResetPasswordView();
    $('password')?.focus({ preventScroll: true });
  } catch (e) {
    if (window.currentAuthMode !== 'reset-password') return;
    pendingResetToken = '';
    pendingResetEmail = '';
    pendingResetVerifying = false;
    authMode('forgot');
    setAuthNotice(e.message || (window.__t ? window.__t('js.reset_link_invalid_or_expired', 'Şifre sıfırlama bağlantısı geçersiz veya süresi dolmuş. Yeni bir bağlantı iste.'):'Şifre sıfırlama bağlantısı geçersiz veya süresi dolmuş. Yeni bir bağlantı iste.'), 'error');
    $('email')?.focus({ preventScroll: true });
  }
}

async function sendAuthCode(purpose, button) {
  const email = $('email').value.trim();
  if (!email || !email.includes('@')) {
    setAuthNotice((window.__t ? window.__t('js.please_enter_a_valid_email_address', 'Lütfen geçerli bir e-posta adresi gir.'):'Lütfen geçerli bir e-posta adresi gir.'), 'error');
    $('email').focus();
    return false;
  }
  message(); setAuthNotice();
  if (button) button.disabled = true;
  try {
    const res = await api('auth/send-code', { email, purpose });
    if (purpose === 'register') lastSentRegisterEmail = email.toLowerCase();
    setAuthNotice(res.message || (window.__t ? window.__t('js.verification_code_sent_to_your_email', 'Doğrulama kodu e-postana gönderildi.'):'Doğrulama kodu e-postana gönderildi.'), 'saved');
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

$('toggleRecoveryModeBtn')?.addEventListener('click', () => {
  setRecoveryMode(!usingRecoveryCode);
  (usingRecoveryCode ? $('recoveryCodeInput') : $('authCode'))?.focus();
});

$('registerResendCode')?.addEventListener('click', async () => {
  if (window.currentAuthMode === 'login-2fa') {
    if (!pendingTwoFa?.challenge_token || codeCountdown) return;
    message(); setAuthNotice();
    const btn = $('registerResendCode');
    if (btn) btn.disabled = true;
    try {
      const res = await api('auth/2fa/resend', { challenge_token: pendingTwoFa.challenge_token });
      if (res.challenge_token) pendingTwoFa.challenge_token = res.challenge_token;
      setAuthNotice(res.message || (window.__t ? window.__t('js.new_verification_code_sent', 'Yeni doğrulama kodu gönderildi.'):'Yeni doğrulama kodu gönderildi.'), 'saved');
      startCodeCountdown(btn, 60);
      $('authCode')?.focus();
    } catch (e) {
      setAuthNotice(e.message, 'error');
      if (btn && !codeCountdown) btn.disabled = false;
    }
    return;
  }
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
      setAuthNotice((window.__t ? window.__t('js.password_must_be_at_least_10', 'Şifre en az 10 karakter olmalı.'):'Şifre en az 10 karakter olmalı.'), 'error');
      $('password').focus();
      return;
    }
    if (password !== $('confirmPassword').value) {
      setAuthNotice((window.__t ? window.__t('js.passwords_do_not_match_check_again', 'Şifreler eşleşmiyor. Tekrar kontrol et.'):'Şifreler eşleşmiyor. Tekrar kontrol et.'), 'error');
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
    setButtonLabel($('loginButton'), (window.__t ? window.__t('js.sending_code', 'Kod gönderiliyor…'):'Kod gönderiliyor…'));
    try {
      const sent = await sendAuthCode('register', $('registerResendCode'));
      if (sent) {
        registerStep = 'verify';
        applyRegisterView();
        $('authCode')?.focus();
      } else {
        setButtonLabel($('loginButton'), (window.__t ? window.__t('js.continue', 'Devam et'):'Devam et'));
      }
    } finally {
      setAuthControlsDisabled(false);
    }
    return;
  }

  if (mode === 'forgot') {
    const targetEmail = (forgotStep === 'sent' && lastSentResetEmail) ? lastSentResetEmail : email;
    if (forgotStep === 'sent' && codeCountdown) return;
    await requestPasswordResetLink(targetEmail);
    return;
  }

  if (mode === 'reset-password') {
    if (pendingResetVerifying || !pendingResetToken) return;
    if (password.length < 10) {
      setAuthNotice((window.__t ? window.__t('js.password_must_be_at_least_10', 'Şifre en az 10 karakter olmalı.'):'Şifre en az 10 karakter olmalı.'), 'error');
      $('password').focus();
      return;
    }
    if (password !== $('confirmPassword').value) {
      setAuthNotice((window.__t ? window.__t('js.passwords_do_not_match_check_again', 'Şifreler eşleşmiyor. Tekrar kontrol et.'):'Şifreler eşleşmiyor. Tekrar kontrol et.'), 'error');
      $('confirmPassword').focus();
      return;
    }
    AkisCommon.resetPasswordToggles($('loginForm'));
    setAuthControlsDisabled(true);
    setButtonLabel($('loginButton'), (window.__t ? window.__t('js.updating_password', 'Şifre güncelleniyor…'):'Şifre güncelleniyor…'));
    try {
      const result = await api('auth/reset-password', { token: pendingResetToken, new_password: password });
      $('password').value = '';
      $('confirmPassword').value = '';
      AkisCommon.resetPasswordToggles($('loginForm'));
      pendingResetToken = '';
      pendingResetEmail = '';
      if (document.body.classList.contains('authenticated')) {
        showAuth(false);
      }
      authMode('login');
      $('panel').hidden = true;
      $('login').hidden = false;
      syncGuestNavState();
      setAuthNotice(result.message, 'saved');
      window.AkisCommon?.toast?.(
        window.__t ? window.__t('js.reset_your_password', 'Şifreni sıfırla') : 'Şifreni sıfırla',
        result.message,
      );
      $('email')?.focus();
    } catch (e) {
      setAuthNotice(e.message, 'error');
      setButtonLabel($('loginButton'), (window.__t ? window.__t('js.update_password', 'Şifreyi güncelle'):'Şifreyi güncelle'));
    } finally {
      setAuthControlsDisabled(false);
    }
    return;
  }

  const code = (mode === 'login-2fa' && usingRecoveryCode)
    ? ($('recoveryCodeInput')?.value.trim() || '')
    : ($('authCode')?.value.trim() || '');
  if ((mode === 'register' || (mode === 'login-2fa' && !usingRecoveryCode)) && !/^\d{6}$/.test(code)) {
    setAuthNotice((window.__t ? window.__t('js.please_enter_the_6_digit_code', 'Lütfen e-postana gelen 6 haneli doğrulama kodunu gir.'):'Lütfen e-postana gelen 6 haneli doğrulama kodunu gir.'), 'error');
    $('authCode').focus();
    return;
  }
  if (mode === 'login-2fa' && usingRecoveryCode && !/^[A-Za-z0-9]{4}-?[A-Za-z0-9]{4}$/.test(code)) {
    setAuthNotice((window.__t ? window.__t('js.please_enter_a_valid_recovery_code', 'Lütfen XXXX-XXXX biçiminde geçerli bir kurtarma kodu gir.'):'Lütfen XXXX-XXXX biçiminde geçerli bir kurtarma kodu gir.'), 'error');
    $('recoveryCodeInput')?.focus();
    return;
  }
  if (mode === 'login-2fa' && !pendingTwoFa?.challenge_token) {
    authMode('login');
    setAuthNotice((window.__t ? window.__t('js.verification_session_expired_please_sign', 'Doğrulama oturumunun süresi doldu. Lütfen yeniden giriş yap.'):'Doğrulama oturumunun süresi doldu. Lütfen yeniden giriş yap.'), 'error');
    return;
  }
  AkisCommon.resetPasswordToggles($('loginForm'));
  setAuthControlsDisabled(true);
  if ($('sendCodeButton')) $('sendCodeButton').disabled = true;
  try {
    let result;
    if (mode === 'login-2fa') {
      result = await api('auth/2fa/verify', { challenge_token: pendingTwoFa.challenge_token, code });
    } else if (mode === 'register') {
      result = await api('register', { email, password, code, remember: $('remember').checked });
    } else {
      result = await api('login', { email, password, remember: $('remember').checked });
    }
    if ((mode === 'login' || mode === 'login-2fa') && result && result.requires_2fa) {
      $('password').value = '';
      AkisCommon.resetPasswordToggles($('loginForm'));
      enterLoginTwoFa(result);
      return;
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
      announce(result.message || (window.__t ? window.__t('js.your_account_was_created_and_you', 'Hesabın oluşturuldu ve giriş yapıldı.'):'Hesabın oluşturuldu ve giriş yapıldı.'));
      $('url').focus();
    } else if (mode === 'register') {
      authMode('login');
      setAuthNotice(result.message, 'saved');
    } else {
      pendingTwoFa = null;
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
  pendingTwoFa = null;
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
  const rawVal=$('url').value;
  const parsedMulti=extractBulkUrls(rawVal);
  if(parsedMulti.items.length>=2){
    $('url').value='';
    updateDetectedPlatform();
    openBulkComposer(parsedMulti);
    return;
  }
  const value=rawVal.trim();
  if(!value){
    if(jobId)keepMainJob(jobId,currentUrl,currentJob||{status:'inspecting'});
    reset();message();updateDetectedPlatform();arrangeQueue();
    return;
  }
  if(supportedLink(value))inputTimer=setTimeout(start,150);
});
$('url').addEventListener('paste',event=>{
  const text=event.clipboardData?.getData('text')||'';
  if(!text)return;
  const parsed=extractBulkUrls(text);
  if(parsed.items.length>=2){
    event.preventDefault();
    clearTimeout(inputTimer);
    $('url').value='';
    updateDetectedPlatform();
    openBulkComposer(parsed);
  }
});
$('linkForm').addEventListener('submit',event=>{event.preventDefault();clearTimeout(inputTimer);start({force:true});});
$('pasteButton').addEventListener('click',async()=>{
  const button=$('pasteButton');button.disabled=true;
  try{
    if(!navigator.clipboard?.readText)throw new Error('clipboard-unavailable');
    const text=(await navigator.clipboard.readText()).trim();
    if($('panel').hidden)return;
    if(!text){message((window.__t ? window.__t('js.no_link_in_clipboard_copy_a', 'Panoda bir bağlantı yok. Önce video bağlantısını kopyala.'):'Panoda bir bağlantı yok. Önce video bağlantısını kopyala.'));$('url').focus();return;}
    const parsed=extractBulkUrls(text);
    if(parsed.items.length>=2){
      $('url').value='';
      updateDetectedPlatform();
      await openBulkComposer(parsed);
      return;
    }
    $('url').value=text;$('url').focus();
    $('url').dispatchEvent(new Event('input',{bubbles:true}));
    if(supportedLink(text)){clearTimeout(inputTimer);start();}
  }catch{
    if(!$('panel').hidden){message((window.__t ? window.__t('js.clipboard_access_denied_paste_manually_w', 'Panoya erişilemedi. Bağlantı alanına basılı tutarak veya Ctrl+V ile yapıştırabilirsin.'):'Panoya erişilemedi. Bağlantı alanına basılı tutarak veya Ctrl+V ile yapıştırabilirsin.'));$('url').focus();}
  }finally{button.disabled=false;}
});

const BULK_MAX_SELECT=10;
const BULK_MAX_LIST=25;
let bulkItems=[];
let bulkPreset='ask';
let bulkSeq=0;
let bulkSubmitting=false;
let bulkStorage=null;
let bulkCounts={duplicateCount:0,skippedPlaylistCount:0};

function extractBulkUrls(rawText){
  const matches=String(rawText||'').match(/https?:\/\/[^\s"'<>()]+/gi)||[];
  const items=[];
  const seen=new Set();
  let duplicateCount=0;
  let skippedPlaylistCount=0;
  let invalidCount=0;
  for(const raw of matches){
    const cleaned=raw.replace(/[.,;:!?)\]}>]+$/,'');
    const norm=window.LinktenPlatforms?.normalizeVideoUrl?.(cleaned);
    const url=norm?.url||(supportedLink(cleaned)?cleaned:'');
    const platform=norm?.platform||(typeof detectPlatform==='function'?detectPlatform(cleaned):'');
    if(!url){
      invalidCount++;
      continue;
    }
    if(platform==='Spotify'&&/open\.spotify\.com\/(playlist|album)\//i.test(url)){
      skippedPlaylistCount++;
      continue;
    }
    if(seen.has(url)){
      duplicateCount++;
      continue;
    }
    seen.add(url);
    if(items.length<BULK_MAX_LIST){
      items.push({url,platform:platform||'Video',selected:false,inHistory:false,inQueue:false,title:'',detail:''});
    }
  }
  return {items,duplicateCount,skippedPlaylistCount,invalidCount};
}

function closeBulkComposer(){
  bulkItems=[];
  bulkSeq++;
  const box=$('bulkComposer');
  if(box)box.hidden=true;
  if($('bulkList'))$('bulkList').replaceChildren();
}

function applyBulkDefaultSelection(){
  let picked=0;
  for(const item of bulkItems){
    const blocked=item.inHistory||item.inQueue;
    if(!blocked&&picked<BULK_MAX_SELECT){
      item.selected=true;
      picked++;
    }else{
      item.selected=false;
    }
  }
}

function renderBulkComposer(){
  const {duplicateCount,skippedPlaylistCount}=bulkCounts;
  const box=$('bulkComposer'),listEl=$('bulkList');
  if(!box||!listEl)return;
  if(!bulkItems.length){closeBulkComposer();return;}
  box.hidden=false;
  const selectedCount=bulkItems.filter(i=>i.selected).length;
  const historyCount=bulkItems.filter(i=>i.inHistory).length;
  const queueCount=bulkItems.filter(i=>i.inQueue).length;
  const hasSpotifyTrack=bulkItems.some(i=>i.selected&&i.platform==='Spotify');
  if(hasSpotifyTrack&&bulkPreset.startsWith('video:')){
    bulkPreset='audio:320';
  }
  for(const btn of document.querySelectorAll('#bulkPresetRow [data-bulk-preset]')){
    const preset=btn.dataset.bulkPreset||'ask';
    btn.disabled=hasSpotifyTrack&&preset.startsWith('video:');
    const activePreset=preset===bulkPreset;
    btn.classList.toggle('is-active',activePreset);
    btn.setAttribute('aria-pressed',String(activePreset));
  }
  const lt = (k, txt, p) => (window.__t ? window.__t(k, txt, p) : txt);
  const metaParts=[lt('js.n_valid_link_s', '{n} geçerli bağlantı',{n:bulkItems.length}).replace('{n}',bulkItems.length)];
  if(duplicateCount>0)metaParts.push(lt('js.n_duplicate_s_removed', '{n} tekrar çıkarıldı',{n:duplicateCount}).replace('{n}',duplicateCount));
  if(historyCount>0)metaParts.push(lt('js.n_previously_downloaded', '{n} daha önce indirildi',{n:historyCount}).replace('{n}',historyCount));
  if(queueCount>0)metaParts.push(lt('js.n_in_queue', '{n} kuyrukta',{n:queueCount}).replace('{n}',queueCount));
  if(skippedPlaylistCount>0)metaParts.push(lt('js.n_playlist_s_skipped', '{n} liste atlandı',{n:skippedPlaylistCount}).replace('{n}',skippedPlaylistCount));
  if(Number.isFinite(bulkStorage)){
    const remaining=AkisCommon.formatBytes(bulkStorage,{fallback:'0 MB'});
    metaParts.push(lt('js.bulk_storage_remaining','Boş alan: {size}',{size:remaining}));
  }
  if(bulkPreset!=='ask'){
    const [mode,quality]=bulkPreset.split(':');
    const estimated=bulkItems.filter(item=>item.selected&&item.historyMode===mode
      && String(item.historyQuality)===quality&&Number(item.historySize)>0);
    if(estimated.length){
      const bytes=estimated.reduce((total,item)=>total+Number(item.historySize),0);
      const size=AkisCommon.formatBytes(bytes,{approx:true});
      metaParts.push(lt('js.bulk_known_size','Önceki boyutlardan tahmin ({count}/{selected}): {size}',
        {count:estimated.length,selected:selectedCount,size}));
    }
  }
  if($('bulkMeta'))$('bulkMeta').textContent=metaParts.join(' · ');
  if($('bulkSkipDupesBtn'))$('bulkSkipDupesBtn').hidden=(historyCount+queueCount)===0;
  if($('bulkToggleAllBtn')){
    const maxCap=Math.min(BULK_MAX_SELECT,bulkItems.length);
    $('bulkToggleAllBtn').textContent=selectedCount>=maxCap?lt('js.clear_selection', 'Seçimi temizle'):lt('js.select_first_n', 'İlk {n} seç',{n:maxCap}).replace('{n}',maxCap);
  }

  const frag=document.createDocumentFragment();
  for(const item of bulkItems){
    const row=document.createElement('div');
    row.className='bulk-row'+(item.selected?' is-selected':'');

    const cb=document.createElement('input');
    cb.type='checkbox';
    cb.checked=item.selected;
    cb.setAttribute('aria-label',(item.title||item.url)+lt('js.select', ' seç'));
    cb.addEventListener('change',()=>{
      if(cb.checked&&bulkItems.filter(i=>i.selected).length>=BULK_MAX_SELECT){
        cb.checked=false;
        announce(lt('js.you_can_select_at_most_n', 'Tek seferde en fazla {n} bağlantı seçebilirsin.',{n:BULK_MAX_SELECT}).replace('{n}',BULK_MAX_SELECT));
        return;
      }
      item.selected=cb.checked;
      renderBulkComposer();
    });

    const iconWrap=document.createElement('span');
    iconWrap.className='bulk-row-icon';
    iconWrap.setAttribute('aria-hidden','true');
    if(typeof createPlatformSvg==='function'){
      const svg=createPlatformSvg(item.platform,item.url,14);
      if(svg)iconWrap.append(svg);
    }

    const copy=document.createElement('div');
    copy.className='bulk-row-copy';
    const titleEl=document.createElement('span');
    titleEl.className='bulk-row-title';
    titleEl.textContent=item.title||lt('js.platform_link', '{platform} bağlantısı',{platform:item.platform}).replace('{platform}',item.platform);
    const urlEl=document.createElement('span');
    urlEl.className='bulk-row-url';
    urlEl.textContent=item.url;
    copy.append(titleEl,urlEl);

    row.append(cb,iconWrap,copy);
    if(item.inQueue||item.inHistory){
      const badge=document.createElement('span');
      badge.className='bulk-badge is-warn';
      badge.textContent=item.inQueue?lt('js.already_in_queue', 'Zaten kuyrukta'):(lt('js.previously_downloaded', 'Daha önce indirildi')+(item.detail?` · ${item.detail}`:''));
      row.append(badge);
    }else{
      const pBadge=document.createElement('span');
      pBadge.className='bulk-badge';
      pBadge.textContent=item.platform;
      row.append(pBadge);
    }

    const rm=document.createElement('button');
    rm.type='button';
    rm.className='quiet bulk-remove-btn';
    rm.textContent='×';
    rm.setAttribute('aria-label',lt('js.remove_from_list', 'Listeden çıkar'));
    rm.addEventListener('click',()=>{
      bulkItems=bulkItems.filter(entry=>entry.url!==item.url);
      renderBulkComposer();
    });
    row.append(rm);
    frag.append(row);
  }
  listEl.replaceChildren(frag);

  if($('bulkFootNote')){
    if(hasSpotifyTrack){
      $('bulkFootNote').textContent=lt('js.mp3_320_kbps_mode_selected_because', 'Spotify şarkıları içerdiği için MP3 · 320 kbps modu seçildi.');
    }else if(bulkItems.length>BULK_MAX_SELECT){
      $('bulkFootNote').textContent=lt('js.a_b_selected_up_to_b', '{a}/{b} seçili · Tek seferde en fazla {b} video eklenebilir.',{a:selectedCount,b:BULK_MAX_SELECT});
    }else{
      $('bulkFootNote').textContent=lt('js.n_link_s_ready_to_queue', '{n} bağlantı sıraya eklenmeye hazır.',{n:selectedCount}).replace('{n}',selectedCount);
    }
  }
  if($('bulkEnqueueBtn')){
    $('bulkEnqueueBtn').disabled=bulkSubmitting||selectedCount===0;
    $('bulkEnqueueBtn').textContent=selectedCount?lt('js.queue_selected_n', 'Seçilenleri sıraya ekle ({n}) →',{n:selectedCount}).replace('{n}',selectedCount):lt('js.select_link', 'Bağlantı seç');
  }
}

async function openBulkComposer(parsed,{append=false}={}){
  const items=parsed?.items||[];
  if(!items.length){
    message((window.__t ? window.__t('js.no_supported_video_or_track_link', 'Desteklenen video veya şarkı bağlantısı bulunamadı.'):'Desteklenen video veya şarkı bağlantısı bulunamadı.'));
    return;
  }
  message();
  if(!append){
    bulkItems=items.map(item=>({...item}));
  }else{
    const existing=new Set(bulkItems.map(i=>i.url));
    for(const item of items){
      if(!existing.has(item.url)&&bulkItems.length<BULK_MAX_LIST){
        bulkItems.push({...item});
        existing.add(item.url);
      }
    }
  }
  const activeQueueUrls=new Set(
    typeof batchEntries!=='undefined'&&Array.isArray(batchEntries)
      ?batchEntries.filter(e=>e?.url&&['queued','inspecting','downloading','ready','complete'].includes(e.job?.status||'queued')).map(e=>e.url)
      :[]
  );
  for(const item of bulkItems){
    if(activeQueueUrls.has(item.url))item.inQueue=true;
  }
  applyBulkDefaultSelection();
  bulkStorage=null;
  bulkCounts={duplicateCount:parsed.duplicateCount||0,skippedPlaylistCount:parsed.skippedPlaylistCount||0};
  renderBulkComposer();

  if(!document.body.classList.contains('authenticated'))return;
  const seq=++bulkSeq;
  try{
    const urls=bulkItems.map(item=>item.url);
    const matches={};
    for(let offset=0;offset<urls.length;offset+=25){
      const checked=await rawApi('links/check',{urls:urls.slice(offset,offset+25)});
      if(seq!==bulkSeq)return;
      Object.assign(matches,checked?.matches);
      if(Number.isFinite(checked?.remaining_storage))bulkStorage=checked.remaining_storage;
    }
    let changed=false;
    for(const item of bulkItems){
      const match=matches[item.url];
      if(!match)continue;
      changed=true;
      item.inHistory=Boolean(match.in_history);
      item.historyMode=match.mode;
      item.historyQuality=match.quality;
      item.historySize=match.previous_size;
      item.inQueue=item.inQueue||Boolean(match.in_queue);
      if(match.title)item.title=match.title;
      if(match.quality){
        item.detail=match.mode==='audio'?`${match.quality} kbps`:(match.quality==='best'?(window.__t ? window.__t('js.source', 'Kaynak') : 'Kaynak'):`${match.quality}p`);
      }
    }
    if(changed)applyBulkDefaultSelection();
    renderBulkComposer();
  }catch{}
}

$('bulkCloseBtn')?.addEventListener('click',closeBulkComposer);
$('bulkSkipDupesBtn')?.addEventListener('click',()=>{
  applyBulkDefaultSelection();
  renderBulkComposer();
});
$('bulkToggleAllBtn')?.addEventListener('click',()=>{
  const maxCap=Math.min(BULK_MAX_SELECT,bulkItems.length);
  const selectedCount=bulkItems.filter(i=>i.selected).length;
  if(selectedCount>=maxCap){
    for(const item of bulkItems)item.selected=false;
  }else{
    let count=0;
    for(const item of bulkItems){
      item.selected=count<BULK_MAX_SELECT;
      if(item.selected)count++;
    }
  }
  renderBulkComposer();
});
$('bulkPresetRow')?.addEventListener('click',event=>{
  const btn=event.target.closest('[data-bulk-preset]');
  if(!btn||btn.disabled)return;
  bulkPreset=btn.dataset.bulkPreset||'ask';
  renderBulkComposer();
});
$('bulkPickFileBtn')?.addEventListener('click',()=>$('bulkFileInput')?.click());
$('bulkFileInput')?.addEventListener('change',async event=>{
  const file=event.target.files?.[0];
  event.target.value='';
  if(!file)return;
  if(file.size>262144){message((window.__t ? window.__t('js.text_file_cannot_exceed_256_kb', 'Metin dosyası 256 KB boyutunu geçemez.'):'Metin dosyası 256 KB boyutunu geçemez.'));return;}
  try{
    const text=await file.text();
    const parsed=extractBulkUrls(text);
    if(!parsed.items.length){message((window.__t ? window.__t('js.no_supported_links_found_in_file', 'Dosyada desteklenen bağlantı bulunamadı.'):'Dosyada desteklenen bağlantı bulunamadı.'));return;}
    await openBulkComposer(parsed,{append:bulkItems.length>0});
  }catch{message((window.__t ? window.__t('js.could_not_read_file', 'Dosya okunamadı.'):'Dosya okunamadı.'));}
});
$('bulkEnqueueBtn')?.addEventListener('click',async()=>{
  if(bulkSubmitting)return;
  const picked=bulkItems.filter(i=>i.selected).slice(0,BULK_MAX_SELECT);
  if(!picked.length)return;
  bulkSubmitting=true;
  renderBulkComposer();
  message();
  try{
    const payload={urls:picked.map(i=>i.url)};
    let modeLabel='video';
    if(bulkPreset!=='ask'){
      const [pMode,pQual]=bulkPreset.split(':');
      payload.mode=pMode;
      payload.quality=pQual==='best'?'best':Number(pQual);
      modeLabel=pMode;
    }
    const result=await api('batch',payload);
    closeBulkComposer();
    if(typeof appendBatchItems==='function'){
      const lt = (k, txt, p) => (window.__t ? window.__t(k, txt, p) : txt);
      const msgText=payload.mode
        ?lt('js.n_link_s_queued_in_selected', '{n} bağlantı seçili kalitede kuyruğa eklendi.',{n:result.items.length}).replace('{n}',result.items.length)
        :lt('js.n_link_s_queued_select_quality', '{n} bağlantı kuyruğa eklendi. Kaliteler bulunduğunda seçim yapabilirsin.',{n:result.items.length}).replace('{n}',result.items.length);
      appendBatchItems(result.items,msgText,modeLabel);
    }
    if($('downloadList'))$('downloadList').open=true;
    const batchQ=$('batchQueue');
    if(batchQ&&!batchQ.hidden){
      const reduced=window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches;
      batchQ.scrollIntoView({block:'nearest',behavior:reduced?'instant':'smooth'});
    }
  }catch(e){
    message(e.message||(window.__t ? window.__t('js.could_not_queue_links', 'Bağlantılar sıraya eklenemedi.'):'Bağlantılar sıraya eklenemedi.'));
  }finally{
    bulkSubmitting=false;
    renderBulkComposer();
  }
});

const workspaceShell=$('workspaceShell');
if(workspaceShell){
  let dragDepth=0;
  workspaceShell.addEventListener('dragenter',e=>{
    if($('linkForm')?.hidden)return;
    e.preventDefault();
    dragDepth++;
    workspaceShell.classList.add('is-drop-target');
  });
  workspaceShell.addEventListener('dragover',e=>{
    if($('linkForm')?.hidden)return;
    e.preventDefault();
  });
  workspaceShell.addEventListener('dragleave',()=>{
    dragDepth=Math.max(0,dragDepth-1);
    if(dragDepth===0)workspaceShell.classList.remove('is-drop-target');
  });
  workspaceShell.addEventListener('drop',async e=>{
    e.preventDefault();
    dragDepth=0;
    workspaceShell.classList.remove('is-drop-target');
    if($('linkForm')?.hidden)return;
    const file=e.dataTransfer?.files?.[0];
    if(file){
      if(file.size>262144){message((window.__t ? window.__t('js.text_file_cannot_exceed_256_kb', 'Metin dosyası 256 KB boyutunu geçemez.'):'Metin dosyası 256 KB boyutunu geçemez.'));return;}
      const text=await file.text().catch(()=>'');
      const parsed=extractBulkUrls(text);
      if(parsed.items.length===1){
        $('url').value=parsed.items[0].url;$('url').focus();updateDetectedPlatform();start();
      }else if(parsed.items.length>=2){
        await openBulkComposer(parsed);
      }else{
        message((window.__t ? window.__t('js.no_supported_links_found_in_the', 'Bırakılan dosyada desteklenen bağlantı bulunamadı.'):'Bırakılan dosyada desteklenen bağlantı bulunamadı.'));
      }
      return;
    }
    const text=e.dataTransfer?.getData('text')||'';
    if(!text)return;
    const parsed=extractBulkUrls(text);
    if(parsed.items.length>=2){
      await openBulkComposer(parsed);
    }else if(parsed.items.length===1){
      $('url').value=parsed.items[0].url;$('url').focus();updateDetectedPlatform();start();
    }
  });
}
async function start(options={}){
  const automaticBest=options.automaticBest===true;
  const force=options.force===true;
  if(addingLinks)return;
  const rawUrl=$('url').value.trim();updateDetectedPlatform(); if(!rawUrl)return;
  const normalizedLink=window.LinktenPlatforms?.normalizeVideoUrl?.(rawUrl);
  const url=normalizedLink?.url||rawUrl;
  if(!supportedLink(url)){
    if(!/:\/\//.test(url)&&!/^[\w-]+\.[a-z]{2,}/i.test(url)&&url.length>=2&&typeof window.LinktenOpenMusicSearch==='function'){
      message((window.__t ? window.__t('js.this_doesn_t_look_like_a', 'Bu bir bağlantı değil gibi görünüyor. Şarkı aramak ister misin?'):'Bu bir bağlantı değil gibi görünüyor. Şarkı aramak ister misin?'));
      const box=$('message');
      const btn=document.createElement('button');
      btn.type='button';btn.className='message-action';btn.textContent=(window.__t ? window.__t('js.search_in_find_song', 'Şarkı bul’da ara →'):'Şarkı bul’da ara →');
      btn.addEventListener('click',()=>{message();window.LinktenOpenMusicSearch(url);});
      box?.append(' ',btn);
      return;
    }
    message((window.__t ? window.__t('js.enter_a_valid_public_https_link', 'Geçerli, herkese açık ve desteklenen bir HTTPS bağlantısı gir.'):'Geçerli, herkese açık ve desteklenen bir HTTPS bağlantısı gir.'));
    $('url').focus();
    return;
  }
  if(url===currentUrl&&(active||readyForSelection))return;
  if(!force&&url===currentUrl&&currentJob?.status==='complete')return;
  if(jobId){keepMainJob(jobId,currentUrl,currentJob||{status:'inspecting'});}
  if(inspectAbortController){inspectAbortController.abort();inspectAbortController=null;}
  inspectAbortController=typeof AbortController==='function'?new AbortController():null;
  clearFilePreview();resetDownloadedFileState();selectedQuality=null;selectedVideoIndex=1;currentJob=null;currentUrl=url;
  $('fileOptions').open=false;
  $('retryButton').hidden=true;$('transferDetails').textContent='';
  if($('videoEntries'))$('videoEntries').hidden=true;
  if($('spotifyCollection')){$('spotifyCollection').hidden=true;$('spotifyCollection').replaceChildren();}
  $('result')?.classList.remove('is-spotify-wide','is-spotify-xl');
  const token=++generation;jobId=null; autoDownloadJobId=null; message(); clearTimeout(timer); setActive(true);
  arrangeQueue();
  jobQuality=null; readyForSelection=false; $('qualitySettings').hidden=true;
  $('result').hidden=false; $('video').hidden=true; $('completed').hidden=true; $('busy').hidden=false;
  setProgress(); $('statusText').textContent=(window.__t ? window.__t('js.fetching_video_details', 'Video bilgileri alınıyor…'):'Video bilgileri alınıyor…');
  try {
    const result=await rawApi('inspect',automaticBest?{url,quality:'best',mode:'video',include_photos:true}:{url,include_photos:true,photo_choice:true},{signal:inspectAbortController?.signal});
    if(token!==generation)return; jobId=result.id;arrangeQueue();$('cancelButton').disabled=false;
    const snapMatch=statusSnapshot?.data?.items?.find(item=>item.id===jobId);
    if(snapMatch)applyMainJobState(snapMatch,generation,statusRenderVersion);
    if(active)watchJobProgress(token);
  } catch(e){
    if(e?.name==='AbortError')return;
    if(token===generation){message(e.message);$('busy').hidden=true;$('result').hidden=true;setActive(false);announce((window.__t ? window.__t('js.could_not_prepare_video', 'Video hazırlanamadı.'):'Video hazırlanamadı.'));}
  } finally {
    if(token===generation)inspectAbortController=null;
  }
}
function duration(seconds){if(!seconds)return '';const total=Math.round(seconds);return `${Math.floor(total/60)} dk ${total%60} sn`;}
function transferDetails(job){
  const phase={iphone:window.__t?.('js.preparing_iphone_copy','iPhone için hazırlanıyor')||'iPhone için hazırlanıyor',photos:window.__t?.('js.preparing_photos','Fotoğraflar hazırlanıyor…')||'Fotoğraflar hazırlanıyor…',match:(window.__t ? window.__t('js.matching_audio_source', 'Ses kaynağı eşleştiriliyor'):'Ses kaynağı eşleştiriliyor'),download:(window.__t ? window.__t('js.downloading', 'İndiriliyor'):'İndiriliyor'),merge:(window.__t ? window.__t('js.merging_audio_and_video', 'Ses ve video birleştiriliyor'):'Ses ve video birleştiriliyor'),convert:(window.__t ? window.__t('js.converting_file', 'Dosya dönüştürülüyor'):'Dosya dönüştürülüyor'),verify:(window.__t ? window.__t('js.checking_file', 'Dosya kontrol ediliyor'):'Dosya kontrol ediliyor'),retry:(window.__t ? window.__t('js.connection_lost_retrying_automatically', 'Bağlantı kesildi · otomatik yeniden deneniyor'):'Bağlantı kesildi · otomatik yeniden deneniyor')}[job.phase];
  const parts=phase?[phase]:[];
  const downloaded=AkisCommon.formatBytes(job.downloaded_bytes);
  const total=AkisCommon.formatBytes(job.total_bytes);
  if(downloaded)parts.push(total?downloaded+' / '+total:downloaded);
  const speed=AkisCommon.formatBytes(job.speed);
  if(speed)parts.push(speed+'/sn');
  if(job.eta&&job.phase==='download')parts.push(window.__t ? window.__t('js.about_dur_left', 'yaklaşık {dur} kaldı',{dur:duration(job.eta)}):'yaklaşık '+duration(job.eta)+' kaldı');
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
    link.textContent = source.title || (window.__t ? window.__t('js.open_matching_item', 'Eşleşen kaydı aç'):'Eşleşen kaydı aç');
  }
}
function applyMainJobState(job, token){
  if(token!==generation||!job)return true;
  currentJob=job;
  $('retryButton').hidden=!['error','cancelled'].includes(job.status);
  $('transferDetails').textContent=transferDetails(job);
  renderSpotifySource(job);
  if(job.title){
    $('video').hidden=false; $('title').textContent=job.title;
    if(typeof setPlatformBadge==='function')setPlatformBadge($('platform'),job.platform,job.url||currentUrl);
    else $('platform').textContent=job.platform||'';
    document.querySelector('#video .video-layout')?.classList.toggle('is-square-cover',job.platform==='Spotify');
    const isCol=job.spotify_kind==='playlist'||job.spotify_kind==='album';
    const colPlatform=job.collection_platform||job.platform||'Spotify';
    let colInfo=job.duration?fileClock(job.duration):'';
    if(isCol){
      const owner=(job.spotify_owner||'').trim();
      const showOwner=owner&&owner.toLowerCase()!=='spotify'&&owner.toLowerCase()!==colPlatform.toLowerCase();
      const colTracks=job.spotify_tracks||[];
      const totalDur=colTracks.reduce((s,t)=>s+(Number(t.duration)||0),0);
      const durText=totalDur>=3600?Math.floor(totalDur/3600)+' sa '+Math.floor((totalDur%3600)/60)+' dk':totalDur>0?Math.round(totalDur/60)+' dk':'';
      const unitWord=colPlatform==='Spotify'?(window.__t ? window.__t('js.tracks_2', 'şarkı'):'şarkı'):(window.__t ? window.__t('js.item_s', 'öğe'):'öğe');
      colInfo=[job.spotify_kind==='album'?(window.__t ? window.__t('js.album', 'Albüm'):'Albüm'):(window.__t ? window.__t('js.playlist_2', 'Çalma listesi'):'Çalma listesi'),showOwner?owner:'',((job.spotify_total||colTracks.length)+' '+unitWord),durText].filter(Boolean).join(' · ');
    }
    $('duration').textContent=colInfo;
    setResultThumbnail(job.thumbnail);
  }
  if(job.quality!==undefined&&job.quality!==null){
    $('chosenQuality').textContent=qualityLabel(job);
  }else{$('chosenQuality').textContent='';}
  if(job.status==='ready'&&!job.auto_prepare){
    resetDownloadedFileState();
    selectedQuality=null;inspectedJob=job;selectedVideoIndex=job.selected_video||1;
    if(job.spotify_kind==='playlist'||job.spotify_kind==='album'){
      if($('videoEntries'))$('videoEntries').hidden=true;
      $('qualitySettings').hidden=true;
      renderSpotifyCollection(job);
      readyForSelection=true;setActive(false);$('busy').hidden=true;
      const listPlat=job.collection_platform||job.platform||'Spotify';
      announce((listPlat==='Spotify'?(window.__t ? window.__t('js.spotify_playlist', 'Spotify listesi'):'Spotify listesi'):(window.__t ? window.__t('js.platform_playlist', '{platform} çalma listesi',{platform:listPlat}):listPlat+' çalma listesi'))+(window.__t ? window.__t('js.loaded_select_the_tracks_you_want', ' yüklendi. İndirmek istediğin içerikleri seç.'):' yüklendi. İndirmek istediğin içerikleri seç.'));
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
    announce(job.photo_post?flowText('Fotoğraf ve video seçenekleri hazır.','Photo and video options are ready.'):flowText('Dosya seçenekleri hazır.','File options are ready.'));
    return true;
  } else if(job.status==='complete'){
    resetDownloadedFileState();
    if($('videoEntries'))$('videoEntries').hidden=true;
    $('busy').hidden=true; $('completed').hidden=false; setActive(false);
    renderCompletedMedia(job);$('file').href='api/jobs/'+encodeURIComponent(jobId)+'/file';
    const sbNote=$('sponsorblockNote');
    if(sbNote){const sbText=sponsorblockSummaryText(job);sbNote.textContent=sbText;sbNote.hidden=!sbText;}
    if(lastCompletedToastId!==jobId){
      lastCompletedToastId=jobId;
      window.AkisCommon?.toast?.((window.__t ? window.__t('js.your_file_is_ready', 'Dosyan hazır'):'Dosyan hazır'),job.title||(window.__t ? window.__t('js.you_can_download_your_file_right', 'Dosyanı hemen indirebilirsin.'):'Dosyanı hemen indirebilirsin.'));
    }
    if(autoDownloadJobId&&autoDownloadJobId===jobId){
      autoDownloadJobId=null;
      if(typeof triggerAutoDownload==='function')triggerAutoDownload('api/jobs/'+encodeURIComponent(jobId)+'/file');
      announce((window.__t ? window.__t('js.file_ready_download_started', 'Dosya hazır, indirme başlatıldı.'):'Dosya hazır, indirme başlatıldı.'));
    }else{
      announce((window.__t ? window.__t('js.video_ready_you_can_download_the', 'Video hazır. Dosyayı indirebilirsin.'):'Video hazır. Dosyayı indirebilirsin.'));
    }
    return true;
  } else if(job.status==='cancelled'){
    if($('videoEntries'))$('videoEntries').hidden=true;
    $('busy').hidden=true;setActive(false);$('chosenQuality').textContent=(window.__t ? window.__t('js.task_cancelled', 'İşlem iptal edildi.'):'İşlem iptal edildi.');announce((window.__t ? window.__t('js.task_cancelled', 'İşlem iptal edildi.'):'İşlem iptal edildi.'));return true;
  } else if(job.status==='error'){
    if($('videoEntries'))$('videoEntries').hidden=true;
    $('busy').hidden=true; setActive(false); if(job.upgrade)upgradePending=true; message(job.error); announce((window.__t ? window.__t('js.could_not_prepare_video', 'Video hazırlanamadı.'):'Video hazırlanamadı.')); return true;
  } else {
    if($('videoEntries'))$('videoEntries').hidden=true;
    $('statusText').textContent=job.status==='queued'&&job.recovered?queueRecoveryText():job.status==='cancelling'?(window.__t ? window.__t('js.cancelling', 'İptal ediliyor…'):'İptal ediliyor…'):job.status==='queued'?(window.__t ? window.__t('js.waiting_in_queue', 'Sırada bekliyor…'):'Sırada bekliyor…'):job.status==='inspecting'?(window.__t ? window.__t('js.fetching_video_details', 'Video bilgileri alınıyor…'):'Video bilgileri alınıyor…'):(window.__t ? window.__t('js.preparing_video', 'Video hazırlanıyor…'):'Video hazırlanıyor…');
    if(job.status==='downloading'&&['match','download','merge','convert','iphone','verify','retry','photos'].includes(job.phase)){
      const phaseLabel=transferDetails(job).split(' · ')[0];
      if(phaseLabel)$('statusText').textContent=phaseLabel;
    }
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
  pollInFlight++;
  try {
    const job=await api('jobs/'+encodeURIComponent(jobId)); if(token!==generation||renderVersion!==statusRenderVersion)return;
    if (pollFailures) announce((window.__t ? window.__t('js.reconnected', 'Bağlantı yeniden kuruldu.'):'Bağlantı yeniden kuruldu.'));
    pollFailures = 0;
    notice.hidden = true;
    const finished = applyMainJobState(job, token);
    if(finished) return;
    if(hasActiveSse())watchJobProgress(token);
    else timer=setTimeout(()=>poll(token),document.hidden?5000:job.status==='inspecting'?750:1000);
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
    if($('video').hidden&&$('retryButton').hidden)$('result').hidden=true;
  } finally {
    pollInFlight = Math.max(0, pollInFlight - 1);
  }
}
window.addEventListener('online',()=>{
  if(document.body.classList.contains('authenticated')){
    sseErrorCount=0;
    if(!hasActiveSse()){closeJobStream();openJobStream();}
  }
  if(active&&jobId&&!hasActiveSse()){invalidateStatus();poll(generation);}
});
document.addEventListener('visibilitychange',()=>{
  if(!document.hidden&&!$('panel').hidden&&!hasActiveSse()){
    invalidateStatus();
    const hasBatch=typeof batchEntries!=='undefined'&&batchEntries.length>0;
    if(!sseSource&&(document.body.classList.contains('authenticated')||(active&&jobId)||hasBatch)){
      sseErrorCount=0;
      openJobStream();
    }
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
  if ($('googleSignInBtn')) setButtonLabel($('googleSignInBtn'), (window.__t ? window.__t('js.continue_with_google', 'Google ile devam et'):'Google ile devam et'));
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
              setAuthNotice((window.__t ? window.__t('js.could_not_complete_google_sign_in', 'Google oturumu tamamlanamadı. Tekrar dene.'):'Google oturumu tamamlanamadı. Tekrar dene.'), 'error');
            }
            return;
          }
          message(); setAuthNotice();
          setButtonLabel($('googleSignInBtn'), (window.__t ? window.__t('js.verifying', 'Doğrulanıyor…'):'Doğrulanıyor…'));
          try {
            const result = await api('auth/google', { access_token: response.access_token });
            if (result && result.requires_2fa) {
              enterLoginTwoFa(result);
              return;
            }
            resetCodeCountdown();
            setAuthNotice();
            if (maybeRedirectNext()) return;
            showAuth(true);
            $('login').hidden = true;
            $('panel').hidden = false;
            syncGuestNavState();
            $('url').focus();
          } catch (e) {
            setAuthNotice(e.message || (window.__t ? window.__t('js.google_sign_in_failed', 'Google ile giriş başarısız oldu.'):'Google ile giriş başarısız oldu.'), 'error');
          } finally {
            resetGoogleButtonState();
          }
        },
        error_callback: err => {
          resetGoogleButtonState();
          if (err?.type === 'popup_failed_to_open') {
            setAuthNotice((window.__t ? window.__t('js.browser_blocked_the_popup_allow_popups', 'Tarayıcı açılır pencereyi engelledi. İzin verip tekrar dene.'):'Tarayıcı açılır pencereyi engelledi. İzin verip tekrar dene.'), 'error');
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

  if (googleTokenClient) {
    setAuthControlsDisabled(true);
    setButtonLabel($('googleSignInBtn'), 'Google bekleniyor…');
    googleTokenClient.requestAccessToken({ prompt: 'select_account' });
    return;
  }
  setAuthControlsDisabled(true);
  setButtonLabel($('googleSignInBtn'), (window.__t ? window.__t('js.preparing', 'Hazırlanıyor…'):'Hazırlanıyor…'));
  await ensureGoogleScript();
  if (googleTokenClient) {
    setButtonLabel($('googleSignInBtn'), 'Google bekleniyor…');
    googleTokenClient.requestAccessToken({ prompt: 'select_account' });
  } else {
    resetGoogleButtonState();
    setAuthNotice((window.__t ? window.__t('js.could_not_connect_to_google_service', 'Google servisine bağlanılamadı. Sayfayı yenileyip tekrar dene.'):'Google servisine bağlanılamadı. Sayfayı yenileyip tekrar dene.'), 'error');
  }
});
function applyInitialSession(result, initialHome = null) {
  googleClientId = result.google_client_id || null;
  const oauthSection = document.querySelector('.oauth-section');
  if (oauthSection && !googleClientId) oauthSection.hidden = true;
  if (resetTokenPending) {
    const tok = resetTokenPending;
    resetTokenPending = '';
    authRedirectPending = false;
    showAuth(Boolean(result.authenticated), result.authenticated ? result : null, initialHome);
    openResetPasswordFlow(tok);
    return;
  }
  if (result.authenticated && maybeRedirectNext()) return;
  showAuth(Boolean(result.authenticated), result.authenticated ? result : null, initialHome);
  if (!result.authenticated) {
    if (authRedirectPending) {
      authRedirectPending = false;
      openLoginPanel(false, (window.__t ? window.__t('js.sign_in_or_sign_up_for', 'Bu sayfaya erişmek için hesabına giriş yap veya ücretsiz kayıt ol.'):'Bu sayfaya erişmek için hesabına giriş yap veya ücretsiz kayıt ol.'));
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
if (initialHomeData?.account?.authenticated && (Array.isArray(initialHomeData.recent_items) || Array.isArray(initialHomeData.queue_items) || Array.isArray(initialHomeData.items))) {
  document.addEventListener('DOMContentLoaded', () => {
    const recentItems = Array.isArray(initialHomeData.recent_items)
      ? initialHomeData.recent_items
      : (Array.isArray(initialHomeData.items) ? initialHomeData.items : null);
    const queueItems = Array.isArray(initialHomeData.queue_items) ? initialHomeData.queue_items : null;
    applyInitialSession(initialHomeData.account, { recentItems, queueItems });
    initialHomeData = null;
  }, {once:true});
} else {
  api('session').then(result => applyInitialSession(result)).catch(() => {
  showAuth(false);
  if (resetTokenPending) {
    const tok = resetTokenPending;
    resetTokenPending = '';
    authRedirectPending = false;
    openResetPasswordFlow(tok);
    return;
  }
  if (authRedirectPending) {
    authRedirectPending = false;
    openLoginPanel(false, (window.__t ? window.__t('js.sign_in_or_sign_up_for', 'Bu sayfaya erişmek için hesabına giriş yap veya ücretsiz kayıt ol.'):'Bu sayfaya erişmek için hesabına giriş yap veya ücretsiz kayıt ol.'));
  }
  message(navigator.onLine ? (window.__t ? window.__t('js.cannot_reach_panel_refresh_the_page', 'Panele erişilemiyor. Sayfayı yenile.'):'Panele erişilemiyor. Sayfayı yenile.') : (window.__t ? window.__t('js.internet_connection_required_to_sign_in', 'Giriş yapmak için internet bağlantısı gerekiyor.'):'Giriş yapmak için internet bağlantısı gerekiyor.'));
  });
}
$('cancelButton').addEventListener('click',async()=>{
  if(!jobId)return;const current=jobId,token=generation;$('cancelButton').disabled=true;
  try{await api('jobs/'+encodeURIComponent(current)+'/cancel',{});if(token!==generation)return;clearTimeout(timer);poll(token);}
  catch(e){if(token===generation){message(e.message);$('cancelButton').disabled=false;}}
});
$('retryButton').addEventListener('click',async()=>{
  if(!jobId)return;const token=generation;$('retryButton').disabled=true;
  try{await api('jobs/'+encodeURIComponent(jobId)+'/retry',{});if(token!==generation)return;message();setActive(true);$('retryButton').hidden=true;$('busy').hidden=false;poll(token);}
  catch(e){if(token===generation)message(e.message);}finally{$('retryButton').disabled=false;}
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
    announce((window.__t ? window.__t('js.other_videos_are_already_in_the', 'Diğer videolar zaten indirme listesinde.'):'Diğer videolar zaten indirme listesinde.'));
    if($('downloadList'))$('downloadList').open=true;
    return;
  }
  const button=$('queueAllVideosButton');button.disabled=true;message();
  try{
    const result=await api('batch',{urls:remaining.map(item=>({url:currentUrl,video_index:item.index}))});
    if(typeof appendBatchItems==='function')appendBatchItems(result.items,window.__t ? window.__t('js.added_the_other_count_videos_to', 'Diğer {count} video indirme listesine eklendi.',{count:result.items.length}):'Diğer '+result.items.length+' video indirme listesine eklendi.');
    if($('downloadList'))$('downloadList').open=true;
  }catch(e){message(e.message||(window.__t ? window.__t('js.could_not_queue_videos', 'Videolar sıraya eklenemedi.'):'Videolar sıraya eklenemedi.'));}
  finally{button.disabled=false;}
});

function syncRegisterPwMeter(mode) {
  const meter = $('registerPwMeter');
  if (!meter) return;
  const activeMode = mode || window.currentAuthMode || (registering ? 'register' : 'login');
  const show = (activeMode === 'register' && registerStep !== 'verify') || (activeMode === 'reset-password' && !pendingResetVerifying);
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
    $('registerPwLabel').textContent = ready
      ? (window.__t ? window.__t('js.pw_ready_chars', '10+ karakter ✓') : '10+ karakter ✓')
      : (window.__t ? window.__t('js.pw_count_chars', '{len}/10 karakter', { len }) : `${len}/10 karakter`);
  }
}
$('password')?.addEventListener('input', () => syncRegisterPwMeter());

/* NumberFlow-style rolling digit odometer & auth craft interactions */
function getAuthQuotaTiers() {
  const lt = (k, txt, p) => (window.__t ? window.__t(k, txt, p) : txt);
  return {
    guest: {
      duration: { value: '15', unit: lt('js.min', 'dk') },
      file: { value: '500', unit: 'MB' },
      space: { value: '500', unit: 'MB' },
      caption: lt('js.1_concurrent_task_quick_trial_without', '1 eşzamanlı işlem · Hesap açmadan hızlı deneme; indirme geçmişi, iPhone için Linkten ve eklenti kapalı.'),
    },
    member: {
      duration: { value: '45', unit: lt('js.min', 'dk') },
      file: { value: '2', unit: 'GB' },
      space: { value: '4', unit: 'GB' },
      caption: lt('js.4_concurrent_60_hourly_tasks_includes', '3 eşzamanlı ve saatte 45 işlem; iPhone için Linkten, Chrome eklentisi ve senkron geçmiş dahil.'),
    },
    plus: {
      duration: { value: '120', unit: lt('js.min', 'dk') },
      file: { value: '4', unit: 'GB' },
      space: { value: '12', unit: 'GB' },
      caption: lt('js.12_concurrent_200_hourly_tasks_20', '8 eşzamanlı ve saatte 180 işlem, 120 dk video, 4 GB dosya, 12 GB alan, Linkten+ rozeti ve iris ambiyansı (ücretsiz).'),
    },
  };
}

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
  const spec = getAuthQuotaTiers()[next];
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

window.addEventListener('linkten:lang-change', () => {
  setAuthQuotaTier(activeAuthQuotaTier, { animate: false });
  if (typeof applyAuthMode === 'function' && !$('login').hidden) applyAuthMode(window.currentAuthMode);
  syncGuestNavState();
  window.refreshAudioLangPicker?.();
  if (typeof batchEntries !== 'undefined' && typeof renderBatchEntry === 'function') {
    for (const entry of batchEntries) renderBatchEntry(entry, true);
    if (typeof arrangeQueue === 'function') arrangeQueue();
  }
  if (typeof syncQueue === 'function') {
    Promise.resolve(syncQueue(batchVersion)).catch(() => {});
  }
});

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
  if (window.currentAuthMode === 'forgot' || window.currentAuthMode === 'reset-password') {
    authMode('login');
    $('email')?.focus();
    return;
  }
  if (registering && registerStep === 'verify') return;
  closeLoginPanel();
});
