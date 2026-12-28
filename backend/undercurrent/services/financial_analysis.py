"""Financial analysis of one obligor: condition, trends, peers, covenants, debt structure and consistency checks.

Every number is labelled: ``observed`` (a figure in a received package or loan record), ``calculated``
(arithmetic on observed figures, traceable via analytics.definitions), ``model`` (the PD model), or
``assumption``. Peer statistics are computed over synthetic peers in the same sector.
"""

from __future__ import annotations

import math

import numpy as np
import pandas as pd

from ..analytics.book import shift_period
from ..analytics.definitions import METRICS, trace_statement_metric

KEY_RATIOS = [
    ("lev_adj", "higher"), ("lev_rep", "higher"), ("icr", "lower"), ("cash_icr", "lower"), ("margin", "lower"),
    ("rev_growth_yoy", "lower"), ("ebitda_growth_yoy", "lower"), ("dso", "higher"), ("addback_share", "higher"),
    ("ocf_conversion", "lower"), ("equity_ratio", "lower"), ("cash_bridge_gap", "higher"), ("headroom_min", "lower"),
]
STORED_COL = {"lev_adj": "lev_adj_stmt", "icr": "icr_stmt"}
STATEMENT_ITEMS = ["revenue", "ebitda", "ebitda_addbacks", "adjusted_ebitda", "interest_cash", "interest_pik", "operating_cash_flow",
                   "capex", "cash", "receivables", "total_debt", "equity", "total_assets"]


def _f(v):
    try:
        v = float(v)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(v) or math.isinf(v) else v


