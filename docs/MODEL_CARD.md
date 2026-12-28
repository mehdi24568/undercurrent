# Model card

**Version 0.4.0**, model unchanged since 0.3.0. Model in use: `hazard-gbm-9fda960c43`, trained on the bundled synthetic data (seed `20261122`, 600 generated groups, 2018Q1–2026Q3, information received to 20 November 2026).

All tables are in [RESULTS.md](RESULTS.md), which `scripts/report_results.py` generates from the evaluation file. This document explains how to read them.

> **Synthetic data.** Every result shows how well a method recovers a known, generated process. Real defaults are rarer, noisier and partly driven by information no dataset contains. These results validate the pipeline and the evaluation design. They do not validate a business case, and they are not regulatory model validation.

---

## 1. Use

| | |
|---|---|
| **Purpose** | Order companies for review, and estimate the probability of default over one to eight quarters |
| **Users** | Credit and portfolio analysts, reviewed by credit officers |
| **May inform** | Review priority, watchlist recommendations, scenario inputs |
| **Must not decide** | Credit approval, pricing, provisioning, regulatory capital, or anything automatic |
| **Out of scope** | Real portfolios until redeveloped on real outcomes, retail credit, sovereigns, financial institutions |

## 2. What the numbers mean

| Term | Meaning here |
|---|---|
| Default | First quarter with a payment default, distressed exchange or insolvency event recorded for the group |
| Horizon | Four quarters after the decision date for the headline figure |
| Risk score | The raw model output. Used only to order companies |
| Estimated PD | The score after calibration on 2023 outcomes. **On the test period it is too high on average** |
| Observed frequency | Share of companies that defaulted within the horizon |
| Scenario PD | The model applied to stressed inputs. It depends on the scenario and is not a forecast |

## 3. Data available at each decision

Lenders receive quarterly packages 20 to 52 days after quarter end, and late reporters take about four months. Each record carries the date it was received, and each decision row uses only what had arrived.

| Information | Available at decision date |
|---|---|
| Borrower packages, debt schedules, fund reports, and tests built on them | Latest period **received** |
| Loan balances, payment events, registry filings, base rate, credit spread | Real time |
| GDP growth | One quarter later |
| Trade dependencies (one 2026 snapshot) | Applied to all history. **A known, remaining look-ahead** |

`test_knowledge_frame_uses_only_information_received_by_the_decision_date` checks this. If reports had been treated as known at quarter end, AUC would read 0.825 instead of 0.803, and PR-AUC 0.233 instead of 0.178.

## 4. Features

Forty-nine: 42 financial and 7 network or hidden-debt features.

| Family | Examples |
|---|---|
| Leverage and cover | Net leverage on adjusted and reported EBITDA, interest cover, cash runway, change over a year |
| Earnings quality | Add-backs, cash conversion, days sales outstanding, unexplained cash movement |
| Covenants and liquidity | Headroom on both bases, revolver use |
| Market | Lowest and average fund mark, disagreement between funds |
| Network and hidden debt | Distressed customers, largest customer, sponsor's recent defaults, claims missing from the debt schedule |
| Context | Sector, size, base rate, GDP growth, credit spread |

**Missing values** stay missing. LightGBM handles them directly. Linear and neural models use the training median plus a missing indicator. Values are never filled in for display.

**Imbalance.** Defaults are 2–5% of rows. There is no resampling and no class weighting, because both would distort the probabilities. Judge the models by PR-AUC and by precision and recall at stated cut-offs, not by accuracy.

## 5. Evaluation protocol

| Split | Decision quarters | Rows | Followed by default |
|---|---|---|---|
| Train | 2018Q4–2022Q4 | 5,884 | 227 |
| Validate, calibrate | 2023Q1–2023Q4 | 1,423 | 72 |
| **Test** | **2024Q1–2025Q3** | **2,528** | **76, from 29 companies** |

