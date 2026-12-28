"""Intelligence APIs: feed, triage, investigations, watchlist, relationships, financial analysis, traces, value."""

from __future__ import annotations

import re
from collections import defaultdict
from datetime import date, timedelta

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import db
from ..ai.assist import assist as ai_assist
from ..ai.runtime import resolve as resolve_ai
from ..analytics import exposure as expo
from ..analytics.book import shift_period
from ..analytics.definitions import METRICS
from ..analytics.ledger import MEASURES
from ..analytics.portfolio import simulate
from ..analytics.signal_catalog import CATALOG, describe
from ..config import Settings
from ..services import financial_analysis as fa
from ..services import investigations as inv_svc
from ..services import value as value_svc
from ..services.audit import record
from ..services.cross_market import CLAIM_CLASSES
from ..services.relationships import TYPES as REL_TYPES
from ..services.relationships import for_group, paths
from .deps import CurrentUser, current_user, require, session_dep, settings_dep, state_dep
from .state import AppState

router = APIRouter(prefix="/api")
SEV = {"critical": 3, "high": 2, "watch": 1}


# ------------------------------------------------------------------ definitions & assumptions
@router.get("/definitions")
def definitions(user: CurrentUser = Depends(current_user), state: AppState = Depends(state_dep)):
    pa = state.summary.get("pd_assumption", {})
    assumptions = [
        dict(key="ccf", label="Credit conversion factor on undrawn revolvers", value=expo.CCF, unit="", kind="convention",
             note="Applied to our revolvers and back-leverage facilities."),
        dict(key="lgd_by_seniority", label="LGD by seniority", value=expo.LGD_BY_SENIORITY, unit="", kind="assumption",
             note="Synthetic assumptions, not estimated from recoveries."),
        dict(key="lt_lgd", label="LGD on look-through exposure", value=expo.LT_LGD, unit="", kind="assumption"),
        dict(key="lookthrough_allocation", label="Look-through allocation basis", value="par", unit="", kind="convention",
             note="Back-leverage EAD allocated pro rata to position par across the whole pool, non-accrual included."),
        dict(key="large_exposure", label="Large-exposure threshold / limit", value=[expo.LARGE_EXPOSURE, expo.LIMIT], unit="of Tier 1", kind="convention"),
        dict(key="tier1", label="Tier 1 capital (synthetic)", value=state.book.tier1_capital, unit="USD m", kind="assumption"),
        dict(key="pd_missing", label="PD for obligors without a model score", value=pa.get("value"), unit="", kind="assumption",
             note=f"{pa.get('rule')}; applies to {pa.get('obligors')} obligors, {pa.get('ead', 0):,.1f}m EAD."),
        dict(key="mc_correlation", label="Asset correlation ρ / sector share", value=[0.18, 0.4], unit="", kind="assumption"),
        dict(key="mc_contagion", label="Contagion strength κ", value=0.6, unit="", kind="assumption"),
        dict(key="knowledge_date", label="Knowledge date (recorded-time cut-off)", value=state.book.knowledge_date, unit="", kind="data"),
        dict(key="reporting_lag", label="Information availability", value="as received", unit="", kind="design",
             note="Packages and fund reports are used from the date they were received; loan system, events and rates in real time."),
    ]
    return dict(metrics=METRICS, signals=CATALOG, assumptions=assumptions, relationship_types=REL_TYPES, exposure_measures=MEASURES)


# ------------------------------------------------------------------ exposure transparency
@router.get("/exposure/reconciliation")
def reconciliation(user: CurrentUser = Depends(current_user), state: AppState = Depends(state_dep)):
    return dict(state.reconciliation, summary=state.summary)


@router.get("/groups/{gid}/exposure-trace")
def exposure_trace(gid: int, user: CurrentUser = Depends(current_user), state: AppState = Depends(state_dep)):
    if gid not in state.book.groups.index:
        raise HTTPException(404, "Unknown obligor group")
    tr = expo.exposure_trace(state.book, gid, lines=state.ledger)
    cg = state.cg_by_member.get(gid)
    tr["connected_group"] = dict(lead_group_id=cg["lead_group_id"], name=cg["name"], members=[dict(group_id=m, name=state.book.group_name(m),
                                 total_ead=float(state.exposures.at[m, "total_ead"])) for m in cg["members"]], total_ead=cg["total_ead"],
                                 pct_tier1=cg["pct_tier1"], links=cg["links"]) if cg else None
    tr["tier1_capital"] = state.book.tier1_capital
    return tr


