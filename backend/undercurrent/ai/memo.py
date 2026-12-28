"""Watchlist memo drafting: deterministic composer (always available) and LLM composer (optional).

Both produce the same structure: typed claims with evidence citations. The deterministic
composer only restates evidence, so it is verifiable by construction; the LLM composer
is asked to do the same, then independently verified.
"""

from __future__ import annotations

import json
import logging

from ..analytics.signal_catalog import rule_name
from .evidence import build_evidence
from .verify import settled_type, verify_memo

log = logging.getLogger("undercurrent.ai.memo")

ACTIONS = {
    "monitor": "Continue standard monitoring",
    "watchlist_early_warning": "Add to watchlist: early warning",
    "watchlist_close_monitoring": "Add to watchlist: close monitoring",
    "workout_referral": "Refer to restructuring / workout",
}

MEMO_SCHEMA = {
    "type": "object",
    "properties": {
        "headline": {"type": "string"},
        "recommendation": {
            "type": "object",
            "properties": {
                "action": {"type": "string", "enum": list(ACTIONS)},
                "text": {"type": "string"},
                "evidence": {"type": "array", "items": {"type": "string"}},
            },
            "required": ["action", "text", "evidence"],
            "additionalProperties": False,
        },
        "sections": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "key": {"type": "string"},
                    "heading": {"type": "string"},
                    "claims": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "text": {"type": "string"},
                                "type": {"type": "string", "enum": ["observed", "calculated", "model", "inference", "hypothesis", "recommendation", "missing"]},
                                "evidence": {"type": "array", "items": {"type": "string"}},
                            },
                            "required": ["text", "type", "evidence"],
                            "additionalProperties": False,
                        },
                    },
                },
                "required": ["key", "heading", "claims"],
                "additionalProperties": False,
            },
        },
        "missing_information": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["headline", "recommendation", "sections", "missing_information"],
    "additionalProperties": False,
}

SYSTEM_PROMPT = """You draft credit watchlist memos for a bank's credit portfolio team. A credit officer will review and approve or return your draft; you never make the decision.

You receive an EVIDENCE PACK: items with IDs (E1, E2, ...), each with a kind (observed, calculated, model, reference), a value, and a display string.

Write a memo as JSON matching the schema. Rules:
1. Every claim has a type: observed (a reported fact), calculated (a deterministic metric), model (a model output), inference (your reasoning from cited evidence), hypothesis (a possible explanation that needs confirming), recommendation (a proposed action), missing (information that is absent).
2. Observed, calculated and model claims must cite the evidence IDs they rely on. Inferences and hypotheses should cite what they are based on.
3. Copy every number exactly as written in an evidence item's display string. Do not compute new numbers (no differences, ratios or sums) and do not round differently. If you need a figure that is not in the pack, add it to missing_information instead.
4. For each material anomaly, give at least two competing explanations as hypotheses, including a benign one, and say what evidence would distinguish them.
5. Be precise and neutral. Do not accuse anyone of fraud; describe inconsistencies and what to verify.
6. The recommendation chooses one action from the enum and lists concrete verification steps. It is a proposal for human approval.
7. Use these section keys in order where relevant: summary, exposure, performance, covenants, reconciliation, market, network, model, contradictions, explanations, next_steps. If known_conflicts is not empty, state every one of them in the contradictions section and do not pick a winner.
8. Keep it tight: 2-5 claims per section, plain sentences, no markdown."""


def _act(pack: dict) -> tuple[str, list[str]]:
    ids = pack["ids"]
    items = {e["id"]: e for e in pack["items"]}
    pd12 = items[ids["pd"]]["value"] if "pd" in ids else 0.0
    sigs = pack["context"]["signals"]
    crit = [s for s in sigs if s["severity"] == "critical"]
    high = [s for s in sigs if s["severity"] == "high"]
    hidden_crit = [s for s in crit if s["code"] in ("UNREPORTED_CLAIMS", "UNEXPLAINED_SECURED_PARTY")]
    cites = [ids[k] for k in ("pd", "unreported_total", "headroom") if k in ids]
    if pd12 >= 0.35 and len(crit) >= 2:
        return "workout_referral", cites
    if pd12 >= 0.20 or hidden_crit:
        return "watchlist_close_monitoring", cites
    if pd12 >= 0.05 or len(high) >= 2:
        return "watchlist_early_warning", cites
    return "monitor", cites


