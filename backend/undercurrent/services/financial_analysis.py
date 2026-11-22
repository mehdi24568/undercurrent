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
    checks = []
    if sched_total is not None and bs_debt:
        diff = sched_total - bs_debt
        checks.append(dict(check="Debt schedule vs balance sheet", period=sp, schedule_total=sched_total, balance_sheet=bs_debt,
                           difference=diff, status="consistent" if abs(diff) <= 0.02 * bs_debt else "inconsistent", kind="calculated",
                           note="Large differences can mean omitted instruments, timing, or units."))
    rd = state.recon.get((gid, basis["reported_period"])) if basis["reported_period"] else None
    if rd:
        amt = sum(x["amount"] for x in rd.get("unreported", []))
        checks.append(dict(check="Claims seen elsewhere vs debt schedule", period=basis["reported_period"], unreported=amt,
                           unexplained_parties=rd.get("parties", []), status="inconsistent" if (amt or rd.get("parties")) else "consistent",
                           kind="calculated", note="Fund look-through positions and registry filings compared with the borrower's own schedule."))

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
                debt_schedule=dict(period=sp, lines=schedule, total=sched_total), consistency_checks=checks, statements=stmts, traces=traces,
                peer_group=dict(sector=g["sector"], obligors=int(len(peers)), note="Synthetic peers in the same sector at the as-of date."),
                legend=dict(observed="figure as received in a package or loan record", calculated="arithmetic on observed figures (traceable)",
                            model="statistical estimate", assumption="a declared parameter"))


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
