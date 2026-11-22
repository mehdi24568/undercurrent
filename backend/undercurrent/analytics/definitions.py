"""Financial calculation registry: one definition per material metric, and traces that recompute them.

A trace re-derives a metric for one obligor and period from the stored statement values (the inputs
the bank received), shows each input with its period and source document, applies the formula, and
compares the result with the value the analytics stored. ``reproduced`` is False if they differ.

Units: amounts in USD m; ratios as fractions (0.25 = 25%); multiples in x; days in days.
LTM = sum of the last four quarters (all four must be present, otherwise the metric is missing).
"""

from __future__ import annotations

import math

import pandas as pd

METRICS: dict[str, dict] = {
    "lev_adj": dict(label="Net leverage (covenant basis)", unit="x", kind="calculated", availability="reported",
                    formula="(total debt − cash) / LTM adjusted EBITDA; 25x cap when LTM adjusted EBITDA ≤ 0",
                    inputs=["total_debt", "cash", "adjusted_ebitda×4q"], note="Falls back to fund-reported leverage when no package is available."),
    "lev_rep": dict(label="Net leverage (reported EBITDA)", unit="x", kind="calculated", availability="reported",
                    formula="(total debt − cash) / LTM reported EBITDA", inputs=["total_debt", "cash", "ebitda×4q"]),
    "icr": dict(label="Interest cover (covenant basis)", unit="x", kind="calculated", availability="reported",
                formula="LTM adjusted EBITDA / LTM (cash + PIK interest); 20x cap", inputs=["adjusted_ebitda×4q", "interest_cash×4q", "interest_pik×4q"]),
    "cash_icr": dict(label="Cash runway", unit="quarters of interest", kind="calculated", availability="reported",
                     formula="cash / quarterly cash interest", inputs=["cash", "interest_cash"]),
    "margin": dict(label="EBITDA margin", unit="%", kind="calculated", availability="reported", formula="LTM EBITDA / LTM revenue",
                   inputs=["ebitda×4q", "revenue×4q"]),
    "rev_growth_yoy": dict(label="Revenue growth", unit="%", kind="calculated", availability="reported",
                           formula="LTM revenue / LTM revenue four quarters earlier − 1", inputs=["revenue×8q"]),
    "ebitda_growth_yoy": dict(label="EBITDA growth", unit="%", kind="calculated", availability="reported",
                              formula="(LTM EBITDA − LTM EBITDA four quarters earlier) / |LTM EBITDA four quarters earlier|", inputs=["ebitda×8q"]),
    "dso": dict(label="Days sales outstanding", unit="days", kind="calculated", availability="reported",
                formula="receivables / quarterly revenue × 91", inputs=["receivables", "revenue"]),
    "addback_share": dict(label="EBITDA add-backs share", unit="%", kind="calculated", availability="reported",
                          formula="LTM add-backs / LTM adjusted EBITDA", inputs=["ebitda_addbacks×4q", "adjusted_ebitda×4q"]),
    "ocf_conversion": dict(label="Cash conversion", unit="%", kind="calculated", availability="reported",
                           formula="LTM operating cash flow / LTM EBITDA", inputs=["operating_cash_flow×4q", "ebitda×4q"]),
    "cash_bridge_gap": dict(label="Unexplained cash movement", unit="% of revenue", kind="calculated", availability="reported",
                            formula="[Δcash₄q − (LTM OCF − LTM capex + Δdebt₄q − LTM PIK interest)] / LTM revenue",
                            inputs=["cash (t, t−4)", "total_debt (t, t−4)", "operating_cash_flow×4q", "capex×4q", "interest_pik×4q", "revenue×4q"]),
    "equity_ratio": dict(label="Equity / assets", unit="%", kind="calculated", availability="reported", formula="equity / total assets",
                         inputs=["equity", "total_assets"]),
    "headroom_min": dict(label="Covenant headroom", unit="%", kind="calculated", availability="reported",
                         formula="min[(max leverage − leverage) / max leverage, (cover − min cover) / min cover]; max leverage steps down 0.25x a year, plus waiver resets",
                         inputs=["lev_adj", "icr", "covenant terms (loan system)", "waiver events"]),
    "rcf_utilization": dict(label="Revolver utilisation", unit="%", kind="observed", availability="real-time",
                            formula="drawn / commitment on our revolving facilities", inputs=["loan system balances"]),
    "direct_ead": dict(label="Direct EAD", unit="USD m", kind="calculated", availability="real-time",
                       formula="Σ facilities: drawn + 50% × undrawn (revolvers); drawn (term loans)", inputs=["loan system balances"]),
    "lt_ead": dict(label="Look-through EAD", unit="USD m", kind="calculated", availability="reported",
                   formula="Σ funds: our back-leverage EAD × borrower par / fund pool par", inputs=["fund look-through reports", "loan system"]),
    "pd_12m": dict(label="12-month PD", unit="%", kind="model", availability="model",
                   formula="Calibrated discrete-time hazard GBM: 1 − Π(1 − h_k), k = 1…4", inputs=["knowledge-frame features"]),
}


