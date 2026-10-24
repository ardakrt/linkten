'use strict';
function assistantExtras(reply){
 const box=document.getElementById('chat-messages');
 if(reply.sources?.length){const line=document.createElement('p');line.className='assistant-sources';line.textContent=reply.sources.map(s=>`${s.state==='unavailable'?'Doğrulanamadı':'Kontrol'}: ${date(s.checked_at)} · ${s.source}`).join('\n');box.append(line);}
 if(reply.links?.length){const nav=document.createElement('div');nav.className='assistant-links';for(const item of reply.links){let control;if(item.section){control=document.createElement('button');control.type='button';control.addEventListener('click',()=>{document.querySelector(`[data-section="${CSS.escape(item.section)}"]`)?.click();document.getElementById('chat-close').click();});}else{try{const url=new URL(item.href);if(url.origin!=='https://jellyfin.ardakaratas.com.tr'||!url.pathname.startsWith('/web/'))continue;control=document.createElement('a');control.href=url.href;control.target='_blank';control.rel='noopener noreferrer';}catch{continue;}}control.textContent=item.label;nav.append(control);}box.append(nav);}
}
const $ = id => document.getElementById(id);
const number = new Intl.NumberFormat('tr-TR', {maximumFractionDigits:1});
const integer = new Intl.NumberFormat('tr-TR', {maximumFractionDigits:0});
const esc = value => String(value ?? '').replace(/[&<>"']/g, char => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[char]));
const fmt = value => value == null ? '—' : number.format(value);
const count = value => value == null ? '—' : integer.format(value);
function bytes(value) { if(value == null) return 'Ölçülemiyor'; const units=['B','KB','MB','GB','TB']; let i=0; while(value>=1024 && i<4){value/=1024;i++;} return `${fmt(value)} ${units[i]}`; }
function date(value, compact=false) { if(!value) return 'Bilgi yok'; const d = new Date(typeof value==='number' ? value*1000:value); if(!Number.isFinite(d.getTime())) return 'Bilgi yok'; return new Intl.DateTimeFormat('tr-TR',{timeZone:'Europe/Istanbul',...(compact?{hour:'2-digit',minute:'2-digit'}:{day:'2-digit',month:'short',hour:'2-digit',minute:'2-digit'})}).format(d); }
function indexingSummary(index={}) { if(index.stage==='indexing_complete')return 'Tamamlandı';if(index.stage==='repair_failed')return 'Tamamlanamadı';if(index.phase==='poster_upload')return 'İndeksleme tamamlandı · afişler yükleniyor';if(index.phase==='drive_cache_warming')return 'Drive dizinleri hazırlanıyor';if(index.state==='Running')return 'Sürüyor · %'+count(index.progress||0);return 'Beklemede'; }
function uptime(seconds){if(seconds==null)return '—';const days=Math.floor(seconds/86400),hours=Math.floor(seconds%86400/3600),mins=Math.floor(seconds%3600/60);return days?`${days} gün ${hours} sa`:`${hours} sa ${mins} dk`;}
function icon(name){return `<svg aria-hidden="true"><use href="#i-${name}"/></svg>`;}
function badge(text,level=''){return `<span class="badge ${['ok','warning','danger'].includes(level)?level:''}">${esc(text)}</span>`;}
function set(id,value){$(id).textContent=value;}
function meter(id,value){$(id).style.width=`${Math.max(0,Math.min(100,value||0))}%`;$(id).style.background=value>=90?'var(--red)':value>=75?'var(--amber)':'var(--accent)';}
let data=null,section='overview',chartMode='cpu',serviceFilter='all',lastSuccess=0,inFlight=false,pollTimer=null,logLines=[],logLoading=false;
const sections={overview:['Sunucunun nabzı.','Sağlık, medya işleri ve kaynaklar. Tek bir bakışta.'],protection:['Yedek & koruma.','Doğrulanmış yedekler, aktarım kuyruğu ve Telegram bildirimleri.'],jobs:['Medya işleri.','TMDB eşleştirmeleri, bulut deposu ve içerik eşitleme.'],library:['Kütüphanen.','İndekslenmiş içerikler, kullanıcılar ve son hareketler.'],services:['Servis kontrolü.','Her servisin gerçek durumu ve kaynak kullanımı.'],logs:['Günlükler.','Sorunun izini bul. Kaynağı seç, satırları filtrele.']};
function navigate(next){
  if(!sections[next])return;
  const changed=section!==next;
  navigateNow(next);
  if(!changed||matchMedia('(prefers-reduced-motion: reduce)').matches)return;
  const view=$(`view-${next}`);
  for(const el of [view,document.querySelector('.page-heading')]){
    if(!el||typeof el.animate!=='function')continue;
    el.getAnimations().forEach(animation=>animation.cancel());
    el.animate([{opacity:0,transform:'translateY(8px)'},{opacity:1,transform:'translateY(0)'}],{duration:280,easing:'cubic-bezier(.2,.7,.2,1)'});
  }
}
function navigateNow(next){if(!sections[next])return;section=next;document.querySelectorAll('.view').forEach(el=>el.hidden=el.id!==`view-${next}`);document.querySelectorAll('.nav-item').forEach(el=>{const active=el.dataset.section===next;el.classList.toggle('selected',active);if(active)el.setAttribute('aria-current','page');else el.removeAttribute('aria-current');});set('page-title',sections[next][0]);set('page-description',sections[next][1]);if(next==='logs')loadLogs();if(next==='overview'&&data)renderChart();if(next==='jobs')loadReview();window.scrollTo({top:0,behavior:'instant'});}
function toast(message){set('toast',message);$('toast').hidden=false;clearTimeout(toast.timer);toast.timer=setTimeout(()=>$('toast').hidden=true,4500);}
function connection(){const stale=lastSuccess && (Date.now()-lastSuccess>35000 || (data?.at && Date.now()-data.at*1000>35000));set('connection',data?.preview?'Sunucu verilerinden önizleme':stale?'Veriler eski · yeniden bağlanıyor':lastSuccess?'Canlı bağlantı':'Bağlantı kuruluyor');$('connection-dot').className=`dot ${stale?'warning':lastSuccess?'ok':''}`;}
function detail(id,entries){$(id).innerHTML=entries.map(([name,value])=>`<div><dt>${esc(name)}</dt><dd>${esc(value)}</dd></div>`).join('');}
function render(current){data=current;const m=data.metrics,j=data.jobs,jf=data.jellyfin,mc=data.minecraft;const warning=data.health==='warning',danger=data.health==='danger';
  set('last-updated',`Güncellendi · ${date(data.at,true)}`);set('host-detail',`${count(m.cpu_count)} vCPU · ${bytes(m.ram_total)}`);$('host-dot').className=`dot ${data.health}`;
  set('health-title',danger?'Sunucuda müdahale gerekiyor':warning?'Sunucu çalışıyor, kontrol gereken işler var':'Sunucu sağlıklı');set('health-description',`${data.services.filter(s=>s.ok).length}/${data.services.length} servis normal · ${data.alerts.length?`${data.alerts.length} kontrol başlığı`:'Aktif uyarı yok'}`);$('health-strip').className=`health-strip glass ${data.health}`;$('health-strip').querySelector('use').setAttribute('href',danger||warning?'#i-alert':'#i-check');
  $('cpu').innerHTML=`${fmt(m.cpu_pct)}<em>%</em>`;$('ram').innerHTML=`${bytes(m.ram_used)}<em>/ ${bytes(m.ram_total)}</em>`;$('disk').innerHTML=esc(bytes(m.disk_free));$('network').innerHTML=`${fmt(m.tx_mbps)}<em>Mbps</em>`;
  meter('cpu-meter',m.cpu_pct);meter('ram-meter',m.ram_pct);meter('disk-meter',m.disk_pct);set('cpu-detail',`${count(m.cpu_count)} vCPU · gerçek kullanım`);set('ram-detail',`${fmt(m.ram_pct)}% kullanılıyor · ${bytes(m.ram_available)} kullanılabilir`);set('disk-detail',`${fmt(m.disk_pct)}% dolu · ${bytes(m.disk_total)} toplam`);set('network-in',`Gelen: ${fmt(m.rx_mbps)} Mbps`);set('network-detail',`${m.interface||'Arayüz bilinmiyor'} · açılıştan beri ${bytes(m.tx_bytes)} giden`);set('uptime',uptime(m.uptime));set('load',m.load.map(fmt).join(' / '));
  set('tmdb-status',j.tmdb.status);$('tmdb-badge').innerHTML=esc(j.tmdb.active?'Aktif':j.tmdb.waiting?'Sırada':'Durdu');$('tmdb-badge').className=`badge ${j.tmdb.active?'ok':j.tmdb.waiting?'warning':'danger'}`;set('tmdb-processed',count(j.tmdb.processed));set('tmdb-unmatched',count(j.tmdb.unmatched));set('drive-status',j.drive.mounted?'Metadata dosya sistemi bağlı':'Dosya sistemi bağlı değil');$('drive-dot').className=`dot ${j.drive.mounted?'ok':'danger'}`;set('pending-posters',count(j.xtream.pending_posters));set('last-sync',date(j.xtream.last_sync));set('next-sync',date(j.xtream.next_run));set('job-count',count(j.xtream.pending_posters));$('job-count').hidden=!j.xtream.pending_posters;
  set('alert-count',`${count(data.alerts.length)} başlık`);$('alerts-list').innerHTML=data.alerts.length?data.alerts.map(a=>`<div class="row"><span class="row-icon ${a.level}">${icon('alert')}</span><div class="row-copy"><strong>${esc(a.title)}</strong><p>${esc(a.message)}</p></div><button class="text-button" data-go="${esc(a.section)}" aria-label="${esc(a.title)} ayrıntıları">${icon('arrow')}</button></div>`).join(''):'<div class="empty-state"><strong>Kontrol gerektiren bir uyarı yok.</strong>Servisler ve kaynaklar normal görünüyor.</div>';
  set('session-count',`${count(jf.sessions.length)} izleme`);$('sessions-list').innerHTML=jf.sessions.length?jf.sessions.map(s=>`<div class="row"><span class="row-icon">${icon('film')}</span><div class="row-copy"><strong>${esc(s.title)}</strong><p>${esc(s.user)} · ${esc(s.client)} · ${esc(s.is_paused?'Duraklatıldı':s.method)}</p><p>${esc(s.pos_str)} / ${esc(s.run_str)} · ${fmt(s.pct)}%</p></div></div>`).join(''):`<div class="empty-state"><strong>${jf.reachable?'Şu anda aktif izleme yok.':'Jellyfin’e erişilemiyor.'}</strong>${jf.reachable?'Bir kullanıcı oynatmaya başladığında oturumu burada görünür.':'Oturum durumu şu anda doğrulanamıyor.'}</div>`;
  set('jf-latency',jf.reachable?`${count(jf.latency_ms)} ms · v${jf.version}`:'Yanıt alınamadı');set('mc-players',mc.players==null?'Ölçülemiyor':`${count(mc.players)} / ${count(mc.maximum)} oyuncu`);set('image-cache',bytes(m.cache_bytes));
  set('tmdb-detail-status',j.tmdb.status);detail('tmdb-details',[['İşlenmiş kayıt',count(j.tmdb.processed)],['Eşleşmeyen başlık',count(j.tmdb.unmatched)],['Yeni kurallarla eşleşme bekleyen',count(j.tmdb.awaiting_match)],['İnceleme kaydı',count(j.tmdb.manual_review)],['Ertelenmiş yeniden deneme',count(j.tmdb.deferred)],['Jellyfin kayıt eşlemesi',count(j.tmdb.mapped)],['Son döngü kaydı',date(j.tmdb.last_cycle)],['Eşleme güncellemesi',date(j.tmdb.map_updated)]]);
  set('drive-detail-status',j.drive.mounted?'Bağlı':'Bağlı değil');$('drive-detail-status').className=`badge ${j.drive.mounted?'ok':'danger'}`;detail('drive-details',[['Bağlantı noktası',j.drive.path],['Servis belleği',bytes(j.drive.memory)],['OAuth istemcisi',j.drive.shared_oauth===null?'Bilinmiyor':j.drive.shared_oauth?'Paylaşılan':'Özel istemci'],['Minecraft Drive yedeği',j.drive.backup_verified?'Dosya bütünlüğü doğrulandı':'Doğrulanmış yedek yok'],['Son Minecraft yedeği',date(j.drive.backup_at)],['Yedek boyutu',bytes(j.drive.backup_bytes)],['Sonraki otomatik yedek',date(j.drive.backup_next)],['Kütüphane indeksleme',indexingSummary(j.drive.indexing)],['Aktarım kuyruğu',j.drive.transfer?.available?count(j.drive.transfer.queued):'Alınamadı'],['Yüklenen dosyalar',j.drive.transfer?.available?count(j.drive.transfer.uploading):'Alınamadı'],['Aktarım hataları',j.drive.transfer?.available?count(j.drive.transfer.errors):'Alınamadı']]);$('oauth-note').hidden=!j.drive.shared_oauth;
  set('xtream-status',j.xtream.active?'Eşitleniyor':'Zamanlanmış');detail('xtream-details',[['Son durum kaydı',date(j.xtream.last_run)],['Sonraki çalışma',date(j.xtream.next_run)],['Takip edilen filmler',count(j.xtream.movies)],['Takip edilen diziler',count(j.xtream.shows)],['Bekleyen bildirim',count(j.xtream.pending_notifications)],['Bekleyen görsel',count(j.xtream.pending_posters)]]);
  const lib=data.library;set('library-updated',lib.available?`Okundu · ${date(lib.at,true)}`:'Veritabanı okunamadı');$('library-rows').innerHTML=lib.available?lib.profiles.map(p=>`<tr><td><strong>${esc(p.name)}</strong><small>Profil klasörü</small></td><td>${count(p.movies)}</td><td>${count(p.shows)}</td><td>${count(p.episodes)}</td><td>${count(p.channels)}</td></tr>`).join(''):'<tr><td colspan="5">Kütüphane sayıları alınamadı. Sonraki yenilemede yeniden denenecek.</td></tr>';
  $('users-list').innerHTML=lib.users.length?lib.users.map(u=>`<div class="row"><div class="row-copy"><strong>${esc(u.name)}</strong><p>Son etkinlik · ${date(u.last_active)}</p></div>${badge(u.name==='arda'?'Yönetici':'Kullanıcı')}</div>`).join(''):'<div class="empty-state">Kullanıcı bilgisi alınamadı.</div>';
  $('activity-list').innerHTML=lib.activities.length?lib.activities.map(a=>`<div class="row"><div class="row-copy"><strong>${esc(a.name)}</strong><p>${esc(a.description)}</p></div><small>${date(a.at)}</small></div>`).join(''):'<div class="empty-state">Görüntülenecek hareket kaydı yok.</div>';
  renderProtection(j);renderServices();renderChart();connection();
}
function renderProtection(j){
 const p=j.protection||{},t=j.drive.transfer||{},b=p.boot_backup||{},cats=j.tmdb.review?.categories||{};
 set('backup-summary',j.drive.backup_verified?'Bütünlük doğrulandı':'Doğrulanmış yedek yok');
 set('backup-summary-detail',j.drive.backup_at?date(j.drive.backup_at)+' · '+bytes(j.drive.backup_bytes):'Son başarılı yedek bilinmiyor');
 set('transfer-summary',!t.available?'Ölçüm alınamadı':t.out_of_space||t.errors?'Aktarımda hata var':t.uploading?count(t.uploading)+' dosya yükleniyor':t.queued?count(t.queued)+' dosya sırada':'Kuyruk boş');
 set('transfer-summary-detail',t.available?count(t.errors)+' hata · '+bytes(t.cache_bytes)+' önbellek':'Sonraki yenilemede tekrar denenecek');
 const labels={jellyfin:'Jellyfin',disk:'Disk alanı',backup:'Minecraft yedeği',drive:'Drive',jellyfin_backup:'Jellyfin yedeği'};
 const checks=Object.entries(p.checks||{}),issues=checks.filter(([,v])=>v!=='ok'),active=p.fresh&&checks.length===5;
 set('monitor-summary',!active?'Kontrol kaydı eski':issues.length?issues.length+' kontrolde uyarı':'5 kontrol etkin');
 set('monitor-summary-detail',p.checked?'Son kontrol · '+date(p.checked,true):'Kontrol kaydı yok');
 set('monitor-badge',!active?'Kontrol edilmeli':issues.length?'Uyarı var':'Etkin');$('monitor-badge').className='badge '+(!active||issues.length?'warning':'ok');
 set('monitor-checked',date(p.checked));
 $('monitor-checks').innerHTML=Object.entries(labels).map(([key,label])=>'<div class="monitor-check">'+icon('check')+'<strong>'+esc(label)+'</strong>'+badge(!active?'Güncel değil':p.checks[key]==='ok'?'Normal':'Uyarı',active&&p.checks[key]==='ok'?'ok':'warning')+'</div>').join('');
 set('backup-badge',j.drive.backup_verified?'Doğrulandı':'Kontrol edilmeli');$('backup-badge').className='badge '+(j.drive.backup_verified?'ok':'warning');
 detail('backup-details',[['Son başarılı yedek',date(j.drive.backup_at)],['Boyut',bytes(j.drive.backup_bytes)],['Sonraki çalışma',date(j.drive.backup_next)],['Drive bütünlük kontrolü',j.drive.backup_verified?'Başarılı':'Doğrulanamadı']]);
 set('boot-backup-badge',b.verified?'Doğrulama kaydı var':'Kayıt yok');$('boot-backup-badge').className='badge '+(b.verified?'ok':'warning');
 detail('boot-backup-details',[['Alınma zamanı',date(b.created_utc)],['Yedeklenen disk',b.volume_gb?count(b.volume_gb)+' GB':'—'],['Yedek türü',b.verified?'Tam disk · elle alındı':'—'],['Son Oracle doğrulaması',date(b.verified_utc)]]);
 const jb=p.jellyfin_backup||{},jr=p.jellyfin_backup_run||{},states={preparing:'Tutarlı kopya hazırlanıyor',waiting:'Uygun zaman bekleniyor',uploading:'Drive’a aktarılıyor',checking:'Bütünlük kontrol ediliyor',failed:'Son çalışma başarısız',complete:'Doğrulandı'};
 const verified=jb.sqlite_consistent&&jb.repository_checked&&jb.sample_restore_verified,working=['preparing','waiting','uploading','checking'].includes(jr.state);
 set('jf-backup-badge',states[jr.state]||(verified?'Doğrulandı':'İlk yedek bekleniyor'));$('jf-backup-badge').className='badge '+(jr.state==='failed'?'warning':verified?'ok':'');
 detail('jf-backup-details',[['Son başarılı yedek',date(jb.completed_utc)],['Yedeklenen veri',bytes(jb.data_bytes)],['Yeni eklenen veri',bytes(jb.added_bytes)],['Anlık görüntü',jb.snapshot_id?.slice(0,12)||'Henüz yok'],['Veritabanı tutarlılığı',jb.sqlite_consistent?'Doğrulandı':'Kontrol bekleniyor'],['Depo + örnek dosya geri okuma',verified?'Başarılı':'Kontrol bekleniyor'],['Son işlem',states[jr.state]||'Bekliyor']]);$('jf-backup-action').disabled=working;
 detail('tmdb-review-details',[['Doğru ad doğrulanan',count(cats.verified_alias||0)],['Türü kontrol edilmeli',count(cats.possible_wrong_media_type||0)],['Birden fazla olası sonuç',count(cats.ambiguous_title||0)],['Aranan adlarla sonuç yok',count(cats.no_results_for_searched_names||0)]]);
}
function renderServices(){if(!data)return;let services=data.services.filter(s=>serviceFilter==='all'||serviceFilter==='attention'&&!s.ok||serviceFilter==='jobs'&&['jobs','drive','media'].includes(s.category));set('service-count',`${data.services.filter(s=>s.ok).length}/${data.services.length} normal`);$('service-rows').innerHTML=services.length?services.map(s=>`<tr><td><strong>${esc(s.name)}</strong><small>${esc(s.description)}</small></td><td>${badge(s.status,s.ok?'ok':s.state==='failed'?'danger':'warning')}<small>${esc(s.substate)}</small></td><td>${bytes(s.memory)}</td><td>${count(s.restarts)}</td><td>${date(s.next_run||s.since)}<small>${s.next_run?'Sonraki çalışma':'Son etkinleşme'}</small></td></tr>`).join(''):'<tr><td colspan="5">Bu filtrede servis yok.</td></tr>';}
function renderChart(){if(!data)return;const values=data.history.slice(-120),network=chartMode==='network',keys=network?['rx','tx']:[chartMode],valid=values.filter(v=>keys.some(key=>v[key]!=null));if(valid.length<2){$('resource-chart').innerHTML='<div class="chart-empty">Grafik için iki ölçüm gerekiyor.<small>İlk noktalar birkaç saniye içinde görünür.</small></div>';return;}
  const W=600,H=178,left=35,right=8,top=10,bottom=27,width=W-left-right,height=H-top-bottom,max=network?Math.max(1,...valid.flatMap(v=>keys.map(k=>v[k]||0)))*1.15:100,start=valid[0].at,end=valid[valid.length-1].at;
  let svg=`<svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" aria-hidden="true">`;
  for(let i=0;i<4;i++){const y=top+i*height/3;svg+=`<line class="chart-grid" x1="${left}" y1="${y}" x2="${W-right}" y2="${y}"/><text class="chart-label" x="0" y="${y+4}">${fmt(max*(1-i/3))}${network?'':'%'}</text>`;}
  keys.forEach((key,index)=>{let d='';valid.forEach(v=>{if(v[key]==null)return;const x=left+(v.at-start)/(end-start)*width,y=top+(1-v[key]/max)*height;d+=`${d?'L':'M'}${x.toFixed(2)},${y.toFixed(2)} `;});svg+=`<path class="chart-line ${index?'secondary':''}" fill="none" d="${d}"/>`;});
  svg+=`<text class="chart-label" x="${left}" y="${H-2}">${date(start,true)}</text><text class="chart-label" x="${W-right}" y="${H-2}" text-anchor="end">${date(end,true)}</text></svg>`;$('resource-chart').innerHTML=svg;$('resource-chart').setAttribute('aria-label',`${network?'Gelen ve giden trafik':chartMode==='ram'?'Bellek':'İşlemci'} geçmişi, ${valid.length} gerçek ölçüm`);set('chart-range',`Son ${Math.max(1,Math.round((end-start)/60))} dakika`);set('chart-legend',network?'Düz çizgi: gelen · Kesikli çizgi: giden · Mbps':`${chartMode==='ram'?'Bellek':'İşlemci'} kullanımı · % · ${valid.length} ölçüm`);
}
async function fetchStatus(){if(inFlight||document.hidden)return;inFlight=true;$('refresh').disabled=true;try{const response=await fetch('/dashboard/status',{cache:'no-store',signal:AbortSignal.timeout(20000)});if(response.status===401){window.location.assign('/dashboard/login');return;}if(!response.ok)throw Error(`Sunucu ${response.status} yanıtı verdi`);const next=await response.json();if(!next.metrics||!next.jobs)throw Error('Beklenen durum verisi alınamadı');lastSuccess=Date.now();$('error-banner').hidden=true;render(next);}catch(error){set('error-banner',`Veriler güncellenemedi. ${data?'Son ölçümler gösteriliyor. ':''}Bağlantını kontrol et veya Yenile’ye bas.`);$('error-banner').hidden=false;set('connection','Bağlantı kesildi');$('connection-dot').className='dot danger';}finally{inFlight=false;$('refresh').disabled=false;}}
async function action(button,path,resultId){button.disabled=true;set(resultId,'İşlem gönderiliyor…');try{const r=await fetch(path,{method:'POST',signal:AbortSignal.timeout(20000)});if(r.status===401){location.assign('/dashboard/login');return;}if(!r.ok)throw Error(`HTTP ${r.status}`);const d=await r.json();set(resultId,d.message||'İşlem kabul edildi.');toast(d.message||'İşlem kabul edildi.');setTimeout(fetchStatus,1500);}catch(e){set(resultId,`İşlem tamamlanamadı (${e.message}). Günlükleri kontrol edip yeniden dene.`);}finally{button.disabled=false;}}
async function loadLogs(){if(logLoading)return;logLoading=true;set('log-meta','Günlük alınıyor…');$('refresh-log').disabled=true;try{const r=await fetch(`/dashboard/logs?source=${encodeURIComponent($('log-source').value)}`,{cache:'no-store',signal:AbortSignal.timeout(10000)});if(r.status===401){location.assign('/dashboard/login');return;}if(!r.ok)throw Error(`HTTP ${r.status}`);const d=await r.json();logLines=d.lines||[];renderLogs();set('log-meta',`${count(logLines.length)} satır · güncellendi ${date(d.at,true)}`);}catch(e){set('log-output',`Günlük alınamadı (${e.message}). Yenile düğmesiyle tekrar deneyebilirsin.`);set('log-meta','Bağlantı hatası');}finally{logLoading=false;$('refresh-log').disabled=false;}}
function renderLogs(){const term=$('log-search').value.toLocaleLowerCase('tr'),errors=$('log-errors').checked;const lines=logLines.filter(line=>(!term||line.toLocaleLowerCase('tr').includes(term))&&(!errors||/error|failed|warning|quota|exception|hata|403|429/i.test(line)));set('log-output',lines.join('\n')||'Bu filtreye uyan günlük satırı yok.');}
document.addEventListener('click',event=>{const nav=event.target.closest('[data-section],[data-go]');if(nav){navigate(nav.dataset.section||nav.dataset.go);return;}const log=event.target.closest('[data-log]');if(log){$('log-source').value=log.dataset.log;navigate('logs');return;}const chart=event.target.closest('[data-chart]');if(chart){chartMode=chart.dataset.chart;document.querySelectorAll('[data-chart]').forEach(b=>{b.classList.toggle('active',b===chart);b.setAttribute('aria-pressed',String(b===chart));});renderChart();return;}const filter=event.target.closest('[data-service-filter]');if(filter){serviceFilter=filter.dataset.serviceFilter;document.querySelectorAll('[data-service-filter]').forEach(b=>{b.classList.toggle('active',b===filter);b.setAttribute('aria-pressed',String(b===filter));});renderServices();}});
$('refresh').addEventListener('click',fetchStatus);$('health-details').addEventListener('click',()=>{if(data&&data.alerts.length){$('alerts-list').scrollIntoView({behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth',block:'center'});}else navigate('services');});
$('sync-action').addEventListener('click',()=>action($('sync-action'),'/dashboard/api/sync','sync-result'));$('cache-action').addEventListener('click',()=>action($('cache-action'),'/dashboard/api/clear-cache','cache-result'));
$('log-source').addEventListener('change',loadLogs);$('refresh-log').addEventListener('click',loadLogs);$('log-search').addEventListener('input',renderLogs);$('log-errors').addEventListener('change',renderLogs);$('copy-log').addEventListener('click',async()=>{try{await navigator.clipboard.writeText($('log-output').textContent);toast('Günlük satırları kopyalandı.');}catch(e){toast('Kopyalanamadı. Günlük metnini seçip elle kopyalayabilirsin.');}});
let theme='dark';try{theme=localStorage.getItem('jellypanel-night-theme')||'dark';}catch(e){}document.documentElement.dataset.theme=theme;$('theme').addEventListener('click',()=>{theme=theme==='dark'?'light':'dark';document.documentElement.dataset.theme=theme;try{localStorage.setItem('jellypanel-night-theme',theme);}catch(e){}});
// Keep export in overview; the shared page footer no longer occupies space.
const overviewExport=document.createElement('div');overviewExport.className='overview-actions';
overviewExport.append($('export'));$('view-overview').append(overviewExport);
$('export').className='button subtle';
$('export').addEventListener('click',()=>{if(!data){toast('Önce durum verisinin yüklenmesi gerekiyor.');return;}const blob=new Blob([JSON.stringify(data,null,2)],{type:'application/json'}),url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download=`jellypanel-durum-${new Date(data.at*1000).toISOString().slice(0,10)}.json`;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);});
function tick(){connection();}setInterval(tick,1000);tick();setInterval(fetchStatus,10000);document.addEventListener('visibilitychange',()=>{if(!document.hidden)fetchStatus();});fetchStatus();
// Durable review queue; listing/search never mutate source media.
const reviewState={page:1,pages:1,total:0,items:[],selected:null,candidates:[],chosen:null,busy:false,loading:false};
const reviewLabels={pending:'Araştırma bekliyor',catalog:'Katalogda',queued:'Sırada',processing:'Uygulanıyor',applied:'Uygulandı',skipped:'Ayrıldı',error:'Teknik hata'};
async function reviewRequest(path,options={}){const r=await fetch(path,{cache:'no-store',signal:AbortSignal.timeout(15000),...options});if(r.status===401){location.assign('/dashboard/login');throw Error('Yeniden giriş gerekiyor.');}const value=await r.json();if(!r.ok)throw Error(value.error||'İstek tamamlanamadı.');return value;}
function paintReviewList(){
 $('review-list').innerHTML=reviewState.items.length?reviewState.items.map(item=>`<button class="review-row ${reviewState.selected?.id===item.id?'selected':''}" data-review-id="${esc(item.id)}" aria-pressed="${reviewState.selected?.id===item.id}"><strong>${esc(item.title)}</strong><span>${esc(item.kind==='tv'?'Dizi':'Film')} · ${esc(item.year||'Yıl bilinmiyor')}${badge(reviewLabels[item.status]||'İncele',item.status==='error'?'warning':'')}</span></button>`).join(''):'<div class="empty-state"><strong>Bu listede başlık yok.</strong>Aramayı temizleyebilir veya başka bir liste seçebilirsin.</div>';
 set('review-page',`${reviewState.page} / ${reviewState.pages}`);$('review-prev').disabled=reviewState.page<=1;$('review-next').disabled=reviewState.page>=reviewState.pages;
}
async function loadReview(){if(reviewState.loading)return;reviewState.loading=true;$('review-refresh').disabled=true;try{const params=new URLSearchParams({q:$('review-filter').value,scope:$('review-scope').value,page:String(reviewState.page)});const d=await reviewRequest('/dashboard/review?'+params);Object.assign(reviewState,{items:d.items,total:d.total,page:d.page,pages:d.pages});set('review-counts',`${count(d.total)} başlık · ${$('review-scope').selectedOptions[0].textContent}`);if(reviewState.selected&&!d.items.some(x=>x.id===reviewState.selected.id)){reviewState.selected=null;$('review-inspector').innerHTML='<div class="empty-state"><strong>Liste güncellendi.</strong>Başlık sonucu ilgili filtreye taşındı.</div>';}paintReviewList();}catch(e){set('review-message',e.message);$('review-list').innerHTML='<div class="empty-state">Liste alınamadı. Yenile ile tekrar deneyebilirsin.</div>';}finally{reviewState.loading=false;$('review-refresh').disabled=false;}}
function selectReview(ident){const item=reviewState.items.find(x=>x.id===ident);if(!item)return;reviewState.selected=item;reviewState.candidates=[];reviewState.chosen=null;paintReviewList();const locked=['queued','processing'].includes(item.status);
 $('review-inspector').innerHTML=`<h3>${esc(item.title)}</h3><p class="section-intro">${esc(item.kind==='tv'?'Dizi':'Film')} · ${esc(item.year||'Yıl bilinmiyor')} · ${esc(reviewLabels[item.status]||'Katalogda')}${item.selected_title?`<br>Seçilen: ${esc(item.selected_title)} · TMDB ${count(item.tmdb_id)}`:''}</p>${item.error?`<p class="note">${esc(item.error)}</p>`:''}${item.status==='skipped'?`<p class="note">Ayırma nedeni: ${esc(item.reason||'Belirtilmedi')}</p><button class="button subtle" id="review-reopen">Yeniden incele</button>`:locked?'<p class="note">Seçim işleyicide bekliyor. Aktif oynatma veya bakım varsa uygun zamanı bekler. Durumu görmek için listeyi yenile.</p>':`<form class="review-search" id="review-search-form"><label>TMDB’de ara<input id="review-query" type="search" value="${esc(item.title)}" maxlength="120" required minlength="2" placeholder="Türkçe veya orijinal adı"></label><button class="button subtle" id="review-search-action" type="submit">Sonuçları bul</button></form><div class="review-results" id="review-results" aria-label="TMDB arama sonuçları"><p class="empty-state">Arama ${item.kind==='tv'?'dizi':'film'} kataloğunda yapılır. Sonuçların yılını ve açıklamasını karşılaştır.</p></div><div class="review-confirm" id="review-confirm" hidden></div><details class="review-separate"><summary>Bulunamadı veya türü farklı mı?</summary><label for="review-reason">Ayırma nedeni</label><input id="review-reason" maxlength="300" placeholder="Örn. TMDB’de yok / film olarak listelenmiş"><button class="button subtle" id="review-skip">Ayrı listeye al</button></details>`}`;
 set('review-message','');
 if($('review-search-form'))$('review-search-form').addEventListener('submit',searchReview);
 if($('review-skip'))$('review-skip').addEventListener('click',()=>decideReview('skip'));
 if($('review-reopen'))$('review-reopen').addEventListener('click',()=>decideReview('reopen'));
}
async function searchReview(event){event.preventDefault();if(reviewState.busy)return;reviewState.busy=true;$('review-search-action').disabled=true;reviewState.chosen=null;$('review-confirm').hidden=true;set('review-message','TMDB sonuçları alınıyor…');try{const d=await reviewRequest('/dashboard/tmdb-search?'+new URLSearchParams({id:reviewState.selected.id,q:$('review-query').value}));reviewState.candidates=d.results;$('review-results').innerHTML=d.results.length?d.results.map((item,index)=>`<button class="review-candidate" data-review-candidate="${index}" aria-pressed="false">${item.poster?`<img class="review-poster" src="${esc(item.poster)}" alt="" loading="lazy" referrerpolicy="no-referrer" width="58" height="87">`:'<span class="review-poster" aria-hidden="true"></span>'}<span><strong>${esc(item.title)}</strong><small>${esc(item.original_title||'')} · ${esc(item.year||'Yıl bilinmiyor')} · TMDB ${count(item.id)}</small><p>${esc(item.overview||'Açıklama yok.')}</p></span></button>`).join(''):'<div class="empty-state"><strong>Bu adla sonuç bulunamadı.</strong>Orijinal adı deneyebilir veya başlığı ayrı listeye alabilirsin.</div>';set('review-message',`${d.results.length} sonuç bulundu. Doğru kaydı seç.`);}catch(e){set('review-message',e.message);}finally{reviewState.busy=false;$('review-search-action').disabled=false;}}
function chooseReview(index){const item=reviewState.candidates[index];if(!item)return;reviewState.chosen=item;document.querySelectorAll('[data-review-candidate]').forEach(b=>{const yes=Number(b.dataset.reviewCandidate)===index;b.classList.toggle('selected',yes);b.setAttribute('aria-pressed',String(yes));});$('review-confirm').hidden=false;$('review-confirm').innerHTML=`<p><strong>${esc(item.title)} (${esc(item.year||'Yıl bilinmiyor')})</strong> seçildi. Bu seçim başlığın NFO bilgisini ve Jellyfin eşleşmesini günceller. Önceki NFO'nun kopyası saklanır.</p><button class="button primary" id="review-apply">Eşleştirmeyi uygula</button>`;$('review-apply').addEventListener('click',()=>decideReview('match'));}
async function decideReview(type){if(reviewState.busy||!reviewState.selected)return;const body={id:reviewState.selected.id,action:type};if(type==='match'){if(!reviewState.chosen)return;body.tmdb_id=reviewState.chosen.id;}if(type==='skip'){body.reason=$('review-reason').value.trim();if(!body.reason){set('review-message','Ayırma nedenini yaz.');$('review-reason').focus();return;}}reviewState.busy=true;const button=$(type==='match'?'review-apply':type==='skip'?'review-skip':'review-reopen');button.disabled=true;try{const d=await reviewRequest('/dashboard/api/tmdb-review',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});const ident=reviewState.selected.id;await loadReview();const refreshed=reviewState.items.find(x=>x.id===ident);if(refreshed)selectReview(ident);else{reviewState.selected=null;$('review-inspector').innerHTML='<div class="empty-state"><strong>İşlem kaydedildi.</strong>Başlık ilgili listeye taşındı. İncelemeye devam etmek için başka bir başlık seç.</div>';}set('review-message',d.message);toast(d.message);}catch(e){set('review-message',e.message);}finally{reviewState.busy=false;if(button.isConnected)button.disabled=false;}}
$('review-filter-form').addEventListener('submit',e=>{e.preventDefault();reviewState.page=1;loadReview();});$('review-scope').addEventListener('change',()=>{reviewState.page=1;loadReview();});$('review-refresh').addEventListener('click',loadReview);$('review-prev').addEventListener('click',()=>{reviewState.page--;loadReview();});$('review-next').addEventListener('click',()=>{reviewState.page++;loadReview();});
document.addEventListener('click',e=>{const row=e.target.closest('[data-review-id]');if(row&&!reviewState.busy){selectReview(row.dataset.reviewId);return;}const candidate=e.target.closest('[data-review-candidate]');if(candidate&&!reviewState.busy)chooseReview(Number(candidate.dataset.reviewCandidate));});
$('jf-backup-action').addEventListener('click',()=>action($('jf-backup-action'),'/dashboard/api/jellyfin-backup','jf-backup-result'));
// AI research is asynchronous; the existing review action remains the only apply path.
let aiLastResult='';
let aiAutoInitialized=false;
let flowCountsSignature="";
async function loadAI(){
 if(section!=='jobs')return;
 const ident=reviewState.selected?.id;
 try{
  const d=await reviewRequest('/dashboard/ai-status'+(ident?'?id='+encodeURIComponent(ident):''));
  const labels={idle:'Hazır',queued:'Sırada',running:'Araştırılıyor',paused:'Duraklatıldı',completed:'Tamamlandı'};
  const cts=d.counts||{};
  const activeNow=['running','queued'].includes(d.status);
  set('ai-status',activeNow?`${labels[d.status]} · ${count(d.completed||0)} / ${count(d.total||0)} başlık`:d.status==='completed'?'Araştırma tamamlandı':labels[d.status]||'Hazır');
  const progress=$('flow-progress');progress.max=Math.max(1,d.total||0);progress.value=d.completed||0;progress.hidden=!(d.total>0);
  set('flow-waiting',count(Math.max(0,(cts.waiting||0)-(cts.ready||0))));
  set('flow-queued',count((cts.queued||0)+(cts.ready||0)));set('flow-applied',count(cts.applied));set('flow-excluded',count(cts.excluded));set('flow-errors',count(cts.error));
  set('flow-detail',d.error?`Teknik sorun nedeniyle durakladı: ${d.error}`:d.current?`Şimdi: ${d.current}`:(cts.queued||cts.ready)?'Araştırma sonucu kaydedildi. Uygulama işleyicisi oynatma, tarama ve bakım korumalarına göre ilerler.':d.automatic?.paused_by_user?'Sen duraklattın. Başlatınca kaldığı yerden devam eder.':'Yeni başlıklar 5 dakikada bir kontrol edilir. Ayrılan başlıklar tekrar araştırılmaz. Sayaçlar kütüphanenin güncel durumudur.');
  const signatureCounts=JSON.stringify(cts);
  if(signatureCounts!==flowCountsSignature){flowCountsSignature=signatureCounts;void loadReview();}
  const active=['running','queued'].includes(d.status);
  if(active || !aiAutoInitialized){$("ai-auto").checked=Boolean(d.auto_apply);aiAutoInitialized=true;} $("ai-auto").disabled=active;
  ['ai-single','ai-sample','ai-all','ai-resume'].forEach(id=>$(id).disabled=active);
  $('ai-stop').disabled=!active;
  if(!ident)return;
  let box=$('ai-result');
  if(!box){box=document.createElement('div');box.id='ai-result';box.className='note';$('review-inspector').appendChild(box);}
  const signature=JSON.stringify([ident,d.result]);
  if(signature===aiLastResult)return;aiLastResult=signature;
  const r=d.result;
  if(!r){box.textContent='Bu başlık için henüz AI araştırması yok.';return;}
  const c=r.candidate;
  box.innerHTML=`<h3>AI araştırması</h3><p>${esc(r.reason||'')}</p><p class="section-intro">Aranan adlar: ${esc((r.queries||[]).join(' · '))}</p>${c?`<p><strong>${esc(c.title)} (${esc(c.year||'Yıl bilinmiyor')})</strong><br>${esc(c.original_title||'')} · TMDB ${count(c.id)}</p><p>AI değerlendirmesi: %${Math.round((r.confidence||0)*100)} · ${r.auto_safe?'Ad/yıl doğrulaması güçlü':'Seçimi incele'}</p>${c.poster?`<img src="${esc(c.poster)}" alt="" width="92" loading="lazy">`:''}<p>${esc(c.overview||'')}</p><a href="https://www.themoviedb.org/${c.kind}/${c.id}" target="_blank" rel="noopener noreferrer">TMDB kaydını aç</a>${!['queued','processing','applied','skipped'].includes(reviewState.selected.status)?'<button class="button subtle" id="ai-use" style="margin-left:12px">Bu eşleşmeyi seç</button>':''}`:'<p>Doğrulanmış eşleşme bulunamadı; başlık değiştirilmedi.</p>'}`;
  if($('ai-use'))$('ai-use').onclick=()=>{reviewState.candidates=[c];chooseReview(0);};
 }catch(e){set('ai-status',e.message);}
}
async function startAI(mode){
 if(mode==='single'&&!reviewState.selected){set('ai-status','Önce soldan bir başlık seç.');return;}
 try{const d=await reviewRequest('/dashboard/api/ai-start',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({mode,id:reviewState.selected?.id,auto_apply:true})});set('ai-status',d.message);await loadAI();}catch(e){set('ai-status',e.message);}
}
$('ai-single').onclick=()=>startAI('single');$('ai-sample').onclick=()=>startAI('sample');$('ai-all').onclick=()=>startAI('all');$('ai-resume').onclick=()=>startAI('resume');
$('ai-stop').onclick=async()=>{try{const d=await reviewRequest('/dashboard/api/ai-stop',{method:'POST',headers:{'Content-Type':'application/json'},body:'{}'});set('ai-status',d.message);}catch(e){set('ai-status',e.message);}};
setInterval(loadAI,5000);
document.addEventListener('click',e=>{const scope=e.target.closest('[data-review-scope]');if(scope){$('review-scope').value=scope.dataset.reviewScope;reviewState.page=1;void loadReview();}if(e.target.closest('[data-review-id]')){aiLastResult='';void loadAI();}});


(() => {
  const open=document.getElementById('chat-open'), panel=document.getElementById('panel-chat'), close=document.getElementById('chat-close'), form=document.getElementById('chat-form'), input=document.getElementById('chat-input'), messages=document.getElementById('chat-messages'), status=document.getElementById('chat-status'), send=document.getElementById('chat-send');
  let busy=false, hideTimer=null, chatShown=false, workspace=null;
  sections.conversation=['Asistan.','Sunucunu sor, birlikte inceleyelim.'];
  function toggle(show){
    clearTimeout(hideTimer);chatShown=show;
    open.setAttribute('aria-expanded',String(show));
    panel.inert=!show;
    if(show){
      panel.hidden=false;
      void panel.offsetWidth;
      panel.classList.add('chat-visible');
      workspace?.positionPanel();
      input.focus({preventScroll:true});
      requestAnimationFrame(()=>{const turns=messages.querySelectorAll('.chat-message');turns[turns.length-1]?.scrollIntoView({block:'start',behavior:'instant'});});
    }else{
      panel.classList.remove('chat-visible');open.focus();
      if(matchMedia('(prefers-reduced-motion: reduce)').matches)panel.hidden=true;
      else hideTimer=setTimeout(()=>{if(!chatShown)panel.hidden=true;},280);
    }
  }
  open.addEventListener('click',()=>toggle(!chatShown));close.addEventListener('click',()=>toggle(false));
  panel.addEventListener('keydown',e=>{if(e.key==='Escape'){e.preventDefault();if(workspace.docked)workspace.shrink();else toggle(false);}});
  workspace=setupAssistantWorkspace({open,panel,close,input,show:toggle,isShown:()=>chatShown});
  function bubble(text,role='assistant'){const el=document.createElement('div');el.className=`chat-message ${role}`;el.textContent=text;messages.append(el);messages.scrollTop=messages.scrollHeight;return el;}
  async function request(path,body){const response=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body),signal:AbortSignal.timeout(180000)});if(response.status===401){location.assign('/dashboard/login');throw Error('Oturum sona erdi.');}const data=await response.json();if(!response.ok)throw Error(data.error||'Yanıt alınamadı.');return data;}
  function results(data){const responseBubble=bubble(data.message);panel.querySelector('.chat-prompts').hidden=true;assistantExtras(data);for(const item of data.evidence||[]){const details=document.createElement('details');details.className='chat-evidence';const summary=document.createElement('summary');summary.textContent=`${{diagnose:'Hazırlama analizi',changes:'Son değişiklikler',library_recent:'Yeni başlıklar',library_details:'Bölüm ve sezonlar',tracked_jobs:'İş takibi',media_reports:'Oynatma sorun raporları',library_search:'Katalog araması',status:'Sunucu durumu',logs:'Günlükler',library_status:'Kütüphane',library_scan:'Kütüphane taraması',disk_usage:'Disk kullanımı',schedule_status:'Zamanlanmış işler',sync_schedule:'Otomatik eşitleme',monitor_check:'Hata kontrolü',minecraft_backup:'Minecraft yedeği',backup:'Jellyfin yedeği',sync:'IPTV eşitleme',review_list:'Başlık listesi',tmdb_search:'TMDB arama',review_reopen:'Yeniden inceleme',review_skip:'Ayrı liste',match:'TMDB eşleşmesi',research_start:'AI araştırması',research_stop:'Araştırmayı durdurma',metadata_start:'Metadata işleyicisi',nginx_reload:'Web bağlantısı',restart_drive:'Drive bağlantısı',restart_jellyfin:'Jellyfin',backup_status:'Yedek güveni',history:'İşlem geçmişi'}[item.tool]||item.tool} · Ayrıntılar`;const pre=document.createElement('pre');try{pre.textContent=JSON.stringify(JSON.parse(item.result),null,2);}catch{pre.textContent=item.result;}const outcome=document.createElement('p');outcome.className='chat-tool-summary';
try{const value=JSON.parse(item.result);outcome.textContent=value.error?value.error:value.message?value.message:value.accepted?'İstek kabul edildi; tamamlanma durumu ayrıca izlenir.':value.confirmation_required?'Onayını bekliyor; henüz uygulanmadı.':'Güncel bilgiler alındı.';}catch{outcome.textContent='İşlem sonucu alındı.';}
details.append(summary,pre);if(outcome.textContent!=='Güncel bilgiler alındı.')messages.append(outcome);messages.append(details);}for(const action of data.actions||[]){const card=document.createElement('div');card.className='chat-confirm';const title=document.createElement('p');title.textContent=action.label;const detail=document.createElement('pre');detail.textContent=action.details;const yes=document.createElement('button');yes.textContent='Onayla ve uygula';const no=document.createElement('button');no.textContent='Vazgeç';yes.addEventListener('click',async()=>{if(busy)return;yes.disabled=true;no.disabled=true;await run('/dashboard/api/chat-confirm',{id:action.id});});no.addEventListener('click',()=>{yes.disabled=true;no.disabled=true;bubble('İşlem uygulanmadı.');});card.append(title,detail,yes,no);messages.append(card);}requestAnimationFrame(()=>responseBubble.scrollIntoView({block:'start',behavior:'instant'}));}
  async function run(path,body){busy=true;send.disabled=true;input.disabled=true;status.textContent='İnceliyorum…';panel.setAttribute('aria-busy','true');const typing=document.createElement('div');typing.className='chat-typing';typing.setAttribute('aria-hidden','true');typing.append(...[1,2,3].map(()=>document.createElement('i')));messages.append(typing);messages.scrollTop=messages.scrollHeight;try{const reply=await request(path,body);typing.remove();results(reply);status.textContent='Yanıt hazır.';}catch(error){typing.remove();bubble(error.name==='TimeoutError'?'Yanıt gecikti. Aynı işlemi tekrar istemeden önce durumunu kontrol et.':error.message);status.textContent='Yanıt alınamadı.';}finally{typing.remove();busy=false;send.disabled=false;input.disabled=false;panel.setAttribute('aria-busy','false');if(chatShown)input.focus({preventScroll:true});}}
  form.addEventListener('submit',e=>{e.preventDefault();const message=input.value.trim();if(!message||busy)return;panel.querySelector('.chat-prompts').hidden=true;bubble(message,'user');input.value='';run('/dashboard/api/chat',{message});});
  input.addEventListener('keydown',e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();form.requestSubmit();}});
  panel.querySelectorAll('.chat-prompts button').forEach(button=>button.addEventListener('click',()=>{if(busy)return;input.value=button.textContent;form.requestSubmit();}));
})();

