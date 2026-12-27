"""Exposure & dependency network: construction, analytics, layout and DebtRank-style contagion.

Nodes: obligor groups, sponsors, funds, our bank, other lenders. The graph is a typed, weighted, directed
**multigraph** with one edge per (source, target, type), so two relationships between the same pair are both kept
and several instruments of one type are summed, never overwritten:

``supplies`` (supplier → customer, weight = supplier's revenue share from that customer), ``sponsors``,
``holds`` (fund → borrower, weight = Σ par over instruments), ``lends`` (our bank → borrower, direct EAD),
``finances`` (our bank → fund, back-leverage EAD), ``claims`` (other secured party → borrower, registry filings),
``guarantees`` (guarantor → borrower, guaranteed amount), ``invests`` (our bank → a fund whose interests we hold).

Contagion follows DebtRank (Battiston et al., 2012, Sci. Rep. 2:541). Each node has a stress level ``h ∈ [0,1]``
and a state: undistressed, distressed, inactive. With ``W[i→j] = min(1, κ · share(j depends on i))``:

    h_j(t) = min(1, h_j(t-1) + Σ_{i distressed at t-1} W[i→j] · h_i(t-1))

A node is distressed for exactly one step and then inactive: it stops *propagating* (which prevents endless
reverberation around cycles) but keeps *receiving* stress. Shock travels customer → supplier, against the direction
of the ``supplies`` edge. ``h`` is a relative impairment index, not a default probability and not a loss.
"""

from __future__ import annotations

from collections import defaultdict

import networkx as nx
import numpy as np
import pandas as pd

from .book import Book


def dependency_edges(book: Book) -> list[tuple[int, int, float]]:
    """(customer, supplier, share): if the customer is impaired, the supplier is hit in proportion to share.

    ``book.trade`` already holds one effective record per supplier-customer pair, so a dependency that appears in two
    sources is not counted twice.
    """
    tl = book.trade.dropna(subset=["supplier_group_id", "customer_group_id"])
    return [(int(c), int(s), float(w)) for s, c, w in zip(tl["supplier_group_id"], tl["customer_group_id"], tl["share"], strict=True)
            if int(s) != int(c)]


def build_graph(book: Book, exp: pd.DataFrame, pd12: pd.Series) -> nx.MultiDiGraph:
    G = nx.MultiDiGraph()
    ents = book.entities
    ours = book.ours_id
    G.add_node(f"E{ours}", kind="bank", label=ents.at[ours, "name"], ours=True)
    in_book = set(exp.index)

    def edge(u: str, v: str, typ: str, **attrs) -> None:
        G.add_edge(u, v, key=typ, type=typ, **attrs)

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
            edge(f"E{sid}", f"G{gid}", "sponsors", weight=1.0)
    for gid, r in exp.iterrows():
        if r["direct_ead"] > 0:
            edge(f"E{ours}", f"G{gid}", "lends", weight=float(r["direct_ead"]))
        by_fund: dict[int, list[dict]] = defaultdict(list)
        for f in r["funds"]:
            by_fund[f["fund_entity_id"]].append(f)
        for fid, lines in by_fund.items():  # one edge per fund, summed over its instruments in this group
            if f"E{fid}" not in G:
                G.add_node(f"E{fid}", kind="fund", label=ents.at[fid, "name"], financed=True)
            par = sum(float(x["par"]) for x in lines)
            edge(f"E{fid}", f"G{gid}", "holds", weight=par, lt_ead=sum(float(x["lt_ead"]) for x in lines),
                 mark=round(sum(float(x["mark"]) * float(x["par"]) for x in lines) / par, 2) if par > 0 else None, instruments=len(lines))
    from .exposure import fund_positions
    fp = fund_positions(book, book.as_of)
    for fid, f in book.funds.iterrows():
        if f["financed"]:
            if f"E{fid}" not in G:
                G.add_node(f"E{fid}", kind="fund", label=f["name"], financed=True)
            edge(f"E{ours}", f"E{fid}", "finances", weight=float(fp.at[fid, "bl_ead"]) if fid in fp.index else 0.0,
                 drawn=float(fp.at[fid, "bl_drawn"]) if fid in fp.index else 0.0)
    for c, s, w in dependency_edges(book):
        edge(f"G{s}", f"G{c}", "supplies", weight=w)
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
        edge(f"E{pid}", f"G{int(gid)}", "claims", weight=float(len(sub)), collateral="; ".join(sorted(set(sub["collateral"]))))
    _add_guarantees(G, book, edge)
    _add_fund_interests(G, book, edge)
    return G


