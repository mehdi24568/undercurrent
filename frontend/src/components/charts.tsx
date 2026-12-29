// Chart primitives: thin marks, hairline axes, hover layer, legend + direct labels, table-view twin.
import { scaleBand, scaleLinear, scaleLog, scalePoint } from "d3-scale";
import { area, curveMonotoneX, curveStepAfter, line } from "d3-shape";
import { useLayoutEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { isNum, money, tick } from "../lib/format";

export function useWidth<T extends HTMLElement>(min = 200): [React.RefObject<T>, number] {
  const ref = useRef<T>(null);
  const [w, setW] = useState(600);
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const ro = new ResizeObserver((e) => setW(Math.max(min, Math.floor(e[0].contentRect.width))));
    ro.observe(el);
    setW(Math.max(min, Math.floor(el.getBoundingClientRect().width)));
    return () => ro.disconnect();
  }, [min]);
  return [ref, w];
}

/** Tick thinning: every n-th label, plus the last one only when it cannot collide with the previous label. */
export function showTick(i: number, n: number, every: number): boolean {
  if (i % every === 0) return true;
  return i === n - 1 && (n - 1) % every >= Math.ceil(every * 0.6);
}

export function Legend({ items }: { items: { label: string; color: string; square?: boolean; dashed?: boolean }[] }) {
  return (
    <div className="legend" aria-hidden="true">
      {items.map((i) => (
        <span key={i.label}>
          <i className={i.square ? "sq" : ""} style={{ background: i.dashed ? "transparent" : i.color, borderTop: i.dashed ? `2px dashed ${i.color}` : undefined }} />
          {i.label}
        </span>
      ))}
    </div>
  );
}

interface TipState { x: number; y: number; title: string; rows: { label: string; value: string; color?: string }[] }
function Tip({ t }: { t: TipState | null }) {
  if (!t) return null;
  return (
    <div className="tooltip" style={{ left: t.x, top: t.y }} role="status">
      <div className="tt-h">{t.title}</div>
      {t.rows.map((r) => (
        <div className="tt-r" key={r.label}>
          <span>{r.color && <i style={{ width: 8, height: 8, borderRadius: 2, background: r.color, display: "inline-block" }} />}{r.label}</span>
          <b>{r.value}</b>
        </div>
      ))}
    </div>
  );
}

export function TableToggle({ on, set }: { on: boolean; set: (v: boolean) => void }) {
  return <button className="tableview-toggle" onClick={() => set(!on)} aria-pressed={on}>{on ? "Chart view" : "Table view"}</button>;
}

function DataTable({ head, rows }: { head: string[]; rows: (string | number)[][] }) {
  return (
    <div className="tablewrap" style={{ maxHeight: 280, overflowY: "auto" }}>
      <table className="t compact">
        <thead><tr>{head.map((h, i) => <th key={h} className={i ? "r" : ""}>{h}</th>)}</tr></thead>
        <tbody>{rows.map((r, i) => <tr key={i}>{r.map((c, j) => <td key={j} className={j ? "r num" : ""}>{c}</td>)}</tr>)}</tbody>
      </table>
    </div>
  );
}

// ------------------------------------------------------------------ line chart (categorical x)
export interface Series { key: string; label: string; color: string; points: { x: string; y: number | null }[]; dashed?: boolean }

