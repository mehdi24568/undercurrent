# Architecture

Undercurrent is a **modular monolith**: one Python service (FastAPI) that also serves the built React app, one relational database, and file artifacts for trained models. There are no microservices. Every analytical stage is a plain module that can be lifted into a worker later without changing its interface.

```
                 ┌───────────────────────────── raw sources (CSV/XLSX, per feed) ─────────────────────────────┐
                 │ loan system · 6 fund look-through reports · collateral registry · borrower packages        │
                 │ debt schedules · trade dependencies · corporate registry · events · macro                  │
                 └──────────────┬─────────────────────────────────────────────────────────────────────────────┘
                                ▼
   ingest/      register sources (sha256) → spread packages (label mapping, unit scaling) → validate (identities,
                unit-slip detection) → entity resolution (learned matcher + review queue) → canonical store
                                ▼
   db.py        SQLite (default) / PostgreSQL: entities, obligor groups, aliases, facilities & balances, holdings,
                claims, trade links, statements, debt schedules, events, issues, scores, signals, cases, memos, audit
                                ▼
   analytics/   book (frames) → metrics panel (point-in-time ratios, covenants, reconciliation, network features)
                → models (hazard GBM champion + challengers, calibration, evaluation) → anomaly (Isolation Forest)
                → exposure (direct, look-through, connected groups, concentrations) → network (graph, DebtRank, layout)
                → portfolio (copula Monte Carlo + contagion + tranche) → stress (transmission + re-scoring) → signals
                                ▼
   ai/          evidence packs (typed, sourced) → memo composer (deterministic | Claude | OpenAI-compatible)
                → verifier (numbers vs cited evidence) ; copilot (tool loop or intent router) + answer verification
                                ▼
   services/    cases (four-eyes workflow, export), uploads (spread → preview → commit), resolution review,
                hash-chained audit log
                                ▼
   api/         FastAPI routers, role-based permissions, signed tokens, security headers, SPA hosting
                                ▼
   frontend/    React 18 + TypeScript + Vite; TanStack Query; custom SVG/canvas charts on d3-scale/d3-shape
```

## Backend layout (`backend/undercurrent/`)

| Module | Responsibility |
|---|---|
| `config.py` | Settings from environment / `.env` (pydantic-settings). |
| `db.py` | SQLAlchemy 2.0 models, engine/session management, schema creation and versioning. |
| `synth/` | Deterministic synthetic universe and raw-file writers, plus ground truth for evaluation only. |
| `ingest/` | Spreading (chart-of-accounts mapping), validation rules, ingestion pipeline with provenance. |
| `entities/resolution.py` | Normalisation, blocking, similarity features, logistic matcher, evaluation. |
| `analytics/` | Book loader, metrics panel, models, anomaly, exposure, network, portfolio, stress, signals, orchestration. |
| `ai/` | Evidence packs, memo composers, claim verifier, copilot, provider adapters. |
| `services/` | Case workflow, uploads, entity-resolution decisions, audit chain. |
| `api/` | App factory, dependencies (auth, roles, state), routers, in-memory analytics state. |
| `bootstrap.py`, `cli.py` | End-to-end build and command-line entry points. |

## Key design decisions

| Decision | Why | Trade-off |
|---|---|---|
| Modular monolith, one process | Simple to run, review and deploy for a single-team product | Long analytics jobs share the process; they run in a background thread, and a queue/worker is a later step |
| SQLite default, PostgreSQL supported | Zero-configuration demo; PostgreSQL via `DATABASE_URL` (docker-compose) | `create_all` instead of migrations; Alembic is on the roadmap |
| Analytics computed in batch, served from memory | Sub-100 ms API responses; models are retrained only when data changes | Entity-resolution edits refresh exposures immediately, but models and signals wait for the next analytics run (the UI says so) |
| Point-in-time panel as the single feature source | Prevents leakage; one place to test | Rebuilt per run (≈10 s at this size) |
| Hazard model as champion | PD term structure; handles censoring | ~8× training rows |
| Deterministic composer alongside LLM | Platform fully usable without any API key; verifiable baseline | Prose is plainer than an LLM's |
| Verifier independent of generator | Any model's output is checked the same way | Strict: an analyst-computed difference must be cited or justified |
| Hash-chained audit log | Tamper evidence without external infrastructure | Not a substitute for WORM storage in production |
| Custom charts instead of a chart library | Full control of encoding, accessibility (table views), and visual identity | More code to maintain |

## API surface (selected)

| Endpoint | Purpose |
|---|---|
| `POST /api/auth/login`, `GET /api/auth/me`, `GET /api/auth/demo-users` | Sign-in (demo personas or passwords) |
| `GET /api/meta` | As-of date, synthetic notice, model version, AI status |
| `GET /api/portfolio/summary` | Book figures, concentrations, connected groups, loss simulation, funds, queue preview |
| `GET /api/signals/queue` | Prioritised obligor queue with filters |
| `GET /api/groups/{id}` · `/financials` · `/network` | Dossier, spread financials and ratio series, ego network |
| `POST /api/network/contagion`, `GET /api/network/book` | DebtRank simulation, full book graph with layout |
| `GET/POST /api/scenarios`, `POST /api/scenarios/{key}/run` | Stress scenarios |
| `GET/POST /api/cases`, `POST /api/cases/{id}/draft` · `/submit` · `/decision`, `PUT /memo`, `GET /export` | Case workflow |
| `POST /api/copilot/ask` | Contextual copilot |
| `GET /api/data/sources` · `/quality` · `/resolution`, `POST /api/data/resolution/{id}`, `POST /api/data/uploads` · `/{id}/commit` | Data governance and ingestion |
| `GET /api/models`, `GET /api/audit`, `POST /api/admin/reanalyze` | Model governance, audit chain, analytics refresh |

Interactive OpenAPI documentation is served at `/docs`.

## Frontend layout (`frontend/src/`)

`api.ts` (typed client) · `auth.tsx` · `lib/` (formatting, storage, hooks) · `components/` (shell and command palette, copilot rail, chart primitives, depth chart, book map, UI atoms) · `pages/` (Book, Signals, Dossier, Chart, Stress, Cases, Data, Models, Login).

## Running modes

* **Local:** `install.ps1`/`install.sh` → `run.ps1`/`run.sh` serves API and UI on `http://127.0.0.1:8000`.
* **Development:** `python -m undercurrent serve --reload` plus `npm run dev` (Vite on :5173, proxying `/api`).
* **Docker:** `docker compose up --build` runs PostgreSQL plus the app, and bootstraps the dataset on first start.
