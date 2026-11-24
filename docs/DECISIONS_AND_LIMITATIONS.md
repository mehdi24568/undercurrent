# Decisions and limitations

This file records the significant product, architecture and quantitative decisions in v0.2, with their trade-offs, and everything that is unresolved, unverified or simulated. It is meant to be read before Undercurrent is presented or extended.

## A. Product decisions

| # | Decision | Reasoning | Trade-off |
|---|---|---|---|
| P1 | Reposition from "connected-exposure early warning" to a **financial intelligence and decision platform**, keeping connected exposure as the flagship workflow | The engine (entities, relationships, recorded time, evidence, workflow) serves due diligence, counterparty assessment and portfolio review as well as credit monitoring | Broader promise; only the credit and portfolio workflows are deep in v0.2 |
| P2 | Positioning line kept: *See what connects. Understand what changes. Act with evidence.* | It states the three capabilities that distinguish the product (relationships, change detection, evidence) | — |
| P3 | Workspaces built on one engine: Overview, Intelligence feed, Portfolios, Entities & relationships, Financial analysis, Scenarios, Investigations, Decision cases, Evidence & models, Data quality, Value realisation, Settings | Each has a defined user, job and output, and reads the same data | No "Analytics Lab": there is no lab functionality worth exposing yet, and an empty page would be theatre |
| P4 | Investigations are analytical, not AML | Relationship and anomaly analysis is useful for due diligence, but regulated financial-crime work needs its own controls | Stated in the UI and in SECURITY.md |
| P5 | Value realisation separates measured, calculated, estimated and unmeasured results | Prevents the common failure of presenting identified exposure as losses avoided | Less impressive headline numbers, more defensible ones |
| P6 | Market and event intelligence is a connector registry, not a feed | No licensed data is available; a fake "live" feed would be misleading | Freshness is shown per source; external connectors are listed as not configured |

## B. Architecture decisions

See [ARCHITECTURE.md §4](ARCHITECTURE.md). The most consequential:

* **Recorded time** (received and report dates, knowledge date, as-of join) rather than effective time only. It is necessary for honest evaluation and for "what did we know, when".
* **Relationship registry as a view** over canonical tables, so relationships cannot drift from the data.
* **Pending entity matches link nothing**; their exposure appears as *unallocated look-through* until reviewed.
* **Electron + PyInstaller one-folder bundle** reuses the web UI and Python analytics unchanged. A per-session token plus loopback binding secures the local service.
* **No new infrastructure.** No graph database, queue or microservices: at this scale NetworkX and an in-process state are sufficient, and the code stays explainable.

## C. Quantitative decisions

| # | Decision | Reasoning |
|---|---|---|
| Q1 | Evaluate under realistic information availability (knowledge frame) | v0.1's contemporaneous design inflated test AUC by about 0.034 and PR-AUC by about 0.11 (measured, see [MODEL_CARD.md §3](MODEL_CARD.md)) |
| Q2 | Keep the pre-registered champion although a challenger wins on test | Selecting on the test set would invalidate it; recorded for re-validation on a fresh window |
| Q3 | Allocate look-through across all fund positions, non-accrual included | Excluding them shifted exposure onto performing names and hid exposure to the weakest borrowers |
| Q4 | One declared rule for missing PDs (median scored PD), disclosed with count and EAD | v0.1 used three inconsistent rules |
| Q5 | Expected loss on performing obligors only; defaulted exposure reported separately | A 12-month PD is meaningless for exposure already in default |
| Q6 | Mis-cited figures block factual claims | Two sources can disagree; a factual claim must cite the source it uses |
| Q7 | Retrieval-first answering for local models | Small local models call tools unreliably; deterministic retrieval keeps answers grounded and verifiable |

## D. Corrections made in v0.2 (from the audit)

1. Uncertain entity matches were linked before review. Fixed and tested.
2. Information availability: models, signals and dossiers used packages before they were received. Fixed with recorded time; the effect is measured.
3. Non-accrual positions were excluded from look-through. Fixed and tested.
4. Unallocated look-through was invisible. There is now a reconciliation line, with a test that every unit of back-leverage EAD is allocated exactly once.
5. Inconsistent missing-PD handling. Fixed and tested.
6. The stress baseline used a different number of scenarios from the book. Fixed.
7. Mis-citation was only a warning. It now blocks evidence-bound claims.

## E. Known limitations

**Data and models**
* All data is synthetic. Results measure the recovery of a known generating process, not real-world performance.
* Thirty defaulting groups in the test window: confidence intervals are wide (champion AUC 0.69–0.87).
* The champion is outperformed by a regularised logistic regression on the test window (unresolved by design).
* The trade-dependency snapshot (2026) is applied to all history (residual look-ahead, disclosed).
* Covenant terms and waiver resets are modelled. The compliance certificate is authoritative.
* LGDs, correlation, contagion strength and CCF are assumptions, not estimates. The Scenarios page shows sensitivity to them.
* Fund positions on unresolved names are outside the simulated pool loss (fund cushions use the full pool).
* The look-through-only segment is over-predicted (fund-reported metrics are coarser than packages).

**AI**
* Local models were tested with Ollama 0.40.16 on this machine (CPU inference): `qwen3:1.7b` and `qwen3:4b`. Measured results are in the release notes ([CHANGELOG.md](../CHANGELOG.md)). On CPU, `qwen3:4b` exceeded the 300-second timeout on evidence-heavy prompts, and the platform fell back to deterministic output with a warning.
* Verification checks numbers and citations, not semantics: a model can still misdescribe a correctly cited figure (for example, "a 17-day increase in the fourth quarter" for "+17 days over four quarters"). Human review remains essential.
* Anthropic and OpenAI-compatible providers exist for server deployments but were **not tested against live services** in this release.

**Platform**
* Demo sign-in has no passwords, and there is no SSO or MFA. There is no multi-tenancy, encryption at rest or rate limiting.
* Background jobs run in-process. A full demo rebuild blocks the dataset for one to two minutes.
* The Docker/PostgreSQL path is maintained but was **not executed** in this development environment.
* Installers are **unsigned**. Windows SmartScreen and macOS Gatekeeper will warn. macOS and Linux builds are configured but **not built or tested** here (they need those operating systems or CI runners).
* The Windows installer was verified with silent install, launch, restart, upgrade and uninstall on one Windows 11 machine ([RELEASE.md](RELEASE.md)). Interactive setup screens, custom install folders and other Windows versions were not tested.
* Windows' 260-character path limit: the backend bundle must be built from a short folder, and a very long custom install folder could break it.
* On quit, the desktop shell ends the backend process tree rather than asking it to shut down. Committed data is safe (SQLite transactions), but a request in flight is lost.
* Elapsed-time value metrics are not effort measurements.

## F. Before use with real institutional data

1. Re-develop and validate models on real outcomes, with an independent model-risk review, a fresh out-of-time window, calibration monitoring and a challenger process.
2. Replace synthetic feeds with governed connectors (loan system, fund reports, registry, filings), each with data contracts, freshness monitoring and licence controls.
3. Add enterprise identity (SSO or OIDC, MFA), row-level entitlements, encryption at rest, WORM audit storage and centralised logging.
4. Run a penetration test and a privacy impact assessment, and set retention policies.
5. Measure value against a documented pre-pilot baseline (see [VALUE_REALISATION.md](VALUE_REALISATION.md)).
6. Code-sign the installers and establish an update channel.
