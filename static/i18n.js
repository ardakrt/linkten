// Linkten client-side i18n engine (reads SSR bundle, switches & persists language cleanly).
(() => {
  const STORAGE_KEY = 'linkten-lang';
  const canonicalLanguage = document.documentElement.hasAttribute('data-canonical-lang');
  const BASE_PREFIX = (location.pathname === '/indir' || location.pathname.startsWith('/indir/')) ? '/indir/' : '/';
  const bundles = {};
  const literalBundles = {};
  const fullLoaded = {};
  const inflight = {};
  let clientVersions = {};
  let userChangedLanguage = false;
  let changeSeq = 0;
  let activeLang = (document.documentElement.lang || 'tr').toLowerCase().split('-')[0] || 'tr';
  let preference = 'auto';
  let supported = [
    { code: 'tr', name: 'Türkçe', native: 'Türkçe', og_locale: 'tr_TR', bcp47: 'tr-TR' },
    { code: 'en', name: 'English', native: 'English', og_locale: 'en_US', bcp47: 'en-US' },
    { code: 'de', name: 'German', native: 'Deutsch', og_locale: 'de_DE', bcp47: 'de-DE' },
    { code: 'es', name: 'Spanish', native: 'Español', og_locale: 'es_ES', bcp47: 'es-ES' },
    { code: 'fr', name: 'French', native: 'Français', og_locale: 'fr_FR', bcp47: 'fr-FR' },
    { code: 'pt', name: 'Portuguese', native: 'Português', og_locale: 'pt_BR', bcp47: 'pt-BR' },
  ];
  let activeMeta = supported[0];
  let bundleLoaded = false;

  function readEmbeddedBundle() {
    if (bundleLoaded) return true;
    const el = document.getElementById('linktenI18nData');
    if (!el) return false;
    try {
      const data = JSON.parse(el.textContent || '{}');
      if (data.lang) activeLang = String(data.lang).toLowerCase();
      if (data.preference) preference = String(data.preference).toLowerCase();
      if (Array.isArray(data.supported) && data.supported.length) supported = data.supported;
      if (data.meta) activeMeta = data.meta;
      if (data.client_versions && typeof data.client_versions === 'object') clientVersions = data.client_versions;
      if (data.ui && typeof data.ui === 'object') bundles[activeLang] = Object.assign({}, bundles[activeLang] || {}, data.ui);
      if (data.literals && typeof data.literals === 'object') literalBundles[activeLang] = data.literals;
      bundleLoaded = true;
      return true;
    } catch {
      return false;
    }
  }

  readEmbeddedBundle();

  function supportedCodes() {
    return supported.map((item) => item.code);
  }

  function browserLang() {
    const list = Array.isArray(navigator.languages) && navigator.languages.length
      ? navigator.languages
      : [navigator.language || 'tr'];
    const codes = supportedCodes();
    let sawAny = false;
    for (const raw of list) {
      const prim = String(raw || '').toLowerCase().split(/[-_]/)[0];
      if (!prim) continue;
      sawAny = true;
      if (codes.includes(prim)) return prim;
    }
    return sawAny && codes.includes('en') ? 'en' : 'tr';
  }

  function formatTemplate(str, params) {
    if (!params || typeof params !== 'object') return str;
    return str.replace(/\{([a-zA-Z0-9_]+)\}/g, (m, k) => (
      Object.prototype.hasOwnProperty.call(params, k) && params[k] !== undefined && params[k] !== null
        ? String(params[k])
        : m
    ));
  }

  function t(key, paramsOrFallback, fallbackOrParams) {
    if (!bundleLoaded) readEmbeddedBundle();
    let params = null;
    let fallback = null;
    if (typeof paramsOrFallback === 'string') {
      fallback = paramsOrFallback;
      if (fallbackOrParams && typeof fallbackOrParams === 'object') params = fallbackOrParams;
    } else if (paramsOrFallback && typeof paramsOrFallback === 'object') {
      params = paramsOrFallback;
      if (typeof fallbackOrParams === 'string') fallback = fallbackOrParams;
    }
    const dict = bundles[activeLang] || {};
    let raw = Object.prototype.hasOwnProperty.call(dict, key) ? dict[key] : undefined;
    if (raw === undefined && activeLang !== 'tr' && bundles.tr) {
      raw = bundles.tr[key];
    }
    if (raw === undefined) {
      raw = fallback !== null ? fallback : key;
    }
    return formatTemplate(String(raw), params);
  }

  function tr(text, params) {
    if (typeof text !== 'string' || !text) return text;
    if (activeLang === 'tr') return params ? formatTemplate(text, params) : text;
    const map = literalBundles[activeLang];
    let out = text;
    if (map && Object.prototype.hasOwnProperty.call(map, text)) {
      out = map[text];
    } else {
      const trimmed = text.trim();
      if (map && Object.prototype.hasOwnProperty.call(map, trimmed)) {
        out = text.replace(trimmed, map[trimmed]);
      }
    }
    return params ? formatTemplate(out, params) : out;
  }

  function getLocale() {
    return (activeMeta && activeMeta.bcp47) || 'tr-TR';
  }

  function formatNumber(value, opts) {
    try {
      return new Intl.NumberFormat(getLocale(), opts).format(value);
    } catch {
      return String(value);
    }
  }

  function formatDate(input, opts) {
    try {
      const date = input instanceof Date ? input : new Date(typeof input === 'number' && input < 1e12 ? input * 1000 : input);
      return new Intl.DateTimeFormat(getLocale(), opts).format(date);
    } catch {
      return String(input || '');
    }
  }

  const FLAG_SVGS = {
    auto: '<svg class="lang-globe-icon" viewBox="0 0 24 24" width="16" height="16" aria-hidden="true"><circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3a14 14 0 0 1 0 18M12 3a14 14 0 0 0 0 18"/></svg>',
    tr: '<svg class="lang-flag-svg" viewBox="0 0 24 18" width="20" height="15" aria-hidden="true"><rect width="24" height="18" fill="#E30A17"/><circle cx="9.6" cy="9" r="4.3" fill="#fff"/><circle cx="10.8" cy="9" r="3.45" fill="#E30A17"/><polygon points="16.5,9 14.6,9.62 14.6,11.6 13.45,9.98 11.55,10.6 12.75,9 11.55,7.4 13.45,8.02 14.6,6.4 14.6,8.38" fill="#fff"/></svg>',
    en: '<svg class="lang-flag-svg" viewBox="0 0 24 18" width="20" height="15" aria-hidden="true"><rect width="24" height="18" fill="#012169"/><path d="M0 0 24 18M24 0 0 18" stroke="#fff" stroke-width="3.2"/><path d="M0 0 24 18M24 0 0 18" stroke="#C8102E" stroke-width="1.5"/><path d="M12 0v18M0 9h24" stroke="#fff" stroke-width="5"/><path d="M12 0v18M0 9h24" stroke="#C8102E" stroke-width="2.8"/></svg>',
    de: '<svg class="lang-flag-svg" viewBox="0 0 24 18" width="20" height="15" aria-hidden="true"><rect width="24" height="6" y="0" fill="#141518"/><rect width="24" height="6" y="6" fill="#DD0000"/><rect width="24" height="6" y="12" fill="#FFCE00"/></svg>',
    es: '<svg class="lang-flag-svg" viewBox="0 0 24 18" width="20" height="15" aria-hidden="true"><rect width="24" height="18" fill="#AA151B"/><rect width="24" height="9" y="4.5" fill="#F1BF00"/><rect width="2.8" height="3.6" x="6" y="7.2" rx="1" fill="#AA151B"/></svg>',
    fr: '<svg class="lang-flag-svg" viewBox="0 0 24 18" width="20" height="15" aria-hidden="true"><rect width="8" height="18" x="0" fill="#002395"/><rect width="8" height="18" x="8" fill="#FFFFFF"/><rect width="8" height="18" x="16" fill="#ED2939"/></svg>',
    pt: '<svg class="lang-flag-svg" viewBox="0 0 24 18" width="20" height="15" aria-hidden="true"><rect width="24" height="18" fill="#009C3B"/><polygon points="12,2.2 21.2,9 12,15.8 2.8,9" fill="#FFDF00"/><circle cx="12" cy="9" r="3.5" fill="#002776"/><path d="M8.8 8.3c2-.9 4.5-.6 6.4.8" fill="none" stroke="#fff" stroke-width="0.9" stroke-linecap="round"/></svg>',
  };

  function iconMarkup(code) {
    if (code === 'auto') return `<span class="lang-globe-badge" aria-hidden="true">${FLAG_SVGS.auto}</span>`;
    const svg = FLAG_SVGS[code];
    if (svg) return `<span class="lang-flag-frame" aria-hidden="true">${svg}</span>`;
    return `<span class="lang-code-fallback" aria-hidden="true">${String(code || '?').slice(0, 2).toUpperCase()}</span>`;
  }

  const langPickerClosers = new Set();
  let langPickerDocBound = false;

  function closeAllLangMenus(except = null) {
    for (const close of langPickerClosers) {
      if (close !== except) close();
    }
  }

  function enhanceLangSelect(sel) {
    if (sel.dataset.langEnhanced === '1') return;
    sel.dataset.langEnhanced = '1';
    const host = sel.closest('.lang-select-wrap, .footer-lang') || sel.parentNode;
    const isFooter = host.classList && host.classList.contains('footer-lang');
    const isCompact = host.classList && host.classList.contains('lang-select-compact');

    // Strip static decorative icons inside host before building bespoke picker
    Array.from(host.children).forEach((child) => {
      if (child !== sel && child.tagName && child.tagName.toLowerCase() === 'svg') child.remove();
    });
    if (host.classList) host.classList.add('lang-picker');
    if (isFooter && host.classList) host.classList.add('lang-picker-footer');
    if (isCompact && host.classList) host.classList.add('lang-picker-compact');

    sel.classList.add('sr-only');
    sel.tabIndex = -1;
    sel.setAttribute('aria-hidden', 'true');

    const trigger = document.createElement('button');
    trigger.type = 'button';
    trigger.className = isFooter ? 'lang-trigger lang-trigger-footer' : 'lang-trigger';
    trigger.setAttribute('aria-haspopup', 'listbox');
    trigger.setAttribute('aria-expanded', 'false');
    const lblBy = sel.getAttribute('aria-labelledby');
    const lblTxt = sel.getAttribute('aria-label');
    if (lblBy) trigger.setAttribute('aria-labelledby', lblBy);
    else if (lblTxt) trigger.setAttribute('aria-label', lblTxt);

    const triggerContent = document.createElement('span');
    triggerContent.className = 'lang-trigger-content';
    const triggerIcon = document.createElement('span');
    triggerIcon.className = 'lang-trigger-icon';
    const triggerText = document.createElement('span');
    triggerText.className = 'lang-trigger-text';
    triggerContent.append(triggerIcon, triggerText);

    const chev = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
    chev.setAttribute('viewBox', '0 0 24 24');
    chev.setAttribute('width', isFooter ? '12' : '15');
    chev.setAttribute('height', isFooter ? '12' : '15');
    chev.setAttribute('aria-hidden', 'true');
    chev.setAttribute('class', 'lang-chevron');
    const path = document.createElementNS('http://www.w3.org/2000/svg', 'path');
    path.setAttribute('d', 'm7 10 5 5 5-5');
    chev.append(path);
    trigger.append(triggerContent, chev);

    const menu = document.createElement('div');
    menu.className = isFooter ? 'lang-menu is-upward' : 'lang-menu';
    menu.setAttribute('role', 'listbox');
    menu.hidden = true;

    host.append(trigger, menu);

    const setOpen = (open) => {
      if (open) {
        closeAllLangMenus(close);
        const rect = trigger.getBoundingClientRect();
        const flipUp = isFooter || ((window.innerHeight - rect.bottom) < 330 && rect.top > 330);
        menu.classList.toggle('is-upward', flipUp);
      }
      host.classList.toggle('is-open', open);
      menu.hidden = !open;
      trigger.setAttribute('aria-expanded', String(open));
    };
    const close = () => setOpen(false);
    langPickerClosers.add(close);

    if (!langPickerDocBound) {
      langPickerDocBound = true;
      document.addEventListener('click', (e) => {
        if (!e.target.closest?.('.lang-picker')) closeAllLangMenus();
      });
      document.addEventListener('keydown', (e) => {
        if (e.key === 'Escape') closeAllLangMenus();
      });
    }

    trigger.addEventListener('click', (e) => {
      e.preventDefault();
      e.stopPropagation();
      const willOpen = menu.hidden;
      setOpen(willOpen);
      if (willOpen) {
        const activeOpt = menu.querySelector('.lang-option.is-selected') || menu.querySelector('.lang-option');
        activeOpt?.focus();
      }
    });

    trigger.addEventListener('keydown', (e) => {
      if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
        e.preventDefault();
        setOpen(true);
        const opts = Array.from(menu.querySelectorAll('.lang-option'));
        const cur = opts.findIndex((o) => o.classList.contains('is-selected'));
        const target = e.key === 'ArrowDown' ? opts[Math.max(0, cur)] : opts[opts.length - 1];
        target?.focus();
      }
    });

    menu.addEventListener('keydown', (e) => {
      const opts = Array.from(menu.querySelectorAll('.lang-option'));
      const idx = opts.indexOf(document.activeElement);
      if (e.key === 'ArrowDown') {
        e.preventDefault();
        opts[(idx + 1) % opts.length]?.focus();
      } else if (e.key === 'ArrowUp') {
        e.preventDefault();
        opts[(idx - 1 + opts.length) % opts.length]?.focus();
      } else if (e.key === 'Home') {
        e.preventDefault();
        opts[0]?.focus();
      } else if (e.key === 'End') {
        e.preventDefault();
        opts[opts.length - 1]?.focus();
      } else if (e.key === 'Escape') {
        e.preventDefault();
        close();
        trigger.focus();
      }
    });

    sel._langPickerUi = { host, trigger, triggerIcon, triggerText, menu, setOpen, close };
  }

  function renderLangPickerUi(sel, options, detectedCode) {
    const ui = sel._langPickerUi;
    if (!ui) return;
    const { host, trigger, triggerIcon, triggerText, menu, close } = ui;
    const lblText = t('settings.lang_label', 'Dil');
    if (!sel.getAttribute('aria-labelledby')) trigger.setAttribute('aria-label', lblText);

    const isFooter = Boolean(host && host.classList.contains('lang-picker-footer'));
    const visualCode = isFooter ? 'auto' : (preference === 'auto' ? (detectedCode || activeLang) : preference);
    triggerIcon.innerHTML = iconMarkup(visualCode);
    const activeOpt = options.find((o) => o.value === preference) || options[0];
    if (isFooter) {
      triggerText.textContent = (activeMeta && (activeMeta.native || activeMeta.name)) || activeLang.toUpperCase();
    } else {
      triggerText.textContent = activeOpt ? activeOpt.text : '';
    }

    menu.replaceChildren();
    options.forEach((opt, idx) => {
      if (idx === 1) {
        const sep = document.createElement('div');
        sep.className = 'lang-menu-sep';
        sep.setAttribute('aria-hidden', 'true');
        menu.append(sep);
      }
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'lang-option';
      btn.setAttribute('role', 'option');
      const selected = opt.value === preference;
      btn.setAttribute('aria-selected', String(selected));
      btn.classList.toggle('is-selected', selected);
      btn.dataset.value = opt.value;

      const left = document.createElement('span');
      left.className = 'lang-option-left';
      const ico = document.createElement('span');
      ico.className = 'lang-option-icon';
      ico.innerHTML = iconMarkup(opt.value);
      const labelSpan = document.createElement('span');
      labelSpan.className = 'lang-option-label';
      labelSpan.textContent = opt.text;
      left.append(ico, labelSpan);

      const right = document.createElement('span');
      right.className = 'lang-option-right';
      if (opt.value !== 'auto') {
        const iso = document.createElement('span');
        iso.className = 'lang-option-code';
        iso.textContent = opt.value.toUpperCase();
        right.append(iso);
      }
      const check = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
      check.setAttribute('viewBox', '0 0 24 24');
      check.setAttribute('width', '14');
      check.setAttribute('height', '14');
      check.setAttribute('aria-hidden', 'true');
      check.setAttribute('class', 'lang-option-check');
      const cp = document.createElementNS('http://www.w3.org/2000/svg', 'path');
      cp.setAttribute('d', 'm5 13 4 4L19 7');
      check.append(cp);
      right.append(check);

      btn.append(left, right);
      btn.addEventListener('click', () => {
        close();
        if (sel.value !== opt.value) sel.value = opt.value;
        setLanguage(opt.value);
      });
      menu.append(btn);
    });
  }

  function syncControls() {
    document.querySelectorAll('input[name="language"]').forEach((input) => {
      input.checked = input.value === preference;
    });
    document.querySelectorAll('[data-lang-choice]').forEach((btn) => {
      const code = btn.getAttribute('data-lang-choice');
      const pressed = code === activeLang;
      btn.setAttribute('aria-pressed', String(pressed));
      btn.classList.toggle('is-active', pressed);
    });
    document.querySelectorAll('.lang-switch').forEach((wrap) => {
      const activeName = (activeMeta && (activeMeta.native || activeMeta.name)) || activeLang.toUpperCase();
      wrap.title = preference === 'auto'
        ? `${t('settings.lang_label', 'Dil')}: ${t('settings.lang_auto', 'Otomatik')} (${activeName})`
        : `${t('settings.lang_label', 'Dil')}: ${activeName}`;
    });
    const detected = browserLang();
    const autoMeta = supported.find((s) => s.code === detected);
    const autoName = (autoMeta && (autoMeta.native || autoMeta.name)) || activeLang.toUpperCase();
    const autoLabel = `${t('settings.lang_auto', 'Otomatik')} (${autoName})`;
    const options = [
      { value: 'auto', text: autoLabel },
      ...supported.map((item) => ({
        value: item.code,
        text: item.native || item.name || item.code.toUpperCase(),
      })),
    ];
    document.querySelectorAll('[data-lang-select]').forEach((sel) => {
      enhanceLangSelect(sel);
      const sameShape = sel.options.length === options.length
        && options.every((opt, idx) => sel.options[idx].value === opt.value && sel.options[idx].textContent === opt.text);
      if (!sameShape) {
        sel.replaceChildren(...options.map((opt) => {
          const el = document.createElement('option');
          el.value = opt.value;
          el.textContent = opt.text;
          return el;
        }));
      }
      if (sel.value !== preference) sel.value = preference;
      renderLangPickerUi(sel, options, detected);
    });
  }

  function applyDom(rootEl = document) {
    if (!rootEl) return;
    if (rootEl === document) {
      document.documentElement.lang = activeLang;
      document.documentElement.dataset.lang = activeLang;
      if (activeMeta && activeMeta.og_locale) {
        const ogLoc = document.querySelector('meta[property="og:locale"]');
        if (ogLoc) ogLoc.setAttribute('content', activeMeta.og_locale);
      }
    }
    rootEl.querySelectorAll('[data-i18n]').forEach((el) => {
      const key = el.getAttribute('data-i18n');
      if (!key) return;
      const val = t(key, null, null);
      if (val !== key) el.textContent = val;
    });
    rootEl.querySelectorAll('[data-i18n-html]').forEach((el) => {
      const key = el.getAttribute('data-i18n-html');
      if (!key) return;
      const val = t(key, null, null);
      if (val !== key) el.innerHTML = val;
    });
    const attrPairs = [
      ['data-i18n-placeholder', 'placeholder'],
      ['data-i18n-title', 'title'],
      ['data-i18n-aria-label', 'aria-label'],
      ['data-i18n-content', 'content'],
      ['data-i18n-alt', 'alt'],
      ['data-i18n-value', 'value'],
    ];
    for (const [src, dst] of attrPairs) {
      rootEl.querySelectorAll(`[${src}]`).forEach((el) => {
        const key = el.getAttribute(src);
        if (!key) return;
        const val = t(key, null, null);
        if (val !== key) el.setAttribute(dst, val);
      });
    }
    syncControls();
  }

  async function ensureBundle(lang) {
    if (fullLoaded[lang] && bundles[lang]) return bundles[lang];
    if (inflight[lang]) return inflight[lang];
    const ver = clientVersions[lang];
    const clientUrl = `${BASE_PREFIX}static/locales/${encodeURIComponent(lang)}.client.json${ver ? '?v=' + encodeURIComponent(ver) : ''}`;
    const fallbackUrl = `${BASE_PREFIX}static/locales/${encodeURIComponent(lang)}.json`;
    inflight[lang] = (async () => {
      let res = await fetch(clientUrl, { credentials: 'same-origin' });
      if (!res.ok) res = await fetch(fallbackUrl, { credentials: 'same-origin' });
      if (!res.ok) throw new Error('Locale load failed');
      const json = await res.json();
      if (json && json.ui) bundles[lang] = Object.assign({}, bundles[lang] || {}, json.ui);
      if (json && json.literals) literalBundles[lang] = json.literals;
      if (json && json._meta && lang === activeLang) activeMeta = json._meta;
      fullLoaded[lang] = true;
      return bundles[lang] || {};
    })().finally(() => {
      delete inflight[lang];
    });
    return inflight[lang];
  }

  function commitActiveUi(notify, { saved = true } = {}) {
    const foundMeta = supported.find((s) => s.code === activeLang);
    if (foundMeta) activeMeta = foundMeta;
    applyDom(document);
    if (window.AkisTheme && typeof window.AkisTheme.toggle === 'function') {
      const isLight = window.AkisTheme.effective() === 'light';
      const label = isLight ? t('theme.to_dark', 'Koyu temaya geç') : t('theme.to_light', 'Açık temaya geç');
      document.querySelectorAll('[data-theme-toggle]').forEach((btn) => {
        btn.setAttribute('aria-label', label);
        btn.setAttribute('title', label);
      });
    }
    const notice = document.getElementById('langNotice');
    if (notify && notice) {
      if (saved) {
        const isMember = document.body && document.body.classList.contains('authenticated');
        notice.textContent = isMember
          ? t('settings.lang_saved_account', 'Dil tercihin hesabına kaydedildi.')
          : t('settings.lang_saved_browser', 'Dil tercihin bu tarayıcıda kaydedildi.');
        notice.dataset.state = 'saved';
      } else {
        notice.textContent = t('settings.lang_saving', 'Kaydediliyor…');
        notice.dataset.state = '';
      }
    }
    window.dispatchEvent(new CustomEvent('linkten:lang-change', { detail: { lang: activeLang, preference } }));
  }

  async function setLanguage(nextChoice, { syncServer = true, notify = true, reload = false } = {}) {
    const clean = String(nextChoice || 'auto').trim().toLowerCase();
    const valid = ['auto', ...supportedCodes()];
    if (!valid.includes(clean)) return;
    const seq = ++changeSeq;
    userChangedLanguage = true;
    const prevLang = activeLang;
    preference = clean;
    try { localStorage.setItem(STORAGE_KEY, clean); } catch {}
    const targetLang = clean === 'auto' ? browserLang() : clean;
    activeLang = targetLang;

    const isFullSsrOnly = Boolean(
      document.body?.classList.contains('legal-page') ||
      document.querySelector('.public-profile-main') ||
      document.querySelectorAll('[data-i18n], [data-i18n-html]').length < 5
    );

    // Apply immediately in-place when full target bundle is already cached in memory.
    const hadInstantBundle = Boolean(!reload && !isFullSsrOnly && fullLoaded[targetLang]);
    if (hadInstantBundle) {
      commitActiveUi(notify, { saved: !syncServer });
    } else {
      syncControls();
      const notice = document.getElementById('langNotice');
      if (notify && notice) {
        notice.textContent = t('settings.lang_saving', 'Kaydediliyor…');
        notice.dataset.state = '';
      }
    }

    const savePromise = syncServer
      ? fetch(`${BASE_PREFIX}api/language`, {
          method: 'POST',
          credentials: 'same-origin',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ lang: clean }),
        })
          .then((res) => (res.ok ? res.json() : null))
          .catch(() => null)
      : Promise.resolve(null);

    const [serverData] = await Promise.all([
      savePromise,
      hadInstantBundle ? Promise.resolve(bundles[targetLang]) : ensureBundle(targetLang).catch(() => null),
    ]);
    if (seq !== changeSeq) return;

    const serverLang = serverData && serverData.lang && (clean === 'auto' || serverData.lang === targetLang)
      ? serverData.lang
      : targetLang;

    if (reload || (isFullSsrOnly && prevLang !== serverLang)) {
      if (navigator.onLine !== false && !location.pathname.endsWith('/offline')) {
        window.location.reload();
        return;
      }
    }

    // When switching languages on localized SEO routes, navigate to the matching hreflang URL.
    if (canonicalLanguage && prevLang !== serverLang && supportedCodes().includes(serverLang)) {
      const alt = document.querySelector(`link[rel="alternate"][hreflang="${serverLang}"]`);
      if (alt && alt.href) {
        try {
          const altUrl = new URL(alt.href, location.origin);
          if (altUrl.origin === location.origin && altUrl.pathname !== location.pathname) {
            window.location.assign(altUrl.pathname + altUrl.search);
            return;
          }
        } catch {}
      }
    }

    if (!hadInstantBundle || serverLang !== activeLang) {
      activeLang = serverLang;
      try {
        await ensureBundle(activeLang);
      } catch {}
      if (seq !== changeSeq) return;
      commitActiveUi(notify, { saved: true });
    } else if (notify) {
      const notice = document.getElementById('langNotice');
      if (notice) {
        const isMember = document.body && document.body.classList.contains('authenticated');
        notice.textContent = isMember
          ? t('settings.lang_saved_account', 'Dil tercihin hesabına kaydedildi.')
          : t('settings.lang_saved_browser', 'Dil tercihin bu tarayıcıda kaydedildi.');
        notice.dataset.state = 'saved';
      }
    }
  }

  function hydrate(serverLang, serverPref) {
    if (userChangedLanguage) return;
    if (serverPref && ['auto', ...supportedCodes()].includes(serverPref)) {
      preference = serverPref;
      try { localStorage.setItem(STORAGE_KEY, preference); } catch {}
    }
    if (!canonicalLanguage && serverLang && supportedCodes().includes(serverLang) && serverLang !== activeLang) {
      activeLang = serverLang;
      const foundMeta = supported.find((s) => s.code === activeLang);
      if (foundMeta) activeMeta = foundMeta;
      ensureBundle(activeLang).then(() => {
        if (userChangedLanguage) return;
        applyDom(document);
        window.dispatchEvent(new CustomEvent('linkten:lang-change', { detail: { lang: activeLang, preference } }));
      }).catch(() => {});
    } else {
      syncControls();
    }
  }

  window.__t = t;
  window.__lt = tr;

  window.LinktenI18n = {
    getLang: () => activeLang,
    getPreference: () => preference,
    getSupported: () => supported.slice(),
    getLocale,
    t,
    tr,
    formatNumber,
    formatDate,
    applyDom,
    setLanguage,
    hydrate,
  };

  document.addEventListener('DOMContentLoaded', () => {
    readEmbeddedBundle();
    const hasCookie = document.cookie.split(';').some((c) => c.trim().startsWith('linkten_lang='));
    if (!canonicalLanguage && (!bundleLoaded || (preference === 'auto' && !hasCookie))) {
      let storedPref = '';
      try { storedPref = String(localStorage.getItem(STORAGE_KEY) || '').trim().toLowerCase(); } catch {}
      const codes = supportedCodes();
      if (storedPref && (storedPref === 'auto' || codes.includes(storedPref))) {
        preference = storedPref;
      }
      const targetLang = preference === 'auto' ? (!bundleLoaded ? browserLang() : activeLang) : preference;
      if (targetLang && codes.includes(targetLang) && (targetLang !== activeLang || !bundles[targetLang])) {
        activeLang = targetLang;
        const foundMeta = supported.find((s) => s.code === activeLang);
        if (foundMeta) activeMeta = foundMeta;
        ensureBundle(activeLang).then(() => {
          if (userChangedLanguage) return;
          applyDom(document);
          syncControls();
          window.dispatchEvent(new CustomEvent('linkten:lang-change', { detail: { lang: activeLang, preference } }));
        }).catch(() => {});
      }
    }
    if (canonicalLanguage || (activeLang && activeLang !== 'tr' && !bundles[activeLang])) {
      const pageLang = activeLang;
      ensureBundle(pageLang).then(() => {
        if (!userChangedLanguage && activeLang === pageLang) {
          syncControls();
          window.dispatchEvent(new CustomEvent('linkten:lang-change', { detail: { lang: activeLang, preference } }));
        }
      }).catch(() => {});
    }
    syncControls();
    document.querySelectorAll('input[name="language"]').forEach((input) => {
      input.addEventListener('change', () => {
        if (input.checked) setLanguage(input.value);
      });
    });
    document.querySelectorAll('[data-lang-choice]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const code = btn.getAttribute('data-lang-choice');
        if (code) setLanguage(code);
      });
    });
    document.querySelectorAll('[data-lang-select]').forEach((sel) => {
      sel.addEventListener('change', () => setLanguage(sel.value));
    });
  });
})();
