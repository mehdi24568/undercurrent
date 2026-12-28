// Baseline and stressed losses on one scale. The rails above say how far each measure moved; the shapes below show why.
import { scaleLinear } from "d3-scale";
import { useState } from "react";
import { money, pct, tick } from "../lib/format";
import type { Drivers, LossDistribution, TailContributor } from "../types";
import { TableToggle, useWidth } from "./charts";

export interface Measures { el: number; var_99: number; es_99: number }
const L = 168, R = 78;
export const MEASURES: { key: keyof Measures; label: string; sub: string }[] = [
  { key: "el", label: "Expected loss", sub: "average year" },
  { key: "var_99", label: "Loss in 1 year of 100", sub: "value at risk, 99%" },
  { key: "es_99", label: "Average of the worst 1%", sub: "expected shortfall, 99%" },
];

/** Step outline of a histogram, closed on the baseline when `area` is set. */
export function outline(edges: number[], v: number[], x: (n: number) => number, y: (n: number) => number, area: boolean, from = -Infinity): string {
  const pts: string[] = [];
  let open = false;
  v.forEach((h, i) => {
    if (edges[i + 1] <= from) return;
    const a = Math.max(edges[i], from);
    if (!open) { pts.push(area ? `M${x(a).toFixed(1)} ${y(0).toFixed(1)}V${y(h).toFixed(1)}` : `M${x(a).toFixed(1)} ${y(h).toFixed(1)}`); open = true; } else pts.push(`V${y(h).toFixed(1)}`);
    pts.push(`H${x(edges[i + 1]).toFixed(1)}`);
  });
  if (area && open) pts.push(`V${y(0).toFixed(1)}Z`);
  return pts.join("");
}

