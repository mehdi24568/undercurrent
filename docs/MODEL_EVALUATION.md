# Model Evaluation

**Scope:** probability-of-default (PD) models, the reporting-anomaly detector, entity resolution, and the portfolio loss simulation, as shipped in v0.1. **Data:** the bundled synthetic universe (seed `20261122`, 600 obligor groups, 2018Q1–2026Q3), plus one optional public benchmark. **Reproduce:** `python -m undercurrent bootstrap` writes every figure below to `artifacts/evaluation.json`. Results are bit-for-bit reproducible for a given seed, across processes and hash seeds (§8); the figures below are from data hash `a06602f1c985a3e4`.

> **The most important caveat.** Every result on synthetic data measures how well the method recovers a *known* data-generating process (DGP). It is **not** evidence of performance on a real bank's book. Real defaults are rarer, noisier and partly driven by information no dataset contains. Treat these numbers as a functional, internally consistent validation of the pipeline, not as a performance claim.

---

## 1. The problem and the target

* **Unit:** obligor group × quarter (control-connected legal entities consolidated; the bank lends to and monitors groups).
* **Target (classifier view):** default in the next 4 quarters, `t+1 … t+4`, for groups performing at `t`.
* **Target (hazard view, champion):** default in quarter `t+k` given survival to `t+k−1`, `k = 1 … 8`. One row per (obligor, as-of, horizon) with an observable outcome; censored horizons are dropped rather than mislabelled. The cumulative product gives a PD term structure.
* **Point-in-time features only.** A row at `t` uses statements and reports for periods ≤ `t`. `test_no_lookahead_in_statement_features` multiplies a group's future quarters by 7.3 and asserts that its earlier feature rows are unchanged.

### Features (51)
| Family | Examples | Source |
|---|---|---|
| Leverage & coverage | net leverage on adjusted and on reported EBITDA, interest cover, cash/quarterly interest, 4-quarter leverage change | borrower packages; fund-reported metrics for look-through-only obligors |
| Earnings quality | add-back share and its change, cash conversion (OCF/EBITDA), DSO and its change, receivables growth minus revenue growth, unexplained cash movement | packages |
| Covenants & liquidity | headroom on credit-agreement basis, headroom if add-backs were disallowed, revolver utilisation, waivers, breaches | loan system + packages |
| Market | lowest fund mark, average mark, mark dispersion across holders of the same instrument | fund look-through reports |
| Network | dependence-weighted key-customer distress, number of key customers, largest customer share, sponsor's recent defaults | trade-dependency dataset, events |
| Hidden leverage | claims observed but absent from the debt schedule / scheduled debt, unexplained secured parties, unexplained receivables claimants | reconciliation of fund reports + registry vs debt schedule |
| Context | sector, size, sponsor-backed flag, base rate, GDP growth, HY spread, base-rate change | reference + synthetic macro path |

## 2. Validation design

| Split | As-of quarters | Use |
|---|---|---|
| Train | 2018Q4 – 2022Q4 | fit (6,026 obligor-quarters, 244 positive rows) |
| Validation | 2023Q1 – 2023Q4 | early stopping, Platt calibration (1,464 rows, 80 positive) |
| **Test** | **2024Q1 – 2025Q3** | **all reported test metrics** (2,573 rows, 78 positive rows, 30 defaulting groups) |
| Production refit | train 2018Q4 – 2024Q4, calibrate 2025Q1 – 2025Q3 | the model that scores 2026Q3 |

Outcomes for the test window are observed through 2026Q3, the as-of date. **Known overlap:** outcome windows of late validation rows extend into the first test quarters (features never do). A **gapped test** restricted to 2024Q4+ is reported as a robustness check.

**Uncertainty:** 95% confidence intervals use a cluster bootstrap over obligor groups (300 resamples), because rows of the same obligor are correlated.

## 3. Results — PD models (test period)

