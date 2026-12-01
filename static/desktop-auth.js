(() => {
  const statusEl = document.getElementById('desktopAuthStatus');
  const btnWrap = document.getElementById('desktopGoogleBtn');
  const oauthSection = document.querySelector('.oauth-section');

  function setStatus(text, isError = false) {
    if (!statusEl) return;
    statusEl.textContent = text || '';
    statusEl.hidden = !text;
    statusEl.dataset.state = isError ? 'error' : '';
    statusEl.setAttribute('role', isError ? 'alert' : 'status');
  }

  function hideOAuth() {
    if (oauthSection) oauthSection.hidden = true;
  }

  const params = new URLSearchParams(window.location.search);
  const rawPort = (params.get('port') || '').trim();
  const rawState = (params.get('state') || '').trim();
  const port = /^\d+$/.test(rawPort) ? Number.parseInt(rawPort, 10) : 0;

  if (port < 1024 || port > 65535 || !/^[A-Za-z0-9_-]{16,128}$/.test(rawState)) {
    hideOAuth();
    setStatus('Geçersiz masaüstü oturum isteği. Lütfen Linkten uygulamasından tekrar başlat.', true);
    return;
  }

  let finished = false;
  let activeClientId = '';
  let googleInitialized = false;
  let resizeTimer = null;

  function completeDesktopLogin(response) {
    if (finished) return;
    const credential = response && typeof response.credential === 'string' ? response.credential : '';
    if (!credential) {
      setStatus('Google kimlik bilgisi alınamadı. Lütfen tekrar dene.', true);
      return;
    }
    finished = true;
    setStatus('Oturum doğrulandı, Linkten uygulamasına dönülüyor…');
    const target =
      'http://127.0.0.1:' +
      port +
      '/callback#state=' +
      encodeURIComponent(rawState) +
      '&credential=' +
      encodeURIComponent(credential);
    window.location.replace(target);
  }

  function renderGoogleButton() {
    if (finished || !btnWrap || !window.google || !window.google.accounts || !window.google.accounts.id) {
      return false;
    }
    if (oauthSection) oauthSection.hidden = false;
    const width = Math.max(220, Math.min(360, Math.floor(btnWrap.clientWidth || 320)));
    btnWrap.replaceChildren();
    google.accounts.id.renderButton(btnWrap, {
      type: 'standard',
      shape: 'pill',
      theme: document.documentElement.getAttribute('data-theme') === 'light' ? 'outline' : 'filled_black',
      text: 'continue_with',
      size: 'large',
      locale: 'tr',
      width,
    });
    return true;
  }

  function renderSignIn(clientId) {
    if (!clientId || !window.google || !window.google.accounts || !window.google.accounts.id) {
      return false;
    }
    activeClientId = clientId;
    if (!googleInitialized) {
      googleInitialized = true;
      google.accounts.id.initialize({
        client_id: clientId,
        auto_select: true,
        callback: completeDesktopLogin,
      });
    }
    renderGoogleButton();
    google.accounts.id.prompt();
    setStatus('Devam etmek için yukarıdan Google hesabını seç.');
    return true;
  }

  function rerenderIfActive() {
    if (!finished && activeClientId && googleInitialized) renderGoogleButton();
  }

  window.addEventListener('akis:theme', rerenderIfActive);
  window.addEventListener('resize', () => {
    clearTimeout(resizeTimer);
    resizeTimer = setTimeout(rerenderIfActive, 180);
  });

  fetch('api/session', { credentials: 'same-origin' })
    .then(async (res) => {
      const data = window.AkisCommon ? await window.AkisCommon.parseJsonSafe(res) : await res.json();
      if (!res.ok) throw new Error(data.error || 'HTTP ' + res.status);
      return data;
    })
    .then((data) => {
      const clientId = data && data.google_client_id;
      if (!clientId) {
        hideOAuth();
        setStatus('Google ile giriş bu sunucuda yapılandırılmamış.', true);
        return;
      }
      if (renderSignIn(clientId)) return;
      let attempts = 0;
      const timer = setInterval(() => {
        attempts += 1;
        if (renderSignIn(clientId)) {
          clearInterval(timer);
        } else if (attempts >= 40) {
          clearInterval(timer);
          hideOAuth();
          setStatus('Google oturum betiği yüklenemedi. Sayfayı yenileyip tekrar dene.', true);
        }
      }, 150);
    })
    .catch((err) => {
      hideOAuth();
      setStatus(err?.message || 'Linkten sunucusuna bağlanılamadı.', true);
    });
})();
