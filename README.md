# Undercurrent

**Connected-exposure early warning for credit portfolios.**
Undercurrent shows a lender what a borrower's failure would actually cost it, counting direct loans, look-through exposure via the funds it finances, connected counterparties, and claims on the same collateral by other lenders, and why, with every number traced to a source.

> **Demonstration build on a synthetic dataset.** Every organisation, person, figure and document in the bundled data is fictional and machine-generated (demo lender: *Halvane Bank N.A.*). Model results measure recovery of a known data-generating process, not real-bank performance. Decision support only: Undercurrent recommends; credit officers decide.

![The book: exposure resolved across the loan system and financed funds](docs/screenshots/book.jpg)

---

## Why this product

Entity-level early-warning scores are a crowded market (Moody's EDF-X, MSCI | Moody's, S&P iLEVEL, Chronograph). What is still poorly served is the **network view of a lender's own book**. US banks now lend about **$1.7tn to non-bank financial intermediaries**, about 12% of loans and the fastest-growing segment, often to private credit funds that lend to the same companies the bank lends to directly. The 2025–26 collapses (First Brands, Tricolor; allegations of receivables pledged several times and off-balance-sheet financing) showed the cost of not seeing the whole picture. Supervisors (IMF, Fed, Bank of England) name interconnectedness and opacity as the monitoring gap, and Basel large-exposure rules already require connected-counterparty analysis.

The product thesis is in [docs/PRODUCT_THESIS.md](docs/PRODUCT_THESIS.md); the cited landscape review is in [docs/COMPETITIVE_RESEARCH.md](docs/COMPETITIVE_RESEARCH.md).

**Primary user:** the early-warning / portfolio-monitoring analyst at a bank with both a direct corporate book and a fund-finance book. **Approver:** the senior credit officer.

## The workflow: Signal → Exposure → Contagion → Evidence → Decision