| Model | AUC | 95% CI | PR-AUC | Brier | ECE | Precision@20 / quarter |
|---|---|---|---|---|---|---|
| **Hazard GBM + network (champion)** | **0.832** | 0.73 – 0.91 | **0.259** | **0.0262** | 0.017 | **23.6%** |
| GBM + network (12-month classifier) | 0.835 | 0.74 – 0.91 | 0.212 | 0.0282 | 0.019 | 20.7% |
| GBM, financial features only | 0.837 | 0.74 – 0.91 | 0.232 | 0.0278 | 0.020 | 22.1% |
| Logistic regression, all features | 0.816 | 0.74 – 0.88 | 0.201 | 0.0293 | 0.035 | 17.9% |
| Neural net (MLP 32-16), all features | 0.698 | 0.58 – 0.80 | 0.112 | 0.0292 | 0.024 | 16.4% |
| Ratio scorecard (6-ratio LR) | 0.699 | 0.58 – 0.82 | 0.253 | 0.0265 | 0.021 | 17.9% |
| Bank internal grade (rule baseline) | 0.674 | — | 0.184 | n/a | n/a | — |
| Covenant-breach rule (baseline) | 0.606 | — | — | — | — | precision 19.3%, recall 20.5% |

Base rate (default within 4 quarters) in the test window: **3.03%**.

**Champion selection.** The hazard GBM was selected on design grounds (term structure, correct handling of censoring) and validation performance, not test performance. On the test set it is statistically indistinguishable from the other GBMs on AUC (all three within 0.006, with overlapping intervals), and best on PR-AUC, Brier, log loss and precision@20, the metrics that matter for an alert queue of limited capacity.

**Gapped test (2024Q4+):** champion AUC 0.806, PR-AUC 0.249; GBM-financial 0.815; ratio scorecard 0.633. Conclusions unchanged.

**Term structure (champion):** AUC 0.834 at 1 quarter, 0.846 at 2, 0.832 at 4 and 0.794 at 8 quarters. Mean predicted vs observed cumulative default: 1.0% vs 0.8% (1q), 4.6% vs 3.0% (4q), 11.5% vs 6.2% (8q).

**Calibration.** Platt scaling was fitted on 2023, a high-default year (5.5% base rate); the test window runs at 3.0%. The calibrated champion is therefore **conservative** in the test period (mean predicted 4.6% vs observed 3.0%; ECE 0.017). This is the expected through-the-cycle vs point-in-time tension; the production model is recalibrated on 2025 outcomes.

**Stability.** AUC by test quarter ranges from 0.77 (2024Q4) to 0.88 (2024Q2). PSI of the score distribution between train and test is 0.096, just below the usual 0.1 threshold for a material shift.

### Do network features help? (ablation)
* Aggregate: adding network and hidden-leverage features to the GBM changes test AUC by **−0.002 (95% CI −0.025 to +0.019)**. That is **no significant improvement**.
* On the 1,283 test rows carrying any network evidence (53 positive), the GBM with network features does slightly *worse* than the financial-only GBM (AUC 0.837 vs 0.844; PR-AUC 0.272 vs 0.291). The hazard champion reaches PR-AUC 0.302 there, the best of the three, but well within noise.
* Interpretation: in this DGP most network risk also shows up in the obligor's own financials within a quarter or two, so a strong financial model captures it. The value of the network layer lies in **exposure aggregation, contagion analysis and the deterministic hidden-leverage reconciliation**, which surface what the PD model cannot see (the showcase obligor's SPV debt), not in AUC. We report this plainly rather than tuning the ablation until it looks good.

### Operational metrics (champion)
| | PD ≥ 5% | PD ≥ 10% | PD ≥ 20% |
|---|---|---|---|
| Share of obligor-quarters alerted | 20.0% | 10.4% | 4.8% |
| Alerts per quarter (≈365 obligors) | 73 | 38 | 18 |
| Precision (default within 4q) | 10.7% | 17.9% | 26.8% |
| Recall | 70.5% | 61.5% | 42.3% |

**Lead time.** Over the 30 test-period defaults, measured within the 8 quarters before default:
* Model PD ≥ 5% flags **73%** of defaults (22 of 30; median lead 8 quarters, the cap of the window).
* Model PD ≥ 10% flags **67%** (median lead 6 quarters).
* The bank's internal grade ≥ 8 flags 20%.
* Covenant breaches flag 17%.

