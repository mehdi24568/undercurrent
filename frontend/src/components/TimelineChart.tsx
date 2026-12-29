// One time axis for everything known about a company: records, arithmetic and model estimates in separate lanes above the
// measures they concern. A thin tail runs from the day something happened to the day we could know it.
import { scaleLinear, scaleUtc } from "d3-scale";
import { line } from "d3-shape";
import { useMemo, useState } from "react";
import { isNum, money, mult, num, pct, pdPct, periodLabel, stamp } from "../lib/format";
import type { EventKind, Timeline, TimelineEvent, TimelineSeries } from "../types";
import { useWidth } from "./charts";
import { KindGlyph } from "./evidence";

export type Basis = "happened" | "known";
const L = 214, R = 92, STEP = 17;
const LANES: [EventKind, string, string][] = [["observed", "Observed", "records"], ["calculated", "Calculated", "arithmetic on records"], ["model", "Model", "estimates, not outcomes"]];
const SEV_STROKE: Record<string, string> = { critical: "var(--st-critical)", high: "var(--st-high)" };

export const day = (s: string) => new Date(`${s.slice(0, 10)}T00:00:00Z`);
export function seriesValue(s: Pick<TimelineSeries, "unit" | "kind">, v: number | null | undefined): string {
  if (!isNum(v)) return "—";
  return s.unit === "usd_m" ? money(v) : s.unit === "multiple" ? mult(v, 1) : s.unit === "price" ? num(v, 1) : s.kind === "model" ? pdPct(v) : pct(v);
}

/** Puts events that fall close together on top of each other instead of over each other. */
export function dodge<T extends { x: number }>(items: T[], gap: number): (T & { row: number })[] {
  const lastX: number[] = [];
  return [...items].sort((a, b) => a.x - b.x).map((e) => {
    let row = lastX.findIndex((x) => e.x - x >= gap);
    if (row < 0) row = lastX.length;
    lastX[row] = e.x;
    return { ...e, row };
  });
}

/** Default probability is drawn once, with the model of the time as the line and today's model beside it. */
export function panels(t: Timeline): { key: string; label: string; main: TimelineSeries; ghost?: TimelineSeries }[] {
  const then = t.series.find((s) => s.key === "pd_then"), now = t.series.find((s) => s.key === "pd_now");
  const pd = then || now;
  return [...(pd ? [{ key: "pd", label: "Default probability", main: pd, ghost: then ? now : undefined }] : []), ...t.series.filter((s) => s.kind !== "model").map((s) => ({ key: s.key, label: s.label, main: s }))];
}