@router.get("/portfolio/history")
def portfolio_history(user: CurrentUser = Depends(current_user), state: AppState = Depends(state_dep), quarters: int = Query(12, ge=4, le=32)):
    return dict(history=state.portfolio_history(quarters))


# ------------------------------------------------------------------ relationships
@router.get("/relationships")
def relationships(user: CurrentUser = Depends(current_user), state: AppState = Depends(state_dep), group_id: int | None = None,
                  entity_id: int | None = None, type: str | None = None, verification: str | None = None, claim_class: str | None = None, limit: int = Query(300, le=3000)):
    reg = state.relationships()
    if group_id is not None:
        ents = {str(i) for i in state.book.entities.index[state.book.entities["group_id"] == group_id]}
        reg = for_group(reg, group_id, ents)
    if entity_id is not None:
        reg = [r for r in reg if any(e and e["id"] == str(entity_id) for e in (r["source"], r["target"]))]
    if type:
        reg = [r for r in reg if r["type"] == type]
    if verification:
        reg = [r for r in reg if r["verification"] == verification]
    if claim_class:
        reg = [r for r in reg if r["claim_class"] == claim_class]
    counts = defaultdict(int)
    for r in reg:
        counts[r["type"]] += 1
    classes = defaultdict(int)
    for r in reg:
        classes[r["claim_class"]] += 1
    return dict(total=len(reg), counts=counts, classes=classes, claim_classes=CLAIM_CLASSES, types=REL_TYPES, relationships=reg[:limit])


@router.get("/relationships/paths")
def relationship_paths(a: str, b: str, user: CurrentUser = Depends(current_user), state: AppState = Depends(state_dep),
                       through_bank: bool = False, k: int = Query(5, ge=1, le=10)):
    for node in (a, b):
        if not re.fullmatch(r"[GE]\d{1,7}", node) or node not in state.G:
            raise HTTPException(404, f"Unknown node {node}")
    return dict(a=a, b=b, paths=paths(state.G, a, b, k=k, through_bank=through_bank),
                note="Paths are chains of recorded relationships, not evidence of control or causation.")


@router.get("/entities")
def entities(q: str = Query("", max_length=100), kind: str | None = None, user: CurrentUser = Depends(current_user), state: AppState = Depends(state_dep),
             limit: int = Query(50, le=200)):
    from rapidfuzz import fuzz, process, utils
    e = state.book.entities
    if kind:
        e = e[e["kind"] == kind]
    if q.strip():
        hits = process.extract(q, {int(i): str(n) for i, n in e["name"].items()}, scorer=fuzz.WRatio, processor=utils.default_process, limit=limit)
        ids = [int(i) for _, score, i in hits if score >= 60]
    else:
        ids = [int(i) for i in e.index[:limit]]
    out = []
    for i in ids:
        r = state.book.entities.loc[i]
        gid = int(r["group_id"]) if r["group_id"] == r["group_id"] and r["group_id"] is not None else None
        out.append(dict(entity_id=i, ref=r["ref"], name=r["name"], legal_form=r["legal_form"], kind=r["kind"], country=r["country"],
                        group_id=gid, group_name=state.book.group_name(gid) if gid else None, node=f"G{gid}" if gid else f"E{i}"))
    kinds = state.book.entities["kind"].value_counts().to_dict()
    return dict(results=out, kinds=kinds)


# ------------------------------------------------------------------ financial analysis
@router.get("/groups/{gid}/analysis")
def financial_analysis(gid: int, user: CurrentUser = Depends(current_user), state: AppState = Depends(state_dep)):
    if gid not in state.book.groups.index:
        raise HTTPException(404, "Unknown obligor group")
    out = fa.analysis(state, gid)
    out["sensitivity"] = fa.ebitda_sensitivity(state, gid)
    out["signals"] = [dict(s, catalog=describe(s["code"])) for s in state.signals_asof if s["group_id"] == gid]
    return out


