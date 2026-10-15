// Profile data stays in memory and is never stored in the offline shell.
let profileVersion=0;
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
$('sessionsButton').addEventListener('click',()=>{if(!$('sessionsPanel').hidden)loadProfile();else clearProfile();});
$('sessionsBack').addEventListener('click',clearProfile);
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
