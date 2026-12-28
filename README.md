<p align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="brand/wordmark-reverse.svg"><img src="brand/wordmark.svg" alt="Undercurrent" width="330"></picture></p>

<p align="center"><b>Cross-Market Financial Intelligence</b><br>See what connects. Understand what changes. Act with evidence.</p>

<p align="center">
  <a href="https://github.com/mehdi24568/undercurrent/actions/workflows/ci.yml"><img src="https://github.com/mehdi24568/undercurrent/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="https://github.com/mehdi24568/undercurrent/releases"><img src="https://img.shields.io/github/v/release/mehdi24568/undercurrent" alt="Latest release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache--2.0-blue" alt="Apache 2.0 licence"></a>
</p>

<p align="center">
  <a href="#install">Install</a> ·
  <a href="#ten-minute-walk-through">Walk-through</a> ·
  <a href="#how-it-works">How it works</a> ·
  <a href="#measured-results">Results</a> ·
  <a href="#limitations">Limitations</a> ·
  <a href="#documentation">Documentation</a>
</p>

Undercurrent turns fragmented financial information into connected exposure intelligence, early-warning signals, explainable risk analysis and evidence-backed decisions.

> **Demonstration build on synthetic data.** Every company, person, loan and filing in the bundled data is fictional and machine-generated (demo lender: *Halvane Bank N.A.*). The only real data is a small set of public Ethereum contracts, kept apart from the bank's figures. Model results show how well a known, generated process is recovered. They are not evidence about real portfolios. Undercurrent recommends; people decide.

![Connected exposure of one borrower: 194.7m of direct claims, 184.7m through funds and 65.1m at a dependent supplier add up to 444.5m, above the 10% threshold](docs/screenshots/connected.webp)

## The problem

A bank lends to a company. It also finances funds that lend to the same company, holds that company's bonds, and has issued letters of credit for it. Each position sits in its own system, under its own spelling of the name. So nobody can answer a simple question: **if this company fails, what do we lose, through which paths, and how sure are we?**

In the bundled case, the loan and trade systems show **194.7m** lent to Varrow Motion Systems. Another **184.7m** reaches the same borrower through three financed funds. With a customer-dependent supplier, the connected exposure is **444.5m, or 14.8% of the bank's Tier 1 capital**. On direct lending alone it looks like 8.7%, below the 10% line. A fund report also shows a 269.6m loan that Varrow's own debt schedule does not list.

## Who it is for

| User | Question they bring | Where they work |
|---|---|---|
| Credit risk analyst | Which borrowers need attention this quarter, and why? | Overview, Intelligence feed, Credit timeline |
| Portfolio risk manager | How much is at stake with one connected group? | Connected exposure, Exposure ledger |
| Counterparty risk specialist | Does the protection on this position hold? | Exposure ledger |
| Financial institution analyst | How much loss can a financed fund absorb before our facility is hit? | Relationship graph, Scenario studio |
| Due-diligence analyst | What does this tokenised product give a claim on? | Cross-market |
| Financial intelligence analyst | Are these two records the same company? | Entity registry |

