"""The exposure ledger: one line per source record, from the booked amount to the exposure we report.

Every figure in the product that is called an exposure is a sum over these lines. Each line carries its source
record, the name it was booked under, the entity it was linked to, the amounts, and a **bridge**:

    source amount + Σ adjustments = exposure at default (EAD)

so nothing is changed without a named adjustment, and nothing is dropped without a stated reason.

What counts, and how
--------------------
=====================  ===============================  ==========================================================
pathway                source amount                    EAD
=====================  ===============================  ==========================================================
direct_loan            drawn (term loan) or commitment  drawn + 50% of the undrawn commitment for revolvers
security               carrying amount                  carrying amount
contingent             nominal of the undertaking       nominal × credit conversion factor by type
derivative             positive market values           max(net market value − collateral, 0) + 0.5% of notional
fund_finance           our facility to the fund × s     our facility's EAD × s, s = position par ÷ fund pool par
fund_interest          our interest × s                 our interest × s, s = position value ÷ pool value
representation         carrying amount                  0: a token that mirrors a security already counted
=====================  ===============================  ==========================================================

No double counting
------------------
* A fund facility is allocated to the fund's positions exactly once; the fund itself is not added on top.
* A token that only *represents* a security we already hold is excluded and points at the counted line.
* Collateral and guarantees never add exposure. They split EAD into covered and uncovered parts, once per pool
  and once per guarantee cap.
* An eligible guarantee moves risk from the borrower to the guarantor in the *economic* view. The move nets to zero,
  so the book's economic total equals its EAD.

Unknown stays unknown: a facility that is legally secured but has no current valuation is reported as
"secured, not valued" and gets no collateral credit.
"""

from __future__ import annotations

from collections import defaultdict

import pandas as pd

from .book import Book, period_end

CCF = 0.5  # undrawn revolving commitments
CCF_CONTINGENT = {"standby_letter_of_credit": 1.0, "performance_guarantee": 0.5, "documentary_credit": 0.2}
DERIVATIVE_ADDON = 0.005  # of notional; simplified current-exposure add-on, not SA-CCR
LGD_BY_SENIORITY = {"super_senior": 0.25, "1L": 0.35, "2L": 0.55, "UNS": 0.60}
LT_LGD = 0.40
VALUATION_MAX_AGE_DAYS = 365
FX_TOLERANCE = 0.005
ACTIVE = ("performing", "default")
DIRECT_PATHWAYS = ("direct_loan", "security", "contingent", "derivative")
LOOKTHROUGH_PATHWAYS = ("fund_finance", "fund_interest")
PATHWAY_LABELS = {
    "direct_loan": "Direct loan", "security": "Bond holding", "contingent": "Letter of credit or guarantee issued", "derivative": "Derivative netting set",
    "fund_finance": "Look-through: fund we finance", "fund_interest": "Look-through: fund interest we hold", "representation": "Token mirroring a counted security",
}
ADJUSTMENT_LABELS = {
    "fx_revaluation": "Revalued at closing FX rate", "credit_conversion": "Undrawn or contingent amount × (1 − conversion factor)", "netting": "Close-out netting",
    "collateral_offset": "Collateral held against the netting set", "potential_exposure": "Add-on for future exposure", "inactive": "Facility repaid or closed",
    "representation": "Already counted through the security itself",
}
BREAK_LABELS = {
    "unresolved_entity": "Name not linked to a registered entity", "fx_stale_rate": "Source system used an old FX rate", "valuation_stale": "Collateral valuation older than 12 months",
    "valuation_missing": "Secured, but no collateral valuation on file", "guarantee_expired": "Guarantee has expired", "guarantee_not_eligible": "Guarantee gives no credit",
    "collateral_contested": "Another creditor has filed on the same collateral", "non_accrual": "Position is on non-accrual", "price_check": "Carrying amount differs from nominal × price × FX",
}


def loan_ead(drawn: float, commit: float, is_rcf: bool) -> float:
    return drawn + CCF * max(commit - drawn, 0.0) if is_rcf else drawn


def _int(v) -> int | None:
    try:
        return None if v is None or pd.isna(v) else int(v)
    except (TypeError, ValueError):
        return None


def _days(a: str, b: str) -> int:
    from datetime import date
    return (date.fromisoformat(b) - date.fromisoformat(a)).days


