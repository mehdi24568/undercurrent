import { useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { api } from "../api";
import { useMeta } from "../components/Shell";
import { Empty, ErrorBox, Fig, Kind, Loading, PanelHead, Sev } from "../components/ui";
import { isNum, money, mult, num, pct, pdPct, periodLabel } from "../lib/format";

function fmt(unit: string | undefined, v: number | null | undefined): string {
  if (!isNum(v)) return "—";
  if (unit === "x") return mult(v);
  if (unit === "%" || unit === "% of revenue") return pct(v);
  if (unit === "days") return `${num(v, 0)}d`;
  if (unit === "quarters of interest") return `${num(v, 1)}q`;
  if (unit === "USD m") return money(v);
  return num(v, 2);
}

function PeerBar({ r }: { r: any }) {
  if (!isNum(r.value) || !isNum(r.peer_p25) || !isNum(r.peer_p75)) return <span className="muted">—</span>;
  const lo = Math.min(r.value, r.peer_p25), hi = Math.max(r.value, r.peer_p75);
  const span = hi - lo || 1;
  const x = (v: number) => `${((v - lo) / span) * 100}%`;
  return (
    <div className="pbar2" title={`peer median ${fmt(r.unit, r.peer_median)}; interquartile ${fmt(r.unit, r.peer_p25)}–${fmt(r.unit, r.peer_p75)}`}>
      <div className="iqr" style={{ left: x(r.peer_p25), width: `calc(${x(r.peer_p75)} - ${x(r.peer_p25)})` }} />
      {isNum(r.peer_median) && <div className="med" style={{ left: x(r.peer_median) }} />}
      <div className="me" style={{ left: x(r.value) }} />
    </div>
  );
}

export function Analysis() {
  const { id } = useParams();
  const nav = useNavigate();
  const meta = useMeta();
  useEffect(() => { if (!id && meta.data?.showcase_group_id) nav(`/analysis/${meta.data.showcase_group_id}`, { replace: true }); }, [id, meta.data, nav]);
  const [q, setQ] = useState("");
  const search = useQuery({ queryKey: ["search", q], queryFn: () => api.get(`/api/search?q=${encodeURIComponent(q)}`), enabled: q.trim().length >= 2 });
  const a = useQuery({ queryKey: ["analysis", id], queryFn: () => api.get(`/api/groups/${id}/analysis`), enabled: !!id });
  const d = a.data;
  return (
    <div className="page">
      <div className="page-head">
        <div>
          <div className="eyebrow"><span className="dot" />Financial analysis{d ? ` · ${d.sector_name}` : ""}</div>
          <h1 className="page-title">{d ? d.name : "Financial condition"} <em>{d ? "in context" : ""}</em></h1>
          <p className="lede">Statements as received, ratios against sector peers, covenant sensitivity and consistency checks. <Kind k="observed" /> figures come from source records, <Kind k="calculated" /> ones are traceable arithmetic, <Kind k="model" /> ones are estimates.</p>
        </div>
        <div className="head-actions" style={{ alignItems: "center" }}>
          <div style={{ position: "relative" }}>
            <input className="input" placeholder="Another company…" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Find a company" style={{ minWidth: 240 }} />
            {q.length >= 2 && search.data?.results?.length > 0 && (
              <ul className="palette" style={{ position: "absolute", top: 34, right: 0, zIndex: 20, listStyle: "none", padding: 4, margin: 0, width: 320 }}>
                {search.data.results.slice(0, 6).map((r: any) => <li key={r.group_id} style={{ padding: "6px 8px", cursor: "pointer" }} onClick={() => { setQ(""); nav(`/analysis/${r.group_id}`); }}>{r.name}<span className="sub" style={{ display: "block", color: "var(--muted)", fontSize: 11 }}>{r.sector_name}</span></li>)}
              </ul>
            )}
          </div>
          {id && <Link className="btn" to={`/obligor/${id}`}>Dossier</Link>}
        </div>
      </div>
      {a.isError ? <ErrorBox error={a.error} /> : !d ? <Loading /> : (
        <>
          <div className="strip">
            <Fig label="Information basis" value={d.basis.reported_period ? periodLabel(d.basis.reported_period) : "—"} sub={`${d.basis.source}${d.basis.reported_at ? `, received ${d.basis.reported_at}` : ""}`} alert={(d.basis.info_age_q ?? 0) > 0 && d.basis.reported_period < d.basis.as_of} />
            <Fig label={<>12-month PD <Kind k="model" /></>} value={pdPct(d.pd_12m.value)} sub={d.pd_12m.version} />
            <Fig label="Covenant headroom" value={pct(d.covenant?.headroom)} sub={d.covenant ? `max ${mult(d.covenant.max_leverage)} · now ${mult(d.covenant.leverage)}` : "no maintenance covenant"} alert={(d.covenant?.headroom ?? 1) < 0.1} />
            <Fig label="EBITDA fall to breach" value={pct(d.covenant?.ebitda_decline_to_breach)} sub="debt and interest held constant" alert={(d.covenant?.ebitda_decline_to_breach ?? 1) < 0.1} />
            <Fig label="Peer group" value={d.peer_group.obligors} sub={`${d.sector_name} (synthetic peers)`} />
          </div>
          <div className="grid">
            <section className="panel c7">
              <PanelHead label="01" title="Ratios against sector peers" tools={<span className="muted" style={{ fontSize: 11 }}>bar: peer interquartile range · tick: median · dot: this company</span>} />
              <div className="tablewrap"><table className="t compact">
                <thead><tr><th>Measure</th><th className="r">Value</th><th className="r">Year ago</th><th className="r">Peer median</th><th style={{ width: 160 }}>Position</th><th className="r">Percentile</th></tr></thead>
                <tbody>{d.ratios.map((r: any) => (
                  <tr key={r.key}><td>{r.label}<span className="sub">worse when {r.worse_when}</span></td><td className="r num">{fmt(r.unit, r.value)}</td><td className="r num">{fmt(r.unit, r.year_ago)}</td>
                    <td className="r num">{fmt(r.unit, r.peer_median)}</td><td><PeerBar r={r} /></td><td className="r num">{isNum(r.percentile) ? `${Math.round(r.percentile * 100)}th` : "—"}</td></tr>
                ))}</tbody>
              </table></div>
            </section>
            <section className="panel c5">
              <PanelHead label="02" title="Covenant sensitivity" />
              {!d.covenant ? <Empty title="No maintenance covenant">This obligor has no tested maintenance covenant in our facilities.</Empty> : (
                <>
                  <div className="formula">{d.covenant.formula}</div>
                  <table className="t compact"><thead><tr><th>EBITDA change</th><th className="r">Leverage</th><th className="r">Cover</th><th className="r">Headroom</th><th>Result</th></tr></thead>
                    <tbody>{d.sensitivity.map((s: any) => (
                      <tr key={s.ebitda_change}><td className="num">{s.ebitda_change === 0 ? "as reported" : pct(s.ebitda_change, 0)}</td><td className="r num">{mult(s.leverage)}</td><td className="r num">{mult(s.interest_cover)}</td>
                        <td className="r num">{pct(s.headroom)}</td><td>{s.breach ? <Sev s="critical" label="Breach" /> : <Sev s="good" label="Passes" />}</td></tr>
                    ))}</tbody></table>
                  <p className="panel-note">{d.covenant.note}</p>
                </>
              )}
              <PanelHead label="03" title="Consistency checks" />
              {d.consistency_checks.length === 0 ? <p className="panel-note">No checks available for this obligor.</p> : d.consistency_checks.map((c: any, i: number) => (
                <div key={i} className="statusline" style={{ alignItems: "flex-start" }}>
                  <span className={`lamp ${c.status === "consistent" ? "ok" : "bad"}`} />
                  <div><b>{c.check}</b> · {periodLabel(c.period)} · {c.status}<div className="muted" style={{ fontSize: 12 }}>
                    {c.schedule_total != null && <>Schedule {money(c.schedule_total)} vs balance sheet {money(c.balance_sheet)} (difference {money(c.difference)}). </>}
                    {c.unreported != null && <>{money(c.unreported)} of positions not in the schedule{c.unexplained_parties?.length ? `; unexplained secured parties: ${c.unexplained_parties.join(", ")}` : ""}. </>}
                    {c.note}</div></div>
                </div>
              ))}
            </section>
            <section className="panel c7">
              <PanelHead label="04" title="Statements as received" tools={<Kind k="observed" />} />
              {d.statements.length === 0 ? <Empty title="No borrower packages">Only fund-reported metrics are available for this obligor.</Empty> : (
                <div className="tablewrap"><table className="t compact">
                  <thead><tr><th>Item (USD m)</th>{d.statements.map((s: any) => <th key={s.period} className="r">{periodLabel(s.period)}<span className="sub" style={{ textTransform: "none" }}>rcvd {s.received || "—"}</span></th>)}</tr></thead>
                  <tbody>{["revenue", "ebitda", "ebitda_addbacks", "adjusted_ebitda", "operating_cash_flow", "capex", "cash", "receivables", "total_debt", "equity"].map((k) => (
                    <tr key={k}><td>{k.replace(/_/g, " ")}</td>{d.statements.map((s: any) => <td key={s.period} className="r num">{num(s.values[k], 1)}</td>)}</tr>
                  ))}<tr><td>quality</td>{d.statements.map((s: any) => <td key={s.period} className="r"><span className={`pill${s.quality === "ok" ? "" : " warn"}`}>{s.quality}</span></td>)}</tr></tbody>
                </table></div>
              )}
            </section>
            <section className="panel c5">
              <PanelHead label="05" title="Debt structure" />
              <table className="t compact"><thead><tr><th>Our facility</th><th>Maturity</th><th className="r">Drawn</th><th className="r">Commitment</th></tr></thead>
                <tbody>{d.facilities.map((f: any) => <tr key={f.facility_ref}><td>{f.facility_ref}<span className="sub">{f.type} · {f.seniority}</span></td><td className="num">{f.maturity}</td><td className="r num">{money(f.drawn)}</td><td className="r num">{money(f.commitment)}</td></tr>)}
                  {!d.facilities.length && <tr><td colSpan={4} className="muted">No direct facilities.</td></tr>}</tbody></table>
              {d.debt_schedule.lines.length > 0 && <>
                <p className="panel-note" style={{ marginTop: 12 }}>Borrower's own debt schedule ({periodLabel(d.debt_schedule.period)}), total {money(d.debt_schedule.total)}:</p>
                <table className="t compact"><tbody>{d.debt_schedule.lines.map((l: any, i: number) => <tr key={i}><td>{l.instrument}<span className="sub">{l.lender_or_agent} · {l.borrower_entity}</span></td><td className="r num">{money(l.outstanding)}</td></tr>)}</tbody></table>
              </>}
            </section>
            <section className="panel c12">
              <PanelHead label="06" title="Calculation traces" tools={<span className="muted" style={{ fontSize: 11 }}>each ratio recomputed from the received package and compared with the stored value</span>} />
              {d.traces.length === 0 ? <p className="panel-note">Traces are available for figures computed from borrower packages.</p> : (
                <div className="tablewrap"><table className="t compact">
                  <thead><tr><th>Metric</th><th>Formula</th><th>Inputs (period: value)</th><th className="r">Recomputed</th><th className="r">Stored</th><th>Check</th></tr></thead>
                  <tbody>{d.traces.map((t: any) => (
                    <tr key={t.key}><td className="name">{t.label}</td><td className="muted" style={{ maxWidth: 260 }}>{t.formula}</td>
                      <td className="num" style={{ fontSize: 11, maxWidth: 360 }}>{t.inputs.slice(0, 10).map((x: any) => `${x.item} ${periodLabel(x.period)}: ${num(x.value, 1)}`).join(" · ")}{t.inputs.length > 10 ? " …" : ""}</td>
                      <td className="r num">{fmt(t.unit, t.value)}</td><td className="r num">{fmt(t.unit, t.stored)}</td>
                      <td>{t.reproduced === true ? <span className="check ok">✓ reproduced</span> : t.reproduced === false ? <span className="check bad">✗ differs</span> : <span className="muted">—</span>}</td></tr>
                  ))}</tbody>
                </table></div>
              )}
            </section>
          </div>
        </>
      )}
    </div>
  );
}
