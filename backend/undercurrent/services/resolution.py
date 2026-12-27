"""Analyst review of entity resolution: link, reject, undo, merge and unmerge.

* A **name decision** links one raw name (an alias) to a registered entity, or rejects the link. The decision is
  propagated to every record that used the name, stored with its before and after state, and can be undone.
* A **group merge** says that two obligor groups are one party. It is an overlay applied when the book is loaded: no
  source record is rewritten, so reversing a merge restores the earlier figures exactly.

Both need a named user and end up in the audit log. Nothing is merged automatically.
"""

from __future__ import annotations

from collections import defaultdict

import pandas as pd
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from .. import db
from ..entities.resolution import find_duplicates
from .audit import record

LINKED = ("auto", "confirmed")


class ResolutionError(ValueError):
    pass


def _group_of(s: Session, entity_id: int | None) -> int | None:
    if entity_id is None:
        return None
    e = s.get(db.Entity, entity_id)
    return e.group_id if e else None


def _snapshot(a: db.Alias) -> dict:
    return dict(entity_id=a.entity_id, status=a.status, confidence=a.confidence, method=a.method, reviewed_by=a.reviewed_by,
                reviewed_at=a.reviewed_at.isoformat() if a.reviewed_at else None)


def propagate(s: Session, a: db.Alias) -> dict[str, int]:
    """Point every record booked under this name at the linked entity (or at nothing). Returns records touched."""
    eid = a.entity_id if a.status in LINKED else None
    gid = _group_of(s, eid)
    n = {}
    for label, table, col, values in (
        ("fund positions", db.Holding, db.Holding.alias_id, dict(borrower_entity_id=eid, group_id=gid)),
        ("registry filings", db.CollateralClaim, db.CollateralClaim.debtor_alias_id, dict(debtor_entity_id=eid, group_id=gid)),
        ("supplier links", db.TradeLink, db.TradeLink.supplier_alias_id, dict(supplier_group_id=gid)),
        ("customer links", db.TradeLink, db.TradeLink.customer_alias_id, dict(customer_group_id=gid)),
        ("facilities", db.Facility, db.Facility.borrower_alias_id, dict(borrower_entity_id=eid, group_id=gid)),
        ("credit events", db.CreditEvent, db.CreditEvent.alias_id, dict(group_id=gid)),
        ("instruments", db.Instrument, db.Instrument.issuer_alias_id, dict(issuer_entity_id=eid, group_id=gid)),
        ("tokenised pool positions", db.PoolConstituent, db.PoolConstituent.alias_id, dict(borrower_entity_id=eid, group_id=gid)),
        ("guarantees", db.Guarantee, db.Guarantee.guarantor_alias_id, dict(guarantor_entity_id=eid)),
    ):
        c = s.execute(update(table).where(col == a.id).values(**values)).rowcount
        if c:
            n[label] = int(c)
    return n


def apply_decision(s: Session, alias_id: int, action: str, user: str, entity_ref: str | None = None, note: str = "") -> db.Alias:
    a = s.get(db.Alias, alias_id)
    if a is None:
        raise ResolutionError("Unknown alias")
    before = _snapshot(a)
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
        # the matcher's own probability stays in ``candidates``; a manual decision is recorded as such, not as "100% sure"
        a.entity_id, a.status, a.confidence, a.method = target.id, "confirmed", 1.0, "manual"
    elif action == "reject":
        a.entity_id, a.status = None, "rejected"
    else:
        raise ResolutionError("action must be confirm or reject")
    a.reviewed_by, a.reviewed_at = user, db.utcnow()
    touched = propagate(s, a)
    s.add(db.AliasDecision(alias_id=a.id, action=action, before=before, after=_snapshot(a), note=(note or "")[:1000], decided_by=user))
    s.merge(db.SchemaInfo(key="analytics_stale", value="true"))
    record(s, user, f"resolution.{action}", "alias", a.id, dict(raw_name=a.raw_name, source=a.source_type, before=dict(entity_id=before["entity_id"], status=before["status"]),
                                                                after=dict(entity_id=a.entity_id, status=a.status), records=touched, note=(note or "")[:300]))
    return a


def undo_decision(s: Session, alias_id: int, user: str, note: str = "") -> db.Alias:
    """Reverse the latest decision that is still in force and restore the state before it."""
    a = s.get(db.Alias, alias_id)
    if a is None:
        raise ResolutionError("Unknown alias")
    last = s.execute(select(db.AliasDecision).where(db.AliasDecision.alias_id == alias_id, db.AliasDecision.undone.is_(False), db.AliasDecision.action != "undo")
                     .order_by(db.AliasDecision.id.desc()).limit(1)).scalar_one_or_none()
    if last is None:
        raise ResolutionError("There is no decision to undo for this name")
    before, b = _snapshot(a), last.before
    a.entity_id, a.status, a.confidence, a.method, a.reviewed_by = b["entity_id"], b["status"], b["confidence"], b["method"], b["reviewed_by"]
    a.reviewed_at = pd.Timestamp(b["reviewed_at"]).to_pydatetime() if b.get("reviewed_at") else None
    last.undone = True
    touched = propagate(s, a)
    s.add(db.AliasDecision(alias_id=a.id, action="undo", before=before, after=_snapshot(a), note=(note or "")[:1000], decided_by=user))
    s.merge(db.SchemaInfo(key="analytics_stale", value="true"))
    record(s, user, "resolution.undo", "alias", a.id, dict(raw_name=a.raw_name, reversed_decision=last.id, restored=dict(entity_id=a.entity_id, status=a.status), records=touched))
    return a


