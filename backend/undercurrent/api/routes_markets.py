"""Market data: stored daily values, live trades, tokenised Treasury funds."""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

from .. import jobs
from .. import workspace as ws
from ..chain import collector, metrics, registry
from ..chain.rpc import ChainError, RpcClient
from ..config import Settings
from ..markets import feeds, live, views
from .deps import from_the_app, settings_dep

router = APIRouter(prefix="/api/markets", tags=["markets"])
act = [Depends(from_the_app)]


def start_reading(settings: Settings) -> jobs.Job:
    return jobs.start("markets", "Reading the markets", lambda j: feeds.refresh(settings, progress=j.progress), (feeds.FeedError,))


def _live(fn, *a):
    try:
        return fn(*a)
    except feeds.FeedError as e:
        raise HTTPException(502, str(e)) from e


@router.get("")
def overview(settings: Settings = Depends(settings_dep)):
    if feeds.due(settings):
        start_reading(settings)
    return dict(views.overview(settings), job=next((j.view() for j in jobs.running() if j.kind == "markets"), None))


@router.post("/refresh", dependencies=act, status_code=202)
def refresh(settings: Settings = Depends(settings_dep)):
    if not settings.online:
        raise HTTPException(409, "This installation is set to stay offline (UC_ONLINE=false).")
    return start_reading(settings).view()


@router.get("/series")
def series(ids: str = Query(max_length=120), since: str = Query(default="", pattern=r"^(\d{4}-\d\d-\d\d)?$"), settings: Settings = Depends(settings_dep)):
    return views.series(settings, ids.split(","), since)


@router.get("/curve")
def curve(settings: Settings = Depends(settings_dep)):
    return views.curve(settings)


@router.get("/members")
def members(settings: Settings = Depends(settings_dep)):
    return views.members(settings)


@router.get("/since")
def since(day: str = Query(pattern=r"^\d{4}-\d\d-\d\d$"), settings: Settings = Depends(settings_dep)):
    return views.since(settings, day)


@router.get("/live")
def quotes(settings: Settings = Depends(settings_dep)):
    return _live(live.quotes, settings)


@router.get("/live/history")
def history(pair: str = Query(max_length=24, pattern=r"^[A-Za-z0-9.]+$"), settings: Settings = Depends(settings_dep)):
    return _live(live.history, settings, pair)


@router.get("/live/listed")
def listed(settings: Settings = Depends(settings_dep)):
    if not settings.online:
        raise HTTPException(409, "This installation is set to stay offline (UC_ONLINE=false).")
    return dict(tickers=sorted(_live(live.pairs)), chosen=live.chosen(settings))


class WatchBody(BaseModel):
    tickers: list[str] = Field(max_length=24)


@router.put("/live/watch", dependencies=act)
def watch(body: WatchBody, settings: Settings = Depends(settings_dep)):
    return dict(chosen=_live(live.choose, settings, body.tickers))


# ---------------------------------------------------------------------------------------------- tokenised Treasury funds
def _onchain(settings: Settings) -> dict:
    kept = ws.open_workspace(settings).get("onchain")
    snap = json.loads(kept) if kept else collector.recorded_snapshots()[-1]
    obs = {(o["address"], o["metric"]): o for o in snap["observations"]}
    tokens = [dict(metrics.token_metrics(t, obs, snap["block"]["time"]), key=t["key"], symbol=t["symbol"], name=t["label"], address=t["address"],
                   facts=[dict(statement=f["statement"], label=f["label"], url=f["url"]) for f in t["facts"]], unknown=t["unknown"]) for t in registry.TOKENS]
    return dict(tokens=tokens, block=snap["block"], collected_at=snap["collected_at"], endpoint=snap["endpoint"], recorded=not kept, problems=snap["problems"], conventions=metrics.CONVENTIONS, network=registry.NETWORK["label"])


@router.get("/onchain")
def onchain(settings: Settings = Depends(settings_dep)):
    return _onchain(settings)


@router.post("/onchain", dependencies=act)
def read_onchain(settings: Settings = Depends(settings_dep)):
    """Read the registered contracts at the newest finalized block. Reading only: no key, no wallet, no transaction."""
    if not settings.online:
        raise HTTPException(409, "This installation is set to stay offline (UC_ONLINE=false).")
    try:
        snap = collector.collect(RpcClient(settings.chain_rpc_url, timeout=settings.chain_timeout_seconds))
    except ChainError as e:
        raise HTTPException(502, f"{e} The earlier reading is kept.") from e
    ws.open_workspace(settings).set("onchain", json.dumps(snap))
    return _onchain(settings)
