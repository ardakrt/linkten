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
    const error = new Error(result.error || (window.__t ? window.__t('js.task_could_not_be_completed_try', 'İşlem tamamlanamadı. Tekrar dene.'):'İşlem tamamlanamadı. Tekrar dene.'));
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
function getDisclosures() {
  const lt = (k, txt, p) => (window.__t ? window.__t(k, txt, p) : txt);
  return [
    ['emailDisclosureToggle', 'emailDisclosureBody', lt('js.change', 'Değiştir'), lt('js.close', 'Kapat'), 'profileEmail'],
    ['passwordDisclosureToggle', 'passwordDisclosureBody', lt('js.change', 'Değiştir'), lt('js.close', 'Kapat'), 'settingsCurrentPassword'],
    ['deleteDisclosureToggle', 'deleteDisclosureBody', lt('js.delete_account', 'Hesabı sil…'), lt('js.cancel_3', 'Vazgeç'), 'deletePassword'],
  ];
}
function setDisclosureOpen(toggleId, open, focusTarget = false) {
  const item = getDisclosures().find(([id]) => id === toggleId);
  if (!item) return;
  let [, bodyId, closedLabel, openLabel, focusId] = item;
  if (toggleId === 'passwordDisclosureToggle' && savedProfile && savedProfile.has_password === false) {
    closedLabel = (window.__t ? window.__t('js.set_password', 'Şifre belirle'):'Şifre belirle');
    focusId = 'initialNewPassword';
  }
  const toggle = $(toggleId), body = $(bodyId);
  if (!toggle || !body) return;
  body.hidden = !open;
  toggle.setAttribute('aria-expanded', String(open));
  toggle.textContent = open ? openLabel : closedLabel;
  if (open && focusTarget && $(focusId)) $(focusId).focus();
}
for (const [toggleId, bodyId] of getDisclosures()) {
  $(toggleId)?.addEventListener('click', () => {
    const isOpen = $(bodyId) && !$(bodyId).hidden;
    setDisclosureOpen(toggleId, !isOpen, true);
  });
}

// Profile data stays in memory and is never stored in the offline shell.
let profileVersion = 0, authVersion = 0;
let savedProfile = null;
let emailCodeCountdown = null;
let twoFactorBusy = false;
let twoFactorSecret = '';
let twoFactorDisableViaEmail = false;
let twoFactorCopyTimer = null;
let lastShownRecoveryCodes = [];
let securityOverviewData = null;
let securityGoogleClientId = '';
let securityGoogleScriptPromise = null;
let securityGoogleTokenClient = null;
let currentSettingsTab = 'tercihler';
const tabLoaded = { abonelik: false, guvenlik: false, baglantilar: false };
const accountForms = [
  ['profileForm', 'profileNotice', 'name'],
  ['emailForm', 'emailNotice', 'email'],
  ['passwordForm', 'passwordNotice', 'password'],
];

