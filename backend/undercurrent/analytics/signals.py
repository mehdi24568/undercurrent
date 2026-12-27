"""Early-warning signals and the analyst priority queue.

Each signal is a transparent rule over a metric, model output or reconciliation result, with a
severity, a plain-language detail and evidence references (statement, holding, filing, event,
model version) so every alert can be traced to its source.
"""

from __future__ import annotations

import math
from collections import defaultdict

import numpy as np
import pandas as pd

from .book import Book, period_end, shift_period

SEV_POINTS = {"critical": 3, "high": 2, "watch": 1}
PROTECTION_BREAKS = {"guarantee_expired", "guarantee_not_eligible", "valuation_stale", "collateral_contested"}
MIN_AMOUNT = 5.0  # USD m: smaller changes are not worth an analyst's time


def _f(x) -> float | None:
    if x is None:
        return None
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(v) else v


def _pct(x: float) -> str:
    return f"{x * 100:.1f}%"


def protection_at_stake(x: dict, b: dict) -> float:
    """Amount of one record whose protection is in doubt."""
    if b["type"] == "collateral_contested":
        return float(x["secured"])
    if b["type"] == "valuation_stale":
        return float(x["ead"])
    return float(max((min(g["cap"], g["coverage_pct"] * x["ead"]) for g in x["guarantors"] if g["reason"]), default=0.0))


