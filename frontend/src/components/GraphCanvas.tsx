import { Maximize2, Minus, Plus } from "lucide-react";
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { isNum, money, pct, pdPct } from "../lib/format";
import { fit, frame, NEXT, NODE_W, type Layout, type PlacedNode } from "../lib/graphLayout";
import type { GraphLink, NodeCard } from "../types";

/** One colour per family. The branch heading names the family, so colour only helps the eye follow a line. */
export const FAMILY_COLOR: Record<string, string> = {
  lending: "var(--x-direct)", holding: "var(--x-conn)", ownership: "var(--g-own)", sponsor: "var(--g-own)", guarantee: "var(--g-claim)", claim: "var(--g-claim)", trade: "var(--g-trade)",
  connected: "var(--k-model)", instrument: "var(--g-other)", collateral: "var(--g-claim)", digital: "var(--g-other)",
};
/** Line style says how well a relationship is known. */
export const CLAIM_DASH: Record<string, string | undefined> = { observed_onchain: undefined, verified_legal: undefined, third_party_attribution: "7 4", model_inference: "2 4", uncertain: "1 6", unsupported: "1 9" };

const KIND_NAME: Record<string, string> = {
  company: "Company", ours: "Our bank", legal_entity: "Legal entity", fund: "Fund", manager: "Fund manager", sponsor: "Sponsor", instrument: "Instrument", bank: "Bank", address: "Blockchain address",
  token_issuer: "Token issuer", trade_finance: "Trade financier", unresolved: "Name not linked",
};
export const kindName = (k: string) => KIND_NAME[k] || k.replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase());

/** Shape by kind: square company, circle fund or manager, diamond instrument, triangle address, ring for a name we could not link. */
export function NodeShape({ kind, size = 12 }: { kind: string; size?: number }) {
  const c = 9, r = size / 2;
  const s = { fill: "var(--node)", stroke: "var(--node)", strokeWidth: 1.5 };
  return (
    <svg width="18" height="18" aria-hidden="true" className={`shape ${kind}`}>
      {["fund", "manager", "sponsor"].includes(kind) ? <circle cx={c} cy={c} r={r} {...s} fill={kind === "fund" ? s.fill : "none"} />
        : ["instrument", "token_issuer"].includes(kind) ? <path d={`M${c} ${c - r - 1}L${c + r + 1} ${c}L${c} ${c + r + 1}L${c - r - 1} ${c}Z`} {...s} />
          : kind === "address" ? <path d={`M${c} ${c - r}L${c + r} ${c + r}H${c - r}Z`} {...s} />
            : kind === "unresolved" ? <circle cx={c} cy={c} r={r} {...s} fill="none" strokeDasharray="2 2" />
              : <rect x={c - r} y={c - r} width={size} height={size} {...s} fill={["legal_entity", "bank", "trade_finance"].includes(kind) ? "none" : s.fill} />}
    </svg>
  );
}

export function sizeText(l: Pick<GraphLink, "size">): string | null {
  const s = l.size;
  if (!s || !isNum(s.value)) return null;
  return `${s.unit === "pct100" ? `${s.value.toFixed(s.value % 1 ? 1 : 0)}%` : s.unit === "share" ? pct(s.value, 0) : money(s.value)} ${s.label}`;
}
const shapeSize = (n: NodeCard) => { const v = n.exposure?.total || 0; return v >= 300 ? 15 : v >= 100 ? 13 : v >= 25 ? 11 : 9; };

