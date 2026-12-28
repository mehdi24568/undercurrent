"""Reading the exposure ledger: filters, totals, the full story of one line, and CSV export.

The ledger itself (rules and arithmetic) lives in ``analytics.ledger``. This module only selects, explains and exports.
"""

from __future__ import annotations

import csv
import io
from collections import Counter

import pandas as pd
from sqlalchemy import inspect, select
from sqlalchemy.orm import Session

from .. import db
from ..analytics import exposure as expo
from ..analytics.ledger import ADJUSTMENT_LABELS, BREAK_LABELS, PATHWAY_LABELS

SYSTEM_LABELS = {"loan_system": "Loan system", "treasury": "Treasury (bonds)", "trade_finance": "Trade finance", "derivatives": "Derivatives", "digital_assets": "Digital-asset book",
                 "fund_report": "Fund look-through reports"}
STATUS_LABELS = {"matched": "Matched", "adjusted": "Matched with adjustments", "break": "Needs attention", "unresolved": "Name not linked", "excluded": "Not counted"}
SORTS = {"ead", "source_usd", "raw_name", "reference", "report_date"}


class LedgerError(ValueError):
    pass


def ledger_for(state, period: str | None) -> list[dict]:
    if not period or period == state.as_of:
        return state.ledger
    if period not in state.book.periods:
        raise LedgerError(f"No balances for {period}")
    cache = state.__dict__.setdefault("_ledgers", {})
    key = (id(state.book), period)
    if key not in cache:
        if len(cache) > 6:
            cache.clear()
        cache[key] = expo.exposure_ledger(state.book, period)
    return cache[key]


def _view(state, x: dict) -> dict:
    gid = x["group_id"]
    return dict(line_id=x["line_id"], system=x["system"], system_label=SYSTEM_LABELS.get(x["system"], x["system"]), pathway=x["pathway"], pathway_label=PATHWAY_LABELS[x["pathway"]], product=x["product"],
                reference=x["reference"], instrument=x["instrument"], raw_name=x["raw_name"] or "", entity_id=x["entity_id"], entity_name=state.entity_name(x["entity_id"]), group_id=gid,
                group_name=state.book.group_name(gid) if gid is not None else None, currency=x["currency"], nominal_ccy=x["nominal_ccy"], fx_rate=x["fx_rate"], booked_rate=x["booked_rate"],
                source_usd=x["source_usd"], adjustments=x["adjustments"], adjustment_total=float(sum(a["amount"] for a in x["adjustments"])), ead=x["ead"], secured=x["secured"], guaranteed=x["guaranteed"],
                unvalued=x["unvalued"], net=x["net"], counted=x["counted"], exclusion=x["exclusion"], status=x["status"], status_label=STATUS_LABELS[x["status"]], breaks=x["breaks"],
                report_date=x["report_date"], source_document_id=x["source_document_id"], rule=x["rule"], alias_id=x["alias_id"])


