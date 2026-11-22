"""Metrics panels, one row per (obligor group, quarter).

Two views are built:

* the **effective panel** (``compute_panel``): row *t* describes quarter *t* using information
  *about* periods ≤ *t*, whenever it arrived. Used for statement-period history only.
* the **knowledge frame** (``knowledge_frame``): row *t* holds what the bank actually *had* at the
  decision date: quarter end for history, the knowledge date for the current quarter. Reported
  information (borrower packages, fund reports, and the covenant tests and reconciliations built
  on them) comes from the latest period whose package or report had been *received* by then (an
  as-of join on recorded time). Loan-system balances, events, registry filings and market rates
  are real-time. Models, signals and dossiers use this frame, so evaluation has no look-ahead
  from reporting lags.

Sections: spread-statement ratios, fund look-through metrics, our exposure, covenant headroom,
debt-schedule reconciliation (hidden-leverage tests), network/sponsor contagion features,
event counts, macro, labels.
"""

from __future__ import annotations

import re
from collections import defaultdict

import numpy as np
import pandas as pd

from .book import Book, shift_period

FLOW_ITEMS = ["revenue", "ebitda", "ebitda_addbacks", "adjusted_ebitda", "interest_cash", "interest_pik", "capex",
              "operating_cash_flow", "tax", "net_income"]
RCF = "Revolving credit facility"
CCF_UNDRAWN = 0.5

INSTRUMENT_CATEGORY = {
    "unitranche": "unitranche", "unitranche term loan": "unitranche", "first lien term loan": "tlb",
    "first lien term loan b": "tlb", "term loan b": "tlb", "term loan a": "tla", "revolving credit facility": "rcf",
    "senior unsecured notes": "notes", "receivables purchase facility": "rpa", "receivables spv term loan": "spv",
}


def _norm(s: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9 ]+", " ", str(s).lower()).split())


def _div(a, b, fill=np.nan):
    """a / b; `fill` only where the denominator is a true zero. Missing inputs stay missing."""
    a = np.asarray(a, dtype=float)
    b = np.asarray(b, dtype=float)
    with np.errstate(divide="ignore", invalid="ignore"):
        out = np.where(np.isfinite(b) & (b != 0), a / b, np.where(b == 0, fill, np.nan))
        out = np.where(np.isfinite(a) | (b == 0), out, np.nan)
    return out


