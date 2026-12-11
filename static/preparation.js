/* A deliberate quality selection prepares the file. Download remains a separate action. */
let selectedQuality=null,disposeActivePlayer=null;

function setPreviewButtonLabel(open){
  const btn=$('previewFile'),lbl=$('previewFileLabel'),ico=btn?.querySelector('.preview-toggle-icon');
  if(!btn)return;
  btn.setAttribute('aria-expanded',String(open));
  btn.classList.toggle('is-open',open);
  if(ico){
    ico.innerHTML=open
      ?'<path d="m18 15-6-6-6 6" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/>'
      :'<polygon points="6 4 20 12 6 20 6 4"/>';
  }
  if(lbl)lbl.textContent=open?(window.__t ? window.__t('js.close_preview', 'Önizlemeyi kapat'):'Önizlemeyi kapat'):(window.__t ? window.__t('js.preview', 'Önizle'):'Önizle');
  else btn.textContent=open?(window.__t ? window.__t('js.close_preview', 'Önizlemeyi kapat'):'Önizlemeyi kapat'):(window.__t ? window.__t('js.preview', 'Önizle'):'Önizle');
}

function setPreviewCardAmbient(url){
  const fp=$('filePreview'),img=$('previewAmbientImg');
  if(!fp||!img)return;
  if(url&&/^https:\/\//.test(url)){
    if(img.getAttribute('src')!==url)img.src=url;
    img.hidden=false;
    fp.classList.add('has-ambient');
  }else{
    img.hidden=true;
    img.removeAttribute('src');
    fp.classList.remove('has-ambient');
  }
}
$('previewAmbientImg')?.addEventListener('error',()=>setPreviewCardAmbient(null));

function dockPreviewInsideResult(){
  const fp=$('filePreview'),res=$('result'),anchor=res?.querySelector('.result-retry-actions');
  if(!fp||!res)return;
  fp.classList.remove('glass','is-standalone','has-ambient');
  if($('closePreviewButton'))$('closePreviewButton').hidden=true;
  if($('previewKindBadge'))$('previewKindBadge').hidden=true;
  if($('previewMetaPills')){$('previewMetaPills').hidden=true;$('previewMetaPills').replaceChildren();}
  setPreviewCardAmbient(null);
  if(fp.parentElement!==res)res.insertBefore(fp,anchor||null);
}

function dockPreviewStandalone(job){
  const fp=$('filePreview'),res=$('result');
  if(!fp||!res)return;
  if(fp.previousElementSibling!==res)res.after(fp);
  fp.classList.add('glass','is-standalone');
  if($('closePreviewButton'))$('closePreviewButton').hidden=false;
  const badge=$('previewKindBadge');
  if(badge){
    badge.hidden=false;
    const isAnimImg=job?.mode!=='audio'&&(job?.clip_format==='gif'||job?.clip_format==='webp');
    badge.innerHTML=job?.mode==='audio'
      ?'<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true"><path d="M9 17V6l10-2v11"/><circle cx="6" cy="17" r="2.5"/><circle cx="16" cy="15" r="2.5"/></svg>'
      :isAnimImg
        ?'<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true"><rect x="3" y="4" width="18" height="16" rx="2.5"/><circle cx="8.5" cy="9.5" r="1.5"/><path d="m21 15-4.5-4.5L7 20"/></svg>'
        :'<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true"><polygon points="6 4 20 12 6 20 6 4"/></svg>';
  }
  const pills=$('previewMetaPills');
  if(pills){
    pills.replaceChildren();
    const metaItems=[
      job?.platform?{platform:job.platform}:'',
      typeof qualityLabel==='function'?qualityLabel(job):'',
      AkisCommon.formatBytes(job?.size),
      job?.duration?duration(job.duration):''
    ].filter(Boolean);
    for(const item of metaItems){
      const pill=document.createElement('span');
      pill.className='preview-meta-pill';
      if(typeof item==='object'&&item.platform&&typeof setPlatformBadge==='function'){
        pill.classList.add('is-platform');
        setPlatformBadge(pill,item.platform,typeof currentUrl!=='undefined'?currentUrl:'',12);
      }else{
        pill.textContent=typeof item==='object'?item.platform:item;
      }
      pills.append(pill);
    }
    pills.hidden=!metaItems.length;
  }
  setPreviewCardAmbient(job?.thumbnail);
}

function clearFilePreview(){
  if(disposeActivePlayer){try{disposeActivePlayer();}catch{}disposeActivePlayer=null;}
  for(const media of $('previewContent').querySelectorAll('video,audio')){media.pause();media.removeAttribute('src');media.load();}
  $('previewContent').replaceChildren();$('filePreview').hidden=true;
  $('previewNotice').textContent='';
  setPreviewButtonLabel(false);
  dockPreviewInsideResult();
  $('result').classList.remove('is-photo');delete $('previewContent').dataset.photoJob;closePhotoViewer();
}

function renderCompletedMedia(job){
  const photos=job.media_type==='image';
  $('result').classList.toggle('is-photo',photos);$('result').setAttribute('aria-label',photos?(window.__t ? window.__t('js.photo_post', 'Fotoğraf gönderisi'):'Fotoğraf gönderisi'):(window.__t ? window.__t('js.video_task', 'Video işlemi'):'Video işlemi'));
  $('file').hidden=photos;$('previewFile').hidden=photos;
  const shareBtn=$('shareJobButton');
  if(shareBtn){
    shareBtn.hidden=photos||!document.body.classList.contains('authenticated');
    shareBtn.disabled=false;
  }
  const shareBox=$('shareLinkBox');
  if(shareBox&&shareBox.dataset.jobId!==jobId){
    shareBox.hidden=true;
    if($('shareLinkInput'))$('shareLinkInput').value='';
    delete shareBox.dataset.token;
    shareBox.dataset.jobId=jobId||'';
  }
  const subBtn=$('subtitleFileButton');
  if(subBtn){
    const hasSidecar=!photos&&['srt','vtt'].includes(job.subtitle_mode);
    subBtn.hidden=!hasSidecar;
    if(hasSidecar){
      subBtn.href='api/jobs/'+encodeURIComponent(jobId)+'/subtitles';
      subBtn.textContent=(window.__t ? window.__t('js.subtitles', 'Altyazı ('):'Altyazı (')+String(job.subtitle_mode).toUpperCase()+')';
    }
  }
  setPreviewButtonLabel(!$('filePreview').hidden&&!photos);
  $('chosenQuality').textContent=photos?job.image_count+(window.__t ? window.__t('js.photos', ' fotoğraf'):' fotoğraf'):qualityLabel(job);
  if(photos){
    dockPreviewInsideResult();
    if($('previewContent').dataset.photoJob!==jobId){clearFilePreview();$('result').classList.add('is-photo');renderPhotoGallery(job);}
    if(!$('result').classList.contains('has-ambient')&&Array.isArray(job.items)&&job.items.length&&typeof setAmbientSource==='function'){
      setAmbientSource(photoEndpoint(jobId,job.items[0].index??0)+'?inline=1');
    }
  }else{$('filePreview').querySelector('h3').textContent=(window.__t ? window.__t('js.file_preview', 'Dosya önizlemesi'):'Dosya önizlemesi');}
}

