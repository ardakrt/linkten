const { contextBridge, ipcRenderer } = require('electron');

contextBridge.exposeInMainWorld('akisDesktop', {
  windowAction: (action) => ipcRenderer.invoke('akis:window-action', action),
  api: (path, body) => ipcRenderer.invoke('akis:api', { path, body }),
  downloadFile: (payload) => ipcRenderer.invoke('akis:download-file', payload),
  previewAudio: (jobId) => ipcRenderer.invoke('akis:preview-audio', jobId),
  getConfig: () => ipcRenderer.invoke('akis:get-config'),
  updateConfig: (patch) => ipcRenderer.invoke('akis:update-config', patch),
  chooseFolder: () => ipcRenderer.invoke('akis:choose-folder'),
  openFolder: (targetPath) => ipcRenderer.invoke('akis:open-folder', targetPath),
  openFile: (filePath) => ipcRenderer.invoke('akis:open-file', filePath),
  readClipboard: () => ipcRenderer.invoke('akis:read-clipboard'),
  setTaskbarProgress: (value) => ipcRenderer.invoke('akis:set-progress', value),
  onWindowState: (cb) => {
    const handler = (_event, state) => cb(state);
    ipcRenderer.on('akis:window-state', handler);
    return () => ipcRenderer.removeListener('akis:window-state', handler);
  },
  onClipboardVideo: (cb) => {
    const handler = (_event, info) => cb(info);
    ipcRenderer.on('akis:clipboard-video', handler);
    return () => ipcRenderer.removeListener('akis:clipboard-video', handler);
  },
  onLocalDownloadProgress: (cb) => {
    const handler = (_event, info) => cb(info);
    ipcRenderer.on('akis:local-download-progress', handler);
    return () => ipcRenderer.removeListener('akis:local-download-progress', handler);
  }
});