export function LineChart({ series, height = 180, yFormat = (v: number) => v.toFixed(1), refLines = [], yMin, yMax, xFormat = (x: string) => x, title }: {
  series: Series[]; height?: number; yFormat?: (v: number) => string; refLines?: { y: number; label: string }[]; yMin?: number; yMax?: number;
  xFormat?: (x: string) => string; title?: string;
}) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const [tip, setTip] = useState<TipState | null>(null);
  const [hx, setHx] = useState<string | null>(null);
  const [table, setTable] = useState(false);
  const xs = useMemo(() => Array.from(new Set(series.flatMap((s) => s.points.map((p) => p.x)))).sort(), [series]);
  const vals = series.flatMap((s) => s.points.map((p) => p.y)).filter(isNum).concat(refLines.map((r) => r.y));
  const m = { t: 10, r: series.length <= 4 ? 86 : 16, b: 24, l: 44 };
  const lo = yMin ?? Math.min(0, ...vals);
  const hi = yMax ?? (vals.length ? Math.max(...vals) : 1);
  const x = scalePoint<string>().domain(xs).range([m.l, width - m.r]);
  const y = scaleLinear().domain([lo, hi === lo ? lo + 1 : hi]).nice(4).range([height - m.b, m.t]);
  const ticks = y.ticks(4);
  const every = Math.max(1, Math.ceil(xs.length / Math.max(2, Math.floor((width - m.l - m.r) / 64))));
  const mk = line<{ x: string; y: number | null }>().defined((d) => isNum(d.y)).x((d) => x(d.x) ?? 0).y((d) => y(d.y as number)).curve(curveMonotoneX);
  const onMove = (e: React.MouseEvent<SVGRectElement>) => {
    const rect = (e.currentTarget.ownerSVGElement as SVGSVGElement).getBoundingClientRect();
    const px = e.clientX - rect.left;
    let best = xs[0];
    let bd = Infinity;
    for (const xx of xs) {
      const d = Math.abs((x(xx) ?? 0) - px);
      if (d < bd) { bd = d; best = xx; }
    }
    setHx(best);
    setTip({ x: (x(best) ?? 0), y: height / 2, title: xFormat(best), rows: series.map((s) => {
      const p = s.points.find((q) => q.x === best);
      return { label: s.label, value: p && isNum(p.y) ? yFormat(p.y) : "—", color: s.color };
    }) });
  };
  return (
    <div className="chart" ref={ref}>
      <div className="between">
        {series.length >= 2 ? <Legend items={series.map((s) => ({ label: s.label, color: s.color, dashed: s.dashed }))} /> : <span />}
        <TableToggle on={table} set={setTable} />
      </div>
      {table ? (
        <DataTable head={["Period", ...series.map((s) => s.label)]} rows={xs.map((xx) => [xFormat(xx), ...series.map((s) => {
          const p = s.points.find((q) => q.x === xx);
          return p && isNum(p.y) ? yFormat(p.y) : "—";
        })])} />
      ) : (
        <svg width={width} height={height} role="img" aria-label={title || series.map((s) => s.label).join(", ")}>
          {ticks.map((t) => <g key={t}><line className="gridline" x1={m.l} x2={width - m.r} y1={y(t)} y2={y(t)} /><text className="tick" x={m.l - 6} y={y(t) + 3} textAnchor="end">{yFormat(t)}</text></g>)}
          <line className="axisline" x1={m.l} x2={width - m.r} y1={height - m.b} y2={height - m.b} />
          {xs.map((xx, i) => showTick(i, xs.length, every) && <text key={xx} className="tick" x={x(xx)} y={height - 8} textAnchor="middle">{xFormat(xx)}</text>)}
          {refLines.map((r) => <g key={r.label}><line className="refline" x1={m.l} x2={width - m.r} y1={y(r.y)} y2={y(r.y)} /><text className="reflabel" x={width - m.r + 4} y={y(r.y) + 3}>{r.label}</text></g>)}
          {series.map((s) => <path key={s.key} d={mk(s.points) || ""} stroke={s.color} strokeWidth={2} fill="none" strokeDasharray={s.dashed ? "5 4" : undefined} />)}
          {series.length <= 4 && series.map((s) => {
            const last = [...s.points].reverse().find((p) => isNum(p.y));
            if (!last) return null;
            return <g key={s.key + "l"}><circle cx={x(last.x)} cy={y(last.y as number)} r={4} fill={s.color} stroke="var(--surface)" strokeWidth={2} /><text className="dlabel" x={(x(last.x) ?? 0) + 8} y={y(last.y as number) + 4}>{yFormat(last.y as number)}</text></g>;
          })}
          {hx && <line className="crosshair" x1={x(hx)} x2={x(hx)} y1={m.t} y2={height - m.b} />}
          {hx && series.map((s) => {
            const p = s.points.find((q) => q.x === hx);
            return p && isNum(p.y) ? <circle key={s.key + "h"} cx={x(hx)} cy={y(p.y)} r={4} fill={s.color} stroke="var(--surface)" strokeWidth={2} /> : null;
          })}
          <rect x={m.l} y={m.t} width={Math.max(0, width - m.l - m.r)} height={height - m.t - m.b} fill="transparent" onMouseMove={onMove} onMouseLeave={() => { setTip(null); setHx(null); }} />
        </svg>
      )}
      <Tip t={tip} />
    </div>
  );
}

