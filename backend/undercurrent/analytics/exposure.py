"""Exposure aggregation: direct, look-through (fund finance) and connected-group views.

Definitions (USD m; every figure is reproducible with ``exposure_trace`` / ``book_reconciliation``):

* **Direct EAD** = drawn + CCF × undrawn for revolving facilities (CCF 50%); term loans: drawn.
  Facilities in status performing or default count; repaid/closed do not.
* **Back-leverage EAD** (our facility to a financed fund) uses the same rule (it is a revolving
  borrowing-base facility).
* **Look-through EAD** (pro-rata look-through in the spirit of the Basel large-exposures framework):
  each fund's back-leverage EAD is allocated to the fund's positions pro rata to par:
  ``LT_i = BL_EAD_f × par_i / Σ par_f``. **All** positions are in the pool, including non-accrual
  ones (flagged), because our claim is secured by the whole pool. Positions on names that are not
  (yet) resolved to an entity keep their allocation in an **unallocated** line, so
  Σ allocated + unallocated = Σ back-leverage EAD.
* **Book total** = Σ direct EAD + Σ allocated look-through + unallocated look-through. Distinct claims
  on the same borrower (a direct loan and a fund's loan) are both exposure and are added; nothing is
  counted twice because each back-leverage facility is allocated exactly once.
* **Connected groups**: control relationships are already merged into obligor groups (ownership > 50%);
  economic interdependence links groups when one depends on the other for ≥ a configurable share of
  revenue (default 50%). Groups are compared with Tier 1 capital thresholds (10% large exposure,
  25% limit). Group totals are a view and are never added to the book total.
"""

from __future__ import annotations

from collections import defaultdict

import pandas as pd

from .book import Book

CCF = 0.5
LGD_BY_SENIORITY = {"super_senior": 0.25, "1L": 0.35, "2L": 0.55, "UNS": 0.60}
LT_LGD = 0.40
LARGE_EXPOSURE = 0.10
LIMIT = 0.25


def _ead(drawn: float, commit: float, is_rcf: bool) -> float:
    return drawn + CCF * max(commit - drawn, 0.0) if is_rcf else drawn


def fund_positions(book: Book, period: str) -> pd.DataFrame:
    h = book.holdings[book.holdings["period"] == period]
    pool = h.groupby("fund_entity_id")["par"].sum()
    nobl = h.groupby("fund_entity_id")["group_id"].nunique()
    bal = book.balances[book.balances["period"] == period].set_index("facility_id")
    rows = []
    for fid, f in book.funds.iterrows():
        if not f["financed"] or f["bl_facility_id"] is None or pd.isna(f["bl_facility_id"]):
            continue
        b = bal.loc[int(f["bl_facility_id"])] if int(f["bl_facility_id"]) in bal.index else None
        drawn = float(b["drawn"]) if b is not None else 0.0
        commit = float(b["commitment"]) if b is not None else 0.0
        p = float(pool.get(fid, 0.0))
        rows.append(dict(fund_entity_id=fid, name=f["name"], manager=f["manager"], pool_par=p, obligors=int(nobl.get(fid, 0)),
                         bl_drawn=drawn, bl_commitment=commit, bl_ead=_ead(drawn, commit, True), advance_rate=f["advance_rate"],
                         bank_share=f["bank_share"], senior_leverage=p * f["advance_rate"],
                         equity_cushion=p * (1 - f["advance_rate"]), facility_id=int(f["bl_facility_id"])))
    return pd.DataFrame(rows).set_index("fund_entity_id") if rows else pd.DataFrame()


