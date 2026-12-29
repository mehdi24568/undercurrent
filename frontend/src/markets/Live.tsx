// Trades happening now on a public exchange, asked again every few seconds while the page is in view.
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Pause, Play, Plus, X } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "../api";
import { Outside } from "../book/evidence";
import { day, symbol } from "../book/model";
import { fell, moved, PageHead, Seg } from "../book/parts";
import { TimeChart, type Point } from "../components/plot";
import { ErrorBox, Loading } from "../components/ui";
import { level, useMarkets } from "./Markets";

export interface Quote { id: string; ticker: string; label: string; kind: "token" | "crypto" | "fx"; nav: string | null; added: boolean; price: number; open: number; change: number | null; bid: number; ask: number; low: number; high: number; trades: number; volume: number }
export interface LiveData { at: string; rows: Quote[]; provider: { name: string; page: string }; note: string }
const EVERY = 5000;
const GROUPS: [Quote["kind"], string, string][] = [["token", "Tokenised shares and funds", "Tokens backed by the share, traded around the clock. They follow the share, also while the stock exchange is closed, but are not its price there."], ["crypto", "Crypto assets", ""], ["fx", "Currencies", ""]];
const price = (v: number) => (v >= 20 ? v.toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 }) : v.toFixed(4));
const clock = (iso: string) => new Date(iso).toLocaleTimeString("en-GB");

export function Live() {
  const [on, setOn] = useState(true), [sel, setSel] = useState<string>("SPYxUSD");
  const q = useQuery({ queryKey: ["live"], queryFn: () => api.get<LiveData>("/api/markets/live"), refetchInterval: on ? EVERY : false, refetchIntervalInBackground: false, staleTime: 0, retry: 1 });
  const nav = useMarkets().data;
  const last = useRef<Map<string, number>>(new Map());
  const [flash, setFlash] = useState<Record<string, "up" | "down">>({});
  const d = q.data;
  useEffect(() => {
    if (!d) return;
    const f: Record<string, "up" | "down"> = {};
    for (const r of d.rows) { const o = last.current.get(r.id); if (o !== undefined && o !== r.price) f[r.id] = r.price > o ? "up" : "down"; last.current.set(r.id, r.price); }
    setFlash(f);
  }, [d]);
  if (!d) return <div className="page"><PageHead title="Live prices" />{q.isError ? <ErrorBox error={q.error} title="No live price." retry={() => q.refetch()} /> : <Loading lines={8} height={20} />}</div>;
  const chosen = d.rows.find((r) => r.id === sel) || d.rows[0];
  return (
    <div className="page">
      <PageHead title="Live prices" aside={<button type="button" className="btn" aria-pressed={!on} onClick={() => setOn((v) => !v)}>{on ? <Pause size={14} aria-hidden="true" /> : <Play size={14} aria-hidden="true" />}{on ? "Pause" : "Continue"}</button>}>
        <span className={`livedot${on && !q.isError ? " on" : ""}`} aria-hidden="true" />Last trades on <Outside href={d.provider.page}>{d.provider.name}</Outside>, read at {clock(d.at)}{on ? " and again every five seconds" : ", paused"}. {d.note}
      </PageHead>
      {q.isError && <div className="mb16"><ErrorBox error={q.error} title={`No answer since ${clock(d.at)}.`} /></div>}
      {chosen && <Chart r={chosen} />}
      {GROUPS.map(([kind, label, text]) => {
        const rows = d.rows.filter((r) => r.kind === kind);
        return rows.length > 0 && (
          <section key={kind} className="mk-live">
            <table className="t">
              <thead><tr><th>{label}</th><th className="r">Last trade</th><th className="r">Since 00:00 UTC</th><th className="wide-only">Range of 24 hours</th><th className="r wide-only">Buy / sell</th><th className="r wide-only">Trades</th>{kind === "token" && <th className="r wide-only">Fund value at last close</th>}<th><span className="sr-only">Remove</span></th></tr></thead>
              <tbody>{rows.map((r) => {
                const f = r.nav ? nav?.series.find((s) => s.id === r.nav) : undefined, at = r.high > r.low ? ((r.price - r.low) / (r.high - r.low)) * 100 : 50;
                return (
                  <tr key={r.id} className={`click${r.id === chosen?.id ? " sel" : ""}`} onClick={() => setSel(r.id)}>
                    <td><button type="button" className="rowname" onClick={(e) => { e.stopPropagation(); setSel(r.id); }}>{r.label}</button>{r.kind === "token" && r.label !== r.ticker && <span className="sub">{r.ticker}</span>}</td>
                    <td className={`r num last ${flash[r.id] || ""}`} key={`${r.id}${r.price}`}><b>{kind === "fx" ? "" : symbol("USD")}{price(r.price)}</b></td><td className={`r num${fell(r.change)}`}>{moved(r.change, "")}</td>
                    <td className="wide-only"><span className="range" title={`${price(r.low)} to ${price(r.high)}`}><span className="num muted">{price(r.low)}</span><i aria-hidden="true"><b style={{ left: `${Math.max(0, Math.min(100, at))}%` }} /></i><span className="num muted">{price(r.high)}</span></span></td>
                    <td className="r num ink2 wide-only">{price(r.bid)} / {price(r.ask)}</td><td className="r num ink2 wide-only">{r.trades.toLocaleString("en-US")}</td>
                    {kind === "token" && <td className="r num ink2 wide-only">{f?.value !== undefined ? <>{level(f.value, f.unit)}<span className="sub">{day(f.at)}</span></> : "—"}</td>}
                    <td className="r">{r.added && <Drop t={r.ticker} all={d.rows} />}</td>
                  </tr>
                );
              })}</tbody>
            </table>
            {text && <p className="panel-note">{text}</p>}
            {kind === "token" && <Add rows={d.rows} />}
          </section>
        );
      })}
    </div>
  );
}