export function Sparkline({ values, width = 72, height = 20, color = "var(--ink-2)" }: { values: number[]; width?: number; height?: number; color?: string }) {
  if (!values.length) return <span className="muted tiny">—</span>;
  const x = scaleLinear().domain([0, values.length - 1]).range([1, width - 3]);
  const lo = Math.min(...values), hi = Math.max(...values);
  const y = scaleLinear().domain([lo, hi === lo ? lo + 1e-9 : hi]).range([height - 3, 3]);
  const d = values.map((v, i) => `${i ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`).join("");
  return (
    <svg width={width} height={height} aria-hidden="true">
      <path d={d} fill="none" stroke={color} strokeWidth={1.5} />
      <circle cx={x(values.length - 1)} cy={y(values[values.length - 1])} r={2.2} fill={color} />
    </svg>
  );
}

// ------------------------------------------------------------------ horizontal bars (optionally two stacked segments)
export interface BarRow { key: string; label: ReactNode; a: number; b?: number; note?: ReactNode; onClick?: () => void }

/** Near and through funds: the same two colours wherever our exposure is split. */
export const EXPOSURE_TONES: [string, string] = ["var(--x-direct)", "var(--x-fund)"];
const SERIES_TONES: [string, string] = ["var(--s1)", "var(--s2)"];