def fund_positions(book: Book, period: str) -> pd.DataFrame:
    """Funds we finance: pool, our facility and the equity beneath the senior lenders.

    ``equity_cushion`` = performing par + non-accrual positions at fair value − senior debt at the maximum advance rate,
    floored at zero. Non-accrual loans are not worth par, so counting them at par would overstate the protection.
    """
    h = book.holdings[book.holdings["period"] == period]
    na = h["non_accrual"].astype(bool) if len(h) else pd.Series(dtype=bool)
    pool = h.groupby("fund_entity_id")["par"].sum()
    perf = h[~na].groupby("fund_entity_id")["par"].sum() if len(h) else pool
    na_fv = h[na].groupby("fund_entity_id")["fair_value"].sum() if len(h) else pool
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
        senior = p * f["advance_rate"]
        value = float(perf.get(fid, 0.0)) + float(na_fv.get(fid, 0.0))
        rows.append(dict(fund_entity_id=fid, name=f["name"], manager=f["manager"], pool_par=p, performing_par=float(perf.get(fid, 0.0)),
                         non_accrual_value=float(na_fv.get(fid, 0.0)), obligors=int(nobl.get(fid, 0)), bl_drawn=drawn, bl_commitment=commit,
                         bl_ead=loan_ead(drawn, commit, True), advance_rate=f["advance_rate"], bank_share=f["bank_share"], senior_leverage=senior,
                         equity_cushion=max(value - senior, 0.0), facility_id=int(f["bl_facility_id"])))
    return pd.DataFrame(rows).set_index("fund_entity_id") if rows else pd.DataFrame()


def _line(**kw) -> dict:
    base = dict(entity_id=None, group_id=None, alias_id=None, currency="USD", nominal_ccy=None, fx_rate=1.0, booked_rate=None, source_usd=0.0, adjustments=[],
                drawn=0.0, undrawn=0.0, contingent=0.0, gross=0.0, ead=0.0, lgd=LGD_BY_SENIORITY["UNS"], ccf=None, secured=0.0, unsecured=0.0, unvalued=0.0,
                guaranteed=0.0, guarantors=[], net=0.0, counted=True, exclusion=None, breaks=[], report_date=None, source_document_id=None, inputs={}, note="")
    base.update(kw)
    base["adjustments"] = [a for a in base["adjustments"] if abs(a["amount"]) > 1e-9]
    return base


def _adj(typ: str, amount: float, note: str = "") -> dict:
    return dict(type=typ, label=ADJUSTMENT_LABELS[typ], amount=amount, note=note)


def exposure_ledger(book: Book, period: str | None = None) -> list[dict]:
    period = period or book.as_of
    lines = _loan_lines(book, period) + _instrument_lines(book, period) + _fund_finance_lines(book, period)
    _apply_collateral(book, period, lines)
    _apply_guarantees(book, period, lines)
    for x in lines:
        if x["pathway"] in DIRECT_PATHWAYS and x["counted"]:
            x["net"] = max(x["ead"] - x["secured"] - x["guaranteed"], 0.0)
        elif x["counted"]:
            x["net"] = x["ead"]
        if x["group_id"] is None and x["counted"] and x["entity_id"] is None:
            x["breaks"].append(dict(type="unresolved_entity", note=f"Booked as “{x['raw_name']}”"))
        x["status"] = _status(x)
        for b in x["breaks"]:
            b["label"] = BREAK_LABELS[b["type"]]
    return lines


def _status(x: dict) -> str:
    kinds = {b["type"] for b in x["breaks"]}
    if not x["counted"]:
        return "excluded"
    if "unresolved_entity" in kinds:
        return "unresolved"
    if kinds - {"non_accrual"}:
        return "break"
    if x["adjustments"]:
        return "adjusted"
    return "matched"


