import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { Legend, LineChart } from "../components/charts";
import { ExposureTrace, Reconciliation } from "../components/ExposureTrace";
import { Empty, Loading, PanelHead } from "../components/ui";
import { money, pct, pdPct, periodLabel } from "../lib/format";
import { Book } from "./Book";

export function Portfolio() {
  const [sp, setSp] = useSearchParams();
  const trace = sp.get("trace");
  const recon = sp.get("recon");
  const close = (k: string) => { const n = new URLSearchParams(sp); n.delete(k); setSp(n, { replace: true }); };
  return (
    <>
      <Book />
      <div className="page" style={{ paddingTop: 0 }}>
        <div className="row" style={{ marginBottom: 14 }}>
          <button className="btn" onClick={() => setSp({ recon: "1" })}>Reconcile the book total</button>
          <span className="muted" style={{ fontSize: 12 }}>Every headline figure can be reproduced from source records: open the reconciliation, or the trace for any obligor.</span>
        </div>
        <div className="grid">
          <section className="panel c8"><History /></section>
          <section className="panel c4"><Watchlist onTrace={(g) => setSp({ trace: String(g) })} /></section>
        </div>
      </div>
      {trace && <ExposureTrace gid={Number(trace)} onClose={() => close("trace")} />}
      {recon && <Reconciliation onClose={() => close("recon")} />}
    </>
  );
}

function History() {
  const q = useQuery({ queryKey: ["phist"], queryFn: () => api.get("/api/portfolio/history?quarters=12") });
  const h = (q.data?.history || []) as any[];
  return (
    <>
      <PanelHead label="06" title="How the book changed" tools={<span className="muted" style={{ fontSize: 12 }}>quarter-end positions</span>} />
      {!q.data ? <Loading /> : (
        <>
          <Legend items={[{ label: "Direct", color: "var(--s1)" }, { label: "Look-through", color: "var(--s2)" }]} />
          <LineChart height={190} title="Exposure by quarter" yFormat={(v) => money(v, 0)} xFormat={periodLabel}
            series={[{ key: "d", label: "Direct", color: "var(--s1)", points: h.map((r) => ({ x: r.period, y: r.direct_ead })) },
              { key: "l", label: "Look-through", color: "var(--s2)", points: h.map((r) => ({ x: r.period, y: r.lt_ead })) }]} />
          <div className="tablewrap"><table className="t compact" style={{ marginTop: 10 }}>
            <thead><tr><th>Quarter</th><th className="r">Total</th><th className="r">Obligors</th><th className="r">New</th><th className="r">Exited</th><th className="r">EAD-weighted PD</th><th className="r">Top-10 share</th></tr></thead>
            <tbody>{h.slice(-6).map((r) => (
              <tr key={r.period}><td>{periodLabel(r.period)}</td><td className="r num">{money(r.total_ead)}</td><td className="r num">{r.obligors}</td>
                <td className="r num">{r.new_obligors ?? "—"}</td><td className="r num">{r.exited_obligors ?? "—"}</td><td className="r num">{pdPct(r.ewpd)}</td><td className="r num">{pct(r.top10_share)}</td></tr>
            ))}</tbody>
          </table></div>
          <p className="panel-note">Historical PDs are re-scored with the current model at each quarter end, using only information received by then.</p>
        </>
      )}
    </>
  );
}

function Watchlist({ onTrace }: { onTrace: (g: number) => void }) {
  const qc = useQueryClient();
  const { can } = useAuth();
  const q = useQuery({ queryKey: ["watchlist"], queryFn: () => api.get("/api/watchlist") });
  const closeW = useMutation({ mutationFn: (id: number) => api.post(`/api/watchlist/${id}/close`), onSuccess: () => { qc.invalidateQueries({ queryKey: ["watchlist"] }); qc.invalidateQueries({ queryKey: ["feed"] }); } });
  const [show, setShow] = useState(false);
  const items = (q.data?.items || []) as any[];
  return (
    <>
      <PanelHead label="07" title="Watchlist" tools={<span className="muted" style={{ fontSize: 12 }}>{items.length} active</span>} />
      {!q.data ? <Loading lines={2} /> : items.length === 0 ? <Empty title="Nothing under monitoring">Approved watchlist decisions and manual additions appear here with a review date.</Empty> : (
        <ul className="mini">{items.slice(0, show ? 50 : 8).map((w) => (
          <li key={w.id}>
            <span><Link to={`/obligor/${w.group_id}`}>{w.card?.name}</Link><span className="sub">{w.reason} · {w.source}</span></span>
            <span className="row" style={{ gap: 6 }}><span className="num">{w.review_by || "—"}</span>
              <button className="btn sm ghost" onClick={() => onTrace(w.group_id)}>Trace</button>
              {can("write_case") && <button className="btn sm ghost" onClick={() => closeW.mutate(w.id)}>Close</button>}</span>
          </li>
        ))}</ul>
      )}
      {items.length > 8 && !show && <button className="tableview-toggle" onClick={() => setShow(true)}>Show all</button>}
    </>
  );
}
