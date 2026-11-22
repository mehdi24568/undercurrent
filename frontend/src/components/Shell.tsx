import { useQuery } from "@tanstack/react-query";
import { Bot, Monitor, Moon, Search, Sun } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { NavLink, useLocation, useNavigate } from "react-router-dom";
import { api, type Meta } from "../api";
import { useAuth } from "../auth";
import { initials, money, pdPct, periodEnd } from "../lib/format";
import { applyTheme, readStore, writeStore, type ThemePref } from "../lib/storage";
import { Copilot } from "./Copilot";

const NAV = [
  { to: "/book", label: "Book", key: "b" },
  { to: "/signals", label: "Signals", key: "s" },
  { to: "/chart", label: "Chart", key: "n" },
  { to: "/stress", label: "Stress", key: "t" },
  { to: "/cases", label: "Cases", key: "c" },
  { to: "/data", label: "Data", key: "d" },
  { to: "/models", label: "Models", key: "m" },
];

function Mark() {
  return (
    <svg width="26" height="26" viewBox="0 0 32 32" aria-hidden="true">
      <g fill="none" stroke="var(--ink)" strokeWidth="1.7" strokeLinecap="round">
        <path d="M4 11c4-3 8-3 12 0s8 3 12 0" />
        <path d="M4 16.5c4-3 8-3 12 0s8 3 12 0" opacity=".65" />
        <path d="M4 22c4-3 8-3 12 0s8 3 12 0" opacity=".35" />
      </g>
      <circle cx="22.6" cy="18" r="2.7" fill="var(--accent)" />
    </svg>
  );
}

export function useMeta() {
  return useQuery({ queryKey: ["meta"], queryFn: () => api.get<Meta>("/api/meta"), staleTime: 60_000 });
}

export function Shell({ children }: { children: ReactNode }) {
  const { user, logout } = useAuth();
  const meta = useMeta();
  const nav = useNavigate();
  const loc = useLocation();
  const [palette, setPalette] = useState(false);
  const [copilot, setCopilot] = useState(() => readStore("uc.copilot") === "1");
  const [theme, setTheme] = useState<ThemePref>(() => (readStore("uc.theme") as ThemePref) || "system");
  const pending = useRef<string | null>(null);

  useEffect(() => { applyTheme(theme); writeStore("uc.theme", theme); }, [theme]);
  useEffect(() => { writeStore("uc.copilot", copilot ? "1" : "0"); }, [copilot]);
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement)?.tagName;
      const typing = tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || (e.target as HTMLElement)?.isContentEditable;
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") { e.preventDefault(); setPalette((p) => !p); return; }
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "j") { e.preventDefault(); setCopilot((c) => !c); return; }
      if (typing || e.metaKey || e.ctrlKey || e.altKey) return;
      if (e.key === "/") { e.preventDefault(); setPalette(true); return; }
      if (pending.current === "g") {
        const hit = NAV.find((n) => n.key === e.key.toLowerCase());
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
  const groupCtx = useMemo(() => {
    const mm = /^\/obligor\/(\d+)/.exec(loc.pathname);
    return mm ? Number(mm[1]) : null;
  }, [loc.pathname]);
  const caseCtx = useMemo(() => {
    const mm = /^\/cases\/(\d+)/.exec(loc.pathname);
    return mm ? Number(mm[1]) : null;
  }, [loc.pathname]);

  return (
    <div className="shell">
      <a href="#main" className="sr-only">Skip to content</a>
      <header className="topbar">
        <NavLink to="/book" className="brand" aria-label="Undercurrent home"><Mark /><span className="brand-word">Under<i>current</i></span></NavLink>
        <nav className="nav" aria-label="Primary">
          {NAV.map((n) => <NavLink key={n.to} to={n.to} title={`${n.label} (g then ${n.key})`} className={({ isActive }) => (isActive ? "active" : "")}>{n.label}<span className="k">g{n.key}</span></NavLink>)}
        </nav>
        <div className="top-right">
          <button className="searchbtn" onClick={() => setPalette(true)} aria-label="Search and commands"><Search size={14} /><span className="lbl">Obligor, fund, action…</span><kbd>Ctrl K</kbd></button>
          {m && <span className="chip hide-sm" title={`Data as of quarter end; analytics ${m.analytics_stale ? "pending refresh" : "current"}`}>As of {periodEnd(m.as_of)}</span>}
          {m?.synthetic && <span className="chip synthetic" title={m.notice}>Synthetic data</span>}
          {m && <button className={`chip hide-sm hide-md ${m.ai.mode === "llm" ? "ai-on" : ""}`} onClick={() => setCopilot((c) => !c)} title={m.ai.note || `${m.ai.provider} · ${m.ai.model}`}>
            <Bot size={12} />{m.ai.mode === "llm" ? m.ai.model : "AI: deterministic"}</button>}
          <button className={`iconbtn ${copilot ? "on" : ""}`} onClick={() => setCopilot((c) => !c)} aria-label="Toggle copilot (Ctrl J)" title="Copilot (Ctrl J)"><Bot size={16} /></button>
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
        <main className="main" id="main">{children}</main>
        {copilot && <Copilot groupId={groupCtx} caseId={caseCtx} onClose={() => setCopilot(false)} />}
      </div>
      {palette && <CommandPalette onClose={() => setPalette(false)} toggleTheme={cycleTheme} toggleCopilot={() => setCopilot((c) => !c)} />}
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
  const items = useMemo(() => {
    const out: { group: string; label: string; sub?: string; run: () => void }[] = [];
    for (const r of (search.data?.results || []) as any[]) out.push({ group: "Obligors", label: r.name, sub: `${r.sector_name} · PD ${pdPct(r.pd_12m)} · exposure ${money(r.total_ead)}${r.kind === "legal_entity" ? ` · via ${r.match}` : ""}`, run: () => nav(`/obligor/${r.group_id}`) });
    const ql = q.toLowerCase();
    for (const n of NAV) if (!ql || n.label.toLowerCase().includes(ql)) out.push({ group: "Go to", label: n.label, sub: `g ${n.key}`, run: () => nav(n.to) });
    const actions = [
      { label: "Toggle theme", run: toggleTheme }, { label: "Toggle copilot", run: toggleCopilot },
      { label: "Run severe downturn scenario", run: () => nav("/stress?run=severe_global") }, { label: "Review entity matches", run: () => nav("/data?tab=resolution") },
      { label: "Upload reporting package", run: () => nav("/data?tab=uploads") },
    ];
    for (const a of actions) if (!ql || a.label.toLowerCase().includes(ql)) out.push({ group: "Actions", ...a });
    return out;
  }, [search.data, q, nav, toggleTheme, toggleCopilot]);
  useEffect(() => setI(0), [deb]);
  const run = useCallback((k: number) => { const it = items[k]; if (it) { it.run(); onClose(); } }, [items, onClose]);
  let lastGroup = "";
  return (
    <div className="overlay" onMouseDown={onClose} role="dialog" aria-modal="true" aria-label="Command palette">
      <div className="palette" onMouseDown={(e) => e.stopPropagation()}>
        <input autoFocus placeholder="Search obligors and legal entities, or type a command…" value={q} onChange={(e) => setQ(e.target.value)}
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
