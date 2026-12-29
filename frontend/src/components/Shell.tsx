// The synthetic sandbox: Halvane Bank, its people, its assistant. It says on every page that its records are invented.
import { useQuery } from "@tanstack/react-query";
import { Bot } from "lucide-react";
import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import { useLocation, useNavigate } from "react-router-dom";
import { api, type Meta } from "../api";
import { useAuth } from "../auth";
import { EntityProvider, useEntity } from "../lib/entity";
import { initials, money, pdPct, stamp } from "../lib/format";
import { readStore, writeStore } from "../lib/storage";
import { Copilot } from "./Copilot";
import { EntityBar } from "./EntityBar";
import { Frame, Palette, useSettled, type PaletteItem } from "./Frame";
import { SANDBOX_AREAS } from "./nav";
import { Tour, startTour } from "./Tour";

const PAGES = SANDBOX_AREAS.flatMap((a) => a.pages);

export function useMeta() {
  return useQuery({ queryKey: ["meta"], queryFn: () => api.get<Meta>("/api/meta"), staleTime: 30_000 });
}

/** Below this width the assistant covers the page, so it only opens when asked for. Matches the breakpoint in app.css. */
const narrow = () => window.innerWidth <= 900;

export function Shell({ children }: { children: ReactNode }) {
  return <EntityProvider><Sandbox>{children}</Sandbox></EntityProvider>;
}

function Sandbox({ children }: { children: ReactNode }) {
  const { user, logout } = useAuth();
  const meta = useMeta();
  const loc = useLocation();
  const [copilot, setCopilot] = useState(() => readStore("uc.copilot") === "1" && !narrow());
  const feed = useQuery({ queryKey: ["feed"], queryFn: () => api.get("/api/feed"), staleTime: 60_000 });
  const { gid } = useEntity();
  const caseId = useMemo(() => { const m = /^\/cases\/(\d+)/.exec(loc.pathname); return m ? Number(m[1]) : null; }, [loc.pathname]);
  useEffect(() => { writeStore("uc.copilot", copilot ? "1" : "0"); }, [copilot]);
  useEffect(() => { if (narrow()) setCopilot(false); }, [loc.pathname]);
  const onKey = useCallback((e: KeyboardEvent) => {
    if (!(e.metaKey || e.ctrlKey) || e.key.toLowerCase() !== "j") return false;
    e.preventDefault();
    setCopilot((c) => !c);
    return true;
  }, []);
  const m = meta.data;
  const toggle = () => setCopilot((c) => !c);
  return (
    <Frame world="sandbox" areas={SANDBOX_AREAS} badges={{ "/feed": feed.data?.summary?.unreviewed }} search="Find a company or command" onKey={onKey}
      context={m && <span className="hide-sm" title={`Reporting period ${m.as_of}`}>As known on <b>{stamp(m.knowledge_date, false)}</b>, amounts in USD</span>}
      notice={<><div className="sandboxbar" role="note" title={m?.notice}><b>Synthetic data.</b> Halvane Bank and every company here are invented.</div><EntityBar /></>}
      tools={<>
        <button className={`iconbtn ${copilot ? "on" : ""}`} onClick={toggle} aria-label="Toggle assistant (Ctrl J)" title={m?.ai?.mode === "llm" ? `Assistant (Ctrl J): local model ${m.ai.model}` : "Assistant (Ctrl J)"}><Bot size={16} /></button>
        {user && (
          <div className="usermenu">
            <span className="avatar" aria-hidden="true">{initials(user.display_name)}</span>
            <span className="userline"><b>{user.display_name}</b><span>{user.role.replace("_", " ")}</span></span>
            <button className="btn sm ghost" onClick={logout}>Sign out</button>
          </div>
        )}
      </>}
      side={copilot && <Copilot groupId={gid} caseId={caseId} onClose={() => setCopilot(false)} />}
      palette={(close, cycleTheme) => <Commands onClose={close} toggleTheme={cycleTheme} toggleCopilot={toggle} />}>
      {children}
      <Tour showcase={m?.showcase_group_id ?? null} />
    </Frame>
  );
}

function Commands({ onClose, toggleTheme, toggleCopilot }: { onClose: () => void; toggleTheme: () => void; toggleCopilot: () => void }) {
  const nav = useNavigate();
  const [q, setQ] = useState("");
  const deb = useSettled(q);
  const search = useQuery({ queryKey: ["search", deb], queryFn: () => api.get(`/api/search?q=${encodeURIComponent(deb)}`), enabled: deb.trim().length >= 2 });
  const ents = useQuery({ queryKey: ["entsearch", deb], queryFn: () => api.get(`/api/entities?q=${encodeURIComponent(deb)}&limit=6`), enabled: deb.trim().length >= 2 });
  const items = useMemo(() => {
    const out: PaletteItem[] = [];
    for (const r of (search.data?.results || []) as any[]) out.push({ group: "Companies", label: r.name, sub: `${r.sector_name} · PD ${pdPct(r.pd_12m)} · exposure ${money(r.total_ead)}${r.kind === "legal_entity" ? ` · via ${r.match}` : ""}`, run: () => nav(`/obligor/${r.group_id}`) });
    for (const r of ((ents.data?.results || []) as any[]).filter((x) => !x.group_id)) out.push({ group: "Funds, sponsors, lenders", label: r.name, sub: r.kind, run: () => nav(`/relationships?node=${r.node}`) });
    const ql = q.toLowerCase();
    for (const p of PAGES) if (!ql || p.label.toLowerCase().includes(ql)) out.push({ group: "Go to", label: p.label, sub: `g ${p.key}`, run: () => nav(p.to) });
    const actions = [
      { label: "Open the real-data workspace", run: () => nav("/real") }, { label: "Start the guided demo", run: () => { startTour(); nav("/overview"); } },
      { label: "Change theme", run: toggleTheme }, { label: "Toggle assistant", run: toggleCopilot },
      { label: "Run severe downturn scenario", run: () => nav("/scenarios?run=severe_global") }, { label: "Review entity matches", run: () => nav("/data?tab=resolution") },
      { label: "Import a CSV file", run: () => nav("/data?tab=imports") }, { label: "Review records that need attention", run: () => nav("/exposure?status=break") },
      { label: "Review possible duplicate companies", run: () => nav("/data?tab=resolution&view=duplicates") }, { label: "Read public token contracts", run: () => nav("/cross-market?tab=public") },
    ];
    for (const a of actions) if (!ql || a.label.toLowerCase().includes(ql)) out.push({ group: "Actions", ...a });
    return out;
  }, [search.data, ents.data, q, nav, toggleTheme, toggleCopilot]);
  return <Palette q={q} setQ={setQ} items={items} placeholder="Search companies, funds and legal entities, or type a command…" onClose={onClose} />;
}