def decisions(s: Session, limit: int = 100) -> list[dict]:
    rows = s.execute(select(db.AliasDecision, db.Alias).join(db.Alias, db.Alias.id == db.AliasDecision.alias_id).order_by(db.AliasDecision.id.desc()).limit(limit)).all()
    return [dict(id=d.id, alias_id=a.id, raw_name=a.raw_name, source=a.source_type, action=d.action, before=d.before, after=d.after, note=d.note, decided_by=d.decided_by,
                 decided_at=d.decided_at.isoformat(), undone=d.undone, can_undo=d.action != "undo" and not d.undone) for d, a in rows]


# ------------------------------------------------------------------ identity
def identity(s: Session, state, gid: int) -> dict:
    ents = state.book.entities[state.book.entities["group_id"] == gid]
    ids = [int(i) for i in ents.index]
    ident: dict[int, list[dict]] = {i: [] for i in ids}
    for x in s.execute(select(db.EntityIdentifier).where(db.EntityIdentifier.entity_id.in_(ids)).order_by(db.EntityIdentifier.id)).scalars():
        ident[x.entity_id].append(dict(scheme=x.scheme, value=x.value, valid_from=x.valid_from, valid_to=x.valid_to, source_document_id=x.source_document_id))
    names: dict[int, list[dict]] = {i: [] for i in ids}
    for a in s.execute(select(db.Alias).where(db.Alias.entity_id.in_(ids)).order_by(db.Alias.source_type, db.Alias.raw_name)).scalars():
        names[a.entity_id].append(dict(alias_id=a.id, raw_name=a.raw_name, source=a.source_type, status=a.status, method=a.method, confidence=a.confidence, reviewed_by=a.reviewed_by))
    refs = set(ents["ref"])
    waiting: dict[int, float] = {}
    for x in state.ledger:
        if x["alias_id"] is not None and x["group_id"] is None and x["counted"]:
            waiting[x["alias_id"]] = waiting.get(x["alias_id"], 0.0) + x["ead"]
    pending = []
    for a in s.execute(select(db.Alias).where(db.Alias.status == "pending").order_by(db.Alias.id)).scalars():
        best = (a.candidates or [{}])[0]
        if best.get("ref") in refs:
            pending.append(dict(alias_id=a.id, raw_name=a.raw_name, source=a.source_type, candidate=best["name"], probability=best["p"], ead=waiting.get(a.id, 0.0)))
    rows = [dict(entity_id=int(i), ref=e["ref"], name=e["name"], legal_form=e["legal_form"], kind=e["kind"], country=e["country"], city=e["city"],
                 parent_id=int(e["parent_id"]) if pd.notna(e["parent_id"]) else None, ownership_pct=float(e["ownership_pct"]) if pd.notna(e["ownership_pct"]) else None,
                 identifiers=ident[int(i)], names=names[int(i)]) for i, e in ents.iterrows()]
    return dict(group_id=gid, name=state.book.group_name(gid), entities=rows, pending=pending, merged_from=[m for m in merges(s) if m["survivor_group_id"] == gid and m["status"] == "active"],
                note="Identifiers and ownership come from the registry extract. Names come from each source as written; the match behind each one can be reviewed and undone.")


# ------------------------------------------------------------------ groups
def _raw_groups(s: Session) -> dict[int, str]:
    return dict(s.execute(select(db.ObligorGroup.id, db.ObligorGroup.name)).all())


def merge_preview(state, survivor: int, merged: int) -> dict:
    """What a merge would do to the reported exposure, before anything is stored."""
    def side(g: int) -> dict:
        e = state.exposures.loc[g] if g in state.exposures.index else None
        return dict(group_id=g, name=state.book.group_name(g), direct_ead=float(e["direct_ead"]) if e is not None else 0.0, lt_ead=float(e["lt_ead"]) if e is not None else 0.0,
                    total_ead=float(e["total_ead"]) if e is not None else 0.0, entities=int((state.book.entities["group_id"] == g).sum()))
    a, b = side(survivor), side(merged)
    t1 = state.book.tier1_capital
    tot = a["total_ead"] + b["total_ead"]
    return dict(survivor=a, merged=b, combined_total_ead=tot, combined_pct_tier1=tot / t1, survivor_pct_tier1=a["total_ead"] / t1,
                note="The book total does not change: a merge moves exposure between names, it does not create any.")


