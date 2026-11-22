"""Financial spreading: map borrower-specific line-item labels onto the canonical chart of accounts.

Mapping order: exact synonym → normalised synonym → fuzzy match (rapidfuzz, ≥ 86) → unmapped.
Every mapping records its method and confidence so an analyst can confirm or correct it.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from rapidfuzz import fuzz, process

CANONICAL_ITEMS: dict[str, dict] = {
    "revenue": dict(label="Revenue", kind="flow", synonyms=["revenue", "revenues", "net revenue", "sales", "net sales", "turnover", "total revenue"]),
    "cogs": dict(label="Cost of goods sold", kind="flow", synonyms=["cost of sales", "cogs", "cost of goods sold", "cost of revenue"]),
    "gross_profit": dict(label="Gross profit", kind="flow", synonyms=["gross profit", "gross margin", "gp"]),
    "opex": dict(label="Operating expenses", kind="flow", synonyms=["operating expenses", "opex", "sg and a", "sg and a expenses", "sga", "sga expenses", "selling general and administrative", "selling general and administrative expenses", "administrative expenses", "overheads"]),
    "ebitda": dict(label="EBITDA (reported)", kind="flow", synonyms=["ebitda", "reported ebitda", "ebitda reported"]),
    "ebitda_addbacks": dict(label="EBITDA add-backs", kind="flow", synonyms=["ebitda adjustments", "addbacks", "add backs", "non recurring items", "adjustments", "exceptional items"]),
    "adjusted_ebitda": dict(label="Adjusted EBITDA", kind="flow", synonyms=["adjusted ebitda", "adj ebitda", "underlying ebitda", "covenant ebitda", "pro forma ebitda"]),
    "d_and_a": dict(label="Depreciation & amortisation", kind="flow", synonyms=["depreciation and amortization", "depreciation and amortisation", "d and a", "da"]),
    "ebit": dict(label="EBIT", kind="flow", synonyms=["ebit", "operating income", "operating profit"]),
    "interest_cash": dict(label="Cash interest", kind="flow", synonyms=["cash interest", "interest expense cash", "finance costs cash", "interest paid", "interest expense"]),
    "interest_pik": dict(label="PIK interest", kind="flow", synonyms=["pik interest", "interest expense pik", "finance costs capitalised pik", "capitalised interest", "paid in kind interest"]),
    "tax": dict(label="Tax", kind="flow", synonyms=["tax", "taxes", "taxation", "income tax expense", "income taxes"]),
    "net_income": dict(label="Net income", kind="flow", synonyms=["net income", "profit for the period", "net profit", "profit after tax"]),
    "cash": dict(label="Cash", kind="stock", synonyms=["cash", "cash and cash equivalents", "cash at bank", "cash and equivalents"]),
    "receivables": dict(label="Receivables", kind="stock", synonyms=["accounts receivable", "a r", "trade debtors", "trade receivables", "receivables", "debtors"]),
    "inventory": dict(label="Inventory", kind="stock", synonyms=["inventory", "inventories", "stock", "stocks"]),
    "payables": dict(label="Payables", kind="stock", synonyms=["accounts payable", "a p", "trade creditors", "trade payables", "payables"]),
    "ppe": dict(label="PP&E", kind="stock", synonyms=["pp and e", "property plant and equipment", "tangible fixed assets", "fixed assets"]),
    "intangibles": dict(label="Intangibles", kind="stock", synonyms=["intangibles", "intangible assets", "goodwill and intangibles", "goodwill"]),
    "total_assets": dict(label="Total assets", kind="stock", synonyms=["total assets"]),
    "total_debt": dict(label="Total debt", kind="stock", synonyms=["total debt", "borrowings", "gross debt", "total borrowings", "financial debt"]),
    "other_liabilities": dict(label="Other liabilities", kind="stock", synonyms=["other liabilities", "other liabs", "other creditors"]),
    "equity": dict(label="Equity", kind="stock", synonyms=["equity", "total equity", "shareholders funds", "shareholders equity", "net assets"]),
    "capex": dict(label="Capex", kind="flow", synonyms=["capex", "capital expenditures", "capital expenditure", "purchase of fixed assets", "purchases of ppe"]),
    "operating_cash_flow": dict(label="Operating cash flow", kind="flow", synonyms=["cfo", "cash flow from operations", "net cash from operating activities", "operating cash flow", "cash from operations"]),
}
REQUIRED = ["revenue", "ebitda", "adjusted_ebitda", "interest_cash", "cash", "total_debt", "operating_cash_flow"]
UNIT_MULTIPLIERS = {"usd m": 1.0, "usdm": 1.0, "usd mn": 1.0, "usd k": 1e-3, "usd 000": 1e-3, "usd thousands": 1e-3,
                    "usd": 1e-6, "usd millions": 1.0}


def _norm(label: str) -> str:
    s = label.lower().replace("&", " and ")
    s = re.sub(r"\(.*?\)", lambda m: " " + m.group(0)[1:-1] + " ", s)
    s = re.sub(r"[^a-z0-9 ]+", " ", s)
    return " ".join(s.split())


_SYN_INDEX: dict[str, str] = {}
for _item, _spec in CANONICAL_ITEMS.items():
    for _syn in _spec["synonyms"]:
        _SYN_INDEX[_norm(_syn)] = _item
_SYN_KEYS = list(_SYN_INDEX)


@dataclass
class LabelMapping:
    label: str
    item: str | None
    method: str  # exact | normalised | fuzzy | unmapped
    confidence: float


def map_label(label: str) -> LabelMapping:
    n = _norm(label)
    if label.lower().strip() in _SYN_INDEX:
        return LabelMapping(label, _SYN_INDEX[label.lower().strip()], "exact", 1.0)
    if n in _SYN_INDEX:
        return LabelMapping(label, _SYN_INDEX[n], "normalised", 0.98)
    match = process.extractOne(n, _SYN_KEYS, scorer=fuzz.token_set_ratio)
    if match and match[1] >= 86:
        # guard against generic containment (e.g. "ebitda" inside "adjusted ebitda")
        alt = process.extractOne(n, _SYN_KEYS, scorer=fuzz.ratio)
        key = match[0] if not alt or alt[1] < match[1] - 5 or alt[0] == match[0] else alt[0]
        score = max(match[1], alt[1] if alt else 0)
        if fuzz.ratio(n, key) >= 70:
            return LabelMapping(label, _SYN_INDEX[key], "fuzzy", round(score / 100 * 0.9, 3))
    return LabelMapping(label, None, "unmapped", 0.0)


def unit_multiplier(unit: str) -> float | None:
    return UNIT_MULTIPLIERS.get(" ".join(unit.lower().replace("'", "").split()))


def spread_package(rows: list[tuple[str, float]], unit: str) -> tuple[dict[str, float], list[dict], list[dict]]:
    """Map (label, value) rows to canonical items in USD millions.

    Returns (values, mapping, issues).
    """
    mult = unit_multiplier(unit)
    issues: list[dict] = []
    if mult is None:
        issues.append(dict(severity="high", issue_type="unknown_unit", item=None, detail=f"Unrecognised unit '{unit}'; values not scaled"))
        mult = 1.0
    values: dict[str, float] = {}
    mapping: list[dict] = []
    for label, value in rows:
        m = map_label(label)
        mapping.append(dict(label=label, item=m.item, method=m.method, confidence=m.confidence))
        if m.item is None:
            issues.append(dict(severity="watch", issue_type="unmapped_label", item=None, detail=f"Line item '{label}' not mapped"))
            continue
        if m.item in values:
            issues.append(dict(severity="watch", issue_type="duplicate_item", item=m.item, detail=f"'{label}' maps to {m.item}, already present; first value kept"))
            continue
        values[m.item] = float(value) * mult
    for req in REQUIRED:
        if req not in values:
            issues.append(dict(severity="high", issue_type="missing_item", item=req, detail=f"Required item '{CANONICAL_ITEMS[req]['label']}' missing"))
    return values, mapping, issues
