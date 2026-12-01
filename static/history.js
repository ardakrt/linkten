const $ = id => document.getElementById(id);
AkisCommon.bindAccountMenu();

function message(text='') { $('message').textContent=text; $('message').hidden=!text; }
async function api(path, body) {
  const response = await fetch('api/' + path, {method:body === undefined ? 'GET' : 'POST',headers:body === undefined ? {} : {'Content-Type':'application/json'},body:body === undefined ? undefined : JSON.stringify(body)});
  const result = await AkisCommon.parseJsonSafe(response);
  if (!response.ok) {
    if(response.status === 401) { location.replace('./?auth=1'); return new Promise(()=>{}); }
    const error=new Error(result.error || 'İşlem tamamlanamadı. Tekrar dene.');error.status=response.status;throw error;
  }
  return result;
}
$('logout').addEventListener('click', async()=>{try{await api('logout',{});location.href='./';}catch(e){message(e.message);}});

function qualityLabel(item){return item.media_type==='image'?'Fotoğraf':item.mode==='audio'?'MP3 · '+item.quality+' kbps':item.quality==='best'?'Kaynak kalitesi':item.quality+'p';}
let historyVersion=0, historyOffset=0, historyLoading=false;

function historyRow(item) {
  const row=document.createElement('article'); row.className='history-row';
  if(item.thumbnail&&/^https:\/\//.test(item.thumbnail)){
    const image=document.createElement('img'); image.src=item.thumbnail; image.alt=''; image.loading='lazy'; image.referrerPolicy='no-referrer';
    image.addEventListener('error',()=>image.hidden=true); row.append(image);
  }
  const content=document.createElement('div'); content.className='history-copy';
  const source=document.createElement('span'); source.className='source'; source.textContent=item.platform;
  const title=document.createElement('h2'); title.textContent=item.title;
  const metadata=document.createElement('p'); metadata.className='hint';
  const date=new Intl.DateTimeFormat('tr-TR',{dateStyle:'medium',timeStyle:'short'}).format(new Date(item.downloaded*1000));
  metadata.textContent=[qualityLabel(item),AkisCommon.formatBytes(item.size),date].filter(Boolean).join(' · ');
  content.append(source,title,metadata);
  const isImage=item.media_type==='image';
  if(item.download_name){const name=document.createElement('p');name.className='hint';name.textContent='Dosya: '+item.download_name+(isImage?'.zip':'.'+(item.mode==='audio'?'mp3':'mp4'));content.append(name);}
  row.append(content);
  if(item.available){
    const link=document.createElement('a'); link.className='button history-action'; link.textContent='Tekrar indir'; link.href=isImage?'api/jobs/'+encodeURIComponent(item.job_id)+'/archive':'api/jobs/'+encodeURIComponent(item.job_id)+'/file'; row.append(link);
  }else{
    const button=document.createElement('button'); button.type='button'; button.className='quiet history-action'; button.textContent='Yeniden hazırla';
    button.addEventListener('click',async()=>{
      if(button.disabled)return;button.disabled=true;
      try{
        await api('history/'+encodeURIComponent(item.job_id)+'/prepare',{});
        location.href='./#queue';
      }catch(e){$('historyNotice').textContent=e.message;button.disabled=false;}
    }); row.append(button);
  }
  const actions=document.createElement('div');actions.className='history-actions';actions.append(row.lastElementChild);
  const remove=document.createElement('button');remove.type='button';remove.className='quiet history-remove';remove.textContent='Kaldır';remove.setAttribute('aria-label',item.title+' kaydını kaldır');
  let removeResetTimer=null;
  remove.addEventListener('click',async()=>{
    if(remove.dataset.confirm!=='yes'){
      remove.dataset.confirm='yes';
      remove.textContent='Evet, kaldır';
      clearTimeout(removeResetTimer);
      removeResetTimer=setTimeout(()=>{remove.dataset.confirm='';remove.textContent='Kaldır';},4500);
      return;
    }
    clearTimeout(removeResetTimer);
    remove.disabled=true;
    try{await api('history/delete',{id:item.job_id});await loadHistory();}catch(e){$('historyNotice').textContent=e.message;remove.disabled=false;}
  });actions.append(remove);row.append(actions);
  return row;
}

