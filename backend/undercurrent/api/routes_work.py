"""Workflow APIs: cases & memos, copilot, stress scenarios."""

from __future__ import annotations

import hashlib
import json
import re

import pandas as pd
from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import db
from ..ai import copilot
from ..ai.memo import ACTIONS
from ..ai.runtime import resolve as resolve_ai
from ..analytics import exposure as expo
from ..analytics import stress
from ..analytics.portfolio import ENGINE_VERSION, simulate
from ..config import Settings
from ..ingest.taxonomy import SECTORS
from ..services import cases as cs
from ..services.audit import record
from .deps import CurrentUser, current_user, require, session_dep, settings_dep, state_dep
from .state import AppState

router = APIRouter(prefix="/api")


def _case_dict(s: Session, c: db.Case, state: AppState, full: bool = False) -> dict:
    memo = cs.latest_memo(s, c.id)
    d = dict(id=c.id, group_id=c.group_id, group_name=state.book.group_name(c.group_id), title=c.title, status=c.status, priority=c.priority,
             period=c.period, created_by=c.created_by, assigned_to=c.assigned_to, reviewer=c.reviewer, recommendation=c.recommendation,
             recommendation_label=ACTIONS.get(c.recommendation or "", None), decision=c.decision, decision_label=ACTIONS.get(c.decision or "", None),
             decision_comment=c.decision_comment, created_at=c.created_at.isoformat(), updated_at=c.updated_at.isoformat(),
             memo_version=memo.version if memo else None, verification_summary=({k: memo.verification.get(k) for k in ("claims", "counts", "numeric_support_rate", "blocking")} if memo else None))
    if full:
        versions = s.execute(select(db.Memo).where(db.Memo.case_id == c.id).order_by(db.Memo.version)).scalars().all()
        d["memo"] = dict(version=memo.version, content=memo.content, generator=memo.generator, verification=memo.verification,
                         created_by=memo.created_by, created_at=memo.created_at.isoformat()) if memo else None
        d["versions"] = [dict(version=m.version, generator=m.generator, created_by=m.created_by, created_at=m.created_at.isoformat(),
                              blocking=m.verification.get("blocking")) for m in versions]
        d["evidence"] = c.evidence_snapshot or []
        d["audit"] = [dict(ts=a.ts.isoformat(), actor=a.actor, action=a.action, details=a.details, hash=a.hash[:16])
                      for a in s.execute(select(db.AuditLog).where(db.AuditLog.object_type == "case", db.AuditLog.object_id == str(c.id)).order_by(db.AuditLog.id)).scalars()]
        d["card"] = state.group_card(c.group_id)
        d["actions"] = ACTIONS
    return d


def _get_case(s: Session, case_id: int) -> db.Case:
    c = s.get(db.Case, case_id)
    if c is None:
        raise HTTPException(404, "Unknown case")
    return c


@router.get("/cases")
def list_cases(status: str | None = None, user: CurrentUser = Depends(current_user), state: AppState = Depends(state_dep), s: Session = Depends(session_dep)):
    q = select(db.Case).order_by(db.Case.updated_at.desc())
    if status:
        q = q.where(db.Case.status == status)
    return dict(cases=[_case_dict(s, c, state) for c in s.execute(q).scalars()])


class CaseIn(BaseModel):
    group_id: int
    title: str | None = Field(default=None, max_length=200)


@router.post("/cases")
def create_case(body: CaseIn, user: CurrentUser = Depends(require("write_case")), state: AppState = Depends(state_dep), s: Session = Depends(session_dep)):
    try:
        c = cs.create_case(s, state, body.group_id, user.username, body.title)
        s.commit()
    except cs.WorkflowError as e:
        raise HTTPException(409, str(e)) from e
    return _case_dict(s, c, state, full=True)


@router.get("/cases/{case_id}")
def get_case(case_id: int, user: CurrentUser = Depends(current_user), state: AppState = Depends(state_dep), s: Session = Depends(session_dep)):
    return _case_dict(s, _get_case(s, case_id), state, full=True)


class DraftIn(BaseModel):
    mode: str = Field("auto", pattern="^(auto|deterministic|llm)$")


@router.post("/cases/{case_id}/draft")
def draft(case_id: int, body: DraftIn, user: CurrentUser = Depends(require("write_case")), state: AppState = Depends(state_dep),
          s: Session = Depends(session_dep), settings: Settings = Depends(settings_dep)):
    c = _get_case(s, case_id)
    provider = resolve_ai(settings)[0] if body.mode != "deterministic" else None
    if body.mode == "llm" and provider is None:
        raise HTTPException(400, "No AI model is available; use deterministic mode or connect a local model in Settings")
    try:
        cs.draft_memo(s, state, c, user.username, provider=provider, mode=body.mode)
        s.commit()
    except cs.WorkflowError as e:
        raise HTTPException(409, str(e)) from e
    return _case_dict(s, c, state, full=True)


