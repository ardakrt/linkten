const { ipcRenderer, contextBridge } = require('electron');

const LOCAL_PROGRESS_CHANNEL = 'akis:local-progress';

contextBridge.exposeInMainWorld('akisDesktop', {
  isDesktop: true,
  startGoogleAuth: () => ipcRenderer.invoke('akis:start-google-auth'),
  startLocalDownload: (opts) => ipcRenderer.invoke('akis:start-local-download', opts),
  cancelLocalDownload: (id) => ipcRenderer.invoke('akis:cancel-local-download', id),
  onLocalProgress: (callback) => {
    if (typeof callback !== 'function') return () => {};
    const handler = (_event, payload) => callback(payload);
    ipcRenderer.on(LOCAL_PROGRESS_CHANNEL, handler);
    return () => ipcRenderer.removeListener(LOCAL_PROGRESS_CHANNEL, handler);
  },
  openLocalFile: (filePath) => ipcRenderer.invoke('akis:open-local-file', filePath),
  showLocalFolder: (filePath) => ipcRenderer.invoke('akis:show-local-folder', filePath)
});

let updateHost = null;
let updateShadow = null;
let hideTimer = null;

function ensureUpdateToast() {
  if (updateHost && document.documentElement.contains(updateHost)) return;
  updateHost = document.createElement('div');
  updateHost.id = 'akis-desktop-updater';
  updateShadow = updateHost.attachShadow({ mode: 'open' });

  const style = document.createElement('style');
  style.textContent = `
    :host {
      all: initial;
      position: fixed;
      right: 22px;
      bottom: 22px;
      z-index: 2147483646;
      font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
      color-scheme: dark;
    }
    .card {
      min-width: 260px;
      max-width: 340px;
      padding: 13px 15px;
      border-radius: 18px;
      background: linear-gradient(135deg, rgba(255,255,255,.09), rgba(255,255,255,.025) 55%), rgba(12, 13, 16, .88);
      border: 1px solid rgba(255, 255, 255, .14);
      border-top-color: rgba(255, 255, 255, .28);
      box-shadow: 0 20px 50px rgba(0, 0, 0, .55), inset 0 1px 0 rgba(255, 255, 255, .06);
      backdrop-filter: blur(22px);
      -webkit-backdrop-filter: blur(22px);
      color: #f6f6f7;
      font-size: 12.5px;
      line-height: 1.45;
      user-select: none;
    }
    .card[hidden] {
      display: none !important;
    }
    .head {
      display: flex;
      align-items: center;
      justify-content: space-between;
      gap: 10px;
      font-weight: 600;
    }
    .sub {
      color: #a9abb3;
      font-size: 11.5px;
      margin-top: 4px;
      font-variant-numeric: tabular-nums;
    }
    .bar {
      height: 3px;
      width: 100%;
      margin-top: 9px;
      border-radius: 3px;
      background: rgba(255, 255, 255, .13);
      overflow: hidden;
    }
    .fill {
      height: 100%;
      width: 100%;
      background: #f2f2f4;
      transform: scaleX(0);
      transform-origin: left center;
      transition: transform .35s linear;
    }
    .actions {
      display: flex;
      align-items: center;
      gap: 8px;
      margin-top: 11px;
    }
    button {
      font: inherit;
      cursor: pointer;
      border-radius: 10px;
      border: 1px solid rgba(255, 255, 255, .14);
      background: rgba(255, 255, 255, .06);
      color: #f6f6f7;
      padding: 7px 12px;
      font-size: 11.5px;
      font-weight: 650;
      transition: background .16s ease, transform .16s ease;
    }
    button.primary {
      background: #f2f2f4;
      color: #111216;
      border-color: transparent;
      flex: 1;
    }
    button.primary:hover {
      background: #ffffff;
      transform: translateY(-1px);
    }
    button.quiet:hover {
      background: rgba(255, 255, 255, .12);
    }
  `;

  const card = document.createElement('div');
  card.className = 'card';
  card.id = 'toastCard';
  card.hidden = true;
  card.innerHTML = `
    <div class="head"><span id="toastTitle">Linkten Güncelleme</span></div>
    <div class="sub" id="toastSub"></div>
    <div class="bar" id="toastBar" hidden><div class="fill" id="toastFill"></div></div>
    <div class="actions" id="toastActions" hidden>
      <button type="button" class="primary" id="btnInstall">Yeniden başlat ve kur</button>
      <button type="button" class="quiet" id="btnLater">Sonra</button>
    </div>
  `;

  updateShadow.append(style, card);
  document.documentElement.appendChild(updateHost);

  updateShadow.getElementById('btnInstall').addEventListener('click', () => {
    ipcRenderer.send('akis:install-update');
  });
  updateShadow.getElementById('btnLater').addEventListener('click', () => {
    card.hidden = true;
  });
}

