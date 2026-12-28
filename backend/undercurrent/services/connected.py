"""Connected exposure as a sequence of steps: direct claims, fund look-through, connected companies, concentration limit.

Nothing is calculated here that the ledger does not already hold. Every step is a set of ledger lines, every line belongs
to exactly one step, and :func:`_check` proves both before the result leaves this module. Grouping companies regroups
lines that are already counted, so for the whole book it adds nothing.
"""

from __future__ import annotations

from collections import defaultdict

from sqlalchemy.orm import Session

from ..analytics.exposure import LARGE_EXPOSURE, LIMIT, fund_positions
from ..analytics.ledger import BREAK_LABELS, DIRECT_PATHWAYS, LOOKTHROUGH_PATHWAYS, PATHWAY_LABELS

PRODUCTS = {"direct_loan": "Loans", "security": "Bonds", "contingent": "Letters of credit and guarantees issued", "derivative": "Derivatives"}
LINES_SHOWN = 40


def _money(x: float) -> str:
    return f"{x:,.1f}m"


def _attention(lines: list[dict]) -> dict:
    """Counted lines whose amount, name or protection is not settled."""
    open_ = [x for x in lines if x["status"] in ("break", "unresolved")]
    kinds: dict[str, list[float]] = defaultdict(list)
    for x in open_:
        for b in x["breaks"]:
            kinds[b["type"]].append(x["ead"])
    return dict(records=len(open_), amount=float(sum(x["ead"] for x in open_)), reasons=[dict(type=k, label=BREAK_LABELS[k], records=len(v), amount=float(sum(v))) for k, v in sorted(kinds.items(), key=lambda kv: -sum(kv[1]))])


def _record(x: dict) -> dict:
    return dict(line_id=x["line_id"], reference=x["reference"], product=x["product"], raw_name=x["raw_name"] or "", group_id=x["group_id"], ead=x["ead"], pathway=x["pathway"], pathway_label=PATHWAY_LABELS[x["pathway"]],
                status=x["status"], reasons=[b["label"] for b in x["breaks"]], report_date=x["report_date"], fund=x["inputs"].get("fund"), par=x["inputs"].get("par"), share=float(x["inputs"]["share"]) if x["inputs"].get("share") is not None else None)


def _component(key: str, kind: str, label: str, lines: list[dict], **kw) -> dict:
    return dict(key=key, type=kind, label=label, amount=float(sum(x["ead"] for x in lines)), records=len(lines), attention=_attention(lines), line_ids=[x["line_id"] for x in lines], **kw)


def _by_product(lines: list[dict], **ledger) -> list[dict]:
    out = [_component(f"product:{p}", "product", PRODUCTS[p], [x for x in lines if x["pathway"] == p], ledger=dict(ledger, pathway=p)) for p in DIRECT_PATHWAYS]
    return [c for c in sorted(out, key=lambda c: -c["amount"]) if c["records"]]


def _by_fund(state, lines: list[dict], **ledger) -> list[dict]:
    """Funds we finance and fund units we hold, with the terms that turn a position into our share of it."""
    fp = fund_positions(state.book, state.as_of)
    groups: dict[tuple, list[dict]] = defaultdict(list)
    for x in lines:
        groups[(x["pathway"], x.get("fund_entity_id") if x["pathway"] == "fund_finance" else x["inputs"].get("fund"))].append(x)
    out = []
    for (pathway, key), ls in groups.items():
        if pathway == "fund_finance":
            f = fp.loc[key] if key in fp.index else None
            name = str(f["name"]) if f is not None else str(ls[0]["inputs"]["fund"])
            par = float(sum(x["inputs"]["par"] for x in ls))
            out.append(_component(f"fund:{int(key)}", "fund", name, ls, fund_entity_id=int(key), relation="We finance this fund", our_facility=float(f["bl_ead"]) if f is not None else None, pool_par=float(f["pool_par"]) if f is not None else None, par=par,
                                  share=par / float(f["pool_par"]) if f is not None and f["pool_par"] else None, ledger=dict(ledger, pathway=pathway, fund_id=int(key))))
        else:
            out.append(_component(f"units:{key}", "fund_units", str(key), ls, fund_entity_id=None, relation="We hold units of this fund", ledger=dict(ledger, pathway=pathway)))
    return sorted(out, key=lambda c: -c["amount"])


