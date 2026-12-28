# Architecture

Undercurrent is a **modular monolith**: one Python service that also serves the web interface, one relational database, and local model files. The desktop edition wraps the same service in an Electron shell. There are no microservices, queue or graph database, because this size does not need them.

## 1. Layers

```mermaid
flowchart TB
  subgraph S["Sources"]
    S1["32 bank extracts (synthetic)"]
    S2["Uploads and CSV imports"]
    S3["Public Ethereum contracts<br/>read-only, on request"]
  end
  subgraph I["Ingestion and identity"]
    I1["ingest/<br/>spread, validate, scale units"]
    I2["entities/<br/>match names, explain, decide"]
    I3["onchain/<br/>four read methods"]
  end
  subgraph D["Canonical store"]
    D1[("db.py<br/>48 tables, effective and recorded time")]
  end
  subgraph A["Analytics, deterministic"]
    A1["book.py<br/>FX and merges applied once"]
    A2["ledger.py, exposure.py<br/>one line per record"]
    A3["metrics.py<br/>what was known when"]
    A4["models.py, anomaly.py<br/>PD, unusual reporting"]
    A5["network.py<br/>graph, DebtRank"]
    A6["stress.py, portfolio.py<br/>shocks, simulation"]
    A7["signals.py, backtest.py<br/>alerts and their quality"]
  end
  subgraph E["Evidence and AI"]
    E1["evidence.py<br/>typed, sourced facts"]
    E2["memo.py, copilot.py, assist.py<br/>rules or a local model"]
    E3["verify.py<br/>value, sign, unit, date, name"]
  end
  subgraph W["Workflow"]
    W1["investigations, cases, watchlist<br/>four-eyes, fingerprints"]
    W2["audit.py<br/>hash chain"]
    W3["value.py<br/>observed and compared"]
  end
  UI["api/ → frontend/<br/>browser or Electron"]
  S1 & S2 --> I1 --> I2 --> D1
  S3 --> I3 --> D1
  D1 --> A1 --> A2 & A3
  A2 --> A5 & A6 & A7
  A3 --> A4 --> A6 & A7
  A2 & A4 & A7 --> E1 --> E2 --> E3 --> W1
  W1 --> W2
  W1 --> W3
  A2 & W1 --> UI
```

Every page reads the same tables, ledger, alerts and evidence. No screen calculates its own version of a figure.

## 2. Backend (`backend/undercurrent/`)

| Module | Responsibility |
|---|---|
| `config.py`, `db.py` | Settings; tables, sessions, additive migration |
| `synth/` | Generated bank world: raw files plus separate truth files used only for evaluation |
| `ingest/` | Label mapping, unit scaling, accounting checks, provenance |
| `entities/` | Normalising, blocking, scoring, benchmarks |
| `analytics/` | Everything numerical. Pure functions over an in-memory book |
| `onchain/` | JSON-RPC client, contract registry, snapshot collector, token arithmetic |
| `ai/` | Evidence packs, composers, verifier, safety, providers |
| `services/` | Name decisions, ledger views, scenarios, cross-market, investigations, cases, value, import, storage, audit |
| `api/` | Routers by area, authentication, roles, security headers, application state |
| `bootstrap.py`, `cli.py` | Build pipeline and commands |

Dependencies point one way: `api → services → analytics → db`. Analytics know nothing about users, HTTP or language models.

## 3. State and refresh

`api/state.py` holds the book, ledger, graph and current alerts in memory. A change that affects exposure, such as confirming a name, reloads the book and recalculates the ledger. Loss figures are simulated again with the same seed. PDs and alerts need a longer run, so they are marked as out of date until it finishes. The interface shows that.

## 4. Frontend (`frontend/src/`)

React, TypeScript and TanStack Query.

| Group | Pages |
|---|---|
| Portfolio | Overview, Connected exposure, Positions, Exposure ledger, Cross-market |
| Intelligence | Intelligence feed |
| Entities & relationships | Relationship graph, Entity registry, Contagion map |
| Financial analysis | Financials, Credit timeline |
| Scenarios & stress | Scenario studio |
| Investigations & decisions | Investigations, Decision cases |
| Data quality & evidence | Data & audit, Models & evidence, Value. Settings sits below the menu |

The company dossier and the fund page open from any of them. The chosen company is kept in one place (`lib/entity.tsx`), so its bar and its links are the same on every page.

