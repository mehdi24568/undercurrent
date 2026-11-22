"""Analyst review of entity-resolution decisions; propagates the decision to every linked record."""

from __future__ import annotations

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from .. import db
from .audit import record


class ResolutionError(ValueError):
    pass


def _group_of(s: Session, entity_id: int | None) -> int | None:
    if entity_id is None:
        return None
    e = s.get(db.Entity, entity_id)
    return e.group_id if e else None


def apply_decision(s: Session, alias_id: int, action: str, user: str, entity_ref: str | None = None) -> db.Alias:
    a = s.get(db.Alias, alias_id)
    if a is None:
        raise ResolutionError("Unknown alias")
    before = dict(entity_id=a.entity_id, status=a.status)
    if action == "confirm":
        target = None
        if entity_ref:
            target = s.execute(select(db.Entity).where(db.Entity.ref == entity_ref)).scalar_one_or_none()
            if target is None:
                raise ResolutionError("Unknown entity reference")
        elif a.entity_id is not None:
            target = s.get(db.Entity, a.entity_id)
        if target is None:
            raise ResolutionError("Choose the entity to link")
        a.entity_id = target.id
        a.status = "confirmed"
        a.confidence = 1.0
        a.method = "manual"
    elif action == "reject":
        a.entity_id = None
        a.status = "rejected"
    else:
        raise ResolutionError("action must be confirm or reject")
    a.reviewed_by = user
    a.reviewed_at = db.utcnow()
    gid = _group_of(s, a.entity_id)
    s.execute(update(db.Holding).where(db.Holding.alias_id == a.id).values(borrower_entity_id=a.entity_id, group_id=gid))
    s.execute(update(db.CollateralClaim).where(db.CollateralClaim.debtor_alias_id == a.id).values(debtor_entity_id=a.entity_id, group_id=gid))
    s.execute(update(db.TradeLink).where(db.TradeLink.supplier_alias_id == a.id).values(supplier_group_id=gid))
    s.execute(update(db.TradeLink).where(db.TradeLink.customer_alias_id == a.id).values(customer_group_id=gid))
    s.execute(update(db.Facility).where(db.Facility.borrower_alias_id == a.id).values(borrower_entity_id=a.entity_id, group_id=gid))
    s.execute(update(db.CreditEvent).where(db.CreditEvent.alias_id == a.id).values(group_id=gid))
    s.merge(db.SchemaInfo(key="analytics_stale", value="true"))
    record(s, user, f"resolution.{action}", "alias", a.id, dict(raw_name=a.raw_name, source=a.source_type, before=before,
                                                                after=dict(entity_id=a.entity_id, status=a.status)))
    return a
