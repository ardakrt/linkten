const { ipcRenderer } = require('electron');

window.addEventListener('DOMContentLoaded', () => {
  const style = document.createElement('style');
  style.textContent = `
    body::before {
      content: "";
      position: fixed;
      top: 0;
      left: 0;
      right: 140px;
      height: 36px;
      -webkit-app-region: drag;
      z-index: 9999;
      pointer-events: none;
    }
    header {
      -webkit-app-region: drag;
      padding-right: 148px !important;
    }
    header a,
    header button,
    header nav,
    .account-controls,
    input,
    button,
    a,
    select,
    textarea,
    summary,
    label,
    .filter-select {
      -webkit-app-region: no-drag;
    }
    #installApp,
    #installHelp,
    .install-area {
      display: none !important;
    }
  `;
  document.head.appendChild(style);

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