def _step(key: str, label: str, kind: str, start: float, amount: float, t1: float, lines: list[dict], components: list[dict], meaning: str, method: str, basis: str = "calculated", **kw) -> dict:
    """``amount`` is what this step adds; ``end`` is the running total after it. Totals add nothing and restate ``end``."""
    end = start if kind in ("subtotal", "total") else start + amount
    return dict(key=key, label=label, kind=kind, amount=amount, start=0.0 if kind in ("subtotal", "total") else start, end=end, pct_tier1=amount / t1 if t1 else None, end_pct_tier1=end / t1 if t1 else None,
                basis=basis, records=len(lines), attention=_attention(lines), components=components, meaning=meaning, method=method, **kw)


def _check(steps: list[dict], used: list[dict], expected: float) -> dict:
    """The proof against double counting: no line twice, and the lines add up to the total shown."""
    ids = [x["line_id"] for x in used]
    total = float(sum(x["ead"] for x in used))
    parts = [c["line_ids"] for s in steps if s["kind"] in ("start", "add") for c in s["components"]]
    flat = [i for p in parts for i in p]
    return dict(records=len(ids), unique_records=len(set(ids)), counted_twice=len(ids) - len(set(ids)), in_components=len(flat), sum_of_records=total, total=expected, difference=round(total - expected, 6),
                ok=len(ids) == len(set(ids)) and sorted(flat) == sorted(ids) and abs(total - expected) < 1e-6)


def _excluded(state, lines: list[dict]) -> list[dict]:
    return [dict(line_id=x["line_id"], reference=x["reference"], label=PATHWAY_LABELS[x["pathway"]], amount=float(x["source_usd"]), reason=x["exclusion"], group_id=x["group_id"], name=state.book.group_name(x["group_id"]) if x["group_id"] is not None else x["raw_name"])
            for x in lines if not x["counted"]]


def _limits(total: float, t1: float) -> dict:
    return dict(tier1=t1, tier1_kind="assumption", threshold=dict(label="Large-exposure threshold", pct=LARGE_EXPOSURE, amount=LARGE_EXPOSURE * t1), limit=dict(label="Single-group limit", pct=LIMIT, amount=LIMIT * t1),
                headroom=LIMIT * t1 - total, used=total / (LIMIT * t1) if t1 else None, status="breach" if t1 and total / t1 >= LIMIT else "large_exposure" if t1 and total / t1 >= LARGE_EXPOSURE else "within",
                note="Tier 1 capital is a declared figure for the fictional lender. The 10% threshold and 25% limit follow the shape of large-exposure rules; this is not a regulatory calculation.")


METHOD = [
    dict(title="One record, one step", text="Every amount is a set of ledger lines. A line belongs to one step only, and the check below proves it on each request."),
    dict(title="Direct claims", text="Loans at the drawn amount plus 50% of the undrawn commitment, bonds at carrying amount, letters of credit at nominal times a conversion factor, derivatives after netting and collateral."),
    dict(title="Fund look-through", text="Our facility to a fund is spread over the fund's positions in proportion to par. The fund itself is not added on top, so its facility is counted once."),
    dict(title="Connected companies", text="Two companies are treated as one risk when one earns at least 50% of its revenue from the other. The link rests on a vendor estimate, so it is an inference, not a legal fact."),
    dict(title="What is left out", text="A token that mirrors a bond we already hold is excluded. Collateral and guarantees never add exposure."),
]


