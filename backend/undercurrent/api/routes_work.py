"""Workflow APIs: cases & memos, copilot, stress scenarios."""

from __future__ import annotations

import re

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import db
from ..ai import copilot
from ..ai.memo import ACTIONS
from ..ai.runtime import resolve as resolve_ai
from ..config import Settings
from ..ingest.taxonomy import SECTORS
from ..services import cases as cs
from ..services import scenarios as scn
from ..services.audit import history, record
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
                      for a in history(s, "case", c.id)]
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
def list_scenarios(user: CurrentUser = Depends(current_user), s: Session = Depends(session_dep), state: AppState = Depends(state_dep)):
    """Every scenario with the state of its last result. Copies made before duplicates were refused are marked, not hidden."""
    rows = s.execute(select(db.Scenario).order_by(db.Scenario.builtin.desc(), db.Scenario.id)).scalars().all()
    now = scn.data_hash(state)
    out, seen = [], {}
    for r in rows:
        last = scn.last_stress_run(s, r.id)
        first = seen.setdefault(scn.settings_key(r.params), r)
        out.append(dict(key=r.key, name=r.name, description=r.description, params=r.params, builtin=r.builtin, created_by=r.created_by,
                        last_run=last.run_at.isoformat() if last else None, last_run_id=last.id if last else None, has_stress_result=last is not None,
                        state=scn.run_state(r, last, now), same_settings_as=dict(key=first.key, name=first.name) if first is not r else None))
    return dict(scenarios=out, sectors=SECTORS)


@router.post("/scenarios")
def create_scenario(body: ScenarioIn, user: CurrentUser = Depends(require("run_scenarios")), s: Session = Depends(session_dep), state: AppState = Depends(state_dep)):
    unknown = [g for g in [*body.params.default_groups, *body.params.group_ebitda_shock] if g not in state.book.groups.index]
    if unknown:
        raise HTTPException(422, f"Unknown obligor group: {unknown[0]}")
    name = " ".join(body.name.split())
    if len(name) < 3:
        raise HTTPException(422, "Give the scenario a name of at least 3 characters")
    taken = next((x for x in s.execute(select(db.Scenario.name)).scalars() if x.casefold() == name.casefold()), None)
    if taken:
        raise HTTPException(409, f"There is already a scenario called “{taken}”. Choose another name.")
    twin = scn.same_settings(s, body.params.model_dump())
    if twin is not None:
        raise HTTPException(409, f"These settings are the same as “{twin.name}”. Open that scenario, or change a setting.")
    key = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:40] or "custom"
    base, i = key, 2
    while s.execute(select(db.Scenario).where(db.Scenario.key == key)).scalar_one_or_none():
        key = f"{base}_{i}"
        i += 1
    sc = db.Scenario(key=key, name=name, description=body.description, params=body.params.model_dump(), builtin=False, created_by=user.username)
    s.add(sc)
    s.flush()
    record(s, user.username, "scenario.create", "scenario", key, body.params.model_dump())
    s.commit()
    return dict(key=key)


@router.post("/scenarios/{key}/run")
def run(key: str, user: CurrentUser = Depends(require("run_scenarios")), state: AppState = Depends(state_dep), s: Session = Depends(session_dep)):
    sc = s.execute(select(db.Scenario).where(db.Scenario.key == key)).scalar_one_or_none()
    if sc is None:
        raise HTTPException(404, "Unknown scenario")
    res = scn.run_scenario(state, sc.params)
    from ..analytics.run import _clean
    run_row = db.ScenarioRun(scenario_id=sc.id, run_by=user.username, results=_clean(res), config=_clean(res["params"]), data_hash=scn.data_hash(state))
    s.add(run_row)
    s.flush()
    record(s, user.username, "scenario.run", "scenario", key, dict(run_id=run_row.id, el_stressed=res["stress"]["summary"]["el_stressed"], data_hash=run_row.data_hash[:16]))
    s.commit()
    return dict(key=key, name=sc.name, description=sc.description, run_id=run_row.id, data_hash=run_row.data_hash, current=True, state="current", run_at=run_row.run_at.isoformat(),
                run_by=run_row.run_by, **res)


@router.get("/scenarios/compare")
def compare(keys: str, user: CurrentUser = Depends(current_user), s: Session = Depends(session_dep), state: AppState = Depends(state_dep)):
    """Latest stored run of up to six scenarios, side by side. Nothing is recomputed here."""
    wanted = list(dict.fromkeys(k.strip() for k in keys.split(",") if k.strip()))[:6]
    try:
        return dict(scenarios=scn.compare(s, state, wanted))
    except KeyError as e:
        raise HTTPException(404, f"Unknown scenario {e.args[0]}") from e


@router.get("/scenario-runs/{run_id}")
def scenario_run(run_id: int, user: CurrentUser = Depends(current_user), s: Session = Depends(session_dep), state: AppState = Depends(state_dep)):
    r = s.get(db.ScenarioRun, run_id)
    if r is None:
        raise HTTPException(404, "Unknown run")
    sc = s.get(db.Scenario, r.scenario_id)
    return dict(run_id=r.id, key=sc.key, name=sc.name, run_at=r.run_at.isoformat(), run_by=r.run_by, config=r.config, data_hash=r.data_hash, current=r.data_hash == scn.data_hash(state), results=r.results)


@router.post("/scenario-runs/{run_id}/reproduce")
def reproduce(run_id: int, user: CurrentUser = Depends(require("run_scenarios")), s: Session = Depends(session_dep), state: AppState = Depends(state_dep)):
    """Re-run a stored configuration and compare the result with what was stored."""
    r = s.get(db.ScenarioRun, run_id)
    if r is None or not r.config or "stress" not in r.results:
        raise HTTPException(404, "No reproducible configuration is stored for this run")
    now = scn.data_hash(state)
    new = scn.run_scenario(state, r.config, n_sims=int(r.config["n_sims"]))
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


@router.post("/scenario-runs/{run_id}/drivers")
def run_drivers(run_id: int, user: CurrentUser = Depends(require("run_scenarios")), s: Session = Depends(session_dep), state: AppState = Depends(state_dep)):
    """What each shock of a stored run does on its own. Worked out once, then kept with the run."""
    r = s.get(db.ScenarioRun, run_id)
    if r is None or not r.config or "stress" not in r.results:
        raise HTTPException(404, "No reproducible configuration is stored for this run")
    if r.results.get("drivers"):
        return dict(run_id=run_id, **r.results["drivers"])
    if r.data_hash != scn.data_hash(state):
        raise HTTPException(409, "The data has changed since this run. Run the scenario again first.")
    from ..analytics.run import _clean
    out = _clean(scn.drivers(state, r.config))
    r.results = dict(r.results, drivers=out)
    s.commit()
    return dict(run_id=run_id, **out)


@router.get("/scenarios/{key}/latest")
def latest(key: str, user: CurrentUser = Depends(current_user), s: Session = Depends(session_dep), state: AppState = Depends(state_dep)):
    sc = s.execute(select(db.Scenario).where(db.Scenario.key == key)).scalar_one_or_none()
    if sc is None:
        raise HTTPException(404, "Unknown scenario")
    last, now = scn.last_stress_run(s, sc.id), scn.data_hash(state)
    if last is None:
        return dict(key=key, name=sc.name, description=sc.description, params=sc.params, result=None, state="never_run")
    return dict(key=key, name=sc.name, description=sc.description, run_id=last.id, data_hash=last.data_hash, current=last.data_hash == now, state=scn.run_state(sc, last, now), run_at=last.run_at.isoformat(),
                run_by=last.run_by, **last.results)
