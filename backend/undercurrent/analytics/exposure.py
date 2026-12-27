"""Exposure views built on the ledger (:mod:`.ledger`): by obligor, by connected group and for the whole book.

* **Direct EAD** = loans + bonds + letters of credit and guarantees issued + derivatives, on the borrower group itself.
* **Look-through EAD** = funds we finance (facility EAD allocated pro rata to par) + fund interests we hold (allocated
  pro rata to value). Non-accrual positions stay in the pool because our claim is on the whole pool.
* **Book total** = direct EAD + look-through allocated to obligors + look-through on names not yet linked + direct
  claims on parties that are not obligor groups. Every ledger line is in exactly one of these four.
* **Connected groups**: control relationships are already merged into obligor groups (ownership > 50%); economic
  interdependence links groups when one depends on the other for at least a configurable share of revenue (default
  50%). Groups are compared with Tier 1 capital (10% large exposure, 25% limit). Group totals are a view and are
  never added to the book total.
"""

from __future__ import annotations

from collections import defaultdict

import pandas as pd

from .book import Book
from .ledger import (
    CCF,
    DIRECT_PATHWAYS,
    LGD_BY_SENIORITY,
    LOOKTHROUGH_PATHWAYS,
    LT_LGD,
    PATHWAY_LABELS,
    bridge,
    exposure_ledger,
    fund_positions,
    large_exposure_lookthrough,
    measures,
)

__all__ = ["CCF", "LGD_BY_SENIORITY", "LT_LGD", "book_reconciliation", "connected_groups", "current_exposures", "exposure_ledger", "exposure_trace", "fund_positions"]

LARGE_EXPOSURE = 0.10
LIMIT = 0.25
DIRECT_COLUMNS = {"direct_loan": "loan_ead", "security": "securities_ead", "contingent": "contingent_ead", "derivative": "derivative_ead"}


def current_exposures(book: Book, period: str | None = None, lines: list[dict] | None = None) -> pd.DataFrame:
    """One row per obligor group. ``total_ead = direct_ead + lt_ead`` and both are sums of ledger lines."""
    period = period or book.as_of
    lines = exposure_ledger(book, period) if lines is None else lines
    by: dict[int, list[dict]] = defaultdict(list)
    for x in lines:
        if x["group_id"] is not None and x["counted"]:
            by[x["group_id"]].append(x)
    lex = large_exposure_lookthrough(book, lines, period)
    given: dict[int, float] = defaultdict(float)
    for x in lines:
        for g in x["guarantors"]:
            if g["credit"] > 0 and g["group_id"] is not None:
                given[g["group_id"]] += g["credit"]
    out = []
    for gid, ls in by.items():
        part = {c: 0.0 for c in DIRECT_COLUMNS.values()}
        lt = {"fund_finance": 0.0, "fund_interest": 0.0}
        lgd_num = lgd_dir = 0.0
        funds = []
        for x in ls:
            lgd_num += x["ead"] * x["lgd"]
            if x["pathway"] in DIRECT_COLUMNS:
                part[DIRECT_COLUMNS[x["pathway"]]] += x["ead"]
                lgd_dir += x["ead"] * x["lgd"]
            else:
                lt[x["pathway"]] += x["ead"]
            if x["pathway"] == "fund_finance":
                i = x["inputs"]
                funds.append(dict(fund_entity_id=x["fund_entity_id"], fund=i["fund"], par=round(i["par"], 3), lt_ead=round(x["ead"], 3), instrument=x["product"],
                                  mark=round(i["mark"], 2), non_accrual=x["non_accrual"]))
        direct, look = sum(part.values()), sum(lt.values())
        total = direct + look
        if total <= 0:
            continue
        loans = [x for x in ls if x["pathway"] == "direct_loan"]
        s = lambda k, rows=ls: float(sum(x[k] for x in rows))  # noqa: E731
        out.append(dict(group_id=gid, direct_drawn=s("drawn", loans), direct_commitment=float(sum(x["commitment"] for x in loans)), direct_ead=direct, **part,
                        ff_ead=lt["fund_finance"], fi_ead=lt["fund_interest"], lt_ead=look, lt_par=float(sum(f["par"] for f in funds)), total_ead=total, lgd=lgd_num / total,
                        direct_lgd=lgd_dir / direct if direct > 0 else LGD_BY_SENIORITY["UNS"], gross=s("gross"), contingent=s("contingent"), secured=s("secured"),
                        unsecured=s("unsecured"), unvalued=s("unvalued"), guaranteed=s("guaranteed"), guarantees_given=given.get(gid, 0.0), net=s("net"),
                        lex_ead=lex.get(gid, 0.0), facilities=len(loans), funds=funds))
    df = pd.DataFrame(out).set_index("group_id")
    g = book.groups.reindex(df.index)
    for c in ("name", "sector", "country", "sponsor_id", "status"):
        df[c] = g[c]
    return df