function NodeBox({ p, on, onSelect, onToggle }: { p: PlacedNode; on: boolean; onSelect: () => void; onToggle: () => void }) {
  const n = p.node;
  const l = p.link;
  const sev = n.default ? "critical" : n.severity;
  const amount = l?.our_amount;
  const size = l ? sizeText(l) : null;
  const uncertain = l && ["uncertain", "unsupported"].includes(l.claim_class);
  if (p.depth === 0) return (
    <button className={`gn root${on ? " on" : ""}`} style={{ left: p.x, top: p.y, width: p.w, height: p.h }} onClick={onSelect}>
      <span className="gn-top"><NodeShape kind={n.kind} size={14} /><b>{n.label}</b></span>
      <span className="gn-sub">{[kindName(n.kind), n.sub].filter(Boolean).join(" · ")}</span>
      {n.exposure ? <span className="gn-sub num">{money(n.exposure.total)} exposure{n.default ? " · in default" : n.pd != null ? ` · PD ${pdPct(n.pd)}` : ""}</span> : null}
    </button>
  );
  return (
    <div className={`gn ${p.dir < 0 ? "lft" : "rgt"}${on ? " on" : ""}${l?.ended ? " ended" : ""}${uncertain ? " unsure" : ""}`} style={{ left: p.x, top: p.y, width: p.w, height: p.h }}>
      <button className="gn-main" onClick={onSelect} title={`${n.label}. ${kindName(n.kind)}${size ? `, ${size}` : ""}`}>
        <NodeShape kind={n.kind} size={shapeSize(n)} />
        <span className="gn-text"><span className="gn-top"><b>{n.label}</b>{sev && <i className={`gn-sev ${sev}`} title={n.default ? "In default" : `Highest alert: ${sev}`}><span className="sr-only">{n.default ? "in default" : `${sev} alert`}</span></i>}</span>
          <span className="gn-sub">{size || (uncertain ? "uncertain link" : kindName(n.kind))}</span></span>
        {amount ? <span className="gn-amt num" title={l?.amount_label || undefined}>{money(amount)}</span> : null}
      </button>
      {p.expandable && <button className="gn-x" onClick={onToggle} aria-expanded={p.expanded} aria-label={`${p.expanded ? "Fold" : "Open"} the relationships of ${n.label}`} title={p.expanded ? "Fold" : `Open ${n.links - 1} more relationship${n.links === 2 ? "" : "s"}`}>{p.expanded ? <Minus size={12} /> : <Plus size={12} />}</button>}
    </div>
  );
}

