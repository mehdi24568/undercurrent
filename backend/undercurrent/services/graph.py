"""Relationship exploration, one node at a time.

The registry (``relationships.build_registry``) stays the only source. This module arranges it for a reader who starts at
one party and opens one branch at a time: legal entities are folded into their company, parallel records between the same
two parties become one link that keeps every record, and each branch has a stated meaning. Amounts of *our* exposure come
from the ledger; amounts others report (a fund's par, a cap, a valuation) are carried separately and labelled as theirs.
"""

from __future__ import annotations

import re
from collections import defaultdict

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import db
from ..analytics.exposure import fund_positions
from .cross_market import CLAIM_CLASSES
from .relationships import TYPES

SEV = {"critical": 3, "high": 2, "watch": 1}
STRENGTH = ("verified_legal", "observed_onchain", "third_party_attribution", "model_inference", "uncertain", "unsupported")
RECORDED = {"verified_legal", "observed_onchain"}
NODE_ID = r"^(G\d{1,7}|E\d{1,7}|I\d{1,7}|X[a-z_]{2,24}:.{1,80})$"
DIGITAL = ("token_issuer", "token_underlying", "holds_token", "wallet_attribution", "collateral_dependency", "settlement_asset", "reserve_bank")

# branch key: family, side of the page, label, what one link of this branch means
BRANCHES = {
    "our_loans": ("lending", "left", "Our loans", "A facility in our own loan system. This party owes us directly."),
    "fund_lenders": ("holding", "left", "Funds that hold its debt", "A fund reports that it holds a loan to this company. Where we finance the fund, part of that loan is our exposure."),
    "owner": ("ownership", "left", "Owner", "Holds shares, according to the corporate registry."),
    "sponsor": ("sponsor", "left", "Private-equity sponsor", "Named as the sponsor by the borrower. This states a role, not a guarantee."),
    "guarantors": ("guarantee", "left", "Guarantors", "Has promised to pay if this company does not, for a named facility and up to a cap."),
    "creditors": ("claim", "left", "Creditors with registered security", "Filed a security interest over this company's assets. The register states no amount."),
    "our_holding": ("instrument", "left", "Our holding", "We hold this instrument or gave this undertaking."),
    "issuer": ("instrument", "left", "Issuer", "The party that owes the instrument."),
    "legal": ("ownership", "right", "Legal entities", "Companies it owns, according to the corporate registry."),
    "connected": ("connected", "right", "Connected companies", "One of the two earns at least 50% of its revenue from the other. Derived from a vendor estimate."),
    "customers": ("trade", "right", "Customers it depends on", "This company earns part of its revenue there, by a vendor's estimate."),
    "suppliers": ("trade", "right", "Suppliers that depend on it", "These companies earn part of their revenue from it, by a vendor's estimate."),
    "issued": ("instrument", "right", "Securities and undertakings", "Instruments it issued, or undertakings given on its behalf."),
    "pledged": ("collateral", "right", "Collateral pledged to us", "Assets that secure our facilities to it."),
    "borrowers": ("lending", "right", "Companies we lend to", "A facility in our own loan system."),
    "financed_funds": ("lending", "right", "Funds we finance", "Our facility to a fund, secured by its pool of loans."),
    "pool": ("holding", "right", "Companies in the pool", "The fund reports a loan to this company. Our share follows from our facility to the fund."),
    "sponsored": ("sponsor", "right", "Companies it sponsors", "Named as sponsor by the borrower."),
    "guaranteed": ("guarantee", "right", "Companies it guarantees", "Has promised to pay for them, for a named facility and up to a cap."),
    "secured_on": ("claim", "right", "Companies it has security over", "Filed a security interest over their assets. The register states no amount."),
    "held_instruments": ("instrument", "right", "Our securities and undertakings", "Instruments we hold or undertakings we gave."),
    "held_collateral": ("collateral", "left", "Collateral we hold", "Assets pledged to secure our facilities."),
    "digital": ("digital", "right", "Digital-asset links", "Tokens, addresses and protocols, each with its own evidence class."),
}
ROUTES = {  # (relationship type, seen from its source or its target) → branch
    ("direct_lending", "in"): "our_loans", ("fund_finance", "in"): "our_loans", ("direct_lending", "out"): "borrowers", ("fund_finance", "out"): "financed_funds",
    ("fund_position", "in"): "fund_lenders", ("pool_position", "in"): "fund_lenders", ("fund_position", "out"): "pool", ("pool_position", "out"): "pool",
    ("ownership", "in"): "owner", ("ownership", "out"): "legal", ("sponsor", "in"): "sponsor", ("sponsor", "out"): "sponsored",
    ("guarantee", "in"): "guarantors", ("guarantee", "out"): "guaranteed", ("secured_claim", "in"): "creditors", ("secured_claim", "out"): "secured_on",
    ("trade_dependency", "out"): "customers", ("trade_dependency", "in"): "suppliers", ("economic_interdependence", "out"): "connected", ("economic_interdependence", "in"): "connected",
    ("issuer_security", "out"): "issued", ("issuer_security", "in"): "issuer", ("our_position", "in"): "our_holding", ("our_position", "out"): "held_instruments",
    ("collateral", "out"): "pledged", ("collateral", "in"): "held_collateral",
}
FAMILIES = {"lending": "Lending by us", "holding": "Fund holdings", "ownership": "Ownership", "sponsor": "Sponsor", "guarantee": "Guarantees", "claim": "Registered security", "trade": "Trade dependence",
            "connected": "Connected group", "instrument": "Instruments", "collateral": "Collateral", "digital": "Digital assets"}


