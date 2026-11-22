# Roadmap

Undercurrent grows outward from one engine (entities, recorded time, relationships, calculations, signals, evidence, workflow) and from one flagship workflow: **Signal → Exposure → Contagion → Evidence → Decision**. Each stage is gated on evidence from the previous one, not on feature count.

## v0.1 — Demonstrable core (delivered)
Synthetic lender universe; ingestion, validation and learned entity resolution; ratios and covenants; direct, look-through and connected-group exposure; hazard PD model with temporal evaluation; anomaly detection; hidden-leverage reconciliation; DebtRank contagion; copula Monte Carlo; stress scenarios; evidence-verified memos; four-eyes cases; audit log.

## v0.2 — Financial intelligence platform (this release)
- Correctness: identity confirmation before linking, recorded time and a knowledge frame, exact look-through reconciliation, consistent PD handling, stricter verification.
- Workspaces: daily brief, intelligence feed with triage, investigations, watchlist, relationship registry and paths, financial analysis with traces and peers, scenario sensitivity, value realisation, CSV import, source and connector registry.
- Optional local AI through Ollama (retrieval-first, verified, read-only), with adversarial tests.
- Windows desktop installer (Electron + bundled backend), backups, restore, demo reset, diagnostics; new brand and design system; CI and release workflows.

## v0.3 — Pilot readiness (≈ 8 weeks)
- **Ingestion adapters** for real formats: loan-system extracts, borrowing-base templates from 3–5 common fund formats, lien-search exports; data contracts and freshness alerts per source.
- **Document extraction**: compliance certificates and financial statements from PDF, with field-level provenance (page and bounding box) and a mandatory review step (optional local AI).
- **Credit-agreement definitions**: per-facility EBITDA definitions, add-back caps, equity-cure tracking.
- **Connectors**: SEC EDGAR company facts (public filers); licensed market and news feeds behind the existing connector registry.
- Alembic migrations, PostgreSQL by default for teams, SSO (OIDC), row-level entitlements; signed installers and an update channel.

## v0.4 — Learning from a pilot (weeks 1–12)
- Re-estimate and recalibrate on the client's watchlist and default history; independent model validation; resolve the champion–challenger question on a fresh window.
- Measure lead time, precision@k and alert usefulness against real decisions; tune the priority score to analyst capacity.
- Turn analyst dispositions on alerts and entity matches into training labels.
- Measure value against a documented pre-pilot baseline (time per workflow, discrepancies found).

## v1.0 — Product
- Continuous monitoring from licensed event feeds (filings, liens, news) with source attribution and alert SLAs.
- Large-exposure monitoring pack aligned with the bank's regulatory definitions.
- Workspaces for adjacent users on the same engine: investment due diligence (target, sponsor and lender graph), counterparty assessment, and fund-finance portfolio monitoring.
- Deployment: server edition (Helm), SOC 2 controls, SBOM, WORM audit storage.

## Explicitly not on the roadmap
Automated credit or investment decisions, trading, regulated AML or sanctions screening, consumer credit.

## Research backlog (only if evidence justifies it)
- Graph neural networks for contagion weights: only with real multi-lender panels large enough to validate out of sample.
- Sequence models over reporting histories: no gain over gradient boosting at this data size (see MODEL_CARD.md).
- Bayesian hierarchical PDs for sparse sectors.
