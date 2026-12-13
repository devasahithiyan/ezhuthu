const { contextBridge, ipcRenderer } = require('electron');
contextBridge.exposeInMainWorld('ezhuthu', {
  openTeacher: () => ipcRenderer.invoke('openTeacher'),
  openStudent: () => ipcRenderer.invoke('openStudent'),
  openData: () => ipcRenderer.invoke('openData'),
  getState: () => ipcRenderer.invoke('getState'),
  setLan: on => ipcRenderer.invoke('setLan', !!on),
  joinTeacher: addr => ipcRenderer.invoke('joinTeacher', String(addr || ''))
});
