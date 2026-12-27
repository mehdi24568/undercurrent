"""Exposure ledger, reconciliation drill-down, entity-review and saved-view APIs."""

from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import db
from ..services import ledger_view
from ..services import resolution as res_svc
from ..services.audit import record
from .deps import CurrentUser, current_user, require, session_dep, state_dep
from .state import AppState

router = APIRouter(prefix="/api")
PERIOD = r"^\d{4}Q[1-4]$"


# ------------------------------------------------------------------ ledger
@router.get("/ledger")
def ledger(user: CurrentUser = Depends(current_user), state: AppState = Depends(state_dep), s: Session = Depends(session_dep), period: str | None = Query(None, pattern=PERIOD),
           group_id: int | None = None, system: str | None = Query(None, max_length=24), pathway: str | None = Query(None, max_length=24), status: str | None = Query(None, max_length=16),
           currency: str | None = Query(None, max_length=3), break_type: str | None = Query(None, max_length=32), q: str = Query("", max_length=100), sort: str = "ead", descending: bool = True,
           limit: int = Query(100, ge=1, le=1000), offset: int = Query(0, ge=0), fmt: str = Query("json", pattern="^(json|csv)$")):
    """Every record behind the exposure figures. ``source amount + adjustments = EAD`` holds on each line and in total."""
    try:
        out = ledger_view.query(state, period, group_id, system, pathway, status, currency, break_type, q, sort, descending)
    except ledger_view.LedgerError as e:
        raise HTTPException(422, str(e)) from e
    if fmt == "csv":
        record(s, user.username, "ledger.export", "ledger", out["period"], dict(records=out["totals"]["records"], group_id=group_id))
        s.commit()
        return Response(ledger_view.to_csv(out), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": f'attachment; filename="exposure-ledger-{out["period"]}.csv"'})
    return dict(out, rows=out["rows"][offset:offset + limit], offset=offset, limit=limit)


@router.get("/ledger/{line_id}")
def ledger_line(line_id: str, period: str | None = Query(None, pattern=PERIOD), user: CurrentUser = Depends(current_user), state: AppState = Depends(state_dep), s: Session = Depends(session_dep)):
    if not re.fullmatch(r"[A-Z]\d{1,9}", line_id):
        raise HTTPException(404, "Unknown ledger line")
    try:
        return ledger_view.line_detail(s, state, line_id, period)
    except KeyError as e:
        raise HTTPException(404, "Unknown ledger line") from e
    except ledger_view.LedgerError as e:
        raise HTTPException(422, str(e)) from e


# ------------------------------------------------------------------ entity review: undo, history, duplicates, merges
class NoteIn(BaseModel):
    note: str = Field("", max_length=1000)


@router.post("/data/resolution/{alias_id}/undo")
def undo(alias_id: int, body: NoteIn, user: CurrentUser = Depends(require("resolve_entities")), s: Session = Depends(session_dep), state: AppState = Depends(state_dep)):
    try:
        a = res_svc.undo_decision(s, alias_id, user.username, body.note)
        s.commit()
    except res_svc.ResolutionError as e:
        raise HTTPException(409, str(e)) from e
    state.refresh_exposures()
    state.info["analytics_stale"] = "true"
    return dict(id=a.id, status=a.status, entity_id=a.entity_id, entity_name=state.entity_name(a.entity_id), note="The link is back to its earlier state. Exposure views are updated.")


@router.get("/data/resolution-history")
def history(user: CurrentUser = Depends(current_user), s: Session = Depends(session_dep), state: AppState = Depends(state_dep), limit: int = Query(100, le=500)):
    rows = res_svc.decisions(s, limit)
    return dict(decisions=[dict(r, before_name=state.entity_name(r["before"].get("entity_id")), after_name=state.entity_name(r["after"].get("entity_id"))) for r in rows])


@router.get("/groups/{gid}/identity")
def identity(gid: int, user: CurrentUser = Depends(current_user), s: Session = Depends(session_dep), state: AppState = Depends(state_dep)):
    """Legal entities of a group with their identifiers, hierarchy and every name a source has used for them."""
    if gid not in state.book.groups.index:
        raise HTTPException(404, "Unknown obligor group")
    return res_svc.identity(s, state, gid)


@router.get("/data/duplicates")
def duplicates(user: CurrentUser = Depends(current_user), s: Session = Depends(session_dep), state: AppState = Depends(state_dep)):
    out = []
    for d in res_svc.duplicate_candidates(state.book):
        ga, gb = d["a"]["group_id"], d["b"]["group_id"]
        ea, eb = (float(state.exposures.at[g, "total_ead"]) if g in state.exposures.index else 0.0 for g in (ga, gb))
        survivor, merged = (ga, gb) if ea >= eb else (gb, ga)
        out.append(dict(d, survivor_group_id=survivor, merged_group_id=merged, survivor_name=state.book.group_name(survivor), merged_name=state.book.group_name(merged),
                        preview=res_svc.merge_preview(state, survivor, merged)))
    return dict(candidates=out, merges=res_svc.merges(s), evaluation=(state.evaluation.get("entity_resolution") or {}).get("duplicates"),
                note="Candidates need a shared address or identifier. A similar name alone is never enough, and nothing merges without a person.")


@router.get("/data/merges/preview")
def preview(survivor: int, merged: int, user: CurrentUser = Depends(current_user), state: AppState = Depends(state_dep)):
    if survivor == merged or survivor not in state.book.groups.index or merged not in state.book.groups.index:
        raise HTTPException(404, "Choose two different existing groups")
    return res_svc.merge_preview(state, survivor, merged)


class MergeIn(BaseModel):
    survivor_group_id: int
    merged_group_id: int
    reason: str = Field(min_length=10, max_length=1000)
    evidence: list[dict] = Field(default_factory=list, max_length=20)


@router.post("/data/merges")
def merge(body: MergeIn, user: CurrentUser = Depends(require("resolve_entities")), s: Session = Depends(session_dep), state: AppState = Depends(state_dep)):
    if body.survivor_group_id not in state.book.groups.index or body.merged_group_id not in state.book.groups.index:
        raise HTTPException(404, "Unknown obligor group, or one that is already merged")
    before = state.summary["book_total_ead"]
    try:
        m = res_svc.merge_groups(s, state, user.username, body.survivor_group_id, body.merged_group_id, body.reason, body.evidence)
        s.commit()
    except res_svc.ResolutionError as e:
        raise HTTPException(409, str(e)) from e
    state.refresh_exposures()
    state.info["analytics_stale"] = "true"
    return dict(id=m.id, status=m.status, survivor=state.group_card(body.survivor_group_id), book_total_before=before, book_total_after=state.summary["book_total_ead"],
                note="Exposure, limits and network views are updated. Scores and signals refresh on the next analytics run.")


@router.post("/data/merges/{merge_id}/reverse")
def unmerge(merge_id: int, body: NoteIn, user: CurrentUser = Depends(require("resolve_entities")), s: Session = Depends(session_dep), state: AppState = Depends(state_dep)):
    try:
        m = res_svc.reverse_merge(s, user.username, merge_id, body.note)
        s.commit()
    except res_svc.ResolutionError as e:
        raise HTTPException(409, str(e)) from e
    state.refresh_exposures()
    state.info["analytics_stale"] = "true"
    return dict(id=m.id, status=m.status, survivor_group_id=m.survivor_group_id, merged_group_id=m.merged_group_id)


# ------------------------------------------------------------------ saved views
class ViewIn(BaseModel):
    page: str = Field(pattern=r"^[a-z][a-z0-9_-]{1,40}$")
    name: str = Field(min_length=1, max_length=120)
    params: dict[str, str | int | float | bool | None] = Field(default_factory=dict)

    @field_validator("params")
    @classmethod
    def small(cls, v: dict) -> dict:
        if len(v) > 30 or any(len(str(k)) > 40 or len(str(x)) > 200 for k, x in v.items()):
            raise ValueError("Too many or too long parameters")
        return v


def _view(v: db.SavedView) -> dict:
    return dict(id=v.id, page=v.page, name=v.name, params=v.params, created_at=v.created_at.isoformat())


@router.get("/views")
def views(page: str | None = Query(None, max_length=48), user: CurrentUser = Depends(current_user), s: Session = Depends(session_dep)):
    q = select(db.SavedView).where(db.SavedView.username == user.username).order_by(db.SavedView.name)
    return dict(views=[_view(v) for v in s.execute(q.where(db.SavedView.page == page) if page else q).scalars()])


@router.post("/views")
def save_view(body: ViewIn, user: CurrentUser = Depends(current_user), s: Session = Depends(session_dep)):
    mine = s.execute(select(db.SavedView).where(db.SavedView.username == user.username, db.SavedView.page == body.page)).scalars().all()
    v = next((x for x in mine if x.name == body.name.strip()), None)
    if v is None:
        if len(mine) >= 50:
            raise HTTPException(409, "You already have 50 saved views on this page; delete one first")
        v = db.SavedView(username=user.username, page=body.page, name=body.name.strip())
        s.add(v)
    v.params = body.params
    s.commit()
    return _view(v)


@router.delete("/views/{view_id}")
def delete_view(view_id: int, user: CurrentUser = Depends(current_user), s: Session = Depends(session_dep)):
    v = s.get(db.SavedView, view_id)
    if v is None or v.username != user.username:
        raise HTTPException(404, "Unknown saved view")
    s.delete(v)
    s.commit()
    return dict(deleted=view_id)
