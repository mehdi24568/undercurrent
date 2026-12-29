# Changelog

All notable changes to this project. Versions follow [Semantic Versioning](https://semver.org/).

## [1.0.1] — 2026-12-29

The first published version with real data. It contains everything listed under 1.0.0.

### Corrected
- **The first start could stay invisible.** Seen once, right after an installation on Windows: one of the app's processes did not start, probably held back by the antivirus program. The service ran, but no window came up. The app now notices this and starts itself once more. If that does not help either, it says so.
- **The markets page was wider than the window** at the size the app opens with, and the live prices in smaller windows. Both now leave out a column when there is no room for it.

## [1.0.0] — not released

Real data only. The synthetic bank is gone, 168 real lenders are in, any table can be imported, and the markets are read live from their publishers.

### Added
- **168 lenders** from SEC filings, each with its latest report: 57,393 positions worth $558.7bn. Each one opens as a full portfolio and is checked against the total it reported. Newer months and earlier reports can be read from the SEC.
- **Borrowers across lenders:** 5,240 company names that more than one lender prints, with how each lender values them.
- **Import of your own data:** Excel, OpenDocument, CSV and other text tables, JSON, XML, web pages, SQLite, ZIP, web addresses and copied cells. A table becomes a portfolio, a series over time or a table to explore. Ambiguous numbers, dates and currencies are asked, never assumed, and each import ends with a report.
- **Markets:** 47 daily series from State Street, the New York Fed, the U.S. Treasury and the European Central Bank, and the companies of the S&P 500 with weights and closing prices. Read on start, and again when the page is opened hours later.
- **Live prices** of tokenised shares, crypto assets and currencies from Kraken, refreshed every few seconds.
- **Since the balance date:** how loan, bond and share markets moved after the report on screen.
- Settings page: SEC contact, automatic reading, portfolios, data folder, log of what was done.
- `python -m undercurrent portfolios | import | markets`, and `scripts/walkthrough.py`, which checks a running copy in 15 steps.
- An access key for servers that other computers can reach (`UC_ACCESS_KEY`).

### Removed
- **The synthetic bank and everything that only worked on it:** default models, alerts, contagion, loss simulation, investigations, cases, memos, value measurement, the language-model assistant, sign-in with personas, audit chain, backups and PostgreSQL. No public record could test them. The code stays in the Git history up to 0.5.0.
- 15 test files and 11 documents that covered those parts.

### Changed
- One navigation: the open portfolio on top, then markets, lenders and your data.
- The application needs no sign-in, no model training and no generated data. It starts in about six seconds; the very first start can take a minute while the system examines the new program.
- Each portfolio is a database file of its own. **A database from 0.x is not opened.** It stays in the data folder untouched and can be deleted by hand.
- The exposure page names other lenders that print the same company name.

### Not included
- Real-time prices of U.S. exchanges: they are sold under licence. Index levels, for the same reason. The fund that follows the index is shown instead, and named as that.
- The comparison of WhiteHorse's positions with the original filing documents has not been run. It needs a contact line for the SEC.

## [0.5.0] — not released

Never published as a package. Undercurrent opens on a real portfolio. The interface was redesigned around five questions, and the synthetic bank moved into a sandbox of its own.

### Added
- **Real-data workspace:** the investments of WhiteHorse Finance, Inc. from 18 SEC filings over 17 balance dates. Overview, positions, exposure by borrower, relationships, changes, timeline and scenarios, in a store separate from the synthetic data.
- **Look-through on real records:** loans held by the lender's joint venture are allocated to their borrowers, once.
- **Evidence behind every figure:** its kind (reported, normalised, calculated, inferred, modelled, not available), its method, the source line and the filing.
- **As known on:** a past date hides every filing, and every amendment, that was not public yet.
- **Checks:** each filing is compared with the totals the company reported. 253 results are stored, and differences stay visible.
- **Refresh:** finds new SEC data sets by itself, reads only the parts it needs, and changes nothing if it fails.
- `python -m undercurrent real status | refresh | check` and `scripts/real_workflow.py`, a read-only walk through the workspace that recomputes its totals.

### Changed
- **Navigation:** five areas instead of seven, the same in both workspaces: Portfolio, Exposure, Relationships, Monitoring, Analysis. Pages of an area appear only while it is open.
- **Visual system:** graphite and paper themes, one typeface for text and figures, and colour only where it carries meaning. Fewer boxes, badges and repeated labels. Evidence and filters open on demand.
- The start page is the real portfolio. Signing in is needed for the sandbox only.
- The contagion map has its controls above the graph instead of on top of it. Wide tables scroll inside their frame on small screens.

### Corrected
- **Audit log:** two actions in the same instant no longer link to the same predecessor. The chain check then reported tampering that had not happened. The entries themselves were always complete. A database that already contains such a fork still shows it, now with the reason instead of an accusation.

### Not included
- No default model, rating or expected loss is applied to real companies.
- The real positions have not been compared with the original filing documents yet. That needs a contact line for the SEC.

## [0.4.0] — not released

Merged on 28 December 2026 and never published as a package.

Four connected views, a new visual language and a navigation by question. No new data and no change to the credit model.

### Added
- **Connected exposure:** direct claims, fund look-through, connected companies and the limit as one running total, for the book or one company. Every step opens down to its records, and a check proves that no record is counted twice.
- **Relationship graph:** one party in the middle and its relationships in named branches, opened one at a time, with filters by kind, amount, evidence, confidence and risk, a detail panel and a table.
- **Credit timeline:** observed records, calculated rules and model estimates in separate lanes, with the day something happened, was reported and could be known.
- **Scenario studio:** loss distributions before and under stress, the companies behind the worst 1% of years, the effect of each shock, and up to six scenarios compared on one scale.
- **Fund page:** facility, pool, cushion and our share of every position.
- **Company bar:** the chosen company stays in view from page to page, with links to all its views.
- **Investigations:** questions raised by current alerts, so that the first visit has a starting point. Nothing is opened until someone does it.
- Bundled Inter and JetBrains Mono. A new dark theme is the default; the light theme was redrawn.

### Changed
- Navigation in seven areas: portfolio, intelligence, entities and relationships, financial analysis, scenarios and stress, investigations and decisions, data quality and evidence.
- **Reconciliation** answers five separate questions. A difference between outside records and the borrower's debt schedule is an open question, not an error and not a confirmed liability.
- **Models page:** says plainly that relationships do not measurably improve the default model, and what they are used for instead.
- A scenario with the same settings as an existing one is refused instead of stored twice, and each result says whether its settings, data or method have changed since.

### Corrected
- **Stress test:** a scenario without shocks now leaves every default probability as it was. A missing growth rate was filled with zero, and cash cover was rebuilt with a different definition of interest, which moved 3 of 350 companies. Losses in the severe scenario change by less than 0.2%. Earlier runs are kept and marked.
- **Exposure ledger:** the count of records that need attention follows the filter.
- **Demo workflow script:** no longer fails on long replies on some Windows machines.

## [0.3.0] — 2026-12-28

Cross-market financial intelligence. Bonds, guarantees, collateral, derivatives, currencies and tokenised instruments join loans and funds in one exposure model, and every figure can be opened down to its source record. This is the first published release: v0.2.0 was tagged, but its macOS build failed and it was never published.

### Corrected
- **Contagion:** companies keep receiving stress after passing theirs on, as DebtRank defines it. Stress was understated before.
- **Fund cushions:** non-accrual loans count at fair value, not at par.
- **Network:** several relationships or instruments between the same two parties are all kept.
- **Verifier:** a figure must match its evidence in value, sign and unit, not merely as text.
- **Labels:** a language model can no longer call a calculated figure observed. The label follows the cited records.
- **Overview:** loss figures follow the book after a name decision instead of describing the earlier one.
- **Four-eyes rule after a demo reset:** a new case or investigation no longer inherits the history of a deleted one with the same number, which could refuse a legitimate reviewer.
- **Review queue:** sorted by amount before it is shortened.
- **Scenario runs** are no longer deleted when analytics run again.
- **macOS build:** empty signing secrets are ignored, and the app gets the signature Apple silicon requires.
- All other findings: `docs/AUDIT.md` in the Git history of version 0.5.0.

### Added
- **Exposure ledger:** one line per source record with name as booked, linked company, pathway, adjustments, missing information and status. Filters, saved views and CSV export.
- **Exposure measures:** gross, EAD, committed, contingent, look-through, legal, secured, unsecured, unvalued, guaranteed, net and economic.
- **New sources in the sample:** bonds, letters of credit and guarantees issued, derivative netting sets, guarantees received, collateral valuations, FX rates, identifiers, tokenised holdings.
- **Cross-market page:** the bank's tokenised holdings in the same ledger, pool look-through, dependencies, and six evidence classes for every relationship.
- **Public-ledger observation:** read-only state of five public Ethereum contracts at one finalised block, with a recorded reading for use without a network.
- **Entity decisions:** explained candidates, undo, merge preview, reversible merges, duplicate detection, and a hard matching benchmark.
- **Alert backtest:** precision, recall, volume and lead time of all rules, shown on each alert. New alerts for exposure changes and weak protection.
- **Models:** random forest, confusion matrix, F1, results by quarter and segment, threshold table.
- **Scenario studio:** shocks to companies, sectors, collateral, fund values, drawdowns and currencies, Student-t copula, standard errors, comparison and *Reproduce*.
- **Network explorer:** search, relationship filters, explained paths, communities, dependence and vulnerability.
- **Investigations:** risk rating, recommendations, submission and review by a second person.
- **Settings:** a button to re-run analytics, with progress.
- **Decision cases:** approval stores a fingerprint of the memo and its evidence, and is refused if they changed after submission.
- **Copilot:** more topics, several in one answer, book-level questions.
- **Value:** comparisons with simpler methods on the same records, and seven labelled kinds of figure.
- **Desktop packages** for Windows, macOS (Apple silicon) and Linux. Each is installed and started before it can be released, and checksums are included.
- **Documentation:** methodology, generated results, cross-market model, AI governance, API reference, installation and troubleshooting, and a check in CI that keeps them in step with the code.

### Changed
- Server file locations are shown to administrators only.
- An investigation can no longer be closed by its author.
- A v0.2 database opens and is upgraded in place. Results calculated by v0.2 are marked as out of date until an administrator presses *Settings → Re-run analytics*. The new sources appear only after *Rebuild dataset*, which replaces the sample data and workflow records.

### Known limits
- With a real local model, only two copilot questions were run again (`qwen3:1.7b`, CPU: 104 s and 66 s, all 13 statements passed the checks). One of them linked two facts the records do not link, which the checks cannot see. Memos and investigation summaries were last run with a real model in v0.2.
- Packages are not signed with a paid certificate, so Windows and macOS warn on first start.

## [0.2.0] — 2026-11-22

From a connected-credit application to a financial intelligence and decision platform. The connected-exposure workflow is preserved and strengthened; the same engine now serves investigations, financial analysis, relationships, scenarios and value measurement, in a desktop application.

### Corrected (financial and quantitative integrity)
- **Entity resolution:** matches sent to analyst review no longer link records until confirmed. Their exposure is shown as *unallocated look-through*.
- **Information timing:** sources carry recorded time (package received dates, fund report dates, a knowledge date). Models, signals and dossiers use only information received by each decision date. Champion test AUC 0.827 → 0.793 and PR-AUC 0.277 → 0.165: the size of the previous look-ahead, now measured and disclosed.
- **Look-through allocation** includes non-accrual positions, and reconciles exactly to back-leverage EAD (allocated + unallocated).
- **Missing PDs** follow one declared rule, disclosed with count and EAD. Expected loss covers performing obligors; defaulted exposure is reported separately.
- **Verification:** a factual claim whose figure matches only an uncited source is *mis-cited* and blocks submission.
- Stress baseline and book now use the same simulation size.

### Added
- **Overview** (daily brief) and **Intelligence feed**: what changed, why it matters, observation dates, next steps, triage (useful, dismissed), and overdue packages.
- **Signal catalogue:** rule, rationale, next step, uncertainty and basis for every signal.
- **Investigations:** opened from signals or companies, with findings (claim-typed, with source records), open questions, notes, tasks, an exportable report, escalation to a decision case, and audit trail.
- **Watchlist:** approved watchlist or workout decisions become monitoring items with review dates; manual additions; CSV import.
- **Entities & relationships:** a relationship registry (type, source, validity, verification, confidence) and explained paths between parties.
- **Financial analysis:** information basis, ratios against sector peers, covenant sensitivity (EBITDA decline to breach), debt structure and maturity, consistency checks, statements as received, and calculation traces that recompute each ratio from the package.
- **Exposure trace and book reconciliation:** reproduce any headline exposure line by line.
- **Portfolio history:** exposure, obligors, new and exited, EAD-weighted PD and concentration by quarter.
- **Scenario sensitivity:** expected loss, VaR and ES across correlation, contagion strength, LGD add-on and PD multiplier.
- **Value realisation:** measured, calculated, estimated and unmeasured metrics, with declared, editable baselines.
- **Data:** CSV import (trade dependencies, watchlist) with row-level validation and rejection reports; a source and connector registry with freshness and terms.
- **Model card additions:** look-ahead sensitivity, segment performance, data-quality stress and an assumption register.
- **Local AI (optional) through Ollama:** detection, model discovery and capabilities, connection test, model selection, retrieval-first answers, investigation synthesis (suggestion only), local-only addresses, deterministic fallback, and generated-by labels.
- **AI safety:** untrusted-text handling, refusal of tools that were not offered, and adversarial tests (fabricated figures, prompt injection, conflicting and stale evidence).
- **Desktop application** (Electron): bundled backend (PyInstaller), first-run demo data, per-session token, loopback binding, health monitoring, crash recovery, graceful shutdown, logs, backups, staged restore, demo reset and rebuild, diagnostics, and a guided demonstration.
- **Windows installer** (NSIS, per-user); macOS and Linux build configuration; CI and release workflows.
- In-place additive schema migrations for upgrades.
- Documentation: model card, data dictionary, value realisation, decisions and limitations, release guide, security policy and contribution guide.

### Changed
- New brand: mark, wordmark, palette (Deep Fjord, Deep Petrol, Mineral Teal, Sea Glass, Warm Ivory, Soft Stone, Slate, Muted Brass), validated chart colours, and dark theme. The black and orange treatment is retired.
- Navigation: a grouped sidebar (Monitor, Analyse, Act, Govern) replaces the top navigation. v0.1 URLs redirect.

### Local AI test results (this release, Windows, CPU inference, Ollama 0.40.16)
| Test | qwen3:1.7b | qwen3:4b |
|---|---|---|
| Detection, model list, capabilities (completion, tools, thinking) | passed | passed (context 262,144) |
| Structured-output connection test | passed, 8.7 s | passed, 15.3 s |
| Dossier question, retrieval-first ("total exposure and how much through funds?") | 48.1 s, 8/8 claims verified | 74.6 s, 6/6 claims verified |
| Dossier question, retrieval-first ("debt hidden from the debt schedule?") | 38.2 s, 5/5 claims verified | 62.9 s, 3/3 claims verified |
| Investigation synthesis (suggestion) | 146 s, 7/8 claims verified, 1 flagged | exceeded 300 s before prompt trimming; deterministic fallback shown |
| Tool-loop answering (earlier design) | answered without calling tools; flagged as unsupported | exceeded 300 s; deterministic fallback shown |

Retrieval-first mode was added because of the tool-loop results. Observed weaknesses: small models sometimes label a calculated figure as "observed", or misdescribe a correctly cited number (for example "the fourth quarter" for "four quarters"). Verification checks figures and citations, not semantics.

## [0.1.0] — 2026-11-21

Initial demonstration build: synthetic universe, ingestion with spreading, validation and learned entity resolution, metrics panel, hazard PD model with challengers and temporal evaluation, exposure with fund look-through, connected groups, DebtRank contagion, copula Monte Carlo, stress testing, evidence-verified memos, four-eyes case workflow, hash-chained audit log, web interface, installers and Docker Compose.