function useWatch(rows: Quote[]) {
  const qc = useQueryClient(), mine = rows.filter((r) => r.added).map((r) => r.ticker);
  return { mine, put: useMutation({ mutationFn: (tickers: string[]) => api.put("/api/markets/live/watch", { tickers }), onSuccess: () => { qc.invalidateQueries({ queryKey: ["live"], exact: true }); } }) };
}

function Drop({ t, all }: { t: string; all: Quote[] }) {
  const w = useWatch(all);
  return <button type="button" className="iconbtn" aria-label={`Remove ${t}`} disabled={w.put.isPending} onClick={(e) => { e.stopPropagation(); w.put.mutate(w.mine.filter((x) => x !== t)); }}><X size={13} /></button>;
}

function Add({ rows }: { rows: Quote[] }) {
  const [open, setOpen] = useState(false), [text, setText] = useState("");
  const w = useWatch(rows);
  const listed = useQuery({ queryKey: ["live", "listed"], queryFn: () => api.get<{ tickers: string[] }>("/api/markets/live/listed"), enabled: open, staleTime: 3_600_000 });
  const have = new Set(rows.map((r) => r.ticker)), t = text.trim().toUpperCase(), free = (listed.data?.tickers || []).filter((x) => !have.has(x)), ok = free.includes(t);
  if (!open) return <button type="button" className="more-btn" onClick={() => setOpen(true)}><Plus size={13} aria-hidden="true" />Add a share</button>;
  return (
    <form className="bar-row" onSubmit={(e) => { e.preventDefault(); if (ok) w.put.mutate([...w.mine, t], { onSuccess: () => setText("") }); }}>
      <input className="input" autoFocus list="listed" value={text} onChange={(e) => setText(e.target.value)} placeholder="Ticker, such as AMZN" aria-label="Ticker" /><datalist id="listed">{free.map((x) => <option key={x} value={x} />)}</datalist>
      <button className="btn" disabled={!ok || w.put.isPending}>Add</button><button type="button" className="btn ghost" onClick={() => setOpen(false)}>Close</button>
      <span className="small muted">{listed.isError ? (listed.error as Error).message : t && listed.data && !ok ? (have.has(t) ? "Already in the list" : `${t} is not traded as a token on Kraken`) : listed.data ? `${free.length} shares and funds to choose from` : "Reading the list…"}</span>
      {w.put.isError && <ErrorBox error={w.put.error} title="Not added." />}
    </form>
  );
}

function Chart({ r }: { r: Quote }) {
  const [span, setSpan] = useState<"1" | "7" | "30">("7");
  const q = useQuery({ queryKey: ["live", "history", r.id], queryFn: () => api.get<{ points: Point[] }>(`/api/markets/live/history?pair=${r.id}`), staleTime: 300_000, retry: 1 });
  const points = useMemo(() => { const p = q.data?.points || [], end = p.length ? Date.parse(p[p.length - 1][0]) : 0; return p.filter((x) => Date.parse(x[0]) >= end - Number(span) * 864e5); }, [q.data, span]);
  const when = (s: string) => `${day(s)}, ${s.slice(11, 16)} UTC`;
  return (
    <section className="mk-main" aria-label={r.label}>
      <div className="mk-head"><div><h2>{r.label}{r.kind === "token" && <small className="muted"> as a token on Kraken</small>}</h2><p className="mk-now num"><b>{r.kind === "fx" ? "" : symbol("USD")}{price(r.price)}</b><span className={fell(r.change)}>{moved(r.change, "")} since 00:00 UTC</span></p></div>
        <Seg label="Period" value={span} options={[["1", "1 day"], ["7", "7 days"], ["30", "30 days"]]} onChange={setSpan} /></div>
      {q.isError ? <ErrorBox error={q.error} title="No price history." retry={() => q.refetch()} /> : !q.data ? <div style={{ height: 250 }}><Loading lines={3} /></div> : <TimeChart lines={[{ id: r.id, label: r.label, points }]} label={`${r.label}, hourly`} height={220} format={price} when={when} />}
    </section>
  );
}
