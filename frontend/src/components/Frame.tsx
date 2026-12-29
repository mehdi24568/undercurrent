// The frame both workspaces share: which world the figures belong to, five areas, search, and the page.
import { Check, ChevronsUpDown, Menu, Monitor, Moon, Search, Sun } from "lucide-react";
import { useCallback, useEffect, useRef, useState, type ReactNode } from "react";
import { Link, useLocation, useNavigate } from "react-router-dom";
import { applyTheme, readStore, writeStore, type ThemePref } from "../lib/storage";
import { Mark } from "./Brand";
import { locate, type Area } from "./nav";
import { PageBoundary } from "./PageBoundary";

export type World = "real" | "sandbox";
const WORLDS: { id: World; name: string; what: string; home: string; text: string }[] = [
  { id: "real", name: "WhiteHorse Finance", what: "Real data", home: "/real", text: "A listed lender's portfolio, read from its filings with the SEC. Every figure leads back to the filing." },
  { id: "sandbox", name: "Halvane Bank", what: "Synthetic sandbox", home: "/overview", text: "A fictional bank with invented records, for trying the credit models, investigations and decision cases." },
];

function WorldSwitch({ world }: { world: World }) {
  const [open, setOpen] = useState(false);
  const nav = useNavigate();
  const box = useRef<HTMLDivElement>(null);
  const me = WORLDS.find((w) => w.id === world)!;
  useEffect(() => {
    if (!open) return;
    const away = (e: MouseEvent) => { if (!box.current?.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === "Escape") setOpen(false); };
    document.addEventListener("mousedown", away);
    document.addEventListener("keydown", esc);
    return () => { document.removeEventListener("mousedown", away); document.removeEventListener("keydown", esc); };
  }, [open]);
  return (
    <div className="wsw" ref={box}>
      <button type="button" className={world} aria-expanded={open} aria-haspopup="true" aria-label={`Workspace: ${me.what}, ${me.name}. Change workspace`} onClick={() => setOpen((v) => !v)}>
        <div><b>{me.name}</b><span><i aria-hidden="true" />{me.what}</span></div><ChevronsUpDown size={14} aria-hidden="true" />
      </button>
      {open && (
        <div className="wsw-menu">
          {WORLDS.map((w) => (
            <button key={w.id} type="button" className={w.id} aria-current={w.id === world} onClick={() => { setOpen(false); if (w.id !== world) nav(w.home); }}>
              <b>{w.name}{w.id === world && <Check size={13} aria-hidden="true" />}</b><span><i aria-hidden="true" />{w.what}</span><p>{w.text}</p>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}

export function useTheme(): { theme: ThemePref; cycle: () => void } {
  const [theme, setTheme] = useState<ThemePref>(() => (readStore("uc.theme") as ThemePref) || "dark");
  useEffect(() => { applyTheme(theme); writeStore("uc.theme", theme); }, [theme]);
  const cycle = useCallback(() => setTheme((t) => (t === "system" ? "light" : t === "light" ? "dark" : "system")), []);
  return { theme, cycle };
}

export function Frame({ world, areas, context, tools, notice, foot, badges = {}, link = (p) => p, palette, search, onKey, side, children }: {
  world: World; areas: Area[]; context?: ReactNode; tools?: ReactNode; notice?: ReactNode; foot?: ReactNode; badges?: Record<string, number | undefined>;
  link?: (path: string) => string; palette: (close: () => void, cycleTheme: () => void) => ReactNode; search: string; onKey?: (e: KeyboardEvent) => boolean; side?: ReactNode; children: ReactNode;
}) {
  const loc = useLocation();
  const nav = useNavigate();
  const { theme, cycle } = useTheme();
  const [menu, setMenu] = useState(false);
  const [find, setFind] = useState(false);
  const pending = useRef(false);
  const here = locate(areas, loc.pathname);
  useEffect(() => { setMenu(false); }, [loc.pathname]);
  useEffect(() => {
    const down = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement;
      const typing = ["INPUT", "TEXTAREA", "SELECT"].includes(t?.tagName) || t?.isContentEditable;
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); setFind((p) => !p); return; }
      if (onKey?.(e)) return;
      if (typing || e.metaKey || e.ctrlKey || e.altKey) return;
      if (e.key === "/") { e.preventDefault(); setFind(true); return; }
      if (pending.current) {
        pending.current = false;
        const hit = areas.flatMap((a) => a.pages).find((p) => p.key === e.key.toLowerCase());
        if (hit) nav(link(hit.to));
        return;
      }
      if (e.key === "g") { pending.current = true; setTimeout(() => { pending.current = false; }, 900); }
    };
    window.addEventListener("keydown", down);
    return () => window.removeEventListener("keydown", down);
  }, [areas, nav, link, onKey]);

  const entry = (a: Area) => {
    const on = here?.area === a, many = a.pages.length > 1;
    const n = a.pages.reduce((s, p) => s + (badges[p.to] || 0), 0);
    return (
      <div key={a.label}>
        <Link to={link(a.pages[0].to)} className={`side-link${on ? " active" : ""}`} aria-current={on && !many ? "page" : undefined}>
          <a.icon size={16} strokeWidth={1.8} aria-hidden="true" /><span className="lbl">{a.label}</span>
          {n > 0 && !(on && many) && <span className="badge" aria-label={`${n} unreviewed`}>{n}</span>}
        </Link>
        {on && many && (
          <div className="side-sub">
            {a.pages.map((p) => (
              <Link key={p.to} to={link(p.to)} className={`side-link${here?.page === p ? " active" : ""}`} aria-current={here?.page === p ? "page" : undefined} title={`g then ${p.key}`}>
                <span className="lbl">{p.label}</span>{badges[p.to] ? <span className="badge" aria-label={`${badges[p.to]} unreviewed`}>{badges[p.to]}</span> : null}
              </Link>
            ))}
          </div>
        )}
      </div>
    );
  };

  return (
    <div className={`shell ${world}`}>
      <a href="#main" className="skip">Skip to content</a>
      <nav className={`sidebar${menu ? " open" : ""}`} aria-label="Primary">
        <Link to={link(areas[0].pages[0].to)} className="side-brand" aria-label="Undercurrent, start page"><Mark size={24} />Undercurrent</Link>
        <WorldSwitch world={world} />
        <div className="side-areas">{areas.filter((a) => !a.quiet).map(entry)}</div>
        <div className="side-foot"><div className="side-areas quiet">{areas.filter((a) => a.quiet).map(entry)}</div>{foot}</div>
      </nav>
      {menu && <div className="drawer-bg" onClick={() => setMenu(false)} aria-hidden="true" />}
      <header className="topbar">
        <button className="iconbtn menubtn" onClick={() => setMenu((v) => !v)} aria-label="Open navigation"><Menu size={18} /></button>
        {context && <div className="topctx">{context}</div>}
        <div className="top-right">
          <button className="searchbtn" onClick={() => setFind(true)} aria-label="Search and commands"><Search size={14} aria-hidden="true" /><span className="lbl">{search}</span><kbd>Ctrl K</kbd></button>
          <button className="iconbtn" onClick={cycle} aria-label={`Theme: ${theme}. Change`} title={`Theme: ${theme}`}>{theme === "dark" ? <Moon size={16} /> : theme === "light" ? <Sun size={16} /> : <Monitor size={16} />}</button>
          {tools}
        </div>
      </header>
      <div className="body">
        <main className="main" id="main">{notice}<PageBoundary key={loc.pathname}>{children}</PageBoundary></main>
        {side}
      </div>
      {find && palette(() => setFind(false), cycle)}
    </div>
  );
}

export interface PaletteItem { group: string; label: string; sub?: string; run: () => void }

export function Palette({ q, setQ, items, placeholder, onClose }: { q: string; setQ: (q: string) => void; items: PaletteItem[]; placeholder: string; onClose: () => void }) {
  const [i, setI] = useState(0);
  useEffect(() => setI(0), [q]);
  const run = (k: number) => { const it = items[k]; if (it) { it.run(); onClose(); } };
  let last = "";
  return (
    <div className="overlay" onMouseDown={onClose} role="dialog" aria-modal="true" aria-label="Command palette">
      <div className="palette" onMouseDown={(e) => e.stopPropagation()}>
        <input autoFocus placeholder={placeholder} value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search"
          onKeyDown={(e) => {
            if (e.key === "Escape") onClose();
            else if (e.key === "ArrowDown") { e.preventDefault(); setI((x) => Math.min(items.length - 1, x + 1)); }
            else if (e.key === "ArrowUp") { e.preventDefault(); setI((x) => Math.max(0, x - 1)); }
            else if (e.key === "Enter") run(i);
          }} />
        <ul role="listbox">
          {items.map((it, k) => {
            const head = it.group !== last ? <div className="grp">{it.group}</div> : null;
            last = it.group;
            return (
              <div key={it.group + it.label + k}>
                {head}
                <li role="option" aria-selected={k === i} className={k === i ? "on" : ""} onMouseEnter={() => setI(k)} onClick={() => run(k)}><span>{it.label}</span>{it.sub && <span className="sub">{it.sub}</span>}</li>
              </div>
            );
          })}
          {!items.length && <li className="muted">No matches</li>}
        </ul>
      </div>
    </div>
  );
}

/** A value that follows another after a short pause, so typing does not send a request for every letter. */
export function useSettled<T>(v: T, ms = 140): T {
  const [s, set] = useState(v);
  useEffect(() => { const t = setTimeout(() => set(v), ms); return () => clearTimeout(t); }, [v, ms]);
  return s;
}