class ExposureCache:
    """Ledger and exposures for any quarter, computed once."""

    def __init__(self, book: Book):
        self.book = book
        self._at: dict[str, tuple[list[dict], pd.DataFrame]] = {}

    def at(self, period: str) -> tuple[list[dict], pd.DataFrame]:
        if period not in self._at:
            lines = exposure_ledger(self.book, period)
            self._at[period] = (lines, current_exposures(self.book, period, lines=lines))
        return self._at[period]


def exposure_history(book: Book, periods: list[str]) -> dict[str, pd.DataFrame]:
    """The same calculation at each period end (one definition of exposure for every trend chart)."""
    return {p: current_exposures(book, p) for p in periods}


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
    lex = exp["lex_ead"] if "lex_ead" in exp.columns else exp["total_ead"]
    for members in comps.values():
        total = float(exp.loc[members, "total_ead"].sum())
        direct = float(exp.loc[members, "direct_ead"].sum())
        links = [v for k, v in basis.items() if k <= set(members)]
        lead = max(members, key=lambda m: exp.at[m, "total_ead"])
        out.append(dict(lead_group_id=int(lead), name=str(exp.at[lead, "name"]) + (" (connected group)" if len(members) > 1 else ""),
                        members=[int(m) for m in members], total_ead=total, direct_ead=direct, lt_ead=total - direct,
                        pct_tier1=total / t1, direct_pct_tier1=direct / t1, links=links,
                        lex_ead=float(lex.loc[members].sum()), lex_pct_tier1=float(lex.loc[members].sum()) / t1,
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


def book_reconciliation(book: Book, exp: pd.DataFrame, period: str | None = None, lines: list[dict] | None = None) -> dict:
    """Tie the reported book total back to source systems, and each fund facility to its allocation."""
    period = period or book.as_of
    lines = exposure_ledger(book, period) if lines is None else lines
    fp = fund_positions(book, period)
    rows = []
    for fid, f in fp.iterrows():
        ls = [x for x in lines if x["pathway"] == "fund_finance" and x["fund_entity_id"] == fid]
        linked, unlinked = [x for x in ls if x["group_id"] is not None], [x for x in ls if x["group_id"] is None]
        alloc, unalloc = sum(x["ead"] for x in linked), sum(x["ead"] for x in unlinked)
        if f["pool_par"] <= 0:
            unalloc = float(f["bl_ead"])
        na = [x for x in ls if x["non_accrual"]]
        rows.append(dict(fund_entity_id=int(fid), fund=f["name"], facility_id=int(f["facility_id"]), bl_drawn=float(f["bl_drawn"]), bl_commitment=float(f["bl_commitment"]), bl_ead=float(f["bl_ead"]),
                         pool_par=float(f["pool_par"]), equity_cushion=float(f["equity_cushion"]), positions=len(ls), non_accrual_positions=len(na), non_accrual_par=float(sum(x["inputs"]["par"] for x in na)),
                         unresolved_positions=len(unlinked), unresolved_par=float(sum(x["inputs"]["par"] for x in unlinked)), allocated_ead=float(alloc), unallocated_ead=float(unalloc),
                         check=round(float(f["bl_ead"]) - alloc - unalloc, 9)))
    on = [x for x in lines if x["counted"]]
    s = lambda cond: float(sum(x["ead"] for x in on if cond(x)))  # noqa: E731
    direct = s(lambda x: x["pathway"] in DIRECT_PATHWAYS and x["group_id"] is not None)
    other = s(lambda x: x["pathway"] in DIRECT_PATHWAYS and x["group_id"] is None)
    lt = s(lambda x: x["pathway"] in LOOKTHROUGH_PATHWAYS and x["group_id"] is not None)
    unlinked_lt = s(lambda x: x["pathway"] in LOOKTHROUGH_PATHWAYS and x["group_id"] is None) + sum(r["unallocated_ead"] for r in rows if r["pool_par"] <= 0)
    total = direct + lt + unlinked_lt + other
    br = bridge(lines)
    lt_obligors = float(exp["lt_ead"].sum()) if len(exp) else 0.0
    direct_obligors = float(exp["direct_ead"].sum()) if len(exp) else 0.0
    return dict(period=period, funds=rows, back_leverage_ead=float(fp["bl_ead"].sum()) if len(fp) else 0.0, fund_finance_allocated_ead=float(sum(r["allocated_ead"] for r in rows)),
                allocated_ead=lt, unallocated_ead=unlinked_lt, lookthrough_on_obligors=lt_obligors, allocation_difference=round(lt - lt_obligors, 6), direct_ead=direct, other_direct_ead=other,
                direct_difference=round(direct - direct_obligors, 6), book_total_ead=total, bridge=br, bridge_difference=round(br["ead"] - total, 6), measures=measures(lines),
                formula="Book total = direct EAD on obligors + look-through linked to obligors + look-through on names not yet linked + direct claims on other parties")


def exposure_trace(book: Book, gid: int, period: str | None = None, lines: list[dict] | None = None) -> dict:
    """Every line behind one obligor group's exposure, with inputs, rule and result."""
    period = period or book.as_of
    lines = exposure_ledger(book, period) if lines is None else lines
    mine = [x for x in lines if x["group_id"] == gid]
    direct = [dict(facility_id=x["facility_id"], facility_ref=x["reference"], type=x["product"], status=x["position_status"], commitment=x["commitment"], drawn=x["drawn"],
                   undrawn=x["undrawn"], ccf=x["ccf"] or 0.0, ead=x["ead"], counted=x["counted"], seniority=x["seniority"], lgd=x["lgd"], rule=x["rule"],
                   source_document_id=x["source_document_id"]) for x in mine if x["pathway"] == "direct_loan"]
    look = [dict(holding_id=x["record"]["id"], fund_entity_id=x["fund_entity_id"], fund=x["inputs"]["fund"], instrument=x["product"], par=x["inputs"]["par"], pool_par=x["inputs"]["pool_par"],
                 share=x["inputs"]["share"], bl_facility_id=x["inputs"]["facility_id"], bl_drawn=x["inputs"]["bl_drawn"], bl_commitment=x["inputs"]["bl_commitment"], bl_ead=x["inputs"]["bl_ead"],
                 ead=x["ead"], lgd=x["lgd"], mark=x["inputs"]["mark"], non_accrual=x["non_accrual"], report_date=x["report_date"], source_document_id=x["source_document_id"],
                 rule="back-leverage EAD × par / fund pool par") for x in mine if x["pathway"] == "fund_finance"]
    d = sum(x["ead"] for x in mine if x["pathway"] in DIRECT_PATHWAYS)
    lt = sum(x["ead"] for x in mine if x["pathway"] in LOOKTHROUGH_PATHWAYS)
    num = sum(x["ead"] * x["lgd"] for x in mine)
    return dict(group_id=int(gid), name=book.group_name(gid), period=period, direct=direct, lookthrough=look, lines=[dict(x, pathway_label=PATHWAY_LABELS[x["pathway"]]) for x in mine],
                measures=measures(mine, gid, lines), bridge=bridge(mine),
                direct_ead=d, lt_ead=lt, total_ead=d + lt, lgd=num / (d + lt) if (d + lt) else None,
                definitions=dict(ccf=CCF, lt_lgd=LT_LGD, lgd_by_seniority=LGD_BY_SENIORITY),
                formula="Total EAD = Σ direct claims (loans, bonds, letters of credit, derivatives) + Σ look-through (funds financed, fund interests held); "
                        "LGD = EAD-weighted average of line LGDs (assumptions)")


def summary(book: Book, exp: pd.DataFrame, scores_asof: pd.DataFrame, lines: list[dict] | None = None) -> dict:
    """Book headline figures. Expected loss and EAD-weighted PD cover *performing* obligors; exposure already
    in default is reported separately (it needs a specific provision, not a 12-month PD)."""
    perf = exp[exp["status"] != "default"]
    dflt = exp[exp["status"] == "default"]
    pd12, pd_info = pd_with_assumption(perf, scores_asof["pd_12m"])
    el = (perf["total_ead"] * perf["lgd"] * pd12).sum()
    fp = fund_positions(book, book.as_of)
    rec = book_reconciliation(book, exp, lines=lines)
    return dict(
        as_of=book.as_of, knowledge_date=book.knowledge_date, obligors=int(len(exp)), direct_obligors=int((exp["direct_ead"] > 0).sum()),
        lookthrough_obligors=int((exp["lt_ead"] > 0).sum()), overlap_obligors=int(((exp["direct_ead"] > 0) & (exp["lt_ead"] > 0)).sum()),
        direct_ead=float(exp["direct_ead"].sum()), lt_ead=float(exp["lt_ead"].sum()), total_ead=float(exp["total_ead"].sum()),
        unallocated_lt_ead=rec["unallocated_ead"], other_direct_ead=rec["other_direct_ead"], book_total_ead=rec["book_total_ead"],
        loan_ead=float(exp["loan_ead"].sum()), securities_ead=float(exp["securities_ead"].sum()), contingent_ead=float(exp["contingent_ead"].sum()),
        derivative_ead=float(exp["derivative_ead"].sum()), fund_interest_ead=float(exp["fi_ead"].sum()), measures=rec["measures"],
        defaulted_obligors=int(len(dflt)), defaulted_ead=float(dflt["total_ead"].sum()),
        fund_finance_ead=float(fp["bl_ead"].sum()) if len(fp) else 0.0, funds_financed=int(len(fp)),
        expected_loss_12m=float(el), ewpd=float((perf["total_ead"] * pd12).sum() / perf["total_ead"].sum()) if len(perf) else 0.0,
        pd_assumption=pd_info, tier1_capital=book.tier1_capital,
        el_formula="Σ over performing obligors of EAD × LGD × PD (pro-rata; ignores fund equity cushions)",
    )
