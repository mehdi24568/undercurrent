"""Investigations, signal triage and the watchlist: the shared workflow between a signal and a decision.

signal → (triage) → investigation (findings, open questions, tasks, evidence, risk assessment) → review by a second
person → closed, or a decision case (memo, four-eyes approval) → watchlist / monitoring item. Every step is written to
the audit log.

An investigation closes only when someone who did not work on it approves it. While it is with the reviewer its content
is locked, and the audit log stores a fingerprint of the content at submission and at approval.
"""

from __future__ import annotations

import hashlib
import html
import json
import re
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import db
from ..analytics.signal_catalog import describe
from .audit import history, record

SUBJECT_TYPES = {"group", "fund", "portfolio", "relationship"}
PURPOSES = {"monitoring": "Portfolio monitoring", "due_diligence": "Due diligence", "counterparty": "Counterparty assessment",
            "portfolio_review": "Portfolio review"}
CLAIM_TYPES = {"observed", "calculated", "model", "inference", "hypothesis"}
RATINGS = {"low": "Low", "moderate": "Moderate", "elevated": "Elevated", "severe": "Severe"}
ORIGINS = {"signal", "gap", "analyst", "assistant"}
# work that makes someone an author, and therefore unable to approve
AUTHOR_ACTIONS = ("investigation.open", "investigation.edit", "investigation.assess", "investigation.submit", "finding.add", "question.add", "note.add", "finding.update", "question.update", "note.update")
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


# ------------------------------------------------------------------ where to start
THEMES = (
    ("debt_gap", ("UNREPORTED_CLAIMS", "UNEXPLAINED_SECURED_PARTY"), "Is there debt the borrower's schedule does not list?", "Undisclosed financing"),
    ("connected_limit", ("LARGE_EXPOSURE",), "Is the whole connected group inside our limit?", "Connected exposure"),
    ("covenant", ("COVENANT_BREACH", "COVENANT_HEADROOM", "REPEATED_WAIVERS", "ADDBACK_DEPENDENCE"), "Can the borrower still meet its covenants?", "Covenant pressure"),
    ("protection", ("PROTECTION_GAP",), "Would our protection hold in a default?", "Credit protection"),
    ("valuation", ("MARK_DISPERSION", "LOW_MARK"), "Why do funds value this loan below par?", "Valuation"),
    ("liquidity", ("REVOLVER_FULL_DRAW", "CASH_RUNWAY", "REVOLVER_UTILISATION", "CASH_CONVERSION"), "How long does the borrower's cash last?", "Liquidity"),
)


def suggestions(s: Session, state, n: int = 6) -> dict:
    """Questions worth an investigation, chosen by rule from today's signals. Nothing is opened and nobody is named.

    For each theme: companies with a critical or high signal of that theme and no active investigation, most severe
    first, then largest exposure. One per theme, then a second round, so the list is not six versions of one problem."""
    busy = {int(i) for i in s.execute(select(db.Investigation.subject_id).where(db.Investigation.subject_type == "group", db.Investigation.status != "closed")).scalars() if str(i).isdigit()}
    rank = {"critical": 0, "high": 1}
    by_group: dict[int, list[dict]] = {}
    for x in state.signals_asof:
        by_group.setdefault(x["group_id"], []).append(x)
    ead = state.exposures["total_ead"].to_dict()
    pools = []
    for key, codes, question, label in THEMES:
        rows = []
        for gid, sig in by_group.items():
            hit = sorted((x for x in sig if x["code"] in codes and x["severity"] in rank), key=lambda x: (rank[x["severity"]], codes.index(x["code"])))
            if hit and gid not in busy and ead.get(gid, 0) > 0:
                rows.append((min(rank[x["severity"]] for x in hit), -len(hit), -ead[gid], gid, hit))
        rows.sort(key=lambda r: r[:4])
        pools.append((key, question, label, rows))
    out, taken = [], set()
    for depth in range(max((len(p[3]) for p in pools), default=0)):
        for key, question, label, rows in pools:
            free = [r for r in rows if r[3] not in taken]
            if len(out) >= n or not free or sum(o["theme"] == key for o in out) > depth:
                continue
            _, _, _, gid, hit = free[0]
            taken.add(gid)
            out.append(dict(theme=key, theme_label=label, question=question, group_id=gid, name=state.book.group_name(gid), exposure=float(ead[gid]), severity=hit[0]["severity"],
                            facts=[dict(title=x["title"], detail=x["detail"], code=x["code"], basis=describe(x["code"])["basis"], observed_at=x["observed_at"], evidence=len(x.get("evidence") or [])) for x in hit[:3]],
                            signal_codes=[x["code"] for x in hit], next_step=describe(hit[0]["code"])["next"], title=f"{label}: {state.book.group_name(gid)}"[:200]))
        if len(out) >= n:
            break
    return dict(suggestions=out, candidates=len({r[3] for p in pools for r in p[3]}), active=len(busy), as_of=state.as_of,
                note="Chosen by rule from current critical and high signals. Nobody has opened or reviewed these. An investigation exists only once an analyst opens it.")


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
                             status="open", evidence=[dict(e, signal=x["code"]) for e in (x.get("evidence") or [])], origin="signal", created_by=user))
            if cat["next"]:
                s.add(db.Finding(investigation_id=inv.id, kind="question", title=cat["next"][:240],
                                 body=f"Raised by: {x['title']}. {cat['uncertainty']}", claim_type="inference", status="open",
                                 evidence=[], origin="signal", created_by=user))
            review_signal(s, user, gid, x["code"], x["period"], "investigating", None, "Opened in an investigation", investigation_id=inv.id)
        try:
            from ..ai.evidence import build_evidence
            pack = build_evidence(state, gid)
            for m in pack.get("missing", [])[:6]:
                s.add(db.Finding(investigation_id=inv.id, kind="question", title=f"Obtain: {m['item']}"[:240], body=m["why"],
                                 claim_type="inference", status="open", evidence=[], origin="gap", created_by=user))
        except Exception as exc:  # noqa: BLE001 - an evidence-pack failure must not block opening the investigation
            import logging
            logging.getLogger("undercurrent.investigations").warning("Evidence pack unavailable for group %s: %s", gid, exc)
    record(s, user, "investigation.open", "investigation", inv.id, dict(subject=f"{subject_type}:{subject_id}", purpose=purpose,
                                                                        signals=signal_codes or []))
    return inv