# ------------------------------------------------------------------ intelligence feed & triage
@router.get("/feed")
def feed(user: CurrentUser = Depends(current_user), state: AppState = Depends(state_dep), s: Session = Depends(session_dep)):
    reviews = inv_svc.reviews_index(s)
    asof = state.as_of
    prev = shift_period(asof, -1)
    prev_codes = {(x["group_id"], x["code"]) for x in state.signals_df[state.signals_df["period"] == prev].to_dict("records")}
    open_inv = {int(i.subject_id): i.id for i in s.execute(select(db.Investigation).where(db.Investigation.subject_type == "group",
                                                                                        db.Investigation.status != "closed")).scalars()}
    watch = {}
    for w in s.execute(select(db.WatchItem).where(db.WatchItem.status == "active")).scalars():
        watch[w.group_id] = dict(id=w.id, reason=w.reason, review_by=w.review_by, source=w.source)
    by_group: dict[int, list[dict]] = defaultdict(list)
    for x in state.signals_asof:
        rv = reviews.get((x["group_id"], x["code"], x["period"]))
        by_group[x["group_id"]].append(dict(code=x["code"], period=x["period"], family=x["family"], severity=x["severity"], title=x["title"], detail=x["detail"],
                                            observed_at=x.get("observed_at"), first_seen=x.get("first_seen"),
                                            change="new" if (x["group_id"], x["code"]) not in prev_codes else "continuing",
                                            review=rv, why=CATALOG.get(x["code"], {}).get("why"), next=CATALOG.get(x["code"], {}).get("next"),
                                            basis=CATALOG.get(x["code"], {}).get("basis"), uncertainty=CATALOG.get(x["code"], {}).get("uncertainty"), reliability=x.get("reliability"),
                                            evidence=(x.get("evidence") or [])[:4]))
    items = []
    for gid, sigs in by_group.items():
        new = [x for x in sigs if x["change"] == "new"]
        unreviewed = [x for x in sigs if not x["review"]]
        q = state.queue_by_group.get(gid, {})
        top = sorted(new or sigs, key=lambda z: -SEV[z["severity"]])[0]
        card = state.group_card(gid)
        prev_pd = state.scores.at[(gid, prev), "pd_12m"] if (gid, prev) in state.scores.index else None
        items.append(dict(card, new=len(new), continuing=len(sigs) - len(new), unreviewed=len(unreviewed), max_severity=top["severity"],
                          headline=top["title"], why=top["why"], next=top["next"], signals=sorted(sigs, key=lambda z: (z["change"] != "new", -SEV[z["severity"]])),
                          pd_prev_quarter=float(prev_pd) if prev_pd is not None else None, investigation_id=open_inv.get(gid), watch=watch.get(gid),
                          priority=q.get("priority"), rank=q.get("rank"), last_observed=max((x["observed_at"] or "") for x in sigs)))
    items.sort(key=lambda r: (r["unreviewed"] == 0, -(SEV[r["max_severity"]] if r["new"] else 0), -(r["priority"] or 0)))
    kd = state.book.knowledge_date
    due_cut = (date.fromisoformat(kd) + timedelta(days=30)).isoformat() if kd else None
    tasks = s.execute(select(db.Task).where(db.Task.status == "open").order_by(db.Task.due)).scalars().all()
    new_all = [x for v in by_group.values() for x in v if x["change"] == "new"]
    affected = {g for g, v in by_group.items() if any(x["change"] == "new" for x in v)}
    summary = dict(as_of=asof, previous=prev, knowledge_date=kd,
                   new_signals=dict(critical=sum(1 for x in new_all if x["severity"] == "critical"), high=sum(1 for x in new_all if x["severity"] == "high"),
                                    watch=sum(1 for x in new_all if x["severity"] == "watch")),
                   obligors_with_new=len(affected), exposure_with_new=float(sum(state.exposures.at[g, "total_ead"] for g in affected if g in state.exposures.index)),
                   unreviewed=sum(1 for v in by_group.values() for x in v if not x["review"]), reviewed=len(reviews),
                   packages_overdue=sum(1 for v in by_group.values() for x in v if x["code"] == "PACKAGE_OVERDUE"),
                   open_investigations=len(open_inv), watchlist=len(watch),
                   watch_reviews_due=sum(1 for w in watch.values() if w["review_by"] and due_cut and w["review_by"] <= due_cut),
                   open_tasks=len(tasks),
                   note=f"Changes between {prev} and {asof}, as known on {kd}. Data are imported extracts, not a live feed.")
    return dict(summary=summary, items=items[:250],
                tasks=[dict(id=t.id, title=t.title, due=t.due, assignee=t.assignee, investigation_id=t.investigation_id) for t in tasks[:20]],
                watchlist=[dict(w, group_id=g, name=state.book.group_name(g)) for g, w in watch.items()])


