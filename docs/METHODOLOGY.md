# Methodology

How each figure is calculated. All of it is arithmetic on published or imported records. There is no statistical model, no rating and no estimate of default in Undercurrent.

## 1. Kinds of figure

Every figure carries a mark, and a click opens its evidence: how it was obtained, what went into it, and the report or file.

| Kind | Mark | Meaning |
|---|---|---|
| Reported | ■ | Stated in the source |
| Calculated | ○ | Arithmetic on reported figures |
| Inferred | dashed | A possible match. Never used in a total |
| Modelled | ◆ | The result of assumptions you set |
| Not available | – | The source does not state it |

## 2. Totals

Totals are the ones the report states, checked against the sum of the positions. If the two differ, the page says by how much. *Fair value over cost* is the fair value of all positions divided by their cost. Positions that lack one of the two are left out of that ratio.

## 3. Exposure to one company

```
exposure = positions held directly + share × what the joint venture lent to the company
share    = the lender's investment in the venture ÷ the venture's loans
```

For WhiteHorse at 30 September 2026 the share is 115.660 ÷ 332.601 = 34.8%. Juniper Landscaping: $2.8m direct and $4.8m through the venture make $7.6m.

* **Nothing counts twice.** The venture itself is replaced by its borrowers. Over all companies the exposures add up to the reported investments, and a test holds this.
* The share is an **allocation of the amount invested**, not a legal claim on the borrower.
* It is lower than the ownership share (65.71%), because the venture also borrows. A loss inside it reaches the owners before the bank, so the page of each company gives that larger amount too.
* Only WhiteHorse's venture is looked through. For other lenders a venture is one position, because their reports do not state in one way whose loans are listed.
* Imported portfolios have direct positions only.

## 4. Changes and timeline

Two reports are compared company by company. The change in value is split:

```
change in fair value = change in cost (money put in or taken out) + change in value beyond it
```

A mark is called *moved* from two percentage points of cost upward. A company that is gone may have been repaid, sold, written off or renamed. The report does not say which, so neither does the page.

Every event has two dates: when it happened, if the report states it, and when the report made it public. No event is dated before the report that shows it.

## 5. Scenarios

You choose a markdown by type of instrument, industry, company or maturity.

* A position takes the **largest** markdown that applies. Markdowns do not add up.
* A loss inside the joint venture counts at the ownership share, and never more than what is invested in the venture.
* All other assets and all borrowings stay as reported.
* A move in reference rates applies to dollar loans that state principal, rate and spread, down to the stated floor. It covers interest received only.

The result is arithmetic. No probability is attached, because the reports contain nothing to test one against.

## 6. Relationships

Solid lines are stated in the source: this lender holds this position, this venture lent to this company, these companies share an industry. Dashed lines are candidates: similar names, or an equal name in the LEI register. A candidate never enters a total.

## 7. Borrowers across lenders

Lines are grouped by the company name printed in them, without case, punctuation and brackets. The legal form stays: *X LLC* and *X Inc* are two companies. *Value over cost* is given for each lender. The spread between lenders is the highest minus the lowest. Different loans of one group can explain it, so the list says where to look, not who is right.

## 8. Markets

| Figure | Rule |
|---|---|
| Change of a price | Last value ÷ earlier value − 1 |
| Change of a rate | Difference in percentage points |
| One month, one year, since New Year | Against the last value on or before that day, at most eight days older |
| Closing price of an S&P 500 company | The fund's cash ÷ the weight of cash = value of the fund. Value × weight ÷ shares held = price |
| Sector of a company | The sector fund that holds it |
| *Late* | The last value is more than six days old |

A line chart of several series starts each at 100. Two measures never share a chart with two scales.

## 9. On-chain funds

Supply is `totalSupply` divided by the token's decimals. Implied value is supply times the price published by the issuer's contract. Three conventions, chosen here, mark a reading for attention: a price older than 96 hours, two prices for one token more than 0.5% apart, and a redemption contract that could pay less than 5% of the tokens at once. Each describes one contract at one block and is no judgement about the fund.

## 10. Imports

Amounts in several currencies are converted with the ECB reference rate of the balance date, or the last business day up to a week before it:

```
amount in portfolio currency = amount × (portfolio currency per euro ÷ currency per euro)
```

Rates of interest are read as percent, basis points or ratios. The choice is made for a whole column and shown in the report. Details: [IMPORT.md](IMPORT.md).
