// Exposes a minimal, read-mostly API to the web interface. No Node access, no file paths accepted from the page.
"use strict";
const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("undercurrentDesktop", {
  info: () => ipcRenderer.invoke("uc:info"),
  openLogs: () => ipcRenderer.invoke("uc:open-logs"),
  openDataFolder: () => ipcRenderer.invoke("uc:open-data"),
  restart: () => ipcRenderer.invoke("uc:restart"),
});