def _add_fund_interests(G: nx.MultiDiGraph, book: Book, edge) -> None:
    """Funds in which we hold an interest (rather than finance): bank → fund, fund → each reported borrower."""
    if not len(book.positions) or not len(book.constituents):
        return
    pos = book.positions[book.positions["period"] == book.as_of].set_index("instrument_id")
    for iid, pool in book.constituents[book.constituents["period"] == book.as_of].groupby("instrument_id"):
        eid = book.instruments.at[iid, "issuer_entity_id"]
        if iid not in pos.index or pd.isna(eid):
            continue
        f = f"E{int(eid)}"
        if f not in G:
            G.add_node(f, kind="fund", label=book.entities.at[int(eid), "name"], financed=False)
        edge(f"E{book.ours_id}", f, "invests", weight=float(pos.at[iid, "carrying_usd"]))
        for gid, sub in pool.dropna(subset=["group_id"]).groupby("group_id"):
            if f"G{int(gid)}" in G:
                edge(f, f"G{int(gid)}", "holds", weight=float(sub["par_usd"].sum()), mark=round(float((sub["mark"] * sub["par_usd"]).sum() / sub["par_usd"].sum()), 2), instruments=len(sub))


def _add_guarantees(G: nx.MultiDiGraph, book: Book, edge) -> None:
    """Third-party guarantees: guarantor → borrower. Guarantees inside one group add no information and are skipped."""
    g = book.guarantees
    if g is None or not len(g):
        return
    active = g[(g["guarantor_entity_id"].notna()) & (g["valid_from"] <= book.knowledge_date) & (g["valid_to"] >= book.knowledge_date)]
    totals: dict[tuple[str, str], float] = defaultdict(float)
    for _, r in active.iterrows():
        fac = book.facilities.loc[int(r["facility_id"])] if int(r["facility_id"]) in book.facilities.index else None
        if fac is None or pd.isna(fac["group_id"]):
            continue
        eid = int(r["guarantor_entity_id"])
        gg = book.entities.at[eid, "group_id"]
        src = f"G{int(gg)}" if pd.notna(gg) else f"E{eid}"
        dst = f"G{int(fac['group_id'])}"
        if src == dst or dst not in G:
            continue
        if src not in G:
            G.add_node(src, kind="lender", label=book.entities.at[eid, "name"])
        totals[(src, dst)] += float(r["cap_usd"])
    for (src, dst), amt in totals.items():
        edge(src, dst, "guarantees", weight=round(amt, 3))


def centrality(G: nx.MultiDiGraph) -> dict[str, dict]:
    """Centrality of in-book obligors on the trade-dependency network. High values mean 'many borrowers depend on
    this name', which says nothing about its own likelihood of default."""
    obligors = [n for n, d in G.nodes(data=True) if d.get("kind") == "obligor" and d.get("in_book")]
    sub = nx.DiGraph()
    sub.add_nodes_from(n for n in G.nodes if G.nodes[n].get("kind") == "obligor")
    for u, v, d in G.edges(data=True):
        if d["type"] == "supplies":
            sub.add_edge(u, v, weight=d["weight"])
    pr = nx.pagerank(sub, weight="weight") if sub.number_of_edges() else {}
    return {n: dict(pagerank=round(pr.get(n, 0.0), 6), trade_degree=int(sub.degree(n)),
                    dependents=int(sub.in_degree(n)), dependent_strength=round(float(sub.in_degree(n, weight="weight")), 4),
                    customer_strength=round(float(sub.out_degree(n, weight="weight")), 4)) for n in obligors}


