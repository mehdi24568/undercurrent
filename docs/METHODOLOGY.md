# Methodology

How the **synthetic sandbox** calculates exposure, links names, analyses the network, runs stress tests and raises alerts. The rules of the real workspace are much simpler and stand in [REAL_DATA.md](REAL_DATA.md): sums of reported positions, one allocation rule and markdowns chosen by the user. None of the models below is applied to real companies. Credit models have their own document: [MODEL_CARD.md](MODEL_CARD.md). Measured results: [RESULTS.md](RESULTS.md).

Amounts are USD millions unless stated. Everything marked *assumption* was chosen by us, not estimated from data.

---

## 1. Exposure

Code: `analytics/ledger.py`, `analytics/exposure.py`. Tests: `test_ledger.py` (a small bank worked out by hand) and `test_analytics.py`.

### 1.1 The ledger

There is one line per source record. Everything the product calls an exposure is a sum of these lines, and each line has a bridge:

```
source amount + Σ named adjustments = exposure at default (EAD)
```

If a bridge does not close to zero, a test fails. Adjustments are: revaluation at the closing FX rate, credit conversion, close-out netting, collateral held against a netting set, add-on for future exposure, facility repaid or closed, and "already counted through the security itself".

| Pathway | Source amount | EAD |
|---|---|---|
| Direct loan | drawn (term loan) or commitment (revolver) | drawn + 50% of the undrawn revolver commitment |
| Bond holding | carrying amount | carrying amount |
| Letter of credit or guarantee issued | nominal | nominal × conversion factor: standby letter of credit 100%, performance guarantee 50%, documentary credit 20% |
| Derivative netting set | positive market values | max(net market value − collateral, 0) + 0.5% of notional |
| Fund we finance | our facility × s | our facility's EAD × s, where s = position par ÷ fund pool par |
| Fund interest we hold | our interest × s | our interest × s, where s = position value ÷ pool value |
| Token mirroring a counted security | carrying amount | 0, with a pointer to the counted line |

*Assumptions:* the conversion factors, the 0.5% add-on and the 50% drawdown.

### 1.2 Book total

```
book total = direct EAD
           + look-through EAD linked to companies
           + look-through EAD on names not linked yet
           + direct claims on parties that are not borrower groups
```

Every line is in exactly one of the four. In the sample data: 10,796.4 + 9,118.0 + 545.3 + 195.7 = 20,655.4. Confirming a name moves money from the third term to the second and leaves the total unchanged.

### 1.3 How double counting is prevented

* A fund facility is allocated to the fund's positions once. The fund is not added on top.
* All positions share in the allocation, including those on non-accrual, because our claim is on the whole pool.
* A token that represents a security we already hold counts as zero.
* Collateral and guarantees never add exposure. They split EAD into covered and uncovered parts, once per collateral pool and once per guarantee cap.
* Connected-group totals are a view. They are never added to the book.

### 1.4 Measures

| Measure | Meaning |
|---|---|
| Gross | Everything we could be owed before conversion factors, netting and protection |
| EAD | Gross after conversion factors and netting. The main measure |
| Committed | Loan commitments, drawn and undrawn |
| Contingent | Off-balance-sheet part: undrawn commitments, letters of credit, guarantees issued, derivative add-on |
| Look-through | EAD that reaches the borrower through funds we finance or hold |
| Legal | EAD where the borrower itself owes us. Look-through is excluded, because the fund is our debtor |
| Secured | Direct EAD covered by collateral with a valuation under 12 months old, after haircut |
| Unsecured | Direct EAD without collateral cover |
| Unvalued | Cover unknown: secured loans without a current valuation, and all look-through exposure |
| Guaranteed | Direct EAD, not already covered by collateral, that an eligible guarantee covers |
| Net | EAD less eligible collateral and guarantees. Unknown protection is not deducted |
| Economic | EAD after moving guaranteed amounts from borrower to guarantor. The moves net to zero |

### 1.5 Protection

A guarantee gives credit only if it is in force on the reporting date, a legal opinion on enforceability exists, and the guarantor is identified, not in default and not part of the borrower's own group. Otherwise the line is marked, with the reason. Collateral older than 12 months gives no credit. Collateral on which another creditor has filed is marked as contested.

### 1.6 Points that need attention

A line can carry one or more: name not linked, old FX rate, collateral value too old, secured but not valued, guarantee expired, guarantee gives no credit, collateral contested, position on non-accrual, carrying amount differs from nominal × price × FX. In the sample, 159 of 836 lines carry one.

### 1.7 Connected groups and large exposures