class ReviewIn(BaseModel):
    group_id: int
    code: str = Field(max_length=40)
    period: str = Field(pattern=r"^\d{4}Q[1-4]$")
    status: str = Field(pattern="^(acknowledged|investigating|dismissed)$")
    usefulness: str | None = Field(default=None, pattern="^(useful|not_useful)$")
    note: str = Field("", max_length=2000)


@router.post("/signals/review")
def review_signal(body: ReviewIn, user: CurrentUser = Depends(require("investigate")), s: Session = Depends(session_dep)):
    try:
        r = inv_svc.review_signal(s, user.username, body.group_id, body.code, body.period, body.status, body.usefulness, body.note)
        s.commit()
    except inv_svc.InvestigationError as e:
        raise HTTPException(422, str(e)) from e
    return dict(status=r.status, usefulness=r.usefulness, reviewed_by=r.reviewed_by)


# ------------------------------------------------------------------ watchlist
class WatchIn(BaseModel):
    group_id: int
    reason: str = Field(min_length=5, max_length=1000)
    review_by: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")


@router.get("/watchlist")
def watchlist(user: CurrentUser = Depends(current_user), state: AppState = Depends(state_dep), s: Session = Depends(session_dep), status: str = "active"):
    rows = s.execute(select(db.WatchItem).where(db.WatchItem.status == status).order_by(db.WatchItem.review_by)).scalars().all()
    return dict(items=[dict(id=w.id, group_id=w.group_id, card=state.group_card(w.group_id) if w.group_id in state.book.groups.index else None,
                            reason=w.reason, source=w.source, source_id=w.source_id, review_by=w.review_by, status=w.status, added_by=w.added_by,
                            added_at=w.added_at.isoformat()) for w in rows])


@router.post("/watchlist")
def add_watch(body: WatchIn, user: CurrentUser = Depends(require("investigate")), state: AppState = Depends(state_dep), s: Session = Depends(session_dep)):
    if body.group_id not in state.book.groups.index:
        raise HTTPException(404, "Unknown obligor group")
    try:
        w = inv_svc.add_watch(s, user.username, body.group_id, body.reason, body.review_by)
        s.commit()
    except inv_svc.InvestigationError as e:
        raise HTTPException(422, str(e)) from e
    return dict(id=w.id)


@router.post("/watchlist/{wid}/close")
def close_watch(wid: int, user: CurrentUser = Depends(require("investigate")), s: Session = Depends(session_dep)):
    w = s.get(db.WatchItem, wid)
    if w is None:
        raise HTTPException(404, "Unknown watchlist item")
    inv_svc.close_watch(s, w, user.username)
    s.commit()
    return dict(id=w.id, status=w.status)


# ------------------------------------------------------------------ investigations
class InvestigationIn(BaseModel):
    subject_type: str = Field(pattern="^(group|fund|portfolio|relationship)$")
    subject_id: str = Field(min_length=1, max_length=64)
    title: str | None = Field(default=None, max_length=200)
    purpose: str = Field("monitoring", pattern="^(monitoring|due_diligence|counterparty|portfolio_review)$")
    signal_codes: list[str] = Field(default_factory=list, max_length=30)


