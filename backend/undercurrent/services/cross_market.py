"""Cross-market view: the bank's (fictional) digital-asset book, and real public tokens observed read-only.

The two never mix. The bank's holdings are synthetic and sit in the exposure ledger like any other position. Public
tokens are real, are not held by the bank, and never enter an exposure figure.

Five distinctions the model keeps, because collapsing them is how on-chain data misleads:

* a token is not its underlying asset; ``represents`` links them and only one is counted;
* an address is not a legal entity; an attribution is a separate claim with its own evidence;
* a transfer is not proof that beneficial ownership moved;
* a contract balance is not proof of an enforceable claim;
* a supply figure covers one network only.
"""

from __future__ import annotations

from collections import defaultdict

from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import db
from ..onchain.collector import collect, recorded_snapshots
from ..onchain.metrics import CONVENTIONS, token_metrics
from ..onchain.registry import DEPENDENCIES, NETWORK, SRC, TOKENS
from ..onchain.rpc import RpcClient
from .audit import record

CLAIM_CLASSES = {
    "observed_onchain": dict(label="Observed on-chain", text="Read from a ledger at a stated block. True as a ledger fact; says nothing about legal rights."),
    "verified_legal": dict(label="Verified record", text="Backed by a contract, a registry entry or our own system of record."),
    "third_party_attribution": dict(label="Stated by a third party", text="Published or reported by someone else, such as an issuer, a fund or a data vendor."),
    "model_inference": dict(label="Inferred", text="Produced by a model or a rule, for example an automatic name match."),
    "uncertain": dict(label="Uncertain", text="Weak or incomplete evidence. Shown for investigation, never used in a figure."),
    "unsupported": dict(label="Unsupported", text="Often repeated, but not found in a source we read. Recorded so that nobody assumes it."),
}
DISTINCTIONS = [
    dict(title="A token is not its underlying asset", text="A token that mirrors a security we already hold is excluded, so the claim is counted once."),
    dict(title="An address is not a company", text="Each attribution is a separate claim, with its method, confidence and date."),
    dict(title="A transfer is not a change of owner", text="Tokens move between accounts of one custodian. We do not infer beneficial ownership from transfers."),
    dict(title="A balance is not an enforceable claim", text="Rights come from the legal terms. A contract balance shows only what the ledger holds."),
]
LIVE_NOTICE = "Asks a public Ethereum node for the current state of these contracts. The node sees this computer's network address and which public contracts were read. No data about you, the bank or its borrowers is sent."


class CrossMarketError(ValueError):
    pass


# ------------------------------------------------------------------ storing observations
def _register_addresses(s: Session) -> None:
    have = {a.address.lower() for a in s.execute(select(db.ChainAddress).where(db.ChainAddress.network == NETWORK["key"])).scalars()}

    def add(address: str, kind: str, label: str, source: str, method: str) -> None:
        if address.lower() in have:
            return
        have.add(address.lower())
        s.add(db.ChainAddress(network=NETWORK["key"], address=address, kind=kind, label=label, claim_class="third_party_attribution", attribution_method=method, confidence=0.95,
                              verification="issuer_published", evidence=[dict(type="web_page", label=SRC[source]["label"], value=SRC[source]["url"])], observed_at=None, synthetic=False))
    for t in TOKENS:
        add(t["address"], "token_contract", t["label"], t["address_source"], "Address published by the issuer; the contract reports the same symbol")
        for p in t["prices"]:
            add(p["address"], "price_contract", p["label"], p["source"], "Address published by the issuer")
        if t["liquidity"]:
            add(t["liquidity"]["address"], "redemption_contract", t["liquidity"]["label"], t["liquidity"]["source"], "Address published by the issuer")
    by_key = {t["key"]: t for t in TOKENS}
    existing = {(r.rel_type, r.source_id, r.target_id) for r in s.execute(select(db.RelationshipRecord).where(db.RelationshipRecord.synthetic.is_(False))).scalars()}
    for d in DEPENDENCIES:
        a, b, doc = by_key[d["source"]], by_key[d["target"]], SRC[d["document"]]
        key = (d["rel_type"], f"{NETWORK['key']}:{a['address']}", f"{NETWORK['key']}:{b['address']}")
        if key in existing:
            continue
        s.add(db.RelationshipRecord(rel_type=d["rel_type"], source_kind="public_token", source_id=key[1], source_label=a["label"], target_kind="public_token", target_id=key[2], target_label=b["label"],
                                    claim_class=d["claim_class"], verification="issuer_published", confidence=d["confidence"], method=d["method"], evidence=[dict(type="web_page", label=doc["label"], value=doc["url"])],
                                    observed_at="2026-12-27T00:00:00Z", attributes={}, synthetic=False))