async function loadHistory(append=false) {
  if(historyLoading&&append)return;
  const version=++historyVersion; historyLoading=true;
  if(!append){historyOffset=0;$('historyList').replaceChildren();}
  $('historyMore').hidden=true; $('historyRefresh').disabled=true;
  $('historyNotice').textContent='Geçmiş yükleniyor…';
  try{
    const result=await api('history?'+new URLSearchParams({offset:historyOffset,q:$('historySearch').value,platform:$('historyPlatform').value,period:$('historyPeriod').value,kind:$('historyKind').value,tz:new Date().getTimezoneOffset()}));
    if(version!==historyVersion)return;
    $('historyList').append(...result.items.map(historyRow)); historyOffset+=result.items.length;
    $('historyNotice').textContent=historyOffset?'İndirmelerin, en yeniden eskiye.':($('historySearch').value||$('historyPlatform').value!=='all'||$('historyPeriod').value!=='all'||$('historyKind').value!=='all'?'Bu aramaya uygun indirme yok.':'Henüz bir indirme yok. İlk videonu indirdiğinde burada görünecek.');
    $('historyMore').hidden=!result.has_more;
  }catch(e){if(version===historyVersion)$('historyNotice').textContent=e.message;}
  finally{if(version===historyVersion){historyLoading=false;$('historyRefresh').disabled=false;}}
}

$('historyRefresh').addEventListener('click',()=>loadHistory());
$('historyMore').addEventListener('click',()=>loadHistory(true));
let historySearchTimer;
$('historySearch').addEventListener('input',()=>{clearTimeout(historySearchTimer);historySearchTimer=setTimeout(()=>loadHistory(),250);});

