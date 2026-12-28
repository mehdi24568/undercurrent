"""The relationship registry: one representation for every economically meaningful link.

Each relationship has a **type**, both ends, a **source** (the record it comes from), a **validity**
period (effective time), and a **verification** status saying how much to trust it:

* ``registry``            — from the corporate or collateral registry (authoritative public record)
* ``system_of_record``    — from our own loan system
* ``matched_auto`` / ``matched_confirmed`` — from a third-party report, linked by the entity matcher
  automatically (with its confidence) or confirmed by an analyst
* ``reported``            — stated by a counterparty in its own reporting
* ``estimate``            — a vendor estimate (trade dependencies)
* ``derived``             — computed by Undercurrent from other relationships (connected groups)

Each also has a **claim class** that separates facts from inferences (see ``cross_market.CLAIM_CLASSES``). An automatic
name match makes the link to a company an *inference*, even when the underlying report is reliable.

Relationships are views over the canonical tables, never copies, so they cannot drift from the data.
A relationship is evidence of a link, not of control or causation; only ``ownership`` above 50% is
treated as control.
"""

from __future__ import annotations

import networkx as nx
import pandas as pd

from ..analytics.book import Book

TYPES = {
    "ownership": "Legal ownership (registry)",
    "sponsor": "Private-equity sponsor",
    "direct_lending": "Our direct facility",
    "fund_finance": "Our back-leverage facility to a fund",
    "fund_position": "Fund holds a loan to the borrower",
    "secured_claim": "Registered security interest",
    "trade_dependency": "Supplier revenue dependence (vendor estimate)",
    "economic_interdependence": "Connected group (≥ 50% revenue dependence)",
    "guarantee": "Guarantee given on one of our loans",
    "issuer_security": "Issuer of a security or undertaking",
    "our_position": "Our holding or undertaking",
    "collateral": "Collateral pool securing our facility",
    "pool_position": "Tokenised fund holds a loan to the borrower",
    "token_issuer": "Issuer of a token",
    "token_underlying": "Token represents another instrument",
    "holds_token": "Address holds tokens",
    "wallet_attribution": "Address attributed to a party",
    "collateral_dependency": "Protocol holds or relies on the token",
    "settlement_asset": "Settles in this token",
    "reserve_bank": "Holds part of the issuer's reserves",
}
_CLASS_BY_VERIFICATION = {"registry": "verified_legal", "system_of_record": "verified_legal", "contract": "verified_legal", "matched_confirmed": "third_party_attribution",
                          "reported": "third_party_attribution", "estimate": "third_party_attribution", "matched_auto": "model_inference", "derived": "model_inference",
                          "unconfirmed": "uncertain"}


def _node(kind: str, id_, label: str, group_id=None) -> dict:
    if isinstance(id_, float):  # a pandas column with gaps holds ids as floats; "1.0" must not become a second party
        id_ = int(id_)
    return dict(kind=kind, id=str(id_), label=str(label), group_id=int(group_id) if group_id is not None and not pd.isna(group_id) else None)


