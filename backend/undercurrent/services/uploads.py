"""Reporting-package upload: parse → spread → validate → preview → analyst commit."""

from __future__ import annotations

import csv
import hashlib
import io
import re
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import db
from ..analytics.book import period_end, shift_period
from ..ingest.spreading import CANONICAL_ITEMS, spread_package
from ..ingest.validation import check_statement
from .audit import record

PERIOD_RE = re.compile(r"^\d{4}Q[1-4]$")


class UploadError(ValueError):
    pass


def template_csv() -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["line_item", "value"])
    for _item, spec in CANONICAL_ITEMS.items():
        w.writerow([spec["label"], ""])
    return buf.getvalue()


def parse_file(filename: str, data: bytes) -> list[tuple[str, float]]:
    name = filename.lower()
    rows: list[tuple[str, float]] = []
    if name.endswith(".xlsx"):
        if not data.startswith(b"PK"):
            raise UploadError("File is not a valid .xlsx workbook")
        from openpyxl import load_workbook
        wb = load_workbook(io.BytesIO(data), read_only=True, data_only=True)
        ws = wb.worksheets[0]
        for r in ws.iter_rows(min_row=1, max_col=2, values_only=True):
            if r and r[0] is not None and r[1] is not None:
                rows.append((str(r[0]), r[1]))
    elif name.endswith(".csv"):
        try:
            text = data.decode("utf-8-sig")
        except UnicodeDecodeError as e:
            raise UploadError("CSV must be UTF-8 encoded") from e
        for r in csv.reader(io.StringIO(text)):
            if len(r) >= 2 and r[0].strip():
                rows.append((r[0].strip(), r[1].strip()))
    else:
        raise UploadError("Only .csv and .xlsx files are accepted")
    out = []
    for label, val in rows:
        if str(label).strip().lower() in ("line_item", "line item", "item", "label"):
            continue
        if isinstance(val, (int, float)):
            out.append((label, float(val)))
            continue
        v = str(val).replace(",", "").replace("(", "-").replace(")", "").strip()
        if not v:
            continue
        try:
            out.append((label, float(v)))
        except ValueError as e:
            raise UploadError(f"Non-numeric value for '{label}': {val!r}") from e
    if not out:
        raise UploadError("No line items found")
    if len(out) > 200:
        raise UploadError("Too many rows (max 200)")
    return out


def preview(s: Session, state, gid: int, period: str, unit: str, filename: str, data: bytes, user: str) -> db.Upload:
    if gid not in state.book.groups.index:
        raise UploadError("Unknown obligor group")
    if not PERIOD_RE.match(period):
        raise UploadError("Period must look like 2026Q3")
    rows = parse_file(filename, data)
    values, mapping, issues = spread_package(rows, unit)
    issues += check_statement(values)
    prev = s.execute(select(db.FinancialStatement).where(db.FinancialStatement.group_id == gid,
                                                         db.FinancialStatement.period == shift_period(period, -1))).scalar_one_or_none()
    comparison = {}
    if prev is not None:
        for k, v in values.items():
            pv = prev.values.get(k)
            if pv:
                ratio = v / pv if pv else None
                comparison[k] = dict(previous=pv, ratio=ratio)
                if ratio and (ratio > 50 or ratio < 1 / 50):
                    issues.append(dict(severity="high", issue_type="suspected_unit_error", item=k,
                                       detail=f"{k} is {ratio:,.0f}x the prior quarter; check units"))
    existing = s.execute(select(db.FinancialStatement).where(db.FinancialStatement.group_id == gid, db.FinancialStatement.period == period)).scalar_one_or_none()
    if existing is not None:
        issues.append(dict(severity="watch", issue_type="restatement", item=None, detail=f"A statement for {period} exists and will be replaced (restatement)"))
    up = db.Upload(filename=filename[:200], sha256=hashlib.sha256(data).hexdigest(), group_id=gid, period=period, status="preview",
                   mapping=mapping, issues=issues, values=dict(values=values, unit=unit, comparison=comparison), created_by=user)
    s.add(up)
    s.flush()
    record(s, user, "upload.preview", "upload", up.id, dict(group_id=gid, period=period, sha256=up.sha256, issues=len(issues)))
    return up


def commit(s: Session, up: db.Upload, user: str, override: bool = False) -> db.FinancialStatement:
    if up.status != "preview":
        raise UploadError(f"Upload is {up.status}")
    if any(i["severity"] == "high" for i in up.issues) and not override:
        raise UploadError("High-severity issues present; fix the file or confirm with override")
    vals = up.values["values"]
    existing = s.execute(select(db.FinancialStatement).where(db.FinancialStatement.group_id == up.group_id, db.FinancialStatement.period == up.period)).scalar_one_or_none()
    status = "flagged" if any(i["severity"] == "high" for i in up.issues) else ("review" if up.issues else "ok")
    if existing is not None:
        # keep every earlier version with its own dates: a restatement adds to the history, it never replaces it
        was = dict(existing.mapping or {})
        earlier = list(was.pop("restatements", []))
        prior = dict(existing.values)
        version = dict(values=prior, received_date=existing.received_date, quality_status=existing.quality_status, upload_id=existing.upload_id, mapping=was, replaced_at=datetime.now(UTC).isoformat(), replaced_by_upload=up.id)
        existing.values = vals
        existing.mapping = dict(items=up.mapping, restated_from=prior, restatements=[*earlier, version])
        existing.quality_status = status
        existing.upload_id = up.id
        fs = existing
    else:
        top = state_top_entity(s, up.group_id)
        fs = db.FinancialStatement(group_id=up.group_id, entity_id=top, period=up.period, period_end=period_end(up.period), values=vals,
                                   unit_reported=up.values.get("unit", "USD m"), mapping=dict(items=up.mapping), quality_status=status, upload_id=up.id)
        s.add(fs)
    for i in up.issues:
        s.add(db.DataIssue(group_id=up.group_id, period=up.period, severity=i["severity"], issue_type=i["issue_type"], item=i.get("item"),
                           detail=f"[upload #{up.id}] {i['detail']}", status="open"))
    up.status = "committed"
    s.merge(db.SchemaInfo(key="analytics_stale", value="true"))
    s.flush()
    record(s, user, "upload.commit", "upload", up.id, dict(group_id=up.group_id, period=up.period, override=override, restatement=existing is not None))
    return fs


def state_top_entity(s: Session, gid: int) -> int | None:
    g = s.get(db.ObligorGroup, gid)
    return g.top_entity_id if g else None