function formatClock(sec){
  if(!Number.isFinite(sec)||sec<0)return '0:00';
  const total=Math.floor(sec),h=Math.floor(total/3600),m=Math.floor((total%3600)/60),s=total%60;
  return h>0?`${h}:${String(m).padStart(2,'0')}:${String(s).padStart(2,'0')}`:`${m}:${String(s).padStart(2,'0')}`;
}

const PLAYER_ICONS={
  play:'<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path d="M7 5.2v13.6c0 .7.78 1.13 1.38.76l11-6.8a.9.9 0 0 0 0-1.52l-11-6.8A.9.9 0 0 0 7 5.2Z" fill="currentColor" stroke="none"/></svg>',
  pause:'<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><rect x="6.5" y="5" width="4" height="14" rx="1.3" fill="currentColor" stroke="none"/><rect x="13.5" y="5" width="4" height="14" rx="1.3" fill="currentColor" stroke="none"/></svg>',
  replay:'<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path d="M3 12a9 9 0 1 0 3-6.7M3 4v5h5"/></svg>',
  volHigh:'<svg viewBox="0 0 24 24" width="17" height="17" aria-hidden="true"><path d="M11 5 6 9H3v6h3l5 4V5Z"/><path d="M15.5 8.5a5 5 0 0 1 0 7M18.5 6a8.5 8.5 0 0 1 0 12"/></svg>',
  volLow:'<svg viewBox="0 0 24 24" width="17" height="17" aria-hidden="true"><path d="M11 5 6 9H3v6h3l5 4V5Z"/><path d="M15.5 8.5a5 5 0 0 1 0 7"/></svg>',
  volMute:'<svg viewBox="0 0 24 24" width="17" height="17" aria-hidden="true"><path d="M11 5 6 9H3v6h3l5 4V5Z"/><path d="m22 9-6 6m0-6 6 6"/></svg>',
  fsEnter:'<svg viewBox="0 0 24 24" width="17" height="17" aria-hidden="true"><path d="M8 3H5a2 2 0 0 0-2 2v3m18 0V5a2 2 0 0 0-2-2h-3m0 18h3a2 2 0 0 0 2-2v-3M3 16v3a2 2 0 0 0 2 2h3"/></svg>',
  fsExit:'<svg viewBox="0 0 24 24" width="17" height="17" aria-hidden="true"><path d="M8 3v3a2 2 0 0 1-2 2H3m18 0h-3a2 2 0 0 1-2-2V3m0 18v-3a2 2 0 0 1 2-2h3M3 16h3a2 2 0 0 1 2 2v3"/></svg>',
  pip:'<svg viewBox="0 0 24 24" width="17" height="17" aria-hidden="true"><rect x="2" y="4" width="20" height="15" rx="2.5"/><rect x="12" y="11" width="8" height="6" rx="1.2" fill="currentColor"/></svg>'
};

function createScrubber(media,fallbackDuration=0){
  const wrap=document.createElement('div');
  wrap.className='akis-scrubber';
  wrap.tabIndex=0;
  wrap.setAttribute('role','slider');
  wrap.setAttribute('aria-label','Oynatma konumu');
  wrap.setAttribute('aria-valuemin','0');
  wrap.setAttribute('aria-valuemax','100');
  wrap.setAttribute('aria-valuenow','0');

  const track=document.createElement('div');track.className='akis-scrub-track';
  const buf=document.createElement('span');buf.className='akis-scrub-buf';
  const fill=document.createElement('span');fill.className='akis-scrub-fill';
  const thumb=document.createElement('span');thumb.className='akis-scrub-thumb';
  const tip=document.createElement('span');tip.className='akis-scrub-tip';tip.hidden=true;
  track.append(buf,fill,thumb);
  wrap.append(track,tip);

  let dragging=false;
  const getDur=()=>Number.isFinite(media.duration)&&media.duration>0?media.duration:(Number(fallbackDuration)||0);

  function sync(){
    const dur=getDur(),cur=Number.isFinite(media.currentTime)?media.currentTime:0;
    const pct=dur>0?Math.max(0,Math.min(100,(cur/dur)*100)):0;
    fill.style.width=pct+'%';
    thumb.style.left=pct+'%';
    wrap.setAttribute('aria-valuenow',String(Math.round(pct)));
    wrap.setAttribute('aria-valuetext',`${formatClock(cur)} / ${formatClock(dur)}`);
    if(dur>0&&media.buffered?.length){
      try{
        const end=media.buffered.end(media.buffered.length-1);
        buf.style.width=Math.max(0,Math.min(100,(end/dur)*100))+'%';
      }catch{}
    }else buf.style.width='0%';
  }

  function ratioFromEvent(e){
    const rect=wrap.getBoundingClientRect();
    if(!rect.width)return 0;
    return Math.max(0,Math.min(1,(e.clientX-rect.left)/rect.width));
  }

  function updateTip(e){
    const dur=getDur();
    if(dur<=0){tip.hidden=true;return;}
    const r=ratioFromEvent(e);
    tip.textContent=formatClock(r*dur);
    tip.style.left=(r*100)+'%';
    tip.hidden=false;
  }

  function seekToEvent(e){
    const dur=getDur();
    if(dur<=0)return;
    const r=ratioFromEvent(e);
    try{media.currentTime=r*dur;}catch{}
    sync();
  }

  wrap.addEventListener('pointermove',e=>{updateTip(e);if(dragging)seekToEvent(e);});
  wrap.addEventListener('pointerleave',()=>{if(!dragging)tip.hidden=true;});
  wrap.addEventListener('pointerdown',e=>{
    if(e.button!==0&&e.pointerType==='mouse')return;
    dragging=true;wrap.classList.add('is-dragging');
    try{wrap.setPointerCapture(e.pointerId);}catch{}
    seekToEvent(e);updateTip(e);
  });
  const endDrag=e=>{
    if(!dragging)return;
    dragging=false;wrap.classList.remove('is-dragging');
    try{wrap.releasePointerCapture(e.pointerId);}catch{}
    tip.hidden=true;
  };
  wrap.addEventListener('pointerup',endDrag);
  wrap.addEventListener('pointercancel',endDrag);
  wrap.addEventListener('keydown',e=>{
    const dur=getDur();if(dur<=0)return;
    if(e.key==='ArrowRight'||e.key==='ArrowLeft'){
      e.preventDefault();e.stopPropagation();
      media.currentTime=Math.max(0,Math.min(dur,(media.currentTime||0)+(e.key==='ArrowRight'?5:-5)));
      sync();
    }
  });

  media.addEventListener('timeupdate',sync);
  media.addEventListener('loadedmetadata',sync);
  media.addEventListener('durationchange',sync);
  media.addEventListener('progress',sync);
  sync();
  return {el:wrap,sync,isDragging:()=>dragging};
}

