<p align="center"><img src="brand/wordmark.svg" alt="Undercurrent" width="330"></p>

<p align="center"><b>See what connects. Understand what changes. Act with evidence.</b></p>

Undercurrent is a **financial intelligence and decision platform**. It turns fragmented financial records (loan systems, fund reports, registry filings, borrower statements, vendor data) into one picture of positions, counterparties and relationships. It shows what changed and why it matters, traces every figure to its source, explores what could happen next, and carries the work through investigation to a reviewed, documented decision.

> **Demonstration build on synthetic data.** Every organisation, person, figure and document in the bundled dataset is fictional and machine-generated (demo lender: *Halvane Bank N.A.*). Model results measure recovery of a known data-generating process, not real-world performance. **Decision support only:** Undercurrent recommends; people decide.

![Daily brief](docs/screenshots/overview.jpg)

## What it helps professionals answer

| Question | Where | What it does |
|---|---|---|
| **What do we have?** | Portfolios, Entities & relationships | Direct and look-through exposure through financed funds, connected groups against large-exposure limits, concentrations. Any headline number can be reproduced line by line (exposure trace, book reconciliation). |
| **What is changing?** | Overview, Intelligence feed | Signals that changed since last quarter, as known on the knowledge date, with rationale, observation date, next step and triage (useful or dismissed). |
| **Why is it happening?** | Financial analysis, dossiers | Statements as received, ratios against peers, covenant sensitivity, consistency checks (e.g. debt missing from a borrower's own schedule), model drivers, and calculation traces that recompute each ratio. |
| **What could happen next?** | Scenarios | Stress scenarios that re-score PDs and re-test covenants; copula Monte Carlo with supplier contagion; sensitivity of tail loss to every key assumption. |
| **What should we do?** | Investigations, Decision cases | Findings with source records, open questions and tasks, then an evidence-verified memo and four-eyes approval, then a watchlist item. Exportable reports and a hash-chained audit log. |
| **Is it worth it?** | Value realisation | What the platform measurably did (triage, turnaround, evidence coverage, adoption), kept separate from estimates under declared baselines. Losses avoided are not claimed. |

The flagship workflow follows a synthetic case: a borrower whose 270m receivables-SPV loan appears in a financed fund's report but not in the borrower's own debt schedule. The bank's true exposure is twice its direct figure.

| Intelligence feed | Exposure trace |
|---|---|
| ![Intelligence feed](docs/screenshots/feed.jpg) | ![Exposure trace](docs/screenshots/trace.jpg) |
| **Entities & relationships** | **Financial analysis** |
| ![Relationships](docs/screenshots/relationships.jpg) | ![Financial analysis](docs/screenshots/analysis.jpg) |
| **Investigation** | **Value realisation** |
| ![Investigation](docs/screenshots/investigation.jpg) | ![Value realisation](docs/screenshots/value.jpg) |

## Install

### Desktop (Windows)
Download `Undercurrent-Setup-0.2.0-x64.exe` from the GitHub release (or build it, see below) and run it. The installer is per-user and needs no administrator rights. It installs the app with a bundled backend; no Python, Node.js or database is needed. The app opens with a demo dataset already loaded. User data lives in `%APPDATA%\Undercurrent` and survives upgrades and uninstalls. Builds are unsigned unless signed at build time: SmartScreen may ask you to confirm (*More info → Run anyway*). The installer is about 194 MB and the installed app about 550 MB. [docs/RELEASE.md](docs/RELEASE.md) lists what was verified on Windows 11.

![Undercurrent desktop app on Windows](docs/screenshots/desktop.jpg)

### From source (any OS)
Requirements: Python 3.11+ and Node.js 18+.

```powershell
.\install.ps1
```
```powershell
.\run.ps1
```
On macOS or Linux: `./install.sh && ./run.sh`. Open **http://127.0.0.1:8000** and choose a persona: *Rowan Ellery* (analyst), *Jun Okafor* (credit officer) or *Platform Admin*.

### Docker (PostgreSQL)
`docker compose up --build`. Maintained in CI, but not executed in the development environment of this release.

## Five-minute demo
Use **Guided demo** in the sidebar, or follow these steps:
1. **Overview:** what changed this quarter and what deserves attention.
2. **Varrow Motion Systems:** the direct position, PD and covenant headroom; figures are labelled with the package they came from.
3. **Exposure trace:** direct 169.2m plus 180.6m through three fund positions equals 349.8m; connected group 13.8% of Tier 1.
4. **Entities & relationships:** funds holding its debt, registry filings by other secured parties, its receivables SPV, each with source and verification status.
5. **Evidence:** the SPV loan traced to the fund report and filing records.
6. **Scenarios:** severe downturn plus contagion; how much the tail depends on correlation.
7. **Investigate:** findings arrive with source records; add questions and tasks; export the report.
8. **Decision case:** escalate and draft the memo; every figure is verified.
9. **Approve as Jun Okafor** (four-eyes) and see the watchlist item; **Value realisation** shows what was measured.

Reset any time in **Settings → Reset demo workflow**.

## Optional local AI (Ollama)
Undercurrent works fully without AI. To add a local model: install [Ollama](https://ollama.com/download), run `ollama pull qwen3:1.7b` (or another model), then choose the model in **Settings → Local AI** and press *Test connection*. With a model connected:

* **Retrieval first.** The platform selects the evidence deterministically; the model writes cited claims; every figure is verified against the evidence it cites. Unsupported or mis-cited figures are flagged.
* **Read-only.** The model cannot change data or decisions. Text from documents is treated as untrusted data, never as instructions.
* **Local.** Only loopback addresses are accepted by default; data does not leave the machine.

On this release's test machine (CPU only, Ollama 0.40.16), `qwen3:1.7b` answered dossier questions in about 40–50 s with all claims verified. Larger models were slower. Details are in [CHANGELOG.md](CHANGELOG.md). No model weights are bundled.

## How it is built
A modular monolith: FastAPI + SQLAlchemy (SQLite by default, PostgreSQL supported) serving a React/TypeScript app, with analytics in Python (pandas, scikit-learn, LightGBM, NetworkX, SciPy), wrapped in Electron for the desktop. Read: [Architecture](docs/ARCHITECTURE.md) · [Data dictionary](docs/DATA_DICTIONARY.md) · [Model card](docs/MODEL_CARD.md) · [Value realisation](docs/VALUE_REALISATION.md) · [Decisions & limitations](docs/DECISIONS_AND_LIMITATIONS.md) · [Security](SECURITY.md) · [Release & build](docs/RELEASE.md) · [Design](docs/DESIGN.md) · [Product thesis](docs/PRODUCT_THESIS.md) · [Competitive research](docs/COMPETITIVE_RESEARCH.md) · [Roadmap](docs/ROADMAP.md) · [Audit](docs/AUDIT.md).

### Quantitative integrity, in brief
* **No look-ahead from reporting lags.** Sources carry the date they were received, and models, signals and dossiers use only what had arrived by each decision date. Measured effect: champion test AUC 0.827 → **0.793** (PR-AUC 0.277 → 0.165).
* **Honest comparison.** On the test window a regularised logistic regression (AUC 0.858) beats the pre-registered hazard champion. It is recorded for re-validation, not promoted on test results.
* **Predictive value vs intelligence value** are reported separately. Network features add no measurable AUC (Δ −0.004, CI −0.020 to +0.010); their value is in exposure aggregation, contagion and reconciliation.
* **Exposure reconciles:** every unit of back-leverage EAD is allocated exactly once (to an identified obligor or an explicit unallocated line), and this is tested.

## Development and tests
```powershell
cd backend; ..\.venv\Scripts\python -m ruff check .; ..\.venv\Scripts\python -m pytest
```
```powershell
cd frontend; npm run lint; npm run typecheck; npm test; npm run build
```
Backend tests (87) bootstrap an isolated universe and cover ingestion, entity resolution (including that pending matches link nothing), recorded-time integrity, exposure accounting and reconciliation, calculation traces, models, contagion, scenarios, workflows (triage, investigations, four-eyes, watchlist), imports, value metrics, migrations, backups, the desktop token, security headers, and adversarial AI cases. Build the desktop installer with `scripts\build_desktop.ps1` (see [RELEASE.md](docs/RELEASE.md)). Contributions: [CONTRIBUTING.md](CONTRIBUTING.md).

## Repository
```
backend/undercurrent/   synth · ingest · entities · analytics · ai · services · api · cli · bootstrap
backend/tests/          pytest suite (incl. adversarial AI tests)
frontend/src/           workspaces (pages) · components (shell, tour, traces, charts, depth chart) · lib
desktop/                Electron shell · PyInstaller spec · electron-builder config · icons
brand/                  mark, wordmark (light/dark), raster icon
docs/                   architecture · model card · data dictionary · value · decisions · release · design · research
scripts/                build_desktop · build_seed · public benchmark
```

## License
[Apache License 2.0](LICENSE): permissive, with an explicit patent grant.
