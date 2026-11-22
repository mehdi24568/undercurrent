# Roadmap

Undercurrent grows outward from one workflow, **Signal → Exposure → Contagion → Evidence → Decision**. Each stage below is gated on evidence from the previous one, not on feature count.

## v0.1 — Demonstrable core (this repository)
- Synthetic, coherent lender universe (companies, sponsors, funds, lenders, facilities, collateral, quarterly financials 2018Q1–2026Q3) with clearly labelled provenance.
- Multi-source raw records → validation → entity resolution (learned matcher + review queue) → canonical store.
- Ratios, covenant tests and headroom; direct, look-through and connected-group exposure; concentrations (HHI).
- Discrete-time hazard PD model (PD term structure), baselines, calibration, temporal hold-out evaluation, network-feature ablation; anomaly detection; hidden-leverage reconciliation.
- Exposure and dependency graph, Basel-LEX-style connected groups, DebtRank contagion, correlated-default Monte Carlo with and without contagion, stress scenarios.
- Case workspace: memo drafting by LLM (Anthropic or OpenAI-compatible, both optional) or a deterministic composer; claim typing; numeric verification; four-eyes approval; audit log; Markdown/HTML export.
- Reporting-package upload (CSV/XLSX) with line-item mapping and analyst confirmation.
- Optional SEC EDGAR XBRL connector (public companies), optional public bankruptcy benchmark.

## v0.2 — Pilot readiness (≈ 8 weeks)
- **Ingestion adapters** for real formats: loan-system extracts, borrowing-base templates from 3–5 common fund formats, lien-search exports.
- **Unstructured extraction**: compliance certificates and financial statements from PDF via LLM with field-level provenance (page and bounding box) and a mandatory review step.
- **Credit-agreement covenant definitions**: per-facility EBITDA definitions, add-back caps, equity-cure tracking.
- **PD prior blending** with consensus PDs (e.g. Credit Benchmark) where licensed.
- Alembic migrations, PostgreSQL as default, SSO (OIDC), row-level data isolation per business unit.

## v0.3 — Learning from the client (pilot weeks 1–12)
- Re-estimate the hazard model on the client's watchlist and default history; recalibrate; independent model validation pack.
- Measure lead time and precision@k against the bank's real watchlist decisions; tune the priority score to analyst capacity.
- Feedback loop: analyst dispositions on alerts and ER merges become training labels.
- Contagion weights learned from observed co-deterioration rather than assumed.

## v1.0 — Product
- Continuous monitoring with event ingestion (news, filings, lien filings) and alert SLAs.
- Large-exposure monitoring pack (connected groups, thresholds, breach workflow) aligned with the bank's regulatory reporting definitions.
- Cross-lender mark-dispersion signal for publicly disclosed BDC holdings (EDGAR schedules of investments).
- Scenario library aligned with supervisory exercises (e.g. BoE SWES-style narratives), with an audit trail for scenario assumptions.
- Deployment: Helm chart, SOC 2 controls, dependency SBOM.

## Explicitly not on the roadmap
Automated credit decisions, trading, AML/sanctions screening, consumer credit.

## Research backlog (do only if evidence justifies)
- Graph neural networks for contagion weights: only with real multi-lender panels large enough to validate out of sample.
- Sequence models over reporting histories: v0.1 evaluation shows no gain over gradient boosting on this data size (see MODEL_EVALUATION.md).
- Bayesian hierarchical PDs for sparse sectors.