export function BarList({ rows, aLabel, bLabel, format, refs = [], max, labelWidth = 190, tones = SERIES_TONES }: {
  tones?: [string, string]; rows: BarRow[]; aLabel: string; bLabel?: string; format: (v: number) => string; refs?: { v: number; label: string }[]; max?: number; labelWidth?: number;
}) {
  const [ref, width] = useWidth<HTMLDivElement>(260);
  const [tip, setTip] = useState<TipState | null>(null);
  const [table, setTable] = useState(false);
  const total = (r: BarRow) => r.a + (r.b || 0);
  const hi = max ?? Math.max(1e-9, ...rows.map(total), ...refs.map((r) => r.v));
  const lw = Math.min(labelWidth, width * 0.42);
  const right = 70;
  const x = scaleLinear().domain([0, hi]).range([0, Math.max(10, width - lw - right)]);
  const rowH = 26;
  return (
    <div className="chart" ref={ref}>
      <div className="between">
        <Legend items={[{ label: aLabel, color: tones[0], square: true }, ...(bLabel ? [{ label: bLabel, color: tones[1], square: true }] : [])]} />
        <TableToggle on={table} set={setTable} />
      </div>
      {table ? (
        <DataTable head={["Item", aLabel, ...(bLabel ? [bLabel, "Total"] : [])]} rows={rows.map((r) => [typeof r.label === "string" ? r.label : r.key, format(r.a), ...(bLabel ? [format(r.b || 0), format(total(r))] : [])])} />
      ) : (
        <svg width={width} height={rows.length * rowH + 22} role="img" aria-label={`${aLabel}${bLabel ? " and " + bLabel : ""} by item`}>
          {refs.map((rf) => (
            <g key={rf.label}>
              <line className="refline" x1={lw + x(rf.v)} x2={lw + x(rf.v)} y1={14} y2={rows.length * rowH + 16} strokeDasharray="0" />
              <text className="reflabel" x={lw + x(rf.v)} y={10} textAnchor="middle">{rf.label}</text>
            </g>
          ))}
          {rows.map((r, i) => {
            const y0 = 18 + i * rowH;
            const wa = x(r.a), wb = x(r.b || 0);
            return (
              <g key={r.key} transform={`translate(0,${y0})`} style={{ cursor: r.onClick ? "pointer" : "default" }} onClick={r.onClick}
                 onMouseMove={(e) => {
                   const rect = (e.currentTarget.ownerSVGElement as SVGSVGElement).getBoundingClientRect();
                   setTip({ x: e.clientX - rect.left, y: y0 + 10, title: typeof r.label === "string" ? r.label : r.key, rows: [
                     { label: aLabel, value: format(r.a), color: tones[0] }, ...(bLabel ? [{ label: bLabel, value: format(r.b || 0), color: tones[1] }, { label: "Total", value: format(total(r)) }] : [])] });
                 }} onMouseLeave={() => setTip(null)}>
                <rect x={0} y={-2} width={width} height={rowH} fill="transparent" />
                <foreignObject x={0} y={0} width={lw - 10} height={rowH - 4}><div className="small" style={{ whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis", lineHeight: "18px" }}>{r.label}</div></foreignObject>
                <rect x={lw} y={4} width={Math.max(0, wa)} height={10} fill={tones[0]} rx={wb > 0 ? 0 : 2} />
                {wb > 0 && <rect x={lw + wa + 2} y={4} width={Math.max(0, wb - 2)} height={10} fill={tones[1]} rx={2} />}
                <text className="dlabel" x={lw + wa + wb + 6} y={13} style={{ font: "500 11.5px var(--font-sans)", paintOrder: "stroke", stroke: "var(--paper)", strokeWidth: 5 }}>{format(total(r))}</text>
                {r.note && <foreignObject x={lw + wa + wb + 64} y={0} width={Math.max(0, width - (lw + wa + wb + 64))} height={rowH - 4}><div className="tiny" style={{ lineHeight: "18px", whiteSpace: "nowrap" }}>{r.note}</div></foreignObject>}
              </g>
            );
          })}
        </svg>
      )}
      <Tip t={tip} />
    </div>
  );
}

// ------------------------------------------------------------------ waterfall: totals and the movements between them
export interface WaterfallRow { key: string; label: string; value: number; total?: boolean }

export function Waterfall({ rows, format, title }: { rows: WaterfallRow[]; format: (v: number) => string; title: string }) {
  const [ref, width] = useWidth<HTMLDivElement>(280);
  const [tip, setTip] = useState<TipState | null>(null);
  const [table, setTable] = useState(false);
  let run = 0;
  const bars = rows.map((r) => {
    const from = r.total ? 0 : run;
    run = r.total ? r.value : run + r.value;
    return { ...r, from, to: run };
  });
  const hi = Math.max(1e-9, ...bars.map((b) => Math.max(b.from, b.to)));
  const lw = Math.min(330, width * 0.44);
  const x = scaleLinear().domain([0, hi]).range([lw, Math.max(lw + 20, width - 84)]);
  const rowH = 24;
  const show = (r: WaterfallRow) => (r.total ? format(r.value) : `${r.value < 0 ? "−" : "+"}${format(Math.abs(r.value))}`);
  return (
    <div className="chart" ref={ref}>
      <div className="between"><Legend items={[{ label: "Total", color: "var(--s1)", square: true }, { label: "Movement", color: "var(--s2)", square: true }]} /><TableToggle on={table} set={setTable} /></div>
      {table ? <DataTable head={["Step", "Amount"]} rows={rows.map((r) => [r.label, show(r)])} /> : (
        <svg width={width} height={rows.length * rowH + 4} role="img" aria-label={title}>
          {bars.map((b, i) => {
            const y0 = i * rowH;
            const a = x(Math.min(b.from, b.to)), z = x(Math.max(b.from, b.to));
            return (
              <g key={b.key} transform={`translate(0,${y0})`} onMouseMove={() => setTip({ x: z, y: y0 + 12, title: b.label, rows: [{ label: b.total ? "Total" : "Movement", value: show(b) }, ...(b.total ? [] : [{ label: "Leaves", value: format(b.to) }])] })} onMouseLeave={() => setTip(null)}>
                <rect x={0} y={0} width={width} height={rowH} fill="transparent" />
                <foreignObject x={0} y={3} width={lw - 12} height={rowH - 4}><div className="small" title={b.label} style={{ whiteSpace: "nowrap", overflow: "hidden", textOverflow: "ellipsis", lineHeight: "18px", fontWeight: b.total ? 600 : 400 }}>{b.label}</div></foreignObject>
                <rect x={a} y={6} width={Math.max(1.5, z - a)} height={12} fill={b.total ? "var(--s1)" : "var(--s2)"} rx={2} />
                {i < bars.length - 1 && <line x1={x(b.to)} x2={x(b.to)} y1={18} y2={rowH + 6} stroke="var(--axis)" strokeWidth={1} />}
                <text className="dlabel" x={z + 6} y={16} style={{ font: `${b.total ? 600 : 500} 11.5px var(--font-sans)` }}>{show(b)}</text>
              </g>
            );
          })}
        </svg>
      )}
      <Tip t={tip} />
    </div>
  );
}

// ------------------------------------------------------------------ stacked columns over periods (two series, same unit)
/** Amounts on a scale are round, so they carry no decimals. */
const mark = (format: (v: number) => string, v: number) => (format === money ? tick(v) : format(v));

export function StackedColumns({ data, aLabel, bLabel, format, height = 170, xFormat = (x: string) => x, tones = SERIES_TONES }: {
  tones?: [string, string]; data: { x: string; a: number; b: number }[]; aLabel: string; bLabel: string; format: (v: number) => string; height?: number; xFormat?: (x: string) => string;
}) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const [tip, setTip] = useState<TipState | null>(null);
  const [table, setTable] = useState(false);
  const m = { t: 8, r: 8, b: 24, l: 48 };
  const x = scaleBand<string>().domain(data.map((d) => d.x)).range([m.l, width - m.r]).padding(0.28);
  const y = scaleLinear().domain([0, Math.max(1e-9, ...data.map((d) => d.a + d.b))]).nice(4).range([height - m.b, m.t]);
  const every = Math.max(1, Math.ceil(data.length / Math.max(2, Math.floor((width - m.l) / 70))));
  return (
    <div className="chart" ref={ref}>
      <div className="between"><Legend items={[{ label: aLabel, color: tones[0], square: true }, { label: bLabel, color: tones[1], square: true }]} /><TableToggle on={table} set={setTable} /></div>
      {table ? <DataTable head={["Period", aLabel, bLabel]} rows={data.map((d) => [xFormat(d.x), format(d.a), format(d.b)])} /> : (
        <svg width={width} height={height} role="img" aria-label={`${aLabel} and ${bLabel} by period`}>
          {y.ticks(4).map((t) => <g key={t}><line className="gridline" x1={m.l} x2={width - m.r} y1={y(t)} y2={y(t)} /><text className="tick" x={m.l - 6} y={y(t) + 3} textAnchor="end">{mark(format, t)}</text></g>)}
          {data.map((d, i) => {
            const bx = x(d.x) ?? 0, bw = x.bandwidth();
            const ya = y(d.a), yb = y(d.a + d.b);
            return (
              <g key={d.x} onMouseMove={() => setTip({ x: bx + bw, y: yb, title: xFormat(d.x), rows: [{ label: aLabel, value: format(d.a), color: tones[0] }, { label: bLabel, value: format(d.b), color: tones[1] }, { label: "Total", value: format(d.a + d.b) }] })} onMouseLeave={() => setTip(null)}>
                <rect x={bx - 2} y={m.t} width={bw + 4} height={height - m.t - m.b} fill="transparent" />
                <rect x={bx} y={ya} width={bw} height={Math.max(0, height - m.b - ya)} fill={tones[0]} />
                {d.b > 0 && <rect x={bx} y={yb} width={bw} height={Math.max(0, ya - yb - 2)} fill={tones[1]} rx={2} />}
                {showTick(i, data.length, every) && <text className="tick" x={bx + bw / 2} y={height - 8} textAnchor="middle">{xFormat(d.x)}</text>}
              </g>
            );
          })}
          <line className="axisline" x1={m.l} x2={width - m.r} y1={height - m.b} y2={height - m.b} />
        </svg>
      )}
      <Tip t={tip} />
    </div>
  );
}

// ------------------------------------------------------------------ loss distribution (two histograms on one axis)
export function LossChart({ a, b, aLabel, bLabel, markers = [], height = 200, format }: {
  a: { counts: number[]; edges: number[] }; b?: { counts: number[]; edges: number[] }; aLabel: string; bLabel?: string;
  markers?: { v: number; label: string }[]; height?: number; format: (v: number) => string;
}) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const [tip, setTip] = useState<TipState | null>(null);
  const m = { t: 16, r: 12, b: 26, l: 40 };
  const all = [a, ...(b ? [b] : [])];
  const maxX = Math.max(...all.map((h) => h.edges[h.edges.length - 1]));
  const toDens = (h: { counts: number[]; edges: number[] }) => {
    const n = h.counts.reduce((s, c) => s + c, 0) || 1;
    return h.counts.map((c, i) => ({ x0: h.edges[i], x1: h.edges[i + 1], d: c / n }));
  };
  const da = toDens(a), db = b ? toDens(b) : [];
  const x = scaleLinear().domain([0, maxX]).range([m.l, width - m.r]);
  const y = scaleLinear().domain([0, Math.max(...da.map((d) => d.d), ...db.map((d) => d.d))]).nice(3).range([height - m.b, m.t]);
  const step = (ds: typeof da) => line<(typeof da)[number]>().x((d) => x(d.x0)).y((d) => y(d.d)).curve(curveStepAfter)([...ds, { ...ds[ds.length - 1], x0: ds[ds.length - 1].x1 }]) || "";
  const fill = (ds: typeof da) => area<(typeof da)[number]>().x((d) => x(d.x0)).y0(height - m.b).y1((d) => y(d.d)).curve(curveStepAfter)([...ds, { ...ds[ds.length - 1], x0: ds[ds.length - 1].x1 }]) || "";
  return (
    <div className="chart" ref={ref}>
      <Legend items={[{ label: aLabel, color: "var(--ink-2)" }, ...(b && bLabel ? [{ label: bLabel, color: "var(--k-model)" }] : [])]} />
      <svg width={width} height={height} role="img" aria-label={`Simulated loss distribution: ${aLabel}${bLabel ? " vs " + bLabel : ""}`}
           onMouseMove={(e) => {
             const rect = (e.currentTarget as SVGSVGElement).getBoundingClientRect();
             const v = x.invert(e.clientX - rect.left);
             const fa = da.find((d) => v >= d.x0 && v < d.x1), fb = db.find((d) => v >= d.x0 && v < d.x1);
             setTip({ x: e.clientX - rect.left, y: height / 2, title: `Loss ≈ ${format(v)}`, rows: [{ label: aLabel, value: fa ? `${(fa.d * 100).toFixed(2)}%` : "—", color: "var(--ink-2)" }, ...(b && bLabel ? [{ label: bLabel, value: fb ? `${(fb.d * 100).toFixed(2)}%` : "—", color: "var(--k-model)" }] : [])] });
           }} onMouseLeave={() => setTip(null)}>
        {y.ticks(3).map((t) => <g key={t}><line className="gridline" x1={m.l} x2={width - m.r} y1={y(t)} y2={y(t)} /><text className="tick" x={m.l - 6} y={y(t) + 3} textAnchor="end">{(t * 100).toFixed(0)}%</text></g>)}
        <path d={fill(da)} fill="var(--ink-2)" opacity={0.12} />
        <path d={step(da)} stroke="var(--ink-2)" strokeWidth={1.5} fill="none" />
        {b && <path d={step(db)} stroke="var(--k-model)" strokeWidth={2} fill="none" />}
        {markers.map((mk, i) => (
          <g key={mk.label}>
            <line className="refline" x1={x(mk.v)} x2={x(mk.v)} y1={m.t - 2 + (i % 2) * 10} y2={height - m.b} />
            <text className="reflabel" x={x(mk.v) + 3} y={m.t + 6 + (i % 2) * 10}>{mk.label}</text>
          </g>
        ))}
        <line className="axisline" x1={m.l} x2={width - m.r} y1={height - m.b} y2={height - m.b} />
        {x.ticks(6).map((t) => <text key={t} className="tick" x={x(t)} y={height - 8} textAnchor="middle">{mark(format, t)}</text>)}
      </svg>
      <Tip t={tip} />
    </div>
  );
}

