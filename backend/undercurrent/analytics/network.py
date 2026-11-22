"""Exposure & dependency network: construction, centrality, layout and DebtRank-style contagion.

Nodes: obligor groups, sponsors, funds, our bank, other lenders. Edges carry a type and weight:
``supplies`` (supplier → customer, weight = supplier's revenue share from that customer),
``sponsors``, ``holds`` (fund → borrower, par), ``lends`` (our bank → borrower, EAD),
``finances`` (our bank → fund, back-leverage EAD), ``claims`` (other secured party → borrower, from
registry filings).

Contagion follows DebtRank (Battiston et al., 2012, Sci. Rep. 2:541): a shocked node's stress
``h ∈ [0,1]`` propagates once along each dependency edge, with impact ``W[i→j] = κ · share(j depends on i)``;
each node propagates only in the round after it is first stressed, which prevents double counting
around cycles. Stress is a *relative impairment index*, not a default probability.
"""

from __future__ import annotations

from collections import defaultdict

import networkx as nx
import numpy as np
import pandas as pd

from .book import Book


def dependency_edges(book: Book) -> list[tuple[int, int, float]]:
    """(customer, supplier, share): if the customer is impaired, the supplier is hit in proportion to share."""
    tl = book.trade.dropna(subset=["supplier_group_id", "customer_group_id"])
    out = []
    for _, r in tl.iterrows():
        s, c = int(r["supplier_group_id"]), int(r["customer_group_id"])
        if s != c:
            out.append((c, s, float(r["share"])))
    return out


def build_graph(book: Book, exp: pd.DataFrame, pd12: pd.Series) -> nx.DiGraph:
    G = nx.DiGraph()
    ents = book.entities
    ours = book.ours_id
    G.add_node(f"E{ours}", kind="bank", label=ents.at[ours, "name"], ours=True)
    in_book = set(exp.index)
    for gid, g in book.groups.iterrows():
        tl_related = gid in in_book
        G.add_node(f"G{gid}", kind="obligor", label=g["name"], group_id=int(gid), sector=g["sector"], country=g["country"],
                   in_book=tl_related, status=g["status"], pd=float(pd12.get(gid, np.nan)) if gid in pd12.index else None,
                   direct_ead=float(exp.at[gid, "direct_ead"]) if tl_related else 0.0,
                   lt_ead=float(exp.at[gid, "lt_ead"]) if tl_related else 0.0,
                   total_ead=float(exp.at[gid, "total_ead"]) if tl_related else 0.0)
        if pd.notna(g["sponsor_id"]):
            sid = int(g["sponsor_id"])
            if f"E{sid}" not in G:
                G.add_node(f"E{sid}", kind="sponsor", label=ents.at[sid, "name"])
            G.add_edge(f"E{sid}", f"G{gid}", type="sponsors", weight=1.0)
    for gid, r in exp.iterrows():
        if r["direct_ead"] > 0:
            G.add_edge(f"E{ours}", f"G{gid}", type="lends", weight=float(r["direct_ead"]))
        for f in r["funds"]:
            fid = f["fund_entity_id"]
            if f"E{fid}" not in G:
                G.add_node(f"E{fid}", kind="fund", label=ents.at[fid, "name"], financed=True)
            G.add_edge(f"E{fid}", f"G{gid}", type="holds", weight=float(f["par"]), lt_ead=float(f["lt_ead"]), mark=f["mark"])
    for fid, f in book.funds.iterrows():
        if f["financed"]:
            if f"E{fid}" not in G:
                G.add_node(f"E{fid}", kind="fund", label=f["name"], financed=True)
            bal = book.balances[(book.balances["facility_id"] == f["bl_facility_id"]) & (book.balances["period"] == book.as_of)]
            G.add_edge(f"E{ours}", f"E{fid}", type="finances", weight=float(bal["drawn"].sum()) if len(bal) else 0.0)
    for c, s, w in dependency_edges(book):
        G.add_edge(f"G{s}", f"G{c}", type="supplies", weight=w)
    claims = book.claims.dropna(subset=["group_id", "secured_party_entity_id"])
    for (gid, pid), sub in claims.groupby(["group_id", "secured_party_entity_id"]):
        pid = int(pid)
        if pid == ours:
            continue
        kind = ents.at[pid, "kind"]
        if kind in ("fund", "manager") and any(G.has_edge(f"E{x}", f"G{int(gid)}") for x in book.funds.index):
            continue
        if f"E{pid}" not in G:
            G.add_node(f"E{pid}", kind="lender" if kind != "trade_finance" else "trade_finance", label=ents.at[pid, "name"])
        G.add_edge(f"E{pid}", f"G{int(gid)}", type="claims", weight=float(len(sub)),
                   collateral="; ".join(sorted(set(sub["collateral"]))))
    return G