# ------------------------------------------------------------------ lines by source
def _loan_lines(book: Book, period: str) -> list[dict]:
    fac = book.facilities[(book.facilities["is_ours"]) & (book.facilities["fund_entity_id"].isna())]
    bal = book.balances[(book.balances["period"] == period) & (book.balances["facility_id"].isin(fac.index))]
    names = book.entities["name"]
    out = []
    has_booked = "booked_drawn" in bal.columns
    for b in bal.to_dict("records"):
        f = fac.loc[b["facility_id"]]
        rcf = f["facility_type"] == "Revolving credit facility"
        drawn, commit = float(b["drawn"]), float(b["commitment"])
        bd, bc = (float(b["booked_drawn"]), float(b["booked_commitment"])) if has_booked else (drawn, commit)
        amount, booked = (max(commit, drawn), max(bc, bd)) if rcf else (drawn, bd)
        undrawn = max(commit - drawn, 0.0) if rcf else 0.0
        ead = loan_ead(drawn, commit, rcf)
        active = b["status"] in ACTIVE
        sen = "super_senior" if "super senior" in str(f["collateral"]).lower() else f["seniority"]
        adj = [_adj("fx_revaluation", amount - booked, f"booked at {b['booked_rate']:.4f}, closing rate {b['closing_rate']:.4f}" if has_booked else "")]
        adj.append(_adj("credit_conversion", ead - amount, f"{1 - CCF:.0%} of {undrawn:,.1f}m undrawn") if active else _adj("inactive", -amount, f"status {b['status']}"))
        breaks = []
        if has_booked and abs(b["booked_rate"] / b["closing_rate"] - 1) > FX_TOLERANCE:
            breaks.append(dict(type="fx_stale_rate", note=f"{b['currency']} booked at {b['booked_rate']:.4f}; closing rate {b['closing_rate']:.4f}; difference {amount - booked:+,.2f}m"))
        eid = _int(f["borrower_entity_id"])
        out.append(_line(line_id=f"F{int(b['facility_id'])}", system="loan_system", pathway="direct_loan", product=f["facility_type"], reference=f["facility_ref"],
                         instrument=f["facility_type"], record=dict(type="facility", id=int(b["facility_id"])), facility_id=int(b["facility_id"]), entity_id=eid,
                         raw_name=str(names.get(eid, "")) if eid else "", group_id=_int(f["group_id"]), alias_id=_int(f.get("borrower_alias_id")),
                         currency=b.get("currency", "USD"), nominal_ccy=amount / b["closing_rate"] if has_booked else amount, fx_rate=b.get("closing_rate", 1.0),
                         booked_rate=b.get("booked_rate", 1.0), source_usd=booked, adjustments=adj, drawn=drawn if active else 0.0, undrawn=undrawn if active else 0.0,
                         contingent=undrawn if active else 0.0, gross=drawn + undrawn if active else 0.0, ead=ead if active else 0.0, ccf=CCF if rcf else None,
                         lgd=LGD_BY_SENIORITY.get(sen, 0.45), counted=active, exclusion=None if active else f"Facility status: {b['status']}", breaks=breaks,
                         secured_by=str(f["collateral"] or ""), seniority=sen, position_status=b["status"], commitment=commit, source_document_id=_int(f.get("source_document_id")),
                         rule="drawn + 50% × undrawn" if rcf else "drawn"))
    return out