class UnknownNode(KeyError):
    pass


def key_of(end: dict, fold: bool = True) -> str:
    """Stable id of one end of a relationship. ``fold`` replaces a legal entity by the company it belongs to."""
    kind, i = end["kind"], str(end["id"])
    if kind == "obligor":
        return f"G{i}"
    if kind == "instrument":
        return f"I{i}"
    if i.isdigit():
        return f"G{end['group_id']}" if fold and end.get("group_id") is not None else f"E{i}"
    return f"X{kind}:{i}"


class Index:
    """Adjacency over the registry, plus the ledger amounts that belong to its records."""

    def __init__(self, state):
        self.state = state
        reg = state.relationships()
        self.adj: dict[str, list[tuple[dict, str]]] = defaultdict(list)
        self.label: dict[str, dict] = {}
        for r in reg:
            a, b = r["source"], r["target"]
            for end, direction in ((a, "out"), (b, "in")):
                folded = key_of(end)
                exact = key_of(end, fold=False)
                self.label.setdefault(folded, end)
                self.label.setdefault(exact, end)
                self.adj[folded].append((r, direction))
                if exact != folded:
                    self.adj[exact].append((r, direction))
        self.ead: dict[tuple[str, int], float] = defaultdict(float)
        on = [x for x in state.ledger if x["counted"]]
        for x in on:
            self.ead[(x["record"]["type"], int(x["record"]["id"]))] += x["ead"]
            if x.get("instrument_id") is not None:
                self.ead[("instrument", int(x["instrument_id"]))] += x["ead"]
            for g in x["guarantors"]:
                self.ead[("guarantee", int(g["guarantee_id"]))] += g["credit"]
        fp = fund_positions(state.book, state.as_of)
        self.fund_exposure = {int(f): float(r["bl_ead"]) for f, r in fp.iterrows()}
        for f, r in fp.iterrows():
            self.ead[("facility", int(r["facility_id"]))] = float(r["bl_ead"])
            self.fund_exposure[int(f)] = float(r["bl_ead"])
        self.signals: dict[int, list[dict]] = defaultdict(list)
        for x in state.signals_asof:
            self.signals[x["group_id"]].append(x)
        self._degree: dict[str, int] = {}

    def degree(self, node: str) -> int:
        if node not in self._degree:
            self._degree[node] = len({self.other(node, r, d) for r, d in self.adj.get(node, [])} - {node})
        return self._degree[node]

    def other(self, node: str, r: dict, direction: str) -> str:
        """The far end. Links between two legal entities of one company point at the entity, not back at the company."""
        end = r["target"] if direction == "out" else r["source"]
        near = r["source"] if direction == "out" else r["target"]
        if r["type"] == "ownership" and end.get("group_id") is not None and end.get("group_id") == near.get("group_id"):
            return key_of(end, fold=False)
        return key_of(end)


def index(state) -> Index:
    reg = state.relationships()
    cached = state.__dict__.get("_graph_index")
    if cached is None or cached[0] is not reg:
        cached = (reg, Index(state))
        state.__dict__["_graph_index"] = cached
    return cached[1]


