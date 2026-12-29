<p align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="brand/wordmark-reverse.svg"><img src="brand/wordmark.svg" alt="Undercurrent" width="330"></picture></p>

<p align="center"><b>Private credit and markets, read from the source</b><br>See what connects. Understand what changes. Act with evidence.</p>

<p align="center">
  <a href="https://github.com/mehdi24568/undercurrent/actions/workflows/ci.yml"><img src="https://github.com/mehdi24568/undercurrent/actions/workflows/ci.yml/badge.svg" alt="CI"></a>
  <a href="https://github.com/mehdi24568/undercurrent/releases"><img src="https://img.shields.io/github/v/release/mehdi24568/undercurrent" alt="Latest release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache--2.0-blue" alt="Apache 2.0 licence"></a>
</p>

<p align="center">
  <a href="#install">Install</a> ·
  <a href="#what-you-can-do">What you can do</a> ·
  <a href="#five-minutes">Five minutes</a> ·
  <a href="#how-it-works">How it works</a> ·
  <a href="#limits">Limits</a> ·
  <a href="#documentation">Documentation</a>
</p>

Undercurrent is a desktop application that shows what a lender is exposed to, through which paths, what changed, and when that could be known. Every figure opens the record it came from.

* **168 real lenders.** The private credit funds that report every position to the SEC: $558.7bn in 57,393 positions, included and ready offline.
* **Your own data.** Any table from Excel, CSV, JSON, a database, a link or the clipboard becomes a portfolio, a chart or a table to explore.
* **The markets.** The S&P 500 and its companies, sectors, loans, bonds, rates and currencies, read each day from their publishers. Live prices around the clock.

There is no generated data in it, no account, no key and no subscription. It runs on your computer.

![Overview of WhiteHorse Finance at 30 September 2026: investments of $569.1m, and what to look at first](docs/screenshots/overview.webp)

## The problem

A lender holds loans to a company. It also owns part of a fund that lends to the same company. Each position sits in its own schedule, and the reports run to hundreds of pages. So a simple question is hard to answer: **if this company fails, what do we lose, through which paths, and how sure are we?**

In the portfolio of WhiteHorse Finance, nine borrowers appear twice: in its own schedule and again inside its joint venture. Juniper Landscaping is a $2.8m position in the first list. With the venture it is **$7.6m**.

And across lenders: 36 of them print the name Integrity Marketing Acquisition in their latest report. On the same date they value it between 99.9% and 105.2% of cost.

## What you can do

| | |
|---|---|
| ![Exposure to one company](docs/screenshots/exposure.webp) **What are we exposed to?** Direct positions and the share held through a joint venture, counted once. Each step lists the lines of the report behind it. | ![Relationships of a borrower](docs/screenshots/relationships.webp) **How are they connected?** Only links that a stored record states. Possible matches are dashed and never enter a total. |
| ![What changed between two reports](docs/screenshots/changes.webp) **What changed?** Each report against the one before, split into money moved and value changed. | ![Timeline of one company](docs/screenshots/timeline.webp) **When could it be known?** The day something happened and the day it became public are kept apart. Set *As known on* to a past day to see only what was public then. |
| ![Scenario](docs/screenshots/scenario.webp) **What if values fell?** Markdowns you choose, applied to reported values. Arithmetic, with no probability attached. | ![Checks of one report](docs/screenshots/checks.webp) **Can it be trusted?** Every report is compared with the totals the lender stated. Differences are listed, not corrected. |
| ![One borrower at several lenders](docs/screenshots/borrower.webp) **Who else lends to them?** The same company name across all lenders, and how each of them values it. | ![Import of a file](docs/screenshots/import.webp) **And our own book?** Hand in a file. You see how it was understood, correct it, and get a report of every line that was left out. |
| ![Markets](docs/screenshots/markets.webp) **What did the markets do?** 47 daily series with their source, also since the balance date of the report you are reading. | ![Live prices](docs/screenshots/live.webp) **And right now?** Tokenised shares, currencies and crypto assets, last trades, refreshed every few seconds. |