// ------------------------------------------------------------------ exceedance curve (log probability)
export function ExceedanceChart({ series, height = 200, format }: { series: { label: string; color: string; pts: { loss: number; prob: number }[]; dashed?: boolean }[]; height?: number; format: (v: number) => string }) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const [tip, setTip] = useState<TipState | null>(null);
  const m = { t: 10, r: 12, b: 26, l: 46 };
  const maxL = Math.max(...series.flatMap((s) => s.pts.map((p) => p.loss)), 1);
  const x = scaleLinear().domain([0, maxL]).nice(5).range([m.l, width - m.r]);
  const y = scaleLog().domain([0.001, 0.5]).range([height - m.b, m.t]);
  const probs = [0.5, 0.1, 0.01, 0.001];
  return (
    <div className="chart" ref={ref}>
      <Legend items={series.map((s) => ({ label: s.label, color: s.color, dashed: s.dashed }))} />
      <svg width={width} height={height} role="img" aria-label="Loss exceedance probability">
        {probs.map((p) => <g key={p}><line className="gridline" x1={m.l} x2={width - m.r} y1={y(p)} y2={y(p)} /><text className="tick" x={m.l - 6} y={y(p) + 3} textAnchor="end">{p >= 0.01 ? `${p * 100}%` : `${p * 100}%`}</text></g>)}
        {series.map((s) => (
          <g key={s.label}>
            <path d={line<{ loss: number; prob: number }>().x((d) => x(d.loss)).y((d) => y(Math.max(0.001, d.prob)))(s.pts) || ""} stroke={s.color} strokeWidth={2} fill="none" strokeDasharray={s.dashed ? "5 4" : undefined} />
            {s.pts.map((p) => (
              <circle key={p.prob} cx={x(p.loss)} cy={y(Math.max(0.001, p.prob))} r={4} fill={s.color} stroke="var(--surface)" strokeWidth={2}
                      onMouseEnter={() => setTip({ x: x(p.loss), y: y(Math.max(0.001, p.prob)), title: `${(p.prob * 100).toFixed(1)}% chance of exceeding`, rows: [{ label: s.label, value: format(p.loss), color: s.color }] })}
                      onMouseLeave={() => setTip(null)} style={{ cursor: "default" }} />
            ))}
          </g>
        ))}
        <line className="axisline" x1={m.l} x2={width - m.r} y1={height - m.b} y2={height - m.b} />
        {x.ticks(5).map((t) => <text key={t} className="tick" x={x(t)} y={height - 8} textAnchor="middle">{mark(format, t)}</text>)}
      </svg>
      <Tip t={tip} />
    </div>
  );
}