def _instrument_lines(book: Book, period: str) -> list[dict]:
    if not len(book.positions) or not len(book.instruments):
        return []
    pos = book.positions[book.positions["period"] == period]
    out = []
    refs = book.instruments["ref"]
    for p in pos.to_dict("records"):
        i = book.instruments.loc[p["instrument_id"]]
        typ, carrying, nominal = i["instrument_type"], float(p["carrying_usd"]), float(p["nominal_usd"])
        common = dict(line_id=f"P{int(p['id'])}", system=p["book"], reference=i["ref"], instrument=i["name"], record=dict(type="instrument_position", id=int(p["id"])),
                      instrument_id=int(p["instrument_id"]), entity_id=_int(i["issuer_entity_id"]), raw_name=i["issuer_raw"], group_id=_int(i["group_id"]), alias_id=_int(i["issuer_alias_id"]),
                      currency=i["currency"], nominal_ccy=float(p["nominal_ccy"]), fx_rate=float(p["fx_rate"]), position_status=p["status"], report_date=period_end(period),
                      source_document_id=_int(p["source_document_id"]), product=typ.replace("_", " ").capitalize(), secured_by="", seniority="UNS")
        rep = _int(i["represents_instrument_id"])
        if rep is not None:
            out.append(_line(**common, pathway="representation", source_usd=carrying, adjustments=[_adj("representation", -carrying, f"counted once under {refs.get(rep, rep)}")],
                             counted=False, exclusion=f"Mirrors {refs.get(rep, rep)}, which is already in the ledger", represents=str(refs.get(rep, rep)), rule="not counted"))
        elif typ == "bond":
            px = (p["attributes"] or {}).get("clean_price")
            expected = nominal * px / 100 if px else carrying
            br = [dict(type="price_check", note=f"carrying {carrying:,.2f}m against {expected:,.2f}m")] if abs(expected - carrying) > max(0.01, 0.005 * abs(carrying)) else []
            out.append(_line(**common, pathway="security", source_usd=carrying, drawn=carrying, gross=carrying, ead=carrying, breaks=br,
                             inputs=dict(clean_price=px, nominal_usd=nominal, maturity=i["maturity"], coupon_pct=i["coupon_pct"]), rule="carrying amount"))
        elif typ in CCF_CONTINGENT:
            ccf = CCF_CONTINGENT[typ]
            out.append(_line(**common, pathway="contingent", source_usd=nominal, contingent=nominal, gross=nominal, ead=nominal * ccf, ccf=ccf,
                             adjustments=[_adj("credit_conversion", -nominal * (1 - ccf), f"conversion factor {ccf:.0%}")], inputs=dict(expiry=i["maturity"]), rule=f"nominal × {ccf:.0%}"))
        elif typ == "derivative_netting_set":
            a = p["attributes"]
            posi, neg, coll = float(a["positive_mtm"]), float(a["negative_mtm"]), float(a["collateral_held"])
            net = max(posi - neg, 0.0)
            after = max(net - coll, 0.0)
            addon = DERIVATIVE_ADDON * nominal
            out.append(_line(**common, pathway="derivative", source_usd=posi, gross=posi, drawn=0.0, contingent=addon, ead=after + addon,
                             adjustments=[_adj("netting", net - posi, f"{neg:,.2f}m owed by us under the same agreement"), _adj("collateral_offset", after - net, f"{coll:,.2f}m held"),
                                          _adj("potential_exposure", addon, f"{DERIVATIVE_ADDON:.1%} of {nominal:,.0f}m notional")],
                             inputs=dict(notional=nominal, positive_mtm=posi, negative_mtm=neg, collateral_held=coll), rule="max(net value − collateral, 0) + 0.5% of notional"))
        else:  # fund interests (tokenised or not) and other direct claims such as a stablecoin balance
            pool = book.constituents[(book.constituents["instrument_id"] == p["instrument_id"]) & (book.constituents["period"] == period)] if len(book.constituents) else []
            if len(pool):
                out += _fund_interest_lines(common, carrying, pool, i["name"])
            else:
                out.append(_line(**common, pathway="security", source_usd=carrying, drawn=carrying, gross=carrying, ead=carrying, lgd=LGD_BY_SENIORITY["UNS"], rule="carrying amount",
                                 note="Claim on the issuer. No loan-level holdings are reported, so it is not looked through."))
    return out


def _fund_interest_lines(common: dict, carrying: float, pool: pd.DataFrame, fund: str) -> list[dict]:
    value = pool["par_usd"] * pool["mark"] / 100
    tot = float(value.sum())
    out = []
    for c, v in zip(pool.to_dict("records"), value, strict=True):
        share = float(v) / tot if tot > 0 else 0.0
        out.append(_line(**dict(common, line_id=f"C{int(c['id'])}", record=dict(type="pool_constituent", id=int(c["id"])), entity_id=_int(c["borrower_entity_id"]), raw_name=c["borrower_raw"],
                                group_id=_int(c["group_id"]), alias_id=_int(c["alias_id"]), source_document_id=_int(c["source_document_id"]), instrument=f"{c['description']} via {fund}",
                                nominal_ccy=float(c["par_usd"])), pathway="fund_interest", source_usd=carrying * share, drawn=carrying * share, gross=carrying * share, ead=carrying * share,
                         lgd=LT_LGD, inputs=dict(fund=fund, par=float(c["par_usd"]), mark=float(c["mark"]), pool_value=tot, share=share, our_interest=carrying),
                         breaks=[dict(type="non_accrual", note="")] if c["non_accrual"] else [], non_accrual=bool(c["non_accrual"]), rule="our interest × position value ÷ pool value"))
    return out


