# Architecture

One Python service that also serves the web interface, and SQLite files on your computer. The desktop app wraps the same service in an Electron window. There is no server elsewhere, no account and no queue, because this size does not need them.

```mermaid
flowchart LR
  subgraph IN["Sources"]
    S["SEC data sets, EDGAR"]
    F["Your files, links, copied tables"]
    M["Fund, rate and currency files"]
    L["Exchange prices, token contracts"]
  end
  S --> C["credit/<br/>source lines → positions → checks"]
  F --> I["files/<br/>open → understand → confirm → store"]
  I -->|"portfolio"| C
  I -->|"table, series"| T[("tables/&lt;id&gt;.db")]
  C --> P[("portfolios/&lt;id&gt;.db<br/>one per portfolio")]
  M --> K["markets/"] --> W[("workspace.db")]
  L --> K
  P --> V["views, scenario<br/>every figure with its evidence"]
  V & T & W --> A["api/"] --> U["React interface"]
```

## 1. Packages

| Package | Does |
|---|---|
| `credit/` | Reads schedules of investments (`sec`, `reading`, `generic`, `ingest`), keeps them (`store`), answers questions (`views`, `scenario`), compares with the original (`original`), and holds the library of lenders (`library`, `bundled/`) |
| `files/` | Opens any table (`read`, `xlsx`), works out what its columns mean (`shape`), and stores it after confirmation (`importer`) |
| `markets/` | Which series are read and what each one is (`catalogue`), reading them (`feeds`, `live`, `fx`), figures for the screens (`views`) |
| `chain/` | A client that can only read five public contracts |
| `api/` | Routes, access rules, headers |
| `workspace.py`, `jobs.py` | What an installation holds; work that takes longer than a request |

## 2. Storage

Each portfolio is a database file of its own, so records of two lenders cannot mix, and removing one removes exactly its file. Two tables in it hold what was read, unchanged; triggers refuse an update or a delete. Everything else in the file is derived and can be rebuilt. An imported file goes through the same tables as an SEC report, so both have the same views, evidence and checks.

```
data folder
├── workspace.db      portfolios, tables, settings, market data, log
├── portfolios/       one database for each portfolio
├── tables/           one database for each imported table
├── files/            imported files, named by their checksum
├── markets/          exchange rates of the European Central Bank
└── lenders.zip       a newer library of lenders, if you fetched one
```

Tables and columns: [DATA_DICTIONARY.md](DATA_DICTIONARY.md).

## 3. A figure and its evidence

No number leaves the service alone. `views.py` returns an object with value, unit, kind, method, inputs and source, and the interface prints it without calculating anything of its own. A position leads to its source lines, with file, line number and checksum.

## 4. Reading any lender

Lenders tag their schedules in very different ways. Instead of a profile for each, `generic.py` tries readings until the kept lines add up to the total the report states: all lines, lines with a cost, without subtotals, without money market funds, without one group that belongs to somebody else. The first that fits wins. When none does, the closest is used and the gap is reported. Nothing is adjusted to fit.

## 5. Reading any file

The content decides which reader opens a file. All readers return the same thing: sheets of raw cells with their line numbers. `shape.py` then finds the header and decides for each column, from the cells that leave no doubt, how numbers and dates are written. What stays open is asked. `importer.py` stores only what a person confirmed and returns a report of every line left out.

## 6. Reading the markets

Sources are read in parallel, and one after the other within each source. A file that has not changed is not sent again. A failed source keeps its last values and says so. Live prices are passed through and reused for four seconds, however many windows are open. They are not stored.

## 7. Interface

React and TypeScript, with TanStack Query for data. Charts are drawn as SVG in `components/plot.tsx`, without a chart library. The address holds the chosen date, company and filters, so a view can be linked and reopened. Design rules: [DESIGN.md](DESIGN.md).

## 8. Desktop

`desktop/main.js` starts the bundled service on a free port of this computer, protects it with a token for the session, waits until it answers and opens the window. Closing the window ends the service. Boundaries: [SECURITY.md](../SECURITY.md#desktop-app).

## 9. Decisions

| Decision | Reason | What it costs |
|---|---|---|
| Only real records | A demonstration bank says nothing about real lending. Default models, alerts and approvals went with it, because no public record could test them | Fewer features than version 0.5 |
| SQLite, one file for each portfolio | Nothing to install, clear separation, simple backup by copying a folder | One person at a time; not for a team |
| No user accounts | The data is yours or public, on your computer | A server for others needs an access key and a proxy in front |
| Totals decide how a schedule is read | It works for lenders nobody studied, and it can be wrong only visibly | 52 of 168 lenders do not add up exactly |
| The net asset value of a fund instead of an index level | Index levels are licensed | Distributions are missing from returns |
| No PDF import | A PDF holds the picture of a table. Reading it would mean guessing | You need the Excel or CSV file |
