# API

The interface uses this HTTP API and nothing else. Interactive documentation with every field is served at `/docs` while the server runs.

* **Base:** `http://127.0.0.1:8000/api`. JSON in and out, ratios as fractions. Amounts are USD millions and quarters look like `2026Q3`, except under `/api/real`: amounts there are USD as filed, and dates are `2026-09-30`.
* **Sign in:** `POST /api/auth/login` returns a token. Send it as `Authorization: Bearer <token>`.
* **Desktop app:** every request must also carry the session token created by the app. Others get `403`.
* **Errors:** `401` not signed in, `403` not allowed, `404` unknown, `409` conflicts with the current state, `413` file too large, `422` invalid input, `429` live read repeated too soon, `502` public node unreachable.

```powershell
$t = (Invoke-RestMethod http://127.0.0.1:8000/api/auth/login -Method Post -ContentType application/json -Body '{"username":"analyst"}').token
Invoke-RestMethod "http://127.0.0.1:8000/api/ledger?limit=5" -Headers @{ Authorization = "Bearer $t" }
```

**Who.** *Any* means any signed-in role, including viewer.

| Role | May |
|---|---|
| `viewer` | read |
| `analyst` | read, and: review alerts, investigate, write and submit cases, decide on names and merges, upload, import, run scenarios, read the public ledger |
| `credit_officer` | everything an analyst may, and approve or return work done by others |
| `admin` | everything above, and settings, value assumptions, backups, restore, reset, analytics |

## Real data

Public SEC records from their own store. Nothing here reads the sandbox. Details: [REAL_DATA.md](REAL_DATA.md).

* *Reader*: nobody has to sign in while the server runs in demo mode, because the records are public. In password mode, any signed-in role.
* *Operator*: in demo mode, a request from the application itself, which sends the header `X-Undercurrent`. In password mode, analyst or higher.
* `period` chooses a balance date. `known` hides every filing that was not public yet on that day.
* Each figure is an object with `value`, `unit`, `kind`, `how`, `source`, `inputs` and `filing`. `kind` is reported, normalized, calculated, inferred, modelled or unavailable.

| Method and path | Who | Purpose |
|---|---|---|
| `GET /api/real/context` | reader | Lender, balance dates, data sets, retrieval date, last refresh |
| `GET /api/real/portfolio` | reader | Headline figures, points to look at first, largest borrowers, history |
| `GET /api/real/positions` | reader | Every position of a balance date, own and in the joint venture |
| `GET /api/real/positions/{pid}` | reader | One position: each source cell, how it was read, file, line, checksum, history |
| `GET /api/real/exposures` | reader | Exposure by borrower: direct, through the venture, total |
| `GET /api/real/exposure` | reader | One borrower (`issuer`): steps, records and history |
| `GET /api/real/relationships` | reader | Recorded links and possible matches around one entity (`focus`) |
| `GET /api/real/changes` | reader | A balance date against the one before |
| `GET /api/real/timeline` | reader | Dated changes with the day each became public, for the lender or one borrower |
| `GET /api/real/sources` | reader | Filings, checks, data sets and columns |
| `GET /api/real/library` | reader | Other lenders in the data sets, counts only |
| `GET /api/real/search` | reader | Find a borrower |
| `POST /api/real/scenario` | reader | Apply stated markdowns to reported fair values. Nothing is stored |
| `POST /api/real/refresh` | operator | Look for new data sets and add them. Needs `SEC_USER_AGENT` |
| `POST /api/real/filings/{accession}/check` | operator | Compare a filing with its original document. Needs `SEC_USER_AGENT` |

## Session and book

| Method and path | Who | Purpose |
|---|---|---|
| `GET /api/health` | public | Version and readiness |
| `GET /api/auth/demo-users` | public | Personas (demo mode only) |
| `POST /api/auth/login` | public | Sign in |
| `GET /api/auth/me` | any | Current user and permissions |
| `GET /api/meta` | any | Reporting date, knowledge date, model version, AI status |
| `GET /api/portfolio/summary` | any | Headline exposure, concentrations, loss figures |
| `GET /api/portfolio/history` | any | Exposure by quarter |
| `GET /api/search` | any | Search companies and cases |
| `GET /api/definitions` | any | Metric definitions and alert catalogue |

## Entities and relationships

