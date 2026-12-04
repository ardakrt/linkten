(() => {
  if (window.__akisContentLoaded) return;
  window.__akisContentLoaded = true;

  let enabled = true;
  let lastCanonicalUrl = '';
  let dismissedForUrl = '';
  let hostEl = null;
  let shadow = null;
  let statusResetTimer = null;
  let busy = false;

  function detectCanonicalVideo(raw) {
    if (!raw || typeof raw !== 'string') return null;
    try {
      const u = new URL(raw.trim());
      if (u.protocol !== 'https:') return null;
      const host = u.hostname.toLowerCase();
      const path = u.pathname.replace(/\/+$/, '');

      if (host === 'youtu.be') {
        const m = path.match(/^\/([A-Za-z0-9_-]{11})$/);
        return m ? { url: `https://youtu.be/${m[1]}`, platform: 'YouTube' } : null;
      }
      if (['youtube.com', 'www.youtube.com', 'm.youtube.com', 'music.youtube.com'].includes(host)) {
        const v = u.searchParams.get('v') || '';
        if (path === '/watch' && /^[A-Za-z0-9_-]{11}$/.test(v)) {
          return { url: `https://www.youtube.com/watch?v=${v}`, platform: 'YouTube' };
        }
        const sm = path.match(/^\/(shorts|embed)\/([A-Za-z0-9_-]{11})$/);
        if (sm) {
          return { url: `https://www.youtube.com/${sm[1]}/${sm[2]}`, platform: 'YouTube' };
        }
        const list = u.searchParams.get('list') || '';
        if (path === '/playlist' && /^(?!WL$|LL$)[A-Za-z0-9_-]{10,120}$/.test(list)) {
          return { url: `https://www.youtube.com/playlist?list=${list}`, platform: 'YouTube' };
        }
        return null;
      }
      if (['open.spotify.com', 'play.spotify.com'].includes(host)) {
        const sp = path.match(/^(?:\/intl-[a-z]{2}(?:-[a-z]{2})?)?\/(track|playlist|album)\/([A-Za-z0-9]{10,32})$/i);
        return sp ? { url: `https://open.spotify.com/${sp[1].toLowerCase()}/${sp[2]}`, platform: 'Spotify' } : null;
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
        return { url: raw.trim(), platform: 'Reddit' };
      }
      if (['reddit.com', 'www.reddit.com', 'old.reddit.com', 'new.reddit.com', 'np.reddit.com'].includes(host)
        && /^\/(?:r\/[^/]+\/(?:comments|s)|user\/[^/]+\/comments|comments)\/[A-Za-z0-9]+(?:\/[^/]+)*$/.test(path)) {
        return { url: raw.trim(), platform: 'Reddit' };
      }
      if ((host === 'on.soundcloud.com' && /^\/[A-Za-z0-9_-]+$/.test(path))
        || (['soundcloud.com', 'www.soundcloud.com', 'm.soundcloud.com'].includes(host)
          && /^\/[A-Za-z0-9_.-]+\/(?:sets\/)?[A-Za-z0-9_.-]+$/.test(path))) {
        return { url: raw.trim(), platform: 'SoundCloud' };
      }
      if ((host === 'clips.twitch.tv' && /^\/[A-Za-z0-9_-]+$/.test(path))
        || (['twitch.tv', 'www.twitch.tv', 'm.twitch.tv'].includes(host)
          && /^\/(?:[A-Za-z0-9_]+\/clip\/[A-Za-z0-9_-]+|videos\/\d+)$/.test(path))) {
        return { url: raw.trim(), platform: 'Twitch' };
      }
      if ((host === 'pin.it' && /^\/[A-Za-z0-9_-]+$/.test(path))
        || ((host === 'pinterest.com' || /^[a-z0-9-]+\.pinterest\.com$/.test(host))
          && /^\/pin\/[A-Za-z0-9_-]+$/.test(path))) {
        return { url: raw.trim(), platform: 'Pinterest' };
      }
      if (['threads.net', 'www.threads.net', 'threads.com', 'www.threads.com'].includes(host)
        && /^\/(?:@[^/]+\/post\/[A-Za-z0-9_-]+(?:\/media)?|t\/[A-Za-z0-9_-]+)$/.test(path)) {
        return { url: raw.trim(), platform: 'Threads' };
      }
      if (['bsky.app', 'www.bsky.app'].includes(host)
        && /^\/profile\/[^/]+\/post\/[A-Za-z0-9_-]+$/.test(path)) {
        return { url: raw.trim(), platform: 'Bluesky' };
      }
      if ((host === 'player.vimeo.com' && /^\/video\/\d+$/.test(path))
        || (['vimeo.com', 'www.vimeo.com'].includes(host)
          && /^\/(?:\d+(?:\/[A-Za-z0-9]+)?|channels\/[^/]+\/\d+)$/.test(path))) {
        return { url: raw.trim(), platform: 'Vimeo' };
      }
      return null;
    } catch {
      return null;
    }
  }

  function ensureWidget() {
    if (hostEl && document.documentElement.contains(hostEl)) return;
    hostEl = document.createElement('div');
    hostEl.id = 'akis-quick-host';
    shadow = hostEl.attachShadow({ mode: 'open' });

    const style = document.createElement('style');
    style.textContent = `
      :host {
        all: initial;
        position: fixed;
        right: 20px;
        bottom: 20px;
        z-index: 2147483646;
        font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
        color-scheme: dark;
      }
      .akis-dock {
        display: inline-flex;
        align-items: center;
        gap: 8px;
        padding: 7px 9px 7px 11px;
        border-radius: 100px;
        background: linear-gradient(135deg, rgba(255,255,255,.09), rgba(255,255,255,.03) 55%), rgba(12, 13, 16, .84);
        border: 1px solid rgba(255, 255, 255, .14);
        border-top-color: rgba(255, 255, 255, .28);
        box-shadow: 0 18px 46px rgba(0, 0, 0, .55), inset 0 1px 0 rgba(255, 255, 255, .06);
        backdrop-filter: blur(22px);
        -webkit-backdrop-filter: blur(22px);
        color: #f6f6f7;
        font-size: 12px;
        line-height: 1;
        user-select: none;
        transition: transform .2s cubic-bezier(.16,1,.3,1), opacity .2s ease, border-color .2s ease;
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
        gap: 7px;
        font-weight: 650;
        letter-spacing: -.02em;
        color: #f6f6f7;
        padding-right: 4px;
      }
      .brand svg {
        width: 20px;
        height: 20px;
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
        border-radius: 100px;
        background: rgba(255, 255, 255, .06);
        color: #f6f6f7;
        padding: 7px 12px;
        font-size: 11.5px;
        font-weight: 600;
        display: inline-flex;
        align-items: center;
        gap: 5px;
        transition: background .16s ease, color .16s ease, transform .16s ease, border-color .16s ease;
      }
      button.primary {
        background: #f2f2f4;
        color: #111216;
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
        padding: 6px;
        width: 24px;
        height: 24px;
        justify-content: center;
        color: #a9abb3;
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
        color: #d5d7de;
        font-weight: 550;
        padding: 0 6px;
        white-space: nowrap;
        font-variant-numeric: tabular-nums;
      }
    `;

    const dock = document.createElement('div');
    dock.className = 'akis-dock';
    dock.hidden = true;
    dock.innerHTML = `
      <span class="brand" title="Linkten Hızlı İndir">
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
        <button type="button" class="primary" id="btnMp4" title="Kaynak kalitesinde MP4 indir">MP4 İndir</button>
        <button type="button" class="secondary" id="btnMp3" title="320 kbps MP3 ses indir">MP3</button>
      </div>
      <span class="status-text" id="statusLabel" hidden></span>
      <button type="button" class="close" id="btnDismiss" title="Bu videoda gizle" aria-label="Kapat">✕</button>
    `;

    shadow.append(style, dock);
    document.documentElement.appendChild(hostEl);

    const btnMp4 = shadow.getElementById('btnMp4');
    const btnMp3 = shadow.getElementById('btnMp3');
    const btnDismiss = shadow.getElementById('btnDismiss');

    btnMp4.addEventListener('click', () => triggerQuick('video', 'best'));
    btnMp3.addEventListener('click', () => triggerQuick('audio', 320));
    btnDismiss.addEventListener('click', () => {
      dismissedForUrl = lastCanonicalUrl;
      dock.hidden = true;
    });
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
    busy = true;
    showStatus(mode === 'audio' ? 'MP3 hazırlanıyor…' : 'Video hazırlanıyor…', false);
    chrome.runtime.sendMessage(
      { type: 'AKIS_QUICK_DOWNLOAD', url: lastCanonicalUrl, mode, quality },
      (res) => {
        if (chrome.runtime.lastError || !res || !res.ok) {
          const errMsg = (res && res.error) || 'Bağlantı kurulamadı.';
          showStatus(errMsg, true);
          return;
        }
        if (res.openedPanel) {
          showStatus('Giriş için panel açıldı', true);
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
      dock.hidden = true;
      return;
    }
    if (detected.url !== lastCanonicalUrl) {
      lastCanonicalUrl = detected.url;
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
    if (msg.status === 'complete') {
      showStatus(msg.stage1 ? 'Sekmeden doğrudan indiriliyor ✓' : 'Dosya indiriliyor ✓', true);
    } else if (msg.status === 'error' || msg.status === 'cancelled') {
      showStatus(msg.error || 'İşlem tamamlanamadı', true);
    } else if (msg.status === 'downloading' && typeof msg.progress === 'number') {
      showStatus(`İndiriliyor · %${Math.round(msg.progress)}`, false);
    } else if (msg.status === 'inspecting' || msg.status === 'queued') {
      showStatus('Video bilgileri alınıyor…', false);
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