def store_snapshot(s: Session, snap: dict, mode: str, user: str) -> int:
    """Append observations. History is never rewritten; storing the same block twice in one mode adds nothing."""
    if mode not in ("live", "recorded"):
        raise CrossMarketError("mode must be live or recorded")
    _register_addresses(s)
    b = snap["block"]
    dup = s.execute(select(db.ChainObservation.id).where(db.ChainObservation.network == snap["network"], db.ChainObservation.block_number == b["number"], db.ChainObservation.mode == mode).limit(1)).first()
    if dup:
        return 0
    from datetime import datetime
    at = datetime.fromisoformat(snap["collected_at"].replace("Z", "+00:00"))
    for o in snap["observations"]:
        s.add(db.ChainObservation(network=snap["network"], address=o["address"], metric=o["metric"], value_raw=str(o["value_raw"])[:2000], value=o["value"], unit=o["unit"], block_number=b["number"],
                                  block_hash=b["hash"], block_time=b["time"], observed_at=at, endpoint=snap["endpoint"], method=o["method"], mode=mode, observed_by=user))
    return len(snap["observations"])


def ensure_recorded(s: Session) -> int:
    """Load the snapshots shipped with the product, so the page works without a network connection."""
    return sum(store_snapshot(s, snap, "recorded", "system") for snap in recorded_snapshots())


def refresh_live(s: Session, settings, user: str, client: RpcClient | None = None) -> dict:
    if not settings.chain_live:
        raise CrossMarketError("Live reads are switched off on this installation (UC_CHAIN_LIVE=false)")
    c = client or RpcClient(settings.chain_rpc_url, timeout=settings.chain_timeout_seconds)
    with c:
        snap = collect(c)
    n = store_snapshot(s, snap, "live", user)
    record(s, user, "chain.observe", "network", snap["network"], dict(block=snap["block"]["number"], endpoint=snap["endpoint"], values=n, calls=snap["calls"], problems=len(snap["problems"])))
    return dict(block=snap["block"], stored=n, calls=snap["calls"], problems=snap["problems"], endpoint=snap["endpoint"])


# ------------------------------------------------------------------ views
def _snapshots(s: Session) -> list[dict]:
    """Stored observations grouped by block, newest first."""
    out: dict[tuple, dict] = {}
    for o in s.execute(select(db.ChainObservation).order_by(db.ChainObservation.id)).scalars():
        k = (o.block_number, o.mode)
        g = out.setdefault(k, dict(block=dict(number=o.block_number, hash=o.block_hash, time=o.block_time), mode=o.mode, endpoint=o.endpoint, observed_by=o.observed_by,
                                   observed_at=o.observed_at.isoformat(), values={}))
        g["values"][(o.address, o.metric)] = dict(value=o.value, value_raw=o.value_raw, unit=o.unit, method=o.method)
    return sorted(out.values(), key=lambda g: (g["block"]["number"] or 0, g["mode"] == "live"), reverse=True)