def build_registry(book: Book, aliases: dict[int, dict], cgroups: list[dict], stated: list | None = None) -> list[dict]:
    ents = book.entities
    rel: list[dict] = []

    known: dict[int, dict] = {}

    def ent_node(eid):
        if eid is None or pd.isna(eid):
            return None
        eid = int(eid)
        if eid not in known:
            e = ents.loc[eid]
            known[eid] = _node(str(e["kind"]), eid, e["name"], e["group_id"])
        return dict(known[eid])

    def alias_verification(aid) -> tuple[str, float | None]:
        a = aliases.get(int(aid)) if aid is not None and not pd.isna(aid) else None
        if a is None:
            return "reported", None
        if a["status"] == "confirmed":
            return "matched_confirmed", 1.0
        if a["status"] == "auto":
            return "matched_auto", float(a["confidence"])
        return "unconfirmed", float(a["confidence"])

    # ownership (registry)
    for eid, e in ents[ents["parent_id"].notna()].iterrows():
        pct = e["ownership_pct"]
        rel.append(dict(id=f"own:{eid}", type="ownership", source=ent_node(e["parent_id"]), target=ent_node(eid),
                        valid_from=(e["attributes"] or {}).get("incorporated"), valid_to=None, verification="registry", confidence=1.0,
                        record=dict(type="registry", id=int(eid), source_document_id=_int(e.get("source_document_id"))),
                        attributes=dict(ownership_pct=None if pd.isna(pct) else float(pct), control=bool(pd.notna(pct) and float(pct) > 50))))
    # sponsors
    for gid, g in book.groups[book.groups["sponsor_id"].notna()].iterrows():
        rel.append(dict(id=f"spon:{gid}", type="sponsor", source=ent_node(g["sponsor_id"]), target=_node("obligor", gid, g["name"], gid),
                        valid_from=None, valid_to=None, verification="reported", confidence=None,
                        record=dict(type="group", id=int(gid)), attributes={}))
    # direct facilities and fund finance (loan system)
    bal = book.balances
    span = bal.groupby("facility_id")["period"].agg(["min", "max"])
    ours = _node("bank", book.ours_id, ents.at[book.ours_id, "name"])
    for fid, f in book.facilities[book.facilities["is_ours"]].iterrows():
        s0, s1 = (span.loc[fid, "min"], span.loc[fid, "max"]) if fid in span.index else (None, None)
        last = bal[(bal["facility_id"] == fid) & (bal["period"] == s1)] if s1 else pd.DataFrame()
        if pd.notna(f["fund_entity_id"]):
            tgt, typ = ent_node(f["fund_entity_id"]), "fund_finance"
        elif pd.notna(f["group_id"]):
            tgt, typ = _node("obligor", f["group_id"], book.group_name(int(f["group_id"])), f["group_id"]), "direct_lending"
        else:
            continue
        rel.append(dict(id=f"fac:{fid}", type=typ, source=ours, target=tgt, valid_from=s0, valid_to=None if s1 == book.as_of else s1,
                        verification="system_of_record", confidence=1.0,
                        record=dict(type="facility", id=int(fid), ref=f["facility_ref"], source_document_id=_int(f.get("source_document_id"))),
                        attributes=dict(facility_type=f["facility_type"], seniority=f["seniority"], collateral=f["collateral"],
                                        drawn=float(last["drawn"].sum()) if len(last) else None,
                                        commitment=float(last["commitment"].sum()) if len(last) else None)))
    # fund positions (look-through reports), one relationship per fund × borrower entity × instrument
    h = book.holdings
    for (fund_id, bid, aid, inst), sub in h.groupby(["fund_entity_id", "borrower_entity_id", "alias_id", "instrument"], dropna=False):
        ver, conf = alias_verification(aid)
        tgt = ent_node(bid) if pd.notna(bid) else _node("unresolved", f"alias:{int(aid)}", aliases.get(int(aid), {}).get("raw_name", "unresolved name"))
        last = sub[sub["period"] == sub["period"].max()].iloc[0]
        rel.append(dict(id=f"pos:{int(fund_id)}:{int(aid)}:{inst}", type="fund_position", source=ent_node(fund_id), target=tgt,
                        valid_from=sub["period"].min(), valid_to=None if sub["period"].max() == book.as_of else sub["period"].max(),
                        verification=ver, confidence=conf,
                        record=dict(type="holding", id=int(last["id"]), source_document_id=_int(last.get("source_document_id")),
                                    report_date=last.get("report_date")),
                        attributes=dict(instrument=inst, par=float(last["par"]), mark=float(last["mark"]), non_accrual=bool(last["non_accrual"]),
                                        raw_name=aliases.get(int(aid), {}).get("raw_name"))))
    # registry security interests
    for _, c in book.claims.iterrows():
        ver, conf = alias_verification(c["debtor_alias_id"])
        tgt = ent_node(c["debtor_entity_id"]) or _node("unresolved", f"alias:{int(c['debtor_alias_id'])}",
                                                        aliases.get(int(c["debtor_alias_id"]), {}).get("raw_name", "unresolved debtor"))
        rel.append(dict(id=f"ucc:{int(c['id'])}", type="secured_claim", source=ent_node(c["secured_party_entity_id"]) or _node("party", c["secured_party_raw"], c["secured_party_raw"]),
                        target=tgt, valid_from=c["filed_date"], valid_to=None, verification="registry" if ver != "unconfirmed" else "unconfirmed",
                        confidence=conf, record=dict(type="filing", id=int(c["id"]), ref=c["filing_no"], source_document_id=_int(c.get("source_document_id"))),
                        attributes=dict(collateral=c["collateral"], debtor_match=ver)))
    # trade dependencies (vendor estimate, single snapshot)
    estimate: dict[tuple[int, int], dict] = {}
    for _, t in book.trade.iterrows():
        if pd.isna(t["supplier_group_id"]) or pd.isna(t["customer_group_id"]):
            continue
        s, c = int(t["supplier_group_id"]), int(t["customer_group_id"])
        rel.append(dict(id=f"trade:{int(t['id'])}", type="trade_dependency", source=_node("obligor", s, book.group_name(s), s),
                        target=_node("obligor", c, book.group_name(c), c), valid_from=t.get("as_of"), valid_to=t.get("as_of"),
                        verification="estimate", confidence={"high": 0.8, "medium": 0.6, "low": 0.4}.get(str(t["confidence"])),
                        record=dict(type="trade", id=int(t["id"]), source_document_id=_int(t.get("source_document_id"))),
                        attributes=dict(revenue_share=float(t["share"]), vendor_confidence=t["confidence"],
                                        note="Single vendor snapshot; history assumes the relationship was stable.")))
        estimate[s, c] = rel[-1]
    # derived connected groups
    for g in cgroups:
        for lk in g.get("links", []):
            src = estimate.get((lk["supplier"], lk["customer"]))  # the derived link is no surer than the estimate behind it
            rel.append(dict(id=f"cg:{lk['supplier']}:{lk['customer']}", type="economic_interdependence",
                            source=_node("obligor", lk["supplier"], book.group_name(lk["supplier"]), lk["supplier"]),
                            target=_node("obligor", lk["customer"], book.group_name(lk["customer"]), lk["customer"]),
                            valid_from=src and src["valid_from"], valid_to=src and src["valid_to"], verification="derived", confidence=src and src["confidence"],
                            record=dict(type="connected_group", id=int(g["lead_group_id"]), source_document_id=src and src["record"]["source_document_id"]),
                            attributes=dict(revenue_share=lk["share"], derived_from=src and src["id"], rule="supplier revenue share from the customer ≥ 50%")))
    rel += _instrument_relations(book, ent_node, alias_verification, ours)
    for r in rel:
        r["claim_class"] = r.get("claim_class") or _CLASS_BY_VERIFICATION.get(r["verification"], "uncertain")
        r.setdefault("observed_at", r["record"].get("report_date") or r["valid_to"] or book.knowledge_date or book.as_of)
        r.setdefault("synthetic", True)
    return rel + [_stated(r, ent_node) for r in stated or []]