class ClaimIn(BaseModel):
    text: str = Field(max_length=2000)
    type: str = Field(pattern="^(observed|calculated|model|inference|hypothesis|recommendation|missing)$")
    evidence: list[str] = Field(default_factory=list, max_length=20)

    @field_validator("evidence")
    @classmethod
    def ids(cls, v: list[str]) -> list[str]:
        for x in v:
            if not re.fullmatch(r"E\d{1,4}", x):
                raise ValueError("evidence ids look like E12")
        return v


class SectionIn(BaseModel):
    key: str = Field(max_length=40)
    heading: str = Field(max_length=120)
    claims: list[ClaimIn] = Field(max_length=30)


class RecommendationIn(BaseModel):
    action: str
    text: str = Field(max_length=2000)
    evidence: list[str] = Field(default_factory=list, max_length=20)


class MemoIn(BaseModel):
    headline: str = Field(max_length=300)
    recommendation: RecommendationIn
    sections: list[SectionIn] = Field(max_length=15)
    missing_information: list[str] = Field(default_factory=list, max_length=30)


@router.put("/cases/{case_id}/memo")
def save_memo(case_id: int, body: MemoIn, user: CurrentUser = Depends(require("write_case")), state: AppState = Depends(state_dep), s: Session = Depends(session_dep)):
    c = _get_case(s, case_id)
    if body.recommendation.action not in ACTIONS:
        raise HTTPException(422, "Unknown action")
    try:
        cs.save_memo(s, c, user.username, body.model_dump())
        s.commit()
    except cs.WorkflowError as e:
        raise HTTPException(409, str(e)) from e
    return _case_dict(s, c, state, full=True)


class SubmitIn(BaseModel):
    override_comment: str | None = Field(default=None, max_length=2000)


@router.post("/cases/{case_id}/submit")
def submit(case_id: int, body: SubmitIn, user: CurrentUser = Depends(require("submit_case")), state: AppState = Depends(state_dep), s: Session = Depends(session_dep)):
    c = _get_case(s, case_id)
    try:
        cs.submit(s, c, user.username, body.override_comment)
        s.commit()
    except cs.WorkflowError as e:
        raise HTTPException(409, str(e)) from e
    return _case_dict(s, c, state, full=True)


class DecisionIn(BaseModel):
    decision: str = Field(pattern="^(approve|return)$")
    comment: str = Field("", max_length=2000)
    action: str | None = None


@router.post("/cases/{case_id}/decision")
def decision(case_id: int, body: DecisionIn, user: CurrentUser = Depends(require("approve_case")), state: AppState = Depends(state_dep), s: Session = Depends(session_dep)):
    c = _get_case(s, case_id)
    try:
        cs.decide(s, c, user.username, body.decision, body.comment, body.action)
        s.commit()
    except cs.WorkflowError as e:
        raise HTTPException(409, str(e)) from e
    return _case_dict(s, c, state, full=True)