def public_tokens(s: Session) -> dict:
    snaps = _snapshots(s)
    if not snaps:
        return dict(network=NETWORK, latest=None, tokens=[], history=[], conventions=CONVENTIONS, notice=LIVE_NOTICE)
    now = snaps[0]
    older = next((x for x in snaps[1:] if x["block"]["number"] < now["block"]["number"]), None)
    toks = []
    for t in TOKENS:
        m = token_metrics(t, now["values"], now["block"]["time"])
        prev = token_metrics(t, older["values"], older["block"]["time"]) if older else None
        change = m["supply"] / prev["supply"] - 1 if prev and prev["supply"] and m["supply"] is not None else None
        obs = [dict(address=a, metric=k, **v) for (a, k), v in now["values"].items()
               if a in {t["address"], *(p["address"] for p in t["prices"]), *([t["liquidity"]["address"]] if t["liquidity"] else [])}]
        toks.append(dict(key=t["key"], symbol=t["symbol"], label=t["label"], kind=t["kind"], address=t["address"], address_source=SRC[t["address_source"]], facts=t["facts"], unknown=t["unknown"], **m,
                         supply_change=change, observations=obs, history=[dict(block=g["block"]["number"], time=g["block"]["time"], mode=g["mode"], supply=(g["values"].get((t["address"], "total_supply")) or {}).get("value"))
                                                                          for g in reversed(snaps)]))
    head = {k: now[k] for k in ("block", "mode", "endpoint", "observed_by", "observed_at")}
    return dict(network=NETWORK, latest=head, compared_with={k: older[k] for k in ("block", "mode", "observed_at")} if older else None, tokens=toks,
                history=[{k: g[k] for k in ("block", "mode", "endpoint", "observed_by", "observed_at")} for g in snaps[:20]], conventions=CONVENTIONS, notice=LIVE_NOTICE)


