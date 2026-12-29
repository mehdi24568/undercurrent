// Values over time, drawn plainly: thin lines, a quiet grid, and the value under the pointer written out in words.
import { useMemo, useState } from "react";
import { day } from "../book/model";
import { useWidth } from "../lib/hooks";

export type Point = [string, number];
export interface Line { id: string; label: string; points: Point[] }

/** Round values that cover a range, for scale marks. */
export function ticks(lo: number, hi: number, n = 4): number[] {
  if (!(hi > lo)) return [lo];
  const raw = (hi - lo) / n, p = 10 ** Math.floor(Math.log10(raw)), step = p * ([1, 2, 2.5, 5, 10].find((k) => k * p >= raw) || 10), out: number[] = [];
  for (let v = Math.ceil(lo / step - 1e-9) * step; v <= hi + step * 1e-6; v += step) out.push(Number(v.toPrecision(12)));
  return out;
}

/** A time without a zone is drawn as it is written, not moved to this computer's zone. */
export const T = (s: string) => Date.parse(s.length > 10 && !/(Z|[+-]\d\d:?\d\d)$/.test(s) ? `${s}Z` : s);
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** Marks on a time axis: hours, days, months or years, whichever leaves room for its labels. */
export function timeTicks(t0: number, t1: number, room: number): { at: number; text: string }[] {
  const days = (t1 - t0) / 864e5, most = Math.max(2, room), out: { at: number; text: string }[] = [];
  if (days <= 2.5) {
    const step = [3, 6, 12, 24].find((h) => (days * 24) / h <= most) || 24;
    for (let t = Math.ceil(t0 / (step * 36e5)) * step * 36e5; t <= t1; t += step * 36e5) out.push({ at: t, text: `${String(new Date(t).getUTCHours()).padStart(2, "0")}:00` });
  } else if (days <= 75) {
    const step = [1, 2, 5, 7, 14].find((d) => days / d <= most) || 14;
    for (let t = Math.ceil(t0 / 864e5) * 864e5; t <= t1; t += step * 864e5) out.push({ at: t, text: `${new Date(t).getUTCDate()} ${MONTHS[new Date(t).getUTCMonth()]}` });
  } else {
    const months = days / 30.4, step = [1, 2, 3, 6, 12, 24, 60, 120].find((m) => months / m <= most) || 120, d = new Date(t0);
    let k = d.getUTCFullYear() * 12 + d.getUTCMonth() + 1;
    for (k = Math.ceil(k / step) * step; Date.UTC(Math.floor(k / 12), k % 12, 1) <= t1; k += step) out.push({ at: Date.UTC(Math.floor(k / 12), k % 12, 1), text: step >= 12 || k % 12 === 0 ? String(Math.floor(k / 12)) : MONTHS[k % 12] });
  }
  return out;
}

/** At most a few points per pixel, always keeping the highest and the lowest of each step. */
export function thin(p: Point[], most: number): Point[] {
  if (p.length <= most) return p;
  const size = Math.ceil(p.length / (most / 2)), out: Point[] = [];
  for (let i = 0; i < p.length; i += size) {
    let a = i, b = i;
    for (let j = i; j < Math.min(i + size, p.length); j++) { if (p[j][1] < p[a][1]) a = j; if (p[j][1] > p[b][1]) b = j; }
    out.push(p[Math.min(a, b)]);
    if (a !== b) out.push(p[Math.max(a, b)]);
  }
  if (out[out.length - 1] !== p[p.length - 1]) out.push(p[p.length - 1]);
  return out;
}

const near = (p: Point[], t: number): number => {
  let lo = 0, hi = p.length - 1;
  while (hi - lo > 1) { const m = (lo + hi) >> 1; if (T(p[m][0]) < t) lo = m; else hi = m; }
  return hi > 0 && Math.abs(T(p[lo][0]) - t) <= Math.abs(T(p[hi][0]) - t) ? lo : Math.max(hi, 0);
};