class InvestigationPatch(BaseModel):
    summary: str | None = Field(default=None, max_length=8000)
    conclusion: str | None = Field(default=None, max_length=8000)
    risk_rating: str | None = Field(default=None, pattern="^(low|moderate|elevated|severe)$")
    risk_rationale: str | None = Field(default=None, max_length=8000)
    recommendations: str | None = Field(default=None, max_length=8000)


class ReviewDecisionIn(BaseModel):
    decision: str = Field(pattern="^(approve|return)$")
    comment: str = Field("", max_length=4000)


class FindingIn(BaseModel):
    kind: str = Field(pattern="^(finding|question|note)$")
    title: str = Field(min_length=3, max_length=240)
    body: str = Field("", max_length=8000)
    claim_type: str = Field("inference", pattern="^(observed|calculated|model|inference|hypothesis)$")
    evidence: list[dict] = Field(default_factory=list, max_length=40)
    origin: str = Field("analyst", pattern="^(analyst|assistant)$")


class FindingPatch(BaseModel):
    status: str | None = Field(default=None, max_length=16)
    body: str | None = Field(default=None, max_length=8000)


class TaskIn(BaseModel):
    title: str = Field(min_length=3, max_length=240)
    assignee: str | None = Field(default=None, max_length=64)
    due: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")


def _inv(s: Session, iid: int) -> db.Investigation:
    i = s.get(db.Investigation, iid)
    if i is None:
        raise HTTPException(404, "Unknown investigation")
    return i


@router.get("/investigations")
def list_investigations(user: CurrentUser = Depends(current_user), s: Session = Depends(session_dep), status: str | None = None, active: bool = False):
    q = select(db.Investigation).order_by(db.Investigation.updated_at.desc())
    if active:  # everything not closed, including work that is with a reviewer or escalated to a case
        q = q.where(db.Investigation.status != "closed")
    if status:
        q = q.where(db.Investigation.status == status)
    rows = s.execute(q).scalars().all()
    out = []
    for i in rows:
        fs = s.execute(select(db.Finding).where(db.Finding.investigation_id == i.id)).scalars().all()
        out.append(dict(id=i.id, title=i.title, subject_type=i.subject_type, subject_id=i.subject_id, subject_label=i.subject_label,
                        purpose=i.purpose, status=i.status, owner=i.owner, created_at=i.created_at.isoformat(), updated_at=i.updated_at.isoformat(),
                        review_status=i.review_status, risk_rating=i.risk_rating, submitted_by=i.submitted_by, reviewer=i.reviewer,
                        findings=sum(1 for f in fs if f.kind == "finding"), open_questions=sum(1 for f in fs if f.kind == "question" and f.status == "open")))
    return dict(investigations=out, purposes=inv_svc.PURPOSES)


@router.get("/investigations/suggestions")
def investigation_suggestions(n: int = Query(6, ge=1, le=12), user: CurrentUser = Depends(current_user), state: AppState = Depends(state_dep), s: Session = Depends(session_dep)):
    """Questions today's signals raise that no active investigation covers. Read only: nothing is opened."""
    return inv_svc.suggestions(s, state, n)


@router.post("/investigations")
def open_investigation(body: InvestigationIn, user: CurrentUser = Depends(require("investigate")), state: AppState = Depends(state_dep),
                       s: Session = Depends(session_dep)):
    try:
        i = inv_svc.open_investigation(s, state, user.username, body.subject_type, body.subject_id, body.title, body.purpose, body.signal_codes)
        s.commit()
    except inv_svc.InvestigationError as e:
        raise HTTPException(409, str(e)) from e
    return inv_svc.payload(s, i)


@router.get("/investigations/{iid}")
def get_investigation(iid: int, user: CurrentUser = Depends(current_user), s: Session = Depends(session_dep)):
    return inv_svc.payload(s, _inv(s, iid))


@router.patch("/investigations/{iid}")
def patch_investigation(iid: int, body: InvestigationPatch, user: CurrentUser = Depends(require("investigate")), s: Session = Depends(session_dep)):
    i = _inv(s, iid)
    try:
        inv_svc.edit(s, i, user.username, **body.model_dump())
        s.commit()
    except inv_svc.InvestigationError as e:
        raise HTTPException(409, str(e)) from e
    return inv_svc.payload(s, i)


