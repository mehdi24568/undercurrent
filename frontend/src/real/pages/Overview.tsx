// "Where should I look first?" Three figures, the findings in order, and what changed since the last report.
import { ArrowRight, ChevronDown } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { useWidth } from "../../components/charts";
import { ErrorBox, Loading } from "../../components/ui";
import { useReal, useRealData } from "../context";
import { Num } from "../evidence";
import { COMPANY_KINDS, day, pct, plural, points, quarter, shortName, usd, type ChangeRow, type ChangeSummary, type CompanyRow, type Figure, type Filing, type Reconciled } from "../model";
import { SplitBar } from "../parts";

interface Finding { code: string; title: string; text: string; figure: Figure; link: string; attention: boolean }
export interface PortfolioData {
  filing: Filing; previous: Filing | null; reconciled: Reconciled; figures: Record<"investments" | "net_assets" | "mark" | "leverage" | "borrowers", Figure>;
  findings: Finding[]; top: CompanyRow[]; others: { count: number; total: number }; mix: { kind: string; label: string; value: number; count: number }[];
  maturity: { label: string; until: string | null; value: number; count: number }[]; changes: ChangeSummary | null;
  history: { period: string; fair_value: number; cost: number; net_assets: number | null }[];
}
const FIRST = 4;

export function Overview() {
  const { info, to } = useReal();
  const q = useRealData<PortfolioData>("portfolio");
  const [all, setAll] = useState(false);
  if (q.isError) return <div className="page"><h1 className="page-title">Portfolio</h1><ErrorBox error={q.error} retry={() => q.refetch()} /></div>;
  const d = q.data;
  if (!d) return <div className="page"><Loading lines={7} height={20} /></div>;
  const shown = all ? d.findings : d.findings.slice(0, FIRST);
  return (
    <div className="page">
      <header className="page-head">
        <div>
          <p className="eyebrow">{info.filer.name}{info.filer.tickers[0] && ` (${info.filer.tickers[0]})`}</p>
          <h1 className="page-title">Where to look first</h1>
          <p className="lede">Positions at {day(d.filing.period)}, public since {day(d.filing.available)} in form {d.filing.form}. <Checked r={d.reconciled} /></p>
        </div>
      </header>

      <section className="top3" aria-label="Portfolio at a glance">
        <div className="big"><span>Investments at fair value</span><Num f={d.figures.investments} /><Mix mix={d.mix} total={d.figures.investments.value || 1} /></div>
        <div className="big"><span>Net assets</span><Num f={d.figures.net_assets} /><small>Borrowings are <Num f={d.figures.leverage} className="inline" /> net assets</small></div>
        <div className="big"><span>Fair value over cost</span><Num f={d.figures.mark} /><small>{plural(d.figures.borrowers.value || 0, "company", "companies")} behind the portfolio</small></div>
        <History h={d.history} at={d.filing.period} />
      </section>

      <section aria-label="Findings">
        <ol className="findings">
          {shown.map((f) => (
            <li key={f.code} className={f.attention ? "look" : ""}>
              <Link to={to(f.link)}><b>{f.title}</b><span>{f.text}</span></Link>
              <Num f={f.figure} />
              <Link className="go" to={to(f.link)} aria-label={`Investigate: ${f.title}`}><ArrowRight size={16} aria-hidden="true" /></Link>
            </li>
          ))}
        </ol>
        {d.findings.length > FIRST && <button className="more-btn" aria-expanded={all} onClick={() => setAll((v) => !v)}>{all ? "Show fewer" : `${d.findings.length - FIRST} more`}<ChevronDown size={14} className={all ? "up" : ""} aria-hidden="true" /></button>}
      </section>

      <div className="two">
        <section aria-labelledby="largest">
          <div className="panel-head"><h2 id="largest">Largest borrowers</h2><Link className="quietlink" to={to("/real/exposure")}>All {d.figures.borrowers.value}</Link></div>
          <Largest rows={d.top.slice(0, 8)} max={d.top[0]?.total || 1} />
          <p className="panel-note"><i className="key direct" />held directly <i className="key through" />share held through the joint venture. The right column is the share of net assets.</p>
        </section>
        {d.changes && (
          <section aria-labelledby="since">
            <div className="panel-head"><h2 id="since">Since {day(d.changes.since)}</h2><Link className="quietlink" to={to("/real/changes")}>All changes</Link></div>
            <Since c={d.changes} />
          </section>
        )}
      </div>
    </div>
  );
}

function Checked({ r }: { r: Reconciled }) {
  const { to } = useReal();
  return <Link className={`checked ${r.ok ? "ok" : "off"}`} to={to("/real/sources")}>{r.ok ? `All ${r.of} totals agree with the filing` : `${r.agree} of ${r.of} totals agree with the filing`}</Link>;
}

function Mix({ mix, total }: { mix: PortfolioData["mix"]; total: number }) {
  return (
    <>
      <div className="mix" role="img" aria-label={mix.map((m) => `${m.label} ${pct(m.value / total, 0)}`).join(", ")}>
        {mix.map((m) => <i key={m.kind} className={m.kind} style={{ flexGrow: Math.max(m.value / total, 0) }} title={`${m.label}: ${usd(m.value)}, ${plural(m.count, "position")}`} />)}
      </div>
      <small>{mix.filter((m) => m.value / total >= 0.05).map((m) => <span key={m.kind} className="mixkey"><i className={`key ${m.kind}`} />{COMPANY_KINDS[m.kind] || m.label} {pct(m.value / total, 0)}</span>)}</small>
    </>
  );
}

