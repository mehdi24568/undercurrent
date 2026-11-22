"""Value realisation: what the platform measurably did, and what that may be worth under declared assumptions.

Every metric has a ``kind``:

* ``measured``   — counted from records of what users did in the system (audit log, workflow tables).
* ``calculated`` — produced by the platform's analytics on the data (e.g. exposure surfaced only by look-through).
* ``estimate``   — a measured or calculated count × a *declared* baseline assumption (shown with its formula).
* ``not_measured`` — outcomes the platform cannot attribute (e.g. losses prevented). Listed so nobody infers them.

Identified exposure is not a loss prevented, and an alert is not a default prevented.
"""

from __future__ import annotations

import statistics
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import db

DEFAULT_ASSUMPTIONS = [
    dict(key="analyst_hourly_cost", value=95.0, unit="USD / hour", label="Fully loaded analyst cost",
         description="Salary, benefits and overhead per productive hour. Replace with your organisation's figure."),
    dict(key="minutes_entity_match", value=4.0, unit="minutes / name", label="Manual name matching",
         description="Time to match one raw counterparty name from a loan system, fund report, registry or vendor file to the master record by hand."),
    dict(key="minutes_package_spread", value=45.0, unit="minutes / package", label="Manual spreading of a borrower package",
         description="Mapping labels to a chart of accounts, unit conversion and identity checks for one quarterly package."),
    dict(key="minutes_fund_report", value=60.0, unit="minutes / report", label="Manual look-through allocation",
         description="Allocating a fund-finance facility across one fund report's positions and matching them to obligors."),
    dict(key="minutes_reconciliation", value=30.0, unit="minutes / obligor-quarter", label="Manual debt reconciliation",
         description="Comparing a borrower's debt schedule with fund look-through positions and registry filings for one obligor-quarter."),
    dict(key="minutes_memo_manual", value=180.0, unit="minutes / memo", label="Manual credit memo draft",
         description="Assembling figures and drafting a watchlist or review memo without assistance."),
    dict(key="minutes_memo_review", value=45.0, unit="minutes / memo", label="Review of an evidence-linked draft",
         description="Analyst time to review and edit a drafted memo whose figures are already verified."),
]


def seed_assumptions(s: Session) -> None:
    have = {a.key for a in s.execute(select(db.ValueAssumption)).scalars()}
    for a in DEFAULT_ASSUMPTIONS:
        if a["key"] not in have:
            s.add(db.ValueAssumption(**a, source="illustrative default"))


def set_assumption(s: Session, key: str, value: float, user: str) -> db.ValueAssumption:
    a = s.get(db.ValueAssumption, key)
    if a is None:
        raise KeyError(key)
    if value < 0 or value > 1e6:
        raise ValueError("value out of range")
    a.value = float(value)
    a.source = "organisation baseline"
    a.updated_by = user
    a.updated_at = db.utcnow()
    return a


def _median_hours(deltas: list[timedelta]) -> float | None:
    hrs = [d.total_seconds() / 3600 for d in deltas if d is not None and d.total_seconds() >= 0]
    return round(statistics.median(hrs), 2) if hrs else None


def _aware(t: datetime | None) -> datetime | None:
    if t is None:
        return None
    return t if t.tzinfo else t.replace(tzinfo=UTC)