@router.post("/investigations/{iid}/submit")
def submit_investigation(iid: int, user: CurrentUser = Depends(require("investigate")), s: Session = Depends(session_dep)):
    i = _inv(s, iid)
    try:
        inv_svc.submit(s, i, user.username)
        s.commit()
    except inv_svc.InvestigationError as e:
        raise HTTPException(409, str(e)) from e
    return inv_svc.payload(s, i)


@router.post("/investigations/{iid}/review")
def review_investigation(iid: int, body: ReviewDecisionIn, user: CurrentUser = Depends(require("approve_case")), s: Session = Depends(session_dep)):
    i = _inv(s, iid)
    try:
        inv_svc.decide(s, i, user.username, body.decision, body.comment)
        s.commit()
    except inv_svc.InvestigationError as e:
        raise HTTPException(409, str(e)) from e
    return inv_svc.payload(s, i)


@router.post("/investigations/{iid}/reopen")
def reopen_investigation(iid: int, user: CurrentUser = Depends(require("investigate")), s: Session = Depends(session_dep)):
    i = _inv(s, iid)
    try:
        inv_svc.reopen(s, i, user.username)
        s.commit()
    except inv_svc.InvestigationError as e:
        raise HTTPException(409, str(e)) from e
    return inv_svc.payload(s, i)


@router.post("/investigations/{iid}/findings")
def add_finding(iid: int, body: FindingIn, user: CurrentUser = Depends(require("investigate")), s: Session = Depends(session_dep)):
    i = _inv(s, iid)
    try:
        inv_svc.add_finding(s, i, user.username, body.kind, body.title, body.body, body.claim_type, body.evidence, body.origin)
        s.commit()
    except inv_svc.InvestigationError as e:
        raise HTTPException(422, str(e)) from e
    return inv_svc.payload(s, i)


@router.patch("/investigations/{iid}/findings/{fid}")
def patch_finding(iid: int, fid: int, body: FindingPatch, user: CurrentUser = Depends(require("investigate")), s: Session = Depends(session_dep)):
    i = _inv(s, iid)
    f = s.get(db.Finding, fid)
    if f is None or f.investigation_id != i.id:
        raise HTTPException(404, "Unknown finding")
    try:
        inv_svc.update_finding(s, i, f, user.username, body.status, body.body)
        s.commit()
    except inv_svc.InvestigationError as e:
        raise HTTPException(422, str(e)) from e
    return inv_svc.payload(s, i)


@router.post("/investigations/{iid}/tasks")
def add_task(iid: int, body: TaskIn, user: CurrentUser = Depends(require("investigate")), s: Session = Depends(session_dep)):
    i = _inv(s, iid)
    try:
        inv_svc.add_task(s, i, user.username, body.title, body.assignee, body.due)
        s.commit()
    except inv_svc.InvestigationError as e:
        raise HTTPException(422, str(e)) from e
    return inv_svc.payload(s, i)


@router.post("/investigations/{iid}/tasks/{tid}/toggle")
def toggle_task(iid: int, tid: int, user: CurrentUser = Depends(require("investigate")), s: Session = Depends(session_dep)):
    i = _inv(s, iid)
    t = s.get(db.Task, tid)
    if t is None or t.investigation_id != i.id:
        raise HTTPException(404, "Unknown task")
    inv_svc.complete_task(s, t, user.username, done=t.status != "done")
    s.commit()
    return inv_svc.payload(s, i)


@router.post("/investigations/{iid}/escalate")
def escalate(iid: int, user: CurrentUser = Depends(require("write_case")), state: AppState = Depends(state_dep), s: Session = Depends(session_dep)):
    i = _inv(s, iid)
    try:
        c = inv_svc.escalate_to_case(s, state, i, user.username)
        s.commit()
    except Exception as e:  # WorkflowError or InvestigationError
        if isinstance(e, (inv_svc.InvestigationError,)) or e.__class__.__name__ == "WorkflowError":
            raise HTTPException(409, str(e)) from e
        raise
    return dict(case_id=c.id, investigation=inv_svc.payload(s, i))