| Method and path | Who | Purpose |
|---|---|---|
| `GET /api/entities` | any | Search the registry |
| `GET /api/groups/{gid}` | any | Company dossier |
| `GET /api/groups/{gid}/identity` | any | Identifiers, hierarchy, aliases, waiting names |
| `GET /api/groups/{gid}/financials` | any | Statements and ratios |
| `GET /api/groups/{gid}/analysis` | any | Ratios against peers, covenant sensitivity, consistency checks, and the five reconciliation questions |
| `GET /api/groups/{gid}/network` | any | Neighbourhood, up to three steps |
| `GET /api/groups/{gid}/context` | any | The few figures that follow a company from page to page |
| `GET /api/groups/{gid}/timeline` | any | Dated events and measures over 4 to 24 `quarters`, each marked observed, calculated or model |
| `GET /api/graph` | any | One party and its relationships in branches. Filters: `family`, `min_exposure`, `evidence`, `min_confidence`, `risk`, `ended`. `branch` with `offset` loads more of one branch |
| `GET /api/graph/detail` | any | Exposure, risk, records and next steps for one party |
| `GET /api/graph/search` | any | Find a company, fund, owner or instrument to start from |
| `GET /api/relationships` | any | Relationships with source, evidence class, confidence and validity |
| `GET /api/relationships/paths` | any | Explained paths between two parties |
| `GET /api/data/resolution` | any | Names waiting for review |
| `POST /api/data/resolution/{alias_id}` | analyst | Confirm, choose another company, or reject |
| `POST /api/data/resolution/{alias_id}/undo` | analyst | Undo the last decision |
| `GET /api/data/resolution-history` | any | Decisions with before and after |
| `GET /api/data/duplicates` | any | Possible duplicate companies |
| `GET /api/data/merges/preview` | any | Effect of a merge on exposure |
| `POST /api/data/merges` | analyst | Merge two groups, with a reason |
| `POST /api/data/merges/{merge_id}/reverse` | analyst | Reverse a merge |

## Exposure

| Method and path | Who | Purpose |
|---|---|---|
| `GET /api/ledger` | any | Ledger lines. Filters: `period`, `group_id`, `fund_id`, `system`, `pathway`, `status`, `currency`, `break_type`, `q`. `fmt=csv` exports |
| `GET /api/ledger/{line_id}` | any | One line: source record, adjustments, rule, missing information |
| `GET /api/exposure/reconciliation` | any | Book total against source systems |
| `GET /api/groups/{gid}/exposure-trace` | any | Every line behind one company's exposure |
| `GET /api/exposure/waterfall` | any | Direct claims, fund look-through, connected companies and the limit, step by step, for the book or one company (`group_id`). Includes the check that no line is counted twice |
| `GET /api/funds/{fund_id}` | any | A fund we finance: facility, pool, cushion, and our share of every position |
| `GET /api/source-documents/{doc_id}` | any | The file a record was read from, with checksum and load time |

## Alerts and investigations

| Method and path | Who | Purpose |
|---|---|---|
| `GET /api/feed` | any | What changed, with reasons |
| `GET /api/signals` | any | Alerts, optionally for one company |
| `GET /api/signals/queue` | any | Review order |
| `POST /api/signals/review` | analyst | Acknowledge, investigate or dismiss; useful or not |
| `GET /api/watchlist` | any | Monitored companies |
| `POST /api/watchlist` | analyst | Add |
| `POST /api/watchlist/{wid}/close` | analyst | Close |
| `GET /api/investigations` | any | List |
| `GET /api/investigations/suggestions` | any | Questions the current alerts raise, chosen by rule. Opens nothing |
| `POST /api/investigations` | analyst | Open, with findings from chosen alerts |
| `GET /api/investigations/{iid}` | any | Read |
| `PATCH /api/investigations/{iid}` | analyst | Summary, conclusion, risk rating, recommendations |
| `POST /api/investigations/{iid}/findings` | analyst | Add a finding, question or note |
| `PATCH /api/investigations/{iid}/findings/{fid}` | analyst | Support, refute, answer |
| `POST /api/investigations/{iid}/tasks` | analyst | Add a task |
| `POST /api/investigations/{iid}/tasks/{tid}/toggle` | analyst | Complete or reopen a task |
| `POST /api/investigations/{iid}/assist` | analyst | Suggested synthesis. Nothing is saved |
| `POST /api/investigations/{iid}/submit` | analyst | Send to a reviewer |
| `POST /api/investigations/{iid}/review` | credit officer | Approve or return. Refused for anyone who worked on it |
| `POST /api/investigations/{iid}/reopen` | analyst | Reopen |
| `POST /api/investigations/{iid}/escalate` | analyst | Open a decision case |
| `GET /api/investigations/{iid}/report` | any | HTML or Markdown report |

## Decision cases and copilot