function fmtSecTime(ts) {
  if (!ts) return '—';
  const loc = window.LinktenI18n?.getLocale?.() || 'tr-TR';
  return new Intl.DateTimeFormat(loc, { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(ts * 1000));
}

function showRecoveryCodes(codes) {
  lastShownRecoveryCodes = Array.isArray(codes) ? codes : [];
  const box = $('recoveryCodesBox'), grid = $('recoveryCodesGrid');
  if (!box || !grid) return;
  grid.replaceChildren();
  for (const code of lastShownRecoveryCodes) {
    const item = document.createElement('code');
    item.className = 'recovery-code-item';
    item.textContent = code;
    grid.append(item);
  }
  box.hidden = lastShownRecoveryCodes.length === 0;
}

function renderPasswordAndMethods(profile) {
  const hasPw = profile ? profile.has_password !== false : true;
  const googleLinked = Boolean(profile?.google_connected);
  if ($('passwordStatusPill')) {
    $('passwordStatusPill').textContent = profile ? (hasPw ? (window.__t ? window.__t('js.configured', 'Tanımlı'):'Tanımlı') : (window.__t ? window.__t('js.no_password_google', 'Şifre yok · Google'):'Şifre yok · Google')) : (window.__t ? window.__t('js.checking', 'Kontrol ediliyor…'):'Kontrol ediliyor…');
    $('passwordStatusPill').dataset.state = profile ? (hasPw ? 'active' : 'idle') : '';
  }
  if ($('passwordSummaryDesc')) {
    $('passwordSummaryDesc').textContent = hasPw
      ? (window.__t ? window.__t('js.at_least_10_characters_changing_it', 'En az 10 karakter. Değiştirince diğer cihazlardan çıkış yapılır.'):'En az 10 karakter. Değiştirince diğer cihazlardan çıkış yapılır.')
      : (window.__t ? window.__t('js.your_account_is_only_linked_with', 'Hesabın yalnızca Google ile bağlı. Çıkış yapmadan buradan şifre belirleyebilirsin.'):'Hesabın yalnızca Google ile bağlı. Çıkış yapmadan buradan şifre belirleyebilirsin.');
  }
  if ($('passwordDisclosureToggle')) {
    const open = $('passwordDisclosureBody') && !$('passwordDisclosureBody').hidden;
    $('passwordDisclosureToggle').textContent = open ? (window.__t ? window.__t('js.close', 'Kapat'):'Kapat') : (hasPw ? (window.__t ? window.__t('js.change', 'Değiştir'):'Değiştir') : (window.__t ? window.__t('js.set_password', 'Şifre belirle'):'Şifre belirle'));
    $('passwordDisclosureToggle').disabled = !profile;
  }
  if ($('passwordForm')) $('passwordForm').hidden = !hasPw;
  if ($('initialPasswordForm')) $('initialPasswordForm').hidden = hasPw;

  if ($('googleLinkStatusPill')) {
    $('googleLinkStatusPill').textContent = profile ? (googleLinked ? (window.__t ? window.__t('js.google_linked', 'Google bağlı'):'Google bağlı') : (window.__t ? window.__t('js.google_not_linked', 'Google bağlı değil'):'Google bağlı değil')) : (window.__t ? window.__t('js.checking', 'Kontrol ediliyor…'):'Kontrol ediliyor…');
    $('googleLinkStatusPill').dataset.state = profile ? (googleLinked ? 'active' : 'idle') : '';
  }
  if ($('googleLinkDesc')) {
    $('googleLinkDesc').textContent = googleLinked
      ? (hasPw ? (window.__t ? window.__t('js.you_can_sign_in_with_google', 'Google hesabınla veya şifrenle giriş yapabilirsin.'):'Google hesabınla veya şifrenle giriş yapabilirsin.') : (window.__t ? window.__t('js.your_account_only_uses_google_sign', 'Hesabın yalnızca Google ile açılıyor. Bağlantıyı kaldırmadan önce şifre belirle.'):'Hesabın yalnızca Google ile açılıyor. Bağlantıyı kaldırmadan önce şifre belirle.'))
      : (window.__t ? window.__t('js.link_your_google_account_to_sign', 'Google hesabını bağlayarak tek tıkla oturum açabilirsin.'):'Google hesabını bağlayarak tek tıkla oturum açabilirsin.');
  }
  if ($('googleLinkBtn')) {
    $('googleLinkBtn').hidden = !profile || googleLinked;
    $('googleLinkBtn').disabled = !profile || googleLinked || twoFactorBusy;
  }
  if ($('googleUnlinkBtn')) {
    $('googleUnlinkBtn').hidden = !profile || !googleLinked;
    $('googleUnlinkBtn').disabled = !profile || !googleLinked || !hasPw || twoFactorBusy;
  }
}

function renderSecurityNotifications(profile) {
  const secToggle = $('notifySecurityChangesToggle');
  const loginToggle = $('notifyNewLoginToggle');
  if (secToggle) {
    secToggle.disabled = !profile;
    secToggle.checked = profile ? profile.notify_security_changes !== false : true;
  }
  if (loginToggle) {
    loginToggle.disabled = !profile;
    loginToggle.checked = Boolean(profile?.notify_new_login);
  }
}

function renderTrustedIps(data) {
  const list = $('trustedIpsList'), badge = $('trustedIpsNotice'), clearBtn = $('trustedIpsClearAll');
  if (!list) return;
  list.replaceChildren();
  const items = Array.isArray(data?.trusted_ips) ? data.trusted_ips : [];
  if (badge) badge.textContent = items.length ? `${items.length} IP` : (window.__t ? window.__t('js.no_records', 'Kayıt yok'):'Kayıt yok');
  if (clearBtn) clearBtn.hidden = items.length === 0;
  if (!items.length) {
    const empty = document.createElement('p');
    empty.className = 'hint';
    empty.textContent = (window.__t ? window.__t('js.no_verified_ips_yet_future_sign', 'Henüz doğrulanmış IP kaydı yok. Sonraki girişlerde e-posta kodu istenir.'):'Henüz doğrulanmış IP kaydı yok. Sonraki girişlerde e-posta kodu istenir.');
    list.append(empty);
    return;
  }
  for (const entry of items) {
    const row = document.createElement('article');
    row.className = 'security-list-row';
    const copy = document.createElement('div');
    copy.className = 'security-list-copy';
    const title = document.createElement('div');
    title.className = 'security-list-title';
    const code = document.createElement('code');
    code.className = 'twofa-secret-code';
    code.textContent = entry.ip;
    title.append(code);
    if (entry.current) {
      const pill = document.createElement('span');
      pill.className = 'status-pill';
      pill.dataset.state = 'active';
      pill.textContent = (window.__t ? window.__t('js.current_ip', 'Şu anki IP'):'Şu anki IP');
      title.append(pill);
    }
    const meta = document.createElement('p');
    meta.className = 'security-list-meta';
    meta.textContent = window.__t ? window.__t('js.first_verified_first_last_used_last', 'İlk doğrulama: {first} · Son kullanım: {last}', { first: fmtSecTime(entry.first_seen), last: fmtSecTime(entry.last_seen) })
      : `İlk doğrulama: ${fmtSecTime(entry.first_seen)} · Son kullanım: ${fmtSecTime(entry.last_seen)}`;
    copy.append(title, meta);

    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'quiet';
    btn.textContent = (window.__t ? window.__t('js.untrust', 'Güveni kaldır'):'Güveni kaldır');
    btn.addEventListener('click', async () => {
      btn.disabled = true;
      try {
        const res = await api('security/trusted-ips/revoke', { ip: entry.ip });
        securityOverviewData = res;
        renderSecurityOverview(res);
      } catch (e) {
        message(e.message);
        btn.disabled = false;
      }
    });
    row.append(copy, btn);
    list.append(row);
  }
}

function renderSecurityAudit(data) {
  const list = $('securityAuditList'), countEl = $('securityAuditCount');
  if (!list) return;
  list.replaceChildren();
  const items = Array.isArray(data?.audit) ? data.audit : [];
  if (countEl) countEl.textContent = items.length ? (window.__t ? window.__t('js.count_items', '{count} kayıt', { count: items.length }) : `${items.length} kayıt`) : '';
  if (!items.length) {
    const empty = document.createElement('p');
    empty.className = 'hint';
    empty.textContent = (window.__t ? window.__t('js.no_security_events_recorded_yet', 'Henüz güvenlik olayı kaydedilmemiş.'):'Henüz güvenlik olayı kaydedilmemiş.');
    list.append(empty);
    return;
  }
  for (const ev of items) {
    const row = document.createElement('article');
    row.className = 'security-list-row';
    const copy = document.createElement('div');
    copy.className = 'security-list-copy';
    const title = document.createElement('div');
    title.className = 'security-list-title';
    title.textContent = ev.label || ev.action;
    const meta = document.createElement('p');
    meta.className = 'security-list-meta';
    meta.textContent = [fmtSecTime(ev.created), ev.detail].filter(Boolean).join(' · ');
    copy.append(title, meta);
    row.append(copy);
    list.append(row);
  }
}

function renderSecurityOverview(data) {
  if (!data) return;
  if (data.google_client_id) securityGoogleClientId = data.google_client_id;
  renderTrustedIps(data);
  renderSecurityAudit(data);
  if ($('recoveryCountPill') && savedProfile) {
    const rem = Number(data.recovery_remaining ?? savedProfile.recovery_remaining ?? 0);
    $('recoveryCountPill').textContent = window.__t ? window.__t('js.n_8_available', '{n} / 8 kullanılabilir', { n: rem }) : `${rem} / 8 kullanılabilir`;
  }
}

async function loadSecurityOverview(version = profileVersion, auth = authVersion) {
  try {
    const data = await api('security/overview');
    if (version !== profileVersion || auth !== authVersion) return;
    securityOverviewData = data;
    renderSecurityOverview(data);
  } catch (e) {
    if (version === profileVersion && auth === authVersion && $('trustedIpsNotice')) {
      $('trustedIpsNotice').textContent = e.message;
    }
  }
}

function renderQrMatrix(container, rows) {
  if (!container) return;
  container.replaceChildren();
  if (!Array.isArray(rows) || !rows.length) return;
  const n = rows.length;
  const svgNS = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(svgNS, 'svg');
  svg.setAttribute('viewBox', `0 0 ${n} ${n}`);
  svg.setAttribute('role', 'img');
  svg.setAttribute('aria-label', (window.__t ? window.__t('js.authenticator_qr_code', 'Authenticator QR kodu'):'Authenticator QR kodu'));
  for (let y = 0; y < n; y++) {
    const row = String(rows[y] || '');
    let x = 0;
    while (x < row.length) {
      if (row[x] === '1') {
        let end = x + 1;
        while (end < row.length && row[end] === '1') end++;
        const rect = document.createElementNS(svgNS, 'rect');
        rect.setAttribute('x', String(x));
        rect.setAttribute('y', String(y));
        rect.setAttribute('width', String(end - x));
        rect.setAttribute('height', '1');
        rect.setAttribute('fill', '#111318');
        svg.append(rect);
        x = end;
      } else {
        x++;
      }
    }
  }
  container.append(svg);
}

function setTwoFactorDisableMode(viaEmail) {
  twoFactorDisableViaEmail = Boolean(viaEmail);
  const label = $('twoFactorDisableCodeLabel');
  const hint = $('twoFactorDisableHint');
  const fallbackBtn = $('twoFactorDisableEmailFallbackBtn');
  if (label) label.textContent = twoFactorDisableViaEmail ? (window.__t ? window.__t('js.email_verification_code', 'E-posta doğrulama kodu'):'E-posta doğrulama kodu') : (window.__t ? window.__t('js.authenticator_code', 'Authenticator kodu'):'Authenticator kodu');
  if (hint) {
    hint.textContent = twoFactorDisableViaEmail
      ? (window.__t ? window.__t('js.enter_the_6_digit_one_time', 'E-postana gönderilen 6 haneli tek seferlik kodu aşağıya girerek Authenticator doğrulamasını kapatabilirsin.'):'E-postana gönderilen 6 haneli tek seferlik kodu aşağıya girerek Authenticator doğrulamasını kapatabilirsin.')
      : (window.__t ? window.__t('js.enter_the_6_digit_code_from_3', 'Authenticator doğrulamasını kapatmak için uygulamadaki 6 haneli kodu gir. Yeni IP e-posta doğrulaması aktif kalmaya devam eder.'):'Authenticator doğrulamasını kapatmak için uygulamadaki 6 haneli kodu gir. Yeni IP e-posta doğrulaması aktif kalmaya devam eder.');
  }
  if (fallbackBtn) fallbackBtn.hidden = twoFactorDisableViaEmail;
}

function renderTwoFactor(profile) {
  const pill = $('twoFactorStatusPill');
  const toggle = $('twoFactorDisclosureToggle');
  const enabled = Boolean(profile?.two_factor_enabled);
  if (pill) {
    pill.textContent = profile ? (enabled ? (window.__t ? window.__t('js.on_authenticator', 'Açık · Authenticator'):'Açık · Authenticator') : (window.__t ? window.__t('js.off', 'Kapalı'):'Kapalı')) : (window.__t ? window.__t('js.checking', 'Kontrol ediliyor…'):'Kontrol ediliyor…');
    pill.dataset.state = profile ? (enabled ? 'active' : 'idle') : '';
  }
  if (toggle) {
    toggle.disabled = !profile || twoFactorBusy;
    toggle.textContent = enabled ? (window.__t ? window.__t('js.disable', 'Devre dışı bırak'):'Devre dışı bırak') : (window.__t ? window.__t('js.start_setup', 'Kurulumu başlat'):'Kurulumu başlat');
    toggle.setAttribute('aria-controls', enabled ? 'twoFactorDisableBody' : 'twoFactorSetupBody');
    const isOpen = enabled ? !$('twoFactorDisableBody')?.hidden : !$('twoFactorSetupBody')?.hidden;
    toggle.setAttribute('aria-expanded', String(Boolean(isOpen)));
  }
  if (enabled && $('twoFactorSetupBody')) $('twoFactorSetupBody').hidden = true;
  if (!enabled && $('twoFactorDisableBody')) $('twoFactorDisableBody').hidden = true;
  if ($('twoFactorCopySecretBtn')) $('twoFactorCopySecretBtn').disabled = !profile || twoFactorBusy || !twoFactorSecret;
  if ($('twoFactorRegenerateBtn')) $('twoFactorRegenerateBtn').disabled = !profile || twoFactorBusy;
  if ($('twoFactorDisableEmailFallbackBtn')) $('twoFactorDisableEmailFallbackBtn').disabled = !profile || twoFactorBusy;
  if ($('twoFactorEnableBtn')) {
    const code = $('twoFactorCode')?.value.trim() || '';
    $('twoFactorEnableBtn').disabled = !profile || twoFactorBusy || !twoFactorSecret || !/^\d{6}$/.test(code);
  }
  if ($('twoFactorConfirmDisableBtn')) {
    const dcode = $('twoFactorDisableCode')?.value.trim() || '';
    $('twoFactorConfirmDisableBtn').disabled = !profile || twoFactorBusy || !/^\d{6}$/.test(dcode);
  }
  if ($('recoverySection')) $('recoverySection').hidden = !profile || !enabled;
  if ($('recoveryCountPill') && profile) {
    const rem = Number(profile.recovery_remaining ?? 0);
    $('recoveryCountPill').textContent = window.__t ? window.__t('js.n_8_available', '{n} / 8 kullanılabilir', { n: rem }) : `${rem} / 8 kullanılabilir`;
  }
  if ($('recoveryRegenerateBtn')) {
    const rcode = $('recoveryConfirmCode')?.value.trim() || '';
    $('recoveryRegenerateBtn').disabled = !profile || !enabled || twoFactorBusy || !/^\d{6}$/.test(rcode);
  }
  for (const [wrapId, inputId] of [
    ['emailTotpWrap', 'emailTotpCode'],
    ['passwordTotpWrap', 'passwordTotpCode'],
    ['initialPasswordTotpWrap', 'initialPasswordTotpCode'],
    ['googleUnlinkTotpWrap', 'googleUnlinkTotpCode'],
  ]) {
    const wrap = $(wrapId);
    const inp = $(inputId);
    if (wrap) wrap.hidden = !profile || !enabled;
    if (inp) {
      inp.required = Boolean(profile && enabled);
      if (!enabled) inp.value = '';
    }
  }
}

function resetEmailCountdown() {
  if (emailCodeCountdown) {
    clearInterval(emailCodeCountdown);
    emailCodeCountdown = null;
  }
  if ($('emailSendCode')) $('emailSendCode').textContent = (window.__t ? window.__t('js.send_code_2', 'Kod Gönder'):'Kod Gönder');
}

const SOCIAL_LINK_KEYS = ['instagram', 'x', 'youtube', 'spotify', 'github', 'website'];
const PLUS_ACCENT_SET = new Set(['iris', 'ocean', 'emerald', 'amber']);

function readFormSocialLinks() {
  const out = {};
  document.querySelectorAll('[data-social-link]').forEach((input) => {
    const k = input.dataset.socialLink;
    if (k && SOCIAL_LINK_KEYS.includes(k)) {
      const v = input.value.trim();
      if (v) out[k] = v;
    }
  });
  return out;
}

function readFormAccent() {
  const checked = document.querySelector('#profileAccentGroup input[name="profile-accent"]:checked');
  return checked ? checked.value : 'auto';
}

function formChanged(action) {
  if (!savedProfile) return false;
  if (action === 'name') {
    const cleanUsername = $('profileUsername')
      ? $('profileUsername').value.trim().replace(/^@/, '').toLowerCase()
      : (savedProfile.username || '');
    const bioVal = $('profileBio') ? $('profileBio').value.trim() : (savedProfile.bio || '');
    const accentVal = readFormAccent();
    const savedAccent = (savedProfile.profile_accent || 'auto').toLowerCase();
    const formLinks = readFormSocialLinks();
    const savedLinks = (savedProfile.profile_links && typeof savedProfile.profile_links === 'object') ? savedProfile.profile_links : {};
    const linksChanged = SOCIAL_LINK_KEYS.some((k) => (formLinks[k] || '') !== (savedLinks[k] || ''));
    return $('profileName').value.trim() !== (savedProfile.display_name || '')
      || cleanUsername !== (savedProfile.username || '')
      || bioVal !== (savedProfile.bio || '')
      || accentVal !== savedAccent
      || linksChanged;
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
    notice.textContent = changed ? (window.__t ? window.__t('js.you_have_unsaved_changes', 'Kaydedilmemiş değişiklikler var.'):'Kaydedilmemiş değişiklikler var.') : '';
    notice.dataset.state = changed ? 'pending' : '';
  }
}

function ensureTabData(id) {
  if (!savedProfile) return;
  if (id === 'baglantilar' && !tabLoaded.baglantilar && typeof loadShortcut === 'function') {
    tabLoaded.baglantilar = true;
    loadShortcut(profileVersion, authVersion);
  }
  if (id === 'abonelik' && !tabLoaded.abonelik && typeof loadSubscription === 'function') {
    tabLoaded.abonelik = true;
    loadSubscription(profileVersion, authVersion, { silent: true });
  }
  if (id === 'guvenlik' && !tabLoaded.guvenlik && typeof loadSecurityOverview === 'function') {
    tabLoaded.guvenlik = true;
    loadSecurityOverview(profileVersion, authVersion);
  }
}

const sectionMenu = $('settingsSectionMenu');
const mobileSettings = window.matchMedia('(max-width: 740px)');

function syncSettingsSectionMenu() {
  if (!sectionMenu) return;
  sectionMenu.open = !mobileSettings.matches;
}

function syncSettingsSectionName() {
  const name = document.querySelector('[data-settings-link][aria-current="page"] strong');
  const summaryName = $('settingsCurrentSection');
  if (!name || !summaryName) return;
  summaryName.textContent = name.textContent;
  summaryName.dataset.i18n = name.dataset.i18n;
}

syncSettingsSectionMenu();
mobileSettings.addEventListener('change', syncSettingsSectionMenu);
window.addEventListener('linkten:lang-change', syncSettingsSectionName);
sectionMenu?.addEventListener('click', event => {
  if (!mobileSettings.matches || !event.target.closest('[data-settings-link]')) return;
  sectionMenu.open = false;
  sectionMenu.querySelector('summary')?.focus({ preventScroll: true });
});

function showSettingsPane(focus = false) {
  const target = location.hash.slice(1);
  const id = ['tercihler', 'hesap', 'abonelik', 'guvenlik', 'baglantilar', 'hakkinda'].includes(target) ? target : 'tercihler';
  currentSettingsTab = id;
  document.querySelectorAll('.settings-pane').forEach(pane => { pane.hidden = pane.id !== id; });
  document.querySelectorAll('[data-settings-link]').forEach(link => {
    if (link.dataset.settingsLink === id) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
  });
  syncSettingsSectionName();
  if (focus && mobileSettings.matches && sectionMenu) sectionMenu.open = false;
  ensureTabData(id);
  if (focus && $(id + 'Title')) $(id + 'Title').focus({ preventScroll: true });
}
window.addEventListener('hashchange', () => showSettingsPane(true));
showSettingsPane();

function clearProfile() {
  profileVersion++;
  savedProfile = null;
  tabLoaded.abonelik = false;
  tabLoaded.guvenlik = false;
  tabLoaded.baglantilar = false;
  twoFactorSecret = '';
  lastShownRecoveryCodes = [];
  securityOverviewData = null;
  clearTimeout(twoFactorCopyTimer);
  resetEmailCountdown();
  setTwoFactorDisableMode(false);
  clearShortcut();
  for (const id of ['profileForm', 'emailForm', 'passwordForm', 'initialPasswordForm', 'deleteAccountForm', 'twoFactorSetupForm', 'twoFactorDisableForm', 'recoveryRegenerateForm']) $(id)?.reset();
  if ($('twoFactorSetupBody')) $('twoFactorSetupBody').hidden = true;
  if ($('twoFactorDisableBody')) $('twoFactorDisableBody').hidden = true;
  if ($('recoveryRegenerateForm')) $('recoveryRegenerateForm').hidden = true;
  if ($('recoveryCodesBox')) $('recoveryCodesBox').hidden = true;
  if ($('recoveryCodesGrid')) $('recoveryCodesGrid').replaceChildren();
  if ($('lockdownBody')) $('lockdownBody').hidden = true;
  if ($('googleUnlinkBody')) { $('googleUnlinkBody').hidden = true; $('googleUnlinkForm')?.reset(); }
  if ($('trustedIpsClearQuestion')) $('trustedIpsClearQuestion').hidden = true;
  if ($('trustedIpsClearCancel')) $('trustedIpsClearCancel').hidden = true;
  if ($('trustedIpsList')) $('trustedIpsList').replaceChildren();
  if ($('securityAuditList')) $('securityAuditList').replaceChildren();
  if ($('twoFactorQrWrap')) $('twoFactorQrWrap').replaceChildren();
  if ($('twoFactorSecretCode')) $('twoFactorSecretCode').textContent = (window.__t ? window.__t('js.loading', 'Yükleniyor…'):'Yükleniyor…');
  AkisCommon.resetPasswordToggles(document);
  AkisCommon.syncOtpInputs(document);
  for (const id of ['settingsNotice', 'profileNotice', 'visibilityNotice', 'avatarNotice', 'emailNotice', 'passwordNotice', 'initialPasswordNotice', 'googleLinkNotice', 'twoFactorCardNotice', 'twoFactorNotice', 'twoFactorDisableNotice', 'recoveryNotice', 'trustedIpsNotice', 'securityNotifyNotice', 'securityAuditCount', 'lockdownNotice', 'profileJoined', 'profileEmailSummary', 'emailCurrentValue']) {
    if ($(id)) { $(id).textContent = ''; $(id).dataset.state = ''; }
  }
  renderPasswordAndMethods(null);
  renderSecurityNotifications(null);
  renderTwoFactor(null);
  $('profileHeading').textContent = (window.__t ? window.__t('js.your_profile', 'Profilin'):'Profilin');
  AkisCommon.renderAccountMeta(null);
  AkisCommon.renderAvatars(null, 'A');
  if ($('avatarTrigger')) $('avatarTrigger').disabled = true;
  if ($('avatarUploadBtn')) { $('avatarUploadBtn').disabled = true; $('avatarUploadBtn').textContent = (window.__t ? window.__t('js.upload_photo', 'Fotoğraf yükle'):'Fotoğraf yükle'); }
  if ($('avatarRemoveBtn')) $('avatarRemoveBtn').hidden = true;
  if ($('coverUploadBtn')) $('coverUploadBtn').disabled = true;
  if ($('coverRemoveBtn')) $('coverRemoveBtn').hidden = true;
  if ($('coverPreviewImg')) { $('coverPreviewImg').hidden = true; $('coverPreviewImg').removeAttribute('src'); }
  if ($('coverPreviewBox')) $('coverPreviewBox').dataset.accent = 'auto';
  if ($('coverPlusCta')) $('coverPlusCta').hidden = true;
  if ($('coverNotice')) { $('coverNotice').textContent = ''; $('coverNotice').dataset.state = ''; }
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
    pill.textContent = isPublic ? (window.__t ? window.__t('js.public', 'Herkese açık'):'Herkese açık') : (window.__t ? window.__t('js.private', 'Gizli'):'Gizli');
  }
  document.querySelectorAll('#profileVisibilityGroup input[name="profile-visibility"]').forEach(input => {
    input.disabled = !profile;
    input.checked = (input.value === 'public') === isPublic;
  });
  if ($('publicStatsToggle')) {
    $('publicStatsToggle').disabled = !profile || !isPublic;
    $('publicStatsToggle').closest('label').hidden = !isPublic;
    $('publicStatsToggle').checked = profile ? profile.public_stats !== false : true;
  }
  const row = $('publicUrlPreviewRow');
  const link = $('publicProfilePreviewLink');
  if (row && link) {
    if (profile?.username) {
      const rel = '@' + encodeURIComponent(profile.username);
      link.href = rel;
      link.title = new URL(rel, location.href).href;
      link.textContent = window.__t?.('profile.preview_page', 'Sayfayı önizle') || 'Sayfayı önizle';
      row.hidden = false;
    } else {
      row.hidden = true;
      link.removeAttribute('href');
      link.textContent = '';
    }
  }
}