/** Investments over all stored reports, with net assets below. The hovered period is written out above. */
function History({ h, at }: { h: PortfolioData["history"]; at: string }) {
  const [ref, w] = useWidth<HTMLDivElement>(160);
  const [i, setI] = useState<number | null>(null);
  if (h.length < 3) return null;
  const H = 92, top = 14, bottom = H - 18, max = Math.max(...h.map((x) => x.fair_value));
  const x = (k: number) => 4 + (k * (w - 8)) / (h.length - 1), y = (v: number) => bottom - (v / max) * (bottom - top);
  const line = (f: (r: PortfolioData["history"][0]) => number | null) => {
    let pen = false;
    return h.map((r, k) => { const v = f(r); if (v === null) { pen = false; return ""; } const s = `${pen ? "L" : "M"}${x(k).toFixed(1)} ${y(v).toFixed(1)}`; pen = true; return s; }).join("");
  };
  const here = h.findIndex((r) => r.period === at), k = i ?? (here < 0 ? h.length - 1 : here), cur = h[k];
  return (
    <div className="big hist" ref={ref}>
      <span className="histline">{quarter(cur.period)} <span><i className="key l1" />{usd(cur.fair_value, { digits: 0 })} invested</span> <span><i className="key l2" />{cur.net_assets === null ? "net assets not stated" : `${usd(cur.net_assets, { digits: 0 })} net assets`}</span></span>
      <svg width={w} height={H} role="img" aria-label={`Investments went from ${usd(h[0].fair_value)} in ${quarter(h[0].period)} to ${usd(h[h.length - 1].fair_value)} in ${quarter(h[h.length - 1].period)}`}
        onPointerMove={(e) => { const b = e.currentTarget.getBoundingClientRect(); setI(Math.max(0, Math.min(h.length - 1, Math.round(((e.clientX - b.left - 4) / (w - 8)) * (h.length - 1))))); }} onPointerLeave={() => setI(null)}>
        <path className="base" d={`M0 ${bottom}H${w}`} />
        <path className="area" d={`${line((r) => r.fair_value)}L${x(h.length - 1)} ${bottom}L${x(0)} ${bottom}Z`} />
        <path className="l1" d={line((r) => r.fair_value)} /><path className="l2" d={line((r) => r.net_assets)} />
        <path className="cur" d={`M${x(k)} ${top - 6}V${bottom}`} />
        <circle className="d1" cx={x(k)} cy={y(cur.fair_value)} r="4" />{cur.net_assets !== null && <circle className="d2" cx={x(k)} cy={y(cur.net_assets)} r="4" />}
        <text x="0" y={H - 3}>{quarter(h[0].period)}</text><text x={w} y={H - 3} textAnchor="end">{quarter(h[h.length - 1].period)}</text>
      </svg>
    </div>
  );
}

function Largest({ rows, max }: { rows: CompanyRow[]; max: number }) {
  const { to } = useReal();
  return (
    <ul className="toplist">
      {rows.map((r) => (
        <li key={r.key}>
          <Link to={to(`/real/exposure/${encodeURIComponent(r.key)}`)} title={r.name}>
            <span className="who"><b>{shortName(r.name)}</b><small>{r.industry}</small></span>
            <SplitBar direct={r.direct} through={r.through} max={max} />
            <span className="amt num">{usd(r.total)}</span><span className="amt num muted">{pct(r.pct_net_assets)}</span>
          </Link>
        </li>
      ))}
    </ul>
  );
}

function Since({ c }: { c: ChangeSummary }) {
  const { to } = useReal();
  const worth = (r: ChangeRow[]) => r.filter((z) => Math.max(z.before, z.after) >= 1000);
  const group = (title: string, all: ChangeRow[], text: (z: ChangeRow) => string, n = 3) => all.length > 0 && (
    <div key={title}>
      <h3>{title}{all.length > n && <span className="muted"> {n} of {all.length}</span>}</h3>
      <ul>{all.slice(0, n).map((z) => (
        <li key={z.key}><Link to={z.state === "gone" ? to("/real/timeline", { company: z.key }) : to(`/real/exposure/${encodeURIComponent(z.key)}`)} title={z.name}><b>{shortName(z.name)}</b><span className="num">{text(z)}</span></Link></li>
      ))}</ul>
    </div>
  );
  return (
    <div className="since">
      {group("Marked down most", c.down, (z) => `${pct(z.mark_after)} of cost, ${points(z.mark_change)}`)}
      {group("Marked up most", c.up, (z) => `${pct(z.mark_after)} of cost, ${points(z.mark_change)}`)}
      {group("New names", worth(c.new), (z) => usd(z.after))}
      {group("No longer listed", worth(c.gone), (z) => (z.maybe.length ? "possibly renamed" : `was ${usd(z.before)}`))}
    </div>
  );
}
