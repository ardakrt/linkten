const $ = id => document.getElementById(id);
AkisCommon.bindAccountMenu();

async function api(path, body) {
  const response = await fetch('api/' + path, {
    method: body === undefined ? 'GET' : 'POST',
    headers: body === undefined ? {} : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const result = await AkisCommon.parseJsonSafe(response);
  if (!response.ok) {
    if (response.status === 401) {
      location.href = './?auth=1';
      return new Promise(() => {});
    }
    const error = new Error(result.error || 'İşlem tamamlanamadı. Tekrar dene.');
    error.status = response.status;
    throw error;
  }
  return result;
}
function message(text = '') {
  $('message').textContent = text;
  $('message').hidden = !text;
}

$('logout').addEventListener('click', async () => {
  try {
    await api('logout', {});
    location.href = './';
  } catch (e) {
    message(e.message);
  }
});

// Clean disclosure toggles for rarely-used heavy forms (email change, password change, account deletion).
const disclosures = [
  ['emailDisclosureToggle', 'emailDisclosureBody', 'Değiştir', 'Kapat', 'profileEmail'],
  ['passwordDisclosureToggle', 'passwordDisclosureBody', 'Değiştir', 'Kapat', 'settingsCurrentPassword'],
  ['deleteDisclosureToggle', 'deleteDisclosureBody', 'Hesabı sil…', 'Vazgeç', 'deletePassword'],
];
function setDisclosureOpen(toggleId, open, focusTarget = false) {
  const item = disclosures.find(([id]) => id === toggleId);
  if (!item) return;
  const [, bodyId, closedLabel, openLabel, focusId] = item;
  const toggle = $(toggleId), body = $(bodyId);
  if (!toggle || !body) return;
  body.hidden = !open;
  toggle.setAttribute('aria-expanded', String(open));
  toggle.textContent = open ? openLabel : closedLabel;
  if (open && focusTarget && $(focusId)) $(focusId).focus();
}
for (const [toggleId, bodyId] of disclosures) {
  $(toggleId)?.addEventListener('click', () => {
    const isOpen = $(bodyId) && !$(bodyId).hidden;
    setDisclosureOpen(toggleId, !isOpen, true);
  });
}

// Profile data stays in memory and is never stored in the offline shell.
let profileVersion = 0, authVersion = 0;
let savedProfile = null;
let emailCodeCountdown = null;
const accountForms = [
  ['profileForm', 'profileNotice', 'name'],
  ['emailForm', 'emailNotice', 'email'],
  ['passwordForm', 'passwordNotice', 'password'],
];

function resetEmailCountdown() {
  if (emailCodeCountdown) {
    clearInterval(emailCodeCountdown);
    emailCodeCountdown = null;
  }
  if ($('emailSendCode')) $('emailSendCode').textContent = 'Kod Gönder';
}

function formChanged(action) {
  if (!savedProfile) return false;
  if (action === 'name') {
    const cleanUsername = $('profileUsername')
      ? $('profileUsername').value.trim().replace(/^@/, '').toLowerCase()
      : (savedProfile.username || '');
    const bioVal = $('profileBio') ? $('profileBio').value.trim() : (savedProfile.bio || '');
    return $('profileName').value.trim() !== (savedProfile.display_name || '')
      || cleanUsername !== (savedProfile.username || '')
      || bioVal !== (savedProfile.bio || '');
  }
  return action === 'email'
    ? $('profileEmail').value.trim() !== savedProfile.email || !!($('emailPassword').value || $('emailCode').value)
    : !!($('settingsCurrentPassword').value || $('settingsNewPassword').value || $('settingsConfirmPassword').value);
}

function syncFormState(form, notice, action, announceChange = false) {
  const changed = formChanged(action), busy = form.getAttribute('aria-busy') === 'true';
  form.querySelector('button[type="submit"]').disabled = !changed || busy || !savedProfile;
  if (action === 'email') {
    $('emailSendCode').disabled = busy || !savedProfile || Boolean(emailCodeCountdown) || $('profileEmail').value.trim() === savedProfile.email;
  }
  form.dataset.dirty = String(changed);
  if (announceChange) {
    notice.textContent = changed ? 'Kaydedilmemiş değişiklikler var.' : '';
    notice.dataset.state = changed ? 'pending' : '';
  }
}

function showSettingsPane(focus = false) {
  const target = location.hash.slice(1);
  const id = ['tercihler', 'hesap', 'abonelik', 'guvenlik', 'baglantilar', 'hakkinda'].includes(target) ? target : 'tercihler';
  document.querySelectorAll('.settings-pane').forEach(pane => { pane.hidden = pane.id !== id; });
  document.querySelectorAll('[data-settings-link]').forEach(link => {
    if (link.dataset.settingsLink === id) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
  });
  if (id === 'abonelik' && typeof loadSubscription === 'function' && savedProfile) {
    loadSubscription(profileVersion, authVersion, { silent: true });
  }
  if (focus && $(id + 'Title')) $(id + 'Title').focus({ preventScroll: true });
}
window.addEventListener('hashchange', () => showSettingsPane(true));
showSettingsPane();

function clearProfile() {
  profileVersion++;
  savedProfile = null;
  resetEmailCountdown();
  clearShortcut();
  for (const id of ['profileForm', 'emailForm', 'passwordForm', 'deleteAccountForm']) $(id)?.reset();
  AkisCommon.resetPasswordToggles(document);
  AkisCommon.syncOtpInputs(document);
  for (const id of ['settingsNotice', 'profileNotice', 'visibilityNotice', 'avatarNotice', 'emailNotice', 'passwordNotice', 'profileJoined', 'profileEmailSummary', 'emailCurrentValue']) {
    if ($(id)) { $(id).textContent = ''; $(id).dataset.state = ''; }
  }
  $('profileHeading').textContent = 'Profilin';
  AkisCommon.renderAccountMeta(null);
  AkisCommon.renderAvatars(null, 'A');
  if ($('avatarTrigger')) $('avatarTrigger').disabled = true;
  if ($('avatarUploadBtn')) { $('avatarUploadBtn').disabled = true; $('avatarUploadBtn').textContent = 'Fotoğraf yükle'; }
  if ($('avatarRemoveBtn')) $('avatarRemoveBtn').hidden = true;
  if ($('publicUrlPreviewRow')) $('publicUrlPreviewRow').hidden = true;
  if ($('publicStatsToggle')) { $('publicStatsToggle').checked = true; $('publicStatsToggle').disabled = true; }
  document.querySelectorAll('#profileVisibilityGroup input').forEach(input => { input.disabled = true; });
  document.querySelectorAll('form.settings-form button').forEach(button => { button.disabled = true; });
}

function renderVisibilityControls(profile) {
  const isPublic = Boolean(profile?.profile_public);
  const pill = $('visibilityStatusPill');
  if (pill) {
    pill.dataset.public = String(isPublic);
    pill.textContent = isPublic ? 'Herkese açık' : 'Gizli';
  }
  document.querySelectorAll('#profileVisibilityGroup input[name="profile-visibility"]').forEach(input => {
    input.disabled = !profile;
    input.checked = (input.value === 'public') === isPublic;
  });
  if ($('publicStatsToggle')) {
    $('publicStatsToggle').disabled = !profile;
    $('publicStatsToggle').checked = profile ? profile.public_stats !== false : true;
  }
  const row = $('publicUrlPreviewRow');
  const link = $('publicProfilePreviewLink');
  if (row && link) {
    if (profile?.username) {
      const rel = '@' + profile.username;
      link.href = rel;
      link.textContent = new URL(rel, location.href).href.replace(/^https?:\/\//, '');
      row.hidden = false;
    } else {
      row.hidden = true;
      link.removeAttribute('href');
      link.textContent = '';
    }
  }
}

function renderProfile(profile, action) {
  savedProfile = profile;
  if (!action || action === 'name') {
    $('profileName').value = profile.display_name || '';
    if ($('profileUsername')) $('profileUsername').value = profile.username || '';
    if ($('profileBio')) $('profileBio').value = profile.bio || '';
  }
  if (!action || action === 'email') $('profileEmail').value = profile.email;
  $('profileHeading').textContent = profile.display_name || (profile.username ? '@' + profile.username : 'Profilin');
  for (const el of document.querySelectorAll('[data-vip-badge]')) el.hidden = !profile.is_vip;
  if ($('profileEmailSummary')) $('profileEmailSummary').textContent = profile.email;
  if ($('emailCurrentValue')) $('emailCurrentValue').textContent = profile.email;
  $('profileJoined').textContent = new Intl.DateTimeFormat('tr-TR', { dateStyle: 'long' }).format(new Date(profile.created * 1000)) + ' tarihinde katıldın.';
  const hasAvatar = Boolean(profile.avatar_url);
  if ($('avatarTrigger')) $('avatarTrigger').disabled = false;
  if ($('avatarUploadBtn')) {
    $('avatarUploadBtn').disabled = false;
    $('avatarUploadBtn').textContent = hasAvatar ? 'Fotoğrafı değiştir' : 'Fotoğraf yükle';
  }
  if ($('avatarRemoveBtn')) {
    $('avatarRemoveBtn').hidden = !hasAvatar;
    $('avatarRemoveBtn').disabled = false;
  }
  renderVisibilityControls(profile);
  if (!action) {
    AkisCommon.hydrateAccount(profile);
  } else {
    AkisCommon.renderAccountMeta(profile);
    AkisCommon.renderAvatars(profile.avatar_url || null, profile.display_name || profile.email || 'A');
  }
  for (const [form, notice, type] of accountForms) syncFormState($(form), $(notice), type);
}

const AVATAR_MAX_BYTES = 5 * 1024 * 1024;
let avatarBusy = false;

async function prepareAvatarUpload(file) {
  if (!file || typeof createImageBitmap !== 'function') return file;
  if (file.type === 'image/gif') return file;
  try {
    const bitmap = await createImageBitmap(file);
    try {
      const side = Math.min(bitmap.width, bitmap.height);
      const sx = Math.floor((bitmap.width - side) / 2);
      const sy = Math.floor((bitmap.height - side) / 2);
      const target = Math.min(512, Math.max(256, side));
      const canvas = document.createElement('canvas');
      canvas.width = target;
      canvas.height = target;
      const ctx = canvas.getContext('2d');
      if (!ctx) return file;
      ctx.drawImage(bitmap, sx, sy, side, side, 0, 0, target, target);
      const blob = await new Promise(resolve => canvas.toBlob(resolve, 'image/webp', 0.9))
        || await new Promise(resolve => canvas.toBlob(resolve, 'image/jpeg', 0.92));
      if (blob && blob.size > 0 && blob.size < file.size) {
        return new File([blob], blob.type === 'image/webp' ? 'avatar.webp' : 'avatar.jpg', { type: blob.type });
      }
    } finally {
      bitmap.close?.();
    }
  } catch {}
  return file;
}

function setAvatarControlsBusy(busy) {
  avatarBusy = busy;
  if ($('avatarTrigger')) $('avatarTrigger').disabled = busy || !savedProfile;
  if ($('avatarUploadBtn')) $('avatarUploadBtn').disabled = busy || !savedProfile;
  if ($('avatarRemoveBtn')) $('avatarRemoveBtn').disabled = busy;
}

async function uploadAvatarFile(file) {
  if (!file || !savedProfile || avatarBusy) return;
  const notice = $('avatarNotice');
  if (file.size > AVATAR_MAX_BYTES) {
    notice.textContent = 'Profil fotoğrafı en fazla 5 MB olabilir.';
    notice.dataset.state = 'error';
    return;
  }
  if (file.type && !/^image\/(jpeg|png|webp|gif)$/i.test(file.type)) {
    notice.textContent = 'Yalnızca JPG, PNG, WebP veya GIF görselleri yüklenebilir.';
    notice.dataset.state = 'error';
    return;
  }
  const version = profileVersion, auth = authVersion;
  setAvatarControlsBusy(true);
  notice.textContent = 'Fotoğraf yükleniyor…';
  notice.dataset.state = '';
  try {
    const uploadFile = await prepareAvatarUpload(file);
    const formData = new FormData();
    formData.append('avatar', uploadFile, uploadFile.name || 'avatar.webp');
    const response = await fetch('api/profile/avatar', { method: 'POST', body: formData });
    const result = await AkisCommon.parseJsonSafe(response);
    if (!response.ok) {
      if (response.status === 401) { location.href = './?auth=1'; return; }
      throw new Error(result.error || 'Profil fotoğrafı yüklenemedi.');
    }
    if (version !== profileVersion || auth !== authVersion) return;
    if (result.profile) renderProfile(result.profile, 'avatar');
    notice.textContent = 'Profil fotoğrafın güncellendi.';
    notice.dataset.state = 'saved';
  } catch (error) {
    if (version === profileVersion && auth === authVersion) {
      notice.textContent = error.message || 'Profil fotoğrafı yüklenemedi.';
      notice.dataset.state = 'error';
    }
  } finally {
    if (version === profileVersion && auth === authVersion) setAvatarControlsBusy(false);
    if ($('avatarInput')) $('avatarInput').value = '';
  }
}

async function removeAvatar() {
  if (!savedProfile || avatarBusy) return;
  const notice = $('avatarNotice');
  const version = profileVersion, auth = authVersion;
  setAvatarControlsBusy(true);
  notice.textContent = 'Fotoğraf kaldırılıyor…';
  notice.dataset.state = '';
  try {
    const response = await fetch('api/profile/avatar', { method: 'DELETE' });
    const result = await AkisCommon.parseJsonSafe(response);
    if (!response.ok) {
      if (response.status === 401) { location.href = './?auth=1'; return; }
      throw new Error(result.error || 'Profil fotoğrafı kaldırılamadı.');
    }
    if (version !== profileVersion || auth !== authVersion) return;
    if (result.profile) renderProfile(result.profile, 'avatar');
    notice.textContent = 'Profil fotoğrafın kaldırıldı.';
    notice.dataset.state = 'saved';
  } catch (error) {
    if (version === profileVersion && auth === authVersion) {
      notice.textContent = error.message || 'Profil fotoğrafı kaldırılamadı.';
      notice.dataset.state = 'error';
    }
  } finally {
    if (version === profileVersion && auth === authVersion) setAvatarControlsBusy(false);
  }
}

$('avatarTrigger')?.addEventListener('click', () => { if (!avatarBusy && savedProfile) $('avatarInput')?.click(); });
$('avatarUploadBtn')?.addEventListener('click', () => { if (!avatarBusy && savedProfile) $('avatarInput')?.click(); });
$('avatarInput')?.addEventListener('change', () => {
  const file = $('avatarInput')?.files?.[0];
  if (file) uploadAvatarFile(file);
});
$('avatarRemoveBtn')?.addEventListener('click', removeAvatar);

async function loadProfile() {
  clearProfile();
  const version = profileVersion, auth = authVersion;
  $('settingsContent').setAttribute('aria-busy', 'true');
  $('settingsNotice').textContent = 'Profil yükleniyor…';
  try {
    const data = await api('profile');
    if (version !== profileVersion || auth !== authVersion) return;
    renderProfile(data.profile);
    $('settingsNotice').textContent = '';
    loadShortcut(version, auth);
    loadSubscription(version, auth);
    for (const [form, notice, action] of accountForms) syncFormState($(form), $(notice), action);
    document.querySelectorAll('form.settings-form .password-toggle').forEach(button => { button.disabled = false; });
  } catch (error) {
    if (version === profileVersion && auth === authVersion) $('settingsNotice').textContent = error.message;
  } finally {
    if (version === profileVersion) $('settingsContent').setAttribute('aria-busy', 'false');
  }
}

for (const [formId, noticeId, action] of accountForms) {
  $(formId).addEventListener('input', () => {
    syncFormState($(formId), $(noticeId), action, true);
    if (action === 'password') $('settingsConfirmPassword').removeAttribute('aria-invalid');
  });
  $(formId).querySelectorAll('input, textarea').forEach(input => input.setAttribute('aria-describedby', noticeId));
  $(formId).addEventListener('submit', async event => {
    event.preventDefault();
    const form = event.currentTarget, notice = $(noticeId), button = form.querySelector('button[type="submit"]');
    if (!savedProfile || !formChanged(action) || form.getAttribute('aria-busy') === 'true') return;
    notice.textContent = '';
    if (action === 'password' && $('settingsNewPassword').value !== $('settingsConfirmPassword').value) {
      notice.textContent = 'Yeni şifreler eşleşmiyor.';
      notice.dataset.state = 'error';
      $('settingsConfirmPassword').setAttribute('aria-invalid', 'true');
      $('settingsConfirmPassword').focus();
      return;
    }
    const payload = action === 'name'
      ? {
          action,
          display_name: $('profileName').value,
          ...($('profileUsername') ? { username: $('profileUsername').value } : {}),
          ...($('profileBio') ? { bio: $('profileBio').value } : {}),
        }
      : action === 'email'
        ? { action, email: $('profileEmail').value, current_password: $('emailPassword').value, code: $('emailCode').value }
        : { action, current_password: $('settingsCurrentPassword').value, new_password: $('settingsNewPassword').value };
    const auth = authVersion, version = profileVersion;
    button.disabled = true;
    form.setAttribute('aria-busy', 'true');
    notice.textContent = 'Kaydediliyor…';
    notice.dataset.state = '';
    form.querySelectorAll('input, textarea').forEach(input => { input.disabled = true; });
    try {
      const data = await api('profile', payload);
      if (auth !== authVersion || version !== profileVersion) return;
      if (action !== 'name') form.reset();
      if (action === 'email') resetEmailCountdown();
      renderProfile(data.profile, action);
      if (action !== 'name') {
        if (action === 'password') $('settingsConfirmPassword').removeAttribute('aria-invalid');
        AkisCommon.resetPasswordToggles(form);
        AkisCommon.syncOtpInputs(form);
      }
      notice.textContent = action === 'name'
        ? 'Profilin kaydedildi.'
        : action === 'email'
          ? 'E-postan güncellendi. Diğer oturumların kapatıldı.'
          : 'Şifren değiştirildi. Diğer oturumların kapatıldı.';
      notice.dataset.state = 'saved';
      if (action !== 'name') {
        loadSessions();
        clearShortcut();
        loadShortcut(version, auth);
    loadSubscription(version, auth);
      }
    } catch (error) {
      if (auth === authVersion && version === profileVersion) {
        notice.textContent = error.message;
        notice.dataset.state = 'error';
      }
    } finally {
      form.querySelectorAll('input, textarea').forEach(input => { input.disabled = false; });
      form.removeAttribute('aria-busy');
      syncFormState(form, notice, action);
    }
  });
}

let visibilityCopyTimer = null;
$('profileVisibilityGroup')?.addEventListener('change', async event => {
  const input = event.target;
  if (!input || input.name !== 'profile-visibility' || !savedProfile) return;
  const wantPublic = input.value === 'public';
  const notice = $('visibilityNotice');
  if (wantPublic && !(savedProfile.username || '').trim()) {
    renderVisibilityControls(savedProfile);
    if (notice) {
      notice.textContent = 'Profilini herkese açık yapmadan önce yukarıdan bir kullanıcı adı kaydet.';
      notice.dataset.state = 'error';
    }
    $('profileUsername')?.focus();
    return;
  }
  const auth = authVersion, version = profileVersion;
  document.querySelectorAll('#profileVisibilityGroup input').forEach(el => { el.disabled = true; });
  if (notice) {
    notice.textContent = 'Güncelleniyor…';
    notice.dataset.state = '';
  }
  try {
    const data = await api('profile', { action: 'visibility', profile_public: wantPublic });
    if (auth !== authVersion || version !== profileVersion) return;
    renderProfile(data.profile, 'visibility');
    if (notice) {
      notice.textContent = data.profile.profile_public
        ? 'Profilin artık @' + data.profile.username + ' adresinde herkese açık.'
        : 'Profilin gizli duruma alındı.';
      notice.dataset.state = 'saved';
    }
  } catch (error) {
    if (auth === authVersion && version === profileVersion) {
      renderVisibilityControls(savedProfile);
      if (notice) {
        notice.textContent = error.message;
        notice.dataset.state = 'error';
      }
    }
  }
});

$('publicStatsToggle')?.addEventListener('change', async event => {
  const toggle = event.currentTarget;
  if (!savedProfile) return;
  const wantStats = Boolean(toggle.checked);
  const notice = $('visibilityNotice');
  const auth = authVersion, version = profileVersion;
  toggle.disabled = true;
  if (notice) {
    notice.textContent = 'Güncelleniyor…';
    notice.dataset.state = '';
  }
  try {
    const data = await api('profile', { action: 'visibility', public_stats: wantStats });
    if (auth !== authVersion || version !== profileVersion) return;
    renderProfile(data.profile, 'visibility');
    if (notice) {
      notice.textContent = data.profile.public_stats
        ? 'Özet istatistikler herkese açık profilinde gösterilecek.'
        : 'Özet istatistikler herkese açık profilinden gizlendi.';
      notice.dataset.state = 'saved';
    }
  } catch (error) {
    if (auth === authVersion && version === profileVersion) {
      renderVisibilityControls(savedProfile);
      if (notice) {
        notice.textContent = error.message;
        notice.dataset.state = 'error';
      }
    }
  }
});

$('publicProfileCopy')?.addEventListener('click', async () => {
  const link = $('publicProfilePreviewLink');
  const button = $('publicProfileCopy');
  if (!link || !link.href || !button) return;
  try {
    await navigator.clipboard.writeText(link.href);
    button.textContent = 'Kopyalandı';
  } catch {
    button.textContent = 'Kopyalanamadı';
  }
  clearTimeout(visibilityCopyTimer);
  visibilityCopyTimer = setTimeout(() => {
    button.textContent = 'Bağlantıyı kopyala';
  }, 1800);
});

$('profileEmail').addEventListener('input', () => {
  $('emailCode').value = '';
  AkisCommon.syncOtpInputs($('emailForm'));
});

$('emailSendCode').addEventListener('click', async () => {
  const button = $('emailSendCode'), notice = $('emailNotice'), form = $('emailForm');
  if (!savedProfile || form.getAttribute('aria-busy') === 'true' || emailCodeCountdown) return;
  const email = $('profileEmail').value.trim(), auth = authVersion, version = profileVersion;
  if (!$('profileEmail').reportValidity() || email === savedProfile.email) return;
  form.setAttribute('aria-busy', 'true');
  syncFormState(form, notice, 'email');
  notice.textContent = 'Doğrulama kodu gönderiliyor…';
  notice.dataset.state = '';
  try {
    await api('auth/send-code', { email, purpose: 'change-email' });
    if (auth !== authVersion || version !== profileVersion || $('profileEmail').value.trim() !== email) return;
    notice.textContent = 'Kod yeni e-posta adresine gönderildi. Kodu ve mevcut şifreni girip onayla.';
    notice.dataset.state = 'saved';
    $('emailCode').focus();
    let seconds = 60;
    button.textContent = seconds + 's';
    emailCodeCountdown = setInterval(() => {
      seconds--;
      if (seconds <= 0) {
        resetEmailCountdown();
        button.textContent = 'Tekrar Gönder';
        syncFormState(form, notice, 'email');
      } else {
        button.textContent = seconds + 's';
      }
    }, 1000);
  } catch (error) {
    if (auth === authVersion && version === profileVersion) {
      notice.textContent = error.message;
      notice.dataset.state = 'error';
    }
  } finally {
    form.removeAttribute('aria-busy');
    syncFormState(form, notice, 'email');
  }
});

AkisCommon.attachPasswordToggles('#emailForm input[type="password"],#passwordForm input[type="password"],#deleteAccountForm input[type="password"]', { initiallyDisabled: true });
AkisCommon.enhanceOtpInputs('#emailCode');

function setShortcutTokenVisible(visible) {
  const input = $('shortcutToken'), reveal = $('shortcutReveal');
  if (!input) return;
  input.type = visible ? 'text' : 'password';
  if (reveal) {
    reveal.textContent = visible ? 'Gizle' : 'Göster';
    reveal.setAttribute('aria-pressed', String(Boolean(visible)));
  }
}

let shortcutCopyTimer = null;
let savedShortcutMode = 'ask';

function syncShortcutSecret(token = '') {
  const value = token || '';
  clearTimeout(shortcutCopyTimer);
  setShortcutTokenVisible(false);
  $('shortcutToken').value = value;
  const copyBtn = $('shortcutCopy');
  copyBtn.disabled = !value;
  copyBtn.textContent = 'Anahtarı kopyala';
  if ($('shortcutReveal')) $('shortcutReveal').disabled = !value;
  $('shortcutSecret').hidden = !value;
}

function execCopySync(value) {
  const ta = document.createElement('textarea');
  ta.value = value;
  ta.setAttribute('readonly', '');
  ta.style.cssText = 'position:fixed;top:0;left:0;width:2em;height:2em;padding:0;border:0;outline:none;box-shadow:none;background:transparent;opacity:0;font-size:16px;';
  document.body.appendChild(ta);
  let ok = false;
  try {
    ta.focus({ preventScroll: true });
    ta.select();
    ta.setSelectionRange(0, value.length);
    ok = Boolean(document.execCommand && document.execCommand('copy'));
  } catch {}
  ta.remove();
  return ok;
}

async function copyInputText(input) {
  const value = input?.value || '';
  if (!value) return false;
  const syncCopied = execCopySync(value);
  let asyncCopied = false;
  if (navigator.clipboard?.writeText) {
    try { await navigator.clipboard.writeText(value); asyncCopied = true; } catch {}
  }
  if (syncCopied || asyncCopied) return true;
  setShortcutTokenVisible(true);
  try {
    input.focus({ preventScroll: true });
    input.select();
    if (typeof input.setSelectionRange === 'function') input.setSelectionRange(0, value.length);
    if (document.execCommand && document.execCommand('copy')) return true;
  } catch {}
  return false;
}

function clearShortcut() {
  $('shortcutConfirm').hidden = true;
  syncShortcutSecret('');
  $('shortcutStatus').textContent = 'Kontrol ediliyor…';
  $('shortcutStatus').dataset.state = '';
  $('shortcutNotice').textContent = '';
  $('shortcutNotice').dataset.state = '';
  $('shortcutCreate').disabled = true;
  $('shortcutRevoke').hidden = true;
}

function syncShortcutModeUI(mode) {
  const select = $('shortcutModeSelect');
  const triggerText = $('shortcutModeTriggerText');
  const desc = $('shortcutModeDesc');
  const menu = $('shortcutModeMenu');
  if (!select) return;
  const opt = Array.from(select.options).find(o => o.value === mode) || select.options[0];
  if (!opt) return;
  select.value = opt.value;
  if (triggerText) triggerText.textContent = opt.textContent;
  if (desc) desc.textContent = (opt.dataset.desc || '') + ' Kestirmeyi yeniden yüklemeden değişir.';
  if (menu) {
    for (const item of menu.querySelectorAll('.shortcut-mode-option')) {
      const active = item.dataset.value === opt.value;
      item.setAttribute('aria-selected', String(active));
      item.classList.toggle('is-selected', active);
    }
  }
}

let closeShortcutModeMenu = () => {};
function initShortcutModeMenu() {
  const control = $('shortcutModeControl');
  const select = $('shortcutModeSelect');
  const trigger = $('shortcutModeTrigger');
  const menu = $('shortcutModeMenu');
  if (!control || !select || !trigger || !menu) return;

  for (const opt of Array.from(select.options)) {
    const item = document.createElement('button');
    item.type = 'button';
    item.className = 'filter-option shortcut-mode-option';
    item.setAttribute('role', 'option');
    item.dataset.value = opt.value;
    item.innerHTML = `<span class="shortcut-mode-option-copy"><strong></strong><small></small></span><svg class="filter-check" viewBox="0 0 24 24" width="15" height="15" aria-hidden="true"><path d="m5 12 4.5 4.5L19 7"/></svg>`;
    item.querySelector('strong').textContent = opt.textContent;
    item.querySelector('small').textContent = opt.dataset.desc || '';
    item.addEventListener('click', () => {
      closeShortcutModeMenu(true);
      if (opt.value !== savedShortcutMode) updateShortcutMode(opt.value);
    });
    menu.append(item);
  }

  closeShortcutModeMenu = (restoreFocus = false) => {
    if (menu.hidden) return;
    menu.hidden = true;
    control.classList.remove('is-open');
    trigger.setAttribute('aria-expanded', 'false');
    if (restoreFocus) trigger.focus();
  };

  function openMenu() {
    if (trigger.disabled) return;
    menu.hidden = false;
    control.classList.add('is-open');
    trigger.setAttribute('aria-expanded', 'true');
    const current = menu.querySelector('.shortcut-mode-option[aria-selected="true"]') || menu.querySelector('.shortcut-mode-option');
    if (current) current.focus();
  }

  trigger.addEventListener('click', () => (menu.hidden ? openMenu() : closeShortcutModeMenu(false)));
  trigger.addEventListener('keydown', event => {
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp' || event.key === 'Enter' || event.key === ' ') {
      event.preventDefault();
      openMenu();
    }
  });
  menu.addEventListener('keydown', event => {
    const items = Array.from(menu.querySelectorAll('.shortcut-mode-option'));
    const idx = items.indexOf(document.activeElement);
    if (event.key === 'Escape') { event.preventDefault(); closeShortcutModeMenu(true); }
    else if (event.key === 'ArrowDown') { event.preventDefault(); items[(idx + 1) % items.length]?.focus(); }
    else if (event.key === 'ArrowUp') { event.preventDefault(); items[(idx - 1 + items.length) % items.length]?.focus(); }
    else if (event.key === 'Home') { event.preventDefault(); items[0]?.focus(); }
    else if (event.key === 'End') { event.preventDefault(); items[items.length - 1]?.focus(); }
    else if (event.key === 'Tab') { closeShortcutModeMenu(false); }
  });
  document.addEventListener('click', event => {
    if (!control.contains(event.target)) closeShortcutModeMenu(false);
  });
  select.addEventListener('change', () => {
    if (select.value !== savedShortcutMode) updateShortcutMode(select.value);
  });
  syncShortcutModeUI(savedShortcutMode);
}

async function updateShortcutMode(nextMode) {
  const trigger = $('shortcutModeTrigger');
  const select = $('shortcutModeSelect');
  const hint = $('shortcutModeHint');
  const previousMode = savedShortcutMode;
  const version = profileVersion, auth = authVersion;
  syncShortcutModeUI(nextMode);
  if (trigger) trigger.disabled = true;
  if (select) select.disabled = true;
  if (hint) { hint.textContent = 'Kaydediliyor…'; hint.dataset.state = ''; }
  try {
    const data = await api('shortcut-key', { action: 'mode', quality_mode: nextMode });
    if (version !== profileVersion || auth !== authVersion) return;
    renderShortcut(data);
    if (hint) { hint.textContent = 'Kestirme indirme modu güncellendi.'; hint.dataset.state = 'saved'; }
  } catch (error) {
    if (version === profileVersion && auth === authVersion) {
      syncShortcutModeUI(previousMode);
      if (hint) { hint.textContent = error.message; hint.dataset.state = 'error'; }
    }
  } finally {
    if (trigger) trigger.disabled = false;
    if (select) select.disabled = false;
  }
}

initShortcutModeMenu();

function renderShortcut(data) {
  $('shortcutCreate').dataset.enabled = String(data.enabled);
  $('shortcutStatus').textContent = data.enabled ? 'Etkin' : 'Kurulmadı';
  $('shortcutStatus').dataset.state = data.enabled ? 'active' : 'idle';
  $('shortcutCreate').textContent = data.enabled ? 'Yeni anahtar oluştur' : 'Bağlantıyı etkinleştir';
  $('shortcutCreate').disabled = false;
  $('shortcutRevoke').hidden = !data.enabled;
  const qmode = data.quality_mode || 'ask';
  savedShortcutMode = qmode;
  syncShortcutModeUI(qmode);
}

async function loadShortcut(version = profileVersion, auth = authVersion) {
  try {
    const data = await api('shortcut-key');
    if (version === profileVersion && auth === authVersion) renderShortcut(data);
  } catch (error) {
    if (version === profileVersion && auth === authVersion) {
      $('shortcutNotice').textContent = error.message;
      $('shortcutNotice').dataset.state = 'error';
    }
  }
}

let shortcutAction = null;
for (const [id, action] of [['shortcutCreate', 'create'], ['shortcutRevoke', 'revoke']]) {
  $(id).addEventListener('click', () => {
    if (action === 'create' && $('shortcutCreate').dataset.enabled !== 'true') {
      performShortcutAction(action);
      return;
    }
    shortcutAction = action;
    $('shortcutConfirm').hidden = false;
    $('shortcutConfirmText').textContent = action === 'create'
      ? 'Yeni anahtar mevcut kestirmenin erişimini kapatacak. Yeni anahtarı kestirmene eklemen gerekir.'
      : 'Kestirmen bu anahtarla artık indirme yapamayacak. Erişimi kapatmak istiyor musun?';
    $('shortcutConfirmAction').textContent = action === 'create' ? 'Yeni anahtar oluştur' : 'Erişimi kapat';
    $('shortcutConfirmAction').focus();
  });
}

$('shortcutConfirmCancel').addEventListener('click', () => {
  $('shortcutConfirm').hidden = true;
  $(shortcutAction === 'create' ? 'shortcutCreate' : 'shortcutRevoke').focus();
  shortcutAction = null;
});
$('shortcutConfirmAction').addEventListener('click', () => {
  const action = shortcutAction;
  shortcutAction = null;
  $('shortcutConfirm').hidden = true;
  if (action) performShortcutAction(action);
});

async function performShortcutAction(action) {
  const version = profileVersion, auth = authVersion;
  $('shortcutCreate').disabled = true;
  $('shortcutRevoke').disabled = true;
  syncShortcutSecret('');
  $('shortcutNotice').textContent = 'İşleniyor…';
  $('shortcutNotice').dataset.state = '';
  try {
    const data = await api('shortcut-key', { action });
    if (version !== profileVersion || auth !== authVersion) return;
    renderShortcut(data);
    if (data.token) syncShortcutSecret(data.token);
    $('shortcutNotice').textContent = action === 'create'
      ? 'Anahtar yalnızca bu kez gösterilir. Önceki anahtar varsa iptal edildi.'
      : 'Kestirmenin erişimi kapatıldı.';
    $('shortcutNotice').dataset.state = 'saved';
  } catch (error) {
    if (version === profileVersion && auth === authVersion) {
      $('shortcutNotice').textContent = error.message;
      $('shortcutNotice').dataset.state = 'error';
    }
  } finally {
    if (version === profileVersion && auth === authVersion) {
      $('shortcutCreate').disabled = false;
      $('shortcutRevoke').disabled = false;
    }
  }
}

$('shortcutReveal')?.addEventListener('click', () => {
  const input = $('shortcutToken');
  if (!input || !input.value) return;
  setShortcutTokenVisible(input.type === 'password');
});

$('shortcutCopy').addEventListener('click', async () => {
  const input = $('shortcutToken'), btn = $('shortcutCopy'), notice = $('shortcutNotice');
  if (!input || !input.value) return;
  if (await copyInputText(input)) {
    clearTimeout(shortcutCopyTimer);
    btn.textContent = 'Anahtar kopyalandı ✓';
    notice.textContent = 'Anahtar panoya kopyalandı. Yalnızca kendi kestirmene ekle.';
    notice.dataset.state = 'saved';
    shortcutCopyTimer = setTimeout(() => { if (btn) btn.textContent = 'Anahtarı kopyala'; }, 2400);
    return;
  }
  notice.textContent = 'Otomatik kopyalanamadı; anahtar görünür yapıldı ve seçildi, Kopyala’ya dokun.';
  notice.dataset.state = 'error';
});

let sessionsVersion = 0;
async function loadSessions() {
  const version = ++sessionsVersion, auth = authVersion;
  $('sessionsNotice').textContent = 'Yükleniyor…';
  $('sessionsList').replaceChildren();
  try {
    const data = await api('sessions');
    if (version !== sessionsVersion || auth !== authVersion) return;
    for (const item of data.items) {
      const row = document.createElement('article');
      row.className = 'history-row session-item';
      const copy = document.createElement('div');
      copy.className = 'history-copy';
      const head = document.createElement('div');
      head.className = 'session-title-row';
      const title = document.createElement('h4');
      title.textContent = item.device || (item.current ? 'Bu cihaz' : 'Diğer oturum');
      head.append(title);
      if (item.current) {
        const badge = document.createElement('span');
        badge.className = 'status-pill';
        badge.dataset.state = 'active';
        badge.textContent = 'Bu cihaz';
        head.append(badge);
      }
      const date = document.createElement('p');
      date.className = 'hint';
      date.textContent = 'Giriş: ' + new Intl.DateTimeFormat('tr-TR', { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(item.created * 1000));
      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'quiet';
      button.textContent = item.current ? 'Çıkış yap' : 'Kapat';
      button.setAttribute('aria-label', (item.device || 'Oturum') + ' · ' + (item.current ? 'Bu oturumu kapat' : 'Oturumu kapat'));
      button.addEventListener('click', async () => {
        button.disabled = true;
        try {
          const result = await api('sessions/revoke', { id: item.id });
          if (result.logged_out) location.href = './';
          else await loadSessions();
        } catch (e) {
          message(e.message);
          button.disabled = false;
        }
      });
      copy.append(head, date);
      row.append(copy, button);
      $('sessionsList').append(row);
    }
    $('sessionsNotice').textContent = data.items.length + ' oturum';
  } catch (e) {
    if (auth === authVersion) $('sessionsNotice').textContent = e.message;
  }
}

function resetSessionConfirmation() {
  $('logoutAllQuestion').hidden = true;
  $('logoutAllCancel').hidden = true;
  $('logoutAll').textContent = 'Tümünden çık';
}
$('logoutAllCancel').addEventListener('click', () => { resetSessionConfirmation(); $('logoutAll').focus(); });
$('logoutAll').addEventListener('click', async () => {
  if ($('logoutAllQuestion').hidden) {
    $('logoutAllQuestion').hidden = false;
    $('logoutAllCancel').hidden = false;
    $('logoutAll').textContent = 'Evet, tümünden çık';
    return;
  }
  $('logoutAll').disabled = true;
  try {
    await api('sessions/revoke', { id: 'all' });
    location.href = './';
  } catch (e) {
    message(e.message);
  } finally {
    $('logoutAll').disabled = false;
  }
});

AkisCommon.bindPwaShell();
loadProfile();
loadSessions();

let deleteBusy = false;
function isDeleteConfirmed(value) {
  const val = (value || '').trim();
  return val.toLocaleUpperCase('tr-TR') === 'SİL' || val.toUpperCase() === 'SIL';
}
function syncDeleteState() {
  const ready = $('deletePassword').value.length > 0 && isDeleteConfirmed($('deleteConfirm').value);
  $('deleteAccountButton').disabled = !ready || deleteBusy;
}
$('deletePassword').addEventListener('input', syncDeleteState);
$('deleteConfirm').addEventListener('input', syncDeleteState);

$('exportData').addEventListener('click', async () => {
  const button = $('exportData'), notice = $('exportNotice');
  button.disabled = true;
  notice.textContent = 'Verilerin hazırlanıyor…';
  notice.dataset.state = '';
  try {
    const response = await fetch('api/account/export', { headers: { Accept: 'application/json' } });
    if (response.status === 401) { location.href = './?auth=1'; return; }
    if (!response.ok) {
      const result = await AkisCommon.parseJsonSafe(response);
      throw new Error(result.error || 'Veriler indirilemedi. Tekrar dene.');
    }
    const blob = await response.blob();
    const disposition = response.headers.get('Content-Disposition') || '';
    const match = /filename="([^"]+)"/.exec(disposition);
    const link = document.createElement('a');
    link.href = URL.createObjectURL(blob);
    link.download = match ? match[1] : 'linkten-verilerim.json';
    document.body.append(link);
    link.click();
    link.remove();
    URL.revokeObjectURL(link.href);
    notice.textContent = 'Verilerin indirildi.';
    notice.dataset.state = 'saved';
  } catch (error) {
    notice.textContent = error.message;
    notice.dataset.state = 'error';
  } finally {
    button.disabled = false;
  }
});

$('deleteAccountForm').addEventListener('submit', async event => {
  event.preventDefault();
  if (deleteBusy || $('deleteAccountButton').disabled) return;
  const form = event.currentTarget, notice = $('deleteNotice'), button = $('deleteAccountButton');
  deleteBusy = true;
  form.setAttribute('aria-busy', 'true');
  form.querySelectorAll('input').forEach(input => { input.disabled = true; });
  button.disabled = true;
  $('exportData').disabled = true;
  notice.textContent = 'Hesabın siliniyor…';
  notice.dataset.state = '';
  try {
    await api('account/delete', { password: $('deletePassword').value, confirm: 'SIL' });
    message('Hesabın silindi. Yönlendiriliyorsun…');
    notice.textContent = 'Hesabın silindi.';
    notice.dataset.state = 'saved';
    setTimeout(() => { location.href = './'; }, 900);
  } catch (error) {
    notice.textContent = error.message;
    notice.dataset.state = 'error';
    form.querySelectorAll('input').forEach(input => { input.disabled = false; });
    $('deletePassword').value = '';
    $('deleteConfirm').value = '';
    AkisCommon.resetPasswordToggles(form);
    deleteBusy = false;
    form.removeAttribute('aria-busy');
    $('exportData').disabled = false;
    syncDeleteState();
  }
});

// --- Abonelik yönetimi (Free & Linkten+) ---
let subscriptionBusy = false;
let subscriptionData = null;
const subDateFmt = new Intl.DateTimeFormat('tr-TR', { dateStyle: 'long' });
const subDateTimeFmt = new Intl.DateTimeFormat('tr-TR', { dateStyle: 'medium', timeStyle: 'short' });

function formatSubDate(ts) {
  if (!ts) return '—';
  return subDateFmt.format(new Date(ts * 1000));
}

function setSubBar(barId, ratio, isPlus) {
  const el = $(barId);
  if (!el) return;
  const pct = Math.max(0, Math.min(100, Math.round(ratio * 100)));
  el.style.width = (pct > 0 ? Math.max(4, pct) : 0) + '%';
  el.classList.toggle('is-plus', Boolean(isPlus));
}

function renderSubscription(data) {
  if (!data || !data.subscription) return;
  subscriptionData = data;
  const sub = data.subscription;
  const usage = data.usage || {};
  const isPlus = Boolean(sub.is_plus);
  const isCanceling = sub.status === 'canceling' || Boolean(sub.cancel_at_period_end);
  const isAdmin = Boolean(sub.is_admin_grant);

  const hero = $('subHeroCard');
  if (hero) {
    hero.classList.toggle('is-plus', isPlus);
    hero.classList.toggle('is-canceling', isCanceling);
  }
  if ($('subPlanName')) $('subPlanName').textContent = isPlus ? '✦ Linkten+' : 'Linkten Free';
  if ($('subStatusLabel')) {
    $('subStatusLabel').textContent = isAdmin
      ? 'Özel tanımlı'
      : isCanceling
        ? 'Dönem sonunda bitecek'
        : (sub.status_label || 'Aktif');
  }
  if ($('subHeroDesc')) {
    if (isAdmin) {
      $('subHeroDesc').textContent = 'Hesabına yönetici tarafından süresiz Linkten+ erişimi tanımlanmış.';
    } else if (isPlus && isCanceling) {
      $('subHeroDesc').textContent = 'Mevcut dönemin sonuna kadar Linkten+ ayrıcalıkların devam edecek.';
    } else if (isPlus) {
      $('subHeroDesc').textContent = 'Genişletilmiş adil kullanım kotaları ve Linkten+ deneyimi hesabında aktif.';
    } else {
      $('subHeroDesc').textContent = 'Şu an temel ücretsiz plandasın. Dilediğin zaman ücretsiz olarak Linkten+’a geçebilirsin.';
    }
  }
  if ($('subPriceDisplay')) $('subPriceDisplay').textContent = isPlus && !isAdmin ? '₺0 / ay' : 'Ücretsiz';
  if ($('subPriceNote')) {
    $('subPriceNote').textContent = isAdmin
      ? 'Süresiz erişim'
      : isPlus
        ? 'Ücretsiz dönem · Kart gerekmez'
        : 'Ödeme bilgisi gerekmez';
  }

  const meta = $('subPeriodMeta');
  if (meta) {
    if (isPlus && !isAdmin && sub.current_period_end) {
      meta.hidden = false;
      if ($('subPeriodLabel')) $('subPeriodLabel').textContent = isCanceling ? 'Linkten+ bitiş tarihi' : 'Sonraki yenileme';
      if ($('subPeriodValue')) $('subPeriodValue').textContent = formatSubDate(sub.current_period_end);
      if ($('subBillingValue')) {
        $('subBillingValue').textContent = isCanceling
          ? 'Dönem sonunda Linkten Free’ye geçer'
          : 'Aylık ücretsiz yenileme';
      }
    } else if (isAdmin) {
      meta.hidden = false;
      if ($('subPeriodLabel')) $('subPeriodLabel').textContent = 'Plan türü';
      if ($('subPeriodValue')) $('subPeriodValue').textContent = 'Yönetici tanımlı';
      if ($('subBillingValue')) $('subBillingValue').textContent = 'Süresiz';
    } else {
      meta.hidden = true;
    }
  }

  const banner = $('subCancelingBanner');
  if (banner) {
    if (isPlus && isCanceling && sub.current_period_end) {
      $('subCancelingText').textContent = `${formatSubDate(sub.current_period_end)} tarihine kadar Linkten+ ayrıcalıkların sürecek, ardından hesabın otomatik olarak Linkten Free planına geçecek.`;
      banner.hidden = false;
    } else {
      banner.hidden = true;
    }
  }

  if ($('subActivateBtn')) {
    $('subActivateBtn').hidden = !sub.can_activate;
    $('subActivateBtn').disabled = subscriptionBusy;
  }
  if ($('subResumeBtn')) {
    $('subResumeBtn').hidden = !sub.can_resume;
    $('subResumeBtn').disabled = subscriptionBusy;
  }
  if ($('subCancelToggle')) {
    $('subCancelToggle').hidden = !sub.can_cancel;
    $('subCancelToggle').disabled = subscriptionBusy;
  }
  if ($('subCancelConfirm') && !sub.can_cancel) $('subCancelConfirm').hidden = true;

  // Live quota usage
  const unlimited = Boolean(usage.unlimited);
  if ($('subUsagePending')) {
    $('subUsagePending').textContent = unlimited
      ? `${usage.pending || 0} · Sınırsız`
      : `${usage.pending || 0} / ${usage.pending_limit || 4}`;
  }
  setSubBar('subBarPending', unlimited ? 1 : (usage.pending || 0) / (usage.pending_limit || 1), isPlus);

  if ($('subUsageHourly')) {
    $('subUsageHourly').textContent = unlimited
      ? `${usage.hourly_used || 0} · Sınırsız`
      : `${usage.hourly_used || 0} / ${usage.hourly_limit || 60}`;
  }
  setSubBar('subBarHourly', unlimited ? 1 : (usage.hourly_used || 0) / (usage.hourly_limit || 1), isPlus);

  if ($('subUsageDisk')) {
    const usedText = AkisCommon.formatBytes(usage.disk_bytes || 0) || '0 MB';
    const limitText = AkisCommon.formatBytes(usage.disk_limit || 0) || '0 MB';
    $('subUsageDisk').textContent = unlimited
      ? `${usedText} · Sınırsız`
      : `${usedText} / ${limitText}`;
  }
  setSubBar('subBarDisk', unlimited ? 1 : (usage.disk_bytes || 0) / (usage.disk_limit || 1), isPlus);

  // Plan comparison cards
  const compare = $('subCompareGrid');
  if (compare && Array.isArray(data.plans)) {
    compare.replaceChildren();
    for (const plan of data.plans) {
      const card = document.createElement('article');
      const isCurrent = plan.id === sub.plan;
      const isPlusCard = plan.id === 'plus';
      card.className = 'sub-plan-card' + (isPlusCard ? ' is-plus-card' : '') + (isCurrent ? ' is-current' : '');

      const head = document.createElement('div');
      head.className = 'sub-plan-card-head';
      const title = document.createElement('h4');
      title.textContent = isPlusCard ? '✦ ' + plan.name : plan.name;
      head.append(title);
      if (isCurrent) {
        const tag = document.createElement('span');
        tag.className = 'sub-plan-current-tag';
        tag.textContent = 'Mevcut planın';
        head.append(tag);
      }

      const price = document.createElement('p');
      price.className = 'sub-plan-card-price';
      const priceStrong = document.createElement('strong');
      priceStrong.textContent = isPlusCard ? '₺0 / ay' : '₺0';
      price.append(priceStrong, document.createTextNode(plan.billing_label || 'Ücretsiz'));

      const list = document.createElement('ul');
      list.className = 'sub-plan-features';
      for (const item of (plan.highlights || [])) {
        const li = document.createElement('li');
        li.textContent = item;
        list.append(li);
      }

      card.append(head, price, list);
      compare.append(card);
    }
  }

  // Chronological events
  const eventsList = $('subEventsList');
  const eventsEmpty = $('subEventsEmpty');
  if (eventsList) {
    eventsList.replaceChildren();
    const events = Array.isArray(data.events) ? data.events : [];
    if (!events.length) {
      if (eventsEmpty) eventsEmpty.hidden = false;
    } else {
      if (eventsEmpty) eventsEmpty.hidden = true;
      for (const ev of events) {
        const li = document.createElement('li');
        li.className = 'sub-event-row';
        const copy = document.createElement('div');
        copy.className = 'sub-event-copy';
        const label = document.createElement('strong');
        label.textContent = ev.label || ev.event_type;
        copy.append(label);
        if (ev.note) {
          const note = document.createElement('span');
          note.textContent = ev.note;
          copy.append(note);
        }
        const dt = document.createElement('span');
        dt.className = 'sub-event-date';
        dt.textContent = ev.created ? subDateTimeFmt.format(new Date(ev.created * 1000)) : '';
        li.append(copy, dt);
        eventsList.append(li);
      }
    }
  }

  // Live header / profile pill / dropdown sync
  if (savedProfile) {
    savedProfile.is_vip = isPlus;
    savedProfile.plan = sub.plan;
    savedProfile.subscription_status = sub.status;
    for (const el of document.querySelectorAll('[data-vip-badge]')) el.hidden = !isPlus;
    AkisCommon.renderAccountMeta(savedProfile);
  }
}

async function loadSubscription(version = profileVersion, auth = authVersion, { silent = false } = {}) {
  try {
    const data = await api('subscription');
    if (version !== profileVersion || auth !== authVersion) return;
    renderSubscription(data);
    if (!silent && $('subNotice')) {
      $('subNotice').textContent = '';
      $('subNotice').dataset.state = '';
    }
  } catch (error) {
    if (version === profileVersion && auth === authVersion && $('subNotice')) {
      $('subNotice').textContent = error.message;
      $('subNotice').dataset.state = 'error';
    }
  }
}

async function performSubscriptionAction(endpoint) {
  if (subscriptionBusy) return;
  const version = profileVersion, auth = authVersion;
  subscriptionBusy = true;
  for (const id of ['subActivateBtn', 'subResumeBtn', 'subCancelToggle', 'subCancelConfirmBtn', 'subCancelKeep']) {
    if ($(id)) $(id).disabled = true;
  }
  if ($('subNotice')) {
    $('subNotice').textContent = 'İşleniyor…';
    $('subNotice').dataset.state = '';
  }
  try {
    const data = await api('subscription/' + endpoint, {});
    if (version !== profileVersion || auth !== authVersion) return;
    if ($('subCancelConfirm')) $('subCancelConfirm').hidden = true;
    renderSubscription(data);
    if ($('subNotice')) {
      $('subNotice').textContent = data.message || 'Abonelik güncellendi.';
      $('subNotice').dataset.state = 'saved';
    }
  } catch (error) {
    if (version === profileVersion && auth === authVersion && $('subNotice')) {
      $('subNotice').textContent = error.message;
      $('subNotice').dataset.state = 'error';
    }
  } finally {
    subscriptionBusy = false;
    for (const id of ['subActivateBtn', 'subResumeBtn', 'subCancelToggle', 'subCancelConfirmBtn', 'subCancelKeep']) {
      if ($(id)) $(id).disabled = false;
    }
    if (subscriptionData && version === profileVersion && auth === authVersion) {
      renderSubscription(subscriptionData);
    }
  }
}

$('subActivateBtn')?.addEventListener('click', () => performSubscriptionAction('activate'));
$('subResumeBtn')?.addEventListener('click', () => performSubscriptionAction('resume'));
$('subCancelToggle')?.addEventListener('click', () => {
  if (!$('subCancelConfirm')) return;
  $('subCancelConfirm').hidden = false;
  $('subCancelKeep')?.focus();
});
$('subCancelKeep')?.addEventListener('click', () => {
  if ($('subCancelConfirm')) $('subCancelConfirm').hidden = true;
  $('subCancelToggle')?.focus();
});
$('subCancelConfirmBtn')?.addEventListener('click', () => performSubscriptionAction('cancel'));
