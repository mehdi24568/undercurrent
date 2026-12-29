// Undercurrent desktop shell (Electron main process).
//
// Starts the bundled Python backend on a free loopback port, protects it with a per-session token
// (a cookie only this app's window holds), shows a startup screen while it initialises, and loads the
// web interface from it. User data lives in the operating system's app-data folder, never in the
// installation directory, so upgrades and reinstalls keep it.
"use strict";

const { app, BrowserWindow, Menu, dialog, ipcMain, session, shell } = require("electron");
const { spawn, execFile } = require("node:child_process");
const crypto = require("node:crypto");
const fs = require("node:fs");
const http = require("node:http");
const net = require("node:net");
const path = require("node:path");

const IS_DEV = !app.isPackaged;
const USER = app.getPath("userData");
const DATA_DIR = path.join(USER, "data");
const LOG_DIR = path.join(USER, "logs");
const TOKEN = crypto.randomBytes(32).toString("hex");
const SECOND_TRY = "--second-try";

let backend = null;
let port = 0;
let mainWin = null;
let splash = null;
let splashShown = false;
let quitting = false;
let restarting = false;

fs.mkdirSync(LOG_DIR, { recursive: true });
const shellLog = fs.createWriteStream(path.join(LOG_DIR, "desktop.log"), { flags: "a" });
function log(...a) { shellLog.write(`${new Date().toISOString()} ${a.join(" ")}\n`); }

function freePort() {
  return new Promise((resolve, reject) => {
    const s = net.createServer();
    s.unref();
    s.on("error", reject);
    s.listen(0, "127.0.0.1", () => { const p = s.address().port; s.close(() => resolve(p)); });
  });
}

function backendCommand() {
  if (IS_DEV) {
    const repo = path.join(__dirname, "..");
    const py = process.platform === "win32" ? path.join(repo, ".venv", "Scripts", "python.exe") : path.join(repo, ".venv", "bin", "python");
    return { cmd: py, args: ["-m", "undercurrent", "desktop"], cwd: path.join(repo, "backend"), frontend: path.join(repo, "frontend", "dist") };
  }
  const res = process.resourcesPath;
  const exe = process.platform === "win32" ? "undercurrent-backend.exe" : "undercurrent-backend";
  return { cmd: path.join(res, "backend", exe), args: ["desktop"], cwd: path.join(res, "backend"), frontend: path.join(res, "frontend") };
}

async function startBackend() {
  port = await freePort();
  const c = backendCommand();
  const env = {
    ...process.env,
    UC_DATA_DIR: DATA_DIR, UC_FRONTEND_DIST: c.frontend, UC_DESKTOP_TOKEN: TOKEN,
    UC_LOG_FILE: path.join(LOG_DIR, "backend.log"), UC_HOST: "127.0.0.1", UC_ACCESS_KEY: "",
    UC_CORS_ORIGINS: "", PYTHONUNBUFFERED: "1", PYTHONIOENCODING: "utf-8",
  };
  const args = [...c.args, "--port", String(port)];
  log("starting backend", c.cmd, args.join(" "));
  const out = fs.createWriteStream(path.join(LOG_DIR, "backend-console.log"), { flags: "a" });
  backend = spawn(c.cmd, args, { cwd: c.cwd, env, windowsHide: true, stdio: ["ignore", "pipe", "pipe"] });
  backend.stdout.pipe(out);
  backend.stderr.pipe(out);
  backend.on("exit", (code, signal) => {
    log("backend exited", code, signal);
    const was = backend;
    backend = null;
    if (!quitting && !restarting && was) onBackendCrash(code);
  });
}

function health() {
  return new Promise((resolve) => {
    const req = http.get({ host: "127.0.0.1", port, path: "/api/health", timeout: 2000, headers: { "x-uc-desktop": TOKEN } }, (res) => {
      res.resume();
      resolve(res.statusCode === 200);
    });
    req.on("error", () => resolve(false));
    req.on("timeout", () => { req.destroy(); resolve(false); });
  });
}

async function waitHealthy(limitMs) {
  const t0 = Date.now();
  while (Date.now() - t0 < limitMs) {
    if (!backend) return false;
    if (await health()) return true;
    const secs = Math.round((Date.now() - t0) / 1000);
    splashStatus(secs < 8 ? "Starting…" : "Preparing the records. The first start takes a little longer.", secs);
    await new Promise((r) => setTimeout(r, 700));
  }
  return false;
}