def query(state, period: str | None = None, group_id: int | None = None, system: str | None = None, pathway: str | None = None, status: str | None = None, currency: str | None = None,
          break_type: str | None = None, q: str = "", sort: str = "ead", descending: bool = True, fund_id: int | None = None) -> dict:
    lines = ledger_for(state, period)
    base = [x for x in lines if group_id is None or x["group_id"] == group_id]
    rows = [x for x in base if (not system or x["system"] == system) and (not pathway or x["pathway"] == pathway) and (not status or x["status"] == status)
            and (not currency or x["currency"] == currency) and (fund_id is None or x.get("fund_entity_id") == fund_id) and (not break_type or any(b["type"] == break_type for b in x["breaks"]))]
    views = [_view(state, x) for x in rows]
    needle = q.strip().lower()
    if needle:
        views = [v for v in views if any(needle in str(v[k] or "").lower() for k in ("raw_name", "entity_name", "group_name", "reference", "instrument", "line_id"))]
    if sort not in SORTS:
        raise LedgerError(f"sort must be one of {', '.join(sorted(SORTS))}")
    views.sort(key=lambda v: (v[sort] is None, v[sort] if not isinstance(v[sort], str) else v[sort].lower()), reverse=descending)
    if descending:  # keep missing values last in both directions
        views.sort(key=lambda v: v[sort] is None)
    adj: Counter = Counter()
    for v in views:
        for a in v["adjustments"]:
            adj[a["type"]] += a["amount"]
    src, ead = sum(v["source_usd"] for v in views), sum(v["ead"] for v in views)
    totals = dict(records=len(views), source_usd=src, adjustments=[dict(type=k, label=ADJUSTMENT_LABELS[k], amount=v) for k, v in adj.items()], ead=ead,
                  difference=round(src + sum(adj.values()) - ead, 6), secured=sum(v["secured"] for v in views), guaranteed=sum(v["guaranteed"] for v in views), net=sum(v["net"] for v in views),
                  needs_check=sum(v["status"] in ("break", "unresolved") for v in views))
    facets = dict(system=Counter(x["system"] for x in base), pathway=Counter(x["pathway"] for x in base), status=Counter(x["status"] for x in base), currency=Counter(x["currency"] for x in base),
                  break_type=Counter(b["type"] for x in base for b in x["breaks"]))
    labels = dict(system=SYSTEM_LABELS, pathway=PATHWAY_LABELS, status=STATUS_LABELS, break_type=BREAK_LABELS)
    return dict(period=period or state.as_of, fund=state.entity_name(fund_id) if fund_id is not None else None, rows=views, totals=totals, facets={k: [dict(value=v, n=n, label=labels.get(k, {}).get(v, v)) for v, n in c.most_common()] for k, c in facets.items()})


# ------------------------------------------------------------------ one line, end to end
RECORD_TABLES = {"facility": db.FacilityBalance, "holding": db.Holding, "instrument_position": db.InstrumentPosition, "pool_constituent": db.PoolConstituent}


def _row(obj) -> dict:
    return {c.key: getattr(obj, c.key) for c in inspect(obj).mapper.column_attrs} if obj is not None else {}


def line_detail(s: Session, state, line_id: str, period: str | None = None) -> dict:
    x = next((r for r in ledger_for(state, period) if r["line_id"] == line_id), None)
    if x is None:
        raise KeyError(line_id)
    period = period or state.as_of
    b = state.book
    typ, rid = x["record"]["type"], x["record"]["id"]
    if typ == "facility":
        bal = s.execute(select(db.FacilityBalance).where(db.FacilityBalance.facility_id == rid, db.FacilityBalance.period == period)).scalar_one_or_none()
        ccy = s.execute(select(db.FacilityCurrency).where(db.FacilityCurrency.facility_id == rid, db.FacilityCurrency.period == period)).scalar_one_or_none()
        fac = _row(s.get(db.Facility, rid))
        raw = {k: fac.get(k) for k in ("facility_ref", "facility_type", "seniority", "collateral", "maturity", "spread_bps")} | {k: _row(bal).get(k) for k in ("period", "commitment", "drawn", "status")}
        if ccy is not None:
            raw |= {k: getattr(ccy, k) for k in ("currency", "commitment_ccy", "drawn_ccy", "booked_rate")}
    else:
        raw = {k: v for k, v in _row(s.get(RECORD_TABLES[typ], rid)).items() if not k.endswith("_id") and k != "id"}
    doc = s.get(db.SourceDocument, x["source_document_id"]) if x["source_document_id"] is not None else None
    steps = [dict(key="record", title="Source record", summary=f"{SYSTEM_LABELS.get(x['system'], x['system'])}, {x['reference']}", certainty="recorded", fields=raw,
                  document=dict(id=doc.id, path=doc.path, description=doc.description, sha256=doc.sha256, rows=doc.rows, ingested_at=doc.ingested_at.isoformat(), synthetic=doc.synthetic) if doc else None)]
    alias = s.get(db.Alias, x["alias_id"]) if x["alias_id"] is not None else None
    if alias is not None:
        cand = (alias.candidates or [])[:3]
        steps.append(dict(key="name", title="Name as reported", summary=alias.raw_name, certainty={"confirmed": "confirmed by an analyst", "auto": "matched automatically"}.get(alias.status, "not confirmed"),
                          alias_id=alias.id, match=dict(status=alias.status, method=alias.method, probability=cand[0].get("p") if cand else None, reviewed_by=alias.reviewed_by, candidates=cand)))
    eid = x["entity_id"]
    if eid is not None and eid in b.entities.index:
        chain, seen, cur = [], set(), eid
        while cur is not None and cur not in seen and cur in b.entities.index:
            seen.add(cur)
            e = b.entities.loc[cur]
            chain.append(dict(entity_id=int(cur), ref=e["ref"], name=e["name"], legal_form=e["legal_form"], country=e["country"], kind=e["kind"],
                              ownership_pct=None if pd.isna(e["ownership_pct"]) else float(e["ownership_pct"])))
            cur = int(e["parent_id"]) if pd.notna(e["parent_id"]) else None
        ids = [dict(scheme=r.scheme, value=r.value, valid_from=r.valid_from, valid_to=r.valid_to) for r in s.execute(select(db.EntityIdentifier).where(db.EntityIdentifier.entity_id == eid)).scalars()]
        steps.append(dict(key="entity", title="Legal entity", summary=chain[0]["name"], certainty="registered", ownership=chain, identifiers=ids))
    gid = x["group_id"]
    if gid is not None:
        cg = state.cg_by_member.get(gid)
        steps.append(dict(key="group", title="Obligor group", summary=b.group_name(gid), certainty="from registered ownership", group_id=gid,
                          connected=dict(name=cg["name"], members=len(cg["members"]), lead_group_id=cg["lead_group_id"]) if cg and len(cg["members"]) > 1 else None))
    else:
        steps.append(dict(key="group", title="Obligor group", summary="Not assigned", certainty="missing", note="The exposure is in the book total, but not in any company's total."))
    steps.append(dict(key="amount", title="From source amount to exposure", summary=x["rule"], certainty="calculated", source_usd=x["source_usd"], adjustments=x["adjustments"], ead=x["ead"], inputs=x["inputs"],
                      check=round(x["source_usd"] + sum(a["amount"] for a in x["adjustments"]) - x["ead"], 6)))
    protection = dict(collateral=x.get("collateral"), guarantees=x["guarantors"], secured=x["secured"], guaranteed=x["guaranteed"], unvalued=x["unvalued"], net=x["net"])
    return dict(line=_view(state, x), period=period, steps=steps, protection=protection, missing=_missing(x), note=x["note"])


