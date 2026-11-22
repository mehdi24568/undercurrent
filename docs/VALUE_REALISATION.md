# Value realisation

The **Value realisation** workspace (`/value`, API `GET /api/value`, implemented in `services/value.py`) reports what Undercurrent measurably did and what that may be worth under declared assumptions. Its purpose is to let a team judge the platform on evidence, not on claims.

## Principles

1. **Four kinds, never added together.**
   * **Measured:** counted from records of work done in the platform (audit log and workflow tables).
   * **Calculated:** produced by the analytics on the data (for example, exposure surfaced only by look-through).
   * **Estimate:** a measured or calculated count multiplied by a *declared* baseline, shown with its formula and inputs.
   * **Not measured:** outcomes the platform cannot attribute. They are listed so nobody infers them.
2. **Identified exposure is not loss prevented. An alert is not a default prevented.** Neither is ever presented as such.
3. **Baselines are declared, visible and editable.** They ship as *illustrative defaults*, marked as such, and administrators replace them with measured figures (marked *organisation baseline*). Every change is audited.
4. **Elapsed time is not effort.** Turnaround metrics are calendar time between recorded events.

## Metrics

| Metric | Kind | Formula | Limitation |
|---|---|---|---|
| Signals triaged | measured | count(signal reviews) | — |
| Signals rated useful | measured | useful / (useful + not useful) | Analyst opinion, not outcome validation |
| Signals dismissed after review | measured | dismissed / reviewed | Upper bound on the analyst-judged false-positive rate |
| Investigations opened | measured | count(investigations) | — |
| Investigation turnaround | measured | median(closed_at − created_at) | Elapsed time, not effort |
| Findings with linked evidence | measured | findings citing ≥ 1 source record / findings | — |
| Decision cases decided | measured | count(cases with a decision) | — |
| Review and approval turnaround | measured | median(decided_at − submitted_at) | Elapsed time |
| Memo claims verified | measured | verified claims / claims, all memo versions | — |
| Entity matches reviewed | measured | count(aliases confirmed or rejected) | — |
| Packages imported | measured | count(committed uploads) | — |
| Active users, actions (30 days) | measured | distinct actors / entries in the audit log | Adoption proxy |
| Exposure visible only through look-through | calculated | Σ look-through EAD on obligors with no direct facility | Not loss avoided |
| Additional exposure on direct borrowers via funds | calculated | Σ look-through EAD on obligors also lent to directly | — |
| Large exposures visible only with look-through | calculated | count(connected groups ≥ 10% of Tier 1 with direct < 10%) | — |
| Claims missing from debt schedules | calculated | count(fund positions absent from the borrower's schedule), latest quarter | Some may be permitted structures or linkage errors |
| Data-quality issues detected | calculated | count(data issues) by type | — |
| Names resolved automatically | calculated | count(aliases linked automatically) | — |
| Manual processing time avoided | estimate | Σ (automated count × declared minutes per item) / 60 | Counts measured; minutes declared; covers the dataset since ingestion |
| Equivalent analyst cost | estimate | hours avoided × hourly cost | Capacity released, not cash saved |
| Credit losses avoided | not measured | — | Needs a controlled comparison and realised outcomes |
| Alerts followed by an adverse outcome | not measured | — | Needs months of operation |

## Declared baselines (illustrative defaults)

| Key | Default | Meaning |
|---|---|---|
| `analyst_hourly_cost` | 95 USD/hour | Fully loaded cost per productive hour |
| `minutes_entity_match` | 4 min/name | Manual matching of one raw counterparty name |
| `minutes_package_spread` | 45 min/package | Spreading and checking one quarterly package |
| `minutes_fund_report` | 60 min/report | Allocating a fund-finance facility across one fund report |
| `minutes_reconciliation` | 30 min/obligor-quarter | Comparing a debt schedule with fund positions and registry filings |
| `minutes_memo_manual` | 180 min/memo | Drafting a review memo unaided |
| `minutes_memo_review` | 45 min/memo | Reviewing an evidence-linked draft |

These defaults are placeholders, not research findings. Replace them with your own time-and-motion measurements before quoting any estimate.

## How to measure value in a pilot

1. Record a baseline before the pilot: time per workflow (package spreading, look-through allocation, memo drafting) and the number of exposures and discrepancies found manually.
2. Set the baselines in the workspace (administrator).
3. Run the pilot. The measured metrics accumulate from real use: triage, investigations, approvals.
4. Compare measured turnaround and coverage with the baseline. Treat the estimates as indicative only.
5. Attribute outcomes (losses avoided) only through a designed comparison, for example matched portfolios or a before-and-after period with documented confounders.