function buildCustomVideoPlayer(video,job){
  const root=document.createElement('div');
  root.className='akis-player is-video';
  root.tabIndex=0;
  root.setAttribute('aria-label',(job?.title||'Video')+(window.__t ? window.__t('js.player', ' oynatıcısı'):' oynatıcısı'));

  const stage=document.createElement('div');
  stage.className='akis-video-stage';

  if(job?.thumbnail&&/^https:\/\//.test(job.thumbnail)){
    video.poster=job.thumbnail;
    const bg=document.createElement('img');
    bg.className='akis-stage-backdrop';
    bg.src=job.thumbnail;bg.alt='';bg.referrerPolicy='no-referrer';
    bg.addEventListener('error',()=>bg.remove());
    stage.append(bg);
  }

  const spinner=document.createElement('div');
  spinner.className='akis-spinner';spinner.setAttribute('aria-hidden','true');

  const bigPlay=document.createElement('button');
  bigPlay.type='button';bigPlay.className='akis-big-play';
  bigPlay.setAttribute('aria-label',(window.__t ? window.__t('js.play_video', 'Videoyu oynat'):'Videoyu oynat'));
  bigPlay.innerHTML=PLAYER_ICONS.play;

  const badgeBar=document.createElement('div');
  badgeBar.className='akis-stage-top';
  const orientPill=document.createElement('button');
  orientPill.type='button';orientPill.className='akis-stage-pill';orientPill.hidden=true;
  let cinemaWide=false;
  orientPill.textContent=(window.__t ? window.__t('js.theater_mode', 'Sinema görünümü'):'Sinema görünümü');
  orientPill.addEventListener('click',e=>{
    e.stopPropagation();
    cinemaWide=!cinemaWide;
    root.classList.toggle('is-cinema-wide',cinemaWide);
    orientPill.textContent=cinemaWide?(window.__t ? window.__t('js.vertical_frame', 'Dikey çerçeve'):'Dikey çerçeve'):(window.__t ? window.__t('js.theater_mode', 'Sinema görünümü'):'Sinema görünümü');
  });
  badgeBar.append(orientPill);

  const controls=document.createElement('div');
  controls.className='akis-controls';
  const scrubber=createScrubber(video,job?.duration);

  const row=document.createElement('div');row.className='akis-bar-row';
  const left=document.createElement('div');left.className='akis-bar-left';
  const right=document.createElement('div');right.className='akis-bar-right';

  const playBtn=document.createElement('button');
  playBtn.type='button';playBtn.className='akis-ctrl-btn';playBtn.setAttribute('aria-label','Oynat');
  playBtn.innerHTML=PLAYER_ICONS.play;

  const volGroup=document.createElement('div');volGroup.className='akis-vol-group';
  const muteBtn=document.createElement('button');
  muteBtn.type='button';muteBtn.className='akis-ctrl-btn';muteBtn.setAttribute('aria-label',(window.__t ? window.__t('js.mute', 'Sesi kapat'):'Sesi kapat'));
  muteBtn.innerHTML=PLAYER_ICONS.volHigh;
  const volInput=document.createElement('input');
  volInput.type='range';volInput.className='akis-vol-slider';
  volInput.min='0';volInput.max='1';volInput.step='0.02';volInput.value='1';
  volInput.setAttribute('aria-label',(window.__t ? window.__t('js.volume', 'Ses düzeyi'):'Ses düzeyi'));
  volGroup.append(muteBtn,volInput);

  const timeEl=document.createElement('span');
  timeEl.className='akis-time';
  timeEl.innerHTML='<strong class="akis-time-cur">0:00</strong><span> / </span><span class="akis-time-dur">'+(job?.duration?formatClock(job.duration):'0:00')+'</span>';
  const curSpan=timeEl.querySelector('.akis-time-cur'),durSpan=timeEl.querySelector('.akis-time-dur');

  const speeds=[1,1.25,1.5,2,0.75];
  let speedIdx=0;
  const speedBtn=document.createElement('button');
  speedBtn.type='button';speedBtn.className='akis-speed-btn';speedBtn.textContent='1x';
  speedBtn.setAttribute('aria-label',(window.__t ? window.__t('js.playback_speed_1x', 'Oynatma hızı: 1x'):'Oynatma hızı: 1x'));
  speedBtn.title=(window.__t ? window.__t('js.playback_speed', 'Oynatma hızı'):'Oynatma hızı');
  speedBtn.addEventListener('click',()=>{
    speedIdx=(speedIdx+1)%speeds.length;
    const rate=speeds[speedIdx];
    video.playbackRate=rate;
    speedBtn.textContent=rate+'x';
    const speedLabel=(window.__t ? window.__t('js.playback_speed_2', 'Oynatma hızı: '):'Oynatma hızı: ')+rate+'x';
    speedBtn.setAttribute('aria-label',speedLabel);
    speedBtn.title=speedLabel;
  });

  const pipBtn=document.createElement('button');
  pipBtn.type='button';pipBtn.className='akis-ctrl-btn';pipBtn.setAttribute('aria-label',(window.__t ? window.__t('js.picture_in_picture', 'Pencere içinde pencere'):'Pencere içinde pencere'));
  pipBtn.title=(window.__t ? window.__t('js.picture_in_picture', 'Pencere içinde pencere'):'Pencere içinde pencere');pipBtn.innerHTML=PLAYER_ICONS.pip;
  pipBtn.hidden=!(document.pictureInPictureEnabled&&!video.disablePictureInPicture);
  pipBtn.addEventListener('click',async()=>{
    try{
      if(document.pictureInPictureElement)await document.exitPictureInPicture();
      else await video.requestPictureInPicture();
    }catch{}
  });

  const fsEnterLabel=(window.__t ? window.__t('js.fullscreen', 'Tam ekran'):'Tam ekran');
  const fsBtn=document.createElement('button');
  fsBtn.type='button';fsBtn.className='akis-ctrl-btn';fsBtn.setAttribute('aria-label',fsEnterLabel);
  fsBtn.title=fsEnterLabel;fsBtn.innerHTML=PLAYER_ICONS.fsEnter;

  left.append(playBtn,volGroup,timeEl);
  right.append(speedBtn,pipBtn,fsBtn);
  row.append(left,right);
  controls.append(scrubber.el,row);

  stage.append(video,spinner,bigPlay,badgeBar,controls);
  root.append(stage);

  let idleTimer=null;
  function clearIdle(){clearTimeout(idleTimer);root.classList.remove('is-idle');}
  function scheduleIdle(){
    clearIdle();
    if(video.paused||video.ended||scrubber.isDragging())return;
    idleTimer=setTimeout(()=>{if(!video.paused&&!video.ended&&!scrubber.isDragging())root.classList.add('is-idle');},2300);
  }

  function togglePlay(){
    if(root.classList.contains('has-error'))return;
    if(video.paused||video.ended){video.play().catch(()=>{});}
    else video.pause();
  }

  function toggleFullscreen(){
    if(document.fullscreenElement){document.exitFullscreen?.().catch(()=>{});return;}
    if(stage.requestFullscreen){stage.requestFullscreen().catch(()=>{});}
    else if(video.webkitEnterFullscreen){try{video.webkitEnterFullscreen();}catch{}}
  }

  function syncPlayState(){
    const playing=!video.paused&&!video.ended;
    root.classList.toggle('is-playing',playing);
    root.classList.toggle('is-ended',video.ended);
    const icon=video.ended?PLAYER_ICONS.replay:(playing?PLAYER_ICONS.pause:PLAYER_ICONS.play);
    playBtn.innerHTML=icon;
    playBtn.setAttribute('aria-label',playing?(window.__t ? window.__t('js.player_pause', 'Duraklat'):'Duraklat'):(video.ended?(window.__t ? window.__t('js.player_replay', 'Yeniden oynat'):'Yeniden oynat'):(window.__t ? window.__t('js.player_play', 'Oynat'):'Oynat')));
    bigPlay.innerHTML=video.ended?PLAYER_ICONS.replay:PLAYER_ICONS.play;
    bigPlay.setAttribute('aria-label',video.ended?(window.__t ? window.__t('js.player_replay', 'Yeniden oynat'):'Yeniden oynat'):(window.__t ? window.__t('js.play_video', 'Videoyu oynat'):'Videoyu oynat'));
    if(playing)scheduleIdle();else clearIdle();
  }

  function syncVolume(){
    const v=video.muted?0:video.volume;
    volInput.value=String(v);
    volInput.style.setProperty('--vol-pct',Math.round(v*100)+'%');
    muteBtn.innerHTML=v===0?PLAYER_ICONS.volMute:(v<0.5?PLAYER_ICONS.volLow:PLAYER_ICONS.volHigh);
    muteBtn.setAttribute('aria-label',v===0?(window.__t ? window.__t('js.unmute', 'Sesi aç'):'Sesi aç'):(window.__t ? window.__t('js.mute', 'Sesi kapat'):'Sesi kapat'));
  }

  function syncTime(){
    curSpan.textContent=formatClock(video.currentTime||0);
    const d=Number.isFinite(video.duration)&&video.duration>0?video.duration:(Number(job?.duration)||0);
    durSpan.textContent=formatClock(d);
  }

  function syncFs(){
    const isFs=Boolean(document.fullscreenElement);
    root.classList.toggle('is-fullscreen',isFs);
    fsBtn.innerHTML=isFs?PLAYER_ICONS.fsExit:PLAYER_ICONS.fsEnter;
    const fsLabel=isFs?(window.__t ? window.__t('js.exit_fullscreen', 'Tam ekrandan çık'):'Tam ekrandan çık'):(window.__t ? window.__t('js.fullscreen', 'Tam ekran'):'Tam ekran');
    fsBtn.setAttribute('aria-label',fsLabel);
    fsBtn.title=fsLabel;
  }

  playBtn.addEventListener('click',togglePlay);
  bigPlay.addEventListener('click',e=>{e.stopPropagation();togglePlay();});
  video.addEventListener('click',togglePlay);
  video.addEventListener('dblclick',toggleFullscreen);
  muteBtn.addEventListener('click',()=>{
    if(video.muted||video.volume===0){video.muted=false;if(video.volume===0)video.volume=0.8;}
    else video.muted=true;
    syncVolume();
  });
  volInput.addEventListener('input',()=>{
    const val=Number(volInput.value);
    video.volume=val;video.muted=val===0;
    syncVolume();
  });
  fsBtn.addEventListener('click',toggleFullscreen);

  stage.addEventListener('pointermove',scheduleIdle);
  stage.addEventListener('pointerdown',scheduleIdle);
  controls.addEventListener('pointerenter',clearIdle);

  function syncDimensions(){
    if(video.videoWidth&&video.videoHeight){
      const portrait=video.videoHeight>video.videoWidth*1.06;
      root.classList.toggle('is-portrait',portrait);
      orientPill.hidden=!portrait;
    }
  }

  video.addEventListener('play',()=>{stopAllAudioPreviews();syncPlayState();});
  video.addEventListener('pause',syncPlayState);
  video.addEventListener('ended',syncPlayState);
  video.addEventListener('waiting',()=>root.classList.add('is-buffering'));
  video.addEventListener('playing',()=>{root.classList.remove('is-buffering');syncPlayState();});
  video.addEventListener('canplay',()=>root.classList.remove('is-buffering'));
  video.addEventListener('timeupdate',syncTime);
  video.addEventListener('volumechange',syncVolume);
  video.addEventListener('loadedmetadata',()=>{syncTime();syncDimensions();});
  video.addEventListener('loadeddata',syncDimensions);
  video.addEventListener('resize',syncDimensions);
  video.addEventListener('error',()=>{root.classList.remove('is-buffering','is-playing');root.classList.add('has-error');clearIdle();});

  root.addEventListener('keydown',e=>{
    if(e.target.closest('input'))return;
    if((e.key===' '||e.key==='k'||e.key==='K')&&!e.target.closest('button')){e.preventDefault();togglePlay();}
    else if(e.key==='m'||e.key==='M'){e.preventDefault();muteBtn.click();}
    else if(e.key==='f'||e.key==='F'){e.preventDefault();toggleFullscreen();}
    else if(e.key==='ArrowRight'||e.key==='ArrowLeft'){
      const d=Number.isFinite(video.duration)?video.duration:0;
      if(d>0){e.preventDefault();video.currentTime=Math.max(0,Math.min(d,(video.currentTime||0)+(e.key==='ArrowRight'?5:-5)));}
    }
  });

  document.addEventListener('fullscreenchange',syncFs);
  syncVolume();syncTime();syncPlayState();syncDimensions();

  return {
    el:root,
    dispose(){
      clearTimeout(idleTimer);
      document.removeEventListener('fullscreenchange',syncFs);
    }
  };
}

