const $=id=>document.getElementById(id);
let members=[], busy=false;
function notice(text='',error=false){$('notice').textContent=text;$('notice').hidden=!text;$('notice').dataset.error=String(error);}
async function api(payload){
  const response=await fetch(payload?'/dashboard/api/video-members':'/dashboard/video-members/data',{method:payload?'POST':'GET',headers:payload?{'Content-Type':'application/json'}:{},body:payload?JSON.stringify(payload):undefined});
  if(response.status===401){location.assign('/dashboard/login');throw new Error('Yönetici oturumun sona erdi. Yeniden giriş yap.');}
  const data=await response.json();if(!response.ok)throw new Error(data.error||'İşlem tamamlanamadı. Tekrar dene.');return data;
}
function date(value){return value?new Date(value*1000).toLocaleString('tr-TR',{dateStyle:'short',timeStyle:'short'}):'Henüz giriş yapmadı';}
function button(text,action,member,extra=''){
  const b=document.createElement('button');b.type='button';b.textContent=text;b.className=extra;b.disabled=busy;b.setAttribute('aria-label',`${member.email}: ${text}`);
  b.addEventListener('click',()=>manage(member,action,b.parentElement));return b;
}
function render(){
  const query=$('search').value.trim().toLowerCase(),filter=$('filter').value;
  const rows=members.filter(m=>{
    const hay=(m.email+' '+(m.display_name||'')+' '+(m.username||'')).toLowerCase();
    return hay.includes(query)&&(filter==='all'||(filter==='vip'&&m.is_vip)||(filter==='pending'&&!m.approved)||(filter==='active'&&m.approved&&m.video_access)||(filter==='blocked'&&m.approved&&!m.video_access));
  });
  const pending=members.filter(m=>!m.approved).length;
  const vips=members.filter(m=>m.is_vip).length;
  $('counts').textContent=`${members.length} üye · ${vips} Linkten+ · ${pending} onay bekliyor`;
  $('membersTable').hidden=!rows.length;$('empty').hidden=!!rows.length;$('loading').hidden=true;
  $('empty').firstElementChild.textContent=members.length?'Aramana uygun üyelik yok.':'Henüz üyelik yok.';
  $('members').replaceChildren(...rows.map(m=>{
    const tr=document.createElement('tr'),email=document.createElement('td'),state=document.createElement('td'),dates=document.createElement('td'),actions=document.createElement('td');
    email.textContent=m.display_name?`${m.display_name} (${m.email})`:m.email;
    if(m.username){const handle=document.createElement('small');handle.textContent='@'+m.username;email.append(handle);}
    const meta=document.createElement('small');meta.textContent=`${m.sessions} açık oturum · ${m.downloads||0} indirme · ${bytes(m.traffic_bytes||0)}`;email.append(meta);
    const badge=document.createElement('span');badge.className='member-state'+(!m.approved?' pending':'');badge.textContent=!m.approved?'Onay bekliyor':m.video_access?'Erişimi açık':'Erişimi kapalı';state.append(badge);
    if(m.is_vip){const vip=document.createElement('span');vip.className='member-state vip-pill';const src=m.subscription_provider==='admin_grant'?'Yönetici':m.cancel_at_period_end?'İptal bekliyor':'Kullanıcı';vip.textContent='Linkten+ · '+src;state.append(vip);}
    dates.textContent=date(m.created);const last=document.createElement('small');last.textContent='Son giriş: '+date(m.last_login);dates.append(last);
    const controls=document.createElement('div');controls.className='member-actions';
    if(!m.approved)controls.append(button('Onayla ve erişim ver','approve',m,'primary'));
    else{
      controls.append(button(m.video_access?'Erişimi kapat':'Erişim ver',m.video_access?'revoke':'grant',m,m.video_access?'':'primary'));
      controls.append(button(m.is_vip?'Linkten+ kaldır':'Linkten+ ver',m.is_vip?'revoke_vip':'grant_vip',m,m.is_vip?'':'vip-btn'));
    }
    controls.append(button('Üyeyi sil','confirm-delete',m,'delete'));actions.append(controls);tr.append(email,state,dates,actions);return tr;
  }));
}
function bytes(value){return value>=1024**3?(value/1024**3).toFixed(2)+' GB':(value/1024**2).toFixed(1)+' MB';}
async function loadStats(){
  try{
    const response=await fetch('/dashboard/video-members/statistics');
    if(response.status===401){location.assign('/dashboard/login');return;}
    const data=await response.json();if(!response.ok)throw new Error(data.error||'İstatistikler alınamadı. Yenile düğmesiyle tekrar dene.');
    $('usageTotals').hidden=false;$('statsNotice').textContent='';
    $('statDownloads').textContent=data.totals.downloads.toLocaleString('tr-TR');$('statTraffic').textContent=bytes(data.totals.traffic_bytes);$('statPrepared').textContent=bytes(data.totals.prepared_bytes);$('statErrors').textContent=data.totals.errors.toLocaleString('tr-TR');
    $('usageUsers').replaceChildren(...data.users.map(user=>{const tr=document.createElement('tr');for(const [index,value] of [user.email,user.downloads,bytes(user.traffic_bytes),user.errors].entries()){const cell=document.createElement('td');cell.textContent=value;cell.dataset.label=['E-posta','Dosya','Trafik','Hata'][index];tr.append(cell);}return tr;}));
    $('usageErrors').replaceChildren(...(data.errors.length?data.errors:[null]).map(error=>{const li=document.createElement('li');if(!error){li.textContent='Kayıtlı hata yok.';return li;}const title=document.createElement('strong');title.textContent=error.platform+' · '+error.email;const detail=document.createElement('p');detail.textContent=error.error||'İşlem tamamlanamadı.';const stamp=document.createElement('time');stamp.textContent=date(error.created);stamp.dateTime=new Date(error.created*1000).toISOString();li.append(title,detail,stamp);return li;}));
    const health=data.health;
    $('healthStatus').textContent=!health.worker_alive?'Hazırlama servisi yanıt vermiyor.':health.status==='low_disk'?'Disk alanı azalıyor. Yeni işlemler için en az 3 GB boş alan gerekli.':'Hazırlama servisi çalışıyor.';
    $('healthDisk').textContent=Math.round(100*health.disk_used/health.disk_total)+'%';$('healthFree').textContent=bytes(health.disk_free);
    $('healthQueue').textContent=health.queue+' / '+health.capacity;$('healthActive').textContent=health.active+' / '+health.ready;
    $('healthChecked').textContent='Son kontrol: '+date(health.checked)+' · 15 saniyede bir güncellenir.';
    $('healthPlatforms').replaceChildren(...data.platforms.map(platform=>{
      const tr=document.createElement('tr'),finished=platform.completed+platform.errors;
      const seconds=platform.average_seconds;
      const elapsed=seconds==null?'Henüz ölçüm yok':seconds<60?Math.round(seconds)+' sn':Math.floor(seconds/60)+' dk '+Math.round(seconds%60)+' sn';
      for(const [i,value] of [platform.platform,platform.completed,finished?(100*platform.errors/finished).toFixed(1)+'%':'—',elapsed].entries()){
        const td=document.createElement('td');td.textContent=value;td.dataset.label=['Platform','Hazır dosya','Hata oranı','Ortalama süre'][i];tr.append(td);
      }return tr;
    }));
  }catch(error){$('statsNotice').textContent=error.message;}
}
async function load(){await Promise.all([api().then(data=>{members=data.members;render();}),loadStats()]);}
async function manage(member,action,controls){
  if(busy)return;
  if(action==='confirm-delete'){
    const question=document.createElement('span');question.className='delete-question';question.textContent='Üyelik ve tüm oturumları silinsin mi?';
    const cancel=document.createElement('button');cancel.type='button';cancel.textContent='Vazgeç';cancel.addEventListener('click',render);
    controls.replaceChildren(question,button('Evet, üyeyi sil','delete',member,'delete'),cancel);cancel.focus();return;
  }
  busy=true;notice();render();
  try{await api({id:member.id,action});await load();notice(action==='delete'?'Üyelik ve oturumları silindi.':action==='revoke'?'Erişim kapatıldı ve tüm oturumlar sonlandırıldı.':action==='grant_vip'?'Linkten+ tanımlandı. Üye kişisel kotalardan muaf tutuldu ve profiline Linkten+ rozeti eklendi.':action==='revoke_vip'?'Linkten+ kaldırıldı. Üye standart kotalara döndü.':'Üyelik güncellendi. Video paneline giriş yapabilir.');}
  catch(error){notice(error.message,true);}finally{busy=false;render();}
}
$('createForm').addEventListener('submit',async event=>{
  event.preventDefault();if(busy)return;busy=true;$('createButton').disabled=true;notice();render();
  try{await api({action:'create',email:$('newEmail').value.trim(),password:$('newPassword').value});$('createForm').reset();await load();notice('Üye oluşturuldu. E-posta ve belirlediğin şifreyle giriş yapabilir.');}
  catch(error){notice(error.message,true);}finally{busy=false;$('createButton').disabled=false;render();}
});
$('search').addEventListener('input',render);$('filter').addEventListener('change',render);
$('refresh').addEventListener('click',async()=>{if(busy)return;$('refresh').disabled=true;try{await load();notice();}catch(error){notice(error.message,true);}finally{$('refresh').disabled=false;}});
load().catch(error=>{$('loading').hidden=true;notice(error.message,true);});
setInterval(()=>{if(!document.hidden)loadStats();},15000);
