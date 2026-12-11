// Runs before styles so a saved light theme never flashes dark on load.
(() => {
  const key = 'akis-theme', choices = ['dark', 'light', 'system'];
  const system = window.matchMedia('(prefers-color-scheme: light)');
  if (/(?:^|[?&])(?:auth=1|reset=[^&]+)/.test(location.search)) {
    document.documentElement.classList.add('auth-redirect');
  }
  let preference = 'dark';
  try {
    const saved = localStorage.getItem(key);
    if (choices.includes(saved)) preference = saved;
  } catch {}
  const accountTheme = document.documentElement.dataset.accountTheme;
  if (choices.includes(accountTheme)) preference = accountTheme;

  function isLight() {
    return preference === 'light' || (preference === 'system' && system.matches);
  }

  function syncToggleButtons(light) {
    const label = window.LinktenI18n ? window.LinktenI18n.t(light ? 'theme.to_dark' : 'theme.to_light', light ? 'Koyu temaya geç' : 'Açık temaya geç') : (light ? 'Koyu temaya geç' : 'Açık temaya geç');
    document.querySelectorAll('[data-theme-toggle]').forEach((btn) => {
      btn.setAttribute('aria-label', label);
      btn.setAttribute('title', label);
      btn.setAttribute('aria-pressed', String(light));
    });
  }

  function apply() {
    const light = isLight();
    document.documentElement.dataset.theme = light ? 'light' : 'dark';
    const meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute('content', light ? '#f5f5f7' : '#08090b');
    document.querySelectorAll('input[name="appearance"]').forEach((input) => {
      input.checked = input.value === preference;
    });
    syncToggleButtons(light);
    window.dispatchEvent(new Event('akis:theme'));
  }

  apply();
  // The stylesheet for result cards should not delay the initial page render.
  function enableResultStyles(event) {
    const link = event.target;
    if (!(link instanceof HTMLLinkElement) || !link.hasAttribute('data-deferred-result-style')) return;
    link.media = 'all';
    document.removeEventListener('load', enableResultStyles, true);
  }
  if (document.documentElement.classList.contains('home-page')) {
    document.addEventListener('load', enableResultStyles, true);
  }

  let activeTransition, settleTimer;

  function changeTheme() {
    const light = isLight();
    if (
      document.documentElement.dataset.theme === (light ? 'light' : 'dark') ||
      window.matchMedia('(prefers-reduced-motion: reduce)').matches
    ) {
      apply();
      return;
    }
    if (activeTransition) activeTransition.skipTransition();
    clearTimeout(settleTimer);
    document.documentElement.classList.add('theme-changing');
    if (document.startViewTransition) {
      const transition = document.startViewTransition(apply);
      activeTransition = transition;
      transition.finished.catch(() => {}).finally(() => {
        if (activeTransition === transition) {
          activeTransition = null;
          document.documentElement.classList.remove('theme-changing');
        }
      });
    } else {
      apply();
      settleTimer = setTimeout(() => document.documentElement.classList.remove('theme-changing'), 300);
    }
  }

  function setPreference(next, { notify = true, sync = true } = {}) {
    if (!choices.includes(next)) return;
    preference = next;
    changeTheme();
    let saved = true;
    try { localStorage.setItem(key, preference); } catch { saved = false; }
    if (sync) {
      window.dispatchEvent(new CustomEvent('akis:theme-change', { detail: { theme: preference } }));
    }
    if (notify) {
      const notice = document.getElementById('themeNotice');
      if (notice) {
        const isMember = document.body && document.body.classList.contains('authenticated');
        if (isMember) {
          notice.textContent = window.LinktenI18n ? window.LinktenI18n.t('common.saving', 'Kaydediliyor…') : 'Kaydediliyor…';
          notice.dataset.state = '';
        } else {
          notice.textContent = saved
            ? (window.LinktenI18n ? window.LinktenI18n.t('settings.theme_saved_browser', 'Tema tercihin bu tarayıcıda kaydedildi.') : 'Tema tercihin bu tarayıcıda kaydedildi.')
            : (window.LinktenI18n ? window.LinktenI18n.t('settings.theme_not_saved', 'Tema uygulandı. Tarayıcı depolamaya izin vermediği için tercih kaydedilemedi.') : 'Tema uygulandı. Tarayıcı depolamaya izin vermediği için tercih kaydedilemedi.');
          notice.dataset.state = saved ? 'saved' : '';
        }
      }
    }
  }

  function hydrate(serverTheme) {
    if (!choices.includes(serverTheme)) return;
    if (serverTheme === preference) {
      try { localStorage.setItem(key, preference); } catch {}
      return;
    }
    setPreference(serverTheme, { notify: false, sync: false });
  }

  function hasStoredPreference() {
    try { return choices.includes(localStorage.getItem(key)); } catch { return false; }
  }

  function toggleTheme() {
    setPreference(isLight() ? 'dark' : 'light');
  }

  window.AkisTheme = {
    get: () => preference,
    effective: () => (isLight() ? 'light' : 'dark'),
    set: setPreference,
    hydrate,
    hasStoredPreference,
    toggle: toggleTheme,
  };

  system.addEventListener('change', () => {
    if (preference === 'system') changeTheme();
  });
  window.addEventListener('storage', (event) => {
    if (event.storageArea !== localStorage || (event.key !== key && event.key !== null)) return;
    preference = choices.includes(event.newValue) ? event.newValue : 'dark';
    changeTheme();
  });
  document.addEventListener('DOMContentLoaded', () => {
    apply();
    document.querySelectorAll('input[name="appearance"]').forEach((input) =>
      input.addEventListener('change', () => {
        if (!input.checked) return;
        setPreference(input.value);
      })
    );
    document.querySelectorAll('[data-theme-toggle]').forEach((btn) =>
      btn.addEventListener('click', toggleTheme)
    );
  });
})();
