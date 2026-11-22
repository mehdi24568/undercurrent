# Product Thesis — Undercurrent

**Financial intelligence and decision platform.** *See what connects. Understand what changes. Act with evidence.*

## v0.2 positioning

Undercurrent began (v0.1) as connected-exposure early warning for credit portfolios. That remains the **flagship workflow** and the sharpest wedge: a bank that finances funds which lend to the same companies it lends to cannot see its true exposure one facility at a time. The engine built for it, however, is general. It resolves entities across sources, keeps both effective and recorded time, registers relationships with their provenance, centralises financial calculations with traces, detects and triages changes, and carries evidence through investigation to a reviewed decision. The same engine serves:

| User | Job | First workspace |
|---|---|---|
| Credit and portfolio risk analysts | Monitor exposure (direct and through funds), detect deterioration, decide on watchlist actions | Overview, Portfolios, Intelligence feed, Decision cases |
| Investment and due-diligence analysts | Assemble a company's financial condition, connections and discrepancies; document findings | Financial analysis, Entities & relationships, Investigations |
| Counterparty and corporate intelligence analysts | Map groups, sponsors, funds and secured parties around a counterparty | Entities & relationships, Investigations |
| Monitoring and governance professionals | Review decisions, evidence, models and the value of the work | Decision cases, Evidence & models, Value realisation |

The platform's distinctive combination: **relationship intelligence + recorded-time discipline + traceable calculations + evidence verification + a governed decision workflow**, with AI optional, local and verified. The rest of this document is the original v0.1 thesis for the flagship workflow. Its market evidence and wedge still hold.

---

*Working name "Project Aegis" retired: "Aegis" is generic, and the product is about what moves under the surface: the obligations, claims and dependencies a lender cannot see one facility at a time.*

---

## 1. The thesis in one paragraph

Lenders already have plenty of tools that score each borrower in isolation. What they lack is the network view of their own book: *if this obligor fails, what do we actually lose, through which paths, and how sure are we?* For a bank that lends both directly to companies and to the private credit funds that lend to the same companies, the honest answer currently needs four systems and a week. Undercurrent resolves entities across those sources, builds the exposure and dependency graph, finds deterioration early, and puts direct, look-through and connected exposure, contagion paths, collateral conflicts and a verified, evidence-cited watchlist memo in one workspace. A human makes the decision.

## 2. Customer, user, problem

| | |
|---|---|
| **Primary customer** | Credit risk / credit portfolio management at a bank with **both** a direct corporate or leveraged-lending book **and** an NBFI / fund-finance book (back-leverage, NAV and subscription facilities to private credit funds and BDC-like vehicles). |
| **Primary user** | The **early-warning / portfolio monitoring analyst** who owns the quarterly review cycle and the watchlist pipeline. |
| **Secondary users** | **Senior credit officer** (reviews and approves watchlist actions under four-eyes); **fund-finance risk manager** (look-through and borrowing-base concentration); **head of portfolio management** (concentration, stress, large exposures). |
| **Most valuable problem** | Exposure to a deteriorating obligor is **understated and discovered late**, because (a) indirect exposure through financed funds sits in a different system, (b) connected counterparties (control, economic interdependence) are maintained by hand, (c) other lenders' claims on the same collateral and off-balance-sheet financing do not appear in borrower-reported debt, and (d) signals are reviewed per obligor without their network context. |
| **Why now** | NBFI lending is ~12% of US bank loans and the fastest-growing segment; First Brands / Tricolor / MFS showed the cost of unseen claims; IMF, Fed and BoE name interconnectedness and opacity as the monitoring gap (see [COMPETITIVE_RESEARCH.md](COMPETITIVE_RESEARCH.md)). |

### Today's workflow (and where it breaks)
1. Borrower compliance packages arrive quarterly, 45–90 days after period end. Analysts re-key them into spreadsheets or spreading tools. *Breaks:* slow; borrower-specific EBITDA definitions; add-backs are rarely tracked over time.
2. Covenant tests are recomputed by hand. *Breaks:* a breach is a **late** signal; headroom erosion is the early one.
3. Fund-finance teams receive borrowing-base and investor reports listing each fund's underlying loans. *Breaks:* nobody joins these to the direct book, so overlapping exposure to the same borrower or sponsor goes unseen.
4. Connected-client groups for large-exposure purposes are curated manually. *Breaks:* economic interdependence (key customers and suppliers) is rarely captured.
5. Lien searches happen at origination. *Breaks:* new claims on the same collateral are not monitored against reported debt.
6. Watchlist memos are assembled by hand from all of the above. *Breaks:* hours per memo, numbers copied by hand, weak audit trail.

## 3. Value proposition

> **Not another PD score.** Undercurrent tells a lender what an obligor's failure would cost *it*, through which paths, and why, with every number traceable to a source.

Five capabilities, one workflow:

1. **Resolve.** Entity resolution across loan-system, fund look-through, collateral-registry and borrower-reported records, with match confidence, reasons and an analyst review queue.
2. **Aggregate.** Direct + look-through + connected-group exposure (Basel LEX logic: control and economic interdependence), with concentrations by sponsor, sector and geography.
3. **Detect.** A calibrated hazard model (PD term structure), covenant-headroom trajectories, financial-behaviour anomalies (receivables vs. revenue, add-back creep) and **hidden-leverage reconciliation**: claims observed elsewhere in the network versus debt the borrower reports.
4. **Propagate.** DebtRank-style contagion over economic dependencies, plus a correlated-default Monte Carlo *with and without* contagion, so the analyst can see how much tail risk comes from interconnection.
5. **Decide.** A case workspace where AI drafts a structured memo. Every claim is typed (observed / calculated / model / inference / hypothesis / recommendation / missing), every number is checked against the evidence store, and approval needs a second person.

