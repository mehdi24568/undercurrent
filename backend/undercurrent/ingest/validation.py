"""Data-quality rules for spread financial statements."""

from __future__ import annotations

import math

IDENTITIES = [
    ("gross_profit", ["revenue", "-cogs"], "Gross profit = revenue − COGS"),
    ("ebit", ["ebitda", "-d_and_a"], "EBIT = EBITDA − D&A"),
    ("adjusted_ebitda", ["ebitda", "ebitda_addbacks"], "Adjusted EBITDA = EBITDA + add-backs"),
    ("total_assets", ["payables", "total_debt", "other_liabilities", "equity"], "Assets = payables + debt + other liabilities + equity"),
]
JUMP_ITEMS = ["revenue", "ebitda", "cash", "total_debt", "total_assets", "receivables"]


def check_statement(values: dict[str, float], tolerance: float = 0.02, abs_floor: float = 0.05) -> list[dict]:
    """Accounting identity and sign checks. Values in USD m; `abs_floor` ignores rounding noise on tiny figures."""
    issues: list[dict] = []
    for target, parts, desc in IDENTITIES:
        if target not in values or any(p.lstrip("-") not in values for p in parts):
            continue
        rhs = sum(-values[p[1:]] if p.startswith("-") else values[p] for p in parts)
        lhs = values[target]
        scale = max(abs(lhs), abs(rhs), 1e-6)
        if abs(lhs - rhs) > max(tolerance * scale, abs_floor):
            issues.append(dict(severity="watch", issue_type="identity_break", item=target,
                               detail=f"{desc} does not hold: {lhs:,.2f} vs {rhs:,.2f}"))
    for item in ("revenue", "total_assets"):
        if item in values and values[item] <= 0:
            issues.append(dict(severity="high", issue_type="sign_error", item=item, detail=f"{item} is not positive"))
    for item in ("cash", "total_debt"):
        if item in values and values[item] < 0:
            issues.append(dict(severity="high", issue_type="sign_error", item=item, detail=f"{item} is negative"))
    return issues


def detect_unit_errors(series: dict[str, list[float | None]]) -> list[tuple[int, str, float]]:
    """Find isolated values ~1000x their neighbours (a classic thousands/millions slip).

    Returns (position, item, correction_factor) tuples.
    """
    out: list[tuple[int, str, float]] = []
    for item, xs in series.items():
        if item not in JUMP_ITEMS:
            continue
        for i, x in enumerate(xs):
            if x is None or x == 0 or math.isnan(x):
                continue
            neigh = [xs[j] for j in (i - 1, i + 1) if 0 <= j < len(xs) and xs[j] not in (None, 0) and not math.isnan(xs[j])]
            if not neigh:
                continue
            ratios = [abs(x / n) for n in neigh]
            if all(300 <= r <= 3000 for r in ratios):
                out.append((i, item, 1e-3))
            elif all(1 / 3000 <= r <= 1 / 300 for r in ratios):
                out.append((i, item, 1e3))
    return out