function buildCustomAudioPlayer(audio,job,opts={}){
  const compact=Boolean(opts.compact);
  const root=document.createElement('div');
  root.className='akis-player is-audio'+(compact?' is-compact':'');

  const top=document.createElement('div');top.className='akis-audio-main';

  if(!compact){
    const art=document.createElement('div');art.className='akis-audio-art';
    art.innerHTML='<svg viewBox="0 0 24 24" width="22" height="22" aria-hidden="true"><path d="M9 17V6l10-2v11"/><circle cx="6" cy="17" r="2.5"/><circle cx="16" cy="15" r="2.5"/></svg>';
    if(job?.thumbnail&&/^https:\/\//.test(job.thumbnail)){
      const img=document.createElement('img');
      img.src=job.thumbnail;img.alt='';img.referrerPolicy='no-referrer';
      img.addEventListener('error',()=>img.remove());
      art.append(img);
    }
    const eq=document.createElement('span');eq.className='akis-eq';eq.setAttribute('aria-hidden','true');
    eq.innerHTML='<i></i><i></i><i></i>';
    art.append(eq);
    top.append(art);
  }

  const playBtn=document.createElement('button');
  playBtn.type='button';playBtn.className='akis-audio-play';playBtn.setAttribute('aria-label',(window.__t ? window.__t('js.play_audio', 'Sesi oynat'):'Sesi oynat'));
  playBtn.innerHTML=PLAYER_ICONS.play;

  const body=document.createElement('div');body.className='akis-audio-body';
  if(!compact){
    const head=document.createElement('div');head.className='akis-audio-head';
    const title=document.createElement('strong');title.className='akis-audio-title';
    title.textContent=job?.title||(window.__t ? window.__t('js.audio_file', 'Ses dosyası'):'Ses dosyası');
    const sub=document.createElement('span');sub.className='akis-audio-sub';
    sub.textContent=[typeof qualityLabel==='function'?qualityLabel(job):'MP3',AkisCommon.formatBytes(job?.size)].filter(Boolean).join(' · ');
    head.append(title,sub);
    body.append(head);
  }

  const scrubber=createScrubber(audio,opts.fallbackDuration??job?.duration??0);
  const foot=document.createElement('div');foot.className='akis-audio-foot';
  const timeEl=document.createElement('span');timeEl.className='akis-time';
  const initDur=opts.fallbackDuration??job?.duration??0;
  timeEl.innerHTML='<strong class="akis-time-cur">0:00</strong><span> / </span><span class="akis-time-dur">'+(initDur?formatClock(initDur):'0:00')+'</span>';
  const curSpan=timeEl.querySelector('.akis-time-cur'),durSpan=timeEl.querySelector('.akis-time-dur');

  const actions=document.createElement('div');actions.className='akis-audio-actions';
  const muteBtn=document.createElement('button');
  muteBtn.type='button';muteBtn.className='akis-ctrl-btn';muteBtn.setAttribute('aria-label',(window.__t ? window.__t('js.mute', 'Sesi kapat'):'Sesi kapat'));
  muteBtn.innerHTML=PLAYER_ICONS.volHigh;

  const speeds=[1,1.25,1.5,2,0.75];
  let speedIdx=0;
  const speedBtn=document.createElement('button');
  speedBtn.type='button';speedBtn.className='akis-speed-btn';speedBtn.textContent='1x';
  const initSpeedLabel=(window.__t ? window.__t('js.playback_speed_1x', 'Oynatma hızı: 1x'):'Oynatma hızı: 1x');
  speedBtn.setAttribute('aria-label',initSpeedLabel);
  speedBtn.title=(window.__t ? window.__t('js.playback_speed', 'Oynatma hızı'):'Oynatma hızı');
  speedBtn.addEventListener('click',()=>{
    speedIdx=(speedIdx+1)%speeds.length;
    const rate=speeds[speedIdx];
    audio.playbackRate=rate;
    speedBtn.textContent=rate+'x';
    const speedLabel=(window.__t ? window.__t('js.playback_speed_2', 'Oynatma hızı: '):'Oynatma hızı: ')+rate+'x';
    speedBtn.setAttribute('aria-label',speedLabel);
    speedBtn.title=speedLabel;
  });

  actions.append(muteBtn);
  if(!compact)actions.append(speedBtn);
  foot.append(timeEl,actions);
  body.append(scrubber.el,foot);

  if(compact)top.append(playBtn,body);
  else top.append(body,playBtn);
  root.append(top,audio);

  function syncPlay(){
    const playing=!audio.paused&&!audio.ended;
    root.classList.toggle('is-playing',playing);
    playBtn.innerHTML=audio.ended?PLAYER_ICONS.replay:(playing?PLAYER_ICONS.pause:PLAYER_ICONS.play);
    playBtn.setAttribute('aria-label',playing?'Duraklat':(window.__t ? window.__t('js.play_audio', 'Sesi oynat'):'Sesi oynat'));
  }
  function syncTime(){
    curSpan.textContent=formatClock(audio.currentTime||0);
    const d=Number.isFinite(audio.duration)&&audio.duration>0?audio.duration:(Number(initDur)||0);
    durSpan.textContent=formatClock(d);
  }
  function syncVol(){
    const muted=audio.muted||audio.volume===0;
    muteBtn.innerHTML=muted?PLAYER_ICONS.volMute:PLAYER_ICONS.volHigh;
    muteBtn.setAttribute('aria-label',muted?(window.__t ? window.__t('js.unmute', 'Sesi aç'):'Sesi aç'):(window.__t ? window.__t('js.mute', 'Sesi kapat'):'Sesi kapat'));
  }

  playBtn.addEventListener('click',()=>{
    if(root.classList.contains('has-error'))return;
    if(audio.paused||audio.ended)audio.play().catch(()=>{});
    else audio.pause();
  });
  muteBtn.addEventListener('click',()=>{audio.muted=!audio.muted;syncVol();});
  function onAudioError(){root.classList.add('has-error');}
  audio.addEventListener('play',syncPlay);
  audio.addEventListener('pause',syncPlay);
  audio.addEventListener('ended',syncPlay);
  audio.addEventListener('timeupdate',syncTime);
  audio.addEventListener('loadedmetadata',syncTime);
  audio.addEventListener('durationchange',syncTime);
  audio.addEventListener('volumechange',syncVol);
  audio.addEventListener('error',onAudioError);
  syncPlay();syncTime();syncVol();

  return {
    el:root,
    dispose(){
      audio.removeEventListener('play',syncPlay);
      audio.removeEventListener('pause',syncPlay);
      audio.removeEventListener('ended',syncPlay);
      audio.removeEventListener('timeupdate',syncTime);
      audio.removeEventListener('loadedmetadata',syncTime);
      audio.removeEventListener('durationchange',syncTime);
      audio.removeEventListener('volumechange',syncVol);
      audio.removeEventListener('error',onAudioError);
      try{audio.pause();}catch{}
    }
  };
}
window.AkisBuildAudioPlayer=buildCustomAudioPlayer;

