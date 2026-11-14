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
let savedProfile=null;
const accountForms=[['profileForm','profileNotice','name'],['emailForm','emailNotice','email'],['passwordForm','passwordNotice','password']];
function formChanged(action){
  if(!savedProfile)return false;
  return action==='name'?$('profileName').value.trim()!==savedProfile.display_name:
    action==='email'?$('profileEmail').value.trim()!==savedProfile.email||!!($('emailPassword').value||$('emailCode').value):
    !!($('settingsCurrentPassword').value||$('settingsNewPassword').value||$('settingsConfirmPassword').value);
}
function syncFormState(form,notice,action,announceChange=false){
  const changed=formChanged(action),busy=form.getAttribute('aria-busy')==='true';
  form.querySelector('button[type="submit"]').disabled=!changed||busy||!savedProfile;
  if(action==='email')$('emailSendCode').disabled=busy||!savedProfile||$('profileEmail').value.trim()===savedProfile.email;
  form.dataset.dirty=String(changed);
  if(announceChange){notice.textContent=changed?'Kaydedilmemiş değişiklikler var.':'';notice.dataset.state=changed?'pending':'';}
}
function showSettingsPane(focus=false){
  const target=location.hash.slice(1),id=['tercihler','hesap','guvenlik','baglantilar','hakkinda'].includes(target)?target:'tercihler';
  document.querySelectorAll('.settings-pane').forEach(pane=>pane.hidden=pane.id!==id);
  document.querySelectorAll('[data-settings-link]').forEach(link=>{if(link.dataset.settingsLink===id)link.setAttribute('aria-current','page');else link.removeAttribute('aria-current');});
  if(focus)$(id+'Title').focus({preventScroll:true});
}
window.addEventListener('hashchange',()=>showSettingsPane(true));
showSettingsPane();
function clearProfile(){
  profileVersion++;
  savedProfile=null;
  clearShortcut();
  for(const id of ['profileForm','emailForm','passwordForm'])$(id).reset();
  for(const id of ['settingsNotice','profileNotice','emailNotice','passwordNotice','profileJoined'])$(id).textContent='';
  $('profileHeading').textContent='Profilin';$('profileInitial').textContent='A';
  document.querySelectorAll('.settings-form button').forEach(button=>button.disabled=true);
}
function renderProfile(profile,action){
  savedProfile=profile;
  if(!action||action==='name')$('profileName').value=profile.display_name;
  if(!action||action==='email')$('profileEmail').value=profile.email;
  $('profileHeading').textContent=profile.display_name||'Profilin';
  $('profileInitial').textContent=(profile.display_name||profile.email).slice(0,1).toLocaleUpperCase('tr-TR');
  $('profileJoined').textContent=new Intl.DateTimeFormat('tr-TR',{dateStyle:'long'}).format(new Date(profile.created*1000))+' tarihinde katıldın.';
  for(const [form,notice,type] of accountForms)syncFormState($(form),$(notice),type);
}
async function loadProfile(){
  clearProfile();const version=profileVersion,auth=authVersion;
  $('settingsContent').setAttribute('aria-busy','true');$('settingsNotice').textContent='Profil yükleniyor…';
  try{
    const data=await api('profile');if(version!==profileVersion||auth!==authVersion)return;
    renderProfile(data.profile);$('settingsNotice').textContent='';
    loadShortcut(version,auth);
    for(const [form,notice,action] of accountForms)syncFormState($(form),$(notice),action);
    document.querySelectorAll('.password-toggle').forEach(button=>button.disabled=false);
  }catch(error){if(version===profileVersion&&auth===authVersion)$('settingsNotice').textContent=error.message;}
  finally{if(version===profileVersion)$('settingsContent').setAttribute('aria-busy','false');}
}

