# Data model and dictionary

The canonical model, schema version 3. Definitions are in `backend/undercurrent/db.py`. SQLite by default, PostgreSQL supported. Amounts are **USD millions** unless stated, periods are quarters (`2026Q3`), dates are `YYYY-MM-DD`, and ratios are fractions (0.25 = 25%).

```mermaid
erDiagram
  source_document ||--o{ facility : "every stored row names its source"
  obligor_group ||--o{ entity : "control above 50%"
  entity ||--o{ entity_identifier : has
  entity ||--o{ alias : "known as"
  alias ||--o{ alias_decision : "reviewed by a person"
  obligor_group ||--o{ entity_merge : "overlay, reversible"
  facility ||--o{ facility_balance : "per quarter"
  facility ||--o{ collateral_link : "secured by"
  collateral_pool ||--o{ collateral_link : covers
  facility ||--o{ guarantee : "protected by"
  entity ||--o{ holding : "fund holds loan to borrower"
  entity ||--o{ instrument : issues
  instrument ||--o{ instrument_position : "we hold"
  instrument ||--o{ pool_constituent : "contains"
  instrument |o--o| instrument : represents
  instrument ||--o{ chain_address : "deployed at"
  chain_address ||--o{ chain_observation : "read at a block"
  relationship_record }o--o{ entity : "links any two parties"
```

## 1. Principles

* **Two times.** *Effective* time is what a figure describes (`period`, `valid_from`, `valid_to`). *Recorded* time is when the bank had it (`received_date`, `report_date`, `filed_date`). The **knowledge date** marks how far the current data goes.
* **Provenance.** Every stored row references a `source_document` with path, SHA-256 and row count.
* **Stable identifiers.** Internal numeric IDs, plus the source's own reference (`facility_ref`, `filing_no`, `guarantee_ref`, `instrument.ref`) and external identifiers.
* **Facts and inferences stay apart.** Links carry an evidence class, method, confidence and verification status.
* **Nothing depends on one provider.** Loaders translate each source into these tables, and analytics read only the tables.

## 2. Sources and system

| Table | One row per | Main fields |
|---|---|---|
| `source_document` | file or import | `source_type`, `path`, `sha256`, `rows`, `synthetic` |
| `schema_info` | key | reporting date, knowledge date, Tier 1 capital, schema and model version |
| `macro` | quarter | base rate, GDP growth, credit spread. A synthetic path, not real observations |
| `fx_rate` | quarter and currency | `usd_per_unit` for EUR, GBP and CAD |

## 3. Parties and identity

| Table | One row per | Main fields |
|---|---|---|
| `entity` | legal entity, fund, sponsor, lender, insurer, issuer, protocol | `ref`, `kind`, `parent_id`, `ownership_pct`, `group_id` |
| `entity_identifier` | identifier | `scheme` (LEI, registered address), `value`, validity |
| `obligor_group` | group under common control | top entity, sector, country, sponsor, `status`, `default_period` |
| `alias` | raw name and source | proposed or linked entity, `status`, `confidence`, candidates with reasons. `auto` and `confirmed` link records; `pending` and `unmatched` link nothing |
| `alias_decision` | decision by a person | before, after, note, who, when, whether undone |
| `entity_merge` | merge of two groups | survivor, reason, evidence, status, who reversed it and why. An overlay: source rows are never rewritten |

## 4. Claims and protection

| Table | One row per | Main fields |
|---|---|---|
| `facility` | loan facility | lender, borrower, type, seniority, collateral, covenants, maturity, `is_ours` |
| `facility_balance` | facility and quarter | commitment, drawn, status, internal grade |
| `facility_currency` | non-USD facility and quarter | contract currency, contract amounts, rate the source system booked |
| `holding` | fund position and quarter | fund, borrower, par, fair value, mark, PIK, non-accrual, `report_date` |
| `instrument` | bond, letter of credit, guarantee issued, derivative netting set, tokenised bond or fund, stablecoin | issuer, currency, seniority, maturity, coupon, `represents_instrument_id` |
| `instrument_position` | our position and quarter | nominal, FX rate, carrying amount, attributes such as price or market values |
| `pool_constituent` | loan inside a tokenised pool | borrower as reported, linked entity, par, mark, non-accrual |
| `guarantee` | guarantee received | facility, guarantor, type, coverage, cap, validity, legal opinion |
| `collateral_pool` | collateral pool | type, value, haircut, valuation date and basis |
| `collateral_link` | pool and facility | rank |
| `collateral_claim` | registry filing | debtor, secured party, collateral, filing date |
| `debt_schedule_line` | instrument on the borrower's own schedule | lender, outstanding, `received_date` |
| `trade_link` | supplier and customer | revenue share, confidence. A vendor estimate |

## 5. Relationships and public ledgers

| Table | One row per | Main fields |
|---|---|---|
| `relationship_record` | recorded link that no other table holds | type, both ends, `claim_class`, `verification`, `confidence`, `method`, evidence, observation date, validity |
| `chain_address` | ledger address | network, kind, attribution, `claim_class`, method, confidence, verification |
| `chain_observation` | value read at one block | raw reply, decoded value, function, block number, hash and time, node, `live` or `recorded` |

Other relationships are **views** over the tables above (`services/relationships.py`), so they cannot drift from the data:

| Type | From → to | Source | Evidence class |
|---|---|---|---|
| `ownership` | parent → entity | corporate registry | verified |
| `sponsor` | sponsor → group | loan system, fund report | stated by a third party |
| `direct_lending` | our bank → group | loan system | verified |
| `fund_finance` | our bank → fund | loan system | verified |
| `fund_position` | fund → borrower | fund report | an inference if the name was matched automatically, stated by a third party once confirmed |
| `secured_claim` | secured party → debtor | collateral registry | as above |
| `trade_dependency` | supplier → customer | vendor data | stated by a third party |
| `economic_interdependence` | supplier → customer | derived, share ≥ 50% | inference |

