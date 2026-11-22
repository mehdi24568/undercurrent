# Architecture

Undercurrent is a **modular monolith**: one Python service (FastAPI) that also serves the built React app, one relational database, and local model artifacts. The desktop edition wraps the same two pieces in an Electron shell. There are no microservices. Each layer below is a plain module with one job, so it can move to a worker later without changing its interface.

## 1. The shared intelligence engine

Every workspace (portfolio, financial analysis, relationships, investigations, scenarios, decisions) reads the same canonical data, entities, calculations, relationships, signals and evidence. Nothing is computed separately per screen.

```
 sources & ingestion   ingest/        file extracts and CSV imports → spreading → validation → entity resolution
        │                             (only auto/confirmed matches link) → source documents with SHA-256 → rejected rows kept
        ▼
 canonical data        db.py          organisations, groups, aliases, facilities & balances, fund positions, registry
        │                             claims, trade links, statements, debt schedules, events; effective AND recorded time
        ▼
 temporal &            analytics/metrics.py   effective panel + knowledge frame (as-of join on recorded time)
 relationship          services/relationships.py   relationship registry (type, source, validity, verification)
 intelligence          analytics/network.py   graph, centrality, explained paths, DebtRank contagion
        │
        ▼
 financial analytics   analytics/definitions.py (metric registry + traces) · exposure.py (EAD, look-through,
 & simulation          reconciliation, traces) · models.py (hazard PD) · anomaly.py · portfolio.py (copula MC) · stress.py
        │
        ▼
 signals &             analytics/signals.py + signal_catalog.py   rules with rationale, next step, uncertainty, basis,
 prioritisation        observation date; priority = PD × impact × corroboration; triage feedback (signal_review)
        │
        ▼
 evidence &            ai/evidence.py (typed, sourced evidence packs) · ai/verify.py (numbers vs cited evidence)
 verification          ai/safety.py (untrusted-text handling) · ai/{memo,copilot,assist}.py (deterministic or local model)
        │
        ▼
 workflow & decisions  services/investigations.py (signal → investigation → findings, questions, tasks → report)
        │              services/cases.py (decision case → memo → four-eyes approval → watchlist) · audit.py (hash chain)
        ▼
 workspaces & reports  api/ (FastAPI routers, roles, desktop token) → frontend/ (React workspaces) · exports (HTML/MD)
                       services/value.py (value realisation) · services/sources.py (sources & connectors)
```

## 2. Desktop topology

```
 Electron main process (desktop/main.js)
   ├─ generates a per-session token and a persistent secret (userData/config.json)
   ├─ picks a free loopback port; spawns the bundled backend:
   │     undercurrent-backend.exe desktop --port N --seed <resources>/seed.zip
   │     env: UC_DATA_DIR / UC_ARTIFACT_DIR → %APPDATA%\Undercurrent, UC_DESKTOP_TOKEN, UC_SECRET_KEY, UC_LOG_FILE
   ├─ splash window polls /api/health (token header) → shows progress, errors, "open logs", "retry"
   ├─ sets an httpOnly cookie uc_desktop=<token> for http://127.0.0.1:N, then loads the UI from the backend
   └─ on quit: stops the backend process tree; on a crash: offers restart, logs or quit
 Backend (PyInstaller one-folder bundle)
   ├─ applies a staged restore, unpacks the seed on first run, runs additive migrations, serves on 127.0.0.1 only
   └─ every request must carry the session token (cookie or header) → other local processes are refused (403)
 Renderer: contextIsolation, sandbox, no Node integration; navigation pinned to the backend origin; new windows denied
   (https links open in the system browser); all permission requests denied; IPC limited to info / open logs / open data
   folder / restart, and handlers check the sender's origin.
```

User data lives in the operating-system application-data folder (`%APPDATA%\Undercurrent` on Windows), never in the installation directory. Upgrades and uninstalls keep it. Backups are zip files with an SQLite online-backup snapshot plus the model artifacts. A restore is staged and applied at the next start, before the database opens.

## 3. Backend layout (`backend/undercurrent/`)

| Module | Responsibility |
|---|---|
| `config.py` | Settings from environment / `.env` (pydantic-settings), including desktop token and local-AI settings. |
| `db.py` | SQLAlchemy 2.0 models; engine and sessions; schema creation; additive in-place migration (`migrate`). |
| `synth/` | Deterministic synthetic universe with recorded time (received and report dates, knowledge-date cut-off); ground truth for evaluation only. |
| `ingest/` | Spreading, validation, ingestion with provenance; resolution status decides linking. |
| `entities/resolution.py` | Normalisation, blocking, similarity features, logistic matcher, evaluation. |
| `analytics/` | Book, metrics panels and knowledge frame, metric definitions and traces, models, anomaly, exposure and reconciliation, network, portfolio, stress, signals and catalogue, orchestration. |
| `ai/` | Evidence packs, memo composer, copilot (tool loop or retrieval-first), investigation assistance, verifier, untrusted-text handling, providers (Ollama local, Anthropic, OpenAI-compatible), runtime selection. |
| `services/` | Cases, investigations, triage, watchlist, relationships registry, financial analysis, value realisation, CSV importer, source registry, storage (backup, restore, demo reset), uploads, entity-resolution decisions, audit chain. |
| `api/` | App factory and security middleware, dependencies (auth, roles, state), routers: `routes_core`, `routes_work`, `routes_data`, `routes_intel`, `routes_platform`. |
| `bootstrap.py`, `cli.py` | Build pipeline; `serve`, `bootstrap`, `analytics`, `desktop`, `verify-audit`, `set-password`. |

