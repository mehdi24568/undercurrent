import { useMutation, useQuery } from "@tanstack/react-query";
import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { api } from "../api";
import { BookMap, type MapNode } from "../components/BookMap";
import { ErrorBox, Fig, Loading, PanelHead, RiskDot } from "../components/ui";
import { BUCKET_LABELS, money, pct, pdPct } from "../lib/format";

const EDGE_TYPES = [
  { k: "supplies", label: "Trade", color: "var(--ink-2)", text: "supplies" },
  { k: "holds", label: "Fund positions", color: "var(--s2)", text: "holds a loan to" },
  { k: "lends", label: "Our loans", color: "var(--s1)", text: "lends to" },
  { k: "finances", label: "Our fund loans", color: "var(--s1)", text: "finances" },
  { k: "invests", label: "Our fund units", color: "var(--s1)", text: "holds units of" },
  { k: "guarantees", label: "Guarantees", color: "var(--muted)", text: "guarantees" },
  { k: "sponsors", label: "Sponsors", color: "var(--muted)", text: "sponsors" },
];
const VERB = Object.fromEntries(EDGE_TYPES.map((t) => [t.k, t.text]));

/** Largest names, dependency clusters and the two DebtRank rankings for the whole book. */
function Structure({ onPick }: { onPick: (gid: number) => void }) {
  const [tab, setTab] = useState("impact");
  const q = useQuery({ queryKey: ["structure"], queryFn: () => api.get("/api/network/structure") });
  if (q.isError) return <ErrorBox error={q.error} retry={() => q.refetch()} />;
  if (!q.data) return <Loading lines={6} />;
  const d = q.data;
  const clusters = tab === "clusters" ? d.communities : d.dependency_components;
  return (
    <>
      <div className="seg" role="tablist" aria-label="Structure">{[["impact", "Impact"], ["vulnerable", "Vulnerable"], ["clusters", "Clusters"]].map(([k, l]) => <button key={k} role="tab" aria-selected={tab === k} className={tab === k ? "on" : ""} onClick={() => setTab(k)}>{l}</button>)}</div>
      {tab === "impact" && <><p className="panel-note">Exposure to other borrowers that would come under stress if this company failed.</p>
        <table className="t compact"><tbody>{d.systemic_importance.slice(0, 12).map((r: any) => <tr key={r.group_id} className="click" onClick={() => onPick(r.group_id)}><td className="small">{r.name}<span className="sub">{r.affected_in_book} of our borrowers affected{r.in_book ? "" : " · not a borrower"}</span></td><td className="r num">{money(r.exposure_at_stress)}</td></tr>)}</tbody></table></>}
      {tab === "vulnerable" && <><p className="panel-note">How much stress reaches this company, on average, when others fail. An index, not a probability of default.</p>
        <table className="t compact"><tbody>{d.vulnerability.slice(0, 12).map((r: any) => <tr key={r.group_id} className="click" onClick={() => onPick(r.group_id)}><td className="small">{r.name}<span className="sub">{money(r.total_ead)} exposure</span></td><td className="r num">{r.index.toFixed(3)}</td></tr>)}</tbody></table></>}
      {tab === "clusters" && <><p className="panel-note">Groups of borrowers with more trade among themselves than with others.</p>
        <table className="t compact"><tbody>{clusters.slice(0, 10).map((c: any) => <tr key={c.members[0]} className="click" onClick={() => onPick(c.largest[0].group_id)}><td className="small">{c.largest.slice(0, 3).map((x: any) => x.name).join(", ")}<span className="sub">{c.size} companies</span></td><td className="r num">{money(c.total_ead)}<span className="sub">{pct(c.share)} of the book</span></td></tr>)}</tbody></table></>}
      <p className="panel-note">{d.note}</p>
    </>
  );
}

interface Sim { gid: number; name: string; severity: number; kappa: number; affected: number; amount: number }