def node_card(state, ix: Index, node: str) -> dict:
    b, end = state.book, ix.label.get(node)
    out = dict(id=node, kind="other", label=str(end["label"]) if end else node, group_id=None, entity_id=None, exposure=None, pd=None, severity=None, default=False, sub="", links=ix.degree(node))
    if node[0] == "G":
        gid = int(node[1:])
        if gid not in b.groups.index:
            raise UnknownNode(node)
        g = b.groups.loc[gid]
        e = state.exposures.loc[gid] if gid in state.exposures.index else None
        d, t = (float(e["direct_ead"]), float(e["lt_ead"])) if e is not None else (0.0, 0.0)
        sig = ix.signals.get(gid, [])
        top = max((x["severity"] for x in sig), key=lambda s: SEV[s], default=None)
        out.update(kind="company", label=str(g["name"]), group_id=gid, exposure=dict(direct=d, through_funds=t, total=d + t, pct_tier1=(d + t) / b.tier1_capital), pd=float(state.pd_asof[gid]) if gid in state.pd_asof.index else None,
                   severity=top, default=str(g["status"]) == "default", sub=state.sector_name(g["sector"]), signals=len(sig))
    elif node[0] == "E":
        eid = int(node[1:])
        if eid not in b.entities.index:
            raise UnknownNode(node)
        e = b.entities.loc[eid]
        gid = int(e["group_id"]) if e["group_id"] is not None and e["group_id"] == e["group_id"] else None
        kind = "ours" if eid == b.ours_id else "legal_entity" if gid is not None else str(e["kind"])
        out.update(kind=kind, label=str(e["name"]), entity_id=eid, group_id=gid, sub=" · ".join(str(x) for x in (e["legal_form"], e["country"]) if x and x == x))
        if eid in ix.fund_exposure:
            out["exposure"] = dict(direct=ix.fund_exposure[eid], through_funds=0.0, total=ix.fund_exposure[eid], pct_tier1=ix.fund_exposure[eid] / b.tier1_capital, note="Our facility to the fund. It is already spread over the companies in its pool.")
    elif node[0] == "I":
        iid = int(node[1:])
        if iid not in b.instruments.index:
            raise UnknownNode(node)
        i = b.instruments.loc[iid]
        v = ix.ead.get(("instrument", iid), 0.0)
        out.update(kind="instrument", label=str(i["name"]), group_id=end.get("group_id") if end else None, sub=str(i["instrument_type"]).replace("_", " "), exposure=dict(direct=v, through_funds=0.0, total=v, pct_tier1=v / b.tier1_capital) if v else None)
    elif end is None:
        raise UnknownNode(node)
    else:
        out.update(kind=end["kind"], sub=str(end["kind"]).replace("_", " "))
    return out


def _ended(r: dict, today: str, as_of: str) -> bool:
    """True when the source shows the relationship stopped. One-off snapshots are dated, not ended."""
    if not r["valid_to"] or r["type"] in ("trade_dependency", "economic_interdependence"):
        return False
    v = str(r["valid_to"])
    return v < (as_of if re.fullmatch(r"\d{4}Q[1-4]", v) else today)


def _facts(r: dict) -> list[dict]:
    """What the record itself says, in reading order. Amounts are in USD millions."""
    a = r["attributes"]
    f: list[dict] = []

    def add(label: str, key: str, unit: str = "") -> None:
        v = a.get(key)
        if v is not None and v == v and v != "":
            f.append(dict(label=label, value=v, unit=unit))
    for label, key, unit in (("Ownership", "ownership_pct", "pct100"), ("Facility", "facility_type", ""), ("Ranking", "seniority", ""), ("Drawn", "drawn", "usd_m"), ("Commitment", "commitment", "usd_m"), ("Instrument", "instrument", ""), ("Position par", "par", "usd_m"),
                             ("Position par", "par_usd_m", "usd_m"), ("Mark", "mark", "price"), ("Collateral", "collateral", ""), ("Share of supplier's revenue", "revenue_share", "share"), ("Covers", "coverage_pct", "share"), ("Cap", "cap_usd_m", "usd_m"),
                             ("Guarantee type", "guarantee_type", ""), ("For facility", "facility", ""), ("Collateral type", "collateral_type", ""), ("Valuation", "value_usd_m", "usd_m"), ("Haircut", "haircut", "share"), ("Valued on", "valuation_date", ""),
                             ("Carrying amount", "carrying_usd_m", "usd_m"), ("Nominal", "nominal_usd_m", "usd_m"), ("Type", "instrument_type", ""), ("Maturity", "maturity", ""), ("Name as reported", "raw_name", ""), ("Method", "method", ""), ("Rule", "rule", "")):
        add(label, key, unit)
    if r["type"] == "secured_claim" and a.get("debtor_match"):
        f.append(dict(label="Debtor name", value={"matched_auto": "Linked by the name matcher", "matched_confirmed": "Link confirmed by a person", "unconfirmed": "Not confirmed"}.get(a["debtor_match"], "As registered"), unit=""))
    if a.get("control") is True:
        f.append(dict(label="Control", value="Yes, above 50%", unit=""))
    if a.get("non_accrual"):
        f.append(dict(label="Status", value="On non-accrual", unit=""))
    if a.get("legal_opinion") is False:
        f.append(dict(label="Legal opinion", value="None on file", unit=""))
    return f