* The model in use is a **discrete-time hazard model**: one row per company, decision date and horizon of one to eight quarters. Horizons whose outcome is not known yet are dropped, not marked as "no default". Multiplying the survival probabilities gives the default curve.
* Gradient boosting (LightGBM), Platt calibration, fixed seeds, single version identifier derived from the data fingerprint.
* Rivals on the same rows: six-ratio scorecard, full logistic regression, random forest, gradient boosting with and without network features, neural network, the bank's internal grade, and a covenant-breach rule.
* Intervals resample companies, because rows of one company are not independent.
* After evaluation, a production version is refitted on data to 2024Q4 and calibrated on 2025. The alert backtest uses the *evaluation* version, which had not seen the test quarters.

## 6. What the results say

1. **The simpler model did better on the test.** Logistic regression reached AUC 0.862 and PR-AUC 0.275. The model in use reached 0.803 and 0.178. The intervals overlap (0.81–0.91 and 0.70–0.89). The model in use was chosen beforehand, for its default curve and its validation result (0.855 against 0.851). It is not swapped on test results, because that would turn the test into training. Both need a fresh period.
2. **Ranking is more dependable than level.** Mean PD is 5.0% against 3.0% observed: 1.65 times too high, with a calibration slope of 0.81. Read PDs as estimates that need recalibration, not as calibrated probabilities. The six-ratio scorecard is overconfident too, at 1.52 times.
3. **Network features do not measurably help prediction.** The change in AUC is +0.010, with an interval of −0.002 to +0.023. Their value lies in exposure, contagion and finding undisclosed debt, which are measured separately.
4. **Thresholds are a trade-off.** At PD ≥ 5%, 66% of defaults are caught with 8.5% precision. At PD ≥ 20%, 47% are caught with 22% precision. These are review thresholds, not regulatory standards.
5. **Warning time.** PD ≥ 5% flagged 19 of 29 defaulting companies in the eight quarters before default. Covenant breaches flagged 6.
6. **Segments differ.** For companies known only through fund reports, the mean PD is 6.3% against 2.6% observed. Consumer retail has an AUC of only 0.61. Sectors with fewer than five defaults are not evaluated.
7. **Stability.** AUC by quarter lies between 0.78 and 0.84. The population stability index is 0.05.
8. **Missing packages.** Removing packages for a random quarter of rows changes AUC from 0.803 to 0.807, which is noise.

Most important features by gain: sector 12%, size 11%, interest cover 8%, leverage 7%, lowest fund mark 6%, revolver use 5%, days sales outstanding 5%. The weight on sector reflects stress episodes in the generator. On real data it would need a review of its own.

Explanations are TreeSHAP contributions in log-odds. They describe the model, not causes.

## 7. Other models

* **Unusual reporting:** isolation forest on seven reporting features. The planted cases are strong on purpose, so read the results as a functional test.
* **Entity matching, contagion and loss simulation:** [METHODOLOGY.md](METHODOLOGY.md).

## 8. Public benchmark

`python scripts/benchmark_public.py` applies the same kinds of estimator to the UCI Polish bankruptcy dataset ([DOI 10.24432/C5F600](https://doi.org/10.24432/C5F600)). It is downloaded on demand and not redistributed. Repeated on 28 December 2026: one-year horizon, 7,027 company-years, 271 bankruptcies, five-fold cross-validation.

| Estimator | AUC | PR-AUC | Brier |
|---|---|---|---|
| Logistic regression | 0.907 | 0.643 | 0.0204 |
| Gradient boosting | 0.954 | 0.770 | 0.0159 |

This shows that the estimators work on real financial ratios. It uses other features, another country and period, and has no time index. It is **not** evidence for Undercurrent's PD model, and the two results are never combined.

## 9. Limitations

1. The generator contains our own ideas about contagion and hidden debt. A model that finds them is partly circular.
2. 29 defaulting companies give wide intervals.
3. A rival beats the model in use. This stays open until there is a fresh period.
4. No monotonic constraints: a worse ratio can lower a PD slightly. In stress tests the baseline PD is used as a floor, and the number of affected companies is shown.
5. PDs shown for quarters before 2025 come from the current model, which was trained on them. They are not a track record.
6. Trade dependencies are one snapshot applied to all years.
7. Independent validation, a recalibration schedule and monitoring on live outcomes would be needed before any real use.