def _editable(inv: db.Investigation) -> None:
    if inv.status == "closed":
        raise InvestigationError("The investigation is closed")
    if inv.review_status == "submitted":
        raise InvestigationError("The investigation is with the reviewer. It can be changed after it is returned.")


def add_finding(s: Session, inv: db.Investigation, user: str, kind: str, title: str, body: str, claim_type: str,
                evidence: list[dict], origin: str = "analyst") -> db.Finding:
    _editable(inv)
    if origin not in ORIGINS:
        raise InvestigationError("Unknown origin")
    if kind not in FINDING_STATUS:
        raise InvestigationError("kind must be finding, question or note")
    if claim_type not in CLAIM_TYPES:
        raise InvestigationError("Unknown claim type")
    if kind == "finding" and claim_type in ("observed", "calculated", "model") and not evidence:
        raise InvestigationError("Observed, calculated and model findings must cite at least one source record")
    f = db.Finding(investigation_id=inv.id, kind=kind, title=title.strip()[:240], body=(body or "")[:8000], claim_type=claim_type,
                   status="open", evidence=_clean_evidence(evidence), origin=origin, created_by=user)
    s.add(f)
    inv.updated_at = _now()
    s.flush()
    record(s, user, f"{kind}.add", "investigation", inv.id, dict(finding_id=f.id, title=f.title, claim_type=claim_type, evidence=len(f.evidence), origin=origin))
    return f


def update_finding(s: Session, inv: db.Investigation, f: db.Finding, user: str, status: str | None = None, body: str | None = None) -> db.Finding:
    _editable(inv)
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
    if inv.status == "closed":
        raise InvestigationError("The investigation is closed")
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


def edit(s: Session, inv: db.Investigation, user: str, **fields) -> None:
    """Change the written parts: summary, conclusion, risk assessment and recommendations."""
    _editable(inv)
    rating = fields.get("risk_rating")
    if rating is not None and rating not in RATINGS:
        raise InvestigationError(f"risk_rating must be one of {', '.join(RATINGS)}")
    changed = []
    for k in ("summary", "conclusion", "risk_rating", "risk_rationale", "recommendations"):
        v = fields.get(k)
        if v is not None and v != getattr(inv, k):
            setattr(inv, k, v[:8000])
            changed.append(k)
    if not changed:
        return
    inv.updated_at = _now()
    action = "investigation.assess" if any(k.startswith("risk") or k == "recommendations" for k in changed) else "investigation.edit"
    record(s, user, action, "investigation", inv.id, dict(changed=changed, risk_rating=inv.risk_rating))


def content_hash(s: Session, inv: db.Investigation) -> str:
    """Fingerprint of what the reviewer reads: text, assessment, findings and evidence references."""
    fs = s.execute(select(db.Finding).where(db.Finding.investigation_id == inv.id).order_by(db.Finding.id)).scalars()
    raw = json.dumps([inv.title, inv.summary, inv.conclusion, inv.risk_rating, inv.risk_rationale, inv.recommendations,
                      [[f.id, f.kind, f.title, f.body, f.claim_type, f.status, f.evidence, f.origin] for f in fs]], sort_keys=True, default=str)
    return hashlib.sha256(raw.encode()).hexdigest()