All pictures come from the running application. [Take them yourself](docs/INSTALL.md#5-check-a-running-copy).

## Install

Download the file for your system from the [latest release](https://github.com/mehdi24568/undercurrent/releases/latest). Nothing else is needed.

| System | File | First start |
|---|---|---|
| Windows 10/11, 64-bit | `Undercurrent-Setup-<version>-x64.exe` | *More info → Run anyway* |
| macOS, Apple silicon | `Undercurrent-<version>-mac-arm64.dmg` | *System Settings → Privacy & Security → Open Anyway* |
| Linux, 64-bit | `Undercurrent-<version>-linux-x86_64.AppImage` | Make the file executable, then run it |

The packages are **not signed with a paid certificate**, so Windows and macOS warn on the first start. `SHA256SUMS.txt` in the release lets you check your download.

**From source** with Python 3.11+ and Node.js 20+:

```powershell
.\install.ps1
```
```powershell
.\run.ps1
```

On macOS or Linux: `./install.sh && ./run.sh`. Then open http://127.0.0.1:8000. Docker, settings and troubleshooting: [INSTALL.md](docs/INSTALL.md).

## Five minutes

1. **Overview.** WhiteHorse Finance is open. See what stands out at the latest balance date. Click a figure to see how it was obtained, and open the filing.
2. **Exposure.** Choose *Juniper Landscaping*: $2.8m direct and $4.8m through the joint venture make $7.6m. Open a line to read each cell as the source states it.
3. **As known on.** In the top line, choose 1 May 2025. Everything published later disappears.
4. **Lenders.** Open another one, for example Ares Capital with 1,422 positions. The list says for each lender whether its positions add up to the total it reported.
5. **Borrowers.** See which companies many lenders finance, and where their valuations differ most.
6. **Import.** Drop an Excel file, or paste cells. A list of loans becomes a portfolio with all the views above.
7. **Markets.** Compare the S&P 500 fund with senior loans over a year, then look at *Live prices*.

## How it works

```mermaid
flowchart LR
  A["SEC data sets<br/>your files"] --> B["Source lines<br/>stored unchanged,<br/>with checksum"]
  B --> C["Positions"]
  C --> D["Checks against<br/>stated totals"]
  D --> E["Views and scenarios<br/>every figure with its evidence"]
  M["Fund, rate, currency<br/>and price publishers"] --> E
```

**One test decides how a schedule is read.** Lenders tag their reports in very different ways. Undercurrent tries readings until the lines add up to the total the report states. For 110 of 168 lenders they do. For 52 they do not, most of them by a few percent, and the gap is shown next to the lender. Six state no total. → [DATA.md](docs/DATA.md#checks)

**Nothing is guessed silently.** `03/04/2026` can be two days, `1.234` two amounts, and a column without a currency is not in dollars by default. The whole column decides. What it leaves open, you are asked. → [IMPORT.md](docs/IMPORT.md)

**Figures say what they are.** Reported, calculated, inferred or modelled, each with a mark of its own. No rating, no default probability, no expected loss: nothing in the data could test them. → [METHODOLOGY.md](docs/METHODOLOGY.md)

**Market figures carry their real name.** The S&P 500 index is licensed data. So the net asset value of the fund that follows it is shown, and named as that. Real-time exchange prices are licensed too; the live page shows tokenised shares and says so.

## Engineering worth a look

| Problem | Approach | Code |
|---|---|---|
| 168 lenders, 168 ways to tag a schedule | Readings tried in a fixed order; the stated total is the judge | [generic.py](backend/undercurrent/credit/generic.py) |
| Reports whose tags contradict each other | Unchanged source lines, documented rules, 253 stored checks, differences left open | [ingest.py](backend/undercurrent/credit/ingest.py) |
| Files written by anyone, in any country | Header, decimal mark, date order, totals and units worked out per column | [shape.py](backend/undercurrent/files/shape.py) |
| Archives of 80 MB for 6 MB of interest | ZIP members read by byte range and checked against their checksum | [sec.py](backend/undercurrent/credit/sec.py) |
| Sources that fail | Last value with its date, the failure named, nothing filled in | [feeds.py](backend/undercurrent/markets/feeds.py) |
| A Python and React app for people without either | Electron window, bundled service, token for each session, start-up tests on three systems | [main.js](desktop/main.js) |

## Tests

332 backend tests and 81 interface tests. They cover damaged and hostile files, tables as statistics offices and exchanges write them, seven languages of headers and totals, changed columns, amendments, publication dates, look-through, every check, failing sources and access rules. Real source lines and recorded answers are used, and no test needs a network. CI runs them on Ubuntu and Windows. The release workflow installs and starts the application on Windows, macOS and Linux before it drafts a release.

```powershell
cd backend; ..\.venv\Scripts\python -m ruff check .; ..\.venv\Scripts\python -m pytest
```
```powershell
cd frontend; npm run lint; npm run typecheck; npm test; npm run build
```

## Limits

* **Reports are not live.** A quarterly report appears about 40 days after its balance date. *Since the balance date* shows how markets moved since, not what the portfolio is worth now.
* **52 lenders do not add up exactly.** Use the check next to each lender before you rely on a sum.
* **An equal name is not proof** that two lenders finance the same company, or hold the same loan.
* **Not yet compared with the original documents.** The positions come from the SEC's own extracts. A comparison with the filed documents is built and tested, but has not been run: the SEC asks for a contact, which only you can give.
* **No credit judgement.** The reports give valuations, not accounts, ratings or outcomes.
* **PDF files cannot be imported.** They hold the picture of a table.
* **For one person on one computer.** There are no user accounts, no encryption at rest and no independent security test. [SECURITY.md](SECURITY.md) lists what an institution would still need.

Decision support only. Not investment advice.

## Documentation

| Topic | Document |
|---|---|
| Install, settings, troubleshooting | [INSTALL.md](docs/INSTALL.md) |
| Where the data comes from, checks, limits | [DATA.md](docs/DATA.md) |
| Importing your own data | [IMPORT.md](docs/IMPORT.md) |
| How figures are calculated | [METHODOLOGY.md](docs/METHODOLOGY.md) |
| Architecture and decisions | [ARCHITECTURE.md](docs/ARCHITECTURE.md) |
| Tables and columns | [DATA_DICTIONARY.md](docs/DATA_DICTIONARY.md) |
| API | [API.md](docs/API.md) |
| Security | [SECURITY.md](SECURITY.md) |
| Design | [DESIGN.md](docs/DESIGN.md) |
| Build and release | [RELEASE.md](docs/RELEASE.md) |

```
backend/undercurrent/   credit · files · markets · chain · api
backend/tests/          pytest suite
frontend/src/           book · lenders · markets · imports · settings
desktop/                Electron shell, PyInstaller and electron-builder configuration
scripts/                build, library of lenders, walk-through, screenshots, start-up tests
```

Built with Python, FastAPI, SQLAlchemy, React, TypeScript, Vite and Electron.

[Apache License 2.0](LICENSE). Contributions: [CONTRIBUTING.md](CONTRIBUTING.md). Changes: [CHANGELOG.md](CHANGELOG.md).