(() => {
 const panel=document.getElementById('panel-chat');
 const greeting=panel.querySelector('.chat-message.assistant');
 if(greeting){const title=document.createElement('strong');title.className='chat-welcome-title';title.textContent='Selam Arda.';const copy=document.createElement('p');copy.className='chat-welcome-copy';copy.textContent='Sunucunda ne olup bittiğine birlikte bakalım. Bir soru sor veya yapmak istediğin işlemi yaz.';greeting.replaceChildren(title,copy);}
 const subtitle=panel.querySelector('.chat-header span');
 if(subtitle)subtitle.textContent='Sor, birlikte bakalım. İstersen işleri de yönetirim.';
 const prompts=panel.querySelector('.chat-prompts');
 for(const text of ['Yedekler ne durumda?','Neler yapabiliyorsun?']){
  const button=document.createElement('button');button.type='button';button.textContent=text;
  button.addEventListener('click',()=>{const input=document.getElementById('chat-input');if(input.disabled)return;input.value=text;document.getElementById('chat-form').requestSubmit();});prompts.append(button);
 }
})();

/* Visual refinement: no extra network requests or recurring render animations. */
(() => {
 const footnote=document.querySelector('.chat-footnote');if(footnote)footnote.textContent='AI havuzu · Önemli işlemler onayını bekler.';
 const initialNodes=[...document.querySelectorAll('.metric strong,#resource-chart,#sessions-list')];
 if(!data)initialNodes.forEach(node=>node.classList.add('initial-skeleton'));
 const previousRender=render;
 render=function(current){previousRender(current);initialNodes.forEach(node=>node.classList.remove('initial-skeleton'));};
 document.querySelectorAll('#view-protection>.two-column,#view-library>.two-column').forEach(group=>group.classList.add('unified-surface'));
 const nav=document.querySelector('.sidebar nav');
 if(nav.classList.contains('grouped-nav'))return;
 const glider=document.createElement('span');glider.className='nav-glider';glider.setAttribute('aria-hidden','true');
 nav.prepend(glider);nav.classList.add('has-nav-glider');
 let frame=0,ready=false;
 function position(){
  cancelAnimationFrame(frame);frame=requestAnimationFrame(()=>{
   const selected=[...nav.querySelectorAll('.nav-item.selected')].find(node=>node.offsetWidth>0&&node.offsetHeight>0);
   if(!selected){glider.style.opacity='0';return;}
   if(!ready)glider.style.transition='none';
   glider.style.width=selected.offsetWidth+'px';glider.style.height=selected.offsetHeight+'px';
   glider.style.transform=`translate(${selected.offsetLeft}px,${selected.offsetTop}px)`;glider.style.opacity='1';
   if(!ready){void glider.offsetWidth;glider.style.transition='';ready=true;}
  });
 }
 const observer=new MutationObserver(position);observer.observe(nav,{subtree:true,attributes:true,attributeFilter:['class']});
 if(typeof ResizeObserver==='function')new ResizeObserver(position).observe(nav);else window.addEventListener('resize',position);
 position();
})();

