# Repository audit (Phase 0, 22 November 2026)

**Baseline.** Commit `1b70d97` (v0.1.0). Backend: 48 tests pass (`pytest`, 63 s). Frontend: lint, type check, 8 tests and production build pass. `ruff` is clean. The headline model metrics in the v0.1 README were re-derived from `artifacts/evaluation.json` and match it (hazard GBM test AUC 0.8315, financial-only GBM 0.8365, network ablation ΔAUC −0.0019). Two full bootstraps under different Python hash seeds produced identical data hashes and metrics.

The rest of this note records what the audit found, what was fixed and in what order. Each fix is described in [DECISIONS_AND_LIMITATIONS.md](DECISIONS_AND_LIMITATIONS.md).

## 1. What works and is kept

| Area | Assessment |
|---|---|
| Synthetic data generator | Deterministic, seed-controlled, with ground truth kept separate from the product. Kept. |
| Ingestion, spreading, validation | Synonym/fuzzy mapping, unit scaling, identity checks and ×1000-slip detection all work and are tested. Kept. |
| Entity-resolution matcher | Sound design: blocking, 9 interpretable features, logistic matcher, trained on an independent universe, 100% auto-link precision. The model is kept; **how its decisions are applied was wrong** (finding 1). |
| Metrics panel, debt-schedule reconciliation | Point-in-time with respect to *effective* periods, and reconciliation by instrument and collateral class. Kept, but extended with recorded time (finding 2). |
| PD evaluation pipeline | Temporal splits, censoring-aware hazard model, baselines, cluster bootstrap, ablation and lead time. Kept, re-run under realistic information availability. |
| Exposure, connected groups, DebtRank, copula Monte Carlo, stress | Methodologically reasonable. Three accounting defects were found (findings 3–5). |
| Evidence packs, verifier, case workflow, four-eyes, audit chain | Working and tested. They are generalised into the shared evidence and workflow engine. |
| Cartographic-ledger UI | Strong information design. Its typography and density are kept; the brand and navigation are replaced. |

## 2. Substantive defects (fixed first)

1. **Uncertain entity matches became identities without review.** `IngestPipeline.resolve` returned the best candidate for matches sent to the analyst review queue (confidence 0.50–0.90, or a small margin). Every caller then linked holdings, registry filings, trade links, facilities and events to that candidate's group. Exposures, signals and models therefore used matches no analyst had confirmed. *Fix:* only `auto` and analyst-`confirmed` aliases link records. Pending aliases keep the proposal for the review queue, and the exposure awaiting confirmation is reported.
2. **Information availability (temporal leakage).** No source carried a *recorded* (received) date. The metrics panel, signals, dossiers and PD model all treated a quarter's borrower package as known at quarter end, although lenders receive packages 1–3 months later (later for late reporters). Model evaluation therefore used information that was not available at the decision date. *Fix:* sources now carry received or report dates, and the system has an explicit knowledge date. Every decision row uses the latest package received by its decision date (an as-of join on recorded time). The look-ahead version is re-run only as a sensitivity, so its effect is measured, not hidden.
3. **Non-accrual fund positions were excluded from look-through.** They were removed from both the fund's pool and the allocation. This re-allocated our back-leverage exposure to performing borrowers and hid exposure to the weakest ones. *Fix:* allocate across all positions and flag non-accrual ones.
4. **Unallocated look-through disappeared.** Positions on names that could not be resolved received no allocation, and the residual was not reported, so the sum of look-through exposure did not reconcile to back-leverage EAD. *Fix:* a book-level reconciliation reports allocated, unallocated (unresolved or pending review) and total back-leverage EAD.
5. **Missing PDs were handled three different ways.** Expected loss filled them with the median PD, the EAD-weighted PD with 0, and the priority score with 0.3. *Fix:* one declared assumption (median PD of scored obligors), disclosed with the count and EAD it applies to.
6. *(Already fixed in the previous session.)* The stress baseline used 10,000 scenarios against the Book's 20,000, so the same baseline showed two values.

## 3. Overstated or under-specified

* The v0.1 test AUC (0.83) is correct for its design, but that design assumed contemporaneous information (finding 2). Re-stated in [MODEL_CARD.md](MODEL_CARD.md).
* Relationships had no common representation, validity period or verification status. Trade dependencies are a single 2026 vendor snapshot applied to all of history, which was disclosed but not visible in the product.
* Signals had no lifecycle (new, reviewed, dismissed), no stated rationale or next step, and no observation date. Nothing measured whether an alert was useful.
* The anthropic and openai AI providers were never tested against live services. They are now documented as untested; local Ollama is tested.
* The Docker/PostgreSQL path was written but never executed.

## 4. Partially implemented

* Data import: reporting packages only. There was no general CSV import with row-level rejection reporting.
* Scenarios: built-in and custom parameter sets, but no sensitivity analysis or assumption register.
* Workflow: cases are tied to a single obligor and go straight to a memo. There was no investigation stage (findings, open questions, follow-ups) and no monitoring after approval.
* No measurement of the product's own value.
* No desktop packaging. Installers required Python and Node.js.

## 5. Implementation sequence

1. **Correctness:** fix findings 1–5. Add recorded time and a knowledge date, a relationship registry with validity and verification status, a metric-definition registry with input traces, and an exposure trace and reconciliation. Retrain and re-evaluate.
2. **Platform services:** a signal catalogue and triage lifecycle; investigations (findings, questions, tasks, report); a watchlist and monitoring; value realisation (measured events, declared baselines, transparent formulas); and CSV import with row-level rejections and a source and connector registry.
3. **Workspaces:** an overview and intelligence feed, entities and relationships, portfolios, financial analysis, investigations, scenarios with sensitivity, decision cases, evidence and models, data quality, settings and value.
4. **Brand:** a new identity and palette, navigation and a guided demo with one-click reset.
5. **AI:** a local Ollama provider (detection, model discovery, selection, test), grounding and verification, and adversarial tests.
6. **Desktop:** an Electron shell, packaged backend, per-session authentication, persistent user-data storage, backup and restore, and diagnostics.
7. **Release:** a Windows installer, CI and release workflows, and documentation, followed by end-to-end verification.
