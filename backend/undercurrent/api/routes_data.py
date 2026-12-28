"""Data, model-governance, audit and admin APIs."""

from __future__ import annotations

import logging
import threading
from collections import Counter

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from .. import db
from ..config import Settings
from ..services import resolution as res_svc
from ..services import uploads as up_svc
from ..services.audit import record, verify_chain
from .deps import CurrentUser, current_user, require, session_dep, settings_dep, state_dep
from .state import AppState

router = APIRouter(prefix="/api")
log = logging.getLogger("undercurrent.api")


@router.get("/data/sources")
def sources(user: CurrentUser = Depends(current_user), s: Session = Depends(session_dep)):
    docs = s.execute(select(db.SourceDocument).order_by(db.SourceDocument.id)).scalars().all()
    return dict(sources=[dict(id=d.id, type=d.source_type, path=d.path, rows=d.rows, sha256=d.sha256, description=d.description,
                              synthetic=d.synthetic, ingested_at=d.ingested_at.isoformat()) for d in docs])


@router.get("/data/quality")
def quality(user: CurrentUser = Depends(current_user), s: Session = Depends(session_dep), state: AppState = Depends(state_dep), limit: int = 300):
    issues = s.execute(select(db.DataIssue).order_by(db.DataIssue.id.desc()).limit(limit)).scalars().all()
    by_type = dict(s.execute(select(db.DataIssue.issue_type, func.count()).group_by(db.DataIssue.issue_type)).all())
    by_status = dict(s.execute(select(db.DataIssue.status, func.count()).group_by(db.DataIssue.status)).all())
    stmt_status = dict(s.execute(select(db.FinancialStatement.quality_status, func.count()).group_by(db.FinancialStatement.quality_status)).all())
    alias = dict(s.execute(select(db.Alias.status, func.count()).group_by(db.Alias.status)).all())
    alias_src = Counter()
    for src, st, n in s.execute(select(db.Alias.source_type, db.Alias.status, func.count()).group_by(db.Alias.source_type, db.Alias.status)).all():
        alias_src[(src.split(":")[0], st)] += n
    er_eval = state.evaluation.get("entity_resolution", {}).get("evaluation", {})
    return dict(issues=[dict(id=i.id, group_id=i.group_id, group_name=state.book.group_name(i.group_id) if i.group_id else None, period=i.period,
                             severity=i.severity, type=i.issue_type, item=i.item, detail=i.detail, status=i.status) for i in issues],
                by_type=by_type, by_status=by_status, statements=stmt_status, aliases=alias,
                aliases_by_source=[dict(source=k[0], status=k[1], n=v) for k, v in sorted(alias_src.items())], entity_resolution_eval=er_eval)


@router.get("/data/resolution")
def resolution_queue(status: str = "pending", user: CurrentUser = Depends(current_user), s: Session = Depends(session_dep),
                     state: AppState = Depends(state_dep), limit: int = Query(200, ge=1, le=1000)):
    out = []
    at_stake: Counter = Counter()
    n_lines: Counter = Counter()
    for x in state.ledger:
        if x["alias_id"] is not None:
            at_stake[x["alias_id"]] += x["ead"]
            n_lines[x["alias_id"]] += 1
    # the largest amounts first, before the list is cut: that is where a wrong link costs most
    rows = sorted(s.execute(select(db.Alias).where(db.Alias.status == status)).scalars().all(), key=lambda a: (-at_stake.get(a.id, 0.0), -a.confidence, a.id))
    for a in rows[:limit]:
        usage = dict(holdings=s.execute(select(func.count()).select_from(db.Holding).where(db.Holding.alias_id == a.id)).scalar(),
                     filings=s.execute(select(func.count()).select_from(db.CollateralClaim).where(db.CollateralClaim.debtor_alias_id == a.id)).scalar(),
                     trade=s.execute(select(func.count()).select_from(db.TradeLink).where((db.TradeLink.supplier_alias_id == a.id) | (db.TradeLink.customer_alias_id == a.id))).scalar())
        out.append(dict(id=a.id, source=a.source_type, raw_name=a.raw_name, country=a.country, confidence=a.confidence, status=a.status,
                        entity_id=a.entity_id, entity_name=state.entity_name(a.entity_id), candidates=a.candidates, usage=usage,
                        reviewed_by=a.reviewed_by, ead=at_stake.get(a.id, 0.0), ledger_lines=n_lines.get(a.id, 0)))
    return dict(rows=out, total=len(rows), ead_at_stake=float(sum(at_stake.get(a.id, 0.0) for a in rows)))


class ResolveIn(BaseModel):
    action: str = Field(pattern="^(confirm|reject)$")
    entity_ref: str | None = Field(default=None, max_length=64)
    note: str = Field("", max_length=1000)


@router.post("/data/resolution/{alias_id}")
def resolve(alias_id: int, body: ResolveIn, user: CurrentUser = Depends(require("resolve_entities")), s: Session = Depends(session_dep),
            state: AppState = Depends(state_dep)):
    try:
        a = res_svc.apply_decision(s, alias_id, body.action, user.username, body.entity_ref, body.note)
        s.commit()
    except res_svc.ResolutionError as e:
        raise HTTPException(409, str(e)) from e
    state.refresh_exposures()
    return dict(id=a.id, status=a.status, entity_id=a.entity_id, entity_name=state.entity_name(a.entity_id),
                note="Exposure, network and queue views updated. Models and signals refresh on the next analytics run.")


