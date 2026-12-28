"""Structured CSV import with preview, row-level validation and provenance.

Kinds:
* ``trade_dependencies`` — supplier → customer revenue-dependence estimates (vendor or analyst data).
* ``watchlist``          — obligors to place under monitoring.

The workflow is preview → commit. The preview resolves names to obligor groups, validates every
row and classifies it as ``ok``, ``warning`` (importable, with a stated caveat) or ``error`` (not
importable, with the reason). Nothing is silently discarded: rejected rows stay in the import
record and its report. A commit stores accepted rows with a source document (SHA-256), so each
imported record has provenance.
"""

from __future__ import annotations

import csv
import hashlib
import io
import re

from rapidfuzz import fuzz, process
from sqlalchemy.orm import Session

from .. import db
from .audit import record

MAX_ROWS = 5000
KINDS = {
    "trade_dependencies": dict(label="Trade dependencies", required=["supplier_name", "customer_name", "est_revenue_share"],
                               optional=["confidence", "as_of"],
                               example="supplier_name,customer_name,est_revenue_share,confidence,as_of\n"
                                       "Varrow Motion Systems,Corvesk Chemicals,0.35,medium,2026-09-30\n"),
    "watchlist": dict(label="Watchlist", required=["obligor_name", "reason"], optional=["review_by"],
                      example="obligor_name,reason,review_by\nVarrow Motion Systems,Hidden leverage under review,2027-02-28\n"),
}


class ImportError_(ValueError):
    pass


def _resolve_group(state, name: str) -> tuple[int | None, float, str | None]:
    names = {int(gid): str(n) for gid, n in state.book.groups["name"].items()}
    hit = process.extractOne(name, names, scorer=fuzz.WRatio)
    if not hit:
        return None, 0.0, None
    matched, score, gid = hit
    return int(gid), float(score), matched


def _parse(data: bytes) -> list[dict]:
    try:
        text = data.decode("utf-8-sig")
    except UnicodeDecodeError as e:
        raise ImportError_("The file is not UTF-8 text") from e
    reader = csv.DictReader(io.StringIO(text))
    if not reader.fieldnames:
        raise ImportError_("The file has no header row")
    rows = []
    for i, r in enumerate(reader, start=2):
        if i - 1 > MAX_ROWS:
            raise ImportError_(f"More than {MAX_ROWS} rows; split the file")
        rows.append(dict(_row=i, **{(k or "").strip().lower(): (v or "").strip() for k, v in r.items() if k is not None}))
    return rows