@router.post("/investigations/{iid}/assist")
def assist(iid: int, user: CurrentUser = Depends(require("investigate")), state: AppState = Depends(state_dep), s: Session = Depends(session_dep),
           settings: Settings = Depends(settings_dep)):
    i = _inv(s, iid)
    p = inv_svc.payload(s, i)
    pack = None
    if i.subject_type == "group":
        from ..ai.evidence import build_evidence
        pack = build_evidence(state, int(i.subject_id))
    provider, _st = resolve_ai(settings)
    res = ai_assist(p, pack, provider)
    record(s, user.username, "ai.assist", "investigation", i.id, dict(generated_by=res["generated_by"], blocking=res["blocking"]))
    s.commit()
    return res


@router.get("/investigations/{iid}/report")
def report(iid: int, fmt: str = "html", user: CurrentUser = Depends(current_user), s: Session = Depends(session_dep)):
    if fmt not in ("md", "html"):
        raise HTTPException(400, "fmt must be md or html")
    i = _inv(s, iid)
    body, ctype = inv_svc.render_report(inv_svc.payload(s, i), fmt)
    record(s, user.username, "investigation.export", "investigation", i.id, dict(format=fmt))
    s.commit()
    name = re.sub(r"[^A-Za-z0-9]+", "-", i.subject_label).strip("-").lower()[:60]
    return Response(body, media_type=f"{ctype}; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="investigation-{i.id}-{name}.{fmt}"'})


# ------------------------------------------------------------------ scenario sensitivity
class SensitivityIn(BaseModel):
    param: str = Field(pattern="^(rho|kappa|lgd_addon|pd_mult)$")
    values: list[float] = Field(min_length=2, max_length=8)


@router.post("/scenarios/sensitivity")
def sensitivity(body: SensitivityIn, user: CurrentUser = Depends(require("run_scenarios")), state: AppState = Depends(state_dep)):
    exp = state.exposures[state.exposures["status"] != "default"]
    lim = dict(rho=(0.01, 0.6), kappa=(0.0, 1.0), lgd_addon=(0.0, 0.5), pd_mult=(0.25, 4.0))[body.param]
    out = []
    for v in body.values:
        if not lim[0] <= v <= lim[1]:
            raise HTTPException(422, f"{body.param} must be between {lim[0]} and {lim[1]}")
        kw = dict(n_sims=5000, seed=2026)
        pd12 = state.pd_asof
        if body.param == "pd_mult":
            pd12 = (state.pd_asof * v).clip(upper=0.99)
        else:
            kw[body.param] = v
        mc = simulate(state.book, exp, pd12, **kw)
        w = mc["with_contagion"]
        out.append(dict(value=v, el=w["el"], var_99=w["var_99"], es_99=w["es_99"], mean_defaults=w["mean_defaults"],
                        el_without_contagion=mc["without_contagion"]["el"]))
    return dict(param=body.param, results=out, n_sims=5000,
                note="5,000 scenarios per point with a fixed seed: differences between points reflect the parameter, not sampling noise. "
                     "All parameters are assumptions; the spread of results is the honest uncertainty.")


# ------------------------------------------------------------------ value realisation
@router.get("/value")
def value(user: CurrentUser = Depends(current_user), state: AppState = Depends(state_dep), s: Session = Depends(session_dep)):
    out = value_svc.report(s, state)
    s.commit()
    return out


class AssumptionIn(BaseModel):
    value: float = Field(ge=0, le=1e6)


@router.put("/value/assumptions/{key}")
def set_assumption(key: str, body: AssumptionIn, user: CurrentUser = Depends(require("manage_value")), s: Session = Depends(session_dep)):
    try:
        a = value_svc.set_assumption(s, key, body.value, user.username)
        record(s, user.username, "value.assumption", "value_assumption", key, dict(value=body.value))
        s.commit()
    except KeyError as e:
        raise HTTPException(404, "Unknown assumption") from e
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    return dict(key=a.key, value=a.value, source=a.source)