def _instrument_relations(book: Book, ent_node, alias_verification, ours: dict) -> list[dict]:
    rel: list[dict] = []

    def ins_node(iid: int) -> dict:
        i = book.instruments.loc[iid]
        return _node("instrument", iid, i["name"], i["group_id"])

    def add(rid: str, typ: str, source, target, ver: str, conf, record: dict, attributes: dict, valid_from=None, valid_to=None, **kw) -> None:
        if source and target:
            rel.append(dict(id=rid, type=typ, source=source, target=target, valid_from=valid_from, valid_to=valid_to, verification=ver, confidence=conf, record=record, attributes=attributes, **kw))

    if len(book.instruments):
        span = book.positions.groupby("instrument_id")["period"].agg(["min", "max"]) if len(book.positions) else pd.DataFrame()
        last = book.positions.sort_values("period").groupby("instrument_id").last() if len(book.positions) else pd.DataFrame()
        for iid, i in book.instruments.iterrows():
            ver, conf = alias_verification(i["issuer_alias_id"]) if pd.notna(i["issuer_alias_id"]) else ("system_of_record", 1.0)
            doc = _int(i.get("source_document_id"))
            issuer = ent_node(i["issuer_entity_id"]) or _node("unresolved", f"issuer:{iid}", i["issuer_raw"])
            if pd.isna(i["represents_instrument_id"]):
                add(f"iss:{iid}", "issuer_security", issuer, ins_node(iid), ver, conf, dict(type="instrument", id=int(iid), ref=i["ref"], source_document_id=doc),
                    dict(instrument_type=i["instrument_type"], currency=i["currency"], maturity=i["maturity"]))
            if iid in span.index:
                end = span.at[iid, "max"]
                add(f"hold:{iid}", "our_position", ours, ins_node(iid), "system_of_record", 1.0, dict(type="instrument", id=int(iid), ref=i["ref"], source_document_id=doc),
                    dict(carrying_usd_m=float(last.at[iid, "carrying_usd"]), nominal_usd_m=float(last.at[iid, "nominal_usd"]), book=last.at[iid, "book"]),
                    span.at[iid, "min"], None if end == book.as_of else end)
    for g in book.guarantees.to_dict("records") if len(book.guarantees) else []:
        f = book.facilities.loc[g["facility_id"]]
        tgt = _node("obligor", f["group_id"], book.group_name(int(f["group_id"])), f["group_id"]) if pd.notna(f["group_id"]) else None
        src = ent_node(g["guarantor_entity_id"]) or _node("unresolved", f"guarantor:{g['id']}", g["guarantor_raw"])
        named = pd.notna(g["guarantor_entity_id"])
        # without a legal opinion the document exists, but whether it can be enforced is not established
        ver = "contract" if g["legal_opinion"] and named else "unconfirmed"
        add(f"gua:{g['id']}", "guarantee", src, tgt, ver, 1.0 if ver == "contract" else None, dict(type="guarantee", id=int(g["id"]), ref=g["guarantee_ref"], source_document_id=_int(g.get("source_document_id"))),
            dict(coverage_pct=float(g["coverage_pct"]), cap_usd_m=float(g["cap_usd"]), guarantee_type=g["guarantee_type"], legal_opinion=bool(g["legal_opinion"]), facility=f["facility_ref"]), g["valid_from"], g["valid_to"])
    for k in book.pool_links.to_dict("records") if len(book.pool_links) else []:
        p, f = book.pools.loc[k["pool_id"]], book.facilities.loc[k["facility_id"]]
        gid = p["group_id"] if pd.notna(p["group_id"]) else f["group_id"]
        src = _node("obligor", gid, book.group_name(int(gid)), gid) if pd.notna(gid) else None
        add(f"col:{k['pool_id']}:{k['facility_id']}", "collateral", src, ours, "contract", 1.0, dict(type="collateral_pool", id=int(k["pool_id"]), ref=p["pool_ref"], source_document_id=_int(p.get("source_document_id"))),
            dict(collateral_type=p["collateral_type"], value_usd_m=float(p["value_usd"]), haircut=float(p["haircut"]), valuation_date=p["valuation_date"], facility=f["facility_ref"], rank=int(k["rank"])), p["valuation_date"], None,
            observed_at=p["valuation_date"])
    c = book.constituents
    if len(c):
        first = c.groupby(["instrument_id", "alias_id"])["period"].min()
        for (iid, aid), sub in c.groupby(["instrument_id", "alias_id"]):
            x = sub.sort_values("period").iloc[-1]
            ver, conf = alias_verification(aid)
            add(f"tokpos:{int(iid)}:{int(aid)}", "pool_position", ins_node(int(iid)), ent_node(x["borrower_entity_id"]) or _node("unresolved", f"alias:{int(aid)}", x["borrower_raw"]), ver, conf,
                dict(type="pool_constituent", id=int(x["id"]), source_document_id=_int(x.get("source_document_id"))),
                dict(par_usd_m=float(x["par_usd"]), mark=float(x["mark"]), non_accrual=bool(x["non_accrual"]), raw_name=x["borrower_raw"]), first[(iid, aid)], None if x["period"] == book.as_of else x["period"])
    return rel