The alert burden at 5% is high: the priority queue (PD × impact × corroborating evidence) exists because analyst capacity, not PD alone, is the binding constraint.

### Feature importance (gain share, champion)
Size 9.6% · sector 9.5% · net leverage 8.1% · interest cover 6.8% · lowest fund mark 5.6% · revolver utilisation 4.9% · EBITDA growth 4.1% · largest customer dependence 4.1% · DSO 3.5% · average fund mark 3.5% · equity ratio 3.5% · covenant headroom 3.4%.
Sector's high gain reflects the DGP's sector stress episodes (auto components 2024–26). In a real deployment it would warrant a fairness/concentration review, since sector effects can proxy for cyclical timing.

### Explanations
Dossier drivers use **TreeSHAP contributions** from LightGBM (`pred_contrib=True`) at the 4-quarter horizon, in log-odds units, with the feature's value. For the showcase obligor (12-month PD 32.9% at 2026Q3) the leading contributors are unexplained cash movement, sector, unexplained secured parties and the 4-quarter DSO change. These are drivers of the *model*, not proof of causation.

### Deep learning
An MLP (32-16, early stopping) underperforms gradient boosting by a wide margin (AUC 0.70 vs 0.83) at this data size, about 6,000 training rows and 244 positive rows. We did not ship a sequence model (GRU/Transformer over reporting histories) or a GNN: with a few hundred obligors and a single synthetic network, neither can be validated out of sample, and the lagged/delta features already encode the temporal signal. Both are listed in the roadmap research backlog, conditional on real multi-lender data.

## 4. Public benchmark (real data, optional)

