"""The connected-exposure waterfall, the fund dossier and the relationship graph."""

from __future__ import annotations

import pytest

from undercurrent.analytics.exposure import LIMIT
from undercurrent.services import connected, graph, ledger_view


# ------------------------------------------------------------------ waterfall
def _adds(d: dict) -> list[dict]:
    return [s for s in d["steps"] if s["kind"] in ("start", "add")]


def test_the_book_waterfall_ends_at_the_ledger_total(client_as, state):
    d = client_as("viewer").get("/api/exposure/waterfall").json()
    assert sum(s["amount"] for s in _adds(d)) == pytest.approx(state.summary["book_total_ead"])
    assert d["headline"]["total"] == pytest.approx(state.summary["book_total_ead"])
    assert d["headline"]["beyond_direct"] == pytest.approx(d["headline"]["total"] - d["headline"]["direct"])
    run = 0.0
    for s in d["steps"]:
        if s["kind"] in ("subtotal", "total"):
            assert s["start"] == 0 and s["end"] == pytest.approx(run)  # a total restates the running sum, it adds nothing
        else:
            assert s["start"] == pytest.approx(run)
            run = s["end"]
        if s["components"]:
            assert sum(c["amount"] for c in s["components"]) == pytest.approx(s["amount"])


def test_the_ledger_counts_open_points_inside_the_filter_and_names_the_fund(state):
    book = ledger_view.query(state)
    fund = next(x["fund_entity_id"] for x in state.ledger if x["pathway"] == "fund_finance")
    part = ledger_view.query(state, fund_id=fund)
    assert part["fund"] == state.entity_name(fund) and book["fund"] is None
    for r in (book, part):
        assert r["totals"]["needs_check"] == sum(x["status"] in ("break", "unresolved") for x in r["rows"])
    assert part["totals"]["needs_check"] < book["totals"]["needs_check"]


def test_no_record_is_counted_twice_for_any_company(state):
    for d in [connected.waterfall_book(state), *(connected.waterfall_company(state, int(g)) for g in state.exposures.index[:120])]:
        c = d["check"]
        assert c["ok"] and c["counted_twice"] == 0 and c["records"] == c["unique_records"] == c["in_components"], (d["name"], c)


def test_a_connected_group_matches_the_engine_and_its_limit(client_as, state, showcase_gid):
    d = client_as("viewer").get(f"/api/exposure/waterfall?group_id={showcase_gid}").json()
    g = state.cg_by_member[showcase_gid]
    by = {s["key"]: s for s in d["steps"]}
    e = state.exposures.loc[showcase_gid]
    assert by["direct"]["amount"] == pytest.approx(e["direct_ead"]) and by["lookthrough"]["amount"] == pytest.approx(e["lt_ead"])
    assert by["company"]["end"] == pytest.approx(e["total_ead"]) and by["total"]["end"] == pytest.approx(g["total_ead"])
    assert by["connected"]["amount"] == pytest.approx(g["total_ead"] - e["total_ead"]) and by["connected"]["basis"] == "inference"
    lim = d["limits"]
    assert lim["limit"]["amount"] == pytest.approx(LIMIT * state.book.tier1_capital) and lim["headroom"] == pytest.approx(lim["limit"]["amount"] - g["total_ead"])
    assert lim["status"] == "large_exposure"
    assert all(c["links"] and c["links"][0]["share"] >= 0.5 for c in by["connected"]["components"])


def test_grouping_companies_adds_nothing_to_the_book(state):
    d = connected.waterfall_book(state)
    assert d["groups"]["adds"] == 0
    linked = sum(g["total_ead"] for g in state.cgroups)
    unlinked = sum(x["ead"] for x in state.ledger if x["counted"] and x["group_id"] is None)
    assert linked + unlinked == pytest.approx(d["headline"]["total"])


def test_a_token_that_mirrors_a_bond_is_listed_as_left_out(state):
    d = connected.waterfall_book(state)
    mirrored = [x["line_id"] for x in state.ledger if not x["counted"]]
    assert mirrored and [x["line_id"] for x in d["excluded"]] == mirrored
    used = {i for s in _adds(d) for c in s["components"] for i in c["line_ids"]}
    assert not used & set(mirrored)