OUR_RECORD = {"direct_lending": "facility", "fund_finance": "facility", "fund_position": "holding", "pool_position": "pool_constituent", "our_position": "instrument", "guarantee": "guarantee"}
AMOUNT_LABEL = {"direct_lending": "our exposure", "fund_finance": "our exposure", "fund_position": "our share", "pool_position": "our share", "our_position": "our exposure", "guarantee": "covers of our loan"}


def _confidence(r: dict) -> tuple[float | None, str | None]:
    """A confidence only where something was actually scored, with what it scores. A register entry has none."""
    c, ver, a = r["confidence"], r["verification"], r["attributes"]
    if c is None:
        return None, None
    if ver == "matched_auto" or r["type"] == "secured_claim" and a.get("debtor_match") in ("matched_auto", "unconfirmed"):
        return float(c), "Name match, scored by the entity matcher"
    if ver == "matched_confirmed" or ver == "registry" and a.get("debtor_match") == "matched_confirmed":
        return float(c), "Name match confirmed by a person"
    if ver == "unconfirmed":
        return float(c), "Name match not confirmed"
    if ver in ("estimate", "derived"):
        return float(c), "Vendor's own grade: high 80%, medium 60%, low 40%"
    if r["record"]["type"] == "relationship_record":
        return float(c), "Stated in the source record"
    return None, None


def _record(ix: Index, r: dict, today: str, as_of: str) -> dict:
    kind = OUR_RECORD.get(r["type"])
    ours = ix.ead.get((kind, int(r["record"]["id"]))) if kind else None
    conf, basis = _confidence(r)
    return dict(id=r["id"], type=r["type"], type_label=TYPES[r["type"]], source=dict(id=key_of(r["source"]), label=r["source"]["label"]), target=dict(id=key_of(r["target"]), label=r["target"]["label"]), claim_class=r["claim_class"], verification=r["verification"],
                confidence=conf, confidence_basis=basis, valid_from=r["valid_from"], valid_to=r["valid_to"], observed_at=r["observed_at"], ended=_ended(r, today, as_of),
                record=r["record"], facts=_facts(r), our_amount=float(ours) if ours else None)


def _link(branch: str, origin: str, node: dict, rows: list[dict], raw: list[dict]) -> dict:
    """All records between the same two parties in one branch, summarised without losing any of them."""
    types = sorted({x["type"] for x in rows})
    ours = [x["our_amount"] for x in rows if x["our_amount"] is not None]
    weakest = max((x["claim_class"] for x in rows), key=lambda c: STRENGTH.index(c) if c in STRENGTH else 9)
    strongest = min((x["claim_class"] for x in rows), key=lambda c: STRENGTH.index(c) if c in STRENGTH else 9)
    conf = [x["confidence"] for x in rows if x["confidence"] is not None]
    total = lambda k: sum(float(r["attributes"][k]) for r in raw if r["attributes"].get(k) is not None)  # noqa: E731
    size = None
    for key, label, unit in (("ownership_pct", "owned", "pct100"), ("revenue_share", "of supplier revenue", "share"), ("par", "position par", "usd_m"), ("par_usd_m", "position par", "usd_m"), ("cap_usd_m", "cap", "usd_m"), ("value_usd_m", "valuation", "usd_m"), ("commitment", "commitment", "usd_m")):
        vals = [r["attributes"].get(key) for r in raw if r["attributes"].get(key) is not None]
        if vals:
            size = dict(value=float(max(vals)) if unit in ("pct100", "share") else total(key), label=label, unit=unit)
            break
    names = lambda far: sorted({x[side]["label"] for x in rows for side in ("source", "target") if (x[side]["id"] == node["id"]) is far and x[side]["label"] not in (node["label"], origin)})  # noqa: E731
    return dict(id=f"{branch}|{node['id']}", branch=branch, family=BRANCHES[branch][0], types=types, node=node, our_amount=float(sum(ours)) if ours else None, amount_label=AMOUNT_LABEL.get(types[0]) if ours else None, size=size, claim_class=weakest, best_class=strongest,
                confidence=min(conf) if conf else None, records=rows, ended=all(x["ended"] for x in rows), far_entities=names(True), near_entities=names(False))


