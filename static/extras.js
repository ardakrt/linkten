/* Batch cards retain focus between polling updates; no account data is cached offline. */
let batchEntries=[],batchTimer=null,batchVersion=0;
function arrangeQueue(){
  batchEntries=batchEntries.filter(entry=>{if(['cancelling','cancelled'].includes(entry.job.status)){entry.element?.remove();return false;}return true;});
  const unfinished=['queued','inspecting','ready','downloading','cancelling'];
  const others=batchEntries.filter(entry=>entry.id!==jobId);
  const previous=others.filter(entry=>!unfinished.includes(entry.job.status));
  const visible=others.filter(entry=>unfinished.includes(entry.job.status));
  for(const entry of batchEntries)entry.element.hidden=entry.id===jobId;
  for(const [container,entries] of [[$('batchItems'),visible],[$('previousItems'),previous]])entries.forEach((entry,index)=>{if(container.children[index]!==entry.element)container.insertBefore(entry.element,container.children[index]||null);});
  $('activeQueue').hidden=!visible.length;
  $('previousQueue').hidden=!previous.length;
  $('previousCount').textContent=String(previous.length);
  $('otherCount').textContent=String(visible.length);
  $('listCount').textContent=String(others.length);
  const preparing=visible.filter(entry=>entry.job.status!=='ready').length;
  const choosing=visible.length-preparing;
  $('listHint').textContent=[preparing?preparing+' hazırlanıyor':'',choosing?choosing+' kalite bekliyor':''].filter(Boolean).join(' · ')||'Hazır dosyalar ve önceki videolar';
  $('batchQueue').hidden=!others.length;
}

