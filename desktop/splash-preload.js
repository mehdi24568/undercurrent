"use strict";
const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("splash", {
  onStatus: (fn) => ipcRenderer.on("status", (_e, s) => fn(s)),
  retry: () => ipcRenderer.invoke("uc:splash-retry"),
  openLogs: () => ipcRenderer.invoke("uc:splash-logs"),
});