def _fund_finance_lines(book: Book, period: str) -> list[dict]:
    fp = fund_positions(book, period)
    if not len(fp):
        return []
    h = book.holdings[(book.holdings["period"] == period) & (book.holdings["fund_entity_id"].isin(fp.index))]
    out = []
    names = book.entities["name"]
    for x in h.to_dict("records"):
        f = fp.loc[x["fund_entity_id"]]
        if f["pool_par"] <= 0:
            continue
        s = float(x["par"]) / f["pool_par"]
        commit, drawn, ead = f["bl_commitment"] * s, f["bl_drawn"] * s, f["bl_ead"] * s
        undrawn = max(commit - drawn, 0.0)
        eid = _int(x["borrower_entity_id"])
        out.append(_line(line_id=f"H{int(x['id'])}", system="fund_report", pathway="fund_finance", product=x["instrument"], reference=f["name"], instrument=f"{x['instrument']} held by {f['name']}",
                         record=dict(type="holding", id=int(x["id"])), entity_id=eid, raw_name=str(names.get(eid, "")) if eid else "", group_id=_int(x["group_id"]), alias_id=_int(x["alias_id"]),
                         nominal_ccy=float(x["par"]), source_usd=max(commit, drawn), adjustments=[_adj("credit_conversion", ead - max(commit, drawn), f"{1 - CCF:.0%} of undrawn {undrawn:,.1f}m")],
                         drawn=drawn, undrawn=undrawn, contingent=undrawn, gross=drawn + undrawn, ead=ead, ccf=CCF, lgd=LT_LGD, position_status="non_accrual" if x["non_accrual"] else "performing",
                         non_accrual=bool(x["non_accrual"]), breaks=[dict(type="non_accrual", note="")] if x["non_accrual"] else [], report_date=x.get("report_date"),
                         source_document_id=_int(x.get("source_document_id")), secured_by="", seniority="1L", fund_entity_id=int(x["fund_entity_id"]),
                         inputs=dict(fund=f["name"], par=float(x["par"]), pool_par=float(f["pool_par"]), share=s, mark=float(x["mark"]), facility_id=int(f["facility_id"]),
                                     bl_drawn=float(f["bl_drawn"]), bl_commitment=float(f["bl_commitment"]), bl_ead=float(f["bl_ead"])),
                         rule="fund facility EAD × par ÷ pool par"))
    return out


# ------------------------------------------------------------------ risk mitigation
def _apply_collateral(book: Book, period: str, lines: list[dict]) -> None:
    """Split direct EAD into secured / unsecured / not valued. A pool's value is used once: by rank, then pro rata to EAD."""
    pe = period_end(period)
    direct = {x["facility_id"]: x for x in lines if x["pathway"] == "direct_loan" and x["counted"]}
    pool_of: dict[int, int] = {}
    if len(book.pools) and len(book.pool_links):
        links = book.pool_links
        for pid, sub in links.groupby("pool_id"):
            p = book.pools.loc[pid]
            facs = [(int(r["rank"]), direct[int(r["facility_id"])]) for _, r in sub.iterrows() if int(r["facility_id"]) in direct]
            for _, x in facs:
                pool_of[x["facility_id"]] = int(pid)
            if not facs or p["valuation_date"] > pe:
                continue
            age = _days(p["valuation_date"], pe)
            if age > VALUATION_MAX_AGE_DAYS:
                for _, x in facs:
                    x["breaks"].append(dict(type="valuation_stale", note=f"{p['pool_ref']} valued on {p['valuation_date']} ({age} days before period end)"))
                continue
            left = float(p["value_usd"]) * (1 - float(p["haircut"]))
            for rank in sorted({r for r, _ in facs}):
                tier = [x for r, x in facs if r == rank and x["ead"] > 0]
                need = sum(x["ead"] for x in tier)
                if need <= 0:
                    continue
                take = min(left, need)
                for x in tier:
                    x["secured"] = take * x["ead"] / need
                    x["collateral"] = dict(pool_ref=p["pool_ref"], type=p["collateral_type"], value=float(p["value_usd"]), haircut=float(p["haircut"]), valuation_date=p["valuation_date"],
                                           basis=p["valuation_basis"], rank=rank)
                left -= take
    contested = _contested(book)
    for x in lines:
        if not x["counted"]:
            continue
        if x["pathway"] in LOOKTHROUGH_PATHWAYS:
            x["unvalued"] = x["ead"]  # protection sits at fund level; borrower-level collateral is not reported to us
            continue
        if x["pathway"] != "direct_loan":
            x["unsecured"] = x["ead"]
            continue
        if x.get("collateral"):
            x["unsecured"] = max(x["ead"] - x["secured"], 0.0)
            other = contested.get(x["group_id"])
            if other and x["collateral"]["type"] in ("receivables", "all_assets"):
                x["breaks"].append(dict(type="collateral_contested", note=f"Filings on receivables by {', '.join(other)}; the valuation does not deduct them"))
        elif x["seniority"] == "UNS":
            x["unsecured"] = x["ead"]
        else:
            x["unvalued"] = x["ead"]
            if not any(b["type"] == "valuation_stale" for b in x["breaks"]):
                x["breaks"].append(dict(type="valuation_missing", note=f"Security: {x['secured_by']}"))