for(const [formId,noticeId,action] of accountForms){
  $(formId).addEventListener('input',()=>{syncFormState($(formId),$(noticeId),action,true);if(action==='password')$('settingsConfirmPassword').removeAttribute('aria-invalid');});
  $(formId).querySelectorAll('input').forEach(input=>input.setAttribute('aria-describedby',noticeId));
  $(formId).addEventListener('submit',async event=>{
    event.preventDefault();const form=event.currentTarget,notice=$(noticeId),button=form.querySelector('button[type="submit"]');
    if(!savedProfile||!formChanged(action)||form.getAttribute('aria-busy')==='true')return;
    notice.textContent='';
    if(action==='password'&&$('settingsNewPassword').value!==$('settingsConfirmPassword').value){
      notice.textContent='Yeni şifreler eşleşmiyor.';notice.dataset.state='error';$('settingsConfirmPassword').setAttribute('aria-invalid','true');$('settingsConfirmPassword').focus();return;
    }
    const payload=action==='name'?{action,display_name:$('profileName').value}:action==='email'?{action,email:$('profileEmail').value,current_password:$('emailPassword').value,code:$('emailCode').value}:{action,current_password:$('settingsCurrentPassword').value,new_password:$('settingsNewPassword').value};
    const auth=authVersion,version=profileVersion;button.disabled=true;form.setAttribute('aria-busy','true');notice.textContent='Kaydediliyor…';notice.dataset.state='';
    form.querySelectorAll('input').forEach(input=>input.disabled=true);
    try{
      const data=await api('profile',payload);if(auth!==authVersion||version!==profileVersion)return;
      if(action!=='name')form.reset();renderProfile(data.profile,action);
      if(action!=='name'){if(action==='password')$('settingsConfirmPassword').removeAttribute('aria-invalid');form.querySelectorAll('.password-toggle').forEach(toggle=>{const input=$(toggle.getAttribute('aria-controls'));input.type='password';toggle.textContent='Göster';toggle.setAttribute('aria-pressed','false');});}
      notice.textContent=action==='name'?'Profilin kaydedildi.':action==='email'?'E-postan güncellendi. Diğer oturumların kapatıldı.':'Şifren değiştirildi. Diğer oturumların kapatıldı.';
      notice.dataset.state='saved';
      if(action!=='name'){loadSessions();clearShortcut();loadShortcut(version,auth);}
    }catch(error){if(auth===authVersion&&version===profileVersion){notice.textContent=error.message;notice.dataset.state='error';}}
    finally{form.querySelectorAll('input').forEach(input=>input.disabled=false);form.removeAttribute('aria-busy');syncFormState(form,notice,action);}
  });
}
$('profileEmail').addEventListener('input',()=>{$('emailCode').value='';});
$('emailSendCode').addEventListener('click',async()=>{
  const button=$('emailSendCode'),notice=$('emailNotice'),form=$('emailForm');
  if(!savedProfile||form.getAttribute('aria-busy')==='true')return;
  const email=$('profileEmail').value.trim(),auth=authVersion,version=profileVersion;
  if(!$('profileEmail').reportValidity()||email===savedProfile.email)return;
  form.setAttribute('aria-busy','true');syncFormState(form,notice,'email');
  notice.textContent='Doğrulama kodu gönderiliyor…';notice.dataset.state='';
  try{
    await api('auth/send-code',{email,purpose:'change-email'});
    if(auth!==authVersion||version!==profileVersion||$('profileEmail').value.trim()!==email)return;
    notice.textContent='Kod yeni e-posta adresine gönderildi. Kodu ve mevcut şifreni girip değişikliği onayla.';
    $('emailCode').focus();
  }catch(error){if(auth===authVersion&&version===profileVersion){notice.textContent=error.message;notice.dataset.state='error';}}
  finally{form.removeAttribute('aria-busy');syncFormState(form,notice,'email');}
});
for(const input of document.querySelectorAll('#emailForm input[type="password"],#passwordForm input[type="password"]')){
  const wrapper=document.createElement('div');wrapper.className='password-field';input.before(wrapper);wrapper.append(input);
  const toggle=document.createElement('button');toggle.type='button';toggle.className='quiet password-toggle';toggle.textContent='Göster';toggle.disabled=true;
  toggle.setAttribute('aria-controls',input.id);toggle.setAttribute('aria-pressed','false');toggle.setAttribute('aria-label',document.querySelector('label[for="'+input.id+'"]').textContent+' görünürlüğü');
  toggle.addEventListener('click',()=>{const visible=input.type==='password';input.type=visible?'text':'password';toggle.textContent=visible?'Gizle':'Göster';toggle.setAttribute('aria-pressed',String(visible));});wrapper.append(toggle);
}