export function TimelineChart({ t, basis, selected, onSelect, shown }: { t: Timeline; basis: Basis; selected: string | null; onSelect: (id: string) => void; shown: string[] }) {
  const [ref, width] = useWidth<HTMLDivElement>(560);
  const [at, setAt] = useState<number | null>(null);
  const last = t.prediction?.horizon_ends || t.knowledge_date;
  const x = useMemo(() => scaleUtc().domain([day(t.start), day(last)]).range([L, Math.max(L + 200, width - R)]), [t.start, last, width]);
  const px = (d: string) => x(day(d));
  const date = (e: TimelineEvent) => (basis === "known" ? e.known_on : e.happened_on);
  const lanes = LANES.map(([k, label, sub]) => {
    const ev = dodge(t.events.filter((e) => e.kind === k).map((e) => ({ e, x: px(date(e)) })), STEP);
    return { k, label, sub, ev, h: Math.max(40, (Math.max(0, ...ev.map((v) => v.row)) + 1) * STEP + 14) };
  });
  const TOP = 24, REC = 30;
  let y = TOP;
  const placed = lanes.map((l) => { const o = { ...l, y }; y += l.h + 6; return o; });
  const recY = y; y += REC + 8;
  const list = panels(t).filter((p) => shown.includes(p.key));
  const rows = list.map((p) => { const h = p.key === "pd" ? 92 : 56; const o = { ...p, y, h }; y += h + 10; return o; });
  const H = y + 16;
  const now = px(t.knowledge_date);
  const qs = t.periods;
  const every = Math.max(1, Math.ceil((qs.length * 58) / Math.max(1, now - L)));
  const cur = selected ? t.events.find((e) => e.id === selected) : null;
  const pointX = (p: TimelineSeries["points"][number]) => px(basis === "known" && p.known_on ? p.known_on : p.period_end);
  const move = (e: React.MouseEvent<SVGRectElement>) => {
    const r = (e.currentTarget.ownerSVGElement as SVGSVGElement).getBoundingClientRect();
    const mx = e.clientX - r.left;
    let best = 0, gap = Infinity;
    qs.forEach((q, i) => { const g = Math.abs(px(q.period_end) - mx); if (g < gap) { gap = g; best = i; } });
    setAt(best);
  };
  const hoverPeriod = at !== null ? qs[at]?.period : null;
  return (
    <div className="chart tl" ref={ref}>
      <svg width={width} height={H} role="group" aria-label={`Timeline of ${t.name}, ${t.events.length} events`}>
        <defs><pattern id="tl-future" width="7" height="7" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><line x1="0" y1="0" x2="0" y2="7" stroke="var(--rule-2)" strokeWidth="1" /></pattern></defs>
        {qs.map((q, i) => <g key={q.period}><line className="gridline" x1={px(q.period_end)} x2={px(q.period_end)} y1={TOP - 4} y2={H - 16} />{i % every === 0 && <text className="tick" x={px(q.period_end)} y={12} textAnchor="middle">{periodLabel(q.period)}</text>}</g>)}
        {last > t.knowledge_date && <><rect x={now} y={TOP - 4} width={Math.max(0, width - R - now)} height={H - 12 - TOP} fill="url(#tl-future)" opacity={0.5} /><text className="alabel" x={(now + width - R) / 2} y={12} textAnchor="middle">not known yet</text></>}
        <line x1={now} x2={now} y1={TOP - 8} y2={H - 16} stroke="var(--ink-2)" strokeWidth={1} />
        {placed.map((l) => (
          <g key={l.k}>
            <rect x={L} y={l.y} width={width - R - L} height={l.h} fill={`var(--k-${l.k})`} opacity={0.045} />
            <line x1={0} x2={width - R} y1={l.y + l.h + 3} y2={l.y + l.h + 3} stroke="var(--rule)" />
            <KindGlyph kind={l.k} x={8} y={l.y + 13} r={5} />
            <text className="lane" x={22} y={l.y + 17}>{l.label}</text><text className="lanesub" x={22} y={l.y + 30}>{l.sub}</text>
            {l.ev.map(({ e, x: ex, row }) => {
              const cy = l.y + 13 + row * STEP;
              const on = e.id === selected;
              const tail = basis === "happened" ? px(e.known_on) : px(e.happened_on);
              return (
                <g key={e.id} role="button" tabIndex={0} className={`ev${on ? " on" : ""}`} aria-pressed={on} aria-label={`${e.title}. ${l.label}. Happened ${e.happened_on}, known ${e.known_on}`}
                  onClick={() => onSelect(e.id)} onKeyDown={(k) => { if (k.key === "Enter" || k.key === " ") { k.preventDefault(); onSelect(e.id); } }}>
                  <title>{`${e.title}\nhappened ${e.happened_on}, known ${e.known_on}`}</title>
                  {Math.abs(tail - ex) > 7 && <line x1={ex} x2={tail} y1={cy} y2={cy} stroke={`var(--k-${l.k})`} strokeWidth={1.25} opacity={on ? 1 : 0.4} strokeDasharray={basis === "known" ? "2 2" : undefined} />}
                  <circle cx={ex} cy={cy} r={9} fill="transparent" />
                  {e.severity && SEV_STROKE[e.severity] && <circle cx={ex} cy={cy} r={8} fill="none" stroke={SEV_STROKE[e.severity]} strokeWidth={1.5} />}
                  <KindGlyph kind={l.k} x={ex} y={cy} r={4.5} active={on} />
                </g>
              );
            })}
            {!l.ev.length && <text className="lanesub" x={L + 10} y={l.y + 24}>none on record in this window</text>}
            {l.k === "model" && t.prediction && <g><line x1={now} x2={px(t.prediction.horizon_ends)} y1={l.y + 13} y2={l.y + 13} stroke="var(--k-model)" strokeWidth={2} strokeDasharray="4 4" /><text className="dlabel" x={now + 6} y={l.y + 30}>next 12 months {pdPct(t.prediction.value)}</text></g>}
          </g>
        ))}
        <g>
          <text className="lane" x={22} y={recY + 14}>Accounts</text><text className="lanesub" x={22} y={recY + 26}>quarter end to receipt</text>
          {t.receipts.map((r) => (r.received_on ? <g key={r.period}><title>{`${periodLabel(r.period)} accounts, received ${stamp(r.received_on, false)}${r.quality !== "ok" ? `, ${r.quality}` : ""}`}</title><line x1={px(r.period_end)} x2={px(r.received_on)} y1={recY + 14} y2={recY + 14} stroke="var(--ink-2)" strokeWidth={2} /><line x1={px(r.received_on)} x2={px(r.received_on)} y1={recY + 9} y2={recY + 19} stroke="var(--ink-2)" strokeWidth={2} /></g> : null))}
          {!t.receipts.length && <text className="lanesub" x={L + 10} y={recY + 18}>no borrower accounts on file: figures come from fund reports</text>}
          <line x1={0} x2={width - R} y1={recY + REC + 2} y2={recY + REC + 2} stroke="var(--rule-strong)" />
        </g>
        {rows.map((p) => {
          const pts = p.main.points.filter((q) => isNum(q.value));
          const ghost = p.ghost?.points.filter((q) => isNum(q.value)) || [];
          const vals = [...pts, ...ghost].map((q) => q.value as number);
          const near = p.main.limit && vals.length && Math.min(...vals) <= p.main.limit.value * 1.6 && Math.max(...vals) >= p.main.limit.value * 0.4 ? p.main.limit : undefined;
          const lo = Math.min(...vals, near?.value ?? Infinity, p.key === "pd" ? 0 : Infinity), hi = Math.max(...vals, near?.value ?? -Infinity, p.key === "pd" ? 0.12 : -Infinity);
          const sy = scaleLinear().domain(lo === hi ? [lo - 1, hi + 1] : [lo, hi]).range([p.y + p.h - 7, p.y + 7]);
          const mk = line<(typeof pts)[number]>().x(pointX).y((q) => sy(q.value as number));
          const cur2 = hoverPeriod ? p.main.points.find((q) => q.period === hoverPeriod) : pts[pts.length - 1];
          const cg = p.ghost ? (hoverPeriod ? p.ghost.points.find((q) => q.period === hoverPeriod) : ghost[ghost.length - 1]) : undefined;
          return (
            <g key={p.key}>
              <KindGlyph kind={p.main.kind} x={8} y={p.y + 12} r={4} />
              <text className="lane" x={22} y={p.y + 16}>{p.label}</text>
              <text className="lanesub" x={22} y={p.y + 29}>{p.key === "pd" ? "next 12 months, estimated" : p.main.worse_when === "higher" ? "higher is worse" : "lower is worse"}</text>
              {p.ghost && <><line x1={22} x2={38} y1={p.y + 46} y2={p.y + 46} stroke="var(--k-model)" strokeWidth={2} /><text className="lanesub" x={43} y={p.y + 49}>model of the time</text><line x1={22} x2={38} y1={p.y + 61} y2={p.y + 61} stroke="var(--k-model)" strokeWidth={1.5} strokeDasharray="3 3" opacity={0.7} /><text className="lanesub" x={43} y={p.y + 64}>today's model</text></>}
              <line x1={L} x2={width - R} y1={p.y + p.h} y2={p.y + p.h} stroke="var(--rule)" />
              {p.key === "pd" && [0.05, 0.1, 0.2].filter((v) => v <= hi).map((v) => <g key={v}><line x1={L} x2={width - R} y1={sy(v)} y2={sy(v)} stroke="var(--rule-2)" strokeDasharray="2 3" /><text className="tick" x={L - 5} y={sy(v) + 3} textAnchor="end">{pct(v, 0)}</text></g>)}
              {near && <g><line x1={L} x2={width - R} y1={sy(near.value)} y2={sy(near.value)} stroke="var(--st-watch)" strokeDasharray="5 3" /><text className="tick" x={L + 4} y={sy(near.value) - 3}>{near.label} {seriesValue(p.main, near.value)}</text></g>}
              {ghost.length > 0 && <path d={mk(ghost) || ""} fill="none" stroke="var(--k-model)" strokeWidth={1.5} strokeDasharray="3 3" opacity={0.7} />}
              <path d={mk(pts) || ""} fill="none" stroke={`var(--k-${p.main.kind})`} strokeWidth={2} />
              {pts.map((q) => <circle key={q.period} cx={pointX(q)} cy={sy(q.value as number)} r={q.period === hoverPeriod ? 4 : 2} fill={`var(--k-${p.main.kind})`} />)}
              {!pts.length && <text className="lanesub" x={L + 10} y={p.y + p.h / 2}>not reported</text>}
              <text className="val" x={width - R + 8} y={p.y + 16}>{seriesValue(p.main, cur2?.value)}</text>
              {cg && <text className="lanesub" x={width - R + 8} y={p.y + 31}>{seriesValue(p.ghost!, cg.value)} re-read</text>}
              <text className="lanesub" x={width - R + 8} y={p.y + (cg ? 45 : 30)}>{cur2 ? periodLabel(cur2.period) : ""}</text>
            </g>
          );
        })}
        {hoverPeriod && at !== null && <line className="crosshair" x1={px(qs[at].period_end)} x2={px(qs[at].period_end)} y1={TOP - 4} y2={H - 16} />}
        {cur && <line x1={px(date(cur))} x2={px(date(cur))} y1={TOP - 4} y2={H - 16} stroke="var(--focus)" strokeWidth={1} pointerEvents="none" />}
        {rows.length > 0 && <rect x={L} y={rows[0].y - 4} width={Math.max(0, width - R - L)} height={H - rows[0].y - 10} fill="transparent" onMouseMove={move} onMouseLeave={() => setAt(null)} />}
      </svg>
    </div>
  );
}