def _contested(book: Book) -> dict[int, list[str]]:
    c = book.claims
    if not len(c):
        return {}
    m = c["group_id"].notna() & c["collateral"].str.contains("receivable", case=False, na=False) & (c["secured_party_entity_id"] != book.ours_id)
    out: dict[int, set] = defaultdict(set)
    for _, r in c[m].iterrows():
        out[int(r["group_id"])].add(str(r["secured_party_raw"]).replace(", as agent", ""))
    return {k: sorted(v) for k, v in out.items()}


def guarantee_eligibility(book: Book, g: dict, x: dict, period: str) -> str | None:
    """None if the guarantee gives credit, otherwise the reason it does not."""
    pe = period_end(period)
    if g["valid_to"] < pe:
        return f"expired on {g['valid_to']}"
    if g["valid_from"] > pe:
        return f"starts on {g['valid_from']}"
    if not g["legal_opinion"]:
        return "no legal opinion on enforceability"
    eid = _int(g["guarantor_entity_id"])
    if eid is None:
        return "guarantor not identified"
    gg = _int(book.entities.at[eid, "group_id"])
    if gg is not None and gg == x["group_id"]:
        return "guarantor belongs to the borrower's own group"
    if gg is not None and gg in book.groups.index and book.groups.at[gg, "status"] == "default":
        return "guarantor is in default"
    return None


def _apply_guarantees(book: Book, period: str, lines: list[dict]) -> None:
    if not len(book.guarantees):
        return
    direct = {x["facility_id"]: x for x in lines if x["pathway"] == "direct_loan" and x["counted"]}
    for g in book.guarantees.to_dict("records"):
        x = direct.get(int(g["facility_id"]))
        if x is None:
            continue
        reason = guarantee_eligibility(book, g, x, period)
        eid = _int(g["guarantor_entity_id"])
        cover = 0.0
        if reason is None:
            room = max(x["ead"] - x["secured"] - x["guaranteed"], 0.0)
            cover = min(float(g["cap_usd"]), float(g["coverage_pct"]) * x["ead"], room)
            x["guaranteed"] += cover
        else:
            x["breaks"].append(dict(type="guarantee_expired" if reason.startswith("expired") else "guarantee_not_eligible", note=f"{g['guarantee_ref']} ({g['guarantor_raw']}): {reason}"))
        x["guarantors"] = x["guarantors"] + [dict(guarantee_id=int(g["id"]), ref=g["guarantee_ref"], name=g["guarantor_raw"], entity_id=eid,
                                                  group_id=_int(book.entities.at[eid, "group_id"]) if eid is not None else None, type=g["guarantee_type"],
                                                  coverage_pct=float(g["coverage_pct"]), cap=float(g["cap_usd"]), credit=cover, reason=reason, valid_to=g["valid_to"])]


# ------------------------------------------------------------------ measures
MEASURES = {
    "gross": "Everything we could be owed before conversion factors, netting and protection: drawn + undrawn + carrying amounts + contingent nominal + positive market values.",
    "ead": "Exposure at default: gross exposure after conversion factors and netting. The main measure in this product.",
    "committed": "Loan commitments to the borrower, drawn and undrawn.",
    "contingent": "Off-balance-sheet part: undrawn commitments, letters of credit and guarantees issued, derivative add-on.",
    "lookthrough": "EAD that reaches the borrower through funds we finance or hold.",
    "legal": "EAD where the borrower itself owes us. Look-through exposure is excluded because the fund is our debtor.",
    "secured": "Direct EAD covered by collateral with a valuation less than 12 months old, after haircut.",
    "unsecured": "Direct EAD without collateral cover.",
    "unvalued": "Exposure whose collateral cover is unknown: secured loans without a current valuation, and all look-through exposure.",
    "guaranteed": "Direct EAD, not already covered by collateral, that an eligible third-party guarantee covers.",
    "net": "EAD less eligible collateral and eligible guarantees. Unknown protection is not deducted.",
    "economic": "EAD after moving guaranteed amounts from the borrower to the guarantor.",
}


