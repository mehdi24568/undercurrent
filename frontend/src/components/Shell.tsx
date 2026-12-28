import { useQuery } from "@tanstack/react-query";
import {
  Boxes, Bot, ChartNoAxesColumn, Compass, Database, FileSearch, Gauge, Gavel, History, Layers, LayoutDashboard, ListTree, Menu, Monitor, Moon, Network, Radar, Scale, Search, Settings,
  ShieldCheck, Sun, TrendingUp, Waves, Workflow,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { NavLink, useLocation, useNavigate } from "react-router-dom";
import { PageBoundary } from "./PageBoundary";
import { api, type Meta } from "../api";
import { useAuth } from "../auth";
import { EntityProvider, useEntity } from "../lib/entity";
import { initials, money, pdPct, periodLabel } from "../lib/format";
import { applyTheme, readStore, writeStore, type ThemePref } from "../lib/storage";
import { Mark } from "./Brand";
import { Copilot } from "./Copilot";
import { EntityBar } from "./EntityBar";
import { Tour, startTour } from "./Tour";

type NavItem = { to: string; label: string; key: string; icon: typeof Radar };
const NAV: { group: string; items: NavItem[] }[] = [
  { group: "Portfolio", items: [
    { to: "/overview", label: "Overview", key: "o", icon: LayoutDashboard },
    { to: "/connected", label: "Connected exposure", key: "w", icon: ChartNoAxesColumn },
    { to: "/portfolio", label: "Positions", key: "p", icon: Layers },
    { to: "/exposure", label: "Exposure ledger", key: "x", icon: Scale },
    { to: "/cross-market", label: "Cross-market", key: "t", icon: Boxes },
  ] },
  { group: "Intelligence", items: [
    { to: "/feed", label: "Intelligence feed", key: "f", icon: Radar },
  ] },
  { group: "Entities & relationships", items: [
    { to: "/relationships", label: "Relationship graph", key: "r", icon: Workflow },
    { to: "/entities", label: "Entity registry", key: "e", icon: ListTree },
    { to: "/network", label: "Contagion map", key: "n", icon: Network },
  ] },
  { group: "Financial analysis", items: [
    { to: "/analysis", label: "Financials", key: "a", icon: TrendingUp },
    { to: "/timeline", label: "Credit timeline", key: "l", icon: History },
  ] },
  { group: "Scenarios & stress", items: [
    { to: "/scenarios", label: "Scenario studio", key: "s", icon: Waves },
  ] },
  { group: "Investigations & decisions", items: [
    { to: "/investigations", label: "Investigations", key: "i", icon: FileSearch },
    { to: "/cases", label: "Decision cases", key: "c", icon: Gavel },
  ] },
  { group: "Data quality & evidence", items: [
    { to: "/data", label: "Data & audit", key: "d", icon: Database },
    { to: "/models", label: "Models & evidence", key: "m", icon: ShieldCheck },
    { to: "/value", label: "Value", key: "v", icon: Gauge },
  ] },
];
const ALL_NAV = [...NAV.flatMap((g) => g.items), { to: "/settings", label: "Settings", key: ",", icon: Settings }];

export function useMeta() {
  return useQuery({ queryKey: ["meta"], queryFn: () => api.get<Meta>("/api/meta"), staleTime: 30_000 });
}

/** Below this width the assistant covers the page, so it only opens when asked for. Matches the breakpoint in app.css. */
const narrow = () => window.innerWidth <= 900;

export function Shell({ children }: { children: ReactNode }) {
  return <EntityProvider><Frame>{children}</Frame></EntityProvider>;
}

function Frame({ children }: { children: ReactNode }) {
  const { user, logout } = useAuth();
  const meta = useMeta();
  const nav = useNavigate();
  const loc = useLocation();
  const [palette, setPalette] = useState(false);
  const [menu, setMenu] = useState(false);
  const [copilot, setCopilot] = useState(() => readStore("uc.copilot") === "1" && !narrow());
  const [theme, setTheme] = useState<ThemePref>(() => (readStore("uc.theme") as ThemePref) || "dark");
  const pending = useRef<string | null>(null);
  const feed = useQuery({ queryKey: ["feed"], queryFn: () => api.get("/api/feed"), staleTime: 60_000 });

  useEffect(() => { applyTheme(theme); writeStore("uc.theme", theme); }, [theme]);
  useEffect(() => { writeStore("uc.copilot", copilot ? "1" : "0"); }, [copilot]);
  useEffect(() => { setMenu(false); if (narrow()) setCopilot(false); }, [loc.pathname]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement)?.tagName;
      const typing = tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || (e.target as HTMLElement)?.isContentEditable;
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); setPalette((p) => !p); return; }
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "j") { e.preventDefault(); setCopilot((c) => !c); return; }
      if (typing || e.metaKey || e.ctrlKey || e.altKey) return;
      if (e.key === "/") { e.preventDefault(); setPalette(true); return; }
      if (pending.current === "g") {
        const hit = ALL_NAV.find((n) => n.key === e.key.toLowerCase());
        pending.current = null;
        if (hit) nav(hit.to);
        return;
      }
      if (e.key === "g") { pending.current = "g"; setTimeout(() => { pending.current = null; }, 900); }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [nav]);

  const m = meta.data;
  const cycleTheme = () => setTheme((t) => (t === "system" ? "light" : t === "light" ? "dark" : "system"));
  const { gid: groupCtx } = useEntity();
  const caseCtx = useMemo(() => { const mm = /^\/cases\/(\d+)/.exec(loc.pathname); return mm ? Number(mm[1]) : null; }, [loc.pathname]);
  const unreviewed = feed.data?.summary?.unreviewed as number | undefined;
  const aiLocal = m?.ai?.mode === "llm";

  return (
    <div className="shell">
      <a href="#main" className="sr-only">Skip to content</a>
      <nav className={`sidebar${menu ? " open" : ""}`} aria-label="Primary">
        <NavLink to="/overview" className="side-brand" aria-label="Undercurrent overview">
          <Mark size={30} />
          <span><span className="word">Undercurrent</span><span className="subtag">Financial intelligence</span></span>
        </NavLink>
        {NAV.map((g) => (
          <div className="side-group" key={g.group}>
            <span>{g.group}</span>
            {g.items.map((n) => (
              <NavLink key={n.to} to={n.to} className={({ isActive }) => `side-link${isActive ? " active" : ""}`} title={`${n.label} (g then ${n.key})`}>
                <n.icon size={16} strokeWidth={1.8} aria-hidden="true" /><span className="lbl">{n.label}</span>
                {n.to === "/feed" && unreviewed ? <span className="badge" aria-label={`${unreviewed} unreviewed`}>{unreviewed}</span> : null}
              </NavLink>
            ))}
          </div>
        ))}
        <div className="side-group">
          <NavLink to="/settings" className={({ isActive }) => `side-link${isActive ? " active" : ""}`}><Settings size={16} strokeWidth={1.8} aria-hidden="true" /><span className="lbl">Settings</span></NavLink>
          <button className="side-link" style={{ border: 0, background: "transparent", width: "100%", cursor: "pointer", textAlign: "left" }} onClick={() => { startTour(); nav("/overview"); }}>
            <Compass size={16} strokeWidth={1.8} aria-hidden="true" /><span className="lbl">Guided demo</span>
          </button>
        </div>
        <div className="side-foot">
          {m && <>Reporting period <b>{periodLabel(m.as_of)}</b><br />Data received to <b>{m.knowledge_date}</b><br />{m.our_lender} · fictional</>}
        </div>
      </nav>
      {menu && <div className="drawer-bg" onClick={() => setMenu(false)} aria-hidden="true" />}
      <header className="topbar">
        <button className="iconbtn menubtn" onClick={() => setMenu((v) => !v)} aria-label="Open navigation"><Menu size={18} /></button>
        <button className="searchbtn" onClick={() => setPalette(true)} aria-label="Search and commands"><Search size={14} /><span className="lbl">Company, fund, relationship, action…</span><kbd>Ctrl K</kbd></button>
        <div className="top-right">
          {m && <span className="chip hide-sm" title={`Reporting period ${m.as_of}; information as received by ${m.knowledge_date}`}>As known {m.knowledge_date}</span>}
          {m?.synthetic && <span className="chip synthetic" title={m.notice}>Synthetic data</span>}
          {m && aiLocal && <button className="chip hide-sm hide-md ai-on" onClick={() => nav("/settings")} title={m.ai.note || ""}><span className="dot" />Local AI · {m.ai.model}</button>}
          <button className={`iconbtn ${copilot ? "on" : ""}`} onClick={() => setCopilot((c) => !c)} aria-label="Toggle assistant (Ctrl J)" title="Assistant (Ctrl J)"><Bot size={16} /></button>
          <button className="iconbtn" onClick={cycleTheme} aria-label={`Theme: ${theme}`} title={`Theme: ${theme}`}>{theme === "dark" ? <Moon size={16} /> : theme === "light" ? <Sun size={16} /> : <Monitor size={16} />}</button>
          {user && (
            <div className="usermenu">
              <span className="avatar" aria-hidden="true">{initials(user.display_name)}</span>
              <span className="userline"><b>{user.display_name}</b><span>{user.role.replace("_", " ")}</span></span>
              <button className="btn sm ghost" onClick={logout}>Sign out</button>
            </div>
          )}
        </div>
      </header>
      <div className="body">
        <main className="main" id="main"><EntityBar /><PageBoundary key={loc.pathname}>{children}</PageBoundary></main>
        {copilot && <Copilot groupId={groupCtx} caseId={caseCtx} onClose={() => setCopilot(false)} />}
      </div>
      {palette && <CommandPalette onClose={() => setPalette(false)} toggleTheme={cycleTheme} toggleCopilot={() => setCopilot((c) => !c)} />}
      <Tour showcase={m?.showcase_group_id ?? null} />
    </div>
  );
}