def _stated(r, ent_node) -> dict:
    """A relationship that a source states and no other table implies (tokens, wallets, protocols)."""
    def end(kind: str, id_: str, label: str) -> dict:
        return (ent_node(int(id_)) if kind == "entity" and str(id_).isdigit() else None) or _node(kind, id_, label)
    return dict(id=f"rec:{r.id}", type=r.rel_type, source=end(r.source_kind, r.source_id, r.source_label), target=end(r.target_kind, r.target_id, r.target_label), valid_from=r.valid_from, valid_to=r.valid_to,
                verification=r.verification, confidence=r.confidence, claim_class=r.claim_class, observed_at=r.observed_at, synthetic=r.synthetic,
                record=dict(type="relationship_record", id=r.id, source_document_id=r.source_document_id), attributes=dict(r.attributes or {}, method=r.method, evidence=r.evidence))


def _int(v):
    try:
        return None if v is None or pd.isna(v) else int(v)
    except (TypeError, ValueError):
        return None


def for_group(registry: list[dict], gid: int, entity_ids: set[str]) -> list[dict]:
    out = []
    for r in registry:
        ends = (r["source"], r["target"])
        if any(e and (e.get("group_id") == gid or (e["kind"] != "obligor" and e["id"] in entity_ids) or (e["kind"] == "obligor" and e["id"] == str(gid))) for e in ends):
            out.append(r)
    return out