export function LossShift({ d, base, stressed }: { d: LossDistribution; base: Measures; stressed: Measures }) {
  const [ref, width] = useWidth<HTMLDivElement>(480);
  const [tail, setTail] = useState(false);
  const [calm, setCalm] = useState(false);
  const [table, setTable] = useState(false);
  const [bin, setBin] = useState<number | null>(null);
  const lo = tail ? Math.min(base.var_99, stressed.var_99) * 0.85 : 0;
  const hi = d.edges[d.edges.length - 1];
  const x = scaleLinear().domain([lo, hi]).range([L, width - R]).clamp(true);
  const RAIL = 34, top = 8 + RAIL * 3 + 16, plot = 210, H = top + plot + 34;
  const inView = d.edges.slice(0, -1).map((_, i) => (d.edges[i + 1] > lo ? i : -1)).filter((i) => i >= 0);
  const peak = Math.max(1e-9, ...inView.flatMap((i) => [d.baseline[i], d.stressed[i], calm ? d.stressed_without_contagion[i] : 0]));
  const y = scaleLinear().domain([0, peak]).nice(3).range([top + plot, top]);
  const move = (e: React.MouseEvent<SVGRectElement>) => {
    const r = (e.currentTarget.ownerSVGElement as SVGSVGElement).getBoundingClientRect();
    const v = x.invert(e.clientX - r.left);
    setBin(Math.min(d.baseline.length - 1, Math.max(0, d.edges.findIndex((q, i) => v >= q && v < d.edges[i + 1]))));
  };
  const band = (i: number) => `${money(d.edges[i], 0)} to ${money(d.edges[i + 1], 0)}`;
  return (
    <div className="chart shift" ref={ref}>
      <div className="between">
        <div className="legend"><span><i className="sq" style={{ background: "var(--base)" }} />Today's book</span><span><i className="sq" style={{ background: "var(--stress)" }} />Under stress</span>{calm && <span><i style={{ background: "transparent", borderTop: "2px dashed var(--stress)" }} />Stress, no contagion</span>}</div>
        <div className="row" style={{ gap: 10 }}>
          <label className="row small" style={{ gap: 5 }}><input type="checkbox" checked={calm} onChange={(e) => setCalm(e.target.checked)} />Without contagion</label>
          <div className="seg" role="group" aria-label="Part of the distribution"><button className={tail ? "" : "on"} aria-pressed={!tail} onClick={() => setTail(false)}>All years</button><button className={tail ? "on" : ""} aria-pressed={tail} onClick={() => setTail(true)}>Worst years</button></div>
          <TableToggle on={table} set={setTable} />
        </div>
      </div>
      {table ? (
        <div className="tablewrap" style={{ maxHeight: 360, overflowY: "auto" }}><table className="t compact">
          <thead><tr><th>Loss in the year</th><th className="r">Today's book</th><th className="r">Under stress</th><th className="r">Stress, no contagion</th></tr></thead>
          <tbody>{d.baseline.map((v, i) => <tr key={i}><td className="num">{band(i)}</td><td className="r num">{pct(v, 2)}</td><td className="r num">{pct(d.stressed[i], 2)}</td><td className="r num">{pct(d.stressed_without_contagion[i], 2)}</td></tr>)}
            <tr><td>beyond {money(hi, 0)}</td><td className="r num">{pct(d.beyond.baseline, 2)}</td><td className="r num">{pct(d.beyond.stressed, 2)}</td><td className="r num">{pct(d.beyond.stressed_without_contagion, 2)}</td></tr></tbody>
        </table></div>
      ) : (
        <svg width={width} height={H} role="img" aria-label={`Simulated yearly loss. ${MEASURES.map((m) => `${m.label}: ${money(base[m.key])} today, ${money(stressed[m.key])} under stress`).join(". ")}.`}>
          {MEASURES.map((m, i) => {
            const cy = 8 + RAIL * i + RAIL / 2, a = x(base[m.key]), b = x(stressed[m.key]);
            const wide = Math.abs(b - a) > 24;
            return (
              <g key={m.key}>
                <text className="lane" x={0} y={cy}>{m.label}</text><text className="lanesub" x={0} y={cy + 13}>{m.sub}</text>
                <line x1={L} x2={width - R} y1={cy + 1} y2={cy + 1} stroke="var(--grid)" />
                <line x1={a} x2={b} y1={cy + 1} y2={cy + 1} stroke="var(--stress)" strokeWidth={2} />
                {wide && <path d={`M${b - 11 * Math.sign(b - a)} ${cy - 3}L${b - 5 * Math.sign(b - a)} ${cy + 1}L${b - 11 * Math.sign(b - a)} ${cy + 5}`} fill="none" stroke="var(--stress)" strokeWidth={1.5} />}
                <circle cx={a} cy={cy + 1} r={4.5} fill="var(--surface)" stroke="var(--base)" strokeWidth={2} /><circle cx={b} cy={cy + 1} r={4.5} fill="var(--stress)" stroke="var(--surface)" strokeWidth={1.5} />
                <text className="mval base" x={a - 9} y={cy + 5} textAnchor="end">{a - L > 58 ? money(base[m.key], 0) : ""}</text>
                <text className="mval stress" x={b + 9} y={cy + 5}>{money(stressed[m.key], 0)}</text>
              </g>
            );
          })}
          {y.ticks(3).map((t) => <g key={t}><line className="gridline" x1={L} x2={width - R} y1={y(t)} y2={y(t)} /><text className="tick" x={L - 6} y={y(t) + 3} textAnchor="end">{t ? pct(t, t < 0.01 ? 1 : 0) : "0"}</text></g>)}
          <text className="lane" x={0} y={top + 12}>Simulated years</text><text className="lanesub" x={0} y={top + 26}>share in each loss band</text>
          <path d={outline(d.edges, d.baseline, x, y, true, lo)} fill="var(--base)" opacity={0.16} /><path d={outline(d.edges, d.stressed, x, y, true, lo)} fill="var(--stress)" opacity={0.14} />
          <path d={outline(d.edges, d.baseline, x, y, true, Math.max(lo, base.var_99))} fill="var(--base)" opacity={0.5} /><path d={outline(d.edges, d.stressed, x, y, true, Math.max(lo, stressed.var_99))} fill="var(--stress)" opacity={0.5} />
          <path d={outline(d.edges, d.baseline, x, y, false, lo)} fill="none" stroke="var(--base)" strokeWidth={1.75} /><path d={outline(d.edges, d.stressed, x, y, false, lo)} fill="none" stroke="var(--stress)" strokeWidth={1.75} />
          {calm && <path d={outline(d.edges, d.stressed_without_contagion, x, y, false, lo)} fill="none" stroke="var(--stress)" strokeWidth={1.5} strokeDasharray="4 3" />}
          {([["base", base.var_99], ["stress", stressed.var_99]] as const).map(([k, v]) => <line key={k} x1={x(v)} x2={x(v)} y1={8 + RAIL * 1.5} y2={top + plot} stroke={`var(--${k})`} strokeDasharray="2 3" />)}
          <line className="axisline" x1={L} x2={width - R} y1={top + plot} y2={top + plot} />
          {x.ticks(Math.max(3, Math.floor((width - L - R) / 90))).map((t) => <text key={t} className="tick" x={x(t)} y={top + plot + 14} textAnchor="middle">{tick(t)}</text>)}
          <text className="alabel" x={(L + width - R) / 2} y={H - 3} textAnchor="middle">loss in the next 12 months, USD</text>
          {bin !== null && <rect x={x(d.edges[bin])} y={top} width={Math.max(1, x(d.edges[bin + 1]) - x(d.edges[bin]))} height={plot} fill="var(--ink)" opacity={0.07} pointerEvents="none" />}
          <rect x={L} y={top} width={Math.max(0, width - L - R)} height={plot} fill="transparent" onMouseMove={move} onMouseLeave={() => setBin(null)} />
        </svg>
      )}
      {!table && bin !== null && (
        <div className="tooltip" style={{ left: Math.min(x(d.edges[bin]), width - 220), top: top + 70 }} role="status">
          <div className="tt-h">Loss of {band(bin)}</div>
          <div className="tt-r"><span><i className="dot" style={{ background: "var(--base)" }} />Today's book</span><b>{pct(d.baseline[bin], 2)}</b></div>
          <div className="tt-r"><span><i className="dot" style={{ background: "var(--stress)" }} />Under stress</span><b>{pct(d.stressed[bin], 2)}</b></div>
          {calm && <div className="tt-r"><span>No contagion</span><b>{pct(d.stressed_without_contagion[bin], 2)}</b></div>}
        </div>
      )}
      <p className="panel-note">Each band is {money(d.bin_width)} wide and counts {d.years.toLocaleString("en-US")} simulated years per case. The darker part of each shape is its worst 1% of years.{d.beyond.stressed > 0 ? ` ${pct(d.beyond.stressed, 2)} of the stressed years lie beyond the right edge.` : ""}</p>
    </div>
  );
}

