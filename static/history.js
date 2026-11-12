const $ = id => document.getElementById(id);
function closeAccountMenu(restoreFocus=false){
  $('accountMenuToggle').setAttribute('aria-expanded','false');
  $('accountNav').classList.remove('is-open');
  if(restoreFocus)$('accountMenuToggle').focus();
}
$('accountMenuToggle').addEventListener('click',()=>{
  const open=$('accountMenuToggle').getAttribute('aria-expanded')!=='true';
  $('accountMenuToggle').setAttribute('aria-expanded',String(open));
  $('accountNav').classList.toggle('is-open',open);
});
$('accountNav').addEventListener('click',event=>{if(event.target.closest('button,a'))closeAccountMenu();});
document.addEventListener('click',event=>{if(!event.target.closest('.account-controls'))closeAccountMenu();});
document.addEventListener('keydown',event=>{if(event.key==='Escape'&&$('accountMenuToggle').getAttribute('aria-expanded')==='true'){closeAccountMenu(true);event.preventDefault();}});
window.matchMedia('(max-width:740px)').addEventListener('change',()=>closeAccountMenu());

function message(text='') { $('message').textContent=text; $('message').hidden=!text; }
async function api(path, body) {
  const response = await fetch('api/' + path, {method:body === undefined ? 'GET' : 'POST',headers:body === undefined ? {} : {'Content-Type':'application/json'},body:body === undefined ? undefined : JSON.stringify(body)});
  const result = await response.json();
  if (!response.ok) {
    if(response.status === 401) { location.replace('./'); }
    const error=new Error(result.error || 'İşlem tamamlanamadı. Tekrar dene.');error.status=response.status;throw error;
  }
  return result;
}
$('logout').addEventListener('click', async()=>{try{await api('logout',{});location.href='./';}catch(e){message(e.message);}});

function qualityLabel(item){return item.mode==='audio'?'MP3 · '+item.quality+' kbps':item.quality==='best'?'Kaynak kalitesi':item.quality+'p';}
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
  metadata.textContent=qualityLabel(item)+' · '+(item.size/1024/1024).toFixed(1)+' MB · '+date;
  if(item.download_name){const name=document.createElement('p');name.className='hint';name.textContent='Dosya: '+item.download_name+'.'+(item.mode==='audio'?'mp3':'mp4');content.append(name);}
  content.append(source,title,metadata); row.append(content);
  if(item.available){
    const link=document.createElement('a'); link.className='button history-action'; link.textContent='Tekrar indir'; link.href='api/jobs/'+encodeURIComponent(item.job_id)+'/file'; row.append(link);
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
  remove.addEventListener('click',async()=>{
    if(remove.dataset.confirm!=='yes'){remove.dataset.confirm='yes';remove.textContent='Evet, kaldır';return;}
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
    X: '<svg viewBox="0 0 24 24" width="14" height="14" aria-hidden="true" class="filter-icon filter-icon-fill"><path d="M18.9 2H22l-6.8 7.8L23.2 22H17l-4.9-7.4L5.6 22H2.4l8.2-9.4L.8 2h6.4l4.5 6.8ZM17.8 20h1.7L6.2 3.9H4.4Z"/></svg>',
    TikTok: '<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true" class="filter-icon filter-icon-fill"><path d="M16.6 1c.4 3.2 2.2 5.1 5.4 5.3v4.1a10 10 0 0 1-5.3-1.6v7.7a7.5 7.5 0 1 1-6.4-7.4v4.2a3.4 3.4 0 1 0 2.3 3.2V1Z"/></svg>',
    Instagram: '<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true" class="filter-icon"><rect x="3" y="3" width="18" height="18" rx="5"/><circle cx="12" cy="12" r="4"/><circle cx="17.5" cy="6.5" r="1" fill="currentColor" stroke="none"/></svg>',
    Facebook: '<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true" class="filter-icon filter-icon-fill"><path d="M22 12a10 10 0 1 0-11.6 9.9v-7h-2.5V12h2.5V9.8c0-2.5 1.5-3.9 3.8-3.9 1.1 0 2.2.2 2.2.2v2.4H15c-1.2 0-1.6.8-1.6 1.6V12h2.8l-.4 2.9h-2.4v7A10 10 0 0 0 22 12Z"/></svg>'
  },
  historyPeriod: {
    default: '<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true" class="filter-icon"><rect x="3" y="5" width="18" height="16" rx="3"/><path d="M16 3v4M8 3v4M3 10h18"/></svg>'
  },
  historyKind: {
    all: '<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true" class="filter-icon"><path d="M4 6h16M4 12h16M4 18h10"/></svg>',
    video: '<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true" class="filter-icon"><rect x="3" y="5" width="18" height="14" rx="3"/><path d="m10 9 5 3-5 3Z"/></svg>',
    audio: '<svg viewBox="0 0 24 24" width="15" height="15" aria-hidden="true" class="filter-icon"><path d="M9 17V6l10-2v11"/><circle cx="6" cy="17" r="3"/><circle cx="16" cy="15" r="3"/></svg>'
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

api('session').then(result=>{
  if(!result.authenticated)location.replace('./');
  else loadHistory();
}).catch(()=>message(navigator.onLine?'Panele erişilemiyor. Sayfayı yenile.':'İnternet bağlantısı gerekiyor.'));
