// Share markets, loans, bonds, rates and currencies, each value with its day and its publisher.
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { RefreshCw } from "lucide-react";
import { useMemo } from "react";
import { useSearchParams } from "react-router-dom";
import { api, useJob, type Job } from "../api";
import { Outside } from "../book/evidence";
import { day, plural, symbol, when } from "../book/model";
import { fell, moved, PageHead, Seg } from "../book/parts";
import { Spark, TimeChart, type Point } from "../components/plot";
import { ErrorBox, Loading, Progress } from "../components/ui";
import { Curve } from "./Curve";

type Span = "day" | "month" | "ytd" | "year";
interface Move { since: string; value: number }
export interface Row {
  id: string; group: string; label: string; unit: string; provider: string; ticker: string | null; tenor: string | null; what: string; status: "ok" | "failed" | "never"; read: string | null; message: string;
  at?: string; value?: number; late?: boolean; change?: Record<Span, Move | null>; spark?: number[];
}
export interface MarketData {
  groups: { id: string; label: string }[]; series: Row[]; checked: string | null; failed: { id: string; message: string; checked: string | null; read: string | null }[]; auto: boolean; online: boolean;
  providers: Record<string, { name: string; page: string; what: string }>; stored: number; job: Job | null;
}
interface SeriesData { series: { id: string; label: string; unit: string; what: string; provider: string; url: string; ticker: string | null; count: number; points: Point[] }[] }

export const useMarkets = () => useQuery({ queryKey: ["markets"], queryFn: () => api.get<MarketData>("/api/markets"), staleTime: 60_000, refetchInterval: (q) => (q.state.data?.job ? 1500 : false) });

/** 739.85 as "$739.85", 4.36 as "4.36%", 1.1743 as "1.1743". */
export function level(v: number | undefined | null, unit: string): string {
  if (typeof v !== "number") return "—";
  if (unit === "%") return `${v.toFixed(2)}%`;
  if (unit === "USD") { const n = Math.abs(v) < 5 ? 4 : 2; return `${symbol("USD")}${v.toLocaleString("en-US", { minimumFractionDigits: n, maximumFractionDigits: n })}`; }
  return v.toLocaleString("en-US", { minimumFractionDigits: v < 20 ? 4 : 2, maximumFractionDigits: v < 20 ? 4 : 2 });
}

const RANGES = ["1m", "6m", "ytd", "1y", "5y", "max"] as const;
export type Range = (typeof RANGES)[number];
const RANGE_TEXT: Record<Range, string> = { "1m": "1 month", "6m": "6 months", ytd: "This year", "1y": "1 year", "5y": "5 years", max: "All" };

/** The first day of a range that ends at the last published day, not today. */
export function startOf(r: Range, last: string): string {
  const d = new Date(`${last}T00:00:00Z`), back = (m: number) => { const n = d.getUTCDate(); d.setUTCDate(1); d.setUTCMonth(d.getUTCMonth() - m); d.setUTCDate(Math.min(n, new Date(Date.UTC(d.getUTCFullYear(), d.getUTCMonth() + 1, 0)).getUTCDate())); return d.toISOString().slice(0, 10); };
  return r === "max" ? "" : r === "ytd" ? `${Number(last.slice(0, 4)) - 1}-12-31` : back({ "1m": 1, "6m": 6, "1y": 12, "5y": 60 }[r]);
}

/** Two prices of different size are compared by their change since a common first day. */
export function rebase(a: Point[], b: Point[]): [Point[], Point[]] {
  if (!a.length || !b.length) return [a, b];
  const from = a[0][0] > b[0][0] ? a[0][0] : b[0][0];
  return [a, b].map((p) => { const q = p.filter((x) => x[0] >= from), base = q[0]?.[1]; return base ? q.map((x) => [x[0], x[1] / base - 1] as Point) : []; }) as [Point[], Point[]];
}