/** Who the worst years are made of, today and under stress, on one scale. */
export function TailList({ rows, focus, onOpen, limit = 12 }: { rows: TailContributor[]; focus: number | null; onOpen: (c: TailContributor) => void; limit?: number }) {
  const top = rows.slice(0, limit);
  const own = focus !== null ? rows.find((r) => r.group_id === focus) : undefined;
  const list = own && !top.includes(own) ? [...top, own] : top;
  const max = Math.max(1e-9, ...list.flatMap((r) => [r.contribution, r.base_contribution]));
  return (
    <div className="tail" role="table" aria-label="Largest contributors to the worst 1% of years">
      <div className="tail-row head" role="row"><span role="columnheader">Company</span><span role="columnheader">Loss in the worst 1% of years</span><span className="r" role="columnheader">Stress</span><span className="r" role="columnheader">Share</span></div>
      {list.map((r, i) => (
        <button key={r.group_id} role="row" className={`tail-row${r.group_id === focus ? " on" : ""}${own === r && i === list.length - 1 && !top.includes(own) ? " apart" : ""}`} onClick={() => onOpen(r)}>
          <span role="cell"><em className="num">{r.rank}</em><span><b>{r.name}</b><span className="sub">defaults in {pct(r.default_rate_in_tail, 0)} of them</span></span></span>
          <span className="bars" role="cell" title={`Today ${money(r.base_contribution)}, under stress ${money(r.contribution)}`}><i className="b" style={{ width: `${(r.base_contribution / max) * 100}%` }} /><i className="s" style={{ width: `${(r.contribution / max) * 100}%` }} /></span>
          <span className="r num" role="cell">{money(r.contribution)}<span className="sub">{money(r.base_contribution)} today</span></span><span className="r num" role="cell">{pct(r.share)}</span>
        </button>
      ))}
    </div>
  );
}

/** From today's loss to the stressed loss, one shock at a time. */
export function DriverSteps({ d }: { d: Drivers }) {
  const [m, setM] = useState<keyof Measures>("es_99");
  let at = d.baseline[m];
  const steps = [{ key: "base", label: "Today's book", v: d.baseline[m], a: 0, b: d.baseline[m], flat: "base" as string | null }, ...[...d.shocks.map((s) => ({ key: s.key, label: `${s.label}, alone`, v: s[m] })), { key: "together", label: "Acting together", v: d.combined[m] }].map((s) => { const a = at; at += s.v; return { ...s, a, b: at, flat: null as string | null }; }), { key: "all", label: "Full scenario", v: d.stressed[m], a: 0, b: d.stressed[m], flat: "stress" as string | null }];
  const max = Math.max(...steps.flatMap((s) => [s.a, s.b])) * 1.02 || 1;
  return (
    <>
      <div className="seg" role="group" aria-label="Measure">{MEASURES.map((k) => <button key={k.key} className={m === k.key ? "on" : ""} aria-pressed={m === k.key} onClick={() => setM(k.key)}>{k.label}</button>)}</div>
      <div className="drv" role="table" aria-label="Effect of each shock">
        {steps.map((s, i) => (
          <div key={s.key} className="drv-row" role="row">
            <span role="cell">{s.label}</span>
            <span className="cell" role="cell">{i > 0 && <i className="link" style={{ left: `${((s.flat ? s.b : s.a) / max) * 100}%` }} />}<i className={`bar ${s.flat || (s.v < 0 ? "less" : "more")}`} style={{ left: `${(Math.min(s.a, s.b) / max) * 100}%`, width: `max(2px, ${(Math.abs(s.b - s.a) / max) * 100}%)` }} /></span>
            <span className="r num" role="cell">{s.flat ? money(s.v) : `${s.v < 0 ? "−" : "+"}${money(Math.abs(s.v))}`}</span>
          </div>
        ))}
      </div>
      <p className="panel-note">{d.method}</p>
    </>
  );
}

