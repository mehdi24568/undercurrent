"""Credit-case workflow: open → drafted → in_review → approved | returned. Four-eyes enforced."""

from __future__ import annotations

import hashlib
import html
import json
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import db
from ..ai.memo import ACTIONS, compose
from ..ai.verify import BLOCKING, verify_memo
from .audit import record


class WorkflowError(ValueError):
    pass


def _now() -> datetime:
    return datetime.now(UTC)


def latest_memo(s: Session, case_id: int) -> db.Memo | None:
    return s.execute(select(db.Memo).where(db.Memo.case_id == case_id).order_by(db.Memo.version.desc()).limit(1)).scalar_one_or_none()


def create_case(s: Session, state, gid: int, user: str, title: str | None = None, investigation_id: int | None = None) -> db.Case:
    if gid not in state.book.groups.index:
        raise WorkflowError("Unknown obligor group")
    open_case = s.execute(select(db.Case).where(db.Case.group_id == gid, db.Case.status.in_(["open", "drafted", "in_review", "returned"]))).scalar_one_or_none()
    if open_case:
        raise WorkflowError(f"Case #{open_case.id} is already open for this obligor")
    q = state.queue_by_group.get(gid, {})
    case = db.Case(group_id=gid, title=title or f"Watchlist review: {state.book.group_name(gid)}", status="open",
                   priority="high" if (q.get("critical", 0) or (q.get("pd_12m") or 0) >= 0.1) else "normal", period=state.as_of,
                   created_by=user, assigned_to=user, investigation_id=investigation_id)
    s.add(case)
    s.flush()
    record(s, user, "case.create", "case", case.id, dict(group_id=gid, title=case.title, investigation_id=investigation_id))
    return case


def draft_memo(s: Session, state, case: db.Case, user: str, provider=None, mode: str = "auto") -> db.Memo:
    if case.status in ("in_review", "approved", "closed"):
        raise WorkflowError(f"Cannot draft while case is {case.status}")
    out = compose(state, case.group_id, provider=provider, mode=mode)
    prev = latest_memo(s, case.id)
    memo = db.Memo(case_id=case.id, version=(prev.version + 1) if prev else 1,
                   content=dict(out["memo"], warnings=out["warnings"]), generator=out["generator"],
                   verification=out["verification"], created_by=user)
    case.evidence_snapshot = out["evidence"]["items"]
    memo.content["conflicts"] = out["evidence"].get("conflicts", [])
    memo.content["evidence_context"] = {k: out["evidence"]["context"].get(k) for k in ("name", "as_of", "knowledge_date", "sector", "country", "sponsor", "signals", "contagion")}
    case.status = "drafted"
    case.updated_at = _now()
    s.add(memo)
    s.flush()
    record(s, user, "memo.draft", "case", case.id, dict(version=memo.version, generator=memo.generator,
                                                        claims=out["verification"]["claims"], blocking=out["verification"]["blocking"]))
    return memo


def save_memo(s: Session, case: db.Case, user: str, content: dict) -> db.Memo:
    if case.status in ("in_review", "approved", "closed"):
        raise WorkflowError(f"Cannot edit while case is {case.status}")
    prev = latest_memo(s, case.id)
    if prev is None:
        raise WorkflowError("No draft to edit")
    # the verification basis (conflicts, names, dates) belongs to the evidence snapshot and cannot be edited away
    content = dict(content, conflicts=prev.content.get("conflicts", []), evidence_context=prev.content.get("evidence_context", {}))
    pack = dict(items=case.evidence_snapshot or [], conflicts=content["conflicts"], context=content["evidence_context"])
    ver = verify_memo(content, pack)
    memo = db.Memo(case_id=case.id, version=prev.version + 1, content=content, generator=f"edited:{user} (from v{prev.version}, {prev.generator})",
                   verification=ver, created_by=user)
    s.add(memo)
    case.status = "drafted"
    case.updated_at = _now()
    s.flush()
    record(s, user, "memo.edit", "case", case.id, dict(version=memo.version, blocking=ver["blocking"]))
    return memo


def content_hash(case: db.Case, memo: db.Memo) -> str:
    """Fingerprint of what the approver reads: the memo, its verification and the evidence it cites."""
    raw = json.dumps(dict(version=memo.version, content=memo.content, verification=memo.verification, evidence=case.evidence_snapshot), sort_keys=True, default=str)
    return hashlib.sha256(raw.encode()).hexdigest()


def submit(s: Session, case: db.Case, user: str, override_comment: str | None = None) -> None:
    memo = latest_memo(s, case.id)
    if memo is None or case.status not in ("drafted", "returned"):
        raise WorkflowError("Draft a memo before submitting")
    if memo.verification.get("blocking") and not (override_comment and len(override_comment.strip()) >= 20):
        raise WorkflowError("Memo has unsupported or uncited claims. Fix them, or submit with an override justification (≥ 20 characters).")
    case.status = "in_review"
    case.recommendation = (memo.content.get("recommendation") or {}).get("action")
    case.updated_at = _now()
    case.submitted_at = case.updated_at
    record(s, user, "case.submit", "case", case.id, dict(memo_version=memo.version, recommendation=case.recommendation,
                                                         override=override_comment or None, content_sha256=content_hash(case, memo)))