def statement_metrics(book: Book) -> pd.DataFrame:
    st = book.statements
    if st.empty:
        return pd.DataFrame()
    st = st.copy()
    if "received_date" not in st.columns:
        st["received_date"] = None
    # packages without a recorded date (legacy data) are assumed received 45 days after period end
    from .book import add_days, period_end
    st["received_date"] = [r if isinstance(r, str) and r else add_days(period_end(p), 45) for r, p in zip(st["received_date"], st["period"], strict=True)]
    cols = ["group_id", "period", "quality_status", "id", "source_document_id", "received_date"] + [c for c in st.columns if c in set(FLOW_ITEMS) | {
        "cash", "receivables", "inventory", "payables", "total_debt", "equity", "total_assets", "other_liabilities", "d_and_a", "cogs"}]
    df = st[cols].sort_values(["group_id", "period"]).reset_index(drop=True)
    df = df.rename(columns={"id": "statement_id", "source_document_id": "statement_doc", "received_date": "stmt_received"})
    g = df.groupby("group_id", sort=False)
    for c in FLOW_ITEMS:
        df[f"ltm_{c}"] = g[c].transform(lambda s: s.rolling(4, min_periods=4).sum())
    g = df.groupby("group_id", sort=False)
    for c in ["ltm_revenue", "ltm_ebitda", "ltm_adjusted_ebitda", "receivables", "revenue", "cash", "total_debt"]:
        df[f"{c}_l4"] = g[c].shift(4)
    interest = df["ltm_interest_cash"] + df["ltm_interest_pik"]
    df["ltm_interest"] = interest
    df["net_debt"] = df["total_debt"] - df["cash"]
    df["lev_adj_stmt"] = np.clip(np.where(df["ltm_adjusted_ebitda"] > 0, _div(df["net_debt"], df["ltm_adjusted_ebitda"]), 25.0), -5, 25)
    df["lev_rep"] = np.clip(np.where(df["ltm_ebitda"] > 0, _div(df["net_debt"], df["ltm_ebitda"]), 25.0), -5, 25)
    df["icr_stmt"] = np.clip(_div(df["ltm_adjusted_ebitda"], interest, 20.0), -5, 20)
    df["icr_rep"] = np.clip(_div(df["ltm_ebitda"], interest, 20.0), -5, 20)
    df["cash_icr"] = np.clip(_div(df["cash"], df["interest_cash"], 40.0), 0, 40)
    df["margin"] = _div(df["ltm_ebitda"], df["ltm_revenue"])
    df["rev_growth_yoy"] = _div(df["ltm_revenue"], df["ltm_revenue_l4"]) - 1
    df["ebitda_growth_yoy"] = np.clip(_div(df["ltm_ebitda"] - df["ltm_ebitda_l4"], np.abs(df["ltm_ebitda_l4"])), -3, 3)
    df["dso"] = _div(df["receivables"], df["revenue"]) * 91
    df["dso_change_4q"] = df["dso"] - df.groupby("group_id", sort=False)["dso"].shift(4)
    df["ar_minus_rev_growth"] = np.clip((_div(df["receivables"], df["receivables_l4"]) - 1) - (_div(df["revenue"], df["revenue_l4"]) - 1), -2, 2)
    df["addback_share"] = np.clip(np.where(df["ltm_adjusted_ebitda"] > 0, _div(df["ltm_ebitda_addbacks"], df["ltm_adjusted_ebitda"]), 1.0), 0, 1)
    gg = df.groupby("group_id", sort=False)
    df["addback_change_4q"] = df["addback_share"] - gg["addback_share"].shift(4)
    df["ocf_conversion"] = np.clip(np.where(df["ltm_ebitda"] > 0, _div(df["ltm_operating_cash_flow"], df["ltm_ebitda"]), -1.0), -3, 3)
    df["pik_share"] = np.clip(_div(df["ltm_interest_pik"], interest, 0.0), 0, 1)
    df["lev_change_4q"] = df["lev_adj_stmt"] - gg["lev_adj_stmt"].shift(4)
    df["capex_intensity"] = _div(df["ltm_capex"], df["ltm_revenue"])
    df["capex_change_4q"] = df["capex_intensity"] - gg["capex_intensity"].shift(4)
    df["equity_ratio"] = np.clip(_div(df["equity"], df["total_assets"]), -2, 1)
    bridge = (df["cash"] - df["cash_l4"]) - (df["ltm_operating_cash_flow"] - df["ltm_capex"] + (df["total_debt"] - df["total_debt_l4"]) - df["ltm_interest_pik"])
    df["cash_bridge_gap"] = np.clip(_div(bridge, df["ltm_revenue"]), -1, 1)
    df["log_revenue"] = np.log(np.clip(df["ltm_revenue"].astype(float), 1, None))
    df["has_statement"] = 1
    keep = ["group_id", "period", "statement_id", "statement_doc", "stmt_received", "quality_status", "revenue", "ebitda", "adjusted_ebitda",
            "cash", "receivables", "total_debt", "equity", "total_assets", "interest_cash", "interest_pik",
            "ltm_revenue", "ltm_ebitda", "ltm_adjusted_ebitda", "ltm_ebitda_addbacks", "ltm_interest", "ltm_operating_cash_flow",
            "ltm_capex", "net_debt", "lev_adj_stmt", "lev_rep", "icr_stmt", "icr_rep", "cash_icr", "margin", "rev_growth_yoy",
            "ebitda_growth_yoy", "dso", "dso_change_4q", "ar_minus_rev_growth", "addback_share", "addback_change_4q",
            "ocf_conversion", "pik_share", "lev_change_4q", "capex_intensity", "capex_change_4q", "equity_ratio",
            "cash_bridge_gap", "log_revenue", "has_statement"]
    return df[keep].set_index(["group_id", "period"])


