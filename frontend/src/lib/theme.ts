// The chosen theme, one for the whole application, so the button in the bar and the page of settings always agree.
import { useSyncExternalStore } from "react";
import { applyTheme, readStore, writeStore, type ThemePref } from "./storage";

const listeners = new Set<() => void>();
const read = (): ThemePref => { const t = readStore("uc.theme"); return t === "light" || t === "system" ? t : "dark"; };
let current = read();

export function chooseTheme(t: ThemePref): void {
  current = t;
  writeStore("uc.theme", t);
  applyTheme(t);
  listeners.forEach((f) => f());
}

export function useTheme(): { theme: ThemePref; choose: (t: ThemePref) => void; cycle: () => void } {
  const theme = useSyncExternalStore((f) => { listeners.add(f); return () => listeners.delete(f); }, () => current);
  return { theme, choose: chooseTheme, cycle: () => chooseTheme(theme === "system" ? "light" : theme === "light" ? "dark" : "system") };
}