def analysis(state, gid: int) -> dict:
    b = state.book
    kf, eff = state.panel, state.panel_effective
    asof = b.as_of
    key = (gid, asof)
    row = kf.loc[key] if key in kf.index else None
    g = b.groups.loc[gid]
    basis = dict(knowledge_date=b.knowledge_date, as_of=asof, reported_period=None, reported_at=None, info_age_q=None, source="none")
    if row is not None:
        rp = row.get("reported_period")
        basis.update(reported_period=rp if isinstance(rp, str) else None, reported_at=row.get("reported_at") if isinstance(row.get("reported_at"), str) else None,
                     info_age_q=_f(row.get("info_age_q")),
                     source="borrower package" if row.get("has_statement") == 1 else ("fund look-through report" if row.get("has_lookthrough") == 1 else "none"))

    # ---------------------------------------------------------------- peers (same sector, performing, as-of)
    try:
        cur = kf.xs(asof, level=1)
    except KeyError:
        cur = pd.DataFrame()
    peers = cur[(cur["sector"] == g["sector"]) & (cur["alive"] == 1) & ((cur["has_statement"] == 1) | (cur["has_lookthrough"] == 1))] if len(cur) else cur
    ratios = []
    for k, worse in KEY_RATIOS:
        v = _f(row.get(k)) if row is not None else None
        col = peers[k].dropna().astype(float) if (len(peers) and k in peers.columns) else pd.Series(dtype=float)
        pct = float((col < v).mean()) if (v is not None and len(col)) else None
        ratios.append(dict(key=k, label=METRICS.get(k, {}).get("label") or k.replace("_", " "), unit=METRICS.get(k, {}).get("unit", ""),
                           value=v, kind="calculated", worse_when=worse, peers=int(len(col)),
                           peer_median=_f(col.median()) if len(col) else None, peer_p25=_f(col.quantile(0.25)) if len(col) else None,
                           peer_p75=_f(col.quantile(0.75)) if len(col) else None, percentile=pct,
                           year_ago=_f(kf.at[(gid, shift_period(asof, -4)), k]) if ((gid, shift_period(asof, -4)) in kf.index and k in kf.columns) else None))

    # ---------------------------------------------------------------- trends (effective periods, last 12 quarters)
    trends = {}
    if gid in eff.index.get_level_values(0):
        sub = eff.loc[gid].iloc[-12:]
        for k in ("lev_adj_stmt", "icr_stmt", "margin", "rev_growth_yoy", "dso", "addback_share", "ocf_conversion", "cash_icr", "headroom_min"):
            if k in sub.columns:
                trends[k.replace("_stmt", "")] = [dict(period=p, value=_f(v)) for p, v in sub[k].items()]

    # ---------------------------------------------------------------- covenants and sensitivity
    cov = None
    if row is not None and _f(row.get("cov_max_lev")) is not None:
        max_lev, min_icr = _f(row.get("cov_max_lev")), _f(row.get("cov_min_icr"))
        e, nd, li = _f(row.get("ltm_adj_ebitda_best")), _f(row.get("net_debt")), _f(row.get("ltm_interest"))
        dec_lev = (1 - (nd / max_lev) / e) if (e and e > 0 and nd is not None and nd > 0 and max_lev) else None
        dec_icr = (1 - (min_icr * li) / e) if (e and e > 0 and li and min_icr) else None
        cands = [x for x in (dec_lev, dec_icr) if x is not None]
        cov = dict(facility=row.get("cov_facility"), max_leverage=max_lev, min_interest_cover=min_icr or None, tested=bool(row.get("cov_tested") == 1),
                   leverage=_f(row.get("lev_adj")), interest_cover=_f(row.get("icr")), headroom=_f(row.get("headroom_min")),
                   headroom_reported_ebitda=_f(row.get("headroom_reported")), resets=_f(row.get("cov_reset_total")),
                   ebitda_decline_to_breach=min(cands) if cands else None, ebitda_decline_to_breach_leverage=dec_lev,
                   ebitda_decline_to_breach_cover=dec_icr, kind="calculated",
                   formula="EBITDA decline to breach = 1 − (net debt / max leverage) / LTM adjusted EBITDA (leverage test); "
                           "1 − (min cover × LTM interest) / LTM adjusted EBITDA (cover test); the smaller applies",
                   note="Covenant terms from the loan system; step-downs and waiver resets as modelled; the compliance certificate is authoritative.")

    # ---------------------------------------------------------------- debt structure and maturity
    fac = b.facilities[(b.facilities["group_id"] == gid) & b.facilities["is_ours"]]
    bal = b.balances[(b.balances["facility_id"].isin(fac.index)) & (b.balances["period"] == asof)].set_index("facility_id")
    ours, ladder = [], {}
    for fid, f in fac.iterrows():
        if fid not in bal.index or bal.at[fid, "status"] not in ("performing", "default"):
            continue
        yr = str(f["maturity"])[:4]
        dr, cm = float(bal.at[fid, "drawn"]), float(bal.at[fid, "commitment"])
        ours.append(dict(facility_ref=f["facility_ref"], type=f["facility_type"], seniority=f["seniority"], maturity=f["maturity"],
                         drawn=dr, commitment=cm, kind="observed"))
        ladder[yr] = ladder.get(yr, 0.0) + dr
    sched = b.schedules[b.schedules["group_id"] == gid]
    sp = sched["period"].max() if len(sched) else None
    schedule = []
    sched_total = None
    if sp:
        cur_s = sched[sched["period"] == sp]
        schedule = [dict(instrument=r["instrument"], lender_or_agent=r["lender_or_agent"], borrower_entity=r["borrower_entity"],
                         outstanding=float(r["outstanding"]), kind="observed") for _, r in cur_s.iterrows()]
        sched_total = float(cur_s["outstanding"].sum())
    # consistency: debt schedule vs balance-sheet total debt for the same period
    st = b.statements[(b.statements["group_id"] == gid)]
    bs_debt = None
    if sp and len(st[st["period"] == sp]):
        bs_debt = _f(st[st["period"] == sp]["total_debt"].iloc[0])
    reconciliation = reconcile(state, gid, sp, sched_total, bs_debt, basis["reported_period"])

    # ---------------------------------------------------------------- statements as received (observed)
    stmts = []
    for _, r in st.sort_values("period").iloc[-8:].iterrows():
        stmts.append(dict(period=r["period"], received=r.get("received_date") if isinstance(r.get("received_date"), str) else None,
                          quality=r["quality_status"], source_document_id=int(r["source_document_id"]) if pd.notna(r["source_document_id"]) else None,
                          values={k: _f(r.get(k)) for k in STATEMENT_ITEMS}))
    # ---------------------------------------------------------------- traces for statement-based ratios
    traces = []
    rp = basis["reported_period"]
    if rp and basis["source"] == "borrower package":
        for k in ("lev_adj", "lev_rep", "icr", "cash_icr", "margin", "rev_growth_yoy", "dso", "addback_share", "ocf_conversion", "equity_ratio", "cash_bridge_gap"):
            col = STORED_COL.get(k, k)
            stored = _f(eff.at[(gid, rp), col]) if ((gid, rp) in eff.index and col in eff.columns) else None
            traces.append(trace_statement_metric(b.statements, gid, rp, k, stored))
    pd12 = _f(state.pd_asof.get(gid)) if gid in state.pd_asof.index else None
    return dict(group_id=gid, name=g["name"], sector=g["sector"], sector_name=state.sector_name(g["sector"]), basis=basis,
                pd_12m=dict(value=pd12, kind="model", version=state.model_version), ratios=ratios, trends=trends, covenant=cov,
                facilities=ours, maturity_ladder=[dict(year=k, drawn=v) for k, v in sorted(ladder.items())],
                debt_schedule=dict(period=sp, lines=schedule, total=sched_total), reconciliation=reconciliation, statements=stmts, traces=traces,
                peer_group=dict(sector=g["sector"], obligors=int(len(peers)), note="Synthetic peers in the same sector at the as-of date."),
                legend=dict(observed="figure as received in a package or loan record", calculated="arithmetic on observed figures (traceable)",
                            model="statistical estimate", assumption="a declared parameter"))