function resetBatch(){stopAllAudioPreviews();batchVersion++;clearTimeout(batchTimer);batchEntries=[];$('batchItems').replaceChildren();$('previousItems').replaceChildren();$('downloadList').open=false;$('batchQueue').hidden=true;}
function keepMainJob(id,url,job){
  if(['cancelling','cancelled'].includes(job.status))return;
  if(batchEntries.some(entry=>entry.id===id))return;
  const entry={id,url,mode:job.mode||outputMode,job:{...job}};
  batchEntries.push(entry);renderBatchEntry(entry);arrangeQueue();
  clearTimeout(batchTimer);pollBatch(++batchVersion);
}
function batchText(entry){
  const job=entry.job;
  return job.status==='queued'?'Sırada bekliyor'+(job.position?' · '+job.position+'. sıra':''):job.status==='inspecting'?'Bilgiler alınıyor…':job.status==='ready'?'Bir kalite seç':job.status==='downloading'?Math.round(job.progress||0)+'% · '+transferDetails(job):job.status==='cancelling'?'İptal ediliyor…':job.status==='cancelled'?'İptal edildi':job.status==='error'?(job.error||'Hazırlanamadı'):job.status==='complete'?'Hazır · '+qualityLabel(job)+' · '+(job.size/1024/1024).toFixed(1)+' MB':'';
}
function focusQueuedJob(entry){
  if(jobId&&jobId!==entry.id)keepMainJob(jobId,currentUrl,currentJob||{status:'inspecting'});
  clearFilePreview();selectedQuality=null;stopAllAudioPreviews();clearTimeout(timer);clearTimeout(inputTimer);
  const token=++generation;
  jobId=entry.id;currentJob=entry.job;currentUrl=entry.url;
  jobQuality=null;readyForSelection=false;
  $('url').value=entry.url;updateDetectedPlatform();message();announce('Video açılıyor…');
  $('qualitySettings').hidden=true;$('fileOptions').open=false;
  $('result').hidden=false;$('video').hidden=true;$('completed').hidden=true;$('retryButton').hidden=true;
  $('busy').hidden=false;$('statusText').textContent='Video açılıyor…';setProgress();setActive(true);
  $('downloadList').open=false;arrangeQueue();
  poll(token);
  $('result').focus({preventScroll:true});
  $('result').scrollIntoView({block:'nearest',behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth'});
}
function renderBatchEntry(entry,force=false){
  if(!entry.element){entry.element=document.createElement('article');entry.element.className='batch-entry';$('batchItems').append(entry.element);}
  if(!force&&entry.lastStatus===entry.job.status){
    entry.element.querySelector('.batch-status').textContent=batchText(entry);return;
  }
  entry.lastStatus=entry.job.status;
  const copy=document.createElement('div');copy.className='queue-row-copy';
  const heading=document.createElement('h3');heading.textContent=entry.job.title||entry.url;
  const status=document.createElement('p');status.className='batch-status hint';status.textContent=batchText(entry);
  copy.append(heading,status);
  const controls=document.createElement('div');controls.className='batch-controls';
  const open=document.createElement('button');open.type='button';open.className='quiet';open.textContent=entry.job.status==='ready'?'Kalite seç':entry.job.status==='complete'?'Önizleme için aç':'Aç';
  open.setAttribute('aria-label',(entry.job.title||'Video')+' · '+open.textContent);
  open.addEventListener('click',()=>focusQueuedJob(entry));controls.append(open);
  if(entry.job.status==='complete'&&entry.job.media_type!=='image'){
    const file=document.createElement('a');file.className='button';file.href='api/jobs/'+entry.id+'/file';file.textContent='İndir';file.setAttribute('aria-label',(entry.job.title||'Video')+' · İndir');controls.append(file);
  }else if(['ready','queued','inspecting','downloading'].includes(entry.job.status)){
    const cancel=document.createElement('button');cancel.type='button';cancel.className='quiet queue-cancel';cancel.textContent='İptal';cancel.setAttribute('aria-label',(entry.job.title||'Video')+' · İptal et');
    cancel.addEventListener('click',async()=>{
      const auth=authVersion;cancel.disabled=true;
      try{
        await api('jobs/'+entry.id+'/cancel',{});if(auth!==authVersion)return;
        entry.job.status='cancelling';arrangeQueue();announce('İşlem iptal edildi ve listeden kaldırıldı.');
        await restoreQueue();
      }catch(e){if(auth===authVersion){entry.error=e.message;renderBatchEntry(entry,true);}}
    });controls.append(cancel);
  }
  entry.element.replaceChildren(copy,controls);
  if(entry.error){const error=document.createElement('p');error.className='hint queue-row-error';error.setAttribute('role','status');error.textContent=entry.error;entry.element.append(error);}
}
async function syncQueue(version){
  const result=await api('jobs');if(version!==batchVersion)return;
  const next=[];
  for(const job of result.items){
    if(job.id===jobId||['cancelling','cancelled'].includes(job.status))continue;
    let entry=batchEntries.find(e=>e.id===job.id);
    if(!entry)entry={id:job.id,url:job.url,mode:job.mode||'video'};
    entry.job=job;renderBatchEntry(entry);next.push(entry);
  }
  for(const old of batchEntries)if(!next.includes(old)){old.element?.remove();}
  batchEntries=next;
  arrangeQueue();
  const waiting=result.items.filter(j=>j.status==='queued').length;
  $('cancelWaiting').disabled=!waiting;$('cancelWaiting').hidden=!waiting;
  $('queueNotice').textContent=waiting?waiting+' video sırada bekliyor.':'';$('queueNotice').hidden=!waiting;
}
async function pollBatch(version){
  if(version!==batchVersion)return;
  let failed=false;
  try{await syncQueue(version);if(version!==batchVersion)return;$('queueError').textContent='';}
  catch(e){if(version!==batchVersion)return;failed=true;$('queueError').textContent=e.message+' Liste yeniden yüklenecek.';}
  const hasActive=batchEntries.some(e=>['queued','inspecting','downloading','cancelling'].includes(e.job?.status));
  if(version===batchVersion&&(hasActive||failed))batchTimer=setTimeout(()=>pollBatch(version),document.hidden?5000:failed?2000:1200);
  else batchTimer=null;
}
function restoreQueue(fresh=true){clearTimeout(batchTimer);if(fresh)invalidateStatus();return pollBatch(++batchVersion);}
$('cancelWaiting').addEventListener('click',async()=>{
  $('cancelWaiting').disabled=true;
  try{const result=await api('queue/cancel',{});announce(result.count+' bekleyen işlem iptal edildi.');await restoreQueue();}
  catch(e){$('queueError').textContent=e.message;}finally{$('cancelWaiting').disabled=false;}
});
$('queueRefresh').addEventListener('click',()=>restoreQueue());
function appendBatchItems(items, noticeText){
  for(const item of items){
    if(batchEntries.some(entry=>entry.id===item.id))continue;
    const labelUrl=item.video_index&&item.video_index>1?item.url+' (Video '+item.video_index+')':item.url;
    const entry={...item,url:labelUrl,mode:'video',job:{status:'queued'}};
    batchEntries.push(entry);renderBatchEntry(entry);
  }
  arrangeQueue();announce(noticeText);
  clearTimeout(batchTimer);pollBatch(++batchVersion);
}
async function addQueuedLinks(urls){
  if(addingLinks)return false;
  if(!urls.length||urls.length>10||urls.some(url=>!supportedLink(url)))throw new Error('Her satıra bir desteklenen video bağlantısı ekle; bir defada en fazla 10 bağlantı.');
  const authToken=authVersion;
  addingLinks=true;$('inspectButton').disabled=true;announce('Bağlantı ekleniyor…');
  try{
    const result=await api('batch',{urls});
    if(authToken!==authVersion)return false;
    appendBatchItems(result.items,'Bağlantı eklendi. Kaliteler bulunduğunda seçim yapabilirsin.');
    return true;
  }finally{addingLinks=false;$('inspectButton').disabled=false;}
}
let installPrompt=null;
window.addEventListener('beforeinstallprompt',event=>{event.preventDefault();installPrompt=event;});
$('installApp').addEventListener('click',async()=>{
  if(installPrompt){const prompt=installPrompt;installPrompt=null;await prompt.prompt();await prompt.userChoice;}
  else $('installHelp').hidden=!$('installHelp').hidden;
});
window.addEventListener('appinstalled',()=>{$('installApp').hidden=true;$('installHelp').hidden=true;});
if(window.matchMedia('(display-mode: standalone)').matches||navigator.standalone)$('installApp').hidden=true;
function networkState(){$('offlineNotice').hidden=navigator.onLine;}
window.addEventListener('offline',networkState);window.addEventListener('online',networkState);networkState();
if('serviceWorker' in navigator)navigator.serviceWorker.register('sw.js',{scope:'./'}).catch(()=>{});