export function Markets() {
  const q = useMarkets(), qc = useQueryClient();
  const refresh = useJob(() => api.post<Job>("/api/markets/refresh"), () => qc.invalidateQueries({ queryKey: ["markets"] }));
  const [params, setParams] = useSearchParams();
  const set = (p: Record<string, string | null>) => setParams((o) => { const n = new URLSearchParams(o); for (const [k, v] of Object.entries(p)) if (v) n.set(k, v); else n.delete(k); return n; }, { replace: true });
  if (q.isError) return <div className="page"><PageHead title="Markets" /><ErrorBox error={q.error} retry={() => q.refetch()} /></div>;
  const d = q.data;
  if (!d) return <div className="page"><PageHead title="Markets" /><Loading lines={8} height={20} /></div>;
  const have = d.series.filter((s) => s.value !== undefined), sel = have.find((s) => s.id === params.get("s")) || have[0], job = refresh.job || d.job, busy = refresh.busy || !!d.job;
  const latest = have.reduce((m, s) => (s.at! > m ? s.at! : m), "");
  return (
    <div className="page">
      <PageHead title="Markets" aside={<button type="button" className="btn" disabled={busy || !d.online} onClick={refresh.start}><RefreshCw size={14} aria-hidden="true" />{busy ? "Reading…" : "Read now"}</button>}>
        {have.length ? <>Daily values from their publishers, up to {day(latest)}. {d.checked && `Last read ${when(d.checked)}.`} {d.auto ? "New values are fetched by themselves every few hours." : "Automatic reading is off."}</> : "Prices of funds that follow the S&P 500 and other markets, interest rates and exchange rates, straight from their publishers."}
      </PageHead>
      <Progress job={busy ? job || undefined : undefined} />
      {refresh.error && <div className="mb16"><ErrorBox error={refresh.error} title="The markets were not read." /></div>}
      {!have.length ? (!busy && <Nothing d={d} start={refresh.start} />) : (
        <>
          <Detail sel={sel} all={have} range={(RANGES as readonly string[]).includes(params.get("r") || "") ? (params.get("r") as Range) : "1y"} other={have.find((s) => s.id === params.get("vs") && s.id !== sel.id) || null} providers={d.providers} set={set} />
          <div className="mk-groups">
            {d.groups.map((g) => <Group key={g.id} label={g.label} rows={have.filter((s) => s.group === g.id)} sel={sel.id} onPick={(id) => { set({ s: id, vs: null }); document.getElementById("main")?.scrollIntoView({ block: "start" }); }}>{g.id === "rates" && <Curve />}</Group>)}
          </div>
          {d.failed.length > 0 && <section className="aside"><b>Not read last time.</b> {d.failed.map((f) => `${d.series.find((s) => s.id === f.id)?.label || f.id}: ${f.message}${f.read ? `; the values of ${day(f.read)} are kept` : ""}`).join(". ")}.</section>}
          <Publishers d={d} />
        </>
      )}
    </div>
  );
}

function Nothing({ d, start }: { d: MarketData; start: () => void }) {
  return (
    <div className="empty"><b>No market value is stored yet</b>
      {d.online ? <><p>About forty small files are read from five public sources. It takes a minute or less.</p><button type="button" className="btn primary" onClick={start}>Read the markets now</button></> : <p>This installation is set to stay offline.</p>}
      {d.failed.length > 0 && <p className="small">Last attempt: {d.failed[0].message}.</p>}
    </div>
  );
}