def _authors(s: Session, case_id: int) -> set[str]:
    rows = s.execute(select(db.AuditLog.actor).where(db.AuditLog.object_type == "case", db.AuditLog.object_id == str(case_id),
                                                     db.AuditLog.action.in_(["memo.draft", "memo.edit", "case.submit"]))).scalars()
    return set(rows)


def decide(s: Session, case: db.Case, user: str, decision: str, comment: str, action: str | None = None) -> None:
    if case.status != "in_review":
        raise WorkflowError("Only cases in review can be decided")
    if user in _authors(s, case.id):
        raise WorkflowError("Four-eyes rule: the approver must not have drafted, edited or submitted this memo")
    if decision not in ("approve", "return"):
        raise WorkflowError("decision must be 'approve' or 'return'")
    sha = content_hash(case, latest_memo(s, case.id))
    if decision == "return":
        if not comment or len(comment.strip()) < 5:
            raise WorkflowError("A comment is required when returning a case")
        case.status = "returned"
        case.decision_comment = comment
        case.reviewer = user
        record(s, user, "case.return", "case", case.id, dict(comment=comment, content_sha256=sha))
    else:
        sent = s.execute(select(db.AuditLog.details).where(db.AuditLog.object_type == "case", db.AuditLog.object_id == str(case.id), db.AuditLog.action == "case.submit")
                         .order_by(db.AuditLog.id.desc())).scalars().first()
        if (sent or {}).get("content_sha256", sha) != sha:  # cases submitted before v0.3 carry no fingerprint
            raise WorkflowError("The memo or its evidence changed after submission. Return it to the analyst.")
        final = action or case.recommendation
        if final not in ACTIONS:
            raise WorkflowError("Unknown action")
        case.status = "approved"
        case.decision = final
        case.decision_comment = comment
        case.reviewer = user
        record(s, user, "case.approve", "case", case.id, dict(action=final, recommended=case.recommendation, comment=comment, content_sha256=sha))
        if final != "monitor":
            # an approved watchlist or workout decision becomes a monitoring item with a review date
            from datetime import timedelta
            months = {"watchlist_early_warning": 6, "watchlist_close_monitoring": 3, "workout_referral": 1}.get(final, 3)
            review_by = (_now() + timedelta(days=30 * months)).date().isoformat()
            s.add(db.WatchItem(group_id=case.group_id, reason=f"{ACTIONS.get(final, final)} (case #{case.id})", source="case",
                               source_id=case.id, review_by=review_by, added_by=user))
            record(s, user, "watchlist.add", "group", case.group_id, dict(source="case", case_id=case.id, review_by=review_by))
    case.updated_at = _now()
    case.decided_at = case.updated_at


TYPE_LABEL = {"observed": "Observed", "calculated": "Calculated", "model": "Model", "inference": "Inference", "hypothesis": "Hypothesis",
              "recommendation": "Recommendation", "missing": "Missing"}