function renderCoverAndAccentControls(profile, syncValues = true) {
  const isPlus = Boolean(profile?.is_vip);
  const safeCoverUrl = typeof profile?.cover_url === 'string' && /^api\/profile\/cover\?v=\d+$/.test(profile.cover_url)
    ? profile.cover_url
    : '';
  const hasCover = Boolean(safeCoverUrl);
  const accent = String(profile?.profile_accent || 'auto').toLowerCase();
  if ($('coverPlusCta')) $('coverPlusCta').hidden = isPlus;
  if ($('coverUploadBtn')) {
    $('coverUploadBtn').disabled = !profile || !isPlus || coverBusy;
    $('coverUploadBtn').textContent = hasCover
      ? (window.__t ? window.__t('js.change_cover', 'Kapağı değiştir') : 'Kapağı değiştir')
      : (window.__t ? window.__t('settings.upload_cover', 'Kapak yükle') : 'Kapak yükle');
  }
  if ($('coverRemoveBtn')) {
    $('coverRemoveBtn').hidden = !hasCover;
    $('coverRemoveBtn').disabled = coverBusy;
  }
  const previewBox = $('coverPreviewBox');
  const previewImg = $('coverPreviewImg');
  if (previewBox) previewBox.dataset.accent = syncValues ? accent : readFormAccent();
  if (previewImg && previewBox) {
    if (hasCover) {
      if (previewImg.getAttribute('src') !== safeCoverUrl) previewImg.setAttribute('src', safeCoverUrl);
      previewImg.hidden = false;
      previewBox.classList.add('has-image');
    } else {
      previewImg.hidden = true;
      previewImg.removeAttribute('src');
      previewBox.classList.remove('has-image');
    }
  }
  document.querySelectorAll('#profileAccentGroup input[name="profile-accent"]').forEach((input) => {
    const locked = PLUS_ACCENT_SET.has(input.value) && !isPlus;
    input.disabled = !profile || locked;
    input.closest('label')?.classList.toggle('is-locked', locked);
    if (syncValues) input.checked = input.value === accent;
  });
}