def waterfall_company(state, gid: int) -> dict:
    """One company: its direct claims, its share through funds, then the companies it is connected to."""
    b = state.book
    t1 = float(b.tier1_capital)
    group = state.cg_by_member.get(gid)
    members = [m for m in (group["members"] if group else [gid]) if m != gid]
    on = [x for x in state.ledger if x["counted"] and x["group_id"] in {gid, *members}]
    own = [x for x in on if x["group_id"] == gid]
    direct, through = [x for x in own if x["pathway"] in DIRECT_PATHWAYS], [x for x in own if x["pathway"] in LOOKTHROUGH_PATHWAYS]
    steps, run = [], 0.0

    def add(step: dict) -> None:
        nonlocal run
        steps.append(step)
        run = step["end"]
    amt = lambda ls: float(sum(x["ead"] for x in ls))  # noqa: E731
    name = b.group_name(gid)
    add(_step("direct", "Direct claims", "start", 0.0, amt(direct), t1, direct, _by_product(direct, group_id=gid), f"What we lend to or hold on {name} in our own name.", "Sum of ledger lines booked on this company"))
    add(_step("lookthrough", "Through funds", "add", run, amt(through), t1, through, _by_fund(state, through, group_id=gid), f"Our share of loans to {name} held by funds we finance or own units of.", "Our facility to the fund × position par ÷ fund pool par"))
    add(_step("company", "Company total", "subtotal", run, run, t1, own, [], f"Everything we have at stake on {name} alone.", "Direct claims + through funds"))
    links = (group or {}).get("links", [])
    comps = []
    for m in sorted(members, key=lambda m: -amt([x for x in on if x["group_id"] == m])):
        ls = [x for x in on if x["group_id"] == m]
        why = [dict(supplier=lk["supplier"], supplier_name=b.group_name(lk["supplier"]), customer=lk["customer"], customer_name=b.group_name(lk["customer"]), share=lk["share"]) for lk in links if m in (lk["supplier"], lk["customer"])]
        comps.append(_component(f"group:{m}", "company", b.group_name(m), ls, group_id=m, direct=amt([x for x in ls if x["pathway"] in DIRECT_PATHWAYS]), through_funds=amt([x for x in ls if x["pathway"] in LOOKTHROUGH_PATHWAYS]), links=why, ledger=dict(group_id=m)))
    others = [x for x in on if x["group_id"] != gid]
    if members:
        add(_step("connected", "Connected companies", "add", run, amt(others), t1, others, comps, "Companies whose failure would probably follow, because one earns at least half of its revenue from the other.", "Direct claims and fund share of every other member of the connected group", basis="inference",
                  split=dict(direct=amt([x for x in others if x["pathway"] in DIRECT_PATHWAYS]), through_funds=amt([x for x in others if x["pathway"] in LOOKTHROUGH_PATHWAYS]))))
    add(_step("total", "Connected exposure" if members else "Total exposure", "total", run, run, t1, on, [], "The figure measured against the limit.", "Company total + connected companies"))
    total, d = run, amt(direct)
    missing = []
    if not direct:
        missing.append(dict(item="No direct claim", why="We hold nothing on this company in our own name. All of this exposure comes through funds or connected companies."))
    if not members:
        missing.append(dict(item="No connected company found", why="No revenue link of 50% or more is on file. The vendor covers part of the market, so an unreported link would not show here."))
    if links:
        missing.append(dict(item="Connection rests on an estimate", why="The revenue share comes from one vendor snapshot. Legal control has not been checked for this pair."))
    return dict(scope="company", group_id=gid, name=name, period=state.as_of, knowledge_date=b.knowledge_date, steps=steps, records=[_record(x) for x in sorted(on, key=lambda x: -x["ead"])[:LINES_SHOWN]], records_total=len(on),
                headline=dict(direct=d, total=total, beyond_direct=total - d, beyond_direct_share=(total - d) / total if total else 0.0, multiple=total / d if d > 0 else None),
                limits=_limits(total, t1), connected=dict(name=group["name"], lead_group_id=group["lead_group_id"], members=len(group["members"]), hidden_by_direct_view=group["hidden_by_direct_view"]) if group else None,
                excluded=_excluded(state, [x for x in state.ledger if x["group_id"] in {gid, *members}]), check=_check(steps, on, total), missing=missing, method=METHOD)