def _missing(x: dict) -> list[str]:
    out = [f"{b['label']}{': ' + b['note'] if b.get('note') else ''}" for b in x["breaks"] if b["type"] != "non_accrual"]
    if x["pathway"] == "fund_finance":
        out.append("Collateral behind the fund's own loan is not reported to us, so its cover is shown as unknown.")
    if x["pathway"] == "derivative":
        out.append("Trade-level data is not in this extract; only netting-set values are.")
    if x["note"]:
        out.append(x["note"])
    return out


# ------------------------------------------------------------------ export
CSV_COLUMNS = ["period", "line_id", "system", "reference", "pathway", "product", "name_as_reported", "entity", "obligor_group", "currency", "nominal_ccy", "fx_rate", "source_usd_m", "adjustments_usd_m",
               "ead_usd_m", "secured_usd_m", "guaranteed_usd_m", "net_usd_m", "status", "breaks", "report_date", "rule", "synthetic"]


def safe_cell(v):
    """Text that starts like a formula would run in a spreadsheet; prefix it so it stays text."""
    return "'" + v if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r") else v


def to_csv(result: dict) -> str:
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(CSV_COLUMNS)
    for v in result["rows"]:
        w.writerow([safe_cell(c) for c in (
            result["period"], v["line_id"], v["system"], v["reference"], v["pathway"], v["product"], v["raw_name"], v["entity_name"] or "", v["group_name"] or "", v["currency"],
            "" if v["nominal_ccy"] is None else round(v["nominal_ccy"], 6), v["fx_rate"], round(v["source_usd"], 6), round(v["adjustment_total"], 6), round(v["ead"], 6), round(v["secured"], 6),
            round(v["guaranteed"], 6), round(v["net"], 6), v["status"], "; ".join(b["type"] for b in v["breaks"]), v["report_date"] or "", v["rule"], "yes")])
    return buf.getvalue()