Tokens, issuers, underlying assets, wallets and protocols: [CROSS_MARKET.md](CROSS_MARKET.md).

## 6. Financial observations

| Table | One row per | Main fields |
|---|---|---|
| `financial_statement` | group and quarter | 25 standard items, reported unit, label mapping, quality status, `received_date` |
| `data_issue` | problem found on arrival | severity, type, item, status |
| `credit_event` | event | type, date, source |

Standard items: revenue, cogs, gross_profit, opex, ebitda, ebitda_addbacks, adjusted_ebitda, d_and_a, ebit, interest_cash, interest_pik, tax, net_income, cash, receivables, inventory, payables, ppe, intangibles, total_assets, total_debt, other_liabilities, equity, capex, operating_cash_flow.

## 7. Definitions

Registered in `analytics/definitions.py`. The Financial analysis page recalculates each ratio from the received package and says whether it matches. Exposure measures: [METHODOLOGY.md](METHODOLOGY.md#14-measures).

| Metric | Formula |
|---|---|
| Net leverage (covenant basis) | (total debt − cash) / last-four-quarter adjusted EBITDA; capped at 25x when EBITDA ≤ 0 |
| Net leverage (reported) | (total debt − cash) / last-four-quarter reported EBITDA |
| Interest cover | adjusted EBITDA / (cash + PIK interest), four quarters; capped at 20x |
| Cash runway | cash / quarterly cash interest |
| EBITDA margin | EBITDA / revenue, four quarters |
| Revenue growth | four-quarter revenue / the same a year earlier − 1 |
| Days sales outstanding | receivables / quarterly revenue × 91 |
| Add-back share | add-backs / adjusted EBITDA, four quarters |
| Cash conversion | operating cash flow / EBITDA, four quarters |
| Unexplained cash movement | [change in cash − (operating cash flow − capex + change in debt − PIK)] / revenue |
| Covenant headroom | smallest of (maximum − actual leverage) / maximum and (actual − minimum cover) / minimum |
| EBITDA decline to breach | how far EBITDA can fall before a covenant fails |
| Revolver use | drawn / commitment |
| 12-month PD | calibrated hazard model, 1 − Π(1 − h), four quarters. Companies without a score use the median, and the count is shown |
| Expected loss | Σ PD × EAD × LGD over performing companies |
| Connected exposure | Σ EAD of companies linked by control or ≥ 50% revenue dependence. A view, never added to the book |

A ratio with missing inputs is missing. It is never filled in.

## 8. Analytics

| Table or file | Content |
|---|---|
| `score` | PD by horizon, drivers and anomaly score per company and quarter |
| `signal` | Alert: code, severity, detail, metrics, evidence references, `observed_at`, `first_seen` |
| `model_run` | Models with metrics, parameters and data fingerprint |
| `scenario` | Built-in and own scenario settings |
| `scenario_run` | Results with the complete settings and a fingerprint of model, inputs and ledger |
| `metric_row` | Not used by this version. Kept so older databases open |
| `panel.pkl` | What was known at each decision date. Integrity-checked before use |
| `panel_effective.pkl` | The same metrics by reporting period |
| `evaluation.json` | Every figure in [RESULTS.md](RESULTS.md) |

## 9. Workflow and governance

| Table | Content |
|---|---|
| `app_user` | User, role, password hash (password mode) |
| `signal_review` | Triage of an alert: status, useful or not, note |
| `investigation` | Subject, purpose, owner, summary, conclusion, risk rating and rationale, recommendations, review status, reviewer |
| `finding` | Finding, question or note, with claim type, status, evidence and origin |
| `task` | Follow-up with assignee and due date |
| `credit_case` | Decision case with evidence snapshot, submission and decision |
| `memo` | Memo version with verification result and what produced it |
| `watch_item` | Monitored company, reason, review date |
| `saved_view` | A user's saved filters |
| `value_assumption` | Declared assumption for hypothetical estimates |
| `audit_log` | Hash-chained record of user actions |
| `app_setting` | Runtime settings. No secrets |
| `upload` | Uploaded packages and CSV imports with row results |

## 10. The real-data store

A database file of its own, `real.db`. Meaning and checks: [REAL_DATA.md](REAL_DATA.md). Amounts are USD as filed.

| Table | Content |
|---|---|
| `artifact` | A published file or API answer: provider, address, size, checksum, publication date, retrieval date. Cannot be changed |
| `raw_row` | One source line by column name, with line number and SHA-256. Cannot be changed |
| `source_column` | Every column seen, when it first and last appeared, and the field it is read into, if any |
| `filer` | The reporting lender |
| `filing` | One report: form, balance date, filing date, `accepted`, `available`, and the filing it amends |
| `issuer` | A portfolio company. The key is the filer's own tag |
| `position` | One line of a schedule for one date in one filing: `schedule` (own, venture, repeat), terms, amounts, and the lines it was read from |
| `fact` | A total or ratio the filer reported, used for checks and headline figures |
| `reconciliation` | Result of one check: expected, found, difference, status, note |
| `candidate` | A possible identity between two companies or with a register entry. Never used in a total |
| `coverage` | Which lenders each data set holds, with counts |
| `refresh` | Each attempt to look for new data, with its result |

## 11. Migration

`db.migrate()` runs at start-up. It creates missing tables, adds missing columns and records the change. It never drops or rewrites data. A test opens a database in the old schema and checks this.
