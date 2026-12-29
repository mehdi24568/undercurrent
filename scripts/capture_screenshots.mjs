// Takes the documentation screenshots from a running local server, so they always show the real product.
//
//   python -m undercurrent serve                          (a freshly bootstrapped data set)
//   python scripts/demo_workflow.py --leave-open          (creates the investigation and the case they show)
//   node scripts/capture_screenshots.mjs [--url http://127.0.0.1:8000] [--out docs/screenshots]
//
// Needs Node.js 22 or later and Edge or Chrome (--browser PATH for another Chromium). It opens a headless browser
// with an empty profile and saves what each page shows. The real-data pages need no sign-in; the sandbox pages are taken
// as the demonstration personas. --only NAME[,NAME] takes a part of the list.
import { spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

const opt = (name, fallback) => { const i = process.argv.indexOf(`--${name}`); return i > 0 ? process.argv[i + 1] : fallback; };
const base = opt("url", "http://127.0.0.1:8000").replace(/\/$/, "");
const out = opt("out", "docs/screenshots");
if (!["127.0.0.1", "localhost"].includes(new URL(base).hostname)) throw new Error("Only a server on this computer can be captured.");

const JUNIPER = "1552198%3AJuniperLandscapingHoldingsLLCMember", TELESTREAM = "1552198%3ATelestream2LlcTelestreamHoldingsCorporationMember";
// name, persona (none for real data), address, and what to press before the picture is taken
const PAGES = [
  ["real-overview", null, "/real"],
  ["real-exposure", null, `/real/exposure/${JUNIPER}`],
  ["real-relationships", null, `/real/relationships?focus=${TELESTREAM}`],
  ["real-changes", null, "/real/changes"],
  ["real-timeline", null, `/real/timeline?company=${JUNIPER}`],
  ["real-scenario", null, "/real/scenarios", ".presets button"],
  ["real-checks", null, "/real/sources", ".filings .rowname"],
  ["connected", "analyst", "/connected/1"],
  ["relationships", "analyst", "/relationships?node=G1"],
  ["timeline", "analyst", "/timeline/1"],
  ["scenarios", "analyst", "/scenarios?key=severe_global"],
  ["overview", "analyst", "/overview"],
  ["reconciliation", "analyst", "/analysis/1#reconciliation"],
  ["entity", "analyst", "/entities?node=G1"],
  ["exposure", "analyst", "/exposure"],
  ["network", "analyst", "/network?node=G1"],
  ["credit-risk", "analyst", "/models"],
  ["cross-market", "analyst", "/cross-market?tab=public"],
  ["investigation", "officer", "/investigations/1"],
  ["memo", "officer", "/cases/1"],
  ["audit", "officer", "/data?tab=audit"],
];

const browser = opt("browser", [
  "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe", "C:/Program Files/Microsoft/Edge/Application/msedge.exe", "C:/Program Files/Google/Chrome/Application/chrome.exe",
  "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", "/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser",
].find((p) => fs.existsSync(p)));
if (!browser) throw new Error("No Edge or Chrome found; pass --browser PATH.");

const wait = (ms) => new Promise((r) => setTimeout(r, ms));
const profile = fs.mkdtempSync(path.join(os.tmpdir(), "uc-shots-"));
const proc = spawn(browser, ["--headless=new", "--remote-debugging-port=0", `--user-data-dir=${profile}`, "--no-first-run", "--disable-extensions", "--hide-scrollbars", "about:blank"], { stdio: "ignore" });

async function connect() {
  const file = path.join(profile, "DevToolsActivePort");
  for (let i = 0; !fs.existsSync(file); i++) { if (i > 100) throw new Error("The browser did not start."); await wait(100); }
  await wait(200);
  const port = fs.readFileSync(file, "utf8").split("\n")[0];
  const tab = (await (await fetch(`http://127.0.0.1:${port}/json/list`)).json()).find((t) => t.type === "page");
  const ws = new WebSocket(tab.webSocketDebuggerUrl);
  await new Promise((ok, no) => { ws.onopen = ok; ws.onerror = no; });
  let n = 0;
  const pending = new Map();
  ws.onmessage = (m) => { const d = JSON.parse(m.data); const p = pending.get(d.id); if (p) { pending.delete(d.id); if (d.error) p.no(new Error(d.error.message)); else p.ok(d.result); } };
  return (method, params = {}) => new Promise((ok, no) => { const id = ++n; pending.set(id, { ok, no }); ws.send(JSON.stringify({ id, method, params })); });
}

async function login(username) {
  const r = await fetch(`${base}/api/auth/login`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ username }) });
  if (!r.ok) throw new Error(`Sign-in as ${username} failed: HTTP ${r.status}. The script needs the demonstration sign-in mode.`);
  return (await r.json()).token;
}

try {
  const send = await connect();
  const evaluate = async (expression) => (await send("Runtime.evaluate", { expression, returnByValue: true, awaitPromise: true })).result.value;
  await send("Page.enable");
  await send("Emulation.setDeviceMetricsOverride", { width: 1440, height: 900, deviceScaleFactor: 1.5, mobile: false });
  await send("Emulation.setEmulatedMedia", { features: [{ name: "prefers-color-scheme", value: "dark" }, { name: "prefers-reduced-motion", value: "reduce" }] });
  fs.mkdirSync(out, { recursive: true });
  const tokens = {};
  let script = null;
  const only = opt("only", "").split(",").filter(Boolean);
  for (const [name, user, url, press] of PAGES) {
    if (only.length && !only.includes(name)) continue;
    if (user) tokens[user] ??= await login(user);
    if (script) await send("Page.removeScriptToEvaluateOnNewDocument", { identifier: script });
    script = (await send("Page.addScriptToEvaluateOnNewDocument", { source: user ? `sessionStorage.setItem("uc.token", ${JSON.stringify(tokens[user])})` : "sessionStorage.clear()" })).identifier;
    await send("Page.navigate", { url: base + url });
    let settled = 0;
    for (let i = 0; settled < 6; i++) {   // a heading and no placeholder for a second and a half
      if (i > 100) throw new Error(`${url} did not finish loading`);
      await wait(250);
      settled = await evaluate(`!!document.querySelector("h1, h2") && !document.querySelector("[aria-busy=true], .skeleton, .loading")`) ? settled + 1 : 0;
    }
    const shown = await evaluate("location.pathname + location.search");
    if (!shown.startsWith(url.split(/[?#]/)[0])) throw new Error(`${url} was redirected to ${shown}`);
    if (press) {
      if (!await evaluate(`(() => { const e = document.querySelector(${JSON.stringify(press)}); e?.click(); return !!e; })()`)) throw new Error(`${url} has no ${press}`);
      await wait(600);
    }
    const { data } = await send("Page.captureScreenshot", { format: "webp", quality: 88 });
    const file = path.join(out, `${name}.webp`);
    fs.writeFileSync(file, Buffer.from(data, "base64"));
    console.log(`${file}  ${Math.round(fs.statSync(file).size / 1024)} kB  ${url}`);
  }
} finally {
  proc.kill();
  await wait(1500);
  fs.rmSync(profile, { recursive: true, force: true, maxRetries: 5, retryDelay: 500 });
}
process.exit(0);
