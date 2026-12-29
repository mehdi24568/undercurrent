import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { BarList, CalibrationChart, LineChart } from "../components/charts";
import { Empty, ErrorBox, Fig, Loading, PanelHead } from "../components/ui";
import { money, num, pct, periodLabel, titleCase } from "../lib/format";
import type { Waterfall } from "../types";

const NAMES: Record<string, string> = {
  hazard_gbm_full: "Hazard GBM, all features (champion)", gbm_full: "GBM, all features", gbm_financial: "GBM, financial features only",
  lr_full: "Logistic regression, all features", random_forest: "Random forest, all features", mlp_full: "Neural net (MLP), all features", lr_ratio_scorecard: "Ratio scorecard (6-ratio LR)",
  internal_grade_rule: "Bank internal grade (baseline)", covenant_rule: "Covenant-breach rule (baseline)",
};
const ORDER = ["hazard_gbm_full", "gbm_full", "gbm_financial", "lr_full", "random_forest", "mlp_full", "lr_ratio_scorecard", "internal_grade_rule", "covenant_rule"];

export function Models() {
  const q = useQuery({ queryKey: ["models"], queryFn: () => api.get("/api/models") });
  if (q.isError) return <div className="page"><ErrorBox error={q.error} /></div>;
  if (q.data?.outdated) return (
    <div className="page">
      <div className="page-head"><div><div className="eyebrow"><span className="dot" />Models and evidence</div><h1 className="page-title">The evaluation <em>needs to run again</em></h1></div></div>
      <Empty title="These results come from an earlier version">They were measured differently, so they are not shown as current. An administrator can press <Link to="/settings">Settings → Re-run analytics</Link>. It takes a minute or two.</Empty>
    </div>
  );
  const ev = q.data?.evaluation;
  const an = q.data?.anomaly?.evaluation;
  const champ = ev?.models?.hazard_gbm_full;
  const best = ev ? ORDER.filter((k) => ev.models[k]?.auc != null).sort((a, b) => ev.models[b].auc - ev.models[a].auc)[0] : null;
  const cal = ev?.calibration_summary?.hazard_gbm_full;
  const sp = ev?.splits;
  return (
    <div className="page">
      <div className="page-head">
        <div>
          <div className="eyebrow"><span className="dot" />Models and evidence · {ev?.version}</div>
          <h1 className="page-title">How good are the models, <em>and how do we know?</em></h1>
          <p className="lede">{sp ? <>Trained on quarters up to {periodLabel(sp.train[1])}, tuned and calibrated on {periodLabel(sp.validation[0])} to {periodLabel(sp.validation[1])}, then tested once on {periodLabel(sp.test[0])} to {periodLabel(sp.test[1])}. </> : null}All results are on <b>synthetic data</b>. They show how the method behaves on a known process and say nothing about real borrowers.</p>
        </div>
      </div>
      {!ev ? <Loading lines={8} /> : (
        <>
          <div className="strip">
            <Fig label="Test AUC (champion)" value={champ.auc.toFixed(3)} sub={`95% CI ${ev.bootstrap_ci.hazard_gbm_full.auc.map((x: number) => x.toFixed(2)).join("–")}`} />
            <Fig label="PR-AUC" value={champ.pr_auc.toFixed(3)} sub={`base rate ${pct(champ.base_rate, 1)}`} />
            <Fig label="Predicted against observed" value={`${pct(cal.mean_pd, 1)} / ${pct(cal.observed_rate, 1)}`} sub={`estimates ${cal.ratio.toFixed(2)} times too high`} alert={Math.abs(cal.ratio - 1) > 0.25} />
            <Fig label="Precision @20 / qtr" value={pct(ev.operational.hazard_gbm_full.precision_at_k.precision, 0)} sub={`recall ${pct(ev.operational.hazard_gbm_full.precision_at_k.recall, 0)}`} />
            <Fig label="Defaults flagged early" value={pct(ev.lead_time.hazard_pd_ge_5pct.detected_share, 0)} sub={`PD ≥ 5% · median ${ev.lead_time.hazard_pd_ge_5pct.median_lead_quarters}q ahead`} />
            <Fig label="Test defaults" value={ev.sizes.test_defaulting_groups} sub={`${ev.sizes.test.toLocaleString()} obligor-quarters`} />
          </div>
          {best && best !== "hazard_gbm_full" && (
            <div className="callout" style={{ marginBottom: 20 }}><b>The champion is not the best ranker on this test.</b> {NAMES[best]} scores an AUC of {ev.models[best].auc.toFixed(3)} against {champ.auc.toFixed(3)}. The hazard model is kept because it gives a PD for each of the next eight quarters, which the stress and dossier views use, and because switching on test results would spoil the test. The simpler model is the first candidate for the next validation.</div>
          )}
          <div className="grid">
            <section className="panel c12">
              <PanelHead label="01" title="Champion, challengers and simple baselines (test period)" />
              <div className="tablewrap">
                <table className="t">
                  <thead><tr><th>Model</th><th className="r">AUC</th><th className="r">95% CI</th><th className="r">PR-AUC</th><th className="r">Brier</th><th className="r">Log loss</th><th className="r">Mean PD / observed</th><th className="r">Precision, top 20</th><th className="r">Validation AUC</th></tr></thead>
                  <tbody>{ORDER.filter((k) => ev.models[k]).map((k) => {
                    const m = ev.models[k];
                    const ci = ev.bootstrap_ci[k]?.auc;
                    return (
                      <tr key={k} style={k === "hazard_gbm_full" ? { fontWeight: 600 } : undefined}>
                        <td>{NAMES[k] || k}{m.note && <span className="sub">{m.note}</span>}</td>
                        <td className="r num">{m.auc?.toFixed(3) ?? "—"}</td><td className="r num">{ci ? ci.map((x: number) => x.toFixed(2)).join("–") : "—"}</td>
                        <td className="r num">{m.pr_auc?.toFixed(3) ?? "—"}</td><td className="r num">{m.brier?.toFixed(4) ?? "—"}</td><td className="r num">{m.log_loss?.toFixed(4) ?? "—"}</td><td className="r num">{ev.calibration_summary[k] ? `${ev.calibration_summary[k].ratio.toFixed(2)}×` : "—"}</td>
                        <td className="r num">{ev.operational[k] ? pct(ev.operational[k].precision_at_k.precision, 0) : k === "covenant_rule" ? `${pct(m.precision, 0)}*` : "—"}</td>
                        <td className="r num">{m.val?.auc?.toFixed(3) ?? "—"}</td>
                      </tr>
                    );
                  })}</tbody>
                </table>
              </div>
              <p className="panel-note">CIs: cluster bootstrap over obligor groups (300 resamples). *Covenant rule: precision of a binary alert. Internal grade AUC uses bank-direct obligors only.</p>
            </section>
            <NetworkValue ev={ev} an={an} contagion={q.data.portfolio?.contagion_addon} />
            <Threshold ev={ev} />
            <section className="panel c5">
              <PanelHead label="04" title="Are the PD levels right?" />
              <CalibrationChart pts={ev.calibration.hazard_gbm_full} />
              <p className="panel-note">Tenths of the test rows by predicted PD. On average the model said {pct(cal.mean_pd, 1)} and {pct(cal.observed_rate, 1)} defaulted: the calibration quarters had more defaults than the test quarters. The slope is {cal.slope.toFixed(2)}, where 1 would be ideal. The model used on today's book was calibrated again on {sp ? `${periodLabel(sp.production_calibration[0])} to ${periodLabel(sp.production_calibration[1])}` : "later quarters"}; its accuracy cannot be known until those outcomes are in.</p>
            </section>
            <section className="panel c6">
              <PanelHead label="05" title="Stability: AUC by test quarter" />
              <LineChart height={170} series={[{ key: "auc", label: "AUC", color: "var(--s1)", points: Object.entries(ev.stability.auc_by_quarter).map(([p, v]: [string, any]) => ({ x: p, y: v.auc })) }]} yFormat={(v) => v.toFixed(2)} xFormat={periodLabel} yMin={0.5} yMax={1} />
              <p className="panel-note">PSI of score distribution, train vs test: {ev.stability.psi_train_vs_test.toFixed(3)} (under 0.1 is usually read as stable). Inputs move more than the score: {ev.stability.feature_drift.slice(0, 3).map((f: any) => f.label).join(", ")} drift most. {ev.stability.feature_drift_note}</p>
            </section>
            <section className="panel c6">
              <PanelHead label="06" title="Share of defaults flagged in advance" />
              <BarList rows={[
                { key: "h5", label: "Model PD ≥ 5%", a: ev.lead_time.hazard_pd_ge_5pct.detected_share, note: <span className="muted">median {ev.lead_time.hazard_pd_ge_5pct.median_lead_quarters}q ahead</span> },
                { key: "h10", label: "Model PD ≥ 10%", a: ev.lead_time.hazard_pd_ge_10pct.detected_share, note: <span className="muted">median {ev.lead_time.hazard_pd_ge_10pct.median_lead_quarters}q ahead</span> },
                { key: "ig", label: "Internal grade ≥ 8", a: ev.lead_time.internal_grade_8plus.detected_share },
                { key: "cv", label: "Covenant breach", a: ev.lead_time.covenant_breach_rule.detected_share },
              ]} aLabel="Defaults flagged within 8 quarters before default" format={(v) => pct(v, 0)} max={1} />
              <p className="panel-note">Alert burden at PD ≥ 5%: {pct(ev.operational.alert_burden.pd_ge_5pct.alert_rate, 0)} of obligor-quarters (~{ev.operational.alert_burden.pd_ge_5pct.alerts_per_quarter}/quarter), precision {pct(ev.operational.alert_burden.pd_ge_5pct.precision, 0)}.</p>
            </section>
            <section className="panel c6">
              <PanelHead label="07" title="What the model uses most" />
              <BarList rows={ev.importance.slice(0, 12).map((f: any) => ({ key: f.feature, label: f.label, a: f.gain_share }))} aLabel="Share of total split gain" format={(v) => pct(v, 1)} labelWidth={240} />
            </section>
            <section className="panel c6">
              <PanelHead label="08" title="Finding hidden debt (planted cases)" />
              {an ? (
                <div className="tablewrap"><table className="t compact">
                  <thead><tr><th>Detector</th><th className="r">AUC</th><th className="r">PR-AUC</th><th className="r">Recall @top 5%</th></tr></thead>
                  <tbody>{["isolation_forest", "robust_z_max", "reconciliation_rule", "combined"].filter((k) => an[k]).map((k) => <tr key={k}><td>{k.replace(/_/g, " ")}</td><td className="r num">{an[k].auc.toFixed(3)}</td><td className="r num">{an[k].pr_auc.toFixed(3)}</td><td className="r num">{pct(an[k].recall_top5pct, 0)}</td></tr>)}</tbody>
                </table></div>
              ) : <p className="small muted">Unavailable.</p>}
              {an?.group_detection && <p className="panel-note">{an.group_detection.detected} of {an.group_detection.groups} hidden-leverage borrowers detected; median {an.group_detection.median_quarters_after_start} quarters after the off-balance-sheet financing started.</p>}
              <div className="callout mt8"><b>Read as a functional test, not an accuracy estimate.</b> Near-perfect scores reflect the synthetic design: injected cases are deliberately strong, and the reconciliation rule observes the very claims the generator plants. Real off-balance-sheet structures often leave no trace in data a lender can see.</div>
            </section>
            {q.data.alert_backtest && <Alerts b={q.data.alert_backtest} />}
            {q.data.entity_resolution && <Matching er={q.data.entity_resolution} />}
            <section className="panel c12">
              <PanelHead label="11" title="Limitations" />
              <ul className="small ink2" style={{ columns: 2, columnGap: 40, margin: 0 }}>
                <li>Synthetic data: every result reflects the generator's assumptions. Real defaults are rarer, messier and partly unpredictable.</li>
                <li>Test window holds {ev.sizes.test_defaulting_groups} defaulting groups, so confidence intervals are wide.</li>
                <li>Validation outcome windows overlap the first test quarters (features never do); on the later quarters alone, from Q4 2024, AUC is {champ.gapped_test_2024Q4_on.auc.toFixed(3)}.</li>
                <li>Trade-dependency data is a single 2026 snapshot applied historically (relationships assumed stable).</li>
                <li>Historical PDs shown in dossiers are re-scored with the current model, so they are in-sample before 2025.</li>
                <li>{ev.default_definition}. Horizon: {ev.prediction_horizon}.</li>
                <li>Contagion weights (κ) and correlations are assumptions for scenario analysis, not estimates.</li>
                <li>Not a regulatory IRB model. Decision support only; decisions remain with credit officers.</li>
              </ul>
            </section>
          </div>
          <ModelIntegrity ev={ev} />
        </>
      )}
    </div>
  );
}

