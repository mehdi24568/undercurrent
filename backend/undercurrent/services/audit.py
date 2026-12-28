"""Append-only, hash-chained audit log: each entry commits to the previous entry's hash."""

from __future__ import annotations

import hashlib
import json

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import db

GENESIS = "0" * 64


def _digest(prev: str, ts: str, actor: str, action: str, object_type: str, object_id: str, details: dict) -> str:
    payload = json.dumps(dict(prev=prev, ts=ts, actor=actor, action=action, object_type=object_type, object_id=object_id,
                              details=details), sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(payload.encode()).hexdigest()


def record(session: Session, actor: str, action: str, object_type: str, object_id: str | int, details: dict | None = None) -> db.AuditLog:
    last = session.execute(select(db.AuditLog).order_by(db.AuditLog.id.desc()).limit(1)).scalar_one_or_none()
    prev = last.hash if last else GENESIS
    ts = db.utcnow()
    details = details or {}
    h = _digest(prev, ts.isoformat(), actor, action, object_type, str(object_id), details)
    entry = db.AuditLog(ts=ts, actor=actor, action=action, object_type=object_type, object_id=str(object_id), details=details,
                        prev_hash=prev, hash=h)
    session.add(entry)
    session.flush()
    return entry


def verify_chain(session: Session) -> dict:
    prev = GENESIS
    n = 0
    for e in session.execute(select(db.AuditLog).order_by(db.AuditLog.id)).scalars():
        ts = e.ts.isoformat() if e.ts.tzinfo else e.ts.replace(tzinfo=db.UTC).isoformat()
        expected = _digest(prev, ts, e.actor, e.action, e.object_type, e.object_id, e.details or {})
        if e.prev_hash != prev or e.hash != expected:
            return dict(ok=False, entries=n, broken_at=e.id)
        prev = e.hash
        n += 1
    return dict(ok=True, entries=n, head=prev)


OPENING = {"case": "case.create", "investigation": "investigation.open"}


def history(s: Session, object_type: str, object_id: int) -> list[db.AuditLog]:
    """Audit entries of one case or investigation, oldest first.

    After a reset of the demo a database may give a number out again, while the audit log keeps the entries of the deleted
    record. Only entries from the record's own opening onwards belong to it.
    """
    rows = s.execute(select(db.AuditLog).where(db.AuditLog.object_type == object_type, db.AuditLog.object_id == str(object_id)).order_by(db.AuditLog.id)).scalars().all()
    start = max((i for i, a in enumerate(rows) if a.action == OPENING[object_type]), default=0)
    return list(rows[start:])
