// Book map: the whole exposure network on canvas (≈400 nodes, ≈1,000 edges) with zoom, pan, hover,
// selection and an animated DebtRank contagion overlay.
import { useCallback, useEffect, useRef, useState } from "react";
import { bucketOf } from "../lib/format";
import type { GEdge, GNode } from "./DepthChart";

export interface MapNode extends GNode { x: number | null; y: number | null; connected_group?: number | null }
export interface Contagion { start: number[]; rounds: { round: number; nodes: { group_id: number; h: number }[] }[] }

function cssVar(name: string): string {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim() || "#888";
}

export function BookMap({ nodes, edges, edgeTypes, selected, onSelect, contagion, focusIds }: {
  nodes: MapNode[]; edges: GEdge[]; edgeTypes: Set<string>; selected: string | null; onSelect: (id: string | null) => void;
  contagion?: Contagion | null; focusIds?: Set<string> | null;
}) {
  const wrap = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const view = useRef({ k: 1, tx: 0, ty: 0 });
  const [size, setSize] = useState({ w: 800, h: 600 });
  const [hover, setHover] = useState<MapNode | null>(null);
  const [mouse, setMouse] = useState({ x: 0, y: 0 });
  const [themeTick, setThemeTick] = useState(0);
  const anim = useRef<{ t0: number; raf: number } | null>(null);
  const [, setFrame] = useState(0);

  useEffect(() => {
    const el = wrap.current;
    if (!el) return;
    const ro = new ResizeObserver((e) => setSize({ w: Math.floor(e[0].contentRect.width), h: Math.floor(e[0].contentRect.height) }));
    ro.observe(el);
    const mo = new MutationObserver(() => setThemeTick((t) => t + 1));
    mo.observe(document.documentElement, { attributes: true, attributeFilter: ["data-theme"] });
    const mq = window.matchMedia("(prefers-color-scheme: dark)");
    const onMq = () => setThemeTick((t) => t + 1);
    mq.addEventListener("change", onMq);
    return () => { ro.disconnect(); mo.disconnect(); mq.removeEventListener("change", onMq); };
  }, []);

  const byId = useRef(new Map<string, MapNode>());
  useEffect(() => { byId.current = new Map(nodes.map((n) => [n.id, n])); }, [nodes]);

  const project = useCallback((n: MapNode) => {
    const pad = 40;
    const s = Math.min(size.w, size.h) / 2 - pad;
    const v = view.current;
    return { x: size.w / 2 + ((n.x || 0) * s) * v.k + v.tx, y: size.h / 2 + ((n.y || 0) * s) * v.k + v.ty };
  }, [size]);

  const radius = (n: MapNode) => (n.kind === "obligor" ? Math.max(2.5, Math.min(14, 1.5 + Math.sqrt(n.total_ead || 0) * 0.6)) : n.kind === "fund" ? 6 : n.kind === "bank" ? 8 : 3.5);

  // contagion animation clock
  useEffect(() => {
    if (!contagion) return;
    const t0 = performance.now();
    const loop = () => {
      setFrame((f) => f + 1);
      if (performance.now() - t0 < 900 * (contagion.rounds.length + 1)) anim.current = { t0, raf: requestAnimationFrame(loop) };
    };
    anim.current = { t0, raf: requestAnimationFrame(loop) };
    return () => { if (anim.current) cancelAnimationFrame(anim.current.raf); };
  }, [contagion]);

  useEffect(() => {
    const c = canvas.current;
    if (!c) return;
    const dpr = window.devicePixelRatio || 1;
    c.width = size.w * dpr;
    c.height = size.h * dpr;
    const ctx = c.getContext("2d");
    if (!ctx) return;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, size.w, size.h);
    const col = {
      ink: cssVar("--ink"), ink2: cssVar("--ink-2"), muted: cssVar("--muted"), rule: cssVar("--rule-2"), surface: cssVar("--surface"),
      s1: cssVar("--s1"), s2: cssVar("--s2"), accent: cssVar("--accent"), crit: cssVar("--st-critical"),
      risk: [0, 1, 2, 3, 4, 5].map((i) => cssVar(`--risk-${i}`)),
    };
    const sel = selected ? byId.current.get(selected) : null;
    const nb = new Set<string>();
    if (sel) for (const e of edges) { if (e.source === sel.id) nb.add(e.target); if (e.target === sel.id) nb.add(e.source); }
    const focus = focusIds && focusIds.size ? focusIds : null;
    // contagion state at current time
    const stress = new Map<number, { h: number; t: number }>();
    let elapsed = 0;
    if (contagion) {
      elapsed = anim.current ? performance.now() - anim.current.t0 : 1e9;
      for (const r of contagion.rounds) {
        const appear = r.round * 900;
        if (elapsed >= appear) for (const n of r.nodes) stress.set(n.group_id, { h: n.h, t: elapsed - appear });
      }
    }
    // edges
    ctx.lineCap = "round";
    for (const e of edges) {
      if (!edgeTypes.has(e.type)) continue;
      const a = byId.current.get(e.source), b = byId.current.get(e.target);
      if (!a || !b || a.x == null || b.x == null) continue;
      const pa = project(a), pb = project(b);
      const lit = sel && (e.source === sel.id || e.target === sel.id);
      const inFocus = focus && focus.has(e.source) && focus.has(e.target);
      ctx.globalAlpha = lit ? 0.85 : focus ? (inFocus ? 0.6 : 0.04) : sel ? 0.05 : 0.16;
      ctx.strokeStyle = e.type === "holds" ? col.s2 : e.type === "lends" || e.type === "finances" || e.type === "invests" ? col.s1 : e.type === "supplies" ? col.ink2 : col.muted;
      ctx.lineWidth = e.type === "supplies" ? 1 + 2.5 * Math.min(1, (e.weight || 0) / 0.6) : lit ? 1.4 : 0.8;
      ctx.beginPath();
      ctx.moveTo(pa.x, pa.y);
      ctx.lineTo(pb.x, pb.y);
      ctx.stroke();
    }
    ctx.globalAlpha = 1;
    // nodes
    for (const n of nodes) {
      if (n.x == null) continue;
      const p = project(n);
      const r = radius(n);
      const dim = (sel && n.id !== sel.id && !nb.has(n.id)) || (focus && !focus.has(n.id));
      ctx.globalAlpha = dim ? 0.18 : 1;
      if (n.kind === "obligor") {
        const st = n.group_id != null ? stress.get(n.group_id) : undefined;
        if (st) {
          const wave = Math.min(1, st.t / 700);
          ctx.globalAlpha = 0.5 * (1 - wave) + 0.15;
          ctx.strokeStyle = col.accent;
          ctx.lineWidth = 2;
          ctx.beginPath();
          ctx.arc(p.x, p.y, r + 4 + wave * 18, 0, Math.PI * 2);
          ctx.stroke();
          ctx.globalAlpha = 0.2 + 0.5 * st.h;
          ctx.fillStyle = col.accent;
          ctx.beginPath();
          ctx.arc(p.x, p.y, r + 3 + st.h * 6, 0, Math.PI * 2);
          ctx.fill();
          ctx.globalAlpha = 1;
        }
        const b = bucketOf(n.pd);
        ctx.fillStyle = b < 0 ? col.rule : col.risk[b];
        ctx.beginPath();
        ctx.arc(p.x, p.y, r, 0, Math.PI * 2);
        ctx.fill();
        ctx.strokeStyle = col.surface;
        ctx.lineWidth = 1.5;
        ctx.stroke();
        if (n.critical && !dim) {
          ctx.fillStyle = col.crit;
          ctx.beginPath();
          ctx.moveTo(p.x + r, p.y - r - 7);
          ctx.lineTo(p.x + r + 4, p.y - r);
          ctx.lineTo(p.x + r - 4, p.y - r);
          ctx.closePath();
          ctx.fill();
        }
      } else if (n.kind === "fund") {
        ctx.fillStyle = col.ink;
        ctx.fillRect(p.x - r, p.y - r, 2 * r, 2 * r);
      } else if (n.kind === "bank") {
        ctx.fillStyle = col.ink;
        ctx.beginPath(); ctx.arc(p.x, p.y, r, 0, Math.PI * 2); ctx.fill();
        ctx.strokeStyle = col.ink; ctx.lineWidth = 1.2;
        ctx.beginPath(); ctx.arc(p.x, p.y, r + 4, 0, Math.PI * 2); ctx.stroke();
      } else {
        ctx.strokeStyle = col.muted; ctx.lineWidth = 1.2;
        ctx.save(); ctx.translate(p.x, p.y); ctx.rotate(Math.PI / 4); ctx.strokeRect(-r, -r, 2 * r, 2 * r); ctx.restore();
      }
    }
    ctx.globalAlpha = 1;
    // labels: selected, neighbours of selection, funds, bank, largest exposures when zoomed
    ctx.font = `500 11px ${cssVar("--font-sans")}`;
    ctx.textBaseline = "middle";
    const k = view.current.k;
    // most important first; a label that would cover an earlier one is left out (hovering and the side list still name it)
    const order = [...nodes].sort((a, b) => Number(b.id === selected) - Number(a.id === selected) || (b.total_ead || 0) - (a.total_ead || 0));
    const taken: [number, number, number][] = [];
    for (const n of order) {
      if (n.x == null) continue;
      const big = n.kind === "obligor" && (n.total_ead || 0) > (k > 1.6 ? 60 : 280);
      const hub = (n.kind === "fund" || n.kind === "bank") && k >= 1.6 && !sel && !focus;
      const show = n.id === selected || nb.has(n.id) || hub || (big && !sel && !focus) || (focus?.has(n.id) && n.kind === "obligor");
      if (!show) continue;
      const p = project(n);
      const text = n.label.length > 28 ? n.label.slice(0, 27) + "…" : n.label;
      const x0 = p.x + radius(n) + 5;
      const x1 = x0 + ctx.measureText(text).width;
      if (taken.some(([a, b, y]) => x0 < b && x1 > a && Math.abs(p.y - y) < 12)) continue;
      taken.push([x0, x1, p.y]);
      ctx.fillStyle = n.id === selected ? col.ink : col.ink2;
      ctx.globalAlpha = n.id === selected ? 1 : 0.85;
      ctx.fillText(text, x0, p.y);
    }
    ctx.globalAlpha = 1;
    if (sel) {
      const p = project(sel);
      ctx.strokeStyle = col.ink; ctx.lineWidth = 1.5;
      ctx.beginPath(); ctx.arc(p.x, p.y, radius(sel) + 5, 0, Math.PI * 2); ctx.stroke();
    }
  });

  const pick = (mx: number, my: number): MapNode | null => {
    let best: MapNode | null = null;
    let bd = Infinity;
    for (const n of nodes) {
      if (n.x == null) continue;
      const p = project(n);
      const d = (p.x - mx) ** 2 + (p.y - my) ** 2;
      const r = Math.max(radius(n) + 5, 9); // hit target larger than the mark
      if (d <= r * r && d < bd) { bd = d; best = n; }
    }
    return best;
  };

  const drag = useRef<{ x: number; y: number; tx: number; ty: number; moved: boolean } | null>(null);
  return (
    <div ref={wrap} style={{ position: "absolute", inset: 0 }}>
      <canvas ref={canvas} style={{ width: size.w, height: size.h }} data-theme-tick={themeTick}
        role="img" aria-label="Exposure network map. Use the table view for an accessible list."
        onWheel={(e) => {
          const v = view.current;
          const rect = e.currentTarget.getBoundingClientRect();
          const mx = e.clientX - rect.left - size.w / 2, my = e.clientY - rect.top - size.h / 2;
          const nk = Math.min(8, Math.max(0.6, v.k * (e.deltaY < 0 ? 1.12 : 1 / 1.12)));
          v.tx = mx - ((mx - v.tx) * nk) / v.k;
          v.ty = my - ((my - v.ty) * nk) / v.k;
          v.k = nk;
          setFrame((f) => f + 1);
        }}
        onMouseDown={(e) => { drag.current = { x: e.clientX, y: e.clientY, tx: view.current.tx, ty: view.current.ty, moved: false }; }}
        onMouseMove={(e) => {
          const rect = e.currentTarget.getBoundingClientRect();
          const mx = e.clientX - rect.left, my = e.clientY - rect.top;
          if (drag.current) {
            const dx = e.clientX - drag.current.x, dy = e.clientY - drag.current.y;
            if (Math.abs(dx) + Math.abs(dy) > 3) drag.current.moved = true;
            view.current.tx = drag.current.tx + dx;
            view.current.ty = drag.current.ty + dy;
            setFrame((f) => f + 1);
            return;
          }
          setMouse({ x: mx, y: my });
          setHover(pick(mx, my));
        }}
        onMouseUp={(e) => {
          const d = drag.current;
          drag.current = null;
          if (d && d.moved) return;
          const rect = e.currentTarget.getBoundingClientRect();
          const n = pick(e.clientX - rect.left, e.clientY - rect.top);
          onSelect(n ? n.id : null);
        }}
        onMouseLeave={() => { drag.current = null; setHover(null); }}
      />
      {hover && (
        <div className="tooltip" style={{ left: mouse.x, top: mouse.y }}>
          <div className="tt-h">{hover.kind === "obligor" ? "Obligor" : hover.kind}</div>
          <div style={{ fontWeight: 600, marginBottom: 4 }}>{hover.label}</div>
          {hover.kind === "obligor" && <>
            <div className="tt-r"><span>12-month PD</span><b>{hover.pd != null ? `${(hover.pd * 100).toFixed(1)}%` : "—"}</b></div>
            <div className="tt-r"><span>Direct</span><b>{(hover.direct_ead || 0).toFixed(1)}m</b></div>
            <div className="tt-r"><span>Look-through</span><b>{(hover.lt_ead || 0).toFixed(1)}m</b></div>
          </>}
        </div>
      )}
      <div style={{ position: "absolute", right: 12, bottom: 12, display: "flex", gap: 6 }}>
        <button className="btn sm" onClick={() => { view.current.k = Math.min(8, view.current.k * 1.3); setFrame((f) => f + 1); }} aria-label="Zoom in">+</button>
        <button className="btn sm" onClick={() => { view.current.k = Math.max(0.6, view.current.k / 1.3); setFrame((f) => f + 1); }} aria-label="Zoom out">−</button>
        <button className="btn sm" onClick={() => { view.current = { k: 1, tx: 0, ty: 0 }; setFrame((f) => f + 1); }}>Reset</button>
      </div>
    </div>
  );
}
