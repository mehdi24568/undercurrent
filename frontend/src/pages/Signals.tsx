import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { useOpenCase } from "../lib/useOpenCase";
import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useSearchParams } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { Sparkline } from "../components/charts";
import { ErrorBox, Loading, PanelHead, RiskDot, SECTOR_SHORT, Sev } from "../components/ui";
import { FAMILY_LABELS, money, pct, pdPct, periodLabel } from "../lib/format";

type SortKey = "priority" | "pd_12m" | "total_ead" | "headroom" | "signals";

export function Signals({ embedded = false }: { embedded?: boolean } = {}) {
  const nav = useNavigate();
  const { can } = useAuth();
  const [sp, setSp] = useSearchParams();
  const family = sp.get("family") || "";
  const sector = sp.get("sector") || "";
  const minSev = sp.get("sev") || "";
  const [text, setText] = useState("");
  const [sort, setSort] = useState<{ k: SortKey; desc: boolean }>({ k: "priority", desc: true });
  const [sel, setSel] = useState<number | null>(null);
  const tbody = useRef<HTMLTableSectionElement>(null);
  const meta = useQuery({ queryKey: ["meta"], queryFn: () => api.get("/api/meta") });
  const q = useQuery({
    queryKey: ["queue", family, sector, minSev],
    queryFn: () => api.get(`/api/signals/queue?limit=500${family ? `&family=${family}` : ""}${sector ? `&sector=${sector}` : ""}${minSev ? `&min_severity=${minSev}` : ""}`),
    placeholderData: keepPreviousData,
  });
  const rows = useMemo(() => {
    let r = (q.data?.rows || []) as any[];
    if (text.trim()) r = r.filter((x) => x.name.toLowerCase().includes(text.toLowerCase()));
    const v = (x: any) => (sort.k === "headroom" ? (x.headroom ?? 9) : (x[sort.k] ?? -1));
    return [...r].sort((a, b) => (sort.desc ? v(b) - v(a) : v(a) - v(b)));
  }, [q.data, text, sort]);
  useEffect(() => { if (rows.length && (sel == null || !rows.find((r) => r.group_id === sel))) setSel(rows[0].group_id); }, [rows, sel]);
  const selected = rows.find((r) => r.group_id === sel);
  const detail = useQuery({ queryKey: ["group", sel], queryFn: () => api.get(`/api/groups/${sel}`), enabled: sel != null });
  const openCase = useOpenCase();

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement)?.tagName;
      if (tag === "INPUT" || tag === "SELECT" || tag === "TEXTAREA" || e.metaKey || e.ctrlKey) return;
      const idx = rows.findIndex((r) => r.group_id === sel);
      if (e.key === "j" || e.key === "ArrowDown") { e.preventDefault(); const n = rows[Math.min(rows.length - 1, idx + 1)]; if (n) setSel(n.group_id); }
      if (e.key === "k" || e.key === "ArrowUp") { e.preventDefault(); const n = rows[Math.max(0, idx - 1)]; if (n) setSel(n.group_id); }
      if (e.key === "Enter" && sel != null) nav(`/obligor/${sel}`);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [rows, sel, nav]);
  useEffect(() => {
    const el = tbody.current?.querySelector("tr.sel") as HTMLElement | null;
    el?.scrollIntoView({ block: "nearest" });
  }, [sel]);

  const setParam = (k: string, v: string) => { const n = new URLSearchParams(sp); if (v) n.set(k, v); else n.delete(k); setSp(n, { replace: true }); };
  const th = (k: SortKey, label: string, right = true) => (
    <th className={`sortable ${right ? "r" : ""}`} onClick={() => setSort((s) => ({ k, desc: s.k === k ? !s.desc : true }))} aria-sort={sort.k === k ? (sort.desc ? "descending" : "ascending") : "none"}>
      {label}{sort.k === k ? (sort.desc ? " ↓" : " ↑") : ""}
    </th>
  );
  const maxEad = Math.max(1, ...rows.map((r) => r.total_ead));
  const sectors = meta.data?.sectors || {};
  return (
    <div className={embedded ? undefined : "page"}>
      {embedded ? <p className="lede" style={{ marginBottom: 6 }}>Priority blends model PD (45%), loss impact (EAD × LGD, 30%) and corroborating signals (25%). Keyboard: <kbd>j</kbd>/<kbd>k</kbd> to move, <kbd>Enter</kbd> to open.</p> : (
      <div className="page-head">
        <div>
          <div className="eyebrow"><span className="dot" />Early-warning queue · {q.data ? `${q.data.total} obligor groups ranked` : "…"}</div>
          <h1 className="page-title">Signals, <em>in the order they deserve attention</em></h1>
          <p className="lede">Priority blends model PD (45%), loss impact (EAD × LGD, 30%) and the weight of corroborating signals (25%). Each signal is a transparent rule linked to its source records. Keyboard: <kbd>j</kbd>/<kbd>k</kbd> to move, <kbd>Enter</kbd> to open.</p>
        </div>
      </div>)}
      <div className="filters" role="toolbar" aria-label="Filters">
        <button className={`tag ${!family ? "on" : ""}`} onClick={() => setParam("family", "")}>All families</button>
        {Object.entries(FAMILY_LABELS).map(([k, l]) => <button key={k} className={`tag ${family === k ? "on" : ""}`} onClick={() => setParam("family", family === k ? "" : k)}>{l}</button>)}
        <span style={{ flex: 1 }} />
        <select className="select" value={sector} onChange={(e) => setParam("sector", e.target.value)} aria-label="Sector">
          <option value="">All sectors</option>
          {Object.entries(sectors).map(([k, v]) => <option key={k} value={k}>{v as string}</option>)}
        </select>
        <select className="select" value={minSev} onChange={(e) => setParam("sev", e.target.value)} aria-label="Minimum severity">
          <option value="">Any severity</option><option value="watch">Watch +</option><option value="high">High +</option><option value="critical">Critical</option>
        </select>
        <input className="input" placeholder="Filter by name" value={text} onChange={(e) => setText(e.target.value)} aria-label="Filter by name" />
      </div>
      {q.isError ? <ErrorBox error={q.error} retry={() => q.refetch()} /> : !q.data ? <Loading lines={10} /> : (
        <div className="split">
          <div className={`tablewrap ${q.isFetching ? "stale" : ""}`}>
            <table className="t">
              <thead>
                <tr>
                  <th>#</th><th>Obligor group</th>{th("priority", "Priority")}{th("pd_12m", "PD 12m")}<th className="r">8q trend</th>{th("total_ead", "Exposure")}{th("headroom", "Headroom")}{th("signals", "Signals")}<th>Leading signals</th>
                </tr>
              </thead>
              <tbody ref={tbody}>
                {rows.map((r) => (
                  <tr key={r.group_id} className={`click ${r.group_id === sel ? "sel" : ""}`} onClick={() => setSel(r.group_id)} onDoubleClick={() => nav(`/obligor/${r.group_id}`)}>
                    <td className="num muted">{r.rank}</td>
                    <td style={{ minWidth: 200 }}><span className="name">{r.name}</span><span className="sub">{SECTOR_SHORT[r.sector] || r.sector} · {r.country}{r.bank_direct ? "" : " · look-through only"}</span></td>
                    <td className="r"><span className="prio">{r.priority.toFixed(0)}<span className="pbar"><span style={{ width: `${r.priority}%` }} /></span></span></td>
                    <td className="r"><span className="pdcell"><RiskDot pd={r.pd_12m} /><span className="num">{pdPct(r.pd_12m)}</span></span></td>
                    <td className="r"><Sparkline values={r.pd_spark} /></td>
                    <td className="r" style={{ minWidth: 150 }}>
                      <div className="cellbar" title={`Direct ${money(r.direct_ead)} · look-through ${money(r.lt_ead)}`}>
                        <span className="track"><span className="seg1" style={{ width: `${(r.direct_ead / maxEad) * 100}%` }} /><span className="seg2" style={{ width: `${(r.lt_ead / maxEad) * 100}%` }} /></span>
                        <span className="num" style={{ minWidth: 52, textAlign: "right" }}>{money(r.total_ead)}</span>
                      </div>
                    </td>
                    <td className="r num">{r.headroom == null ? <span className="muted">—</span> : <span style={{ color: r.headroom < 0 ? "var(--st-critical-ink)" : r.headroom < 0.1 ? "var(--st-high-ink)" : undefined }}>{pct(r.headroom, 0)}</span>}</td>
                    <td className="r"><span className="row" style={{ gap: 8, justifyContent: "flex-end" }}>{r.critical > 0 && <Sev s="critical" label={String(r.critical)} />}{r.high > 0 && <Sev s="high" label={String(r.high)} />}{!r.critical && !r.high && <span className="muted num">{r.signals}</span>}</span></td>
                    <td className="small" style={{ minWidth: 220 }}><span className="clamp2">{r.top_signals.slice(0, 2).map((s: any) => s.title).join(" · ") || <span className="muted">—</span>}</span></td>
                  </tr>
                ))}
              </tbody>
            </table>
            {!rows.length && <div className="empty mt16"><b>No obligors match these filters.</b>Clear a filter to widen the queue.</div>}
            <div className="legend mt8"><span><i className="sq" style={{ background: "var(--s1)" }} />Direct</span><span><i className="sq" style={{ background: "var(--s2)" }} />Look-through</span><span className="muted">PD dot: band from &lt;0.5% (light) to &gt;20% (dark)</span></div>
          </div>
          <aside className="preview" aria-label="Selected obligor">
            {!selected ? <Loading /> : (
              <>
                <div className="eyebrow">Rank {selected.rank} · priority {selected.priority.toFixed(0)}</div>
                <h3>{selected.name}</h3>
                <div className="metaline">
                  <span>{selected.sector_name}</span><span>{selected.country}</span>{selected.sponsor && <span>Sponsor: {selected.sponsor}</span>}
                </div>
                <div className="strip mt16" style={{ marginBottom: 12 }}>
                  <div className="fig"><div className="l">PD 12m</div><div className="v" style={{ fontSize: 20 }}>{pdPct(selected.pd_12m)}</div></div>
                  <div className="fig"><div className="l">Exposure</div><div className="v" style={{ fontSize: 20 }}>{money(selected.total_ead)}</div><div className="s">{money(selected.lt_ead)} look-through</div></div>
                </div>
                <div className="small muted">Priority components: risk {pct(selected.components.risk, 0)} · impact {pct(selected.components.impact, 0)} · evidence {pct(selected.components.evidence, 0)}</div>
                <PanelHead as="h3" title="Signals" tools={<span className="muted tiny">{detail.data?.signals?.length ?? "…"}</span>} />
                {!detail.data ? <Loading /> : (
                  <ul className="siglist">
                    {[...detail.data.signals].sort((a: any, b: any) => ["critical", "high", "watch"].indexOf(a.severity) - ["critical", "high", "watch"].indexOf(b.severity)).map((s: any) => (
                      <li key={s.code}>
                        <div><Sev s={s.severity} /><div className="t3">{FAMILY_LABELS[s.family] || s.family}</div></div>
                        <div><div className="t1">{s.title}</div><div className="t2">{s.detail}</div><div className="t3">since {periodLabel(s.since)} · {s.evidence.length} source record{s.evidence.length === 1 ? "" : "s"}</div></div>
                      </li>
                    ))}
                    {!detail.data.signals.length && <li><span /><span className="muted">No active signals.</span></li>}
                  </ul>
                )}
                <div className="row mt16">
                  <button className="btn primary" onClick={() => nav(`/obligor/${selected.group_id}`)}>Open dossier</button>
                  {can("write_case") && <button className="btn" onClick={() => openCase.mutate(selected.group_id)} disabled={openCase.isPending}>Open case</button>}
                </div>
                {openCase.isError && !/Case #/.test((openCase.error as Error).message) && <div className="errorbox mt8">{(openCase.error as Error).message}</div>}
              </>
            )}
          </aside>
        </div>
      )}
    </div>
  );
}
