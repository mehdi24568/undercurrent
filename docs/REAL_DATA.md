# The real-data workspace

The first thing Undercurrent opens is a real portfolio: the investments of **WhiteHorse Finance, Inc.**, read from what the company filed with the US Securities and Exchange Commission (SEC). This page says where every figure comes from, how it was checked, and what it cannot tell.

The filings remain the authority. This is an analytical tool: before anyone relies on a figure, a professional should read the original filing. Every position links to it.

## 1. What is stored

| | |
|---|---|
| Lender | WhiteHorse Finance, Inc., CIK 1552198, a business development company (BDC) listed on Nasdaq |
| Data sets read | 24: the quarterly SEC BDC sets `2022q4` to `2025q4` and the monthly sets `2026_01` to `2026_11` |
| Filings | 18: thirteen 10-Q, four 10-K, one 10-K/A |
| Balance dates | 17, from 30 September 2022 to 30 September 2026 |
| Source lines kept | 28,125, byte for byte, each with file, line number and SHA-256 |
| Positions | 8,353, counting every date a filing states. 4,071 describe the filing's own balance date and are used: 2,512 of WhiteHorse and 1,559 of its joint venture |
| Portfolio companies | 214 |
| Source columns | 343 recorded, 29 read into fields. The others stay with their line and can be opened |
| Retrieved | 28 December 2026 |

These records ship with the application, so it works offline. The interface says so: *stored copy, not a live feed*, with the date.

## 2. Sources