// ------------------------------------------------------------------ calibration plot
export function CalibrationChart({ pts, height = 220 }: { pts: { mean_pred: number; observed: number; n: number }[]; height?: number }) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const [tip, setTip] = useState<TipState | null>(null);
  const size = Math.min(width, height + 40);
  const m = { t: 10, r: 10, b: 28, l: 40 };
  const hi = Math.max(0.05, ...pts.map((p) => Math.max(p.mean_pred, p.observed))) * 1.08;
  const x = scaleLinear().domain([0, hi]).range([m.l, size - m.r]);
  const y = scaleLinear().domain([0, hi]).range([height - m.b, m.t]);
  return (
    <div className="chart" ref={ref}>
      <svg width={size} height={height} role="img" aria-label="Calibration: predicted versus observed default rate">
        {x.ticks(4).map((t) => <g key={t}><line className="gridline" x1={m.l} x2={size - m.r} y1={y(t)} y2={y(t)} /><text className="tick" x={m.l - 5} y={y(t) + 3} textAnchor="end">{(t * 100).toFixed(0)}%</text><text className="tick" x={x(t)} y={height - 12} textAnchor="middle">{(t * 100).toFixed(0)}%</text></g>)}
        <line x1={x(0)} y1={y(0)} x2={x(hi)} y2={y(hi)} stroke="var(--axis)" strokeWidth={1} />
        <text className="alabel" x={size - m.r} y={height - 1} textAnchor="end">predicted</text>
        <text className="alabel" x={m.l} y={m.t - 2}>observed</text>
        <path d={line<{ mean_pred: number; observed: number }>().x((d) => x(d.mean_pred)).y((d) => y(d.observed))(pts) || ""} stroke="var(--s1)" strokeWidth={2} fill="none" />
        {pts.map((p, i) => <circle key={i} cx={x(p.mean_pred)} cy={y(p.observed)} r={4.5} fill="var(--s1)" stroke="var(--surface)" strokeWidth={2}
          onMouseEnter={() => setTip({ x: x(p.mean_pred), y: y(p.observed), title: `Decile ${i + 1}`, rows: [{ label: "Predicted", value: `${(p.mean_pred * 100).toFixed(2)}%` }, { label: "Observed", value: `${(p.observed * 100).toFixed(2)}%` }, { label: "Rows", value: String(p.n) }] })}
          onMouseLeave={() => setTip(null)} />)}
      </svg>
      <Tip t={tip} />
    </div>
  );
}