function setShortcutTokenVisible(visible){
  const input=$('shortcutToken'),reveal=$('shortcutReveal');
  if(!input)return;
  input.type=visible?'text':'password';
  if(reveal){
    reveal.textContent=visible?'Gizle':'Göster';
    reveal.setAttribute('aria-pressed',String(Boolean(visible)));
  }
}
function syncShortcutSecret(token=''){
  const value=token||'';
  setShortcutTokenVisible(false);
  $('shortcutToken').value=value;
  $('shortcutCopy').disabled=!value;
  if($('shortcutReveal'))$('shortcutReveal').disabled=!value;
  $('shortcutSecret').hidden=!value;
}
async function copyInputText(input){
  const value=input.value;if(!value)return false;
  if(navigator.clipboard?.writeText){
    try{await navigator.clipboard.writeText(value);return true;}catch{}
  }
  const wasHidden=input.type==='password';
  if(wasHidden)setShortcutTokenVisible(true);
  input.focus();input.select();
  if(typeof input.setSelectionRange==='function')input.setSelectionRange(0,value.length);
  let copied=false;
  try{copied=Boolean(document.execCommand&&document.execCommand('copy'));}catch{}
  if(copied&&wasHidden)setShortcutTokenVisible(false);
  return copied;
}
function clearShortcut(){
  $('shortcutConfirm').hidden=true;
  syncShortcutSecret('');
  $('shortcutStatus').textContent='';$('shortcutNotice').textContent='';
  $('shortcutCreate').disabled=true;$('shortcutRevoke').hidden=true;
}
function renderShortcut(data){
  $('shortcutCreate').dataset.enabled=String(data.enabled);
  $('shortcutStatus').textContent=data.enabled?'Kestirme bağlantın açık.':'Henüz bir kestirme bağlantın yok.';
  $('shortcutCreate').textContent=data.enabled?'Yeni anahtar oluştur':'Bağlantıyı etkinleştir';
  $('shortcutCreate').disabled=false;$('shortcutRevoke').hidden=!data.enabled;
}
async function loadShortcut(version=profileVersion,auth=authVersion){
  try{const data=await api('shortcut-key');if(version===profileVersion&&auth===authVersion)renderShortcut(data);}
  catch(error){if(version===profileVersion&&auth===authVersion)$('shortcutNotice').textContent=error.message;}
}
let shortcutAction=null;
for(const [id,action] of [['shortcutCreate','create'],['shortcutRevoke','revoke']]){
  $(id).addEventListener('click',()=>{
    if(action==='create'&&$('shortcutCreate').dataset.enabled!=='true'){performShortcutAction(action);return;}
    shortcutAction=action;$('shortcutConfirm').hidden=false;
    $('shortcutConfirmText').textContent=action==='create'?'Yeni anahtar mevcut kestirmenin erişimini kapatacak. Devam edersen yeni anahtarı kestirmene girmen gerekir.':'Kestirmen bu anahtarla artık indirme yapamayacak. Erişimi kapatmak istiyor musun?';
    $('shortcutConfirmAction').textContent=action==='create'?'Yeni anahtar oluştur':'Erişimi kapat';$('shortcutConfirmAction').focus();
  });
}
$('shortcutConfirmCancel').addEventListener('click',()=>{$('shortcutConfirm').hidden=true;$(shortcutAction==='create'?'shortcutCreate':'shortcutRevoke').focus();shortcutAction=null;});
$('shortcutConfirmAction').addEventListener('click',()=>{const action=shortcutAction;shortcutAction=null;$('shortcutConfirm').hidden=true;if(action)performShortcutAction(action);});
async function performShortcutAction(action){
    const version=profileVersion,auth=authVersion;
    $('shortcutCreate').disabled=true;$('shortcutRevoke').disabled=true;
    syncShortcutSecret('');$('shortcutNotice').textContent='İşleniyor…';
    try{
      const data=await api('shortcut-key',{action});if(version!==profileVersion||auth!==authVersion)return;
      renderShortcut(data);
      if(data.token)syncShortcutSecret(data.token);
      $('shortcutNotice').textContent=action==='create'?'Anahtar yalnızca bu kez gösterilir. Önceki anahtar varsa iptal edildi.':'Kestirmenin erişimi kapatıldı.';
    }catch(error){if(version===profileVersion&&auth===authVersion)$('shortcutNotice').textContent=error.message;}
    finally{if(version===profileVersion&&auth===authVersion){$('shortcutCreate').disabled=false;$('shortcutRevoke').disabled=false;}}
}
$('shortcutReveal')?.addEventListener('click',()=>{
  const input=$('shortcutToken');
  if(!input||!input.value)return;
  setShortcutTokenVisible(input.type==='password');
  input.focus();
});
$('shortcutCopy').addEventListener('click',async()=>{
  const input=$('shortcutToken');
  if(!input.value)return;
  if(await copyInputText(input)){
    $('shortcutNotice').textContent='Anahtar kopyalandı. Yalnızca kendi kestirmene ekle.';
    return;
  }
  $('shortcutNotice').textContent='Kopyalanamadı. Anahtarı alandan seçip kopyala.';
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
      const title=document.createElement('h3');title.textContent=item.current?'Bu cihaz':'Diğer oturum';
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

let deleteBusy=false;
function syncDeleteState(){
  const ready=$('deletePassword').value.length>0&&$('deleteConfirm').value.trim().toUpperCase()==='SIL';
  $('deleteAccountButton').disabled=!ready||deleteBusy;
}
$('deletePassword').addEventListener('input',syncDeleteState);
$('deleteConfirm').addEventListener('input',syncDeleteState);

$('exportData').addEventListener('click',async()=>{
  const button=$('exportData'),notice=$('exportNotice');
  button.disabled=true;notice.textContent='Verilerin hazırlanıyor…';notice.dataset.state='';
  try{
    const response=await fetch('api/account/export',{headers:{'Accept':'application/json'}});
    if(response.status===401){location.href='./';return;}
    if(!response.ok){let result={};try{result=await response.json();}catch{}throw new Error(result.error||'Veriler indirilemedi. Tekrar dene.');}
    const blob=await response.blob();
    const disposition=response.headers.get('Content-Disposition')||'';
    const match=/filename="([^"]+)"/.exec(disposition);
    const link=document.createElement('a');
    link.href=URL.createObjectURL(blob);link.download=match?match[1]:'akis-verilerim.json';
    document.body.append(link);link.click();link.remove();URL.revokeObjectURL(link.href);
    notice.textContent='Verilerin indirildi.';notice.dataset.state='saved';
  }catch(error){notice.textContent=error.message;notice.dataset.state='error';}
  finally{button.disabled=false;}
});

$('deleteAccountForm').addEventListener('submit',async event=>{
  event.preventDefault();
  if(deleteBusy||$('deleteAccountButton').disabled)return;
  const form=event.currentTarget,notice=$('deleteNotice'),button=$('deleteAccountButton');
  deleteBusy=true;form.setAttribute('aria-busy','true');
  form.querySelectorAll('input').forEach(input=>input.disabled=true);
  button.disabled=true;$('exportData').disabled=true;
  notice.textContent='Hesabın siliniyor…';notice.dataset.state='';
  try{
    await api('account/delete',{password:$('deletePassword').value,confirm:'SIL'});
    message('Hesabın silindi. Yönlendiriliyorsun…');
    notice.textContent='Hesabın silindi.';notice.dataset.state='saved';
    setTimeout(()=>location.href='./',900);
  }catch(error){
    notice.textContent=error.message;notice.dataset.state='error';
    form.querySelectorAll('input').forEach(input=>input.disabled=false);
    $('deletePassword').value='';$('deleteConfirm').value='';
    deleteBusy=false;form.removeAttribute('aria-busy');$('exportData').disabled=false;syncDeleteState();
  }
});