def centrality(G: nx.DiGraph) -> dict[str, dict]:
    obligors = [n for n, d in G.nodes(data=True) if d.get("kind") == "obligor" and d.get("in_book")]
    sub = G.subgraph(n for n in G.nodes if G.nodes[n].get("kind") == "obligor").copy()
    und = sub.to_undirected()
    pr = nx.pagerank(sub, weight="weight") if sub.number_of_edges() else {}
    deg = dict(und.degree())
    return {n: dict(pagerank=round(pr.get(n, 0.0), 6), trade_degree=int(deg.get(n, 0))) for n in obligors}


def layout(G: nx.DiGraph, seed: int = 7) -> dict[str, tuple[float, float]]:
    """Deterministic force layout of the in-book network (obligors, funds, sponsors, our bank)."""
    keep = [n for n, d in G.nodes(data=True) if d.get("kind") in ("bank", "fund", "sponsor") or (d.get("kind") == "obligor" and d.get("in_book"))]
    H = G.subgraph(keep).to_undirected()
    w = {}
    for u, v, d in H.edges(data=True):
        t = d.get("type")
        w[(u, v)] = {"supplies": 3.0, "sponsors": 0.6, "holds": 0.8, "lends": 0.25, "finances": 1.0}.get(t, 0.5)
    nx.set_edge_attributes(H, w, "lw")
    pos = nx.spring_layout(H, k=0.9 / np.sqrt(max(len(H), 1)), iterations=120, seed=seed, weight="lw")
    return {n: (round(float(x), 4), round(float(y), 4)) for n, (x, y) in pos.items()}


