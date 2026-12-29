// One borrower, many lenders: what each of them says the same company's loans are worth.
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { ArrowLeft, Search } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api, useAppState } from "../api";
import { Outside } from "../book/evidence";
import { COMPANY_KINDS, day, money, pct, plural } from "../book/model";
import { PageHead, Seg } from "../book/parts";
import { Empty, ErrorBox, Loading } from "../components/ui";
import { useSettled } from "../lib/hooks";

export interface Borrower { key: string; name: string; lenders: number; fair_value: number; cost: number; low: number | null; high: number | null; compared: number }
export interface Held { cik: string; lender: string; name: string; period: string; url: string; fair_value: number | null; cost: number | null; mark: number | null; kinds: string[]; positions: number; reconciled: boolean }
type Sort = "lenders" | "spread" | "value" | "low";
const SORTS: [Sort, string][] = [["lenders", "Most lenders"], ["spread", "Widest disagreement"], ["value", "Largest"], ["low", "Lowest value"]];

/** Where each lender's value stands between the lowest and the highest, as a share of cost. */
function Spread({ low, high }: { low: number; high: number }) {
  const lo = 0.5, hi = 1.1, x = (v: number) => (100 * (Math.max(lo, Math.min(hi, v)) - lo)) / (hi - lo);
  return <span className="spread" title={`${pct(low)} to ${pct(high)} of cost`} aria-hidden="true"><i className="par" style={{ left: `${x(1)}%` }} /><i className="run" style={{ left: `${x(low)}%`, width: `${Math.max(x(high) - x(low), 1.5)}%` }} /></span>;
}

export function Borrowers() {
  const [params, setParams] = useSearchParams(), nav = useNavigate();
  const [text, setText] = useState(params.get("q") || "");
  const s = useSettled(text.trim(), 200), raw = params.get("sort") as Sort, sort: Sort = SORTS.some(([k]) => k === raw) ? raw : "lenders";
  const q = useQuery({ queryKey: ["borrowers", s, sort], queryFn: () => api.get<{ total: number; rows: Borrower[] }>(`/api/borrowers?q=${encodeURIComponent(s)}&sort=${sort}&limit=80`), placeholderData: keepPreviousData, staleTime: 300_000 });
  const d = q.data;
  return (
    <div className="page">
      <PageHead title="Borrowers">Companies that borrow from the lenders in the library. Where several lenders hold loans to one company, their values can be compared: nobody trades these loans, so each lender estimates for itself.</PageHead>
      <div className="bar-row">
        <label className="findbox"><Search size={14} aria-hidden="true" /><input value={text} onChange={(e) => setText(e.target.value)} placeholder="Name of a company" aria-label="Find a borrower" /></label>
        <Seg label="Order" value={sort} options={SORTS} onChange={(v) => setParams((o) => { const n = new URLSearchParams(o); if (v === "lenders") n.delete("sort"); else n.set("sort", v); return n; }, { replace: true })} />
        {d && <p className="sum">{plural(d.total, "company", "companies")}{!s && " with more than one lender"}</p>}
      </div>
      {q.isError ? <ErrorBox error={q.error} retry={() => q.refetch()} /> : !d ? <Loading lines={8} height={18} /> : !d.rows.length ? <Empty title="No borrower of that name">Try a shorter part of the name.</Empty> : (
        <div className={`scroll-x${q.isPlaceholderData ? " stale" : ""}`}><table className="t">
          <thead><tr><th>Company</th><th className="r">Lenders</th><th className="r">Together</th><th className="r">Lowest</th><th className="wide-only" style={{ width: 170 }}>Value of cost, 50% to 110%</th><th className="r">Highest</th></tr></thead>
          <tbody>{d.rows.map((b) => (
            <tr key={b.key} className="click" onClick={() => nav(`/borrowers/${encodeURIComponent(b.key)}`)}>
              <td className="who"><Link className="rowname" to={`/borrowers/${encodeURIComponent(b.key)}`} onClick={(e) => e.stopPropagation()}>{b.name}</Link></td><td className="r num">{b.lenders}</td><td className="r num ink2">{money(b.fair_value)}</td>
              <td className={`r num${b.low !== null && b.low < 0.8 ? " lowmark" : ""}`}>{b.low === null ? "—" : pct(b.low)}</td><td className="wide-only">{b.low !== null && b.high !== null && <Spread low={b.low} high={b.high} />}</td><td className="r num">{b.high === null ? "—" : pct(b.high)}</td>
            </tr>
          ))}</tbody>
        </table></div>
      )}
      <p className="panel-note">Companies are matched by the name the filings print, nothing else. The same name is a strong hint, not proof, and lenders may hold different kinds of loans. Lowest and highest count lenders that hold only debt with a cost above $100k.</p>
    </div>
  );
}

export function BorrowerPage() {
  const { key = "" } = useParams(), state = useAppState().data;
  const q = useQuery({ queryKey: ["borrowers", "one", key], queryFn: () => api.get<Borrower & { held: Held[] }>(`/api/borrowers/${encodeURIComponent(key)}`), staleTime: 300_000 });
  const back = <Link className="backlink" to="/borrowers"><ArrowLeft size={14} aria-hidden="true" />All borrowers</Link>, d = q.data;
  if (!d) return <div className="page">{back}{q.isError ? <><PageHead title="Borrower" /><ErrorBox error={q.error} retry={() => q.refetch()} /></> : <Loading lines={7} height={20} />}</div>;
  const mine = new Set((state?.portfolios || []).filter((p) => p.kind === "sec").map((p) => p.id)), top = Math.max(...d.held.map((h) => h.fair_value || 0), 1);
  return (
    <div className="page">
      {back}
      <PageHead title={d.name}>{plural(d.lenders, "lender")} name this company in their latest report, with {money(d.fair_value)} of loans and shares together.{d.compared > 1 && d.low !== null && d.high !== null && ` Their values run from ${pct(d.low)} to ${pct(d.high)} of cost.`}</PageHead>
      <div className="scroll-x"><table className="t">
        <thead><tr><th>Lender</th><th className="barcol wide-only" aria-label="Fair value" /><th className="r">Fair value</th><th className="r wide-only">Cost</th><th className="r">Value of cost</th><th className="wide-only">Kinds</th><th className="wide-only">Report</th></tr></thead>
        <tbody>{d.held.map((h) => (
          <tr key={h.cik + h.name}>
            <td className="who"><Link className="rowname" to={mine.has(h.cik) ? `/p/${h.cik}/positions?q=${encodeURIComponent(d.name.split(/[ ,]/)[0])}` : `/lenders?open=${h.cik}`}>{h.lender}</Link><span className="sub">{h.name !== d.name ? `prints "${h.name}"` : plural(h.positions, "position")}</span></td>
            <td className="barcol wide-only"><span className="split-bar"><i className="direct" style={{ width: `${(100 * (h.fair_value || 0)) / top}%` }} /></span></td>
            <td className="r num">{money(h.fair_value)}</td><td className="r num ink2 wide-only">{money(h.cost)}</td><td className={`r num${h.mark !== null && h.mark < 0.8 ? " lowmark" : ""}`}>{h.mark === null ? "—" : pct(h.mark)}</td>
            <td className="ink2 wide-only">{h.kinds.map((k) => COMPANY_KINDS[k] || k).join(", ")}</td><td className="ink2 wide-only"><Outside href={h.url}>{day(h.period)}</Outside></td>
          </tr>
        ))}</tbody>
      </table></div>
      <p className="panel-note">Matched by printed name only. Loans with other terms, ranks or dates of purchase can rightly be worth different shares of their cost.</p>
    </div>
  );
}