def waterfall_book(state) -> dict:
    """The whole book. Connected groups are shown beside it: they regroup these amounts and add nothing."""
    b, t1 = state.book, float(state.book.tier1_capital)
    on = [x for x in state.ledger if x["counted"]]
    pick = lambda paths, linked: [x for x in on if x["pathway"] in paths and (x["group_id"] is not None) == linked]  # noqa: E731
    parts = dict(direct=pick(DIRECT_PATHWAYS, True), other=pick(DIRECT_PATHWAYS, False), through=pick(LOOKTHROUGH_PATHWAYS, True), unlinked=pick(LOOKTHROUGH_PATHWAYS, False))
    steps, run = [], 0.0
    amt = lambda ls: float(sum(x["ead"] for x in ls))  # noqa: E731

    def add(step: dict) -> None:
        nonlocal run
        steps.append(step)
        run = step["end"]
    unresolved = [x for x in parts["other"] if x["status"] == "unresolved"]
    settled = [x for x in parts["other"] if x["status"] != "unresolved"]
    other_components = [c for c in (_component("other:unresolved", "unresolved", "Borrower name not linked yet", unresolved, ledger=dict(status="unresolved")),
                                    _component("other:parties", "party", "Parties outside the borrower groups", settled, names=[state.entity_name(x["entity_id"]) or x["raw_name"] for x in settled], ledger={})) if c["records"]]
    add(_step("direct", "Direct claims", "start", 0.0, amt(parts["direct"]), t1, parts["direct"], _by_product(parts["direct"]), "Loans, bonds, letters of credit and derivatives booked in our own name on known borrowers.", "Sum of ledger lines"))
    add(_step("other", "Direct, not linked", "add", run, amt(parts["other"]), t1, parts["other"], other_components, "Our own claims on names not yet linked to a borrower group, and on a few parties outside those groups.", "Sum of ledger lines without a borrower group"))
    add(_step("direct_view", "Direct view", "subtotal", run, run, t1, parts["direct"] + parts["other"], [], "What a list of our own positions shows.", "Direct claims"))
    add(_step("lookthrough", "Through funds", "add", run, amt(parts["through"]), t1, parts["through"], _by_fund(state, parts["through"]), "Our share of the companies inside the funds we finance or own units of.", "Our facility to the fund × position par ÷ fund pool par"))
    add(_step("unlinked", "Funds, not linked", "add", run, amt(parts["unlinked"]), t1, parts["unlinked"], _by_fund(state, parts["unlinked"], status="unresolved"), "Fund positions whose borrower name is not linked to a known company. The money is counted; the company is not known.", "Same rule, on positions without a linked borrower"))
    add(_step("total", "Total exposure", "total", run, run, t1, on, [], "Everything we have at stake, counted once.", "Direct claims + share through funds"))
    exp = state.exposures
    ranked = [dict(lead_group_id=g["lead_group_id"], name=g["name"], members=[dict(group_id=m, name=b.group_name(m), direct=float(exp.at[m, "direct_ead"]), through_funds=float(exp.at[m, "lt_ead"])) for m in sorted(g["members"], key=lambda m: -exp.at[m, "total_ead"])],
                   lead_direct=float(exp.at[g["lead_group_id"], "direct_ead"]), direct=g["direct_ead"], through_funds=g["lt_ead"], total=g["total_ead"], pct_tier1=g["pct_tier1"], direct_pct_tier1=g["direct_pct_tier1"],
                   status={"limit_breach": "breach", "large_exposure": "large_exposure", "normal": "within"}[g["status"]], hidden_by_direct_view=g["hidden_by_direct_view"], headroom=LIMIT * t1 - g["total_ead"])
              for g in sorted(state.cgroups, key=lambda g: -g["total_ead"])]
    above = [g for g in ranked if g["status"] != "within"]
    direct_view = next(s["end"] for s in steps if s["key"] == "direct_view")
    missing = [dict(item="Company unknown for part of the fund share", why=f"{_money(amt(parts['unlinked']))} sits on fund positions whose borrower name is not linked. It cannot be placed in any connected group until someone confirms the name.")]
    if state.reconciliation["unallocated_ead"] - amt(parts["unlinked"]) > 1e-6:
        missing.append(dict(item="Fund without positions", why="A fund we finance has reported no positions, so its facility cannot be spread."))
    return dict(scope="book", group_id=None, name="Whole book", period=state.as_of, knowledge_date=b.knowledge_date, steps=steps, records=[], records_total=len(on),
                headline=dict(direct=direct_view, total=run, beyond_direct=run - direct_view, beyond_direct_share=(run - direct_view) / run if run else 0.0, multiple=run / direct_view if direct_view else None),
                limits=dict(_limits(0.0, t1), headroom=None, used=None, status=None, applies_to="Limits apply to each connected group, not to the book."),
                groups=dict(shown=ranked[:12], total=len(ranked), connected=sum(len(g["members"]) > 1 for g in ranked), above_threshold=len(above), hidden_by_direct_view=sum(g["hidden_by_direct_view"] for g in above),
                            breaches=sum(g["status"] == "breach" for g in ranked), adds=0.0, note="Grouping adds nothing to the total. It regroups amounts already counted above, to compare them with the limit."),
                excluded=_excluded(state, state.ledger), check=_check(steps, on, state.reconciliation["book_total_ead"]), missing=missing, method=METHOD)


