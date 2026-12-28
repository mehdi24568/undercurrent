"""Local storage operations: backup, staged restore, demo reset.

Backups are zip files with a consistent SQLite snapshot (SQLite's online backup API) plus the model
artifacts needed to serve it. A restore is *staged* and applied at the next start, before the
database is opened, so an open file is never replaced underneath the running service.
"""

from __future__ import annotations

import json
import re
import shutil
import sqlite3
import zipfile
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from .. import __version__, db
from ..config import Settings
from .audit import record

NAME_RX = re.compile(r"^undercurrent-backup-\d{8}-\d{6}\.zip$")


def _sqlite_path(settings: Settings) -> Path | None:
    url = settings.resolved_database_url
    return Path(url.replace("sqlite:///", "", 1)) if url.startswith("sqlite:///") else None


def backup_dir(settings: Settings) -> Path:
    d = settings.data_dir / "backups"
    d.mkdir(parents=True, exist_ok=True)
    return d


def create_backup(settings: Settings) -> dict:
    src = _sqlite_path(settings)
    if src is None or not src.exists():
        raise RuntimeError("Backups are supported for the local SQLite database only")
    ts = datetime.now(UTC).strftime("%Y%m%d-%H%M%S")
    out = backup_dir(settings) / f"undercurrent-backup-{ts}.zip"
    tmp = out.with_suffix(".db.tmp")
    a, b = sqlite3.connect(src), sqlite3.connect(tmp)
    try:
        a.backup(b)
    finally:
        b.close()
        a.close()
    with zipfile.ZipFile(out, "w", compression=zipfile.ZIP_DEFLATED) as z:
        z.write(tmp, "undercurrent.db")
        art = settings.artifact_dir
        for p in sorted(art.glob("*")):
            if p.is_file() and p.suffix in (".pkl", ".json", ".joblib"):
                z.write(p, f"artifacts/{p.name}")
        z.writestr("BACKUP.json", json.dumps(dict(version=__version__, created_at=ts, schema_version=db.SCHEMA_VERSION)))
    tmp.unlink(missing_ok=True)
    return dict(name=out.name, bytes=out.stat().st_size, created_at=ts)


def list_backups(settings: Settings) -> list[dict]:
    return [dict(name=p.name, bytes=p.stat().st_size, modified=datetime.fromtimestamp(p.stat().st_mtime, UTC).isoformat())
            for p in sorted(backup_dir(settings).glob("undercurrent-backup-*.zip"), reverse=True)]


def stage_restore(settings: Settings, name: str) -> dict:
    if not NAME_RX.match(name):
        raise ValueError("Invalid backup name")
    src = backup_dir(settings) / name
    if not src.exists():
        raise FileNotFoundError(name)
    with zipfile.ZipFile(src) as z:
        names = set(z.namelist())
        if "undercurrent.db" not in names or "BACKUP.json" not in names:
            raise ValueError("Not an Undercurrent backup")
        for n in names:  # zip-slip guard
            if n.startswith("/") or ".." in Path(n).parts:
                raise ValueError("Unsafe path in backup")
        stage = settings.data_dir / "restore_pending"
        if stage.exists():
            shutil.rmtree(stage)
        stage.mkdir(parents=True)
        z.extractall(stage)
    return dict(staged=name, note="Restart the application to apply the restore.")


def apply_pending_restore(settings: Settings) -> str | None:
    """Called at startup before the database is opened."""
    stage = settings.data_dir / "restore_pending"
    if not (stage / "undercurrent.db").exists():
        return None
    dst = _sqlite_path(settings)
    if dst is None:
        return None
    for suffix in ("-wal", "-shm"):
        Path(str(dst) + suffix).unlink(missing_ok=True)
    shutil.copy2(stage / "undercurrent.db", dst)
    art = stage / "artifacts"
    if art.exists():
        settings.artifact_dir.mkdir(parents=True, exist_ok=True)
        for p in art.iterdir():
            shutil.copy2(p, settings.artifact_dir / p.name)
    meta = (stage / "BACKUP.json").read_text(encoding="utf-8") if (stage / "BACKUP.json").exists() else "{}"
    shutil.rmtree(stage, ignore_errors=True)
    return meta