def merge_groups(s: Session, state, user: str, survivor: int, merged: int, reason: str, evidence: list[dict] | None = None) -> db.EntityMerge:
    names = _raw_groups(s)
    if survivor not in names or merged not in names:
        raise ResolutionError("Unknown obligor group")
    if survivor == merged:
        raise ResolutionError("Choose two different groups")
    if len((reason or "").strip()) < 10:
        raise ResolutionError("Explain why these are the same party (at least 10 characters)")
    active = s.execute(select(db.EntityMerge).where(db.EntityMerge.status == "active")).scalars().all()
    if any(m.merged_group_id in (survivor, merged) for m in active):
        raise ResolutionError("One of these groups has already been merged into another; reverse that merge first")
    m = db.EntityMerge(survivor_group_id=survivor, merged_group_id=merged, survivor_name=names[survivor], merged_name=names[merged], reason=reason.strip()[:1000],
                       evidence=[{k: str(v)[:300] for k, v in e.items() if k in ("type", "label", "value")} for e in (evidence or [])][:20], created_by=user)
    s.add(m)
    s.flush()
    s.merge(db.SchemaInfo(key="analytics_stale", value="true"))
    pv = merge_preview(state, survivor, merged)
    record(s, user, "group.merge", "group", survivor, dict(merge_id=m.id, merged_group_id=merged, merged_name=names[merged], reason=m.reason,
                                                           combined_total_ead=round(pv["combined_total_ead"], 3)))
    return m


def reverse_merge(s: Session, user: str, merge_id: int, reason: str) -> db.EntityMerge:
    m = s.get(db.EntityMerge, merge_id)
    if m is None:
        raise ResolutionError("Unknown merge")
    if m.status != "active":
        raise ResolutionError("This merge has already been reversed")
    if len((reason or "").strip()) < 5:
        raise ResolutionError("Give a reason for the reversal")
    m.status, m.reversed_by, m.reversed_at, m.reversal_reason = "reversed", user, db.utcnow(), reason.strip()[:1000]
    s.merge(db.SchemaInfo(key="analytics_stale", value="true"))
    record(s, user, "group.unmerge", "group", m.survivor_group_id, dict(merge_id=m.id, merged_group_id=m.merged_group_id, reason=m.reversal_reason))
    return m


def merges(s: Session) -> list[dict]:
    return [dict(id=m.id, survivor_group_id=m.survivor_group_id, survivor_name=m.survivor_name, merged_group_id=m.merged_group_id, merged_name=m.merged_name, reason=m.reason,
                 evidence=m.evidence, status=m.status, created_by=m.created_by, created_at=m.created_at.isoformat(), reversed_by=m.reversed_by,
                 reversed_at=m.reversed_at.isoformat() if m.reversed_at else None, reversal_reason=m.reversal_reason)
            for m in s.execute(select(db.EntityMerge).order_by(db.EntityMerge.id.desc())).scalars()]


def registry_records(entities: pd.DataFrame, identifiers: pd.DataFrame) -> list[dict]:
    ids: dict[int, dict[str, str]] = defaultdict(dict)
    if len(identifiers):
        for r in identifiers.itertuples():
            ids[int(r.entity_id)][r.scheme] = r.value
    e = entities[entities["group_id"].notna()]
    return [dict(entity_id=int(i), ref=r["ref"], name=r["name"], legal_form=r["legal_form"] or "", country=r["country"] or "", kind=r["kind"], group_id=int(r["group_id"]),
                 address=(r["attributes"] or {}).get("address") or ids[int(i)].get("address", ""), lei=ids[int(i)].get("lei", ""), status=(r["attributes"] or {}).get("status", ""))
            for i, r in e.iterrows()]


def duplicate_candidates(book) -> list[dict]:
    """Registry entries in different groups that share an address or identifier. Active merges are already applied."""
    return find_duplicates(registry_records(book.entities, book.identifiers))


def evaluate_duplicates(book, truth: list[dict]) -> dict:
    """Compare candidates with the duplicates planted by the generator (synthetic ground truth)."""
    found = {frozenset((d["a"]["ref"], d["b"]["ref"])) for d in duplicate_candidates(book)}
    planted = {frozenset((t["survivor_ref"], t["duplicate_ref"])): t["kind"] for t in truth}
    grp = dict(zip(book.entities["ref"], book.entities["group_id"], strict=True))
    # a duplicate can also be found through another entity of the same group
    gpairs = {frozenset(grp.get(r) for r in p) for p in found}
    hit = [p for p in planted if p in found or frozenset(grp.get(r) for r in p) in gpairs]
    planted_groups = {frozenset(grp.get(r) for r in p) for p in planted}
    wrong = [p for p in found if frozenset(grp.get(r) for r in p) not in planted_groups]
    return dict(planted=len(planted), candidates=len(found), found=len(hit), recall=round(len(hit) / len(planted), 4) if planted else None,
                precision=round(1 - len(wrong) / len(found), 4) if found else None, false_candidates=len(wrong),
                note="Ground truth from the generator. Candidates are proposals; only an analyst merges.")
