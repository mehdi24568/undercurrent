"""Platform APIs: AI settings and local-model connection, structured imports, source registry, storage, diagnostics."""

from __future__ import annotations

import os
import platform
import sys
import threading
import time

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import __version__, db
from ..ai import ollama as ol
from ..ai import runtime
from ..config import Settings
from ..security import allowed
from ..services import importer as imp
from ..services import sources as src_svc
from ..services import storage
from ..services.audit import record
from .deps import CurrentUser, current_user, require, session_dep, settings_dep, state_dep
from .state import AppState

router = APIRouter(prefix="/api")


# ------------------------------------------------------------------ AI settings (local model)
class AISettingIn(BaseModel):
    provider: str = Field(pattern="^(none|ollama)$")
    ollama_url: str = Field(ol.DEFAULT_URL, max_length=200)
    ollama_model: str = Field("", max_length=120)


@router.get("/settings/ai")
def get_ai(user: CurrentUser = Depends(current_user), settings: Settings = Depends(settings_dep), refresh: bool = False):
    cfg = runtime.effective_config(settings)
    _p, status = runtime.resolve(settings, refresh=refresh)
    det = runtime.ollama_status(cfg["ollama_url"], cfg["ollama_model"], settings.allow_remote_ai, refresh=refresh)
    return dict(config=cfg, status=status, ollama=det, can_edit=user.role == "admin",
                env_provider=settings.ai_provider, allow_remote=settings.allow_remote_ai,
                principles=["AI is optional: every workflow works without it.",
                            "Local models run on this machine through Ollama; evidence is not sent elsewhere.",
                            "The model drafts and explains; deterministic services calculate and verify every number.",
                            "The model has read-only tools and cannot change records or make decisions."])


@router.put("/settings/ai")
def put_ai(body: AISettingIn, user: CurrentUser = Depends(require("manage_settings")), settings: Settings = Depends(settings_dep),
           s: Session = Depends(session_dep)):
    if body.provider == "ollama":
        if not settings.allow_remote_ai and not ol.is_local(body.ollama_url):
            raise HTTPException(422, "Only a local Ollama address is allowed (localhost / 127.0.0.1)")
        if not body.ollama_model:
            raise HTTPException(422, "Choose a model")
    row = s.get(db.AppSetting, "ai") or db.AppSetting(key="ai")
    row.value = body.model_dump()
    row.updated_by = user.username
    row.updated_at = db.utcnow()
    s.merge(row)
    record(s, user.username, "settings.ai", "setting", "ai", body.model_dump())
    s.commit()
    _p, status = runtime.resolve(settings, refresh=True)
    return dict(saved=True, status=status)


class AITestIn(BaseModel):
    ollama_url: str = Field(ol.DEFAULT_URL, max_length=200)
    ollama_model: str = Field(min_length=1, max_length=120)


@router.post("/ai/test")
def ai_test(body: AITestIn, user: CurrentUser = Depends(require("manage_settings")), settings: Settings = Depends(settings_dep)):
    """Connection and capability test: detect the service, check the model, and run one structured-output call."""
    st = runtime.ollama_status(body.ollama_url, body.ollama_model, settings.allow_remote_ai, refresh=True)
    out = dict(status=st, chat=None)
    if st["running"] and st["selected_available"]:
        t0 = time.time()
        try:
            prov = ol.OllamaProvider(body.ollama_url, body.ollama_model, timeout=settings.ollama_timeout_seconds, allow_remote=settings.allow_remote_ai)
            data, meta = prov.generate_json("Reply with a JSON object only.", "Return {\"ok\": true, \"answer\": 42}.",
                                            {"type": "object", "properties": {"ok": {"type": "boolean"}, "answer": {"type": "integer"}},
                                             "required": ["ok", "answer"]})
            out["chat"] = dict(ok=bool(data.get("ok")) and data.get("answer") == 42, response=data, seconds=round(time.time() - t0, 1),
                               meta=meta)
        except Exception as exc:  # noqa: BLE001
            out["chat"] = dict(ok=False, error=str(exc), seconds=round(time.time() - t0, 1))
    return out


# ------------------------------------------------------------------ structured imports
@router.get("/data/imports/kinds")
def import_kinds(user: CurrentUser = Depends(current_user)):
    return dict(kinds={k: dict(label=v["label"], required=v["required"], optional=v["optional"], example=v["example"]) for k, v in imp.KINDS.items()},
                max_rows=imp.MAX_ROWS)


@router.post("/data/imports/{kind}")
async def import_preview(kind: str, file: UploadFile = File(...), user: CurrentUser = Depends(require("import")), s: Session = Depends(session_dep),
                         state: AppState = Depends(state_dep), settings: Settings = Depends(settings_dep)):
    data = await file.read(settings.max_upload_mb * 1024 * 1024 + 1)
    if len(data) > settings.max_upload_mb * 1024 * 1024:
        raise HTTPException(413, f"File exceeds {settings.max_upload_mb} MB")
    try:
        up = imp.preview(s, state, kind, file.filename or "import.csv", data, user.username)
        s.commit()
    except imp.ImportError_ as e:
        raise HTTPException(422, str(e)) from e
    return dict(id=up.id, kind=kind, status=up.status, counts=up.values.get("counts"), rows=up.issues[:500])


class ImportCommitIn(BaseModel):
    include_warnings: bool = True


@router.post("/data/imports/{upload_id}/commit")
def import_commit(upload_id: int, body: ImportCommitIn, user: CurrentUser = Depends(require("import")), s: Session = Depends(session_dep),
                  state: AppState = Depends(state_dep)):
    up = s.get(db.Upload, upload_id)
    if up is None:
        raise HTTPException(404, "Unknown import")
    try:
        res = imp.commit(s, up, user.username, body.include_warnings)
        s.commit()
    except imp.ImportError_ as e:
        raise HTTPException(409, str(e)) from e
    if (up.values or {}).get("kind") == "trade_dependencies":
        state.refresh_exposures()
    return res