def report(s: Session, state) -> dict:
    A = {a.key: a for a in s.execute(select(db.ValueAssumption)).scalars()}
    if not A:
        seed_assumptions(s)
        s.flush()
        A = {a.key: a for a in s.execute(select(db.ValueAssumption)).scalars()}

    def av(k: str) -> float:
        return float(A[k].value) if k in A else 0.0

    metrics: list[dict] = []

    def m(key, label, value, unit, kind, formula, inputs=None, note="", section="workflow"):
        metrics.append(dict(key=key, label=label, value=value, unit=unit, kind=kind, formula=formula, inputs=inputs or {}, note=note, section=section))

    # ------------------------------------------------------------------ measured: workflow activity
    reviews = list(s.execute(select(db.SignalReview)).scalars())
    useful = sum(1 for r in reviews if r.usefulness == "useful")
    not_useful = sum(1 for r in reviews if r.usefulness == "not_useful")
    m("signals_reviewed", "Signals triaged", len(reviews), "signals", "measured", "count(signal reviews)")
    m("signal_usefulness", "Signals rated useful", round(useful / (useful + not_useful), 3) if (useful + not_useful) else None, "share",
      "measured", "useful / (useful + not useful)", dict(useful=useful, not_useful=not_useful),
      "Analyst feedback, not outcome validation. A dismissed alert may still have been right." if (useful + not_useful) else "No ratings yet.",
      section="signals")
    m("signal_dismissal_rate", "Signals dismissed after review", round(sum(1 for r in reviews if r.status == "dismissed") / len(reviews), 3) if reviews else None,
      "share", "measured", "dismissed / reviewed", dict(dismissed=sum(1 for r in reviews if r.status == "dismissed"), reviewed=len(reviews)),
      "An upper bound on the false-positive rate as judged by analysts.", section="signals")
    inv = list(s.execute(select(db.Investigation)).scalars())
    closed = [i for i in inv if i.closed_at]
    m("investigations_opened", "Investigations opened", len(inv), "investigations", "measured", "count(investigations)")
    m("investigation_turnaround", "Investigation turnaround (median, elapsed)", _median_hours([_aware(i.closed_at) - _aware(i.created_at) for i in closed]),
      "hours", "measured", "median(closed_at − created_at)", dict(closed=len(closed)), "Elapsed calendar time, not effort.")
    findings = list(s.execute(select(db.Finding)).scalars())
    fwe = [f for f in findings if f.kind == "finding"]
    m("finding_evidence_coverage", "Findings with linked evidence", round(sum(1 for f in fwe if f.evidence) / len(fwe), 3) if fwe else None, "share",
      "measured", "findings with ≥ 1 evidence reference / findings", dict(findings=len(fwe)), section="evidence")
    cases = list(s.execute(select(db.Case)).scalars())
    decided = [c for c in cases if c.decided_at and c.submitted_at]
    m("cases_decided", "Decision cases decided", len(decided), "cases", "measured", "count(cases with a decision)")
    m("approval_turnaround", "Review and approval turnaround (median)", _median_hours([_aware(c.decided_at) - _aware(c.submitted_at) for c in decided]),
      "hours", "measured", "median(decided_at − submitted_at)", dict(decided=len(decided)), "Elapsed time between submission and the officer's decision.")
    memos = list(s.execute(select(db.Memo)).scalars())
    claims = sum(int((mm.verification or {}).get("claims", 0)) for mm in memos)
    verified = sum(int(((mm.verification or {}).get("counts") or {}).get("verified", 0)) for mm in memos)
    m("memo_claims_verified", "Memo claims verified against evidence", round(verified / claims, 3) if claims else None, "share", "measured",
      "verified claims / claims across all memo versions", dict(claims=claims, verified=verified), section="evidence")
    alias_reviewed = s.execute(select(func.count()).select_from(db.Alias).where(db.Alias.status.in_(["confirmed", "rejected"]))).scalar_one()
    m("matches_reviewed", "Entity matches reviewed by analysts", int(alias_reviewed), "names", "measured", "count(aliases confirmed or rejected)", section="data")
    uploads = s.execute(select(func.count()).select_from(db.Upload).where(db.Upload.status == "committed")).scalar_one()
    m("uploads_committed", "Packages imported through the app", int(uploads), "packages", "measured", "count(committed uploads)", section="data")
    since = datetime.now(UTC) - timedelta(days=30)
    actors = s.execute(select(db.AuditLog.actor, func.count()).where(db.AuditLog.ts >= since, db.AuditLog.actor != "system")
                       .group_by(db.AuditLog.actor)).all()
    m("active_users_30d", "Active users (30 days)", len(actors), "users", "measured", "distinct actors in the audit log, last 30 days",
      {a: int(n) for a, n in actors}, "Adoption proxy: users who recorded at least one action.", section="adoption")
    actions = s.execute(select(func.count()).select_from(db.AuditLog).where(db.AuditLog.ts >= since, db.AuditLog.actor != "system")).scalar_one()
    m("actions_30d", "Recorded actions (30 days)", int(actions), "actions", "measured", "count(audit log entries by users, last 30 days)", section="adoption")

    # ------------------------------------------------------------------ calculated: intelligence surfaced by the platform
    exp = state.exposures
    lt_only = exp[(exp["direct_ead"] <= 0) & (exp["lt_ead"] > 0)]
    m("lookthrough_only_exposure", "Exposure visible only through fund look-through", round(float(lt_only["lt_ead"].sum()), 1), "USD m", "calculated",
      "Σ look-through EAD on obligors with no direct facility", dict(obligors=int(len(lt_only))),
      "Exposure that a direct-book view does not show. Identification is not loss avoided.", section="intelligence")
    both = exp[(exp["direct_ead"] > 0) & (exp["lt_ead"] > 0)]
    m("overlap_added_exposure", "Additional exposure on direct borrowers via funds", round(float(both["lt_ead"].sum()), 1), "USD m", "calculated",
      "Σ look-through EAD on obligors we also lend to directly", dict(obligors=int(len(both))), section="intelligence")
    hidden_le = [g for g in state.cgroups if g.get("hidden_by_direct_view")]
    m("large_exposures_lookthrough_only", "Large exposures visible only with look-through", len(hidden_le), "connected groups", "calculated",
      "count(connected groups ≥ 10% of Tier 1 whose direct exposure is < 10%)", section="intelligence")
    unreported = 0
    unreported_amt = 0.0
    for (_g, p), d in state.recon.items():
        if p == state.as_of:
            unreported += len(d.get("unreported", []))
            unreported_amt += sum(x.get("amount", 0.0) for x in d.get("unreported", []))
    m("unreported_claims_found", "Claims missing from borrowers' debt schedules", unreported, "positions", "calculated",
      "count(fund positions on group entities absent from the borrower's debt schedule, latest quarter)", dict(par=round(unreported_amt, 1)),
      "Discrepancies to investigate. Some may be permitted structures or linkage errors.", section="intelligence")
    issues = dict(s.execute(select(db.DataIssue.issue_type, func.count()).group_by(db.DataIssue.issue_type)).all())
    m("data_issues_detected", "Data-quality issues detected at ingestion", int(sum(issues.values())), "issues", "calculated",
      "count(data issues)", {k: int(v) for k, v in issues.items()}, section="data")
    auto_names = s.execute(select(func.count()).select_from(db.Alias).where(db.Alias.status == "auto")).scalar_one()
    pending = s.execute(select(func.count()).select_from(db.Alias).where(db.Alias.status == "pending")).scalar_one()
    m("names_auto_resolved", "Counterparty names resolved automatically", int(auto_names), "names", "calculated",
      "count(aliases linked automatically)", dict(pending_review=int(pending)), section="data")
    stmts = s.execute(select(func.count()).select_from(db.FinancialStatement)).scalar_one()
    fund_reports = s.execute(select(func.count()).select_from(
        select(db.Holding.fund_entity_id, db.Holding.period).distinct().subquery())).scalar_one()
    recon_rows = s.execute(select(func.count()).select_from(
        select(db.DebtScheduleLine.group_id, db.DebtScheduleLine.period).distinct().subquery())).scalar_one()

    # ------------------------------------------------------------------ estimates (declared assumptions)
    cost = av("analyst_hourly_cost")
    est_parts = {
        "entity matching": (int(auto_names), av("minutes_entity_match")),
        "package spreading": (int(stmts), av("minutes_package_spread")),
        "look-through allocation": (int(fund_reports), av("minutes_fund_report")),
        "debt reconciliation": (int(recon_rows), av("minutes_reconciliation")),
    }
    memo_saving = max(av("minutes_memo_manual") - av("minutes_memo_review"), 0.0)
    est_parts["memo drafting"] = (len({mm.case_id for mm in memos}), memo_saving)
    hours = {k: round(n * mins / 60, 1) for k, (n, mins) in est_parts.items()}
    total_h = round(sum(hours.values()), 1)
    m("manual_hours_avoided", "Manual processing time avoided (estimate)", total_h, "analyst hours", "estimate",
      "Σ (automated count × declared minutes per item) / 60",
      {k: dict(count=n, minutes_each=mins, hours=hours[k]) for k, (n, mins) in est_parts.items()},
      "Counts are measured; minutes per item are declared baselines. Covers the whole dataset since ingestion, not a period.", section="economics")
    m("manual_cost_avoided", "Equivalent analyst cost (estimate)", round(total_h * cost, 0), "USD", "estimate",
      "manual hours avoided × analyst hourly cost", dict(hours=total_h, hourly_cost=cost),
      "Capacity released, not cash saved, unless headcount or external spend actually changes.", section="economics")

    # ------------------------------------------------------------------ not measured
    m("losses_avoided", "Credit losses avoided", None, "USD", "not_measured", "—", {},
      "Not attributable: identifying an exposure or raising an alert does not establish that a loss or default was prevented. "
      "Attribution would need a controlled comparison and realised outcomes.", section="economics")
    m("alert_precision_realised", "Alerts followed by an adverse outcome", None, "share", "not_measured", "—", {},
      "Requires realised outcomes after alerts (months of operation). The model card reports precision on historical synthetic data only.",
      section="signals")

    assumptions = [dict(key=a.key, value=a.value, unit=a.unit, label=a.label, description=a.description, source=a.source,
                        updated_by=a.updated_by, updated_at=a.updated_at.isoformat() if a.updated_at else None) for a in A.values()]
    return dict(metrics=metrics, assumptions=assumptions, generated_at=db.utcnow().isoformat(),
                principles=["Measured, calculated, estimated and unmeasured results are labelled and never added together.",
                            "Estimates show their formula and use declared baselines that an administrator can change.",
                            "Identified exposure is not loss prevented; an alert is not a default prevented."])
