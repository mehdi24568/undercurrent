# Data: sources, checks and limits

Undercurrent contains no generated data. Everything on screen is a published record, a file you imported, or arithmetic on the two. This page says where each comes from, how it is checked, and what it cannot tell.

The publishers remain the authority. Before anyone relies on a figure, a professional should read the original. Every position links to its filing and every market series to its source.

## 1. Lenders: reports filed with the SEC

Business development companies (BDCs) are funds that lend to mid-sized companies. They have to publish every single position each quarter. The U.S. Securities and Exchange Commission turns these schedules into data sets, one per month.

| | Ships with the application | Can be read from the SEC |
|---|---|---|
| **WhiteHorse Finance** | Complete history: 18 reports, 17 balance dates from 30 September 2022 to 30 September 2026, 28,125 source lines | New reports, and each report compared with its original document |
| **168 lenders** | The latest report of each: 57,393 positions worth $558.7bn, from 195,867 source lines | Newer months, and earlier reports of a lender, six months at a time |

Both were read on 28 and 29 December 2026 from data sets up to November 2026. The source lines are stored byte for byte. Everything opens without a network, and every page shows the date of what it shows.

| Source | Used for |
|---|---|
| [SEC BDC data sets](https://www.sec.gov/data-research/sec-markets-data/bdc-data-sets) ([description](https://www.sec.gov/files/bdc_readme.pdf)) | Positions, terms, ownership of joint ventures |
| EDGAR company facts and submissions (`data.sec.gov`) | Reported totals to check against, and the moment a report became public |
| [GLEIF](https://www.gleif.org), the global LEI register | Possible legal-entity matches for WhiteHorse's borrowers, shown for review only |

### From a report to a position

1. **Lines are joined** when they share report, date and the lender's own identifier. The data set spreads one position over several lines.
2. **The lender's own schedule is separated** from subtotals, money market funds and the loans of joint ventures. For WhiteHorse the rule was established by hand, report by report. For all other lenders one test decides: *the lines that are kept must add up to the total the report states.* Readings are tried in a fixed order, the plainest first. If none fits, the closest is used and the gap is shown.
3. **A company is its issuer tag**, where the lender tags its issuers, and otherwise the name printed in the line. Similar names are never joined.
4. **An empty cell stays empty.** A missing value is *not stated*, never zero.
5. **Unknown columns are recorded** and stay with their line.

Source lines cannot be changed or deleted: the database refuses it. Positions are derived from them and can be rebuilt.

### Checks

| Library of 168 lenders | Lenders |
|---|---|
| Positions add up to the stated fair value | 110 |
| They do not | 52. For 20 of them the gap is below 1%, for 34 below 5%, and the largest is 18% |
| The report states no total that can be compared | 6 |

The result and the reading that led to it stand next to each lender, before you open it.

For WhiteHorse each of the 18 reports is compared with figures that the company states itself: fair value and cost of both schedules, net assets, year-end schedules repeated later, shares of net assets, and subtotals by industry. Of 253 results, 138 agree, 48 differ, 49 are remarks and 18 are outstanding. **No difference was corrected.** Every fair-value total agrees. The differences are:

* **Cost at 30 June 2025** is $3,384,000 below the stated total. One loan without a stated cost, to Chase Products Co., carries exactly this fair value. That is a likely reason, not a proof.
* **Shares of net assets:** one to four positions per report do not match, by rounding or because they were labelled differently.
* **Subtotals by industry:** in the reports that differ, most subtotals agree. The rest carry another label than the positions.
* **`AssetsNet`** is a thousand times too small in ten reports. The mistake is the filer's, and the figure is not used.

**Outstanding: the comparison with the original documents.** The SEC extracts the data sets from the filings. The application can compare each position with the filing itself, and a test covers that code with a constructed document. It has not run on a real one, because the SEC opens its archive only to programs that name a contact. Enter yours under *Settings*, then open a report under *Filings and checks* and press *Compare now*.

### The same company at several lenders

*Borrowers* lists 5,240 companies whose name is printed by more than one lender. The comparison shows how each lender values the same name. **An equal name is a reason to look, not proof:** two lenders can hold different loans of one group, with different rank and terms.

## 2. Markets

47 series, read when the application starts, and again when you open *Markets* more than three hours later. Only what changed is downloaded. Switch it off under *Settings*.

| Publisher | What is read | When it appears |
|---|---|---|
| **State Street Global Advisors** | Net asset value of 26 funds since their launch; holdings of the S&P 500 fund and the eleven sector funds | Once each trading day, after the close |
| **Federal Reserve Bank of New York** | SOFR and the effective federal funds rate | Each business day, for the day before |
| **U.S. Department of the Treasury** | Par yields for eleven maturities | Each business day |
| **European Central Bank** | Euro reference exchange rates since 1999 | Each business day around 16:00 CET |
| **Kraken** | Last trades | At the moment of asking, every few seconds while the page is open |
| **Ethereum mainnet** | Supply and price of tokenised Treasury funds, at one finalised block | When you press *Read now* |

Funds: SPY, DIA, MDY, SPSM, SPDW, SPEM, FEZ, GLD; the sectors XLK, XLF, XLC, XLY, XLV, XLI, XLP, XLE, XLU, XLB, XLRE; loans and bonds SRLN, JNK, SPBO, SPIB, SPAB, SPTL, BIL.

**What these figures are, exactly:**

* **S&P 500.** The index level is licensed data. What is shown is the net asset value per share of the fund that follows it, and it is called that. Distributions are not added back, so returns are slightly lower than those of the index with dividends.
* **S&P 500 companies.** Weights and share counts as the fund publishes them. The closing price is calculated from the fund's own figures, as the page explains.
* **Live prices.** Free real-time prices of U.S. exchanges do not exist: they are sold under licence. What trades openly around the clock on weekdays are *tokenised shares*, tokens backed by the share. Their price follows the share and can differ from it, most of all while the exchange is closed. They are always named as tokens, next to the fund's last official value. Crypto assets and currencies come from the same source.
* **Nothing is filled in.** If a source fails, the last value stays with its date and the page says that the reading failed.

### On-chain funds

Five contracts on Ethereum: the tokenised Treasury and money-market funds USTB, USYC, OUSG and BUIDL, and the stablecoin USDC. All values of one reading come from the same finalised block. A recorded reading ships with the application, marked as recorded.

A token is not the asset behind it. A contract's balance is not proof of an enforceable claim, a supply figure covers one network only, and an address is not a company. No holder is identified. Listing a token is not a recommendation.

## 3. Your own files

They stay on your computer. The original is kept unchanged under its checksum, and every imported figure leads back to a line of it. Rules and formats: [IMPORT.md](IMPORT.md).

## 4. Dates

| Date | Meaning |
|---|---|
| Balance date | The day the figures describe |
| Public since | When anyone could first read the report. Accepted by EDGAR in time: that moment. Accepted after the daily cut-off: 06:00 Eastern on the filing date |
| Retrieved | When it was read |

**As known on.** Choose a past date, and every report that was not public yet disappears, amendments included. WhiteHorse's amended annual report for 2024 is used only from 10 June 2025. Before that day the first version is shown.

A quarterly report appears about 40 days after its balance date, an annual one after about 65. *Since the balance date* on the overview shows how loan, bond and share markets moved in the meantime. It does not say what the portfolio is worth today.

## 5. What the data cannot tell

* **How a borrower is doing.** There are no accounts, ratings or covenants. A low valuation is the lender's estimate, not a default.
* **Which loans are on non-accrual.** The data sets do not mark them. WhiteHorse's total is shown.
* **Why a loan disappeared.** Repaid, sold and written off look the same in a schedule.
* **Who stands behind a borrower.** Sponsors, owners and guarantors are not in this data. A missing line in the relationship graph says nothing.
* **Whether two similar names are one company**, unless a record says so.
* **Companies that lend to nobody listed here**, and lenders that are not BDCs.

No default probability, rating or expected loss is calculated, because nothing here could test such a model.

## 6. Reading newer data

| | In the application | Command line |
|---|---|---|
| Markets | *Markets → Read now* | `python -m undercurrent markets refresh` |
| New reports of a lender | *Data sets → Look for new data* | `python -m undercurrent portfolios refresh 1552198` |
| Earlier reports | *Data sets → Read earlier reports* | `python -m undercurrent portfolios history 1287750` |
| All lenders | *Lenders → Look for a newer month* | – |
| Compare with the original | *Filings and checks*, open a report | `python -m undercurrent portfolios check 1552198 0001104659-26-124203` |

Everything except the markets asks the SEC and needs your contact line. A data set is about 80 MB, of which some 6 MB are downloaded, checked against the archive's own checksums. Requests are at least a quarter of a second apart. If a reading fails, the stored records stay as they were.

`python scripts/build_library.py` builds the library that ships with the application.

## 7. Terms

SEC, Federal Reserve and Treasury data are public. The LEI register is published under CC0. Fund files, ECB rates and exchange prices belong to their publishers; the application reads them for you and does not pass them on. None of the publishers endorses this project.
