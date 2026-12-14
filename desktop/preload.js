const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("netragraphDesktop", {
  onStatus: (cb) => ipcRenderer.on("desktop-status", (_ev, payload) => cb(payload)),
  retryStartup: () => ipcRenderer.send("desktop-retry"),
  openExternal: (url) => ipcRenderer.send("desktop-open-external", url),
});
