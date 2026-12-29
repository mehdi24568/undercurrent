// "Depth chart": an obligor at the centre of contour rings (1st / 2nd degree), relationships by sector of the dial.
import { useMemo, useState } from "react";
import { money, pdPct, riskColor } from "../lib/format";
import { useWidth } from "./charts";

export interface GNode { id: string; kind: string; label: string; group_id?: number | null; pd?: number | null; total_ead?: number | null; direct_ead?: number | null; lt_ead?: number | null; in_book?: boolean; status?: string; critical?: boolean }
export interface GEdge { source: string; target: string; type: string; weight?: number | null; collateral?: string | null; mark?: number | null }

const ORDER = ["customer", "supplier", "fund", "bank", "sponsor", "claims", "other"];
const EDGE_STYLE: Record<string, { color: string; dash?: string; label: string }> = {
  supplies: { color: "var(--ink-2)", label: "Trade dependency" },
  lends: { color: "var(--s1)", label: "Our direct lending" },
  holds: { color: "var(--s2)", label: "Fund position (look-through)" },
  finances: { color: "var(--s1)", dash: "2 3", label: "Our fund finance" },
  sponsors: { color: "var(--muted)", dash: "1 3", label: "Sponsor ownership" },
  claims: { color: "var(--g-claim)", dash: "5 3", label: "Registry claim" },
};

function relationOf(center: string, n: GNode, edges: GEdge[]): string {
  const e = edges.find((x) => (x.source === n.id && x.target === center) || (x.target === n.id && x.source === center));
  if (!e) return "other";
  if (e.type === "supplies") return e.source === n.id ? "supplier" : "customer";
  if (e.type === "holds") return "fund";
  if (e.type === "lends" || e.type === "finances") return "bank";
  if (e.type === "sponsors") return "sponsor";
  if (e.type === "claims") return "claims";
  return "other";
}