$('closePreviewButton')?.addEventListener('click',()=>{
  clearFilePreview();
  $('previewFile')?.focus();
});

$('previewFile').addEventListener('click',()=>{
  if(!$('filePreview').hidden){clearFilePreview();return;}
  if(currentJob?.status!=='complete'||!jobId)return;
  stopAllAudioPreviews();
  const id=encodeURIComponent(jobId),job=currentJob;
  dockPreviewStandalone(job);
  $('filePreview').hidden=false;
  setPreviewButtonLabel(true);
  $('previewNotice').textContent='';
  const isAudio=job.mode==='audio';
  const isAnimImg=!isAudio&&(job.clip_format==='gif'||job.clip_format==='webp');
  if(isAnimImg){
    const wrap=document.createElement('div');wrap.className='akis-animated-preview';
    const img=document.createElement('img');
    img.src='api/jobs/'+id+'/watch';
    img.alt=job.title||(window.__t ? window.__t('js.prepared_file', 'Hazırlanan dosya'):'Hazırlanan dosya');
    img.addEventListener('error',()=>{
      if(img.isConnected){
        $('previewNotice').textContent=(window.__t ? window.__t('js.file_could_not_play_in_this', 'Dosya bu tarayıcıda oynatılamadı veya süresi doldu. Dosyayı indirerek açabilir ya da yeniden hazırlayabilirsin.'):'Dosya bu tarayıcıda oynatılamadı veya süresi doldu. Dosyayı indirerek açabilir ya da yeniden hazırlayabilirsin.');
      }
    });
    wrap.append(img);
    $('previewContent').append(wrap);
  }else{
    const media=document.createElement(isAudio?'audio':'video');
    media.preload='metadata';media.setAttribute('playsinline','');
    media.setAttribute('aria-label',job.title||(window.__t ? window.__t('js.prepared_file', 'Hazırlanan dosya'):'Hazırlanan dosya'));
    media.addEventListener('error',()=>{
      if(media.isConnected){
        $('previewNotice').textContent=(window.__t ? window.__t('js.file_could_not_play_in_this', 'Dosya bu tarayıcıda oynatılamadı veya süresi doldu. Dosyayı indirerek açabilir ya da yeniden hazırlayabilirsin.'):'Dosya bu tarayıcıda oynatılamadı veya süresi doldu. Dosyayı indirerek açabilir ya da yeniden hazırlayabilirsin.');
      }
    });
    const player=isAudio?buildCustomAudioPlayer(media,job):buildCustomVideoPlayer(media,job);
    disposeActivePlayer=()=>player.dispose();
    $('previewContent').append(player.el);
    media.src='api/jobs/'+id+'/watch';
  }
  const reduced=window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches;
  $('filePreview').scrollIntoView({block:'nearest',behavior:reduced?'instant':'smooth'});
});

