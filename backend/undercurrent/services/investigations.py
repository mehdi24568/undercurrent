"""Investigations, signal triage and the watchlist: the shared workflow between a signal and a decision.

signal → (triage) → investigation (findings, open questions, tasks, evidence) → decision case (memo,
four-eyes approval) → watchlist / monitoring item. Every step is written to the audit log.
"""

from __future__ import annotations

import html
import re
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import db
from ..analytics.signal_catalog import describe
from .audit import record

SUBJECT_TYPES = {"group", "fund", "portfolio", "relationship"}
PURPOSES = {"monitoring": "Portfolio monitoring", "due_diligence": "Due diligence", "counterparty": "Counterparty assessment",
            "portfolio_review": "Portfolio review"}
CLAIM_TYPES = {"observed", "calculated", "model", "inference", "hypothesis"}
FINDING_STATUS = {"finding": {"open", "supported", "refuted"}, "question": {"open", "answered", "closed"}, "note": {"open"}}


class InvestigationError(ValueError):
    pass


def _now() -> datetime:
    return datetime.now(UTC)


# ------------------------------------------------------------------ signal triage
def review_signal(s: Session, user: str, gid: int, code: str, period: str, status: str, usefulness: str | None, note: str = "",
                  investigation_id: int | None = None) -> db.SignalReview:
    if status not in ("acknowledged", "investigating", "dismissed"):
        raise InvestigationError("status must be acknowledged, investigating or dismissed")
    if usefulness not in (None, "useful", "not_useful"):
        raise InvestigationError("usefulness must be useful or not_useful")
    r = s.execute(select(db.SignalReview).where(db.SignalReview.group_id == gid, db.SignalReview.code == code,
                                                db.SignalReview.period == period)).scalar_one_or_none()
    before = dict(status=r.status, usefulness=r.usefulness) if r else None
    if r is None:
        r = db.SignalReview(group_id=gid, code=code, period=period, reviewed_by=user)
        s.add(r)
    r.status, r.usefulness, r.note, r.reviewed_by, r.reviewed_at = status, usefulness, (note or "")[:2000], user, _now()
    if investigation_id:
        r.investigation_id = investigation_id
    s.flush()
    record(s, user, "signal.review", "signal", f"{gid}|{code}|{period}", dict(before=before, status=status, usefulness=usefulness))
    return r


def reviews_index(s: Session) -> dict[tuple[int, str, str], dict]:
    return {(r.group_id, r.code, r.period): dict(status=r.status, usefulness=r.usefulness, note=r.note, reviewed_by=r.reviewed_by,
                                                 reviewed_at=r.reviewed_at.isoformat(), investigation_id=r.investigation_id)
            for r in s.execute(select(db.SignalReview)).scalars()}


