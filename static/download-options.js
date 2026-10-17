/* Only quality preferences are stored on this device; names stay with each job. */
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
function createDownloadOptions(id,job){
  const box=document.createElement('div');box.className='download-options';
  const label=document.createElement('label'),input=document.createElement('input');
  input.id='option-'+id+'-download_name';input.dataset.option='download_name';input.type='text';
  input.autocomplete='off';input.maxLength=100;input.placeholder='Boş bırakırsan video adı kullanılır';input.value=job.download_name||'';
  label.htmlFor=input.id;label.textContent='Dosya adı';box.append(label,input);return box;
}
function readDownloadOptions(container){
  return Object.fromEntries([...container.querySelectorAll('[data-option]')].map(input=>[input.dataset.option,input.value.trim()]));
}
function showMainDownloadOptions(job){
  const container=$('mainDownloadOptions');container.replaceChildren(createDownloadOptions(jobId,job));
}
function preferenceChoice(name){return document.querySelector('input[name="favorite-'+name+'"]:checked')?.value||'';}
const savedPreferences=downloadPreferences();
for(const name of ['mode','video','audio']){
  const choices=[...document.querySelectorAll('input[name="favorite-'+name+'"]')];
  if(!choices.length)continue;
  const value=String(savedPreferences[name]??(name==='mode'?'video':''));
  (choices.find(input=>input.value===value)||choices[0]).checked=true;
}
if(document.getElementById('downloadPreferences')){
  document.getElementById('downloadPreferences').addEventListener('change',()=>{
    try{
      localStorage.setItem('akis-download-preferences',JSON.stringify({mode:preferenceChoice('mode'),video:preferenceChoice('video'),audio:preferenceChoice('audio')}));
      document.getElementById('favoriteNotice').textContent='Tercihlerin bu tarayıcıda kaydedildi.';
      if(typeof readyForSelection!=='undefined'&&readyForSelection&&typeof inspectedJob!=='undefined'&&inspectedJob)renderQualities(inspectedJob.qualities||[]);
      if(typeof batchEntries!=='undefined')for(const entry of batchEntries)if(entry.job.status==='ready')renderBatchEntry(entry,true);
    }catch{document.getElementById('favoriteNotice').textContent='Tarayıcı tercihleri kaydetmeye izin vermedi.';}
  });
}
