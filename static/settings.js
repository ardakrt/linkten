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

async function api(path, body) {
  const response = await fetch('api/' + path, {method:body === undefined ? 'GET' : 'POST',headers:body === undefined ? {} : {'Content-Type':'application/json'},body:body === undefined ? undefined : JSON.stringify(body)});
  const result = await response.json();
  if (!response.ok) {
    if(response.status === 401) { location.href = './'; return new Promise(()=>{}); }
    const error=new Error(result.error || 'İşlem tamamlanamadı. Tekrar dene.');error.status=response.status;throw error;
  }
  return result;
}
function message(text='') { $('message').textContent=text; $('message').hidden=!text; }

$('logout').addEventListener('click', async()=>{
  try{await api('logout',{});location.href='./';}catch(e){message(e.message);}
});

// Profile data stays in memory and is never stored in the offline shell.
let profileVersion=0, authVersion=0;
function clearProfile(){
  profileVersion++;
  clearShortcut();
  for(const id of ['profileForm','emailForm','passwordForm'])$(id).reset();
  for(const id of ['settingsNotice','profileNotice','emailNotice','passwordNotice','profileJoined'])$(id).textContent='';
  $('profileHeading').textContent='Profilin';$('profileInitial').textContent='A';
  document.querySelectorAll('.settings-form button').forEach(button=>button.disabled=true);
}
function renderProfile(profile){
  $('profileName').value=profile.display_name;$('profileEmail').value=profile.email;
  $('profileHeading').textContent=profile.display_name||'Profilin';
  $('profileInitial').textContent=(profile.display_name||profile.email).slice(0,1).toLocaleUpperCase('tr-TR');
  $('profileJoined').textContent=new Intl.DateTimeFormat('tr-TR',{dateStyle:'long'}).format(new Date(profile.created*1000))+' tarihinde katıldın.';
}
async function loadProfile(){
  clearProfile();const version=profileVersion,auth=authVersion;
  $('settingsContent').setAttribute('aria-busy','true');$('settingsNotice').textContent='Profil yükleniyor…';
  try{
    const data=await api('profile');if(version!==profileVersion||auth!==authVersion)return;
    renderProfile(data.profile);$('settingsNotice').textContent='';
    loadShortcut(version,auth);
    document.querySelectorAll('.settings-form button').forEach(button=>button.disabled=false);
  }catch(error){if(version===profileVersion&&auth===authVersion)$('settingsNotice').textContent=error.message;}
  finally{if(version===profileVersion)$('settingsContent').setAttribute('aria-busy','false');}
}

for(const [formId,noticeId,action] of [['profileForm','profileNotice','name'],['emailForm','emailNotice','email'],['passwordForm','passwordNotice','password']]){
  $(formId).addEventListener('submit',async event=>{
    event.preventDefault();const form=event.currentTarget,notice=$(noticeId),button=form.querySelector('button');
    notice.textContent='';
    if(action==='password'&&$('settingsNewPassword').value!==$('settingsConfirmPassword').value){
      notice.textContent='Yeni şifreler eşleşmiyor.';$('settingsConfirmPassword').focus();return;
    }
    const payload=action==='name'?{action,display_name:$('profileName').value}:action==='email'?{action,email:$('profileEmail').value,current_password:$('emailPassword').value}:{action,current_password:$('settingsCurrentPassword').value,new_password:$('settingsNewPassword').value};
    const auth=authVersion,version=profileVersion;button.disabled=true;form.setAttribute('aria-busy','true');notice.textContent='Kaydediliyor…';
    try{
      const data=await api('profile',payload);if(auth!==authVersion||version!==profileVersion)return;
      if(action!=='name')form.reset();renderProfile(data.profile);
      notice.textContent=action==='name'?'Profilin kaydedildi.':action==='email'?'E-postan güncellendi. Diğer oturumların kapatıldı.':'Şifren değiştirildi. Diğer oturumların kapatıldı.';
      if(action!=='name'){loadSessions();clearShortcut();loadShortcut(version,auth);}
    }catch(error){if(auth===authVersion&&version===profileVersion)notice.textContent=error.message;}
    finally{button.disabled=false;form.removeAttribute('aria-busy');}
  });
}