/** Where relationship data earns its place, and where it does not. Every figure comes from a stored run or from today's records. */
function NetworkValue({ ev, an, contagion }: { ev: any; an: any; contagion: any }) {
  const book = useQuery({ queryKey: ["waterfall", "book"], queryFn: () => api.get<Waterfall>("/api/exposure/waterfall") });
  const d = ev.bootstrap_ci.delta_auc_network;
  const s = ev.models.network_evidence_subset;
  const h = book.data?.headline;
  const crosses = d && d.ci[0] < 0 && d.ci[1] > 0;
  return (
    <section className="panel c12" id="network-value">
      <PanelHead label="02" title="Do relationships make the default model better?" />
      <p style={{ margin: "0 0 10px", maxWidth: "95ch" }}>{!d ? "This was not measured in the stored run." : crosses ? <><b>Not measurably.</b> The same model with and without network features ranks defaults about equally well, and the range of the difference includes zero. Relationship data is used for other work, shown below.</> : <><b>The difference is outside its error range on this test.</b> It was measured once, on synthetic data.</>}</p>
      <div className="tablewrap"><table className="t compact">
        <thead><tr><th>What relationships are used for</th><th>Measured result</th><th>What it supports</th></tr></thead>
        <tbody>
          {d && <tr><td><b>Ranking companies by default risk</b></td><td className="num">{d.mean >= 0 ? "+" : ""}{d.mean.toFixed(3)} AUC, 95% range {d.ci.map((x: number) => x.toFixed(3)).join(" to ")}</td><td className="small ink2">{crosses ? "No claim of better prediction." : "A small gain on this test only."}</td></tr>}
          {s?.gbm_full && <tr><td><b>The same, only where links exist</b><span className="sub">{num(s.rows, 0)} company-quarters, {s.positives} defaults</span></td><td className="num">AUC {s.gbm_full.auc.toFixed(3)} with, {s.gbm_financial.auc.toFixed(3)} without</td><td className="small ink2">No range was computed for this subset, so the gap is not evidence of a gain.</td></tr>}
          {h && <tr><td><b>Adding up exposure</b><span className="sub">arithmetic on records, no model</span></td><td className="num">{money(h.beyond_direct)} of {money(h.total)} lies beyond the direct view</td><td className="small ink2">Finds exposure that a list of our own loans misses. <Link className="ext" to="/connected">Show it</Link></td></tr>}
          {an?.group_detection && <tr><td><b>Finding debt outside the schedule</b><span className="sub">rule on filings and fund reports</span></td><td className="num">{an.group_detection.detected} of {an.group_detection.groups} planted cases found</td><td className="small ink2">Shows the rule works on cases planted for it. It says nothing about how often real ones can be found.</td></tr>}
          {contagion && <tr><td><b>Losses that spread between companies</b><span className="sub">simulation, transmission is an assumption</span></td><td className="num">{pct(contagion.es_99_pct)} more loss in the worst 1% of years</td><td className="small ink2">A size for the question “what if”. The strength of transmission is chosen, not estimated.</td></tr>}
        </tbody>
      </table></div>
      <p className="panel-note">Relationships also explain an alert: each one names the records and parties behind it. That helps a reader check it, but we have not measured by how much.</p>
    </section>
  );
}