## 4. Key decisions

| Decision | Why | Trade-off |
|---|---|---|
| Modular monolith, one process | Simple to run, review and package for desktop | Long jobs share the process (background threads, no queue) |
| SQLite default, PostgreSQL supported | Zero configuration; desktop needs no database server | `create_all` plus additive `migrate()`; destructive changes would need reviewed migrations |
| Recorded time and a knowledge frame | Evaluation and dossiers use only information available at the decision date | One extra panel (about 10 MB) and slightly lower, honest model metrics |
| Relationship registry as a view | Relationships cannot drift from the canonical tables | Rebuilt in memory (fast at this size) |
| Exposure trace and reconciliation as first-class APIs | Any headline figure can be reproduced line by line | More surface to test (covered) |
| Pending entity matches link nothing | No uncertain identity silently drives exposure | Exposure on pending names shows as *unallocated* until reviewed |
| Deterministic core, optional local AI | Every workflow works offline and without models | Plainer prose without a model |
| Retrieval-first answering for local models | Small models call tools unreliably; deterministic retrieval and verification keep answers grounded | The model cannot explore beyond the evidence selected |
| Verifier independent of the generator | Any output is checked the same way; mis-cited figures block | Strict for factual claims |
| Electron + PyInstaller one-folder bundle | No Python or Node needed by users; reuses the web UI unchanged | Large installer (Python scientific stack) |
| Per-session token + loopback binding | Other local processes and browsers cannot use the desktop's service | Token lives in memory; restarting the app issues a new one |
| Hash-chained audit log | Tamper evidence without infrastructure | Not a substitute for WORM storage in production |

## 5. API surface (selected)

| Area | Endpoints |
|---|---|
| Session | `POST /api/auth/login`, `GET /api/auth/me`, `GET /api/meta`, `GET /api/health` |
| Intelligence | `GET /api/feed`, `POST /api/signals/review`, `GET /api/signals/queue`, `GET /api/definitions` |
| Portfolio | `GET /api/portfolio/summary`, `GET /api/portfolio/history`, `GET /api/exposure/reconciliation`, `GET /api/groups/{id}/exposure-trace`, `GET/POST /api/watchlist` |
| Entities | `GET /api/entities`, `GET /api/relationships`, `GET /api/relationships/paths`, `GET /api/groups/{id}`, `GET /api/groups/{id}/network` |
| Financial analysis | `GET /api/groups/{id}/analysis`, `GET /api/groups/{id}/financials` |
| Investigations | `GET/POST /api/investigations`, `PATCH /api/investigations/{id}`, `/findings`, `/tasks`, `/assist`, `/escalate`, `/report` |
| Scenarios | `GET/POST /api/scenarios`, `POST /api/scenarios/{key}/run`, `POST /api/scenarios/sensitivity`, `POST /api/network/contagion` |
| Decisions | `GET/POST /api/cases`, `/draft`, `PUT /memo`, `/submit`, `/decision`, `/export`; `POST /api/copilot/ask` |
| Data | `GET /api/data/registry`, `/quality`, `/resolution`, `POST /api/data/resolution/{id}`, `/uploads`, `/imports/{kind}`, `/imports/{id}/commit` |
| Governance | `GET /api/models`, `GET /api/value`, `PUT /api/value/assumptions/{key}`, `GET /api/audit` |
| Platform | `GET/PUT /api/settings/ai`, `POST /api/ai/test`, `POST /api/admin/backup`, `GET /api/admin/backups`, `POST /api/admin/restore`, `POST /api/admin/demo-reset`, `GET /api/admin/job`, `GET /api/admin/diagnostics`, `GET /api/admin/logs` |

OpenAPI documentation is served at `/docs` (browser and server modes).

## 6. Frontend (`frontend/src/`)

`api.ts` (typed client) · `auth.tsx` · `lib/` · `components/` (shell with grouped sidebar, command palette, brand mark, guided tour, exposure trace and reconciliation drawers, copilot rail, chart primitives, depth chart, book map) · `pages/` (Overview, Feed, Portfolio, Entities, Analysis, Scenarios, Investigations, Cases, Models, Data, Value, Settings, Dossier, ChartPage, Login).

## 7. Running modes

* **Desktop (Windows installer):** see [RELEASE.md](RELEASE.md).
* **Local server:** `install.ps1` / `install.sh`, then `run.ps1` / `run.sh` → `http://127.0.0.1:8000`.
* **Development:** `python -m undercurrent serve --reload` plus `npm run dev` (Vite on :5173, proxying `/api`); `npm start` in `desktop/` runs the shell against the repository's Python environment.
* **Docker:** `docker compose up --build` (PostgreSQL plus the app). Written and kept in CI, but not executed in this development environment.
