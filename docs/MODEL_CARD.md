# Model card

**Release:** v0.2.0 · **Champion:** `hazard-gbm-28a456f481` (data hash `28a456f481730475`) · **Data:** bundled synthetic universe (seed `20261122`, 600 obligor groups, 2018Q1–2026Q3, information received to 20 November 2026) · **Reproduce:** `python -m undercurrent bootstrap` writes every figure below to `artifacts/evaluation.json`. Results are bit-for-bit reproducible for a given seed (`test_entity_resolution_is_independent_of_hash_seed` guards the main source of non-determinism).

> **Read this first.** Every result here measures how well the method recovers a *known, synthetic* data-generating process. It is not evidence of performance on a real lender's book: real defaults are rarer, noisier and partly driven by information no dataset contains. The numbers validate the pipeline and the evaluation design, not a business case.

---

## 1. Intended use

| | |
|---|---|
| **Purpose** | Rank obligors for analyst review and estimate a 12-month probability of default (PD) and a term structure to 24 months, as one input to an early-warning workflow. |
| **Users** | Credit and portfolio analysts, reviewed by credit officers. |
| **Decisions it may inform** | Review priority, watchlist recommendations, scenario inputs. |
| **Decisions it must not take** | Credit approval, pricing, provisioning, regulatory capital, any automated action. It is not an IRB model and has not been through model-risk validation. |
| **Out of scope** | Real portfolios (until re-developed on real outcomes), retail credit, sovereigns, financial institutions. |

## 2. Target and unit

* **Unit:** obligor group × quarter (control-connected legal entities consolidated).
* **Classifier view:** default in the next 4 quarters (`t+1 … t+4`) for groups performing at the decision date.
* **Hazard view (champion):** default in quarter `t+k` given survival to `t+k−1`, `k = 1…8`. Censored horizons are dropped, never mislabelled. The cumulative product gives the PD term structure.

## 3. Information design: no look-ahead from reporting lags

v0.1 assumed a quarter's borrower package was known at quarter end. Lenders actually receive packages 20–52 days later, or about four months later for late reporters, and fund reports 30–45 days later. v0.2 records **when** each package and report arrived and builds every decision row from what had been received by its decision date:

| Information | Availability at decision date *t* |
|---|---|
| Borrower packages, debt schedules, fund look-through reports, and the covenant tests and reconciliations built on them | latest period **received** by the decision date (quarter end for history; the knowledge date, 20 Nov 2026, for the current quarter) |
| Loan-system balances, servicing events, registry filings (by filing date), base rate, HY spread | real time |
| GDP growth | previous quarter's print |
| Trade-dependency snapshot (2026) | applied to all history: a **known residual look-ahead**, disclosed |

`test_knowledge_frame_uses_only_information_received_by_the_decision_date` asserts that no row uses information recorded after its decision date, and that no historical decision uses the same quarter's package.

**What the look-ahead was worth.** The same champion, splits and features, evaluated both ways:

| Design (test 2024Q1–2025Q3) | AUC | PR-AUC | Brier |
|---|---|---|---|
| **As received (v0.2)** | **0.793** | **0.165** | **0.0295** |
| Contemporaneous (the v0.1 design) | 0.827 | 0.277 | 0.0259 |

The v0.1 headline (≈ 0.83) was therefore inflated by about 0.034 AUC and 0.11 PR-AUC. All figures below use the as-received design.

## 4. Features (51)

| Family | Examples | Source |
|---|---|---|
| Leverage and coverage | net leverage on adjusted and reported EBITDA, interest cover, cash runway, 4-quarter leverage change | borrower packages; fund-reported metrics for look-through-only obligors |
| Earnings quality | add-back share and change, cash conversion, DSO and change, receivables minus revenue growth, unexplained cash movement | packages |
| Covenants and liquidity | headroom (credit-agreement and reported basis), revolver utilisation, waivers, breaches | loan system + packages |
| Market | lowest fund mark, average mark, dispersion across holders | fund reports |
| Network | dependence-weighted customer distress, key customers, largest customer share, sponsor's recent defaults | trade data, events |
| Hidden leverage | claims absent from the debt schedule / scheduled debt, unexplained secured parties, receivables claimants | reconciliation of fund reports and registry vs debt schedule |
| Context | sector, size, sponsor flag, base rate, GDP growth (lagged), HY spread | reference, synthetic macro |

## 5. Validation design

| Split | Decision quarters | Rows | Positive rows |
|---|---|---|---|
| Train | 2018Q4–2022Q4 | 5,908 | 239 |
| Validation (early stopping, Platt calibration) | 2023Q1–2023Q4 | 1,426 | 75 |
| **Test** | **2024Q1–2025Q3** | **2,530** | **78 (30 defaulting groups)** |
| Production refit | train 2018Q4–2024Q4, calibrate 2025Q1–Q3 | 64,209 hazard rows | |