(() => {
 const form=document.getElementById('assistant-preferences-form');
 if(!form)return;
 const style=document.getElementById('assistant-style'), title=document.getElementById('assistant-title'), note=document.getElementById('assistant-preferences-status');
 let ready=false, refreshing=false;const shown=new Map();
 async function api(mode,extra={}){const response=await fetch('/dashboard/api/chat',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({mode,...extra}),signal:AbortSignal.timeout(12000)});const value=await response.json();if(!response.ok)throw Error(value.error||'Asistan bilgisi alınamadı.');return value;}
 function fill(value){style.value=value.style;title.value=value.default_title;}
 document.getElementById('chat-preferences').addEventListener('toggle',async e=>{if(!e.target.open||ready)return;try{const value=await api('preferences-get');fill(value.preferences);ready=true;}catch(error){note.textContent=error.message;}});
 async function save(value){const controls=[...form.querySelectorAll('button')];controls.forEach(b=>b.disabled=true);note.textContent='Kaydediliyor…';try{const result=await api('preferences-save',{preferences:value});fill(result.preferences);ready=true;note.textContent=value.default_title||value.style!=='short'?'Tercihlerin kaydedildi.':'Kayıtlı tercihler silindi; varsayılanlar kullanılıyor.';}catch(error){note.textContent=error.message;}finally{controls.forEach(b=>b.disabled=false);}}
 form.addEventListener('submit',e=>{e.preventDefault();save({style:style.value,default_title:title.value.trim()});});
 document.getElementById('assistant-preferences-clear').addEventListener('click',()=>save({style:'short',default_title:''}));
 async function refresh(){if(refreshing||document.hidden)return;refreshing=true;try{const value=await api('watches');const details=document.getElementById('chat-tracking'), list=document.getElementById('chat-tracking-items');details.hidden=!value.items.length;list.replaceChildren();const labels={backup:'Jellyfin yedeği',minecraft_backup:'Minecraft yedeği',sync:'IPTV eşitleme',library_scan:'Kütüphane taraması',metadata_start:'Metadata işleyicisi',monitor_check:'İzleme kontrolü'};const states={waiting:'Sürüyor',completed:'Tamamlandı',failed:'Hata',unknown:'Doğrulanamadı'};for(const job of value.items){const row=document.createElement('div');row.className='assistant-watch';const heading=document.createElement('strong');heading.textContent=`${labels[job.tool]||job.tool} · ${states[job.state]||job.state}`;const text=document.createElement('p');text.textContent=`${job.detail} Son kontrol: ${date(job.updated)}`;row.append(heading,text);list.append(row);if(shown.has(job.id)&&shown.get(job.id)==='waiting'&&job.state!=='waiting')toast(heading.textContent);shown.set(job.id,job.state);}document.getElementById('chat-tracking-title').textContent=value.items.some(j=>j.state==='waiting')?`Takip edilen işler · ${value.items.filter(j=>j.state==='waiting').length} sürüyor`:'İş takibi · son sonuçlar';if(value.items.some(j=>j.state==='failed'))document.getElementById('chat-status').textContent='Takip edilen bir iş hata ile bitti; ayrıntılarını açabilirsin.';}catch{document.getElementById('chat-tracking-title').textContent='İş takibi güncellenemedi · tekrar denenecek';}finally{refreshing=false;}}
 document.getElementById('chat-open').addEventListener('click',refresh);
 setInterval(()=>{if(!document.getElementById('panel-chat').hidden)refresh();},15000);
})();