window.addEventListener('DOMContentLoaded', () => {
  const syncThemeOverlay = () => {
    const theme = document.documentElement.dataset.theme || 'dark';
    ipcRenderer.send('akis:theme-changed', theme);
  };

  syncThemeOverlay();
  const observer = new MutationObserver(syncThemeOverlay);
  observer.observe(document.documentElement, {
    attributes: true,
    attributeFilter: ['data-theme']
  });

  const aboutClient = document.getElementById('aboutClient');
  if (aboutClient) {
    const platNames = { win32: 'Windows', darwin: 'macOS', linux: 'Linux' };
    aboutClient.textContent = 'Masaüstü Uygulaması';
    ipcRenderer
      .invoke('akis:get-app-info')
      .then((info) => {
        const osLabel = platNames[info?.platform] || 'Masaüstü';
        aboutClient.textContent = `Masaüstü Uygulaması (${osLabel})`;
        const ver = `v${info?.version || '1.0.0'}`;
        const vEl = document.getElementById('aboutVersion');
        const bEl = document.getElementById('aboutVersionBadge');
        if (vEl) vEl.textContent = ver;
        if (bEl) bEl.textContent = ver;
      })
      .catch(() => {});

    const updaterBox = document.getElementById('aboutDesktopUpdater');
    const checkBtn = document.getElementById('aboutCheckUpdate');
    const notice = document.getElementById('aboutUpdateNotice');
    if (updaterBox) updaterBox.hidden = false;
    if (checkBtn) {
      checkBtn.addEventListener('click', () => {
        if (notice) notice.textContent = 'GitHub üzerinden denetleniyor…';
        ipcRenderer.send('akis:check-updates');
      });
    }
  }
});

ipcRenderer.on('akis:paste-url', (_event, url) => {
  if (!url) return;
  const input = document.getElementById('url');
  if (input && !document.getElementById('panel')?.hidden) {
    input.value = url;
    input.focus();
    input.dispatchEvent(new Event('input', { bubbles: true }));
  } else {
    location.hash = 'url=' + encodeURIComponent(url);
  }
});

ipcRenderer.on('akis:update-status', (_event, payload) => {
  if (!payload || !payload.state) return;
  ensureUpdateToast();
  clearTimeout(hideTimer);

  const card = updateShadow.getElementById('toastCard');
  const title = updateShadow.getElementById('toastTitle');
  const sub = updateShadow.getElementById('toastSub');
  const bar = updateShadow.getElementById('toastBar');
  const fill = updateShadow.getElementById('toastFill');
  const actions = updateShadow.getElementById('toastActions');
  const aboutNotice = document.getElementById('aboutUpdateNotice');

  if (payload.state === 'available') {
    card.hidden = false;
    title.textContent = `Yeni sürüm bulundu (v${payload.version})`;
    sub.textContent = 'Arka planda indiriliyor…';
    bar.hidden = false;
    fill.style.transform = 'scaleX(0.05)';
    actions.hidden = true;
    if (aboutNotice) aboutNotice.textContent = `Yeni sürüm (v${payload.version}) indiriliyor…`;
  } else if (payload.state === 'progress') {
    card.hidden = false;
    const pct = Math.max(0, Math.min(100, Math.round(payload.percent || 0)));
    title.textContent = `Güncelleme indiriliyor`;
    sub.textContent = `%${pct} tamamlandı`;
    bar.hidden = false;
    fill.style.transform = `scaleX(${pct / 100})`;
    actions.hidden = true;
    if (aboutNotice) aboutNotice.textContent = `İndiriliyor (%${pct})`;
  } else if (payload.state === 'downloaded') {
    card.hidden = false;
    title.textContent = `Yeni sürüm hazır (v${payload.version})`;
    sub.textContent = 'Uygulama yeniden başlatıldığında kurulacak.';
    bar.hidden = true;
    actions.hidden = false;
    if (aboutNotice) aboutNotice.textContent = `Yeni sürüm hazır (v${payload.version}).`;
  } else if (payload.state === 'up-to-date' && payload.manual) {
    card.hidden = false;
    title.textContent = 'Linkten güncel ✓';
    sub.textContent = `Mevcut sürüm: v${payload.version || '1.0.0'}`;
    bar.hidden = true;
    actions.hidden = true;
    if (aboutNotice) aboutNotice.textContent = `En güncel sürümdesin (v${payload.version || '1.0.0'}).`;
    hideTimer = setTimeout(() => {
      card.hidden = true;
    }, 3500);
  } else if (payload.state === 'error' && payload.manual) {
    card.hidden = false;
    title.textContent = 'Güncelleme denetlenemedi';
    sub.textContent = payload.message || 'Daha sonra tekrar dene.';
    bar.hidden = true;
    actions.hidden = true;
    if (aboutNotice) aboutNotice.textContent = payload.message || 'Güncelleme denetlenemedi.';
    hideTimer = setTimeout(() => {
      card.hidden = true;
    }, 4000);
  }
});
