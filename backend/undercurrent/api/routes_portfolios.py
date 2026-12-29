"""Portfolios and the library of lenders."""

from __future__ import annotations

import re
from collections.abc import Iterator

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from .. import jobs
from .. import workspace as ws
from ..config import Settings
from ..credit import library, scenario, service, views
from ..credit import reading as rd
from ..credit.sec import NotDeclared, SourceError
from ..files import importer
from .deps import from_the_app, settings_dep

router = APIRouter(prefix="/api", tags=["portfolios"])
act = [Depends(from_the_app)]


def session(pid: str, settings: Settings = Depends(settings_dep)) -> Iterator[Session]:
    try:
        store = service.open_store(pid, settings)
    except service.Unknown as e:
        raise HTTPException(404, str(e)) from e
    with store.session() as s:
        yield s


def known_on(known: str | None = Query(default=None, description="Show only what had been published by this date (YYYY-MM-DD)")) -> str | None:
    if known is not None and not re.fullmatch(r"\d{4}-\d\d-\d\d", known):
        raise HTTPException(422, "known must be a date such as 2025-06-30")
    return known


def reader(s: Session = Depends(session), known: str | None = Depends(known_on)) -> views.Reader:
    try:
        r = views.Reader(s, known=known)
        if not r.visible:
            raise views.NotFound(f"Nothing about this portfolio had been published by {known}")
        return r
    except views.NotFound as e:
        raise HTTPException(404, str(e)) from e


def _answer(fn, *a, **k):
    try:
        return fn(*a, **k)
    except views.NotFound as e:
        raise HTTPException(404, str(e)) from e


@router.get("/portfolios")
def portfolios(settings: Settings = Depends(settings_dep)):
    return dict(portfolios=service.portfolios(settings))


class OpenBody(BaseModel):
    cik: str = Field(pattern=r"^\d{1,10}$")


@router.post("/portfolios", dependencies=act, status_code=201)
def open_lender(body: OpenBody, settings: Settings = Depends(settings_dep)):
    try:
        return service.add_lender(settings, body.cik)
    except service.Unknown as e:
        raise HTTPException(404, str(e)) from e


@router.delete("/portfolios/{pid}", dependencies=act)
def remove(pid: str, settings: Settings = Depends(settings_dep)):
    try:
        importer.drop_portfolio(settings, pid)
    except service.Unknown as e:
        raise HTTPException(404, str(e)) from e
    return dict(removed=pid)


@router.get("/portfolios/{pid}/context")
def context(pid: str, r: views.Reader = Depends(reader), settings: Settings = Depends(settings_dep)):
    out = dict(r.context(), id=pid)
    if out["kind"] == "sec":
        ready = bool(ws.contact(settings)) and settings.online
        out.update(can_refresh=ready, refresh_note=None if ready else str(NotDeclared()) if settings.online else "This installation is set to stay offline.", earlier=len(service.earlier(pid, r.dataset_names())))
    return out


@router.get("/portfolios/{pid}/portfolio")
def portfolio(period: str | None = None, r: views.Reader = Depends(reader)):
    return _answer(r.portfolio, period)


@router.get("/portfolios/{pid}/positions")
def positions(period: str | None = None, r: views.Reader = Depends(reader)):
    return _answer(r.positions, period)


@router.get("/portfolios/{pid}/positions/{position_id}")
def position(position_id: int, r: views.Reader = Depends(reader)):
    return _answer(r.position, position_id)


@router.get("/portfolios/{pid}/exposures")
def exposures(period: str | None = None, r: views.Reader = Depends(reader)):
    return _answer(r.exposures, period)


@router.get("/portfolios/{pid}/exposure")
def exposure(pid: str, issuer: str, period: str | None = None, r: views.Reader = Depends(reader)):
    out = _answer(r.exposure, issuer, period)
    return dict(out, elsewhere=_elsewhere(out.get("name", ""), pid))


def _elsewhere(name: str, pid: str) -> dict | None:
    """Other lenders in the library that print the same company name. The same name is not proof of the same company."""
    b = library.borrower(rd.bare(name)) if name else None
    if not b:
        return None
    others = [h for h in b["held"] if h["cik"] != pid]
    return dict(key=b["key"], lenders=len(others), low=b["low"], high=b["high"], compared=b["compared"], held=others[:8]) if others else None


@router.get("/portfolios/{pid}/relationships")
def relationships(focus: str | None = None, period: str | None = None, limit: int = Query(default=14, ge=1, le=80), r: views.Reader = Depends(reader)):
    return _answer(r.relationships, focus, period, limit)


