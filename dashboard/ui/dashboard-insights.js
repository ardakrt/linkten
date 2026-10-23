/* Additional operational views. Refresh only the view the user is reading. */
(() => {
  Object.assign(sections,{playback:['Oynatma.','Aktif izlemeler, oynatma biçimi ve sunucunun toplam yükü.'],incidents:['Sorun geçmişi.','Neler oldu, ne kadar sürdü ve ne zaman düzeldi?'],assistant:['Asistan işlemleri.','Verilen komutlar, gerçek sonuçlar ve desteklenen geri alma işlemleri.']});
  const busy={};let historyData=null,auditPage=1,installPrompt=null;
  async function read(kind,path,render,errorId){
    if(busy[kind]||document.hidden)return;busy[kind]=true;
    try{const response=await fetch(path,{cache:'no-store',signal:AbortSignal.timeout(25000)});if(response.status===401){location.assign('/dashboard/login');return;}const result=await response.json();if(!response.ok)throw Error(result.error||'Veri alınamadı.');$(errorId).hidden=true;render(result);}
    catch(error){const box=$(errorId);box.hidden=false;box.textContent=`${error.message} Son gösterilen veriler eski olabilir.`;}
    finally{busy[kind]=false;}
  }
  const seconds=value=>{if(value==null)return '—';const total=Math.max(0,Math.floor(value));return `${Math.floor(total/3600)?Math.floor(total/3600)+':':''}${String(Math.floor(total/60)%60).padStart(2,'0')}:${String(total%60).padStart(2,'0')}`;};
  const elapsed=(start,end)=>{const value=(new Date(end||Date.now()).getTime()-new Date(start).getTime())/1000;return value<60?'1 dakikadan az':uptime(value);};
  function playbackView(result){
    const m=result.metrics||{};set('playback-resource',`Sunucunun toplamı · İşlemci %${fmt(m.cpu_pct)} · Bellek %${fmt(m.ram_pct)} · Gelen ${fmt(m.rx_mbps)} / giden ${fmt(m.tx_mbps)} Mbps · ${date(result.at,true)}`);
    $('playback-sessions').innerHTML=result.sessions.length?result.sessions.map(row=>{
      const label={DirectPlay:'Doğrudan oynatma',DirectStream:'Doğrudan akış',Transcode:'Dönüştürülüyor'}[row.method]||'Oynatma biçimi bildirilmedi';const progress=row.duration_seconds?Math.min(100,row.position_seconds/row.duration_seconds*100):null;
      return `<article class="playback-item"><div class="playback-heading"><div><h3>${esc(row.title)}</h3><p>${esc(row.user||'Kullanıcı')} · ${esc(row.client||'İstemci')} · ${esc(row.device||'Cihaz')}</p></div>${badge(row.paused?'Duraklatıldı':'İzleniyor',row.paused?'':'ok')}</div><div class="playback-position"><span>${seconds(row.position_seconds)} / ${seconds(row.duration_seconds||null)}</span>${progress==null?'':`<progress max="100" value="${progress}" aria-label="${esc(row.title)} oynatma ilerlemesi"></progress>`}</div><dl class="playback-facts"><div><dt>Oynatma</dt><dd>${esc(label)}</dd></div><div><dt>Akış bit oranı</dt><dd>${row.bitrate==null?'Bildirilmedi':fmt(row.bitrate/1000000)+' Mbps'}</dd></div><div><dt>Dönüştürme hızı</dt><dd>${row.transcoding_fps==null?'Bildirilmedi':fmt(row.transcoding_fps)+' kare/sn'}</dd></div><div><dt>Video / ses</dt><dd>${esc(row.video_codec||'—')} / ${esc(row.audio_codec||'—')}</dd></div></dl>${row.reasons.length?`<p class="insight-note">Dönüştürme nedeni: ${esc(row.reasons.join(', '))}</p>`:''}</article>`;
    }).join(''):'<div class="insight-empty">Şu an aktif oynatma yok.<p>Bir film veya dizi başladığında kullanıcı, cihaz ve oynatma bilgileri burada görünür. Nuvio gibi Jellyfin oturumu bildirmeyen doğrudan bağlantılar görünmeyebilir.</p></div>';
  }
  function incidentView(){
    if(!historyData)return;const filter=$('incident-state').value,term=$('incident-search').value.toLocaleLowerCase('tr');
    set('history-start',`Kayıt başlangıcı: ${date(historyData.started)} · Son gözlem: ${date(historyData.last_observation)}. Daha önceki olaylar bu listede yer almaz.`);
    const rows=historyData.incidents.filter(row=>(filter==='all'||filter==='open'&&!row.resolved||filter==='resolved'&&row.resolved)&&`${row.title} ${row.message}`.toLocaleLowerCase('tr').includes(term));
    $('incident-list').innerHTML=rows.length?rows.map(row=>`<article class="history-item"><div class="history-heading"><h3>${esc(row.title)}</h3>${badge(row.resolved?'Düzeldi':'Devam ediyor',row.resolved?'ok':row.level)}</div><p>${esc(row.message)}</p><dl class="history-times"><div><dt>İlk gözlem</dt><dd>${date(row.started)}</dd></div><div><dt>${row.resolved?'Düzelme gözlemi':'Son gözlem'}</dt><dd>${date(row.resolved||row.last_seen)}</dd></div><div><dt>Gözlenen süre</dt><dd>${elapsed(row.started,row.resolved)}</dd></div></dl>${row.actions?.length?`<details class="audit-details"><summary>Bu sıradaki asistan işlemleri</summary><ul>${row.actions.map(action=>`<li>${date(action.at)} · ${esc(action.label)} · ${esc(auditLabels[action.status]||action.status)}</li>`).join('')}</ul><p class="insight-note">Zamanların örtüşmesi, bu işlemin sorunu düzelttiğini göstermez.</p></details>`:''}</article>`).join(''):'<div class="insight-empty">Bu filtrede kayıt yok.<p>Yeni sorunlar ve düzelmeleri otomatik olarak kaydedilir.</p></div>';
  }
  const auditLabels={running:'Çalıştırılıyor',awaiting_confirmation:'Onay bekliyor',confirmed:'Onaylandı',expired:'Onay süresi doldu',completed:'İşlem uygulandı',accepted:'İstek kabul edildi',failed:'Başarısız',read:'Bilgi okundu'};
  function actionView(){
    if(!historyData)return;
    if(!$('audit-list').contains(document.activeElement)){
      $('audit-list').innerHTML=historyData.actions.length?historyData.actions.map(row=>`<article class="history-item"><div class="history-heading"><h3>${esc(row.label)}</h3>${badge(row.undone?'Geri alındı':auditLabels[row.status]||row.status,row.status==='failed'?'warning':row.status==='completed'?'ok':'')}</div><p>${date(row.at)} · ${esc(row.actor)}${row.finished?' · Sonuç: '+date(row.finished):''}</p><details class="audit-details"><summary>Ayrıntılar ve sonuç</summary><pre>${esc(row.args)}
${esc(row.result||'Sonuç kaydı henüz yok.')}</pre></details>${row.can_undo?`<details class="audit-undo"><summary>${esc(row.undo_label)}</summary><p>Yalnız bu işlemden önceki ayar geri getirilecek. Kayıt sonradan değiştiyse işlem yapılmayacak.</p><button class="button subtle" data-undo-action="${row.id}">Geri almayı onayla</button></details>`:''}</article>`).join(''):'<div class="insight-empty">Henüz işlem kaydı yok.<p>Asistana verdiğin komutlar burada görünecek. Bilgi sorgularını görmek için üstteki seçeneği aç.</p></div>';
    }
    const total=Math.max(1,Math.ceil(historyData.action_total/30));set('audit-page',`${historyData.page} / ${total} · ${count(historyData.action_total)} kayıt`);$('audit-prev').disabled=historyData.page<=1;$('audit-next').disabled=historyData.page>=total;
  }
  function historyView(result){historyData=result;incidentView();actionView();}
  function checkRow(label,value,unknown='Kayıt yok',negative='Doğrulanmadı'){return `<div class="trust-row"><span>${esc(label)}</span>${badge(value===true?'Doğrulandı':value===false?negative:unknown,value===true?'ok':'')}</div>`;}
  function backupView(result){
    const j=result.jellyfin||{},mc=result.minecraft||{},boot=result.boot||{},transfer=result.transfer||{};
    const now=Date.now(),jfAge=j.completed_utc?(now-new Date(j.completed_utc).getTime())/3600000:null,mcAge=mc.completed_utc?(now-new Date(mc.completed_utc).getTime())/3600000:null;
    const timers=result.schedule?.timers||[],next=unit=>date(timers.find(t=>t.unit===unit)?.next_utc);
    $('backup-trust-content').innerHTML=`<div class="trust-columns"><article class="trust-group"><div class="history-heading"><h3>Jellyfin</h3>${badge(jfAge==null?'Kayıt yok':jfAge>30?'Yedek eski':'Son yedek güncel',jfAge!=null&&jfAge<=30?'ok':'warning')}</div><p>Son başarı: ${date(j.completed_utc)}<br>Sonraki çalışma: ${next('jellyfin-backup.timer')}<br>${bytes(j.data_bytes)} · ${count(j.files)} dosya</p>${checkRow('Şifreli yedek',j.encrypted)}${checkRow('Veritabanı tutarlılığı',j.sqlite_consistent)}${checkRow('Drive üzerindeki depo kontrolü',j.repository_checked)}${checkRow('Örnek dosya geri okuma',j.sample_restore_verified)}${checkRow('Tam geri yükleme denemesi',j.full_restore_tested,'Kayıt yok','Yapılmadı')}<p class="insight-note">Örnek dosya doğrulaması, sistemin tamamının geri yüklenebildiğini kanıtlamaz. Son çalışma: ${esc(({complete:'Tamamlandı',preparing:'Hazırlanıyor',uploading:'Drive’a aktarılıyor',checking:'Kontrol ediliyor',waiting:'Bekliyor',failed:'Başarısız'})[result.jellyfin_run?.state]||'Kayıt yok')}.</p></article><article class="trust-group"><div class="history-heading"><h3>Minecraft</h3>${badge(mcAge==null?'Kayıt yok':mcAge>30?'Yedek eski':'Son yedek güncel',mcAge!=null&&mcAge<=30?'ok':'warning')}</div><p>Son başarı: ${date(mc.completed_utc)}<br>Sonraki çalışma: ${next('minecraft-backup.timer')}<br>${bytes(mc.bytes)}</p>${checkRow('Dünya kaydının diske yazılması',mc.world_save_flush)}${checkRow('Arşiv okunabilirliği',mc.archive_readable)}${checkRow('Drive sağlama toplamı',mc.drive_checksum_verified)}${checkRow('Tam geri yükleme denemesi',mc.full_restore_tested,'Kayıt yok','Yapılmadı')}<p class="insight-note">${mc.minecraft_restarted===false?'Yedek alınırken Minecraft yeniden başlatılmadı.':'Yeniden başlatma bilgisi yok.'}</p></article></div><div class="trust-foot"><div><h3>Drive aktarımı</h3><p>${transfer.available?`${count(transfer.queued)} sırada · ${count(transfer.uploading)} yükleniyor · ${count(transfer.errors)} hata`:'Aktarım ölçümü alınamadı.'}</p><p class="insight-note">Kuyruğun boş olması yedeğin doğrulandığı anlamına gelmez.</p></div><div><h3>Oracle disk yedeği</h3><p>${date(boot.created_utc)} · ${boot.volume_gb?count(boot.volume_gb)+' GB':'Boyut bilinmiyor'} · ${boot.verified?'Oracle’da Available olarak görüldü':'Doğrulama kaydı yok'}</p><p class="insight-note">${boot.volume_gb===47?'Bu yedek disk büyütülmeden önce alındı; güncel diskin tamamına ait yeni bir yedek değildir.':'Disk yedeğinin alınma zamanını ve kapsamını ayrıca kontrol et.'}</p></div></div>`;
    set('backup-scope',result.scope_note);
  }
  const loadPlayback=()=>read('playback','/dashboard/playback',playbackView,'playback-error');
  const loadHistory=()=>read('history',`/dashboard/history?page=${auditPage}&reads=${$('audit-show-reads').checked?1:0}`,historyView,section==='assistant'?'audit-error':'history-error');
  const loadBackups=()=>read('backups','/dashboard/backups',backupView,'backups-error');
  function active(){if(section==='playback')loadPlayback();else if(section==='incidents'||section==='assistant')loadHistory();else if(section==='protection')loadBackups();}
  const baseNavigate=navigate;
  navigate=function(next){const wasMoreOpen=!more.hidden;baseNavigate(next);active();moreButton.classList.toggle('selected',['library','services','logs','incidents','assistant','conversation'].includes(section));if(next&&next!=='more')closeMore(false);if(wasMoreOpen)$('main').focus({preventScroll:true});};
  $('playback-refresh').addEventListener('click',loadPlayback);$('incidents-refresh').addEventListener('click',loadHistory);$('assistant-refresh').addEventListener('click',loadHistory);$('backups-refresh').addEventListener('click',loadBackups);
  $('incident-state').addEventListener('change',incidentView);$('incident-search').addEventListener('input',incidentView);$('audit-show-reads').addEventListener('change',()=>{auditPage=1;loadHistory();});
  $('audit-prev').addEventListener('click',()=>{if(auditPage>1){auditPage--;loadHistory();}});$('audit-next').addEventListener('click',()=>{auditPage++;loadHistory();});
  $('audit-list').addEventListener('click',async event=>{
    const button=event.target.closest('[data-undo-action]');if(!button||button.disabled)return;button.disabled=true;
    try{const response=await fetch('/dashboard/api/history-undo',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id:Number(button.dataset.undoAction)}),signal:AbortSignal.timeout(25000)});if(response.status===401){location.assign('/dashboard/login');return;}const result=await response.json();if(!response.ok)throw Error(result.error||'Geri alınamadı.');toast(result.message);button.textContent='Geri alındı';button.blur();loadHistory();}
    catch(error){$('audit-error').hidden=false;set('audit-error',error.message);button.disabled=false;}
  });
  const more=$('mobile-more'),moreButton=$('mobile-more-open');
  function closeMore(focus=true){more.hidden=true;moreButton.setAttribute('aria-expanded','false');if(focus)moreButton.focus();}
  moreButton.addEventListener('click',()=>{const show=more.hidden;more.hidden=!show;moreButton.setAttribute('aria-expanded',String(show));if(show)more.querySelector('[data-section]').focus();});
  $('mobile-more-close').addEventListener('click',()=>closeMore());more.addEventListener('keydown',event=>{if(event.key==='Escape'){event.preventDefault();closeMore();}});
  document.addEventListener('click',event=>{if(!more.hidden&&!more.contains(event.target)&&!moreButton.contains(event.target))closeMore(false);});
  const mobileQuery=matchMedia('(max-width:650px)');mobileQuery.addEventListener('change',()=>{if(!mobileQuery.matches)closeMore(false);});
  window.addEventListener('beforeinstallprompt',event=>{event.preventDefault();installPrompt=event;$('pwa-install').hidden=false;});
  $('pwa-install').addEventListener('click',async()=>{if(!installPrompt)return;await installPrompt.prompt();await installPrompt.userChoice;installPrompt=null;$('pwa-install').hidden=true;});
  if('serviceWorker' in navigator)navigator.serviceWorker.register('/dashboard/sw.js',{scope:'/dashboard/'}).catch(()=>{});
  setInterval(active,10000);document.addEventListener('visibilitychange',()=>{if(!document.hidden)active();});
})();