EDGE_TEXT = {
    "supplies": "supplies (revenue dependence)", "sponsors": "is the sponsor of", "holds": "holds a loan to",
    "lends": "lends directly to", "finances": "finances (back-leverage)", "claims": "has a registered claim on",
    "guarantees": "guarantees debt of", "invests": "holds an interest in",
}


def paths(G: nx.MultiDiGraph, source: str, target: str, k: int = 5, cutoff: int = 4, through_bank: bool = False) -> list[dict]:
    """Up to k shortest relationship paths between two nodes, explained edge by edge.

    Two parties can be linked in several ways at once (a sponsor that also supplies, a fund that also guarantees), so
    every step lists all parallel relationships, not just one of them.
    Paths through our own bank are excluded by default: "we lend to both" connects everything and explains nothing.
    """
    U = nx.Graph()
    for u, v, d in G.edges(data=True):
        if not through_bank and (G.nodes[u].get("kind") == "bank" or G.nodes[v].get("kind") == "bank"):
            continue
        if not U.has_edge(u, v):
            U.add_edge(u, v, links=[])
        U.edges[u, v]["links"].append((u, v, d))
    if source not in U or target not in U:
        return []
    out = []
    try:
        for p in nx.shortest_simple_paths(U, source, target):
            if len(p) - 1 > cutoff:
                break
            steps = []
            for a, b in zip(p[:-1], p[1:], strict=True):
                links = [dict(source=u, source_label=G.nodes[u].get("label"), target=v, target_label=G.nodes[v].get("label"),
                              type=d.get("type"), text=EDGE_TEXT.get(d.get("type"), d.get("type")), weight=d.get("weight")) for u, v, d in U.edges[a, b]["links"]]
                steps.append(dict(links[0], parallel=links[1:]))
            out.append(dict(nodes=[dict(id=n, label=G.nodes[n].get("label"), kind=G.nodes[n].get("kind"), group_id=G.nodes[n].get("group_id")) for n in p],
                            steps=steps, length=len(p) - 1))
            if len(out) >= k:
                break
    except nx.NetworkXNoPath:
        return []
    return out