def open_points(s: Session, inv: db.Investigation) -> list[str]:
    """What is still missing before the investigation can go to a reviewer."""
    out = []
    if len((inv.conclusion or "").strip()) < 20:
        out.append("Write a conclusion of at least 20 characters")
    if inv.risk_rating not in RATINGS:
        out.append("Choose a risk rating")
    if len((inv.risk_rationale or "").strip()) < 20:
        out.append("Explain the risk rating in at least 20 characters")
    fs = s.execute(select(db.Finding).where(db.Finding.investigation_id == inv.id)).scalars().all()
    n = sum(1 for f in fs if f.kind == "question" and f.status == "open")
    if n and "unresolved" not in (inv.conclusion or "").lower():
        out.append(f"{n} open question(s): answer or close them, or say in the conclusion why they remain unresolved")
    if not any(f.kind == "finding" for f in fs):
        out.append("Record at least one finding")
    return out


def submit(s: Session, inv: db.Investigation, user: str) -> None:
    _editable(inv)
    todo = open_points(s, inv)
    if todo:
        raise InvestigationError(". ".join(todo))
    inv.status, inv.review_status = "in_review", "submitted"
    inv.submitted_by, inv.submitted_at = user, _now()
    inv.reviewer = inv.reviewed_at = inv.review_comment = None
    inv.updated_at = inv.submitted_at
    record(s, user, "investigation.submit", "investigation", inv.id, dict(content_sha256=content_hash(s, inv), risk_rating=inv.risk_rating))


def authors(s: Session, inv: db.Investigation) -> set[str]:
    return {a.actor for a in history(s, "investigation", inv.id) if a.action in AUTHOR_ACTIONS} | {inv.created_by} | ({inv.submitted_by} if inv.submitted_by else set())


def decide(s: Session, inv: db.Investigation, user: str, decision: str, comment: str = "") -> None:
    if inv.review_status != "submitted":
        raise InvestigationError("Only a submitted investigation can be reviewed")
    if user in authors(s, inv):
        raise InvestigationError("Four-eyes rule: the reviewer must not have worked on this investigation")
    if decision not in ("approve", "return"):
        raise InvestigationError("decision must be approve or return")
    comment = (comment or "").strip()[:4000]
    if decision == "return" and len(comment) < 5:
        raise InvestigationError("Say what needs to change when returning an investigation")
    sha = content_hash(s, inv)
    sent = next((a.details for a in reversed(history(s, "investigation", inv.id)) if a.action == "investigation.submit"), None)
    if decision == "approve" and sent and sent.get("content_sha256") != sha:
        raise InvestigationError("The content differs from what was submitted. Return it and have it submitted again.")
    inv.reviewer, inv.reviewed_at, inv.review_comment = user, _now(), comment
    inv.updated_at = inv.reviewed_at
    if decision == "approve":
        inv.review_status, inv.status, inv.closed_at = "approved", "closed", inv.reviewed_at
    else:
        inv.review_status, inv.status = "returned", "open"
    record(s, user, f"investigation.{'approve' if decision == 'approve' else 'return'}", "investigation", inv.id, dict(content_sha256=sha, comment=comment, risk_rating=inv.risk_rating))


def reopen(s: Session, inv: db.Investigation, user: str) -> None:
    if inv.status != "closed":
        raise InvestigationError("Only a closed investigation can be reopened")
    inv.status, inv.review_status, inv.closed_at, inv.updated_at = "open", None, None, _now()
    record(s, user, "investigation.reopen", "investigation", inv.id, {})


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
    audit = history(s, "investigation", inv.id)
    return dict(
        id=inv.id, title=inv.title, subject_type=inv.subject_type, subject_id=inv.subject_id, subject_label=inv.subject_label,
        purpose=inv.purpose, purpose_label=PURPOSES.get(inv.purpose, inv.purpose), status=inv.status, priority=inv.priority, owner=inv.owner,
        origin=inv.origin, summary=inv.summary, conclusion=inv.conclusion, created_by=inv.created_by, created_at=inv.created_at.isoformat(),
        updated_at=inv.updated_at.isoformat(), closed_at=inv.closed_at.isoformat() if inv.closed_at else None, risk_rating=inv.risk_rating, risk_rating_label=RATINGS.get(inv.risk_rating or ""), risk_rationale=inv.risk_rationale or "",
        recommendations=inv.recommendations or "", review_status=inv.review_status, submitted_by=inv.submitted_by, submitted_at=inv.submitted_at.isoformat() if inv.submitted_at else None,
        reviewer=inv.reviewer, reviewed_at=inv.reviewed_at.isoformat() if inv.reviewed_at else None, review_comment=inv.review_comment, authors=sorted(authors(s, inv)),
        to_do=open_points(s, inv) if inv.status != "closed" and inv.review_status != "submitted" else [], ratings=RATINGS,
        findings=[dict(id=f.id, kind=f.kind, title=f.title, body=f.body, claim_type=f.claim_type, status=f.status, evidence=f.evidence, origin=f.origin,
                       created_by=f.created_by, created_at=f.created_at.isoformat()) for f in fs],
        tasks=[dict(id=t.id, title=t.title, assignee=t.assignee, due=t.due, status=t.status, created_by=t.created_by,
                    done_at=t.done_at.isoformat() if t.done_at else None) for t in ts],
        case=dict(id=case.id, status=case.status, decision=case.decision) if case else None,
        audit=[dict(ts=a.ts.isoformat(), actor=a.actor, action=a.action, details=a.details, hash=a.hash[:12]) for a in audit],
    )