const CUTS: Record<string, string> = { pd_ge_5pct: "PD ≥ 5%", pd_ge_10pct: "PD ≥ 10%", pd_ge_20pct: "PD ≥ 20%", top_decile: "Riskiest tenth" };

/** Confusion matrix at a chosen cut-off. */
function Threshold({ ev }: { ev: any }) {
  const [cut, setCut] = useState("pd_ge_5pct");
  const c = ev.operational.confusion[cut];
  return (
    <section className="panel c7">
      <PanelHead label="03" title="What a cut-off catches and misses" tools={<div className="seg">{Object.entries(CUTS).filter(([k]) => ev.operational.confusion[k]).map(([k, l]) => <button key={k} className={cut === k ? "on" : ""} aria-pressed={cut === k} onClick={() => setCut(k)}>{l}</button>)}</div>} />
      <div className="tablewrap"><table className="t compact" aria-label="Confusion matrix">
        <thead><tr><th>Test company-quarters</th><th className="r">Defaulted within a year</th><th className="r">Did not</th><th className="r">Total</th></tr></thead>
        <tbody>
          <tr><td className="name">Flagged</td><td className="r num">{num(c.tp, 0)}<span className="sub">caught</span></td><td className="r num">{num(c.fp, 0)}<span className="sub">false alarms</span></td><td className="r num">{num(c.tp + c.fp, 0)}</td></tr>
          <tr><td className="name">Not flagged</td><td className="r num">{num(c.fn, 0)}<span className="sub">missed</span></td><td className="r num">{num(c.tn, 0)}</td><td className="r num">{num(c.fn + c.tn, 0)}</td></tr>
        </tbody>
      </table></div>
      <div className="strip mt16" style={{ marginBottom: 8 }}>
        <Fig label="Precision" value={pct(c.precision)} sub="flagged and defaulted" /><Fig label="Recall" value={pct(c.recall)} sub="defaults flagged" /><Fig label="F1" value={c.f1.toFixed(2)} /><Fig label="False-positive rate" value={pct(c.false_positive_rate)} />
      </div>
      <p className="panel-note">{ev.operational.threshold_note}</p>
    </section>
  );
}

