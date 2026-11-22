# Data dictionary

Canonical store: SQLite by default, PostgreSQL supported. ORM definitions are in `backend/undercurrent/db.py`. Amounts are **USD millions** unless stated. Periods are calendar quarters (`2026Q3`). Dates are ISO `YYYY-MM-DD`. Ratios are fractions (0.25 = 25%).

**Time.** *Effective* time is what a figure describes (`period`, `period_end`). *Recorded* time is when the bank had it (`received_date`, `report_date`, `filed_date`). The **knowledge date** (`schema_info.knowledge_date`) is the cut-off of the current extract. It advances when a later package is uploaded.

## 1. Reference and provenance

| Table | Grain | Key fields | Notes |
|---|---|---|---|
| `source_document` | one ingested file or import | `source_type`, `path`, `sha256`, `rows`, `synthetic` | Every stored row references its source document. Imports are `import:<kind>`. |
| `schema_info` | key/value | `as_of`, `knowledge_date`, `tier1_capital_usd_m`, `schema_version`, `model_version`, `model_artifact`, `analytics_stale`, `last_migration` | Dataset and system metadata. |
| `macro` | quarter | `base_rate`, `gdp_yoy`, `hy_spread_bp` | Stylised synthetic path, not real observations. |

## 2. Organisations, identity and relationships

| Table | Grain | Key fields | Notes |
|---|---|---|---|
| `entity` | legal entity, fund, sponsor, lender, agent | `ref` (registration or synthetic code), `kind`, `parent_id`, `ownership_pct`, `group_id`, `is_ours` | Kinds: operating, holding, spv, fund, sponsor, bank, manager, trade_finance, agent. |
| `obligor_group` | control-connected group | `top_entity_id`, `sector`, `country`, `sponsor_id`, `bank_direct`, `lookthrough`, `status`, `default_period` | The unit of credit analysis (ownership > 50% consolidates). |
| `alias` | raw name × source | `raw_name`, `source_type`, `entity_id` (proposal or link), `status`, `confidence`, `candidates`, `reviewed_by` | Status `auto` and `confirmed` **link** records; `pending` (analyst review) and `unmatched` link nothing. Original names are preserved. |

**Relationship registry** (a view built by `services/relationships.py`, not a table). Each relationship has `type`, `source`, `target`, `valid_from`, `valid_to`, `verification`, `confidence`, `record` and `attributes`.

| Type | From → to | Source record | Verification |
|---|---|---|---|
| `ownership` | parent → entity | corporate registry | registry (control if > 50%) |
| `sponsor` | sponsor → group | loan system / fund report | reported |
| `direct_lending` | our bank → group | loan system facility | system of record |
| `fund_finance` | our bank → fund | back-leverage facility | system of record |
| `fund_position` | fund → borrower entity | fund look-through report | matched (auto or confirmed) |
| `secured_claim` | secured party → debtor | collateral registry filing | registry (debtor match status kept) |
| `trade_dependency` | supplier → customer | vendor dataset | estimate (single 2026 snapshot) |
| `economic_interdependence` | supplier → customer | derived (share ≥ 50%) | derived |

## 3. Positions and obligations

| Table | Grain | Key fields | Notes |
|---|---|---|---|
| `facility` | facility | `facility_ref`, `lender_entity_id`, `borrower_entity_id`, `group_id`, `fund_entity_id` (back-leverage), `facility_type`, `seniority`, `collateral`, `covenants`, `maturity`, `is_ours` | Our own facilities and those visible from syndicates. |
| `facility_balance` | facility × quarter | `commitment`, `drawn`, `status`, `internal_grade`, `lgd_realised` | Loan system; real time. |
| `holding` | fund position × quarter | `fund_entity_id`, `borrower_entity_id`, `alias_id`, `group_id`, `instrument`, `par`, `fair_value`, `mark`, `pik`, `non_accrual`, `report_date` | Look-through reports; recorded at `report_date`. |
| `collateral_claim` | registry filing | `filing_no`, `debtor_entity_id`, `debtor_alias_id`, `secured_party_entity_id`, `collateral`, `filed_date` | Public record; available from the filing date. |
| `debt_schedule_line` | instrument × quarter | `instrument`, `lender_or_agent`, `borrower_entity`, `outstanding`, `received_date` | The borrower's own description of its debt. |
| `trade_link` | supplier → customer | `share`, `confidence`, `as_of` | Vendor estimate. |

## 4. Financial observations

| Table | Grain | Key fields | Notes |
|---|---|---|---|
| `financial_statement` | group × quarter | `values` (25 canonical items), `unit_reported`, `mapping`, `quality_status`, `received_date`, `upload_id` | Spread from packages. `quality_status`: ok, review, flagged. |
| `data_issue` | issue | `severity`, `issue_type`, `item`, `detail`, `status` | Identity breaks, unit slips (auto-corrected, pending confirmation), unknown entities. |
| `credit_event` | event | `event_type`, `event_date`, `description`, `source` | Servicing log and public default notices. |