function Detail({ sel, all, range, other, providers, set }: { sel: Row; all: Row[]; range: Range; other: Row | null; providers: MarketData["providers"]; set: (p: Record<string, string | null>) => void }) {
  const ids = other ? `${sel.id},${other.id}` : sel.id, since = startOf(range, sel.at!);
  const q = useQuery({ queryKey: ["markets", "series", ids, since], queryFn: () => api.get<SeriesData>(`/api/markets/series?ids=${ids}${since ? `&since=${since}` : ""}`), staleTime: 300_000 });
  const lines = useMemo(() => {
    const s = q.data?.series || [];
    if (!other || s.length < 2) return s.map((x) => ({ id: x.id, label: x.label, points: x.points }));
    const [a, b] = rebase(s[0].points, s[1].points);
    return [{ id: s[0].id, label: s[0].label, points: a }, { id: s[1].id, label: s[1].label, points: b }];
  }, [q.data, other]);
  const src = q.data?.series.find((s) => s.id === sel.id), prices = all.filter((s) => s.unit !== "%" && s.id !== sel.id);
  return (
    <section className="mk-main" aria-label={sel.label}>
      <div className="mk-head">
        <div><h2>{sel.label}</h2><p className="mk-now num"><b>{level(sel.value, sel.unit)}</b>{sel.change?.day && <span className={sel.group === "rates" || sel.group === "fx" ? "" : fell(sel.change.day.value, sel.unit)}>{moved(sel.change.day.value, sel.unit)} on the day</span>}<span className="muted">{day(sel.at)}</span></p></div>
        <div className="row">
          {sel.unit !== "%" && <select className="select" aria-label="Compare with" value={other?.id || ""} onChange={(e) => set({ vs: e.target.value || null })}><option value="">Compare with…</option>{prices.map((p) => <option key={p.id} value={p.id}>{p.label}</option>)}</select>}
          <Seg label="Period" value={range} options={RANGES.map((r) => [r, RANGE_TEXT[r]])} onChange={(r) => set({ r: r === "1y" ? null : r })} />
        </div>
      </div>
      {q.isError ? <ErrorBox error={q.error} retry={() => q.refetch()} /> : !q.data ? <div style={{ height: 300 }}><Loading lines={3} /></div>
        : <TimeChart lines={lines} label={other ? `${sel.label} and ${other.label}, change since the first day` : sel.label} height={270} format={(v) => (other ? moved(v, "") : level(v, sel.unit))} />}
      <p className="panel-note">{sel.what} {sel.late && "The publisher has given no newer value for some days. "}Source: <Outside href={src?.url || providers[sel.provider].page}>{providers[sel.provider].name}</Outside></p>
    </section>
  );
}

function Group({ label, rows, sel, onPick, children }: { label: string; rows: Row[]; sel: string; onPick: (id: string) => void; children?: React.ReactNode }) {
  if (!rows.length) return null;
  // a lower rate or a cheaper currency is no loss in itself, so only prices show a fall in colour
  const cell = (r: Row, k: Span, wide = false) => { const c = r.change?.[k]; return <td className={`r num${wide ? " wide-only" : ""}${r.group === "rates" || r.group === "fx" ? "" : fell(c?.value, r.unit)}`} title={c ? `since ${day(c.since)}` : "no value that far back"}>{moved(c?.value, r.unit)}</td>; };
  return (
    <section className="mk-group">
      <table className="t compact">
        <thead><tr><th>{label}</th><th className="r">Last</th><th className="r">Day</th><th className="r wide-only">Month</th><th className="r">This year</th><th className="r wide-only">12 months</th><th className="wide-only" aria-label="Last 90 days" /></tr></thead>
        <tbody>{rows.map((r) => (
          <tr key={r.id} className={`click${r.id === sel ? " sel" : ""}`} onClick={() => onPick(r.id)}>
            <td><button type="button" className="rowname" title={r.what} onClick={(e) => { e.stopPropagation(); onPick(r.id); }}>{r.label}</button>{r.late && <span className="sub">{day(r.at)}</span>}</td>
            <td className="r num">{level(r.value, r.unit)}</td>{cell(r, "day")}{cell(r, "month", true)}{cell(r, "ytd")}{cell(r, "year", true)}
            <td className="wide-only"><Spark values={r.spark || []} /></td>
          </tr>
        ))}</tbody>
      </table>
      {children}
    </section>
  );
}

function Publishers({ d }: { d: MarketData }) {
  const used = [...new Set(d.series.map((s) => s.provider))];
  return (
    <details className="more"><summary>Where these values come from</summary>
      <ul className="srcs">{used.map((p) => <li key={p}><b>{d.providers[p].name}</b><small>{d.providers[p].what}. {plural(d.series.filter((s) => s.provider === p).length, "series", "series")}. <Outside href={d.providers[p].page}>Open the source</Outside></small></li>)}</ul>
      <p className="panel-note">The S&P 500 index itself is licensed. What is shown is the net asset value of the fund that follows it, published by the fund every day.</p>
    </details>
  );
}
