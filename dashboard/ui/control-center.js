'use strict';
(() => {
  Object.assign(sections,{
    notifications:['Bildirim merkezi.','Açık sorunlar, incelemeler ve düzelen olaylar.'],
    resources:['Kaynak geçmişi.','Panel kapalıyken de kaydedilen gerçek sunucu ölçümleri.'],
    akis:['Akış yönetimi.','Hazırlanan dosyalar, kuyruk ve platformlara göre performans.'],
    activity:['Yönetim geçmişi.','Kim, ne zaman, hangi işlemi yaptı?'],
    maintenance:['Bakım modu.','Kontrolleri durdurmadan bildirimleri süreli sustur.']
  });
  const state={busy:{},cache:{},range:'1h',metric:'cpu',auditPage:1};
  const titles={server:'Sunucu',akis:'Akış',jellyfin:'Jellyfin',minecraft:'Minecraft',drive:'Google Drive',disk:'Disk',all:'Tüm kontroller'};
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
  $('cc-maintenance-list').addEventListener('click',event=>{const button=event.target.closest('[data-cc-maint-end]');if(button)action({action:'maintenance-end',id:Number(button.dataset.ccMaintEnd)},button).catch(()=>{});});
  $('cc-maintenance-form').addEventListener('submit',async event=>{event.preventDefault();const button=$('cc-maintenance-submit');set('cc-maintenance-result','Kaydediliyor…');try{const result=await action({action:'maintenance-start',scope:$('cc-maintenance-scope').value,minutes:Number($('cc-maintenance-minutes').value),reason:$('cc-maintenance-reason').value.trim()},button);if(result){set('cc-maintenance-result',result.message);$('cc-maintenance-reason').value='';}}catch(error){set('cc-maintenance-result',error.message);}});
  // Forms stay in the DOM; refresh result bodies and preserve row-button focus.
  setInterval(()=>{if(!document.hidden)load();},15000);
  document.addEventListener('visibilitychange',()=>{if(!document.hidden)load();});
  window.addEventListener('resize',()=>{if(section==='resources'&&state.cache.resources)resources(state.cache.resources);});
  document.body.classList.add('cc-enhanced');load();
})();