function Alerts({ b }: { b: any }) {
  const [all, setAll] = useState(false);
  const rows = (Object.entries(b.by_code) as [string, any][]).sort((x, y) => y[1].alerts - x[1].alerts);
  return (
    <section className="panel c12">
      <PanelHead label="09" title="How often each alert was right" tools={<span className="muted tiny">{b.periods.length} unseen quarters · {num(b.obligor_quarters, 0)} company-quarters · {b.defaults_in_window} defaults</span>} />
      <div className="tablewrap"><table className="t compact">
        <thead><tr><th>Alert</th><th className="r">Raised</th><th className="r">Companies</th><th className="r">Followed by default</th><th className="r">95% range</th><th className="r">Share of defaults</th><th className="r">Times average</th><th className="r">Typical lead</th><th>Reading</th></tr></thead>
        <tbody>
          {[["Any critical alert", b.combined.any_critical], ["Any high or critical", b.combined.any_high_or_critical]].map(([l, r]: any) => <AlertRow key={l} label={l} r={r} strong />)}
          {rows.slice(0, all ? undefined : 10).map(([k, r]) => <AlertRow key={k} label={titleCase(k)} r={r} />)}
        </tbody>
      </table></div>
      {rows.length > 10 && <button className="tableview-toggle" onClick={() => setAll(!all)}>{all ? "Show fewer" : `Show all ${rows.length} alerts`}</button>}
      <p className="panel-note">{pct(b.base_rate)} of company-quarters were followed by a default within a year; that is the average rate alerts are compared with. Ranges resample companies, because the same company is flagged in several quarters. Alerts about data, concentration or protection are not judged on defaults.</p>
    </section>
  );
}

