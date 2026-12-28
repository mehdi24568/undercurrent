"""Read-only APIs behind the four visual views: connected exposure, relationship graph, deterioration timeline, fund dossier."""

from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy.orm import Session

from .. import db
from ..services import connected, graph, timeline
from .deps import CurrentUser, current_user, session_dep, state_dep
from .state import AppState

router = APIRouter(prefix="/api")


def _known(state: AppState, gid: int) -> None:
    if gid not in state.book.groups.index:
        raise HTTPException(404, "Unknown obligor group")


@router.get("/exposure/waterfall")
def waterfall(group_id: int | None = None, user: CurrentUser = Depends(current_user), state: AppState = Depends(state_dep)):
    """Direct claims → fund look-through → connected companies → limit, for the book or one company."""
    if group_id is None:
        return connected.waterfall_book(state)
    _known(state, group_id)
    return connected.waterfall_company(state, group_id)


@router.get("/funds/{fund_id}")
def fund(fund_id: int, user: CurrentUser = Depends(current_user), state: AppState = Depends(state_dep), s: Session = Depends(session_dep)):
    try:
        return connected.fund_dossier(s, state, fund_id)
    except KeyError as e:
        raise HTTPException(404, "Unknown fund") from e


@router.get("/graph")
def explore(node: str = Query(pattern=graph.NODE_ID, max_length=120), family: str = Query("", max_length=200), branch: str | None = Query(None, max_length=32), limit: int = Query(8, ge=1, le=40), offset: int = Query(0, ge=0),
            min_exposure: float = Query(0.0, ge=0, le=1e6), evidence: str = Query("all", pattern="^(all|known|recorded)$"), min_confidence: float = Query(0.0, ge=0, le=1), risk: str = Query("all", pattern="^(all|signals|pd10)$"), ended: bool = False,
            user: CurrentUser = Depends(current_user), state: AppState = Depends(state_dep)):
    """One party and the branches around it. Open a branch or a party to go further; nothing else is loaded."""
    fams = [f for f in family.split(",") if f in graph.FAMILIES]
    if branch and branch not in graph.BRANCHES:
        raise HTTPException(422, "Unknown branch")
    try:
        return graph.explore(state, node, fams or None, branch, limit, offset, min_exposure, evidence, min_confidence, risk, ended)
    except graph.UnknownNode as e:
        raise HTTPException(404, "Unknown party") from e


@router.get("/graph/detail")
def detail(node: str = Query(pattern=graph.NODE_ID, max_length=120), user: CurrentUser = Depends(current_user), state: AppState = Depends(state_dep), s: Session = Depends(session_dep)):
    try:
        return graph.detail(s, state, node)
    except graph.UnknownNode as e:
        raise HTTPException(404, "Unknown party") from e


@router.get("/graph/search")
def search(q: str = Query(min_length=2, max_length=100), user: CurrentUser = Depends(current_user), state: AppState = Depends(state_dep)):
    return dict(results=graph.search(state, q))


@router.get("/groups/{gid}/timeline")
def deterioration(gid: int, quarters: int = Query(12, ge=4, le=24), user: CurrentUser = Depends(current_user), state: AppState = Depends(state_dep), s: Session = Depends(session_dep)):
    _known(state, gid)
    return timeline.build(s, state, gid, quarters)


@router.get("/groups/{gid}/context")
def context(gid: int, user: CurrentUser = Depends(current_user), state: AppState = Depends(state_dep), s: Session = Depends(session_dep)):
    """What the entity bar shows while one company is followed from view to view."""
    _known(state, gid)
    d = graph.detail(s, state, f"G{gid}")
    return dict(group_id=gid, name=d["node"]["label"], sector=d["node"]["sub"], exposure=d["node"]["exposure"], pd=d["node"]["pd"], severity=d["node"]["severity"], default=d["node"]["default"], signals=len(d["signals"]), connected=d["connected"], tail=d["tail"],
                investigation=next((i for i in d["investigations"] if i["status"] != "closed"), None), knowledge_date=state.book.knowledge_date)


@router.get("/source-documents/{doc_id}")
def source_document(doc_id: int, user: CurrentUser = Depends(current_user), s: Session = Depends(session_dep)):
    """Where a record was read from: file, checksum and the time it was loaded."""
    d = s.get(db.SourceDocument, doc_id)
    if d is None:
        raise HTTPException(404, "Unknown source document")
    return dict(id=d.id, type=d.source_type, file=re.split(r"[\\/]", d.path)[-1], description=d.description, rows=d.rows, sha256=d.sha256, synthetic=d.synthetic, ingested_at=d.ingested_at.isoformat())