function photoSize(bytes){
  return AkisCommon.formatBytes(bytes);
}
function photoIcon(type){
  const span=document.createElement('span');span.className='photo-icon';span.setAttribute('aria-hidden','true');
  const paths={download:'M12 3v12m-5-5 5 5 5-5M5 20h14',expand:'M8 3H3v5m13-5h5v5M3 16v5h5m13-5v5h-5',close:'m6 6 12 12M6 18 18 6',previous:'m15 5-7 7 7 7',next:'m9 5 7 7-7 7'};
  span.innerHTML='<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="'+paths[type]+'"/></svg>';
  return span;
}
let photoViewer=null,viewerImage=null,viewerAmbient=null,viewerIndex=0,viewerItems=[],viewerJob=null,viewerTrigger=null,viewerSeq=0;
function closePhotoViewer(){if(photoViewer?.open)photoViewer.close();if(viewerImage)viewerImage.removeAttribute('src');if(viewerAmbient){viewerAmbient.removeAttribute('src');viewerAmbient.hidden=true;}photoViewer?.classList.remove('has-ambient');viewerItems=[];viewerJob=null;}
function photoEndpoint(id,index){const n=Number.parseInt(index,10);return 'api/jobs/'+encodeURIComponent(id)+'/items/'+(Number.isFinite(n)&&n>=0?n:0)+'/file';}
function ensurePhotoViewer(){
  if(photoViewer)return;
  photoViewer=document.createElement('dialog');photoViewer.className='photo-viewer';photoViewer.setAttribute('aria-labelledby','photoViewerTitle');
  const ambientWrap=document.createElement('div');ambientWrap.className='photo-viewer-ambient';ambientWrap.setAttribute('aria-hidden','true');
  viewerAmbient=document.createElement('img');viewerAmbient.alt='';viewerAmbient.hidden=true;
  viewerAmbient.addEventListener('error',()=>{viewerAmbient.hidden=true;photoViewer.classList.remove('has-ambient');});
  ambientWrap.append(viewerAmbient);
  const bar=document.createElement('div');bar.className='photo-viewer-bar';
  const heading=document.createElement('h2');heading.id='photoViewerTitle';
  const actions=document.createElement('div');actions.className='photo-viewer-actions';
  const save=document.createElement('a');save.id='photoViewerSave';save.className='button';save.append(photoIcon('download'),document.createTextNode((window.__t ? window.__t('js.download_2', 'İndir'):'İndir')));
  const close=document.createElement('button');close.type='button';close.className='quiet';close.autofocus=true;close.setAttribute('aria-label',(window.__t ? window.__t('js.close_enlarged_photo', 'Büyütülmüş görseli kapat'):'Büyütülmüş görseli kapat'));close.append(photoIcon('close'));close.addEventListener('click',()=>photoViewer.close());
  actions.append(save,close);bar.append(heading,actions);
  const stage=document.createElement('div');stage.className='photo-viewer-stage';viewerImage=document.createElement('img');stage.append(viewerImage);
  viewerImage.addEventListener('error',()=>{$('photoViewerNotice').textContent=(window.__t ? window.__t('js.could_not_open_photo_prepare_the', 'Görsel açılamadı. Gönderiyi yeniden hazırla.'):'Görsel açılamadı. Gönderiyi yeniden hazırla.');});
  const footer=document.createElement('div');footer.className='photo-viewer-footer';
  for(const [key,label,direction] of [['previous',(window.__t ? window.__t('js.previous_image', 'Önceki görsel'):'Önceki görsel'),-1],['next',(window.__t ? window.__t('js.next_image', 'Sonraki görsel'):'Sonraki görsel'),1]]){
    const button=document.createElement('button');button.type='button';button.className='quiet';button.id='photoViewer'+key;button.setAttribute('aria-label',label);button.append(photoIcon(key));button.addEventListener('click',()=>showPhoto(viewerIndex+direction));footer.append(button);
  }
  const notice=document.createElement('p');notice.id='photoViewerNotice';notice.className='hint';notice.setAttribute('role','status');footer.firstChild.after(notice);
  photoViewer.append(ambientWrap,bar,stage,footer);document.body.append(photoViewer);
  photoViewer.addEventListener('keydown',event=>{if(event.key==='ArrowLeft'||event.key==='ArrowRight'){event.preventDefault();showPhoto(viewerIndex+(event.key==='ArrowRight'?1:-1));}});
  photoViewer.addEventListener('click',event=>{const r=photoViewer.getBoundingClientRect();if(event.target===photoViewer&&(event.clientX<r.left||event.clientX>r.right||event.clientY<r.top||event.clientY>r.bottom))photoViewer.close();});
  photoViewer.addEventListener('close',()=>{document.body.classList.remove('photo-viewer-open');viewerImage.removeAttribute('src');if(viewerAmbient){viewerAmbient.removeAttribute('src');viewerAmbient.hidden=true;}photoViewer.classList.remove('has-ambient');if(viewerTrigger?.isConnected){try{viewerTrigger.focus();}catch{}}viewerTrigger=null;});
}
function showPhoto(index){
  if(index<0||index>=viewerItems.length)return;
  const seq=++viewerSeq;
  viewerIndex=index;const item=viewerItems[index],endpoint=photoEndpoint(viewerJob,item.index??index),inlineSrc=endpoint+'?inline=1';
  const lt = (k, txt, p) => (window.__t ? window.__t(k, txt, p) : txt);
  if(seq===viewerSeq){
    viewerImage.src=inlineSrc;viewerImage.alt=lt('js.photo_n', '{n}. görsel',{n:index+1}).replace('{n}',index+1);
    if(viewerAmbient){viewerAmbient.src=inlineSrc;viewerAmbient.hidden=false;photoViewer.classList.add('has-ambient');}
  }
  $('photoViewerTitle').textContent=lt('js.photo_n_total', '{n}. görsel / {total}',{n:index+1,total:viewerItems.length}).replace('{n}',index+1).replace('{total}',viewerItems.length);
  $('photoViewerSave').href=endpoint;$('photoViewerSave').setAttribute('aria-label',lt('js.download_photo_n', '{n}. görseli indir',{n:index+1}).replace('{n}',index+1));
  $('photoViewerprevious').disabled=index===0;$('photoViewernext').disabled=index===viewerItems.length-1;
  $('photoViewerNotice').textContent=[item.width&&item.height?item.width+' × '+item.height:'',photoSize(item.size)].filter(Boolean).join(' · ');
}
function renderPhotoGallery(job){
  const lt = (k, txt, p) => (window.__t ? window.__t(k, txt, p) : txt);
  const id=jobId,items=job.items||[],gallery=document.createElement('div');gallery.className='photo-gallery';gallery.dataset.count=String(items.length);
  $('filePreview').hidden=false;$('filePreview').querySelector('h3').textContent=lt('js.n_photo_s', '{n} görsel',{n:items.length}).replace('{n}',items.length);
  $('previewNotice').textContent=items.length>1?(window.__t ? window.__t('js.tap_a_photo_to_enlarge_download', 'Büyütmek için görsele dokun. Hepsini tek seferde veya ayrı ayrı indirebilirsin.'):'Büyütmek için görsele dokun. Hepsini tek seferde veya ayrı ayrı indirebilirsin.'):(window.__t ? window.__t('js.tap_the_photo_to_enlarge_you', 'Büyütmek için görsele dokun. Görseli doğrudan indirebilirsin.'):'Büyütmek için görsele dokun. Görseli doğrudan indirebilirsin.');
  $('previewContent').dataset.photoJob=id;
  if(items.length>1){
    const bar=document.createElement('div');bar.className='photo-gallery-bar';
    const saveAll=document.createElement('a');saveAll.className='button photo-save-all';
    saveAll.href='api/jobs/'+encodeURIComponent(id)+'/archive';
    saveAll.append(document.createTextNode((window.__t ? window.__t('js.download_all_zip', 'Tümünü indir (.zip)'):'Tümünü indir (.zip)')),photoIcon('download'));
    bar.append(saveAll);
    $('previewContent').append(bar);
  }
  for(const [index,item] of items.entries()){
    const endpoint=photoEndpoint(id,item.index??index),figure=document.createElement('figure');figure.className='photo-tile';
    const frame=document.createElement('div');frame.className='photo-tile-frame';
    const expand=document.createElement('button');expand.type='button';expand.className='photo-expand';expand.setAttribute('aria-label',lt('js.enlarge_photo_n', '{n}. görseli büyüt',{n:index+1}).replace('{n}',index+1));expand.setAttribute('aria-haspopup','dialog');
    const image=document.createElement('img');image.src=endpoint+'?inline=1';image.alt=lt('js.photo_n', '{n}. görsel',{n:index+1}).replace('{n}',index+1);image.loading=index<2?'eager':'lazy';
    const expandIcon=photoIcon('expand');expandIcon.classList.add('photo-expand-hint');expand.append(image,expandIcon);
    expand.addEventListener('click',()=>{ensurePhotoViewer();viewerTrigger=expand;viewerItems=items;viewerJob=id;showPhoto(index);photoViewer.showModal();document.body.classList.add('photo-viewer-open');});
    const quick=document.createElement('a');quick.className='photo-quick-save';quick.href=endpoint;quick.setAttribute('aria-label',lt('js.download_photo_n', '{n}. görseli indir',{n:index+1}).replace('{n}',index+1));quick.title=lt('js.download_photo', 'Görseli indir');quick.append(photoIcon('download'));
    const caption=document.createElement('figcaption'),copy=document.createElement('div'),title=document.createElement('strong'),meta=document.createElement('span');
    title.textContent=lt('js.photo_n', '{n}. görsel',{n:index+1}).replace('{n}',index+1);meta.textContent=[item.width&&item.height?item.width+' × '+item.height:'',photoSize(item.size)].filter(Boolean).join(' · ');copy.append(title,meta);
    const save=document.createElement('a');save.className='button photo-save';save.href=endpoint;save.append(document.createTextNode(lt('js.download_photo_n', '{n}. görseli indir',{n:index+1}).replace('{n}',index+1)),photoIcon('download'));
    caption.append(copy,save);frame.append(expand,quick);figure.append(frame,caption);gallery.append(figure);
    image.addEventListener('error',()=>{if(!frame.isConnected)return;frame.classList.add('photo-load-error');$('previewNotice').textContent=(window.__t ? window.__t('js.a_photo_could_not_load_it', 'Bir görsel yüklenemedi. Dosyanın süresi dolmuş olabilir; gönderiyi yeniden hazırla.'):'Bir görsel yüklenemedi. Dosyanın süresi dolmuş olabilir; gönderiyi yeniden hazırla.');});
  }
  $('previewContent').append(gallery);
}