def _ltm(s: pd.DataFrame, item: str, period: str, lag: int = 0) -> tuple[float | None, list[dict]]:
    periods = list(s.index)
    if period not in periods:
        return None, []
    i = periods.index(period) - lag
    if i - 3 < 0:
        return None, []
    rows = s.iloc[i - 3:i + 1]
    vals = rows[item] if item in rows.columns else pd.Series([None] * 4)
    parts = [dict(item=item, period=p, value=None if pd.isna(v) else float(v)) for p, v in vals.items()]
    if any(p["value"] is None for p in parts):
        return None, parts
    return float(sum(p["value"] for p in parts)), parts


def trace_statement_metric(statements: pd.DataFrame, gid: int, period: str, key: str, stored: float | None) -> dict:
    """Recompute one statement-based metric from the received package values."""
    st = statements[statements["group_id"] == gid].sort_values("period").set_index("period")
    d = METRICS.get(key, {})
    out = dict(key=key, group_id=gid, period=period, label=d.get("label", key), unit=d.get("unit"), formula=d.get("formula"),
               kind=d.get("kind"), inputs=[], value=None, stored=stored, reproduced=None)
    if period not in st.index:
        out["note"] = "No borrower package for this period (value may come from fund-reported metrics)."
        return out
    row = st.loc[period]

    def pt(item, p=period):
        v = st.at[p, item] if (p in st.index and item in st.columns) else None
        v = None if v is None or pd.isna(v) else float(v)
        out["inputs"].append(dict(item=item, period=p, value=v, source_document_id=_int(st.at[p, "source_document_id"]) if p in st.index else None,
                                  received=st.at[p, "received_date"] if (p in st.index and "received_date" in st.columns) else None))
        return v

    def ltm(item, lag=0):
        v, parts = _ltm(st, item, period, lag)
        for x in parts:
            x["source_document_id"] = _int(st.at[x["period"], "source_document_id"])
        out["inputs"].extend(parts)
        return v

    val = None
    if key in ("lev_adj", "lev_rep"):
        debt, cash = pt("total_debt"), pt("cash")
        e = ltm("adjusted_ebitda" if key == "lev_adj" else "ebitda")
        if None not in (debt, cash, e):
            val = min(max((debt - cash) / e, -5), 25) if e > 0 else 25.0
    elif key == "icr":
        e, ic, ip = ltm("adjusted_ebitda"), ltm("interest_cash"), ltm("interest_pik")
        if None not in (e, ic, ip):
            val = min(max(e / (ic + ip), -5), 20) if (ic + ip) else 20.0
    elif key == "cash_icr":
        c, i = pt("cash"), pt("interest_cash")
        if None not in (c, i):
            val = min(max(c / i, 0), 40) if i else 40.0
    elif key == "margin":
        e, r = ltm("ebitda"), ltm("revenue")
        if None not in (e, r) and r:
            val = e / r
    elif key == "rev_growth_yoy":
        r, r0 = ltm("revenue"), ltm("revenue", lag=4)
        if None not in (r, r0) and r0:
            val = r / r0 - 1
    elif key == "dso":
        ar, rv = pt("receivables"), pt("revenue")
        if None not in (ar, rv) and rv:
            val = ar / rv * 91
    elif key == "addback_share":
        ab, ae = ltm("ebitda_addbacks"), ltm("adjusted_ebitda")
        if None not in (ab, ae):
            val = min(max(ab / ae, 0), 1) if ae > 0 else 1.0
    elif key == "ocf_conversion":
        o, e = ltm("operating_cash_flow"), ltm("ebitda")
        if None not in (o, e):
            val = min(max(o / e, -3), 3) if e > 0 else -1.0
    elif key == "equity_ratio":
        eq, ta = pt("equity"), pt("total_assets")
        if None not in (eq, ta) and ta:
            val = min(max(eq / ta, -2), 1)
    elif key == "cash_bridge_gap":
        periods = list(st.index)
        i = periods.index(period)
        if i >= 4:
            p0 = periods[i - 4]
            c1, c0, d1, d0 = pt("cash"), pt("cash", p0), pt("total_debt"), pt("total_debt", p0)
            o, cx, pk, rv = ltm("operating_cash_flow"), ltm("capex"), ltm("interest_pik"), ltm("revenue")
            if None not in (c1, c0, d1, d0, o, cx, pk, rv) and rv:
                val = min(max(((c1 - c0) - (o - cx + (d1 - d0) - pk)) / rv, -1), 1)
    else:
        out["note"] = "This metric is not statement-based; see its definition."
        return out
    out["value"] = val
    if val is not None and stored is not None and not (isinstance(stored, float) and math.isnan(stored)):
        out["reproduced"] = abs(val - stored) <= 1e-6 * max(1.0, abs(stored))
    out["quality_status"] = row.get("quality_status")
    return out


def _int(v):
    try:
        return None if v is None or pd.isna(v) else int(v)
    except (TypeError, ValueError):
        return None
