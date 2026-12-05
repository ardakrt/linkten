(() => {
  if (window.__akisContentLoaded) return;
  window.__akisContentLoaded = true;

  let enabled = true;
  let lastCanonicalUrl = '';
  let lastPlatform = '';
  let dismissedForUrl = '';
  let hostEl = null;
  let shadow = null;
  let statusResetTimer = null;
  let busy = false;

  const DOCK_COPY = {
    tr: {
      mp4: 'MP4 İndir',
      mp3: 'MP3',
      mp3Main: 'MP3 İndir',
      openList: 'Listeyi Aç ↗',
      prepAudio: 'Ses hazırlanıyor…',
      prepVideo: 'Medya hazırlanıyor…',
      openedPanel: 'Panelde açıldı ↗',
      directDone: 'Doğrudan indiriliyor ✓',
      fileDone: 'İndiriliyor ✓',
      failed: 'İşlem tamamlanamadı',
      downloading: 'İndiriliyor',
      fetching: 'Bilgiler alınıyor…',
      connErr: 'Bağlantı kurulamadı.'
    },
    en: {
      mp4: 'Download MP4',
      mp3: 'MP3',
      mp3Main: 'Download MP3',
      openList: 'Open Playlist ↗',
      prepAudio: 'Preparing audio…',
      prepVideo: 'Preparing media…',
      openedPanel: 'Opened in panel ↗',
      directDone: 'Downloading directly ✓',
      fileDone: 'Downloading ✓',
      failed: 'Could not complete',
      downloading: 'Downloading',
      fetching: 'Fetching details…',
      connErr: 'Connection failed.'
    },
    de: {
      mp4: 'MP4 laden',
      mp3: 'MP3',
      mp3Main: 'MP3 laden',
      openList: 'Playlist öffnen ↗',
      prepAudio: 'Audio wird vorbereitet…',
      prepVideo: 'Medien werden geladen…',
      openedPanel: 'Im Panel geöffnet ↗',
      directDone: 'Direkter Download ✓',
      fileDone: 'Lädt herunter ✓',
      failed: 'Fehlgeschlagen',
      downloading: 'Lädt',
      fetching: 'Daten werden geladen…',
      connErr: 'Verbindungsfehler.'
    },
    es: {
      mp4: 'Descargar MP4',
      mp3: 'MP3',
      mp3Main: 'Descargar MP3',
      openList: 'Abrir lista ↗',
      prepAudio: 'Preparando audio…',
      prepVideo: 'Preparando archivo…',
      openedPanel: 'Abierto en el panel ↗',
      directDone: 'Descarga directa ✓',
      fileDone: 'Descargando ✓',
      failed: 'No se pudo completar',
      downloading: 'Descargando',
      fetching: 'Obteniendo datos…',
      connErr: 'Error de conexión.'
    },
    fr: {
      mp4: 'Télécharger MP4',
      mp3: 'MP3',
      mp3Main: 'Télécharger MP3',
      openList: 'Ouvrir la liste ↗',
      prepAudio: 'Préparation audio…',
      prepVideo: 'Préparation…',
      openedPanel: 'Ouvert dans Linkten ↗',
      directDone: 'Téléchargement direct ✓',
      fileDone: 'Téléchargement ✓',
      failed: 'Échec',
      downloading: 'En cours',
      fetching: 'Chargement…',
      connErr: 'Erreur de connexion.'
    },
    pt: {
      mp4: 'Baixar MP4',
      mp3: 'MP3',
      mp3Main: 'Baixar MP3',
      openList: 'Abrir playlist ↗',
      prepAudio: 'Preparando áudio…',
      prepVideo: 'Preparando mídia…',
      openedPanel: 'Aberto no painel ↗',
      directDone: 'Baixando direto ✓',
      fileDone: 'Baixando ✓',
      failed: 'Falha ao concluir',
      downloading: 'Baixando',
      fetching: 'Carregando dados…',
      connErr: 'Falha na conexão.'
    }
  };

  function getCopy() {
    try {
      const code = (chrome?.i18n?.getUILanguage?.() || navigator?.language || 'tr').toLowerCase().split(/[-_]/)[0];
      return DOCK_COPY[code] || DOCK_COPY.tr;
    } catch {
      return DOCK_COPY.tr;
    }
  }

  function detectCanonicalVideo(raw) {
    if (!raw || typeof raw !== 'string') return null;
    try {
      const u = new URL(raw.trim());
      if (u.protocol !== 'https:' || u.username || u.password || u.port) return null;
      const host = u.hostname.toLowerCase();
      const path = u.pathname.replace(/\/+$/, '');

      if (host === 'youtu.be') {
        const m = path.match(/^\/([A-Za-z0-9_-]{11})$/);
        return m ? { url: `https://youtu.be/${m[1]}`, platform: 'YouTube', audioOnly: false, isCollection: false } : null;
      }
      if (['youtube.com', 'www.youtube.com', 'm.youtube.com', 'music.youtube.com'].includes(host)) {
        const isMusic = host === 'music.youtube.com';
        const v = u.searchParams.get('v') || '';
        if (path === '/watch' && /^[A-Za-z0-9_-]{11}$/.test(v)) {
          return { url: `https://www.youtube.com/watch?v=${v}`, platform: 'YouTube', audioOnly: isMusic, isCollection: false };
        }
        const sm = path.match(/^\/(shorts|embed)\/([A-Za-z0-9_-]{11})$/);
        if (sm) {
          return { url: `https://www.youtube.com/${sm[1]}/${sm[2]}`, platform: 'YouTube', audioOnly: false, isCollection: false };
        }
        const list = u.searchParams.get('list') || '';
        if (path === '/playlist' && /^(?!WL$|LL$)[A-Za-z0-9_-]{10,120}$/.test(list)) {
          return { url: `https://www.youtube.com/playlist?list=${list}`, platform: 'YouTube', audioOnly: isMusic, isCollection: true };
        }
        return null;
      }
      if (['open.spotify.com', 'play.spotify.com'].includes(host)) {
        const sp = path.match(/^(?:\/intl-[a-z]{2}(?:-[a-z]{2})?)?\/(track|playlist|album)\/([A-Za-z0-9]{10,32})$/i);
        if (!sp) return null;
        const kind = sp[1].toLowerCase();
        return {
          url: `https://open.spotify.com/${kind}/${sp[2]}`,
          platform: 'Spotify',
          audioOnly: true,
          isCollection: kind !== 'track'
        };
      }
      if (['x.com', 'www.x.com', 'twitter.com', 'www.twitter.com', 'mobile.twitter.com'].includes(host)) {
        const xm = path.match(/^\/((?:[^/]+\/status|i\/(?:web\/)?status)\/\d+(?:\/video\/\d+)?)/);
        return xm ? { url: `https://x.com/${xm[1]}`, platform: 'X' } : null;
      }
      if (['instagram.com', 'www.instagram.com'].includes(host)) {
        const im = path.match(/^\/(p|reel|reels|tv)\/([A-Za-z0-9_-]+)/);
        return im ? { url: `https://www.instagram.com/${im[1]}/${im[2]}/`, platform: 'Instagram' } : null;
      }
      if (['fb.watch', 'www.fb.watch'].includes(host)) {
        const fbw = path.match(/^\/([A-Za-z0-9._-]+)$/);
        return fbw ? { url: `https://${host}/${fbw[1]}`, platform: 'Facebook' } : null;
      }
      if (['facebook.com', 'www.facebook.com', 'm.facebook.com', 'web.facebook.com', 'mbasic.facebook.com'].includes(host)) {
        if (['/watch', '/watch/live', '/video.php', '/video/video.php'].includes(path)) {
          const vid = u.searchParams.get('v') || u.searchParams.get('video_id') || '';
          if (/^[A-Za-z0-9._-]+$/.test(vid)) {
            const param = u.searchParams.get('v') ? 'v' : 'video_id';
            return { url: `https://www.facebook.com${path}?${param}=${encodeURIComponent(vid)}`, platform: 'Facebook' };
          }
          return null;
        }
        if (path === '/video/embed') {
          const vid = u.searchParams.get('video_id') || '';
          return /^[A-Za-z0-9._-]+$/.test(vid)
            ? { url: `https://www.facebook.com/video/embed?video_id=${encodeURIComponent(vid)}`, platform: 'Facebook' }
            : null;
        }
        if (['/permalink.php', '/story.php'].includes(path)) {
          const story = u.searchParams.get('story_fbid') || u.searchParams.get('v') || '';
          if (/^[A-Za-z0-9._-]+$/.test(story)) {
            const p = new URLSearchParams();
            if (u.searchParams.get('story_fbid')) p.set('story_fbid', story);
            else p.set('v', story);
            if (u.searchParams.get('id')) p.set('id', u.searchParams.get('id'));
            return { url: `https://www.facebook.com${path}?${p.toString()}`, platform: 'Facebook' };
          }
          return null;
        }
        const fm = path.match(/^\/((?:reel|reels)\/[A-Za-z0-9._-]+|share\/(?:[rvp]\/)?[A-Za-z0-9._-]+|[^/]+\/videos\/(?:[^/]+\/)?[A-Za-z0-9._-]+|[^/]+\/posts\/[A-Za-z0-9._-]+|groups\/[^/]+\/(?:permalink|posts)\/[A-Za-z0-9._-]+(?:\/[A-Za-z0-9._-]+)?|events\/[A-Za-z0-9._-]+(?:\/posts\/[A-Za-z0-9._-]+)?)$/);
        return fm ? { url: `https://www.facebook.com/${fm[1]}`, platform: 'Facebook' } : null;
      }
      if (['tiktok.com', 'www.tiktok.com', 'm.tiktok.com'].includes(host)) {
        const tm = path.match(/^(\/@[\w.-]+\/(?:video|photo)\/\d+|\/t\/[A-Za-z0-9_-]+)$/);
        return tm ? { url: `https://www.tiktok.com${tm[1]}`, platform: 'TikTok' } : null;
      }
      if (['vm.tiktok.com', 'vt.tiktok.com'].includes(host)) {
        const vm = path.match(/^\/([A-Za-z0-9_-]+)$/);
        return vm ? { url: `https://${host}/${vm[1]}`, platform: 'TikTok' } : null;
      }
      if (host === 'v.redd.it' && /^\/[A-Za-z0-9]+$/.test(path)) {
        return { url: `https://${host}${u.pathname}`, platform: 'Reddit' };
      }
      if (['reddit.com', 'www.reddit.com', 'old.reddit.com', 'new.reddit.com', 'np.reddit.com'].includes(host)
        && /^\/(?:r\/[^/]+\/(?:comments|s)|user\/[^/]+\/comments|comments)\/[A-Za-z0-9]+(?:\/[^/]+)*$/.test(path)) {
        return { url: `https://${host}${u.pathname}`, platform: 'Reddit' };
      }
      if ((host === 'on.soundcloud.com' && /^\/[A-Za-z0-9_-]+$/.test(path))
        || (['soundcloud.com', 'www.soundcloud.com', 'm.soundcloud.com'].includes(host)
          && /^\/[A-Za-z0-9_.-]+\/(?:sets\/)?[A-Za-z0-9_.-]+$/.test(path))) {
        return { url: `https://${host}${u.pathname}`, platform: 'SoundCloud', audioOnly: true, isCollection: path.includes('/sets/') };
      }
      if ((host === 'clips.twitch.tv' && /^\/[A-Za-z0-9_-]+$/.test(path))
        || (['twitch.tv', 'www.twitch.tv', 'm.twitch.tv'].includes(host)
          && /^\/(?:[A-Za-z0-9_]+\/clip\/[A-Za-z0-9_-]+|videos\/\d+)$/.test(path))) {
        return { url: `https://${host}${u.pathname}`, platform: 'Twitch' };
      }
      if ((host === 'pin.it' && /^\/[A-Za-z0-9_-]+$/.test(path))
        || ((host === 'pinterest.com' || /^[a-z0-9-]+\.pinterest\.com$/.test(host))
          && /^\/pin\/[A-Za-z0-9_-]+$/.test(path))) {
        return { url: `https://${host}${u.pathname}`, platform: 'Pinterest' };
      }
      if (['threads.net', 'www.threads.net', 'threads.com', 'www.threads.com'].includes(host)
        && /^\/(?:@[^/]+\/post\/[A-Za-z0-9_-]+(?:\/media)?|t\/[A-Za-z0-9_-]+)$/.test(path)) {
        return { url: `https://${host}${u.pathname}`, platform: 'Threads' };
      }
      if (['bsky.app', 'www.bsky.app'].includes(host)
        && /^\/profile\/[^/]+\/post\/[A-Za-z0-9_-]+$/.test(path)) {
        return { url: `https://${host}${u.pathname}`, platform: 'Bluesky' };
      }
      if ((host === 'player.vimeo.com' && /^\/video\/\d+$/.test(path))
        || (['vimeo.com', 'www.vimeo.com'].includes(host)
          && /^\/(?:\d+(?:\/[A-Za-z0-9]+)?|channels\/[^/]+\/\d+)$/.test(path))) {
        return { url: `https://${host}${u.pathname}`, platform: 'Vimeo' };
      }
      return null;
    } catch {
      return null;
    }
  }

  function ensureWidget() {
    if (hostEl && document.documentElement.contains(hostEl)) return;
    const copy = getCopy();
    hostEl = document.createElement('div');
    hostEl.id = 'akis-quick-host';
    shadow = hostEl.attachShadow({ mode: 'closed' });

    const style = document.createElement('style');
    style.textContent = `
      :host {
        all: initial;
        position: fixed;
        right: 18px;
        bottom: 18px;
        z-index: 2147483646;
        font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", system-ui, sans-serif;
        color-scheme: dark;
      }
      .akis-dock {
        display: inline-flex;
        align-items: center;
        gap: 7px;
        padding: 6px 8px 6px 10px;
        border-radius: 999px;
        background: linear-gradient(145deg, rgba(255,255,255,.09), rgba(255,255,255,.025) 55%), rgba(10, 11, 14, .88);
        border: 1px solid rgba(255, 255, 255, .14);
        border-top-color: rgba(255, 255, 255, .28);
        box-shadow: 0 18px 44px rgba(0, 0, 0, .52), inset 0 1px 0 rgba(255, 255, 255, .06);
        backdrop-filter: blur(22px);
        -webkit-backdrop-filter: blur(22px);
        color: #f6f6f7;
        font-size: 12px;
        line-height: 1;
        user-select: none;
        transition: border-color .18s ease, transform .18s cubic-bezier(.16,1,.3,1);
      }
      .akis-dock:hover {
        border-color: rgba(255, 255, 255, .28);
      }
      .akis-dock[hidden] {
        display: none !important;
      }
      .brand {
        display: inline-flex;
        align-items: center;
        gap: 6.5px;
        font-weight: 660;
        letter-spacing: -.02em;
        color: #f6f6f7;
        padding-right: 3px;
      }
      .brand svg {
        width: 19px;
        height: 19px;
        flex: none;
      }
      .actions {
        display: inline-flex;
        align-items: center;
        gap: 5px;
      }
      button {
        font: inherit;
        cursor: pointer;
        border: 1px solid rgba(255, 255, 255, .14);
        border-radius: 999px;
        background: rgba(255, 255, 255, .06);
        color: #f6f6f7;
        padding: 6.5px 11.5px;
        font-size: 11.5px;
        font-weight: 620;
        display: inline-flex;
        align-items: center;
        gap: 5px;
        transition: background .15s ease, color .15s ease, transform .14s ease, border-color .15s ease;
      }
      button[hidden] {
        display: none !important;
      }
      button.primary {
        background: #f6f6f7;
        color: #0f1014;
        border-color: transparent;
      }
      button.primary:hover {
        background: #ffffff;
        transform: translateY(-1px);
      }
      button.secondary:hover {
        background: rgba(255, 255, 255, .14);
        border-color: rgba(255, 255, 255, .28);
      }
      button.close {
        padding: 0;
        width: 23px;
        height: 23px;
        justify-content: center;
        color: #9ea0aa;
        background: transparent;
        border-color: transparent;
      }
      button.close:hover {
        color: #f6f6f7;
        background: rgba(255, 255, 255, .09);
      }
      button:disabled {
        opacity: .55;
        cursor: wait;
        transform: none;
      }
      .status-text {
        font-size: 11.5px;
        color: #d6d8df;
        font-weight: 560;
        padding: 0 6px;
        white-space: nowrap;
        font-variant-numeric: tabular-nums;
      }
      @media (prefers-reduced-motion: reduce) {
        .akis-dock, button { transition: none !important; }
      }
    `;

    const dock = document.createElement('div');
    dock.className = 'akis-dock';
    dock.hidden = true;
    dock.innerHTML = `
      <span class="brand" title="Linkten">
        <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 48 48" aria-hidden="true">
          <rect width="48" height="48" rx="14" fill="#f6f6f7"/>
          <g fill="none" stroke="#101114" stroke-width="3.6" stroke-linecap="round" stroke-linejoin="round">
            <path d="M14.5 13v17.5q0 4 4 4h15"/>
            <path d="M33 14 22.5 24.5"/>
            <path d="M22.5 17.5v7h7"/>
          </g>
        </svg>
        <span>Linkten</span>
      </span>
      <div class="actions" id="actionGroup">
        <button type="button" class="primary" id="btnMp4">${copy.mp4}</button>
        <button type="button" class="secondary" id="btnMp3">${copy.mp3}</button>
      </div>
      <span class="status-text" id="statusLabel" hidden></span>
      <button type="button" class="close" id="btnDismiss" aria-label="Close">✕</button>
    `;

    shadow.append(style, dock);
    document.documentElement.appendChild(hostEl);

    const btnMp4 = shadow.getElementById('btnMp4');
    const btnMp3 = shadow.getElementById('btnMp3');
    const btnDismiss = shadow.getElementById('btnDismiss');

    btnMp4.addEventListener('click', (e) => {
      if (e && e.isTrusted === false) return;
      triggerQuick('video', 'best');
    });
    btnMp3.addEventListener('click', (e) => {
      if (e && e.isTrusted === false) return;
      triggerQuick('audio', 320);
    });
    btnDismiss.addEventListener('click', (e) => {
      if (e && e.isTrusted === false) return;
      dismissedForUrl = lastCanonicalUrl;
      dock.hidden = true;
    });
  }

  function configureButtonsForMedia(detected) {
    if (!shadow || !detected) return;
    const copy = getCopy();
    const btnMp4 = shadow.getElementById('btnMp4');
    const btnMp3 = shadow.getElementById('btnMp3');
    if (!btnMp4 || !btnMp3) return;
    if (detected.isCollection) {
      btnMp4.hidden = false;
      btnMp4.className = 'primary';
      btnMp4.textContent = copy.openList;
      btnMp3.hidden = true;
    } else if (detected.audioOnly || detected.platform === 'Spotify' || detected.platform === 'SoundCloud') {
      btnMp4.hidden = true;
      btnMp3.hidden = false;
      btnMp3.className = 'primary';
      btnMp3.textContent = copy.mp3Main;
    } else {
      btnMp4.hidden = false;
      btnMp4.className = 'primary';
      btnMp4.textContent = copy.mp4;
      btnMp3.hidden = false;
      btnMp3.className = 'secondary';
      btnMp3.textContent = copy.mp3;
    }
  }

  function showStatus(text, isDone = false) {
    if (!shadow) return;
    clearTimeout(statusResetTimer);
    const actionGroup = shadow.getElementById('actionGroup');
    const statusLabel = shadow.getElementById('statusLabel');
    actionGroup.hidden = true;
    statusLabel.hidden = false;
    statusLabel.textContent = text;
    if (isDone) {
      busy = false;
      statusResetTimer = setTimeout(() => {
        statusLabel.hidden = true;
        actionGroup.hidden = false;
      }, 3600);
    }
  }

  function triggerQuick(mode, quality) {
    if (busy || !lastCanonicalUrl) return;
    const copy = getCopy();
    busy = true;
    const isAudio = mode === 'audio' || lastPlatform === 'Spotify' || lastPlatform === 'SoundCloud';
    showStatus(isAudio ? copy.prepAudio : copy.prepVideo, false);
    chrome.runtime.sendMessage(
      { type: 'AKIS_QUICK_DOWNLOAD', url: lastCanonicalUrl, mode: isAudio ? 'audio' : mode, quality },
      (res) => {
        if (chrome.runtime.lastError || !res || !res.ok) {
          const errMsg = (res && res.error) || copy.connErr;
          showStatus(errMsg, true);
          return;
        }
        if (res.openedPanel) {
          showStatus(copy.openedPanel, true);
        }
      }
    );
  }

  function evaluateCurrentUrl() {
    ensureWidget();
    const dock = shadow && shadow.querySelector('.akis-dock');
    if (!dock) return;
    if (!enabled) {
      dock.hidden = true;
      return;
    }
    const detected = detectCanonicalVideo(location.href);
    if (!detected) {
      lastCanonicalUrl = '';
      lastPlatform = '';
      dock.hidden = true;
      return;
    }
    if (detected.url !== lastCanonicalUrl) {
      lastCanonicalUrl = detected.url;
      lastPlatform = detected.platform;
      configureButtonsForMedia(detected);
      if (!busy) {
        shadow.getElementById('statusLabel').hidden = true;
        shadow.getElementById('actionGroup').hidden = false;
      }
    }
    dock.hidden = dismissedForUrl === lastCanonicalUrl;
  }

  chrome.storage.local.get(['inPageButton'], (res) => {
    enabled = res.inPageButton !== false;
    evaluateCurrentUrl();
  });

  chrome.storage.onChanged.addListener((changes, area) => {
    if (area === 'local' && changes.inPageButton) {
      enabled = changes.inPageButton.newValue !== false;
      evaluateCurrentUrl();
    }
  });

  chrome.runtime.onMessage.addListener((msg) => {
    if (!msg || msg.type !== 'AKIS_JOB_UPDATE') return;
    ensureWidget();
    const copy = getCopy();
    if (msg.status === 'complete') {
      showStatus(msg.stage1 ? copy.directDone : copy.fileDone, true);
    } else if (msg.status === 'error' || msg.status === 'cancelled') {
      showStatus(msg.error || copy.failed, true);
    } else if (msg.status === 'downloading' && typeof msg.progress === 'number') {
      showStatus(`${copy.downloading} · %${Math.round(msg.progress)}`, false);
    } else if (msg.status === 'inspecting' || msg.status === 'queued') {
      showStatus(copy.fetching, false);
    }
  });

  let lastHref = location.href;
  let mutationTimer = null;

  function checkHrefChange() {
    mutationTimer = null;
    if (location.href !== lastHref) {
      lastHref = location.href;
      evaluateCurrentUrl();
    }
  }

  if (window.navigation && typeof window.navigation.addEventListener === 'function') {
    window.navigation.addEventListener('navigate', () => {
      setTimeout(() => {
        lastHref = location.href;
        evaluateCurrentUrl();
      }, 60);
    });
  } else {
    const observer = new MutationObserver(() => {
      if (mutationTimer !== null) return;
      mutationTimer = setTimeout(checkHrefChange, 250);
    });
    observer.observe(document.documentElement, { childList: true, subtree: true });
  }
  window.addEventListener('popstate', () => {
    lastHref = location.href;
    evaluateCurrentUrl();
  });
})();
