import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { api } from "../api";
import { Provenance, SourceDrawer } from "../components/evidence";
import { LedgerLine } from "../components/LedgerLine";
import { ErrorBox, Fig, Kind, Loading, PanelHead, RiskDot } from "../components/ui";
import { money, num, pct, pdPct, periodLabel, signed } from "../lib/format";

interface Position { holding_id: number; line_id: string; group_id: number | null; name: string | null; raw_name: string; instrument: string; par: number; mark: number | null; mark_change: number | null; non_accrual: boolean; our_share: number; pd: number | null; direct: number }
interface FundDossier {
  fund_entity_id: number; name: string; manager: string | null; financed: boolean; period: string; report_date: string | null;
  facility: { drawn: number; commitment: number; exposure: number; advance_rate: number | null; bank_share: number | null; equity_cushion: number | null; senior_leverage: number | null } | null;
  pool: { par: number; positions: number; companies: number; non_accrual_par: number; below_90: number; not_linked: number; not_linked_par: number; also_direct: number; top10_share: number };
  positions: Position[]; check: { our_shares: number; facility: number; difference: number }; source: { id: number; description: string; ingested_at: string; sha256: string } | null; formula: string; note: string;
}
type SortKey = "par" | "mark" | "mark_change" | "our_share" | "pd" | "direct";