def test_a_component_opens_exactly_its_own_ledger_lines(client_as, showcase_gid):
    c = client_as("viewer")
    d = c.get(f"/api/exposure/waterfall?group_id={showcase_gid}").json()
    parts = [x for s in _adds(d) for x in s["components"] if x.get("ledger")]
    assert any(p["type"] == "fund" for p in parts)
    for p in parts:
        q = "&".join(f"{k}={v}" for k, v in p["ledger"].items() if v is not None)
        rows = c.get(f"/api/ledger?limit=1000&{q}").json()["rows"]
        assert sorted(r["line_id"] for r in rows if r["counted"]) == sorted(p["line_ids"]), p["label"]


def test_a_company_without_exposure_and_an_unknown_company(client_as, state):
    c = client_as("viewer")
    empty = next(int(g) for g in state.book.groups.index if g not in state.exposures.index)
    d = c.get(f"/api/exposure/waterfall?group_id={empty}").json()
    assert d["headline"]["total"] == 0 and d["check"]["ok"] and d["missing"]
    assert c.get("/api/exposure/waterfall?group_id=999999").status_code == 404


def test_fund_dossier_splits_the_facility_over_the_pool(client_as, state):
    c = client_as("viewer")
    fid = next(x["fund_entity_id"] for x in state.ledger if x.get("fund_entity_id"))
    d = c.get(f"/api/funds/{fid}").json()
    assert d["check"]["our_shares"] == pytest.approx(d["facility"]["exposure"]) and d["check"]["difference"] == 0
    assert d["pool"]["par"] == pytest.approx(sum(p["par"] for p in d["positions"])) and d["source"]["sha256"]
    assert c.get("/api/funds/999999").status_code == 404


# ------------------------------------------------------------------ graph
def _links(d: dict) -> dict:
    return {b["key"]: b for b in d["branches"]}


def test_a_company_shows_its_exposure_and_every_branch_has_a_meaning(client_as, state, showcase_gid):
    d = client_as("viewer").get(f"/api/graph?node=G{showcase_gid}").json()
    e = state.exposures.loc[showcase_gid]
    assert d["node"]["exposure"]["direct"] == pytest.approx(e["direct_ead"]) and d["node"]["exposure"]["through_funds"] == pytest.approx(e["lt_ead"])
    b = _links(d)
    assert {"our_loans", "fund_lenders", "creditors", "legal", "connected", "suppliers"} <= set(b)
    assert all(x["meaning"] and x["family"] in d["families"] for x in d["branches"])
    assert b["fund_lenders"]["our_amount"] == pytest.approx(e["lt_ead"])
    assert b["our_loans"]["our_amount"] == pytest.approx(sum(x["ead"] for x in state.ledger if x["counted"] and x["group_id"] == showcase_gid and x["pathway"] == "direct_loan"))
    assert all(x["our_amount"] is None for x in b["creditors"]["links"])  # a filing states no amount


def test_confidence_appears_only_where_something_was_scored(state):
    ix = graph.index(state)
    seen = set()
    for node in list(ix.adj)[:400]:
        for b in graph.explore(state, node, limit=40)["branches"]:
            for link in b["links"]:
                for r in link["records"]:
                    assert (r["confidence"] is None) == (r["confidence_basis"] is None)
                    seen.add((r["type"], r["confidence"] is not None))
                    assert r["record"] and r["claim_class"] in graph.CLAIM_CLASSES
    assert ("ownership", True) not in seen and ("direct_lending", True) not in seen
    assert ("fund_position", True) in seen


def test_every_party_can_be_opened_and_no_id_is_a_float(state):
    ix = graph.index(state)
    assert not [k for k in ix.adj if k.endswith(".0")]
    for node in ix.adj:
        d = graph.explore(state, node, limit=1)
        assert d["node"]["label"], node


def test_links_lead_back(state, showcase_gid):
    """If B is on A's page, A is on B's page."""
    a = f"G{showcase_gid}"
    for b in graph.explore(state, a, limit=40, ended=True)["branches"]:
        for link in b["links"]:
            back = {x["node"]["id"] for y in graph.explore(state, link["node"]["id"], limit=10_000, ended=True)["branches"] for x in y["links"]}
            assert a in back or link["node"]["id"][0] == "E", (b["key"], link["node"]["label"])