# ------------------------------------------------------------------ investigations
def open_investigation(s: Session, state, user: str, subject_type: str, subject_id: str, title: str | None = None,
                       purpose: str = "monitoring", signal_codes: list[str] | None = None) -> db.Investigation:
    if subject_type not in SUBJECT_TYPES:
        raise InvestigationError("Unknown subject type")
    if purpose not in PURPOSES:
        raise InvestigationError("Unknown purpose")
    label = subject_id
    gid = None
    if subject_type == "group":
        try:
            gid = int(subject_id)
        except ValueError as e:
            raise InvestigationError("Subject must be an obligor group id") from e
        if gid not in state.book.groups.index:
            raise InvestigationError("Unknown obligor group")
        label = state.book.group_name(gid)
        existing = s.execute(select(db.Investigation).where(db.Investigation.subject_type == "group", db.Investigation.subject_id == str(gid),
                                                            db.Investigation.status != "closed")).scalar_one_or_none()
        if existing:
            raise InvestigationError(f"Investigation #{existing.id} is already open for this obligor")
    elif subject_type == "fund":
        eid = int(subject_id)
        if eid not in state.book.entities.index or state.book.entities.at[eid, "kind"] != "fund":
            raise InvestigationError("Unknown fund")
        label = str(state.book.entities.at[eid, "name"])
    elif subject_type == "portfolio":
        label = {"book": "Whole book", "direct": "Direct corporate book", "fund_finance": "Fund-finance book"}.get(subject_id, subject_id)
    inv = db.Investigation(title=(title or f"{PURPOSES[purpose]}: {label}")[:200], subject_type=subject_type, subject_id=str(subject_id),
                           subject_label=label[:200], purpose=purpose, owner=user, created_by=user,
                           origin=dict(signals=signal_codes or [], period=state.as_of))
    s.add(inv)
    s.flush()
    # seed findings from the signals that prompted the investigation, and questions from known information gaps
    if gid is not None:
        sigs = [x for x in state.signals_asof if x["group_id"] == gid and (not signal_codes or x["code"] in signal_codes)]
        for x in sorted(sigs, key=lambda z: {"critical": 0, "high": 1, "watch": 2}[z["severity"]])[:12]:
            cat = describe(x["code"])
            basis = {"model": "model", "observed": "observed", "reconciliation": "calculated"}.get(cat["basis"], "calculated")
            s.add(db.Finding(investigation_id=inv.id, kind="finding", title=x["title"][:240], body=x["detail"], claim_type=basis,
                             status="open", evidence=[dict(e, signal=x["code"]) for e in (x.get("evidence") or [])], created_by=user))
            if cat["next"]:
                s.add(db.Finding(investigation_id=inv.id, kind="question", title=cat["next"][:240],
                                 body=f"Suggested next step for {x['code']}. {cat['uncertainty']}", claim_type="inference", status="open",
                                 evidence=[], created_by=user))
            review_signal(s, user, gid, x["code"], x["period"], "investigating", None, "Opened in an investigation", investigation_id=inv.id)
        try:
            from ..ai.evidence import build_evidence
            pack = build_evidence(state, gid)
            for m in pack.get("missing", [])[:6]:
                s.add(db.Finding(investigation_id=inv.id, kind="question", title=f"Obtain: {m['item']}"[:240], body=m["why"],
                                 claim_type="inference", status="open", evidence=[], created_by=user))
        except Exception as exc:  # noqa: BLE001 - an evidence-pack failure must not block opening the investigation
            import logging
            logging.getLogger("undercurrent.investigations").warning("Evidence pack unavailable for group %s: %s", gid, exc)
    record(s, user, "investigation.open", "investigation", inv.id, dict(subject=f"{subject_type}:{subject_id}", purpose=purpose,
                                                                        signals=signal_codes or []))
    return inv


def add_finding(s: Session, inv: db.Investigation, user: str, kind: str, title: str, body: str, claim_type: str,
                evidence: list[dict]) -> db.Finding:
    if inv.status == "closed":
        raise InvestigationError("The investigation is closed")
    if kind not in FINDING_STATUS:
        raise InvestigationError("kind must be finding, question or note")
    if claim_type not in CLAIM_TYPES:
        raise InvestigationError("Unknown claim type")
    if kind == "finding" and claim_type in ("observed", "calculated", "model") and not evidence:
        raise InvestigationError("Observed, calculated and model findings must cite at least one source record")
    f = db.Finding(investigation_id=inv.id, kind=kind, title=title.strip()[:240], body=(body or "")[:8000], claim_type=claim_type,
                   status="open", evidence=_clean_evidence(evidence), created_by=user)
    s.add(f)
    inv.updated_at = _now()
    s.flush()
    record(s, user, f"{kind}.add", "investigation", inv.id, dict(finding_id=f.id, title=f.title, claim_type=claim_type, evidence=len(f.evidence)))
    return f


def update_finding(s: Session, inv: db.Investigation, f: db.Finding, user: str, status: str | None = None, body: str | None = None) -> db.Finding:
    if inv.status == "closed":
        raise InvestigationError("The investigation is closed")
    if status is not None:
        if status not in FINDING_STATUS[f.kind]:
            raise InvestigationError(f"Invalid status for a {f.kind}")
        f.status = status
    if body is not None:
        f.body = body[:8000]
    f.updated_at = _now()
    inv.updated_at = f.updated_at
    record(s, user, f"{f.kind}.update", "investigation", inv.id, dict(finding_id=f.id, status=f.status))
    return f


def add_task(s: Session, inv: db.Investigation, user: str, title: str, assignee: str | None, due: str | None) -> db.Task:
    if due and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", due):
        raise InvestigationError("due must be YYYY-MM-DD")
    t = db.Task(investigation_id=inv.id, title=title.strip()[:240], assignee=assignee or user, due=due, created_by=user)
    s.add(t)
    s.flush()
    record(s, user, "task.add", "investigation", inv.id, dict(task_id=t.id, title=t.title, due=due))
    return t