@router.get("/cases/{case_id}/export")
def export_case(case_id: int, fmt: str = "html", user: CurrentUser = Depends(current_user), state: AppState = Depends(state_dep), s: Session = Depends(session_dep)):
    c = _get_case(s, case_id)
    if fmt not in ("md", "html"):
        raise HTTPException(400, "fmt must be md or html")
    try:
        body, ctype = cs.export(s, c, state.book.group_name(c.group_id), fmt)
    except cs.WorkflowError as e:
        raise HTTPException(409, str(e)) from e
    record(s, user.username, "case.export", "case", c.id, dict(format=fmt))
    s.commit()
    name = re.sub(r"[^A-Za-z0-9]+", "-", state.book.group_name(c.group_id)).strip("-").lower()
    return Response(body, media_type=f"{ctype}; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="case-{c.id}-{name}.{fmt}"'})


# ------------------------------------------------------------------ copilot
class AskIn(BaseModel):
    question: str = Field(min_length=2, max_length=2000)
    group_id: int | None = None
    case_id: int | None = None


@router.post("/copilot/ask")
def ask(body: AskIn, user: CurrentUser = Depends(current_user), state: AppState = Depends(state_dep), settings: Settings = Depends(settings_dep),
        s: Session = Depends(session_dep)):
    if body.group_id is not None and body.group_id not in state.book.groups.index:
        raise HTTPException(404, "Unknown obligor group")
    res = copilot.answer(state, body.question, dict(group_id=body.group_id, case_id=body.case_id), provider=resolve_ai(settings)[0])
    record(s, user.username, "copilot.ask", "group" if body.group_id else "portfolio", body.group_id or "-",
           dict(question=body.question[:300], mode=res["mode"], verified=res["verification"].get("verified")))
    s.commit()
    return res


# ------------------------------------------------------------------ scenarios
class ScenarioParams(BaseModel):
    ebitda_shock_all: float = Field(0.0, ge=-0.9, le=0.5)
    ebitda_shock: dict[str, float] = Field(default_factory=dict)
    rate_shock_bp: float = Field(0, ge=-500, le=1000)
    spread_shock_bp: float = Field(0, ge=-300, le=2000)
    gdp_shock: float = Field(0.0, ge=-15, le=10)
    lgd_addon: float = Field(0.0, ge=0.0, le=0.5)
    corr_mult: float = Field(1.0, ge=0.5, le=2.5)
    kappa: float = Field(0.6, ge=0.0, le=1.0)
    group_ebitda_shock: dict[int, float] = Field(default_factory=dict, max_length=20)
    drawdown: float = Field(0.5, ge=0.5, le=1.0)
    collateral_shock: float = Field(0.0, ge=0.0, le=0.9)
    fund_nav_shock: float = Field(0.0, ge=0.0, le=0.9)
    fx_shock: float = Field(0.0, ge=-0.5, le=0.5)
    default_groups: list[int] = Field(default_factory=list, max_length=20)
    copula: str = Field("gaussian", pattern="^(gaussian|student_t)$")
    df: float = Field(5.0, ge=3.0, le=50.0)
    seed: int = Field(2026, ge=0, le=2**31 - 1)

    @field_validator("group_ebitda_shock")
    @classmethod
    def groups(cls, v: dict[int, float]) -> dict[int, float]:
        for k, x in v.items():
            if not (-0.95 <= x <= 0.5):
                raise ValueError(f"invalid borrower shock {k}={x}")
        return v

    @field_validator("ebitda_shock")
    @classmethod
    def sectors(cls, v: dict[str, float]) -> dict[str, float]:
        for k, x in v.items():
            if k not in SECTORS or not (-0.9 <= x <= 0.5):
                raise ValueError(f"invalid sector shock {k}={x}")
        return v


class ScenarioIn(BaseModel):
    name: str = Field(min_length=3, max_length=120)
    description: str = Field("", max_length=1000)
    params: ScenarioParams


@router.get("/scenarios")
def list_scenarios(user: CurrentUser = Depends(current_user), s: Session = Depends(session_dep)):
    rows = s.execute(select(db.Scenario).order_by(db.Scenario.builtin.desc(), db.Scenario.id)).scalars().all()
    out = []
    for r in rows:
        last = _last_stress_run(s, r.id)
        out.append(dict(key=r.key, name=r.name, description=r.description, params=r.params, builtin=r.builtin, created_by=r.created_by,
                        last_run=last.run_at.isoformat() if last else None, has_stress_result=last is not None))
    return dict(scenarios=out, sectors=SECTORS)


@router.post("/scenarios")
def create_scenario(body: ScenarioIn, user: CurrentUser = Depends(require("run_scenarios")), s: Session = Depends(session_dep), state: AppState = Depends(state_dep)):
    unknown = [g for g in [*body.params.default_groups, *body.params.group_ebitda_shock] if g not in state.book.groups.index]
    if unknown:
        raise HTTPException(422, f"Unknown obligor group: {unknown[0]}")
    key = re.sub(r"[^a-z0-9]+", "_", body.name.lower()).strip("_")[:40] or "custom"
    base, i = key, 2
    while s.execute(select(db.Scenario).where(db.Scenario.key == key)).scalar_one_or_none():
        key = f"{base}_{i}"
        i += 1
    sc = db.Scenario(key=key, name=body.name, description=body.description, params=body.params.model_dump(), builtin=False, created_by=user.username)
    s.add(sc)
    s.flush()
    record(s, user.username, "scenario.create", "scenario", key, body.params.model_dump())
    s.commit()
    return dict(key=key)


def run_scenario(state: AppState, params: dict, n_sims: int = 20000) -> dict:
    """Run one stored configuration. Baseline and stressed runs use the same seed and number of simulations, so the
    difference between them is the scenario, not sampling noise."""
    cfg = stress.normalise(dict(params, n_sims=n_sims))
    rows = state.asof_rows()
    exp = state.exposures[state.exposures["status"] != "default"]
    lines_s = stress.stressed_lines(state.ledger, cfg)
    exp_s = expo.current_exposures(state.book, lines=lines_s)
    exp_s = exp_s[exp_s["status"] != "default"]
    r = stress.run(rows, state.prod, cfg, exp, exp_s)
    rr = r.pop("rows")
    gids = rr["group_id"].to_numpy()
    base_pd = pd.Series(rr["base_pd"].to_numpy(), index=gids)
    st_pd = pd.Series(rr["stressed_pd"].to_numpy(), index=gids)
    common = dict(n_sims=n_sims, seed=cfg["seed"], copula=cfg["copula"], df=cfg["df"])
    mc_base = simulate(state.book, exp, base_pd, rho=stress.BASE_RHO, kappa=stress.DEFAULTS["kappa"], **common)
    mc_st = simulate(state.book, exp_s, st_pd, rho=min(0.6, stress.BASE_RHO * cfg["corr_mult"]), kappa=cfg["kappa"], lgd_addon=cfg["lgd_addon"], nav_shock=cfg["fund_nav_shock"],
                     forced_defaults=cfg["default_groups"], **common)

    def slim(mc: dict) -> dict:
        keep = ("el", "el_se", "ul", "var_95", "var_99", "var_99_ci", "var_999", "var_999_ci", "es_975", "es_99", "es_99_se", "mean_defaults", "histogram", "exceedance", "convergence")
        return {k: ({m: mc[k][m] for m in keep} if k in ("with_contagion", "without_contagion") else mc[k])
                for k in ("with_contagion", "without_contagion", "contagion_addon", "tail_contributors", "params", "checks")}
    movers = rr.sort_values("delta_el", ascending=False).head(15)
    breaches = rr[rr["new_breach"]].sort_values("ead", ascending=False).head(15)

    def recs(df: pd.DataFrame) -> list[dict]:
        out = []
        for _, x in df.iterrows():
            g = int(x["group_id"])
            out.append(dict(group_id=g, name=state.book.group_name(g), sector=x["sector"], ead=float(x["ead"]), stressed_ead=float(x["stressed_ead"]), base_pd=float(x["base_pd"]),
                            stressed_pd=float(x["stressed_pd"]), base_lev=x["base_lev"], stressed_lev=x["stressed_lev"], base_icr=x["base_icr"],
                            stressed_icr=x["stressed_icr"], base_headroom=x["base_headroom"], stressed_headroom=x["stressed_headroom"],
                            delta_el=float(x["delta_el"])))
        return out
    return dict(params=cfg, stress=r, top_movers=recs(movers), new_breaches=recs(breaches), portfolio_base=slim(mc_base), portfolio_stressed=slim(mc_st),
                exposures=stress.exposure_effects(state.ledger, lines_s, cfg), mark_to_market=stress.mark_to_market(state.book, state.ledger, cfg))


def _data_hash(state: AppState) -> str:
    """Fingerprint of everything a run depends on besides its parameters: model, model inputs and the exposure ledger."""
    ledger = sorted((x["line_id"], x["group_id"] or -1, round(x["ead"], 6), round(x["lgd"], 6)) for x in state.ledger)
    raw = json.dumps([state.model_version, state.info.get("panel_sha256"), ENGINE_VERSION, ledger])
    return hashlib.sha256(raw.encode()).hexdigest()


@router.post("/scenarios/{key}/run")
def run(key: str, user: CurrentUser = Depends(require("run_scenarios")), state: AppState = Depends(state_dep), s: Session = Depends(session_dep)):
    sc = s.execute(select(db.Scenario).where(db.Scenario.key == key)).scalar_one_or_none()
    if sc is None:
        raise HTTPException(404, "Unknown scenario")
    res = run_scenario(state, sc.params)
    from ..analytics.run import _clean
    run_row = db.ScenarioRun(scenario_id=sc.id, run_by=user.username, results=_clean(res), config=_clean(res["params"]), data_hash=_data_hash(state))
    s.add(run_row)
    s.flush()
    record(s, user.username, "scenario.run", "scenario", key, dict(run_id=run_row.id, el_stressed=res["stress"]["summary"]["el_stressed"], data_hash=run_row.data_hash[:16]))
    s.commit()
    return dict(key=key, name=sc.name, description=sc.description, run_id=run_row.id, data_hash=run_row.data_hash, **res)


@router.get("/scenarios/compare")
def compare(keys: str, user: CurrentUser = Depends(current_user), s: Session = Depends(session_dep), state: AppState = Depends(state_dep)):
    """Latest stored run of up to six scenarios, side by side. Nothing is recomputed here."""
    wanted = list(dict.fromkeys(k.strip() for k in keys.split(",") if k.strip()))[:6]
    now = _data_hash(state)
    out = []
    for k in wanted:
        sc = s.execute(select(db.Scenario).where(db.Scenario.key == k)).scalar_one_or_none()
        if sc is None:
            raise HTTPException(404, f"Unknown scenario {k}")
        last = _last_stress_run(s, sc.id)
        if last is None:
            out.append(dict(key=k, name=sc.name, params=sc.params, result=None))
            continue
        r = last.results
        ps, pb = r["portfolio_stressed"], r["portfolio_base"]
        out.append(dict(key=k, name=sc.name, params=last.config or r["params"], run_id=last.id, run_at=last.run_at.isoformat(), run_by=last.run_by, current=last.data_hash == now, result=dict(
            summary=r["stress"]["summary"], base={m: pb["with_contagion"][m] for m in ("el", "el_se", "var_99", "es_99", "es_99_se")},
            stressed={m: ps["with_contagion"][m] for m in ("el", "el_se", "var_99", "var_99_ci", "es_99", "es_99_se", "exceedance", "mean_defaults")},
            contagion_addon=ps["contagion_addon"], exposures=r.get("exposures"), mark_to_market=r.get("mark_to_market"), top_movers=r["top_movers"][:5])))
    return dict(scenarios=out)


def _last_stress_run(s: Session, scenario_id: int) -> db.ScenarioRun | None:
    q = select(db.ScenarioRun).where(db.ScenarioRun.scenario_id == scenario_id).order_by(db.ScenarioRun.id.desc()).limit(20)
    return next((r for r in s.execute(q).scalars() if "stress" in r.results and "exposures" in r.results), None)


@router.get("/scenario-runs/{run_id}")
def scenario_run(run_id: int, user: CurrentUser = Depends(current_user), s: Session = Depends(session_dep), state: AppState = Depends(state_dep)):
    r = s.get(db.ScenarioRun, run_id)
    if r is None:
        raise HTTPException(404, "Unknown run")
    sc = s.get(db.Scenario, r.scenario_id)
    return dict(run_id=r.id, key=sc.key, name=sc.name, run_at=r.run_at.isoformat(), run_by=r.run_by, config=r.config, data_hash=r.data_hash, current=r.data_hash == _data_hash(state), results=r.results)


@router.post("/scenario-runs/{run_id}/reproduce")
def reproduce(run_id: int, user: CurrentUser = Depends(require("run_scenarios")), s: Session = Depends(session_dep), state: AppState = Depends(state_dep)):
    """Re-run a stored configuration and compare the result with what was stored."""
    r = s.get(db.ScenarioRun, run_id)
    if r is None or not r.config or "stress" not in r.results:
        raise HTTPException(404, "No reproducible configuration is stored for this run")
    now = _data_hash(state)
    new = run_scenario(state, r.config, n_sims=int(r.config["n_sims"]))
    checks = []
    for label, path in (("Expected loss (PD × EAD × LGD)", ("stress", "summary", "el_stressed")), ("Simulated expected loss", ("portfolio_stressed", "with_contagion", "el")),
                        ("Simulated 99% loss", ("portfolio_stressed", "with_contagion", "var_99")), ("Simulated 99% expected shortfall", ("portfolio_stressed", "with_contagion", "es_99"))):
        a, b = r.results, new
        for k in path:
            a, b = a[k], b[k]
        checks.append(dict(measure=label, stored=a, rerun=b, difference=b - a))
    same = all(abs(c["difference"]) <= 1e-6 * max(1.0, abs(c["stored"])) for c in checks)
    record(s, user.username, "scenario.reproduce", "scenario_run", run_id, dict(identical=same, same_data=now == r.data_hash))
    s.commit()
    return dict(run_id=run_id, identical=same, same_data=now == r.data_hash, checks=checks)


@router.get("/scenarios/{key}/latest")
def latest(key: str, user: CurrentUser = Depends(current_user), s: Session = Depends(session_dep), state: AppState = Depends(state_dep)):
    sc = s.execute(select(db.Scenario).where(db.Scenario.key == key)).scalar_one_or_none()
    if sc is None:
        raise HTTPException(404, "Unknown scenario")
    last = _last_stress_run(s, sc.id)
    if last is None:
        return dict(key=key, name=sc.name, description=sc.description, params=sc.params, result=None)
    return dict(key=key, name=sc.name, description=sc.description, run_id=last.id, data_hash=last.data_hash, current=last.data_hash == _data_hash(state), run_at=last.run_at.isoformat(),
                run_by=last.run_by, **last.results)