def network_analytics(book: Book, G: nx.MultiDiGraph, exp: pd.DataFrame, pd12: pd.Series, kappa: float = 0.6, seed: int = 11) -> dict:
    """Structure of the network around the book: components, communities, systemic importance and vulnerability.

    * **Impact(i)** = Σ_j h_j·EAD_j·LGD_j over the other in-book obligors when i alone fails (exposure at stress, USD m).
    * **Vulnerability(j)** = Σ_i PD_i·h_j(i): how much stress reaches j on average from single-name failures elsewhere.
      It is an index of exposure to neighbours, not a probability of default.
    """
    D = nx.Graph()
    D.add_nodes_from(f"G{g}" for g in exp.index)
    for c, s, w in dependency_edges(book):
        u, v = f"G{c}", f"G{s}"
        if u in D and v in D:
            D.add_edge(u, v, weight=max(w, D.edges[u, v]["weight"] if D.has_edge(u, v) else 0.0))
    comps = sorted((c for c in nx.connected_components(D) if len(c) > 1), key=len, reverse=True)
    comm = sorted((c for c in nx.community.louvain_communities(D, weight="weight", seed=seed) if len(c) > 1), key=len, reverse=True) if D.number_of_edges() else []
    tot = float(exp["total_ead"].sum()) or 1.0

    def describe(nodes: set[str]) -> dict:
        ids = sorted((int(n[1:]) for n in nodes), key=lambda g: -float(exp.at[g, "total_ead"]))
        ead = float(exp.loc[ids, "total_ead"].sum())
        sec = exp.loc[ids].groupby("sector")["total_ead"].sum().sort_values(ascending=False)
        return dict(size=len(ids), total_ead=ead, share=ead / tot, members=ids[:40], largest=[dict(group_id=g, name=str(exp.at[g, "name"]),
                    total_ead=float(exp.at[g, "total_ead"])) for g in ids[:4]], top_sector=str(sec.index[0]) if len(sec) else None,
                    top_sector_share=float(sec.iloc[0] / ead) if ead > 0 and len(sec) else 0.0)

    W = impact_matrix(book, kappa)
    in_book = set(exp.index)
    ead_lgd = (exp["total_ead"] * exp["lgd"]).to_dict()
    impact, vuln = {}, defaultdict(float)
    for i in sorted(W):
        res = debtrank_core(W, {i: 1.0})
        val, n = 0.0, 0
        p_i = float(pd12.get(i, np.nan)) if i in pd12.index else np.nan
        for j, hj in res["h"].items():
            if j == i or hj <= 0:
                continue
            if j in in_book:
                val += hj * ead_lgd[j]
                n += 1
                if not np.isnan(p_i):
                    vuln[j] += p_i * hj
        if n:
            impact[i] = (val, n)
    def row(g: int, **extra) -> dict:
        return dict(group_id=int(g), name=book.group_name(int(g)), in_book=g in in_book, total_ead=float(exp.at[g, "total_ead"]) if g in in_book else 0.0,
                    pd_12m=float(pd12.get(g)) if g in pd12.index else None, **extra)
    top_imp = sorted(impact.items(), key=lambda kv: -kv[1][0])[:20]
    top_vul = sorted(vuln.items(), key=lambda kv: -kv[1])[:20]
    w = exp["total_ead"] / tot
    return dict(nodes=G.number_of_nodes(), edges=G.number_of_edges(), edge_types=dict(sorted(_count(d["type"] for _, _, d in G.edges(data=True)).items())),
                kappa=kappa, dependency_components=[describe(c) for c in comps[:12]], isolated_obligors=int(sum(1 for n in D if D.degree(n) == 0)),
                communities=[describe(c) for c in comm[:12]], modularity=float(nx.community.modularity(D, [set(c) for c in nx.community.louvain_communities(D, weight="weight", seed=seed)], weight="weight")) if D.number_of_edges() else None,
                systemic_importance=[row(g, exposure_at_stress=round(v, 2), affected_in_book=n) for g, (v, n) in top_imp],
                vulnerability=[row(g, index=round(v, 4)) for g, v in top_vul],
                hhi_obligor=float((w ** 2).sum()),
                note="Impact and vulnerability come from DebtRank on revenue dependencies (vendor estimates). They rank names for review; "
                     "they are not default probabilities or loss forecasts.")