Canonical items: revenue, cogs, gross_profit, opex, ebitda, ebitda_addbacks, adjusted_ebitda, d_and_a, ebit, interest_cash, interest_pik, tax, net_income, cash, receivables, inventory, payables, ppe, intangibles, total_assets, total_debt, other_liabilities, equity, capex, operating_cash_flow.

## 5. Financial definitions

Registered in `analytics/definitions.py`. The Financial analysis page recomputes each of these from the received package and checks it against the stored value.

| Metric | Formula | Unit | Availability |
|---|---|---|---|
| Net leverage (covenant basis) | (total debt − cash) / LTM adjusted EBITDA; 25x cap when EBITDA ≤ 0 | x | reported |
| Net leverage (reported) | (total debt − cash) / LTM reported EBITDA | x | reported |
| Interest cover | LTM adjusted EBITDA / LTM (cash + PIK interest); cap 20x | x | reported |
| Cash runway | cash / quarterly cash interest | quarters | reported |
| EBITDA margin | LTM EBITDA / LTM revenue | % | reported |
| Revenue growth | LTM revenue / LTM revenue four quarters earlier − 1 | % | reported |
| DSO | receivables / quarterly revenue × 91 | days | reported |
| Add-back share | LTM add-backs / LTM adjusted EBITDA | % | reported |
| Cash conversion | LTM operating cash flow / LTM EBITDA | % | reported |
| Unexplained cash movement | [Δcash₄q − (LTM OCF − LTM capex + Δdebt₄q − LTM PIK)] / LTM revenue | % revenue | reported |
| Covenant headroom | min over tests: (max leverage − leverage) / max leverage, (cover − min cover) / min cover; max leverage steps down 0.25x a year, plus waiver resets | % | reported |
| EBITDA decline to breach | 1 − (net debt / max leverage) / LTM adjusted EBITDA (leverage test); 1 − (min cover × LTM interest) / LTM adjusted EBITDA (cover test) | % | reported |
| Revolver utilisation | drawn / commitment, our revolvers | % | real time |
| Direct EAD | Σ drawn + 50% × undrawn (revolvers); drawn (term loans); performing or defaulted facilities | USD m | real time |
| Look-through EAD | Σ funds: back-leverage EAD × position par / fund pool par (all positions, non-accrual included) | USD m | reported |
| Unallocated look-through | back-leverage EAD × par of positions on unresolved or pending names / pool par | USD m | reported |
| Book total | direct EAD + allocated look-through + unallocated look-through | USD m | — |
| Connected-group exposure | Σ members' total EAD (control or ≥ 50% revenue dependence); a view, never added to the book total | USD m | — |
| Expected loss (pro rata) | Σ performing obligors EAD × LGD × PD | USD m | model |
| 12-month PD | calibrated hazard GBM, 1 − Π(1 − h_k), k = 1…4; obligors without a score use the median scored PD (disclosed) | % | model |

**LGD assumptions** (not estimated): super senior 25%, first lien 35%, second lien 55%, unsecured 60%, look-through 40%. **Large exposure:** connected exposure ≥ 10% of Tier 1 (limit 25%). Tier 1 is USD 3,000m (synthetic).

## 6. Analytics outputs

| Table / artifact | Content |
|---|---|
| `score` | PD (12-month and 8-quarter term), TreeSHAP drivers, anomaly score per group × decision quarter |
| `signal` | rule output: `code`, `family`, `severity`, `title`, `detail`, `metrics`, `evidence` (typed source references), `observed_at` (when the evidence was available), `first_seen` |
| `model_run` | champion, challengers, baselines, with metrics, parameters and data hash |
| `artifacts/panel.pkl` | knowledge frame: what was known at each decision date (with `reported_period`, `reported_at`, `info_age_q`) |
| `artifacts/panel_effective.pkl` | effective panel by statement period (history views) |
| `artifacts/evaluation.json` | every figure in the model card |

## 7. Workflow and governance

| Table | Content |
|---|---|
| `signal_review` | triage of a signal (group, code, period): status acknowledged / investigating / dismissed; usefulness useful / not useful; note; reviewer |
| `investigation` | subject (group, fund, portfolio, relationship), purpose, status, owner, summary, conclusion, timestamps |
| `finding` | finding, open question or note, with `claim_type` (observed, calculated, model, inference, hypothesis), `status` and `evidence` references |
| `task` | follow-up action with assignee and due date |
| `credit_case`, `memo` | decision case and versioned memos with verification results; `submitted_at`, `decided_at` |
| `watch_item` | monitoring item with reason, source (case, import, manual) and review date |
| `audit_log` | hash-chained record of every user action (actor, action, object, details, previous hash, hash) |
| `value_assumption` | declared baselines for value estimates (source: illustrative default or organisation baseline) |
| `app_setting` | runtime settings, e.g. the local AI provider and model (no secrets) |
| `upload` | package uploads and structured CSV imports, with row-level results kept |