def lookthrough_metrics(book: Book) -> pd.DataFrame:
    h = book.holdings[book.holdings["group_id"].notna()].copy()
    if h.empty:
        return pd.DataFrame()
    h["group_id"] = h["group_id"].astype(int)
    h["is_spv"] = h["instrument"].str.contains("SPV", case=False)
    if "report_date" not in h.columns:
        h["report_date"] = None
    from .book import add_days, period_end
    h["report_date"] = [r if isinstance(r, str) and r else add_days(period_end(p), 45) for r, p in zip(h["report_date"], h["period"], strict=True)]
    rep = h.groupby(["group_id", "period"])["report_date"].max().rename("lt_report_date")
    base = h[~h["is_spv"]]
    agg = base.groupby(["group_id", "period"]).agg(
        n_holders=("fund_entity_id", "nunique"), mark_min=("mark", "min"), mark_mean=("mark", "mean"),
        lt_par=("par", "sum"), fund_ltm_ebitda=("ltm_ebitda", "median"), fund_net_leverage=("net_leverage", "median"),
        fund_icr=("interest_cover", "median"), pik_flag=("pik", "max"), non_accrual=("non_accrual", "max"))
    disp = base.groupby(["group_id", "period", "instrument"])["mark"].agg(lambda s: s.max() - s.min() if len(s) > 1 else 0.0)
    agg["mark_dispersion"] = disp.groupby(level=[0, 1]).max()
    spv = h[h["is_spv"]].groupby(["group_id", "period"])["par"].sum().rename("lt_spv_par")
    agg = agg.join(spv, how="outer").join(rep, how="left")
    agg["pik_flag"] = agg["pik_flag"].fillna(False).astype(float)
    agg["non_accrual"] = agg["non_accrual"].fillna(False).astype(float)
    agg["has_lookthrough"] = 1
    return agg


def exposure_metrics(book: Book) -> pd.DataFrame:
    fac = book.facilities[(book.facilities["is_ours"]) & (book.facilities["group_id"].notna())]
    if fac.empty:
        return pd.DataFrame()
    b = book.balances.merge(fac[["group_id", "facility_type"]], left_on="facility_id", right_index=True)
    b["group_id"] = b["group_id"].astype(int)
    is_rcf = b["facility_type"] == RCF
    b["ead"] = np.where(is_rcf, b["drawn"] + CCF_UNDRAWN * (b["commitment"] - b["drawn"]).clip(lower=0), b["drawn"])
    b["rcf_drawn"] = np.where(is_rcf, b["drawn"], 0.0)
    b["rcf_commit"] = np.where(is_rcf, b["commitment"], 0.0)
    agg = b.groupby(["group_id", "period"]).agg(direct_drawn=("drawn", "sum"), direct_commitment=("commitment", "sum"),
                                               direct_ead=("ead", "sum"), rcf_drawn=("rcf_drawn", "sum"),
                                               rcf_commit=("rcf_commit", "sum"), internal_grade=("internal_grade", "max"))
    agg["rcf_utilization"] = _div(agg["rcf_drawn"], agg["rcf_commit"])
    return agg