def current_exposures(book: Book, period: str | None = None) -> pd.DataFrame:
    period = period or book.as_of
    fac = book.facilities[(book.facilities["is_ours"]) & (book.facilities["group_id"].notna())]
    bal = book.balances[book.balances["period"] == period].merge(fac[["group_id", "facility_type", "seniority", "collateral"]],
                                                                  left_on="facility_id", right_index=True)
    rows: dict[int, dict] = defaultdict(lambda: dict(direct_drawn=0.0, direct_commitment=0.0, direct_ead=0.0, lt_ead=0.0, lt_par=0.0,
                                                    lgd_num=0.0, facilities=0, funds=[]))
    for _, b in bal.iterrows():
        if b["status"] != "performing" and b["status"] != "default":
            continue
        gid = int(b["group_id"])
        is_rcf = b["facility_type"] == "Revolving credit facility"
        e = _ead(float(b["drawn"]), float(b["commitment"]), is_rcf)
        r = rows[gid]
        r["direct_drawn"] += float(b["drawn"])
        r["direct_commitment"] += float(b["commitment"])
        r["direct_ead"] += e
        sen = "super_senior" if "super senior" in str(b["collateral"]).lower() else b["seniority"]
        r["lgd_num"] += e * LGD_BY_SENIORITY.get(sen, 0.45)
        r["facilities"] += 1
    fp = fund_positions(book, period)
    h = book.holdings[(book.holdings["period"] == period) & book.holdings["group_id"].notna()]
    for _, x in h.iterrows():
        fid = x["fund_entity_id"]
        if fid not in fp.index or fp.at[fid, "pool_par"] <= 0:
            continue
        share = float(x["par"]) / fp.at[fid, "pool_par"]
        lt = fp.at[fid, "bl_ead"] * share
        r = rows[int(x["group_id"])]
        r["lt_ead"] += lt
        r["lt_par"] += float(x["par"])
        r["lgd_num"] += lt * LT_LGD
        r["funds"].append(dict(fund_entity_id=int(fid), fund=fp.at[fid, "name"], par=round(float(x["par"]), 3), lt_ead=round(lt, 3),
                               instrument=x["instrument"], mark=round(float(x["mark"]), 2), non_accrual=bool(x["non_accrual"])))
    out = []
    for gid, r in rows.items():
        total = r["direct_ead"] + r["lt_ead"]
        if total <= 0:
            continue
        out.append(dict(group_id=gid, direct_drawn=r["direct_drawn"], direct_commitment=r["direct_commitment"], direct_ead=r["direct_ead"],
                        lt_ead=r["lt_ead"], lt_par=r["lt_par"], total_ead=total, lgd=r["lgd_num"] / total if total else LT_LGD,
                        facilities=r["facilities"], funds=r["funds"]))
    df = pd.DataFrame(out).set_index("group_id")
    g = book.groups.reindex(df.index)
    df["name"] = g["name"]
    df["sector"] = g["sector"]
    df["country"] = g["country"]
    df["sponsor_id"] = g["sponsor_id"]
    df["status"] = g["status"]
    return df


def lookthrough_history(book: Book) -> pd.DataFrame:
    """Look-through EAD by (group, period) for timeline charts."""
    allh = book.holdings.copy()
    allh["pool"] = allh.groupby(["fund_entity_id", "period"])["par"].transform("sum")
    h = allh[allh["group_id"].notna()].copy()
    h["share"] = h["par"] / h["pool"]
    bl = book.funds.dropna(subset=["bl_facility_id"])
    bal = book.balances[book.balances["facility_id"].isin(bl["bl_facility_id"].astype(int))].copy()
    fid_of = {int(v): k for k, v in bl["bl_facility_id"].items()}
    bal["fund_entity_id"] = bal["facility_id"].map(fid_of)
    bal["ead"] = bal["drawn"] + CCF * (bal["commitment"] - bal["drawn"]).clip(lower=0)
    h = h.merge(bal[["fund_entity_id", "period", "ead"]], on=["fund_entity_id", "period"], how="left")
    h["lt_ead"] = h["share"] * h["ead"].fillna(0)
    return h.groupby(["group_id", "period"])["lt_ead"].sum().rename("lt_ead").to_frame()


