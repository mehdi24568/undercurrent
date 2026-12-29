// Takes the documentation screenshots from a running local server, so they always show the real product and real records.
//
//   python -m undercurrent serve                          (with an empty data folder, online)
//   node scripts/capture_screenshots.mjs [--url http://127.0.0.1:8000] [--out docs/screenshots]
//
// Needs Node.js 22 or later and Edge or Chrome (--browser PATH for another Chromium). It opens a headless browser with an
// empty profile, reads the markets once and saves what each page shows. The file in the picture of the import is made from
// the public positions of the portfolio on screen; it is looked at, not imported. --only NAME[,NAME] takes a part of the list, --theme
// light the other theme.
import { spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

const opt = (name, fallback) => { const i = process.argv.indexOf(`--${name}`); return i > 0 ? process.argv[i + 1] : fallback; };
const base = opt("url", "http://127.0.0.1:8000").replace(/\/$/, "");
const out = opt("out", "docs/screenshots");
if (!["127.0.0.1", "localhost"].includes(new URL(base).hostname)) throw new Error("Only a server on this computer can be captured.");

const LENDER = "/p/1552198", JUNIPER = "1552198%3AJuniperLandscapingHoldingsLLCMember", TELESTREAM = "1552198%3ATelestream2LlcTelestreamHoldingsCorporationMember";
const press = (selector) => `(() => { const e = document.querySelector(${JSON.stringify(selector)}); if (!e) throw new Error("no " + ${JSON.stringify(selector)}); e.click(); })()`;
const giveFile = `(async () => {
  const { rows } = await (await fetch("/api/portfolios/1552198/positions")).json();
  const own = rows.filter((r) => r.schedule === "own" && r.fair_value !== null), q = (v) => (v === null ? "" : '"' + String(v).replaceAll('"', '""') + '"');
  const sum = (k) => own.reduce((s, r) => s + (r[k] || 0), 0);
  const text = ["Borrower,Instrument,Industry,Maturity,Cost,Fair value", ...own.map((r) => [r.name, r.instrument, r.industry, r.maturity, r.cost, r.fair_value].map(q).join(",")), "Total,,,," + sum("cost") + "," + sum("fair_value")].join("\\n");
  const d = new DataTransfer(), i = document.querySelector("input[type=file]");
  d.items.add(new File([text], "loans 2026-09-30.csv"));
  i.files = d.files;
  i.dispatchEvent(new Event("change", { bubbles: true }));
})()`;
// name, address, and what to do before the picture is taken
const PAGES = [
  ["overview", `${LENDER}/overview`],
  ["exposure", `${LENDER}/exposure/${JUNIPER}`],
  ["relationships", `${LENDER}/relationships?focus=${TELESTREAM}`],
  ["changes", `${LENDER}/changes`],
  ["timeline", `${LENDER}/timeline?company=${JUNIPER}`],
  ["scenario", `${LENDER}/scenarios`, press(".presets button")],
  ["checks", `${LENDER}/sources`, press(".filings .rowname")],
  ["markets", "/markets"],
  ["companies", "/markets/companies"],
  ["live", "/markets/live"],
  ["lenders", "/lenders"],
  ["borrower", "/borrowers", press("tbody .rowname")],
  ["import", "/import", giveFile],
];

const browser = opt("browser", [
  "C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe", "C:/Program Files/Microsoft/Edge/Application/msedge.exe", "C:/Program Files/Google/Chrome/Application/chrome.exe",
  "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome", "/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser",
].find((p) => fs.existsSync(p)));
if (!browser) throw new Error("No Edge or Chrome found; pass --browser PATH.");

const wait = (ms) => new Promise((r) => setTimeout(r, ms));
const answer = async (p, init) => { const r = await fetch(base + p, init); if (!r.ok) throw new Error(`${p} answered ${r.status}`); return r.json(); };
if (!(await answer("/api/markets")).series.some((s) => s.value !== undefined)) {
  let job = await answer("/api/markets/refresh", { method: "POST", headers: { "X-Undercurrent": "1" } });
  while (job.status === "running") { await wait(1000); job = await answer(`/api/jobs/${job.id}`); }
}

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

try {
  const send = await connect();
  const evaluate = async (expression) => {
    const r = await send("Runtime.evaluate", { expression, returnByValue: true, awaitPromise: true });
    if (r.exceptionDetails) throw new Error(r.exceptionDetails.exception?.description || r.exceptionDetails.text);
    return r.result.value;
  };
  const settle = async (url) => {
    let settled = 0;
    for (let i = 0; settled < 6; i++) {   // a heading and no placeholder for a second and a half
      if (i > 100) throw new Error(`${url} did not finish loading`);
      await wait(250);
      settled = await evaluate(`!!document.querySelector("h1, h2") && !document.querySelector("[aria-busy=true], .skeleton, .loading")`) ? settled + 1 : 0;
    }
  };
  await send("Page.enable");
  await send("Emulation.setDeviceMetricsOverride", { width: 1440, height: 900, deviceScaleFactor: 1.5, mobile: false });
  await send("Emulation.setEmulatedMedia", { features: [{ name: "prefers-reduced-motion", value: "reduce" }] });
  await send("Page.addScriptToEvaluateOnNewDocument", { source: `localStorage.setItem("uc.theme", ${JSON.stringify(opt("theme", "dark"))})` });
  fs.mkdirSync(out, { recursive: true });
  const only = opt("only", "").split(",").filter(Boolean);
  for (const [name, url, act] of PAGES) {
    if (only.length && !only.includes(name)) continue;
    await send("Page.navigate", { url: base + url });
    await settle(url);
    const shown = await evaluate("location.pathname + location.search");
    if (!shown.startsWith(url.split(/[?#]/)[0])) throw new Error(`${url} was redirected to ${shown}`);
    if (act) { await evaluate(act); await settle(url); }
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