def preview(s: Session, state, kind: str, filename: str, data: bytes, user: str) -> db.Upload:
    if kind not in KINDS:
        raise ImportError_("Unknown import kind")
    spec = KINDS[kind]
    rows = _parse(data)
    if not rows:
        raise ImportError_("The file has a header but no rows")
    missing_cols = [c for c in spec["required"] if c not in rows[0]]
    if missing_cols:
        raise ImportError_(f"Missing required columns: {', '.join(missing_cols)}")
    results = []
    for r in rows:
        msgs, status, resolved = [], "ok", {}
        for c in spec["required"]:
            if not r.get(c):
                msgs.append(f"{c} is empty")
                status = "error"
        if kind == "trade_dependencies" and status != "error":
            try:
                share = float(r["est_revenue_share"])
                if not 0 < share <= 1:
                    raise ValueError
            except ValueError:
                msgs.append("est_revenue_share must be a number in (0, 1]")
                status = "error"
            conf = (r.get("confidence") or "medium").lower()
            if conf not in ("high", "medium", "low"):
                msgs.append("confidence must be high, medium or low")
                status = "error"
            asof = r.get("as_of") or ""
            if asof and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", asof):
                msgs.append("as_of must be YYYY-MM-DD")
                status = "error"
            for side in ("supplier_name", "customer_name"):
                gid, score, matched = _resolve_group(state, r[side])
                resolved[side] = dict(group_id=gid, matched=matched, score=round(score, 1))
                if gid is None or score < 80:
                    msgs.append(f"{side} '{r[side]}' does not match an obligor group (best: {matched}, {score:.0f})")
                    status = "error"
                elif score < 95 and status != "error":
                    msgs.append(f"{side} matched '{matched}' with score {score:.0f}: check")
                    status = "warning"
            if status != "error" and resolved["supplier_name"]["group_id"] == resolved["customer_name"]["group_id"]:
                msgs.append("supplier and customer are the same group")
                status = "error"
        if kind == "watchlist" and status != "error":
            gid, score, matched = _resolve_group(state, r["obligor_name"])
            resolved["obligor_name"] = dict(group_id=gid, matched=matched, score=round(score, 1))
            if gid is None or score < 80:
                msgs.append(f"obligor '{r['obligor_name']}' does not match an obligor group (best: {matched}, {score:.0f})")
                status = "error"
            elif score < 95:
                msgs.append(f"matched '{matched}' with score {score:.0f}: check")
                status = "warning"
            rb = r.get("review_by") or ""
            if rb and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", rb):
                msgs.append("review_by must be YYYY-MM-DD")
                status = "error"
        results.append(dict(row=r["_row"], status=status, messages=msgs, values={k: v for k, v in r.items() if k != "_row"}, resolved=resolved))
    up = db.Upload(filename=filename[:200], sha256=hashlib.sha256(data).hexdigest(), status="preview", mapping=[], issues=results,
                   values=dict(kind=kind, counts=_counts(results)), created_by=user)
    s.add(up)
    s.flush()
    record(s, user, "import.preview", "upload", up.id, dict(kind=kind, filename=filename, **_counts(results)))
    return up


def _counts(results: list[dict]) -> dict:
    return dict(rows=len(results), ok=sum(r["status"] == "ok" for r in results), warning=sum(r["status"] == "warning" for r in results),
                error=sum(r["status"] == "error" for r in results))


def commit(s: Session, up: db.Upload, user: str, include_warnings: bool = True) -> dict:
    if up.status != "preview":
        raise ImportError_(f"Import is already {up.status}")
    kind = (up.values or {}).get("kind")
    if kind not in KINDS:
        raise ImportError_("Not a structured import")
    accept = [r for r in up.issues if r["status"] == "ok" or (include_warnings and r["status"] == "warning")]
    if not accept:
        raise ImportError_("No importable rows")
    doc = db.SourceDocument(source_type=f"import:{kind}", path=f"uploads/{up.id}/{up.filename}", sha256=up.sha256, rows=len(accept),
                            description=f"{KINDS[kind]['label']} imported by {user}", synthetic=False)
    s.add(doc)
    s.flush()
    created = 0
    for r in accept:
        v = r["values"]
        if kind == "trade_dependencies":
            s.add(db.TradeLink(supplier_group_id=r["resolved"]["supplier_name"]["group_id"], customer_group_id=r["resolved"]["customer_name"]["group_id"],
                               share=float(v["est_revenue_share"]), confidence=(v.get("confidence") or "medium").lower(),
                               as_of=v.get("as_of") or None, source_document_id=doc.id))
        else:
            s.add(db.WatchItem(group_id=r["resolved"]["obligor_name"]["group_id"], reason=v["reason"][:1000], source="import", source_id=up.id,
                               review_by=v.get("review_by") or None, added_by=user))
        created += 1
    if kind == "trade_dependencies":  # new dependencies change contagion, so stored results no longer describe the book
        s.merge(db.SchemaInfo(key="analytics_stale", value="true"))
    rejected = [r for r in up.issues if r not in accept]
    up.status = "committed"
    up.values = dict(up.values, committed=created, rejected=len(rejected), source_document_id=doc.id)
    record(s, user, "import.commit", "upload", up.id, dict(kind=kind, committed=created, rejected=len(rejected), source_document_id=doc.id))
    return dict(committed=created, rejected=len(rejected), rejected_rows=[dict(row=r["row"], messages=r["messages"]) for r in rejected],
                source_document_id=doc.id)