Outcomes are observed to 2026Q3. Validation outcome windows overlap the first test quarters (features never do), so a gapped test from 2024Q4 is reported. 95% intervals use a cluster bootstrap over obligor groups (300 resamples).

## 6. Results (test period)

| Model | AUC | 95% CI | PR-AUC | Brier | ECE | Precision@20 / quarter |
|---|---|---|---|---|---|---|
| **Hazard GBM + network (champion)** | **0.793** | 0.69–0.87 | 0.165 | 0.0295 | 0.022 | 17.1% |
| GBM + network (12-month classifier) | 0.794 | 0.70–0.87 | 0.172 | 0.0300 | 0.019 | 18.6% |
| GBM, financial features only | 0.798 | 0.70–0.87 | 0.171 | 0.0291 | 0.018 | 19.3% |
| Logistic regression, all features | **0.858** | 0.81–0.90 | **0.268** | 0.0308 | 0.031 | 19.3% |
| Neural net (MLP 32-16) | 0.791 | 0.72–0.86 | 0.149 | 0.0328 | 0.026 | 15.7% |
| Ratio scorecard (6-ratio LR) | 0.680 | 0.57–0.78 | 0.234 | 0.0275 | 0.022 | 14.3% |
| Bank internal grade (rule) | 0.676 | — | 0.185 | n/a | n/a | — |
| Covenant-breach rule | 0.600 | — | — | — | — | precision 17.2%, recall 19.2% |

Base rate (default within 4 quarters): **3.08%**.

**Champion and challenger.** The hazard GBM was selected before testing, on design grounds (term structure, censoring) and validation performance (validation AUC 0.847). On this test window the **regularised logistic regression outperforms it** on AUC and PR-AUC, with a non-overlapping lower bound. The hazard GBM is not replaced on test results, because choosing a model on the test set would invalidate the test. The finding is recorded for model-risk review, with a recommendation to re-validate both on a fresh out-of-time window (2026 outcomes) before any promotion. A plausible reason: with lagged, noisier inputs, a strongly regularised linear model generalises better than trees at this sample size (about 240 training defaults).

**Gapped test (2024Q4+):** champion AUC 0.773, PR-AUC 0.184; financial-only GBM 0.800; scorecard 0.615.

**Term structure (champion):** AUC 0.769 at 1 quarter, 0.801 at 2, 0.793 at 4 and 0.771 at 8 quarters. Mean predicted vs observed cumulative default: 1.2% vs 0.8% (1q), 5.1% vs 3.1% (4q), 11.4% vs 6.2% (8q).

**Calibration.** Platt scaling on 2023 (5.3% base rate). The champion is conservative in the test window (mean predicted 5.1% vs observed 3.1%; ECE 0.022). The production model is recalibrated on 2025 outcomes.

**Stability.** AUC by test quarter ranges from 0.76 (2024Q4) to 0.83 (2024Q2). The PSI of the score distribution, train vs test, is 0.160: a moderate shift, consistent with the macro path.

### Segments (champion, test)
| Segment | Rows | Defaults | AUC | PR-AUC | Mean PD vs observed |
|---|---|---|---|---|---|
| Direct borrowers (packages) | 1,244 | 43 | 0.819 | 0.272 | 3.7% vs 3.5% |
| Look-through only (fund-reported data) | 1,286 | 35 | 0.789 | 0.132 | 6.5% vs 2.7% |
| Sponsor-backed | 1,847 | 67 | 0.804 | 0.200 | 6.0% vs 3.6% |
| No sponsor | 683 | 11 | 0.745 | 0.035 | 2.7% vs 1.6% |
| Auto components | 142 | 21 | 0.736 | 0.367 | 15.3% vs 14.8% |

Sectors with fewer than five test defaults are not evaluated. Look-through-only obligors are over-predicted (6.5% vs 2.7%): fund-reported metrics are coarser than packages.

### Network features: predictive value vs intelligence value
* **Predictive:** adding network and hidden-leverage features changes test AUC by **−0.004 (95% CI −0.020 to +0.010)**, so there is no measurable improvement. On the 1,272 test rows with any network evidence (53 defaults), the financial-only GBM is no worse (AUC 0.792 vs 0.781).
* **Intelligence:** the same information drives exposure aggregation, connected groups, contagion and the debt-schedule reconciliation. These surface what the PD model cannot see; for example, the showcase obligor's 270m SPV loan appears in no borrower figure. That value is measured separately: see [VALUE_REALISATION.md](VALUE_REALISATION.md) and the reconciliation tests. The two claims are kept separate on purpose.

### Operational metrics (champion)
| | PD ≥ 5% | PD ≥ 10% | PD ≥ 20% |
|---|---|---|---|
| Share of obligor-quarters alerted | 24.2% | 12.5% | 6.6% |
| Alerts per quarter (≈ 360 obligors) | 88 | 45 | 24 |
| Precision (default within 4 quarters) | 8.7% | 13.7% | 16.9% |
| Recall | 67.9% | 55.1% | 35.9% |