def explore(state, node: str, family: list[str] | None = None, branch: str | None = None, limit: int = 8, offset: int = 0, min_exposure: float = 0.0, evidence: str = "all", min_confidence: float = 0.0, risk: str = "all", ended: bool = False) -> dict:
    """The branches around one node. Filters hide links and say how many they hid; they never change a figure."""
    if not re.fullmatch(NODE_ID, node):
        raise UnknownNode(node)
    ix = index(state)
    card = node_card(state, ix, node)
    today, as_of = state.book.knowledge_date or "", state.as_of
    grouped: dict[str, dict[str, list[tuple[dict, dict]]]] = defaultdict(lambda: defaultdict(list))
    top = state.book.groups.at[card["group_id"], "top_entity_id"] if node[0] == "G" else None
    entities = 0
    for r, d in ix.adj.get(node, []):
        far = ix.other(node, r, d)
        if far == node:
            continue
        inside = r["type"] == "ownership" and r["source"].get("group_id") is not None and r["source"].get("group_id") == r["target"].get("group_id")
        if node[0] == "G" and inside:  # both ends are entities of this company: show the first level, deeper levels open from there
            if d == "in":
                continue
            entities += 1
            if top == top and top is not None and str(r["source"]["id"]) != str(int(top)):
                continue
        b = "digital" if r["type"] in DIGITAL else ROUTES[(r["type"], d)]
        grouped[b][far].append((r, _record(ix, r, today, as_of)))
    cards: dict[str, dict] = {}
    out = []
    for key, (fam, side, label, meaning) in BRANCHES.items():
        if key not in grouped or (family and fam not in family) or (branch and key != branch):
            continue
        links, hidden, gone = [], 0, 0
        for far, pairs in grouped[key].items():
            live = [p for p in pairs if ended or not p[1]["ended"]]
            if not live:
                gone += 1
                continue
            cards[far] = cards.get(far) or node_card(state, ix, far)
            link = _link(key, card["label"], cards[far], [x for _, x in live], [r for r, _ in live])
            if _passes(link, min_exposure, evidence, min_confidence, risk):
                links.append(link)
            else:
                hidden += 1
        links.sort(key=lambda x: (-(x["our_amount"] or 0), -((x["node"]["exposure"] or {}).get("total") or 0), -((x["size"] or {}).get("value") or 0), x["node"]["label"]))
        a = [x["our_amount"] for x in links if x["our_amount"] is not None]
        out.append(dict(key=key, family=fam, side=side, label=label, meaning=meaning, count=len(links), hidden=hidden, ended=gone, our_amount=float(sum(a)) if a else None, offset=offset, links=links[offset:offset + limit]))
    return dict(node=card, branches=out, legal_entities=entities + 1 if node[0] == "G" and entities else None, filters=dict(min_exposure=min_exposure, evidence=evidence, min_confidence=min_confidence, risk=risk, ended=ended),
                families=FAMILIES, claim_classes=CLAIM_CLASSES, as_of=as_of, knowledge_date=today)


def _passes(link: dict, min_exposure: float, evidence: str, min_confidence: float, risk: str) -> bool:
    n = link["node"]
    if min_exposure and max(link["our_amount"] or 0.0, (n["exposure"] or {}).get("total") or 0.0) < min_exposure:
        return False
    if evidence == "recorded" and link["best_class"] not in RECORDED or evidence == "known" and link["best_class"] in ("uncertain", "unsupported"):
        return False
    if min_confidence and link["confidence"] is not None and link["confidence"] < min_confidence:
        return False
    if risk == "signals":
        return SEV.get(n["severity"] or "", 0) >= 2
    if risk == "pd10":
        return n["default"] or (n["pd"] or 0.0) >= 0.10
    return True