// ------------------------------------------------------------------ diverging contribution bars (model drivers)
export function DriverBars({ items }: { items: { label: string; value: number | null; contribution: number }[] }) {
  const [ref, width] = useWidth<HTMLDivElement>(260);
  const max = Math.max(1e-6, ...items.map((i) => Math.abs(i.contribution)));
  const lw = Math.min(210, width * 0.45);
  const half = (width - lw - 12) / 2;
  const x = scaleLinear().domain([-max, max]).range([lw, lw + 2 * half]);
  const rowH = 24;
  return (
    <div className="chart" ref={ref}>
      <Legend items={[{ label: "Raises risk", color: "var(--div-pos)", square: true }, { label: "Lowers risk", color: "var(--div-neg)", square: true }]} />
      <svg width={width} height={items.length * rowH + 4} role="img" aria-label="Model driver contributions">
        <line className="axisline" x1={x(0)} x2={x(0)} y1={0} y2={items.length * rowH} />
        {items.map((it, i) => {
          const y0 = i * rowH;
          const pos = it.contribution >= 0;
          return (
            <g key={it.label} transform={`translate(0,${y0})`}>
              <text className="dlabel" x={0} y={15} style={{ font: "500 11.5px var(--font-sans)" }}>{it.label.length > 34 ? it.label.slice(0, 33) + "…" : it.label}</text>
              <rect x={pos ? x(0) + 1 : x(it.contribution)} y={6} width={Math.abs(x(it.contribution) - x(0)) - 1} height={11} fill={pos ? "var(--div-pos)" : "var(--div-neg)"} rx={2} />
              <text className="tick" x={pos ? x(it.contribution) + 5 : x(it.contribution) - 5} y={15} textAnchor={pos ? "start" : "end"}>{isNum(it.value) ? (Math.abs(it.value) < 10 ? it.value.toFixed(2) : it.value.toFixed(0)) : ""}</text>
            </g>
          );
        })}
      </svg>
      <p className="panel-note">Bar length: TreeSHAP contribution to log-odds of default (12-month horizon). Label: the feature's value.</p>
    </div>
  );
}