# ------------------------------------------------------------------ sources & connectors
@router.get("/data/registry")
def source_registry(user: CurrentUser = Depends(current_user), s: Session = Depends(session_dep), state: AppState = Depends(state_dep)):
    return src_svc.registry(s, state)


# ------------------------------------------------------------------ storage
@router.post("/admin/backup")
def backup(user: CurrentUser = Depends(require("admin")), settings: Settings = Depends(settings_dep), s: Session = Depends(session_dep)):
    try:
        b = storage.create_backup(settings)
    except RuntimeError as e:
        raise HTTPException(409, str(e)) from e
    record(s, user.username, "storage.backup", "backup", b["name"], dict(bytes=b["bytes"]))
    s.commit()
    return b


@router.get("/admin/backups")
def backups(user: CurrentUser = Depends(require("admin")), settings: Settings = Depends(settings_dep)):
    return dict(backups=storage.list_backups(settings), directory=str(storage.backup_dir(settings)))


@router.get("/admin/backups/{name}")
def download_backup(name: str, user: CurrentUser = Depends(require("admin")), settings: Settings = Depends(settings_dep)):
    if not storage.NAME_RX.match(name) or not (storage.backup_dir(settings) / name).exists():
        raise HTTPException(404, "Unknown backup")
    return FileResponse(storage.backup_dir(settings) / name, media_type="application/zip", filename=name)


class RestoreIn(BaseModel):
    name: str = Field(max_length=80)


@router.post("/admin/restore")
def restore(body: RestoreIn, user: CurrentUser = Depends(require("admin")), settings: Settings = Depends(settings_dep), s: Session = Depends(session_dep)):
    try:
        res = storage.stage_restore(settings, body.name)
    except (ValueError, FileNotFoundError) as e:
        raise HTTPException(422, str(e)) from e
    record(s, user.username, "storage.restore_staged", "backup", body.name, {})
    s.commit()
    return res


class ResetIn(BaseModel):
    mode: str = Field("workflow", pattern="^(workflow|full)$")


@router.post("/admin/demo-reset")
def demo_reset(body: ResetIn, user: CurrentUser = Depends(require("admin")), state: AppState = Depends(state_dep),
               settings: Settings = Depends(settings_dep), s: Session = Depends(session_dep)):
    if state.analytics_job.get("status") == "running":
        raise HTTPException(409, "A rebuild is already running")
    if body.mode == "workflow":
        counts = storage.reset_workflow(s, user.username)
        s.commit()
        state.refresh_exposures()
        state.invalidate()
        return dict(mode="workflow", cleared=counts)
    s.close()

    def job():
        from ..bootstrap import bootstrap
        state.analytics_job = dict(status="running", kind="rebuild", by=user.username, started=time.time())
        try:
            time.sleep(1.0)
            rep = bootstrap(settings, regenerate=not (settings.raw_dir / "MANIFEST.json").exists())
            state.invalidate()
            state.analytics_job = dict(status="done", kind="rebuild", report=dict(seconds=rep.get("seconds")))
        except Exception as exc:  # noqa: BLE001
            state.analytics_job = dict(status="failed", kind="rebuild", error=str(exc))
    threading.Thread(target=job, daemon=True).start()
    return dict(mode="full", status="started", note="Rebuilding the demo dataset and models; this takes one to two minutes.")


@router.get("/admin/job")
def job_status():
    """Public on purpose: during a full rebuild the user table is recreated, so this must not need a login."""
    from .state import _state
    return (_state.analytics_job if _state is not None else dict(status="idle"))


# ------------------------------------------------------------------ diagnostics
@router.get("/admin/diagnostics")
def diagnostics(user: CurrentUser = Depends(current_user), state: AppState = Depends(state_dep), settings: Settings = Depends(settings_dep),
                s: Session = Depends(session_dep)):
    info = dict(s.execute(select(db.SchemaInfo.key, db.SchemaInfo.value)).all())
    url = settings.resolved_database_url
    dbp = storage._sqlite_path(settings)
    _p, ai = runtime.resolve(settings)
    # File locations name the operating-system user, so only an administrator sees them.
    where = dict(database_file=str(dbp) if dbp else None, data_dir=str(settings.data_dir), artifact_dir=str(settings.artifact_dir),
                 log_file=os.environ.get("UC_LOG_FILE")) if allowed(user.role, "admin") else {}
    return dict(version=__version__, python=sys.version.split()[0], platform=platform.platform(), frozen=bool(getattr(sys, "frozen", False)),
                desktop=bool(settings.desktop_token), database="sqlite" if url.startswith("sqlite") else "postgresql",
                database_bytes=dbp.stat().st_size if dbp and dbp.exists() else None,
                schema_version=info.get("schema_version"), last_migration=info.get("last_migration"), knowledge_date=state.book.knowledge_date,
                as_of=state.as_of, analytics_at=info.get("analytics_at"), analytics_stale=info.get("analytics_stale") == "true",
                model_version=state.model_version, generator_version=info.get("generator_version"), seed=info.get("seed"), ai=ai,
                job=state.analytics_job, **where)


@router.get("/admin/logs")
def logs(user: CurrentUser = Depends(require("admin")), lines: int = 400):
    path = os.environ.get("UC_LOG_FILE")
    if not path or not os.path.exists(path):
        return Response("No log file is configured (logs go to the console).", media_type="text/plain")
    with open(path, encoding="utf-8", errors="replace") as f:
        tail = f.readlines()[-min(max(lines, 10), 5000):]
    return Response("".join(tail), media_type="text/plain; charset=utf-8")
