/* Shared UI & network helpers for Linkten pages. */
(() => {
  const KiB = 1024;
  const MiB = 1024 * 1024;
  const GiB = 1024 * 1024 * 1024;
  function formatDecimal(value) {
    if (window.LinktenI18n?.formatNumber) {
      return window.LinktenI18n.formatNumber(value, { maximumFractionDigits: 1 });
    }
    const loc = window.LinktenI18n?.getLocale?.() || 'tr-TR';
    return new Intl.NumberFormat(loc, { maximumFractionDigits: 1 }).format(value);
  }

  async function parseJsonSafe(response) {
    let text = '';
    try {
      text = await response.text();
    } catch {
      text = '';
    }
    if (text) {
      try {
        const parsed = JSON.parse(text);
        if (parsed && typeof parsed === 'object') return parsed;
      } catch {}
    }
    const status = response?.status;
    const lt = (k, txt, p) => (window.__t ? window.__t(k, txt, p) : txt);
    if (status === 413) return { error: lt('js.request_size_is_too_large', 'İstek boyutu çok büyük.') };
    if (status === 429) return { error: lt('js.too_many_requests_sent_please_wait', 'Çok fazla istek gönderildi. Biraz bekleyip tekrar dene.') };
    if (status === 502 || status === 503 || status === 504) {
      return { error: lt('js.the_server_cannot_respond_right_now', 'Sunucu şu an yanıt veremiyor. Birkaç saniye sonra tekrar dene.') };
    }
    return { error: lt('js.received_an_unexpected_response_from_the', 'Sunucudan beklenmeyen bir yanıt alındı. Sayfayı yenileyip tekrar dene.') };
  }

  function formatBytes(bytes, opts = {}) {
    const fallback = opts.fallback ?? '';
    if (bytes === null || bytes === undefined || bytes === '' || typeof bytes === 'boolean') return fallback;
    const value = typeof bytes === 'number' ? bytes : Number(bytes);
    if (!Number.isFinite(value) || value <= 0) return fallback;
    let scaled;
    let unit;
    if (value < MiB) {
      scaled = value / KiB;
      unit = 'KB';
    } else if (value < GiB) {
      scaled = value / MiB;
      unit = 'MB';
    } else {
      scaled = value / GiB;
      unit = 'GB';
    }
    return `${opts.approx ? '≈ ' : ''}${formatDecimal(scaled)} ${unit}`;
  }

  function syncAccountNav(toggle, nav) {
    if (!nav) return;
    const path = location.pathname.replace(/\/+$/, '');
    const onHistory = path.endsWith('/gecmis');
    const onProfile = path.endsWith('/profil');
    const onSettings = path.endsWith('/ayarlar');
    const profileLink = nav.querySelector('#profileNavButton');
    const settingsLink = nav.querySelector('#sessionsButton');
    const subLink = nav.querySelector('#subscriptionNavButton');
    const historyLink = nav.querySelector('#historyButton');
    for (const el of [profileLink, settingsLink, subLink, historyLink]) el?.removeAttribute('aria-current');
    if (onHistory) historyLink?.setAttribute('aria-current', 'page');
    else if (onProfile) profileLink?.setAttribute('aria-current', 'page');
    else if (onSettings && location.hash === '#abonelik') subLink?.setAttribute('aria-current', 'page');
    else if (onSettings) settingsLink?.setAttribute('aria-current', 'page');
  }

  function bindAccountMenu({ toggleId = 'accountMenuToggle', navId = 'accountNav' } = {}) {
    const toggle = document.getElementById(toggleId);
    const nav = document.getElementById(navId);
    const mobile = window.matchMedia('(max-width: 620px)');
    const home = nav?.parentElement;
    let sheet;
    let dismiss;

    function openSheet() {
      if (!sheet) {
        sheet = document.createElement('dialog');
        sheet.className = 'account-sheet';
        sheet.setAttribute('aria-label', nav.getAttribute('aria-label') || toggle.getAttribute('aria-label'));
        dismiss = document.createElement('button');
        dismiss.type = 'button';
        dismiss.className = 'quiet account-sheet-close';
        dismiss.setAttribute('aria-label', document.documentElement.lang.startsWith('tr') ? 'Kapat' : 'Close');
        dismiss.innerHTML = '<svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true"><path d="m6 6 12 12M18 6 6 18"/></svg>';
        dismiss.addEventListener('click', () => close(true));
        sheet.addEventListener('cancel', (event) => { event.preventDefault(); close(true); });
        sheet.addEventListener('click', (event) => { if (event.target === sheet) close(true); });
        document.body.append(sheet);
      }
      nav.querySelector('.account-dropdown-head')?.append(dismiss);
      sheet.append(nav);
      sheet.showModal();
      dismiss.focus();
    }

    function close(restoreFocus = false) {
      if (!toggle || !nav) return;
      toggle.setAttribute('aria-expanded', 'false');
      nav.classList.remove('is-open');
      nav.hidden = true;
      if (sheet?.open) {
        sheet.close();
        dismiss.remove();
        home.append(nav);
      }
      if (restoreFocus) toggle.focus();
    }
    function open() {
      if (!toggle || !nav || toggle.hidden) return;
      syncAccountNav(toggle, nav);
      toggle.setAttribute('aria-expanded', 'true');
      nav.hidden = false;
      nav.classList.add('is-open');
      if (mobile.matches && typeof HTMLDialogElement !== 'undefined' &&
          typeof HTMLDialogElement.prototype.showModal === 'function' && !sheet?.open) openSheet();
    }
    if (!toggle || !nav) return { close, open };
    nav.hidden = true;
    syncAccountNav(toggle, nav);
    window.addEventListener('hashchange', () => syncAccountNav(toggle, nav));
    mobile.addEventListener('change', () => { if (toggle.getAttribute('aria-expanded') === 'true') close(true); });
    toggle.addEventListener('click', () => {
      if (toggle.getAttribute('aria-expanded') === 'true') close();
      else open();
    });
    toggle.addEventListener('keydown', (event) => {
      if (event.key === 'ArrowDown') {
        event.preventDefault();
        open();
        nav.querySelector('.account-dropdown-item')?.focus();
      }
    });
    nav.addEventListener('click', (event) => {
      if (event.target.closest('button,a')) close();
    });
    nav.addEventListener('keydown', (event) => {
      const items = Array.from(nav.querySelectorAll('.account-dropdown-item:not([hidden])'));
      const idx = items.indexOf(document.activeElement);
      if (event.key === 'ArrowDown') {
        event.preventDefault();
        items[(idx + 1) % items.length]?.focus();
      } else if (event.key === 'ArrowUp') {
        event.preventDefault();
        items[(idx - 1 + items.length) % items.length]?.focus();
      } else if (event.key === 'Home') {
        event.preventDefault();
        items[0]?.focus();
      } else if (event.key === 'End') {
        event.preventDefault();
        items[items.length - 1]?.focus();
      }
    });
    document.addEventListener('click', (event) => {
      if (!sheet?.contains(event.target) && !event.target.closest('.account-controls')) close();
    });
    document.addEventListener('keydown', (event) => {
      if (event.key === 'Escape' && toggle.getAttribute('aria-expanded') === 'true') {
        close(true);
        event.preventDefault();
      }
    });
    return { close, open };
  }

  function bindPwaShell({ installId = 'installApp', helpId = 'installHelp', offlineId = 'offlineNotice' } = {}) {
    const installButton = document.getElementById(installId);
    const installHelp = document.getElementById(helpId);
    const offlineNotice = document.getElementById(offlineId);
    let installPrompt = null;
    const standaloneMode = window.matchMedia('(display-mode: standalone)');

    function syncInstallUI() {
      const installed = standaloneMode.matches || navigator.standalone === true;
      if (installButton) installButton.hidden = installed;
      if (installed && installHelp) installHelp.hidden = true;
    }

    window.addEventListener('beforeinstallprompt', (event) => {
      event.preventDefault();
      installPrompt = event;
      syncInstallUI();
    });
    window.addEventListener('appinstalled', () => {
      installPrompt = null;
      if (installButton) installButton.hidden = true;
      if (installHelp) installHelp.hidden = true;
    });
    installButton?.addEventListener('click', async () => {
      if (installPrompt) {
        const prompt = installPrompt;
        installPrompt = null;
        try {
          await prompt.prompt();
          await prompt.userChoice;
        } catch {}
        syncInstallUI();
        return;
      }
      if (!installHelp) return;
      installHelp.hidden = !installHelp.hidden;
      if (!installHelp.hidden) {
        const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
        installHelp.scrollIntoView({ block: 'nearest', behavior: reduced ? 'instant' : 'smooth' });
      }
    });

    function syncOffline() {
      if (offlineNotice) offlineNotice.hidden = navigator.onLine;
    }
    window.addEventListener('online', syncOffline);
    window.addEventListener('offline', syncOffline);
    standaloneMode.addEventListener('change', syncInstallUI);
    window.addEventListener('pageshow', syncInstallUI);
    syncInstallUI();
    syncOffline();

    if ('serviceWorker' in navigator && window.isSecureContext) {
      navigator.serviceWorker.register('sw.js', { scope: './' }).catch(() => {});
    }
  }

  function attachPasswordToggles(targets, { initiallyDisabled = false } = {}) {
    let inputs = [];
    if (typeof targets === 'string') {
      inputs = Array.from(document.querySelectorAll(targets));
    } else if (targets instanceof Element) {
      inputs = [targets];
    } else if (targets && typeof targets[Symbol.iterator] === 'function') {
      inputs = Array.from(targets);
    }

    for (const input of inputs) {
      if (!input || input.tagName !== 'INPUT') continue;
      if (input.closest('.password-field')?.querySelector('.password-toggle')) continue;
      const wrapper = document.createElement('div');
      wrapper.className = 'password-field';
      input.before(wrapper);
      wrapper.append(input);

      const toggle = document.createElement('button');
      toggle.type = 'button';
      toggle.className = 'quiet password-toggle';
      const lt = (k, txt, p) => (window.__t ? window.__t(k, txt, p) : txt);
      toggle.textContent = lt('js.show', 'Göster');
      toggle.disabled = Boolean(initiallyDisabled);
      if (input.id) toggle.setAttribute('aria-controls', input.id);
      toggle.setAttribute('aria-pressed', 'false');
      const safeId = input.id && window.CSS?.escape ? window.CSS.escape(input.id) : input.id;
      const label = safeId ? document.querySelector(`label[for="${safeId}"]`) : null;
      const labelText = label?.textContent?.trim() || lt('js.password', 'Şifre');
      toggle.setAttribute('aria-label', lt('js.label_visibility', '{label} görünürlüğü', { label: labelText }).replace('{label}', labelText));
      toggle.addEventListener('click', () => {
        const visible = input.type === 'password';
        input.type = visible ? 'text' : 'password';
        toggle.textContent = visible ? lt('js.hide', 'Gizle') : lt('js.show', 'Göster');
        toggle.setAttribute('aria-pressed', String(visible));
      });
      wrapper.append(toggle);
    }
  }

  function resetPasswordToggles(root = document) {
    const scope = typeof root === 'string' ? document.querySelector(root) : root;
    if (!scope) return;
    const lt = (k, txt, p) => (window.__t ? window.__t(k, txt, p) : txt);
    for (const toggle of scope.querySelectorAll('.password-toggle')) {
      const id = toggle.getAttribute('aria-controls');
      const input = (id ? document.getElementById(id) : null) || toggle.closest('.password-field')?.querySelector('input');
      if (input) input.type = 'password';
      toggle.textContent = lt('js.show', 'Göster');
      toggle.setAttribute('aria-pressed', 'false');
    }
  }

  function syncOtpInput(input) {
    if (!input) return;
    const field = input.closest('.otp-field');
    if (!field) return;
    const cleaned = String(input.value || '').replace(/\D+/g, '').slice(0, 6);
    if (input.value !== cleaned) input.value = cleaned;
    const slots = field.querySelectorAll('.otp-slot');
    const focused = document.activeElement === input && !input.disabled;
    field.classList.toggle('is-focused', focused);
    field.classList.toggle('is-complete', cleaned.length === 6);
    const caret = focused ? Math.min(Math.max(0, input.selectionStart ?? cleaned.length), 5) : -1;
    slots.forEach((slot, index) => {
      const ch = cleaned[index] || '';
      const wasFilled = slot.classList.contains('is-filled');
      if (slot.textContent !== ch) slot.textContent = ch;
      slot.classList.toggle('is-filled', Boolean(ch));
      slot.classList.toggle('is-active', focused && index === caret);
      if (ch && !wasFilled) {
        slot.classList.remove('is-pop');
        void slot.offsetWidth;
        slot.classList.add('is-pop');
      }
    });
  }

  function enhanceOtpInputs(targets) {
    let inputs = [];
    if (typeof targets === 'string') {
      inputs = Array.from(document.querySelectorAll(targets));
    } else if (targets instanceof Element) {
      inputs = [targets];
    } else if (targets && typeof targets[Symbol.iterator] === 'function') {
      inputs = Array.from(targets);
    }

    for (const input of inputs) {
      if (!input || input.tagName !== 'INPUT') continue;
      if (input.closest('.otp-field')) {
        syncOtpInput(input);
        continue;
      }
      const field = document.createElement('div');
      field.className = 'otp-field';
      input.before(field);
      input.classList.add('otp-native');
      input.removeAttribute('placeholder');
      field.append(input);

      const slots = document.createElement('div');
      slots.className = 'otp-slots';
      slots.setAttribute('aria-hidden', 'true');
      for (let i = 0; i < 6; i++) {
        if (i === 3) {
          const sep = document.createElement('span');
          sep.className = 'otp-sep';
          slots.append(sep);
        }
        const slot = document.createElement('span');
        slot.className = 'otp-slot';
        slots.append(slot);
      }
      field.append(slots);

      const sync = () => syncOtpInput(input);
      input.addEventListener('input', sync);
      input.addEventListener('change', sync);
      input.addEventListener('focus', sync);
      input.addEventListener('blur', sync);
      input.addEventListener('keyup', sync);
      input.addEventListener('mouseup', sync);
      input.addEventListener('paste', (event) => {
        const text = event.clipboardData?.getData('text') || '';
        const digits = text.replace(/\D+/g, '').slice(0, 6);
        if (!digits) return;
        event.preventDefault();
        input.value = digits;
        try { input.setSelectionRange(digits.length, digits.length); } catch {}
        input.dispatchEvent(new Event('input', { bubbles: true }));
      });
      input.form?.addEventListener('reset', () => requestAnimationFrame(sync));
      sync();
    }
  }

  function syncOtpInputs(root = document) {
    const scope = typeof root === 'string' ? document.querySelector(root) : root;
    if (!scope) return;
    for (const input of scope.querySelectorAll('.otp-native')) syncOtpInput(input);
  }

  let prefPending = null;
  let prefFlight = null;

  async function flushPreferences() {
    if (prefFlight) return prefFlight;
    prefFlight = (async () => {
      let lastResult = null;
      while (prefPending) {
        const batch = prefPending;
        prefPending = null;
        const response = await fetch('api/profile', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ action: 'preferences', ...batch }),
        });
        const result = await parseJsonSafe(response);
        if (!response.ok) {
          const error = new Error(result.error || 'Tercihler kaydedilemedi.');
          error.status = response.status;
          throw error;
        }
        lastResult = result;
      }
      return lastResult;
    })();
    try {
      return await prefFlight;
    } finally {
      prefFlight = null;
    }
  }

  function savePreferences(partial) {
    if (!partial || typeof partial !== 'object') return Promise.resolve(null);
    prefPending = Object.assign(prefPending || {}, partial);
    return flushPreferences();
  }

  function renderAvatarSlot(slot, avatarUrl, fallbackText = 'L') {
    if (!slot) return;
    const kind = slot.dataset.avatarSlot || 'initial';
    if (avatarUrl && slot.querySelector('img.avatar-img')?.getAttribute('src') === avatarUrl) return;
    slot.classList.remove('has-photo');
    slot.hidden = kind === 'chip';
    slot.textContent = slot.hidden ? '' : fallbackText;
    if (!avatarUrl) return;

    const img = document.createElement('img');
    img.className = 'avatar-img';
    img.alt = '';
    img.hidden = true;
    img.addEventListener('load', () => {
      if (img.parentNode !== slot) return;
      img.hidden = false;
      slot.replaceChildren(img);
      slot.hidden = false;
      slot.classList.add('has-photo');
    }, { once: true });
    img.addEventListener('error', () => img.remove(), { once: true });
    const safeAvatarUrl = String(avatarUrl || '').trim();
    const isAllowedAvatar = /^https:\/\//i.test(safeAvatarUrl)
      || /^data:image\/webp;base64,[A-Za-z0-9+/]+={0,2}$/.test(safeAvatarUrl)
      || /^(?:\/?(?:indir\/)?)?(?:api\/profile\/avatar\b|@[a-z0-9._-]+\/avatar\b)/i.test(safeAvatarUrl);
    if (!isAllowedAvatar) {
      return;
    }
    slot.append(img);
    img.src = safeAvatarUrl;
  }

  let lastRenderedAccount = undefined;

  function renderAccountMeta(account) {
    lastRenderedAccount = account;
    const lt = (k, txt, p) => (window.__t ? window.__t(k, txt, p) : txt);
    const name = account?.display_name ? String(account.display_name).trim() : '';
    const email = account?.email ? String(account.email).trim() : '';
    for (const el of document.querySelectorAll('[data-account-name]')) {
      el.textContent = name || lt('js.your_account', 'Hesabın');
    }
    for (const el of document.querySelectorAll('[data-account-email]')) {
      el.textContent = email;
      el.hidden = !email;
    }
    const isVip = Boolean(account?.is_vip);
    for (const el of document.querySelectorAll('[data-vip-badge]')) {
      el.hidden = !isVip;
    }
    for (const link of document.querySelectorAll('[data-sub-nav]')) {
      link.classList.toggle('is-plus-member', isVip);
      const label = link.querySelector('[data-sub-label]');
      if (label) label.textContent = isVip ? lt('js.subscription', 'Abonelik') : lt('js.upgrade_to_linkten_plus', 'Linkten+’a geç');
      const tag = link.querySelector('[data-sub-tag]');
      if (tag) tag.hidden = isVip;
    }
    for (const brand of document.querySelectorAll('header .brand')) {
      let plus = brand.querySelector('.brand-plus');
      if (isVip) {
        if (!plus) {
          plus = document.createElement('span');
          plus.className = 'brand-plus';
          plus.setAttribute('aria-hidden', 'true');
          plus.textContent = '+';
          brand.append(plus);
        }
        plus.hidden = false;
        brand.setAttribute('aria-label', lt('js.linkten_plus_home', 'Linkten+ ana sayfa'));
      } else {
        if (plus) plus.hidden = true;
        brand.setAttribute('aria-label', lt('js.linkten_home', 'Linkten ana sayfa'));
      }
      brand.classList.toggle('is-plus', isVip);
    }
    const toggle = document.getElementById('accountMenuToggle');
    if (toggle) {
      const menuLbl = lt('js.account_menu', 'Hesap menüsü');
      const label = name ? `${name} · ${menuLbl}` : menuLbl;
      toggle.setAttribute('aria-label', label);
      toggle.setAttribute('title', label);
    }
    const adminBtn = document.getElementById('adminNavButton');
    if (adminBtn) adminBtn.hidden = !Boolean(account?.is_admin);
  }

  window.addEventListener('linkten:lang-change', (event) => {
    if (lastRenderedAccount && lastRenderedAccount.preferences && event?.detail?.preference) {
      lastRenderedAccount.preferences.lang = event.detail.preference;
    }
    if (lastRenderedAccount && event?.detail?.lang) {
      lastRenderedAccount.lang = event.detail.lang;
    }
    if (lastRenderedAccount !== undefined) renderAccountMeta(lastRenderedAccount);
  });

  function renderAvatars(avatarUrl, label = '') {
    const loc = window.LinktenI18n?.getLocale?.() || 'tr-TR';
    const initial = (String(label || '').trim() || 'L').slice(0, 1).toLocaleUpperCase(loc);
    for (const slot of document.querySelectorAll('[data-avatar-slot]')) {
      renderAvatarSlot(slot, avatarUrl, initial);
    }
  }

  function formatFileExpiry(timestamp) {
    if (typeof timestamp !== 'number' || !Number.isFinite(timestamp) || timestamp <= Date.now()/1000) return '';
    const date = new Intl.DateTimeFormat(window.LinktenI18n?.getLocale?.() || 'tr-TR', {
      month: 'short', day: 'numeric', hour: '2-digit', minute: '2-digit'
    }).format(new Date(timestamp * 1000));
    return window.__t?.('js.file_available_until', 'Son indirme zamanı: {date}', {date}) || `Son indirme zamanı: ${date}`;
  }

  function hydrateAccount(account) {
    if (!account || typeof account !== 'object') return;
    renderAccountMeta(account);
    renderAvatars(account.avatar_url || null, account.display_name || account.email || 'L');
    const prefs = account.preferences;
    if (!prefs || typeof prefs !== 'object') return;
    if (prefs.configured) {
      if (window.AkisTheme?.hydrate && prefs.theme) window.AkisTheme.hydrate(prefs.theme);
      if (window.LinktenI18n?.hydrate && prefs.lang) window.LinktenI18n.hydrate(account.lang || null, prefs.lang);
      if (window.AkisPreferences?.hydrate) window.AkisPreferences.hydrate(prefs);
      return;
    }
    // One-time migration: carry existing local browser preferences into the account DB.
    const localTheme = window.AkisTheme?.hasStoredPreference?.() ? window.AkisTheme.get() : null;
    const localDl = window.AkisPreferences?.readStored?.() || null;
    const toMigrate = {};
    if (localTheme && localTheme !== 'dark') toMigrate.theme = localTheme;
    if (localDl && ((localDl.mode && localDl.mode !== 'video') || localDl.video || localDl.audio)) {
      if (localDl.mode) toMigrate.mode = localDl.mode;
      if (localDl.video !== undefined) toMigrate.video = localDl.video;
      if (localDl.audio !== undefined) toMigrate.audio = localDl.audio;
    }
    if (Object.keys(toMigrate).length) {
      savePreferences(toMigrate).catch(() => {});
    }
  }

  window.addEventListener('akis:theme-change', (event) => {
    const theme = event?.detail?.theme;
    if (!theme || !document.body || !document.body.classList.contains('authenticated')) return;
    const notice = document.getElementById('themeNotice');
    savePreferences({ theme })
      .then(() => {
        if (notice) {
          notice.textContent = window.LinktenI18n ? window.LinktenI18n.t('settings.theme_saved_account', 'Tema tercihin hesabına kaydedildi.') : 'Tema tercihin hesabına kaydedildi.';
          notice.dataset.state = 'saved';
        }
      })
      .catch((error) => {
        if (notice) {
          notice.textContent = error?.message || (window.LinktenI18n ? window.LinktenI18n.t('settings.theme_save_error', 'Tema bu tarayıcıda uygulandı ancak hesaba kaydedilemedi.') : 'Tema bu tarayıcıda uygulandı ancak hesaba kaydedilemedi.');
          notice.dataset.state = 'error';
        }
      });
  });

  function ensureSonnerToaster() {
    if (!document.body) return null;
    let region = document.getElementById('sonnerToaster');
    if (!region) {
      region = document.createElement('ol');
      region.id = 'sonnerToaster';
      region.className = 'sonner-toaster';
      region.setAttribute('data-sonner-toaster', 'true');
      region.setAttribute('aria-live', 'polite');
      region.setAttribute('aria-label', 'Bildirimler');
      document.body.append(region);
    }
    return region;
  }

  function toast(title, description = '', { duration = 3600 } = {}) {
    const region = ensureSonnerToaster();
    if (!region || !title) return null;
    const item = document.createElement('li');
    item.className = 'sonner-toast';
    item.setAttribute('data-sonner-toast', 'true');
    item.setAttribute('role', 'status');
    const copy = document.createElement('div');
    copy.className = 'sonner-toast-copy';
    const strong = document.createElement('strong');
    strong.textContent = String(title);
    copy.append(strong);
    if (description) {
      const sub = document.createElement('span');
      sub.textContent = String(description);
      copy.append(sub);
    }
    item.append(copy);
    while (region.children.length >= 3) {
      region.firstElementChild?.remove();
    }
    region.append(item);
    if (duration > 0) {
      setTimeout(() => {
        item.classList.add('is-closing');
        setTimeout(() => item.remove(), 220);
      }, duration);
    }
    return item;
  }

  if (typeof document !== 'undefined') {
    if (document.readyState === 'loading') {
      document.addEventListener('DOMContentLoaded', ensureSonnerToaster, { once: true });
    } else {
      ensureSonnerToaster();
    }
  }

  window.AkisCommon = {
    parseJsonSafe,
    formatBytes,
    bindAccountMenu,
    bindPwaShell,
    attachPasswordToggles,
    resetPasswordToggles,
    enhanceOtpInputs,
    syncOtpInputs,
    savePreferences,
    renderAvatars,
    renderAccountMeta,
    hydrateAccount,
    formatFileExpiry,
    toast,
  };
})();