Problem, data, process, output, human decision, evidence and expected benefit for each are in [PRODUCT_THESIS.md](docs/PRODUCT_THESIS.md#5-decision-workflows-by-user).

## What it does

### Four connected views

They answer one question each, about the same company, and lead to each other. Every amount opens down to its source record.

| | |
|---|---|
| ![Connected exposure](docs/screenshots/connected.webp) **What are we really exposed to?** Direct claims, fund look-through, connected companies and the limit as one running total. Every step is a set of ledger lines, and the page proves that none is counted twice. | ![Relationship graph](docs/screenshots/relationships.webp) **How are they connected?** One party in the middle, its relationships in named branches, opened one at a time. Line style shows whether a link is a record, a claim or an inference. |
| ![Credit timeline](docs/screenshots/timeline.webp) **When did it change, and when could we know?** Observed records, calculated rules and model estimates in separate lanes. What happened, what was reported and what we knew have separate dates. | ![Scenario studio](docs/screenshots/scenarios.webp) **What would a bad year cost, and who causes it?** Loss distributions before and under stress, the average of the worst 1% of years, the companies behind it, and the effect of each shock. |

### The platform behind them

| | |
|---|---|
| ![Exposure ledger](docs/screenshots/exposure.webp) **Exposure reconciliation.** Every reported figure is a sum of source records. Each line shows the name as booked, the linked entity, the pathway, every adjustment and what is missing. | ![Entity identity](docs/screenshots/entity.webp) **Entity intelligence.** Identifiers, hierarchy, aliases and match evidence. Uncertain names go to a person and link nothing until confirmed. Decisions and merges can be undone. |
| ![Reconciliation](docs/screenshots/reconciliation.webp) **Do the records agree?** The borrower's own documents, outside records and our ledger, compared in five separate questions. A difference stays an open question: not an error, and not a confirmed liability. | ![Credit models](docs/screenshots/credit-risk.webp) **Credit and early warning.** PD models tested on later quarters against simpler rivals, 30 alert rules, and a backtest of the alerts themselves. |
| ![Contagion map](docs/screenshots/network.webp) **Contagion map.** The whole book as a network, with explained paths, concentrations and DebtRank contagion from any company. | ![Cross-market view](docs/screenshots/cross-market.webp) **Cross-market.** Tokenised holdings in the same ledger as loans and bonds, plus read-only observation of real public contracts. |
| ![Investigation](docs/screenshots/investigation.webp) **Investigations.** Findings with source records, open questions, a risk assessment, tasks and review by a second person. | ![Verified memo](docs/screenshots/memo.webp) **Verified memo.** Every figure, date and name is checked against the evidence it cites. Failures block submission. |
| ![Audit log](docs/screenshots/audit.webp) **Governance.** A hash-chained audit log, role permissions and four-eyes approval enforced on the server. | **Value.** What the platform observably did, and accuracy compared with simpler methods on the same records. Assumption-based estimates are labelled *hypothetical*, and losses avoided are never claimed. |

All screenshots come from the running application with the bundled sample data. [Reproduce them](docs/INSTALL.md#6-reproduce-the-sample-environment-and-screenshots).

## Install

**Desktop.** Download the file for your system from the [latest release](https://github.com/mehdi24568/undercurrent/releases/latest). No Python, Node.js or database is needed.

| System | File | First start |
|---|---|---|
| Windows 10/11, 64-bit | `Undercurrent-Setup-<version>-x64.exe` | *More info → Run anyway* |
| macOS, Apple silicon | `Undercurrent-<version>-mac-arm64.dmg` | *System Settings → Privacy & Security → Open Anyway* |
| Linux, 64-bit | `Undercurrent-<version>-linux-x86_64.AppImage` | Make the file executable, then run it |

The newest package is version 0.3.0. **The four connected views are new in 0.4**, which has no package yet: install from source to use them.

The packages are **not signed with a paid certificate**, so Windows and macOS warn on first start. `SHA256SUMS.txt` in the release lets you check your download.

**From source.** Python 3.11+ and Node.js 20+:

```powershell
.\install.ps1
```
```powershell
.\run.ps1
```

On macOS or Linux: `./install.sh && ./run.sh`. Then open http://127.0.0.1:8000 and pick a persona. Installing also builds the sample data and trains the models, which took about two minutes on the development laptop. Docker, PostgreSQL, settings and troubleshooting: [INSTALL.md](docs/INSTALL.md).

## Ten-minute walk-through

Follow **Guided demo** in the sidebar, or do it yourself. Sign in as *Rowan Ellery* (analyst).

1. **Overview.** See what changed and which companies come first.
2. **Connected exposure.** Search (Ctrl K) for *Varrow*. 194.7m direct, 184.7m through three funds and 65.1m at a supplier make 444.5m: above the 10% threshold, which the direct view would not show.
3. **Data & audit → Identity resolution.** Confirm that *Selvan Media Corp.* is Selvane Media Corp. 94.1m moves from "not yet linked" to a company, and the book total does not change.
4. **Exposure ledger.** Open any line behind the 379.4m to see its source record, its adjustments and what is missing.
5. **Relationship graph.** Open Brightline Senior Credit Fund II next to Varrow, and see which other companies the same fund ties us to.
6. **Credit timeline.** See the first filings nobody had explained, when the marks fell, and when a model that never saw this period passed 10%.
7. **Scenario studio.** Compare today's book with *Severe global downturn*, open a company in the worst 1% of years, then press *Reproduce*.
8. **Investigate.** Record findings, answer the open questions, rate the risk and submit.
9. **Case memo.** Draft it, look at the verification and submit it. Your own approval is refused.
10. **Sign in as *Jun Okafor*** (credit officer), approve, then inspect the audit log and export the report.

`python scripts/demo_workflow.py` performs the same workflow against a running copy in 19 checked steps. *Settings → Reset demo workflow* starts over.

## How it works

```mermaid
flowchart LR
  subgraph SRC["Bank sources (synthetic)"]
    L["Loans, bonds, trade finance,<br/>derivatives, collateral, guarantees"]
    F["Fund reports"]
    R["Registries and<br/>borrower statements"]
    T["Digital-asset book"]
  end
  P["Public Ethereum contracts<br/>(real, read-only, on request)"]
  SRC --> I["Ingest and validate<br/>source file, hash, received date"]
  I --> E["Entity resolution<br/>uncertain names wait for a person"]
  E --> DB[("Canonical store<br/>SQLite or PostgreSQL")]
  DB --> X["Exposure ledger<br/>one line per source record"]
  X --> A["PD models · alerts · network ·<br/>stress and loss simulation"]
  P --> C["Observations with block,<br/>evidence class and date"]
  A --> EV["Evidence packs"]
  EV --> W["Investigation → memo → review → audit log"]
  AI["Optional local language model"] -.->|"drafts only"| V["Deterministic verifier"]
  V --> W
```

**Canonical model.** One set of tables covers legal entities, groups, loans, securities, funds, guarantees, collateral, derivatives, tokens and ledger addresses. Relationships carry source, evidence, observation date, validity, confidence, method and an evidence class that separates facts from inferences. → [DATA_DICTIONARY.md](docs/DATA_DICTIONARY.md)

**Exposure.** A ledger with one line per source record: `source amount + named adjustments = exposure at default`. Fund facilities are split over the fund's positions exactly once. Collateral and guarantees never add exposure. A token that mirrors a bond already held counts as zero. Whatever cannot be known, such as a missing collateral value, is reported as unknown. → [METHODOLOGY.md](docs/METHODOLOGY.md#1-exposure)

**Credit modelling.** A discrete-time hazard model gives a one- to eight-quarter default probability. It is trained on 2018–2022, calibrated on 2023 and tested on 2024–2025, using only information that had *arrived* by each decision date. → [MODEL_CARD.md](docs/MODEL_CARD.md)

**Network and contagion.** A typed, weighted multigraph with communities, paths and DebtRank, tested on small networks with known answers. Centrality is never presented as default risk. → [METHODOLOGY.md](docs/METHODOLOGY.md#3-network-and-contagion)

**Stress and simulation.** Shocks re-score PDs, restate exposure and feed a Gaussian or Student-t copula simulation with standard errors. Each company's part of the worst 1% of years is measured, and the parts add up to the total. Every run can be repeated from its stored settings. → [METHODOLOGY.md](docs/METHODOLOGY.md#4-stress-testing-and-loss-simulation)

**Cross-market.** Five public token contracts can be read at one finalised block. The client allows four read methods and nothing else: no keys, no signing, no trading. A token is not its underlying asset, and an address is not a company. → [CROSS_MARKET.md](docs/CROSS_MARKET.md)

**AI and verification.** Everything works without a language model. If you connect a local one through [Ollama](https://ollama.com/download), it may phrase claims from retrieved evidence. It never calculates, and it has no tool that changes data. Deterministic code checks value, sign, unit, date and name, and flags contradictions. → [AI_GOVERNANCE.md](docs/AI_GOVERNANCE.md)

**Governance.** Four roles, four-eyes on investigations and cases, content fingerprints at review, a hash-chained audit log and stored run settings. → [SECURITY.md](SECURITY.md)

## Measured results

Synthetic data, default seed. The full tables are generated from the evaluation file: [RESULTS.md](docs/RESULTS.md).

| Question | Result | Compared with |
|---|---|---|
| Does the PD model rank risk on later quarters? | AUC 0.803 (95% interval 0.70–0.89), 76 positives in 2,528 rows | Six-ratio scorecard 0.684, covenant rule 0.600. **Plain logistic regression scores higher: 0.862** |
| Are the probabilities right? | Too high: 5.0% on average, 3.0% observed | — |
| Do network features improve the PD? | Not measurably: ΔAUC +0.010 (−0.002 to +0.023) | Same model without them |
| If an analyst reviews ten companies a quarter, how many default within a year? | 31.4% with the review queue | 18.6% by highest PD, 0% by largest loan |
| Does name matching make mistakes? | 1 wrong link in a deliberately hard test of 1,605 names, 88.7% linked automatically | Matching on cleaned names: 40 wrong links |
| What was look-ahead worth? | AUC would read 0.825 instead of 0.803 | If reports were assumed known at quarter end |

The model in use was chosen before the test period was read. It stays in use although a simpler model did better there, because choosing on test results would spoil the test. Both are due for a fresh period.

On a separate **public** dataset (7,027 Polish company-years, [DOI 10.24432/C5F600](https://doi.org/10.24432/C5F600)), the same kinds of estimator reach AUC 0.907 (logistic) and 0.954 (boosting) in cross-validation. That checks the estimators on real ratios. It does not validate Undercurrent's PD model.

## Engineering worth a look

| Problem | Approach | Code |
|---|---|---|
| Exposure totals nobody can trace | A per-record ledger with a bridge that must close to zero, and tests that forbid double counting | [ledger.py](backend/undercurrent/analytics/ledger.py) |
| Models that quietly see the future | Every record carries the date it was received; an as-of join builds each decision row | [metrics.py](backend/undercurrent/analytics/metrics.py) |
| Matchers that look perfect on easy names | A separate hard benchmark with namesakes, siblings and unregistered names | [resolution.py](backend/undercurrent/entities/resolution.py) |
| Alerts nobody measures | Alerts rebuilt for past quarters with a model that had not seen them, scored against what followed | [backtest.py](backend/undercurrent/analytics/backtest.py) |
| Language models that invent figures | A verifier for value, sign, unit, date, name and direction, with adversarial tests | [verify.py](backend/undercurrent/ai/verify.py) |
| On-chain data mistaken for legal fact | Six evidence classes, and a client that can only read | [rpc.py](backend/undercurrent/onchain/rpc.py) |
| A Python and React app for people without either | Electron shell, bundled service on loopback with a session token, start-up tests on three systems | [main.js](desktop/main.js) |

## Tests

```powershell
cd backend; ..\.venv\Scripts\python -m ruff check .; ..\.venv\Scripts\python -m pytest
```
```powershell
cd frontend; npm run lint; npm run typecheck; npm test; npm run build
```

264 backend tests build a separate 300-company world. They cover exposure arithmetic, the connected views, entity decisions, recorded time, calibration, small-network contagion, copula sampling, reproducibility, ledger parsing, claim verification, permissions, migrations and the full investigation workflow. 57 frontend tests cover navigation, rendering, filters, the four connected views and error states on recorded responses. CI runs them on Ubuntu and Windows. The release workflow installs and starts the app on Windows, macOS and Linux before drafting a release.

## Limitations

* **Synthetic bank data.** Nothing here shows how the models would perform on a real portfolio.
* **Few defaults.** 29 companies default in the test window, so the intervals are wide.
* **Assumptions, not estimates:** loss given default, correlation, contagion strength and conversion factors. Scenario studio shows how much they matter.
* **Relationships do not measurably improve the default model** (+0.010 AUC, 95% interval from −0.002 to +0.023). They are used to add up exposure, to find debt that a schedule does not list, and to simulate contagion.
* **Not a regulatory tool.** No capital, large-exposure reporting, AML or sanctions function is claimed.
* **Public ledger coverage is narrow:** five contracts on one network, no holder identification, no price for two of the four fund tokens.
* **Not production-ready.** Demo sign-in has no passwords. There is no single sign-on, encryption at rest, penetration test or independent model validation. [SECURITY.md](SECURITY.md) lists what an institution would still need.

More, including open questions: [DECISIONS_AND_LIMITATIONS.md](docs/DECISIONS_AND_LIMITATIONS.md).

## Documentation

| Topic | Document |
|---|---|
| Install, configure, troubleshoot | [INSTALL.md](docs/INSTALL.md) |
| Architecture | [ARCHITECTURE.md](docs/ARCHITECTURE.md) |
| Data model and definitions | [DATA_DICTIONARY.md](docs/DATA_DICTIONARY.md) |
| Synthetic data disclosure | [DATA.md](docs/DATA.md) |
| Exposure, entity, network, stress and alert methods | [METHODOLOGY.md](docs/METHODOLOGY.md) |
| Credit models and evaluation | [MODEL_CARD.md](docs/MODEL_CARD.md), [RESULTS.md](docs/RESULTS.md) |
| Cross-market model and on-chain reads | [CROSS_MARKET.md](docs/CROSS_MARKET.md) |
| AI governance | [AI_GOVERNANCE.md](docs/AI_GOVERNANCE.md) |
| API | [API.md](docs/API.md) |
| Users and workflows | [PRODUCT_THESIS.md](docs/PRODUCT_THESIS.md) |
| Value measurement | [VALUE_REALISATION.md](docs/VALUE_REALISATION.md) |
| Decisions, limitations, audits | [DECISIONS_AND_LIMITATIONS.md](docs/DECISIONS_AND_LIMITATIONS.md), [AUDIT.md](docs/AUDIT.md) |
| Security | [SECURITY.md](SECURITY.md) |
| Build and release | [RELEASE.md](docs/RELEASE.md) |
| Design, research, roadmap | [DESIGN.md](docs/DESIGN.md), [COMPETITIVE_RESEARCH.md](docs/COMPETITIVE_RESEARCH.md), [ROADMAP.md](docs/ROADMAP.md) |

```
backend/undercurrent/   synth · ingest · entities · analytics · onchain · ai · services · api
backend/tests/          pytest suite
frontend/src/           pages · components · lib
desktop/                Electron shell, PyInstaller and electron-builder configuration
scripts/                build, demo workflow, results report, screenshots, start-up tests, public benchmark
```

Built with Python, FastAPI, SQLAlchemy, pandas, scikit-learn, LightGBM, NetworkX, SciPy, React, TypeScript, Vite and Electron.

[Apache License 2.0](LICENSE). Contributions: [CONTRIBUTING.md](CONTRIBUTING.md). Changes: [CHANGELOG.md](CHANGELOG.md).