def digital_book(s: Session, state) -> dict:
    """The bank's own tokenised positions, as treated in the exposure ledger. Synthetic."""
    b = state.book
    lines = [x for x in state.ledger if x["system"] == "digital_assets"]
    by_ins: dict[int, list[dict]] = defaultdict(list)
    for x in lines:
        by_ins[x["instrument_id"]].append(x)
    items = []
    for iid, xs in by_ins.items():
        i = b.instruments.loc[iid]
        carrying = sum(x["source_usd"] for x in xs)
        rep = next((x.get("represents") for x in xs if x["pathway"] == "representation"), None)
        looked = [x for x in xs if x["pathway"] == "fund_interest"]
        if rep:
            treatment, why = "Not counted", f"Mirrors {rep}, which the treasury book already holds. Counting both would double the exposure."
        elif looked:
            treatment, why = "Looked through", f"Allocated to {len({x['group_id'] for x in looked if x['group_id'] is not None})} borrowers in proportion to the value of each loan in the pool."
        else:
            treatment, why = "Claim on the issuer", "No loan-level holdings are reported, so the exposure stays with the issuer."
        items.append(dict(instrument_id=int(iid), ref=i["ref"], name=i["name"], type=i["instrument_type"], issuer=state.entity_name(i["issuer_entity_id"]) or i["issuer_raw"], rights=(i["attributes"] or {}).get("rights", ""),
                          carrying=carrying, ead=sum(x["ead"] for x in xs), represents=rep, treatment=treatment, why=why, unlinked=sum(x["ead"] for x in looked if x["group_id"] is None), lines=len(xs)))
    items.sort(key=lambda r: -r["carrying"])
    via: dict[int, float] = defaultdict(float)
    for x in lines:
        if x["pathway"] == "fund_interest" and x["group_id"] is not None:
            via[x["group_id"]] += x["ead"]
    overlap = []
    for gid, amt in via.items():
        if gid not in state.exposures.index:
            continue
        tot = float(state.exposures.at[gid, "total_ead"])
        overlap.append(dict(group_id=gid, name=b.group_name(gid), via_token=amt, elsewhere=tot - amt, total=tot, pd_12m=float(state.pd_asof.get(gid)) if gid in state.pd_asof.index else None,
                            status=b.groups.at[gid, "status"], non_accrual=any(x.get("non_accrual") for x in lines if x["group_id"] == gid)))
    overlap.sort(key=lambda r: -r["total"])
    known = sum(1 for r in overlap if r["elsewhere"] > 1e-9)
    rels = [_rel(r, state) for r in s.execute(select(db.RelationshipRecord).where(db.RelationshipRecord.synthetic.is_(True)).order_by(db.RelationshipRecord.id)).scalars()]
    addrs = [dict(id=a.id, address=a.address, kind=a.kind, label=a.label, entity_id=a.entity_id, entity_label=a.entity_label, claim_class=a.claim_class, method=a.attribution_method, confidence=a.confidence,
                  verification=a.verification, observed_at=a.observed_at, evidence=a.evidence) for a in s.execute(select(db.ChainAddress).where(db.ChainAddress.synthetic.is_(True)).order_by(db.ChainAddress.id)).scalars()]
    name_of = {f"{i['instrument_id']}": i for i in items}
    settle = [r for r in rels if r["type"] == "settlement_asset" and r["source"]["id"] in name_of and r["target"]["id"] in name_of]
    deps = []
    for tid in {r["target"]["id"] for r in settle}:
        t = name_of[tid]
        dependents = [name_of[r["source"]["id"]] for r in settle if r["target"]["id"] == tid]
        issuer = b.instruments.at[t["instrument_id"], "issuer_entity_id"]
        reserve = [r for r in rels if r["type"] == "reserve_bank" and r["source"]["kind"] == "entity" and r["source"]["id"] == str(int(issuer))] if issuer == issuer and issuer is not None else []
        deps.append(dict(on=t["name"], direct=t["carrying"], through=[dict(name=d["name"], carrying=d["carrying"]) for d in dependents], total=t["carrying"] + sum(d["carrying"] for d in dependents),
                         reserves=[dict(bank=r["target"]["label"], entity_id=r["target"]["id"], is_us=r["target"]["id"] == str(b.ours_id), share=r["attributes"].get("reserve_share"),
                                        claim_class=r["claim_class"], confidence=r["confidence"], method=r["method"]) for r in reserve]))
    return dict(as_of=state.as_of, instruments=items, carrying=sum(i["carrying"] for i in items), ead=sum(i["ead"] for i in items), excluded=sum(i["carrying"] for i in items if i["represents"]), overlap=overlap,
                overlap_known=known, relationships=rels, addresses=addrs, dependencies=deps, synthetic=True)


def _rel(r: db.RelationshipRecord, state=None) -> dict:
    return dict(id=f"rec:{r.id}", type=r.rel_type, source=dict(kind=r.source_kind, id=r.source_id, label=r.source_label), target=dict(kind=r.target_kind, id=r.target_id, label=r.target_label),
                claim_class=r.claim_class, verification=r.verification, confidence=r.confidence, method=r.method, evidence=r.evidence, observed_at=r.observed_at, valid_from=r.valid_from, valid_to=r.valid_to,
                attributes=r.attributes or {}, synthetic=r.synthetic)


def overview(s: Session, state, settings) -> dict:
    public = public_tokens(s)
    links = [_rel(r) for r in s.execute(select(db.RelationshipRecord).where(db.RelationshipRecord.synthetic.is_(False)).order_by(db.RelationshipRecord.id)).scalars()]
    return dict(book=digital_book(s, state), public=dict(public, relationships=links, live_enabled=settings.chain_live, endpoint=settings.chain_rpc_url.split("//")[-1].split("/")[0]), claim_classes=CLAIM_CLASSES,
                distinctions=DISTINCTIONS, scope="Read-only. This product cannot trade, sign, hold keys or custody assets, and nothing on this page is a recommendation.")
