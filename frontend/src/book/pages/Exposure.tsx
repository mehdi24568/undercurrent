// From one company to everything that depends on it: what is held directly, then the share held through the joint venture.
import { ArrowLeft, ChevronRight, Search } from "lucide-react";
import { useMemo, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { Empty, ErrorBox, Loading } from "../../components/ui";
import { useFocusCompany, useBook, useBookData } from "../context";
import { Num, Outside } from "../evidence";
import { day, instrumentOf, pct, plural, quarter, money, type CompanyRow, type Figure, type Filing, type PositionRow } from "../model";
import { Mark, PageHead, Seg, SplitBar } from "../parts";

interface ExposuresData { filing: Filing; rows: CompanyRow[]; share: Figure; net_assets: number | null; total: number; direct: number; through: number; venture: { name: string; text: string; loans: number; borrowers: number } | null }
interface Step { code: string; value: Figure; positions: number[]; certainty: string }
export interface HistoryPoint { period: string; available: string; form: string; direct: number; through: number; venture_total: number; cost: number; mark: number | null }
interface CompanyData {
  filing: Filing; key: string; name: string; industry: string | null; held: boolean; steps: Step[]; share: Figure; total: Figure; pct_net_assets: Figure; worst: Figure | null; positions: PositionRow[]; rank: number | null;
  candidates: { issuers: { key: string; name: string; basis: string; exposure: number | null }[]; lei: { lei: string; name: string; basis: string; confirmed: boolean; url: string }[] }; history: HistoryPoint[];
  elsewhere: { key: string; lenders: number; low: number | null; high: number | null; compared: number; held: { cik: string; lender: string; fair_value: number | null; mark: number | null }[] } | null;
}

export function ExposurePage() {
  const { key } = useParams();
  return key ? <Company id={key} /> : <All />;
}

type Held = "all" | "both" | "direct" | "through";
function All() {
  const { to, period, me, jv, info } = useBook();
  const q = useBookData<ExposuresData>("exposures");
  const [params, setParams] = useSearchParams();
  const [text, setText] = useState("");
  const [all, setAll] = useState(false);
  const raw = params.get("held"), held: Held = !jv ? "all" : raw === "both" || raw === "direct" || raw === "through" ? raw : "all";
  const rows = useMemo(() => {
    const t = text.trim().toLowerCase();
    return (q.data?.rows || []).filter((r) => (held === "all" || (held === "both" ? r.direct > 0 && r.through > 0 : held === "direct" ? r.direct > 0 : r.through > 0)) && (!t || `${r.name} ${r.industry || ""}`.toLowerCase().includes(t)));
  }, [q.data, held, text]);
  if (q.isError) return <div className="page"><PageHead title="Exposure by company" /><ErrorBox error={q.error} retry={() => q.refetch()} /></div>;
  const d = q.data;
  if (!d) return <div className="page"><PageHead title="Exposure by company" /><Loading lines={8} height={18} /></div>;
  const shown = all ? rows : rows.slice(0, 25), max = d.rows[0]?.total || 1;
  return (
    <div className="page">
      <PageHead title="Exposure by company">Who stands behind {money(d.total)} of investments at {day(period)}, {d.venture ? "seen through the joint venture and counted once" : "with all positions of one company added together"}.</PageHead>
      {d.venture && (
        <section className="makeup" aria-label="How the total is made up">
          <div className="makeup-bar" aria-hidden="true"><i className="direct" style={{ flexGrow: d.direct }} /><i className="through" style={{ flexGrow: d.through }} /></div>
          <div className="makeup-text">
            <p><i className="key direct" /><b className="num">{money(d.direct)}</b> held directly by {me}.</p>
            <p><i className="key through" /><b className="num">{money(d.through)}</b> invested in the {d.venture.name}, spread over its {d.venture.borrowers} borrowers. Each {info.currency === "USD" ? "dollar" : "unit"} of the venture's {money(d.venture.loans, { digits: 0 })} of loans carries <Num f={d.share} className="inline" /> of {me}'s money.</p>
          </div>
        </section>
      )}
      <div className="bar-row">
        {d.venture && <Seg label="How it is held" value={held} options={[["all", "All"], ["both", "Held both ways"], ["direct", "Direct"], ["through", "Through the venture"]]} onChange={(v) => setParams((o) => { const n = new URLSearchParams(o); if (v === "all") n.delete("held"); else n.set("held", v); return n; }, { replace: true })} />}
        <label className="findbox"><Search size={14} aria-hidden="true" /><input value={text} onChange={(e) => setText(e.target.value)} placeholder="Company or industry" aria-label="Filter companies" /></label>
        <p className="sum">{plural(rows.length, "company", "companies")}, <b className="num">{money(rows.reduce((s, r) => s + r.total, 0))}</b></p>
      </div>
      {rows.length === 0 ? <Empty title="No company matches">Clear the filter to see more.</Empty> : (
        <div className="scroll-x">
          <table className="t exposures">
            <thead><tr><th>Company</th><th className="barcol wide-only" aria-label="Exposure" />{d.venture && <><th className="r wide-only">Direct</th><th className="r wide-only">Through venture</th></>}<th className="r">{d.venture ? "Total" : "Fair value"}</th><th className="r">Of net assets</th><th className="r wide-only">Value of cost</th></tr></thead>
            <tbody>
              {shown.map((r) => (
                <tr key={r.key}>
                  <td className="who"><Link className="rowname" to={to(`exposure/${encodeURIComponent(r.key)}`)} title={r.name}>{r.name}</Link><span className="sub">{r.industry}</span></td>
                  <td className="barcol wide-only"><SplitBar direct={r.direct} through={r.through} max={max} /></td>
                  {d.venture && <><td className="r num ink2 wide-only">{r.direct ? money(r.direct) : "—"}</td><td className="r num ink2 wide-only">{r.through ? money(r.through) : "—"}</td></>}
                  <td className="r num"><b>{money(r.total)}</b></td><td className="r num ink2">{r.pct_net_assets === null ? "—" : pct(r.pct_net_assets)}</td>
                  <td className="r num wide-only"><Mark v={r.mark} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      {rows.length > shown.length && <button className="more-btn" onClick={() => setAll(true)}>Show all {rows.length}</button>}
      <p className="panel-note">{d.venture && "The share through the venture is an economic share, not a claim on the borrower. "}{GROUPED[info.names_from]}</p>
    </div>
  );
}

/** On what grounds lines were put under one company: that decides how far the totals can be trusted. */
const GROUPED: Record<string, string> = {
  tags: "Companies are kept apart unless the filing itself treats them as one.",
  text: "This lender does not tag its lines with a company, so names were read from the printed text. Two spellings of one company stay apart.",
  column: "Lines count as one company when your file writes the name the same way.",
};
const definition = (code: string, me: string) => ({ loans: `Money ${me} lent to this company itself.`, equity: `Shares, units and warrants ${me} owns in this company.`, venture: `${me}'s economic share of what the joint venture lent to this company.` })[code];

function Company({ id }: { id: string }) {
  const { to, period, showPosition, me, info } = useBook();
  const q = useBookData<CompanyData>("exposure", { issuer: id });
  const [step, setStep] = useState<string | null>(null);
  const d = q.data;
  useFocusCompany(d ? { key: d.key, name: d.name } : null);
  const back = <Link className="backlink" to={to("exposure")}><ArrowLeft size={14} aria-hidden="true" />All companies</Link>;
  if (q.isError) return <div className="page">{back}<PageHead title="Exposure" /><ErrorBox error={q.error} retry={() => q.refetch()} /></div>;
  if (!d) return <div className="page">{back}<Loading lines={7} height={20} /></div>;
  const total = d.total.value || 0, picked = d.steps.find((s) => s.code === step) || null;
  const lines = d.positions.filter((p) => !picked || picked.positions.includes(p.id));
  const both = new Set(lines.map((p) => p.schedule === "venture")).size > 1;
  let from = 0;
  return (
    <div className="page">
      {back}
      <header className="page-head">
        <div><h1 className="page-title">{d.name}</h1><p className="lede">{d.industry || "Industry not stated"}{d.rank && `, number ${d.rank} by exposure`}, at {day(period)}.</p></div>
        <nav className="head-actions" aria-label="More about this company">
          <Link className="btn sm" to={to("relationships", { focus: d.key })}>Relationships</Link><Link className="btn sm" to={to("timeline", { company: d.key })}>Timeline</Link>{d.held && <Link className="btn sm" to={to("scenarios", { company: d.key })}>Test a loss</Link>}
        </nav>
      </header>
      {!d.held ? <Empty title={`Not in the ${info.doc} for ${day(period)}`}>The company appears in other periods. <Link className="linkbtn" to={to("timeline", { company: d.key })}>See when</Link></Empty> : (
        <div className="fallgrid">
          <section aria-label="Connected exposure, step by step">
            <ol className="fall">
              {d.steps.map((s) => {
                const v = s.value.value || 0, left = from;
                from += v;
                return (
                  <li key={s.code} className={picked?.code === s.code ? "on" : ""}>
                    <button type="button" className="fall-hit" aria-pressed={picked?.code === s.code} onClick={() => setStep(picked?.code === s.code ? null : s.code)}>
                      <span className="fall-name"><b>{s.value.label}</b><small>{definition(s.code, me)}</small></span>
                      <span className="fall-track" aria-hidden="true"><i className={s.code === "venture" ? "through" : s.code} style={{ left: `${(100 * left) / (total || 1)}%`, width: `${Math.max((100 * v) / (total || 1), 0.5)}%` }} /></span>
                    </button>
                    <Num f={s.value} />
                  </li>
                );
              })}
              <li className="sum">
                <div className="fall-hit"><span className="fall-name"><b>Connected exposure</b><small>{d.pct_net_assets.value !== null && <><Num f={d.pct_net_assets} className="inline" /> of net assets. </>}Each part is counted once.</small></span><span className="fall-track" aria-hidden="true"><i className="whole" style={{ left: 0, width: "100%" }} /></span></div>
                <Num f={d.total} />
              </li>
            </ol>
            {d.worst && <p className="aside">If every loan to this company became worthless, the accounting loss could reach <Num f={d.worst} className="inline" />. That is more than the exposure above because losses in the venture reach its owners before its bank.</p>}
            {(d.candidates.issuers.length > 0 || d.candidates.lei.length > 0) && <Candidates d={d} />}
          </section>
          <section className="records" aria-label="Records behind the exposure">
            <div className="panel-head"><h2>{picked ? picked.value.label : "Records behind it"}</h2><span className="muted small">{plural(lines.length, "line")}</span></div>
            {picked && <p className="panel-note top">{picked.certainty}.</p>}
            {(["own", "venture"] as const).map((side) => ({ side, rows: lines.filter((p) => (p.schedule === "venture") === (side === "venture")) })).filter((g) => g.rows.length > 0).map((g) => <div key={g.side} className="linegroup">
            {both && <h3>{g.side === "own" ? `Held by ${me}` : "Held by the joint venture, in full"}<span className="num">{money(g.rows.reduce((s, p) => s + (p.fair_value || 0), 0))}</span></h3>}
            <ul className="lines">
              {g.rows.map((p) => (
                <li key={p.id}><button type="button" onClick={() => showPosition(p.id)}>
                  <span><b>{instrumentOf(p)}</b><small>{[p.maturity && `Matures ${day(p.maturity)}`, p.mark !== null && `${pct(p.mark)} of cost`].filter(Boolean).join(", ") || (p.schedule === "venture" ? "Joint venture" : me)}</small></span>
                  <span className="num">{p.fair_value === null ? <span className="muted">not stated</span> : money(p.fair_value)}</span><ChevronRight size={14} aria-hidden="true" />
                </button></li>
              ))}
            </ul>
            {both && g.side === "venture" && <p className="panel-note">{me}'s money carries {pct(d.share.value)} of each of these loans; that share is counted.</p>}
            </div>)}
          </section>
        </div>
      )}
      {d.elsewhere && <Elsewhere e={d.elsewhere} />}
      {d.history.length > 1 && <Through h={d.history} at={period} />}
    </div>
  );
}

/** The same printed name in the reports of other lenders: often the best outside view on a value nobody trades. */
function Elsewhere({ e }: { e: NonNullable<CompanyData["elsewhere"]> }) {
  return (
    <section className="hist-block" aria-label="Other lenders that name this company">
      <div className="panel-head"><h2>Also named by {plural(e.lenders, "other lender")}</h2><Link className="quietlink" to={`/borrowers/${encodeURIComponent(e.key)}`}>Compare all</Link></div>
      <ul className="elsewhere">
        {e.held.slice(0, 6).map((h) => <li key={h.cik}><b>{h.lender}</b><span className="num">{money(h.fair_value, { currency: "USD" })}</span><span className="num ink2">{h.mark === null ? "value over cost not stated" : `${pct(h.mark)} of cost`}</span></li>)}
      </ul>
      <p className="panel-note">{e.compared > 1 && e.low !== null && e.high !== null && `Their values run from ${pct(e.low)} to ${pct(e.high)} of cost. `}The filings print the same name; that is a strong hint and not proof that it is the same company, and their loans may differ in kind.</p>
    </section>
  );
}

function Candidates({ d }: { d: CompanyData }) {
  const { to } = useBook();
  return (
    <div className="maybe">
      <h3>Not included: possible matches to review</h3>
      <ul>
        {d.candidates.issuers.map((c) => <li key={c.key}><Link className="linkbtn" to={to(`exposure/${encodeURIComponent(c.key)}`)}>{c.name}</Link>{c.exposure ? <span className="num"> {money(c.exposure)}</span> : <span className="muted"> not held at this date</span>}<small>{c.basis}</small></li>)}
        {d.candidates.lei.map((c) => <li key={c.lei}><Outside href={c.url}>{c.name}</Outside> <span className="mono small">{c.lei}</span><small>{c.confirmed ? "Confirmed in the LEI register. " : "Possible entry in the LEI register. "}{c.basis}</small></li>)}
      </ul>
    </div>
  );
}

/** Exposure at every stored balance date. */
export function Through({ h, at }: { h: HistoryPoint[]; at: string }) {
  const { jv, file } = useBook();
  const [i, setI] = useState<number | null>(null);
  const max = Math.max(...h.map((p) => p.direct + p.through), 1), cur = h[i ?? Math.max(h.findIndex((p) => p.period === at), 0)];
  return (
    <section className="hist-block" aria-label="Exposure over time">
      <div className="panel-head"><h2>Over time</h2><p className="small ink2 num">{day(cur.period)}: {money(cur.direct + cur.through)}{cur.direct > 0 && cur.through > 0 && ` (${money(cur.direct)} direct)`}{cur.mark !== null && `, valued at ${pct(cur.mark)} of cost`}</p></div>
      <div className="columns" onPointerLeave={() => setI(null)}>
        {h.map((p, k) => (
          <div key={p.period} className={p.period === cur.period ? "on" : ""} onPointerEnter={() => setI(k)} title={`${day(p.period)}: ${money(p.direct + p.through)}`}>
            <span className="col">{p.through > 0 && <i className="through" style={{ height: `${(100 * p.through) / max}%` }} />}{p.direct > 0 && <i className="direct" style={{ height: `${(100 * p.direct) / max}%` }} />}</span>
            <small>{k === 0 || k === h.length - 1 || k % 4 === 0 ? quarter(p.period) : ""}</small>
          </div>
        ))}
      </div>
      <p className="panel-note">{jv && <><i className="key direct" />held directly <i className="key through" />share held through the joint venture. </>}Fair value at each balance date{file ? "" : `; ${h[h.length - 1].form} filings make them public some weeks later`}.</p>
    </section>
  );
}