export function ChartPage() {
  const nav = useNavigate();
  const [sp, setSp] = useSearchParams();
  const q = useQuery({ queryKey: ["bookgraph"], queryFn: () => api.get("/api/network/book") });
  const [types, setTypes] = useState<Set<string>>(new Set(["supplies", "holds", "finances"]));
  const sel = sp.get("node");
  const setSel = (id: string | null) => setSp((o) => { const n = new URLSearchParams(o); if (id) n.set("node", id); else n.delete("node"); return n; }, { replace: true });
  const [focus, setFocus] = useState<string>("");
  const [table, setTable] = useState(false);
  const [find, setFind] = useState("");
  const [severity, setSeverity] = useState(1);
  const [kappa, setKappa] = useState(0.6);
  const [sims, setSims] = useState<Sim[]>([]);
  const sim = useMutation({
    mutationFn: (gid: number) => api.post("/api/network/contagion", { group_ids: [gid], severity, kappa }),
    onSuccess: (r: any) => setSims((s) => [{ gid: r.start[0].group_id, name: r.start[0].name ?? selNode?.label ?? "", severity, kappa, affected: r.affected_in_book, amount: r.contagion_exposure_at_stress }, ...s].slice(0, 5)),
  });
  const nodes = useMemo(() => (q.data?.nodes || []) as MapNode[], [q.data]);
  const edges = useMemo(() => (q.data?.edges || []) as any[], [q.data]);
  const present = useMemo(() => new Set(edges.map((e) => e.type)), [edges]);
  const selNode = nodes.find((n) => n.id === sel) || null;
  const focusIds = useMemo(() => {
    if (!focus) return null;
    const cg = (q.data?.connected_groups || []).find((c: any) => String(c.lead_group_id) === focus);
    return cg ? new Set<string>(cg.members.map((m: number) => `G${m}`)) : null;
  }, [focus, q.data]);
  const contagion = useMemo(() => (sim.data ? { start: sim.data.start.map((s: any) => s.group_id), rounds: sim.data.rounds } : null), [sim.data]);
  const links = useMemo(() => {
    if (!selNode) return [];
    const byId = new Map(nodes.map((n) => [n.id, n]));
    return edges.filter((e) => e.source === selNode.id || e.target === selNode.id).map((e) => ({ e, out: e.source === selNode.id, n: byId.get(e.source === selNode.id ? e.target : e.source) })).filter((x) => x.n)
      .sort((a, b) => (b.n!.total_ead || 0) - (a.n!.total_ead || 0));
  }, [selNode, edges, nodes]);
  const hits = find.trim().length >= 2 ? nodes.filter((n) => n.label.toLowerCase().includes(find.trim().toLowerCase())).slice(0, 6) : [];
  useEffect(() => { if (selNode) setFind(""); }, [selNode]);
  if (q.isError) return <div className="page"><ErrorBox error={q.error} retry={() => q.refetch()} /></div>;
  return (
    <div className="page full">
      <div className="netwrap">
        <div className="netcanvas">
          {!q.data ? <div style={{ padding: 24 }}><Loading lines={8} /></div> : table ? (
            <div style={{ position: "absolute", inset: 0, overflow: "auto", padding: "132px 18px 18px" }}>
              <table className="t"><thead><tr><th>Company</th><th className="r">PD</th><th className="r">Direct</th><th className="r">Through funds</th><th className="r">Connections</th></tr></thead>
                <tbody>{nodes.filter((n) => n.kind === "obligor" && (!focusIds || focusIds.has(n.id))).sort((a, b) => (b.total_ead || 0) - (a.total_ead || 0)).map((n) => (
                  <tr key={n.id} className="click" onClick={() => setSel(n.id)}><td className="name">{n.label}</td><td className="r"><span className="pdcell"><RiskDot pd={n.pd} /><span className="num">{pdPct(n.pd)}</span></span></td><td className="r num">{money(n.direct_ead)}</td><td className="r num">{money(n.lt_ead)}</td><td className="r num">{edges.filter((e: any) => types.has(e.type) && (e.source === n.id || e.target === n.id)).length}</td></tr>
                ))}</tbody></table>
            </div>
          ) : <BookMap nodes={nodes} edges={edges} edgeTypes={types} selected={sel} onSelect={setSel} contagion={contagion} focusIds={focusIds} />}
          <div className="netoverlay">
            <div className="inset" style={{ padding: "10px 12px", maxWidth: 560 }}>
              <div className="row" style={{ gap: 6 }}>
                <input className="input" style={{ minWidth: 220 }} placeholder="Find a company, fund or sponsor" value={find} onChange={(e) => setFind(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && hits[0]) setSel(hits[0].id); }} aria-label="Find on the map" />
                {hits.map((n) => <button key={n.id} className="tag" onClick={() => setSel(n.id)}>{n.label}</button>)}
              </div>
              <div className="row mt8" style={{ gap: 6 }}>
                {EDGE_TYPES.filter((t) => present.has(t.k)).map((t) => (
                  <button key={t.k} className={`tag ${types.has(t.k) ? "on" : ""}`} aria-pressed={types.has(t.k)} onClick={() => setTypes((s) => { const n = new Set(s); if (n.has(t.k)) n.delete(t.k); else n.add(t.k); return n; })}>
                    <i style={{ width: 10, height: 2, background: t.color, display: "inline-block" }} />{t.label}
                  </button>
                ))}
              </div>
              <div className="row mt8 small ink2" style={{ gap: 12 }}>
                <span className="contour-legend">{BUCKET_LABELS.map((b, i) => <i key={b} style={{ background: `var(--risk-${i})` }} title={b} />)}</span>
                <span>PD under 0.5% to over 20% · size is our exposure · ■ fund · ◇ sponsor · ◉ us</span>
              </div>
            </div>
            <div className="row">
              <select className="select" value={focus} onChange={(e) => setFocus(e.target.value)} aria-label="Focus on a connected group">
                <option value="">All connected groups</option>
                {(q.data?.connected_groups || []).map((c: any) => <option key={c.lead_group_id} value={c.lead_group_id}>{c.name.replace(" (connected group)", "")} · {pct(c.pct_tier1)} of Tier 1</option>)}
              </select>
              <button className="btn" onClick={() => setTable((t) => !t)}>{table ? "Map" : "Table"}</button>
            </div>
          </div>
        </div>
        <aside className="netpanel" aria-label="Selection">
          {!selNode ? (
            <>
              <div className="eyebrow">Network</div>
              <h2 className="page-title" style={{ fontSize: 24 }}>Exposure travels along <em>dependencies</em></h2>
              <p className="small ink2">Borrowers, the funds we finance and their sponsors. Companies that trade with each other sit close together. Select one to see its links, or simulate its default.</p>
              {q.data && <div className="strip s3 mt16"><Fig label="Names" value={nodes.length} /><Fig label="Links" value={edges.length} /><Fig label="Connected groups" value={(q.data.connected_groups || []).length} /></div>}
              <Structure onPick={(g) => setSel(`G${g}`)} />
            </>
          ) : (
            <>
              <div className="between"><div className="eyebrow">{selNode.kind === "obligor" ? "Company" : selNode.kind}</div><button className="btn sm ghost" onClick={() => setSel(null)}>Back to the book</button></div>
              <h2 className="page-title" style={{ fontSize: 24 }}>{selNode.label}</h2>
              {selNode.kind === "obligor" && <>
                <div className="strip mt8">
                  <Fig label="12-month PD" value={pdPct(selNode.pd)} />
                  <Fig label="Exposure" value={money(selNode.total_ead)} sub={`${money(selNode.lt_ead)} through funds`} />
                </div>
                <div className="row">
                  <button className="btn primary" onClick={() => nav(`/obligor/${selNode.group_id}`)}>Open dossier</button>
                  <Link className="btn" to={`/entities?node=${selNode.id}`}>Evidence</Link>
                </div>
                <PanelHead as="h3" title="If it failed" />
                <div className="grid" style={{ gap: 10 }}>
                  <label className="field c6">Severity · {severity.toFixed(2)}<input type="range" min={0.1} max={1} step={0.05} value={severity} onChange={(e) => setSeverity(Number(e.target.value))} /></label>
                  <label className="field c6">Contagion κ · {kappa.toFixed(2)}<input type="range" min={0} max={1} step={0.05} value={kappa} onChange={(e) => setKappa(Number(e.target.value))} /></label>
                </div>
                <button className="btn accent mt8" onClick={() => selNode.group_id != null && sim.mutate(selNode.group_id)} disabled={sim.isPending}>{sim.isPending ? "Spreading…" : "Simulate default"}</button>
                {sim.isError && <ErrorBox error={sim.error} />}
              </>}
              {sim.data && sim.data.start?.[0]?.group_id === selNode.group_id && (
                <div className="mt16">
                  <div className="small ink2">{sim.data.affected_in_book ? `${sim.data.affected_in_book} of our borrowers come under stress; ${money(sim.data.contagion_exposure_at_stress)} of exposure weighted by how hard they are hit.` : "No borrower of ours depends on it, so nothing spreads."}</div>
                  <table className="t compact mt8"><tbody>{sim.data.affected.slice(0, 10).map((a: any) => <tr key={a.group_id} className="click" onClick={() => setSel(`G${a.group_id}`)}><td className="small">{a.name}<span className="sub">via {a.via_name}</span></td><td className="r num">{a.stress.toFixed(2)}</td><td className="r num">{a.in_book ? money(a.total_ead) : "—"}</td></tr>)}</tbody></table>
                  <p className="panel-note">Stress runs from 0 to 1. It is a DebtRank index under the chosen κ, not a probability or a loss.</p>
                </div>
              )}
              {sims.length > 1 && <><PanelHead as="h3" title="Simulations compared" /><table className="t compact"><thead><tr><th>Start</th><th className="r">κ</th><th className="r">Severity</th><th className="r">Hit</th><th className="r">Stressed</th></tr></thead><tbody>{sims.map((s, i) => <tr key={i}><td className="small">{s.name}</td><td className="r num">{s.kappa.toFixed(2)}</td><td className="r num">{s.severity.toFixed(2)}</td><td className="r num">{s.affected}</td><td className="r num">{money(s.amount)}</td></tr>)}</tbody></table></>}
              <PanelHead as="h3" title="Connections" tools={<span className="muted tiny">{links.length}</span>} />
              <table className="t compact"><tbody>{links.slice(0, 40).map(({ e, out, n }, i) => (
                <tr key={`${n!.id}${e.type}${i}`} className="click" onClick={() => setSel(n!.id)}>
                  <td className="small">{n!.label}<span className="sub">{out ? `${VERB[e.type] || e.type} this` : `${VERB[e.type] || e.type} ${selNode.kind === "obligor" ? "the company" : "it"}`}{e.type === "supplies" ? ` · ${pct(e.weight, 0)} of the supplier's revenue` : e.lt_ead ? ` · ${money(e.lt_ead)} reaches us` : ""}</span></td>
                  <td className="r">{n!.kind === "obligor" && <span className="pdcell"><RiskDot pd={n!.pd} /><span className="num tiny">{pdPct(n!.pd)}</span></span>}</td>
                  <td className="r"><Link className="ext tiny" to={`/entities?node=${selNode.id}&with=${n!.id}`} onClick={(ev) => ev.stopPropagation()}>path</Link></td>
                </tr>
              ))}</tbody></table>
              {links.length > 40 && <p className="panel-note">40 of {links.length} shown. <Link to={`/entities?node=${selNode.id}`}>See all</Link></p>}
            </>
          )}
        </aside>
      </div>
    </div>
  );
}