`python scripts/benchmark_public.py` downloads the **UCI "Polish companies bankruptcy"** dataset (Tomczak, 2016; DOI [10.24432/C5F600](https://doi.org/10.24432/C5F600)) on demand. It is not redistributed with this repository.

| 1-year horizon, 7,027 firm-years, 271 bankruptcies (3.86%) | AUC | PR-AUC | Brier |
|---|---|---|---|
| Logistic regression (quantile-normalised ratios) | 0.907 | 0.643 | 0.0204 |
| Gradient boosting (LightGBM, same settings family) | 0.954 | 0.770 | 0.0159 |

5-fold stratified CV, out-of-fold predictions; run on 22 Nov 2026. **Limits:** the dataset has no time index (random CV, not temporal), different features, a different country and era. It sanity-checks the estimator choices on real financial ratios; it does **not** validate Undercurrent's PD model.

## 5. Reporting-anomaly & hidden-leverage detection

* **Method:** Isolation Forest (400 trees) over one-sided robust z-scores of seven reporting-behaviour features. **Baseline:** maximum robust z-score. **Rule:** debt-schedule reconciliation (claims absent from the schedule > 2% of debt, or unexplained secured parties).
* **Ground truth:** synthetic hidden-leverage cases (bank-direct, effective, ≥ 2 quarters after the off-balance-sheet financing starts): 31 positive rows of 6,087; 7 groups.

| Detector | AUC | PR-AUC | Recall @ top 5% |
|---|---|---|---|
| Isolation Forest | 1.000 | 0.949 | 100% |
| Robust z max | 0.875 | 0.020 | 100% |
| Reconciliation rule | 1.000 | 1.000 | 100% (flag rate 0.7%, precision 68.9%) |

**Read this as a functional test, not an accuracy estimate.** Near-perfect separation is a property of the synthetic design: injected cases are deliberately strong, and the reconciliation rule observes the very claims the generator plants. Real off-balance-sheet structures often leave no trace in data a lender can see. The generator also includes undetectable cases (SPV debt held by funds the bank does not finance); those surface only through registry filings, and only when filed.

## 6. Entity resolution

* **Model:** logistic regression over 9 interpretable similarity features (Jaro-Winkler, token-sort and token-set ratios, IDF-weighted overlap, first-token match, legal-form and country agreement, length gap, holding/SPV marker mismatch). Blocking via inverted token index and first-token prefix. Decision thresholds: auto-link ≥ 0.90 with a 0.08 margin over the runner-up; analyst review from 0.50.
* **Training:** 31,839 labelled pairs from an **independently generated** universe (different names), so evaluation on the main dataset is out-of-sample.

| Source | Names | Auto-link precision | Auto-link recall | Sent to review |
|---|---|---|---|---|
| Loan system (registration no. on 75%) | 227 | 100.0% | 99.6% | 0.0% |
| Fund look-through reports | 574 | 100.0% | 95.5% | 2.3% |
| Collateral registry | 724 | 100.0% | 97.0% | 1.7% |
| Trade-dependency vendor data | 517 | 100.0% | 95.0% | 3.5% |
| Credit events | 190 | 100.0% | 97.9% | 0.5% |
| **All** | **2,232** | **100.0%** | **96.5%** | **2.0%** |

Including the review queue, the matcher's top candidate is the correct entity for 98.4% of names (precision 100%).

**Limit:** synthetic name noise (abbreviations, typos, legal-form variants, case, holdco/SPV hard negatives) is cleaner than reality: no renames, trade names, mergers or transliteration. Expect lower recall and more review on real data; the review queue is designed for that.

## 7. Portfolio loss simulation

* **Model:** two-factor Gaussian copula (asset correlation ρ = 0.18, sector share of systematic variance 0.4), 20,000 scenarios. Supplier contagion: two rounds, extra default probability `1 − Π(1 − κ·share)` with κ = 0.6. Back-leverage loss = bank share × max(0, pool loss − fund equity cushion), capped at our facility EAD.
* **Baseline results (2026Q3):**

| | Without contagion | With contagion | Add-on |
|---|---|---|---|
| EL | 99.7m | 121.9m | +22.2m |
| VaR 99% | 360.7m | 437.2m | +76.5m |
| ES 99% | 426.8m | 509.9m | +83.1m (+19.5%) |
| Mean defaults per scenario | 11.2 | 13.0 | +1.8 |

352 obligors and 6 financed funds; USD m.

* **Tests:** with κ = 0 and no look-through, simulated EL matches the analytic `Σ PD·LGD·EAD` within 5% (20,000 scenarios); higher ρ raises VaR; contagion never lowers ES; small pool losses are fully absorbed by fund cushions.
* **Assumptions, not estimates:** ρ, κ, LGDs by seniority (super-senior 25%, first-lien 35%, look-through 40%, unsecured 60%), CCF 50% on undrawn revolvers.

## 8. Reproducibility

* Deterministic generator (seed-controlled sub-streams; `test_generator_is_deterministic` checks file hashes).
* Deterministic pipeline. An earlier build gave slightly different metrics from run to run, because entity-resolution candidates were ranked by iterating Python sets (whose order depends on per-process string hashing) and because LightGBM's multithreaded histogram construction is not bit-stable. Candidates are now iterated in sorted order with index tie-breaks, and LightGBM runs with `deterministic=True, force_col_wise=True`. Two full bootstraps under `PYTHONHASHSEED=1` and `424242` produced the same data hash (`a06602f1c985a3e4`), the same 6,026 training rows and identical metrics. `test_entity_resolution_is_independent_of_hash_seed` guards this in CI.
* Model artifacts are versioned by a SHA-256 of the feature matrix and labels (`hazard-gbm-<hash>`). The model registry is the `model_run` table, with metrics, parameters and data hash for the champion, challengers and baselines.
* `artifacts/evaluation.json` holds every metric in this document; the Models page renders it directly.

## 9. Limitations and model-risk notes

1. Synthetic data throughout (§0). The DGP encodes our own hypotheses about contagion and hidden leverage; a model that "finds" them is partly circular.
2. Only 30 defaulting groups in the test window, so confidence intervals are wide (champion AUC 0.73–0.91).
3. Trade-dependency data is a single 2026 snapshot applied to history (relationships assumed stable).
4. Historical PDs displayed in dossiers are re-scored by the current model and are in-sample before 2025.
5. Calibration drifts with the default cycle; recalibration cadence and a challenger process belong to a real model-risk framework.
6. Not an IRB/regulatory model; not approved for capital or provisioning; no automated decisions are taken on its output.