def connected_groups(book: Book, exp: pd.DataFrame, threshold: float = 0.5) -> list[dict]:
    parent = {gid: gid for gid in exp.index}

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    basis: dict[frozenset, dict] = {}
    tl = book.trade.dropna(subset=["supplier_group_id", "customer_group_id"])
    for _, r in tl.iterrows():
        s, c = int(r["supplier_group_id"]), int(r["customer_group_id"])
        if s in parent and c in parent and s != c and float(r["share"]) >= threshold:
            parent[find(s)] = find(c)
            basis[frozenset((s, c))] = dict(supplier=s, customer=c, share=float(r["share"]))
    comps: dict[int, list[int]] = defaultdict(list)
    for gid in exp.index:
        comps[find(gid)].append(gid)
    out = []
    t1 = book.tier1_capital
    for members in comps.values():
        total = float(exp.loc[members, "total_ead"].sum())
        direct = float(exp.loc[members, "direct_ead"].sum())
        links = [v for k, v in basis.items() if k <= set(members)]
        lead = max(members, key=lambda m: exp.at[m, "total_ead"])
        out.append(dict(lead_group_id=int(lead), name=str(exp.at[lead, "name"]) + (" (connected group)" if len(members) > 1 else ""),
                        members=[int(m) for m in members], total_ead=total, direct_ead=direct, lt_ead=total - direct,
                        pct_tier1=total / t1, direct_pct_tier1=direct / t1, links=links,
                        status="limit_breach" if total / t1 >= LIMIT else ("large_exposure" if total / t1 >= LARGE_EXPOSURE else "normal"),
                        hidden_by_direct_view=bool(direct / t1 < LARGE_EXPOSURE <= total / t1)))
    return sorted(out, key=lambda d: -d["total_ead"])


def hhi(weights: pd.Series) -> float:
    w = weights / weights.sum() if weights.sum() else weights
    return float((w ** 2).sum())


def concentrations(book: Book, exp: pd.DataFrame) -> dict:
    sponsors = book.entities["name"]
    def table(key: str, labeler=None) -> list[dict]:
        g = exp.groupby(key, dropna=True)[["direct_ead", "lt_ead", "total_ead"]].sum().sort_values("total_ead", ascending=False)
        tot = exp["total_ead"].sum()
        rows = []
        for k, r in g.iterrows():
            rows.append(dict(key=str(int(k)) if isinstance(k, float) else str(k), label=labeler(k) if labeler else str(k),
                             direct_ead=float(r["direct_ead"]), lt_ead=float(r["lt_ead"]), total_ead=float(r["total_ead"]),
                             share=float(r["total_ead"] / tot) if tot else 0.0,
                             obligors=int((exp[key] == k).sum())))
        return rows
    from ..ingest.taxonomy import COUNTRY_NAMES, SECTORS
    tot = exp["total_ead"]
    top10 = tot.sort_values(ascending=False).head(10).sum() / tot.sum() if tot.sum() else 0.0
    return dict(
        sector=table("sector", lambda k: SECTORS.get(k, "Unclassified")),
        country=table("country", lambda k: COUNTRY_NAMES.get(k, k)),
        sponsor=table("sponsor_id", lambda k: str(sponsors.get(int(k), "?")))[:15],
        hhi_obligor=hhi(tot), hhi_sector=hhi(exp.groupby("sector")["total_ead"].sum()),
        top10_share=float(top10),
        effective_obligors=float(1 / hhi(tot)) if hhi(tot) else 0.0,
    )


def pd_with_assumption(exp: pd.DataFrame, pd12: pd.Series) -> tuple[pd.Series, dict]:
    """One declared rule for obligors without a model PD: the median PD of scored obligors."""
    p = pd12.reindex(exp.index)
    missing = p.isna()
    fill = float(p.dropna().median()) if p.notna().any() else 0.02
    info = dict(rule="median PD of scored obligors", value=fill, obligors=int(missing.sum()),
                ead=float(exp.loc[missing, "total_ead"].sum()) if len(exp) else 0.0)
    return p.fillna(fill), info


