# Value measurement

The **Value** page (`/value`, `GET /api/value`, code in `services/value.py`) reports what Undercurrent observably did, how it compares with simpler methods, and what cannot be said.

## 1. Rules

1. **Every figure has a kind**, and kinds are never added together.

| Kind | Meaning |
|---|---|
| Observed | Counted from records of what people did here |
| Calculated | Arithmetic on the data |
| Estimated | Accuracy measured on labelled test cases, used as an estimate of accuracy elsewhere |
| Model-predicted | Output of a statistical model |
| User-confirmed | An analyst's judgement recorded in the workflow |
| Hypothetical | A count multiplied by a *declared* assumption. Not a result |
| Not measured | Cannot be attributed. Listed so nobody infers it |

2. **Identified exposure is not a loss prevented. An alert is not a default prevented.**
3. **Elapsed time is not effort.** Turnaround is calendar time between recorded events.
4. **No time-saving claim without a measured baseline.** The built-in minutes per task are illustrative placeholders, which is why the result is labelled hypothetical.

## 2. Comparisons with a simpler method

Same records, same task. Synthetic data.

| Task | Simpler method | Undercurrent |
|---|---|---|
| Link 1,605 difficult names | Exact name: 19.2% linked, 1 wrong. Cleaned name: 85.7% linked, 40 wrong | 88.7% linked, 1 wrong, 124 sent to a person |
| Choose ten companies to review each quarter | Largest loans: 0% later defaulted. Highest PD: 18.6% | 31.4% |
| See exposure to companies | Direct claims only: 10,796m | 19,914m linked to companies |
| Find large connected groups | Direct claims only: 0 | 3 |

The review comparison covers seven quarters and 70 reviews, so it is indicative.

## 3. Indicators

| Area | Indicators |
|---|---|
| Reconciliation | Share of exposure without an open point, records that need investigation, exposure not yet linked, amounts excluded because already counted, lines with a source document |
| Identity | Names linked automatically, names that need a person, possible duplicates, merges confirmed |
| Discrepancies | Claims missing from debt schedules, data issues on arrival, large exposures visible only with look-through |
| Alerts | Reviewed, rated useful, dismissed, led to an investigation |
| Investigations | Opened, share of findings with evidence, time to submission, time to approval |
| Memos | Share of claims verified |
| Data | Borrowers with a current package |
| Use | Active users, recorded actions |
| Hypothetical | Manual hours and cost under declared assumptions |
| Not measured | Credit losses avoided, alerts followed by an adverse outcome in live use |

After the demonstration workflow, for example, 75% of exposure had no open point, 114 records needed investigation, and 646.9m was not linked to a borrower group. That last figure is wider than the 451.2m of look-through names still waiting, because it includes direct claims on parties that are not borrowers.

## 4. Declared assumptions

Administrators can replace each one with the organisation's own figure. Every change is written to the audit log.

| Assumption | Placeholder |
|---|---|
| Analyst cost | 95 USD per hour |
| Match one name by hand | 4 minutes |
| Spread one borrower package | 45 minutes |
| Allocate one fund report | 60 minutes |
| Reconcile one borrower's debt | 30 minutes |
| Draft a memo unaided | 180 minutes |
| Review an evidence-linked draft | 45 minutes |

They are not research findings. Do not quote the resulting hours or cost as a saving.

## 5. Measuring value in a pilot

1. **Before:** time each task for some weeks. Count the discrepancies found by hand.
2. **Set** the assumptions to those figures.
3. **Run** next to the existing process.
4. **Compare** time, coverage, errors and review precision with the baseline.
5. **Attribute** outcomes such as avoided losses only through a designed comparison, if at all.