Companies under common control (ownership above 50%) form one borrower group. Groups are connected when one earns at least 50% of its revenue from the other. The connected total is compared with Tier 1 capital: 10% marks a large exposure and 25% the limit. The idea follows the Basel large-exposures standard ([LEX30](https://www.bis.org/basel_framework/chapter/LEX/30.htm)). Undercurrent is not a regulatory reporting tool.

Splitting a fund facility in proportion to par is an *economic* allocation. The product also shows a more conservative figure modelled on the Basel look-through for tranched structures ([Basel Committee, 2014](https://www.bis.org/publications/201404-standards-supervisory-framework-measuring-and-controlling-large-exposures.pdf)): our share of the senior tranche × min(tranche value, position nominal). It is shown per name, never summed across names and never added to the book. For the sample's main borrower it is 507.9 against 379.4 under pro-rata allocation.

### 1.8 The connected exposure view

Code: `services/connected.py`. Tests: `test_connected_view.py`.

The view calculates nothing new. Each step is a set of ledger lines, and a line belongs to one step only:

| Whole book | USD m | One company (Varrow) | USD m |
|---|---|---|---|
| Direct claims on companies | 10,796.4 | Direct claims | 194.7 |
| Direct claims on other parties | 195.7 | Through funds | 184.7 |
| *Direct view* | *10,992.1* | *Company total* | *379.4* |
| Through funds, linked | 9,118.0 | Connected companies | 65.1 |
| Through funds, name not linked | 545.3 | | |
| **Total** | **20,655.4** | **Connected exposure** | **444.5** |

Before a result leaves the server, a check counts the lines in all steps and compares the sum with the ledger. If a line appeared twice or the totals differed, the page would show it. Grouping companies regroups lines that are already counted, so for the whole book it adds nothing.

The connected step rests on a data vendor's estimate of revenue shares. It is marked as an inference, and the page says that nobody has confirmed legal control.

### 1.9 Do the records agree?

Code: `services/financial_analysis.py`. Five questions that are easy to confuse are answered separately:

1. Do the borrower's own debt schedule and balance sheet agree, within 2%?
2. Do fund reports or registry filings show claims the schedule does not list?
3. How much of those claims is our own exposure, and is it counted once?
4. Do our own records on this company need attention?
5. Could two of the outside records describe one financing?

A yes to the first says nothing about the second: consistent accounts can still be incomplete. An unexplained record can mean undisclosed debt, another borrower name, timing, or a lender outside the reporting group. It is reported as an open question, never as an error and never as a confirmed liability.

### 1.10 Currency

Contract amounts in EUR, GBP and CAD are converted at the closing rate of the reporting quarter. If the source system booked a different USD amount, the difference appears as an adjustment. A gap above 0.5% is flagged as an old rate.

---

## 2. Entity resolution

Code: `entities/resolution.py`, `services/resolution.py`. Tests: `test_ingestion_units.py`, `test_evidence_and_identity.py`, `test_reconciliation_api.py`.

1. **Legal identifier first.** A registration number or LEI settles the link if the name agrees. If the identifier points to one company and the name to another, a person decides.
2. **Normalise.** Case, punctuation, accents, legal forms ("G.m.b.H." → "gmbh") and common abbreviations.
3. **Block.** An index of rare words and first-word prefixes picks candidates, so not every pair is compared.
4. **Score.** Ten features: character similarity, word-order-insensitive similarity, shared words, rare-word overlap, first word, legal form, country, length gap, holding/SPV marker mismatch, registered address. A logistic regression turns them into a match probability.
5. **Decide.**

| Outcome | Rule | Effect |
|---|---|---|
| Linked automatically | probability ≥ 0.90 and at least 0.08 ahead of the next candidate | links the records |
| Review | probability ≥ 0.20, or a small lead | links **nothing** until a person confirms |
| Unmatched | below 0.20 | links nothing; the amount stays visible as "not linked" |

The matcher learns from 35,914 labelled pairs of a separate generated universe, so the sample data is out of sample.

**Decisions by people.** Confirming, choosing another company or rejecting is stored with before and after state, and can be undone. A merge of two groups is an overlay applied when the book is loaded. No source record is rewritten, so reversing a merge restores the earlier figures exactly. The product shows what a merge would do to exposure before anyone commits it. Nothing is merged automatically.

**How it is measured.** Precision, automatic recall, wrong links, false splits, review workload and whether the probability is honest, by source. Because the sample names are easier than real ones, a second benchmark uses sibling companies, names one letter apart, foreign namesakes, heavy noise and names missing from the registry. The matcher made 1 wrong link there in 1,605 names. Matching on cleaned names made 40.

**Limits.** Real data adds renames, trade names, transliteration and acquisitions, which neither set contains. Expect lower recall and more review.

---

## 3. Network and contagion

Code: `analytics/network.py`. Tests: `test_quant.py` checks chains, stars, diamonds and cycles with answers worked out by hand.

### 3.1 The graph

A typed, weighted, directed multigraph, rebuilt for each reporting date. Two relationships between the same pair are both kept, and several instruments of one type are summed.

| Edge | Direction | Weight |
|---|---|---|
| supplies | supplier → customer | supplier's revenue share from that customer |
| sponsors | sponsor → borrower | — |
| holds | fund → borrower | par |
| lends | our bank → borrower | direct EAD |
| finances | our bank → fund | facility EAD |
| invests | our bank → fund | value of the interest |
| claims | other secured party → borrower | registry filings |
| guarantees | guarantor → borrower | guaranteed amount |

The product reports degree, weighted degree, centrality, concentration, connected components, communities, the names most other borrowers depend on, and the most vulnerable names. **Centrality says how many depend on a name. It says nothing about whether that name will default.**

### 3.2 The relationship graph view

Code: `services/graph.py`. Tests: `test_connected_view.py`.

The view starts at one party and opens one branch at a time, so it never draws the whole network. Legal entities are folded into their company. Several records between the same two parties become one link that keeps every record. Each branch has a stated meaning, for example *the register states no amount*. Amounts of our exposure come from the ledger. Amounts that others report, such as a fund's par or a guarantee cap, are shown separately with their owner.

### 3.3 DebtRank

The propagation rule follows DebtRank (Battiston and others, *Scientific Reports* 2:541, 2012; formulation checked against [arXiv:1801.10487](https://arxiv.org/pdf/1801.10487), [arXiv:1802.00311](https://arxiv.org/pdf/1802.00311) and [arXiv:1602.03505](https://arxiv.org/pdf/1602.03505)).

* Each company has a stress level *h* between 0 and 1.
* If a customer is impaired, a supplier is hit in proportion to its dependence: `W = min(1, κ × revenue share)`. Shock travels customer → supplier.
* `h_j(t) = min(1, h_j(t−1) + Σ W_ij × h_i(t−1))`, summed over companies that became distressed in the previous step.
* A company passes stress on for exactly one step, then stops. This prevents endless echoes around cycles. It continues to *receive* stress.
* The process stops when nobody is newly distressed.

Differences from the original: the links are revenue dependence between companies, not interbank loans, and κ (default 0.6) stands in for capital buffers. That is an *assumption*. *h* is a relative impairment index. It is not a probability of default, and not a loss.

For funds we finance, borrower stress lowers the pool value. Our facility loses only what exceeds the fund's equity beneath it: performing loans at par, plus non-accrual loans at fair value, less senior debt.

---

## 4. Stress testing and loss simulation

Code: `analytics/stress.py`, `analytics/portfolio.py`, `services/scenarios.py`. Tests: `test_quant.py`, `test_analytics.py`, `test_reproducibility.py`.

### 4.1 From shock to result

1. EBITDA falls by the general, sector or company shock. Interest rises on the floating part: 85% for sponsor-backed borrowers and 50% for others (*assumption*).
2. Leverage, cover, margin, cash runway and covenant headroom are recalculated.
3. Fund marks fall by 2.5 years of spread duration × the spread change.
4. The PD model scores the stressed inputs. An input that no shock reaches keeps its value, and a missing input stays missing, so a scenario without shocks changes nothing.
5. The ledger is restated line by line: more of the undrawn commitments drawn, foreign-currency claims revalued, collateral cover cut.
6. Losses are simulated with the stressed PDs, exposures, recovery and correlation.
7. Value changes on bonds and fund interests are reported separately and never added to credit losses.

**Stress never lowers a PD.** The model has no monotonic constraints, so a stressed score can come out slightly below the baseline. In the severe scenario that happens for 11 of 350 companies. The product then keeps the baseline PD and says how many companies this affected.

Nine scenarios are built in: baseline, higher rates, auto and industrial downturn, consumer recession, severe global downturn, collateral repricing, commitment drawdown, fund NAV fall and a weaker dollar. They are narratives we wrote, not supervisory scenarios. Users can define their own.

A stored run keeps every parameter, the seed and a fingerprint of the model, inputs and ledger. *Reproduce* runs it again and compares the results. The fingerprint includes the version of the stress method. After a change of data or method, older runs stay readable and are marked as such.

### 4.2 Simulation

| Item | Choice |
|---|---|
| Random variable | One default indicator per company. The marginal probability is the model PD, whatever the copula |
| Dependence | One global and one sector factor. Asset correlation 0.18, of which 40% is sector-specific, so 0.18 within a sector and 0.108 across sectors (*assumption*) |
| Copula | Gaussian by default. Student-t with 5 degrees of freedom as an alternative with joint extremes |
| Loss given default | Fixed: super senior 25%, first lien 35%, second lien 55%, unsecured 60%, look-through 40% (*assumption*) |
| Fund facilities | Bank share × max(0, pool loss − fund equity), capped at our EAD |
| Contagion | Suppliers of defaulted customers default with added probability, two rounds. This raises PDs above the model's, so results are always shown with and without it, on the same random numbers |
| Sampling | Plain Monte Carlo, 20,000 scenarios, fixed seed |
| Reported | Expected loss, 95%, 99% and 99.9% quantiles, mean loss beyond 97.5% and 99%, contribution by company, sensitivity |
| Precision | Standard errors for means and distribution-free 95% intervals for quantiles |

**Checks.** Expected loss is compared with plain arithmetic, Σ PD × EAD × LGD: 125.8 against 126.5 simulated, 1.1 standard errors apart. Tests confirm the marginal default rates, the correlation of the latent variables, fatter joint tails under the Student-t copula, and convergence.

**Who the worst years are made of.** The worst 1% of years are those whose loss is at or above the 99% loss: 200 of 20,000. A company's contribution is its average loss in those years. The contributions add up to expected shortfall, which a test checks. A large contribution comes from exposure, default probability and links together. It does not predict that the company will default.

**Which shock does the damage.** Each shock is applied alone to today's book, with the same random draws. What the shocks add when they act together is shown as its own row and never spread over the others.

**Reading the result.** Intervals cover sampling error only. They do not say whether PDs, correlation or recoveries are right. The distribution follows from stated assumptions on synthetic data. It is not a forecast of losses.

---

## 5. Early-warning alerts

Code: `analytics/signals.py`, `analytics/signal_catalog.py`, `analytics/backtest.py`.

Thirty rules cover default probability, covenants, earnings quality, liquidity, market marks, undisclosed financing, dependence, events, exposure changes and protection. Each is a fixed rule with a stated **basis**: observed, calculated, model or reconciliation. Each alert says what changed, when, which company and amount are affected, why it matters, what evidence supports it, how reliable the rule has been and what to check next.

**Review order.** Priority = 100 × (0.45 risk + 0.30 impact + 0.25 corroborating evidence). The weights are *assumptions*.

**Backtest.** Alerts are rebuilt for each quarter from 2024Q1 to 2025Q3 using what was known then, with a model that had not seen those quarters. An alert is correct if the company defaults within four quarters. Intervals resample companies, because one company contributes several quarters. Rules that do not try to predict default, such as concentration or missing documents, are not judged on it. Rules with few cases get no verdict.

| Alert level | Per quarter | Precision | Recall |
|---|---|---|---|
| At least one critical | 29 | 19.4% | 51.3% |
| At least one high or critical | 102 | 8.7% | 81.6% |
| Any | 195 | 5.0% | 89.5% |

"Any alert" is far too broad to work through, which is why the order of the queue matters more than the number of alerts. Some rules, such as *covenant breach* and *management change*, had no default behind them in this window. The product shows that too.

Thresholds are review thresholds chosen for this product. They are not regulatory standards.

---

## 6. Credit timeline

Code: `services/timeline.py`. Tests: `test_timeline.py`.

Three kinds of entry are never mixed. *Observed*: a source record says so. *Calculated*: arithmetic on records crossed a stated rule. *Model*: an estimate, not an outcome.

| Date | Meaning |
|---|---|
| Happened | The day, or the end of the quarter, that the entry describes |
| Reported | When the source gave it to us. If the source does not say, the field is empty and the reason is shown |
| We knew | The first decision date on which the system could use it |

**Two readings of the model.** Today's model has learned from the quarters shown, so its curve describes them with hindsight. The question *when did the model begin to see it?* is answered only with the evaluation model: trained on decisions up to 2022, calibrated on 2023 and never updated. It starts in the first quarter of 2024. For Varrow it stood at 7.5% then, passed 10% in March 2025, fell back, and passed 10% again in March 2026. It now says 16.7%, today's model 31.2%.

**What is missing is said.** No credit event on record means no record, not that nothing happened. Calculated and model alerts are stored for eight quarters, so an older condition may have begun earlier.