/** Several scenarios, one row each, on the same loss scale and against the same baseline. */
export function ShiftRows({ rows }: { rows: { key: string; name: string; d: LossDistribution | null | undefined; base: Measures; stressed: Measures }[] }) {
  const [ref, width] = useWidth<HTMLDivElement>(480);
  const have = rows.filter((r) => r.d);
  const hi = Math.max(1, ...have.map((r) => r.d!.edges[r.d!.edges.length - 1]));
  const x = scaleLinear().domain([0, hi]).range([L, width - R]);
  // Bands differ in width between runs, so height is share of years per USD million: areas stay comparable.
  const dens = (r: (typeof rows)[number], v: number[]) => v.map((q) => q / r.d!.bin_width);
  const peak = Math.max(1e-9, ...have.flatMap((r) => [...dens(r, r.d!.baseline), ...dens(r, r.d!.stressed)]));
  const h = 74;
  return (
    <div className="chart shift" ref={ref}>
      <div className="legend"><span><i className="sq" style={{ background: "var(--base)" }} />Today's book</span><span><i className="sq" style={{ background: "var(--stress)" }} />Under stress</span><span>○ → ● average of the worst 1% of years</span></div>
      <svg width={width} height={have.length * (h + 12) + 22} role="img" aria-label={have.map((r) => `${r.name}: worst 1% of years ${money(r.base.es_99)} today, ${money(r.stressed.es_99)} under stress`).join(". ")}>
        {have.map((r, i) => {
          const t = i * (h + 12);
          const y = (v: number) => t + h - (v / peak) * (h - 18);
          return (
            <g key={r.key}>
              <foreignObject x={0} y={t + 8} width={L - 14} height={h - 8}><div className="rowname">{r.name}</div></foreignObject>
              <path d={outline(r.d!.edges, dens(r, r.d!.baseline), x, y, true)} fill="var(--base)" opacity={0.18} /><path d={outline(r.d!.edges, dens(r, r.d!.stressed), x, y, true)} fill="var(--stress)" opacity={0.22} />
              <path d={outline(r.d!.edges, dens(r, r.d!.baseline), x, y, false)} fill="none" stroke="var(--base)" strokeWidth={1.25} /><path d={outline(r.d!.edges, dens(r, r.d!.stressed), x, y, false)} fill="none" stroke="var(--stress)" strokeWidth={1.5} />
              <line x1={x(r.base.es_99)} x2={x(r.stressed.es_99)} y1={t + 10} y2={t + 10} stroke="var(--stress)" strokeWidth={2} /><circle cx={x(r.base.es_99)} cy={t + 10} r={4} fill="var(--surface)" stroke="var(--base)" strokeWidth={2} /><circle cx={x(r.stressed.es_99)} cy={t + 10} r={4} fill="var(--stress)" />
              <text className="mval stress" x={x(r.stressed.es_99) + 8} y={t + 14}>{money(r.stressed.es_99, 0)}</text>
              <line className="axisline" x1={L} x2={width - R} y1={t + h} y2={t + h} />
            </g>
          );
        })}
        {x.ticks(Math.max(3, Math.floor((width - L - R) / 100))).map((v) => <text key={v} className="tick" x={x(v)} y={have.length * (h + 12) + 8} textAnchor="middle">{tick(v)}</text>)}
      </svg>
      {have.length < rows.length && <p className="panel-note">{rows.filter((r) => !r.d).map((r) => r.name).join(", ")}: {have.length ? "" : "no curve to draw, "}run again to store the distribution.</p>}
    </div>
  );
}