def compose_deterministic(pack: dict) -> dict:
    items = {e["id"]: e for e in pack["items"]}
    ids = pack["ids"]
    ctx = pack["context"]

    def d(key: str) -> str:
        return items[ids[key]]["display"] if key in ids else "n/a"

    def has(*keys: str) -> bool:
        return all(k in ids for k in keys)

    def moved(now: str, before: str) -> str:
        a, b = items[ids[now]]["value"], items[ids[before]]["value"]
        return "against" if a is None or b is None or d(now) == d(before) else "up from" if a > b else "down from"

    def c(text: str, typ: str, *keys: str) -> dict:
        return dict(text=text, type=typ, evidence=[ids.get(k, k) for k in keys if (k in ids or k.startswith("E"))])

    sections = []
    # summary
    s = []
    article = "an" if ctx["sector"][:1].lower() in "aeiou" else "a"
    who = f"{ctx['name']} is {article} {ctx['sector']} borrower group based in {ctx['country']}"
    who += f", sponsor-backed by {ctx['sponsor']}." if ctx.get("sponsor") else "."
    s.append(c(who, "observed", "name", "sector", "country", *(["sponsor"] if ctx.get("sponsor") else [])))
    if has("pd"):
        txt = f"The model estimates a 12-month probability of default of {d('pd')}"
        txt += f", against {d('pd_prev')} a year ago." if has("pd_prev") else "."
        s.append(c(txt, "model", "pd", *(["pd_prev"] if has("pd_prev") else [])))
    if has("total_ead"):
        s.append(c(f"Our total exposure is {d('total_ead')}: {d('direct_ead')} direct and {d('lt_ead')} through funds we finance.", "calculated", "total_ead", "direct_ead", "lt_ead"))
    n_crit = sum(1 for x in ctx["signals"] if x["severity"] == "critical")
    strong = [x for x in ctx["signals"] if x["severity"] in ("critical", "high")]
    if strong:
        names = ", ".join(dict.fromkeys(rule_name(x["code"]) for x in strong))
        s.append(c(f"Active critical and high-severity signals: {names}.", "inference", *[k for k in ("pd", "unreported_total", "headroom") if k in ids]))
    sections.append(dict(key="summary", heading="Summary", claims=s))
    # exposure
    s = []
    if has("multiple"):
        s.append(c(f"Look-through raises our exposure to {d('multiple')} the direct figure.", "calculated", "multiple"))
    fund_items = [e for e in pack["items"] if e["label"].startswith("Look-through via ")]
    for e in fund_items[:4]:
        s.append(dict(text=f"{e['label'].replace('Look-through via ', 'Via ')}: {e['display']}.", type="calculated", evidence=[e["id"]]))
    if has("cg_total", "cg_pct"):
        txt = f"The connected group (control plus economic interdependence) totals {d('cg_total')}, {d('cg_pct')} of Tier 1 capital"
        txt += f", versus {d('cg_direct_pct')} on a direct-only view." if has("cg_direct_pct") else "."
        s.append(c(txt, "calculated", "cg_total", "cg_pct", *(["cg_direct_pct"] if has("cg_direct_pct") else [])))
    elif has("cg_pct"):
        s.append(c(f"Exposure is {d('cg_pct')} of Tier 1 capital.", "calculated", "cg_pct"))
    if has("net", "total_ead"):
        parts = [f"{d(k)} is covered by {lab}" for k, lab in (("secured", "valued collateral"), ("guaranteed", "eligible guarantees")) if has(k)]
        s.append(c((f"Of our exposure, {' and '.join(parts)}; " if parts else "No collateral or guarantee gives credit; ") + f"{d('net')} remains after protection.", "calculated",
                   *[k for k in ("secured", "guaranteed", "net") if k in ids]))
    if has("unvalued"):
        s.append(c(f"{d('unvalued')} is legally secured but has no current collateral value, so its cover is unknown.", "calculated", "unvalued"))
    if s:
        sections.append(dict(key="exposure", heading="Exposure & concentration", claims=s))
    # performance
    s = []
    if has("rev", "ebitda", "adj"):
        s.append(c(f"LTM revenue is {d('rev')}; reported EBITDA {d('ebitda')} and adjusted (covenant) EBITDA {d('adj')}.", "observed", "rev", "ebitda", "adj"))
    if has("addback"):
        txt = f"Add-backs make up {d('addback')} of adjusted EBITDA"
        txt += f", {moved('addback', 'addback_prev')} {d('addback_prev')} a year ago." if has("addback_prev") else "."
        s.append(c(txt, "calculated", "addback", *(["addback_prev"] if has("addback_prev") else [])))
    if has("lev"):
        txt = f"Net leverage is {d('lev')} on adjusted EBITDA"
        txt += f" and {d('lev_rep')} on reported EBITDA." if has("lev_rep") else "."
        s.append(c(txt, "calculated", "lev", *(["lev_rep"] if has("lev_rep") else [])))
    if has("icr"):
        s.append(c(f"Interest cover is {d('icr')}.", "calculated", "icr"))
    if has("dso"):
        txt = f"Days sales outstanding are {d('dso')}"
        txt += f", {moved('dso', 'dso_prev')} {d('dso_prev')} a year ago." if has("dso_prev") else "."
        s.append(c(txt, "calculated", "dso", *(["dso_prev"] if has("dso_prev") else [])))
    if has("ocf"):
        s.append(c(f"Operating cash flow was {d('ocf')} of LTM EBITDA.", "calculated", "ocf"))
    if s:
        sections.append(dict(key="performance", heading="Financial performance", claims=s))
    # covenants & liquidity
    s = []
    if has("headroom", "cov_max"):
        s.append(c(f"Covenant headroom is {d('headroom')} against a maximum net leverage of {d('cov_max')} (credit-agreement basis).", "calculated", "headroom", "cov_max"))
    if has("headroom_rep"):
        s.append(c(f"If add-backs were disallowed, leverage headroom would be {d('headroom_rep')}.", "calculated", "headroom_rep"))
        if items[ids["headroom_rep"]]["value"] is not None and items[ids["headroom_rep"]]["value"] < 0 <= (items[ids["headroom"]]["value"] or 0):
            s.append(c("Covenant compliance therefore depends on add-backs being accepted.", "inference", "headroom", "headroom_rep"))
    if has("rcf"):
        s.append(c(f"Our revolver is {d('rcf')} drawn.", "calculated", "rcf"))
    if has("cash_icr"):
        s.append(c(f"Cash covers {d('cash_icr')} quarterly cash interest.", "calculated", "cash_icr"))
    if s:
        sections.append(dict(key="covenants", heading="Covenants & liquidity", claims=s))
    # reconciliation
    s = []
    unrep = [e for e in pack["items"] if e["label"].startswith("Position not in debt schedule")]
    filings = [e for e in pack["items"] if e["label"].startswith("Registry filing by")]
    if has("sched"):
        s.append(c(f"The borrower's debt schedule totals {d('sched')}.", "observed", "sched"))
    for e in unrep:
        s.append(dict(text=f"{e['label'].replace('Position not in debt schedule: ', '')} ({e['display']}) appears in a fund look-through report but not in the debt schedule.", type="observed", evidence=[e["id"]]))
    if has("unreported_ratio"):
        s.append(c(f"Observed claims missing from the schedule equal {d('unreported_ratio')} of scheduled debt.", "calculated", "unreported_ratio", "unreported_total"))
    for e in filings[:4]:
        s.append(dict(text=f"{e['label']} is not explained by any scheduled facility.", type="observed", evidence=[e["id"]]))
    if has("bridge"):
        s.append(c(f"Cash movements unexplained by operating cash flow, capex and reported debt equal {d('bridge')} of revenue.", "calculated", "bridge"))
    if s:
        sections.append(dict(key="reconciliation", heading="Debt reconciliation & collateral", claims=s))
    # market
    s = []
    if has("mark_min"):
        s.append(c(f"The lowest mark among financed funds is {d('mark_min')}, with {d('mark_disp')} points dispersion across holders of the same instrument.", "observed", "mark_min", "mark_disp"))
    if s:
        sections.append(dict(key="market", heading="Market signals", claims=s))
    # network
    s = []
    if has("suppliers_n", "suppliers_ead"):
        s.append(c(f"{d('suppliers_n')} of our borrowers supply this group; our exposure to them is {d('suppliers_ead')}.", "observed", "suppliers_n", "suppliers_ead"))
    sup_items = [e for e in pack["items"] if e["label"].startswith("Supplier ")]
    for e in sup_items[:3]:
        s.append(dict(text=f"{e['label'].replace('Supplier ', '').replace(': revenue share from this group', '')} derives {e['display']} of revenue from this group (third-party estimate).", type="observed", evidence=[e["id"]]))
    if has("dr_count", "dr_eas"):
        s.append(c(f"A default would stress {d('dr_count')} other borrowers in our book (DebtRank), with contagion exposure-at-stress of {d('dr_eas')}.", "model", "dr_count", "dr_eas"))
    cust = [e for e in pack["items"] if e["label"].startswith("Key customer ")]
    for e in cust[:3]:
        s.append(dict(text=f"{e['label'].replace('Key customer ', '').replace(': revenue dependence', '')} is a distressed key customer ({e['display']} of revenue).", type="observed", evidence=[e["id"]]))
    if s:
        sections.append(dict(key="network", heading="Connected exposure & contagion", claims=s))
    # model
    s = []
    if has("drivers"):
        s.append(c(f"Main model drivers: {d('drivers')}.", "model", "drivers"))
    if has("pd_24"):
        s.append(c(f"The 24-month cumulative PD is {d('pd_24')}.", "model", "pd_24"))
    if has("stress_pd"):
        s.append(c(f"The severe global downturn scenario does not raise the model's PD for this company (it scores {d('stress_pd_raw')}), so today's {d('stress_pd')} is kept: stress never lowers a PD here.", "model", "stress_pd", "stress_pd_raw")
                 if has("stress_pd_raw") else c(f"Under the severe global downturn scenario the 12-month PD is {d('stress_pd')}.", "model", "stress_pd"))
    if has("anom"):
        s.append(c(f"The reporting-pattern anomaly score is at {d('anom')} of the scale of all borrower-quarters.", "model", "anom"))
    if s:
        sections.append(dict(key="model", heading="Model view & stress", claims=s))
    # where the evidence disagrees with itself
    if pack.get("conflicts"):
        sections.append(dict(key="contradictions", heading="Evidence that disagrees", claims=[dict(text=x["text"], type="calculated", evidence=x["evidence"]) for x in pack["conflicts"]]))
    # competing explanations
    s = []
    if unrep or filings:
        base = [k for k in ("unreported_total", "filing_first") if k in ids]
        s.append(c("Hypothesis A: the group finances receivables off balance sheet through an SPV or factoring that its debt schedule does not disclose. This is consistent with claims on receivables appearing only in registry and fund data.", "hypothesis", *base, *(["bridge"] if has("bridge") else [])))
        s.append(c("Hypothesis B (benign): the facilities are true-sale arrangements permitted by the credit agreement and simply omitted from this schedule template. This would be confirmed by the intercreditor agreement and lender consent records.", "hypothesis", *base))
        s.append(c("Hypothesis C: a data-linkage error (entity resolution) attributes an unrelated entity's debt to this group. The registry shows the entity's parent, which can be checked directly.", "hypothesis", *(["spv"] if has("spv") else base)))
    if has("bridge") and items[ids["bridge"]]["value"] and items[ids["bridge"]]["value"] >= 0.05:
        s.append(c("The unexplained cash inflow could reflect sponsor equity (no injection is recorded), asset sales, or financing outside reported debt; the cash-flow statement and bank statements would distinguish these.", "hypothesis", "bridge"))
    if has("addback") and items[ids["addback"]]["value"] and items[ids["addback"]]["value"] >= 0.15:
        s.append(c("Rising add-backs may reflect genuine one-off restructuring costs or recurring costs being reclassified; the add-back schedule by category over the last four quarters would distinguish them.", "hypothesis", "addback"))
    if s:
        sections.append(dict(key="explanations", heading="Competing explanations", claims=s))
    # next steps
    action, rec_cites = _act(pack)
    s = []
    if unrep or filings:
        s.append(c("Request a full debt and receivables-financing schedule from the borrower and reconcile it with registry filings and fund look-through positions.", "recommendation", *[k for k in ("unreported_total", "filing_first") if k in ids]))
        s.append(c("Commission a receivables field exam and verify that receivables in our borrowing base are not pledged elsewhere.", "recommendation", *[k for k in ("filing_first",) if k in ids]))
    if has("cg_pct"):
        s.append(c("Reassess the connected-group exposure against large-exposure limits including look-through.", "recommendation", "cg_pct"))
    if has("suppliers_n"):
        s.append(c("Review the suppliers in our book that depend on this group for concentration of the same risk.", "recommendation", "suppliers_n"))
    if has("headroom_rep"):
        s.append(c("Obtain the add-back reconciliation supporting the latest compliance certificate.", "recommendation", "headroom_rep"))
    if not s:
        s.append(c("Continue standard quarterly monitoring.", "recommendation", *rec_cites))
    sections.append(dict(key="next_steps", heading="Recommended next steps", claims=s))
    rec_text = f"{ACTIONS[action]}. "
    if action != "monitor":
        rec_text += "Based on the model PD, the hidden-leverage reconciliation and covenant position cited, pending the steps listed below."
    missing = [f"{m['item']}: {m['why']}" for m in pack["missing"]]
    headline = f"{ctx['name']}: {ACTIONS[action].lower()}"
    if n_crit:
        headline += f" ({n_crit} critical signal{'s' if n_crit > 1 else ''})"
    return dict(headline=headline, recommendation=dict(action=action, text=rec_text, evidence=rec_cites), sections=sections,
                missing_information=missing)