const FILTER_ICONS = {
  historyPlatform: {
    all: '<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true" class="filter-icon"><rect x="3" y="4" width="7" height="7" rx="1.8"/><rect x="14" y="4" width="7" height="7" rx="1.8"/><rect x="3" y="13" width="7" height="7" rx="1.8"/><rect x="14" y="13" width="7" height="7" rx="1.8"/></svg>',
    YouTube: '<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true" class="filter-icon filter-icon-fill"><path d="M23.5 6.2a3 3 0 0 0-2.1-2.1C19.5 3.6 12 3.6 12 3.6s-7.5 0-9.4.5A3 3 0 0 0 .5 6.2 31 31 0 0 0 0 12a31 31 0 0 0 .5 5.8 3 3 0 0 0 2.1 2.1c1.9.5 9.4.5 9.4.5s7.5 0 9.4-.5a3 3 0 0 0 2.1-2.1A31 31 0 0 0 24 12a31 31 0 0 0-.5-5.8ZM9.6 15.6V8.4l6.3 3.6Z"/></svg>',
    X: '<svg viewBox="0 0 24 24" width="14" height="14" aria-hidden="true" class="filter-icon filter-icon-fill"><path fill-rule="evenodd" d="M18.244 2.25h3.308l-7.227 8.26 8.502 11.24H16.17l-5.214-6.817L4.99 21.75H1.68l7.73-8.835L1.254 2.25H8.08l4.713 6.231zm-1.161 17.52h1.833L7.084 4.126H5.117z"/></svg>',
    TikTok: '<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true" class="filter-icon filter-icon-fill"><path d="M16.6 1c.4 3.2 2.2 5.1 5.4 5.3v4.1a10 10 0 0 1-5.3-1.6v7.7a7.5 7.5 0 1 1-6.4-7.4v4.2a3.4 3.4 0 1 0 2.3 3.2V1Z"/></svg>',
    Instagram: '<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true" class="filter-icon"><rect x="3" y="3" width="18" height="18" rx="5"/><circle cx="12" cy="12" r="4"/><circle cx="17.5" cy="6.5" r="1" fill="currentColor" stroke="none"/></svg>',
    Facebook: '<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true" class="filter-icon filter-icon-fill"><path d="M22 12a10 10 0 1 0-11.6 9.9v-7h-2.5V12h2.5V9.8c0-2.5 1.5-3.9 3.8-3.9 1.1 0 2.2.2 2.2.2v2.4H15c-1.2 0-1.6.8-1.6 1.6V12h2.8l-.4 2.9h-2.4v7A10 10 0 0 0 22 12Z"/></svg>',
    Spotify: '<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true" class="filter-icon filter-icon-fill"><path d="M12 2a10 10 0 1 0 0 20 10 10 0 0 0 0-20Zm4.59 14.42a.62.62 0 0 1-.86.21c-2.35-1.44-5.31-1.76-8.8-.96a.62.62 0 1 1-.28-1.22c3.81-.87 7.09-.5 9.73 1.11a.62.62 0 0 1 .21.86Zm1.22-2.72a.78.78 0 0 1-1.07.26c-2.69-1.65-6.79-2.13-9.97-1.17a.78.78 0 1 1-.45-1.49c3.64-1.1 8.15-.57 11.24 1.33a.78.78 0 0 1 .25 1.07Zm.11-2.84c-3.22-1.91-8.54-2.09-11.62-1.15a.94.94 0 1 1-.54-1.8c3.53-1.07 9.41-.86 13.12 1.34a.94.94 0 0 1-.96 1.61Z"/></svg>'
  },
  historyPeriod: {
    default: '<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true" class="filter-icon"><rect x="3" y="5" width="18" height="16" rx="3"/><path d="M16 3v4M8 3v4M3 10h18"/></svg>'
  },
  historyKind: {
    all: '<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true" class="filter-icon"><path d="M4 6h16M4 12h16M4 18h10"/></svg>',
    video: '<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true" class="filter-icon"><rect x="3" y="5" width="18" height="14" rx="3"/><path d="m10 9 5 3-5 3Z"/></svg>',
    audio: '<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true" class="filter-icon"><path d="M9 17V6l10-2v11"/><circle cx="6" cy="17" r="3"/><circle cx="16" cy="15" r="3"/></svg>',
    image: '<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true" class="filter-icon"><rect x="3" y="4" width="18" height="16" rx="3"/><circle cx="8.5" cy="9.5" r="1.5"/><path d="m21 16-5-5-9 9"/></svg>'
  }
};

