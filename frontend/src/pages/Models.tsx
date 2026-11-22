import { useQuery } from "@tanstack/react-query";
import { api } from "../api";
import { BarList, CalibrationChart, LineChart } from "../components/charts";
import { ErrorBox, Fig, Loading, PanelHead } from "../components/ui";
import { pct, periodLabel } from "../lib/format";

const NAMES: Record<string, string> = {
  hazard_gbm_full: "Hazard GBM + network (champion)", gbm_full: "GBM + network (12m classifier)", gbm_financial: "GBM, financial features only",
  lr_full: "Logistic regression, all features", mlp_full: "Neural net (MLP), all features", lr_ratio_scorecard: "Ratio scorecard (6-ratio LR)",
  internal_grade_rule: "Bank internal grade (baseline)", covenant_rule: "Covenant-breach rule (baseline)",
};
const ORDER = ["hazard_gbm_full", "gbm_full", "gbm_financial", "lr_full", "mlp_full", "lr_ratio_scorecard", "internal_grade_rule", "covenant_rule"];

export function Models() {
  const q = useQuery({ queryKey: ["models"], queryFn: () => api.get("/api/models") });
  if (q.isError) return <div className="page"><ErrorBox error={q.error} /></div>;
  const ev = q.data?.evaluation;
  const an = q.data?.anomaly?.evaluation;
  const er = q.data?.entity_resolution?.evaluation?.overall;
  const champ = ev?.models?.hazard_gbm_full;
  return (
    <div className="page">
      <div className="page-head">
        <div>
          <div className="eyebrow"><span className="dot" />Model governance · {ev?.version}</div>
          <h1 className="page-title">How good are the models, <em>and how do we know?</em></h1>
          <p className="lede">Temporal hold-out: trained on as-of quarters to 2022Q4, tuned and calibrated on 2023, tested on 2024Q1–2025Q3 with outcomes observed to 2026Q3. All results are on <b>synthetic data</b>: they show the method recovers a known data-generating process, not real-bank performance.</p>
        </div>
      </div>
      {!ev ? <Loading lines={8} /> : (
        <>
          <div className="strip">
            <Fig label="Test AUC (champion)" value={champ.auc.toFixed(3)} sub={`95% CI ${ev.bootstrap_ci.hazard_gbm_full.auc.map((x: number) => x.toFixed(2)).join("–")}`} />
            <Fig label="PR-AUC" value={champ.pr_auc.toFixed(3)} sub={`base rate ${pct(champ.base_rate, 1)}`} />
            <Fig label="Brier" value={champ.brier.toFixed(4)} sub={`ECE ${champ.ece.toFixed(3)}`} />
            <Fig label="Precision @20 / qtr" value={pct(ev.operational.hazard_gbm_full.precision_at_k.precision, 0)} sub={`recall ${pct(ev.operational.hazard_gbm_full.precision_at_k.recall, 0)}`} />
            <Fig label="Defaults flagged early" value={pct(ev.lead_time.hazard_pd_ge_5pct.detected_share, 0)} sub={`PD ≥ 5% · median ${ev.lead_time.hazard_pd_ge_5pct.median_lead_quarters}q ahead`} />
            <Fig label="Test defaults" value={ev.sizes.test_defaulting_groups} sub={`${ev.sizes.test.toLocaleString()} obligor-quarters`} />
          </div>
          <div className="grid">
            <section className="panel c8">
              <PanelHead label="01" title="Champion vs challengers and baselines (test period)" />
              <div className="tablewrap">
                <table className="t">
                  <thead><tr><th>Model</th><th className="r">AUC</th><th className="r">95% CI</th><th className="r">PR-AUC</th><th className="r">Brier</th><th className="r">ECE</th><th className="r">Prec@20</th></tr></thead>
                  <tbody>{ORDER.filter((k) => ev.models[k]).map((k) => {
                    const m = ev.models[k];
                    const ci = ev.bootstrap_ci[k]?.auc;
                    return (
                      <tr key={k} style={k === "hazard_gbm_full" ? { fontWeight: 600 } : undefined}>
                        <td>{NAMES[k] || k}{m.note && <span className="sub">{m.note}</span>}</td>
                        <td className="r num">{m.auc?.toFixed(3) ?? "—"}</td><td className="r num">{ci ? ci.map((x: number) => x.toFixed(2)).join("–") : "—"}</td>
                        <td className="r num">{m.pr_auc?.toFixed(3) ?? "—"}</td><td className="r num">{m.brier?.toFixed(4) ?? "—"}</td><td className="r num">{m.ece?.toFixed(3) ?? "—"}</td>
                        <td className="r num">{ev.operational[k] ? pct(ev.operational[k].precision_at_k.precision, 0) : k === "covenant_rule" ? `${pct(m.precision, 0)}*` : "—"}</td>
                      </tr>
                    );
                  })}</tbody>
                </table>
              </div>
              <p className="panel-note">CIs: cluster bootstrap over obligor groups (300 resamples). *Covenant rule: precision of a binary alert. Internal grade AUC uses bank-direct obligors only.</p>
              <div className="callout info mt8">
                <b>Network features, measured honestly.</b> Adding network and reconciliation features to the GBM changes test AUC by {ev.bootstrap_ci.delta_auc_network?.mean >= 0 ? "+" : ""}{ev.bootstrap_ci.delta_auc_network?.mean?.toFixed(3)} (95% CI {ev.bootstrap_ci.delta_auc_network?.ci?.map((x: number) => x.toFixed(3)).join(" to ")}): not significant in aggregate. On the {ev.models.network_evidence_subset?.rows} obligor-quarters carrying network evidence, AUC is {ev.models.network_evidence_subset?.gbm_full?.auc?.toFixed(3)} with them vs {ev.models.network_evidence_subset?.gbm_financial?.auc?.toFixed(3)} without. Their main value is the deterministic hidden-leverage reconciliation, which does not depend on the PD model.
              </div>
            </section>
            <section className="panel c4">
              <PanelHead label="02" title="Calibration (test)" />
              <CalibrationChart pts={ev.calibration.hazard_gbm_full} />
              <p className="panel-note">Deciles of predicted 12-month PD. Mean predicted {pct(champ.mean_pred, 1)} vs observed {pct(champ.base_rate, 1)}: calibrated on 2023, a higher-default year, so the model is conservative in the test window. The production model is recalibrated on 2025.</p>
            </section>
            <section className="panel c6">
              <PanelHead label="03" title="Stability: AUC by test quarter" />
              <LineChart height={170} series={[{ key: "auc", label: "AUC", color: "var(--s1)", points: Object.entries(ev.stability.auc_by_quarter).map(([p, v]: [string, any]) => ({ x: p, y: v.auc })) }]} yFormat={(v) => v.toFixed(2)} xFormat={periodLabel} yMin={0.5} yMax={1} />
              <p className="panel-note">PSI of score distribution, train vs test: {ev.stability.psi_train_vs_test.toFixed(3)} (&lt; 0.1 stable · 0.1–0.25 moderate shift).</p>
            </section>
            <section className="panel c6">
              <PanelHead label="04" title="Early warning: share of defaults flagged in advance" />
              <BarList rows={[
                { key: "h5", label: "Model PD ≥ 5%", a: ev.lead_time.hazard_pd_ge_5pct.detected_share, note: <span className="muted">median {ev.lead_time.hazard_pd_ge_5pct.median_lead_quarters}q ahead</span> },
                { key: "h10", label: "Model PD ≥ 10%", a: ev.lead_time.hazard_pd_ge_10pct.detected_share, note: <span className="muted">median {ev.lead_time.hazard_pd_ge_10pct.median_lead_quarters}q ahead</span> },
                { key: "ig", label: "Internal grade ≥ 8", a: ev.lead_time.internal_grade_8plus.detected_share },
                { key: "cv", label: "Covenant breach", a: ev.lead_time.covenant_breach_rule.detected_share },
              ]} aLabel="Defaults flagged within 8 quarters before default" format={(v) => pct(v, 0)} max={1} />
              <p className="panel-note">Alert burden at PD ≥ 5%: {pct(ev.operational.alert_burden.pd_ge_5pct.alert_rate, 0)} of obligor-quarters (~{ev.operational.alert_burden.pd_ge_5pct.alerts_per_quarter}/quarter), precision {pct(ev.operational.alert_burden.pd_ge_5pct.precision, 0)}.</p>
            </section>
            <section className="panel c6">
              <PanelHead label="05" title="Feature importance (gain share)" />
              <BarList rows={ev.importance.slice(0, 12).map((f: any) => ({ key: f.feature, label: f.label, a: f.gain_share }))} aLabel="Share of total split gain" format={(v) => pct(v, 1)} labelWidth={240} />
            </section>
            <section className="panel c6">
              <PanelHead label="06" title="Hidden-leverage detection (synthetic ground truth)" />
              {an ? (
                <table className="t compact">
                  <thead><tr><th>Detector</th><th className="r">AUC</th><th className="r">PR-AUC</th><th className="r">Recall @top 5%</th></tr></thead>
                  <tbody>{["isolation_forest", "robust_z_max", "reconciliation_rule", "combined"].filter((k) => an[k]).map((k) => <tr key={k}><td>{k.replace(/_/g, " ")}</td><td className="r num">{an[k].auc.toFixed(3)}</td><td className="r num">{an[k].pr_auc.toFixed(3)}</td><td className="r num">{pct(an[k].recall_top5pct, 0)}</td></tr>)}</tbody>
                </table>
              ) : <p className="small muted">Unavailable.</p>}
              {an?.group_detection && <p className="panel-note">{an.group_detection.detected} of {an.group_detection.groups} hidden-leverage borrowers detected; median {an.group_detection.median_quarters_after_start} quarters after the off-balance-sheet financing started.</p>}
              <div className="callout mt8"><b>Read as a functional test, not an accuracy estimate.</b> Near-perfect scores reflect the synthetic design: injected cases are deliberately strong, and the reconciliation rule observes the very claims the generator plants. Real off-balance-sheet structures often leave no trace in data a lender can see.</div>
              {er && <>
                <PanelHead as="h3" title="Entity resolution (out-of-sample)" />
                <div className="strip" style={{ marginBottom: 0 }}>
                  <Fig label="Auto-link precision" value={pct(er.auto_precision, 1)} /><Fig label="Auto-link recall" value={pct(er.auto_recall, 1)} /><Fig label="Sent to review" value={pct(er.review_rate, 1)} />
                </div>
              </>}
            </section>
            <section className="panel c12">
              <PanelHead label="07" title="Limitations" />
              <ul className="small ink2" style={{ columns: 2, columnGap: 40, margin: 0 }}>
                <li>Synthetic data: every result reflects the generator's assumptions. Real defaults are rarer, messier and partly unpredictable.</li>
                <li>Test window holds {ev.sizes.test_defaulting_groups} defaulting groups, so confidence intervals are wide.</li>
                <li>Validation outcome windows overlap the first test quarters (features never do); a gapped test from 2024Q4 is reported in MODEL_EVALUATION.md.</li>
                <li>Trade-dependency data is a single 2026 snapshot applied historically (relationships assumed stable).</li>
                <li>Historical PDs shown in dossiers are re-scored with the current model, so they are in-sample before 2025.</li>
                <li>The MLP underperforms gradient boosting at this data size; sequence models and GNNs were not adopted (see roadmap).</li>
                <li>Contagion weights (κ) and correlations are assumptions for scenario analysis, not estimates.</li>
                <li>Not a regulatory IRB model. Decision support only; decisions remain with credit officers.</li>
                <li>On this test window a regularised logistic regression outperforms the champion; it is not promoted on test results (that would contaminate the evaluation) and is flagged for re-validation on a fresh window.</li>
              </ul>
            </section>
          </div>
          <ModelIntegrity ev={ev} />
        </>
      )}
    </div>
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
        <PanelHead label="08" title="Information timing: what the look-ahead was worth" />
        <p className="panel-note" style={{ marginTop: 0 }}>{ev.information_design}</p>
        {la && <table className="t compact" style={{ marginTop: 8 }}>
          <thead><tr><th>Design</th><th className="r">Test AUC</th><th className="r">PR-AUC</th><th className="r">Brier</th><th className="r">Rows</th></tr></thead>
          <tbody>
            <tr style={{ fontWeight: 600 }}><td>As received (this release)</td><td className="r num">{la.knowledge_frame.auc.toFixed(3)}</td><td className="r num">{la.knowledge_frame.pr_auc.toFixed(3)}</td><td className="r num">{la.knowledge_frame.brier.toFixed(4)}</td><td className="r num">{la.knowledge_frame.rows}</td></tr>
            <tr><td>Contemporaneous (v0.1 assumption)</td><td className="r num">{la.contemporaneous.auc.toFixed(3)}</td><td className="r num">{la.contemporaneous.pr_auc.toFixed(3)}</td><td className="r num">{la.contemporaneous.brier.toFixed(4)}</td><td className="r num">{la.contemporaneous.rows}</td></tr>
          </tbody></table>}
        <p className="panel-note">{la?.description}</p>
        {dq && <p className="panel-note">Data-quality stress: {dq.description}. AUC {dq.baseline.auc.toFixed(3)} → {dq.degraded.auc.toFixed(3)} ({dq.rows_degraded} rows degraded).</p>}
      </section>
      <section className="panel c6">
        <PanelHead label="09" title="Performance by segment (champion, test)" />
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
        <PanelHead label="10" title="Assumption register" tools={<span className="muted" style={{ fontSize: 12 }}>every parameter behind a headline number</span>} />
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