export function GraphCanvas({ lay, selected, fitKey, focus, onSelect, onToggleNode, onToggleBranch, onMore, busy }: {
  lay: Layout; selected: string | null; fitKey: string; focus: string | null; onSelect: (p: PlacedNode) => void; onToggleNode: (p: PlacedNode) => void; onToggleBranch: (path: string) => void;
  onMore: (path: string, ownerId: string, branch: string, have: number) => void; busy: string | null;
}) {
  const box = useRef<HTMLDivElement>(null);
  const [view, setView] = useState({ k: 1, x: 0, y: 0 });
  const [size, setSize] = useState({ w: 900, h: 600 });
  const drag = useRef<{ x: number; y: number; vx: number; vy: number } | null>(null);
  useLayoutEffect(() => {
    const el = box.current;
    if (!el) return;
    const ro = new ResizeObserver(() => setSize({ w: el.clientWidth || 900, h: el.clientHeight || 600 }));
    ro.observe(el);
    setSize({ w: el.clientWidth || 900, h: el.clientHeight || 600 });
    return () => ro.disconnect();
  }, []);
  const latest = useRef(lay);
  latest.current = lay;
  const center = useRef(focus);
  center.current = focus;
  const refit = useCallback(() => setView(fit(latest.current.box, size.w, size.h)), [size]);
  useEffect(() => {
    const l = latest.current;
    setView(frame(l.box, size.w, size.h, l.nodes.find((n) => n.path === center.current) || l.nodes[0]));
  }, [size, fitKey]);
  const zoom = useCallback((f: number, cx?: number, cy?: number) => setView((v) => {
    const k = Math.max(0.3, Math.min(2, v.k * f));
    const px = cx ?? size.w / 2, py = cy ?? size.h / 2;
    return { k, x: px - ((px - v.x) * k) / v.k, y: py - ((py - v.y) * k) / v.k };
  }), [size]);
  useEffect(() => {
    const el = box.current;
    if (!el) return;
    const wheel = (e: WheelEvent) => {
      e.preventDefault();
      const r = el.getBoundingClientRect();
      if (e.ctrlKey || e.metaKey) zoom(Math.exp(-e.deltaY * 0.0022), e.clientX - r.left, e.clientY - r.top);
      else setView((v) => ({ ...v, x: v.x - e.deltaX, y: v.y - e.deltaY }));
    };
    el.addEventListener("wheel", wheel, { passive: false });
    return () => el.removeEventListener("wheel", wheel);
  }, [zoom]);
  const top = useMemo(() => Math.max(1e-9, ...lay.edges.map((e) => (e.closed ? 0 : e.amount || 0))), [lay]);
  const width = (a: number | null) => (a ? 1.5 + 4.5 * Math.sqrt(Math.min(1, a / top)) : 1.25);
  const pad = 40;
  const W = lay.box.x1 - lay.box.x0 + 2 * pad, H = lay.box.y1 - lay.box.y0 + 2 * pad;
  // The path from the chosen company back to the middle stays lit.
  const lit = (path: string) => selected !== null && (selected === path || selected.startsWith(`${path}/`));
  return (
    <div className="gcanvas" ref={box}
      onPointerDown={(e) => { if ((e.target as HTMLElement).closest("button")) return; drag.current = { x: e.clientX, y: e.clientY, vx: view.x, vy: view.y }; (e.currentTarget as HTMLElement).setPointerCapture(e.pointerId); }}
      onPointerMove={(e) => { const d = drag.current; if (d) setView((v) => ({ ...v, x: d.vx + e.clientX - d.x, y: d.vy + e.clientY - d.y })); }}
      onPointerUp={() => { drag.current = null; }} onPointerCancel={() => { drag.current = null; }}>
      <div className="gworld" style={{ transform: `translate(${view.x}px, ${view.y}px) scale(${view.k})` }}>
        <svg width={W} height={H} style={{ left: lay.box.x0 - pad, top: lay.box.y0 - pad }} viewBox={`${lay.box.x0 - pad} ${lay.box.y0 - pad} ${W} ${H}`} aria-hidden="true">
          {lay.edges.map((e) => {
            const mx = (e.from[0] + e.to[0]) / 2;
            return <path key={e.path} className={`gedge${lit(e.path) ? " lit" : ""}${e.ended ? " ended" : ""}`} d={`M${e.from[0]} ${e.from[1]}C${mx} ${e.from[1]} ${mx} ${e.to[1]} ${e.to[0]} ${e.to[1]}`}
              stroke={FAMILY_COLOR[e.family] || "var(--g-other)"} strokeWidth={e.closed ? 1.25 : width(e.amount)} strokeDasharray={e.closed ? undefined : CLAIM_DASH[e.claim]} />;
          })}
        </svg>
        {lay.heads.map((h) => (
          <button key={h.path} className={`ghead ${h.dir < 0 ? "lft" : "rgt"}`} style={{ left: h.x, top: h.y, width: NODE_W, "--fam": FAMILY_COLOR[h.branch.family] } as React.CSSProperties} aria-expanded={!h.closed} title={h.branch.meaning} onClick={() => onToggleBranch(h.path)}>
            <i aria-hidden="true" /><span>{h.branch.label}</span><em>{h.closed ? `${h.shown + h.left || h.branch.count} folded` : h.branch.count}{h.branch.our_amount ? ` · ${money(h.branch.our_amount)}` : ""}</em>
          </button>
        ))}
        {lay.nodes.map((p) => <NodeBox key={p.path} p={p} on={selected === p.path} onSelect={() => onSelect(p)} onToggle={() => onToggleNode(p)} />)}
        {lay.more.map((m) => <button key={`${m.path}+`} className="gmore" style={{ left: m.x, top: m.y, width: NODE_W }} disabled={busy === m.path} onClick={() => onMore(m.path, m.ownerId, m.branch.key, m.branch.count - m.left)}>{busy === m.path ? "Loading…" : `Show ${Math.min(NEXT, m.left)} more of ${m.left}`}</button>)}
      </div>
      <div className="gzoom" role="group" aria-label="Zoom">
        <button className="iconbtn" onClick={() => zoom(1.25)} aria-label="Zoom in"><Plus size={14} /></button>
        <button className="iconbtn" onClick={() => zoom(0.8)} aria-label="Zoom out"><Minus size={14} /></button>
        <button className="iconbtn" onClick={refit} aria-label="Show everything" title="Show everything"><Maximize2 size={13} /></button>
      </div>
    </div>
  );
}