const openFilterClosers = new Set();
function closeAllFilterMenus(except=null){
  for(const close of openFilterClosers){if(close!==except)close();}
}
function enhanceSelect(select){
  const wrapper=document.createElement('div');
  wrapper.className='filter-select';
  select.parentNode.insertBefore(wrapper,select);
  select.classList.add('sr-only');
  select.tabIndex=-1;
  select.setAttribute('aria-hidden','true');
  wrapper.append(select);

  const trigger=document.createElement('button');
  trigger.type='button';
  trigger.className='filter-trigger';
  trigger.setAttribute('aria-haspopup','listbox');
  trigger.setAttribute('aria-expanded','false');
  const labelId=select.id+'Label';
  const prevLabel=wrapper.previousElementSibling;
  if(prevLabel&&prevLabel.tagName==='LABEL'){prevLabel.id=labelId;trigger.setAttribute('aria-labelledby',labelId);}

  const menu=document.createElement('div');
  menu.className='filter-menu';
  menu.setAttribute('role','listbox');
  menu.hidden=true;

  function iconFor(val){
    const group=FILTER_ICONS[select.id]||{};
    return group[val]||group.default||'';
  }
  function syncTrigger(){
    const selected=select.options[select.selectedIndex]||select.options[0];
    const val=selected.value;
    wrapper.classList.toggle('is-filtered',val!=='all');
    trigger.innerHTML=`<span class="filter-trigger-content">${iconFor(val)}<span class="filter-trigger-text"></span></span><svg class="filter-chevron" viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><path d="m7 10 5 5 5-5"/></svg>`;
    trigger.querySelector('.filter-trigger-text').textContent=selected.textContent;
    for(const opt of menu.querySelectorAll('.filter-option')){
      const active=opt.dataset.value===val;
      opt.setAttribute('aria-selected',String(active));
      opt.classList.toggle('is-selected',active);
    }
  }
  function closeMenu(restoreFocus=false){
    if(menu.hidden)return;
    menu.hidden=true;
    wrapper.classList.remove('is-open');
    trigger.setAttribute('aria-expanded','false');
    if(restoreFocus)trigger.focus();
  }
  function openMenu(){
    closeAllFilterMenus(closeMenu);
    menu.hidden=false;
    wrapper.classList.add('is-open');
    trigger.setAttribute('aria-expanded','true');
    const current=menu.querySelector('.filter-option[aria-selected="true"]')||menu.querySelector('.filter-option');
    if(current)current.focus();
  }
  openFilterClosers.add(closeMenu);

  for(const option of Array.from(select.options)){
    const item=document.createElement('button');
    item.type='button';
    item.className='filter-option';
    item.setAttribute('role','option');
    item.dataset.value=option.value;
    item.innerHTML=`<span class="filter-option-content">${iconFor(option.value)}<span class="filter-option-text"></span></span><svg class="filter-check" viewBox="0 0 20 20" width="15" height="15" aria-hidden="true"><path d="m4.5 10.5 3.5 3.5 7.5-7.5"/></svg>`;
    item.querySelector('.filter-option-text').textContent=option.textContent;
    item.addEventListener('click',()=>{
      const changed=select.value!==option.value;
      select.value=option.value;
      syncTrigger();
      closeMenu(true);
      if(changed)select.dispatchEvent(new Event('change',{bubbles:true}));
    });
    menu.append(item);
  }

  trigger.addEventListener('click',()=>{if(menu.hidden)openMenu();else closeMenu();});
  trigger.addEventListener('keydown',event=>{
    if(event.key==='ArrowDown'||event.key==='ArrowUp'){event.preventDefault();openMenu();}
  });
  menu.addEventListener('keydown',event=>{
    const items=Array.from(menu.querySelectorAll('.filter-option'));
    const idx=items.indexOf(document.activeElement);
    if(event.key==='Escape'){event.preventDefault();closeMenu(true);}
    else if(event.key==='ArrowDown'){event.preventDefault();items[(idx+1)%items.length]?.focus();}
    else if(event.key==='ArrowUp'){event.preventDefault();items[(idx-1+items.length)%items.length]?.focus();}
    else if(event.key==='Home'){event.preventDefault();items[0]?.focus();}
    else if(event.key==='End'){event.preventDefault();items[items.length-1]?.focus();}
    else if(event.key==='Tab'){closeMenu(false);}
  });

  syncTrigger();
  select.addEventListener('change',syncTrigger);
  wrapper.append(trigger,menu);
}

for(const id of ['historyPlatform','historyPeriod','historyKind']){
  const el=$(id);
  el.addEventListener('change',()=>loadHistory());
  enhanceSelect(el);
}
document.addEventListener('click',event=>{if(!event.target.closest('.filter-select'))closeAllFilterMenus();});

AkisCommon.bindPwaShell();

api('session').then(result=>{
  if(!result.authenticated)location.replace('./?auth=1');
  else{
    AkisCommon.hydrateAccount(result);
    loadHistory();
  }
}).catch(e=>message(e&&e.status?e.message:(navigator.onLine?'Panele erişilemiyor. Sayfayı yenile.':'İnternet bağlantısı gerekiyor.')));
