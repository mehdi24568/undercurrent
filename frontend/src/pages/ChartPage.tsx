import { useMutation, useQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api } from "../api";
import { BookMap, type MapNode } from "../components/BookMap";
import { ErrorBox, Fig, Loading, PanelHead, RiskDot } from "../components/ui";
import { BUCKET_LABELS, money, pct, pdPct } from "../lib/format";

const EDGE_TYPES = [
  { k: "supplies", label: "Trade dependency", color: "var(--ink-2)" },
  { k: "holds", label: "Fund position", color: "var(--s2)" },
  { k: "lends", label: "Our lending", color: "var(--s1)" },
  { k: "finances", label: "Our fund finance", color: "var(--s1)" },
  { k: "sponsors", label: "Sponsor", color: "var(--muted)" },
];

export function ChartPage() {
  const nav = useNavigate();
  const q = useQuery({ queryKey: ["bookgraph"], queryFn: () => api.get("/api/network/book") });
  const [types, setTypes] = useState<Set<string>>(new Set(["supplies", "holds", "finances"]));
  const [sel, setSel] = useState<string | null>(null);
  const [focus, setFocus] = useState<string>("");
  const [table, setTable] = useState(false);
  const sim = useMutation({ mutationFn: (gid: number) => api.post("/api/network/contagion", { group_ids: [gid], severity: 1, kappa: 0.6 }) });
  const nodes = useMemo(() => (q.data?.nodes || []) as MapNode[], [q.data]);
  const edges = useMemo(() => (q.data?.edges || []) as any[], [q.data]);
  const selNode = nodes.find((n) => n.id === sel) || null;
  const focusIds = useMemo(() => {
    if (!focus) return null;
    const cg = (q.data?.connected_groups || []).find((c: any) => String(c.lead_group_id) === focus);
    return cg ? new Set<string>(cg.members.map((m: number) => `G${m}`)) : null;
  }, [focus, q.data]);
  const contagion = useMemo(() => (sim.data ? { start: sim.data.start.map((s: any) => s.group_id), rounds: sim.data.rounds } : null), [sim.data]);
  const neighbours = useMemo(() => {
    if (!selNode) return [];
    const ids = new Set<string>();
    for (const e of edges) { if (e.source === selNode.id) ids.add(e.target); if (e.target === selNode.id) ids.add(e.source); }
    return nodes.filter((n) => ids.has(n.id));
  }, [selNode, edges, nodes]);
  if (q.isError) return <div className="page"><ErrorBox error={q.error} /></div>;
  return (
    <div className="page full">
      <div className="netwrap">
        <div className="netcanvas">
          {!q.data ? <div style={{ padding: 24 }}><Loading lines={8} /></div> : table ? (
            <div style={{ position: "absolute", inset: 0, overflow: "auto", padding: "64px 18px 18px" }}>
              <table className="t"><thead><tr><th>Obligor</th><th className="r">PD</th><th className="r">Direct</th><th className="r">Look-through</th><th className="r">Connections</th></tr></thead>
                <tbody>{nodes.filter((n) => n.kind === "obligor").sort((a, b) => (b.total_ead || 0) - (a.total_ead || 0)).map((n) => (
                  <tr key={n.id} className="click" onClick={() => nav(`/obligor/${n.group_id}`)}><td className="name">{n.label}</td><td className="r"><span className="pdcell"><RiskDot pd={n.pd} /><span className="num">{pdPct(n.pd)}</span></span></td><td className="r num">{money(n.direct_ead)}</td><td className="r num">{money(n.lt_ead)}</td><td className="r num">{edges.filter((e: any) => e.source === n.id || e.target === n.id).length}</td></tr>
                ))}</tbody></table>
            </div>
          ) : <BookMap nodes={nodes} edges={edges} edgeTypes={types} selected={sel} onSelect={setSel} contagion={contagion} focusIds={focusIds} />}
          <div className="netoverlay">
            <div className="inset" style={{ padding: "10px 12px", maxWidth: 520 }}>
              <div className="eyebrow"><span className="dot" />Chart · exposure &amp; dependency network</div>
              <div className="row mt8" style={{ gap: 6 }}>
                {EDGE_TYPES.map((t) => (
                  <button key={t.k} className={`tag ${types.has(t.k) ? "on" : ""}`} onClick={() => setTypes((s) => { const n = new Set(s); if (n.has(t.k)) n.delete(t.k); else n.add(t.k); return n; })}>
                    <i style={{ width: 10, height: 2, background: t.color, display: "inline-block" }} />{t.label}
                  </button>
                ))}
              </div>
              <div className="row mt8 small ink2" style={{ gap: 12 }}>
                <span className="contour-legend">{BUCKET_LABELS.map((b, i) => <i key={b} style={{ background: `var(--risk-${i})` }} title={b} />)}</span>
                <span>PD band &lt;0.5% → &gt;20% · size = our exposure · ■ fund · ◇ sponsor · ◉ us</span>
              </div>
            </div>
            <div className="row">
              <select className="select" value={focus} onChange={(e) => setFocus(e.target.value)} aria-label="Focus connected group">
                <option value="">All connected groups</option>
                {(q.data?.connected_groups || []).map((c: any) => <option key={c.lead_group_id} value={c.lead_group_id}>{c.name} · {pct(c.pct_tier1)} T1</option>)}
              </select>
              <button className="btn" onClick={() => setTable((t) => !t)}>{table ? "Map view" : "Table view"}</button>
            </div>
          </div>
        </div>
        <aside className="netpanel" aria-label="Selection">
          {!selNode ? (
            <>
              <div className="eyebrow">How to read the chart</div>
              <h2 className="page-title" style={{ fontSize: 24 }}>Exposure travels along <em>dependencies</em></h2>
              <p className="small ink2">Nodes are obligor groups in our book, the funds we finance and their sponsors. Position comes from a force layout weighted towards trade links, so borrowers that depend on each other sit together. Scroll to zoom, drag to pan, click a node to inspect it and simulate its default.</p>
              {q.data && <div className="strip mt16"><Fig label="Nodes" value={nodes.length} /><Fig label="Links" value={edges.length} /><Fig label="Connected groups" value={(q.data.connected_groups || []).length} /></div>}
            </>
          ) : (
            <>
              <div className="eyebrow">{selNode.kind === "obligor" ? "Obligor group" : selNode.kind}</div>
              <h2 className="page-title" style={{ fontSize: 24 }}>{selNode.label}</h2>
              {selNode.kind === "obligor" && <>
                <div className="strip mt8">
                  <Fig label="PD 12m" value={pdPct(selNode.pd)} />
                  <Fig label="Exposure" value={money(selNode.total_ead)} sub={`${money(selNode.lt_ead)} look-through`} />
                </div>
                <div className="row">
                  <button className="btn primary" onClick={() => nav(`/obligor/${selNode.group_id}`)}>Open dossier</button>
                  <button className="btn accent" onClick={() => selNode.group_id != null && sim.mutate(selNode.group_id)} disabled={sim.isPending}>Simulate default</button>
                </div>
              </>}
              {sim.data && sim.data.start?.[0]?.group_id === selNode.group_id && (
                <div className="mt16">
                  <PanelHead as="h3" title="Contagion (DebtRank)" tools={<span className="muted tiny">{sim.data.rounds.length - 1} rounds</span>} />
                  <div className="small ink2">{sim.data.affected_in_book} borrowers in our book stressed; exposure-at-stress {money(sim.data.contagion_exposure_at_stress)}.</div>
                  <table className="t compact mt8"><tbody>{sim.data.affected.slice(0, 10).map((a: any) => <tr key={a.group_id} className="click" onClick={() => setSel(`G${a.group_id}`)}><td className="small">{a.name}</td><td className="r num">{a.stress.toFixed(2)}</td><td className="r num">{a.in_book ? money(a.total_ead) : "—"}</td></tr>)}</tbody></table>
                </div>
              )}
              <PanelHead as="h3" title="Connections" tools={<span className="muted tiny">{neighbours.length}</span>} />
              <table className="t compact"><tbody>{neighbours.slice(0, 30).map((n) => {
                const e = edges.find((x: any) => (x.source === selNode.id && x.target === n.id) || (x.target === selNode.id && x.source === n.id));
                return <tr key={n.id} className="click" onClick={() => setSel(n.id)}><td className="small">{n.label}<span className="sub">{e?.type}{e?.type === "supplies" ? ` · ${pct(e.weight, 0)}` : ""}</span></td><td className="r">{n.kind === "obligor" && <span className="pdcell"><RiskDot pd={n.pd} /><span className="num tiny">{pdPct(n.pd)}</span></span>}</td></tr>;
              })}</tbody></table>
            </>
          )}
        </aside>
      </div>
    </div>
  );
}
