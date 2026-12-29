// The one thing the interface may ask of the desktop shell. No Node access, no file paths accepted from the page.
"use strict";
const { contextBridge, ipcRenderer } = require("electron");

contextBridge.exposeInMainWorld("undercurrentDesktop", { openDataFolder: () => ipcRenderer.invoke("uc:open-data") });
