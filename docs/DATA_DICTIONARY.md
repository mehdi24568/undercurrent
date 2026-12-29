# Data dictionary

Dates are text in the form `2026-09-30`. Times are UTC. Amounts are in the portfolio's own currency, in units, not thousands. Ratios and rates are fractions: `0.05` is 5%. An empty cell means the source does not state a value.

## 1. Workspace (`workspace.db`)

| Table | One row is | Columns worth knowing |
|---|---|---|
| `portfolio` | An open portfolio | `id`: the lender's CIK, or `f-…` for an import. `kind`: `sec` or `file`. `summary`: figures for the list |
| `dataset` | An imported table that is not a portfolio | `kind`: `table` or `series`. `source`: file, checksum, sheet, address. `columns`: name, type, lowest and highest value |
| `setting` | One choice | SEC contact, reading markets by itself, own live prices |
| `activity` | One thing that was done | Time and a sentence |
| `feed` | One address market data comes from | `status`: `never`, `ok`, `failed`. When it was asked and when it last changed |
| `point` | One published value of one series on one day | `series`, `at`, `value` |
| `holding` | One company in the S&P 500 fund on one day | `weight` in percent, `shares`, `price` (calculated), `sector` |

## 2. Portfolio (`portfolios/<id>.db`)

**Stored as read. Never changed; the database refuses it.**

| Table | One row is | Columns worth knowing |
|---|---|---|
| `artifact` | A file or an answer, as it was retrieved | `url`, `member` (file inside an archive), `checksum`, `lines_total`, `lines_kept`, `retrieved_at`, `origin` |
| `raw_row` | One line of a source file | `line_no`, `sha256`, `cells`: every filled cell by column name |

**Derived. Rebuilt when rules or records change.**

| Table | One row is | Columns worth knowing |
|---|---|---|
| `filer` | The lender, or the owner of an import | `cik`, `name` |
| `filing` | A periodic report, or one balance date of an import | `period`, `accepted` (taken in by EDGAR), `available` (public since) and its basis, `amends` |
| `source_column` | A column seen in the source | `field`: what it is read into, empty if unused. First and last data set |
| `issuer` | A company | `key`: from the lender's own tag or the printed name. `name_source`: where the name comes from |
| `position` | One line of a schedule at one date | See below |
| `fact` | A total or ratio the report states | `concept`, `as_of`, `value`, `unit` |
| `reconciliation` | One comparison of what was read with what was reported | `status`: `agrees`, `difference`, `noted`, `outstanding`, `not_reported`. `extracted`, `reported`, `note` |
| `candidate` | A possible identity that nothing confirms | `scheme`, `target`, `basis`. `confirmed` is true only for the lender itself, whose register entry has the same name and state |
| `coverage` | What a data set holds for a lender | Number of positions, how many name their issuer by tag |
| `refresh` | One look for new records | `status`, `message` |

### `position`

| Column | Meaning |
|---|---|
| `identifier` | The line's text, as the lender prints it |
| `schedule` | `own`, `venture` (the joint venture's loans), or `repeat`: a line that repeats another and is never counted |
| `issuer_key` | The company |
| `kind` | `first_lien`, `second_lien`, `junior` (unsecured and subordinated debt), `equity`, `venture`, `other` (not classified) |
| `instrument`, `industry`, `region`, `affiliation` | Labels as stated |
| `fair_value`, `cost`, `principal`, `shares` | Amounts as stated |
| `pct_net_assets` | Share of net assets, as stated |
| `rate`, `spread`, `floor`, `cash_rate`, `pik_rate`, `base_rate` | Interest terms. PIK: interest added to the loan instead of paid |
| `maturity`, `acquired` | Dates as stated |
| `raw_ids` | The source lines it was read from |
| `problems` | What could not be read, or contradicts itself |
| `current` | Whether the line describes the report's own balance date |

## 3. Tables (`tables/<id>.db`)

One table with a typed column for each column of the source, and the line number.

## 4. Library of lenders (`credit/bundled/lenders.zip`)

An index of the 168 lenders with their totals and check, the source lines of each lender's latest report, and a list of borrowers by printed name. `credit/bundled/whitehorse.zip` holds the complete history of WhiteHorse Finance.
