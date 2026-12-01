'use strict';
(() => {
  Object.assign(sections,{
    notifications:['Bildirim merkezi.','Açık sorunlar, incelemeler ve düzelen olaylar.'],
    resources:['Kaynak geçmişi.','Panel kapalıyken de kaydedilen gerçek sunucu ölçümleri.'],
    akis:['Linkten yönetimi.','Hazırlanan dosyalar, kuyruk ve platformlara göre performans.'],
    activity:['Yönetim geçmişi.','Kim, ne zaman, hangi işlemi yaptı?'],
    maintenance:['Bakım modu.','Kontrolleri durdurmadan bildirimleri süreli sustur.']
  });
  const state={busy:{},cache:{},range:'1h',metric:'cpu',auditPage:1};
  const titles={server:'Sunucu',akis:'Linkten',jellyfin:'Jellyfin',minecraft:'Minecraft',drive:'Google Drive',disk:'Disk',all:'Tüm kontroller'};
  const statusNames={queued:'Kuyrukta',inspecting:'Bilgiler alınıyor',ready:'Kalite bekliyor',downloading:'Hazırlanıyor',cancelling:'İptal ediliyor',complete:'Hazır',error:'Hata',cancelled:'İptal edildi'};
  const phaseNames={inspect:'Bilgi alma',download:'İndirme',iphone:'iPhone dönüşümü',verify:'Doğrulama',queued:'Kuyruk',complete:'Hazır'};
  const levelNames={critical:'Kritik',error:'Hata',warning:'Uyarı'};
  const time=v=>v==null?'Ölçülmedi':`${fmt(v)} sn`;
  const elapsed=(a,b)=>{if(!a)return 'Bilinmiyor';const seconds=Math.max(0,(b||Date.now()/1000)-a);return seconds<60?'1 dk’dan az':seconds<3600?`${Math.floor(seconds/60)} dk`:uptime(seconds);};
  const mark=(label,kind='')=>`<span class="cc-badge ${kind}">${esc(label)}</span>`;
  const empty=text=>`<p class="cc-empty">${esc(text)}</p>`;
  const fresh=result=>result.last_sample&&Date.now()/1000-result.last_sample<180;
  const sampleLabel=result=>result.last_sample?`${fresh(result)?'Son ölçüm':'Ölçüm gecikti'} · ${date(result.last_sample)} · dakikalık kayıt`:'İlk ölçüm henüz alınmadı.';

  async function read(view,params={}){
    const response=await fetch('/dashboard/control/'+view+'?'+new URLSearchParams(params),{cache:'no-store',signal:AbortSignal.timeout(15000)});
    if(response.status===401){location.assign('/dashboard/login');throw Error('Oturum sona erdi.');}
    const result=await response.json();if(!response.ok)throw Error(result.error||'Veriler alınamadı.');return result;
  }
  async function action(payload,button){
    if(button)button.disabled=true;
    try{
      const response=await fetch('/dashboard/control/action',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload),signal:AbortSignal.timeout(15000)});
      if(response.status===401){location.assign('/dashboard/login');return;}
      const result=await response.json();if(!response.ok)throw Error(result.error||'İşlem tamamlanamadı.');
      toast(result.message);await load(section);return result;
    }catch(error){toast(error.message);throw error;}
    finally{if(button?.isConnected)button.disabled=false;}
  }
  function err(view,message){const box=$('cc-error-'+view);if(box){box.hidden=!message;box.textContent=message?message+' Son gösterilen bilgiler eski olabilir.':'';}}

  function home(result){
    set('cc-home-count',count(result.open_count)+' açık sorun');
    $('cc-home-issues').innerHTML=result.incidents.length?result.incidents.slice(0,2).map(row=>`<p><strong>${esc(row.title)}</strong><br>${esc(row.detail)}</p>`).join(''):'<p>İzleme kayıtlarında açık sorun yok.</p>';
    const rows=result.backups;const verified=rows.filter(row=>row.restored===true).length;
    set('cc-home-backup',rows.length?`${verified} / ${rows.length} yedekte örnek geri yükleme doğrulandı`:'İlk yedek kaydı bekleniyor');
    set('cc-home-backup-date',rows.length?'Son kayıt · '+date(Math.max(...rows.map(row=>row.at))):'Geçmiş kayıtlar toplandığında burada görünecek.');
    set('cc-home-maint',result.maintenance.length?result.maintenance.length+' etkin bakım':'Bildirimler açık');
    set('cc-home-maint-detail',result.maintenance.length?result.maintenance.map(row=>(titles[row.scope]||row.scope)+' · '+date(row.expires,true)+' bitiş').join(' / '):'İstersen belirli bir servis için süreli sessizlik başlat.');
    set('cc-home-stamp',sampleLabel(result));
  }
  function incidents(result){
    const filter=$('cc-incident-filter').value,search=$('cc-incident-search').value.trim().toLocaleLowerCase('tr');
    const rows=result.items.filter(row=>(filter==='all'||filter==='open'&&!row.resolved||filter==='resolved'&&row.resolved)&&(!search||(row.title+' '+row.detail).toLocaleLowerCase('tr').includes(search)));
    set('cc-incidents-count',`${rows.length} olay · ${result.items.filter(row=>!row.resolved).length} açık`);
    $('cc-incidents-list').innerHTML=rows.length?rows.map(row=>`<article class="cc-row"><div class="cc-row-heading"><h3>${esc(row.title)}</h3>${mark(row.resolved?'Düzeldi':levelNames[row.level]||'Kontrol edilmeli',row.resolved?'good':row.level==='warning'?'warn':'bad')}</div><p class="cc-detail">${esc(row.detail)}</p><div class="cc-facts"><span>Başlangıç · ${date(row.started)}</span><span>${row.resolved?'Kesinti':'Geçen süre'} · ${elapsed(row.started,row.resolved)}</span><span>Son kontrol · ${date(row.last_seen)}</span><span>Art arda ${count(row.count)} kontrol</span></div><p>Son sağlıklı kontrol: ${row.last_ok?date(row.last_ok):'Henüz kaydedilmedi'} · ${row.source==='panel'?'Kaynak: panel kontrolü (Telegram dışı)':row.last_sent?'Son Telegram teslimi: '+date(row.last_sent):'Telegram teslim kaydı yok'}</p>${row.resolved?`<p>Düzelme · ${date(row.resolved)}</p>`:`<div class="cc-inline-actions">${row.ack_by?mark('İnceleniyor · '+row.ack_by):`<button class="button subtle" data-cc-ack="${row.id}">İnceliyorum</button>`}${row.ack_at?`<span class="cc-label">${date(row.ack_at)}</span>`:''}</div>`}</article>`).join(''):empty(filter==='open'?'Açık sorun yok. Yeni tespitler burada ve Telegram’da görünecek.':'Bu filtrede kayıt bulunamadı. Farklı bir filtre deneyebilirsin.');
    set('cc-incidents-stamp',sampleLabel(result));
  }
  function resources(result){
    const keys=state.metric==='network'?['rx','tx']:[state.metric];
    const points=result.items;const measured=points.filter(row=>keys.some(key=>row[key]!=null));
    set('cc-resource-stamp',sampleLabel(result));
    set('cc-resource-note',points.length?`Mevcut kayıt: ${date(points[0].at)} – ${date(points.at(-1).at)} · eksik aralıklar çizilmez`:'Geçmiş bu özellik açıldıktan sonra birikir; eski günler için ölçüm üretilmez.');
    if(measured.length<2)$('cc-resource-graph').innerHTML=empty('Bu zaman aralığında iki ölçüm grubu gerekiyor. Daha yakın bir aralık seçebilir veya geçmişin birikmesini bekleyebilirsin.');
    else{
      const width=Math.max(240,Math.min(900,$('cc-resource-graph').clientWidth||900)),height=230,left=40,right=width-14,top=16,bottom=190;
      const max=state.metric==='network'?Math.max(1,...measured.flatMap(row=>keys.map(key=>row[key]||0)))*1.1:100;
      const first=points[0].at,last=points.at(-1).at;
      const x=t=>left+(t-first)/Math.max(1,last-first)*(right-left),y=v=>bottom-v/max*(bottom-top);
      const paths=keys.map((key,index)=>{let d='',old=null;for(const row of points){if(row[key]==null){old=null;continue;}d+=(old&&row.at-old<=result.bucket_seconds*3?'L':'M')+x(row.at).toFixed(1)+' '+y(row[key]).toFixed(1)+' ';old=row.at;}return `<path class="${index?'cc-secondary':''}" d="${d}"/>`;}).join('');
      const unit=state.metric==='network'?'Mbps':'%';
      $('cc-resource-graph').innerHTML=`<svg viewBox="0 0 ${width} ${height}" role="img" aria-label="${esc($('cc-resource-metric').selectedOptions[0].textContent)}: ${measured.length} ölçüm, ${esc(date(first))} ile ${esc(date(last))} arası">${[0,.5,1].map(r=>`<line x1="${left}" x2="${right}" y1="${y(r*max)}" y2="${y(r*max)}"/><text x="0" y="${y(r*max)+4}">${fmt(r*max)}</text>`).join('')}${paths}<text x="${left}" y="220">${esc(date(first,true))}</text><text x="${right}" y="220" text-anchor="end">${esc(date(last,true))} · ${unit}</text></svg>`;
    }
    set('cc-resource-legend',state.metric==='network'?'Düz çizgi: gelen · kesikli çizgi: giden · Mbps':state.metric==='disk'?'Kök diskin doluluk oranı · %':'Kullanım oranı · %');
    $('cc-resource-table').innerHTML=points.slice(-20).reverse().map(row=>`<tr><td>${date(row.at)}</td><td>${fmt(row.cpu)}%</td><td>${fmt(row.ram)}%</td><td>${fmt(row.disk)}%</td><td>${fmt(row.rx)} / ${fmt(row.tx)}</td></tr>`).join('');
  }
  function jobsTable(rows,active,expanded=false){
    if(!active&&!expanded&&rows.length>10)return jobsTable(rows.slice(0,10),false,true)+`<details><summary>Daha eski ${rows.length-10} işlemi göster</summary>${jobsTable(rows.slice(10),false,true)}</details>`;
    if(!rows.length)return empty(active?'Şu an hazırlanan veya kalite bekleyen dosya yok.':'Henüz kaydedilmiş son işlem yok. Aşama ölçümleri işlendikçe burada birikir.');
    return `<p class="cc-table-hint">Tüm aşamaları görmek için tabloyu yana kaydır.</p><div class="cc-table-wrap" tabindex="0" role="region" aria-label="İşlem aşamaları"><table class="cc-table"><caption>${active?'Mevcut işler':'Son işlemler'} · ${rows.length} kayıt</caption><thead><tr><th>Platform / kalite</th><th>Durum</th><th>Toplam</th><th>Bilgi alma</th><th>İndirme / birleştirme</th><th>iPhone dönüşümü</th></tr></thead><tbody>${rows.map(row=>`<tr><td><strong>${esc(row.platform||'Bilinmiyor')}</strong><small>${esc(row.quality==='best'?'Kaynak kalitesi':row.quality?row.quality+'p':active?'Kalite seçilmedi':'Kalite kaydı yok')} · ${esc((row.id||'').slice(0,8))}</small></td><td>${mark(statusNames[row.status]||row.status,row.status==='error'?'bad':'')}<small>${esc(phaseNames[row.phase]||row.phase||'')}${row.error_code?' · '+esc(row.error_code):''}</small>${active&&row.progress!=null?`<progress max="100" value="${Number(row.progress)||0}" aria-label="${esc(row.platform)} hazırlama ilerlemesi"></progress>`:''}</td>${['total','inspect','transfer_merge','iphone_prepare'].map(key=>`<td class="cc-timing">${time(row.timings?.[key])}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
  }
  function akis(result){
    $('cc-akis-platforms').innerHTML=result.platforms.length?result.platforms.map(row=>`<p><strong>${esc(row.platform)}</strong><small>${count(row.completed)} hazır / ${count(row.total)} iş · sonuçlananlarda %${fmt(row.error_rate)} hata<br>Ortalama hazırlık: ${time(row.avg_seconds)}</small></p>`).join(''):empty('Son 7 günlük platform kaydı bulunamadı.');
    const recentOpen=$('cc-akis-recent').querySelector('details')?.open;$('cc-akis-active').innerHTML=jobsTable(result.active,true);$('cc-akis-recent').innerHTML=jobsTable(result.recent,false);if(recentOpen)$('cc-akis-recent').querySelector('details')?.setAttribute('open','');set('cc-akis-note',result.note);
    set('cc-akis-stamp','İş kayıtları · '+date(result.at));
    void loadAkisMembers();
  }
  function renderAkisMembers(){
    const list=$('cc-akis-members-list');if(!list)return;
    const rows=state.akisMembers||[];
    const q=($('cc-akis-member-search')?.value||'').trim().toLocaleLowerCase('tr');
    const f=$('cc-akis-member-filter')?.value||'all';
    const shown=rows.filter(m=>{
      const hay=`${m.email||''} ${m.display_name||''} ${m.username||''}`.toLocaleLowerCase('tr');
      return hay.includes(q)&&(f==='all'||(f==='vip'&&m.is_vip)||(f==='pending'&&!m.approved)||(f==='active'&&m.approved&&m.video_access)||(f==='blocked'&&m.approved&&!m.video_access));
    });
    const vips=rows.filter(m=>m.is_vip).length;
    const pending=rows.filter(m=>!m.approved).length;
    set('cc-akis-members-count',`${rows.length} üye · ${vips} Linkten+ · ${pending} onay bekliyor`);
    list.innerHTML=shown.length?shown.map(m=>{
      const title=m.display_name?`${m.display_name} (${m.email})`:m.email;
      const statusBadge=!m.approved?mark('Onay bekliyor','warn'):m.video_access?mark('Erişim açık','good'):mark('Erişim kapalı','bad');
      const vipSource=m.subscription_provider==='admin_grant'?'Yönetici':m.cancel_at_period_end?'İptal bekliyor':'Kullanıcı';
      const vipBadge=m.is_vip?`<span class="cc-badge cc-vip-badge">Linkten+ · ${esc(vipSource)}</span>`:'';
      const primaryBtn=!m.approved
        ?`<button class="button primary" data-akis-action="approve" data-akis-id="${esc(m.id)}">Onayla</button>`
        :`<button class="button subtle" data-akis-action="${m.video_access?'revoke':'grant'}" data-akis-id="${esc(m.id)}">${m.video_access?'Erişimi kapat':'Erişim ver'}</button>`;
      const vipBtn=m.approved
        ?`<button class="button ${m.is_vip?'subtle':'cc-vip-btn'}" data-akis-action="${m.is_vip?'revoke_vip':'grant_vip'}" data-akis-id="${esc(m.id)}">${m.is_vip?'Linkten+ kaldır':'Linkten+ yap'}</button>`
        :'';
      return `<article class="cc-row cc-member-row"><div class="cc-row-heading"><div><h3>${esc(title)}</h3><p class="cc-stamp">${m.username?'@'+esc(m.username)+' · ':''}${count(m.downloads||0)} indirme · ${bytes(m.traffic_bytes||0)} · ${count(m.sessions||0)} oturum</p></div><div class="cc-member-badges">${vipBadge}${statusBadge}</div></div><div class="cc-inline-actions">${vipBtn}${primaryBtn}</div></article>`;
    }).join(''):empty(rows.length?'Filtreye uyan Linkten üyesi yok.':'Henüz kayıtlı Linkten üyesi yok.');
  }
  async function loadAkisMembers(){
    const list=$('cc-akis-members-list');if(!list||state.busy.akisMembers)return;
    state.busy.akisMembers=true;
    try{
      const response=await fetch('/dashboard/video-members/data',{cache:'no-store',signal:AbortSignal.timeout(15000)});
      if(response.status===401){location.assign('/dashboard/login');return;}
      const data=await response.json();if(!response.ok)throw Error(data.error||'Üyeler alınamadı.');
      state.akisMembers=data.members||[];
      renderAkisMembers();
    }catch(error){
      list.innerHTML=empty(error.message||'Üyeler yüklenemedi.');
    }finally{
      state.busy.akisMembers=false;
    }
  }
  const verified=value=>value===true?mark('Doğrulandı','good'):value===false?mark('Başarısız','bad'):mark('Kanıt yok');
  function backups(result){
    $('cc-backup-plans').innerHTML=Object.entries(result.schedule).map(([key,row])=>`<article class="cc-row"><div class="cc-row-heading"><h3>${esc(titles[key])}</h3>${mark(row.active?'Zamanlayıcı açık':'Zamanlayıcı kapalı',row.active?'':'warn')}</div><p>Sonraki çalışma: ${row.next_at?date(row.next_at):esc(row.next_label)}</p></article>`).join('');
    $('cc-backup-calendar').innerHTML=result.items.length?`<div class="cc-table-wrap"><table class="cc-table"><caption>Gerçek yedek kayıtları · son 90 kayıt</caption><thead><tr><th>Tarih / uygulama</th><th>Sonuç</th><th>Yükleme</th><th>Örnek geri yükleme</th></tr></thead><tbody>${result.items.map(row=>`<tr><td>${date(row.at)}<small>${esc(titles[row.scope])}${row.bytes?' · '+bytes(row.bytes):''}</small></td><td>${mark(row.state==='complete'?'Tamamlandı':row.state,row.state==='failed'?'bad':'')}<small>${row.duration!=null?time(row.duration):''}</small></td><td>${verified(row.uploaded)}</td><td>${verified(row.restored)}</td></tr>`).join('')}</tbody></table></div>`:empty('Yedek geçmişi henüz alınmadı. Mevcut manifestler ilk ölçümde eklenir; bundan sonraki sonuçlar saklanır.');
    set('cc-backups-stamp',sampleLabel(result));
  }
  function audit(result){
    const names={ack:'Sorunu incelemeye aldı','maintenance-start':'Bakım başlattı','maintenance-end':'Bakımı bitirdi'};
    $('cc-audit-list').innerHTML=result.items.length?result.items.map(row=>`<article class="cc-row"><div class="cc-row-heading"><h3>${esc(names[row.action]||row.action)}</h3>${mark(row.status==='completed'?'Tamamlandı':row.status==='accepted'?'Başlatıldı':'Başarısız',row.status==='failed'?'bad':'')}</div><p><strong>${esc(row.actor)}</strong> · ${date(row.at)}</p>${Object.keys(row.detail).length?`<p class="cc-detail">${Object.entries(row.detail).map(([key,value])=>esc(({scope:'Kapsam',minutes:'Dakika',reason:'Açıklama',incident_id:'Sorun',id:'Kimlik',member_id:'Üye',action:'İşlem'})[key]||key)+': '+esc(titles[value]||value)).join(' · ')}</p>`:''}</article>`).join(''):empty('Yeni yönetim işlemleri burada kaydedilir. Önceki asistan kayıtlarına Asistan işlemleri bölümünden ulaşabilirsin.');
    set('cc-audit-page',`${result.page}. sayfa · ${count(result.total)} kayıt`);$('cc-audit-prev').disabled=result.page<=1;$('cc-audit-next').disabled=result.page*30>=result.total;
  }
  function maintenance(result){
    $('cc-maintenance-list').innerHTML=result.items.length?result.items.map(row=>`<article class="cc-row"><div class="cc-row-heading"><h3>${esc(titles[row.scope]||row.scope)}</h3>${mark('Bakım etkin')}</div><p class="cc-detail">${esc(row.reason)}</p><div class="cc-facts"><span>Başlatan: ${esc(row.actor)}</span><span>Bitiş: ${date(row.expires)}</span><span>Kalan: ${elapsed(Date.now()/1000,row.expires)}</span></div><button class="button subtle" data-cc-maint-end="${row.id}">Bakımı bitir</button></article>`).join(''):empty('Etkin bakım yok. Bildirimler normal kurallarla gönderiliyor.');
  }
  const renderers={overview:home,notifications:incidents,resources,akis,protection:backups,activity:audit,maintenance};
  const views={overview:'summary',notifications:'incidents',resources:'resources',akis:'akis',protection:'backups',activity:'audit',maintenance:'maintenance'};
  async function load(next=section){
    const view=views[next];if(!view||state.busy[view]||document.hidden)return;
    state.busy[view]=true;
    try{const params=next==='resources'?{range:state.range}:next==='activity'?{page:state.auditPage}:{};const result=await read(view,params);state.cache[next]=result;err(view,'');const focused=document.activeElement;const focusKey=['data-cc-ack','data-cc-maint-end'].find(key=>focused?.hasAttribute(key));const focusValue=focusKey?focused.getAttribute(focusKey):null;renderers[next](result);if(focusKey)document.querySelector(`[${focusKey}="${focusValue}"]`)?.focus({preventScroll:true});}
    catch(error){err(view,error.message);}
    finally{state.busy[view]=false;}
  }
  const inherited=navigate;
  navigate=function(next){inherited(next);load(next);if(['notifications','resources','akis','activity','maintenance'].includes(next))$('mobile-more-open').classList.add('selected');};
  document.querySelectorAll('[data-cc-go]').forEach(button=>button.addEventListener('click',()=>navigate(button.dataset.ccGo)));
  document.querySelectorAll('[data-cc-refresh]').forEach(button=>button.addEventListener('click',()=>load()));
  $('refresh').addEventListener('click',()=>load());
  $('cc-incident-filter').addEventListener('change',()=>{if(state.cache.notifications)incidents(state.cache.notifications);});
  $('cc-incident-search').addEventListener('input',()=>{if(state.cache.notifications)incidents(state.cache.notifications);});
  $('cc-incidents-list').addEventListener('click',event=>{const button=event.target.closest('[data-cc-ack]');if(button)action({action:'ack',incident_id:Number(button.dataset.ccAck)},button).catch(()=>{});});
  $('cc-resource-range').addEventListener('change',event=>{state.range=event.target.value;load('resources');});
  $('cc-resource-metric').addEventListener('change',event=>{state.metric=event.target.value;if(state.cache.resources)resources(state.cache.resources);});
  $('cc-audit-prev').addEventListener('click',()=>{state.auditPage--;load('activity');});$('cc-audit-next').addEventListener('click',()=>{state.auditPage++;load('activity');});
  $('cc-akis-member-search')?.addEventListener('input',renderAkisMembers);
  $('cc-akis-member-filter')?.addEventListener('change',renderAkisMembers);
  $('cc-akis-members-list')?.addEventListener('click',async event=>{
    const button=event.target.closest('[data-akis-action]');if(!button||state.busy.akisMutate)return;
    const id=button.dataset.akisId,act=button.dataset.akisAction;if(!id||!act)return;
    state.busy.akisMutate=true;button.disabled=true;
    try{
      const response=await fetch('/dashboard/api/video-members',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id,action:act}),signal:AbortSignal.timeout(15000)});
      if(response.status===401){location.assign('/dashboard/login');return;}
      const data=await response.json();if(!response.ok)throw Error(data.error||'İşlem tamamlanamadı.');
      toast(act==='grant_vip'?'Linkten+ tanımlandı.':act==='revoke_vip'?'Linkten+ kaldırıldı.':'Üyelik güncellendi.');
      await loadAkisMembers();
    }catch(error){toast(error.message);}
    finally{state.busy.akisMutate=false;if(button.isConnected)button.disabled=false;}
  });
  $('cc-maintenance-list').addEventListener('click',event=>{const button=event.target.closest('[data-cc-maint-end]');if(button)action({action:'maintenance-end',id:Number(button.dataset.ccMaintEnd)},button).catch(()=>{});});
  $('cc-maintenance-form').addEventListener('submit',async event=>{event.preventDefault();const button=$('cc-maintenance-submit');set('cc-maintenance-result','Kaydediliyor…');try{const result=await action({action:'maintenance-start',scope:$('cc-maintenance-scope').value,minutes:Number($('cc-maintenance-minutes').value),reason:$('cc-maintenance-reason').value.trim()},button);if(result){set('cc-maintenance-result',result.message);$('cc-maintenance-reason').value='';}}catch(error){set('cc-maintenance-result',error.message);}});
  // Forms stay in the DOM; refresh result bodies and preserve row-button focus.
  setInterval(()=>{if(!document.hidden)load();},15000);
  document.addEventListener('visibilitychange',()=>{if(!document.hidden)load();});
  window.addEventListener('resize',()=>{if(section==='resources'&&state.cache.resources)resources(state.cache.resources);});
  document.body.classList.add('cc-enhanced');load();
})();

(() => {
 Object.assign(sections,{search:['Genel arama.','İçerik, kullanıcı, iş ve kayıtları tek yerden bul.'],'service-map':['Servis haritası.','Uygulama akışını ve her servisin kendi durumunu gör.'],'disk-forecast':['Disk tahmini.','Ölçülmüş geçmişten hesaplanan, koşullu doluluk eğilimi.']});
 const homeKey='jellypanel.home.v1', labels={'home-shortcuts':'Hızlı erişim','home-metrics':'Kaynak kullanımı','home-control':'Kontrol merkezi','home-forecast':'Disk eğilimi'};
 const destinations={conversation:'Asistan',akis:'Linkten',playback:'Oynatma',protection:'Yedekler','service-map':'Servis haritası','disk-forecast':'Disk tahmini'};
 const defaults=()=>({order:Object.keys(labels),hidden:[],pins:['conversation','akis','protection']});
 let home=defaults(), mapData=null, forecastData=null, searchTimer=null, searchController=null, searchSequence=0;
 const busy=new Set();
 try{const saved=JSON.parse(localStorage.getItem(homeKey));if(saved&&Array.isArray(saved.order)&&Array.isArray(saved.hidden)&&Array.isArray(saved.pins)){home={order:[...new Set(saved.order.filter(k=>Object.hasOwn(labels,k)).concat(Object.keys(labels)))],hidden:[...new Set(saved.hidden.filter(k=>Object.hasOwn(labels,k)))],pins:[...new Set(saved.pins.filter(k=>Object.hasOwn(destinations,k)))]};}}catch{}
 const health=$('health-strip');health.style.order=0;$('home-editor').style.order=-1;
 function renderHome(){home.order.forEach((key,index)=>{const node=$(key);node.style.order=index+1;node.hidden=home.hidden.includes(key);});$('home-pinned-links').innerHTML=home.pins.length?home.pins.map(key=>`<button class="button subtle" data-go="${key}">${esc(destinations[key])}</button>`).join(''):'<p class="cc-stamp">Hızlı erişim bağlantılarını Ana sayfayı düzenle bölümünden seçebilirsin.</p>';}
 function renderEditor(){
  $('home-editor-sections').innerHTML=home.order.map((key,index)=>`<div class="home-editor-row"><label><input type="checkbox" data-home-visible="${key}" ${home.hidden.includes(key)?'':'checked'}>${esc(labels[key])}</label><div><button type="button" class="text-button" data-home-up="${key}" aria-label="${esc(labels[key])} bölümünü yukarı taşı" ${index===0?'disabled':''}>Yukarı</button><button type="button" class="text-button" data-home-down="${key}" aria-label="${esc(labels[key])} bölümünü aşağı taşı" ${index===home.order.length-1?'disabled':''}>Aşağı</button></div></div>`).join('');
  $('home-editor-pins').innerHTML=Object.entries(destinations).map(([key,label])=>`<label><input type="checkbox" data-home-pin="${key}" ${home.pins.includes(key)?'checked':''}>${esc(label)}</label>`).join('');
 }
 function saveHome(){try{localStorage.setItem(homeKey,JSON.stringify(home));$('home-layout-status').textContent='Düzen bu tarayıcıda kaydedildi.';}catch{$('home-layout-status').textContent='Düzen uygulandı; tarayıcı kalıcı kayda izin vermedi.';}renderHome();}
 $('home-editor').addEventListener('change',event=>{const show=event.target.dataset.homeVisible,pin=event.target.dataset.homePin;if(show){home.hidden=event.target.checked?home.hidden.filter(k=>k!==show):[...new Set([...home.hidden,show])];}if(pin){home.pins=event.target.checked?[...new Set([...home.pins,pin])]:home.pins.filter(k=>k!==pin);}saveHome();});
 $('home-editor-sections').addEventListener('click',event=>{const button=event.target.closest('[data-home-up],[data-home-down]');if(!button)return;const key=button.dataset.homeUp||button.dataset.homeDown,index=home.order.indexOf(key),target=index+(button.dataset.homeUp?-1:1);if(target<0||target>=home.order.length)return;[home.order[index],home.order[target]]=[home.order[target],home.order[index]];const attr=button.dataset.homeUp?'data-home-up':'data-home-down';saveHome();renderEditor();const next=$('home-editor-sections').querySelector(`[${attr}="${CSS.escape(key)}"]`);if(next&&!next.disabled)next.focus();else $('home-editor').querySelector('summary').focus();});
 $('home-layout-reset').addEventListener('click',()=>{home=defaults();try{localStorage.removeItem(homeKey);}catch{}renderHome();renderEditor();$('home-layout-status').textContent='Varsayılan düzen geri yüklendi.';});
 renderEditor();renderHome();

 document.querySelectorAll('.nav-group').forEach(group=>group.addEventListener('toggle',()=>{if(!group.open)return;for(const other of group.parentElement.querySelectorAll(':scope > .nav-group'))if(other!==group)other.open=false;}));
 function syncNavigation(){document.querySelectorAll('.nav-item').forEach(button=>{const selected=button.dataset.section===section;button.classList.toggle('selected',selected);if(selected)button.setAttribute('aria-current','page');else button.removeAttribute('aria-current');});document.querySelectorAll('.nav-group').forEach(group=>{const selected=!!group.querySelector(`.nav-item[data-section="${CSS.escape(section)}"]`);group.classList.toggle('is-current',selected);if(selected)group.open=true;else if(!['conversation','search','notifications','overview'].includes(section))group.open=false;});$('mobile-more-open').classList.toggle('selected',!['overview','playback','jobs','protection'].includes(section));}
 async function read(view,params={},signal){const response=await fetch('/dashboard/control/'+view+'?'+new URLSearchParams(params),{cache:'no-store',signal:signal||AbortSignal.timeout(20000)});if(response.status===401){location.assign('/dashboard/login');throw Error('Oturum sona erdi.');}const result=await response.json();if(!response.ok)throw Error(result.error||'Bilgiler alınamadı.');return result;}
 const groupNames={titles:'Dizi ve filmler',members:'Kullanıcılar',jobs:'İndirme işleri',services:'Servisler',incidents:'Hata kayıtları'};
 function searchResults(result){
  let total=0;const parts=[];
  for(const group of result.groups){total+=group.items.length;const rows=group.items.map(item=>{let meta='',action='';if(group.kind==='titles'){meta=[item.year,item.kind==='series'?'Dizi':'Film'].filter(Boolean).join(' · ');if(/^[0-9a-f]{32}$/.test(item.item_id||''))action=`<a class="button subtle" target="_blank" rel="noopener noreferrer" href="https://jellyfin.ardakaratas.com.tr/web/index.html#!/details?id=${item.item_id}">Jellyfin’de aç</a>`;}else if(group.kind==='members'){meta=`${item.email} · ${item.is_vip?'Linkten+ · ':''}${item.approved?'Onaylı':'Onay bekliyor'} · ${item.video_access?'Erişim açık':'Erişim kapalı'}`;action='<a class="button subtle" href="/dashboard/video-members">Üyelikler</a>';}else if(group.kind==='jobs'){meta=`${item.platform||'Platform bilinmiyor'} · ${item.status||'Durum bilinmiyor'} · ${item.id}`;action='<button class="button subtle" data-go="akis">Linkten yönetimi</button>';}else if(group.kind==='services'){meta=`${item.status||'Bilinmiyor'} · ${item.unit}`;action='<button class="button subtle" data-go="services">Servisler</button>';}else{meta=`${item.resolved?'Düzeldi':'Açık'} · ${date(item.started)}`;action=`<button class="button subtle" data-search-incident="${esc(item.title)}">Olayı bul</button>`;}return `<article class="discovery-result"><div><h3>${esc(item.title)}</h3><p>${esc(meta)}</p></div>${action}</article>`;}).join('');parts.push(`<section class="search-group"><h2>${esc(groupNames[group.kind])}</h2>${!group.available?'<p class="discovery-status">Bu kaynak okunamadı; sonuç yok sayılmadı.</p>':rows||'<p class="cc-stamp">Bu kapsamda eşleşme bulunamadı.</p>'}${group.limited?'<p class="cc-stamp">Kapsam veya sonuç sınırına ulaşıldı; aramanı daraltabilirsin.</p>':''}</section>`);}
  $('discovery-search-results').innerHTML=parts.join('');$('discovery-search-status').textContent=`${total} sonuç · Kontrol: ${date(result.checked_at)}. ${result.note}`;
 }
 async function search(){clearTimeout(searchTimer);searchController?.abort();const sequence=++searchSequence,q=$('discovery-search-input').value.trim();$('discovery-search-results').replaceChildren();if(q.length<2){$('discovery-search-status').textContent='En az iki karakter yaz.';return;}const controller=new AbortController();searchController=controller;const timeout=setTimeout(()=>controller.abort(),20000);$('discovery-search-status').textContent='Aranıyor…';try{const result=await read('search',{q,category:$('discovery-search-category').value},controller.signal);if(sequence===searchSequence)searchResults(result);}catch(error){if(sequence===searchSequence)$('discovery-search-status').textContent=error.name==='AbortError'?'Arama durdu veya zaman aşımına uğradı. Tekrar deneyebilirsin.':error.message;}finally{clearTimeout(timeout);}}
 $('discovery-search-input').addEventListener('input',()=>{clearTimeout(searchTimer);searchController?.abort();++searchSequence;searchTimer=setTimeout(search,350);});$('discovery-search-category').addEventListener('change',search);$('discovery-search-form').addEventListener('submit',event=>{event.preventDefault();search();});
 $('discovery-search-results').addEventListener('click',event=>{const button=event.target.closest('[data-search-incident]');if(button){navigate('notifications');$('cc-incident-filter').value='all';$('cc-incident-search').value=button.dataset.searchIncident;$('cc-incident-filter').dispatchEvent(new Event('change'));}});
 function openSearch(){navigate('search');$('discovery-search-input').focus({preventScroll:true});}$('global-search-open').addEventListener('click',openSearch);document.addEventListener('keydown',event=>{if(!event.isComposing&&!event.altKey&&(event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==='k'){event.preventDefault();openSearch();}});

 const positions={web:[1,2],akis:[2,1],jellyfin:[2,2],dashboard:[2,3],drive:[3,2],metadata:[3,3],sync:[3,1],minecraft:[1,4]};
 const impacts={web:'HTTPS üzerinden Linkten, Jellyfin ve dashboard erişimi etkilenebilir. Arka plandaki uygulamalar ayrıca çalışmaya devam edebilir.',drive:'Jellyfin metadata erişimi ve görsel işleyicisi etkilenebilir; önbellekteki veriler çalışmaya devam edebilir.',jellyfin:'Jellyfin üzerinden izleme ve kütüphane işlemleri etkilenebilir.',akis:'Yeni video hazırlama ve Linkten paneli etkilenebilir.',dashboard:'Yönetim paneline erişim etkilenebilir; diğer servislerin durumu ayrıca kontrol edilir.',metadata:'Yeni görsel ve metadata işlemleri gecikebilir.',sync:'Yeni içeriklerin indekse eklenmesi gecikebilir.',minecraft:'Oyun sunucusu bu web akışından bağımsızdır; bu ekran servis üzerinde işlem yapmaz.'};
 function inspectNode(id){if(!mapData)return;const node=mapData.nodes.find(n=>n.id===id);if(!node)return;$('service-map-inspector').innerHTML=`<h3>${esc(node.label)}</h3><p>${esc(node.status||'Durum alınamadı')} · ${esc(node.unit)}</p><p>${esc(impacts[id])}</p>`;document.querySelectorAll('[data-map-node]').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.mapNode===id)));}
 function drawEdges(){if(section!=='service-map'||!mapData)return;const canvas=$('service-map'),svg=canvas.querySelector('svg.map-edges');if(!svg)return;const rect=canvas.getBoundingClientRect();svg.setAttribute('viewBox',`0 0 ${rect.width} ${rect.height}`);let paths='';for(const edge of mapData.edges){const a=canvas.querySelector(`[data-map-node="${edge.source}"]`).getBoundingClientRect(),b=canvas.querySelector(`[data-map-node="${edge.target}"]`).getBoundingClientRect();const x1=a.left+a.width/2-rect.left,y1=a.top+a.height/2-rect.top,x2=b.left+b.width/2-rect.left,y2=b.top+b.height/2-rect.top;paths+=`<path d="M${x1},${y1} C${(x1+x2)/2},${y1} ${(x1+x2)/2},${y2} ${x2},${y2}"/>`;}svg.innerHTML=paths;}
 function renderMap(result){mapData=result;$('service-map-stamp').textContent='Son kontrol · '+date(result.checked_at);$('service-map-note').textContent=result.note;$('service-map').innerHTML='<svg class="map-edges" aria-hidden="true"></svg>'+result.nodes.map(node=>`<button type="button" class="map-node" style="grid-column:${positions[node.id][0]};grid-row:${positions[node.id][1]}" data-map-node="${node.id}" aria-pressed="false"><strong>${esc(node.label)}</strong><span>${esc(node.status||'Durum alınamadı')}</span><span class="map-state">${node.ok===true?'Kontrol normal':node.ok===false?'Kontrol gerekli':'Bilinmiyor'}</span></button>`).join('');$('service-map-edges').innerHTML=result.edges.map(e=>`<p>${esc(result.nodes.find(n=>n.id===e.source).label)} → ${esc(result.nodes.find(n=>n.id===e.target).label)} · ${esc(e.label)}</p>`).join('');requestAnimationFrame(drawEdges);}
 $('service-map').addEventListener('click',event=>{const button=event.target.closest('[data-map-node]');if(button)inspectNode(button.dataset.mapNode);});window.addEventListener('resize',drawEdges);
 const forecastStates={insufficient:'Ölçüm birikiyor',stale:'Ölçüm güncel değil',changed:'Koşullar değişmiş',stable:'Belirgin büyüme yok',unstable:'Dalgalı kullanım',full:'Disk dolu',estimated:'Koşullu tahmin'};
 function renderForecast(result){forecastData=result;$('disk-forecast-stamp').textContent=`Kontrol · ${date(result.checked_at)} · ${result.source}`;const days=value=>value==null?'Hesaplanmadı':value===0?'Eşiğe ulaşıldı':`Yaklaşık ${fmt(value)} gün`;
  $('home-forecast-summary').textContent=result.state==='estimated'?`Bu eğilim sürerse %90 doluluk: ${days(result.days_to_90)}.`:`${forecastStates[result.state]}. ${result.reason}`;
  $('disk-forecast-result').innerHTML=`<h3>${esc(forecastStates[result.state])}</h3><p class="cc-intro">${esc(result.reason)}</p><dl class="forecast-facts"><div><dt>Son doluluk</dt><dd>${result.latest?'%'+fmt(result.latest.disk):'Ölçülmedi'}</dd></div><div><dt>Son boş alan</dt><dd>${result.latest?bytes(result.latest.free):'Ölçülmedi'}</dd></div><div><dt>%90 doluluğa süre</dt><dd>${days(result.days_to_90)}</dd></div><div><dt>Tam doluluğa süre</dt><dd>${days(result.days_to_full)}</dd></div></dl>`;
  const points=result.points||[];if(points.length<2){$('disk-forecast-chart').textContent='Grafik için iki saatlik ölçüm gerekiyor.';}else{const lo=Math.min(...points.map(p=>p.free)),hi=Math.max(...points.map(p=>p.free)),start=points[0].at,end=points.at(-1).at;const line=points.map(p=>`${20+(p.at-start)/Math.max(1,end-start)*860},${160-(p.free-lo)/Math.max(1,hi-lo)*140}`).join(' ');$('disk-forecast-chart').innerHTML=`<svg viewBox="0 0 900 180" role="img" aria-label="Saatlik boş disk alanı. İlk ölçüm ${esc(date(start))}, son ölçüm ${esc(date(end))}. Değerler aşağıdaki tabloda."><polyline points="${line}"/></svg><p class="cc-stamp">${date(start)} — ${date(end)} · Boş alan ${bytes(lo)} – ${bytes(hi)}</p>`;}
  $('disk-forecast-table').innerHTML=points.length?'<table><caption>Saatlik kök disk ölçümleri</caption><thead><tr><th>Zaman</th><th>Boş alan</th><th>Doluluk</th></tr></thead><tbody>'+points.map(p=>`<tr><td>${date(p.at)}</td><td>${bytes(p.free)}</td><td>%${fmt(p.disk)}</td></tr>`).join('')+'</tbody></table>':'<p>Ölçüm yok.</p>';
 }
 async function load(view){if(busy.has(view))return;busy.add(view);const error=$(view==='service-map'?'service-map-error':'disk-forecast-error');error.textContent='Kontrol ediliyor…';try{const result=await read(view);if(view==='service-map')renderMap(result);else renderForecast(result);error.textContent='';}catch(e){error.textContent=e.message;if(view==='disk-forecast')$('home-forecast-summary').textContent='Disk tahmini alınamadı; ayrıntılardan yeniden deneyebilirsin.';}finally{busy.delete(view);}}
 document.querySelectorAll('[data-discovery-refresh]').forEach(button=>button.addEventListener('click',()=>load(button.dataset.discoveryRefresh)));
 const previous=navigate;navigate=function(next){previous(next);syncNavigation();if(next==='service-map'||next==='disk-forecast')load(next);if(next==='overview'&&!forecastData)load('disk-forecast');if(next==='search')$('discovery-search-input').focus({preventScroll:true});};
 syncNavigation();load('disk-forecast');
})();

/* Media care stays inside Library and Playback; no new navigation destinations. */
(() => {
 const library=$('view-library'),playback=$('view-playback');if(!library||!playback)return;
 library.insertAdjacentHTML('afterbegin',`<section class="cc-surface media-care" aria-labelledby="care-title"><div class="cc-toolbar"><h2 id="care-title">Sezon ve bölüm kontrolü</h2></div><p class="cc-intro">Kaynak dosyaları Jellyfin indeksiyle karşılaştır. Bölüm adı, TMDB ve görsel kayıtlarını ayrı gör.</p><form id="care-search-form" class="care-form"><label>Dizi adı<input id="care-search" type="search" required minlength="2" maxlength="160" placeholder="Örn. Behzat Ç."></label><button class="button primary" type="submit">Diziyi bul</button></form><p id="care-state" class="cc-stamp" role="status" aria-live="polite"></p><div id="care-matches"></div><div id="care-health"></div></section><section class="cc-surface media-care" aria-labelledby="care-cache-title"><div class="cc-toolbar"><h2 id="care-cache-title">Afiş önbelleği</h2><button class="button subtle" id="care-cache-refresh">Yenile</button></div><div id="care-cache"><p class="cc-intro">Kütüphane açıldığında ölçülür.</p></div></section>`);
 playback.insertAdjacentHTML('beforeend',`<section class="cc-surface media-care" aria-labelledby="care-report-title"><div class="cc-toolbar"><h2 id="care-report-title">Bu video açılmıyor</h2><button class="button subtle" id="care-reports-refresh">Raporları yenile</button></div><p class="cc-intro">Aktif içerikten tek tuşla rapor açabilir veya açılmayan içeriğin Jellyfin bağlantısını yapıştırabilirsin.</p><div id="care-active"></div><form id="care-report-form" class="care-report-form"><label>Jellyfin içerik bağlantısı veya kimliği<input id="care-report-link" required maxlength="1000" placeholder="Jellyfin içerik bağlantısını yapıştır"></label><label>Ne oldu? <span class="muted">İsteğe bağlı</span><input id="care-report-note" maxlength="500" placeholder="Örn. iPhone’da siyah ekran geliyor"></label><button class="button primary" id="care-report-send" type="submit">Sorun bildir</button></form><p id="care-report-state" role="status" class="cc-stamp" aria-live="polite"></p><div id="care-reports"></div></section>`);
 const busy={};let cacheLoaded=false,reportsLoaded=false;
 async function read(view,params={}){const r=await fetch('/dashboard/control/'+view+'?'+new URLSearchParams(params),{cache:'no-store',signal:AbortSignal.timeout(25000)});if(r.status===401){location.assign('/dashboard/login');throw Error('Oturum sona erdi.');}const d=await r.json();if(!r.ok)throw Error(d.error||'Veri alınamadı.');return d;}
 async function write(payload){const r=await fetch('/dashboard/control/action',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload),signal:AbortSignal.timeout(25000)});const d=await r.json();if(!r.ok)throw Error(d.error||'Rapor kaydedilemedi.');return d;}
 const list=n=>n.length?n.map(x=>'E'+String(x).padStart(2,'0')).join(', '):'—';
 async function health(id){if(busy.health)return;busy.health=true;set('care-state','Kaynak ve indeks kontrol ediliyor…');try{const d=await read('library-health',{item_id:id});$('care-health').innerHTML=`<h3>${esc(d.title)}</h3><p class="cc-stamp">${date(d.at)} · TMDB kimliği: ${d.tmdb?'var':'yok'} · ${d.source_available?'Kaynak dizini okundu':'Kaynak dizini okunamadı'}${d.limited?' · Kontrol kapsamı sınırlı':''}${d.unparsed_files?' · '+count(d.unparsed_files)+' dosyanın bölüm numarası çözülemedi':''}</p><div class="cc-table-scroll" tabindex="0" role="region" aria-label="Sezon karşılaştırması; yatay kaydırılabilir"><table class="care-table"><thead><tr><th>Sezon</th><th>Kaynak / indeks</th><th>İndekse gelmeyen</th><th>Kaynakta görünmeyen</th><th>Görsel kaydı yok</th><th>Genel bölüm adı</th><th>TMDB kaydı yok</th></tr></thead><tbody>${d.seasons.map(s=>`<tr><th>${count(s.season)}<br><span class="muted">${!s.season_indexed?'Sezon indekste yok':s.season_art?'Sezon afişi var':'Sezon afiş kaydı yok'}</span></th><td>${s.source==null?'?':count(s.source)} / ${count(s.indexed)}</td><td>${esc(list(s.not_indexed))}</td><td>${esc(list(s.source_missing))}</td><td>${esc(list(s.without_art))}</td><td>${esc(list(s.generic_names))}</td><td>${esc(list(s.without_tmdb))}</td></tr>`).join('')||'<tr><td colspan="7">Bu dizide indekslenmiş bölüm veya çözümlenmiş kaynak dosya bulunamadı.</td></tr>'}</tbody></table></div><p class="cc-intro">${esc(d.note)}</p>`;set('care-state','Kontrol tamamlandı. Dosya veya metadata değiştirilmedi.');}catch(e){set('care-state',e.message);}finally{busy.health=false;}}
 $('care-search-form').addEventListener('submit',async e=>{e.preventDefault();if(busy.search)return;busy.search=true;set('care-state','Dizi aranıyor…');try{const d=await read('library-health',{q:$('care-search').value});$('care-matches').innerHTML=d.matches.map(m=>`<button class="button subtle" data-care-health="${esc(m.item_id)}">${esc(m.title)}${m.year?' · '+esc(m.year):''} · Kontrol et</button>`).join('');set('care-state',d.matches.length?'Kontrol etmek istediğin diziyi seç.':'Mevcut indeks kapsamında eşleşme bulunamadı.');}catch(e){set('care-state',e.message);}finally{busy.search=false;}});
 async function loadCache(){if(busy.cache)return;busy.cache=true;try{const d=await read('image-cache');$('care-cache').innerHTML=`<dl class="forecast-facts"><div><dt>Yerel kullanım</dt><dd>${d.used_bytes==null?'Ölçülemedi':bytes(d.used_bytes)}</dd></div><div><dt>Önbellek sınırı</dt><dd>${d.limit_bytes==null?'Doğrulanamadı':bytes(d.limit_bytes)}</dd></div><div><dt>Disk boş alan koruması</dt><dd>${d.min_free_bytes==null?'Doğrulanamadı':bytes(d.min_free_bytes)}</dd></div><div><dt>Ölçüm</dt><dd>${date(d.at,true)}</dd></div></dl><p class="cc-intro">${esc(d.note)}</p>`;cacheLoaded=true;}catch(e){$('care-cache').textContent=e.message;}finally{busy.cache=false;}}
 function reportId(value){value=value.trim();if(/^[a-f0-9]{32}$/i.test(value))return value;let url;try{url=new URL(value);}catch{throw Error('Jellyfin içerik bağlantısı veya 32 karakterlik içerik kimliği gerekli.');}if(url.hostname!=='jellyfin.ardakaratas.com.tr'||!['https:','http:'].includes(url.protocol))throw Error('Kendi Jellyfin içerik bağlantını yapıştır.');const id=url.searchParams.get('id')||(url.hash.match(/[?&]id=([a-f0-9]{32})(?:&|$)/i)||[])[1];if(!id||!/^[a-f0-9]{32}$/i.test(id))throw Error('Bağlantıda içerik kimliği bulunamadı.');return id;}
 async function loadReports(){if(busy.reports)return;busy.reports=true;try{const d=await read('media-reports');$('care-active').innerHTML=d.active.map(a=>`<button class="button subtle" data-care-report="${esc(a.item_id)}">${esc(a.title)} · Açılmıyor</button>`).join('');$('care-reports').innerHTML=d.items.map(r=>`<article class="care-report"><div class="cc-toolbar"><h3>${esc(r.title)}</h3>${badge(r.resolved?'Çözüldü':'Açık',r.resolved?'ok':'warning')}</div><p class="cc-stamp">#${count(r.id)} · ${date(r.at)}${r.resolved?' · Kapatıldı: '+date(r.resolved):''}</p>${r.note?`<p>${esc(r.note)}</p>`:''}<details><summary>Oynatma ve günlük kanıtları</summary><p class="cc-intro">${esc(r.snapshot.note)}</p><pre tabindex="0">${esc(JSON.stringify(r.snapshot,null,2))}</pre></details>${!r.resolved?`<button class="text-button" data-care-resolve="${r.id}">Çözüldü olarak işaretle</button>`:''}</article>`).join('')||'<p class="cc-intro">Henüz kaydedilmiş sorun raporu yok.</p>';reportsLoaded=true;}catch(e){set('care-report-state',e.message);}finally{busy.reports=false;}}
 $('care-report-form').addEventListener('submit',async e=>{e.preventDefault();if(busy.send)return;busy.send=true;$('care-report-send').disabled=true;set('care-report-state','İçerik ve son oynatma kayıtları ilişkilendiriliyor…');try{const d=await write({action:'media-report',item_id:reportId($('care-report-link').value),note:$('care-report-note').value});set('care-report-state',d.message);await loadReports();}catch(e){set('care-report-state',e.message);}finally{busy.send=false;$('care-report-send').disabled=false;}});
 document.addEventListener('click',async e=>{const h=e.target.closest('[data-care-health]');if(h){void health(h.dataset.careHealth);return;}const a=e.target.closest('[data-care-report]');if(a){$('care-report-link').value=a.dataset.careReport;$('care-report-form').requestSubmit();return;}const r=e.target.closest('[data-care-resolve]');if(r){r.disabled=true;try{const d=await write({action:'media-report-resolve',id:Number(r.dataset.careResolve)});set('care-report-state',d.message);await loadReports();}catch(err){set('care-report-state',err.message);}finally{if(r.isConnected)r.disabled=false;}}});
 $('care-cache-refresh').addEventListener('click',loadCache);$('care-reports-refresh').addEventListener('click',loadReports);
 const previous=navigate;navigate=function(next){previous(next);if(section==='library'&&!cacheLoaded)void loadCache();if(section==='playback'&&!reportsLoaded)void loadReports();};
})();
