# Roadmap

Undercurrent grows outward from one engine (entities, recorded time, relationships, exposure, signals, evidence, workflow). Each stage depends on evidence from the one before, not on a feature count. Nothing below v0.4 exists yet.

## Delivered

* **v0.1, core.** Synthetic lender, ingestion, entity resolution, look-through exposure, hazard PD model, contagion, simulation, verified memos, four-eyes cases, audit log.
* **v0.2, platform.** Recorded time, identity confirmation before linking, investigations, relationship registry, value measurement, local AI, desktop app.
* **v0.3, cross-market intelligence.** Per-record exposure ledger, bonds, guarantees, collateral, derivatives, currencies and tokenised instruments in one model, corrected contagion and simulation, alert backtest, scenario studio, merge and undo, rewritten verifier, read-only public-ledger observation, desktop builds for three systems.
* **v0.4, connected views (this version).** Exposure waterfall, relationship graph, credit timeline and loss distributions that share one company and lead to each other. New visual language and navigation. Reconciliation as five separate questions.

## v0.5: ready for a pilot

* **Real formats:** loan-system extracts, common borrowing-base templates, lien-search exports, with data contracts and freshness alerts.
* **Documents:** compliance certificates and statements from PDF, with page-level provenance and mandatory review.
* **Agreement terms:** EBITDA definitions per facility, add-back caps, equity cures.
* **Company filings:** a connector to public US company data.
* **Identity:** single sign-on, row-level permissions, PostgreSQL as the team default, versioned migrations, signed installers.

## v0.6: learning from a pilot

* Re-estimate and recalibrate on the client's history, with independent validation. Settle the open question between the two PD models on a fresh period.
* Use analysts' decisions on names and alerts as training labels.
* Measure time, coverage and review precision against a baseline recorded beforehand.

## v1.0: product

* Continuous monitoring from licensed sources, with service levels.
* Large-exposure monitoring in the bank's own regulatory definitions.
* Server edition with formal controls, software bill of materials and write-once audit storage.

## Cross-market, only with a concrete user need

* More networks and issuers through the existing adapter, still read-only.
* Changes over time in supply and redemption balances.
* Reserve and legal documents linked as evidence.

## Not planned

Automated credit or investment decisions, trading, custody, transaction signing, token recommendations, wallet-owner identification, regulated AML or sanctions screening, consumer credit.

## Research, if evidence justifies it

* Monotonic constraints and a simpler PD model, tested on a fresh period.
* Graph neural networks for contagion, only with real multi-lender data.
* Hierarchical PDs for sectors with few defaults.