| Step | What Undercurrent does |
|---|---|
| **Resolve** | Links ~2,200 raw names from the loan system, 6 fund look-through reports, a collateral registry and vendor trade data to a legal-entity master (learned matcher; 100% auto-link precision and 96.5% recall out of sample on synthetic data; uncertain matches go to an analyst queue). |
| **Aggregate** | Direct EAD + look-through EAD (back-leverage allocated to each fund's underlying borrowers) + connected groups (control and ≥50% revenue dependence), compared against 10% / 25% of Tier 1. Two large exposures in the demo are **visible only with look-through**. |
| **Detect** | Point-in-time metrics panel; a calibrated **discrete-time hazard model** (PD term structure, test AUC 0.83); covenant headroom on credit-agreement *and* reported EBITDA; reporting-anomaly detection; and **debt-schedule reconciliation**, which finds claims seen in fund reports and lien filings but missing from the borrower's own debt schedule. |
| **Prioritise** | A ranked queue: PD × loss impact × corroborating evidence, every signal linked to its source records. |
| **Propagate** | DebtRank contagion over supplier dependencies; a two-factor copula Monte Carlo **with and without contagion**; back-leverage modelled as a tranche behind each fund's equity cushion; five stress scenarios plus a scenario designer. |
| **Decide** | A case workspace: memo drafted deterministically or by an optional LLM, every claim typed and cited, **every figure verified** against evidence, submission gated on verification, approval by a *different* credit officer, Markdown/HTML export, hash-chained audit log. |

| Signals | Dossier |
|---|---|
| ![Signal queue](docs/screenshots/signals.jpg) | ![Obligor dossier](docs/screenshots/dossier.jpg) |
| **Depth chart and contagion** | **Verified memo and approval** |
| ![Depth chart](docs/screenshots/depth-chart.jpg) | ![Case memo](docs/screenshots/memo.jpg) |
| **Stress testing** | **Model governance** |
| ![Stress](docs/screenshots/stress.jpg) | ![Models](docs/screenshots/models.jpg) |

*Screenshots captured from the running application (built-in browser, 1440 × 900 viewport, scaled).*

## Quick start

**Requirements:** Python 3.11+; Node.js 18+ to build the web interface (or Docker only). No API keys, no external services.

**Windows (PowerShell)**
```powershell
.\install.ps1
```
```powershell
.\run.ps1
```

**macOS / Linux**
```bash
./install.sh && ./run.sh
```

**Docker (PostgreSQL + app)**
```bash
docker compose up --build
```

Open **http://127.0.0.1:8000** and choose a persona: *Rowan Ellery* (analyst) or *Jun Okafor* (credit officer). The install builds the dataset, ingests it and trains the models in about a minute. API documentation is at `/docs`.

### Five-minute walkthrough
1. **Book**: note *Large exposures: 2 visible only with look-through* and the contagion add-on to ES 99%.
2. **Signals**: the top obligor is *Varrow Motion Systems*. Use `j`/`k` to browse and `Enter` to open.
3. **Dossier → Overview**: hidden-leverage signals; the reconciliation shows a $270m SPV loan absent from the debt schedule, and a factoring lien on receivables.
4. **Dossier → Network → Run contagion**: suppliers in our book light up; fund cushions absorb the pool loss.
5. **Open watchlist case → Draft memo**: 46 typed claims, all figures verified; submit.
6. **Sign out → sign in as Jun Okafor → approve.** Four-eyes is enforced; the export carries the evidence appendix and audit hashes.
7. **Stress → Severe global downturn → Run**, then **Models** to see how the PD model was validated and where it falls short.

Keyboard: `Ctrl/⌘ K` command palette · `g` then `b s n t c d m` to switch sections · `Ctrl/⌘ J` copilot.

## Architecture

A modular monolith: FastAPI + SQLAlchemy (SQLite by default, PostgreSQL supported) serving a React/TypeScript app, with analytics in plain Python modules (pandas, scikit-learn, LightGBM, NetworkX, SciPy). Details and decisions: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

```
raw sources ─▶ ingest (spread · validate · resolve entities) ─▶ canonical store (provenance on every row)
           ─▶ analytics (metrics panel ─▶ hazard PD · anomaly · exposure · graph · Monte Carlo · stress ─▶ signals)
           ─▶ AI layer (evidence packs ─▶ memo/copilot ─▶ verifier) ─▶ workflow (cases · four-eyes · audit) ─▶ API ─▶ UI
```

## Models and evaluation

Temporal hold-out (train ≤2022Q4, calibrate 2023, **test 2024Q1–2025Q3**, outcomes to 2026Q3), with cluster-bootstrap CIs over obligors. Full report: [docs/MODEL_EVALUATION.md](docs/MODEL_EVALUATION.md).

| Model (test period) | AUC | 95% CI | PR-AUC | Precision@20 |
|---|---|---|---|---|
| **Hazard GBM + network (champion)** | **0.832** | 0.73–0.91 | **0.259** | **23.6%** |
| GBM, financial features only | 0.837 | 0.74–0.91 | 0.232 | 22.1% |
| Logistic regression, all features | 0.816 | 0.74–0.88 | 0.201 | 17.9% |
| Neural net (MLP) | 0.698 | 0.58–0.80 | 0.112 | 16.4% |
| Ratio scorecard | 0.699 | 0.58–0.82 | 0.253 | 17.9% |
| Bank internal grade / covenant-breach rule | 0.674 / 0.606 | | | |

* **Lead time:** a 5% PD alert flags 73% of test-period defaults within the prior 8 quarters, against 17% for covenant breaches and 20% for the internal grade. The cost is alert volume: 20% of obligor-quarters (about 73 alerts a quarter), which is why the queue prioritises by impact and evidence.
* **Honest ablation:** network features do **not** raise aggregate AUC (Δ −0.002, CI −0.025 to +0.019). Their value lies in exposure aggregation, contagion and the deterministic reconciliation.
* **Reproducible:** the full bootstrap gives identical data hashes and metrics across runs and Python hash seeds.
* **Real-data sanity check (optional):** `python scripts/benchmark_public.py` runs the same estimator family on the public UCI Polish bankruptcy dataset: LR AUC 0.907, GBM AUC 0.954 (5-fold CV).

## AI, optional and verifiable

| `AI_PROVIDER` | Behaviour |
|---|---|
| `none` (default) | Deterministic memo composer and intent-routed copilot; every output is labelled "Deterministic (no LLM)". |
| `anthropic` | Claude via the official SDK (`ANTHROPIC_API_KEY`, default model `claude-opus-5-5`), structured JSON output, refusal fallback, read-only tool loop for the copilot. |
| `openai` | Any OpenAI-compatible endpoint, including self-hosted models (`OPENAI_BASE_URL`, `OPENAI_MODEL`). |

Whatever the provider, the **verifier** checks every number in a memo or answer against the evidence it cites; unsupported figures are flagged and block submission. The LLM has no write access.

## Data

Synthetic universe: 600 obligor groups, 2018Q1–2026Q3, nine raw feeds with realistic imperfections (name variants, unit slips, missing items, vendor estimates). The DGP, sources and ingestion rules are in [docs/DATA.md](docs/DATA.md). Regenerate with `python -m undercurrent bootstrap`.

## Testing

```powershell
cd backend; ..\.venv\Scripts\python -m pytest -q
```
```powershell
cd frontend; npm run lint; npm run typecheck; npm test; npm run build
```

Backend tests (48) bootstrap an isolated 300-group universe and cover spreading, validation, entity resolution, ratio arithmetic, **no-look-ahead**, hazard censoring, term-structure monotonicity, CCF and look-through maths, connected groups, DebtRank, Monte Carlo vs analytic EL, tranche absorption, stress monotonicity, the verifier (fabricated figures are caught), auth and roles, the four-eyes workflow, uploads, entity review, the audit chain (tampering is detected), security headers, and independence from Python's hash seed. Frontend tests (8) cover formatting, severity labels that never rely on colour alone, and charts with their table views. CI: [.github/workflows/ci.yml](.github/workflows/ci.yml).

## Repository structure

```
backend/undercurrent/   synth · ingest · entities · analytics · ai · services · api · cli · bootstrap
backend/tests/          pytest suite
frontend/src/           pages · components (charts, depth chart, book map, copilot) · lib
docs/                   PRODUCT_THESIS · COMPETITIVE_RESEARCH · ROADMAP · MODEL_EVALUATION · ARCHITECTURE · DATA · DESIGN · SECURITY
scripts/                benchmark_public.py
install.ps1 · install.sh · run.ps1 · run.sh · Dockerfile · docker-compose.yml · .env.example
```

## Limitations

Synthetic data (see above); 30 defaulting groups in the test window, so confidence intervals are wide; trade dependencies are a single snapshot; contagion weights and correlations are assumptions; historical PDs in dossiers are re-scored in-sample; demo authentication has no passwords; no SSO, rate limiting or multi-tenancy; the Docker/PostgreSQL path was written but not executed in the development environment. See [docs/SECURITY.md](docs/SECURITY.md) and [docs/ROADMAP.md](docs/ROADMAP.md).

## Troubleshooting

| Symptom | Fix |
|---|---|
| `Dataset not initialised` (HTTP 503) | `python -m undercurrent bootstrap` (or re-run the installer). |
| UI says *Frontend not built* | Install Node.js 18+ and re-run the installer, or use `npm run dev` in `frontend/` (port 5173). |
| Signed out after restarting the server | Set `UC_SECRET_KEY` in `.env` (the installer does this). |
| Bootstrap fails with "file in use" on Windows | Stop the running server first; the bootstrap recreates the SQLite file. |
| Port 8000 busy | `.\run.ps1 -Port 8010` / `./run.sh 8010`. |

## License

[Apache License 2.0](LICENSE): permissive, with an explicit patent grant, which enterprise and financial-services adopters generally prefer over MIT.