INTERNAL_TOLERANCE = 0.02


def reconcile(state, gid: int, schedule_period: str | None, schedule_total: float | None, balance_sheet_debt: float | None, reported_period: str | None) -> dict:
    """Five separate questions that are easy to confuse.

    1. ``internal``: do the borrower's own documents agree with each other?
    2. ``external``: do records from other sources show claims its debt schedule does not list?
    3. ``lookthrough``: how much of those claims is our own exposure, and is it counted once?
    4. ``ledger``: do our own records on this company need attention?
    5. ``duplication``: could two of the outside records describe the same financing?

    A yes to the first says nothing about the second. A difference is an open question here, never an error and never a
    confirmed liability."""
    b = state.book
    items = []
    # ------------------------------------------------ 1. the borrower against itself
    internal = dict(key="internal", title="The borrower's own documents", question="Does the debt schedule agree with the balance sheet?", kind="calculated", period=schedule_period, tolerance=INTERNAL_TOLERANCE)
    if schedule_total is not None and balance_sheet_debt:
        diff = schedule_total - balance_sheet_debt
        agrees = abs(diff) <= INTERNAL_TOLERANCE * balance_sheet_debt
        internal.update(status="agrees" if agrees else "differs", schedule_total=schedule_total, balance_sheet=balance_sheet_debt, difference=diff,
                        meaning="Both documents come from the borrower. That they agree shows the accounts are consistent, not that they are complete." if agrees else
                        "The two documents differ by more than 2%. Omitted instruments, different dates or different units can each cause it.")
    else:
        internal.update(status="not_tested", meaning="No debt schedule and balance sheet for the same quarter are on file, so this cannot be tested.")
    items.append(internal)
    # ------------------------------------------------ 2. other sources against the borrower's schedule
    rd = state.recon.get((gid, reported_period)) if reported_period else None
    positions, filings = (rd or {}).get("unreported", []), (rd or {}).get("unexplained", [])
    amount = float(sum(x["amount"] for x in positions))
    external = dict(key="external", title="Records from other sources", question="Do fund reports or registry filings show claims that the schedule does not list?", kind="calculated", period=reported_period,
                    amount=amount, positions=positions, filings=filings, parties=(rd or {}).get("parties", []))
    if schedule_total is None:
        external.update(status="not_tested", meaning="Without a debt schedule there is nothing to compare the outside records with.")
    elif positions or filings:
        external.update(status="unexplained", meaning="These records are not explained by the schedule. Undisclosed debt, a different borrower name, timing, or a lender outside the reporting group can each cause this. "
                                                      "It is an open question: not a confirmed liability and not a proven error.")
    else:
        external.update(status="explained", meaning="Every fund position and every registry filing on file matches a line of the schedule.")
    items.append(external)
    # ------------------------------------------------ 3. what part of it is ours
    held = {f"H{x['holding_id']}" for x in positions}
    ours = [x for x in state.ledger if x["line_id"] in held and x["counted"]]
    if positions:
        items.append(dict(key="lookthrough", title="Our share through funds", question="How much of that is our own exposure?", kind="calculated", period=state.as_of, status="counted_once", amount=float(sum(x["ead"] for x in ours)),
                          full_amount=amount, lines=[dict(line_id=x["line_id"], fund=x["inputs"]["fund"], ead=x["ead"]) for x in ours],
                          meaning="The fund holds the whole loan. We are exposed only through our facility to the fund, in proportion to the position. That share is already in the look-through total, once."))
    # ------------------------------------------------ 4. our own ledger
    mine = [x for x in state.ledger if x["group_id"] == gid and x["counted"]]
    open_lines = [x for x in mine if x["status"] in ("break", "unresolved")]
    items.append(dict(key="ledger", title="Our own ledger", question="Do our own records on this company need attention?", kind="calculated", period=state.as_of, status="attention" if open_lines else "clear",
                      amount=float(sum(x["ead"] for x in open_lines)), records=len(mine),
                      lines=[dict(line_id=x["line_id"], reference=x["reference"], ead=x["ead"], reasons=[k["label"] for k in x["breaks"]]) for x in open_lines],
                      meaning="The amounts are counted. The open points concern protection, names or rates on our own side, not the borrower's debt schedule." if open_lines else "No open points on our own records."))
    # ------------------------------------------------ 5. one financing seen twice
    managers = {str(f["name"]): str(f["manager"]) for _, f in b.funds.iterrows()}
    pairs = [dict(filing_no=f["filing_no"], secured_party=f["secured_party"], fund=p["fund"], instrument=p["instrument"], borrower=p["borrower"], amount=p["amount"],
                  why=f"{f['secured_party']} manages {p['fund']}, and both records name {p['borrower']}")
             for f in filings for p in positions if managers.get(p["fund"]) == f["secured_party"] and f["debtor"] == p["borrower"]]
    if positions or filings:
        items.append(dict(key="duplication", title="Possible duplicates", question="Could two of these records describe the same financing?", kind="inference", period=reported_period, status="possible" if pairs else "none_found", pairs=pairs,
                          meaning="A filing carries no amount, so it adds nothing to the figures. Where the filing party manages the fund that holds the loan, the two records probably describe one financing." if pairs else
                          "No filing and fund position name the same lender and borrower."))
    state_ = external["status"]
    if state_ == "unexplained":
        parts = ([f"{amount:,.1f}m of fund-held debt"] if positions else []) + ([f"{len({f['secured_party'] for f in filings})} secured part{'ies' if len({f['secured_party'] for f in filings}) != 1 else 'y'}"] if filings else [])
        summary = ("The borrower's own documents agree with each other. " if internal["status"] == "agrees" else "") + f"Outside records show {' and '.join(parts)} that its debt schedule does not list. Whether this is debt the borrower left out is not established."
    elif state_ == "explained":
        summary = "Outside records match the borrower's debt schedule." + ("" if internal["status"] != "differs" else " Its schedule and balance sheet differ.")
    else:
        summary = "There is no debt schedule to test: we have no borrower package for this company."
    return dict(status=state_, summary=summary, items=items)