export function TimeChart({ lines, format, height = 260, label, when = (s) => day(s) }: { lines: Line[]; format: (v: number) => string; height?: number; label: string; when?: (s: string) => string }) {
  const [ref, w] = useWidth<HTMLDivElement>(260);
  const [hover, setHover] = useState<number | null>(null);
  const L = 58, R = 12, TOP = 10, B = 24;
  const shown = lines.filter((l) => l.points.length > 0);
  const view = useMemo(() => {
    const vs = shown.flatMap((l) => l.points.map((p) => p[1]));
    if (!vs.length) return null;
    let lo = Infinity, hi = -Infinity;
    for (const v of vs) { if (v < lo) lo = v; if (v > hi) hi = v; }
    const pad = (hi - lo) * 0.06 || Math.abs(hi) * 0.01 || 1;
    const t0 = Math.min(...shown.map((l) => T(l.points[0][0]))), t1 = Math.max(...shown.map((l) => T(l.points[l.points.length - 1][0])));
    return { lo: lo - pad, hi: hi + pad, t0, t1: t1 > t0 ? t1 : t0 + 864e5 };
  }, [shown]);
  if (!view) return <div ref={ref} className="plot"><p className="muted">No values in this period.</p></div>;
  const x = (t: number) => L + ((t - view.t0) / (view.t1 - view.t0)) * (w - L - R), y = (v: number) => TOP + (1 - (v - view.lo) / (view.hi - view.lo)) * (height - TOP - B);
  const base = shown[0], k = hover === null ? base.points.length - 1 : near(base.points, hover), at = base.points[k];
  const readings = shown.map((l) => ({ l, p: l === base ? at : l.points[near(l.points, T(at[0]))] }));
  return (
    <div className="plot" ref={ref}>
      <p className="plot-read num" aria-live="off"><span className="muted">{when(at[0])}</span>{readings.map(({ l, p }, i) => <span key={l.id}><i className={`key s${i + 1}`} />{shown.length > 1 && <span className="ink2">{l.label}</span>} <b>{format(p[1])}</b></span>)}</p>
      <svg width={w} height={height} role="img" aria-label={`${label}, from ${when(base.points[0][0])} to ${when(base.points[base.points.length - 1][0])}. Latest ${format(base.points[base.points.length - 1][1])}`}
        onPointerMove={(e) => { const px = e.clientX - e.currentTarget.getBoundingClientRect().left; setHover(view.t0 + ((px - L) / (w - L - R)) * (view.t1 - view.t0)); }} onPointerLeave={() => setHover(null)}>
        {ticks(view.lo, view.hi, height > 180 ? 5 : 3).map((v) => <g key={v}><path className="gridline" d={`M${L} ${y(v)}H${w - R}`} /><text x={L - 8} y={y(v) + 4} textAnchor="end">{format(v)}</text></g>)}
        {timeTicks(view.t0, view.t1, (w - L - R) / 74).map((t) => <text key={t.at} x={x(t.at)} y={height - 6} textAnchor="middle">{t.text}</text>)}
        {[...shown].reverse().map((l) => { const i = shown.indexOf(l); return <path key={l.id} className={`line s${i + 1}`} d={thin(l.points, 1600).map((p, j) => `${j ? "L" : "M"}${x(T(p[0])).toFixed(1)} ${y(p[1]).toFixed(1)}`).join("")} />; })}
        {hover !== null && <path className="cross" d={`M${x(T(at[0]))} ${TOP}V${height - B}`} />}
        {readings.map(({ l, p }, i) => <circle key={l.id} className={`dot s${i + 1}`} cx={x(T(p[0]))} cy={y(p[1])} r="3.5" />)}
      </svg>
    </div>
  );
}

/** The run of a value over its last days, without scale: for the shape only, the figures stand beside it. */
export function Spark({ values, width = 92, height = 24 }: { values: number[]; width?: number; height?: number }) {
  if (values.length < 2) return <svg width={width} height={height} aria-hidden="true" />;
  const lo = Math.min(...values), hi = Math.max(...values), x = (i: number) => 1 + (i * (width - 5)) / (values.length - 1), y = (v: number) => height - 3 - ((v - lo) / (hi - lo || 1)) * (height - 6);
  return (
    <svg className="spark" width={width} height={height} aria-hidden="true">
      <path d={values.map((v, i) => `${i ? "L" : "M"}${x(i).toFixed(1)} ${y(v).toFixed(1)}`).join("")} /><circle cx={x(values.length - 1)} cy={y(values[values.length - 1])} r="2" />
    </svg>
  );
}