def build_signals(book: Book, panel: pd.DataFrame, scores: pd.DataFrame, anomaly: pd.DataFrame, recon: dict,
                  exposures: pd.DataFrame, groups_cg: list[dict], period: str, model_version: str, lines: list[dict] | None = None,
                  prior: pd.DataFrame | None = None) -> list[dict]:
    """``lines`` is the exposure ledger of the same quarter and ``prior`` the exposures four quarters earlier."""
    out: list[dict] = []
    weak: dict[int, list[tuple[dict, dict]]] = defaultdict(list)
    for x in lines or []:
        if x["group_id"] is not None and x["counted"]:
            weak[x["group_id"]] += [(x, b) for b in x["breaks"] if b["type"] in PROTECTION_BREAKS]
    prev = shift_period(period, -4)
    cg_by_member = {m: g for g in groups_cg for m in g["members"]}
    # who depends on whom (customer -> in-book suppliers)
    suppliers_of: dict[int, list[tuple[int, float]]] = defaultdict(list)
    customers_of: dict[int, list[tuple[int, float]]] = defaultdict(list)
    for _, r in book.trade.dropna(subset=["supplier_group_id", "customer_group_id"]).iterrows():
        s, c = int(r["supplier_group_id"]), int(r["customer_group_id"])
        if s != c:
            suppliers_of[c].append((s, float(r["share"])))
            customers_of[s].append((c, float(r["share"])))
    ev = book.events[book.events["group_id"].notna()]
    by_sponsor: dict[int, list[int]] = defaultdict(list)
    for g, sp in book.groups["sponsor_id"].dropna().items():
        by_sponsor[int(sp)].append(int(g))

    def event_evidence(groups: list[int], kind: str, quarters: int) -> list[dict]:
        rows = ev[ev["group_id"].isin(groups) & (ev["event_type"] == kind) & (ev["period"] <= period) & (ev["period"] > shift_period(period, -quarters))]
        return [dict(type="event", id=int(e["id"]), label=f"{e['event_date']}: {book.group_name(int(e['group_id']))}, {e['description']}",
                     source_document_id=int(e["source_document_id"]), period=e["period"]) for _, e in rows.iterrows()]

    for gid in exposures.index:
        key = (gid, period)
        if key not in panel.index:
            continue
        row = panel.loc[key]
        if row.get("alive", 1) != 1:
            continue
        sigs: list[dict] = []
        rp = row.get("reported_period")
        rp = rp if isinstance(rp, str) else None
        rat = row.get("reported_at")
        rat = rat if isinstance(rat, str) else None
        decision_date = (book.knowledge_date if period == book.as_of else period_end(period))
        # reported information becomes observable when it is received; real-time information at the decision date
        rep_obs = max(rat, period_end(period)) if rat else period_end(period)

        def add(code, family, sev, title, detail, metrics=None, evidence=None, observed_at=None, _sigs=sigs, _gid=gid, _rep=rep_obs):
            reported = any(e.get("type") in ("statement", "holding", "holdings", "debt_schedule", "model") for e in (evidence or []))
            obs = observed_at or (_rep if reported else period_end(period))
            _sigs.append(dict(group_id=int(_gid), period=period, code=code, family=family, severity=sev, title=title, detail=detail,
                              metrics=metrics or {}, evidence=evidence or [], observed_at=obs))

        stmt_ev = [dict(type="statement", id=int(row["statement_id"]), label=f"Borrower package {rp}" + (f" (received {rat})" if rat else ""),
                        source_document_id=int(row["statement_doc"]), period=rp)] if pd.notna(row.get("statement_id")) and rp else []
        if row.get("bank_direct") == 1 and rp and ((period == book.as_of and rp < period) or (period != book.as_of and (row.get("info_age_q") or 0) >= 2)):
            add("PACKAGE_OVERDUE", "data", "watch", f"Latest package is {rp}",
                f"No borrower package for {period if period == book.as_of else shift_period(period, -1)} had been received by {decision_date}; "
                f"figures are from {rp}" + (f" (received {rat})." if rat else "."),
                dict(reported_period=rp, info_age_q=_f(row.get("info_age_q"))), stmt_ev, observed_at=decision_date)
        pd_now = _f(scores["pd_12m"].get(key)) if key in scores.index else None
        pd_prev = _f(scores["pd_12m"].get((gid, prev))) if (gid, prev) in scores.index else None
        model_ev = [dict(type="model", id=model_version, label=f"PD model {model_version} (inputs as known on {rep_obs if rat else decision_date})", period=period)]
        if pd_now is not None:
            if pd_now >= 0.05:
                sev = "critical" if pd_now >= 0.20 else ("high" if pd_now >= 0.10 else "watch")
                add("PD_ELEVATED", "credit", sev, f"12-month PD {_pct(pd_now)}",
                    "Model-estimated probability of default within 4 quarters (calibrated hazard model).",
                    dict(pd_12m=pd_now), model_ev)
            if pd_prev is not None and pd_now >= 0.03 and pd_now >= 2 * pd_prev:
                add("PD_RISING", "credit", "high", f"PD up {pd_now / max(pd_prev, 1e-6):.1f}× in 4 quarters",
                    f"12-month PD moved from {_pct(pd_prev)} ({prev}) to {_pct(pd_now)} ({period}).",
                    dict(pd_12m=pd_now, pd_12m_4q_ago=pd_prev), model_ev)
        hm, hr = _f(row.get("headroom_min")), _f(row.get("headroom_reported"))
        cov_ev = stmt_ev + ([dict(type="facility", id=row.get("cov_facility"), label=f"Covenant package {row.get('cov_facility')}")] if row.get("cov_facility") else [])
        if hm is not None:
            if hm < 0:
                add("COVENANT_BREACH", "covenant", "critical", "Covenant test failed",
                    f"Minimum headroom {_pct(hm)} (max leverage {row.get('cov_max_lev'):.2f}x vs {row.get('lev_adj'):.2f}x).",
                    dict(headroom_min=hm, cov_max_lev=_f(row.get("cov_max_lev")), lev_adj=_f(row.get("lev_adj"))), cov_ev)
            elif hm < 0.20:
                add("COVENANT_HEADROOM", "covenant", "high" if hm < 0.10 else "watch", f"Covenant headroom {_pct(hm)}",
                    f"Closest covenant has {_pct(hm)} headroom on the credit-agreement (adjusted EBITDA) basis.",
                    dict(headroom_min=hm), cov_ev)
            if hr is not None and hr < 0 <= hm:
                add("ADDBACK_DEPENDENCE", "earnings_quality", "high", "Compliance depends on EBITDA add-backs",
                    f"Passes on adjusted EBITDA ({_pct(hm)} headroom) but would fail on reported EBITDA ({_pct(hr)}).",
                    dict(headroom_min=hm, headroom_reported=hr, addback_share=_f(row.get("addback_share"))), cov_ev)
        ab, abc = _f(row.get("addback_share")), _f(row.get("addback_change_4q"))
        if ab is not None and abc is not None and ab >= 0.15 and abc >= 0.06:
            add("ADDBACK_CREEP", "earnings_quality", "high" if ab >= 0.25 else "watch", f"Add-backs {_pct(ab)} of adjusted EBITDA",
                f"Add-back share up {abc * 100:.1f}pp over 4 quarters.", dict(addback_share=ab, addback_change_4q=abc), stmt_ev)
        lc = _f(row.get("lev_change_4q"))
        if lc is not None and lc >= 1.0:
            add("LEVERAGE_DRIFT", "credit", "high" if lc >= 2.0 else "watch", f"Leverage +{lc:.1f}x in 4 quarters",
                f"Net leverage {row.get('lev_adj'):.2f}x.", dict(lev_adj=_f(row.get("lev_adj")), lev_change_4q=lc),
                stmt_ev or [dict(type="holdings", id=int(gid), label=f"Leverage stated in fund reports {period}", period=period)])
        ru, ci = _f(row.get("rcf_utilization")), _f(row.get("cash_icr"))
        if ru is not None and ru >= 0.8:
            add("REVOLVER_UTILISATION", "liquidity", "high", f"Revolver {_pct(ru)} drawn", "Liquidity reliance on our revolving facility.",
                dict(rcf_utilization=ru), [dict(type="facility_balances", id=int(gid), label="Facility balances (loan system)", period=period)])
        if ci is not None and ci < 1.5 and row.get("has_statement") == 1:
            add("CASH_RUNWAY", "liquidity", "high", f"Cash covers {ci:.1f} quarters of interest", "Thin cash buffer against cash interest.",
                dict(cash_icr=ci), stmt_ev)
        oc, eg = _f(row.get("ocf_conversion")), _f(row.get("ebitda_growth_yoy"))
        if oc is not None and oc < 0.3 and (eg is None or eg > -0.05):
            add("CASH_CONVERSION", "earnings_quality", "high" if oc < 0.1 else "watch", f"Cash conversion {oc * 100:.0f}% of EBITDA",
                "EBITDA is stable or growing but operating cash flow is not following.", dict(ocf_conversion=oc, ebitda_growth_yoy=eg), stmt_ev)
        dc, arg = _f(row.get("dso_change_4q")), _f(row.get("ar_minus_rev_growth"))
        if (dc is not None and dc >= 12) or (arg is not None and arg >= 0.15):
            both = (dc or 0) >= 12 and (arg or 0) >= 0.15
            add("RECEIVABLES_BUILD", "earnings_quality", "high" if both else "watch", f"DSO {row.get('dso'):.0f} days ({dc:+.0f} in 4q)" if dc is not None else "Receivables outrunning revenue",
                f"Receivables growth exceeds revenue growth by {(arg or 0) * 100:.0f}pp.", dict(dso=_f(row.get("dso")), dso_change_4q=dc, ar_minus_rev_growth=arg), stmt_ev)
        cb = _f(row.get("cash_bridge_gap"))
        if cb is not None and cb >= 0.05:
            add("CASH_BRIDGE_GAP", "hidden_leverage", "high", f"Unexplained cash inflow {_pct(cb)} of revenue",
                "Cash rose more than operating cash flow, capex and reported debt movements explain. Possible sources: sponsor equity, asset sales, or financing not on the balance sheet.",
                dict(cash_bridge_gap=cb), stmt_ev)
        rd = recon.get((gid, rp)) if rp else None
        ur = _f(row.get("unreported_claims_ratio"))
        if ur is not None and ur > 0.02 and rd:
            amt = sum(x["amount"] for x in rd["unreported"])
            add("UNREPORTED_CLAIMS", "hidden_leverage", "critical", f"{amt:,.0f}m of debt not in borrower's debt schedule",
                f"Positions in fund look-through reports on group entities are absent from the borrower's reported debt schedule ({_pct(ur)} of reported debt, {rp}).",
                dict(unreported_claims=amt, unreported_claims_ratio=ur, items=rd["unreported"]),
                [dict(type="holding", id=x["holding_id"], label=f"{x['fund']}: {x['instrument']} to {x['borrower']}", source_document_id=x["source_document_id"], period=rp) for x in rd["unreported"]]
                + [dict(type="debt_schedule", id=int(gid), label=f"Debt schedule {rp}", period=rp)])
        us = _f(row.get("unexplained_secured_parties"))
        if us and rd and rd["unexplained"]:
            parties = rd["parties"]
            rcv = [u for u in rd["unexplained"] if "receivable" in u["collateral"].lower()]
            add("UNEXPLAINED_SECURED_PARTY", "hidden_leverage", "high" if not rcv else "critical",
                f"{len(parties)} secured part{'y' if len(parties) == 1 else 'ies'} not in debt schedule",
                ("Registry filings by " + ", ".join(parties) + " are not explained by any scheduled facility"
                 + (f"; {len(rcv)} claim(s) on receivables that may compete with our collateral." if rcv else ".")),
                dict(parties=parties, filings=rd["unexplained"]),
                [dict(type="filing", id=u["claim_id"], label=f"{u['filing_no']}: {u['secured_party']} on {u['debtor']} ({u['collateral']})",
                      source_document_id=u["source_document_id"], period=u["filed_date"]) for u in rd["unexplained"]])
        md, mm = _f(row.get("mark_dispersion")), _f(row.get("mark_min"))
        if md is not None and md >= 5:
            add("MARK_DISPERSION", "market", "high" if md >= 8 else "watch", f"Fund marks differ by {md:.1f} pts",
                "Lenders holding the same instrument value it differently, which often precedes a re-mark.", dict(mark_dispersion=md, mark_min=mm),
                [dict(type="holdings", id=int(gid), label=f"Look-through positions {period}", period=period)])
        if mm is not None and mm < 90:
            add("LOW_MARK", "market", "high" if mm < 80 else "watch", f"Lowest fund mark {mm:.1f}",
                "At least one financed fund marks this borrower's debt below 90.", dict(mark_min=mm),
                [dict(type="holdings", id=int(gid), label=f"Look-through positions {period}", period=period)])
        cd = _f(row.get("customer_distress"))
        if cd is not None and cd >= 0.1:
            dist = []
            for c, w in customers_of.get(gid, []):
                dpc = book.groups.at[c, "default_period"] if c in book.groups.index else None
                cp = _f(scores["pd_12m"].get((c, period))) if (c, period) in scores.index else None
                if (isinstance(dpc, str) and dpc <= period) or (cp is not None and cp >= 0.1):
                    dist.append(dict(group_id=int(c), name=book.group_name(c), share=w, pd=cp, defaulted=isinstance(dpc, str) and dpc <= period))
            add("KEY_CUSTOMER_DISTRESS", "network", "high", "Key customer in distress",
                "Revenue depends on customers that have defaulted or are highly leveraged.",
                dict(customer_distress=cd, customers=dist), [dict(type="trade", id=int(gid), label="Supply-chain dependency dataset")])
        sup = [(s, w) for s, w in suppliers_of.get(gid, []) if s in exposures.index and w >= 0.2]
        if len(sup) >= 2:
            ead_sup = float(exposures.loc[[s for s, _ in sup], "total_ead"].sum())
            sev = "high" if (pd_now or 0) >= 0.05 else "watch"
            add("CONTAGION_HUB", "network", sev, f"Key customer of {len(sup)} borrowers in our book",
                f"{len(sup)} of our obligors derive ≥20% of revenue from this group (our exposure to them: {ead_sup:,.0f}m).",
                dict(suppliers=[dict(group_id=int(s), name=book.group_name(s), share=w, total_ead=float(exposures.at[s, "total_ead"])) for s, w in sup],
                     supplier_ead=ead_sup), [dict(type="trade", id=int(gid), label="Supply-chain dependency dataset")])
        sd = _f(row.get("sponsor_defaults_8q"))
        if sd is not None and sd >= 2:
            add("SPONSOR_STRESS", "network", "watch", f"Sponsor had {int(sd)} portfolio defaults in 2 years",
                "Sponsor support capacity or willingness may be reduced.", dict(sponsor_defaults_8q=sd),
                event_evidence([g for g in by_sponsor.get(int(book.groups.at[gid, "sponsor_id"]), []) if g != gid], "default", 8))
        for col, code, title, sev in (("pik_events_4q", "PIK_TOGGLE", "PIK interest elected", "watch"),
                                      ("late_reporting_4q", "LATE_REPORTING", "Late compliance reporting", "watch"),
                                      ("mgmt_change_4q", "MANAGEMENT_CHANGE", "Senior management change", "watch"),
                                      ("rcf_full_draw_4q", "REVOLVER_FULL_DRAW", "Revolver fully drawn", "high"),
                                      ("equity_injection_4q", "EQUITY_INJECTION", "Sponsor equity injection", "watch")):
            v = _f(row.get(col))
            if v and v > 0:
                gev = ev[(ev["group_id"] == gid) & (ev["period"] <= period) & (ev["period"] > shift_period(period, -4))]
                types = {"PIK_TOGGLE": "pik_toggle", "LATE_REPORTING": "late_reporting", "MANAGEMENT_CHANGE": "management_change",
                         "REVOLVER_FULL_DRAW": "revolver_full_draw", "EQUITY_INJECTION": "equity_injection"}
                gev = gev[gev["event_type"] == types[code]]
                add(code, "event", sev, title, f"{int(v)} occurrence(s) in the last 4 quarters.", {col: v},
                    [dict(type="event", id=int(e["id"]), label=f"{e['event_date']}: {e['description']}", source_document_id=int(e["source_document_id"]), period=e["period"]) for _, e in gev.iterrows()])
        wv = _f(row.get("waivers_8q"))
        if wv and wv >= 2:
            add("REPEATED_WAIVERS", "covenant", "high", f"{int(wv)} covenant waivers in 2 years", "Repeated amendments reset covenants.", dict(waivers_8q=wv),
                event_evidence([gid], "covenant_waiver", 8))
        akey = (gid, rp) if rp else key
        if akey in anomaly.index:
            a = anomaly.loc[akey]
            sc = _f(a["anomaly_score"])
            if sc is not None and sc >= 0.95:
                drv = a["anomaly_drivers"] or []
                add("REPORTING_ANOMALY", "earnings_quality", "high" if sc >= 0.98 else "watch", f"Reporting pattern unusual (top {100 - sc * 100:.1f}%)",
                    "Isolation-forest anomaly score on reporting-behaviour features" + (": " + ", ".join(d["label"] for d in drv) if drv else "") + ".",
                    dict(anomaly_score=sc, drivers=drv), stmt_ev)
        now = float(exposures.at[gid, "total_ead"])
        before = float(prior.at[gid, "total_ead"]) if prior is not None and gid in prior.index else 0.0
        if prior is not None and before > 0 and now >= 1.25 * before and now - before >= MIN_AMOUNT:
            top = sorted((x for x in lines or [] if x["group_id"] == gid and x["counted"]), key=lambda x: -x["ead"])[:4]
            add("EXPOSURE_RISE", "concentration", "high" if (pd_now or 0) >= 0.05 else "watch", f"Our exposure up {now / before - 1:.0%} in 4 quarters",
                f"Total exposure moved from {before:,.1f}m ({prev}) to {now:,.1f}m ({period}): direct {float(prior.at[gid, 'direct_ead']):,.1f}m to {float(exposures.at[gid, 'direct_ead']):,.1f}m, "
                f"look-through {float(prior.at[gid, 'lt_ead']):,.1f}m to {float(exposures.at[gid, 'lt_ead']):,.1f}m.",
                dict(total_ead=now, total_ead_4q_ago=before),
                [dict(type="ledger", id=x["line_id"], label=f"{x['reference']}: {x['ead']:,.1f}m", source_document_id=x["source_document_id"], period=period) for x in top])
        gaps = [(x, b, a) for x, b in weak.get(gid, []) if (a := protection_at_stake(x, b)) >= MIN_AMOUNT]
        if gaps:
            say = {"guarantee_expired": "A guarantee has expired and gives no credit", "guarantee_not_eligible": "A guarantee gives no credit", "valuation_stale": "The collateral value is more than 12 months old, so its cover is unknown",
                   "collateral_contested": "Another creditor has filed on the same receivables, and our net exposure still counts them"}
            amt = sum(a for _x, _b, a in gaps)
            add("PROTECTION_GAP", "concentration", "high" if (pd_now or 0) >= 0.05 else "watch", f"Protection on {amt:,.0f}m needs checking",
                " ".join(f"{say[b['type']]}: {x['reference']}, {a:,.1f}m ({b['note']})." for x, b, a in gaps[:3]), dict(amount=amt, reasons=list(dict.fromkeys(b["type"] for _x, b, _a in gaps))),
                [dict(type="ledger", id=x["line_id"], label=f"{x['reference']}: {b['label']}", source_document_id=x["source_document_id"], period=period) for x, b, _a in gaps[:6]])
        cg = cg_by_member.get(gid)
        if cg and cg["pct_tier1"] >= 0.10 and gid == cg["lead_group_id"]:
            sev = "critical" if cg["pct_tier1"] >= 0.25 else "high"
            hidden = cg["hidden_by_direct_view"]
            add("LARGE_EXPOSURE", "concentration", sev, f"Connected exposure {_pct(cg['pct_tier1'])} of Tier 1",
                ("Only visible with look-through: direct exposure is " + _pct(cg["direct_pct_tier1"]) + " of Tier 1." if hidden
                 else f"Direct {cg['direct_ead']:,.0f}m + look-through {cg['lt_ead']:,.0f}m across {len(cg['members'])} group(s)."),
                dict(total_ead=cg["total_ead"], pct_tier1=cg["pct_tier1"], direct_pct_tier1=cg["direct_pct_tier1"], members=cg["members"]),
                [dict(type="ledger", id=x["line_id"], label=f"{x['reference']}: {x['ead']:,.1f}m", source_document_id=x["source_document_id"], period=period)
                 for x in sorted((x for x in lines or [] if x["counted"] and x["group_id"] in cg["members"]), key=lambda x: -x["ead"])[:5]]
                + [dict(type="trade", id=int(k["supplier"]), label=f"{book.group_name(k['supplier'])} earns {k['share']:.0%} of revenue from {book.group_name(k['customer'])} (estimate)") for k in cg["links"][:3]])
        out.extend(sigs)
    return out