## 4. The core end-to-end workflow (v0.1)

**Signal → Exposure → Contagion → Evidence → Decision**

1. **Morning queue.** The analyst opens *Signals*: obligors ranked by a priority score (PD change × exposure × network centrality), each with its reasons.
2. **Dossier.** The top alert opens: spread financials, ratio trends, covenant headroom, PD term structure with driver attribution, and a **reconciliation panel** showing other lenders' claims and off-balance-sheet financing against reported debt.
3. **Exposure.** Direct exposure is shown next to look-through exposure via financed funds, and rolled up to the connected group. This is often a material multiple of the direct number.
4. **Network.** The obligor's neighbourhood: ownership, sponsor, key customers and suppliers, co-lenders and funds. *Simulate default* propagates stress and lists the other borrowers in the book that are hit.
5. **Stress.** Apply a scenario (rates, sector EBITDA shocks, correlation, recovery haircut) and compare portfolio loss distributions with and without contagion.
6. **Case & memo.** Open a case and generate a memo, from an LLM if one is configured or from the deterministic composer if not. The verifier checks every figure; the analyst edits and submits.
7. **Approval & export.** A credit officer approves or returns the case (four-eyes enforced). The approved memo exports with its evidence appendix and is recorded in the audit log.

## 5. Measurable outcomes

| Outcome | Metric | Measurable in this release? |
|---|---|---|
| Earlier warning | Median quarters between first alert and default, vs. a covenant-breach baseline | Yes, on the synthetic panel (temporal hold-out) |
| Analyst capacity used well | Precision@k of the alert queue at a realistic k per quarter | Yes, synthetic |
| Exposure completeness | Share of exposure to watchlist names that is indirect (look-through) | Yes, synthetic; real only with client data |
| Hidden-leverage detection | Recall of injected off-balance-sheet / multiply-pledged cases | Yes, synthetic ground truth |
| Entity-resolution quality | Pairwise precision / recall / F1 on noisy multi-source records | Yes, synthetic ground truth |
| Memo turnaround & integrity | Time to draft; share of numeric claims verified against evidence | Verification rate yes; time saved needs a pilot |
| Real-world predictive validity | Discrimination / calibration on a public bankruptcy dataset | Optional benchmark script (public data) |

**We do not claim** real-bank performance from synthetic benchmarks. See [MODEL_EVALUATION.md](MODEL_EVALUATION.md).

## 6. Why existing solutions fall short *for this workflow*

- **Entity-level EWS (Moody's EDF-X, MSCI | Moody's, SAS)** score obligors well but know nothing of *your* look-through exposure or other lenders' claims.
- **Portfolio monitoring (iLEVEL, Allvue, Chronograph, Oxane)** collect and spread data for a single book; cross-book overlap and contagion are out of scope.
- **Graph platforms (Quantexa)** resolve entities and draw networks but are not credit-analytics engines (covenants, PD term structure, stress, tranche loss on back-leverage), and are typically large deployments.
- **AI research tools (Hebbia, Rogo)** summarise documents but own no risk model or exposure graph, so they cannot verify the numbers they write.

## 7. Positioning

*For credit portfolio teams at banks that lend both to companies and to the funds that lend to them, Undercurrent is the connected-exposure early-warning workspace that shows what a borrower's failure would really cost, unlike entity-level EWS or portfolio-monitoring tools that see one facility, one fund, one book at a time.*

## 8. Deliberately excluded from v0.1

- Origination, underwriting and **automated credit decisions**. Undercurrent recommends; people decide.
- Valuation marks production, trading and market data.
- AML / sanctions screening (different buyer and regulatory regime).
- Unstructured PDF/OCR extraction in the core path. v0.1 ingests structured reporting packages (CSV/XLSX) with line-item mapping; LLM extraction is a roadmap item.
- Live third-party data feeds. EDGAR is an optional connector; the demo runs offline.
- Regulatory large-exposure *reporting* (COREP/FR Y-15). We compute LEX-style groups and thresholds for monitoring, not for filing.
- Multi-tenant SaaS operations.

## 9. Realistic first deployment

A **12-week shadow pilot** inside one bank's VPC with its leveraged-lending and fund-finance teams:
- Inputs: loan-system extract (CSV), fund borrowing-base / look-through reports (XLSX), compliance certificates (template XLSX), lien-search exports, the internal watchlist history.
- Success criteria agreed up front: lead time and precision@k against the bank's own watchlist decisions; share of look-through exposure surfaced; ER precision on a hand-labelled sample; memo verification rate.
- Governance: model risk management review of the PD model (documentation in `docs/MODEL_EVALUATION.md` is written in that spirit); no production decisioning.

## 10. Known limitations of the thesis

- Look-through needs fund reporting granular enough to name each borrower. Reporting lags fund NAV by a quarter or more.
- Hidden-leverage detection is only as good as the external claims data (lien filings, other lenders' disclosures). Off-balance-sheet structures that leave no trace remain invisible.
- Economic-interdependence weights (customer and supplier shares) are often estimated. Contagion results are scenario analysis, not forecasts.
- The demo universe is synthetic. Every company, fund, sponsor and lender in it is fictional.
