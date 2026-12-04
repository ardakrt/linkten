/* Batch cards retain focus between polling updates; no account data is cached offline. */
let batchEntries=[],batchTimer=null,batchVersion=0,queueArchiveName='',pendingAutoZip=null;
function setQueueArchiveName(name){queueArchiveName=String(name||'').trim();}
function isSpotifyCollectionJob(job){return job?.spotify_kind==='playlist'||job?.spotify_kind==='album';}
function triggerAutoDownload(url){
  if(!url)return;
  const link=document.createElement('a');
  link.href=url;link.rel='noopener';link.style.display='none';
  document.body.append(link);link.click();
  setTimeout(()=>link.remove(),1000);
}
function registerAutoZipBatch(ids,name){
  const list=Array.isArray(ids)?ids.filter(Boolean):[];
  if(!list.length)return;
  setQueueArchiveName(name);
  pendingAutoZip={ids:new Set(list),name:String(name||'').trim(),triggered:false};
}
function arrangeQueue(){
  batchEntries=batchEntries.filter(entry=>{if(['cancelling','cancelled'].includes(entry.job.status)){entry.element?.remove();return false;}return true;});
  const unfinished=['queued','inspecting','ready','downloading','cancelling'];
  const others=batchEntries.filter(entry=>entry.id!==jobId);
  const previous=others.filter(entry=>!unfinished.includes(entry.job.status));
  const activeRank=status=>status==='downloading'?0:status==='inspecting'?1:status==='ready'?2:status==='queued'?3:4;
  const visible=others.filter(entry=>unfinished.includes(entry.job.status)).sort((a,b)=>activeRank(a.job.status)-activeRank(b.job.status));
  for(const entry of batchEntries)entry.element.hidden=entry.id===jobId;
  for(const [container,entries] of [[$('batchItems'),visible],[$('previousItems'),previous]])entries.forEach((entry,index)=>{if(container.children[index]!==entry.element)container.insertBefore(entry.element,container.children[index]||null);});
  $('activeQueue').hidden=!visible.length;
  $('previousQueue').hidden=!previous.length;
  const firstHead=visible.length?$('activeQueueHead'):previous.length?$('previousQueueHead'):null;
  const actions=$('queueActions');
  if(firstHead&&actions&&actions.parentElement!==firstHead)firstHead.append(actions);
  $('previousCount').textContent=String(previous.length);
  $('otherCount').textContent=String(visible.length);
  $('listCount').textContent=String(others.length);
  const preparing=visible.filter(entry=>entry.job.status!=='ready').length;
  const choosing=visible.length-preparing;
  const readyFiles=others.filter(entry=>entry.job.status==='complete'&&entry.job.media_type!=='image');
  const failedItems=previous.filter(entry=>entry.job.status==='error');
  const retryItems=failedItems.filter(({job})=>!job.error_kind||job.error_kind==='transient');
  const readyBytes=readyFiles.reduce((sum,entry)=>sum+(Number(entry.job.size)||0),0);
  $('previousCount').textContent=failedItems.length?(window.__t ? window.__t('js.ready_with_errors', '{ready} hazır · {errors} hata',{ready:readyFiles.length,errors:failedItems.length}):readyFiles.length+' hazır · '+failedItems.length+' hata'):String(previous.length);
  $('listHint').textContent=[
    preparing?preparing+(window.__t ? window.__t('js.preparing_2', ' hazırlanıyor'):' hazırlanıyor'):'',
    choosing?(window.__t ? window.__t('js.choosing_quality_count', '{count} kalite bekliyor',{count:choosing}):choosing+' kalite bekliyor'):'',
    readyFiles.length>=2?readyFiles.length+(window.__t ? window.__t('js.ready_zip', ' hazır (ZIP)'):' hazır (ZIP)'):readyFiles.length===1?(window.__t ? window.__t('js.1_ready', '1 hazır'):'1 hazır'):'',
    failedItems.length?failedItems.length+(window.__t ? window.__t('js.failed', ' başarısız'):' başarısız'):''
  ].filter(Boolean).join(' · ')||(window.__t ? window.__t('js.ready_files_and_previous_videos', 'Hazır dosyalar ve önceki videolar'):'Hazır dosyalar ve önceki videolar');
  const retryBtn=$('retryFailed');
  if(retryBtn){
    retryBtn.hidden=!retryItems.length;
    const retryLabel=retryBtn.querySelector('.queue-retry-label');
    if(retryLabel)retryLabel.textContent=(window.__t ? window.__t('js.retry_failed', 'Hatalıları tekrar dene ('):'Hatalıları tekrar dene (')+retryItems.length+')';
  }
  const zipBtn=$('queueDownloadZip');
  if(zipBtn){
    const showZip=readyFiles.length>=2;
    zipBtn.hidden=!showZip;
    if(showZip){
      const params=new URLSearchParams();
      if(queueArchiveName)params.set('name',queueArchiveName);
      if(jobId)params.set('exclude_id',jobId);
      const qs=params.toString();
      zipBtn.href='api/queue/archive'+(qs?'?'+qs:'');
      const sizePart=readyBytes?' · '+AkisCommon.formatBytes(readyBytes):'';
      const zipLabel=zipBtn.querySelector('.queue-zip-label');
      if(zipLabel)zipLabel.textContent=(window.__t ? window.__t('js.zip_download_count', 'ZIP indir ({count}{size})',{count:readyFiles.length,size:sizePart}):'ZIP indir ('+readyFiles.length+sizePart+')');
    }
  }
  $('batchQueue').classList.toggle('has-zip-pack',readyFiles.length>=2);
  const clearBtn=$('clearFinished');
  if(clearBtn){
    const canClear=previous.length>0||(preparing===0&&choosing>0);
    clearBtn.hidden=!canClear;
    clearBtn.dataset.includeReady=preparing===0?'1':'0';
    const clearLabel=clearBtn.querySelector('.queue-clear-label');
    if(clearLabel)clearLabel.textContent=preparing>0?(window.__t ? window.__t('js.clear_finished', 'Bitenleri temizle'):'Bitenleri temizle'):(window.__t ? window.__t('js.clear_list', 'Listeyi temizle'):'Listeyi temizle');
  }
  $('batchQueue').classList.toggle('is-wide',others.length>=6);
  $('batchQueue').classList.toggle('is-xl',others.length>=12);
  $('batchQueue').hidden=!others.length;
}