def priority_queue(signals: list[dict], exposures: pd.DataFrame, scores_asof: pd.Series, period: str) -> list[dict]:
    """Priority = 100 × (0.45 risk + 0.30 impact + 0.25 corroborating evidence); see SIGNAL_CATALOG for rules.

    Obligors without a model PD use the same declared assumption as the book (median PD of scored obligors)
    and are flagged ``pd_imputed``.
    """
    from .exposure import pd_with_assumption
    by_group: dict[int, list[dict]] = defaultdict(list)
    for s in signals:
        if s["period"] == period:
            by_group[s["group_id"]].append(s)
    rows = []
    filled, _info = pd_with_assumption(exposures, scores_asof) if len(exposures) else (pd.Series(dtype=float), {})
    for gid in exposures.index:
        sigs = by_group.get(gid, [])
        observed = gid in scores_asof.index and not math.isnan(float(scores_asof.get(gid, np.nan)))
        pd12 = float(scores_asof.get(gid)) if observed else np.nan
        ead = float(exposures.at[gid, "total_ead"])
        lgd = float(exposures.at[gid, "lgd"])
        risk = min(1.0, math.sqrt(max(pd12 if observed else float(filled.get(gid, 0.02)), 0.0) / 0.30))
        impact = min(1.0, math.log10(1 + ead * lgd) / math.log10(1 + 400))
        evid = min(1.0, sum(SEV_POINTS[s["severity"]] for s in sigs) / 12)
        prio = 100 * (0.45 * risk + 0.30 * impact + 0.25 * evid)
        rows.append(dict(group_id=int(gid), priority=round(prio, 1), components=dict(risk=round(risk, 3), impact=round(impact, 3), evidence=round(evid, 3)),
                         pd_12m=None if math.isnan(pd12) else pd12, total_ead=ead, direct_ead=float(exposures.at[gid, "direct_ead"]),
                         lt_ead=float(exposures.at[gid, "lt_ead"]), expected_loss=None if math.isnan(pd12) else pd12 * ead * lgd,
                         pd_imputed=not observed,
                         signals=len(sigs), critical=sum(1 for s in sigs if s["severity"] == "critical"),
                         high=sum(1 for s in sigs if s["severity"] == "high"), families=sorted({s["family"] for s in sigs})))
    rows.sort(key=lambda r: -r["priority"])
    for i, r in enumerate(rows, 1):
        r["rank"] = i
    return rows