The charts are drawn with SVG, using D3 for scales, shapes and the force layout only. They receive finished figures. The interface never adds up exposures or losses itself: `services/connected.py`, `graph.py` and `timeline.py` prepare them, and tests compare what is drawn with what was sent.

Filters live in the address, so a view can be linked, saved and reopened. A failing page shows an error and leaves the rest usable.

## 5. Desktop

```
Electron main process
  ├─ creates a session token and, on first run, a signing secret
  ├─ starts the bundled service on a free loopback port
  ├─ waits for /api/health, sets the token as an httpOnly cookie, loads the interface
  └─ stops the service when the app closes
Bundled service (PyInstaller)
  ├─ applies a staged restore, unpacks the sample data on first run, migrates
  └─ refuses requests without the session token (403)
Window: sandboxed, no Node access, navigation pinned to the service, permissions denied
```

User data lives in the operating system's application-data folder and survives upgrades.

## 6. Decisions

| Decision | Why | Cost |
|---|---|---|
| One process | Easy to run, review and package | Long jobs share it, in background threads |
| SQLite by default | No database server on a desktop | One writer at a time |
| Exposure as a ledger, not a query | Each figure can be opened down to its record | About 840 lines per quarter to rebuild. Fast at this size |
| Recorded time everywhere | Honest evaluation, and "what did we know then" | A second panel, and lower but truer model scores |
| Uncertain names link nothing | A guess never changes exposure | An "unlinked" amount until someone decides |
| Merges as an overlay | Reversible, sources untouched | Applied at each load |
| Relationships as views | Cannot drift from the data | Rebuilt in memory |
| On-chain reads through a tiny client | Four allowed methods are easy to review. A full library could sign and send | Some interfaces cannot be read |
| Verifier independent of the author | Rules and models are checked alike | Strict wording for factual claims |
| Fixed-rule text without a model | Works offline and always verifies | Plainer prose |
| Hash-chained audit log | Shows tampering without extra infrastructure | Not a replacement for write-once storage |

More, with trade-offs: [DECISIONS_AND_LIMITATIONS.md](DECISIONS_AND_LIMITATIONS.md). API: [API.md](API.md). Tables: [DATA_DICTIONARY.md](DATA_DICTIONARY.md).

## 7. Ways to run

Desktop package, local server, development servers (`python -m undercurrent serve --reload` with `npm run dev`), or Docker with PostgreSQL. See [INSTALL.md](INSTALL.md).

## 8. Speed

Measured on 28 December 2026 on the development laptop (Windows 11, 8 logical processors, 16 GB), with the default sample, one user and no network layer. "First" is the first call after start-up, "then" the median of seven more. The connected views were measured the same way for version 0.4, with a second copy of the app running.

| Task | First | Then |
|---|---|---|
| Overview figures | 4.1 s, because losses are simulated again after a change to the book | 100 ms |
| Intelligence feed | 172 ms | 137 ms |
| Exposure ledger, 100 lines | 78 ms | 77 ms |
| Company dossier | 60 ms | 52 ms |
| Network map of the book | 126 ms | 101 ms |
| Relationships of one party | 2.6 s, while the registry is built | 53 ms |
| Connected exposure, one company | 57 ms | 58 ms |
| Connected exposure, whole book | 6.7 s, while the ledger is loaded | 209 ms |
| Relationship graph, a company | 6.8 s, while the registry is loaded | 98 ms |
| Relationship graph, the bank | 459 ms | 502 ms |
| Credit timeline, three years | 275 ms | 345 ms |
| Fund page | 124 ms | 155 ms |
| Latest stress run | 384 ms | 306 ms |
| Name review list | 485 ms | 561 ms |
| Models, cross-market, search | 32–79 ms | 24–70 ms |
| Copilot answer by fixed rules | 139 ms | — |
| Copilot answer by a local model (`qwen3:1.7b`, no graphics card) | 104 s | 66 s, another question |
| Scenario run with 20,000 simulations | 2.4 s | 2.5 s |

| Longer jobs | Time |
|---|---|
| Load book and results at start-up | 2.9 s |
| Build everything: generate, load, match, train, evaluate, simulate | 115 s |
| Install from a clean clone, including downloads, on a busy machine | 350 s |

There has been no test with many users or a much larger book.
