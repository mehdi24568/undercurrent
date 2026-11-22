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

export function applyTheme(pref: ThemePref): void {
  const root = document.documentElement;
  if (pref === "system") root.removeAttribute("data-theme");
  else root.setAttribute("data-theme", pref);
}