def covenant_metrics(book: Book, panel: pd.DataFrame) -> pd.DataFrame:
    fac = book.facilities[(book.facilities["is_ours"]) & (book.facilities["group_id"].notna())]
    periods = book.periods
    pidx = {p: i for i, p in enumerate(periods)}
    first_period = book.balances.groupby("facility_id")["period"].min()
    pkg: dict[int, dict] = {}
    for fid, f in fac.sort_index().iterrows():
        cov = f["covenants"] or {}
        if "max_net_leverage" in cov and int(f["group_id"]) not in pkg:
            pkg[int(f["group_id"])] = dict(cov, origin=first_period.get(fid, periods[0]), springing="test" in cov, facility_ref=f["facility_ref"])
    resets: dict[int, list[tuple[str, float]]] = defaultdict(list)
    ev = book.events[(book.events["event_type"] == "covenant_waiver") & book.events["group_id"].notna()]
    for _, e in ev.iterrows():
        m = re.search(r"reset \+([\d.]+)x", e["description"])
        if m:
            resets[int(e["group_id"])].append((e["period"], float(m.group(1))))
    out = []
    for (gid, period), row in panel.iterrows():
        c = pkg.get(gid)
        if c is None:
            continue
        years = max(0, (pidx.get(period, 0) - pidx.get(c["origin"], 0)) // 4)
        # waivers granted in period t apply from t+1 (the breach that caused them is reported at t)
        reset = sum(v for p, v in resets.get(gid, []) if p < period)
        max_lev = max(c["max_net_leverage"] - c.get("stepdown", 0.25) * years, c.get("floor", 0.0)) + reset
        min_icr = c.get("min_interest_cover", 0.0)
        tested = not (c["springing"] and (row.get("rcf_utilization") if pd.notna(row.get("rcf_utilization")) else 0) < 0.35)
        lev = row.get("lev_adj")
        icr = row.get("icr")
        lev_rep = row.get("lev_rep")
        h_lev = (max_lev - lev) / max_lev if pd.notna(lev) else np.nan
        h_icr = (icr - min_icr) / min_icr if (min_icr and pd.notna(icr)) else np.nan
        h_rep = (max_lev - lev_rep) / max_lev if pd.notna(lev_rep) else np.nan
        hm = np.nanmin([h_lev, h_icr]) if not (np.isnan(h_lev) and np.isnan(h_icr)) else np.nan
        out.append(dict(group_id=gid, period=period, cov_max_lev=max_lev, cov_min_icr=min_icr, cov_tested=float(tested),
                        headroom_lev=h_lev, headroom_icr=h_icr, headroom_min=hm if tested else np.nan,
                        headroom_reported=h_rep if tested else np.nan, cov_reset_total=reset, cov_facility=c["facility_ref"]))
    return pd.DataFrame(out).set_index(["group_id", "period"]) if out else pd.DataFrame()


SECURED_CATS = {"unitranche", "tlb", "tla", "rcf"}


def _collateral_class(desc: str) -> str:
    d = desc.lower()
    if "receivable" in d:
        return "receivables"
    if "equity interests" in d:
        return "equity_pledge"
    return "all_assets"


def reconciliation_metrics(book: Book) -> tuple[pd.DataFrame, dict]:
    """Compare claims observed elsewhere (look-through, registry) with the borrower's own debt schedule.

    Matching is by instrument category and collateral class on the same debtor entity, not by lender
    name: a club unitranche appears in a schedule under its agent only, while each club member may
    hold it and file its own lien.
    """
    ents = book.entities
    funds = book.funds
    sched = book.schedules
    if sched.empty:
        return pd.DataFrame(), {}
    sched = sched.assign(cat=sched["instrument"].map(lambda s: INSTRUMENT_CATEGORY.get(_norm(s), _norm(s))),
                         borrower_n=sched["borrower_entity"].map(_norm))
    sched_by = {k: v for k, v in sched.groupby(["group_id", "period"])}
    hold = book.holdings[book.holdings["group_id"].notna()].copy()
    hold["group_id"] = hold["group_id"].astype(int)
    hold_by = {k: v for k, v in hold.groupby(["group_id", "period"])}
    claims = book.claims[book.claims["group_id"].notna()].copy()
    claims["group_id"] = claims["group_id"].astype(int)
    claims_by = {k: v for k, v in claims.groupby("group_id")}
    top_entity = book.groups["top_entity_id"].to_dict()
    rows, detail = [], {}
    from .book import period_end
    for (gid, period), s in sched_by.items():
        pairs = set(zip(s["cat"], s["borrower_n"], strict=True))
        secured_borrowers = {b for c, b in pairs if c in SECURED_CATS}
        has_rpa = any(c == "rpa" for c, _ in pairs)
        top_n = _norm(ents.at[int(top_entity[gid]), "name"]) if pd.notna(top_entity.get(gid)) else ""
        unreported_amt, unreported_items = 0.0, []
        for _, hrow in hold_by.get((gid, period), pd.DataFrame()).iterrows():
            fund = funds.loc[hrow["fund_entity_id"]] if hrow["fund_entity_id"] in funds.index else None
            cat = INSTRUMENT_CATEGORY.get(_norm(hrow["instrument"]), _norm(hrow["instrument"]))
            bname = _norm(ents.at[int(hrow["borrower_entity_id"]), "name"]) if pd.notna(hrow["borrower_entity_id"]) else ""
            ok = (cat, bname) in pairs
            if not ok:
                unreported_amt += float(hrow["par"])
                unreported_items.append(dict(kind="lookthrough_position", fund=fund["name"] if fund is not None else "?",
                                             instrument=hrow["instrument"], borrower=ents.at[int(hrow["borrower_entity_id"]), "name"] if pd.notna(hrow["borrower_entity_id"]) else "?",
                                             amount=round(float(hrow["par"]), 2), holding_id=int(hrow["id"]),
                                             source_document_id=int(hrow["source_document_id"]) if pd.notna(hrow["source_document_id"]) else None))
        pe = period_end(period)
        unexplained = []
        for _, c in claims_by.get(gid, pd.DataFrame()).iterrows():
            if c["filed_date"] > pe or pd.isna(c["secured_party_entity_id"]):
                continue
            party = ents.loc[int(c["secured_party_entity_id"])]
            if bool(party["is_ours"]):
                continue
            debtor_n = _norm(ents.at[int(c["debtor_entity_id"]), "name"]) if pd.notna(c["debtor_entity_id"]) else ""
            cls = _collateral_class(c["collateral"])
            if cls == "all_assets" and debtor_n in secured_borrowers:
                continue  # covered by a scheduled secured facility of that debtor
            if cls == "equity_pledge" and (debtor_n == top_n or debtor_n in secured_borrowers) and secured_borrowers:
                continue  # holdco share pledge supporting scheduled secured debt
            if cls == "receivables" and has_rpa and debtor_n in {b for cc, b in pairs if cc == "rpa"}:
                continue  # disclosed receivables facility
            unexplained.append(dict(kind="registry_filing", secured_party=party["name"], party_kind=party["kind"],
                                    collateral=c["collateral"], filing_no=c["filing_no"], filed_date=c["filed_date"],
                                    debtor=ents.at[int(c["debtor_entity_id"]), "name"] if pd.notna(c["debtor_entity_id"]) else "?",
                                    claim_id=int(c["id"]), source_document_id=int(c["source_document_id"]) if pd.notna(c["source_document_id"]) else None))
        uniq_parties = sorted({u["secured_party"] for u in unexplained})
        reported_debt = float(s["outstanding"].sum())
        rows.append(dict(group_id=gid, period=period, schedule_debt=reported_debt, unreported_claims=unreported_amt,
                         unreported_claims_ratio=unreported_amt / reported_debt if reported_debt > 0 else np.nan,
                         unexplained_secured_parties=float(len(uniq_parties)),
                         receivables_claimants=float(len({u["secured_party"] for u in unexplained if "receivable" in u["collateral"].lower()}))))
        if unreported_items or unexplained:
            detail[(gid, period)] = dict(unreported=unreported_items, unexplained=unexplained, parties=uniq_parties)
    return pd.DataFrame(rows).set_index(["group_id", "period"]), detail


def event_metrics(book: Book) -> pd.DataFrame:
    ev = book.events[book.events["group_id"].notna()].copy()
    if ev.empty:
        return pd.DataFrame()
    ev["group_id"] = ev["group_id"].astype(int)
    counts = ev.groupby(["group_id", "period", "event_type"]).size().unstack(fill_value=0)
    out = []
    types = {"covenant_waiver": ("waivers_8q", 8), "covenant_breach": ("breaches_4q", 4), "late_reporting": ("late_reporting_4q", 4),
             "management_change": ("mgmt_change_4q", 4), "pik_toggle": ("pik_events_4q", 4), "revolver_full_draw": ("rcf_full_draw_4q", 4),
             "equity_injection": ("equity_injection_4q", 4)}
    periods = book.periods
    for gid in counts.index.get_level_values(0).unique():
        sub = counts.loc[gid].reindex(periods, fill_value=0)
        res = pd.DataFrame(index=periods)
        for et, (name, w) in types.items():
            col = sub[et] if et in sub.columns else pd.Series(0, index=periods)
            res[name] = col.rolling(w, min_periods=1).sum().values
        res["group_id"] = gid
        res["period"] = periods
        out.append(res)
    return pd.concat(out).set_index(["group_id", "period"])


def compute_panel(book: Book) -> tuple[pd.DataFrame, dict]:
    sm = statement_metrics(book)
    lt = lookthrough_metrics(book)
    ex = exposure_metrics(book)
    idx = sm.index.union(lt.index).union(ex.index)
    panel = pd.DataFrame(index=idx)
    panel = panel.join(sm).join(lt).join(ex)
    panel = panel[panel.index.get_level_values(1) <= book.as_of].sort_index()
    panel["has_statement"] = panel["has_statement"].fillna(0)
    panel["has_lookthrough"] = panel["has_lookthrough"].fillna(0)
    # recorded time of the reported information in this row: the borrower package, else the fund report
    panel["reported_at"] = panel["stmt_received"].where(panel["has_statement"] == 1, panel.get("lt_report_date"))
    # best-available leverage / coverage: borrower package first, then fund-reported metrics
    panel["lev_adj"] = np.clip(panel["lev_adj_stmt"].where(panel["has_statement"] == 1, panel["fund_net_leverage"]), -5, 25)
    panel["icr"] = np.clip(panel["icr_stmt"].where(panel["has_statement"] == 1, panel["fund_icr"]), -5, 20)
    panel["ltm_adj_ebitda_best"] = panel["ltm_adjusted_ebitda"].where(panel["has_statement"] == 1, panel["fund_ltm_ebitda"])
    g = panel.groupby(level=0, sort=False)
    panel["lev_change_4q"] = panel["lev_change_4q"].where(panel["has_statement"] == 1, panel["lev_adj"] - g["lev_adj"].shift(4))
    fund_e = panel["fund_ltm_ebitda"]
    panel["ebitda_growth_yoy"] = panel["ebitda_growth_yoy"].where(panel["has_statement"] == 1,
                                                                    np.clip(_div(fund_e - g["fund_ltm_ebitda"].shift(4), np.abs(g["fund_ltm_ebitda"].shift(4))), -3, 3))
    panel["log_revenue"] = panel["log_revenue"].where(panel["has_statement"] == 1, np.log(np.clip(fund_e.astype(float) * 7.0, 1, None)))
    cov = covenant_metrics(book, panel)
    if not cov.empty:
        panel = panel.join(cov)
    rec, rec_detail = reconciliation_metrics(book)
    if not rec.empty:
        panel = panel.join(rec)
    evm = event_metrics(book)
    if not evm.empty:
        panel = panel.join(evm)
        for c in evm.columns:
            panel[c] = panel[c].fillna(0)
    # macro
    m = book.macro
    per = panel.index.get_level_values(1)
    panel["base_rate"] = m["base_rate"].reindex(per).values
    panel["gdp_yoy"] = m["gdp_yoy"].reindex(per).values
    panel["hy_spread"] = m["hy_spread_bp"].reindex(per).values
    panel["base_rate_change_4q"] = panel["base_rate"] - m["base_rate"].reindex([shift_period(p, -4) for p in per]).values
    # group attributes
    gr = book.groups
    gids = panel.index.get_level_values(0)
    panel["sector"] = gr["sector"].reindex(gids).values
    panel["sponsored"] = gr["sponsor_id"].reindex(gids).notna().astype(float).values
    panel["bank_direct"] = gr["bank_direct"].reindex(gids).astype(float).values
    # network & sponsor features
    panel = network_metrics(book, panel)
    # labels
    dp = gr["default_period"].reindex(gids).values
    pervals = per.values
    alive = np.array([(d is None or (isinstance(d, float) and np.isnan(d)) or p < d) for p, d in zip(pervals, dp, strict=True)])
    panel["alive"] = alive.astype(float)
    panel["default_period"] = dp
    def horizon(p, d):
        if d is None or (isinstance(d, float) and np.isnan(d)) or d <= p:
            return np.nan
        y1, q1, y2, q2 = int(p[:4]), int(p[-1]), int(d[:4]), int(d[-1])
        return (y2 * 4 + q2) - (y1 * 4 + q1)
    panel["quarters_to_default"] = [horizon(p, d) for p, d in zip(pervals, dp, strict=True)]
    panel["default_in_4q"] = ((panel["quarters_to_default"] >= 1) & (panel["quarters_to_default"] <= 4)).astype(float)
    return panel, rec_detail


# Information available in real time at the decision date (loan system, servicing events, market rates,
# static attributes, labels). Everything else in the panel is *reported* and arrives with a lag.
REALTIME_COLS = {
    "direct_drawn", "direct_commitment", "direct_ead", "rcf_drawn", "rcf_commit", "internal_grade", "rcf_utilization",
    "late_reporting_4q", "mgmt_change_4q", "pik_events_4q", "rcf_full_draw_4q", "equity_injection_4q",
    "base_rate", "hy_spread", "base_rate_change_4q", "sector", "sponsored", "bank_direct",
    "alive", "default_period", "quarters_to_default", "default_in_4q",
}
NETWORK_COLS = {"customer_distress", "n_key_customers", "key_customer_max_share", "sponsor_defaults_8q"}
LAGGED_MACRO = {"gdp_yoy"}  # published after quarter end: use the previous quarter's print


def knowledge_frame(book: Book, panel: pd.DataFrame) -> pd.DataFrame:
    """As-of join on recorded time: for each (group, decision quarter t), reported columns come from the
    latest period s ≤ t whose package/report was received by the decision date (quarter end for history,
    the knowledge date for the current quarter). Adds ``reported_period``, ``reported_at`` and
    ``info_age_q`` (t − s, in quarters)."""
    from .book import period_end
    kd = book.knowledge_date or period_end(book.as_of)
    reported = [c for c in panel.columns if c not in REALTIME_COLS and c not in NETWORK_COLS and c not in LAGGED_MACRO]
    src: list[tuple[int, str] | None] = []
    for gid, sub in panel.groupby(level=0, sort=False):
        periods = list(sub.index.get_level_values(1))
        recs = list(sub["reported_at"])
        for t in periods:
            cutoff = kd if t == book.as_of else period_end(t)
            best = None
            for s, r in zip(periods, recs, strict=True):
                if s > t:
                    break
                if isinstance(r, str) and r <= cutoff:
                    best = s
            src.append((gid, best) if best is not None else None)
    out = panel.copy()
    filler = (-1, "0000Q0")
    vals = panel[reported].reindex([k if k is not None else filler for k in src])
    for c in reported:
        out[c] = vals[c].to_numpy()
    out["reported_period"] = [k[1] if k is not None else None for k in src]
    t_n = np.array([int(p[:4]) * 4 + int(p[-1]) for p in out.index.get_level_values(1)])
    s_n = np.array([int(k[1][:4]) * 4 + int(k[1][-1]) if k is not None else np.nan for k in src], dtype=float)
    out["info_age_q"] = t_n - s_n
    out["has_statement"] = out["has_statement"].fillna(0)
    out["has_lookthrough"] = out["has_lookthrough"].fillna(0)
    per = out.index.get_level_values(1)
    out["gdp_yoy"] = book.macro["gdp_yoy"].reindex([shift_period(p, -1) for p in per]).to_numpy()
    return network_metrics(book, out)


def network_metrics(book: Book, panel: pd.DataFrame) -> pd.DataFrame:
    gr = book.groups
    tl = book.trade.dropna(subset=["supplier_group_id", "customer_group_id"])
    customers: dict[int, list[tuple[int, float]]] = defaultdict(list)
    for _, r in tl.iterrows():
        if int(r["supplier_group_id"]) != int(r["customer_group_id"]):
            customers[int(r["supplier_group_id"])].append((int(r["customer_group_id"]), float(r["share"])))
    dp = gr["default_period"].to_dict()
    lev = panel["lev_adj"].to_dict()
    icr = panel["icr"].to_dict()

    def distressed(c: int, p: str) -> float:
        d = dp.get(c)
        if isinstance(d, str) and d <= p and d > shift_period(p, -8):
            return 1.0
        lv, ic = lev.get((c, p)), icr.get((c, p))
        if (lv is not None and pd.notna(lv) and lv > 7) or (ic is not None and pd.notna(ic) and ic < 1.2):
            return 0.5
        return 0.0

    sponsor_of = gr["sponsor_id"].to_dict()
    sponsor_defaults: dict[int, list[str]] = defaultdict(list)
    for gid, d in dp.items():
        if isinstance(d, str) and pd.notna(sponsor_of.get(gid)):
            sponsor_defaults[int(sponsor_of[gid])].append(d)
    cd, nk, mx, sd = [], [], [], []
    for gid, p in panel.index:
        cs = customers.get(gid, [])
        cd.append(sum(w * distressed(c, p) for c, w in cs))
        nk.append(float(sum(1 for _, w in cs if w >= 0.2)))
        mx.append(max((w for _, w in cs), default=0.0))
        sp = sponsor_of.get(gid)
        if sp is not None and pd.notna(sp):
            lo = shift_period(p, -8)
            sd.append(float(sum(1 for d in sponsor_defaults[int(sp)] if lo < d <= p and dp.get(gid) != d)))
        else:
            sd.append(0.0)
    panel["customer_distress"] = cd
    panel["n_key_customers"] = nk
    panel["key_customer_max_share"] = mx
    panel["sponsor_defaults_8q"] = sd
    return panel