def detail(s: Session, state, node: str) -> dict:
    """What an analyst needs to know about the selected party before opening another page."""
    ix = index(state)
    card = node_card(state, ix, node)
    out = dict(node=card, connected=None, concentration=None, owners=[], counterparties=[], signals=[], investigations=[], tail=None, reconciliation=None)
    everything = explore(state, node, limit=5)
    out["counterparties"] = [dict(branch=b["key"], label=b["label"], count=b["count"], our_amount=b["our_amount"], top=[dict(id=x["node"]["id"], label=x["node"]["label"], amount=x["our_amount"]) for x in b["links"][:3]]) for b in everything["branches"]]
    out["owners"] = [dict(id=x["node"]["id"], label=x["node"]["label"], role=b["label"], size=x["size"], claim_class=x["claim_class"]) for b in everything["branches"] if b["key"] in ("owner", "sponsor") for x in b["links"]]
    out["legal_entities"] = everything["legal_entities"]
    gid = card["group_id"] if node[0] == "G" else None
    if gid is None:
        return out
    b = state.book
    g = state.cg_by_member.get(gid)
    total = card["exposure"]["total"]
    out["concentration"] = dict(share_of_book=total / state.summary["book_total_ead"] if state.summary["book_total_ead"] else None, pct_tier1=card["exposure"]["pct_tier1"], tier1=b.tier1_capital)
    if g:
        out["connected"] = dict(name=g["name"], lead_group_id=g["lead_group_id"], total=g["total_ead"], pct_tier1=g["pct_tier1"], status=g["status"], members=[dict(group_id=m, name=b.group_name(m)) for m in g["members"]], hidden_by_direct_view=g["hidden_by_direct_view"])
    from ..analytics.signal_catalog import describe
    out["signals"] = [dict(code=x["code"], title=x["title"], severity=x["severity"], basis=describe(x["code"])["basis"], observed_at=x["observed_at"], first_seen=x.get("first_seen")) for x in sorted(ix.signals.get(gid, []), key=lambda x: -SEV[x["severity"]])]
    q = select(db.Investigation).where(db.Investigation.subject_type == "group", db.Investigation.subject_id == str(gid)).order_by(db.Investigation.id.desc())
    out["investigations"] = [dict(id=i.id, title=i.title, status=i.status) for i in s.execute(q).scalars()]
    out["tail"] = tail_contribution(s, state, gid)
    rd = state.recon.get((gid, state.metric(gid, state.as_of, "reported_period") or ""))
    if rd:
        out["reconciliation"] = dict(unreported=float(sum(x["amount"] for x in rd.get("unreported", []))), filings=len(rd.get("unexplained", [])))
    return out


def tail_contribution(s: Session, state, gid: int) -> dict | None:
    """The company's part of the worst 1% of years in the newest stored stress run, or None if no run holds it."""
    from .scenarios import data_hash
    rows = s.execute(select(db.ScenarioRun, db.Scenario).join(db.Scenario, db.Scenario.id == db.ScenarioRun.scenario_id).where(db.Scenario.key != "baseline").order_by(db.ScenarioRun.id.desc()).limit(12)).all()
    now = None
    for run, sc in rows:
        c = run.results.get("contributors")
        if not c:
            continue
        now = now or data_hash(state)
        mine = next((x for x in c if x["group_id"] == gid), None)
        return dict(scenario=sc.name, key=sc.key, run_id=run.id, run_at=run.run_at.isoformat(), run_by=run.run_by, current=run.data_hash == now, companies=len(c), contribution=mine and mine["contribution"], base_contribution=mine and mine["base_contribution"],
                    share=mine and mine["share"], rank=mine and mine["rank"], confidence=run.results["tail"]["confidence"])
    return None


def search(state, q: str, limit: int = 10) -> list[dict]:
    """Companies, funds, lenders, sponsors and instruments by name. Legal entities lead to their company."""
    from rapidfuzz import fuzz, process, utils
    ix = index(state)
    b = state.book
    names = {f"G{int(g)}": str(n) for g, n in b.groups["name"].items()}
    names |= {f"E{int(i)}": str(e["name"]) for i, e in b.entities.iterrows()}
    names |= {f"I{int(i)}": str(n) for i, n in b.instruments["name"].items()} if len(b.instruments) else {}
    out, seen = [], set()
    for name, score, key in process.extract(q, names, scorer=fuzz.WRatio, processor=utils.default_process, limit=limit * 4):
        if score < 60 or key not in ix.adj:
            continue
        end = ix.label[key]
        node = key_of(end) if key[0] == "E" else key
        if node in seen:
            continue
        seen.add(node)
        c = node_card(state, ix, node)
        out.append(dict(id=node, label=c["label"], kind=c["kind"], sub=c["sub"], match=name if name != c["label"] else None, exposure=(c["exposure"] or {}).get("total"), score=round(score)))
    out.sort(key=lambda r: (-r["score"], -(r["exposure"] or 0)))
    return out[:limit]
