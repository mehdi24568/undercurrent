import { useQuery } from "@tanstack/react-query";
import { useNavigate } from "react-router-dom";
import { api } from "../api";
import { BarList, EXPOSURE_TONES, LineChart, LossChart, StackedColumns } from "../components/charts";
import { ErrorBox, Fig, Loading, PanelHead, RiskDot, SECTOR_SHORT, Sev } from "../components/ui";
import { BUCKET_LABELS, money, pct, pdPct, periodEnd, periodLabel } from "../lib/format";
import { useMeta } from "../components/Shell";

function HeatMatrix({ rows, onPick }: { rows: { sector: string; label: string; values: number[]; total: number }[]; onPick: (s: string) => void }) {
  const max = Math.max(1, ...rows.flatMap((r) => r.values));
  const step = (v: number) => (v <= 0 ? -1 : Math.min(7, Math.floor((Math.sqrt(v / max)) * 7.999)));
  return (
    <div className="tablewrap">
      <table className="t heat" aria-label="Exposure by sector and PD band (USD m)">
        <thead><tr><th>Sector</th>{BUCKET_LABELS.map((b, i) => <th key={b} className="r"><span className="row" style={{ justifyContent: "flex-end", gap: 5 }}><span className="riskdot" style={{ background: `var(--risk-${i})` }} />{b}</span></th>)}<th className="r">Total</th></tr></thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.sector} className="click" onClick={() => onPick(r.sector)}>
              <td className="name" style={{ whiteSpace: "nowrap" }}>{r.label}</td>
              {r.values.map((v, i) => {
                const s = step(v);
                return <td key={i} className="cell"><div style={{ background: s < 0 ? "transparent" : `var(--seq-${s})`, color: s >= 6 ? "var(--on-seq)" : s === 5 ? "#fff" : "var(--ink)" }}>{v > 0 ? v.toFixed(0) : "·"}</div></td>;
              })}
              <td className="r num">{money(r.total)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="panel-note">Cell shade: our total exposure (direct + look-through), one-hue scale. Columns: 12-month PD band. Click a sector to filter the signal queue.</p>
    </div>
  );
}