function clearShortcut(){
  $('shortcutToken').value='';$('shortcutSecret').hidden=true;
  $('shortcutStatus').textContent='';$('shortcutNotice').textContent='';
  $('shortcutCreate').disabled=true;$('shortcutRevoke').hidden=true;
}
function renderShortcut(data){
  $('shortcutStatus').textContent=data.enabled?'Kestirme bağlantın açık.':'Henüz bir kestirme bağlantın yok.';
  $('shortcutCreate').textContent=data.enabled?'Yeni anahtar oluştur':'Bağlantıyı etkinleştir';
  $('shortcutCreate').disabled=false;$('shortcutRevoke').hidden=!data.enabled;
}
async function loadShortcut(version=profileVersion,auth=authVersion){
  try{const data=await api('shortcut-key');if(version===profileVersion&&auth===authVersion)renderShortcut(data);}
  catch(error){if(version===profileVersion&&auth===authVersion)$('shortcutNotice').textContent=error.message;}
}
for(const [id,action] of [['shortcutCreate','create'],['shortcutRevoke','revoke']]){
  $(id).addEventListener('click',async()=>{
    const version=profileVersion,auth=authVersion;
    $('shortcutCreate').disabled=true;$('shortcutRevoke').disabled=true;
    $('shortcutToken').value='';$('shortcutSecret').hidden=true;$('shortcutNotice').textContent='İşleniyor…';
    try{
      const data=await api('shortcut-key',{action});if(version!==profileVersion||auth!==authVersion)return;
      renderShortcut(data);
      if(data.token){$('shortcutToken').value=data.token;$('shortcutSecret').hidden=false;}
      $('shortcutNotice').textContent=action==='create'?'Anahtar yalnızca bu kez gösterilir. Önceki anahtar varsa iptal edildi.':'Kestirmenin erişimi kapatıldı.';
    }catch(error){if(version===profileVersion&&auth===authVersion)$('shortcutNotice').textContent=error.message;}
    finally{if(version===profileVersion&&auth===authVersion){$('shortcutCreate').disabled=false;$('shortcutRevoke').disabled=false;}}
  });
}
$('shortcutCopy').addEventListener('click',async()=>{
  if(!$('shortcutToken').value)return;
  try{await navigator.clipboard.writeText('Bearer '+$('shortcutToken').value);$('shortcutNotice').textContent='Authorization değeri kopyalandı. Yalnızca kendi kestirmene ekle.';}
  catch{ $('shortcutNotice').textContent='Kopyalanamadı. Anahtarı alandan seçip kopyala; başına Bearer ve bir boşluk ekle.';$('shortcutToken').focus();$('shortcutToken').select();}
});

let sessionsVersion=0;
async function loadSessions(){
  const version=++sessionsVersion,auth=authVersion;
  $('sessionsNotice').textContent='Oturumlar yükleniyor…';$('sessionsList').replaceChildren();
  try{
    const data=await api('sessions');
    if(version!==sessionsVersion||auth!==authVersion)return;
    for(const item of data.items){
      const row=document.createElement('article');row.className='history-row';
      const copy=document.createElement('div');copy.className='history-copy';
      const title=document.createElement('h2');title.textContent=item.current?'Bu cihaz':'Diğer oturum';
      const device=document.createElement('p');device.className='hint';device.textContent=item.device;
      const date=document.createElement('p');date.className='hint';date.textContent='Giriş: '+new Intl.DateTimeFormat('tr-TR',{dateStyle:'medium',timeStyle:'short'}).format(new Date(item.created*1000));
      const button=document.createElement('button');button.type='button';button.className='quiet';button.textContent=item.current?'Bu oturumu kapat':'Oturumu kapat';
      button.addEventListener('click',async()=>{
        button.disabled=true;
        try{const result=await api('sessions/revoke',{id:item.id});if(result.logged_out)location.href='./';else await loadSessions();}
        catch(e){$('sessionsNotice').textContent=e.message;button.disabled=false;}
      });
      copy.append(title,device,date);row.append(copy,button);$('sessionsList').append(row);
    }
    $('sessionsNotice').textContent=data.items.length+' açık oturum';
  }catch(e){if(auth===authVersion)$('sessionsNotice').textContent=e.message;}
}
function resetSessionConfirmation(){
  $('logoutAllQuestion').hidden=true;$('logoutAllCancel').hidden=true;
  $('logoutAll').textContent='Tüm cihazlardan çıkış yap';
}
$('logoutAllCancel').addEventListener('click',()=>{resetSessionConfirmation();$('logoutAll').focus();});
$('logoutAll').addEventListener('click',async()=>{
  if($('logoutAllQuestion').hidden){
    $('logoutAllQuestion').hidden=false;$('logoutAllCancel').hidden=false;
    $('logoutAll').textContent='Evet, tüm cihazlardan çıkış yap';return;
  }
  $('logoutAll').disabled=true;
  try{await api('sessions/revoke',{id:'all'});location.href='./';}catch(e){$('sessionsNotice').textContent=e.message;}
  finally{$('logoutAll').disabled=false;}
});

let installPrompt=null;
function syncInstallUI(){
  const installed=window.matchMedia('(display-mode: standalone)').matches||navigator.standalone===true;
  $('installApp').hidden=installed;
  if(installed)$('installHelp').hidden=true;
}
window.addEventListener('beforeinstallprompt',event=>{event.preventDefault();installPrompt=event;syncInstallUI();});
window.addEventListener('appinstalled',()=>{installPrompt=null;syncInstallUI();});
$('installApp').addEventListener('click',async()=>{
  if(installPrompt){
    const prompt=installPrompt;installPrompt=null;
    await prompt.prompt().catch(()=>{});
    syncInstallUI();return;
  }
  $('installHelp').hidden=!$('installHelp').hidden;
});
function syncOffline(){$('offlineNotice').hidden=navigator.onLine;}
window.addEventListener('online',syncOffline);
window.addEventListener('offline',syncOffline);
syncInstallUI();syncOffline();
if('serviceWorker' in navigator&&window.isSecureContext)navigator.serviceWorker.register('sw.js',{scope:'./'}).catch(()=>{});

loadProfile();
loadSessions();