**Lead time** (30 test-period defaults, within 8 quarters before default): PD ≥ 5% flags **80%** (median lead 8 quarters, the window cap); PD ≥ 10% flags 57% (median 7); internal grade ≥ 8 flags 20%; covenant breaches flag 20%. Alert volume at 5% is too high to work unaided, which is why the queue ranks by PD × impact × corroborating evidence, and why the platform records analyst feedback on usefulness.

### Data-quality sensitivity
With borrower-package features removed for a random 25% of test rows (late or missing packages), champion AUC moves from 0.793 to 0.799, within noise. The model leans on loan-system, market and fund-reported information when packages are missing.

### Feature importance (gain share)
Sector 10.9% · size 9.0% · interest cover 8.0% · revolver utilisation 7.0% · net leverage 6.9% · lowest fund mark 6.4% · largest customer dependence 4.4% · EBITDA growth 4.4% · DSO 4.2% · covenant headroom 3.1%. Sector's weight reflects the generator's sector stress episodes. In a real deployment it would warrant a concentration and fairness review.

### Explanations
Dossier drivers are TreeSHAP contributions (LightGBM `pred_contrib`) at the 4-quarter horizon, in log-odds, shown with each feature's value. They explain the model, not causation.

### Deep learning
The MLP is competitive on AUC (0.791) but weaker on PR-AUC and calibration. Sequence models and graph networks were not adopted: with a few hundred obligors and one synthetic network they cannot be validated out of sample.

## 7. Other models

**Reporting-anomaly detector** (Isolation Forest on one-sided robust z-scores of seven reporting-behaviour features). Synthetic hidden-leverage ground truth: 31 positive rows of 6,080, 7 groups.

| Detector | AUC | PR-AUC | Recall @ top 5% |
|---|---|---|---|
| Isolation Forest | 1.000 | 0.929 | 100% |
| Robust z max | 0.875 | 0.020 | 100% |
| Reconciliation rule | 1.000 | 1.000 | 100% (flag rate 0.7%, precision 68.9%) |

Treat this as a functional test: the injected cases are deliberately strong, and the rule observes claims the generator plants.

**Entity resolution** (logistic matcher over 9 similarity features, trained on an independently generated universe of 31,839 labelled pairs). Automatic links need p ≥ 0.90 and a 0.08 margin; 0.50–0.90 goes to analyst review and, since v0.2, **links nothing until confirmed**.

| Source | Names | Auto precision | Auto recall | To review |
|---|---|---|---|---|
| Loan system | 227 | 100.0% | 99.6% | 0.0% |
| Fund reports | 574 | 100.0% | 95.5% | 2.3% |
| Collateral registry | 724 | 100.0% | 97.0% | 1.7% |
| Trade data | 517 | 100.0% | 95.0% | 3.5% |
| Credit events | 190 | 100.0% | 97.9% | 0.5% |
| **All** | **2,232** | **100.0%** | **96.5%** | **2.0%** |

Synthetic name noise is cleaner than reality (no renames, trade names or transliteration). Expect lower recall and more review on real data.

**Portfolio loss simulation** (two-factor Gaussian copula, ρ = 0.18, sector share 0.4, 20,000 scenarios; supplier contagion κ = 0.6, two rounds; back-leverage as a tranche behind each fund's equity cushion). 349 performing obligors, 6 funds; every obligor had a model PD, so the missing-PD rule was not needed.

| USD m | Without contagion | With contagion | Add-on |
|---|---|---|---|
| Expected loss | 127.5 | 156.0 | +28.5 |
| VaR 99% | 380.2 | 449.4 | +69.2 |
| ES 99% | 440.4 | 524.3 | +83.9 (+19.1%) |

The **Scenarios** page sweeps ρ, κ, an LGD add-on and a PD multiplier, so readers can see how much these figures depend on assumptions. They are not forecasts.

## 8. Public benchmark (real data, separate)

`python scripts/benchmark_public.py` runs the same estimator family on the UCI Polish companies bankruptcy dataset (DOI 10.24432/C5F600), downloaded on demand and not redistributed. Run on 22 Nov 2026: 1-year horizon, 7,027 firm-years, 3.86% bankrupt. Logistic regression AUC 0.907; gradient boosting AUC 0.954 (5-fold CV). This sanity-checks the estimators on real ratios. It has no time index, and it is never combined with the synthetic results.

## 9. Limitations and model-risk notes

1. Synthetic data throughout. The generator encodes our own hypotheses about contagion and hidden leverage, so a model that finds them is partly circular.
2. Thirty test defaults give wide intervals (champion AUC 0.69–0.87).
3. A challenger beats the champion on test (§6). It is unresolved by design, pending a fresh window.
4. Trade dependencies are a single 2026 snapshot applied to history (residual look-ahead).
5. Historical PDs in dossiers are re-scored by the current model and are in-sample before 2025.
6. Calibration drifts with the cycle. A recalibration cadence and challenger process belong to a real model-risk framework.
7. Not an IRB or regulatory model. No automated decisions are taken on its output.
