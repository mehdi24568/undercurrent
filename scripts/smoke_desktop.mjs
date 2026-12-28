// Installs the packaged desktop app from desktop/release, starts it and checks that it really works:
//   1. the bundled service answers and the window has loaded the interface;
//   2. the service refuses a request without the app's session token;
//   3. closing the app leaves nothing listening on its port.
// Meant for the release workflow's throwaway machines: it installs the app and writes to its data folder.
import { spawn, spawnSync } from "node:child_process";
import fs from "node:fs";
import http from "node:http";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const RELEASE = path.join(path.dirname(fileURLToPath(import.meta.url)), "..", "desktop", "release");
const START_LIMIT_S = 300;
const wait = (ms) => new Promise((r) => setTimeout(r, ms));

function run(cmd, args, options = {}) {
  const r = spawnSync(cmd, args, { stdio: "inherit", ...options });
  if (r.status !== 0) throw new Error(`${cmd} ${args.join(" ")} ended with ${r.status ?? r.error}`);
}

function artifact(ext) {
  const f = fs.readdirSync(RELEASE).find((n) => n.endsWith(ext));
  if (!f) throw new Error(`no ${ext} file in ${RELEASE}`);
  return path.join(RELEASE, f);
}

/** Installs the package the way a user would and returns how to start it. */
function install() {
  const home = os.homedir();
  if (process.platform === "win32") {
    run(artifact(".exe"), ["/S"]);
    const programs = path.join(process.env.LOCALAPPDATA, "Programs");
    const dir = fs.readdirSync(programs).find((d) => fs.existsSync(path.join(programs, d, "Undercurrent.exe")));
    if (!dir) throw new Error(`the installer left no Undercurrent.exe under ${programs}`);
    return { cmd: path.join(programs, dir, "Undercurrent.exe"), args: [], data: path.join(process.env.APPDATA, "Undercurrent") };
  }
  if (process.platform === "darwin") {
    const mount = fs.mkdtempSync(path.join(os.tmpdir(), "uc-dmg-"));
    run("hdiutil", ["attach", artifact(".dmg"), "-nobrowse", "-readonly", "-mountpoint", mount]);
    const app = path.join(fs.mkdtempSync(path.join(os.tmpdir(), "uc-app-")), "Undercurrent.app");
    run("ditto", [path.join(mount, "Undercurrent.app"), app]);
    run("hdiutil", ["detach", mount]);
    run("codesign", ["--verify", "--deep", "--strict", "--verbose=1", app]);
    return { cmd: path.join(app, "Contents", "MacOS", "Undercurrent"), args: [], data: path.join(home, "Library", "Application Support", "Undercurrent") };
  }
  const file = artifact(".AppImage");
  fs.chmodSync(file, 0o755);
  // Build machines have neither FUSE nor a usable Chromium sandbox; a normal desktop needs neither flag.
  return { cmd: file, args: ["--appimage-extract-and-run", "--no-sandbox"], data: path.join(process.env.XDG_CONFIG_HOME || path.join(home, ".config"), "Undercurrent") };
}

function status(port) {
  return new Promise((resolve) => {
    const req = http.get({ host: "127.0.0.1", port, path: "/api/health", timeout: 3000 }, (res) => { res.resume(); resolve(res.statusCode); });
    req.on("error", () => resolve(null));
    req.on("timeout", () => { req.destroy(); resolve(null); });
  });
}

let app;
try { app = install(); } catch (e) { console.error(`${process.env.GITHUB_ACTIONS ? "::error::" : "FAILED: "}${e.message}`); process.exit(1); }
const logFile = path.join(app.data, "logs", "desktop.log");
const readLog = () => { try { return fs.readFileSync(logFile, "utf8"); } catch { return ""; } };
if (readLog()) throw new Error(`${app.data} already exists; run this on a clean machine`);

const t0 = Date.now();
const child = spawn(app.cmd, app.args, { stdio: "inherit", detached: process.platform !== "win32" });
let ended = null;
child.on("exit", (code, signal) => { ended = code ?? signal; });
child.on("error", (e) => { ended = e.message; });

function stop(force) {
  if (process.platform === "win32") spawnSync("taskkill", ["/pid", String(child.pid), ...(force ? ["/T", "/F"] : [])]);
  else try { process.kill(-child.pid, force ? "SIGKILL" : "SIGTERM"); } catch { /* already gone */ }
}

try {
  while (!readLog().includes("interface loaded")) {
    if (ended !== null) throw new Error(`the app ended early (${ended})`);
    if (Date.now() - t0 > START_LIMIT_S * 1000) throw new Error(`the interface did not load within ${START_LIMIT_S} s`);
    await wait(1000);
  }
  const port = Number(/backend healthy on port (\d+)/.exec(readLog())[1]);
  console.log(`First start took ${Math.round((Date.now() - t0) / 1000)} s; the interface is loaded and the service listens on port ${port}.`);
  const refused = await status(port);
  if (refused !== 403) throw new Error(`a request without the session token got ${refused}, expected 403`);
  console.log("A request without the app's session token is refused.");
  stop(false);
  const t1 = Date.now();
  while (await status(port) !== null) {
    if (Date.now() - t1 > 30_000) throw new Error("the service was still running 30 s after the app was closed");
    await wait(500);
  }
  console.log("Closing the app stopped the service.");
} catch (e) {
  console.error(`${process.env.GITHUB_ACTIONS ? "::error::" : "FAILED: "}${e.message}`);
  for (const f of ["desktop.log", "backend-console.log", "backend.log"]) {
    const p = path.join(app.data, "logs", f);
    if (fs.existsSync(p)) console.error(`--- ${f}\n${fs.readFileSync(p, "utf8").split("\n").slice(-60).join("\n")}`);
  }
  process.exitCode = 1;
} finally {
  stop(true);
}