def debtrank(book: Book, exp: pd.DataFrame, start_groups: list[int], severity: float = 1.0, kappa: float = 0.6,
             max_rounds: int = 6) -> dict:
    impact: dict[int, list[tuple[int, float]]] = defaultdict(list)
    for c, s, w in dependency_edges(book):
        impact[c].append((s, min(1.0, kappa * w)))
    h: dict[int, float] = defaultdict(float)
    first_round: dict[int, int] = {}
    paths: dict[int, tuple[int, float]] = {}
    for g in start_groups:
        h[g] = severity
        first_round[g] = 0
    active = set(start_groups)
    inactive: set[int] = set()
    rounds = [dict(round=0, nodes=[dict(group_id=g, h=round(severity, 4)) for g in start_groups])]
    for r in range(1, max_rounds + 1):
        delta: dict[int, float] = defaultdict(float)
        for i in active:
            for j, wij in impact.get(i, []):
                if j in inactive or j in active and j in start_groups:
                    continue
                inc = wij * h[i]
                if inc > 1e-4:
                    delta[j] += inc
                    if j not in paths or inc > paths[j][1]:
                        paths[j] = (i, inc)
        inactive |= active
        new_active = set()
        hit = []
        for j, dlt in delta.items():
            if j in inactive:
                continue
            before = h[j]
            h[j] = min(1.0, h[j] + dlt)
            if h[j] > before + 1e-6:
                new_active.add(j)
                first_round.setdefault(j, r)
                hit.append(dict(group_id=j, h=round(h[j], 4), via=paths[j][0]))
        if not hit:
            break
        rounds.append(dict(round=r, nodes=sorted(hit, key=lambda x: -x["h"])))
        active = new_active
    affected = []
    for j, hj in h.items():
        if j in start_groups or hj <= 0:
            continue
        in_book = j in exp.index
        ead = float(exp.at[j, "total_ead"]) if in_book else 0.0
        lgd = float(exp.at[j, "lgd"]) if in_book else 0.4
        affected.append(dict(group_id=int(j), name=book.group_name(j), stress=round(hj, 4), round=first_round.get(j),
                             via=int(paths[j][0]) if j in paths else None, via_name=book.group_name(paths[j][0]) if j in paths else None,
                             in_book=in_book, total_ead=round(ead, 2), exposure_at_stress=round(hj * ead * lgd, 2)))
    affected.sort(key=lambda x: (-x["stress"], -x["total_ead"]))
    # fund cushions: loss to each financed fund's pool from start + stressed borrowers
    fund_rows = []
    hold = book.holdings[(book.holdings["period"] == book.as_of) & book.holdings["group_id"].notna() & (~book.holdings["non_accrual"])]
    from .exposure import LT_LGD, fund_positions
    fp = fund_positions(book, book.as_of)
    for fid, f in fp.iterrows():
        sub = hold[hold["fund_entity_id"] == fid]
        loss = float(sum(float(x["par"]) * LT_LGD * h.get(int(x["group_id"]), 0.0) for _, x in sub.iterrows()))
        if loss <= 0:
            continue
        cushion = float(f["equity_cushion"])
        bank_loss = float(f["bank_share"] * max(0.0, loss - cushion))
        fund_rows.append(dict(fund_entity_id=int(fid), fund=f["name"], pool_loss=round(loss, 2), cushion=round(cushion, 2),
                              cushion_used=round(loss / cushion, 4) if cushion else None, bank_loss=round(bank_loss, 2)))
    start_loss = float(sum(float(exp.at[g, "total_ead"] * exp.at[g, "lgd"]) * severity for g in start_groups if g in exp.index))
    return dict(start=[dict(group_id=g, name=book.group_name(g)) for g in start_groups], severity=severity, kappa=kappa,
                rounds=rounds, affected=affected[:60], affected_count=len(affected),
                affected_in_book=sum(1 for a in affected if a["in_book"]),
                direct_loss_estimate=round(start_loss, 2),
                contagion_exposure_at_stress=round(sum(a["exposure_at_stress"] for a in affected), 2),
                debtrank=round(sum(a["stress"] * a["total_ead"] for a in affected) / max(float(exp["total_ead"].sum()), 1.0), 6),
                funds=fund_rows,
                note="Stress h is a relative impairment index propagated along revenue dependencies (DebtRank). "
                     "Exposure-at-stress = h × EAD × LGD; scenario analysis, not a forecast.")


HUB_KINDS = {"bank", "sponsor", "fund", "lender", "trade_finance", "manager", "agent"}


def ego(G: nx.DiGraph, node: str, depth: int = 2, max_nodes: int = 80) -> tuple[list[str], list[tuple[str, str, dict]]]:
    """Neighbourhood of an obligor. Hubs (our bank, funds, sponsors, other lenders) are leaves: the walk does
    not pass through them, otherwise a fund's seventy borrowers would flood the second ring."""
    if node not in G:
        return [], []
    und = G.to_undirected(as_view=True)
    dist = {node: 0}
    frontier = [node]
    for d in range(1, depth + 1):
        nxt = []
        for u in frontier:
            if u != node and G.nodes[u].get("kind") in HUB_KINDS:
                continue
            for v in und.neighbors(u):
                if v not in dist:
                    if d >= 2 and G.nodes[v].get("kind") in HUB_KINDS:
                        continue
                    dist[v] = d
                    nxt.append(v)
        frontier = nxt
    ranked = sorted(dist.items(), key=lambda kv: (kv[1], -(G.nodes[kv[0]].get("total_ead") or 0)))
    keep = {n for n, _ in ranked[:max_nodes]} | {node}
    edges = [(u, v, d) for u, v, d in G.edges(data=True) if u in keep and v in keep
             and not (G.nodes[u].get("kind") in HUB_KINDS and G.nodes[v].get("kind") == "obligor" and u != node and v != node and dist.get(v, 0) >= 2)]
    return sorted(keep, key=lambda n: dist.get(n, 9)), edges
