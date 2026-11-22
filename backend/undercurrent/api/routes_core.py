"""Core read APIs: auth, meta, portfolio, signals, obligor dossiers, network."""

from __future__ import annotations

from collections import Counter, defaultdict

import numpy as np
import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import __version__, db
from ..ai.runtime import resolve as resolve_ai
from ..analytics.book import shift_period
from ..analytics.exposure import fund_positions
from ..analytics.stress import BUCKET_LABELS, BUCKETS
from ..config import Settings
from ..ingest.taxonomy import SECTORS
from ..security import create_token, verify_password
from ..services.audit import record
from .deps import CurrentUser, current_user, session_dep, settings_dep, state_dep
from .state import AppState

router = APIRouter(prefix="/api")


@router.get("/health")
def health():
    return dict(status="ok", version=__version__)


# ------------------------------------------------------------------ auth
class LoginIn(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str | None = Field(default=None, max_length=256)


@router.get("/auth/demo-users")
def demo_users(settings: Settings = Depends(settings_dep), s: Session = Depends(session_dep)):
    if settings.auth_mode != "demo":
        return dict(mode=settings.auth_mode, users=[])
    users = s.execute(select(db.User).where(db.User.active)).scalars().all()
    return dict(mode="demo", users=[dict(username=u.username, display_name=u.display_name, role=u.role, title=u.title) for u in users])


@router.post("/auth/login")
def login(body: LoginIn, settings: Settings = Depends(settings_dep), s: Session = Depends(session_dep)):
    u = s.execute(select(db.User).where(db.User.username == body.username)).scalar_one_or_none()
    if u is None or not u.active:
        raise HTTPException(401, "Invalid credentials")
    if settings.auth_mode == "password" and not verify_password(body.password or "", u.password_hash):
        raise HTTPException(401, "Invalid credentials")
    record(s, u.username, "auth.login", "user", u.username, dict(mode=settings.auth_mode))
    s.commit()
    return dict(token=create_token(u.username, u.role), user=dict(username=u.username, display_name=u.display_name, role=u.role, title=u.title),
                auth_mode=settings.auth_mode)


@router.get("/auth/me")
def me(user: CurrentUser = Depends(current_user)):
    return user.__dict__


# ------------------------------------------------------------------ meta
@router.get("/meta")
def meta(user: CurrentUser = Depends(current_user), state: AppState = Depends(state_dep), settings: Settings = Depends(settings_dep)):
    info = state.info
    g = state.book.groups
    hits = g.index[g["name"] == "Varrow Motion Systems"]
    showcase = int(hits[0]) if len(hits) else (state.queue[0]["group_id"] if state.queue else None)
    return dict(version=__version__, as_of=state.as_of, our_lender=info.get("our_lender"), synthetic=info.get("synthetic") == "true",
                showcase_group_id=showcase,
                tier1_capital=state.book.tier1_capital, model_version=state.model_version, analytics_at=info.get("analytics_at"),
                analytics_stale=info.get("analytics_stale") == "true", seed=info.get("seed"), ai=resolve_ai(settings)[1],
                knowledge_date=state.book.knowledge_date,
                auth_mode=settings.auth_mode, sectors=SECTORS, counts=dict(groups=len(state.book.groups), in_book=len(state.exposures),
                                                                            signals=len(state.signals_asof)),
                notice="Synthetic demonstration dataset: every organisation, person and figure is fictional and machine-generated.")


# ------------------------------------------------------------------ portfolio
@router.get("/portfolio/summary")
def portfolio_summary(user: CurrentUser = Depends(current_user), state: AppState = Depends(state_dep), s: Session = Depends(session_dep)):
    exp = state.exposures
    live = exp[exp["status"] != "default"]
    pd12 = state.pd_asof.reindex(live.index)
    buckets = np.digitize(pd12.fillna(pd12.median()).to_numpy(), BUCKETS[1:-1])
    dist = []
    for i, lab in enumerate(BUCKET_LABELS):
        m = buckets == i
        dist.append(dict(bucket=lab, obligors=int(m.sum()), direct_ead=float(live["direct_ead"].to_numpy()[m].sum()),
                         lt_ead=float(live["lt_ead"].to_numpy()[m].sum())))
    matrix = defaultdict(lambda: [0.0] * len(BUCKET_LABELS))
    for (_gid, r), b in zip(live.iterrows(), buckets, strict=True):
        matrix[r["sector"]][b] += float(r["total_ead"])
    sector_matrix = [dict(sector=k, label=SECTORS.get(k, k), values=v, total=sum(v)) for k, v in sorted(matrix.items(), key=lambda kv: -sum(kv[1]))]
    # trend: exposure-weighted PD and exposure, last 12 quarters
    periods = [shift_period(state.as_of, -k) for k in range(11, -1, -1)]
    trend = []
    panel = state.panel
    for p in periods:
        try:
            dx = panel.xs(p, level=1)["direct_ead"].fillna(0)
        except KeyError:
            continue
        lt = state.lt_hist.xs(p, level=1)["lt_ead"] if p in state.lt_hist.index.get_level_values(1) else pd.Series(dtype=float)
        tot = dx.add(lt, fill_value=0)
        pdp = state.scores.xs(p, level=1)["pd_12m"] if p in state.scores.index.get_level_values(1) else pd.Series(dtype=float)
        common = tot.index.intersection(pdp.index)
        ew = float((tot[common] * pdp[common]).sum() / tot[common].sum()) if tot[common].sum() else None
        trend.append(dict(period=p, direct_ead=float(dx.sum()), lt_ead=float(lt.sum()), ewpd=ew))
    base = s.execute(select(db.ScenarioRun).join(db.Scenario).where(db.Scenario.key == "baseline").order_by(db.ScenarioRun.id.desc()).limit(1)).scalar_one_or_none()
    mc = None
    if base is not None:
        p = base.results.get("portfolio", {})
        mc = {k: {m: p[k][m] for m in ("el", "ul", "var_99", "var_999", "es_99", "mean_defaults")} for k in ("with_contagion", "without_contagion") if k in p}
        mc["contagion_addon"] = p.get("contagion_addon")
        mc["histogram"] = p.get("with_contagion", {}).get("histogram")
        mc["histogram_without"] = p.get("without_contagion", {}).get("histogram")
        mc["params"] = p.get("params")
        mc["tail_contributors"] = p.get("tail_contributors", [])[:10]
    fp = fund_positions(state.book, state.as_of)
    funds = [dict(fund_entity_id=int(fid), **{k: (float(v) if isinstance(v, (int, float, np.floating)) else v) for k, v in r.items()}) for fid, r in fp.iterrows()]
    sev = Counter((x["family"], x["severity"]) for x in state.signals_asof)
    fam = defaultdict(dict)
    for (f, sv), n in sev.items():
        fam[f][sv] = n
    large = [dict(g, members_detail=[state.group_card(m) for m in g["members"]][:8]) for g in state.cgroups if g["pct_tier1"] >= 0.05][:20]
    return dict(summary=state.summary, concentrations=state.concentrations, risk_distribution=dist, sector_matrix=sector_matrix, trend=trend,
                portfolio_mc=mc, funds=funds, large_exposures=large, signal_families=fam,
                queue_preview=[dict(state.group_card(q["group_id"]), **{k: q[k] for k in ("priority", "rank", "signals", "critical", "high", "families")}) for q in state.queue[:10]])


# ------------------------------------------------------------------ signals
@router.get("/signals/queue")
def signal_queue(user: CurrentUser = Depends(current_user), state: AppState = Depends(state_dep), limit: int = Query(200, le=1000),
                 family: str | None = None, sector: str | None = None, min_severity: str | None = None, q: str | None = None):
    by_group = defaultdict(list)
    for sgn in state.signals_asof:
        by_group[sgn["group_id"]].append(sgn)
    sev_rank = {"critical": 3, "high": 2, "watch": 1}
    out = []
    for row in state.queue:
        gid = row["group_id"]
        card = state.group_card(gid)
        sigs = sorted(by_group.get(gid, []), key=lambda x: -sev_rank[x["severity"]])
        if family and family not in row["families"]:
            continue
        if sector and card["sector"] != sector:
            continue
        if min_severity and not any(sev_rank[x["severity"]] >= sev_rank[min_severity] for x in sigs):
            continue
        if q and q.lower() not in card["name"].lower():
            continue
        spark = []
        if gid in state.scores.index.get_level_values(0):
            sub = state.scores.loc[gid]["pd_12m"]
            spark = [round(float(v), 5) for v in sub.iloc[-8:].tolist()]
        out.append(dict(card, **{k: row[k] for k in ("priority", "rank", "components", "signals", "critical", "high", "families", "expected_loss")},
                        top_signals=[dict(code=x["code"], severity=x["severity"], title=x["title"], family=x["family"]) for x in sigs[:4]],
                        pd_spark=spark, headroom=state.metric(gid, state.as_of, "headroom_min"), lev=state.metric(gid, state.as_of, "lev_adj")))
        if len(out) >= limit:
            break
    return dict(as_of=state.as_of, rows=out, total=len(state.queue))


@router.get("/signals")
def signals(user: CurrentUser = Depends(current_user), state: AppState = Depends(state_dep), group_id: int | None = None):
    rows = state.signals_asof if group_id is None else [x for x in state.signals_asof if x["group_id"] == group_id]
    return dict(as_of=state.as_of, signals=rows[:2000])


# ------------------------------------------------------------------ obligors
@router.get("/search")
def search(q: str = Query(min_length=1, max_length=100), user: CurrentUser = Depends(current_user), state: AppState = Depends(state_dep)):
    return dict(results=state.search(q))


@router.get("/groups/{gid}")
def group(gid: int, user: CurrentUser = Depends(current_user), state: AppState = Depends(state_dep)):
    try:
        return state.group_profile(gid)
    except KeyError as e:
        raise HTTPException(404, "Unknown obligor group") from e


@router.get("/groups/{gid}/financials")
def group_financials(gid: int, user: CurrentUser = Depends(current_user), state: AppState = Depends(state_dep)):
    if gid not in state.book.groups.index:
        raise HTTPException(404, "Unknown obligor group")
    return state.financials(gid)


@router.get("/groups/{gid}/network")
def group_network(gid: int, depth: int = Query(2, ge=1, le=3), user: CurrentUser = Depends(current_user), state: AppState = Depends(state_dep)):
    if gid not in state.book.groups.index:
        raise HTTPException(404, "Unknown obligor group")
    return state.ego_graph(gid, depth)


class ContagionIn(BaseModel):
    group_ids: list[int] = Field(min_length=1, max_length=10)
    severity: float = Field(1.0, ge=0.0, le=1.0)
    kappa: float = Field(0.6, ge=0.0, le=1.0)


@router.post("/network/contagion")
def contagion(body: ContagionIn, user: CurrentUser = Depends(current_user), state: AppState = Depends(state_dep)):
    bad = [g for g in body.group_ids if g not in state.book.groups.index]
    if bad:
        raise HTTPException(404, f"Unknown obligor groups: {bad}")
    return state.contagion(body.group_ids, body.severity, body.kappa)


@router.get("/network/book")
def network_book(user: CurrentUser = Depends(current_user), state: AppState = Depends(state_dep)):
    g = state.book_graph()
    g["connected_groups"] = [dict(lead_group_id=c["lead_group_id"], name=c["name"], members=c["members"], pct_tier1=c["pct_tier1"])
                             for c in state.cgroups if len(c["members"]) > 1]
    return g
