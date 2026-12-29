<p align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="brand/wordmark-reverse.svg"><img src="brand/wordmark.svg" alt="Undercurrent" width="330"></picture></p>

<p align="center"><b>Cross-Market Financial Intelligence</b><br>See what connects. Understand what changes. Act with evidence.</p>

<p align="center">
  <a href="https://github.com/mehdi24568/undercurrent/actions/workflows/ci.yml"><img src="https://github.com/mehdi24568/undercurrent/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="https://github.com/mehdi24568/undercurrent/releases"><img src="https://img.shields.io/github/v/release/mehdi24568/undercurrent" alt="Latest release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache--2.0-blue" alt="Apache 2.0 licence"></a>
</p>

<p align="center">
  <a href="#install">Install</a> ·
  <a href="#walk-through">Walk-through</a> ·
  <a href="#how-it-works">How it works</a> ·
  <a href="#measured-results">Results</a> ·
  <a href="#limitations">Limitations</a> ·
  <a href="#documentation">Documentation</a>
</p>

Undercurrent shows what a lender is exposed to, through which paths, what changed and when that could be known. Every figure opens the record it came from.

It has two workspaces that share nothing but the design. A switch at the top of the sidebar always names the one you are in.

| | **WhiteHorse Finance** · real data | **Halvane Bank** · synthetic sandbox |
|---|---|---|
| What it is | The portfolio of a listed lender, read from its filings with the SEC: 18 filings, 17 balance dates, 214 companies | A fictional bank. Every company, person, loan and filing in it is generated |
| What it is for | Exposure, look-through, changes and scenarios on real records | Default models, alerts, contagion, investigations and approvals, which need data no public filing holds |
| What it cannot do | Rate borrowers, predict default or estimate loss. The filings do not support that, so it is not offered | Say anything about real borrowers |

> The real workspace shows a **stored copy, not a live feed**, with its retrieval date. The filings remain the authority: a professional should read the original before relying on a figure. Undercurrent recommends; people decide.

![Overview of WhiteHorse Finance at 30 September 2026: $569.1m of investments, and the points to look at first, led by one joint venture worth 46% of net assets](docs/screenshots/real-overview.webp)

## The problem

A lender holds loans to a company. It also owns part of a fund that lends to the same company. Each position sits in its own schedule or system, often under its own spelling of the name. So nobody can answer a simple question: **if this company fails, what do we lose, through which paths, and how sure are we?**

In the real portfolio, nine borrowers appear twice: in WhiteHorse's own schedule and again inside its joint venture. One of them, Juniper Landscaping, is a $2.8m position in the first list. With the venture it is **$7.6m**.

The sandbox shows the same problem at the scale of a bank. Its loan and trade systems show **194.7m** lent to Varrow Motion Systems. Another **184.7m** reaches the same borrower through three financed funds. With a customer-dependent supplier, the connected exposure is **444.5m, or 14.8% of the bank's Tier 1 capital**. On direct lending alone it looks like 8.7%, below the 10% line. A fund report also shows a 269.6m loan that Varrow's own debt schedule does not list.

## Who it is for

| User | Question they bring | Where they work |
|---|---|---|
| Credit risk analyst | Which borrowers need attention this quarter, and why? | Portfolio, Monitoring |
| Portfolio risk manager | How much is at stake with one borrower or connected group? | Exposure |
| Counterparty risk specialist | Does the protection on this position hold? | Exposure → Ledger (sandbox) |
| Financial institution analyst | How much loss can a fund absorb before we are hit? | Relationships, Analysis |
| Due-diligence analyst | What does this tokenised product give a claim on? | Exposure → Cross-market (sandbox) |
| Financial intelligence analyst | Are these two records the same company? | Relationships, Sources |