def book_reconciliation(book: Book, exp: pd.DataFrame, period: str | None = None) -> dict:
    """Reconcile back-leverage EAD with the look-through allocated to obligors, by fund."""
    period = period or book.as_of
    fp = fund_positions(book, period)
    h = book.holdings[book.holdings["period"] == period]
    rows = []
    for fid, f in fp.iterrows():
        hf = h[h["fund_entity_id"] == fid]
        pool = float(f["pool_par"])
        resolved = hf[hf["group_id"].notna()]
        unresolved = hf[hf["group_id"].isna()]
        alloc = f["bl_ead"] * float(resolved["par"].sum()) / pool if pool > 0 else 0.0
        unalloc = f["bl_ead"] * float(unresolved["par"].sum()) / pool if pool > 0 else float(f["bl_ead"])
        rows.append(dict(fund_entity_id=int(fid), fund=f["name"], facility_id=int(f["facility_id"]), bl_drawn=float(f["bl_drawn"]),
                         bl_commitment=float(f["bl_commitment"]), bl_ead=float(f["bl_ead"]), pool_par=pool, positions=int(len(hf)),
                         non_accrual_positions=int(hf["non_accrual"].sum()), non_accrual_par=float(hf.loc[hf["non_accrual"], "par"].sum()),
                         unresolved_positions=int(len(unresolved)), unresolved_par=float(unresolved["par"].sum()),
                         allocated_ead=alloc, unallocated_ead=unalloc, check=round(float(f["bl_ead"]) - alloc - unalloc, 9)))
    alloc_total = float(sum(r["allocated_ead"] for r in rows))
    unalloc_total = float(sum(r["unallocated_ead"] for r in rows))
    lt_obligors = float(exp["lt_ead"].sum()) if len(exp) else 0.0
    direct = float(exp["direct_ead"].sum()) if len(exp) else 0.0
    return dict(period=period, funds=rows, back_leverage_ead=float(fp["bl_ead"].sum()) if len(fp) else 0.0,
                allocated_ead=alloc_total, unallocated_ead=unalloc_total, lookthrough_on_obligors=lt_obligors,
                allocation_difference=round(alloc_total - lt_obligors, 6), direct_ead=direct,
                book_total_ead=direct + lt_obligors + unalloc_total,
                formula="Book total = Σ direct EAD + Σ look-through allocated to obligors + unallocated look-through")