| Method and path | Who | Purpose |
|---|---|---|
| `GET /api/cases` | any | List |
| `POST /api/cases` | analyst | Open |
| `GET /api/cases/{case_id}` | any | Read, with memo and verification |
| `POST /api/cases/{case_id}/draft` | analyst | Draft a memo from evidence |
| `PUT /api/cases/{case_id}/memo` | analyst | Save an edited memo; it is verified again |
| `POST /api/cases/{case_id}/submit` | analyst | Submit. Unverified claims block, unless justified in writing |
| `POST /api/cases/{case_id}/decision` | credit officer | Approve or return. Refused for authors |
| `GET /api/cases/{case_id}/export` | any | HTML or Markdown with evidence appendix |
| `POST /api/copilot/ask` | any | Evidence-backed answer |

## Network and scenarios

| Method and path | Who | Purpose |
|---|---|---|
| `GET /api/network/book` | any | Map of the book |
| `GET /api/network/structure` | any | Components, communities, dependence, vulnerability |
| `POST /api/network/contagion` | any | DebtRank from chosen companies |
| `GET /api/scenarios` | any | Built-in and own scenarios |
| `POST /api/scenarios` | analyst | Define a scenario. `409` if one with the same settings exists |
| `POST /api/scenarios/{key}/run` | analyst | Run and store |
| `GET /api/scenarios/{key}/latest` | any | Latest stored run, with its state: up to date, settings changed, or data or method changed |
| `GET /api/scenarios/compare` | any | Stored runs side by side |
| `POST /api/scenarios/sensitivity` | analyst | Loss against correlation, contagion, recovery or PD level |
| `GET /api/scenario-runs/{run_id}` | any | One stored run with its settings |
| `POST /api/scenario-runs/{run_id}/reproduce` | analyst | Run again and compare |
| `POST /api/scenario-runs/{run_id}/drivers` | analyst | Loss from each shock alone, and what the shocks add together. Takes some seconds, then stored with the run |

## Cross-market

| Method and path | Who | Purpose |
|---|---|---|
| `GET /api/cross-market` | any | Digital-asset book, public tokens, evidence classes |
| `POST /api/cross-market/observe` | analyst | Read the public contracts once. At least 15 seconds apart |

## Data

| Method and path | Who | Purpose |
|---|---|---|
| `GET /api/data/sources` | any | Files with checksums |
| `GET /api/data/registry` | any | Sources and connectors, freshness, terms |
| `GET /api/data/quality` | any | Data issues |
| `GET /api/data/uploads` | any | Uploaded packages |
| `GET /api/data/uploads/template` | any | CSV template |
| `POST /api/data/uploads` | analyst | Upload and preview a borrower package |
| `POST /api/data/uploads/{upload_id}/commit` | analyst | Store it |
| `GET /api/data/imports/kinds` | any | Supported CSV imports |
| `POST /api/data/imports/{kind}` | analyst | Validate and preview |
| `POST /api/data/imports/{upload_id}/commit` | analyst | Store accepted rows |

## Governance and value

| Method and path | Who | Purpose |
|---|---|---|
| `GET /api/models` | any | Model versions, evaluation, alert backtest |
| `GET /api/audit` | any | Audit log and chain check |
| `GET /api/value` | any | Value indicators and comparisons |
| `PUT /api/value/assumptions/{key}` | admin | Replace a declared assumption |
| `GET /api/views` | any | Your saved views |
| `POST /api/views` | any | Save a view |
| `DELETE /api/views/{view_id}` | any | Delete your own view |

## Administration

| Method and path | Who | Purpose |
|---|---|---|
| `GET /api/settings/ai` | any | AI status |
| `PUT /api/settings/ai` | admin | Choose no model or a local one |
| `POST /api/ai/test` | admin | Test the connection |
| `POST /api/admin/reanalyze` | admin | Re-run analytics |
| `GET /api/admin/reanalyze` | any | Progress |
| `GET /api/admin/job` | public | Background job status. Public because the user table is rebuilt during a full reset |
| `POST /api/admin/backup` | admin | Create a backup |
| `GET /api/admin/backups` | admin | List |
| `GET /api/admin/backups/{name}` | admin | Download |
| `POST /api/admin/restore` | admin | Stage a restore for the next start |
| `POST /api/admin/demo-reset` | admin | Clear the workflow, or rebuild everything |
| `GET /api/admin/diagnostics` | any | Version, database, model. File locations are shown to administrators only |
| `GET /api/admin/logs` | admin | Recent log lines |

## Stability

This is version 0.x. Paths and fields can change between minor versions, and the changelog says when they do.
