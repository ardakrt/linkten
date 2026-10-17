/* Only quality preferences are stored on this device; names and clips stay with each job. */
function downloadPreferences(){
  try{const value=JSON.parse(localStorage.getItem('akis-download-preferences')||'{}');return value&&typeof value==='object'?value:{};}catch{return {};}
}
function favoriteQuality(mode){return downloadPreferences()[mode]||'';}
function markFavorite(button,quality,mode){
  if(String(favoriteQuality(mode))===String(quality)){
    button.classList.add('favorite-quality');
    const hint=document.createElement('span');hint.className='favorite-label';hint.textContent='Favorin';button.append(hint);
  }
}
function preferredMode(job){const mode=downloadPreferences().mode;return mode==='audio'&&job.audio_available!==false?'audio':'video';}
function clipTime(value){
  if(value===null||value===undefined||value==='')return '';
  if(typeof value==='string'&&value.includes(':'))return value;
  const minutes=Math.floor(value/60),seconds=(value%60).toFixed(3).replace(/\.?0+$/,'');
  return minutes+':'+(Number(seconds)<10?'0':'')+seconds;
}
function clipLabel(item){return item.clip_start!=null||item.clip_end!=null?' · '+clipTime(item.clip_start||0)+'–'+(item.clip_end!=null?clipTime(item.clip_end):'son') : '';}
function createDownloadOptions(id,job){
  const details=document.createElement('details');details.className='download-options';details.open=true;
  const summary=document.createElement('summary');summary.textContent='Videoyu kırp';
  const badge=document.createElement('span');badge.className='clip-optional';badge.textContent='İsteğe bağlı';summary.append(badge);details.append(summary);
  const duration=Number(job.duration)||0;
  const mini=createTrimPlayer(id,job);details.append(mini.element);
  details.addEventListener('toggle',()=>{if(!details.open)mini.element.querySelector('video').pause();});
  const selection=document.createElement('div');selection.className='clip-selection';
  const selected=document.createElement('p');selected.className='clip-selected-time';selected.setAttribute('role','status');
  const reset=document.createElement('button');reset.type='button';reset.className='quiet clip-reset';reset.textContent='Tam videoyu kullan';
  selection.append(selected,reset);details.append(selection);
  const timeline=document.createElement('div');timeline.className='clip-timeline';timeline.setAttribute('aria-hidden','true');
  const segment=document.createElement('span');timeline.append(segment);details.append(timeline);
  const grid=document.createElement('div');grid.className='download-options-grid';
  const fields={},sliders={};
  for(const [field,label,placeholder] of [['download_name','Dosya adı','Boş bırakırsan video adı kullanılır'],['clip_start','Başlangıç','00:00'],['clip_end','Bitiş',job.duration?clipTime(job.duration):'Video sonu']]){
    const group=document.createElement('div'),caption=document.createElement('label'),input=document.createElement('input');
    input.id='option-'+id+'-'+field;input.dataset.option=field;input.type='text';input.autocomplete='off';input.placeholder=placeholder;
    input.value=field==='download_name'?job.download_name||'':clipTime(job[field]);
    if(field==='download_name'){input.maxLength=100;group.className='download-name-field';}else{input.inputMode='decimal';input.maxLength=15;}
    caption.htmlFor=input.id;caption.textContent=label;input.setAttribute('aria-describedby','option-'+id+'-hint');group.append(caption,input);fields[field]=input;
    if(field!=='download_name'){
      const range=document.createElement('input');range.type='range';range.className='clip-range';range.min='0';range.max=String(duration||1);range.step='0.01';range.disabled=duration<.5;
      range.setAttribute('aria-label',label+' zamanı');range.setAttribute('aria-describedby','option-'+id+'-hint');sliders[field]=range;group.append(range);
      range.addEventListener('input',()=>{
        const parsedStart=readTime(fields.clip_start.value),parsedEnd=readTime(fields.clip_end.value);
        const start=Number.isFinite(parsedStart)?Math.min(Math.max(parsedStart,0),Math.max(0,duration-.5)):0;
        const end=Number.isFinite(parsedEnd)?Math.max(start+.5,Math.min(parsedEnd,duration)):duration;
        const value=Number(range.value);
        const next=field==='clip_start'?Math.max(0,Math.min(value,end-.5)):Math.min(duration,Math.max(value,start+.5));
        fields.clip_start.value=clipTime(field==='clip_start'?next:start);
        fields.clip_end.value=clipTime(field==='clip_end'?next:end);
        updateSelection(field);
      });
    }
    input.addEventListener('input',updateSelection);grid.append(group);
  }
  const hint=document.createElement('p');hint.className='hint';hint.id='option-'+id+'-hint';hint.textContent=duration>=.5?'Başlangıç ve bitiş kaydırıcılarını sürükle veya zamanları yaz. Ardından kalite seç. Dosya uzantısı otomatik eklenir.':'Süre bilgisi yok; kırpma zamanlarını yazarak belirleyebilirsin. Dosya uzantısı otomatik eklenir.';
  function readTime(value){
    if(!value.trim())return null;
    if(!/^\d+(?::[0-5]\d){0,2}(?:\.\d{1,3})?$/.test(value.trim()))return NaN;
    return value.trim().split(':').reduce((total,part)=>total*60+Number(part),0);
  }
  function updateSelection(change){
    const start=readTime(fields.clip_start.value)??0,end=readTime(fields.clip_end.value)??duration;
    const valid=Number.isFinite(start)&&Number.isFinite(end)&&start>=0&&end-start>=.5&&(!duration||end<=duration+.05);
    const edited=Boolean(fields.clip_start.value||fields.clip_end.value);
    const changed=typeof change==='string'?change:change?.target?.dataset.option;
    mini.setRange(start,end,changed==='clip_start'||changed==='clip_end'?changed:null);
    reset.disabled=!edited;
    for(const field of ['clip_start','clip_end'])fields[field].setAttribute('aria-invalid',String(edited&&!valid));
    selected.textContent=!edited?'Tam video'+(duration?' · '+clipTime(duration):''):valid?clipTime(start)+' → '+clipTime(end)+' · '+clipTime(Math.round((end-start)*1000)/1000)+' kesit':'Geçerli bir başlangıç ve bitiş seç.';
    if(valid&&duration){
      sliders.clip_start.value=String(start);sliders.clip_end.value=String(end);
      sliders.clip_start.setAttribute('aria-valuetext',clipTime(start));sliders.clip_end.setAttribute('aria-valuetext',clipTime(end));
      segment.style.left=(start/duration*100)+'%';segment.style.width=((end-start)/duration*100)+'%';
    }else if(!edited){sliders.clip_start.value='0';sliders.clip_end.value=String(duration);segment.style.left='0';segment.style.width='100%';}
  }
  reset.addEventListener('click',()=>{fields.clip_start.value='';fields.clip_end.value='';updateSelection('clip_start');details.dispatchEvent(new Event('input',{bubbles:true}));});
  details.append(grid,hint);updateSelection();return details;
}
function readDownloadOptions(container){
  return Object.fromEntries([...container.querySelectorAll('[data-option]')].map(input=>[input.dataset.option,input.value.trim()]));
}
function showMainDownloadOptions(job){
  const container=$('mainDownloadOptions');container.querySelectorAll('.video-preview').forEach(box=>box.disposePreview?.());container.replaceChildren(createDownloadOptions(jobId,job));
}
function preferenceChoice(name){return document.querySelector('input[name="favorite-'+name+'"]:checked')?.value||'';}
const savedPreferences=downloadPreferences();
for(const name of ['mode','video','audio']){
  const choices=[...document.querySelectorAll('input[name="favorite-'+name+'"]')];
  const value=String(savedPreferences[name]??(name==='mode'?'video':''));
  (choices.find(input=>input.value===value)||choices[0]).checked=true;
}
$('downloadPreferences').addEventListener('change',()=>{
  try{
    localStorage.setItem('akis-download-preferences',JSON.stringify({mode:preferenceChoice('mode'),video:preferenceChoice('video'),audio:preferenceChoice('audio')}));
    $('favoriteNotice').textContent='Tercihlerin bu tarayıcıda kaydedildi.';
    if(readyForSelection&&inspectedJob)renderQualities(inspectedJob.qualities||[]);
    if(typeof batchEntries!=='undefined')for(const entry of batchEntries)if(entry.job.status==='ready')renderBatchEntry(entry,true);
  }catch{$('favoriteNotice').textContent='Tarayıcı tercihleri kaydetmeye izin vermedi.';}
});