| Source | Used for | Address |
|---|---|---|
| SEC BDC Data Sets: `sub.tsv` (filings), `soi.tsv` (schedules of investments), and `num.tsv` (numeric facts) from the newest set | Positions, terms, ownership of the joint venture | [catalogue](https://www.sec.gov/data-research/sec-markets-data/bdc-data-sets), [readme](https://www.sec.gov/files/bdc_readme.pdf) |
| SEC EDGAR company facts and submissions | Reported totals to check against, and the time each filing was accepted | `data.sec.gov/api/xbrl/companyfacts`, `data.sec.gov/submissions` |
| Global LEI register (GLEIF) | Possible legal-entity matches, shown for review only | [gleif.org](https://www.gleif.org) |

Source: U.S. Securities and Exchange Commission and Global Legal Entity Identifier Foundation. Neither endorses this project.

**Looked at and not used.** OpenFIGI identifies listed securities. Private loans carry no identifier that it could map, so it adds nothing here. No paid source and no key is needed.

## 3. Why WhiteHorse

201 lenders appear in the same data sets. A first company had to give a history, clear identities and a reason to look through:

* **History.** Seventeen balance dates in a row, and one amended annual report, which tests how versions are kept.
* **Identity.** All of its lines name the borrower by a tag. Several larger lenders tag none, which would leave only names to match on.
* **Look-through.** Its largest holding is a joint venture whose loans are listed, one by one, in the same filing. A borrower can therefore be reached directly, through the venture, or both.

The other 200 lenders are listed under *Sources → Other companies*, with counts only. Their amounts are not shown, because nothing about them has been checked.

## 4. From a filing to a position

1. **Lines are joined** when they share filing, date and the filer's own investment identifier. The data set spreads one position over several lines.
2. **Schedules are told apart** by the tags a line carries. Five tags appear only in WhiteHorse's own schedule, for example affiliation and share of net assets. A line without them that states industry, region or acquisition date belongs to the venture's schedule. A line with neither repeats a position printed elsewhere: it is kept, marked and never counted.
3. **A borrower is its issuer tag**, never its name. Where a line names one company and carries another company's tag, it is grouped by the printed name, and the conflict is recorded (13 filings).
4. **Names that look alike are not joined.** 16 pairs that may be one company, and 24 exact names in the LEI register, are shown as candidates. No total uses them.
5. **An empty cell stays empty.** 16 of the 138 positions of 30 September 2026 state no fair value. They are shown as *not stated*, not as zero.
6. **Unknown columns are recorded**, with the data set in which they first appeared.

Source lines and source files cannot be changed or deleted: the database refuses it. Everything else is rebuilt from them.

## 5. Four dates

| Date | Meaning |
|---|---|
| Balance date | The day the figures describe |
| Public since | When the public could first read the filing. Accepted by EDGAR in time: that moment. Accepted after the daily cut-off: 06:00 Eastern on the filing date |
| Data set published | When the SEC published the file the lines come from |
| Retrieved | When this application read it |

**As known on.** Choose a past date, and every filing that was not public yet disappears, amendments included. The amended annual report for 2024 is used only from 10 June 2025. Before that day, the first version is shown.

The filings state when a loan was acquired. For other changes they show only that something was different between two balance dates, so the timeline says *date not stated* and gives the interval.

## 6. What kind of figure it is

Every figure has a small mark and opens its evidence.

| Kind | In this workspace |
|---|---|
| **Reported** | Fair value, cost, principal, rates, maturity, net assets, debt, non-accrual amount |
| **Normalised** | Labels from tags, for example `HealthCareSuppliesMember` as *Health care supplies*. The original is shown beside it |
| **Calculated** | Exposure through the venture, fair value over cost, borrowings over net assets, counts, changes between filings |
| **Inferred** | Possible matches between companies. Never used in a total |
| **Modelled** | Results of a scenario. They follow from assumptions the user sets |
| **Not available** | Credit ratings, borrower accounts, sponsors, guarantors, covenants, default probability, expected loss |

Fair values are the company's own estimates. Most rest on inputs that cannot be observed in a market.

## 7. Exposure through the joint venture

WhiteHorse holds equity and subordinated notes of WHF STRS Ohio Senior Loan Fund. On 30 September 2026 they are carried at $115.7m, or 46% of net assets.

```
share    = WhiteHorse's investment in the venture ÷ the venture's loans = 115.660 ÷ 332.601 = 34.8%
through  = share × the venture's loan to a borrower
exposure = direct positions + through
```

* The venture itself is never added next to its borrowers, so each dollar counts once. Over all borrowers the exposure equals the reported investments.
* The share is an **allocation of the amount invested**. It is not a legal claim on the borrower.
* It is lower than the ownership percentage (65.71%), because the venture also borrows. If a loan inside it fails, the owners bear the loss before the bank does. The page of each borrower gives this larger amount as well.

## 8. Scenarios

A markdown is a percentage you choose: by instrument type, industry, company or maturity. The result is arithmetic on reported fair values.

* A position takes the largest markdown that applies. Markdowns do not add up.
* A loss inside the venture reaches WhiteHorse at its ownership share, and never exceeds what it has invested.
* All other assets and all borrowings stay as reported.
* A move in reference rates is applied to dollar loans that state principal, rate and spread, down to the stated floor. It covers interest received only.

There is no probability, no correlation and no expected loss here. The filings hold nothing that such a model could be tested against. The models of the synthetic sandbox are not applied to these companies.

## 9. Checks

Reading a file is not proof of having read it correctly. Each filing is compared with totals the company reported itself.

| Check, per filing | Agrees | Differs |
|---|---|---|
| WhiteHorse's positions, fair value | 18 | 0 |
| WhiteHorse's positions, cost | 17 | 1 |
| The venture's positions, fair value | 18 | 0 |
| The venture's positions, cost | 18 | 0 |
| Total assets less liabilities, against net assets | 18 | 0 |
| Year-end schedule repeated in a later report: own, venture | 16, 16 | 0, 0 |
| Every stated share of net assets | 8 | 10 |
| Subtotals by industry: own, venture | 6, 3 | 12, 15 |
| `AssetsNet` tag, against net assets | – | 10 |

253 results are stored: 138 agree, 48 differ, 49 are remarks and 18 are not done yet. **No difference was corrected.** They are listed under *Sources → Filings and checks*:

* **Cost at 30 June 2025** is $3,384,000 below the stated total. One loan without a stated cost, to Chase Products Co., carries exactly this fair value. That is a likely reason, not a proof, so the gap stays open.
* **Shares of net assets:** one to four positions per filing do not match, by rounding or because the filer labelled them differently.
* **Industry subtotals:** in the filings that differ, most subtotals agree. The rest carry another label on the subtotal than on the positions.
* **`AssetsNet`** is a thousand times too small in ten filings. The scale is the filer's mistake. The figure is not used.

**Not done: a comparison with the original documents.** The positions come from the SEC's data sets, which the SEC extracts from the filings. The application can compare each position with the original XBRL document, and tests cover that code with a constructed document. It has not run against a real one, because the SEC serves its archive only to clients that declare a contact. All 18 filings are therefore marked *not done yet*. Section 10 shows how to run it.

## 10. Refresh and reproduce

The SEC asks automated clients to identify themselves. Set your own contact line in `.env` and restart:

```
SEC_USER_AGENT=Your organisation contact@example.org
```

Without it the application asks the SEC for nothing.

```powershell
.\.venv\Scripts\python -m undercurrent real status
```
```powershell
.\.venv\Scripts\python -m undercurrent real refresh
```
```powershell
.\.venv\Scripts\python -m undercurrent real check 0001104659-26-124203
```

`refresh` is also a button under *Sources → Data sets*. It reads the SEC's catalogue page and fetches the sets that are not stored yet. No period is written into the code. If the page cannot be read, it derives the next names from the pattern used so far and says so.

* **Little is downloaded.** A set is about 80 MB. The files needed are read out of it by byte range, about 6 MB, and checked against the archive's own checksum.
* **Requests are spaced** a quarter of a second apart and repeated with growing pauses when the server is busy.
* **All or nothing.** If anything fails, the stored records stay as they were, and the page shows the error with the last successful refresh. Synthetic records are never shown instead.
* **Corrections by the SEC:** if a set is published again with other content, both versions are kept.

The store is `real.db` in the data folder. Delete it, and the next start builds it again from the records that ship with the application.

`python scripts/real_workflow.py` walks through the workspace of a running copy in 15 steps, adds up the listed positions itself and compares the totals.

## 11. What it cannot tell

* **Which loans are on non-accrual.** The filing states the total. The data set does not mark the loans.
* **Why a loan disappeared.** Repaid, sold and written off look the same in a schedule.
* **Who stands behind a borrower.** Sponsors, owners, guarantors and other lenders are not in this data. A missing line in the relationship graph says nothing.
* **How a borrower is doing.** There are no accounts, ratings or covenants. A low valuation is an estimate, not a default.
* **Anything between two filings.** A quarterly report appears about 40 days after its balance date, an annual one about 65.
* **Whether two similar names are one company**, unless a record says so.

## 12. A second company

The reader is written for one filer. Which tags separate the schedules was established for WhiteHorse, filing by filing (`PROFILES` in `backend/undercurrent/real/ingest.py`). Another lender needs its own profile and has to pass the same checks before it appears. Some labels in the interface still name WhiteHorse and would have to become variable.