def ebitda_sensitivity(state, gid: int, shocks=(0.0, -0.05, -0.10, -0.15, -0.20, -0.30)) -> list[dict]:
    """Leverage, cover and headroom under uniform EBITDA declines (debt and interest held constant)."""
    kf = state.panel
    key = (gid, state.as_of)
    if key not in kf.index:
        return []
    r = kf.loc[key]
    e, nd, li = _f(r.get("ltm_adj_ebitda_best")), _f(r.get("net_debt")), _f(r.get("ltm_interest"))
    max_lev, min_icr = _f(r.get("cov_max_lev")), _f(r.get("cov_min_icr"))
    out = []
    for s in shocks:
        e2 = e * (1 + s) if e is not None else None
        lev = nd / e2 if (e2 and e2 > 0 and nd is not None) else None
        icr = e2 / li if (e2 is not None and li) else None
        h = [x for x in (((max_lev - lev) / max_lev) if (max_lev and lev is not None) else None,
                         ((icr - min_icr) / min_icr) if (min_icr and icr is not None) else None) if x is not None]
        out.append(dict(ebitda_change=s, ebitda=e2, leverage=lev, interest_cover=icr, headroom=min(h) if h else None,
                        breach=bool(h and min(h) < 0)))
    return out


def _np(v):
    return float(v) if isinstance(v, (np.floating, float, int)) else v