def complete_task(s: Session, t: db.Task, user: str, done: bool = True) -> db.Task:
    t.status = "done" if done else "open"
    t.done_at = _now() if done else None
    record(s, user, "task.done" if done else "task.reopen", "investigation", t.investigation_id, dict(task_id=t.id))
    return t


def set_status(s: Session, inv: db.Investigation, user: str, status: str, conclusion: str | None = None, summary: str | None = None) -> None:
    if status not in ("open", "in_review", "closed"):
        raise InvestigationError("status must be open, in_review or closed")
    if summary is not None:
        inv.summary = summary[:8000]
    if conclusion is not None:
        inv.conclusion = conclusion[:8000]
    if status == "closed":
        if not (inv.conclusion or "").strip() or len(inv.conclusion.strip()) < 20:
            raise InvestigationError("Write a conclusion (at least 20 characters) before closing")
        open_q = s.execute(select(db.Finding).where(db.Finding.investigation_id == inv.id, db.Finding.kind == "question",
                                                    db.Finding.status == "open")).scalars().all()
        if open_q and "unresolved" not in inv.conclusion.lower():
            raise InvestigationError(f"{len(open_q)} open question(s): answer or close them, or say in the conclusion why they remain unresolved")
        inv.closed_at = _now()
    else:
        inv.closed_at = None
    before = inv.status
    inv.status = status
    inv.updated_at = _now()
    record(s, user, "investigation.status", "investigation", inv.id, dict(before=before, after=status))


def escalate_to_case(s: Session, state, inv: db.Investigation, user: str) -> db.Case:
    from .cases import create_case
    if inv.subject_type != "group":
        raise InvestigationError("Only obligor investigations can be escalated to a decision case")
    case = create_case(s, state, int(inv.subject_id), user, title=f"Decision: {inv.subject_label}", investigation_id=inv.id)
    if inv.status == "open":
        inv.status = "in_review"
    record(s, user, "investigation.escalate", "investigation", inv.id, dict(case_id=case.id))
    return case


def _clean_evidence(ev: list[dict]) -> list[dict]:
    out = []
    for e in ev or []:
        if not isinstance(e, dict):
            continue
        out.append({k: (str(v)[:300] if isinstance(v, str) else v) for k, v in e.items()
                    if k in ("type", "id", "label", "source_document_id", "period", "signal", "ref", "value") and v is not None})
    return out[:40]


def payload(s: Session, inv: db.Investigation) -> dict:
    fs = s.execute(select(db.Finding).where(db.Finding.investigation_id == inv.id).order_by(db.Finding.id)).scalars().all()
    ts = s.execute(select(db.Task).where(db.Task.investigation_id == inv.id).order_by(db.Task.id)).scalars().all()
    case = s.execute(select(db.Case).where(db.Case.investigation_id == inv.id).order_by(db.Case.id.desc())).scalars().first()
    audit = s.execute(select(db.AuditLog).where(db.AuditLog.object_type == "investigation", db.AuditLog.object_id == str(inv.id))
                      .order_by(db.AuditLog.id)).scalars().all()
    return dict(
        id=inv.id, title=inv.title, subject_type=inv.subject_type, subject_id=inv.subject_id, subject_label=inv.subject_label,
        purpose=inv.purpose, purpose_label=PURPOSES.get(inv.purpose, inv.purpose), status=inv.status, priority=inv.priority, owner=inv.owner,
        origin=inv.origin, summary=inv.summary, conclusion=inv.conclusion, created_by=inv.created_by, created_at=inv.created_at.isoformat(),
        updated_at=inv.updated_at.isoformat(), closed_at=inv.closed_at.isoformat() if inv.closed_at else None,
        findings=[dict(id=f.id, kind=f.kind, title=f.title, body=f.body, claim_type=f.claim_type, status=f.status, evidence=f.evidence,
                       created_by=f.created_by, created_at=f.created_at.isoformat()) for f in fs],
        tasks=[dict(id=t.id, title=t.title, assignee=t.assignee, due=t.due, status=t.status, created_by=t.created_by,
                    done_at=t.done_at.isoformat() if t.done_at else None) for t in ts],
        case=dict(id=case.id, status=case.status, decision=case.decision) if case else None,
        audit=[dict(ts=a.ts.isoformat(), actor=a.actor, action=a.action, hash=a.hash[:12]) for a in audit],
    )


