"""The application itself: health, settings, running work, the log, search across everything."""

from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select

from .. import __version__, jobs
from .. import workspace as ws
from ..config import Settings
from ..credit import library, service
from ..files import importer
from ..markets import catalogue as cat
from .deps import from_the_app, settings_dep

router = APIRouter(prefix="/api", tags=["system"])
act = [Depends(from_the_app)]


@router.get("/health")
def health():
    return dict(status="ok", version=__version__)


@router.get("/state")
def state(settings: Settings = Depends(settings_dep)):
    """What the frame of the application needs on every page."""
    d = library.index()["dataset"]
    return dict(version=__version__, portfolios=service.portfolios(settings), tables=importer.tables(settings), jobs=[j.view() for j in jobs.running()], online=settings.online,
                library=dict(name=d["name"], lenders=len(library.index()["lenders"])) if d else None)


@router.get("/jobs/{job_id}")
def job(job_id: str):
    j = jobs.get(job_id)
    if j is None:
        raise HTTPException(404, "This work is no longer known. The application may have been restarted.")
    return j.view()


@router.get("/settings")
def settings_view(settings: Settings = Depends(settings_dep)):
    w = ws.open_workspace(settings)
    fixed = bool(settings.sec_user_agent.strip())
    return dict(sec_contact=ws.contact(settings, w), sec_contact_fixed=fixed, markets_auto=w.get("markets_auto", "on") != "off", online=settings.online, data_dir=str(settings.data_dir.resolve()), version=__version__,
                max_upload_mb=settings.max_upload_mb, chain_host=re.sub(r"^https?://([^/]+).*$", r"\1", settings.chain_rpc_url))


class SettingsBody(BaseModel):
    sec_contact: str | None = Field(default=None, max_length=160)
    markets_auto: bool | None = None


@router.put("/settings", dependencies=act)
def change_settings(body: SettingsBody, settings: Settings = Depends(settings_dep)):
    w = ws.open_workspace(settings)
    if body.sec_contact is not None:
        c = body.sec_contact.strip()
        if settings.sec_user_agent.strip():
            raise HTTPException(409, "The contact is set by SEC_USER_AGENT in this installation and cannot be changed here.")
        if c and (not c.isascii() or not c.isprintable() or not re.search(r"[^\s@]+@[^\s@]+\.[A-Za-z]{2,}", c)):
            raise HTTPException(422, "Give a name and an e-mail address, such as: Your organisation contact@example.org")
        w.set("sec_contact", c)
    if body.markets_auto is not None:
        w.set("markets_auto", "on" if body.markets_auto else "off")
    return settings_view(settings)


@router.get("/activity")
def activity(limit: int = Query(default=50, ge=1, le=500), settings: Settings = Depends(settings_dep)):
    with ws.open_workspace(settings).session() as s:
        return dict(rows=[dict(at=a.at.isoformat() + "Z", kind=a.kind, text=a.text) for a in s.execute(select(ws.Activity).order_by(ws.Activity.id.desc()).limit(limit)).scalars()])


@router.get("/search")
def search(q: str = Query(min_length=1, max_length=80), settings: Settings = Depends(settings_dep)):
    """Portfolios, lenders, borrowers, tables and market series whose name contains every word."""
    words = re.findall(r"[a-z0-9&]+", q.lower())

    def hit(*text: str) -> bool:
        t = " ".join(text).lower()
        return bool(words) and all(x in t for x in words)
    opened = service.portfolios(settings)
    out = [dict(kind="portfolio", id=p["id"], name=p.get("short") or p["name"], detail=f"Portfolio, {p.get('period', '')}") for p in opened if hit(p["name"], p.get("short", ""))]
    ids = {p["id"] for p in opened}
    out += [dict(kind="lender", id=r["cik"], name=service.ingest.short_name(r["name"]), detail=f"Lender, {r['positions']} positions") for r in library.index()["lenders"] if r["cik"] not in ids and hit(r["name"], service.ingest.short_name(r["name"]))][:6]
    out += [dict(kind="series", id=x["id"], name=x["label"], detail=f"Market, {cat.PROVIDERS[x['provider']]['name']}") for x in cat.SERIES.values() if hit(x["label"], x.get("ticker") or "", x["id"])][:6]
    out += [dict(kind="table", id=t["id"], name=t["name"], detail=f"Table, {t['rows']} lines") for t in importer.tables(settings) if hit(t["name"])][:6]
    if len(q.strip()) > 2:
        out += [dict(kind="borrower", id=b["key"], name=b["name"], detail=f"Borrower of {b['lenders']} lender{'s' if b['lenders'] != 1 else ''}") for b in library.find(q, 8, "lenders")["rows"]]
    return dict(results=out)
