const { ipcRenderer } = require('electron');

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