def _count(it) -> dict:
    out: dict[str, int] = defaultdict(int)
    for x in it:
        out[x] += 1
    return dict(out)


def layout(G: nx.DiGraph, seed: int = 7) -> dict[str, tuple[float, float]]:
    """Deterministic force layout of the in-book network (obligors, funds, sponsors, our bank)."""
    keep = [n for n, d in G.nodes(data=True) if d.get("kind") in ("bank", "fund", "sponsor") or (d.get("kind") == "obligor" and d.get("in_book"))]
    keep_set = set(keep)
    H = nx.Graph()
    H.add_nodes_from(keep)
    pull = {"supplies": 3.0, "sponsors": 0.6, "holds": 0.8, "lends": 0.25, "finances": 1.0, "guarantees": 1.0}
    for u, v, d in G.edges(data=True):
        if u in keep_set and v in keep_set:
            w = pull.get(d.get("type"), 0.5)
            H.add_edge(u, v, lw=max(w, H.edges[u, v]["lw"] if H.has_edge(u, v) else 0.0))
    pos = nx.spring_layout(H, k=0.9 / np.sqrt(max(len(H), 1)), iterations=120, seed=seed, weight="lw")
    return {n: (round(float(x), 4), round(float(y), 4)) for n, (x, y) in pos.items()}


def impact_matrix(book: Book, kappa: float) -> dict[int, list[tuple[int, float]]]:
    """W[i] = [(j, min(1, κ·share))]: effect of customer i's impairment on each supplier j."""
    W: dict[int, list[tuple[int, float]]] = defaultdict(list)
    for c, s, w in dependency_edges(book):
        if kappa * w > 0:
            W[c].append((s, min(1.0, kappa * w)))
    return dict(W)


def debtrank_core(impact: dict[int, list[tuple[int, float]]], h0: dict[int, float], max_rounds: int = 1000) -> dict:
    """DebtRank dynamics on a sparse impact matrix (see the module docstring for the update rule).

    Every node is distressed at most once, so the loop ends after at most (number of nodes + 1) steps.
    Returns final stress ``h``, the round in which each node was first hit, the strongest single contributor to each
    node, and the per-round trace.
    """
    h = {k: min(1.0, max(0.0, float(v))) for k, v in h0.items() if v > 0}
    first = dict.fromkeys(h, 0)
    via: dict[int, tuple[int, float]] = {}
    distressed = set(h)
    inactive: set[int] = set()
    rounds = [dict(round=0, nodes=[dict(group_id=k, h=round(v, 4)) for k, v in h.items()])]
    t = 0
    while distressed and t < max_rounds:
        t += 1
        delta: dict[int, float] = defaultdict(float)
        for i in sorted(distressed):
            for j, wij in impact.get(i, []):
                inc = wij * h[i]
                if inc <= 0:
                    continue
                delta[j] += inc
                if j not in via or inc > via[j][1]:
                    via[j] = (i, inc)
        inactive |= distressed
        distressed, hit = set(), []
        for j in sorted(delta):
            before = h.get(j, 0.0)
            h[j] = min(1.0, before + delta[j])
            if j not in inactive:
                distressed.add(j)
            if h[j] > before:
                first.setdefault(j, t)
                hit.append(dict(group_id=j, h=round(h[j], 4), via=via[j][0]))
        if hit:
            rounds.append(dict(round=t, nodes=sorted(hit, key=lambda x: -x["h"])))
    return dict(h=h, first_round=first, via=via, rounds=rounds, steps=t)


def debtrank(book: Book, exp: pd.DataFrame, start_groups: list[int], severity: float = 1.0, kappa: float = 0.6) -> dict:
    res = debtrank_core(impact_matrix(book, kappa), {g: severity for g in start_groups})
    h: dict[int, float] = defaultdict(float, res["h"])
    first_round, paths, rounds = res["first_round"], res["via"], res["rounds"]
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
    hold = book.holdings[(book.holdings["period"] == book.as_of) & book.holdings["group_id"].notna() & (~book.holdings["non_accrual"].astype(bool))]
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
                steps=res["steps"], converged=True,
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