def compose(state, gid: int, provider=None, mode: str = "auto") -> dict:
    """Returns dict(memo, evidence, verification, generator, warnings)."""
    pack = build_evidence(state, gid)
    warnings: list[str] = []
    generator = "deterministic"
    memo = None
    if provider is not None and mode in ("auto", "llm"):
        try:
            from .safety import UNTRUSTED_RULES, sanitise, sanitise_items, wrap
            items, flagged = sanitise_items([{k: v for k, v in e.items() if k in ("id", "kind", "label", "value", "unit", "display", "period")}
                                             | {"source": e["source"].get("type")} for e in pack["items"]])
            ctx = pack["context"]
            slim_ctx = dict(name=ctx.get("name"), sector=ctx.get("sector"), as_of=state.as_of,
                            signals=[dict(code=x["code"], severity=x["severity"], title=sanitise(x["title"])[0]) for x in ctx.get("signals", [])][:15])
            if flagged:
                warnings.append(f"Instruction-like text was removed from evidence {', '.join(flagged)} before it reached the model.")
            user = ("Draft the watchlist memo from the data below.\n"
                    + wrap(json.dumps(dict(case_context=slim_ctx, evidence_pack=items, known_gaps=pack["missing"], known_conflicts=pack.get("conflicts", [])), default=str)))
            memo, meta = provider.generate_json(SYSTEM_PROMPT + "\n\n" + UNTRUSTED_RULES, user, MEMO_SCHEMA)
            generator = f"llm:{meta.get('provider')}:{meta.get('model')}"
            kinds = {e["id"]: e for e in pack["items"]}
            for sec in memo.get("sections", []):
                for claim in sec.get("claims", []):
                    claim["type"] = settled_type(claim, kinds)
            if meta.get("fallback"):
                warnings.append(f"Served by fallback model {meta.get('model')}")
        except Exception as exc:  # noqa: BLE001 - any provider failure falls back to the deterministic composer
            log.warning("LLM memo generation failed: %s", exc)
            warnings.append(f"AI provider unavailable or returned invalid output ({type(exc).__name__}); deterministic draft used.")
            memo = None
    if memo is None:
        memo = compose_deterministic(pack)
    verification = verify_memo(memo, pack)
    return dict(memo=memo, evidence=pack, verification=verification, generator=generator, warnings=warnings)