function AlertRow({ label, r, strong }: { label: string; r: any; strong?: boolean }) {
  const lead = r.lead_time?.median_quarters;
  return (
    <tr style={strong ? { fontWeight: 600 } : undefined}><td>{label}</td><td className="r num">{num(r.alerts, 0)}</td><td className="r num">{r.companies}</td><td className="r num">{pct(r.precision)}</td><td className="r num">{pct(r.precision_ci?.[0], 0)} to {pct(r.precision_ci?.[1], 0)}</td>
      <td className="r num">{pct(r.recall, 0)}</td><td className="r num">{r.lift != null ? `${r.lift.toFixed(1)}×` : "—"}</td><td className="r num">{lead != null ? `${lead} quarters` : "—"}</td><td className="small ink2">{r.verdict || ""}</td></tr>
  );
}

/** Name matching: the everyday result, a deliberately hard test, and what simpler methods would have done on it. */
function Matching({ er }: { er: any }) {
  const o = er.evaluation?.overall;
  const h = er.hard_benchmark;
  if (!o) return null;
  const row = (label: string, r: any, strong = false) => (
    <tr style={strong ? { fontWeight: 600 } : undefined}><td>{label}</td><td className="r num">{pct(r.auto_precision, 2)}</td><td className="r num">{pct(r.auto_recall)}</td><td className="r num">{r.false_merges}</td><td className="r num">{r.false_splits}</td><td className="r num">{r.review_queue != null ? `${r.review_queue} (${pct(r.review_rate)})` : "none"}</td></tr>
  );
  return (
    <section className="panel c12">
      <PanelHead label="10" title="Matching names to companies" tools={<Link className="btn sm" to="/data?tab=resolution">Review queue</Link>} />
      <div className="tablewrap"><table className="t compact">
        <thead><tr><th>Test</th><th className="r">Links that are right</th><th className="r">Names linked</th><th className="r">Wrong links</th><th className="r">Missed links</th><th className="r">Sent to a person</th></tr></thead>
        <tbody>
          {row(`Names in this book (${num(o.n, 0)})`, o, true)}
          {h && row(`Hard test: look-alike companies and heavy typing errors (${num(h.n, 0)})`, h, true)}
          {h?.baselines && row("Hard test, exact names only", h.baselines.exact_name)}
          {h?.baselines && row("Hard test, cleaned names only", h.baselines.normalised_name)}
        </tbody>
      </table></div>
      <p className="panel-note">Both tests use names invented by the generator, so a perfect score on this book reflects tidy synthetic data, not real registries. The hard test uses a separate world the matcher never saw. Every decision can be undone.</p>
    </section>
  );
}