Problem, data, process, output, human decision, evidence and expected benefit for each are in [PRODUCT_THESIS.md](docs/PRODUCT_THESIS.md#5-decision-workflows-by-user).

## What it does

Both workspaces have the same five areas: **Portfolio, Exposure, Relationships, Monitoring, Analysis**. Each view answers one question. Detail appears when you ask for it, and the chosen company and date stay with you.

### On real filings

| | |
|---|---|
| ![Exposure to one borrower](docs/screenshots/real-exposure.webp) **What are we exposed to?** Direct positions and the share held through the joint venture, counted once. Each step lists the lines of the filing behind it. | ![Relationships of a borrower](docs/screenshots/real-relationships.webp) **How are they connected?** Only links that a stored record states. Possible matches are dashed and never enter a total. |
| ![What changed](docs/screenshots/real-changes.webp) **What changed?** Each filing against the one before, split into money moved and value changed. | ![Timeline of one borrower](docs/screenshots/real-timeline.webp) **When could it be known?** The date something happened and the date the filing made it public are kept apart. Set *As known on* to a past day to see only what was public then. |
| ![Scenario](docs/screenshots/real-scenario.webp) **What if values fell?** Markdowns you choose, applied to reported fair values. Arithmetic, with no probability attached. | ![Checks of one filing](docs/screenshots/real-checks.webp) **Can it be trusted?** Every filing is compared with the totals the company reported. Differences are listed, not corrected. |

Data, checks and limits: [REAL_DATA.md](docs/REAL_DATA.md).

### In the sandbox: four connected views

They answer one question each, about the same company, and lead to each other. Every amount opens down to its source record.

| | |
|---|---|
| ![Connected exposure](docs/screenshots/connected.webp) **What are we really exposed to?** Direct claims, fund look-through, connected companies and the limit as one running total. Every step is a set of ledger lines, and the page proves that none is counted twice. | ![Relationship graph](docs/screenshots/relationships.webp) **How are they connected?** One party in the middle, its relationships in named branches, opened one at a time. Line style shows whether a link is a record, a claim or an inference. |
| ![Credit timeline](docs/screenshots/timeline.webp) **When did it change, and when could we know?** Observed records, calculated rules and model estimates in separate lanes. What happened, what was reported and what we knew have separate dates. | ![Scenario studio](docs/screenshots/scenarios.webp) **What would a bad year cost, and who causes it?** Loss distributions before and under stress, the average of the worst 1% of years, the companies behind it, and the effect of each shock. |

### In the sandbox: the platform behind them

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

The newest package is version 0.3.0. It has neither the real-data workspace nor the four connected views: **install from source to use them**.

The packages are **not signed with a paid certificate**, so Windows and macOS warn on first start. `SHA256SUMS.txt` in the release lets you check your download.

**From source.** Python 3.11+ and Node.js 20+:

```powershell
.\install.ps1
```
```powershell
.\run.ps1
```

On macOS or Linux: `./install.sh && ./run.sh`. Then open http://127.0.0.1:8000. The real workspace opens without signing in. The sandbox asks you to pick a persona. Installing also builds the synthetic data and trains its models, which took about two minutes on the development laptop. Docker, PostgreSQL, settings and troubleshooting: [INSTALL.md](docs/INSTALL.md).

## Walk-through

**Real data, five minutes.** No sign-in.

1. **Portfolio.** See what stands out at the latest balance date. Click a figure to see how it was obtained and open the filing.
2. **Exposure.** Choose *Held both ways*, then *Juniper Landscaping*: $2.8m direct and $4.8m through the joint venture make $7.6m. Open a line to read each cell as the source states it.
3. **Relationships.** Look at *Telestream*: three similar names, and why they are shown as possible matches instead of being joined.
4. **Monitoring.** See what changed since the last filing, then follow one company over time.
5. **As known on.** In the top line, choose 1 May 2025. Everything published later disappears.
6. **Analysis.** Lower every loan by 5% and see where the change comes from.
7. **Sources.** Read the checks of any filing, including those that do not agree.

`python scripts/real_workflow.py` does this against a running copy in 15 steps and recomputes the totals itself.

**Sandbox, ten minutes.** Switch to *Halvane Bank* at the top of the sidebar and sign in as *Rowan Ellery* (analyst). *Settings → Start the guided demo* leads you through it, or do it yourself:

1. **Portfolio.** See what changed and which companies come first.
2. **Exposure.** Search (Ctrl K) for *Varrow*. 194.7m direct, 184.7m through three funds and 65.1m at a supplier make 444.5m: above the 10% threshold, which the direct view would not show.
3. **Data → Identity resolution.** Confirm that *Selvan Media Corp.* is Selvane Media Corp. 94.1m moves from "not yet linked" to a company, and the book total does not change.
4. **Exposure → Ledger.** Open any line behind the 379.4m to see its source record, its adjustments and what is missing.
5. **Relationships.** Open Brightline Senior Credit Fund II next to Varrow, and see which other companies the same fund ties us to.
6. **Monitoring → Credit timeline.** See the first filings nobody had explained, when the marks fell, and when a model that never saw this period passed 10%.
7. **Analysis → Scenario studio.** Compare today's book with *Severe global downturn*, open a company in the worst 1% of years, then press *Reproduce*.
8. **Analysis → Investigations.** Record findings, answer the open questions, rate the risk and submit.
9. **Decision case.** Draft the memo, look at the verification and submit it. Your own approval is refused.
10. **Sign in as *Jun Okafor*** (credit officer), approve, then inspect the audit log and export the report.

`python scripts/demo_workflow.py` performs the same workflow against a running copy in 19 checked steps. *Settings → Reset demo workflow* starts over.

## How it works

**Real data.** Published SEC files are read by byte range, and the lines of one lender are stored unchanged, with checksum and line number. Positions are derived from those lines, compared with the totals in the filing, and only then shown. The store, the tables and the API of this workspace are separate from the sandbox. If a record is missing, the page says so. It never shows a synthetic one instead. → [REAL_DATA.md](docs/REAL_DATA.md)

The rest of this section describes the sandbox.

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

These are results on the **synthetic** data, default seed. No model is applied to the real portfolio. The full tables are generated from the evaluation file: [RESULTS.md](docs/RESULTS.md).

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
| Filings whose tags contradict each other | Unchanged source lines, documented rules, 253 stored checks against the filer's own totals, and differences left open | [ingest.py](backend/undercurrent/real/ingest.py) |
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

356 backend tests. Of these, 90 cover the real workspace: partial downloads, damaged archives, changed columns, amendments, publication dates, look-through, every check, failed refreshes, and that no synthetic record can appear. The other 266 build a separate 300-company world for the sandbox and cover exposure arithmetic, the connected views, entity decisions, recorded time, calibration, small-network contagion, copula sampling, reproducibility, ledger parsing, claim verification, permissions, migrations and the full investigation workflow. 95 interface tests cover navigation, rendering, filters, both workspaces and error states on recorded responses. CI runs them on Ubuntu and Windows. The release workflow installs and starts the app on Windows, macOS and Linux before drafting a release.

## Limitations

* **One real lender.** The other 200 in the same data sets are listed but not imported.
* **Not yet compared with the original documents.** The real positions come from the SEC's data sets and agree with the totals the company reported, except for one cost total. A comparison line by line with the filed documents is built, but has not been run. [How to run it](docs/REAL_DATA.md#10-refresh-and-reproduce).
* **No credit judgement on real borrowers.** The filings give valuations, not accounts, ratings or outcomes.
* **Synthetic bank data in the sandbox.** Nothing there shows how the models would perform on a real portfolio.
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
| Real data: sources, checks, limits, refresh | [REAL_DATA.md](docs/REAL_DATA.md) |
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
backend/undercurrent/   real · synth · ingest · entities · analytics · onchain · ai · services · api
backend/tests/          pytest suite
frontend/src/           real · pages · components · lib
desktop/                Electron shell, PyInstaller and electron-builder configuration
scripts/                build, walk-throughs, results report, screenshots, start-up tests, public benchmark
```

Built with Python, FastAPI, SQLAlchemy, pandas, scikit-learn, LightGBM, NetworkX, SciPy, React, TypeScript, Vite and Electron.

[Apache License 2.0](LICENSE). Contributions: [CONTRIBUTING.md](CONTRIBUTING.md). Changes: [CHANGELOG.md](CHANGELOG.md).