def render_report(p: dict, fmt: str = "md") -> tuple[str, str]:
    lab = {"observed": "Observed", "calculated": "Calculated", "model": "Model", "inference": "Inference", "hypothesis": "Hypothesis"}
    findings = [f for f in p["findings"] if f["kind"] == "finding"]
    questions = [f for f in p["findings"] if f["kind"] == "question"]
    notes = [f for f in p["findings"] if f["kind"] == "note"]
    lines = [f"# {p['title']}", "",
             "> SYNTHETIC DEMONSTRATION DATA. All organisations and figures are fictional. Decision support only.", "",
             f"**Subject:** {p['subject_label']} ({p['subject_type']})  ", f"**Purpose:** {p['purpose_label']}  ",
             f"**Status:** {p['status']} · owner {p['owner']} · opened {p['created_at'][:10]}" + (f" · closed {p['closed_at'][:10]}" if p["closed_at"] else "") + "  ",
             f"**Evidence coverage:** {sum(1 for f in findings if f['evidence'])}/{len(findings)} findings cite source records", ""]
    if p["summary"]:
        lines += ["## Summary", "", p["summary"], ""]
    lines += ["## Findings", ""]
    for i, f in enumerate(findings, 1):
        refs = "; ".join(e.get("label") or f"{e.get('type')} {e.get('id')}" for e in f["evidence"]) or "no source records cited"
        lines.append(f"- **F{i}. {f['title']}** · *{lab.get(f['claim_type'], f['claim_type'])}* · {f['status']}. {f['body']} — Sources: {refs}")
    if not findings:
        lines.append("- None recorded.")
    lines += ["", "## Open questions", ""] + ([f"- [{q['status']}] {q['title']}" + (f" — {q['body']}" if q["body"] else "") for q in questions] or ["- None."])
    if notes:
        lines += ["", "## Notes", ""] + [f"- {n['title']}" + (f": {n['body']}" if n["body"] else "") for n in notes]
    lines += ["", "## Follow-up actions", ""] + ([f"- [{'x' if t['status'] == 'done' else ' '}] {t['title']} · {t['assignee'] or ''}" + (f" · due {t['due']}" if t["due"] else "")
                                                for t in p["tasks"]] or ["- None."])
    if p["case"]:
        lines += ["", "## Decision case", "", f"Case #{p['case']['id']} · {p['case']['status']}" + (f" · decision: {p['case']['decision']}" if p["case"]["decision"] else "")]
    lines += ["", "## Conclusion", "", p["conclusion"] or "_Not concluded._", "", "## Audit trail", ""]
    lines += [f"- {a['ts'][:16].replace('T', ' ')} · {a['actor']} · {a['action']} · `{a['hash']}`" for a in p["audit"]]
    md = "\n".join(lines)
    if fmt == "md":
        return md, "text/markdown"
    from .cases import _md_to_html
    return _md_to_html(md, html.escape(p["title"])), "text/html"


# ------------------------------------------------------------------ watchlist
def add_watch(s: Session, user: str, gid: int, reason: str, review_by: str | None, source: str = "manual", source_id: int | None = None) -> db.WatchItem:
    if review_by and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", review_by):
        raise InvestigationError("review_by must be YYYY-MM-DD")
    if not reason or len(reason.strip()) < 5:
        raise InvestigationError("Give a reason (at least 5 characters)")
    w = db.WatchItem(group_id=gid, reason=reason.strip()[:1000], source=source, source_id=source_id, review_by=review_by, added_by=user)
    s.add(w)
    s.flush()
    record(s, user, "watchlist.add", "group", gid, dict(watch_id=w.id, source=source, review_by=review_by))
    return w


def close_watch(s: Session, w: db.WatchItem, user: str, note: str = "") -> None:
    w.status = "closed"
    w.closed_at = _now()
    record(s, user, "watchlist.close", "group", w.group_id, dict(watch_id=w.id, note=note[:500]))