def test_filters_hide_links_and_say_so_without_changing_amounts(client_as, showcase_gid):
    c = client_as("viewer")
    full = _links(c.get(f"/api/graph?node=G{showcase_gid}&limit=40").json())
    big = _links(c.get(f"/api/graph?node=G{showcase_gid}&limit=40&min_exposure=100").json())
    for k, b in big.items():
        assert b["count"] + b["hidden"] == full[k]["count"]
        amounts = {x["id"]: x["our_amount"] for x in full[k]["links"]}
        assert all(x["our_amount"] == amounts[x["id"]] for x in b["links"])
    recorded = _links(c.get(f"/api/graph?node=G{showcase_gid}&evidence=recorded").json())
    assert recorded["connected"]["count"] == 0 and recorded["connected"]["hidden"] == 1  # inferred, so hidden here
    only = c.get(f"/api/graph?node=G{showcase_gid}&family=trade,connected").json()["branches"]
    assert {b["family"] for b in only} == {"trade", "connected"}
    risky = c.get(f"/api/graph?node=G{showcase_gid}&risk=pd10&limit=40").json()["branches"]
    assert all(x["node"]["default"] or x["node"]["pd"] >= 0.10 for b in risky for x in b["links"])


def test_large_branches_are_served_in_pages(client_as, state):
    c, node = client_as("viewer"), f"E{state.book.ours_id}"
    first = _links(c.get(f"/api/graph?node={node}").json())["borrowers"]
    assert first["count"] > 100 and len(first["links"]) == 8
    nxt = c.get(f"/api/graph?node={node}&branch=borrowers&offset=8&limit=8").json()["branches"][0]
    a, b = {x["id"] for x in first["links"]}, {x["id"] for x in nxt["links"]}
    assert len(b) == 8 and not a & b
    assert min(x["our_amount"] or 0 for x in first["links"]) >= max(x["our_amount"] or 0 for x in nxt["links"])


def test_bad_nodes_are_refused(client_as):
    c = client_as("viewer")
    assert c.get("/api/graph?node=G999999").status_code == 404
    assert c.get("/api/graph?node=../../etc").status_code == 422
    assert c.get("/api/graph?node=G1&branch=nope").status_code == 422
    assert c.get("/api/graph?node=G1&evidence=nope").status_code == 422
    assert c.get("/api/graph/detail?node=E999999").status_code == 404


def test_detail_answers_the_analysts_questions(client_as, state, showcase_gid):
    d = client_as("viewer").get(f"/api/graph/detail?node=G{showcase_gid}").json()
    g = state.cg_by_member[showcase_gid]
    assert d["connected"]["total"] == pytest.approx(g["total_ead"]) and len(d["connected"]["members"]) == len(g["members"])
    assert d["concentration"]["pct_tier1"] == pytest.approx(state.exposures.at[showcase_gid, "total_ead"] / state.book.tier1_capital)
    assert d["signals"] and d["counterparties"] and d["owners"] and d["reconciliation"]["filings"] == 2
    # The tail loss comes from the newest stored stress run, whoever ran it, and says which one.
    t = d["tail"]
    run = client_as("viewer").get(f"/api/scenarios/{t['key']}/latest").json()
    assert (t["run_id"], t["run_by"], t["scenario"]) == (run["run_id"], run["run_by"], run["name"])
    mine = next(x for x in run["contributors"] if x["group_id"] == showcase_gid)
    assert t["contribution"] == pytest.approx(mine["contribution"]) and t["contribution"] > 0 and t["rank"] == mine["rank"]


def test_search_ignores_case_and_forgives_a_typo(client_as, state, showcase_gid):
    c = client_as("viewer")
    for q in ("varrow", "VARROW MOTION", "varow motion"):
        assert c.get(f"/api/graph/search?q={q}").json()["results"][0]["id"] == f"G{showcase_gid}", q
        assert state.search(q)[0]["group_id"] == showcase_gid, q
    legal = c.get("/api/graph/search?q=Varrow Receivables Funding").json()["results"][0]
    assert legal["id"] == f"G{showcase_gid}" and legal["match"] == "Varrow Receivables Funding"


def test_context_follows_a_company_between_pages(client_as, state, showcase_gid):
    d = client_as("viewer").get(f"/api/groups/{showcase_gid}/context").json()
    assert d["name"] == "Varrow Motion Systems" and d["exposure"]["total"] == pytest.approx(state.exposures.at[showcase_gid, "total_ead"])
    assert d["connected"]["members"] and d["signals"] > 0


def test_a_source_document_states_its_file_and_checksum(client_as, state):
    c = client_as("viewer")
    doc = next(x["source_document_id"] for x in state.ledger if x["source_document_id"])
    d = c.get(f"/api/source-documents/{doc}").json()
    assert len(d["sha256"]) == 64 and d["synthetic"] is True and "/" not in d["file"] and "\\" not in d["file"]
    assert c.get("/api/source-documents/999999").status_code == 404