function CommandPalette({ onClose, toggleTheme, toggleCopilot }: { onClose: () => void; toggleTheme: () => void; toggleCopilot: () => void }) {
  const nav = useNavigate();
  const [q, setQ] = useState("");
  const [deb, setDeb] = useState("");
  const [i, setI] = useState(0);
  useEffect(() => { const t = setTimeout(() => setDeb(q), 140); return () => clearTimeout(t); }, [q]);
  const search = useQuery({ queryKey: ["search", deb], queryFn: () => api.get(`/api/search?q=${encodeURIComponent(deb)}`), enabled: deb.trim().length >= 2 });
  const ents = useQuery({ queryKey: ["entsearch", deb], queryFn: () => api.get(`/api/entities?q=${encodeURIComponent(deb)}&limit=6`), enabled: deb.trim().length >= 2 });
  const items = useMemo(() => {
    const out: { group: string; label: string; sub?: string; run: () => void }[] = [];
    for (const r of (search.data?.results || []) as any[]) out.push({ group: "Companies", label: r.name, sub: `${r.sector_name} · PD ${pdPct(r.pd_12m)} · exposure ${money(r.total_ead)}${r.kind === "legal_entity" ? ` · via ${r.match}` : ""}`, run: () => nav(`/obligor/${r.group_id}`) });
    for (const r of ((ents.data?.results || []) as any[]).filter((x) => !x.group_id)) out.push({ group: "Funds, sponsors, lenders", label: r.name, sub: r.kind, run: () => nav(`/relationships?node=${r.node}`) });
    const ql = q.toLowerCase();
    for (const n of ALL_NAV) if (!ql || n.label.toLowerCase().includes(ql)) out.push({ group: "Go to", label: n.label, sub: `g ${n.key}`, run: () => nav(n.to) });
    const actions = [
      { label: "Start the guided demo", run: () => { startTour(); nav("/overview"); } },
      { label: "Toggle theme", run: toggleTheme }, { label: "Toggle assistant", run: toggleCopilot },
      { label: "Run severe downturn scenario", run: () => nav("/scenarios?run=severe_global") }, { label: "Review entity matches", run: () => nav("/data?tab=resolution") },
      { label: "Import a CSV file", run: () => nav("/data?tab=imports") }, { label: "Show where our exposure comes from", run: () => nav("/connected") }, { label: "Open the exposure ledger", run: () => nav("/exposure") }, { label: "Review records that need attention", run: () => nav("/exposure?status=break") },
      { label: "Review possible duplicate companies", run: () => nav("/data?tab=resolution&view=duplicates") }, { label: "Read public token contracts", run: () => nav("/cross-market?tab=public") },
    ];
    for (const a of actions) if (!ql || a.label.toLowerCase().includes(ql)) out.push({ group: "Actions", ...a });
    return out;
  }, [search.data, ents.data, q, nav, toggleTheme, toggleCopilot]);
  useEffect(() => setI(0), [deb]);
  const run = useCallback((k: number) => { const it = items[k]; if (it) { it.run(); onClose(); } }, [items, onClose]);
  let lastGroup = "";
  return (
    <div className="overlay" onMouseDown={onClose} role="dialog" aria-modal="true" aria-label="Command palette">
      <div className="palette" onMouseDown={(e) => e.stopPropagation()}>
        <input autoFocus placeholder="Search companies, funds and legal entities, or type a command…" value={q} onChange={(e) => setQ(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Escape") onClose();
            else if (e.key === "ArrowDown") { e.preventDefault(); setI((x) => Math.min(items.length - 1, x + 1)); }
            else if (e.key === "ArrowUp") { e.preventDefault(); setI((x) => Math.max(0, x - 1)); }
            else if (e.key === "Enter") run(i);
          }} aria-label="Search" />
        <ul role="listbox">
          {items.map((it, k) => {
            const head = it.group !== lastGroup ? <div className="grp">{it.group}</div> : null;
            lastGroup = it.group;
            return (
              <div key={it.group + it.label + k}>
                {head}
                <li role="option" aria-selected={k === i} className={k === i ? "on" : ""} onMouseEnter={() => setI(k)} onClick={() => run(k)}>
                  <span>{it.label}</span>{it.sub && <span className="sub">{it.sub}</span>}
                </li>
              </div>
            );
          })}
          {!items.length && <li className="muted">No matches</li>}
        </ul>
      </div>
    </div>
  );
}