export function DepthChart({ center, nodes, edges, stress, onOpen, height = 560 }: {
  center: string; nodes: GNode[]; edges: GEdge[]; stress?: Record<number, number>; onOpen?: (n: GNode) => void; height?: number;
}) {
  const [ref, width] = useWidth<HTMLDivElement>(320);
  const [hover, setHover] = useState<string | null>(null);
  const layout = useMemo(() => {
    const adj = new Map<string, Set<string>>();
    for (const e of edges) {
      if (!adj.has(e.source)) adj.set(e.source, new Set());
      if (!adj.has(e.target)) adj.set(e.target, new Set());
      adj.get(e.source)!.add(e.target);
      adj.get(e.target)!.add(e.source);
    }
    const dist = new Map<string, number>([[center, 0]]);
    const q = [center];
    while (q.length) {
      const u = q.shift()!;
      for (const v of adj.get(u) || []) if (!dist.has(v)) { dist.set(v, dist.get(u)! + 1); q.push(v); }
    }
    const byId = new Map(nodes.map((n) => [n.id, n]));
    const ring1 = nodes.filter((n) => dist.get(n.id) === 1).map((n) => ({ n, rel: relationOf(center, n, edges) }));
    ring1.sort((a, b) => ORDER.indexOf(a.rel) - ORDER.indexOf(b.rel) || (b.n.total_ead || 0) - (a.n.total_ead || 0));
    const R = Math.min(width, height) / 2 - 64;
    const cx = width / 2, cy = height / 2;
    const pos = new Map<string, { x: number; y: number; a: number; ring: number; rel?: string }>();
    pos.set(center, { x: cx, y: cy, a: 0, ring: 0 });
    const groups = ORDER.map((r) => ring1.filter((x) => x.rel === r)).filter((g) => g.length);
    const slots = ring1.length + groups.length; // one empty slot between relation groups
    let k = 0;
    const r1 = R * 0.45;
    for (const g of groups) {
      for (const it of g) {
        const a = -Math.PI / 2 + (2 * Math.PI * (k + 0.5)) / Math.max(slots, 1);
        pos.set(it.n.id, { x: cx + r1 * Math.cos(a), y: cy + r1 * Math.sin(a), a, ring: 1, rel: it.rel });
        k++;
      }
      k++;
    }
    const ring2 = nodes.filter((n) => dist.get(n.id) === 2);
    const want = ring2.map((n) => {
      const parents = [...(adj.get(n.id) || [])].map((p) => pos.get(p)).filter((p) => p && p.ring === 1) as { a: number }[];
      const a = parents.length ? Math.atan2(parents.reduce((s, p) => s + Math.sin(p.a), 0), parents.reduce((s, p) => s + Math.cos(p.a), 0)) : 0;
      return { n, a };
    }).sort((x, y) => x.a - y.a);
    // spread second-ring nodes near their parents' bearing, keeping a minimum angular gap;
    // if they cannot fit that way, fall back to even spacing in bearing order
    const gap = Math.min(0.2, (2 * Math.PI) / Math.max(want.length, 1));
    const angles: number[] = [];
    let last = -Infinity;
    for (const w of want) { const a = Math.max(w.a, last + gap); angles.push(a); last = a; }
    const overflow = want.length > 1 && angles[angles.length - 1] - angles[0] > 2 * Math.PI - gap;
    const r2 = R * 0.92;
    want.forEach((w, i) => {
      const a = overflow ? want[0].a + (2 * Math.PI * i) / want.length : angles[i];
      const rr = r2 - (i % 2) * 16;
      pos.set(w.n.id, { x: cx + rr * Math.cos(a), y: cy + rr * Math.sin(a), a, ring: 2 });
    });
    return { pos, byId, r1, r2, cx, cy, R, adj };
  }, [center, nodes, edges, width, height]);

  const size = (n: GNode) => {
    if (n.kind !== "obligor") return n.kind === "fund" ? 6 : 5;
    const ring = layout.pos.get(n.id)?.ring ?? 1;
    const cap = ring === 0 ? 20 : ring === 1 ? 13 : 8;
    return Math.max(4, Math.min(cap, 3 + Math.sqrt(n.total_ead || 0) * 0.8));
  };
  const hoverNode = hover ? layout.byId.get(hover) : null;
  const neighbors = hover ? layout.adj.get(hover) || new Set() : null;
  const used = Array.from(new Set(edges.map((e) => e.type))).filter((t) => EDGE_STYLE[t]);

  return (
    <div className="depth chart" ref={ref}>
      <div className="legend">
        {used.map((t) => <span key={t}><i style={{ background: EDGE_STYLE[t].dash ? "transparent" : EDGE_STYLE[t].color, borderTop: EDGE_STYLE[t].dash ? `2px dashed ${EDGE_STYLE[t].color}` : undefined }} />{EDGE_STYLE[t].label}</span>)}
        <span><i className="sq" style={{ background: "var(--risk-3)", borderRadius: "50%" }} />Obligor (fill = PD band, size = our exposure)</span>
      </div>
      <svg width={width} height={height} role="img" aria-label="Relationship depth chart">
        <circle className="ring" cx={layout.cx} cy={layout.cy} r={layout.r1} />
        <circle className="ring" cx={layout.cx} cy={layout.cy} r={layout.r2 + 6} />
        <text className="ringlabel" x={layout.cx} y={layout.cy - layout.r1 - 6} textAnchor="middle">1st degree</text>
        <text className="ringlabel" x={layout.cx} y={layout.cy - layout.r2 - 12} textAnchor="middle">2nd degree</text>
        {edges.map((e, i) => {
          const a = layout.pos.get(e.source), b = layout.pos.get(e.target);
          if (!a || !b) return null;
          const st = EDGE_STYLE[e.type] || { color: "var(--rule-2)" };
          const dim = hover && !(e.source === hover || e.target === hover);
          const mx = (a.x + b.x) / 2, my = (a.y + b.y) / 2;
          const bend = 0.12;
          const qx = mx + (layout.cx - mx) * bend, qy = my + (layout.cy - my) * bend;
          const w = e.type === "supplies" ? 1 + 3 * Math.min(1, (e.weight || 0) / 0.6) : 1.2;
          return <path key={i} className="edge" d={`M${a.x},${a.y} Q${qx},${qy} ${b.x},${b.y}`} stroke={st.color} strokeDasharray={st.dash} strokeWidth={w} opacity={dim ? 0.1 : 0.55} />;
        })}
        {nodes.map((n) => {
          const p = layout.pos.get(n.id);
          if (!p) return null;
          const s = size(n);
          const isC = n.id === center;
          const h = n.group_id != null && stress ? stress[n.group_id] : undefined;
          const dim = hover && hover !== n.id && !neighbors?.has(n.id);
          const label = isC || p.ring === 1 || hover === n.id;
          const anchor = p.ring === 0 ? "middle" : Math.cos(p.a) >= 0 ? "start" : "end";
          const lx = p.ring === 0 ? p.x : p.x + Math.cos(p.a) * (s + 6);
          const ly = p.ring === 0 ? p.y + s + 18 : p.y + Math.sin(p.a) * (s + 6) + 4;
          return (
            <g key={n.id} className="node-hit" opacity={dim ? 0.25 : 1} onMouseEnter={() => setHover(n.id)} onMouseLeave={() => setHover(null)}
               onClick={() => onOpen && n.group_id != null && onOpen(n)} tabIndex={n.group_id != null ? 0 : -1}
               onKeyDown={(ev) => { if (ev.key === "Enter" && onOpen && n.group_id != null) onOpen(n); }} aria-label={n.label}>
              <circle cx={p.x} cy={p.y} r={Math.max(s + 8, 12)} fill="transparent" />
              {h !== undefined && h > 0 && <circle cx={p.x} cy={p.y} r={s + 6 + h * 10} fill="var(--accent)" opacity={0.12 + h * 0.3} />}
              {n.kind === "obligor" && <circle cx={p.x} cy={p.y} r={isC ? s + 4 : s} fill={n.in_book ? riskColor(n.pd) : "var(--surface)"} stroke={n.in_book ? "var(--surface)" : "var(--ink-2)"} strokeWidth={n.in_book ? 2 : 1.2} />}
              {isC && <circle cx={p.x} cy={p.y} r={s + 9} fill="none" stroke="var(--ink)" strokeWidth={1.2} />}
              {n.kind === "fund" && <rect x={p.x - s} y={p.y - s} width={2 * s} height={2 * s} fill="var(--ink)" rx={1} />}
              {n.kind === "sponsor" && <rect x={p.x - s} y={p.y - s} width={2 * s} height={2 * s} fill="var(--surface)" stroke="var(--ink-2)" transform={`rotate(45 ${p.x} ${p.y})`} />}
              {n.kind === "bank" && <><circle cx={p.x} cy={p.y} r={7} fill="var(--ink)" /><circle cx={p.x} cy={p.y} r={11} fill="none" stroke="var(--ink)" /></>}
              {(n.kind === "lender" || n.kind === "trade_finance") && <rect x={p.x - 5} y={p.y - 5} width={10} height={10} fill="var(--surface)" stroke="var(--accent)" strokeWidth={1.5} />}
              {n.critical && n.kind === "obligor" && <path d={`M${p.x + s - 1},${p.y - s - 9} l5,8 h-10 z`} fill="var(--st-critical)" />}
              {label && <text x={lx} y={ly} textAnchor={anchor} style={isC ? { font: "600 14px var(--font-sans)", fill: "var(--ink)" } : undefined}>
                {n.label.length > 26 && !isC ? n.label.slice(0, 25) + "…" : n.label}</text>}
            </g>
          );
        })}
      </svg>
      {hoverNode && (
        <div className="tooltip" style={{ left: (layout.pos.get(hoverNode.id)?.x || 0) + 8, top: layout.pos.get(hoverNode.id)?.y || 0 }}>
          <div className="tt-h">{hoverNode.kind === "obligor" ? "Obligor" : hoverNode.kind}</div>
          <div style={{ fontWeight: 600, marginBottom: 4 }}>{hoverNode.label}</div>
          {hoverNode.kind === "obligor" && <>
            <div className="tt-r"><span>12-month PD</span><b>{pdPct(hoverNode.pd)}</b></div>
            <div className="tt-r"><span>Our exposure</span><b>{money(hoverNode.total_ead)}</b></div>
            {hoverNode.group_id != null && stress?.[hoverNode.group_id] !== undefined && <div className="tt-r"><span>Contagion stress</span><b>{stress[hoverNode.group_id].toFixed(2)}</b></div>}
            {!hoverNode.in_book && <div className="tiny muted">Not in our book</div>}
          </>}
        </div>
      )}
    </div>
  );
}
