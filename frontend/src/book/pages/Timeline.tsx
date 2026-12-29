// Two dates for everything: when it happened, and when anyone outside could first know. Never one without the other.
import { ChevronDown, X } from "lucide-react";
import { useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useWidth } from "../../lib/hooks";
import { ErrorBox, Loading } from "../../components/ui";
import { useFocusCompany, useBook, useBookData } from "../context";
import { Outside } from "../evidence";
import { CompanyPicker } from "../CompanyPicker";
import { day, daysBetween, pct, plural, quarter, money } from "../model";
import { PageHead } from "../parts";
import type { HistoryPoint } from "./Exposure";

export interface Event {
  kind: "filing" | "amendment" | "mark" | "acquired" | "terms" | "gone"; title: string; occurred: string | null; occurred_label: string; available: string; basis: string; accession: string; url: string; form?: string;
  text: string; positions: number[]; mark?: number; figures?: { fair_value: number; net_assets: number | null };
}
interface TimelineData { key: string | null; name: string; events: Event[]; lag: { shortest: number; longest: number; median: number } | null; history: HistoryPoint[] | null }
const FIRST = 6;

/** Dates inside a sentence from the server, written the way the rest of the page writes them. */
export const prose = (s: string) => s.replace(/\d{4}-\d\d-\d\d/g, (d) => day(d));

/** The same change on several lines of one filing is one event with several lines. */
export function merge(events: Event[], name: string): Event[] {
  const out: Event[] = [];
  for (const e of events) {
    const text = e.kind === "terms" || e.kind === "acquired" ? e.text.split("; ").map((t) => (t.startsWith(name) ? t.slice(name.length).replace(/^[\s,]+/, "") : t)).join(", ") : e.text;
    const same = e.kind === "terms" && out.find((x) => x.kind === "terms" && x.accession === e.accession && x.title === e.title);
    if (same) { same.positions = [...same.positions, ...e.positions]; same.text += `, ${text}`; } else out.push({ ...e, text });
  }
  return out;
}

/** Events by the filing that made them public, newest first. */
export function byFiling(events: Event[]): { accession: string; available: string; basis: string; url: string; form: string; events: Event[] }[] {
  const out: ReturnType<typeof byFiling> = [];
  for (const e of events) {
    let g = out.find((x) => x.accession === e.accession);
    if (!g) out.push(g = { accession: e.accession, available: e.available, basis: e.basis, url: e.url, form: e.form || e.title.split(" ")[0], events: [] });
    g.events.push(e);
  }
  return out;
}

export function Timeline() {
  const { company, setCompany, file } = useBook();
  const [params, setParams] = useSearchParams();
  const asked = params.get("company"), key = asked === "all" ? null : asked || company?.key || null;
  const q = useBookData<TimelineData>("timeline", { issuer: key });
  const [all, setAll] = useState(false);
  const [routine, setRoutine] = useState(false);
  const d = q.data && q.data.key === key ? q.data : undefined;
  useFocusCompany(d?.key ? { key: d.key, name: d.name } : null);
  const pick = (k: string | null) => { setAll(false); if (!k) setCompany(null); setParams((o) => { const n = new URLSearchParams(o); if (k) n.set("company", k); else n.delete("company"); return n; }); };
  const events = useMemo(() => merge(d?.events || [], d?.name || "").filter((e) => routine || !key || e.kind !== "mark" || !/^Valued at [\d.]+% of cost$/.test(e.title)), [d, routine, key]);
  const groups = useMemo(() => byFiling(events), [events]);
  const hidden = (d?.events || []).filter((e) => key && e.kind === "mark" && /^Valued at [\d.]+% of cost$/.test(e.title)).length;
  const points = useMemo(() => (!d ? [] : key ? (d.history || []).filter((h) => h.mark !== null).map((h) => ({ at: h.period, known: h.available, v: h.mark as number }))
    : [...d.events].reverse().filter((e) => e.kind === "filing" && e.figures).map((e) => ({ at: e.occurred as string, known: e.available, v: e.figures!.fair_value }))), [d, key]);
  if (q.isError) return <div className="page"><PageHead title="Timeline" /><ErrorBox error={q.error} retry={() => q.refetch()} /></div>;
  return (
    <div className="page">
      <PageHead title={key ? d?.name || company?.name || "Timeline" : "When was it known?"}
        aside={<><CompanyPicker onPick={(c) => pick(c.key)} />{key && <button type="button" className="btn sm ghost" onClick={() => pick("all")}><X size={13} aria-hidden="true" />Whole portfolio</button>}</>}>
        {file ? "What your files say, by balance date. A file does not say when its figures became known, so the balance date stands for both." : key ? "What the filings say happened, and when each filing made it public." : <>Balance dates and publication dates of the stored filings.{d?.lag && ` A quarter becomes public ${d.lag.median} days after it ends at the median; the longest gap was ${d.lag.longest} days.`}</>}
      </PageHead>
      {!d ? <Loading lines={7} height={20} /> : (
        <>
          {points.length > 1 && <Known points={points} unit={key ? "mark" : "money"} />}
          <ol className="events">
            {(all ? groups : groups.slice(0, FIRST)).map((g) => (
              <li key={g.accession}>
                <div className="ev-known"><b>{day(g.available)}</b><small>{file ? "balance date" : "became public"}</small>{g.url && <Outside href={g.url}>{g.form}</Outside>}</div>
                <ul>{g.events.map((e, i) => <Row key={i} e={e} company={key} />)}</ul>
              </li>
            ))}
          </ol>
          {groups.length === 0 && <p className="muted">No event to show{hidden ? " besides valuations that barely moved" : ""}.</p>}
          <div className="row">
            {groups.length > FIRST && !all && <button className="more-btn" onClick={() => setAll(true)}>{plural(groups.length - FIRST, file ? "earlier date" : "earlier filing")}<ChevronDown size={14} aria-hidden="true" /></button>}
            {key && hidden > 0 && <button className="more-btn" aria-pressed={routine} onClick={() => setRoutine((v) => !v)}>{routine ? "Hide valuations that barely moved" : `Show ${plural(hidden, "valuation")} that barely moved`}</button>}
          </div>
        </>
      )}
    </div>
  );
}