def measures(lines: list[dict], group_id: int | None = None, all_lines: list[dict] | None = None) -> dict:
    """Exposure measures for a set of ledger lines.

    Economic view: eligible guarantees move EAD from the borrower to the guarantor. For one group (``group_id``) the
    guarantees it has *given* on other borrowers' loans are added from ``all_lines``. For the whole book both sides are
    present, so the move nets to zero and economic exposure equals EAD.
    """
    on = [x for x in lines if x["counted"]]
    s = lambda k, rows=on: float(sum(x[k] for x in rows))  # noqa: E731
    loans = [x for x in on if x["pathway"] == "direct_loan"]
    guaranteed = s("guaranteed")
    given = guaranteed if group_id is None else 0.0
    if group_id is not None and all_lines is not None:
        given = float(sum(g["credit"] for x in all_lines if x["counted"] and x["group_id"] != group_id for g in x["guarantors"] if g["group_id"] == group_id))
    return dict(gross=s("gross"), ead=s("ead"), committed=float(sum(x["drawn"] + x["undrawn"] for x in loans)), contingent=s("contingent"),
                lookthrough=s("ead", [x for x in on if x["pathway"] in LOOKTHROUGH_PATHWAYS]), legal=s("ead", [x for x in on if x["pathway"] in DIRECT_PATHWAYS]),
                secured=s("secured"), unsecured=s("unsecured"), unvalued=s("unvalued"), guaranteed=guaranteed, guarantees_given=given, net=s("net"),
                economic=s("ead") - guaranteed + given)


def bridge(lines: list[dict]) -> dict:
    """Source amounts → adjustments → EAD, in total and by source system. ``difference`` must be zero."""
    systems: dict[str, dict] = {}
    for x in lines:
        r = systems.setdefault(x["system"], dict(system=x["system"], records=0, source_usd=0.0, adjustments=defaultdict(float), ead=0.0, ead_linked=0.0, ead_unlinked=0.0, breaks=0, excluded=0))
        r["records"] += 1
        r["source_usd"] += x["source_usd"]
        for a in x["adjustments"]:
            r["adjustments"][a["type"]] += a["amount"]
        r["ead"] += x["ead"]
        r["ead_linked" if x["group_id"] is not None else "ead_unlinked"] += x["ead"]
        r["breaks"] += x["status"] in ("break", "unresolved")
        r["excluded"] += x["status"] == "excluded"
    out = []
    for r in systems.values():
        r["adjustments"] = {k: float(v) for k, v in r["adjustments"].items()}
        r["difference"] = round(r["source_usd"] + sum(r["adjustments"].values()) - r["ead"], 6)
        out.append(r)
    tot_adj: dict[str, float] = defaultdict(float)
    for r in out:
        for k, v in r["adjustments"].items():
            tot_adj[k] += v
    return dict(systems=sorted(out, key=lambda r: -r["ead"]), source_usd=float(sum(r["source_usd"] for r in out)), adjustments=[dict(type=k, label=ADJUSTMENT_LABELS[k], amount=float(v)) for k, v in tot_adj.items()],
                ead=float(sum(r["ead"] for r in out)), difference=round(float(sum(r["difference"] for r in out)), 6))


def large_exposure_lookthrough(book: Book, lines: list[dict], period: str | None = None) -> dict[int, float]:
    """A second, more conservative look-through, following the method of the Basel large-exposures standard for tranched
    structures: our share of the senior tranche × min(tranche value, the underlying position's nominal).

    It answers "how much could this one name cost us if the rest of the pool were fine", so amounts overlap between
    names and must never be summed across borrowers or added to the book total.
    """
    fp = fund_positions(book, period or book.as_of)
    out: dict[int, float] = defaultdict(float)
    par: dict[tuple[int, int], float] = defaultdict(float)  # one name can appear in a fund through several instruments
    for x in lines:
        if x["group_id"] is None or not x["counted"]:
            continue
        if x["pathway"] == "fund_finance":
            par[(x["group_id"], x["fund_entity_id"])] += x["inputs"]["par"]
        else:
            out[x["group_id"]] += x["ead"]
    for (gid, fid), nominal in par.items():
        f = fp.loc[fid]
        out[gid] += float(f["bank_share"]) * min(float(f["senior_leverage"]), nominal)
    return dict(out)
