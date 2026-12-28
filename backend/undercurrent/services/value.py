"""Value realisation: what the platform measurably did, and what that may be worth under declared assumptions.

Every metric has a ``kind``:

* ``observed``        — counted from records of what people did here (audit log, workflow tables) or what the data contains.
* ``calculated``      — arithmetic on the data (for example exposure that only look-through shows).
* ``estimated``       — accuracy measured on labelled test cases, which estimates accuracy elsewhere.
* ``model_predicted`` — output of a statistical model.
* ``user_confirmed``  — an analyst's judgement recorded in the workflow.
* ``hypothetical``    — a count × a *declared* assumption. Not a result.
* ``not_measured``    — outcomes that cannot be attributed (for example losses prevented). Listed so nobody infers them.

``comparisons`` put a baseline next to the platform on the same task and the same records.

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
    m("signals_reviewed", "Signals triaged", len(reviews), "signals", "observed", "count(signal reviews)")
    m("signal_usefulness", "Signals rated useful", round(useful / (useful + not_useful), 3) if (useful + not_useful) else None, "share",
      "user_confirmed", "useful / (useful + not useful)", dict(useful=useful, not_useful=not_useful),
      "Analyst feedback, not outcome validation. A dismissed alert may still have been right." if (useful + not_useful) else "No ratings yet.",
      section="signals")
    m("signal_dismissal_rate", "Signals dismissed after review", round(sum(1 for r in reviews if r.status == "dismissed") / len(reviews), 3) if reviews else None,
      "share", "user_confirmed", "dismissed / reviewed", dict(dismissed=sum(1 for r in reviews if r.status == "dismissed"), reviewed=len(reviews)),
      "An upper bound on the false-positive rate as judged by analysts.", section="signals")
    inv = list(s.execute(select(db.Investigation)).scalars())
    closed = [i for i in inv if i.closed_at]
    m("investigations_opened", "Investigations opened", len(inv), "investigations", "observed", "count(investigations)")
    m("investigation_turnaround", "Investigation turnaround (median, elapsed)", _median_hours([_aware(i.closed_at) - _aware(i.created_at) for i in closed]),
      "hours", "observed", "median(closed_at − created_at)", dict(closed=len(closed)), "Elapsed calendar time, not effort.")
    findings = list(s.execute(select(db.Finding)).scalars())
    fwe = [f for f in findings if f.kind == "finding"]
    m("finding_evidence_coverage", "Findings with linked evidence", round(sum(1 for f in fwe if f.evidence) / len(fwe), 3) if fwe else None, "share",
      "observed", "findings with ≥ 1 evidence reference / findings", dict(findings=len(fwe)), section="evidence")
    cases = list(s.execute(select(db.Case)).scalars())
    decided = [c for c in cases if c.decided_at and c.submitted_at]
    m("cases_decided", "Decision cases decided", len(decided), "cases", "observed", "count(cases with a decision)")
    m("approval_turnaround", "Review and approval turnaround (median)", _median_hours([_aware(c.decided_at) - _aware(c.submitted_at) for c in decided]),
      "hours", "observed", "median(decided_at − submitted_at)", dict(decided=len(decided)), "Elapsed time between submission and the officer's decision.")
    memos = list(s.execute(select(db.Memo)).scalars())
    claims = sum(int((mm.verification or {}).get("claims", 0)) for mm in memos)
    verified = sum(int(((mm.verification or {}).get("counts") or {}).get("verified", 0)) for mm in memos)
    m("memo_claims_verified", "Memo claims verified against evidence", round(verified / claims, 3) if claims else None, "share", "observed",
      "verified claims / claims across all memo versions", dict(claims=claims, verified=verified), section="evidence")
    alias_reviewed = s.execute(select(func.count()).select_from(db.Alias).where(db.Alias.status.in_(["confirmed", "rejected"]))).scalar_one()
    m("matches_reviewed", "Entity matches reviewed by analysts", int(alias_reviewed), "names", "user_confirmed", "count(aliases confirmed or rejected)", section="data")
    uploads = s.execute(select(func.count()).select_from(db.Upload).where(db.Upload.status == "committed")).scalar_one()
    m("uploads_committed", "Packages imported through the app", int(uploads), "packages", "observed", "count(committed uploads)", section="data")
    since = datetime.now(UTC) - timedelta(days=30)
    actors = s.execute(select(db.AuditLog.actor, func.count()).where(db.AuditLog.ts >= since, db.AuditLog.actor != "system")
                       .group_by(db.AuditLog.actor)).all()
    m("active_users_30d", "Active users (30 days)", len(actors), "users", "observed", "distinct actors in the audit log, last 30 days",
      {a: int(n) for a, n in actors}, "Adoption proxy: users who recorded at least one action.", section="adoption")
    actions = s.execute(select(func.count()).select_from(db.AuditLog).where(db.AuditLog.ts >= since, db.AuditLog.actor != "system")).scalar_one()
    m("actions_30d", "Recorded actions (30 days)", int(actions), "actions", "observed", "count(audit log entries by users, last 30 days)", section="adoption")

    submitted = [i for i in inv if i.submitted_at]
    m("investigation_time_to_submit", "Time from opening to submission (median, elapsed)", _median_hours([_aware(i.submitted_at) - _aware(i.created_at) for i in submitted]), "hours", "observed",
      "median(submitted_at − created_at)", dict(submitted=len(submitted)), "Elapsed calendar time, not effort.")
    from_signal = len({(r.group_id, r.code) for r in reviews if r.investigation_id})
    m("signal_conversion", "Reviewed signals that led to an investigation", round(from_signal / len(reviews), 3) if reviews else None, "share", "observed", "signals linked to an investigation / signals reviewed",
      dict(linked=from_signal, reviewed=len(reviews)), section="signals")
    confirmed = [f for f in fwe if f.status in ("supported", "refuted")]
    m("findings_confirmed", "Findings confirmed by analysts", round(sum(1 for f in confirmed if f.status == "supported") / len(confirmed), 3) if confirmed else None, "share", "user_confirmed",
      "supported / (supported + refuted)", dict(judged=len(confirmed)), section="evidence")
    merges = s.execute(select(func.count()).select_from(db.EntityMerge).where(db.EntityMerge.status == "active")).scalar_one()
    m("groups_merged", "Duplicate companies merged by analysts", int(merges), "groups", "user_confirmed", "count(active merges)", section="data")

    # ------------------------------------------------------------------ reconciliation and completeness
    lines = state.ledger
    counted = [x for x in lines if x["counted"]]
    ead = sum(x["ead"] for x in counted)
    clean = [x for x in counted if x["status"] in ("matched", "adjusted")]
    m("exposure_reconciled", "Exposure reconciled to source records without an open point", round(sum(x["ead"] for x in clean) / ead, 4) if ead else None, "share", "calculated",
      "EAD of counted lines with no open point / EAD of all counted lines", dict(records=len(counted), clean=len(clean), ead=round(ead, 1)), section="reconciliation")
    broken = [x for x in counted if x["status"] == "break"]
    m("reconciliation_points", "Records that need investigation", len(broken), "records", "calculated", "count(counted lines with an open point)",
      dict(ead=round(sum(x["ead"] for x in broken), 1)), "Stale exchange rates or valuations, ineligible guarantees, contested collateral.", section="reconciliation")
    unl = [x for x in counted if x["group_id"] is None]
    m("exposure_unlinked", "Exposure not yet linked to a company", round(sum(x["ead"] for x in unl), 1), "USD m", "calculated", "Σ EAD of counted lines without a company", dict(records=len(unl)),
      "Included in the book total, missing from every company's total.", section="reconciliation")
    dup = [x for x in lines if x["pathway"] == "representation"]
    m("double_count_avoided", "Amounts excluded because they are already counted", round(sum(x["source_usd"] for x in dup), 1), "USD m", "calculated", "Σ carrying amount of tokens that mirror a security already in the book",
      dict(records=len(dup)), section="reconciliation")
    asof_sources = [x for x in counted if x["source_document_id"] is not None]
    m("source_coverage", "Exposure lines with a source document", round(len(asof_sources) / len(counted), 4) if counted else None, "share", "calculated", "lines with a source document / counted lines", section="data")
    from .resolution import duplicate_candidates
    cand = duplicate_candidates(state.book)
    m("duplicates_detected", "Possible duplicate companies detected", len(cand), "pairs", "calculated", "count(pairs that share an identifier or address)", dict(with_strong_evidence=len(cand)),
      "Proposals. Only an analyst can merge.", section="data")
    direct_borrowers = [g for g in state.book.groups.index[state.book.groups["bank_direct"].astype(bool)] if g in state.exposures.index]
    have = sum(1 for g in direct_borrowers if state.metric(g, state.as_of, "reported_period") == state.as_of)
    m("package_completeness", "Direct borrowers with a package for the latest quarter", round(have / len(direct_borrowers), 3) if direct_borrowers else None, "share", "calculated",
      "borrowers whose latest package covers the reporting quarter / direct borrowers", dict(received=have, borrowers=len(direct_borrowers)), section="data")
    named = s.execute(select(db.Alias.status, func.count()).group_by(db.Alias.status)).all()
    ns = {k: int(v) for k, v in named}
    m("review_workload", "Names that need a person", round(ns.get("pending", 0) / max(sum(ns.values()), 1), 4), "share", "calculated", "names waiting for review / all names", ns, section="data")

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
    m("manual_hours_avoided", "Manual processing time under declared assumptions", total_h, "analyst hours", "hypothetical",
      "Σ (automated count × declared minutes per item) / 60",
      {k: dict(count=n, minutes_each=mins, hours=hours[k]) for k, (n, mins) in est_parts.items()},
      "A hypothetical, not a saving. Counts are observed, minutes per item are declared and nobody has timed the manual process here. Covers the whole dataset, not a period.", section="economics")
    m("manual_cost_avoided", "Equivalent analyst cost under declared assumptions", round(total_h * cost, 0), "USD", "hypothetical",
      "manual hours avoided × analyst hourly cost", dict(hours=total_h, hourly_cost=cost),
      "Capacity released, not cash saved, unless headcount or external spend actually changes.", section="economics")

    # ------------------------------------------------------------------ not measured
    m("losses_avoided", "Credit losses avoided", None, "USD", "not_measured", "—", {},
      "Not attributable: identifying an exposure or raising an alert does not establish that a loss or default was prevented. "
      "Attribution would need a controlled comparison and realised outcomes.", section="economics")
    m("alert_precision_realised", "Alerts followed by an adverse outcome in live use", None, "share", "not_measured", "—", {},
      "Needs months of operation and realised outcomes. The backtest below uses historical synthetic quarters only.", section="signals")

    assumptions = [dict(key=a.key, value=a.value, unit=a.unit, label=a.label, description=a.description, source=a.source,
                        updated_by=a.updated_by, updated_at=a.updated_at.isoformat() if a.updated_at else None) for a in A.values()]
    return dict(metrics=metrics, comparisons=comparisons(state), assumptions=assumptions, generated_at=db.utcnow().isoformat(), workflows=WORKFLOWS,
                kinds=KINDS,
                principles=["Every figure carries its kind. Figures of different kinds are never added together.",
                            "Hypothetical figures show their formula and use declared assumptions that an administrator can change.",
                            "Identified exposure is not a loss prevented; an alert is not a default prevented."])


KINDS = {"observed": "Observed", "calculated": "Calculated", "estimated": "Estimated", "model_predicted": "Model-predicted", "user_confirmed": "User-confirmed", "hypothetical": "Hypothetical", "not_measured": "Not measured"}


def comparisons(state) -> list[dict]:
    """The platform next to a simpler method, on the same records. Results describe synthetic data."""
    out = []
    er = state.evaluation.get("entity_resolution") or {}
    hb = er.get("hard_benchmark") or {}
    for key, label in (("exact_name", "Exact name match"), ("normalised_name", "Match after cleaning the name")):
        b = (hb.get("baselines") or {}).get(key)
        if b:
            out.append(dict(key=f"names_{key}", task="Linking names to registered companies", kind="estimated", unit="share", measure="Share of known names linked automatically", sample=f"{hb['n']:,} held-out names",
                            baseline=dict(label=label, value=b.get("auto_recall"), errors=b.get("false_merges")), platform=dict(label="Undercurrent", value=hb.get("auto_recall"), errors=hb.get("false_merges")),
                            error_label="wrong links", note=f"{hb.get('review_queue')} further names go to a person instead of being guessed."))
    rk = (state.evaluation.get("alert_backtest") or {}).get("ranking") or {}
    bt = state.evaluation.get("alert_backtest") or {}
    for key, label in (("direct_exposure_only", "Largest direct loans first"), ("pd_only", "Highest PD first")):
        if key in rk and "queue" in rk:
            out.append(dict(key=f"queue_{key}", task="Choosing ten companies to review each quarter", kind="estimated", unit="share", measure="Share of the ten that defaulted within a year",
                            sample=f"{len(bt.get('periods', []))} synthetic quarters, {rk['queue']['top10']['reviewed']} reviews", baseline=dict(label=label, value=rk[key]["top10"]["precision"]),
                            platform=dict(label="Priority queue", value=rk["queue"]["top10"]["precision"]), note=f"The base rate is {bt.get('base_rate', 0):.1%}. The sample is small, so treat the gap as indicative."))
    exp = state.exposures
    out.append(dict(key="direct_view", task="Seeing the bank's exposure to companies", kind="calculated", unit="USD m", measure="Exposure linked to companies", sample=f"{len(exp)} companies",
                    baseline=dict(label="Direct claims only", value=float(exp["direct_ead"].sum())), platform=dict(label="Direct and look-through", value=float(exp["total_ead"].sum())),
                    note="A more complete view of existing exposure. It does not change the exposure or avoid a loss."))
    large = [g for g in state.cgroups if g["pct_tier1"] >= 0.10]
    out.append(dict(key="large_groups", task="Finding large connected exposures", kind="calculated", unit="count", measure="Connected groups at or above 10% of Tier 1", sample=f"{len(state.cgroups)} connected groups",
                    baseline=dict(label="Direct claims only", value=sum(1 for g in state.cgroups if g["direct_pct_tier1"] >= 0.10)), platform=dict(label="Direct and look-through", value=len(large)), note=""))
    return out


WORKFLOWS = [
    dict(persona="Credit risk analyst", problem="Which borrowers need attention this quarter, and why?", data="Borrower packages, covenants, fund reports, registry filings, payment events",
         process="Alerts are ranked in one queue; each opens on its evidence", output="Investigation with findings, open questions and a memo draft", decision="Whether to open, escalate or dismiss",
         evidence="Every finding cites a source record", benefit="Review effort goes to the companies with the strongest evidence", page="/feed"),
    dict(persona="Portfolio risk manager", problem="How much do we have at stake with one connected group?", data="Loans, bonds, letters of credit, derivatives, fund holdings, ownership",
         process="Records are linked to companies, looked through and netted by explicit rules", output="Connected exposure against Tier 1, with the bridge to source records", decision="Whether to hold, reduce or protect the position",
         evidence="Exposure ledger", benefit="One figure that can be traced and defended", page="/exposure"),
    dict(persona="Counterparty risk specialist", problem="Does the protection on a position actually hold?", data="Guarantees, legal opinions, collateral values, other creditors' filings",
         process="Eligibility rules mark expired, unvalued and contested protection", output="Net exposure and a list of protection gaps", decision="Which documents to obtain first", evidence="Guarantee and collateral records", benefit="Gaps are found before the protection is needed", page="/exposure"),
    dict(persona="Financial institution analyst", problem="How much loss can a fund we finance absorb before our facility is hit?", data="Fund look-through reports, facility terms, advance rates, loan marks",
         process="Borrower stress lowers the pool value; the fund's equity takes the first loss", output="Equity beneath our facility and our loss under each scenario", decision="Whether to call for collateral, cut the advance rate or hold",
         evidence="Fund positions as reported, and the stored scenario settings", benefit="Weak borrowers are seen through the fund, not only at the fund", page="/scenarios"),
    dict(persona="Investment due-diligence analyst", problem="What does a tokenised product give a claim on?", data="Token positions, pool holdings, issuer documents, public contract state",
         process="Tokens are separated from underlying assets; claims carry an evidence class", output="Issuer, underlying assets, dependencies and unknowns", decision="Which claims need legal confirmation", evidence="Issuer pages and block-stamped readings", benefit="Facts, attributions and guesses are not mixed", page="/cross-market"),
    dict(persona="Financial intelligence analyst", problem="Are these two records the same company?", data="Names, identifiers, addresses, ownership", process="Candidates with explained scores; merge preview; undo",
         output="Confirmed links with a decision history", decision="Confirm, choose another company or reject", evidence="Matching and conflicting attributes", benefit="Ambiguous cases reach a person, clear ones do not", page="/entities"),
]