def exposure_trace(book: Book, gid: int, period: str | None = None) -> dict:
    """Every line behind one obligor group's exposure, with inputs, rule and result."""
    period = period or book.as_of
    fac = book.facilities[(book.facilities["is_ours"]) & (book.facilities["group_id"] == gid)]
    bal = book.balances[(book.balances["period"] == period) & (book.balances["facility_id"].isin(fac.index))]
    direct = []
    for _, b in bal.iterrows():
        f = fac.loc[b["facility_id"]]
        counted = b["status"] in ("performing", "default")
        is_rcf = f["facility_type"] == "Revolving credit facility"
        undrawn = max(float(b["commitment"]) - float(b["drawn"]), 0.0)
        ead = _ead(float(b["drawn"]), float(b["commitment"]), is_rcf) if counted else 0.0
        sen = "super_senior" if "super senior" in str(f["collateral"]).lower() else f["seniority"]
        direct.append(dict(facility_id=int(b["facility_id"]), facility_ref=f["facility_ref"], type=f["facility_type"], status=b["status"],
                           commitment=float(b["commitment"]), drawn=float(b["drawn"]), undrawn=undrawn, ccf=CCF if is_rcf else 0.0,
                           ead=ead, counted=bool(counted), seniority=sen, lgd=LGD_BY_SENIORITY.get(sen, 0.45),
                           rule="drawn + 50% × undrawn" if is_rcf else "drawn", source_document_id=_int(f.get("source_document_id"))))
    fp = fund_positions(book, period)
    h = book.holdings[(book.holdings["period"] == period) & (book.holdings["group_id"] == gid)]
    lookthrough = []
    for _, x in h.iterrows():
        fid = x["fund_entity_id"]
        if fid not in fp.index:
            continue
        f = fp.loc[fid]
        share = float(x["par"]) / f["pool_par"] if f["pool_par"] > 0 else 0.0
        lookthrough.append(dict(holding_id=int(x["id"]), fund_entity_id=int(fid), fund=f["name"], instrument=x["instrument"],
                                par=float(x["par"]), pool_par=float(f["pool_par"]), share=share, bl_facility_id=int(f["facility_id"]),
                                bl_drawn=float(f["bl_drawn"]), bl_commitment=float(f["bl_commitment"]), bl_ead=float(f["bl_ead"]),
                                ead=float(f["bl_ead"]) * share, lgd=LT_LGD, mark=float(x["mark"]), non_accrual=bool(x["non_accrual"]),
                                report_date=x.get("report_date"), source_document_id=_int(x.get("source_document_id")),
                                rule="back-leverage EAD × par / fund pool par"))
    d = sum(r["ead"] for r in direct)
    lt = sum(r["ead"] for r in lookthrough)
    num = sum(r["ead"] * r["lgd"] for r in direct) + sum(r["ead"] * r["lgd"] for r in lookthrough)
    return dict(group_id=int(gid), name=book.group_name(gid), period=period, direct=direct, lookthrough=lookthrough,
                direct_ead=d, lt_ead=lt, total_ead=d + lt, lgd=num / (d + lt) if (d + lt) else None,
                definitions=dict(ccf=CCF, lt_lgd=LT_LGD, lgd_by_seniority=LGD_BY_SENIORITY),
                formula="Total EAD = Σ direct EAD + Σ (fund back-leverage EAD × position par / fund pool par); "
                        "LGD = EAD-weighted average of facility LGDs (assumptions)")


def _int(v) -> int | None:
    try:
        return None if v is None or pd.isna(v) else int(v)
    except (TypeError, ValueError):
        return None


def summary(book: Book, exp: pd.DataFrame, scores_asof: pd.DataFrame) -> dict:
    """Book headline figures. Expected loss and EAD-weighted PD cover *performing* obligors; exposure already
    in default is reported separately (it needs a specific provision, not a 12-month PD)."""
    perf = exp[exp["status"] != "default"]
    dflt = exp[exp["status"] == "default"]
    pd12, pd_info = pd_with_assumption(perf, scores_asof["pd_12m"])
    el = (perf["total_ead"] * perf["lgd"] * pd12).sum()
    fp = fund_positions(book, book.as_of)
    rec = book_reconciliation(book, exp)
    return dict(
        as_of=book.as_of, knowledge_date=book.knowledge_date, obligors=int(len(exp)), direct_obligors=int((exp["direct_ead"] > 0).sum()),
        lookthrough_obligors=int((exp["lt_ead"] > 0).sum()), overlap_obligors=int(((exp["direct_ead"] > 0) & (exp["lt_ead"] > 0)).sum()),
        direct_ead=float(exp["direct_ead"].sum()), lt_ead=float(exp["lt_ead"].sum()), total_ead=float(exp["total_ead"].sum()),
        unallocated_lt_ead=rec["unallocated_ead"], book_total_ead=rec["book_total_ead"],
        defaulted_obligors=int(len(dflt)), defaulted_ead=float(dflt["total_ead"].sum()),
        fund_finance_ead=float(fp["bl_ead"].sum()) if len(fp) else 0.0, funds_financed=int(len(fp)),
        expected_loss_12m=float(el), ewpd=float((perf["total_ead"] * pd12).sum() / perf["total_ead"].sum()) if len(perf) else 0.0,
        pd_assumption=pd_info, tier1_capital=book.tier1_capital,
        el_formula="Σ over performing obligors of EAD × LGD × PD (pro-rata; ignores fund equity cushions)",
    )
