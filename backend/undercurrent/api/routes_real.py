"""The real-data workspace: public SEC filings, read from their own store.

Nothing here touches the synthetic sandbox, and there is no fallback to it: when a real record is missing, the answer is
an error that says so. In demo mode the workspace opens without signing in, because the demo users belong to the
fictional bank of the sandbox and the data is public. In password mode the usual sign-in applies.
"""

from __future__ import annotations

import re
from collections.abc import Iterator

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..config import Settings, get_settings
from ..real import reading as rd
from ..real import scenario, service, views
from ..real.sec import NotDeclared, SourceError
from ..security import allowed
from . import deps

router = APIRouter(prefix="/api/real", tags=["real data"])


def reader_access(authorization: str | None = Header(default=None), settings: Settings = Depends(deps.settings_dep), s: Session = Depends(deps.session_dep)) -> str:
    if settings.auth_mode == "demo":
        return "local"
    return deps.current_user(authorization, s).username


def operator_access(authorization: str | None = Header(default=None), x_undercurrent: str | None = Header(default=None), settings: Settings = Depends(deps.settings_dep),
                    s: Session = Depends(deps.session_dep)) -> str:
    if settings.auth_mode == "demo":
        # a header no other website can send without the browser asking first
        if not x_undercurrent:
            raise HTTPException(403, "This action can only be started from the application")
        return "local"
    u = deps.current_user(authorization, s)
    if not allowed(u.role, "import"):
        raise HTTPException(403, f"Role '{u.role}' may not refresh source data")
    return u.username


def real_session(_: str = Depends(reader_access)) -> Iterator[Session]:
    with service.open_store(get_settings()).session() as s:
        yield s


def known_on(known: str | None = Query(default=None, description="Show only what had been published by this date (YYYY-MM-DD)")) -> str | None:
    if known is not None and not re.fullmatch(r"\d{4}-\d\d-\d\d", known):
        raise HTTPException(422, "known must be a date such as 2025-06-30")
    return known


def reader(s: Session = Depends(real_session), known: str | None = Depends(known_on)) -> views.Reader:
    try:
        r = views.Reader(s, known=known)
        if not r.visible:
            raise views.NotFound(f"Nothing about this company had been published by {known}")
        return r
    except views.NotFound as e:
        raise HTTPException(404, str(e)) from e


def _answer(fn, *a, **k):
    try:
        return fn(*a, **k)
    except views.NotFound as e:
        raise HTTPException(404, str(e)) from e


@router.get("/context")
def context(r: views.Reader = Depends(reader), settings: Settings = Depends(deps.settings_dep)):
    return dict(r.context(), can_refresh=bool(settings.sec_user_agent.strip()), refresh_note=None if settings.sec_user_agent.strip() else str(NotDeclared()))


@router.get("/portfolio")
def portfolio(period: str | None = None, r: views.Reader = Depends(reader)):
    return _answer(r.portfolio, period)


@router.get("/positions")
def positions(period: str | None = None, r: views.Reader = Depends(reader)):
    return _answer(r.positions, period)


@router.get("/positions/{pid}")
def position(pid: int, r: views.Reader = Depends(reader)):
    return _answer(r.position, pid)


@router.get("/exposures")
def exposures(period: str | None = None, r: views.Reader = Depends(reader)):
    return _answer(r.exposures, period)


@router.get("/exposure")
def exposure(issuer: str, period: str | None = None, r: views.Reader = Depends(reader)):
    return _answer(r.exposure, issuer, period)


@router.get("/relationships")
def relationships(focus: str | None = None, period: str | None = None, limit: int = Query(default=14, ge=1, le=80), r: views.Reader = Depends(reader)):
    return _answer(r.relationships, focus, period, limit)


@router.get("/changes")
def changes(period: str | None = None, r: views.Reader = Depends(reader)):
    return _answer(r.changes, period)


@router.get("/timeline")
def timeline(issuer: str | None = None, r: views.Reader = Depends(reader)):
    return _answer(r.timeline, issuer)


@router.get("/sources")
def sources(r: views.Reader = Depends(reader)):
    return r.sources()


@router.get("/library")
def library(r: views.Reader = Depends(reader)):
    return r.library()


@router.get("/search")
def search(q: str = Query(min_length=1, max_length=80), r: views.Reader = Depends(reader)):
    return r.search(q)


class ScenarioBody(BaseModel):
    period: str | None = None
    markdown: dict[str, float] = Field(default_factory=dict)
    industry: str | None = None
    industry_markdown: float = Field(default=0, ge=0, le=1)
    issuer: str | None = None
    issuer_markdown: float = Field(default=0, ge=0, le=1)
    due_before: str | None = Field(default=None, pattern=r"^\d{4}-\d\d-\d\d$")
    due_markdown: float = Field(default=0, ge=0, le=1)
    venture: bool = True
    rate_shift: float = Field(default=0, ge=-0.05, le=0.05)


@router.post("/scenario")
def run_scenario(body: ScenarioBody, r: views.Reader = Depends(reader)):
    unknown = [k for k in body.markdown if k not in rd.KINDS]
    if unknown or any(not 0 <= v <= 1 for v in body.markdown.values()):
        raise HTTPException(422, f"Unknown instrument class: {unknown[0]}" if unknown else "A markdown must lie between 0 and 1")
    rep = _answer(r.report, body.period)
    out = scenario.run(rep, scenario.Assumptions(**body.model_dump(exclude={"period"})))
    industries = sorted({p.industry for p in rep.own_direct + rep.jv if p.industry})
    return dict(out, filing=r._filing(rep.filing), industries=industries, kinds=[dict(kind=k, label=v, value=views.total([p for p in rep.own if p.kind == k])) for k, v in rd.KINDS.items() if any(p.kind == k for p in rep.own)])


@router.post("/refresh")
def refresh(_: str = Depends(operator_access), settings: Settings = Depends(deps.settings_dep)):
    try:
        return service.refresh(service.open_store(settings), settings)
    except NotDeclared as e:
        raise HTTPException(409, str(e)) from e
    except SourceError as e:
        raise HTTPException(502, f"{e} The stored records are unchanged.") from e


@router.post("/filings/{accession}/check")
def check_original(accession: str, _: str = Depends(operator_access), settings: Settings = Depends(deps.settings_dep)):
    try:
        return service.verify_original(service.open_store(settings), settings, accession)
    except NotDeclared as e:
        raise HTTPException(409, str(e)) from e
    except SourceError as e:
        raise HTTPException(502, str(e)) from e