function stopBackend() {
  return new Promise((resolve) => {
    const p = backend;
    if (!p) return resolve();
    backend = null;
    const done = () => resolve();
    p.once("exit", done);
    if (process.platform === "win32") {
      execFile("taskkill", ["/pid", String(p.pid), "/T", "/F"], () => setTimeout(done, 300));
    } else {
      p.kill("SIGTERM");
      setTimeout(() => { try { p.kill("SIGKILL"); } catch { /* gone */ } done(); }, 3000);
    }
  });
}

function hardenSession(ses) {
  ses.setPermissionRequestHandler((_wc, _perm, cb) => cb(false));
  ses.setPermissionCheckHandler(() => false);
}

function guardWindow(win) {
  const origin = () => `http://127.0.0.1:${port}`;
  win.webContents.setWindowOpenHandler(({ url }) => {
    if (/^https:\/\//.test(url)) shell.openExternal(url);
    return { action: "deny" };
  });
  win.webContents.on("will-navigate", (e, url) => {
    if (!url.startsWith(origin()) && !url.startsWith("file://")) {
      e.preventDefault();
      if (/^https:\/\//.test(url)) shell.openExternal(url);
    }
  });
  win.webContents.on("will-attach-webview", (e) => e.preventDefault());
}

function createSplash() {
  splash = new BrowserWindow({
    width: 520, height: 340, frame: false, resizable: false, show: false, backgroundColor: "#111315", title: "Undercurrent",
    icon: path.join(__dirname, "build", "icon.png"),
    webPreferences: { contextIsolation: true, nodeIntegration: false, sandbox: true, devTools: IS_DEV, preload: path.join(__dirname, "splash-preload.js") },
  });
  guardWindow(splash);
  splash.loadFile(path.join(__dirname, "splash.html"));
  splash.once("ready-to-show", () => { splashShown = true; if (splash) splash.show(); });
}

function splashStatus(text, secs, error = false) {
  if (splash && !splash.isDestroyed()) splash.webContents.send("status", { text, secs, error, logs: LOG_DIR });
}

async function openMain() {
  const url = `http://127.0.0.1:${port}`;
  await session.defaultSession.cookies.set({ url, name: "uc_desktop", value: TOKEN, httpOnly: true, sameSite: "strict", secure: false });
  if (!mainWin) {
    mainWin = new BrowserWindow({
      width: 1440, height: 920, minWidth: 980, minHeight: 640, show: false, backgroundColor: "#111315", title: "Undercurrent",
      icon: path.join(__dirname, "build", "icon.png"),
      webPreferences: { contextIsolation: true, nodeIntegration: false, sandbox: true, devTools: IS_DEV, preload: path.join(__dirname, "preload.js"), spellcheck: false },
    });
    guardWindow(mainWin);
    mainWin.on("closed", () => { mainWin = null; });
    mainWin.once("ready-to-show", () => { mainWin.show(); if (splash && !splash.isDestroyed()) splash.close(); splash = null; });
  }
  await mainWin.loadURL(url);
  log("interface loaded");
}

/** Whether something succeeds in time. */
function within(ms, promise) {
  let timer;
  return Promise.race([promise.then(() => true, (e) => { log(e); return false; }), new Promise((r) => { timer = setTimeout(() => r(false), ms); })]).finally(() => clearTimeout(timer));
}

/**
 * Right after an installation the system can hold back one of the app's own processes, for example while an antivirus
 * program examines it. The windows then never appear, although the local service runs. A second start works, so the app
 * makes it itself, once.
 */
async function startOver(why) {
  log(why);
  if (!process.argv.includes(SECOND_TRY)) {
    log("starting over");
    quitting = true;
    await stopBackend();
    app.relaunch({ args: [...process.argv.slice(1), SECOND_TRY] });
    app.exit(0);
  } else if (splashShown) {
    splashStatus("The interface did not load. Try again, or open the logs for details.", 0, true);
  } else {
    dialog.showErrorBox("Undercurrent", `The window could not be opened. An antivirus program may be holding the app back. Start it again in a minute.\n\nLogs: ${LOG_DIR}`);
    app.quit();
  }
}

async function boot() {
  const t0 = Date.now();
  createSplash();
  try {
    await startBackend();
  } catch (e) {
    log("spawn failed", e);
    splashStatus(`Could not start the local service: ${e.message}`, 0, true);
    return;
  }
  const ok = await waitHealthy(180_000);
  if (!ok) {
    splashStatus("The local service did not start. Open the logs for details, or try again.", 0, true);
    return;
  }
  log("backend healthy on port", port);
  if (!splashShown && Date.now() - t0 > 10_000) await startOver("no window came up");
  else if (!(await within(30_000, openMain()))) await startOver("the interface did not load");
}

async function onBackendCrash(code) {
  if (!mainWin) { splashStatus(`The local service stopped unexpectedly (code ${code}).`, 0, true); return; }
  const r = await dialog.showMessageBox(mainWin, {
    type: "error", title: "Undercurrent", message: "The local Undercurrent service stopped unexpectedly.",
    detail: `Exit code ${code}. Your data is stored in ${DATA_DIR}. You can restart the service or open the logs.`,
    buttons: ["Restart service", "Open logs", "Quit"], defaultId: 0, cancelId: 2,
  });
  if (r.response === 0) await restartBackend();
  else if (r.response === 1) shell.openPath(LOG_DIR);
  else app.quit();
}

async function restartBackend() {
  restarting = true;
  await stopBackend();
  await startBackend();
  restarting = false;
  if (await waitHealthy(180_000)) await openMain();
  else dialog.showErrorBox("Undercurrent", "The local service did not restart. See the logs.");
}

function trustedSender(e) {
  const u = e.senderFrame && e.senderFrame.url;
  return typeof u === "string" && (u.startsWith(`http://127.0.0.1:${port}/`) || u === `http://127.0.0.1:${port}`);
}

ipcMain.handle("uc:open-data", (e) => { if (!trustedSender(e)) throw new Error("untrusted"); return shell.openPath(USER); });
ipcMain.handle("uc:splash-retry", async (e) => {
  if (!(e.senderFrame && String(e.senderFrame.url).startsWith("file://"))) throw new Error("untrusted");
  await stopBackend();
  await startBackend();
  if (await waitHealthy(180_000)) await openMain();
  else splashStatus("The local service did not start. Open the logs for details.", 0, true);
});
ipcMain.handle("uc:splash-logs", (e) => { if (!(e.senderFrame && String(e.senderFrame.url).startsWith("file://"))) throw new Error("untrusted"); return shell.openPath(LOG_DIR); });

function buildMenu() {
  const template = [
    ...(process.platform === "darwin" ? [{ role: "appMenu" }] : []),
    { label: "File", submenu: [
      { label: "Open data folder", click: () => shell.openPath(USER) },
      { label: "Open logs", click: () => shell.openPath(LOG_DIR) },
      { type: "separator" }, { role: "quit" },
    ] },
    { label: "Edit", submenu: [{ role: "undo" }, { role: "redo" }, { type: "separator" }, { role: "cut" }, { role: "copy" }, { role: "paste" }, { role: "selectAll" }] },
    { label: "View", submenu: [{ role: "reload" }, { type: "separator" }, { role: "resetZoom" }, { role: "zoomIn" }, { role: "zoomOut" }, { type: "separator" }, { role: "togglefullscreen" },
      ...(IS_DEV ? [{ role: "toggleDevTools" }] : [])] },
    { label: "Help", submenu: [{ label: `About Undercurrent ${app.getVersion()}`, click: () => dialog.showMessageBox({
      type: "info", title: "Undercurrent", message: `Undercurrent ${app.getVersion()}`,
      detail: "Private credit portfolios from SEC filings, market data and your own files.\nDecision support only; not investment advice.\nData folder: " + USER,
    }) }] },
  ];
  Menu.setApplicationMenu(Menu.buildFromTemplate(template));
}

if (!app.requestSingleInstanceLock()) {
  app.quit();
} else {
  app.on("second-instance", () => { const w = mainWin || splash; if (w) { if (w.isMinimized()) w.restore(); w.focus(); } });
  app.setAppUserModelId("com.undercurrent.desktop");
  app.whenReady().then(() => {
    hardenSession(session.defaultSession);
    buildMenu();
    boot();
  });
  app.on("before-quit", async (e) => {
    if (quitting) return;
    quitting = true;
    if (backend) { e.preventDefault(); log("shutting down backend"); await stopBackend(); app.quit(); }
  });
  app.on("window-all-closed", () => app.quit());
}
