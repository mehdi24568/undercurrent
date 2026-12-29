# API

The interface uses this HTTP API and nothing else. Documentation with every field is served at `/docs` while the server runs.

* **Base:** `http://127.0.0.1:8000/api`, JSON in and out. Dates look like `2026-09-30`, ratios are fractions, amounts are in the portfolio's own currency.
* **Header.** Requests that change something or ask a source need the header `X-Undercurrent` with any value. Other websites cannot send it, so they cannot act in your name.
* **Access key.** If the server has one, open `/?key=<key>` once. The desktop app uses a token of its own.
* **Figures** are objects with `value`, `unit`, `kind`, `how`, `source`, `inputs` and `filing`. `kind` is reported, normalized, calculated, inferred, modelled or unavailable.
* **`period`** chooses a balance date. **`known`** hides everything that was not public yet on that day.
* **Longer work** answers `202` with a job. Ask `/api/jobs/{job_id}` for its progress.
* **Errors:** `403` not allowed, `404` unknown, `409` conflicts with the current state, `413` file too large, `422` invalid input, `502` a source could not be read. `detail` says what happened.

```powershell
Invoke-RestMethod "http://127.0.0.1:8000/api/portfolios/1552198/exposures?period=2026-09-30"
```
```powershell
Invoke-RestMethod http://127.0.0.1:8000/api/portfolios -Method Post -Headers @{ "X-Undercurrent" = "1" } -ContentType application/json -Body '{"cik":"1287750"}'
```

## Portfolios

| Method and path | Header | Purpose |
|---|---|---|
| `GET /api/portfolios` | no | Open portfolios with their latest figures |
| `POST /api/portfolios` | yes | Open a lender from the library: `{"cik": "…"}` |
| `DELETE /api/portfolios/{pid}` | yes | Remove a portfolio and its file |
| `GET /api/portfolios/{pid}/context` | no | Name, currency, balance dates, sources |
| `GET /api/portfolios/{pid}/portfolio` | no | Headline figures, where to look first, largest companies, history |
| `GET /api/portfolios/{pid}/positions` | no | Every position of a balance date |
| `GET /api/portfolios/{pid}/positions/{position_id}` | no | One position: each source cell, file, line, checksum, history |
| `GET /api/portfolios/{pid}/exposures` | no | Exposure by company: direct, through the venture, total |
| `GET /api/portfolios/{pid}/exposure` | no | One company (`issuer`): steps, records, history, other lenders with the same name |
| `GET /api/portfolios/{pid}/relationships` | no | The surroundings of one party (`focus`) |
| `GET /api/portfolios/{pid}/changes` | no | A report against the one before |
| `GET /api/portfolios/{pid}/timeline` | no | Events with the day they happened and the day they became public |
| `GET /api/portfolios/{pid}/sources` | no | Reports, checks, data sets, columns |
| `GET /api/portfolios/{pid}/search` | no | Companies and pages of this portfolio |
| `POST /api/portfolios/{pid}/scenario` | no | The portfolio under assumptions. Stores nothing |
| `POST /api/portfolios/{pid}/refresh` | yes | Look for new reports, or read earlier ones: `{"history": 4}` |
| `POST /api/portfolios/{pid}/filings/{accession}/check` | yes | Compare a report with the original document |

## Lenders and borrowers

| Method and path | Header | Purpose |
|---|---|---|
| `GET /api/lenders` | no | The library: every lender with its total and check |
| `POST /api/lenders/update` | yes | Fetch a newer month from the SEC |
| `GET /api/borrowers` | no | Companies by printed name, across lenders |
| `GET /api/borrowers/{key}` | no | One company: every lender that prints its name |

## Markets

| Method and path | Header | Purpose |
|---|---|---|
| `GET /api/markets` | no | All series with last value and changes, failed sources |
| `POST /api/markets/refresh` | yes | Read every source now |
| `GET /api/markets/series` | no | History of up to six series |
| `GET /api/markets/curve` | no | Treasury yields: latest, a month and a year before |
| `GET /api/markets/members` | no | Companies of the S&P 500 fund |
| `GET /api/markets/since` | no | Movement since a balance date |
| `GET /api/markets/live` | no | Last trades. Asks the exchange at most every four seconds |
| `GET /api/markets/live/history` | no | Hourly prices of thirty days for one pair |
| `GET /api/markets/live/listed` | no | Tokenised shares the exchange lists |
| `PUT /api/markets/live/watch` | yes | Your own list of shares |
| `GET /api/markets/onchain` | no | The last reading of the token contracts |
| `POST /api/markets/onchain` | yes | Read them at the newest finalised block |

## Files and tables

| Method and path | Header | Purpose |
|---|---|---|
| `POST /api/files` | yes | Hand in a file. Answers with the tables found in it |
| `POST /api/files/link` | yes | The same for a web address |
| `POST /api/files/look` | no | How one table is understood. Stores nothing |
| `POST /api/files/commit` | yes | Store it with the confirmed reading. Answers with a report |
| `GET /api/tables` | no | Imported tables |
| `GET /api/tables/{tid}` | no | One table: columns and source |
| `POST /api/tables/{tid}/rows` | no | Lines, filtered and sorted |
| `POST /api/tables/{tid}/group` | no | One figure for each value of a column |
| `POST /api/tables/{tid}/series` | no | Columns over time |
| `POST /api/tables/{tid}/refresh` | yes | Read its web address again |
| `DELETE /api/tables/{tid}` | yes | Remove the table |

## Application

| Method and path | Header | Purpose |
|---|---|---|
| `GET /api/health` | no | Whether the service answers, and its version |
| `GET /api/state` | no | Portfolios, tables and running work |
| `GET /api/jobs/{job_id}` | no | Progress and result of longer work |
| `GET /api/settings` | no | Settings and data folder |
| `PUT /api/settings` | yes | Change the SEC contact or the automatic reading of markets |
| `GET /api/activity` | no | What was done here |
| `GET /api/search` | no | Portfolios, lenders, borrowers, tables, market series |