function resetBatch(){stopAllAudioPreviews();batchVersion++;clearTimeout(batchTimer);batchEntries=[];pendingAutoZip=null;$('batchItems').replaceChildren();$('previousItems').replaceChildren();$('downloadList').open=false;$('batchQueue').hidden=true;}
function keepMainJob(id,url,job){
  if(['cancelling','cancelled'].includes(job.status)||isSpotifyCollectionJob(job))return;
  if(batchEntries.some(entry=>entry.id===id))return;
  const entry={id,url,mode:job.mode||outputMode,job:{...job}};
  batchEntries.push(entry);renderBatchEntry(entry);arrangeQueue();
  clearTimeout(batchTimer);pollBatch(++batchVersion);
}
function batchText(entry){
  const job=entry.job;
  if(job.status==='queued'&&job.recovered)return queueRecoveryText()+(job.position?' · '+job.position:'');
  return job.status==='queued'?(window.__t ? window.__t('js.waiting_in_queue_2', 'Sırada bekliyor'):'Sırada bekliyor')+(job.position?' · '+job.position+'. sıra':''):job.status==='inspecting'?(window.__t ? window.__t('js.fetching_details', 'Bilgiler alınıyor…'):'Bilgiler alınıyor…'):job.status==='ready'?(window.__t ? window.__t('js.choose_a_quality', 'Bir kalite seç'):'Bir kalite seç'):job.status==='downloading'?Math.round(job.progress||0)+'% · '+transferDetails(job):job.status==='cancelling'?(window.__t ? window.__t('js.cancelling', 'İptal ediliyor…'):'İptal ediliyor…'):job.status==='cancelled'?(window.__t ? window.__t('js.cancelled', 'İptal edildi'):'İptal edildi'):job.status==='error'?(job.error||(window.__t ? window.__t('js.failed_2', 'Hazırlanamadı'):'Hazırlanamadı')):job.status==='complete'?[(window.__t ? window.__t('js.ready_2', 'Hazır'):'Hazır'),qualityLabel(job),AkisCommon.formatBytes(job.size)].filter(Boolean).join(' · '):'';
}
function focusQueuedJob(entry){
  if(jobId&&jobId!==entry.id)keepMainJob(jobId,currentUrl,currentJob||{status:'inspecting'});
  clearFilePreview();selectedQuality=null;stopAllAudioPreviews();clearTimeout(timer);clearTimeout(inputTimer);
  const token=++generation;
  jobId=entry.id;currentJob=entry.job;currentUrl=entry.url;
  selectedVideoIndex=entry.job?.selected_video||entry.videoIndex||1;
  jobQuality=null;readyForSelection=false;
  $('url').value=entry.url;updateDetectedPlatform();message();announce((window.__t ? window.__t('js.opening_video', 'Video açılıyor…'):'Video açılıyor…'));
  $('chosenQuality').textContent='';
  $('qualitySettings').hidden=true;$('fileOptions').open=false;
  $('result').hidden=false;$('video').hidden=true;$('completed').hidden=true;$('retryButton').hidden=true;
  $('busy').hidden=false;$('statusText').textContent=(window.__t ? window.__t('js.opening_video', 'Video açılıyor…'):'Video açılıyor…');setProgress();setActive(true);
  $('downloadList').open=false;arrangeQueue();
  poll(token);
  $('result').focus({preventScroll:true});
  $('result').scrollIntoView({block:'nearest',behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth'});
}
function batchThumbUrl(entry){
  const job=entry.job||{};
  if(job.thumbnail&&/^https:\/\//.test(job.thumbnail))return job.thumbnail;
  if(job.media_type==='image'&&job.status==='complete'&&entry.id)return 'api/jobs/'+encodeURIComponent(entry.id)+'/items/0/file?inline=1';
  return '';
}
function batchFallbackSvg(entry){
  const job=entry.job||{};
  if((job.mode||entry.mode)==='audio')return '<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path d="M9 17V6l10-2v11"/><circle cx="6" cy="17" r="2.5"/><circle cx="16" cy="15" r="2.5"/></svg>';
  if(job.media_type==='image')return '<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><rect x="3" y="4" width="18" height="16" rx="3"/><circle cx="8.5" cy="9.5" r="1.5"/><path d="m21 16-5-5-6 6-2-2-5 5"/></svg>';
  return '<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><rect x="3" y="5" width="18" height="14" rx="3"/><path d="m10 9 5 3-5 3Z"/></svg>';
}
function syncBatchVisuals(entry){
  const el=entry.element;if(!el)return;
  const job=entry.job||{};
  const videoIdx=job.selected_video||entry.videoIndex||1;
  const heading=el.querySelector('h3');
  if(heading){
    const label=job.title||entry.hintTitle||(videoIdx>1?entry.url+(window.__t ? window.__t('js.video', ' (Video '):' (Video ')+videoIdx+')':entry.url);
    heading.textContent=label;
    heading.title=label;
  }
  const statusWrap=el.querySelector('.queue-row-meta');
  if(statusWrap){
    const resolvedPlat=typeof resolvePlatformName==='function'?resolvePlatformName(job.platform,job.url||entry.url||''):(job.platform||'');
    if(statusWrap.dataset.platform!==resolvedPlat){
      const oldSvg=statusWrap.querySelector('svg.platform-inline-svg');
      if(oldSvg)oldSvg.remove();
      const iconSvg=typeof createPlatformSvg==='function'?createPlatformSvg(job.platform,job.url||entry.url||'',12):null;
      if(iconSvg)statusWrap.prepend(iconSvg);
      statusWrap.dataset.platform=resolvedPlat||'';
    }
  }
  const status=el.querySelector('.batch-status');
  if(status)status.textContent=batchText(entry);
  const thumbBox=el.querySelector('.queue-row-thumb');
  if(thumbBox){
    const url=batchThumbUrl(entry);
    let img=thumbBox.querySelector('img');
    if(url){
      if(!img){
        img=document.createElement('img');img.alt='';img.loading='lazy';img.referrerPolicy='no-referrer';
        img.addEventListener('error',()=>img.remove());
        thumbBox.append(img);
      }
      if(img.getAttribute('src')!==url)img.src=url;
    }else if(img){img.remove();}
  }
  const track=el.querySelector('.queue-mini-track');
  if(track){
    const activeProgress=['queued','inspecting','downloading'].includes(job.status);
    track.hidden=!activeProgress;
    if(activeProgress){
      const known=job.status==='downloading'&&typeof job.progress==='number'&&Number.isFinite(job.progress);
      track.classList.toggle('indeterminate',!known);
      const fill=track.querySelector('.queue-mini-fill');
      if(fill)fill.style.transform=known?'scaleX('+(Math.max(0,Math.min(100,job.progress))/100)+')':'scaleX(0)';
    }
  }
}
function renderBatchEntry(entry,force=false){
  if(!entry.element){entry.element=document.createElement('article');entry.element.className='batch-entry';$('batchItems').append(entry.element);}
  if(!force&&entry.lastStatus===entry.job.status){
    syncBatchVisuals(entry);return;
  }
  entry.lastStatus=entry.job.status;
  const thumb=document.createElement('div');thumb.className='queue-row-thumb';thumb.setAttribute('aria-hidden','true');
  thumb.innerHTML=batchFallbackSvg(entry);
  const copy=document.createElement('div');copy.className='queue-row-copy';
  const heading=document.createElement('h3');
  const statusWrap=document.createElement('div');statusWrap.className='queue-row-meta';
  const status=document.createElement('p');status.className='batch-status hint';
  statusWrap.append(status);
  const miniTrack=document.createElement('div');miniTrack.className='queue-mini-track indeterminate';miniTrack.setAttribute('aria-hidden','true');miniTrack.hidden=true;
  const miniFill=document.createElement('span');miniFill.className='queue-mini-fill';miniTrack.append(miniFill);
  copy.append(heading,statusWrap,miniTrack);
  const controls=document.createElement('div');controls.className='batch-controls';
  const open=document.createElement('button');open.type='button';open.className='quiet';open.textContent=entry.job.status==='ready'?(window.__t ? window.__t('js.select_quality_2', 'Kalite seç'):'Kalite seç'):entry.job.status==='complete'?(window.__t ? window.__t('js.open_for_preview', 'Önizleme için aç'):'Önizleme için aç'):(window.__t ? window.__t('js.open', 'Aç'):'Aç');
  open.setAttribute('aria-label',(entry.job.title||'Video')+' · '+open.textContent);
  open.addEventListener('click',()=>focusQueuedJob(entry));controls.append(open);
  if(entry.job.status==='complete'&&entry.job.media_type!=='image'){
    const file=document.createElement('a');file.className='button';file.href='api/jobs/'+encodeURIComponent(entry.id)+'/file';file.textContent=(window.__t ? window.__t('js.download_2', 'İndir'):'İndir');file.setAttribute('aria-label',(entry.job.title||'Video')+(window.__t ? window.__t('js.download', ' · İndir'):' · İndir'));controls.append(file);
  }else if(['ready','queued','inspecting','downloading'].includes(entry.job.status)){
    const cancel=document.createElement('button');cancel.type='button';cancel.className='quiet queue-cancel';cancel.textContent=(window.__t ? window.__t('js.cancel', 'İptal'):'İptal');cancel.setAttribute('aria-label',(entry.job.title||'Video')+(window.__t ? window.__t('js.cancel_2', ' · İptal et'):' · İptal et'));
    cancel.addEventListener('click',async()=>{
      const auth=authVersion;cancel.disabled=true;
      try{
        await api('jobs/'+encodeURIComponent(entry.id)+'/cancel',{});if(auth!==authVersion)return;
        entry.job.status='cancelling';arrangeQueue();announce((window.__t ? window.__t('js.task_cancelled_and_removed_from_list', 'İşlem iptal edildi ve listeden kaldırıldı.'):'İşlem iptal edildi ve listeden kaldırıldı.'));
        await restoreQueue();
      }catch(e){if(auth===authVersion){entry.error=e.message;renderBatchEntry(entry,true);}}
    });controls.append(cancel);
  }
  entry.element.replaceChildren(thumb,copy,controls);
  syncBatchVisuals(entry);
  if(entry.error){const error=document.createElement('p');error.className='hint queue-row-error';error.setAttribute('role','status');error.textContent=entry.error;entry.element.append(error);}
}
function applyQueueSnapshot(result,version){
  if(!result||!Array.isArray(result.items)||version!==batchVersion)return;
  const next=[];
  for(const job of result.items){
    if(job.id===jobId||['cancelling','cancelled'].includes(job.status)||isSpotifyCollectionJob(job))continue;
    let entry=batchEntries.find(e=>e.id===job.id);
    if(!entry)entry={id:job.id,url:job.url,videoIndex:job.selected_video||1,mode:job.mode||'video'};
    else{if(job.url)entry.url=job.url;entry.videoIndex=job.selected_video||entry.videoIndex||1;}
    entry.job=job;renderBatchEntry(entry);next.push(entry);
  }
  for(const old of batchEntries)if(!next.includes(old)){old.element?.remove();}
  batchEntries=next;
  arrangeQueue();
  let autoNotice='';
  if(pendingAutoZip&&!pendingAutoZip.triggered){
    const byId=new Map(result.items.map(j=>[j.id,j]));
    const activeStatuses=new Set(['queued','inspecting','downloading','cancelling']);
    const tracked=[...pendingAutoZip.ids].map(id=>byId.get(id)).filter(Boolean);
    const stillRunning=tracked.some(j=>activeStatuses.has(j.status));
    const readyBatch=tracked.filter(j=>j.status==='complete'&&j.media_type!=='image');
    if(!tracked.length){
      pendingAutoZip=null;
    }else if(stillRunning){
      autoNotice=(window.__t ? window.__t('js.zip_will_download_automatically_when_rea', 'Hazırlama bitince ZIP otomatik indirilecek ('):'Hazırlama bitince ZIP otomatik indirilecek (')+readyBatch.length+'/'+tracked.length+' hazır).';
    }else{
      const batchInfo=pendingAutoZip;
      pendingAutoZip=null;
      if(readyBatch.length>=2){
        const params=new URLSearchParams({ids:readyBatch.map(job=>job.id).join(',')});
        if(batchInfo.name)params.set('name',batchInfo.name);
        const qs=params.toString();
        triggerAutoDownload('api/queue/archive'+(qs?'?'+qs:''));
        announce(readyBatch.length+(window.__t ? window.__t('js.tracks_prepared_zip_download_started', ' şarkı hazırlandı, ZIP indirmesi başlatıldı.'):' şarkı hazırlandı, ZIP indirmesi başlatıldı.'));
        autoNotice=readyBatch.length+(window.__t ? window.__t('js.tracks_prepared_zip_download_started', ' şarkı hazırlandı, ZIP indirmesi başlatıldı.'):' şarkı hazırlandı, ZIP indirmesi başlatıldı.');
      }else if(readyBatch.length===1){
        triggerAutoDownload('api/jobs/'+encodeURIComponent(readyBatch[0].id)+'/file');
        announce((window.__t ? window.__t('js.track_prepared_mp3_download_started', 'Şarkı hazırlandı, MP3 indirmesi başlatıldı.'):'Şarkı hazırlandı, MP3 indirmesi başlatıldı.'));
        autoNotice=(window.__t ? window.__t('js.track_prepared_mp3_download_started', 'Şarkı hazırlandı, MP3 indirmesi başlatıldı.'):'Şarkı hazırlandı, MP3 indirmesi başlatıldı.');
      }
      if(readyBatch.length<batchInfo.ids.size){
        const counts={ready:readyBatch.length,total:batchInfo.ids.size};
        const partial=window.__t?.('js.bulk_result_partial','{total} öğeden {ready} tanesi hazır',counts)
          || `${counts.total} öğeden ${counts.ready} tanesi hazır`;
        autoNotice=[autoNotice,partial].filter(Boolean).join(' · ');
      }
    }
  }
  const waitingItems=result.items.filter(j=>j.status==='queued');
  const waiting=waitingItems.length;
  const allAudio=waiting>0&&waitingItems.every(j=>j.mode==='audio');
  $('cancelWaiting').disabled=!waiting;$('cancelWaiting').hidden=!waiting;
  const waitText=waiting?waiting+(allAudio?(window.__t ? window.__t('js.track_s_waiting_in_queue', ' şarkı sırada bekliyor.'):' şarkı sırada bekliyor.'):(window.__t ? window.__t('js.task_s_waiting_in_queue', ' işlem sırada bekliyor.'):' işlem sırada bekliyor.')):'';
  const banner=[autoNotice,waitText].filter(Boolean).join(' · ');
  $('queueNotice').textContent=banner;$('queueNotice').hidden=!banner;
}
async function syncQueue(version){
  const result=await api('jobs');
  applyQueueSnapshot(result,version);
}
let batchFailCount=0;
async function pollBatch(version){
  if(version!==batchVersion)return;
  if(typeof hasActiveSse==='function'?hasActiveSse():(typeof sseLive!=='undefined'&&sseLive)){batchTimer=null;return;}
  let failed=false;
  try{await syncQueue(version);if(version!==batchVersion)return;batchFailCount=0;$('queueError').textContent='';}
  catch(e){
    if(version!==batchVersion)return;
    if(e.status===401){batchTimer=null;batchFailCount=0;$('queueError').textContent=e.message;return;}
    failed=true;batchFailCount=Math.min(batchFailCount+1,4);$('queueError').textContent=e.message+(window.__t ? window.__t('js.the_list_will_reload', ' Liste yeniden yüklenecek.'):' Liste yeniden yüklenecek.');
  }
  const hasActive=batchEntries.some(e=>['queued','inspecting','downloading','cancelling'].includes(e.job?.status));
  const retryDelay=Math.min(2000*Math.pow(2,Math.max(0,batchFailCount-1)),15000);
  const sseOn=typeof hasActiveSse==='function'?hasActiveSse():(typeof sseLive!=='undefined'&&sseLive);
  if(version===batchVersion&&(hasActive||failed)&&!sseOn)batchTimer=setTimeout(()=>pollBatch(version),document.hidden?5000:failed?retryDelay:1200);
  else batchTimer=null;
}
function restoreQueue(fresh=true){clearTimeout(batchTimer);if(fresh)invalidateStatus();return pollBatch(++batchVersion);}
$('cancelWaiting').addEventListener('click',async()=>{
  $('cancelWaiting').disabled=true;
  pendingAutoZip=null;
  try{const result=await api('queue/cancel',{});announce(result.count+(window.__t ? window.__t('js.pending_task_s_cancelled', ' bekleyen işlem iptal edildi.'):' bekleyen işlem iptal edildi.'));await restoreQueue();}
  catch(e){$('queueError').textContent=e.message;}finally{$('cancelWaiting').disabled=false;}
});
$('retryFailed')?.addEventListener('click',async()=>{
  const btn=$('retryFailed');
  if(!btn||btn.disabled)return;
  btn.disabled=true;
  try{
    const result=await api('queue/retry-failed',{});
    announce(result.count?result.count+(window.__t ? window.__t('js.failed_item_s_re_queued_with', ' başarısız kayıt yedek kaynakla yeniden sıraya alındı.'):' başarısız kayıt yedek kaynakla yeniden sıraya alındı.'):(window.__t ? window.__t('js.no_failed_items_to_retry', 'Tekrar denenecek hatalı kayıt yok.'):'Tekrar denenecek hatalı kayıt yok.'));
    await restoreQueue();
  }catch(e){$('queueError').textContent=e.message;}
  finally{btn.disabled=false;}
});
$('clearFinished')?.addEventListener('click',async()=>{
  const btn=$('clearFinished');
  if(!btn||btn.disabled)return;
  const includeReady=btn.dataset.includeReady==='1';
  btn.disabled=true;
  try{
    const result=await api('queue/clear',{include_ready:includeReady,exclude_id:jobId||''});
    announce(result.count?result.count+(window.__t ? window.__t('js.item_s_cleared_from_list', ' kayıt listeden temizlendi.'):' kayıt listeden temizlendi.'):(window.__t ? window.__t('js.no_items_to_clear', 'Temizlenecek kayıt yok.'):'Temizlenecek kayıt yok.'));
    await restoreQueue();
  }catch(e){$('queueError').textContent=e.message;}
  finally{btn.disabled=false;}
});
$('queueRefresh').addEventListener('click',()=>restoreQueue());
function appendBatchItems(items, noticeText, mode='video', hintTitles=null){
  for(const item of items){
    const hintTitle=(hintTitles&&item.url&&hintTitles[item.url])||'';
    const existing=batchEntries.find(entry=>entry.id===item.id);
    if(existing){
      if(hintTitle&&!existing.hintTitle){existing.hintTitle=hintTitle;syncBatchVisuals(existing);}
      continue;
    }
    const videoIndex=item.video_index||1;
    const entry={...item,url:item.url,videoIndex,mode,hintTitle,job:{status:'queued',mode,selected_video:videoIndex}};
    batchEntries.push(entry);renderBatchEntry(entry);
  }
  arrangeQueue();announce(noticeText);
  clearTimeout(batchTimer);pollBatch(++batchVersion);
}
async function addQueuedLinks(urls){
  if(addingLinks)return false;
  if(!urls.length||urls.length>10||urls.some(url=>!supportedLink(url)))throw new Error((window.__t ? window.__t('js.add_one_supported_link_per_line', 'Her satıra bir desteklenen video bağlantısı ekle; bir defada en fazla 10 bağlantı.'):'Her satıra bir desteklenen video bağlantısı ekle; bir defada en fazla 10 bağlantı.'));
  const authToken=authVersion;
  addingLinks=true;$('inspectButton').disabled=true;announce((window.__t ? window.__t('js.adding_link', 'Bağlantı ekleniyor…'):'Bağlantı ekleniyor…'));
  try{
    const result=await api('batch',{urls});
    if(authToken!==authVersion)return false;
    appendBatchItems(result.items,(window.__t ? window.__t('js.link_added_you_can_choose_quality', 'Bağlantı eklendi. Kaliteler bulunduğunda seçim yapabilirsin.'):'Bağlantı eklendi. Kaliteler bulunduğunda seçim yapabilirsin.'));
    return true;
  }finally{addingLinks=false;$('inspectButton').disabled=false;}
}
window.addEventListener('linkten:lang-change',()=>{
  for(const entry of batchEntries)renderBatchEntry(entry,true);
  arrangeQueue();
});
AkisCommon.bindPwaShell();