def render_report(p: dict, fmt: str = "md") -> tuple[str, str]:
    lab = {"observed": "Observed", "calculated": "Calculated", "model": "Model", "inference": "Inference", "hypothesis": "Hypothesis"}
    findings = [f for f in p["findings"] if f["kind"] == "finding"]
    questions = [f for f in p["findings"] if f["kind"] == "question"]
    notes = [f for f in p["findings"] if f["kind"] == "note"]
    review = {"submitted": f"with the reviewer since {str(p['submitted_at'])[:10]}", "approved": f"approved by {p['reviewer']} on {str(p['reviewed_at'])[:10]}",
              "returned": f"returned by {p['reviewer']} on {str(p['reviewed_at'])[:10]}"}.get(p["review_status"] or "", "not yet submitted")
    lines = [f"# {p['title']}", "",
             "> SYNTHETIC DEMONSTRATION DATA. All organisations and figures are fictional. Decision support only.", "",
             f"**Subject:** {p['subject_label']} ({p['subject_type']})  ", f"**Purpose:** {p['purpose_label']}  ",
             f"**Status:** {p['status']} · owner {p['owner']} · opened {p['created_at'][:10]}" + (f" · closed {p['closed_at'][:10]}" if p["closed_at"] else "") + "  ",
             f"**Review:** {review}  ",
             f"**Evidence coverage:** {sum(1 for f in findings if f['evidence'])}/{len(findings)} findings cite source records", ""]
    if p["summary"]:
        lines += ["## Summary", "", p["summary"], ""]
    lines += ["## Findings", ""]
    for i, f in enumerate(findings, 1):
        refs = "; ".join(e.get("label") or f"{e.get('type')} {e.get('id')}" for e in f["evidence"]) or "no source records cited"
        lines.append(f"- **F{i}. {f['title']}** · *{lab.get(f['claim_type'], f['claim_type'])}* · {f['status']}. {f['body']} Sources: {refs}." + (" Drafted by the assistant and accepted by the analyst." if f.get("origin") == "assistant" else ""))
    if not findings:
        lines.append("- None recorded.")
    lines += ["", "## Open questions", ""] + ([f"- [{q['status']}] {q['title']}" + (f" — {q['body']}" if q["body"] else "") for q in questions] or ["- None."])
    if notes:
        lines += ["", "## Notes", ""] + [f"- {n['title']}" + (f": {n['body']}" if n["body"] else "") for n in notes]
    lines += ["", "## Follow-up actions", ""] + ([f"- [{'x' if t['status'] == 'done' else ' '}] {t['title']} · {t['assignee'] or ''}" + (f" · due {t['due']}" if t["due"] else "")
                                                for t in p["tasks"]] or ["- None."])
    if p["case"]:
        lines += ["", "## Decision case", "", f"Case #{p['case']['id']} · {p['case']['status']}" + (f" · decision: {p['case']['decision']}" if p["case"]["decision"] else "")]
    lines += ["", "## Risk assessment", "", f"**{p['risk_rating_label']}** (analyst judgement). {p['risk_rationale']}" if p["risk_rating"] else "Not assessed."]
    if p["recommendations"]:
        lines += ["", "## Recommendations", "", p["recommendations"]]
    lines += ["", "## Conclusion", "", p["conclusion"] or "Not concluded."]
    if p["review_comment"]:
        lines += ["", "## Reviewer's comment", "", f"{p['reviewer']}: {p['review_comment']}"]
    lines += ["", "## Audit trail", ""]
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