@router.get("/portfolios/{pid}/changes")
def changes(period: str | None = None, r: views.Reader = Depends(reader)):
    return _answer(r.changes, period)


@router.get("/portfolios/{pid}/timeline")
def timeline(issuer: str | None = None, r: views.Reader = Depends(reader)):
    return _answer(r.timeline, issuer)


@router.get("/portfolios/{pid}/sources")
def sources(r: views.Reader = Depends(reader)):
    return r.sources()


@router.get("/portfolios/{pid}/search")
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


@router.post("/portfolios/{pid}/scenario")
def run_scenario(body: ScenarioBody, r: views.Reader = Depends(reader)):
    unknown = [k for k in body.markdown if k not in rd.KINDS]
    if unknown or any(not 0 <= v <= 1 for v in body.markdown.values()):
        raise HTTPException(422, f"Unknown instrument class: {unknown[0]}" if unknown else "A markdown must lie between 0 and 1")
    rep = _answer(r.report, body.period)
    out = scenario.run(rep, scenario.Assumptions(**body.model_dump(exclude={"period"})))
    industries = sorted({p.industry for p in rep.own_direct + rep.jv if p.industry})
    return dict(out, filing=r._filing(rep.filing), industries=industries, kinds=[dict(kind=k, label=v, value=views.total([p for p in rep.own if p.kind == k])) for k, v in rd.KINDS.items() if any(p.kind == k for p in rep.own)])


class RefreshBody(BaseModel):
    history: int = Field(default=0, ge=0, le=30)


@router.post("/portfolios/{pid}/refresh", dependencies=act, status_code=202)
def refresh(pid: str, body: RefreshBody | None = None, settings: Settings = Depends(settings_dep)):
    try:
        service.open_store(pid, settings)
        service.sec_client(settings).close()
    except service.Unknown as e:
        raise HTTPException(404, str(e)) from e
    except NotDeclared as e:
        raise HTTPException(409, str(e)) from e
    except SourceError as e:
        raise HTTPException(502, str(e)) from e
    if not pid.isdigit():
        raise HTTPException(409, "This portfolio came from a file. Import the newer file to add a date to it.")
    n = body.history if body else 0
    job = jobs.start(f"portfolio-{pid}", "Reading earlier reports" if n else "Looking for a new report", lambda j: service.update(settings, pid, n, j.progress), (SourceError,))
    return job.view()


@router.post("/portfolios/{pid}/filings/{accession}/check", dependencies=act)
def check_original(pid: str, accession: str, settings: Settings = Depends(settings_dep)):
    try:
        return service.verify_original(service.open_store(pid, settings), settings, accession)
    except service.Unknown as e:
        raise HTTPException(404, str(e)) from e
    except NotDeclared as e:
        raise HTTPException(409, str(e)) from e
    except SourceError as e:
        raise HTTPException(502, str(e)) from e


# ---------------------------------------------------------------------------------------------- library
@router.get("/lenders")
def lenders(settings: Settings = Depends(settings_dep)):
    i = library.index()
    opened = {p["id"] for p in service.portfolios(settings)}
    rows = [dict({k: v for k, v in r.items() if k not in ("lines", "facts")}, short=service.ingest.short_name(r["name"]), open=r["cik"] in opened) for r in i["lenders"]]
    known = {r["cik"] for r in rows}
    d = i["dataset"]
    return dict(dataset=dict(name=d["name"], url=d["url"], retrieved_at=d["retrieved_at"] + "Z", lines=sum(x["members"]["soi.tsv"]["total"] for x in i["datasets"]), earlier=[x["name"] for x in i["datasets"][1:]]) if d else None, rows=sorted(rows, key=lambda r: -(r["fair_value"] or 0)),
                absent=len({c["cik"] for c in service.published()["coverage"]} - known))


@router.post("/lenders/update", dependencies=act, status_code=202)
def update_lenders(settings: Settings = Depends(settings_dep)):
    try:
        service.sec_client(settings).close()
    except NotDeclared as e:
        raise HTTPException(409, str(e)) from e
    except SourceError as e:
        raise HTTPException(502, str(e)) from e
    return jobs.start("library", "Looking for a newer month", lambda j: service.update_library(settings, j.progress), (SourceError,)).view()


@router.get("/borrowers")
def borrowers(q: str = Query(default="", max_length=80), sort: str = Query(default="lenders", pattern="^(lenders|spread|value|low)$"), limit: int = Query(default=60, ge=1, le=300)):
    return library.find(q, limit, sort)


@router.get("/borrowers/{key}")
def borrower(key: str):
    b = library.borrower(key)
    if b is None:
        raise HTTPException(404, "No lender in the library prints this name")
    return b