function Row({ e, company }: { e: Event; company: string | null }) {
  const { info, showPosition, to, file } = useBook();
  const lag = e.occurred ? daysBetween(e.occurred, e.available) : null;
  const period = info.periods.find((p) => p.versions.some((v) => v.accession === e.accession))?.period;
  return (
    <li className={`evt ${e.kind}`}>
      <div className="ev-when">{e.occurred ? <><b>{day(e.occurred)}</b><small>{e.occurred_label.toLowerCase()}{!file && `, ${lag} days before`}</small></> : <><b className="open">Date not stated</b><small>{prose(e.occurred_label.replace(/^B/, "b"))}</small></>}</div>
      <div><p><b>{prose(e.title)}</b></p>{e.text && <small>{prose(e.text)}</small>}</div>
      {e.positions.length === 1 ? <button type="button" className="quietlink" onClick={() => showPosition(e.positions[0])}>Open the line</button>
        : e.positions.length > 1 && company ? <Link className="quietlink" to={to(`exposure/${encodeURIComponent(company)}`, { period })}>{e.positions.length} lines</Link> : null}
    </li>
  );
}

/** The solid line is what the public could know on a day. A ring marks the balance date the value belongs to. */
function Known({ points, unit }: { points: { at: string; known: string; v: number }[]; unit: "mark" | "money" }) {
  const [ref, w] = useWidth<HTMLDivElement>(280);
  const [i, setI] = useState<number | null>(null);
  const H = 176, L = 46, R = 14, T = 16, B = 26, t = (s: string) => Date.parse(s);
  const t0 = t(points[0].at), t1 = t(points[points.length - 1].known) + 20 * 86_400_000;
  const vs = points.map((p) => p.v), lo0 = Math.min(...vs), hi0 = Math.max(...vs), pad = Math.max((hi0 - lo0) * 0.18, hi0 * 0.01), lo = Math.max(lo0 - pad, 0), hi = hi0 + pad;
  const x = (s: string | number) => L + ((typeof s === "number" ? s : t(s)) - t0) / (t1 - t0) * (w - L - R), y = (v: number) => T + (1 - (v - lo) / (hi - lo || 1)) * (H - T - B);
  const f = (v: number) => (unit === "mark" ? pct(v, 0) : money(v, { digits: 0 }));
  const path = points.map((p, k) => `${k ? "H" : "M"}${x(p.known).toFixed(1)}${k ? "V" : " "}${y(p.v).toFixed(1)}`).join("") + `H${x(t1).toFixed(1)}`;
  const cur = i === null ? null : points[i], ticks = [lo0, hi0].filter((v, k, a) => k === 0 || Math.abs(y(a[0]) - y(v)) > 14);
  return (
    <figure className="known" ref={ref}>
      <figcaption>{cur ? <span className="num"><b>{f(cur.v)}{unit === "mark" ? " of cost" : " invested"}</b> on {day(cur.at)}, public on {day(cur.known)}, {daysBetween(cur.at, cur.known)} days later</span>
        : <><span><svg width="26" height="8" aria-hidden="true"><path className="step" d="M0 4H26" /></svg>{unit === "mark" ? "Value over cost" : "Investments"}, as the public could know it</span><span><svg width="12" height="10" aria-hidden="true"><circle className="ring" cx="6" cy="5" r="3.4" /></svg>the balance date it describes</span></>}</figcaption>
      <svg width={w} height={H} role="img" aria-label={`${points.length} values from ${day(points[0].at)} to ${day(points[points.length - 1].at)}, each drawn from the day it was published`}
        onPointerMove={(e) => { const px = e.clientX - e.currentTarget.getBoundingClientRect().left; let b = 0; points.forEach((p, k) => { if (Math.abs(x(p.at) - px) < Math.abs(x(points[b].at) - px)) b = k; }); setI(b); }} onPointerLeave={() => setI(null)}>
        {ticks.map((v) => <g key={v}><path className="gridline" d={`M${L} ${y(v)}H${w - R}`} /><text x={L - 8} y={y(v) + 4} textAnchor="end">{f(v)}</text></g>)}
        {points.map((p, k) => <path key={k} className={`lagline${k === i ? " on" : ""}`} d={`M${x(p.at)} ${y(p.v)}H${x(p.known)}`} />)}
        <path className="step" d={path} />
        {points.map((p, k) => <g key={k}><circle className={`ring${k === i ? " on" : ""}`} cx={x(p.at)} cy={y(p.v)} r="3.4" /><circle className={`dot${k === i ? " on" : ""}`} cx={x(p.known)} cy={y(p.v)} r={k === i ? 4 : 2.6} /></g>)}
        {points.map((p, k) => (k % Math.ceil(points.length / Math.max(w / 90, 2)) === 0 || k === points.length - 1) && !(k !== points.length - 1 && x(points[points.length - 1].at) - x(p.at) < 48) && <text key={`t${k}`} x={x(p.at)} y={H - 6} textAnchor={k === 0 ? "start" : "middle"}>{quarter(p.at)}</text>)}
      </svg>
    </figure>
  );
}
