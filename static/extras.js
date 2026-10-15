/* Batch cards retain focus between polling updates; no account data is cached offline. */
let batchEntries=[],batchTimer=null,batchVersion=0;
function resetBatch(){batchVersion++;clearTimeout(batchTimer);batchEntries=[];$('batchItems').replaceChildren();$('batchQueue').hidden=true;}
function keepMainJob(id,url,job){
  if(batchEntries.some(entry=>entry.id===id))return;
  const entry={id,url,mode:job.mode||outputMode,job:{...job}};
  batchEntries.push(entry);renderBatchEntry(entry);$('batchQueue').hidden=false;
  clearTimeout(batchTimer);pollBatch(++batchVersion);
}
function batchText(entry){
  const job=entry.job;
  return job.status==='queued'?'Sırada bekliyor'+(job.position?' · '+job.position+'. sıra':''):job.status==='inspecting'?'Bilgiler alınıyor…':job.status==='ready'?'Bir kalite seç':job.status==='downloading'?Math.round(job.progress||0)+'% · '+transferDetails(job):job.status==='cancelling'?'İptal ediliyor…':job.status==='cancelled'?'İptal edildi':job.status==='error'?(job.error||'Hazırlanamadı'):job.status==='complete'?'Hazır · '+qualityLabel(job)+' · '+(job.size/1024/1024).toFixed(1)+' MB':'';
}
function renderBatchEntry(entry,force=false){
  if(!entry.element){entry.element=document.createElement('article');entry.element.className='batch-entry';$('batchItems').append(entry.element);}
  if(!force&&entry.lastStatus===entry.job.status){
    entry.element.querySelector('.batch-status').textContent=batchText(entry);
    const fill=entry.element.querySelector('.batch-fill');if(fill)fill.style.transform='scaleX('+Math.max(0,Math.min(1,(entry.job.progress||0)/100))+')';return;
  }
  entry.lastStatus=entry.job.status;
  const heading=document.createElement('h3');heading.textContent=entry.job.title||entry.url;
  const status=document.createElement('p');status.className='batch-status hint';status.setAttribute('role','status');status.textContent=batchText(entry);
  const controls=document.createElement('div');controls.className='batch-controls';
  entry.element.replaceChildren(heading,status,controls);
  if(entry.job.status==='ready'){
    const modes=document.createElement('div');modes.className='batch-modes';
    for(const [mode,label] of [['video','MP4'],['audio','MP3']]){
      if(mode==='audio'&&entry.job.audio_available===false)continue;
      const button=document.createElement('button');button.type='button';button.className='quiet';button.textContent=label;button.setAttribute('aria-pressed',String(entry.mode===mode));
      button.addEventListener('click',()=>{entry.mode=mode;renderBatchEntry(entry,true);entry.element.querySelector('[aria-pressed=true]').focus();});modes.append(button);
    }
    const choices=document.createElement('div');choices.className='quality-options';
    const heights=(entry.job.qualities||[]).filter(x=>typeof x==='number').sort((a,b)=>b-a);
    for(const quality of entry.mode==='audio'?[320,192,128]:heights.length?heights:['best']){
      const button=document.createElement('button');button.type='button';button.className='quality-option';button.disabled=entry.sending;
      const name=document.createElement('strong');name.textContent=entry.mode==='audio'?quality+' kbps':quality==='best'?'Kaynak':quality+'p';
      button.append(name);const bytes=entry.job.estimates?.[entry.mode]?.[String(quality)];
      if(bytes){const size=document.createElement('span');size.textContent=sizeLabel(bytes);button.append(size);}
      else button.title='Kaynak dosya boyutunu bildirmiyor.';
      button.addEventListener('click',async()=>{
        if(entry.sending)return;entry.sending=true;renderBatchEntry(entry,true);
        try{await api('jobs/'+entry.id+'/download',{quality,mode:entry.mode});entry.job.status='queued';entry.job.quality=quality;entry.job.mode=entry.mode;entry.error='';}
        catch(e){entry.error=e.message;}finally{entry.sending=false;renderBatchEntry(entry,true);}
      });choices.append(button);
    }
    controls.append(modes,choices);
  }
  if(entry.job.status==='downloading'){
    const track=document.createElement('div');track.className='progress-track';track.setAttribute('aria-hidden','true');
    const fill=document.createElement('span');fill.className='progress-fill batch-fill';fill.style.transform='scaleX('+((entry.job.progress||0)/100)+')';track.append(fill);controls.append(track);
  }
  if(entry.job.status==='complete'){
    const file=document.createElement('a');file.className='button';file.href='api/jobs/'+entry.id+'/file';file.textContent='Dosyayı indir';controls.append(file);
    const remove=document.createElement('button');remove.type='button';remove.className='quiet';remove.textContent='Kaldır';remove.disabled=entry.sending;
    remove.addEventListener('click',async()=>{
      if(entry.sending)return;entry.sending=true;remove.disabled=true;
      try{await api('jobs/'+entry.id+'/dismiss',{});entry.element?.remove();batchEntries=batchEntries.filter(e=>e.id!==entry.id);updateQueueVisibility();announce('İşlem listeden kaldırıldı.');}
      catch(e){entry.error=e.message;renderBatchEntry(entry,true);}finally{entry.sending=false;}
    });controls.append(remove);
  }else if(!['error','cancelled','cancelling'].includes(entry.job.status)){
    const cancel=document.createElement('button');cancel.className='quiet';cancel.type='button';cancel.textContent='İptal et';cancel.disabled=entry.sending;
    cancel.addEventListener('click',async()=>{
      if(entry.sending)return;entry.sending=true;cancel.disabled=true;
      try{await api('jobs/'+entry.id+'/cancel',{});try{await api('jobs/'+entry.id+'/dismiss',{});}catch(_){}entry.element?.remove();batchEntries=batchEntries.filter(e=>e.id!==entry.id);updateQueueVisibility();announce('İşlem iptal edildi.');}
      catch(e){entry.error=e.message;renderBatchEntry(entry,true);}finally{entry.sending=false;}
    });controls.append(cancel);
  }
  if(['error','cancelled'].includes(entry.job.status)){
    const retry=document.createElement('button');retry.type='button';retry.className='quiet';retry.textContent='Yeniden dene';retry.disabled=entry.sending;
    retry.addEventListener('click',async()=>{if(entry.sending)return;entry.sending=true;retry.disabled=true;try{await api('jobs/'+entry.id+'/retry',{});entry.error='';entry.job.status='queued';}catch(e){entry.error=e.message;}finally{entry.sending=false;renderBatchEntry(entry,true);}});controls.append(retry);
    const remove=document.createElement('button');remove.type='button';remove.className='quiet';remove.textContent='Kaldır';remove.disabled=entry.sending;
    remove.addEventListener('click',async()=>{
      if(entry.sending)return;entry.sending=true;remove.disabled=true;
      try{await api('jobs/'+entry.id+'/dismiss',{});entry.element?.remove();batchEntries=batchEntries.filter(e=>e.id!==entry.id);updateQueueVisibility();announce('İşlem listeden kaldırıldı.');}
      catch(e){entry.error=e.message;renderBatchEntry(entry,true);}finally{entry.sending=false;}
    });controls.append(remove);
  }
  if(entry.job.status==='queued'){
    for(const [direction,label] of [[-1,'Öne al'],[1,'Geri al']]){
      const move=document.createElement('button');move.type='button';move.className='quiet';move.textContent=label;move.setAttribute('aria-label',(entry.job.title||'Video')+' · '+label);
      move.addEventListener('click',async()=>{move.disabled=true;try{await api('queue/move',{id:entry.id,direction});await syncQueue(batchVersion);}catch(e){entry.error=e.message;renderBatchEntry(entry,true);}finally{move.disabled=false;}});controls.append(move);
    }
  }
  if(entry.error){const error=document.createElement('p');error.className='hint';error.textContent=entry.error;controls.append(error);}
}
function updateQueueVisibility(items=null){
  $('batchQueue').hidden=!batchEntries.length;
  const currentItems=items||batchEntries.map(e=>e.job).filter(Boolean);
  const waiting=currentItems.filter(j=>j.status==='queued').length;
  $('cancelWaiting').disabled=!waiting;
  const clearBtn=$('clearFinished');
  if(clearBtn)clearBtn.hidden=!currentItems.some(j=>['complete','error','cancelled'].includes(j.status));
  $('queueNotice').textContent=waiting?waiting+' video sırada bekliyor.':'İşlemlerin bu hesapta saklanır.';
}
async function syncQueue(version){
  const result=await api('jobs');if(version!==batchVersion)return;
  const next=[];
  for(const job of result.items){
    if(job.id===jobId)continue;
    let entry=batchEntries.find(e=>e.id===job.id);
    if(!entry)entry={id:job.id,url:job.url,mode:job.mode||'video'};
    entry.job=job;renderBatchEntry(entry);next.push(entry);
  }
  for(const old of batchEntries)if(!next.includes(old))old.element?.remove();
  batchEntries=next;
  batchEntries.forEach((entry,index)=>{const container=$('batchItems');if(container.children[index]!==entry.element)container.insertBefore(entry.element,container.children[index]||null);});
  updateQueueVisibility(result.items);
}
async function pollBatch(version){
  if(version!==batchVersion)return;
  try{await syncQueue(version);if(version!==batchVersion)return;$('queueError').textContent='';}
  catch(e){if(version!==batchVersion)return;$('queueError').textContent=e.message+' Liste yeniden yüklenecek.';}
  if(version===batchVersion)batchTimer=setTimeout(()=>pollBatch(version),1500);
}
function restoreQueue(){clearTimeout(batchTimer);pollBatch(++batchVersion);}
$('cancelWaiting').addEventListener('click',async()=>{
  $('cancelWaiting').disabled=true;
  try{const result=await api('queue/cancel',{});announce(result.count+' bekleyen işlem iptal edildi.');await syncQueue(batchVersion);}
  catch(e){$('queueError').textContent=e.message;}finally{$('cancelWaiting').disabled=false;}
});
const clearFinishedBtn=$('clearFinished');
if(clearFinishedBtn){
  clearFinishedBtn.addEventListener('click',async()=>{
    clearFinishedBtn.disabled=true;
    try{const result=await api('queue/clear',{});announce((result.count||0)+' işlem temizlendi.');await syncQueue(batchVersion);}
    catch(e){$('queueError').textContent=e.message;}finally{clearFinishedBtn.disabled=false;}
  });
}
$('queueRefresh').addEventListener('click',()=>restoreQueue());
async function addQueuedLinks(urls){
  if(addingLinks)return false;
  if(!urls.length||urls.length>10||urls.some(url=>!supportedLink(url)))throw new Error('Her satıra bir desteklenen video bağlantısı ekle; bir defada en fazla 10 bağlantı.');
  const authToken=authVersion;
  addingLinks=true;$('batchAdd').disabled=true;$('inspectButton').disabled=true;$('batchNotice').textContent='Bağlantılar ekleniyor…';
  try{
    const result=await api('batch',{urls});
    if(authToken!==authVersion)return false;
    for(const item of result.items){const entry={...item,mode:'video',job:{status:'queued'}};batchEntries.push(entry);renderBatchEntry(entry);}
    $('batchQueue').hidden=false;$('batchNotice').textContent=result.items.length+' bağlantı eklendi. Kaliteler bulundukça her video için seçim yapabilirsin.';
    document.querySelector('.batch-composer').open=false;announce($('batchNotice').textContent);
    clearTimeout(batchTimer);pollBatch(++batchVersion);
    return true;
  }finally{addingLinks=false;$('batchAdd').disabled=false;$('inspectButton').disabled=false;}
}
$('batchForm').addEventListener('submit',async event=>{
  event.preventDefault();
  const urls=[...new Set($('batchUrls').value.split(/\s+/).filter(Boolean))];
  try{if(await addQueuedLinks(urls))$('batchUrls').value='';}catch(e){$('batchNotice').textContent=e.message;}
});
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