export function Book() {
  const nav = useNavigate();
  const meta = useMeta();
  const q = useQuery({ queryKey: ["portfolio"], queryFn: () => api.get("/api/portfolio/summary") });
  if (q.isError) return <div className="page"><ErrorBox error={q.error} retry={() => q.refetch()} /></div>;
  const d = q.data;
  const s = d?.summary;
  const mc = d?.portfolio_mc;
  const large = (d?.large_exposures || []).filter((g: any) => g.pct_tier1 >= 0.05).slice(0, 10);
  const hiddenLarge = (d?.large_exposures || []).filter((g: any) => g.hidden_by_direct_view).length;
  const nLarge = (d?.large_exposures || []).filter((g: any) => g.pct_tier1 >= 0.1).length;
  const crit = Object.values(d?.signal_families || {}).reduce((a: number, f: any) => a + (f.critical || 0), 0) as number;
  return (
    <div className="page">
      <div className="page-head">
        <div>
          <div className="eyebrow"><span className="dot" />The book · {meta.data?.our_lender} · as of {meta.data ? periodEnd(meta.data.as_of) : "…"}</div>
          <h1 className="page-title">What we are exposed to, <em>directly and through the funds we finance</em></h1>
          <p className="lede">Every loan, bond, guarantee, derivative, fund position and token is linked to a company, then companies that would fall together are added up and compared with Tier 1 capital.</p>
        </div>
        <div className="head-actions">
          <button className="btn" onClick={() => nav("/network")}>Open the network</button>
          <button className="btn primary" onClick={() => nav("/signals")}>Review signal queue</button>
        </div>
      </div>
      {!d ? <Loading lines={6} /> : (
        <>
          <div className="strip s4">
            <Fig label="Exposure to companies" value={<>{money(s.total_ead)}</>} sub={`${s.obligors} groups · whole book ${money(s.book_total_ead)}`} hint={`The whole book also holds ${money(s.book_total_ead - s.total_ead)} that is not linked to a company: names waiting for review, sovereign and other issuers.`} />
            <Fig label="Direct" value={money(s.direct_ead)} sub={`${s.direct_obligors} companies · loans, bonds, guarantees, derivatives`} />
            <Fig label="Look-through" value={money(s.lt_ead)} sub={`${pct(s.lt_ead / s.total_ead, 0)} of total · ${s.funds_financed} funds`} hint="Back-leverage EAD allocated to each fund's underlying borrowers pro rata to par" />
            <Fig label="Exposed both ways" value={s.overlap_obligors} sub="direct and via funds" />
            <Fig label="12-month EL" value={mc ? money(mc.with_contagion.el) : money(s.expected_loss_12m)} sub={`after fund cushions · pro-rata ${money(s.expected_loss_12m)}`}
              hint={`Simulated expected loss with fund equity cushions absorbing first losses. Pro-rata view (look-through allocated without cushion): ${money(s.expected_loss_12m)}. EAD-weighted PD ${pdPct(s.ewpd)}.`} />
            <Fig label="ES 99% (sim.)" value={mc ? money(mc.with_contagion.es_99) : "—"} sub={mc ? <><span className="up">+{pct(mc.contagion_addon.es_99_pct, 0)}</span> from contagion</> : ""} hint="Expected shortfall at 99%, correlated-default Monte Carlo with supplier contagion" />
            <Fig label="Large exposures" value={nLarge} sub={`${hiddenLarge} visible only with look-through`} alert={hiddenLarge > 0} />
            <Fig label="Critical signals" value={crit} sub="across the book" alert={crit > 0} />
          </div>

          <div className="grid">
            <section className="panel c7">
              <PanelHead label="01" title="Where the risk sits" tools={<span className="muted tiny">USD m · total exposure</span>} />
              <HeatMatrix rows={d.sector_matrix} onPick={(sec) => nav(`/signals?sector=${sec}`)} />
            </section>
            <section className="panel c5">
              <PanelHead label="02" title="Connected groups against large-exposure limits" />
              <BarList rows={large.map((g: any) => ({ key: String(g.lead_group_id), a: g.direct_ead / s.tier1_capital, b: g.lt_ead / s.tier1_capital,
                label: <span>{g.hidden_by_direct_view && <span className="sev critical" style={{ marginRight: 6 }}><i /></span>}{g.name.replace(" (connected group)", "")}{g.members.length > 1 && <span className="muted"> +{g.members.length - 1}</span>}</span>,
                onClick: () => nav(`/obligor/${g.lead_group_id}`) }))}
                aLabel="Direct" bLabel="Look-through" tones={EXPOSURE_TONES} format={(v) => pct(v, 1)} refs={[{ v: 0.1, label: "10% large exposure" }, { v: 0.25, label: "25% limit" }]} max={0.27} />
              <p className="panel-note"><span className="sev critical"><i />Hidden</span> exceeds the 10% threshold only once look-through and connected counterparties are counted. Tier 1 capital (synthetic) {money(s.tier1_capital)}.</p>
            </section>

            <section className="panel c7">
              <PanelHead label="03" title="Simulated 12-month credit loss" tools={mc && <span className="muted tiny">{mc.params?.n_sims?.toLocaleString()} scenarios · ρ {mc.params?.rho} · κ {mc.params?.kappa}</span>} />
              {mc ? (
                <>
                  <LossChart a={mc.histogram_without} b={mc.histogram} aLabel="Independent of network" bLabel="With supplier contagion" format={(v) => money(v, 0)}
                    markers={[{ v: mc.with_contagion.el, label: "EL" }, { v: mc.with_contagion.var_99, label: "VaR 99" }, { v: mc.with_contagion.es_99, label: "ES 99" }]} />
                  <div className="strip" style={{ marginTop: 10, marginBottom: 0 }}>
                    <Fig label="EL" value={money(mc.with_contagion.el)} sub={`vs ${money(mc.without_contagion.el)} without contagion`} />
                    <Fig label="VaR 99%" value={money(mc.with_contagion.var_99)} sub={`vs ${money(mc.without_contagion.var_99)}`} />
                    <Fig label="ES 99%" value={money(mc.with_contagion.es_99)} sub={`vs ${money(mc.without_contagion.es_99)}`} />
                    <Fig label="Defaults / yr" value={mc.with_contagion.mean_defaults.toFixed(1)} sub={`vs ${mc.without_contagion.mean_defaults.toFixed(1)}`} />
                  </div>
                </>
              ) : <Loading />}
            </section>
            <section className="panel c5">
              <PanelHead label="04" title="Exposure by 12-month PD band" />
              <StackedColumns data={d.risk_distribution.map((r: any) => ({ x: r.bucket, a: r.direct_ead, b: r.lt_ead }))} aLabel="Direct" bLabel="Look-through" tones={EXPOSURE_TONES} format={money} />
              <p className="panel-note">{d.risk_distribution.map((r: any) => `${r.bucket}: ${r.obligors}`).join(" · ")} obligors</p>
            </section>

            <section className="panel c7">
              <PanelHead label="05" title="Review first" tools={<button className="btn sm ghost" onClick={() => nav("/signals")}>Full queue →</button>} />
              <div className="tablewrap">
                <table className="t">
                  <thead><tr><th>#</th><th>Obligor</th><th className="r">Priority</th><th className="r">PD 12m</th><th className="r">Exposure</th><th>Signals</th></tr></thead>
                  <tbody>
                    {d.queue_preview.map((r: any) => (
                      <tr key={r.group_id} className="click" onClick={() => nav(`/obligor/${r.group_id}`)}>
                        <td className="num muted">{r.rank}</td>
                        <td><span className="name">{r.name}</span><span className="sub">{SECTOR_SHORT[r.sector] || r.sector} · {r.country}{r.sponsor ? ` · ${r.sponsor}` : ""}</span></td>
                        <td className="r num">{r.priority.toFixed(0)}</td>
                        <td className="r"><span className="pdcell"><RiskDot pd={r.pd_12m} /><span className="num">{pdPct(r.pd_12m)}</span></span></td>
                        <td className="r num">{money(r.total_ead)}<span className="sub">{r.direct_ead > 0 ? `${money(r.direct_ead)} direct` : "look-through only"}</span></td>
                        <td><span className="row" style={{ gap: 10 }}>{r.critical > 0 && <Sev s="critical" label={`${r.critical}`} />}{r.high > 0 && <Sev s="high" label={`${r.high}`} />}<span className="muted tiny">{r.families.slice(0, 3).join(" · ").replace(/_/g, " ")}</span></span></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </section>
            <section className="panel c5">
              <PanelHead label="06" title="Book over time" />
              <StackedColumns data={d.trend.map((t: any) => ({ x: t.period, a: t.direct_ead, b: t.lt_ead }))} aLabel="Direct" bLabel="Look-through" tones={EXPOSURE_TONES} format={money} xFormat={periodLabel} height={150} />
              <LineChart height={120} series={[{ key: "ewpd", label: "EAD-weighted 12-month PD", color: "var(--s1)", points: d.trend.map((t: any) => ({ x: t.period, y: t.ewpd })) }]} yFormat={(v) => pct(v, 1)} xFormat={periodLabel} title="EAD-weighted PD over time" />
              <p className="panel-note">Historical PDs are re-scored with the current model (in-sample before 2025).</p>
            </section>

            <section className="panel c6">
              <PanelHead label="07" title="Sponsor concentration" />
              <BarList rows={d.concentrations.sponsor.slice(0, 10).map((r: any) => ({ key: r.key, label: <span>{r.label} <span className="muted tiny">· {r.obligors}</span></span>, a: r.direct_ead, b: r.lt_ead }))}
                aLabel="Direct" bLabel="Look-through" tones={EXPOSURE_TONES} format={(v) => money(v, 0)} />
            </section>
            <section className="panel c6">
              <PanelHead label="08" title="Funds we finance (back-leverage)" />
              <div className="tablewrap">
                <table className="t">
                  <thead><tr><th>Fund</th><th className="r">Pool par</th><th className="r">Obligors</th><th className="r">Our facility</th><th className="r">Advance</th><th className="r">Equity cushion</th></tr></thead>
                  <tbody>
                    {d.funds.map((f: any) => (
                      <tr key={f.fund_entity_id}>
                        <td><span className="name">{f.name}</span><span className="sub">{f.manager}</span></td>
                        <td className="r num">{money(f.pool_par)}</td>
                        <td className="r num">{f.obligors}</td>
                        <td className="r num">{money(f.bl_drawn)}<span className="sub">{pct(f.bank_share, 0)} of senior</span></td>
                        <td className="r num">{pct(f.advance_rate, 1)}</td>
                        <td className="r num">{money(f.equity_cushion)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
              <p className="panel-note">Our loss on a fund facility begins only after pool losses exhaust the fund's equity cushion; the simulation models this tranche explicitly.</p>
            </section>
          </div>
        </>
      )}
    </div>
  );
}