function renderProfile(profile, action) {
  savedProfile = profile;
  if (!action || action === 'name') {
    $('profileName').value = profile.display_name || '';
    if ($('profileUsername')) $('profileUsername').value = profile.username || '';
    if ($('profileBio')) $('profileBio').value = profile.bio || '';
    const links = (profile.profile_links && typeof profile.profile_links === 'object') ? profile.profile_links : {};
    document.querySelectorAll('[data-social-link]').forEach((input) => {
      const k = input.dataset.socialLink;
      if (k) input.value = links[k] || '';
    });
  }
  renderCoverAndAccentControls(profile, !action || action === 'name' || action === 'cover');
  if (!action || action === 'email') $('profileEmail').value = profile.email;
  $('profileHeading').textContent = profile.display_name || (profile.username ? '@' + profile.username : (window.__t ? window.__t('js.your_profile', 'Profilin'):'Profilin'));
  for (const el of document.querySelectorAll('[data-vip-badge]')) el.hidden = !profile.is_vip;
  if ($('profileEmailSummary')) $('profileEmailSummary').textContent = profile.email;
  if ($('emailCurrentValue')) $('emailCurrentValue').textContent = profile.email;
  $('profileJoined').textContent = new Intl.DateTimeFormat((window.LinktenI18n?.getLocale?.()||'tr-TR'), { dateStyle: 'long' }).format(new Date(profile.created * 1000)) + (window.__t ? window.__t('js.joined', ' tarihinde katıldın.'):' tarihinde katıldın.');
  const hasAvatar = Boolean(profile.avatar_url);
  if ($('avatarTrigger')) $('avatarTrigger').disabled = false;
  if ($('avatarUploadBtn')) {
    $('avatarUploadBtn').disabled = false;
    $('avatarUploadBtn').textContent = hasAvatar ? (window.__t ? window.__t('js.change_photo', 'Fotoğrafı değiştir'):'Fotoğrafı değiştir') : (window.__t ? window.__t('js.upload_photo', 'Fotoğraf yükle'):'Fotoğraf yükle');
  }
  if ($('avatarRemoveBtn')) {
    $('avatarRemoveBtn').hidden = !hasAvatar;
    $('avatarRemoveBtn').disabled = false;
  }
  renderVisibilityControls(profile);
  renderPasswordAndMethods(profile);
  renderSecurityNotifications(profile);
  renderTwoFactor(profile);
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
let coverBusy = false;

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
    notice.textContent = (window.__t ? window.__t('js.profile_photo_can_be_at_most', 'Profil fotoğrafı en fazla 5 MB olabilir.'):'Profil fotoğrafı en fazla 5 MB olabilir.');
    notice.dataset.state = 'error';
    return;
  }
  if (file.type && !/^image\/(jpeg|png|webp|gif)$/i.test(file.type)) {
    notice.textContent = (window.__t ? window.__t('js.only_jpg_png_webp_or_gif', 'Yalnızca JPG, PNG, WebP veya GIF görselleri yüklenebilir.'):'Yalnızca JPG, PNG, WebP veya GIF görselleri yüklenebilir.');
    notice.dataset.state = 'error';
    return;
  }
  const version = profileVersion, auth = authVersion;
  setAvatarControlsBusy(true);
  notice.textContent = (window.__t ? window.__t('js.uploading_photo', 'Fotoğraf yükleniyor…'):'Fotoğraf yükleniyor…');
  notice.dataset.state = '';
  try {
    const uploadFile = await prepareAvatarUpload(file);
    const formData = new FormData();
    formData.append('avatar', uploadFile, uploadFile.name || 'avatar.webp');
    const response = await fetch('api/profile/avatar', { method: 'POST', body: formData });
    const result = await AkisCommon.parseJsonSafe(response);
    if (!response.ok) {
      if (response.status === 401) { location.href = './?auth=1'; return; }
      throw new Error(result.error || (window.__t ? window.__t('js.could_not_upload_profile_photo', 'Profil fotoğrafı yüklenemedi.'):'Profil fotoğrafı yüklenemedi.'));
    }
    if (version !== profileVersion || auth !== authVersion) return;
    if (result.profile) renderProfile(result.profile, 'avatar');
    notice.textContent = (window.__t ? window.__t('js.profile_photo_updated', 'Profil fotoğrafın güncellendi.'):'Profil fotoğrafın güncellendi.');
    notice.dataset.state = 'saved';
  } catch (error) {
    if (version === profileVersion && auth === authVersion) {
      notice.textContent = error.message || (window.__t ? window.__t('js.could_not_upload_profile_photo', 'Profil fotoğrafı yüklenemedi.'):'Profil fotoğrafı yüklenemedi.');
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
  notice.textContent = (window.__t ? window.__t('js.removing_photo', 'Fotoğraf kaldırılıyor…'):'Fotoğraf kaldırılıyor…');
  notice.dataset.state = '';
  try {
    const response = await fetch('api/profile/avatar', { method: 'DELETE' });
    const result = await AkisCommon.parseJsonSafe(response);
    if (!response.ok) {
      if (response.status === 401) { location.href = './?auth=1'; return; }
      throw new Error(result.error || (window.__t ? window.__t('js.could_not_remove_profile_photo', 'Profil fotoğrafı kaldırılamadı.'):'Profil fotoğrafı kaldırılamadı.'));
    }
    if (version !== profileVersion || auth !== authVersion) return;
    if (result.profile) renderProfile(result.profile, 'avatar');
    notice.textContent = (window.__t ? window.__t('js.profile_photo_removed', 'Profil fotoğrafın kaldırıldı.'):'Profil fotoğrafın kaldırıldı.');
    notice.dataset.state = 'saved';
  } catch (error) {
    if (version === profileVersion && auth === authVersion) {
      notice.textContent = error.message || (window.__t ? window.__t('js.could_not_remove_profile_photo', 'Profil fotoğrafı kaldırılamadı.'):'Profil fotoğrafı kaldırılamadı.');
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

async function prepareCoverUpload(file) {
  if (!file || typeof createImageBitmap !== 'function') return file;
  if (file.type === 'image/gif') return file;
  try {
    const bitmap = await createImageBitmap(file);
    try {
      const targetRatio = 3;
      const srcRatio = bitmap.width / Math.max(1, bitmap.height);
      let sx = 0, sy = 0, sw = bitmap.width, sh = bitmap.height;
      if (srcRatio > targetRatio) {
        sw = Math.round(bitmap.height * targetRatio);
        sx = Math.floor((bitmap.width - sw) / 2);
      } else {
        sh = Math.round(bitmap.width / targetRatio);
        sy = Math.floor((bitmap.height - sh) / 2);
      }
      const outW = Math.min(1200, Math.max(600, sw));
      const outH = Math.round(outW / targetRatio);
      const canvas = document.createElement('canvas');
      canvas.width = outW;
      canvas.height = outH;
      const ctx = canvas.getContext('2d');
      if (!ctx) return file;
      ctx.drawImage(bitmap, sx, sy, sw, sh, 0, 0, outW, outH);
      const blob = await new Promise(resolve => canvas.toBlob(resolve, 'image/webp', 0.86))
        || await new Promise(resolve => canvas.toBlob(resolve, 'image/jpeg', 0.9));
      if (blob && blob.size > 0 && blob.size < file.size) {
        return new File([blob], blob.type === 'image/webp' ? 'cover.webp' : 'cover.jpg', { type: blob.type });
      }
    } finally {
      bitmap.close?.();
    }
  } catch {}
  return file;
}

function setCoverControlsBusy(busy) {
  coverBusy = busy;
  if (savedProfile) renderCoverAndAccentControls(savedProfile, false);
}

async function uploadCoverFile(file) {
  if (!file || !savedProfile || !savedProfile.is_vip || coverBusy) return;
  const notice = $('coverNotice');
  if (file.size > AVATAR_MAX_BYTES) {
    notice.textContent = window.__t ? window.__t('js.cover_max_size', 'Kapak görseli en fazla 5 MB olabilir.') : 'Kapak görseli en fazla 5 MB olabilir.';
    notice.dataset.state = 'error';
    return;
  }
  if (file.type && !/^image\/(jpeg|png|webp|gif)$/i.test(file.type)) {
    notice.textContent = window.__t ? window.__t('js.only_jpg_png_webp_or_gif', 'Yalnızca JPG, PNG, WebP veya GIF görselleri yüklenebilir.') : 'Yalnızca JPG, PNG, WebP veya GIF görselleri yüklenebilir.';
    notice.dataset.state = 'error';
    return;
  }
  const version = profileVersion, auth = authVersion;
  setCoverControlsBusy(true);
  notice.textContent = window.__t ? window.__t('js.uploading_cover', 'Kapak görseli yükleniyor…') : 'Kapak görseli yükleniyor…';
  notice.dataset.state = '';
  try {
    const uploadFile = await prepareCoverUpload(file);
    const formData = new FormData();
    formData.append('cover', uploadFile, uploadFile.name || 'cover.webp');
    const response = await fetch('api/profile/cover', { method: 'POST', body: formData });
    const result = await AkisCommon.parseJsonSafe(response);
    if (!response.ok) {
      if (response.status === 401) { location.href = './?auth=1'; return; }
      throw new Error(result.error || (window.__t ? window.__t('js.could_not_upload_cover', 'Kapak görseli yüklenemedi.') : 'Kapak görseli yüklenemedi.'));
    }
    if (version !== profileVersion || auth !== authVersion) return;
    if (result.profile) renderProfile(result.profile, 'cover');
    notice.textContent = window.__t ? window.__t('js.cover_updated', 'Kapak görselin güncellendi.') : 'Kapak görselin güncellendi.';
    notice.dataset.state = 'saved';
  } catch (error) {
    if (version === profileVersion && auth === authVersion) {
      notice.textContent = error.message || (window.__t ? window.__t('js.could_not_upload_cover', 'Kapak görseli yüklenemedi.') : 'Kapak görseli yüklenemedi.');
      notice.dataset.state = 'error';
    }
  } finally {
    if (version === profileVersion && auth === authVersion) setCoverControlsBusy(false);
    if ($('coverInput')) $('coverInput').value = '';
  }
}

async function removeCover() {
  if (!savedProfile || coverBusy) return;
  const notice = $('coverNotice');
  const version = profileVersion, auth = authVersion;
  setCoverControlsBusy(true);
  notice.textContent = window.__t ? window.__t('js.removing_cover', 'Kapak görseli kaldırılıyor…') : 'Kapak görseli kaldırılıyor…';
  notice.dataset.state = '';
  try {
    const response = await fetch('api/profile/cover', { method: 'DELETE' });
    const result = await AkisCommon.parseJsonSafe(response);
    if (!response.ok) {
      if (response.status === 401) { location.href = './?auth=1'; return; }
      throw new Error(result.error || (window.__t ? window.__t('js.could_not_remove_cover', 'Kapak görseli kaldırılamadı.') : 'Kapak görseli kaldırılamadı.'));
    }
    if (version !== profileVersion || auth !== authVersion) return;
    if (result.profile) renderProfile(result.profile, 'cover');
    notice.textContent = window.__t ? window.__t('js.cover_removed', 'Kapak görselin kaldırıldı.') : 'Kapak görselin kaldırıldı.';
    notice.dataset.state = 'saved';
  } catch (error) {
    if (version === profileVersion && auth === authVersion) {
      notice.textContent = error.message || (window.__t ? window.__t('js.could_not_remove_cover', 'Kapak görseli kaldırılamadı.') : 'Kapak görseli kaldırılamadı.');
      notice.dataset.state = 'error';
    }
  } finally {
    if (version === profileVersion && auth === authVersion) setCoverControlsBusy(false);
  }
}

$('coverUploadBtn')?.addEventListener('click', () => { if (!coverBusy && savedProfile?.is_vip) $('coverInput')?.click(); });
$('coverInput')?.addEventListener('change', () => {
  const file = $('coverInput')?.files?.[0];
  if (file) uploadCoverFile(file);
});
$('coverRemoveBtn')?.addEventListener('click', removeCover);
$('profileAccentGroup')?.addEventListener('change', () => {
  if ($('coverPreviewBox')) $('coverPreviewBox').dataset.accent = readFormAccent();
  syncFormState($('profileForm'), $('profileNotice'), 'name', true);
});

async function loadProfile() {
  clearProfile();
  const version = profileVersion, auth = authVersion;
  $('settingsContent').setAttribute('aria-busy', 'true');
  $('settingsNotice').textContent = (window.__t ? window.__t('js.loading_profile', 'Profil yükleniyor…'):'Profil yükleniyor…');
  try {
    const data = await api('profile');
    if (version !== profileVersion || auth !== authVersion) return;
    renderProfile(data.profile);
    $('settingsNotice').textContent = '';
    ensureTabData(currentSettingsTab);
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
      notice.textContent = (window.__t ? window.__t('js.new_passwords_do_not_match', 'Yeni şifreler eşleşmiyor.'):'Yeni şifreler eşleşmiyor.');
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
          profile_accent: readFormAccent(),
          profile_links: readFormSocialLinks(),
        }
      : action === 'email'
        ? {
            action,
            email: $('profileEmail').value,
            current_password: $('emailPassword').value,
            code: $('emailCode').value,
            ...(savedProfile.two_factor_enabled ? { totp_code: ($('emailTotpCode')?.value || '').trim() } : {}),
          }
        : {
            action,
            current_password: $('settingsCurrentPassword').value,
            new_password: $('settingsNewPassword').value,
            ...(savedProfile.two_factor_enabled ? { totp_code: ($('passwordTotpCode')?.value || '').trim() } : {}),
          };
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
        ? (window.__t ? window.__t('js.profile_saved', 'Profilin kaydedildi.'):'Profilin kaydedildi.')
        : action === 'email'
          ? (window.__t ? window.__t('js.your_email_was_updated_other_sessions', 'E-postan güncellendi. Diğer oturumların kapatıldı.'):'E-postan güncellendi. Diğer oturumların kapatıldı.')
          : (window.__t ? window.__t('js.password_changed_other_sessions_were_sig', 'Şifren değiştirildi. Diğer oturumların kapatıldı.'):'Şifren değiştirildi. Diğer oturumların kapatıldı.');
      notice.dataset.state = 'saved';
      if (action !== 'name') {
        loadSessions();
        clearShortcut();
        tabLoaded.baglantilar = false;
        tabLoaded.guvenlik = false;
        ensureTabData(currentSettingsTab);
      }
    } catch (error) {
      if (auth === authVersion && version === profileVersion) {
        notice.textContent = error.message;
        notice.dataset.state = 'error';
      }
    } finally {
      form.querySelectorAll('input, textarea').forEach(input => { input.disabled = false; });
      if (action === 'name' && savedProfile) renderCoverAndAccentControls(savedProfile, false);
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
      notice.textContent = (window.__t ? window.__t('js.save_a_username_above_before_making', 'Profilini herkese açık yapmadan önce yukarıdan bir kullanıcı adı kaydet.'):'Profilini herkese açık yapmadan önce yukarıdan bir kullanıcı adı kaydet.');
      notice.dataset.state = 'error';
    }
    $('profileUsername')?.focus();
    return;
  }
  const auth = authVersion, version = profileVersion;
  document.querySelectorAll('#profileVisibilityGroup input').forEach(el => { el.disabled = true; });
  if (notice) {
    notice.textContent = (window.__t ? window.__t('js.updating', 'Güncelleniyor…'):'Güncelleniyor…');
    notice.dataset.state = '';
  }
  try {
    const data = await api('profile', { action: 'visibility', profile_public: wantPublic });
    if (auth !== authVersion || version !== profileVersion) return;
    renderProfile(data.profile, 'visibility');
    if (notice) {
      notice.textContent = data.profile.profile_public
        ? (window.__t ? window.__t('js.your_profile_is_now_public_at', 'Profilin artık @{username} adresinde herkese açık.', { username: data.profile.username }) : `Profilin artık @${data.profile.username} adresinde herkese açık.`)
        : (window.__t ? window.__t('js.your_profile_is_now_private', 'Profilin gizli duruma alındı.'):'Profilin gizli duruma alındı.');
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
    notice.textContent = (window.__t ? window.__t('js.updating', 'Güncelleniyor…'):'Güncelleniyor…');
    notice.dataset.state = '';
  }
  try {
    const data = await api('profile', { action: 'visibility', public_stats: wantStats });
    if (auth !== authVersion || version !== profileVersion) return;
    renderProfile(data.profile, 'visibility');
    if (notice) {
      notice.textContent = data.profile.public_stats
        ? (window.__t ? window.__t('js.summary_stats_will_be_shown_on', 'Özet istatistikler herkese açık profilinde gösterilecek.'):'Özet istatistikler herkese açık profilinde gösterilecek.')
        : (window.__t ? window.__t('js.summary_stats_hidden_from_your_public', 'Özet istatistikler herkese açık profilinden gizlendi.'):'Özet istatistikler herkese açık profilinden gizlendi.');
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
    button.textContent = (window.__t ? window.__t('js.copied', 'Kopyalandı'):'Kopyalandı');
  } catch {
    button.textContent = (window.__t ? window.__t('js.copy_failed', 'Kopyalanamadı'):'Kopyalanamadı');
  }
  clearTimeout(visibilityCopyTimer);
  visibilityCopyTimer = setTimeout(() => {
    button.textContent = (window.__t ? window.__t('js.copy_link', 'Bağlantıyı kopyala'):'Bağlantıyı kopyala');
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
  notice.textContent = (window.__t ? window.__t('js.sending_verification_code', 'Doğrulama kodu gönderiliyor…'):'Doğrulama kodu gönderiliyor…');
  notice.dataset.state = '';
  try {
    await api('auth/send-code', { email, purpose: 'change-email' });
    if (auth !== authVersion || version !== profileVersion || $('profileEmail').value.trim() !== email) return;
    notice.textContent = (window.__t ? window.__t('js.code_sent_to_your_new_email', 'Kod yeni e-posta adresine gönderildi. Kodu ve mevcut şifreni girip onayla.'):'Kod yeni e-posta adresine gönderildi. Kodu ve mevcut şifreni girip onayla.');
    notice.dataset.state = 'saved';
    $('emailCode').focus();
    let seconds = 60;
    button.textContent = seconds + 's';
    emailCodeCountdown = setInterval(() => {
      seconds--;
      if (seconds <= 0) {
        resetEmailCountdown();
        button.textContent = (window.__t ? window.__t('js.resend_2', 'Tekrar Gönder'):'Tekrar Gönder');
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
AkisCommon.enhanceOtpInputs('#twoFactorCode');
AkisCommon.enhanceOtpInputs('#twoFactorDisableCode');

function closeTwoFactorPanels() {
  twoFactorSecret = '';
  setTwoFactorDisableMode(false);
  if ($('twoFactorSetupBody')) $('twoFactorSetupBody').hidden = true;
  if ($('twoFactorDisableBody')) $('twoFactorDisableBody').hidden = true;
  if ($('twoFactorSetupForm')) $('twoFactorSetupForm').reset();
  if ($('twoFactorDisableForm')) $('twoFactorDisableForm').reset();
  if ($('twoFactorQrWrap')) $('twoFactorQrWrap').replaceChildren();
  if ($('twoFactorSecretCode')) $('twoFactorSecretCode').textContent = (window.__t ? window.__t('js.loading', 'Yükleniyor…'):'Yükleniyor…');
  AkisCommon.syncOtpInputs($('twoFactorSetupForm'));
  AkisCommon.syncOtpInputs($('twoFactorDisableForm'));
  if ($('twoFactorNotice')) { $('twoFactorNotice').textContent = ''; $('twoFactorNotice').dataset.state = ''; }
  if ($('twoFactorDisableNotice')) { $('twoFactorDisableNotice').textContent = ''; $('twoFactorDisableNotice').dataset.state = ''; }
  renderTwoFactor(savedProfile);
}

async function loadTwoFactorSetup() {
  if (!savedProfile || twoFactorBusy) return;
  const notice = $('twoFactorNotice');
  const auth = authVersion, version = profileVersion;
  twoFactorBusy = true;
  twoFactorSecret = '';
  if ($('twoFactorSecretCode')) $('twoFactorSecretCode').textContent = (window.__t ? window.__t('js.generating_key', 'Anahtar oluşturuluyor…'):'Anahtar oluşturuluyor…');
  renderTwoFactor(savedProfile);
  if (notice) { notice.textContent = (window.__t ? window.__t('js.preparing_qr_code', 'QR kod hazırlanıyor…'):'QR kod hazırlanıyor…'); notice.dataset.state = ''; }
  try {
    const res = await api('security/2fa/setup', {});
    if (auth !== authVersion || version !== profileVersion) return;
    twoFactorSecret = res.secret || '';
    renderQrMatrix($('twoFactorQrWrap'), res.qr_matrix);
    if ($('twoFactorSecretCode')) $('twoFactorSecretCode').textContent = res.formatted_secret || twoFactorSecret;
    if (notice) { notice.textContent = ''; notice.dataset.state = ''; }
    $('twoFactorCode')?.focus();
  } catch (error) {
    if (auth === authVersion && version === profileVersion && notice) {
      notice.textContent = error.message;
      notice.dataset.state = 'error';
    }
  } finally {
    twoFactorBusy = false;
    renderTwoFactor(savedProfile);
  }
}

$('twoFactorDisclosureToggle')?.addEventListener('click', () => {
  if (!savedProfile || twoFactorBusy) return;
  if ($('twoFactorCardNotice')) { $('twoFactorCardNotice').textContent = ''; $('twoFactorCardNotice').dataset.state = ''; }
  const enabled = Boolean(savedProfile.two_factor_enabled);
  const body = enabled ? $('twoFactorDisableBody') : $('twoFactorSetupBody');
  const other = enabled ? $('twoFactorSetupBody') : $('twoFactorDisableBody');
  if (other) other.hidden = true;
  if (!body) return;
  const nextOpen = body.hidden;
  body.hidden = !nextOpen;
  if (!nextOpen) {
    closeTwoFactorPanels();
    return;
  }
  setTwoFactorDisableMode(false);
  renderTwoFactor(savedProfile);
  if (enabled) {
    $('twoFactorDisableCode')?.focus();
  } else {
    loadTwoFactorSetup();
  }
});

$('twoFactorSetupCancel')?.addEventListener('click', () => {
  closeTwoFactorPanels();
  $('twoFactorDisclosureToggle')?.focus();
});

$('twoFactorDisableCancel')?.addEventListener('click', () => {
  closeTwoFactorPanels();
  $('twoFactorDisclosureToggle')?.focus();
});

$('twoFactorCode')?.addEventListener('input', () => renderTwoFactor(savedProfile));
$('twoFactorDisableCode')?.addEventListener('input', () => renderTwoFactor(savedProfile));
$('twoFactorRegenerateBtn')?.addEventListener('click', () => loadTwoFactorSetup());

$('twoFactorCopySecretBtn')?.addEventListener('click', async () => {
  if (!twoFactorSecret) return;
  const btn = $('twoFactorCopySecretBtn');
  try {
    await navigator.clipboard.writeText(twoFactorSecret);
    if (btn) btn.textContent = (window.__t ? window.__t('js.copied_2', 'Kopyalandı ✓'):'Kopyalandı ✓');
  } catch {
    if (btn) btn.textContent = (window.__t ? window.__t('js.copy_failed', 'Kopyalanamadı'):'Kopyalanamadı');
  }
  clearTimeout(twoFactorCopyTimer);
  twoFactorCopyTimer = setTimeout(() => { if (btn) btn.textContent = (window.__t ? window.__t('js.copy', 'Kopyala'):'Kopyala'); }, 1800);
});

$('twoFactorSetupForm')?.addEventListener('submit', async event => {
  event.preventDefault();
  if (!savedProfile || twoFactorBusy || !twoFactorSecret) return;
  const code = $('twoFactorCode')?.value.trim() || '';
  const notice = $('twoFactorNotice'), cardNotice = $('twoFactorCardNotice');
  if (!/^\d{6}$/.test(code)) {
    if (notice) { notice.textContent = (window.__t ? window.__t('js.enter_the_6_digit_code_from_2', 'Authenticator uygulamasındaki 6 haneli kodu gir.'):'Authenticator uygulamasındaki 6 haneli kodu gir.'); notice.dataset.state = 'error'; }
    $('twoFactorCode')?.focus();
    return;
  }
  const auth = authVersion, version = profileVersion;
  twoFactorBusy = true;
  renderTwoFactor(savedProfile);
  if (notice) { notice.textContent = (window.__t ? window.__t('js.verifying', 'Doğrulanıyor…'):'Doğrulanıyor…'); notice.dataset.state = ''; }
  try {
    const res = await api('security/2fa', { action: 'enable', code });
    if (auth !== authVersion || version !== profileVersion) return;
    if (res.profile) renderProfile(res.profile, 'security');
    closeTwoFactorPanels();
    if (Array.isArray(res.recovery_codes) && res.recovery_codes.length) {
      showRecoveryCodes(res.recovery_codes);
    }
    loadSecurityOverview(version, auth);
    loadSessions();
    clearShortcut();
    tabLoaded.baglantilar = false;
    if (cardNotice) {
      cardNotice.textContent = res.message || (window.__t ? window.__t('js.authenticator_two_factor_authentication', 'Authenticator iki aşamalı doğrulaması etkinleştirildi.'):'Authenticator iki aşamalı doğrulaması etkinleştirildi.');
      cardNotice.dataset.state = 'saved';
    }
  } catch (error) {
    if (auth === authVersion && version === profileVersion && notice) {
      notice.textContent = error.message;
      notice.dataset.state = 'error';
    }
  } finally {
    twoFactorBusy = false;
    renderTwoFactor(savedProfile);
  }
});

$('twoFactorDisableEmailFallbackBtn')?.addEventListener('click', async () => {
  if (!savedProfile || twoFactorBusy) return;
  const notice = $('twoFactorDisableNotice');
  const auth = authVersion, version = profileVersion;
  twoFactorBusy = true;
  renderTwoFactor(savedProfile);
  if (notice) { notice.textContent = (window.__t ? window.__t('js.sending_disable_code_to_your_email', 'E-postana kapatma kodu gönderiliyor…'):'E-postana kapatma kodu gönderiliyor…'); notice.dataset.state = ''; }
  try {
    await api('auth/send-code', { purpose: '2fa-disable' });
    if (auth !== authVersion || version !== profileVersion) return;
    setTwoFactorDisableMode(true);
    if (notice) {
      notice.textContent = (window.__t ? window.__t('js.a_6_digit_code_was_sent', '6 haneli kod e-postana gönderildi. Kodu aşağıya girip onayla.'):'6 haneli kod e-postana gönderildi. Kodu aşağıya girip onayla.');
      notice.dataset.state = 'saved';
    }
    $('twoFactorDisableCode')?.focus();
  } catch (error) {
    if (auth === authVersion && version === profileVersion && notice) {
      notice.textContent = error.message;
      notice.dataset.state = 'error';
    }
  } finally {
    twoFactorBusy = false;
    renderTwoFactor(savedProfile);
  }
});

$('twoFactorDisableForm')?.addEventListener('submit', async event => {
  event.preventDefault();
  if (!savedProfile || twoFactorBusy) return;
  const code = $('twoFactorDisableCode')?.value.trim() || '';
  const notice = $('twoFactorDisableNotice'), cardNotice = $('twoFactorCardNotice');
  if (!/^\d{6}$/.test(code)) {
    if (notice) { notice.textContent = (window.__t ? window.__t('js.please_enter_the_6_digit_verification', 'Lütfen 6 haneli doğrulama kodunu gir.'):'Lütfen 6 haneli doğrulama kodunu gir.'); notice.dataset.state = 'error'; }
    $('twoFactorDisableCode')?.focus();
    return;
  }
  const auth = authVersion, version = profileVersion;
  twoFactorBusy = true;
  renderTwoFactor(savedProfile);
  if (notice) { notice.textContent = (window.__t ? window.__t('js.signing_out', 'Kapatılıyor…'):'Kapatılıyor…'); notice.dataset.state = ''; }
  try {
    const payload = twoFactorDisableViaEmail
      ? { action: 'disable', email_code: code }
      : { action: 'disable', code };
    const res = await api('security/2fa', payload);
    if (auth !== authVersion || version !== profileVersion) return;
    if (res.profile) renderProfile(res.profile, 'security');
    closeTwoFactorPanels();
    showRecoveryCodes([]);
    if ($('recoveryRegenerateForm')) $('recoveryRegenerateForm').hidden = true;
    loadSecurityOverview(version, auth);
    loadSessions();
    clearShortcut();
    tabLoaded.baglantilar = false;
    if (cardNotice) {
      cardNotice.textContent = res.message || (window.__t ? window.__t('js.authenticator_two_factor_authentication_2', 'Authenticator iki aşamalı doğrulaması devre dışı bırakıldı.'):'Authenticator iki aşamalı doğrulaması devre dışı bırakıldı.');
      cardNotice.dataset.state = 'saved';
    }
  } catch (error) {
    if (auth === authVersion && version === profileVersion && notice) {
      notice.textContent = error.message;
      notice.dataset.state = 'error';
    }
  } finally {
    twoFactorBusy = false;
    renderTwoFactor(savedProfile);
  }
});

AkisCommon.attachPasswordToggles('#initialPasswordForm input[type="password"]', { initiallyDisabled: true });
AkisCommon.enhanceOtpInputs('#recoveryConfirmCode');

function syncInitialPasswordState() {
  const p1 = $('initialNewPassword')?.value || '';
  const p2 = $('initialConfirmPassword')?.value || '';
  const needTotp = Boolean(savedProfile?.two_factor_enabled);
  const totpOk = !needTotp || /^\d{6}$/.test(($('initialPasswordTotpCode')?.value || '').trim());
  const btn = $('initialPasswordSubmit');
  if (btn) btn.disabled = !savedProfile || p1.length < 10 || !p2 || !totpOk;
}
$('initialNewPassword')?.addEventListener('input', syncInitialPasswordState);
$('initialConfirmPassword')?.addEventListener('input', () => {
  $('initialConfirmPassword').removeAttribute('aria-invalid');
  syncInitialPasswordState();
});
$('initialPasswordTotpCode')?.addEventListener('input', syncInitialPasswordState);
$('initialPasswordForm')?.addEventListener('submit', async event => {
  event.preventDefault();
  if (!savedProfile || twoFactorBusy) return;
  const p1 = $('initialNewPassword').value, p2 = $('initialConfirmPassword').value;
  const notice = $('initialPasswordNotice');
  if (p1 !== p2) {
    if (notice) { notice.textContent = (window.__t ? window.__t('js.new_passwords_do_not_match', 'Yeni şifreler eşleşmiyor.'):'Yeni şifreler eşleşmiyor.'); notice.dataset.state = 'error'; }
    $('initialConfirmPassword').setAttribute('aria-invalid', 'true');
    $('initialConfirmPassword').focus();
    return;
  }
  const auth = authVersion, version = profileVersion;
  twoFactorBusy = true;
  if ($('initialPasswordSubmit')) $('initialPasswordSubmit').disabled = true;
  if (notice) { notice.textContent = 'Kaydediliyor…'; notice.dataset.state = ''; }
  try {
    const initPayload = { new_password: p1 };
    if (savedProfile.two_factor_enabled) {
      initPayload.totp_code = ($('initialPasswordTotpCode')?.value || '').trim();
    }
    const res = await api('security/password', initPayload);
    if (auth !== authVersion || version !== profileVersion) return;
    $('initialPasswordForm').reset();
    AkisCommon.resetPasswordToggles($('initialPasswordForm'));
    if (res.profile) renderProfile(res.profile, 'security');
    setDisclosureOpen('passwordDisclosureToggle', false);
    loadSecurityOverview(version, auth);
    loadSessions();
    clearShortcut();
    tabLoaded.baglantilar = false;
    if ($('passwordNotice')) {
      $('passwordNotice').textContent = res.message || (window.__t ? window.__t('js.password_set', 'Şifren tanımlandı.'):'Şifren tanımlandı.');
      $('passwordNotice').dataset.state = 'saved';
    }
    message(res.message || (window.__t ? window.__t('js.password_set', 'Şifren tanımlandı.'):'Şifren tanımlandı.'));
  } catch (error) {
    if (auth === authVersion && version === profileVersion && notice) {
      notice.textContent = error.message;
      notice.dataset.state = 'error';
    }
  } finally {
    twoFactorBusy = false;
    syncInitialPasswordState();
  }
});

$('recoveryRegenerateToggle')?.addEventListener('click', () => {
  const form = $('recoveryRegenerateForm');
  if (!form || !savedProfile?.two_factor_enabled) return;
  form.hidden = !form.hidden;
  if (!form.hidden) {
    form.reset();
    AkisCommon.syncOtpInputs(form);
    if ($('recoveryNotice')) { $('recoveryNotice').textContent = ''; $('recoveryNotice').dataset.state = ''; }
    $('recoveryConfirmCode')?.focus();
  }
  renderTwoFactor(savedProfile);
});

$('recoveryRegenerateCancel')?.addEventListener('click', () => {
  if ($('recoveryRegenerateForm')) {
    $('recoveryRegenerateForm').hidden = true;
    $('recoveryRegenerateForm').reset();
    AkisCommon.syncOtpInputs($('recoveryRegenerateForm'));
  }
  if ($('recoveryNotice')) { $('recoveryNotice').textContent = ''; $('recoveryNotice').dataset.state = ''; }
});

$('recoveryConfirmCode')?.addEventListener('input', () => renderTwoFactor(savedProfile));

$('recoveryRegenerateForm')?.addEventListener('submit', async event => {
  event.preventDefault();
  if (!savedProfile || twoFactorBusy) return;
  const code = $('recoveryConfirmCode')?.value.trim() || '';
  const notice = $('recoveryNotice');
  if (!/^\d{6}$/.test(code)) {
    if (notice) { notice.textContent = (window.__t ? window.__t('js.enter_the_6_digit_code_from_2', 'Authenticator uygulamasındaki 6 haneli kodu gir.'):'Authenticator uygulamasındaki 6 haneli kodu gir.'); notice.dataset.state = 'error'; }
    return;
  }
  const auth = authVersion, version = profileVersion;
  twoFactorBusy = true;
  renderTwoFactor(savedProfile);
  if (notice) { notice.textContent = (window.__t ? window.__t('js.generating_codes', 'Kodlar oluşturuluyor…'):'Kodlar oluşturuluyor…'); notice.dataset.state = ''; }
  try {
    const res = await api('security/2fa/recovery', { code });
    if (auth !== authVersion || version !== profileVersion) return;
    $('recoveryRegenerateForm').hidden = true;
    $('recoveryRegenerateForm').reset();
    AkisCommon.syncOtpInputs($('recoveryRegenerateForm'));
    if (res.profile) renderProfile(res.profile, 'security');
    showRecoveryCodes(res.recovery_codes || []);
    loadSecurityOverview(version, auth);
    if ($('twoFactorCardNotice')) {
      $('twoFactorCardNotice').textContent = res.message || (window.__t ? window.__t('js.new_recovery_codes_generated', 'Yeni kurtarma kodları oluşturuldu.'):'Yeni kurtarma kodları oluşturuldu.');
      $('twoFactorCardNotice').dataset.state = 'saved';
    }
  } catch (error) {
    if (auth === authVersion && version === profileVersion && notice) {
      notice.textContent = error.message;
      notice.dataset.state = 'error';
    }
  } finally {
    twoFactorBusy = false;
    renderTwoFactor(savedProfile);
  }
});

$('recoveryCopyBtn')?.addEventListener('click', async () => {
  if (!lastShownRecoveryCodes.length) return;
  const btn = $('recoveryCopyBtn');
  try {
    await navigator.clipboard.writeText(lastShownRecoveryCodes.join('\n'));
    if (btn) btn.textContent = (window.__t ? window.__t('js.copied_2', 'Kopyalandı ✓'):'Kopyalandı ✓');
  } catch {
    if (btn) btn.textContent = (window.__t ? window.__t('js.copy_failed', 'Kopyalanamadı'):'Kopyalanamadı');
  }
  setTimeout(() => { if (btn) btn.textContent = (window.__t ? window.__t('js.copy_all', 'Tümünü kopyala'):'Tümünü kopyala'); }, 2000);
});

$('recoveryDownloadBtn')?.addEventListener('click', () => {
  if (!lastShownRecoveryCodes.length) return;
  const lt = (k, txt, p) => (window.__t ? window.__t(k, txt, p) : txt);
  const text = lt('js.linkten_authenticator_recovery_codes', 'Linkten Authenticator Kurtarma Kodları') + '\n'
    + lt('js.each_code_can_only_be_used', 'Her kod yalnızca tek bir girişte kullanılabilir:') + '\n\n'
    + lastShownRecoveryCodes.join('\n') + '\n';
  const blob = new Blob([text], { type: 'text/plain;charset=utf-8' });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = 'linkten-kurtarma-kodlari.txt';
  document.body.append(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
});

$('recoveryHideBtn')?.addEventListener('click', () => {
  showRecoveryCodes([]);
});

$('trustedIpsClearAll')?.addEventListener('click', async () => {
  if ($('trustedIpsClearQuestion')?.hidden) {
    $('trustedIpsClearQuestion').hidden = false;
    if ($('trustedIpsClearCancel')) $('trustedIpsClearCancel').hidden = false;
    $('trustedIpsClearAll').textContent = (window.__t ? window.__t('js.yes_clear_all', 'Evet, tümünü temizle'):'Evet, tümünü temizle');
    return;
  }
  $('trustedIpsClearAll').disabled = true;
  try {
    const res = await api('security/trusted-ips/revoke', { ip: 'all' });
    $('trustedIpsClearQuestion').hidden = true;
    if ($('trustedIpsClearCancel')) $('trustedIpsClearCancel').hidden = true;
    $('trustedIpsClearAll').textContent = (window.__t ? window.__t('js.clear_all', 'Tümünü temizle'):'Tümünü temizle');
    securityOverviewData = res;
    renderSecurityOverview(res);
  } catch (e) {
    message(e.message);
  } finally {
    $('trustedIpsClearAll').disabled = false;
  }
});

$('trustedIpsClearCancel')?.addEventListener('click', () => {
  if ($('trustedIpsClearQuestion')) $('trustedIpsClearQuestion').hidden = true;
  if ($('trustedIpsClearCancel')) $('trustedIpsClearCancel').hidden = true;
  if ($('trustedIpsClearAll')) $('trustedIpsClearAll').textContent = (window.__t ? window.__t('js.clear_all', 'Tümünü temizle'):'Tümünü temizle');
});

for (const [id, key] of [['notifySecurityChangesToggle', 'notify_security_changes'], ['notifyNewLoginToggle', 'notify_new_login']]) {
  $(id)?.addEventListener('change', async () => {
    if (!savedProfile) return;
    const el = $(id), notice = $('securityNotifyNotice');
    const auth = authVersion, version = profileVersion;
    const prev = !el.checked;
    el.disabled = true;
    if (notice) { notice.textContent = 'Kaydediliyor…'; notice.dataset.state = ''; }
    try {
      const res = await api('security/notifications', { [key]: el.checked });
      if (auth !== authVersion || version !== profileVersion) return;
      if (res.profile) renderProfile(res.profile, 'security');
      loadSecurityOverview(version, auth);
      if (notice) { notice.textContent = res.message || 'Tercihin kaydedildi.'; notice.dataset.state = 'saved'; }
    } catch (error) {
      if (auth === authVersion && version === profileVersion) {
        el.checked = prev;
        if (notice) { notice.textContent = error.message; notice.dataset.state = 'error'; }
      }
    } finally {
      el.disabled = !savedProfile;
    }
  });
}

function ensureSettingsGoogleScript() {
  if (window.google?.accounts?.oauth2) return Promise.resolve();
  if (securityGoogleScriptPromise) return securityGoogleScriptPromise;
  securityGoogleScriptPromise = new Promise((resolve, reject) => {
    const existing = document.querySelector('script[src="https://accounts.google.com/gsi/client"]');
    if (existing) {
      existing.addEventListener('load', () => resolve(), { once: true });
      existing.addEventListener('error', () => { securityGoogleScriptPromise = null; reject(new Error((window.__t ? window.__t('js.could_not_load_google_service', 'Google servisi yüklenemedi.'):'Google servisi yüklenemedi.'))); }, { once: true });
      return;
    }
    const s = document.createElement('script');
    s.src = 'https://accounts.google.com/gsi/client';
    s.async = true;
    s.defer = true;
    s.onload = () => resolve();
    s.onerror = () => { securityGoogleScriptPromise = null; reject(new Error((window.__t ? window.__t('js.could_not_load_google_service', 'Google servisi yüklenemedi.'):'Google servisi yüklenemedi.'))); };
    document.head.append(s);
  });
  return securityGoogleScriptPromise;
}

$('googleLinkBtn')?.addEventListener('click', async () => {
  if (!savedProfile || twoFactorBusy) return;
  const notice = $('googleLinkNotice'), btn = $('googleLinkBtn');
  if (notice) { notice.textContent = (window.__t ? window.__t('js.preparing_google_prompt', 'Google penceresi hazırlanıyor…'):'Google penceresi hazırlanıyor…'); notice.dataset.state = ''; }
  btn.disabled = true;
  try {
    if (!securityGoogleClientId) {
      const s = await api('session');
      securityGoogleClientId = s.google_client_id || '';
    }
    if (!securityGoogleClientId) throw new Error((window.__t ? window.__t('js.google_linking_is_not_configured_on', 'Google bağlantısı bu sunucuda yapılandırılmamış.'):'Google bağlantısı bu sunucuda yapılandırılmamış.'));
    await ensureSettingsGoogleScript();
    if (!window.google?.accounts?.oauth2) throw new Error((window.__t ? window.__t('js.could_not_start_google_oauth', 'Google OAuth başlatılamadı.'):'Google OAuth başlatılamadı.'));
    securityGoogleTokenClient = google.accounts.oauth2.initTokenClient({
      client_id: securityGoogleClientId,
      scope: 'openid email profile',
      callback: async resp => {
        if (!resp || resp.error || !resp.access_token) {
          btn.disabled = false;
          if (notice) {
            if (resp?.error === 'access_denied') {
              notice.textContent = '';
              notice.dataset.state = '';
            } else {
              notice.textContent = (window.__t ? window.__t('js.could_not_complete_google_linking', 'Google bağlantısı tamamlanamadı.'):'Google bağlantısı tamamlanamadı.');
              notice.dataset.state = 'error';
            }
          }
          return;
        }
        try {
          const res = await api('security/google/link', { access_token: resp.access_token });
          if (res.profile) renderProfile(res.profile, 'security');
          loadSecurityOverview();
          if (notice) { notice.textContent = res.message || (window.__t ? window.__t('js.google_account_linked', 'Google hesabı bağlandı.'):'Google hesabı bağlandı.'); notice.dataset.state = 'saved'; }
        } catch (err) {
          if (notice) { notice.textContent = err.message; notice.dataset.state = 'error'; }
        } finally {
          renderPasswordAndMethods(savedProfile);
        }
      },
      error_callback: err => {
        btn.disabled = false;
        if (!notice) return;
        if (err?.type === 'popup_failed_to_open') {
          notice.textContent = (window.__t ? window.__t('js.browser_blocked_the_popup_allow_popups', 'Tarayıcı açılır pencereyi engelledi. İzin verip tekrar dene.'):'Tarayıcı açılır pencereyi engelledi. İzin verip tekrar dene.');
          notice.dataset.state = 'error';
        } else {
          notice.textContent = '';
          notice.dataset.state = '';
        }
      },
    });
    securityGoogleTokenClient.requestAccessToken({ prompt: 'select_account' });
  } catch (error) {
    btn.disabled = false;
    if (notice) { notice.textContent = error.message; notice.dataset.state = 'error'; }
  }
});

function ensureGoogleUnlinkForm() {
  if ($('googleUnlinkBody')) return $('googleUnlinkBody');
  const card = $('loginMethodsCard');
  const notice = $('googleLinkNotice');
  if (!card) return null;
  const body = document.createElement('div');
  body.id = 'googleUnlinkBody';
  body.className = 'settings-disclosure-body';
  body.hidden = true;

  const form = document.createElement('form');
  form.id = 'googleUnlinkForm';
  form.className = 'settings-form';

  const lbl = document.createElement('label');
  lbl.htmlFor = 'googleUnlinkPassword';
  lbl.textContent = (window.__t ? window.__t('settings.current_password', 'Mevcut şifre') : 'Mevcut şifre');

  const input = document.createElement('input');
  input.id = 'googleUnlinkPassword';
  input.type = 'password';
  input.autocomplete = 'current-password';
  input.maxLength = 128;
  input.required = true;

  const totpWrap = document.createElement('div');
  totpWrap.id = 'googleUnlinkTotpWrap';
  totpWrap.hidden = !savedProfile?.two_factor_enabled;
  const totpLbl = document.createElement('label');
  totpLbl.htmlFor = 'googleUnlinkTotpCode';
  totpLbl.textContent = (window.__t ? window.__t('settings.authenticator_code', 'Authenticator kodu') : 'Authenticator kodu');
  const totpInput = document.createElement('input');
  totpInput.id = 'googleUnlinkTotpCode';
  totpInput.type = 'text';
  totpInput.inputMode = 'numeric';
  totpInput.pattern = '[0-9]{6}';
  totpInput.minLength = 6;
  totpInput.maxLength = 6;
  totpInput.autocomplete = 'one-time-code';
  totpInput.required = Boolean(savedProfile?.two_factor_enabled);
  totpWrap.append(totpLbl, totpInput);

  const actions = document.createElement('div');
  actions.className = 'settings-action';

  const confirmBtn = document.createElement('button');
  confirmBtn.id = 'googleUnlinkConfirmBtn';
  confirmBtn.type = 'submit';
  confirmBtn.className = 'quiet danger-outline';
  confirmBtn.disabled = true;
  confirmBtn.textContent = (window.__t ? window.__t('settings.unlink', 'Bağlantıyı kaldır') : 'Bağlantıyı kaldır');

  const cancelBtn = document.createElement('button');
  cancelBtn.id = 'googleUnlinkCancelBtn';
  cancelBtn.type = 'button';
  cancelBtn.className = 'quiet';
  cancelBtn.textContent = (window.__t ? window.__t('settings.cancel', 'Vazgeç') : 'Vazgeç');

  actions.append(confirmBtn, cancelBtn);
  form.append(lbl, input, totpWrap, actions);
  body.append(form);
  if (notice && notice.parentNode === card) card.insertBefore(body, notice);
  else card.append(body);

  AkisCommon.attachPasswordToggles('#googleUnlinkForm input[type="password"]');

  const syncUnlinkBtn = () => {
    const needTotp = Boolean(savedProfile?.two_factor_enabled);
    const totpOk = !needTotp || /^\d{6}$/.test((totpInput.value || '').trim());
    confirmBtn.disabled = !savedProfile || twoFactorBusy || !input.value || !totpOk;
  };
  input.addEventListener('input', syncUnlinkBtn);
  totpInput.addEventListener('input', syncUnlinkBtn);
  cancelBtn.addEventListener('click', () => {
    body.hidden = true;
    form.reset();
    AkisCommon.resetPasswordToggles(form);
    syncUnlinkBtn();
    $('googleUnlinkBtn')?.focus();
  });

  form.addEventListener('submit', async event => {
    event.preventDefault();
    if (!savedProfile || twoFactorBusy || !input.value) return;
    const unlinkNotice = $('googleLinkNotice'), btn = $('googleUnlinkBtn');
    const pw = input.value;
    const unlinkPayload = { password: pw };
    if (savedProfile.two_factor_enabled) {
      unlinkPayload.totp_code = (totpInput.value || '').trim();
    }
    twoFactorBusy = true;
    confirmBtn.disabled = true;
    if (btn) btn.disabled = true;
    if (unlinkNotice) { unlinkNotice.textContent = (window.__t ? window.__t('js.unlinking', 'Bağlantı kaldırılıyor…') : 'Bağlantı kaldırılıyor…'); unlinkNotice.dataset.state = ''; }
    try {
      const res = await api('security/google/unlink', unlinkPayload);
      form.reset();
      AkisCommon.resetPasswordToggles(form);
      body.hidden = true;
      if (res.profile) renderProfile(res.profile, 'security');
      loadSecurityOverview();
      if (unlinkNotice) { unlinkNotice.textContent = res.message || (window.__t ? window.__t('js.google_account_unlinked', 'Google hesap bağlantısı kaldırıldı.') : 'Google hesap bağlantısı kaldırıldı.'); unlinkNotice.dataset.state = 'saved'; }
    } catch (error) {
      if (unlinkNotice) { unlinkNotice.textContent = error.message; unlinkNotice.dataset.state = 'error'; }
    } finally {
      twoFactorBusy = false;
      syncUnlinkBtn();
      renderPasswordAndMethods(savedProfile);
    }
  });
  return body;
}

$('googleUnlinkBtn')?.addEventListener('click', () => {
  if (!savedProfile || twoFactorBusy) return;
  const body = ensureGoogleUnlinkForm();
  if (!body) return;
  const open = body.hidden;
  body.hidden = !open;
  if ($('googleLinkNotice')) { $('googleLinkNotice').textContent = ''; $('googleLinkNotice').dataset.state = ''; }
  if (open) {
    $('googleUnlinkForm')?.reset();
    AkisCommon.resetPasswordToggles($('googleUnlinkForm'));
    if ($('googleUnlinkConfirmBtn')) $('googleUnlinkConfirmBtn').disabled = true;
    $('googleUnlinkPassword')?.focus();
  }
});

$('lockdownDisclosureToggle')?.addEventListener('click', () => {
  const body = $('lockdownBody'), btn = $('lockdownDisclosureToggle');
  if (!body || !btn) return;
  const open = body.hidden;
  body.hidden = !open;
  btn.setAttribute('aria-expanded', String(open));
  if (open) $('lockdownCancelBtn')?.focus();
});

$('lockdownCancelBtn')?.addEventListener('click', () => {
  if ($('lockdownBody')) $('lockdownBody').hidden = true;
  $('lockdownDisclosureToggle')?.setAttribute('aria-expanded', 'false');
  $('lockdownDisclosureToggle')?.focus();
});

$('lockdownConfirmBtn')?.addEventListener('click', async () => {
  const notice = $('lockdownNotice'), btn = $('lockdownConfirmBtn');
  btn.disabled = true;
  if (notice) { notice.textContent = (window.__t ? window.__t('js.resetting_all_access', 'Tüm erişimler sıfırlanıyor…'):'Tüm erişimler sıfırlanıyor…'); notice.dataset.state = ''; }
  try {
    await api('security/lockdown', {});
    if (notice) { notice.textContent = (window.__t ? window.__t('js.done_redirecting_to_sign_in', 'Tamamlandı. Giriş ekranına yönlendiriliyorsun…'):'Tamamlandı. Giriş ekranına yönlendiriliyorsun…'); notice.dataset.state = 'saved'; }
    setTimeout(() => { location.href = './?auth=1'; }, 700);
  } catch (error) {
    btn.disabled = false;
    if (notice) { notice.textContent = error.message; notice.dataset.state = 'error'; }
  }
});

function setShortcutTokenVisible(visible) {
  const input = $('shortcutToken'), reveal = $('shortcutReveal');
  if (!input) return;
  input.type = visible ? 'text' : 'password';
  if (reveal) {
    reveal.textContent = visible ? (window.__t ? window.__t('js.hide', 'Gizle'):'Gizle') : (window.__t ? window.__t('js.show', 'Göster'):'Göster');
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
  copyBtn.textContent = (window.__t ? window.__t('js.copy_key', 'Anahtarı kopyala'):'Anahtarı kopyala');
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
  if (navigator.clipboard?.writeText) {
    try { await navigator.clipboard.writeText(value); return true; } catch {}
  }
  if (execCopySync(value)) return true;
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
  $('shortcutStatus').textContent = (window.__t ? window.__t('js.checking', 'Kontrol ediliyor…'):'Kontrol ediliyor…');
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
  if (desc) {
    const baseDesc = opt.dataset.desc ? (window.__t ? window.__t('settings.sc_desc_' + opt.value, opt.dataset.desc) : opt.dataset.desc) : '';
    const extraDesc = window.__t ? window.__t('js.updates_without_reinstalling_the_shortcu', ' Yeniden kurulum gerekmeden güncellenir.') : ' Yeniden kurulum gerekmeden güncellenir.';
    desc.textContent = baseDesc + extraDesc;
  }
  if (menu) {
    for (const item of menu.querySelectorAll('.shortcut-mode-option')) {
      const active = item.dataset.value === opt.value;
      item.setAttribute('aria-selected', String(active));
      item.classList.toggle('is-selected', active);
    }
  }
}

function refreshShortcutModeMenuLabels() {
  const select = $('shortcutModeSelect');
  const menu = $('shortcutModeMenu');
  if (!select || !menu) return;
  for (const item of menu.querySelectorAll('.shortcut-mode-option')) {
    const opt = Array.from(select.options).find(o => o.value === item.dataset.value);
    if (!opt) continue;
    const strong = item.querySelector('strong');
    const small = item.querySelector('small');
    if (strong) strong.textContent = opt.textContent;
    if (small) {
      small.textContent = opt.dataset.desc
        ? (window.__t ? window.__t('settings.sc_desc_' + opt.value, opt.dataset.desc) : opt.dataset.desc)
        : '';
    }
  }
  syncShortcutModeUI(savedShortcutMode);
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
    item.querySelector('small').textContent = opt.dataset.desc
      ? (window.__t ? window.__t('settings.sc_desc_' + opt.value, opt.dataset.desc) : opt.dataset.desc)
      : '';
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
    if (hint) { hint.textContent = (window.__t ? window.__t('js.shortcut_download_mode_updated', 'iPhone indirme modu güncellendi.'):'iPhone indirme modu güncellendi.'); hint.dataset.state = 'saved'; }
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
  $('shortcutStatus').textContent = data.enabled ? 'Etkin' : (window.__t ? window.__t('js.not_set_up', 'Kurulmadı'):'Kurulmadı');
  $('shortcutStatus').dataset.state = data.enabled ? 'active' : 'idle';
  $('shortcutCreate').textContent = data.enabled ? (window.__t ? window.__t('js.generate_new_key', 'Yeni anahtar oluştur'):'Yeni anahtar oluştur') : (window.__t ? window.__t('js.enable_link', 'Bağlantıyı etkinleştir'):'Bağlantıyı etkinleştir');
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
      ? (window.__t ? window.__t('js.a_new_key_will_revoke_your', 'Yeni anahtar mevcut iPhone bağlantısının erişimini kapatacak. Yeni anahtarı iPhone için Linkten’e eklemen gerekir.'):'Yeni anahtar mevcut iPhone bağlantısının erişimini kapatacak. Yeni anahtarı iPhone için Linkten’e eklemen gerekir.')
      : (window.__t ? window.__t('js.your_shortcut_will_no_longer_be', 'iPhone için Linkten bu anahtarla artık indirme yapamayacak. Erişimi kapatmak istiyor musun?'):'iPhone için Linkten bu anahtarla artık indirme yapamayacak. Erişimi kapatmak istiyor musun?');
    $('shortcutConfirmAction').textContent = action === 'create' ? (window.__t ? window.__t('js.generate_new_key', 'Yeni anahtar oluştur'):'Yeni anahtar oluştur') : (window.__t ? window.__t('js.revoke_access', 'Erişimi kapat'):'Erişimi kapat');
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
  $('shortcutNotice').textContent = (window.__t ? window.__t('js.processing', 'İşleniyor…'):'İşleniyor…');
  $('shortcutNotice').dataset.state = '';
  try {
    const data = await api('shortcut-key', { action });
    if (version !== profileVersion || auth !== authVersion) return;
    renderShortcut(data);
    if (data.token) syncShortcutSecret(data.token);
    $('shortcutNotice').textContent = action === 'create'
      ? (window.__t ? window.__t('js.key_is_shown_only_once_any', 'Anahtar yalnızca bu kez gösterilir. Önceki anahtar varsa iptal edildi.'):'Anahtar yalnızca bu kez gösterilir. Önceki anahtar varsa iptal edildi.')
      : (window.__t ? window.__t('js.shortcut_access_revoked', 'iPhone için Linkten erişimi kapatıldı.'):'iPhone için Linkten erişimi kapatıldı.');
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
    btn.textContent = (window.__t ? window.__t('js.key_copied', 'Anahtar kopyalandı ✓'):'Anahtar kopyalandı ✓');
    notice.textContent = (window.__t ? window.__t('js.key_copied_to_clipboard_add_it', 'Anahtar panoya kopyalandı. Yalnızca kendi iPhone için Linkten kurulumuna ekle.'):'Anahtar panoya kopyalandı. Yalnızca kendi iPhone için Linkten kurulumuna ekle.');
    notice.dataset.state = 'saved';
    shortcutCopyTimer = setTimeout(() => { if (btn) btn.textContent = (window.__t ? window.__t('js.copy_key', 'Anahtarı kopyala'):'Anahtarı kopyala'); }, 2400);
    return;
  }
  notice.textContent = (window.__t ? window.__t('js.could_not_copy_automatically_the_key', 'Otomatik kopyalanamadı; anahtar görünür yapıldı ve seçildi, Kopyala’ya dokun.'):'Otomatik kopyalanamadı; anahtar görünür yapıldı ve seçildi, Kopyala’ya dokun.');
  notice.dataset.state = 'error';
});

function parseSessionDevice(rawDevice, clientType) {
  const ua = String(rawDevice || '');
  const low = ua.toLowerCase();
  let os = '';
  let kind = clientType === 'extension' ? 'extension' : 'desktop';
  if (/iphone/.test(low)) { os = 'iPhone'; kind = 'mobile'; }
  else if (/ipad/.test(low)) { os = 'iPad'; kind = 'mobile'; }
  else if (/android/.test(low)) { os = 'Android'; kind = 'mobile'; }
  else if (/windows/.test(low)) { os = 'Windows'; }
  else if (/mac os x|macintosh/.test(low)) { os = 'Mac'; }
  else if (/linux|x11/.test(low)) { os = 'Linux'; }

  let browser = '';
  if (/edg\//.test(low)) browser = 'Edge';
  else if (/opr\/|opera/.test(low)) browser = 'Opera';
  else if (/samsungbrowser\//.test(low)) browser = 'Samsung Internet';
  else if (/crios\//.test(low) || (/chrome\//.test(low) && !/edg\//.test(low))) browser = 'Chrome';
  else if (/fxios\/|firefox\//.test(low)) browser = 'Firefox';
  else if (/safari\//.test(low) && !/chrome\/|crios\//.test(low)) browser = 'Safari';

  if (clientType === 'desktop') {
    return { title: os ? `Linkten Desktop · ${os}` : (window.__t ? window.__t('js.linkten_desktop', 'Linkten Masaüstü'):'Linkten Masaüstü'), kind: 'desktop', badge: (window.__t ? window.__t('js.desktop', 'Masaüstü'):'Masaüstü') };
  }
  if (clientType === 'extension') {
    const extTitle = window.__t ? window.__t('js.browser_extension', 'Tarayıcı Eklentisi') : 'Tarayıcı Eklentisi';
    const extBadge = window.__t ? window.__t('js.extension', 'Eklenti') : 'Eklenti';
    return { title: os ? `${extTitle} · ${os}` : extTitle, kind: 'extension', badge: extBadge };
  }
  if (browser && os) return { title: `${browser} · ${os}`, kind, badge: 'Web' };
  if (os) return { title: window.__t ? window.__t('js.os_browser', '{os} Tarayıcı', { os }) : `${os} Tarayıcı`, kind, badge: 'Web' };
  if (browser) return { title: browser, kind, badge: 'Web' };
  if (!ua || ua === 'Önceki oturum' || ua === (window.__t ? window.__t('js.previous_session', 'Önceki oturum'):'Önceki oturum')) return { title: (window.__t ? window.__t('js.web_session', 'Web Oturumu'):'Web Oturumu'), kind: 'desktop', badge: 'Web' };
  return { title: ua.slice(0, 60), kind, badge: 'Web' };
}

function makeDeviceIconSvg(kind) {
  const svgNS = 'http://www.w3.org/2000/svg';
  const svg = document.createElementNS(svgNS, 'svg');
  svg.setAttribute('viewBox', '0 0 24 24');
  svg.setAttribute('aria-hidden', 'true');
  const add = (tag, attrs) => {
    const el = document.createElementNS(svgNS, tag);
    for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v);
    svg.append(el);
  };
  if (kind === 'mobile') {
    add('rect', { x: '6', y: '2', width: '12', height: '20', rx: '2.5' });
    add('line', { x1: '10', y1: '18', x2: '14', y2: '18' });
  } else if (kind === 'extension') {
    add('path', { d: 'M14 6V4a2 2 0 1 0-4 0v2H6a2 2 0 0 0-2 2v4h2a2 2 0 1 1 0 4H4v4a2 2 0 0 0 2 2h4v-2a2 2 0 1 1 4 0v2h4a2 2 0 0 0 2-2v-4h-2a2 2 0 1 1 0-4h2V8a2 2 0 0 0-2-2h-4Z' });
  } else {
    add('rect', { x: '3', y: '4', width: '18', height: '12', rx: '2' });
    add('path', { d: 'M8 20h8M12 16v4' });
  }
  return svg;
}

function fmtRelativeSessionTime(ts) {
  if (!ts) return '';
  const nowSec = Math.floor(Date.now() / 1000);
  const diff = Math.max(0, nowSec - Math.floor(ts));
  if (diff < 90) return (window.__t ? window.__t('js.active_just_now', 'Az önce aktifti'):'Az önce aktifti');
  if (diff < 3600) {
    const mins = Math.floor(diff / 60);
    return window.__t ? window.__t('js.minsm_ago', '{mins} dk önce', { mins }) : `${mins} dk önce`;
  }
  const d = new Date(ts * 1000);
  const nowDate = new Date();
  const hhmm = new Intl.DateTimeFormat((window.LinktenI18n?.getLocale?.()||'tr-TR'), { hour: '2-digit', minute: '2-digit' }).format(d);
  if (d.toDateString() === nowDate.toDateString()) return window.__t ? window.__t('js.today_time', 'Bugün {time}', { time: hhmm }) : `Bugün ${hhmm}`;
  const yest = new Date(nowDate);
  yest.setDate(yest.getDate() - 1);
  if (d.toDateString() === yest.toDateString()) return window.__t ? window.__t('js.yesterday_time', 'Dün {time}', { time: hhmm }) : `Dün ${hhmm}`;
  return fmtSecTime(ts);
}

let sessionsVersion = 0;
async function loadSessions() {
  const version = ++sessionsVersion, auth = authVersion;
  $('sessionsNotice').textContent = (window.__t ? window.__t('js.loading', 'Yükleniyor…'):'Yükleniyor…');
  $('sessionsList').replaceChildren();
  try {
    const data = await api('sessions');
    if (version !== sessionsVersion || auth !== authVersion) return;
    const sorted = [...data.items].sort((a, b) => {
      if (Boolean(a.current) !== Boolean(b.current)) return a.current ? -1 : 1;
      return Number(b.last_seen || b.created || 0) - Number(a.last_seen || a.created || 0);
    });

    // Group repeated logins from the exact same browser/device (+ IP if present) into one device row
    const groups = [];
    const byKey = new Map();
    for (const item of sorted) {
      const info = parseSessionDevice(item.device, item.client_type);
      const key = `${info.title}|${info.badge}|${item.ip || ''}`;
      let grp = byKey.get(key);
      if (!grp) {
        grp = { key, info, items: [], currentItem: null, ip: item.ip || '', latestSeen: 0, earliestCreated: Infinity };
        byKey.set(key, grp);
        groups.push(grp);
      }
      grp.items.push(item);
      if (item.current) grp.currentItem = item;
      const seen = Number(item.last_seen || item.created || 0);
      const created = Number(item.created || 0);
      if (seen > grp.latestSeen) grp.latestSeen = seen;
      if (created && created < grp.earliestCreated) grp.earliestCreated = created;
    }

    for (const grp of groups) {
      const isCurrent = Boolean(grp.currentItem);
      const staleIds = grp.items.filter(x => !x.current).map(x => x.id);
      const row = document.createElement('article');
      row.className = 'history-row session-item';

      const left = document.createElement('div');
      left.className = 'session-left';
      const iconBox = document.createElement('div');
      iconBox.className = 'session-device-icon';
      iconBox.append(makeDeviceIconSvg(grp.info.kind));

      const copy = document.createElement('div');
      copy.className = 'history-copy';
      const head = document.createElement('div');
      head.className = 'session-title-row';
      const title = document.createElement('h4');
      title.textContent = grp.info.title;
      if (grp.items[0]?.device) title.title = grp.items[0].device;
      head.append(title);
      if (isCurrent) {
        const badge = document.createElement('span');
        badge.className = 'status-pill';
        badge.dataset.state = 'active';
        badge.textContent = (window.__t ? window.__t('js.this_device', 'Bu cihaz'):'Bu cihaz');
        head.append(badge);
      } else {
        const cBadge = document.createElement('span');
        cBadge.className = 'client-pill';
        cBadge.textContent = grp.info.badge;
        head.append(cBadge);
      }
      if (!isCurrent && grp.items.length > 1) {
        const countPill = document.createElement('span');
        countPill.className = 'client-pill';
        countPill.textContent = `${grp.items.length} oturum`;
        head.append(countPill);
      }

      const date = document.createElement('p');
      date.className = 'hint';
      const metaParts = [];
      if (isCurrent) {
        metaParts.push((window.__t ? window.__t('js.currently_active', 'Şu an aktif'):'Şu an aktif'));
        if (staleIds.length > 0) metaParts.push(window.__t ? window.__t('js.count_older_tab_session_record_s', '{count} eski sekme/oturum kaydı', { count: staleIds.length }) : `${staleIds.length} eski sekme/oturum kaydı`);
      } else if (grp.latestSeen) {
        const lastAct = window.__t ? window.__t('js.last_active', 'Son etkinlik: ') : 'Son etkinlik: ';
        metaParts.push(lastAct + fmtRelativeSessionTime(grp.latestSeen));
      }
      if (grp.ip) metaParts.push('IP: ' + grp.ip);
      date.textContent = metaParts.join(' · ');
      copy.append(head, date);
      left.append(iconBox, copy);

      const actions = document.createElement('div');
      actions.className = 'session-footer-actions';
      if (isCurrent && staleIds.length > 0) {
        const cleanBtn = document.createElement('button');
        cleanBtn.type = 'button';
        cleanBtn.className = 'quiet';
        cleanBtn.textContent = `Eskileri temizle (${staleIds.length})`;
        cleanBtn.addEventListener('click', async () => {
          cleanBtn.disabled = true;
          try {
            await api('sessions/revoke', { ids: staleIds });
            await loadSessions();
          } catch (e) {
            message(e.message);
            cleanBtn.disabled = false;
          }
        });
        actions.append(cleanBtn);
      }

      const button = document.createElement('button');
      button.type = 'button';
      button.className = 'quiet';
      button.textContent = isCurrent ? (window.__t ? window.__t('js.sign_out', 'Çıkış yap'):'Çıkış yap') : (window.__t ? window.__t('js.close', 'Kapat'):'Kapat');
      button.setAttribute('aria-label', grp.info.title + ' · ' + (isCurrent ? (window.__t ? window.__t('js.sign_out_of_this_session', 'Bu oturumdan çıkış yap'):'Bu oturumdan çıkış yap') : (window.__t ? window.__t('js.sign_out_all_device_sessions', 'Tüm cihaz oturumlarını kapat'):'Tüm cihaz oturumlarını kapat')));
      button.addEventListener('click', async () => {
        button.disabled = true;
        try {
          const payload = isCurrent
            ? { id: grp.currentItem.id }
            : (grp.items.length > 1 ? { ids: grp.items.map(x => x.id) } : { id: grp.items[0].id });
          const result = await api('sessions/revoke', payload);
          if (result.logged_out) location.href = './';
          else await loadSessions();
        } catch (e) {
          message(e.message);
          button.disabled = false;
        }
      });
      actions.append(button);
      row.append(left, actions);
      $('sessionsList').append(row);
    }
    $('sessionsNotice').textContent = groups.length + ' cihaz';
  } catch (e) {
    if (auth === authVersion) $('sessionsNotice').textContent = e.message;
  }
}

function resetSessionConfirmation() {
  $('logoutAllQuestion').hidden = true;
  $('logoutAllCancel').hidden = true;
  $('logoutAll').textContent = (window.__t ? window.__t('js.sign_out_all', 'Tümünden çık'):'Tümünden çık');
}
$('logoutAllCancel').addEventListener('click', () => { resetSessionConfirmation(); $('logoutAll').focus(); });
$('logoutAll').addEventListener('click', async () => {
  if ($('logoutAllQuestion').hidden) {
    $('logoutAllQuestion').hidden = false;
    $('logoutAllCancel').hidden = false;
    $('logoutAll').textContent = (window.__t ? window.__t('js.yes_sign_out_all', 'Evet, tümünden çık'):'Evet, tümünden çık');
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
  if (!val) return false;
  const locale = window.LinktenI18n?.getLocale?.() || 'tr-TR';
  const upLocale = val.toLocaleUpperCase(locale);
  const upAscii = val.toUpperCase();
  const upTr = val.toLocaleUpperCase('tr-TR');
  const accepted = new Set(['SİL', 'SIL', 'DELETE', 'LÖSCHEN', 'ELIMINAR', 'SUPPRIMER', 'EXCLUIR']);
  const jsDel = (window.__t?.('js.delete', 'SİL') || '').trim();
  const setDel = (window.__t?.('settings.delete', 'SİL') || '').trim();
  if (jsDel) { accepted.add(jsDel.toLocaleUpperCase(locale)); accepted.add(jsDel.toUpperCase()); }
  if (setDel) { accepted.add(setDel.toLocaleUpperCase(locale)); accepted.add(setDel.toUpperCase()); }
  return accepted.has(upLocale) || accepted.has(upAscii) || accepted.has(upTr);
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
  notice.textContent = (window.__t ? window.__t('js.preparing_your_data', 'Verilerin hazırlanıyor…'):'Verilerin hazırlanıyor…');
  notice.dataset.state = '';
  try {
    const response = await fetch('api/account/export', { headers: { Accept: 'application/json' } });
    if (response.status === 401) { location.href = './?auth=1'; return; }
    if (!response.ok) {
      const result = await AkisCommon.parseJsonSafe(response);
      throw new Error(result.error || (window.__t ? window.__t('js.could_not_export_data_try_again', 'Veriler indirilemedi. Tekrar dene.'):'Veriler indirilemedi. Tekrar dene.'));
    }
    const blob = await response.blob();
    const disposition = response.headers.get('Content-Disposition') || '';
    const match = /filename="([^"]+)"/.exec(disposition);
    const url = URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download = match ? match[1] : 'linkten-verilerim.json';
    document.body.append(link);
    link.click();
    link.remove();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
    notice.textContent = (window.__t ? window.__t('js.your_data_downloaded', 'Verilerin indirildi.') : 'Verilerin indirildi.');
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
  notice.textContent = (window.__t ? window.__t('js.deleting_your_account', 'Hesabın siliniyor…'):'Hesabın siliniyor…');
  notice.dataset.state = '';
  try {
    await api('account/delete', { password: $('deletePassword').value, confirm: 'SIL' });
    message((window.__t ? window.__t('js.your_account_was_deleted_redirecting', 'Hesabın silindi. Yönlendiriliyorsun…'):'Hesabın silindi. Yönlendiriliyorsun…'));
    notice.textContent = (window.__t ? window.__t('js.your_account_was_deleted', 'Hesabın silindi.'):'Hesabın silindi.');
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
function formatSubDate(ts) {
  if (!ts) return '—';
  const loc = window.LinktenI18n?.getLocale?.() || 'tr-TR';
  return new Intl.DateTimeFormat(loc, { dateStyle: 'long' }).format(new Date(ts * 1000));
}
function formatSubDateTime(dt) {
  const loc = window.LinktenI18n?.getLocale?.() || 'tr-TR';
  return new Intl.DateTimeFormat(loc, { dateStyle: 'medium', timeStyle: 'short' }).format(dt);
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
      ? (window.__t ? window.__t('js.custom_plan', 'Özel tanımlı'):'Özel tanımlı')
      : isCanceling
        ? (window.__t ? window.__t('js.ends_at_period_end', 'Dönem sonunda bitecek'):'Dönem sonunda bitecek')
        : (sub.status_label || (window.__t ? window.__t('js.active', 'Aktif'):'Aktif'));
  }
  if ($('subHeroDesc')) {
    if (isAdmin) {
      $('subHeroDesc').textContent = (window.__t ? window.__t('js.an_administrator_granted_lifetime_linkte', 'Hesabına yönetici tarafından süresiz Linkten+ erişimi tanımlanmış.'):'Hesabına yönetici tarafından süresiz Linkten+ erişimi tanımlanmış.');
    } else if (isPlus && isCanceling) {
      $('subHeroDesc').textContent = (window.__t ? window.__t('js.your_linkten_plus_benefits_will_continue', 'Mevcut dönemin sonuna kadar Linkten+ ayrıcalıkların devam edecek.'):'Mevcut dönemin sonuna kadar Linkten+ ayrıcalıkların devam edecek.');
    } else if (isPlus) {
      $('subHeroDesc').textContent = (window.__t ? window.__t('js.higher_fair_use_quotas_and_the', 'Genişletilmiş adil kullanım kotaları ve Linkten+ deneyimi hesabında aktif.'):'Genişletilmiş adil kullanım kotaları ve Linkten+ deneyimi hesabında aktif.');
    } else {
      $('subHeroDesc').textContent = document.documentElement.lang.startsWith('tr')
        ? 'Linkten+ ile aynı anda daha çok dosya hazırla. Saatlik işlem ve geçici depolama sınırların da yükselir. Ücretsiz.'
        : 'Prepare more files at once with Linkten+. Get higher hourly and temporary storage limits for free.';
    }
  }
  if ($('subPriceDisplay')) $('subPriceDisplay').textContent = isPlus && !isAdmin ? '₺0 / ay' : (window.__t ? window.__t('js.free', 'Ücretsiz'):'Ücretsiz');
  if ($('subPriceNote')) {
    $('subPriceNote').textContent = isAdmin
      ? (window.__t ? window.__t('js.lifetime_access', 'Süresiz erişim'):'Süresiz erişim')
      : isPlus
        ? (window.__t ? window.__t('js.free_period_no_card_required', 'Ücretsiz dönem · Kart gerekmez'):'Ücretsiz dönem · Kart gerekmez')
        : (window.__t ? window.__t('js.no_payment_info_required', 'Ödeme bilgisi gerekmez'):'Ödeme bilgisi gerekmez');
  }

  const meta = $('subPeriodMeta');
  if (meta) {
    if (isPlus && !isAdmin && sub.current_period_end) {
      meta.hidden = false;
      if ($('subPeriodLabel')) $('subPeriodLabel').textContent = isCanceling ? (window.__t ? window.__t('js.linkten_plus_end_date', 'Linkten+ bitiş tarihi'):'Linkten+ bitiş tarihi') : (window.__t ? window.__t('js.next_renewal', 'Sonraki yenileme'):'Sonraki yenileme');
      if ($('subPeriodValue')) $('subPeriodValue').textContent = formatSubDate(sub.current_period_end);
      if ($('subBillingValue')) {
        $('subBillingValue').textContent = isCanceling
          ? (window.__t ? window.__t('js.switches_to_linkten_free_at_period', 'Dönem sonunda Linkten Free’ye geçer'):'Dönem sonunda Linkten Free’ye geçer')
          : (window.__t ? window.__t('js.monthly_free_renewal', 'Aylık ücretsiz yenileme'):'Aylık ücretsiz yenileme');
      }
    } else if (isAdmin) {
      meta.hidden = false;
      if ($('subPeriodLabel')) $('subPeriodLabel').textContent = (window.__t ? window.__t('js.plan_type', 'Plan türü'):'Plan türü');
      if ($('subPeriodValue')) $('subPeriodValue').textContent = (window.__t ? window.__t('js.admin_granted', 'Yönetici tanımlı'):'Yönetici tanımlı');
      if ($('subBillingValue')) $('subBillingValue').textContent = (window.__t ? window.__t('js.lifetime', 'Süresiz'):'Süresiz');
    } else {
      meta.hidden = true;
    }
  }

  const banner = $('subCancelingBanner');
  if (banner) {
    if (isPlus && isCanceling && sub.current_period_end) {
      const endDate = formatSubDate(sub.current_period_end);
      $('subCancelingText').textContent = window.__t ? window.__t('js.your_linkten_plus_benefits_will_continue_2', '{date} tarihine kadar Linkten+ ayrıcalıkların sürecek, ardından hesabın otomatik olarak Linkten Free planına geçecek.', { date: endDate })
        : `${endDate} tarihine kadar Linkten+ ayrıcalıkların sürecek, ardından hesabın otomatik olarak Linkten Free planına geçecek.`;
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
  const unlLabel = window.__t ? window.__t('js.unlimited', 'Sınırsız') : 'Sınırsız';
  if ($('subUsagePending')) {
    $('subUsagePending').textContent = unlimited
      ? `${usage.pending || 0} · ${unlLabel}`
      : `${usage.pending || 0} / ${usage.pending_limit || 4}`;
  }
  setSubBar('subBarPending', unlimited ? 1 : (usage.pending || 0) / (usage.pending_limit || 1), isPlus);

  if ($('subUsageHourly')) {
    $('subUsageHourly').textContent = unlimited
      ? `${usage.hourly_used || 0} · ${unlLabel}`
      : `${usage.hourly_used || 0} / ${usage.hourly_limit || 60}`;
  }
  setSubBar('subBarHourly', unlimited ? 1 : (usage.hourly_used || 0) / (usage.hourly_limit || 1), isPlus);

  if ($('subUsageDisk')) {
    const usedText = AkisCommon.formatBytes(usage.disk_bytes || 0) || '0 MB';
    const limitText = AkisCommon.formatBytes(usage.disk_limit || 0) || '0 MB';
    $('subUsageDisk').textContent = unlimited
      ? `${usedText} · ${unlLabel}`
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
        tag.textContent = (window.__t ? window.__t('js.your_current_plan', 'Mevcut planın'):'Mevcut planın');
        head.append(tag);
      }

      const price = document.createElement('p');
      price.className = 'sub-plan-card-price';
      const priceStrong = document.createElement('strong');
      priceStrong.textContent = isPlusCard ? '₺0 / ay' : '₺0';
      price.append(priceStrong, document.createTextNode(plan.billing_label || (window.__t ? window.__t('js.free', 'Ücretsiz'):'Ücretsiz')));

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
        dt.textContent = ev.created ? formatSubDateTime(new Date(ev.created * 1000)) : '';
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
    $('subNotice').textContent = (window.__t ? window.__t('js.processing', 'İşleniyor…'):'İşleniyor…');
    $('subNotice').dataset.state = '';
  }
  try {
    const data = await api('subscription/' + endpoint, {});
    if (version !== profileVersion || auth !== authVersion) return;
    if ($('subCancelConfirm')) $('subCancelConfirm').hidden = true;
    renderSubscription(data);
    if ($('subNotice')) {
      $('subNotice').textContent = data.message || (window.__t ? window.__t('js.subscription_updated', 'Abonelik güncellendi.'):'Abonelik güncellendi.');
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

window.addEventListener('linkten:lang-change', (event) => {
  refreshShortcutModeMenuLabels();
  syncDeleteState();
  for (const [toggleId, bodyId] of getDisclosures()) {
    const isOpen = $(bodyId) && !$(bodyId).hidden;
    setDisclosureOpen(toggleId, isOpen, false);
  }
  if (!savedProfile) return;
  if (savedProfile.preferences && event?.detail?.preference) {
    savedProfile.preferences.lang = event.detail.preference;
  }
  if (event?.detail?.lang) savedProfile.lang = event.detail.lang;
  renderProfile(savedProfile, 'lang');
  if (typeof loadSessions === 'function') loadSessions();
  if (tabLoaded.abonelik && typeof loadSubscription === 'function') {
    loadSubscription(profileVersion, authVersion, { silent: true });
  }
  if (tabLoaded.guvenlik && typeof loadSecurityOverview === 'function') {
    loadSecurityOverview(profileVersion, authVersion);
  }
  if (tabLoaded.baglantilar && typeof loadShortcut === 'function') {
    loadShortcut(profileVersion, authVersion);
  }
});