def export(s: Session, case: db.Case, group_name: str, fmt: str = "md") -> tuple[str, str]:
    memo = latest_memo(s, case.id)
    if memo is None:
        raise WorkflowError("No memo to export")
    ev = {e["id"]: e for e in (case.evidence_snapshot or [])}
    vres = {r["claim"]: r for r in memo.verification.get("results", [])}
    audit = s.execute(select(db.AuditLog).where(db.AuditLog.object_type == "case", db.AuditLog.object_id == str(case.id)).order_by(db.AuditLog.id)).scalars().all()
    c = memo.content
    lines = [f"# {c.get('headline', case.title)}", "",
             "> SYNTHETIC DEMONSTRATION DATA. All organisations and figures are fictional. Decision support only; not a credit decision engine.", "",
             f"**Obligor group:** {group_name}  ", f"**Case:** #{case.id} · status **{case.status}** · as of {case.period}  ",
             f"**Memo version:** v{memo.version} · generated by `{memo.generator}` · {memo.created_at:%Y-%m-%d %H:%M} UTC  ",
             f"**Verification:** {memo.verification.get('counts', {}).get('verified', 0)}/{memo.verification.get('claims', 0)} claims verified · "
             f"numeric support {memo.verification.get('numeric_support_rate', 0) * 100:.0f}%" + (" · **blocking issues present**" if memo.verification.get("blocking") else ""), ""]
    rec = c.get("recommendation") or {}
    lines += ["## Recommendation", "", f"**{ACTIONS.get(rec.get('action'), rec.get('action'))}**. {rec.get('text', '')} " + " ".join(f"[{e}]" for e in rec.get("evidence", [])), ""]
    if case.status == "approved":
        lines += [f"**Approved by {case.reviewer}:** {ACTIONS.get(case.decision, case.decision)}. {case.decision_comment or ''}", ""]
    for si, sec in enumerate(c.get("sections", [])):
        lines += [f"## {sec['heading']}", ""]
        for ci, cl in enumerate(sec.get("claims", [])):
            st = vres.get(f"s{si}.c{ci}", {}).get("status", "")
            mark = "✓" if st == "verified" else "!" if st == "warning" else "✗" if st in BLOCKING else "·"
            cites = " ".join(f"[{e}]" for e in cl.get("evidence", []))
            lines.append(f"- *{TYPE_LABEL.get(cl.get('type'), cl.get('type'))}* {mark} {cl['text']} {cites}")
        lines.append("")
    if memo.verification.get("conflicts_omitted"):
        lines += ["## Disagreements in the evidence that the memo does not mention", ""] + [f"- {m}" for m in memo.verification["conflicts_omitted"]] + [""]
    if c.get("missing_information"):
        lines += ["## Missing information", ""] + [f"- {m}" for m in c["missing_information"]] + [""]
    lines += ["## Evidence appendix", "", "| ID | Kind | Item | Value | Period | Source |", "|---|---|---|---|---|---|"]
    for eid, e in ev.items():
        src = e.get("source", {})
        srct = src.get("document") or src.get("formula") or src.get("type") or ""
        lines.append(f"| {eid} | {e['kind']} | {e['label'].replace('|', '/')} | {str(e['display']).replace('|', '/')} | {e.get('period') or ''} | {str(srct).replace('|', '/')} |")
    lines += ["", "## Audit trail", ""] + [f"- {a.ts:%Y-%m-%d %H:%M} · {a.actor} · {a.action} · `{a.hash[:12]}`" for a in audit]
    md = "\n".join(lines)
    if fmt == "md":
        return md, "text/markdown"
    return _md_to_html(md, c.get("headline", case.title)), "text/html"


def _md_to_html(md: str, title: str) -> str:
    out = []
    in_list = in_table = False
    for raw in md.split("\n"):
        line = html.escape(raw)
        import re
        line = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", line)
        line = re.sub(r"(?<![\w*])\*(.+?)\*(?![\w*])", r"<em>\1</em>", line)
        line = re.sub(r"`(.+?)`", r"<code>\1</code>", line)
        line = re.sub(r"\[(E\d+)\]", r'<a class="cite" href="#\1">\1</a>', line)
        if raw.startswith("|"):
            cells = [x.strip() for x in line.strip("|").split("|")]
            if set(raw.replace("|", "").strip()) <= {"-"}:
                continue
            if not in_table:
                out.append('<table><thead><tr>' + "".join(f"<th>{x}</th>" for x in cells) + "</tr></thead><tbody>")
                in_table = True
            else:
                rid = cells[0]
                out.append(f'<tr id="{rid}">' + "".join(f"<td>{x}</td>" for x in cells) + "</tr>")
            continue
        if in_table:
            out.append("</tbody></table>")
            in_table = False
        if raw.startswith("- "):
            if not in_list:
                out.append("<ul>")
                in_list = True
            out.append(f"<li>{line[2:]}</li>")
            continue
        if in_list:
            out.append("</ul>")
            in_list = False
        if raw.startswith("# "):
            out.append(f"<h1>{line[2:]}</h1>")
        elif raw.startswith("## "):
            out.append(f"<h2>{line[3:]}</h2>")
        elif raw.startswith("> "):
            out.append(f'<p class="notice">{line[5:]}</p>')
        elif raw.strip():
            out.append(f"<p>{line}</p>")
    if in_list:
        out.append("</ul>")
    if in_table:
        out.append("</tbody></table>")
    css = ("body{font:15px/1.55 Georgia,'Times New Roman',serif;color:#17191c;background:#f6f3ec;max-width:880px;margin:40px auto;padding:0 24px}"
           "h1{font-size:26px;font-weight:600;border-bottom:1px solid #1a1a1a;padding-bottom:8px}h2{font:600 12px/1 ui-monospace,Menlo,monospace;letter-spacing:.12em;"
           "text-transform:uppercase;margin-top:32px;border-top:1px solid #cfc8b8;padding-top:12px}li{margin:6px 0}code{font-size:12px}"
           ".notice{background:#13243b;color:#f6f3ec;padding:8px 12px;font:12px ui-monospace,monospace}a.cite{color:#1f5f66;font:11px ui-monospace,monospace;text-decoration:none}"
           "table{border-collapse:collapse;width:100%;font:12px/1.4 ui-monospace,Menlo,monospace}th,td{border-bottom:1px solid #d8d1c2;padding:4px 6px;text-align:left;vertical-align:top}")
    return f"<!doctype html><html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'><title>{html.escape(title)}</title><style>{css}</style></head><body>{''.join(out)}</body></html>"