def fund_dossier(s: Session, state, fid: int) -> dict:
    """One fund: our facility or units, its pool, and each position with the part that is ours."""
    from .. import db
    b = state.book
    if fid not in b.funds.index:
        raise KeyError(fid)
    f, e = b.funds.loc[fid], b.entities.loc[fid]
    fp = fund_positions(b, state.as_of)
    terms = fp.loc[fid] if fid in fp.index else None
    ours = {x["record"]["id"]: x for x in state.ledger if x["pathway"] == "fund_finance" and x.get("fund_entity_id") == fid and x["counted"]}
    h = b.holdings[(b.holdings["fund_entity_id"] == fid) & (b.holdings["period"] == state.as_of)]
    prev = b.holdings[(b.holdings["fund_entity_id"] == fid) & (b.holdings["period"] < state.as_of)]
    prev = prev[prev["period"] == prev["period"].max()] if len(prev) else prev
    was = {(r["alias_id"], r["instrument"]): float(r["mark"]) for r in prev.to_dict("records")}
    rows = []
    for r in h.sort_values("par", ascending=False).to_dict("records"):
        x = ours.get(r["id"])
        gid = x["group_id"] if x else (int(r["group_id"]) if r["group_id"] == r["group_id"] and r["group_id"] is not None else None)
        rows.append(dict(holding_id=int(r["id"]), line_id=x["line_id"] if x else None, group_id=gid, name=b.group_name(gid) if gid is not None else None, raw_name=x["raw_name"] if x else None, instrument=r["instrument"], par=float(r["par"]), mark=float(r["mark"]),
                         mark_change=float(r["mark"]) - was[(r["alias_id"], r["instrument"])] if (r["alias_id"], r["instrument"]) in was else None, non_accrual=bool(r["non_accrual"]), our_share=float(x["ead"]) if x else None,
                         pd=float(state.pd_asof[gid]) if gid is not None and gid in state.pd_asof.index else None, direct=float(state.exposures.at[gid, "direct_ead"]) if gid is not None and gid in state.exposures.index else 0.0))
    doc_id = h["source_document_id"].dropna().iloc[0] if len(h) and h["source_document_id"].notna().any() else None
    doc = s.get(db.SourceDocument, int(doc_id)) if doc_id is not None else None
    linked = [r for r in rows if r["group_id"] is not None]
    return dict(fund_entity_id=int(fid), name=str(e["name"]), manager=str(f["manager"]), financed=bool(f["financed"]), period=state.as_of, report_date=h["report_date"].dropna().max() if len(h) and h["report_date"].notna().any() else None,
                facility=dict(drawn=float(terms["bl_drawn"]), commitment=float(terms["bl_commitment"]), exposure=float(terms["bl_ead"]), advance_rate=float(terms["advance_rate"]), bank_share=float(terms["bank_share"]), equity_cushion=float(terms["equity_cushion"]),
                              senior_leverage=float(terms["senior_leverage"])) if terms is not None else None,
                pool=dict(par=float(h["par"].sum()), positions=len(rows), companies=int(len({r["group_id"] for r in linked})), non_accrual_par=float(sum(r["par"] for r in rows if r["non_accrual"])), below_90=int(sum(r["mark"] < 90 for r in rows)), not_linked=len(rows) - len(linked),
                          not_linked_par=float(sum(r["par"] for r in rows if r["group_id"] is None)), also_direct=int(len({r["group_id"] for r in linked if r["direct"] > 0})), top10_share=float(sum(sorted((r["par"] for r in rows), reverse=True)[:10]) / h["par"].sum()) if len(h) and h["par"].sum() else None),
                positions=rows, check=dict(our_shares=float(sum(r["our_share"] or 0 for r in rows)), facility=float(terms["bl_ead"]) if terms is not None else None, difference=round(float(sum(r["our_share"] or 0 for r in rows)) - float(terms["bl_ead"]), 6) if terms is not None and len(h) else None),
                source=dict(id=doc.id, description=doc.description, ingested_at=doc.ingested_at.isoformat(), sha256=doc.sha256[:12]) if doc else None,
                formula="Our share of a position = our facility exposure × position par ÷ pool par", note="Positions and marks are as reported by the fund manager. We have not checked them against the borrower.")
