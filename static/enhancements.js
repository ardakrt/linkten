/* Small opt-in helpers; media remains behind the member's authenticated session. */
const audioPreviews=new Set();
function stopAllAudioPreviews(){for(const stop of [...audioPreviews])stop();}
function renderAudioPreview(container,id,job,mode){
  const old=container.querySelector('.audio-preview');
  if(old){old.disposePreview?.();old.remove();}
  if(mode!=='audio'||!id||job?.audio_available===false)return;
  const box=document.createElement('div');box.className='audio-preview';
  const button=document.createElement('button');button.type='button';button.className='quiet';button.textContent='15 saniye dinle';
  const note=document.createElement('p');note.className='hint';note.setAttribute('role','status');
  const player=document.createElement('audio');player.controls=true;player.preload='none';player.hidden=true;player.setAttribute('aria-label','15 saniyelik ses önizlemesi');
  let timer=null,version=0;
  const stop=()=>{version++;clearTimeout(timer);player.pause();player.removeAttribute('src');player.load();player.hidden=true;button.disabled=false;note.textContent='';audioPreviews.delete(stop);};
  box.disposePreview=stop;box.append(button,note,player);container.append(box);
  const current=v=>v===version&&box.isConnected&&document.body.classList.contains('authenticated');
  const show=async(data,v)=>{
    if(!current(v)){stop();return;}
    if(data.status==='ready'){
      button.disabled=false;button.textContent='Önizlemeyi yenile';note.textContent='İlk 15 saniye · dinlemek için oynat.';
      player.src='api/jobs/'+encodeURIComponent(id)+'/preview/file';player.hidden=false;return;
    }
    if(data.status==='error'||data.status==='idle')throw new Error(data.error||'Önizleme durdu. Tekrar deneyebilirsin.');
    note.textContent=data.status==='queued'?'Ses örneği sırada bekliyor…':'15 saniyelik ses örneği hazırlanıyor…';
    timer=setTimeout(async()=>{try{await show(await api('jobs/'+encodeURIComponent(id)+'/preview'),v);}catch(error){fail(error,v);}},1200);
  };
  const fail=(error,v)=>{if(current(v)){button.disabled=false;note.textContent=error.message;}};
  button.addEventListener('click',async()=>{
    stopAllAudioPreviews();audioPreviews.add(stop);const v=++version;button.disabled=true;note.textContent='Ses örneği isteniyor…';
    try{await show(await api('jobs/'+encodeURIComponent(id)+'/preview',{}),v);}catch(error){fail(error,v);}
  });
  player.addEventListener('play',()=>{document.querySelectorAll('.audio-preview audio').forEach(other=>{if(other!==player)other.pause();});});
  player.addEventListener('error',()=>{if(player.hasAttribute('src'))note.textContent='Ses örneği açılamadı. Yeniden deneyebilirsin.';});
}
const platformPaths={
  YouTube:'<rect x="2" y="5" width="20" height="14" rx="4"/><path d="m10 9 5 3-5 3Z"/>',
  X:'<path d="m4 3 16 18M20 3 4 21M4 3h5l11 18h-5Z"/>',
  Instagram:'<rect x="3" y="3" width="18" height="18" rx="5"/><circle cx="12" cy="12" r="4"/><path d="M17.5 6.5h.01"/>',
  TikTok:'<path d="M14 3v12a4 4 0 1 1-4-4m4-8c0 4 3 6 6 6V6c-2 0-4-1-4-3Z"/>',
  Facebook:'<path d="M18 2h-3a5 5 0 0 0-5 5v3H7v4h3v8h4v-8h3l1-4h-4V7a1 1 0 0 1 1-1h3Z"/>'
};
function updateDetectedPlatform(){
  const badge=document.getElementById('detectedPlatform'),input=document.getElementById('url');let platform=null;
  try{
    if(supportedLink(input.value.trim())){
      const host=new URL(input.value.trim()).hostname.toLowerCase();
      platform=host.includes('youtu')?'YouTube':host.includes('instagram')?'Instagram':host.includes('tiktok')?'TikTok':(host.includes('facebook')||host.includes('fb.watch'))?'Facebook':'X';
    }
  }catch{}
  badge.hidden=!platform;badge.replaceChildren();
  if(!platform)return;
  const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('width','18');svg.setAttribute('height','18');svg.setAttribute('aria-hidden','true');svg.innerHTML=platformPaths[platform];
  badge.append(svg,document.createTextNode(platform));
}
document.getElementById('url').addEventListener('input',updateDetectedPlatform);
for(const id of ['historyButton','sessionsButton','logout','cancelButton'])document.getElementById(id).addEventListener('click',stopAllAudioPreviews);
document.addEventListener('visibilitychange',()=>{if(document.hidden)document.querySelectorAll('.audio-preview audio').forEach(player=>player.pause());});