function ModelIntegrity({ ev }: { ev: any }) {
  const defs = useQuery({ queryKey: ["definitions"], queryFn: () => api.get("/api/definitions") });
  const la = ev.lookahead_sensitivity;
  const dq = ev.data_quality_sensitivity;
  const seg = Object.entries(ev.segments || {}) as [string, any][];
  return (
    <div className="grid" style={{ marginTop: 22 }}>
      <section className="panel c6">
        <PanelHead label="12" title="Information timing: what the look-ahead was worth" />
        <p className="panel-note" style={{ marginTop: 0 }}>{ev.information_design}</p>
        {la && <div className="tablewrap"><table className="t compact" style={{ marginTop: 8 }}>
          <thead><tr><th>Design</th><th className="r">Test AUC</th><th className="r">PR-AUC</th><th className="r">Brier</th><th className="r">Rows</th></tr></thead>
          <tbody>
            <tr style={{ fontWeight: 600 }}><td>As received (this release)</td><td className="r num">{la.knowledge_frame.auc.toFixed(3)}</td><td className="r num">{la.knowledge_frame.pr_auc.toFixed(3)}</td><td className="r num">{la.knowledge_frame.brier.toFixed(4)}</td><td className="r num">{la.knowledge_frame.rows}</td></tr>
            <tr><td>Contemporaneous (v0.1 assumption)</td><td className="r num">{la.contemporaneous.auc.toFixed(3)}</td><td className="r num">{la.contemporaneous.pr_auc.toFixed(3)}</td><td className="r num">{la.contemporaneous.brier.toFixed(4)}</td><td className="r num">{la.contemporaneous.rows}</td></tr>
          </tbody></table></div>}
        <p className="panel-note">{la?.description}</p>
        {dq && <p className="panel-note">Data-quality stress: {dq.description}. AUC {dq.baseline.auc.toFixed(3)} → {dq.degraded.auc.toFixed(3)} ({dq.rows_degraded} rows degraded).</p>}
      </section>
      <section className="panel c6">
        <PanelHead label="13" title="Performance by segment (champion, test)" />
        <div className="tablewrap"><table className="t compact">
          <thead><tr><th>Segment</th><th className="r">Rows</th><th className="r">Defaults</th><th className="r">AUC</th><th className="r">PR-AUC</th><th className="r">Mean PD vs observed</th></tr></thead>
          <tbody>{seg.map(([k, s]) => (
            <tr key={k}><td>{k}</td><td className="r num">{s.rows}</td><td className="r num">{s.positives}</td>
              {s.auc != null ? <><td className="r num">{s.auc.toFixed(3)}</td><td className="r num">{s.pr_auc.toFixed(3)}</td><td className="r num">{pct(s.mean_pd, 1)} vs {pct(s.observed, 1)}</td></>
                : <td colSpan={3} className="muted">{s.note}</td>}</tr>
          ))}</tbody>
        </table></div>
      </section>
      <section className="panel c12">
        <PanelHead label="14" title="Assumption register" tools={<span className="muted" style={{ fontSize: 12 }}>every parameter behind a headline number</span>} />
        {!defs.data ? <Loading lines={3} /> : (
          <div className="tablewrap"><table className="t compact">
            <thead><tr><th>Assumption</th><th>Value</th><th>Kind</th><th>Note</th></tr></thead>
            <tbody>{defs.data.assumptions.map((a: any) => (
              <tr key={a.key}><td className="name">{a.label}</td><td className="num">{typeof a.value === "object" ? JSON.stringify(a.value) : String(a.value)} {a.unit}</td><td><span className="pill">{a.kind}</span></td><td className="muted">{a.note || ""}</td></tr>
            ))}</tbody>
          </table></div>
        )}
      </section>
    </div>
  );
}