$('subtitleModeSelect')?.addEventListener('change',()=>{
  if(typeof syncPowerOptionVisibility==='function')syncPowerOptionVisibility(outputMode,inspectedJob);
});
$('clipFormatSelect')?.addEventListener('change',()=>{
  if(typeof handleClipFormatChange==='function')handleClipFormatChange(inspectedJob);
  if(typeof syncPowerOptionVisibility==='function')syncPowerOptionVisibility(outputMode,inspectedJob);
  if(typeof updatePrepareButton==='function'&&readyForSelection&&inspectedJob)updatePrepareButton(activeEntrySource(inspectedJob));
});
$('muteAudioToggle')?.addEventListener('change',()=>{
  if(typeof syncPowerOptionVisibility==='function')syncPowerOptionVisibility(outputMode,inspectedJob);
  if(typeof updatePrepareButton==='function'&&readyForSelection&&inspectedJob)updatePrepareButton(activeEntrySource(inspectedJob));
});
$('audioFormatSelect')?.addEventListener('change',()=>{
  const tuning=$('downloadTuning');
  const wasOpen=Boolean(tuning?.open);
  if(typeof renderQualities==='function'&&readyForSelection&&inspectedJob)renderQualities(activeEntrySource(inspectedJob)?.qualities||[]);
  if(wasOpen&&tuning)tuning.open=true;
});
$('shareJobButton')?.addEventListener('click',async()=>{
  if(!jobId)return;
  const btn=$('shareJobButton');
  btn.disabled=true;
  try{
    const res=await api('jobs/'+encodeURIComponent(jobId)+'/share',{});
    const fullUrl=new URL(res.url.replace(/^\/indir\//,''),document.baseURI).href;
    if($('shareLinkInput'))$('shareLinkInput').value=fullUrl;
    if($('shareLinkBox')){
      $('shareLinkBox').dataset.token=res.token;
      $('shareLinkBox').dataset.jobId=jobId;
      $('shareLinkBox').hidden=false;
    }
    if(navigator.clipboard?.writeText){
      try{
        await navigator.clipboard.writeText(fullUrl);
        window.AkisCommon?.toast?.(window.__t?.('js.copied','Kopyalandı')||'Kopyalandı',
          window.__t?.('js.link_copied_to_clipboard','Bağlantı panoya kopyalandı.')||'Bağlantı panoya kopyalandı.');
      }catch{}
    }
  }catch(e){
    message(e.message);
  }finally{
    btn.disabled=false;
  }
});
$('copyShareLinkButton')?.addEventListener('click',async()=>{
  const val=$('shareLinkInput')?.value||'';
  if(!val)return;
  try{
    await navigator.clipboard.writeText(val);
    window.AkisCommon?.toast?.((window.__t ? window.__t('js.copied', 'Kopyalandı'):'Kopyalandı'),(window.__t ? window.__t('js.share_link_copied_to_clipboard', 'Paylaşım bağlantısı panoya kopyalandı.'):'Paylaşım bağlantısı panoya kopyalandı.'));
  }catch{
    $('shareLinkInput')?.select();
  }
});
$('revokeShareLinkButton')?.addEventListener('click',async()=>{
  const box=$('shareLinkBox'),tok=box?.dataset?.token;
  if(!tok)return;
  try{
    const resp=await fetch('api/shares/'+encodeURIComponent(tok),{method:'DELETE',credentials:'same-origin'});
    const data=typeof AkisCommon!=='undefined'&&typeof AkisCommon.parseJsonSafe==='function'
      ?await AkisCommon.parseJsonSafe(resp)
      :await resp.json().catch(()=>({}));
    if(resp.status===401&&typeof showAuth==='function'&&document.body.classList.contains('authenticated')){
      if(typeof invalidateStatus==='function')invalidateStatus();
      showAuth(false);
    }
    if(!resp.ok)throw new Error(data?.error||(window.__t ? window.__t('js.could_not_revoke_share_link', 'Paylaşım iptal edilemedi.'):'Paylaşım iptal edilemedi.'));
    box.hidden=true;
    delete box.dataset.token;
    if($('shareLinkInput'))$('shareLinkInput').value='';
    window.AkisCommon?.toast?.((window.__t ? window.__t('js.share_link_revoked', 'Paylaşım iptal edildi'):'Paylaşım iptal edildi'),(window.__t ? window.__t('js.link_is_no_longer_accessible', 'Bağlantı artık erişilebilir değil.'):'Bağlantı artık erişilebilir değil.'));
  }catch(e){
    message(e.message);
  }
});