/** A fund we finance or own units of, seen through to the companies it lends to. */
export function FundPage() {
  const { id } = useParams();
  const q = useQuery({ queryKey: ["fund", id], queryFn: () => api.get<FundDossier>(`/api/funds/${id}`) });
  const [sort, setSort] = useState<{ k: SortKey; up: boolean }>({ k: "our_share", up: false });
  const [only, setOnly] = useState<"all" | "direct" | "weak" | "open">("all");
  const [line, setLine] = useState<string | null>(null);
  const [src, setSrc] = useState(false);
  const d = q.data;
  if (q.isError) return <div className="page"><ErrorBox error={q.error} retry={() => q.refetch()} /></div>;
  if (!d) return <div className="page"><Loading lines={8} /></div>;
  const rows = d.positions.filter((p) => (only === "direct" ? p.direct > 0 : only === "weak" ? (p.mark ?? 100) < 90 || p.non_accrual : only === "open" ? !p.group_id : true))
    .sort((a, b) => ((a[sort.k] ?? -Infinity) - (b[sort.k] ?? -Infinity)) * (sort.up ? 1 : -1));
  const top = Math.max(1e-9, ...d.positions.map((p) => p.our_share));
  const th = (k: SortKey, l: string) => <th className="r" aria-sort={sort.k === k ? (sort.up ? "ascending" : "descending") : "none"}><button className="thbtn" onClick={() => setSort({ k, up: sort.k === k ? !sort.up : false })}>{l}{sort.k === k ? (sort.up ? " ↑" : " ↓") : ""}</button></th>;
  return (
    <div className="page">
      <div className="page-head">
        <div>
          <div className="eyebrow"><span className="dot" />{d.financed ? "Fund we finance" : "Fund we own units of"} · {periodLabel(d.period)}</div>
          <h1 className="page-title">{d.name}{d.manager && <em> run by {d.manager}</em>}</h1>
          <p className="lede">We have no claim on the companies below. We reach them through the fund, in proportion to each position.</p>
        </div>
        <div className="head-actions"><Link className="btn" to={`/relationships?node=E${d.fund_entity_id}`}>Relationships</Link><Link className="btn" to={`/exposure?fund_id=${d.fund_entity_id}`}>Records in the ledger</Link></div>
      </div>
      <div className="strip">
        {d.facility && <Fig label="Our exposure" value={money(d.facility.exposure)} sub={`${money(d.facility.drawn)} drawn of ${money(d.facility.commitment)}`} />}
        <Fig label="Loan pool" value={money(d.pool.par)} sub={`${d.pool.positions} positions, ${d.pool.companies} companies`} />
        {d.facility && <Fig label="Equity beneath the lenders" value={money(d.facility.equity_cushion)} sub={`advance rate ${pct(d.facility.advance_rate, 0)}`} />}
        <Fig label="Ten largest" value={pct(d.pool.top10_share, 0)} sub="of the pool" />
        <Fig label="Marked below 90" value={d.pool.below_90} sub={d.pool.non_accrual_par > 0 ? `${money(d.pool.non_accrual_par)} not accruing` : "all accruing"} alert={d.pool.below_90 > 0} />
        <Fig label="Also direct borrowers" value={d.pool.also_direct} sub="companies we lend to ourselves too" />
      </div>
      <section className="panel">
        <PanelHead title="Positions and our share of each" tools={<div className="seg" role="group" aria-label="Show">{([["all", "All"], ["direct", "Also direct"], ["weak", "Below 90 or not accruing"], ["open", "Name not linked"]] as const).map(([k, l]) => <button key={k} className={only === k ? "on" : ""} aria-pressed={only === k} onClick={() => setOnly(k)}>{l}</button>)}</div>} />
        <div className="formula">{d.formula}</div>
        <div className="tablewrap"><table className="t compact">
          <thead><tr><th>Company</th><th>Instrument</th>{th("par", "Par")}{th("our_share", "Our share")}<th style={{ width: 150 }}><span className="sr-only">Our share as a bar</span></th>{th("mark", "Mark")}{th("mark_change", "Change")}{th("pd", "12-month PD")}{th("direct", "We also lend")}<th /></tr></thead>
          <tbody>{rows.map((p) => (
            <tr key={p.line_id}>
              <td>{p.group_id ? <Link className="name" to={`/connected/${p.group_id}`}>{p.name}</Link> : <span>{p.raw_name}<span className="sub"><span className="sev watch"><i aria-hidden="true" />name not linked to a company</span></span></span>}{p.group_id && p.raw_name !== p.name && <span className="sub">reported as {p.raw_name}</span>}</td>
              <td className="small">{p.instrument}</td><td className="r num">{money(p.par)}</td><td className="r num"><b>{money(p.our_share)}</b></td>
              <td><div className="cellbar" style={{ minWidth: 90 }}><div className="track"><div className="seg2" style={{ width: `${(p.our_share / top) * 100}%` }} /></div></div></td>
              <td className="r num">{num(p.mark, 1)}{p.non_accrual && <span className="sub"><span className="sev high"><i aria-hidden="true" />not accruing</span></span>}</td><td className="r num">{signed(p.mark_change, 1)}</td>
              <td className="r num">{p.pd != null ? <><RiskDot pd={p.pd} /> {pdPct(p.pd)}</> : "—"}</td><td className="r num">{p.direct > 0 ? money(p.direct) : <span className="muted">no</span>}</td>
              <td className="r nowrap"><button className="btn sm ghost" onClick={() => setLine(p.line_id)}>Record</button></td>
            </tr>
          ))}</tbody>
        </table></div>
        {!rows.length && <p className="panel-note">No position fits this filter.</p>}
        <Provenance items={[
          ["Fund report", d.report_date || "—"], ["Basis", <span key="b"><Kind k="observed" /> marks and par, <Kind k="calculated" /> our share</span>],
          ["Shares less facility", <span key="c" className={`check ${Math.abs(d.check.difference) < 1e-6 ? "ok" : "bad"}`}>{Math.abs(d.check.difference) < 1e-6 ? "✓ ties" : `✗ ${money(d.check.difference)}`}</span>],
          ["Source", d.source ? <button key="s" className="linkbtn" onClick={() => setSrc(true)}>{d.source.description}</button> : "—"],
        ]} />
        <p className="panel-note">{d.note}</p>
      </section>
      {line && <LedgerLine id={line} onClose={() => setLine(null)} />}
      {src && d.source && <SourceDrawer id={d.source.id} onClose={() => setSrc(false)} />}
    </div>
  );
}
