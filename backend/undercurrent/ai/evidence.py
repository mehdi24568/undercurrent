"""Evidence packs: the only facts a memo or copilot answer may rely on.

Each item has a stable ID (E1, E2, …), a kind (observed | calculated | model | reference),
a value with unit, the period it refers to, a human-readable display string and its source
(document, record id, or calculation). Memos cite these IDs; the verifier checks numbers
against them.
"""

from __future__ import annotations

import logging
from dataclasses import asdict, dataclass, field

from sqlalchemy import select

from .. import db
from ..analytics.book import shift_period
from ..analytics.signal_catalog import rule_name


@dataclass
class Evidence:
    id: str
    kind: str
    category: str
    label: str
    value: float | str | None
    unit: str
    period: str | None
    display: str
    source: dict = field(default_factory=dict)


def fmt(value, unit: str) -> str:
    if value is None:
        return "n/a"
    if unit == "USD m":
        return f"{value:,.1f}m"
    if unit == "%":
        return f"{value * 100:.1f}%"
    if unit == "x":
        return f"{value:.2f}x"
    if unit == "days":
        return f"{value:.0f} days"
    if unit == "pts":
        return f"{value:.1f}"
    if unit == "count":
        return f"{int(round(value))}"
    if unit == "pp":
        return f"{value * 100:+.1f}pp"
    return str(value)


class Pack:
    def __init__(self) -> None:
        self.items: list[Evidence] = []
        self.missing: list[dict] = []

    def add(self, kind: str, category: str, label: str, value, unit: str, period: str | None, source: dict) -> str:
        eid = f"E{len(self.items) + 1}"
        if isinstance(value, float) and value != value:  # NaN
            value = None
        self.items.append(Evidence(eid, kind, category, label, value, unit, period, fmt(value, unit) if unit != "text" else str(value), source))
        return eid

    def by_label(self, label: str) -> Evidence | None:
        return next((e for e in self.items if e.label == label), None)

    def to_dict(self) -> dict:
        return dict(items=[asdict(e) for e in self.items], missing=self.missing)


def find_conflicts(items: list[dict], ids: dict[str, str], signals: list[dict]) -> list[dict]:
    """Places where the evidence disagrees with itself. The memo has to mention each one; the platform does not pick a winner."""
    by = {e["id"]: e for e in items}

    def v(k: str):
        x = by[ids[k]]["value"] if k in ids else None
        return x if isinstance(x, (int, float)) else None

    def d(k: str) -> str:
        return by[ids[k]]["display"]
    out = []

    def add(key: str, text: str, *keys: str) -> None:
        out.append(dict(key=key, text=text, evidence=[ids[k] for k in keys]))
    if v("debt") and v("sched") and abs(v("debt") - v("sched")) > 0.02 * v("debt"):
        add("debt_totals", f"Total debt is {d('debt')} in the borrower's accounts but {d('sched')} in its debt schedule.", "debt", "sched")
    if v("unreported_total"):
        add("unreported_debt", f"Fund reports show {d('unreported_total')} of claims that the borrower's debt schedule leaves out.", "unreported_total")
    if v("headroom") is not None and v("headroom_rep") is not None and v("headroom_rep") < 0 <= v("headroom"):
        add("covenant_basis", f"The covenant test passes with add-backs (headroom {d('headroom')}) and fails without them ({d('headroom_rep')}).", "headroom", "headroom_rep")
    if v("mark_disp") and v("mark_disp") >= 5:
        add("marks", f"Lenders value the same debt {d('mark_disp')} points apart.", "mark_disp")
    crit = [s for s in signals if s["severity"] == "critical" and s["code"] not in ("PD_ELEVATED", "LARGE_EXPOSURE")]
    if v("pd") is not None and v("pd") < 0.05 and crit:
        add("model_vs_signals", f"The model's PD is low ({d('pd')}) although {len(crit)} critical alert{'s are' if len(crit) > 1 else ' is'} active. The model does not see every alert.", "pd")
    return out


