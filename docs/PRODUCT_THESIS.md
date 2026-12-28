# Product thesis

**Undercurrent. Cross-Market Financial Intelligence.** *See what connects. Understand what changes. Act with evidence.*

## 1. Thesis

Lenders have good tools for judging one borrower at a time. What they lack is a view across their own systems: *if this company fails, what do we lose, through which paths, and how sure are we?* For a bank that lends to companies and also finances the funds that lend to them, the answer is spread over loan, treasury, trade-finance, derivatives and fund systems, under different spellings of the same name. Tokenised holdings add one more place to look.

Undercurrent links those records into one auditable picture of exposure, shows what is changing, and carries an analyst from a signal to a reviewed decision.

> **Not another default score.** The value is in knowing what a failure would cost *you*, through which paths, and being able to open every figure down to its source record.

## 2. Customer

| | |
|---|---|
| **First customer** | Credit portfolio management at a bank with both a corporate loan book and a fund-finance book |
| **First user** | The analyst who runs the quarterly review and the watchlist |
| **Also** | The credit officer who approves, the fund-finance risk manager, the head of portfolio management |
| **Why now** | Bank lending to non-bank lenders is growing fast, and recent failures showed the cost of claims nobody had connected. Sources: [COMPETITIVE_RESEARCH.md](COMPETITIVE_RESEARCH.md) |

### Where today's process breaks

1. Packages arrive weeks after quarter end and are typed in by hand. Add-backs are rarely followed over time.
2. A covenant breach is a late signal. Shrinking headroom is the early one, and few track it.
3. Fund reports list the underlying loans, but nobody joins them to the direct book.
4. Connected groups are maintained by hand. Dependence on a key customer is seldom included.
5. Collateral searches happen at origination. Later claims on the same assets go unseen.
6. Memos copy numbers by hand and leave a weak trail.

## 3. What makes it different

Connected exposure **+** risk analytics **+** evidence-backed investigation **+** relationships across conventional and tokenised instruments, on one model.

| Alternative | Strong at | Missing for this job |
|---|---|---|
| Company-level early-warning tools | Scoring one obligor | Your look-through exposure and other lenders' claims |
| Portfolio-monitoring systems | Collecting data for one book | Overlap between books, contagion |
| Graph platforms | Entities and networks | Covenants, default curves, fund equity cushions |
| Document assistants | Summaries | A risk model or exposure ledger to check their numbers against |
| Token dashboards | Supply and transfers | Who owes whom, and what is already in the book |

## 4. Why cross-market, and how far

Tokenised funds, bonds and credit are ordinary claims in a new wrapper. They create three concrete problems: counting a token and its underlying asset twice, missing borrowers inside a tokenised pool, and overlooking a dependence on a stablecoin or contract. Undercurrent handles those three. It does not trade, hold assets, rank tokens or identify wallet owners. See [CROSS_MARKET.md](CROSS_MARKET.md).

## 5. Decision workflows by user

The *Expected benefit* row is what the design aims for. It has not been measured with real users.

### Credit risk analyst

| | |
|---|---|
| Problem | Which borrowers need attention this quarter, and why? |
| Data | Borrower packages, covenants, fund reports, registry filings, payment events |
| Process | Thirty rules raise alerts. One queue orders them by risk, amount and supporting evidence |
| Output | An investigation with findings, open questions and a memo draft |
| Human decision | Open, escalate or dismiss |
| Evidence | Each finding cites source records. The alert backtest shows how reliable each rule was |
| Expected benefit | Review time goes to the companies with the strongest evidence |

### Portfolio risk manager

| | |
|---|---|
| Problem | How much is at stake with one connected group? |
| Data | Loans, bonds, letters of credit, derivatives, fund positions, ownership, customer dependence |
| Process | Link records, look through funds, net by explicit rules, group connected companies |
| Output | Connected exposure against Tier 1 capital, with a bridge to source records |
| Human decision | Hold, reduce or protect the position |
| Evidence | Exposure ledger, stored scenario runs |
| Expected benefit | One figure that can be traced and defended |

### Financial institution analyst

| | |
|---|---|
| Problem | How much loss can a fund we finance absorb before our facility is hit? |
| Data | Fund positions, facility terms, advance rates, loan marks |
| Process | Borrower stress lowers the pool value. The fund's equity takes the first loss |
| Output | Equity beneath our facility, and our loss under each scenario |
| Human decision | Call for collateral, cut the advance rate or hold |
| Evidence | Positions as reported, stored scenario settings |
| Expected benefit | Weak borrowers are seen through the fund, not only at the fund |

### Counterparty risk specialist

| | |
|---|---|
| Problem | Does the protection on this position hold? |
| Data | Guarantees, legal opinions, collateral values, other creditors' filings |
| Process | Rules mark protection that is expired, unvalued, contested or without legal support |
| Output | Net exposure and a list of gaps, by amount |
| Human decision | Which documents to obtain first |
| Evidence | Guarantee, valuation and filing records |
| Expected benefit | Gaps are found before the protection is needed |

### Investment due-diligence analyst

| | |
|---|---|
| Problem | What does a tokenised product give a claim on? |
| Data | Token positions, pool holdings, issuer documents, public contract state |
| Process | Separate the token from its underlying asset. Give each statement an evidence class |
| Output | Issuer, underlying assets, dependencies, and what is unknown |
| Human decision | Which claims need legal confirmation |
| Evidence | Issuer pages with date, contract values with block number |
| Expected benefit | Facts, attributions and guesses are not mixed |

### Financial intelligence analyst

| | |
|---|---|
| Problem | Are these two records the same company? |
| Data | Names, identifiers, addresses, ownership |
| Process | Candidates with explained scores, a preview of the effect, undo |
| Output | A confirmed link and its history |
| Human decision | Confirm, choose another company or reject |
| Evidence | Attributes that match and attributes that conflict |
| Expected benefit | Ambiguous cases reach a person, clear ones do not |

## 6. What can be measured now

| Outcome | Measure | Status |
|---|---|---|
| Better use of review time | Share of reviewed companies that later defaulted | Measured on synthetic history: 31.4% against 18.6% by highest PD |
| Complete exposure | Large connected groups seen only with look-through | Measured: 3 against 0 with direct claims alone |
| Fewer matching errors | Wrong links and review workload | Measured on a hard synthetic benchmark |
| Traceable memos | Share of figures verified | Measured per memo |
| Time saved | Hours per workflow | **Not measured.** Needs a pilot with a recorded baseline |
| Losses avoided | — | **Not claimed** |

## 7. First deployment

A twelve-week shadow pilot inside one bank, next to the existing process and without influence on decisions.

* **Inputs:** loan extract, fund reports, compliance certificates, collateral searches, watchlist history.
* **Agreed beforehand:** time per task today, number of discrepancies found today, matching precision on a hand-labelled sample.
* **Judged on:** share of exposure newly connected, review precision against the bank's own watchlist, matching errors, verified memo share, measured time.
* **Stop if** matching errors reach decisions, or if look-through data is not granular enough to name borrowers.

## 8. Out of scope

Automated credit or investment decisions, trading, custody, valuation services, AML or sanctions screening, regulatory reporting, consumer credit, and advice on tokens.

## 9. What could prove the thesis wrong

* Funds may not report borrower names in enough detail, or only a quarter late.
* Hidden debt that leaves no trace in filings or fund reports stays hidden.
* Customer dependence is often a guess. Contagion results are scenarios, not forecasts.
* A bank may solve the joining problem with its own data team. The workflow and the evidence trail then have to carry the product.
* Everything here was shown on synthetic data.
