import { useMutation, useQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { DriverBars, EXPOSURE_TONES, LineChart, StackedColumns, type Series } from "../components/charts";
import { DepthChart } from "../components/DepthChart";
import { MeasureTable, TraceTables } from "../components/ExposureTrace";
import { LedgerLine } from "../components/LedgerLine";
import { SignalAnswers } from "../components/SignalAnswers";
import { Empty, ErrorBox, Fig, Loading, PanelHead, RiskDot, Sev } from "../components/ui";
import { FAMILY_LABELS, isNum, money, mult, num, pct, pdPct, periodLabel, signed, stamp } from "../lib/format";
import { useOpenCase } from "../lib/useOpenCase";

const TABS = ["overview", "financials", "exposure", "network", "evidence"] as const;
type Tab = (typeof TABS)[number];

const ITEM_LABELS: Record<string, string> = {
  revenue: "Revenue", cogs: "Cost of goods sold", gross_profit: "Gross profit", opex: "Operating expenses", ebitda: "EBITDA (reported)",
  ebitda_addbacks: "EBITDA add-backs", adjusted_ebitda: "Adjusted EBITDA", d_and_a: "D&A", ebit: "EBIT", interest_cash: "Cash interest",
  interest_pik: "PIK interest", tax: "Tax", net_income: "Net income", cash: "Cash", receivables: "Receivables", inventory: "Inventory",
  payables: "Payables", ppe: "PP&E", intangibles: "Intangibles", total_assets: "Total assets", total_debt: "Total debt",
  other_liabilities: "Other liabilities", equity: "Equity", capex: "Capex", operating_cash_flow: "Operating cash flow",
};

function series(f: any, key: string, label: string, color: string, dashed = false): Series {
  return { key, label, color, dashed, points: (f.ratios[key] || []).map((p: any) => ({ x: p.period, y: p.value })) };
}

export function Dossier() {
  const { id } = useParams();
  const gid = Number(id);
  const nav = useNavigate();
  const { can } = useAuth();
  const [sp, setSp] = useSearchParams();
  const tab: Tab = TABS.find((t) => t === sp.get("tab")) ?? "overview";
  const q = useQuery({ queryKey: ["group", gid], queryFn: () => api.get(`/api/groups/${gid}`) });
  const openCase = useOpenCase();
  if (q.isError) return <div className="page"><ErrorBox error={q.error} retry={() => q.refetch()} /></div>;
  const d = q.data;
  if (!d) return <div className="page"><Loading lines={8} /></div>;
  const c = d.card;
  const m = d.model;
  const L = d.latest;
  const cg = d.connected_group;
  const crit = d.signals.filter((s: any) => s.severity === "critical").length;
  const openC = d.cases.find((x: any) => !["approved", "closed"].includes(x.status));
  const setTab = (t: Tab) => { const n = new URLSearchParams(sp); n.set("tab", t); setSp(n, { replace: true }); };
  return (
    <div className="page">
      <div className="dossier-head">
        <div className="eyebrow"><Link to="/feed" className="muted">Alerts</Link> / Obligor group · {d.data_basis === "borrower package" ? "direct borrower" : "look-through only"}{c.rank ? ` · queue rank ${c.rank}` : ""}</div>
        <div className="between">
          <h1 className="dossier-title">{c.name}</h1>
          <div className="head-actions">
            <Link className="btn" to={`/entities?node=G${gid}`}>Registry entry</Link>
            <button className="btn" onClick={() => setTab("network")}>Simulate default</button>
            {can("investigate") && <Link className="btn" to={`/investigations?subject=${gid}`}>Investigate</Link>}
            {openC ? <button className="btn primary" onClick={() => nav(`/cases/${openC.id}`)}>Open case #{openC.id}</button>
              : can("write_case") && <button className="btn primary" onClick={() => openCase.mutate(gid)} disabled={openCase.isPending}>Open decision case</button>}
          </div>
        </div>
        <div className="metaline">
          <span>{d.sector_name}</span><span>{d.country_name}</span>{c.sponsor && <span>Sponsor · {c.sponsor}</span>}
          <span className="mono tiny">{d.legal_entities.length} legal entities{d.obligor_ids.length ? ` · ${d.obligor_ids.join(", ")}` : ""}</span>
          {c.status === "default" && <Sev s="critical" label={`Defaulted ${periodLabel(c.default_period)}`} />}
          {crit > 0 && <Sev s="critical" label={`${crit} critical signal${crit > 1 ? "s" : ""}`} />}
          {d.info_basis?.reported_period && <span className={`pill${d.info_basis.reported_period < d.as_of ? " warn" : ""}`} title={`Information as received by ${stamp(d.info_basis.knowledge_date, false)}`}>
            figures from {periodLabel(d.info_basis.reported_period)}{d.info_basis.reported_at ? `, received ${stamp(d.info_basis.reported_at, false)}` : ""}</span>}
        </div>
      </div>
      <PendingNames gid={gid} />
      <div className="strip" style={{ marginTop: 14 }}>
        <Fig label={<><RiskDot pd={m?.pd_12m} />12-month PD</>} value={pdPct(m?.pd_12m)} sub={m?.pd_12m_4q_ago != null ? <>year ago {pdPct(m.pd_12m_4q_ago)} <span className={m.pd_12m > m.pd_12m_4q_ago ? "up" : "down"}>{signed((m.pd_12m - m.pd_12m_4q_ago) * 100, 1, "pp")}</span></> : "model unavailable"} alert={(m?.pd_12m || 0) >= 0.2} />
        <Fig label="Total exposure" value={money(d.exposure?.total_ead)} sub={d.exposure ? `${money(d.exposure.direct_ead)} direct · ${money(d.exposure.lt_ead)} look-through` : "not in book"} />
        <Fig label={cg && cg.members.length > 1 ? "Connected group / Tier 1" : "Exposure / Tier 1"} value={cg ? pct(cg.pct_tier1) : "—"} sub={cg && cg.members.length > 1 ? `${cg.members.length} groups · direct-only ${pct(cg.direct_pct_tier1)}` : "single group"} alert={cg?.hidden_by_direct_view} />
        <Fig label="Net leverage" value={mult(L.lev_adj)} sub={isNum(L.lev_rep) ? `${mult(L.lev_rep)} on reported EBITDA` : "fund-reported"} />
        <Fig label="Covenant headroom" value={isNum(L.headroom_min) ? pct(L.headroom_min, 0) : "—"} sub={isNum(L.headroom_reported) ? `${pct(L.headroom_reported, 0)} without add-backs` : "not tested"} alert={isNum(L.headroom_reported) && L.headroom_reported < 0} />
        <Fig label="Lowest fund mark" value={isNum(L.mark_min) ? num(L.mark_min) : "—"} sub={isNum(L.mark_dispersion) ? `${num(L.mark_dispersion)} pts dispersion` : ""} />
      </div>
      <div className="tabs" role="tablist">
        {TABS.map((t) => <button key={t} role="tab" aria-selected={tab === t} className={tab === t ? "on" : ""} onClick={() => setTab(t)}>{t[0].toUpperCase() + t.slice(1)}{t === "overview" && <span className="n">{d.signals.length}</span>}</button>)}
      </div>
      {tab === "overview" && <Overview d={d} onOpen={(g) => nav(`/obligor/${g}`)} />}
      {tab === "financials" && <Financials gid={gid} />}
      {tab === "exposure" && <Exposure d={d} gid={gid} />}
      {tab === "network" && <NetworkTab gid={gid} d={d} />}
      {tab === "evidence" && <EvidenceTab d={d} />}
    </div>
  );
}

function Overview({ d, onOpen }: { d: any; onOpen: (g: number) => void }) {
  const m = d.model;
  const [why, setWhy] = useState<string | null>(null);
  const byFam = useMemo(() => {
    const g: Record<string, any[]> = {};
    for (const s of d.signals) (g[s.family] ||= []).push(s);
    return Object.entries(g).sort((a, b) => Math.min(...a[1].map((s: any) => ["critical", "high", "watch"].indexOf(s.severity))) - Math.min(...b[1].map((s: any) => ["critical", "high", "watch"].indexOf(s.severity))));
  }, [d.signals]);
  const rec = d.reconciliation;
  return (
    <div className="grid">
      <section className="panel c7">
        <PanelHead label="01" title="Active signals" tools={<span className="muted tiny">{d.signals.length} rules firing · as of {periodLabel(d.as_of)}</span>} />
        {!d.signals.length ? <Empty title="No active signals">{m ? "No early-warning rule is met this quarter." : "There are no financial reports for this company, so most early-warning rules could not be tested."}</Empty> : byFam.map(([fam, sigs]) => (
          <div key={fam} className="mt8">
            <div className="eyebrow" style={{ margin: "10px 0 2px" }}>{FAMILY_LABELS[fam] || fam}</div>
            <ul className="siglist">
              {sigs.map((s: any) => (
                <li key={s.code}>
                  <div><Sev s={s.severity} /><div className="t3">since {periodLabel(s.since)}</div></div>
                  <div><button className="linkbtn t1" aria-expanded={why === s.code} onClick={() => setWhy(why === s.code ? null : s.code)}>{s.title}</button>
                    {why === s.code ? <SignalAnswers s={s} gid={d.card.group_id} who={d.card.name} ead={d.exposure?.total_ead} /> : <><div className="t2">{s.detail}</div>
                      {s.evidence.length > 0 && <div className="t3">{s.evidence.slice(0, 3).map((e: any) => e.label).join(" · ")}{s.evidence.length > 3 ? ` · +${s.evidence.length - 3}` : ""}</div>}</>}</div>
                </li>
              ))}
            </ul>
          </div>
        ))}
      </section>
      <section className="panel c5">
        <PanelHead label="02" title="Probability of default" tools={m && <span className="muted tiny mono">{m.version}</span>} />
        {!m ? <Empty title="Not scored">No borrower package or fund metrics this quarter.</Empty> : (
          <>
            <LineChart height={170} series={[{ key: "pd", label: "12-month PD", color: "var(--k-model)", points: d.pd_history.map((p: any) => ({ x: p.period, y: p.pd_12m })) }]} yFormat={(v) => pct(v, 0)} xFormat={periodLabel} refLines={[{ y: 0.05, label: "5% alert" }]} />
            <div className="eyebrow mt16">Term structure (cumulative)</div>
            <LineChart height={120} series={[{ key: "term", label: "Cumulative PD", color: "var(--k-model)", points: m.pd_term.map((v: number, i: number) => ({ x: `Q+${i + 1}`, y: v })) }]} yFormat={(v) => pct(v, 0)} />
            <p className="panel-note">An estimate from a discrete-time hazard model whose level was set on the 2025 quarters. Earlier points are re-scored with today's model. <Link to="/models">How accurate is it?</Link></p>
          </>
        )}
      </section>
      {m?.drivers?.length > 0 && (
        <section className="panel c7">
          <PanelHead label="03" title="What drives the estimate" />
          <DriverBars items={m.drivers.slice(0, 8).map((x: any) => (x.feature === "sector_code" ? { ...x, label: `Sector: ${d.sector_name}`, value: null } : x))} />
        </section>
      )}
      <section className="panel c5">
        <PanelHead label="04" title="Debt reconciliation" tools={d.debt_schedule.period && <span className="muted tiny">schedule {periodLabel(d.debt_schedule.period)}</span>} />
        {!d.debt_schedule.lines.length ? <Empty title="No debt schedule on file">Look-through-only obligor: reconciliation needs the borrower's instrument-level schedule.</Empty> : (
          <>
            <div className="tablewrap"><table className="t compact">
              <thead><tr><th>Borrower schedule</th><th>Lender / agent</th><th className="r">Outstanding</th></tr></thead>
              <tbody>{d.debt_schedule.lines.map((l: any, i: number) => <tr key={i}><td>{l.instrument}<span className="sub">{l.borrower_entity}</span></td><td className="small">{l.lender_or_agent}</td><td className="r num">{money(l.outstanding)}</td></tr>)}</tbody>
              <tfoot><tr><td colSpan={2}>Scheduled debt</td><td className="r num">{money(d.debt_schedule.lines.reduce((a: number, l: any) => a + l.outstanding, 0))}</td></tr></tfoot>
            </table></div>
            {rec?.unreported?.length > 0 && (
              <div className="callout mt16"><b>Observed elsewhere, missing from the schedule</b>
                <ul style={{ margin: "6px 0 0", paddingLeft: 16 }}>{rec.unreported.map((u: any) => <li key={u.holding_id}>{u.fund}: {u.instrument} to <b>{u.borrower}</b>, {money(u.amount)}</li>)}</ul></div>
            )}
            {rec?.unexplained?.length > 0 && (
              <div className="callout mt8"><b>Registry claims not explained by scheduled facilities</b>
                <ul style={{ margin: "6px 0 0", paddingLeft: 16 }}>{rec.unexplained.map((u: any) => <li key={u.claim_id}>{u.secured_party} on {u.debtor}: <i>{u.collateral}</i> <span className="mono tiny muted">{u.filing_no} · {u.filed_date}</span></li>)}</ul></div>
            )}
            <p className="panel-note">{rec ? "Whether these are debts the borrower left out is not established." : <><Sev s="good" label="No gap" /> Every outside record matches a line of the schedule.</>} <Link to={`/analysis/${d.card.group_id}#reconciliation`}>All five checks</Link></p>
          </>
        )}
      </section>
      <section className="panel c6">
        <PanelHead label="05" title="Who depends on whom" />
        <div className="tablewrap">
          <table className="t compact">
            <thead><tr><th>Counterparty</th><th>Relation</th><th className="r">Revenue share</th><th className="r">PD</th><th className="r">Our exposure</th></tr></thead>
            <tbody>
              {[...d.customers.map((x: any) => ({ ...x, rel: "Key customer" })), ...d.suppliers.map((x: any) => ({ ...x, rel: "Supplier to this group" }))].map((x: any, i: number) => (
                <tr key={i} className="click" onClick={() => onOpen(x.group_id)}>
                  <td className="name">{x.name}<span className="sub">{x.sector_name}</span></td><td className="small">{x.rel}</td>
                  <td className="r num">{pct(x.share, 0)}</td><td className="r"><span className="pdcell"><RiskDot pd={x.pd_12m} /><span className="num">{pdPct(x.pd_12m)}</span></span></td><td className="r num">{x.total_ead ? money(x.total_ead) : <span className="muted">—</span>}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {!d.customers.length && !d.suppliers.length && <Empty title="No trade dependencies recorded" />}
        </div>
        <p className="panel-note">Revenue shares are third-party estimates (supply-chain dataset), not borrower-confirmed.</p>
      </section>
      <section className="panel c6">
        <PanelHead label="06" title="Recent events" />
        <ul className="siglist">
          {d.events.slice(-8).reverse().map((e: any) => (
            <li key={e.id}><div className="mono tiny muted">{e.date}</div><div><div className="t1">{e.type.replace(/_/g, " ")}</div><div className="t2">{e.description}</div><div className="t3">{e.source}</div></div></li>
          ))}
          {!d.events.length && <li><span /><span className="muted">No events recorded.</span></li>}
        </ul>
      </section>
    </div>
  );
}

function Financials({ gid }: { gid: number }) {
  const q = useQuery({ queryKey: ["fin", gid], queryFn: () => api.get(`/api/groups/${gid}/financials`) });
  if (q.isError) return <ErrorBox error={q.error} />;
  const f = q.data;
  if (!f) return <Loading lines={8} />;
  const hasStmt = f.periods.length > 0;
  const recent = f.periods.slice(-8);
  const idx = recent.map((p: string) => f.periods.indexOf(p));
  const markSeries: Series[] = Object.entries(f.marks).slice(0, 4).map(([k, pts]: [string, any], i) => ({ key: k, label: k, color: ["var(--s1)", "var(--s2)", "var(--base)", "var(--muted)"][i], dashed: i >= 2, points: pts.map((p: any) => ({ x: p.period, y: p.mark })) }));
  const directPts = (f.ratios.direct_ead || []) as any[];
  const ltMap = new Map((f.ratios.lt_ead || []).map((p: any) => [p.period, p.value]));
  return (
    <div className="grid">
      {hasStmt ? <>
        <section className="panel c6"><PanelHead title="Net leverage vs covenant" /><LineChart series={[series(f, "lev_adj", "Adjusted EBITDA basis", "var(--s1)"), series(f, "lev_rep", "Reported EBITDA basis", "var(--s2)"), series(f, "cov_max_lev", "Covenant maximum", "var(--ink-2)", true)]} yFormat={(v) => `${v.toFixed(1)}x`} xFormat={periodLabel} /></section>
        <section className="panel c6"><PanelHead title="Covenant headroom" /><LineChart series={[series(f, "headroom_min", "Credit-agreement basis", "var(--s1)"), series(f, "headroom_reported", "If add-backs disallowed", "var(--s2)")]} yFormat={(v) => pct(v, 0)} xFormat={periodLabel} refLines={[{ y: 0, label: "breach" }]} /></section>
        <section className="panel c4"><PanelHead title="Interest cover" /><LineChart height={150} series={[series(f, "icr", "Adjusted", "var(--s1)"), series(f, "icr_rep", "Reported", "var(--s2)")]} yFormat={(v) => `${v.toFixed(1)}x`} xFormat={periodLabel} /></section>
        <section className="panel c4"><PanelHead title="Earnings quality" /><LineChart height={150} series={[series(f, "addback_share", "Add-backs / adj. EBITDA", "var(--s1)"), series(f, "ocf_conversion", "OCF / EBITDA", "var(--s2)")]} yFormat={(v) => pct(v, 0)} xFormat={periodLabel} /></section>
        <section className="panel c4"><PanelHead title="Days sales outstanding" /><LineChart height={150} series={[series(f, "dso", "DSO", "var(--s1)")]} yFormat={(v) => v.toFixed(0)} xFormat={periodLabel} /></section>
      </> : <section className="panel c12"><div className="callout info">No borrower reporting package: this obligor is visible only through financed funds' look-through reports. Metrics below are fund-reported.</div></section>}
      {markSeries.length > 0 && <section className="panel c6"><PanelHead title="Fund marks on our look-through positions" /><LineChart series={markSeries} yFormat={(v) => v.toFixed(0)} xFormat={periodLabel} /></section>}
      <section className="panel c6"><PanelHead title="Our exposure over time" />
        <StackedColumns data={directPts.slice(-12).map((p: any) => ({ x: p.period, a: p.value || 0, b: (ltMap.get(p.period) as number) || 0 }))} aLabel="Direct" bLabel="Look-through" tones={EXPOSURE_TONES} format={money} xFormat={periodLabel} />
      </section>
      {hasStmt && (
        <section className="panel c12">
          <PanelHead title="Spread financials" tools={<span className="muted tiny">USD m · last 8 quarters · source: borrower packages</span>} />
          <div className="tablewrap">
            <table className="t compact">
              <thead><tr><th>Line item</th>{recent.map((p: string, i: number) => <th key={p} className="r">{periodLabel(p)}{f.quality[idx[i]] !== "ok" && <span title={`Data quality: ${f.quality[idx[i]]}`}> ⚠</span>}</th>)}</tr></thead>
              <tbody>{f.items.map((it: string) => <tr key={it}><td className={["revenue", "ebitda", "adjusted_ebitda", "total_debt", "cash"].includes(it) ? "name" : ""}>{ITEM_LABELS[it] || it}</td>{idx.map((j: number) => <td key={j} className="r num">{num(f.table[it][j])}</td>)}</tr>)}</tbody>
            </table>
          </div>
          {f.latest_mapping && (
            <details className="mt8">
              <summary className="small">How the latest package ({periodLabel(f.latest_mapping.period)}, reported in {f.latest_mapping.unit}) was mapped</summary>
              <div className="tablewrap"><table className="t compact mt8"><thead><tr><th>Borrower label</th><th>Canonical item</th><th>Method</th><th className="r">Confidence</th></tr></thead>
                <tbody>{f.latest_mapping.items.map((mm: any, i: number) => <tr key={i}><td>{mm.label}</td><td>{ITEM_LABELS[mm.item] || <span className="sev high"><i />unmapped</span>}</td><td className="mono tiny">{mm.method}</td><td className="r num">{pct(mm.confidence, 0)}</td></tr>)}</tbody></table></div>
            </details>
          )}
        </section>
      )}
    </div>
  );
}

function Exposure({ d, gid }: { d: any; gid: number }) {
  const [line, setLine] = useState<string | null>(null);
  const q = useQuery({ queryKey: ["trace", gid], queryFn: () => api.get(`/api/groups/${gid}/exposure-trace`) });
  const cg = d.connected_group;
  return (
    <div className="grid">
      <section className="panel c8">
        <PanelHead title="Every record behind the exposure" tools={<Link className="btn sm" to={`/exposure?group_id=${gid}`}>Open in the ledger</Link>} />
        {q.isError ? <ErrorBox error={q.error} retry={() => q.refetch()} /> : !q.data ? <Loading lines={6} /> : !q.data.lines.length ? <Empty title="No exposure at this date" /> : <TraceTables t={q.data} onOpen={setLine} />}
      </section>
      <section className="panel c4">
        <PanelHead title="Measures" />
        {q.data ? <MeasureTable m={q.data.measures} /> : <Loading lines={5} />}
        <p className="panel-note">Amounts through funds share out what we lend to each fund across its loans. A default there reaches us only after the fund's own equity is used up, so the amount is where the money is, not what we would lose.</p>
        {d.exposure?.lex_ead > d.exposure?.total_ead && <p className="panel-note">A stricter reading, used for limits, asks how much this one company could cost us if every other loan in the funds were repaid: {money(d.exposure.lex_ead)}. Such amounts overlap between companies, so they are never added up.</p>}
      </section>
      <section className="panel c12">
        <PanelHead title="Loan terms" tools={<span className="muted tiny">loan system, {periodLabel(d.as_of)}</span>} />
        {!d.facilities.length ? <Empty title="No direct loans">Exposure arises only through funds we finance.</Empty> : (
          <div className="tablewrap"><table className="t">
            <thead><tr><th>Facility</th><th>Borrower</th><th className="r">Commitment</th><th className="r">Drawn</th><th className="r">Margin</th><th>Maturity</th><th>Covenants</th><th className="r">Grade</th></tr></thead>
            <tbody>{d.facilities.map((f: any) => (
              <tr key={f.facility_id}>
                <td><span className="name">{f.type}</span><span className="sub mono">{f.ref} · {f.seniority} · {f.collateral}</span></td>
                <td className="small">{f.borrower}</td><td className="r num">{money(f.commitment)}</td><td className="r num">{money(f.drawn)}</td>
                <td className="r num">{f.spread_bps}bp</td><td className="num">{f.maturity}</td>
                <td className="small mono">{f.covenants?.max_net_leverage ? `≤${f.covenants.max_net_leverage}x lev${f.covenants.min_interest_cover ? ` · ≥${f.covenants.min_interest_cover}x cover` : ""}` : "—"}</td>
                <td className="r num">{f.internal_grade ?? "—"}</td>
              </tr>))}</tbody>
          </table></div>
        )}
        {d.facilities.some((f: any) => f.syndicate?.length) && <p className="panel-note">Co-lenders: {Array.from(new Set(d.facilities.flatMap((f: any) => f.syndicate.map((s: any) => s.name)))).join(", ")}</p>}
      </section>
      {cg && cg.members.length > 1 && (
        <section className="panel c12">
          <PanelHead title="Connected group" tools={<span className="muted tiny">{pct(cg.pct_tier1)} of Tier 1 · {cg.status.replace("_", " ")}</span>} />
          <p className="small ink2">One member depends on the other for at least half of its revenue, so trouble at one is likely to reach the other. Their exposures count together against concentration limits. Revenue shares are vendor estimates.</p>
          <ul className="siglist">{cg.links.map((l: any, i: number) => <li key={i}><div className="mono tiny">{pct(l.share, 0)} revenue</div><div><Link to={`/obligor/${l.supplier}`}><b>{l.supplier_name}</b></Link> supplies <Link to={`/obligor/${l.customer}`}><b>{l.customer_name}</b></Link></div></li>)}</ul>
        </section>
      )}
      {line && <LedgerLine id={line} onClose={() => setLine(null)} />}
    </div>
  );
}

function NetworkTab({ gid, d }: { gid: number; d: any }) {
  const nav = useNavigate();
  const g = useQuery({ queryKey: ["ego", gid], queryFn: () => api.get(`/api/groups/${gid}/network`) });
  const [sev, setSev] = useState(1);
  const [kappa, setKappa] = useState(0.6);
  const sim = useMutation({ mutationFn: () => api.post("/api/network/contagion", { group_ids: [gid], severity: sev, kappa }) });
  const stress = useMemo(() => {
    const s: Record<number, number> = {};
    if (sim.data) { s[gid] = sev; for (const a of sim.data.affected) s[a.group_id] = a.stress; }
    return s;
  }, [sim.data, gid, sev]);
  return (
    <div className="grid">
      <section className="panel c8">
        <PanelHead title="Relationship depth chart" tools={<span className="muted tiny">click a node to open it</span>} />
        {!g.data ? <Loading lines={10} /> : <DepthChart center={g.data.center} nodes={g.data.nodes} edges={g.data.edges} stress={sim.data ? stress : undefined} onOpen={(n) => n.group_id != null && nav(`/obligor/${n.group_id}?tab=network`)} />}
      </section>
      <section className="panel c4">
        <PanelHead title="Simulate default" />
        <p className="small ink2">Propagates impairment of <b>{d.card.name}</b> to suppliers in proportion to their revenue dependence (DebtRank). Stress is an impairment index, not a probability.</p>
        <label className="field mt8">Severity · {sev.toFixed(2)}<input type="range" min={0.1} max={1} step={0.05} value={sev} onChange={(e) => setSev(Number(e.target.value))} /></label>
        <label className="field mt8">Transmission κ · {kappa.toFixed(2)}<input type="range" min={0} max={1} step={0.05} value={kappa} onChange={(e) => setKappa(Number(e.target.value))} /></label>
        <button className="btn accent mt16" onClick={() => sim.mutate()} disabled={sim.isPending}>{sim.isPending ? "Propagating…" : "Run contagion"}</button>
        {sim.data && (
          <div className="mt16">
            <div className="strip" style={{ marginBottom: 10 }}>
              <Fig label="Borrowers stressed" value={sim.data.affected_in_book} sub={`${sim.data.affected_count} incl. outside book`} />
              <Fig label="Exposure at stress" value={money(sim.data.contagion_exposure_at_stress)} sub={`+ ${money(sim.data.direct_loss_estimate)} on this obligor`} />
            </div>
            <div className="tablewrap"><table className="t compact">
              <thead><tr><th>Stressed borrower</th><th className="r">Round</th><th className="r">Stress</th><th className="r">EAD</th></tr></thead>
              <tbody>{sim.data.affected.slice(0, 12).map((a: any) => <tr key={a.group_id} className="click" onClick={() => nav(`/obligor/${a.group_id}`)}><td className="name">{a.name}<span className="sub">via {a.via_name}</span></td><td className="r num">{a.round}</td><td className="r num">{a.stress.toFixed(2)}</td><td className="r num">{a.in_book ? money(a.total_ead) : <span className="muted">—</span>}</td></tr>)}</tbody>
            </table></div>
            {sim.data.funds.length > 0 && <>
              <div className="eyebrow mt16">Fund equity cushions</div>
              <div className="tablewrap"><table className="t compact mt8"><tbody>{sim.data.funds.map((f: any) => <tr key={f.fund_entity_id}><td className="small">{f.fund}</td><td className="r num">{pct(f.cushion_used, 1)} used</td><td className="r num">{money(f.bank_loss)} to us</td></tr>)}</tbody></table></div>
            </>}
            <p className="panel-note">{sim.data.note}</p>
          </div>
        )}
      </section>
    </div>
  );
}

function EvidenceTab({ d }: { d: any }) {
  return (
    <div className="grid">
      <section className="panel c6">
        <PanelHead title="Legal entities" tools={<span className="muted tiny">corporate registry</span>} />
        <div className="tablewrap"><table className="t compact"><thead><tr><th>Entity</th><th>Type</th><th>Registration</th><th className="r">Owned</th></tr></thead>
          <tbody>{d.legal_entities.map((e: any) => <tr key={e.entity_id}><td className="name" style={{ paddingLeft: e.parent_id ? 22 : 8 }}>{e.parent_id ? "└ " : ""}{e.name} {e.legal_form}<span className="sub">{e.city}, {e.country}</span></td><td className="small">{e.kind === "spv" ? <span className="sev high"><i />SPV</span> : e.kind}</td><td className="mono tiny">{e.ref}</td><td className="r num">{e.ownership_pct ? `${e.ownership_pct}%` : "—"}</td></tr>)}</tbody></table></div>
      </section>
      <section className="panel c6">
        <PanelHead title="Collateral registry filings" />
        <div className="tablewrap"><table className="t compact"><thead><tr><th>Filing</th><th>Secured party</th><th>Collateral</th></tr></thead>
          <tbody>{d.claims.map((c: any) => <tr key={c.id}><td className="mono tiny">{c.filing_no}<span className="sub">{c.filed}</span></td><td className="small">{c.secured_party}<span className="sub">on {c.debtor}</span></td><td className="small">{c.collateral}</td></tr>)}</tbody></table></div>
      </section>
      <section className="panel c6">
        <PanelHead title="Credit events" />
        <div className="tablewrap"><table className="t compact"><thead><tr><th>Date</th><th>Event</th><th>Source</th></tr></thead>
          <tbody>{[...d.events].reverse().map((e: any) => <tr key={e.id}><td className="mono tiny">{e.date}</td><td className="small"><b>{e.type.replace(/_/g, " ")}</b> · {e.description}</td><td className="tiny muted">{e.source}</td></tr>)}</tbody></table></div>
        {!d.events.length && <Empty title="No events" />}
      </section>
      <section className="panel c6">
        <PanelHead title="Data quality" />
        {!d.data_issues.length ? <Empty title="No open data issues" /> : (
          <div className="tablewrap"><table className="t compact"><thead><tr><th>Period</th><th>Issue</th><th>Status</th></tr></thead>
            <tbody>{d.data_issues.map((i: any) => <tr key={i.id}><td className="mono tiny">{i.period}</td><td className="small"><Sev s={i.severity === "high" ? "high" : "watch"} label={i.type.replace(/_/g, " ")} /><span className="sub">{i.detail}</span></td><td className="tiny">{i.status.replace("_", " ")}</td></tr>)}</tbody></table></div>
        )}
      </section>
    </div>
  );
}

/** Exposure recorded under a name that may be this company but has not been confirmed. Without this, the totals above look complete when they are not. */
function PendingNames({ gid }: { gid: number }) {
  const q = useQuery({ queryKey: ["identity", gid], queryFn: () => api.get(`/api/groups/${gid}/identity`) });
  const names = (q.data?.pending || []) as any[];
  if (!names.length) return null;
  const total = names.reduce((a, n) => a + n.ead, 0);
  return (
    <div className="callout mt16" role="status">
      <b>{total > 0 ? `${money(total)} of exposure is not included below.` : "A name is waiting for review."}</b> {names.length > 1 ? `${names.length} reported names` : "A reported name"} may be this company: {names.map((n) => `“${n.raw_name}” (${pct(n.probability, 0)} match)`).join(", ")}. <Link className="ext" to="/data?tab=resolution">Review {names.length > 1 ? "the names" : "the name"}</Link>
    </div>
  );
}