@router.get("/data/uploads/template")
def upload_template(user: CurrentUser = Depends(current_user)):
    return Response(up_svc.template_csv(), media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="reporting-package-template.csv"'})


@router.post("/data/uploads")
async def upload(group_id: int = Form(...), period: str = Form(...), unit: str = Form("USD m"), file: UploadFile = File(...),
                 user: CurrentUser = Depends(require("upload")), s: Session = Depends(session_dep), state: AppState = Depends(state_dep),
                 settings: Settings = Depends(settings_dep)):
    data = await file.read(settings.max_upload_mb * 1024 * 1024 + 1)
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(413, f"File exceeds {settings.max_upload_mb} MB")
    try:
        up = up_svc.preview(s, state, group_id, period, unit, file.filename or "upload", data, user.username)
        s.commit()
    except up_svc.UploadError as e:
        raise HTTPException(422, str(e)) from e
    return dict(id=up.id, status=up.status, mapping=up.mapping, issues=up.issues, values=up.values, group_name=state.book.group_name(group_id), period=period)


class CommitIn(BaseModel):
    override: bool = False


@router.post("/data/uploads/{upload_id}/commit")
def commit_upload(upload_id: int, body: CommitIn, user: CurrentUser = Depends(require("upload")), s: Session = Depends(session_dep),
                  state: AppState = Depends(state_dep)):
    up = s.get(db.Upload, upload_id)
    if up is None:
        raise HTTPException(404, "Unknown upload")
    try:
        fs = up_svc.commit(s, up, user.username, body.override)
        s.commit()
    except up_svc.UploadError as e:
        raise HTTPException(409, str(e)) from e
    state.refresh_exposures()
    return dict(id=up.id, status=up.status, statement_id=fs.id, quality_status=fs.quality_status,
                note="Statement stored with provenance. Ratios, PD and signals refresh on the next analytics run.")


@router.get("/data/uploads")
def list_uploads(user: CurrentUser = Depends(current_user), s: Session = Depends(session_dep), state: AppState = Depends(state_dep)):
    rows = s.execute(select(db.Upload).order_by(db.Upload.id.desc()).limit(50)).scalars().all()
    return dict(uploads=[dict(id=u.id, filename=u.filename, group_id=u.group_id, group_name=state.book.group_name(u.group_id) if u.group_id else None,
                              period=u.period, status=u.status, issues=len(u.issues), created_by=u.created_by, created_at=u.created_at.isoformat(),
                              sha256=u.sha256[:12]) for u in rows])


# ------------------------------------------------------------------ models
@router.get("/models")
def models(user: CurrentUser = Depends(current_user), state: AppState = Depends(state_dep), s: Session = Depends(session_dep)):
    runs = s.execute(select(db.ModelRun).order_by(db.ModelRun.id)).scalars().all()
    ev = state.evaluation
    return dict(runs=[dict(name=r.name, version=r.version, role=r.role, created_at=r.created_at.isoformat(), metrics=r.metrics, data_hash=r.data_hash[:16])
                      for r in runs], evaluation=ev.get("pd_model"), anomaly=ev.get("anomaly"), entity_resolution=ev.get("entity_resolution"), alert_backtest=ev.get("alert_backtest"),
                portfolio=dict(params=ev.get("portfolio_baseline", {}).get("params"), contagion_addon=ev.get("portfolio_baseline", {}).get("contagion_addon")),
                generated_at=ev.get("generated_at"), outdated=state.engine_outdated)


# ------------------------------------------------------------------ audit & admin
@router.get("/audit")
def audit(user: CurrentUser = Depends(current_user), s: Session = Depends(session_dep), limit: int = 200):
    rows = s.execute(select(db.AuditLog).order_by(db.AuditLog.id.desc()).limit(min(limit, 1000))).scalars().all()
    return dict(chain=verify_chain(s), entries=[dict(id=a.id, ts=a.ts.isoformat(), actor=a.actor, action=a.action, object_type=a.object_type,
                                                     object_id=a.object_id, details=a.details, hash=a.hash[:16], prev=a.prev_hash[:16]) for a in rows])


@router.post("/admin/reanalyze")
def reanalyze(user: CurrentUser = Depends(require("admin")), state: AppState = Depends(state_dep), settings: Settings = Depends(settings_dep),
              s: Session = Depends(session_dep)):
    if state.analytics_job.get("status") == "running":
        raise HTTPException(409, "Analytics already running")
    record(s, user.username, "analytics.run", "dataset", state.as_of, {})
    s.commit()

    by = user.username
    state.analytics_job = dict(status="running", by=by)  # before the thread starts, so a second request or a status check sees it

    def job():
        from ..analytics.run import run_analytics
        try:
            rep = run_analytics(settings)
            with db.session_scope() as ss:
                ss.merge(db.SchemaInfo(key="analytics_stale", value="false"))
            state.invalidate()
            from ..services.scenarios import reference_run
            rep["reference_stress_run"] = reference_run(settings)
            state.analytics_job = dict(status="done", report=rep)
        except Exception as exc:  # noqa: BLE001 - the job must report failure; details go to the log, not to the client
            log.exception("Analytics run failed")
            state.analytics_job = dict(status="failed", error=f"{type(exc).__name__}. See the server log for details.")
    threading.Thread(target=job, daemon=True).start()
    return dict(status="started")


@router.get("/admin/reanalyze")
def reanalyze_status(user: CurrentUser = Depends(current_user), state: AppState = Depends(state_dep)):
    return state.analytics_job
