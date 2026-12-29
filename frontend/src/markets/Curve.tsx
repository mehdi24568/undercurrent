// What the U.S. Treasury pays by length of the loan: now, a month before, a year before.
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../api";
import { day } from "../book/model";
import { ticks } from "../components/plot";
import { useWidth } from "../lib/hooks";

export interface CurveData { tenors: string[]; curves: { label: string; at: string; values: { tenor: string; value: number | null }[] }[] }

export function Curve() {
  const q = useQuery({ queryKey: ["markets", "curve"], queryFn: () => api.get<CurveData>("/api/markets/curve"), staleTime: 300_000 });
  const [ref, w] = useWidth<HTMLDivElement>(260);
  const [i, setI] = useState<number | null>(null);
  const d = q.data;
  if (!d?.curves.length) return <div ref={ref} />;
  const H = 190, L = 44, R = 10, T = 10, B = 24, all = d.curves.flatMap((c) => c.values.map((v) => v.value)).filter((v): v is number => v !== null);
  const lo = Math.min(...all), hi = Math.max(...all), pad = (hi - lo) * 0.1 || 0.1, n = d.tenors.length, k = i ?? n - 2;
  const x = (j: number) => L + (j * (w - L - R)) / (n - 1), y = (v: number) => T + (1 - (v - lo + pad) / (hi - lo + 2 * pad)) * (H - T - B);
  const path = (vs: { value: number | null }[]) => { let pen = false; return vs.map((v, j) => { if (v.value === null) return ""; const s = `${pen ? "L" : "M"}${x(j).toFixed(1)} ${y(v.value).toFixed(1)}`; pen = true; return s; }).join(""); };
  const every = Math.ceil(n / Math.max((w - L) / 46, 2));
  return (
    <div className="plot curve" ref={ref}>
      <h3>Treasury yields by length of loan</h3>
      <p className="plot-read num"><span className="muted">{d.tenors[k].replace("Mo", "months").replace("Yr", "years")}</span>{d.curves.map((c, j) => <span key={c.label}><i className={`key s${j + 1}`} /><span className="ink2">{j === 0 ? day(c.at) : c.label.toLowerCase()}</span> <b>{c.values[k].value === null ? "—" : `${c.values[k].value!.toFixed(2)}%`}</b></span>)}</p>
      <svg width={w} height={H} role="img" aria-label={`Treasury yields on ${day(d.curves[0].at)}: ${d.curves[0].values.filter((v) => v.value !== null).map((v) => `${v.tenor} ${v.value!.toFixed(2)}%`).join(", ")}`}
        onPointerMove={(e) => setI(Math.max(0, Math.min(n - 1, Math.round(((e.clientX - e.currentTarget.getBoundingClientRect().left - L) / (w - L - R)) * (n - 1)))))} onPointerLeave={() => setI(null)}>
        {ticks(lo - pad, hi + pad, 3).map((v) => <g key={v}><path className="gridline" d={`M${L} ${y(v)}H${w - R}`} /><text x={L - 8} y={y(v) + 4} textAnchor="end">{v.toFixed(2)}%</text></g>)}
        {d.tenors.map((t, j) => j % every === 0 && <text key={t} x={x(j)} y={H - 6} textAnchor="middle">{t}</text>)}
        {[...d.curves].reverse().map((c) => <path key={c.label} className={`line s${d.curves.indexOf(c) + 1}`} d={path(c.values)} />)}
        {i !== null && <path className="cross" d={`M${x(i)} ${T}V${H - B}`} />}
        {d.curves.map((c, j) => c.values[k].value !== null && <circle key={c.label} className={`dot s${j + 1}`} cx={x(k)} cy={y(c.values[k].value!)} r="3.5" />)}
      </svg>
    </div>
  );
}