def build_evidence(state, gid: int) -> dict:
    prof = state.group_profile(gid)
    card = prof["card"]
    asof = state.as_of
    prev = shift_period(asof, -4)
    with db.session_scope() as s:
        docs = {d.id: dict(path=d.path, description=d.description, sha256=d.sha256[:12]) for d in s.execute(select(db.SourceDocument)).scalars()}

    def doc(doc_id, record: str | None = None, **extra) -> dict:
        d = docs.get(int(doc_id)) if doc_id is not None else None
        return dict(type="document", document_id=int(doc_id) if doc_id is not None else None, document=d["description"] if d else None,
                    path=d["path"] if d else None, sha256=d["sha256"] if d else None, record=record, **extra)

    def calc(formula: str, inputs: list[str]) -> dict:
        return dict(type="calculation", formula=formula, inputs=inputs)

    p = Pack()
    L = prof["latest"]
    Y = prof["year_ago"]
    st_doc = state.metric(gid, asof, "statement_doc")
    loan_doc = next((k for k, v in docs.items() if "Loan system" in v["description"]), None)
    reg_doc = next((k for k, v in docs.items() if "Collateral registry" in v["description"]), None)
    trade_doc = next((k for k, v in docs.items() if "supply-chain" in v["description"]), None)
    ids: dict[str, str] = {}
    basis = prof.get("info_basis") or {}
    rp = basis.get("reported_period") or asof
    rat = basis.get("reported_at")

    # ---------------------------------------------------------- identity
    ids["name"] = p.add("reference", "identity", "Obligor group", card["name"], "text", None, dict(type="registry", record=prof["legal_entities"][0]["ref"] if prof["legal_entities"] else None))
    ids["sector"] = p.add("reference", "identity", "Sector", prof["sector_name"], "text", None, doc(loan_doc, "sector field"))
    ids["country"] = p.add("reference", "identity", "Country", prof["country_name"], "text", None, dict(type="registry"))
    if card["sponsor"]:
        ids["sponsor"] = p.add("observed", "identity", "Sponsor", card["sponsor"], "text", None, doc(loan_doc, "sponsor field"))
    ids["entities"] = p.add("observed", "identity", "Legal entities in group", float(len(prof["legal_entities"])), "count", None,
                            dict(type="registry", records=[e["ref"] for e in prof["legal_entities"]]))
    spvs = [e for e in prof["legal_entities"] if e["kind"] == "spv"]
    if spvs:
        ids["spv"] = p.add("observed", "identity", "Special-purpose entity in group", spvs[0]["name"], "text", None, dict(type="registry", record=spvs[0]["ref"]))

    if basis.get("reported_period"):
        ids["basis"] = p.add("observed", "data", "Latest reported period used for financial figures", rp, "text", rp,
                             doc(st_doc, f"package {rp}" + (f", received {rat}" if rat else "")) if st_doc is not None else dict(type="fund_report", record=rp))
        if rp < asof and card.get("bank_direct"):
            p.missing.append(dict(item=f"Borrower package for {asof}",
                                  why=f"Not received by {basis.get('knowledge_date')}; financial figures are from {rp} and may be stale.", category="financials"))
    # ---------------------------------------------------------- exposure
    ex = prof["exposure"]
    if ex:
        ids["direct_ead"] = p.add("calculated", "exposure", "Our direct exposure (EAD)", ex["direct_ead"], "USD m", asof,
                                  calc("Σ over direct claims: loans, bonds, letters of credit, derivatives (see the exposure ledger)", [f"facility {f['ref']}" for f in prof["facilities"]]))
        ids["lt_ead"] = p.add("calculated", "exposure", "Our look-through exposure via financed funds", ex["lt_ead"], "USD m", asof,
                              calc("Σ of our claim on each fund × this borrower's share of the pool", [f["fund"] for f in ex["funds"]]))
        ids["total_ead"] = p.add("calculated", "exposure", "Our total exposure (direct + look-through)", ex["total_ead"], "USD m", asof,
                                 calc("direct + look-through", [ids["direct_ead"], ids["lt_ead"]]))
        if ex["multiple_of_direct"]:
            ids["multiple"] = p.add("calculated", "exposure", "Total exposure as multiple of direct", ex["multiple_of_direct"], "x", asof,
                                    calc("total / direct", [ids["total_ead"], ids["direct_ead"]]))
        for f in ex["funds"]:
            p.add("calculated", "exposure", f"Look-through via {f['fund']} ({f['instrument']})", f["lt_ead"], "USD m", asof,
                  calc("back-leverage EAD × par / pool", [f"par {f['par']:.1f}m"]))
        protection = [("secured", "Exposure covered by valued collateral", "collateral after haircut, used once per pool"), ("guaranteed", "Exposure covered by eligible guarantees", "coverage limited by cap and remaining exposure"),
                      ("unvalued", "Secured exposure without a current collateral value", "legally secured, but no valuation in the last 12 months"), ("net", "Exposure after collateral and guarantees", "EAD − collateral − guarantees")]
        for k, lab, how in protection:
            if ex.get(k) or k == "net":
                ids[k] = p.add("calculated", "exposure", lab, float(ex[k]), "USD m", asof, calc(how, [ids["total_ead"]]))
        breaks = [(x, b) for x in state.ledger if x["group_id"] == gid and x["counted"] for b in x["breaks"] if b["type"] != "non_accrual"]
        for x, b in breaks[:5]:
            eid = p.add("observed", "reconciliation", f"Reconciliation point on {x['reference']}: {b['label']}", b.get("note") or b["label"], "text", asof, doc(x["source_document_id"], x["line_id"]))
            ids.setdefault("break_first", eid)
    cg = prof["connected_group"]
    if cg and len(cg["members"]) > 1:
        ids["cg_total"] = p.add("calculated", "concentration", "Connected group exposure", cg["total_ead"], "USD m", asof,
                                calc("Σ members (control + economic interdependence ≥50% revenue)", [str(m) for m in cg["members"]]))
        ids["cg_pct"] = p.add("calculated", "concentration", "Connected group exposure / Tier 1 capital", cg["pct_tier1"], "%", asof,
                              calc("connected exposure / Tier 1", [ids["cg_total"]]))
        ids["cg_direct_pct"] = p.add("calculated", "concentration", "Direct-only connected exposure / Tier 1", cg["direct_pct_tier1"], "%", asof,
                                     calc("direct connected exposure / Tier 1", []))
    elif cg:
        ids["cg_pct"] = p.add("calculated", "concentration", "Exposure / Tier 1 capital", cg["pct_tier1"], "%", asof, calc("total exposure / Tier 1", []))
    p.add("reference", "concentration", "Tier 1 capital (demo lender)", state.book.tier1_capital, "USD m", None, dict(type="reference", record="schema_info"))

    # ---------------------------------------------------------- financials
    src = doc(st_doc, f"package {rp}") if st_doc is not None else dict(type="fund_report", record="median of financed-fund reported metrics")
    if L.get("ltm_revenue") is not None:
        ids["rev"] = p.add("observed", "financials", "LTM revenue", L["ltm_revenue"], "USD m", rp, src)
        ids["ebitda"] = p.add("observed", "financials", "LTM EBITDA (reported)", L["ltm_ebitda"], "USD m", rp, src)
        ids["adj"] = p.add("observed", "financials", "LTM adjusted EBITDA (covenant basis)", L["ltm_adjusted_ebitda"], "USD m", rp, src)
        if Y.get("ltm_ebitda") is not None:
            ids["ebitda_prev"] = p.add("observed", "financials", "LTM EBITDA (reported), year ago", Y["ltm_ebitda"], "USD m", prev, doc(state.metric(gid, prev, "statement_doc"), f"package {prev}"))
        ids["debt"] = p.add("observed", "financials", "Total debt (reported)", L["total_debt"], "USD m", rp, src)
        ids["cash"] = p.add("observed", "financials", "Cash", L["cash"], "USD m", rp, src)
        ids["net_debt"] = p.add("calculated", "financials", "Net debt", L["net_debt"], "USD m", rp, calc("total debt − cash", [ids["debt"], ids["cash"]]))
        ab = state.metric(gid, rp, "addback_share")
        ids["addback"] = p.add("calculated", "earnings_quality", "Add-backs share of adjusted EBITDA", ab, "%", rp, calc("LTM add-backs / LTM adjusted EBITDA", [ids["adj"]]))
        ab_prev = state.metric(gid, prev, "addback_share")
        if ab_prev is not None:
            ids["addback_prev"] = p.add("calculated", "earnings_quality", "Add-backs share, year ago", ab_prev, "%", prev, calc("same, 4 quarters earlier", []))
        ids["lev_rep"] = p.add("calculated", "credit", "Net leverage on reported EBITDA", L["lev_rep"], "x", rp, calc("net debt / LTM reported EBITDA", [ids["net_debt"], ids["ebitda"]]))
        if L.get("dso") is not None:
            ids["dso"] = p.add("calculated", "earnings_quality", "Days sales outstanding", L["dso"], "days", rp, calc("receivables / quarterly revenue × 91", []))
            if Y.get("dso") is not None:
                ids["dso_prev"] = p.add("calculated", "earnings_quality", "Days sales outstanding, year ago", Y["dso"], "days", prev, calc("same, 4 quarters earlier", []))
        if L.get("ocf_conversion") is not None:
            ids["ocf"] = p.add("calculated", "earnings_quality", "Cash conversion (LTM OCF / LTM EBITDA)", L["ocf_conversion"], "%", rp, calc("LTM operating cash flow / LTM EBITDA", []))
        if L.get("cash_bridge_gap") is not None:
            ids["bridge"] = p.add("calculated", "hidden_leverage", "Unexplained cash movement / LTM revenue", L["cash_bridge_gap"], "%", rp,
                                  calc("(Δcash − (OCF − capex + Δdebt − PIK)) / LTM revenue, trailing 4 quarters", []))
        if L.get("cash_icr") is not None:
            ids["cash_icr"] = p.add("calculated", "liquidity", "Cash / quarterly cash interest", L["cash_icr"], "x", rp, calc("cash / quarterly cash interest", []))
    else:
        p.missing.append(dict(item="Borrower financial statements", why="Not a direct borrower: only fund-reported metrics are available.", category="financials"))
    if L.get("lev_adj") is not None:
        ids["lev"] = p.add("calculated", "credit", "Net leverage (adjusted EBITDA)", L["lev_adj"], "x", rp, calc("net debt / LTM adjusted EBITDA", []))
    if Y.get("lev_adj") is not None:
        ids["lev_prev"] = p.add("calculated", "credit", "Net leverage (adjusted EBITDA), year ago", Y["lev_adj"], "x", prev, calc("same, 4 quarters earlier", []))
    if L.get("icr") is not None:
        ids["icr"] = p.add("calculated", "credit", "Interest cover (adjusted EBITDA / interest)", L["icr"], "x", rp, calc("LTM adjusted EBITDA / LTM interest", []))
    if L.get("headroom_min") is not None:
        ids["cov_max"] = p.add("calculated", "covenant", "Maximum net leverage covenant (after step-downs and resets)", L["cov_max_lev"], "x", rp,
                               dict(type="covenant_package", record=state.metric(gid, rp, "cov_facility")))
        ids["headroom"] = p.add("calculated", "covenant", "Covenant headroom (credit-agreement basis)", L["headroom_min"], "%", rp, calc("min of leverage and cover headroom", [ids.get("cov_max", "")]))
        if L.get("headroom_reported") is not None:
            ids["headroom_rep"] = p.add("calculated", "covenant", "Leverage covenant headroom if add-backs were disallowed", L["headroom_reported"], "%", rp,
                                        calc("(max leverage − leverage on reported EBITDA) / max leverage", [ids.get("cov_max", ""), ids.get("lev_rep", "")]))
    if L.get("rcf_utilization") is not None:
        ids["rcf"] = p.add("calculated", "liquidity", "Our revolver utilisation", L["rcf_utilization"], "%", asof, doc(loan_doc, "facility balances"))
    # ---------------------------------------------------------- marks
    if L.get("mark_min") is not None:
        ids["mark_min"] = p.add("observed", "market", "Lowest mark among financed funds", L["mark_min"], "pts", rp, dict(type="fund_report"))
        ids["mark_disp"] = p.add("calculated", "market", "Mark dispersion across holders (same instrument)", L["mark_dispersion"], "pts", rp, calc("max − min mark", [ids["mark_min"]]))
    # ---------------------------------------------------------- model
    m = prof["model"]
    if m:
        ids["pd"] = p.add("model", "model", "12-month probability of default", m["pd_12m"], "%", asof, dict(type="model", version=m["version"]))
        if m.get("pd_12m_4q_ago") is not None:
            ids["pd_prev"] = p.add("model", "model", "12-month PD, year ago", m["pd_12m_4q_ago"], "%", prev, dict(type="model", version=m["version"], note="re-scored with current model"))
        if m.get("pd_term"):
            ids["pd_24"] = p.add("model", "model", "24-month cumulative PD", m["pd_term"][7], "%", asof, dict(type="model", version=m["version"]))
        drivers = [d for d in (m.get("drivers") or [])[:5]]
        if drivers:
            txt = "; ".join(f"{d['label']} ({'raises' if d['contribution'] > 0 else 'lowers'} risk)" for d in drivers)
            ids["drivers"] = p.add("model", "model", "Top model drivers (TreeSHAP contributions)", txt, "text", asof, dict(type="model", version=m["version"], values=drivers))
        if m.get("rank"):
            ids["rank"] = p.add("model", "model", "Rank in analyst priority queue", float(m["rank"]), "count", asof, dict(type="priority_queue"))
        if m.get("anomaly_score") is not None:
            ids["anom"] = p.add("model", "earnings_quality", "Reporting-anomaly percentile", m["anomaly_score"], "%", asof, dict(type="model", version="iforest-1",
                                values=m.get("anomaly_drivers")))
    # how often each active alert was right on past synthetic quarters that the model had not seen
    bt = (state.evaluation.get("alert_backtest") or {}).get("by_code") or {}
    for s in prof["signals"]:
        r = bt.get(s["code"])
        if r and r.get("precision") is not None and s["severity"] in ("critical", "high") and not str(r.get("verdict", "")).startswith(("too few", "not judged")):
            eid = p.add("calculated", "reliability", f"Past precision of the alert {rule_name(s['code'])} (default within four quarters)", float(r["precision"]), "%", asof,
                        dict(type="backtest", record=s["code"], note=f"{r['alerts']} alerts, synthetic test quarters"))
            ids.setdefault("reliability_first", eid)
    # ---------------------------------------------------------- reconciliation
    rec = prof["reconciliation"]
    if prof["debt_schedule"]["lines"]:
        ids["sched"] = p.add("observed", "hidden_leverage", "Debt per borrower's debt schedule", sum(x["outstanding"] for x in prof["debt_schedule"]["lines"]), "USD m",
                             prof["debt_schedule"]["period"], dict(type="document", document="Borrower debt schedules", record=prof["debt_schedule"]["period"]))
    if rec:
        for u in rec.get("unreported", []):
            ids.setdefault("unreported_first", None)
            eid = p.add("observed", "hidden_leverage", f"Position not in debt schedule: {u['fund']} – {u['instrument']} to {u['borrower']}", u["amount"], "USD m", rp,
                        doc(u.get("source_document_id"), f"holding {u['holding_id']}"))
            if ids["unreported_first"] is None:
                ids["unreported_first"] = eid
        total_unrep = sum(u["amount"] for u in rec.get("unreported", []))
        if total_unrep:
            ids["unreported_total"] = p.add("calculated", "hidden_leverage", "Claims observed but absent from debt schedule", total_unrep, "USD m", rp, calc("Σ unreported positions", []))
            if L.get("unreported_claims_ratio") is not None:
                ids["unreported_ratio"] = p.add("calculated", "hidden_leverage", "Unreported claims / scheduled debt", L["unreported_claims_ratio"], "%", rp, calc("unreported / schedule total", []))
        for u in rec.get("unexplained", []):
            eid = p.add("observed", "hidden_leverage", f"Registry filing by {u['secured_party']} on {u['debtor']} ({u['collateral']}), filed {u['filed_date']}",
                        u["filing_no"], "text", rp, doc(u.get("source_document_id") or reg_doc, f"filing {u['filing_no']}"))
            ids.setdefault("filing_first", eid)
        if rec.get("unexplained"):
            p.missing.append(dict(item="Amounts secured by unexplained registry filings", why="Registry filings record the collateral, not the amount owed.", category="hidden_leverage"))
    # ---------------------------------------------------------- network
    distressed_customers = [c for c in prof["customers"] if (c.get("pd_12m") or 0) >= 0.1 or c["status"] == "default"]
    for c in distressed_customers[:4]:
        p.add("observed", "network", f"Key customer {c['name']}: revenue dependence", c["share"], "%", asof, doc(trade_doc, "dependency estimate", confidence=c["confidence"]))
    sup_in_book = [sp for sp in prof["suppliers"] if sp["total_ead"] > 0]
    if sup_in_book:
        ids["suppliers_n"] = p.add("observed", "network", "Our borrowers that supply this group", float(len(sup_in_book)), "count", asof, doc(trade_doc, "dependency estimates"))
        ids["suppliers_ead"] = p.add("calculated", "network", "Our exposure to those suppliers", sum(sp["total_ead"] for sp in sup_in_book), "USD m", asof, calc("Σ supplier total EAD", []))
        for sp in sorted(sup_in_book, key=lambda x: -x["share"])[:5]:
            p.add("observed", "network", f"Supplier {sp['name']}: revenue share from this group", sp["share"], "%", asof, doc(trade_doc, "dependency estimate", confidence=sp["confidence"]))
        p.missing.append(dict(item="Confirmed supplier revenue shares", why="Dependency shares are third-party estimates, not borrower-confirmed.", category="network"))
    dr = state.contagion([gid], 1.0, 0.6)
    if dr["affected_count"]:
        ids["dr_count"] = p.add("model", "network", "Borrowers stressed if this group defaults (DebtRank, κ=0.6)", float(dr["affected_in_book"]), "count", asof, dict(type="scenario", method="DebtRank"))
        ids["dr_eas"] = p.add("model", "network", "Contagion exposure-at-stress in our book", dr["contagion_exposure_at_stress"], "USD m", asof, dict(type="scenario", method="DebtRank", note="h × EAD × LGD"))
    # ---------------------------------------------------------- events
    recent_events = [e for e in prof["events"] if e["period"] > shift_period(asof, -8)]
    for e in recent_events[-8:]:
        p.add("observed", "events", f"Event {e['date']}: {e['type'].replace('_', ' ')}", e["description"], "text", e["period"], doc(e.get("source_document_id"), f"event {e['id']}"))
    # ---------------------------------------------------------- stress (severe scenario, this obligor)
    try:
        from ..analytics.models import FULL_FEATURES, score_frame
        from ..analytics.stress import BUILTIN_SCENARIOS, stressed_features
        rows = state.asof_rows()
        if (gid, asof) in rows.index:
            r = rows.loc[[(gid, asof)]]
            sev = next(x for x in BUILTIN_SCENARIOS if x["key"] == "severe_global")
            raw = float(score_frame(state.prod, stressed_features(r, sev["params"])[FULL_FEATURES])[0, 3])
            spd = max(raw, float(m["pd_12m"]) if m else 0.0)
            ids["stress_pd"] = p.add("model", "stress", "12-month PD under 'Severe global downturn' scenario", spd, "%", asof, dict(type="scenario", scenario="severe_global"))
            if raw < spd:
                ids["stress_pd_raw"] = p.add("model", "stress", "Model score under 'Severe global downturn' before the floor at today's PD", raw, "%", asof, dict(type="scenario", scenario="severe_global"))
    except Exception as exc:  # noqa: BLE001 - evidence must not fail on an optional item
        logging.getLogger("undercurrent.ai.evidence").debug("stress evidence skipped: %s", exc)
    # ---------------------------------------------------------- generic gaps
    if ex and ex["lt_ead"] > 0:
        p.missing.append(dict(item="Positions held by funds we do not finance", why="Look-through covers only the funds that report to us.", category="exposure"))
    if not prof["debt_schedule"]["lines"]:
        p.missing.append(dict(item="Borrower debt schedule", why="No instrument-level schedule on file; hidden-leverage reconciliation not possible.", category="hidden_leverage"))
    out = p.to_dict()
    out["ids"] = {k: v for k, v in ids.items() if v}
    out["conflicts"] = find_conflicts(out["items"], out["ids"], prof["signals"])
    out["context"] = dict(group_id=gid, name=card["name"], as_of=asof, knowledge_date=state.book.knowledge_date, sector=prof["sector_name"], country=prof["country_name"],
                          sponsor=card["sponsor"], signals=[dict(code=s["code"], severity=s["severity"], title=s["title"], since=s.get("since")) for s in prof["signals"]],
                          contagion=dict(affected=[dict(name=a["name"], stress=a["stress"], ead=a["total_ead"]) for a in dr["affected"][:6]]))
    return out
