// Browser storage can be unavailable (private mode, blocked site data). Every access is guarded.

export function readStore(key: string, kind: "local" | "session" = "local"): string | null {
  try {
    return (kind === "local" ? window.localStorage : window.sessionStorage).getItem(key);
  } catch {
    return null;
  }
}

export function writeStore(key: string, value: string | null, kind: "local" | "session" = "local"): void {
  try {
    const s = kind === "local" ? window.localStorage : window.sessionStorage;
    if (value === null) s.removeItem(key);
    else s.setItem(key, value);
  } catch {
    /* storage unavailable: preference simply not persisted */
  }
}

export type ThemePref = "system" | "light" | "dark";

const lightQuery = () => (typeof window.matchMedia === "function" ? window.matchMedia("(prefers-color-scheme: light)") : null);

/** Dark is the design's own theme. "system" follows the computer and keeps following it while the page is open. */
export function applyTheme(pref: ThemePref): void {
  const root = document.documentElement;
  const mq = lightQuery();
  const set = () => root.setAttribute("data-theme", pref === "system" ? (mq?.matches ? "light" : "dark") : pref);
  set();
  if (mq) mq.onchange = pref === "system" ? set : null;
}