def reset_workflow(s: Session, user: str) -> dict:
    """Return the demo to its initial workflow state without rebuilding data or models."""
    counts = {}
    added, restored = [], 0
    for fs in s.execute(select(db.FinancialStatement).where(db.FinancialStatement.upload_id.is_not(None))).scalars():
        mapping = fs.mapping or {}
        original = next((v for v in mapping.get("restatements", []) if v.get("upload_id") is None), None)
        if original is None and mapping.get("restated_from"):  # restated before versions were kept with their dates
            original = dict(values=mapping["restated_from"], received_date=fs.received_date, quality_status="ok", mapping={})
        if original is None:
            added.append(fs.id)
            continue
        fs.values, fs.received_date, fs.quality_status, fs.mapping, fs.upload_id = original["values"], original["received_date"], original["quality_status"], original.get("mapping") or {}, None
        restored += 1
    s.flush()
    if added:
        s.execute(delete(db.FinancialStatement).where(db.FinancialStatement.id.in_(added)))
    counts["uploaded_statements"], counts["restated_statements_restored"] = len(added), restored
    imported_docs = s.execute(select(db.SourceDocument.id).where(db.SourceDocument.source_type.like("import:%"))).scalars().all()
    if imported_docs:
        s.execute(delete(db.TradeLink).where(db.TradeLink.source_document_id.in_(imported_docs)))
    for t in db.WORK_TABLES:
        model = next(m for m in db.Base.registry.mappers if m.class_.__tablename__ == t).class_
        counts[t] = s.execute(delete(model)).rowcount
    # user scenarios and their runs; the built-in definitions stay
    own = s.execute(select(db.Scenario.id).where(db.Scenario.builtin.is_(False))).scalars().all()
    counts["scenario_run"] = s.execute(delete(db.ScenarioRun).where((db.ScenarioRun.run_by != "system") | db.ScenarioRun.scenario_id.in_(own))).rowcount
    counts["scenario"] = s.execute(delete(db.Scenario).where(db.Scenario.id.in_(own))).rowcount
    if imported_docs:
        s.execute(delete(db.SourceDocument).where(db.SourceDocument.id.in_(imported_docs)))
    # restore every name to its state before the first analyst decision
    from .resolution import propagate
    reverted = 0
    first: dict[int, dict] = {}
    for d in s.execute(select(db.AliasDecision).order_by(db.AliasDecision.id)).scalars():
        first.setdefault(d.alias_id, d.before)
    for a in s.execute(select(db.Alias).where(db.Alias.reviewed_by.is_not(None) | db.Alias.id.in_(list(first)))).scalars().all():
        b = first.get(a.id)
        if b is None:  # decided before decisions were stored individually: fall back to the matcher's proposal
            top = (a.candidates or [{}])[0]
            ent = s.execute(select(db.Entity.id).where(db.Entity.ref == top.get("ref"))).scalar_one_or_none() if top else None
            b = dict(entity_id=ent, status="pending", confidence=float(top.get("p", a.confidence)), method="model")
        a.entity_id, a.status, a.confidence, a.method, a.reviewed_by, a.reviewed_at = b["entity_id"], b["status"], b["confidence"], b["method"], None, None
        propagate(s, a)
        reverted += 1
    s.execute(delete(db.AliasDecision))
    counts["entity_decisions_reverted"] = reverted
    s.execute(delete(db.ValueAssumption))
    from .value import seed_assumptions
    seed_assumptions(s)
    s.merge(db.SchemaInfo(key="analytics_stale", value="false"))
    record(s, user, "demo.reset", "dataset", "workflow", counts)
    return counts