function setupAssistantWorkspace({open,panel,close,input,show,isShown}){
 const host=document.getElementById('chat-workspace'), home=panel.parentNode, mode=document.getElementById('chat-mode');
 const options=document.createElement('div');options.className='chat-option-toolbar';const prefs=document.getElementById('chat-preferences');panel.insertBefore(options,prefs);options.append(prefs,document.getElementById('chat-tracking'));
 const storageKey='jellypanel.chat-launch-position.v1';
 const api={docked:false,previous:'overview',positionPanel,shrink};
 let saved=null, drag=null, suppressClick=false;
 try{const value=JSON.parse(localStorage.getItem(storageKey));if(value&&Number.isFinite(value.x)&&Number.isFinite(value.y)&&value.x>=0&&value.x<=1&&value.y>=0&&value.y<=1)saved=value;}catch{}
 const clamp=(value,min,max)=>Math.max(min,Math.min(Math.max(min,max),value));
 function bounds(){const v=window.visualViewport;return {left:(v?.offsetLeft||0)+12,top:(v?.offsetTop||0)+12,width:Math.min(document.documentElement.clientWidth,v?.width||innerWidth),height:v?.height||innerHeight};}
 function place(x,y){const b=bounds();x=clamp(x,b.left,b.left+b.width-24-open.offsetWidth);y=clamp(y,b.top,b.top+b.height-24-open.offsetHeight);Object.assign(open.style,{left:x+'px',top:y+'px',right:'auto',bottom:'auto'});return {x,y};}
 function restore(){if(!saved)return;const b=bounds();place(b.left+saved.x*Math.max(0,b.width-24-open.offsetWidth),b.top+saved.y*Math.max(0,b.height-24-open.offsetHeight));}
 function persist(){const b=bounds(),r=open.getBoundingClientRect();saved={x:clamp((r.left-b.left)/Math.max(1,b.width-24-open.offsetWidth),0,1),y:clamp((r.top-b.top)/Math.max(1,b.height-24-open.offsetHeight),0,1)};try{localStorage.setItem(storageKey,JSON.stringify(saved));}catch{}document.getElementById('chat-position-status').textContent='Asistan düğmesinin konumu kaydedildi.';}
 function positionPanel(){if(api.docked||panel.hidden)return;const b=bounds(),r=open.getBoundingClientRect(),width=Math.min(440,b.width-24),height=panel.getBoundingClientRect().height;const x=r.left+b.width/2> b.left+b.width? r.right-width:r.left;const above=r.top-height-10,below=r.bottom+10;const y=above>=b.top?above:below+height<=b.top+b.height-12?below:b.top;Object.assign(panel.style,{left:clamp(x,b.left,b.left+b.width-width-24)+'px',top:clamp(y,b.top,b.top+b.height-height-24)+'px',right:'auto',bottom:'auto',width:width+'px'});}
 function dock(value){api.docked=value;if(value){host.append(panel);panel.classList.add('chat-docked');for(const key of ['left','right','top','bottom','width'])panel.style.removeProperty(key);panel.setAttribute('role','region');close.hidden=true;open.hidden=true;mode.setAttribute('aria-label','Küçük pencereye geç');mode.querySelector('span').textContent='Küçült';show(true);}else{home.append(panel);panel.classList.remove('chat-docked');panel.setAttribute('role','dialog');close.hidden=false;open.hidden=false;mode.setAttribute('aria-label','Geniş görünümde aç');mode.querySelector('span').textContent='Genişlet';restore();}}
 const inherited=navigate;
 navigate=function(next){if(!sections[next])return;if(next==='conversation'){if(section!=='conversation')api.previous=section;inherited(next);dock(true);}else{if(api.docked){dock(false);show(false);}inherited(next);}};
 function shrink(){navigate(api.previous==='conversation'?'overview':api.previous);show(true);}
 mode.addEventListener('click',()=>api.docked?shrink():navigate('conversation'));
 open.addEventListener('click',event=>{if(suppressClick){event.preventDefault();event.stopImmediatePropagation();suppressClick=false;}},true);
 open.addEventListener('pointerdown',event=>{if(event.button!==0)return;const r=open.getBoundingClientRect();drag={id:event.pointerId,x:event.clientX,y:event.clientY,left:r.left,top:r.top,moved:false};open.setPointerCapture(event.pointerId);});
 open.addEventListener('pointermove',event=>{if(!drag||drag.id!==event.pointerId)return;const dx=event.clientX-drag.x,dy=event.clientY-drag.y;if(!drag.moved&&Math.hypot(dx,dy)<6)return;drag.moved=true;open.classList.add('is-dragging');event.preventDefault();place(drag.left+dx,drag.top+dy);if(isShown())positionPanel();});
 function finish(event,cancelled){if(!drag||event.pointerId!==drag.id)return;const moved=drag.moved,id=drag.id;drag=null;open.classList.remove('is-dragging');if(open.hasPointerCapture(id))open.releasePointerCapture(id);if(moved){suppressClick=true;setTimeout(()=>{suppressClick=false;},250);if(cancelled){if(saved)restore();else for(const key of ['left','right','top','bottom'])open.style.removeProperty(key);}else persist();if(isShown())positionPanel();}}
 open.addEventListener('pointerup',event=>finish(event,false));open.addEventListener('pointercancel',event=>finish(event,true));open.addEventListener('lostpointercapture',event=>finish(event,true));
 open.addEventListener('keydown',event=>{if(!event.altKey)return;if(event.key==='Home'){event.preventDefault();saved=null;try{localStorage.removeItem(storageKey);}catch{}for(const key of ['left','right','top','bottom'])open.style.removeProperty(key);document.getElementById('chat-position-status').textContent='Asistan düğmesi ilk konumuna döndü.';positionPanel();return;}const delta={ArrowLeft:[-16,0],ArrowRight:[16,0],ArrowUp:[0,-16],ArrowDown:[0,16]}[event.key];if(!delta)return;event.preventDefault();const r=open.getBoundingClientRect();place(r.left+delta[0],r.top+delta[1]);persist();positionPanel();});
 function resized(){if(drag)return;if(!open.hidden)restore();if(isShown())positionPanel();}
 window.addEventListener('resize',resized);window.visualViewport?.addEventListener('resize',resized);window.visualViewport?.addEventListener('scroll',resized);
 restore();return api;
}
