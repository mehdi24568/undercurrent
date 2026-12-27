"""Ledger drill-down, CSV export, name decisions with undo, group merges and saved views, through the API."""

from __future__ import annotations

import csv
import io

import pytest

from undercurrent.services.ledger_view import CSV_COLUMNS, safe_cell


def test_ledger_total_equals_the_headline_figure(client_as, state):
    d = client_as("viewer").get("/api/ledger?limit=1000").json()
    t = d["totals"]
    assert t["records"] == len(state.ledger)
    assert t["ead"] == pytest.approx(state.summary["book_total_ead"])
    assert t["difference"] == 0 and t["source_usd"] + sum(a["amount"] for a in t["adjustments"]) == pytest.approx(t["ead"])
    assert {f["value"] for f in d["facets"]["system"]} >= {"loan_system", "fund_report", "treasury", "trade_finance", "derivatives", "digital_assets"}


def test_group_lines_add_up_to_the_group_exposure(client_as, state, showcase_gid):
    d = client_as("viewer").get(f"/api/ledger?group_id={showcase_gid}&limit=1000").json()
    assert d["totals"]["ead"] == pytest.approx(float(state.exposures.at[showcase_gid, "total_ead"]))
    assert all(r["group_id"] == showcase_gid for r in d["rows"])


def test_filters_paging_and_sorting(client_as):
    c = client_as("viewer")
    allrows = c.get("/api/ledger?limit=1000&status=break").json()
    assert allrows["rows"] and all(r["status"] == "break" and r["breaks"] for r in allrows["rows"])
    page = c.get("/api/ledger?limit=5&offset=5&sort=ead").json()
    first = c.get("/api/ledger?limit=5&sort=ead").json()
    eads = [r["ead"] for r in first["rows"] + page["rows"]]
    assert eads == sorted(eads, reverse=True) and page["totals"] == first["totals"]
    eur = c.get("/api/ledger?currency=EUR").json()["rows"]
    assert eur and all(r["currency"] == "EUR" and r["fx_rate"] != 1.0 for r in eur)
    assert c.get("/api/ledger?sort=password").status_code == 422
    assert c.get("/api/ledger?period=2099Q1").status_code == 422
    earlier = c.get("/api/ledger?period=2025Q3&limit=1").json()
    assert earlier["period"] == "2025Q3" and earlier["totals"]["difference"] == 0


@pytest.mark.parametrize("prefix", ["F", "H", "P", "C"])
def test_every_kind_of_line_traces_to_a_document(client_as, state, prefix):
    x = next(x for x in state.ledger if x["line_id"][0] == prefix and x["counted"] and x["group_id"] is not None)
    d = client_as("viewer").get(f"/api/ledger/{x['line_id']}").json()
    steps = {s["key"]: s for s in d["steps"]}
    assert steps["record"]["document"]["sha256"] and steps["record"]["fields"]
    assert steps["entity"]["ownership"][0]["ref"] and steps["group"]["group_id"] == x["group_id"]
    assert steps["amount"]["check"] == 0 and steps["amount"]["ead"] == pytest.approx(x["ead"])


def test_unknown_line_is_404(client_as):
    c = client_as("viewer")
    assert c.get("/api/ledger/F99999999").status_code == 404 and c.get("/api/ledger/..%2Fetc").status_code == 404


def test_csv_export_is_complete_audited_and_formula_safe(client_as, state):
    c = client_as("analyst")
    r = c.get("/api/ledger?fmt=csv")
    rows = list(csv.reader(io.StringIO(r.text)))
    assert rows[0] == CSV_COLUMNS and len(rows) == len(state.ledger) + 1
    i = CSV_COLUMNS.index("ead_usd_m")
    assert sum(float(x[i]) for x in rows[1:]) == pytest.approx(state.summary["book_total_ead"], abs=1e-3)
    assert any(a["action"] == "ledger.export" for a in c.get("/api/audit").json()["entries"])
    assert safe_cell("=HYPERLINK(1)") == "'=HYPERLINK(1)" and safe_cell("Alder Ltd") == "Alder Ltd" and safe_cell(-1.5) == -1.5


# ------------------------------------------------------------------ name decisions
def test_name_decision_moves_exposure_and_undo_restores_it(client_as, state):
    c = client_as("analyst")
    q = c.get("/api/data/resolution").json()
    eads = [r["ead"] for r in q["rows"]]
    assert eads == sorted(eads, reverse=True) and q["ead_at_stake"] == pytest.approx(sum(eads))
    row = q["rows"][0]
    assert row["ead"] > 0 and row["candidates"][0]["reasons"]
    total, before = state.summary["book_total_ead"], state.exposures["total_ead"].copy()
    ref = row["candidates"][0]["ref"]
    assert client_as("viewer").post(f"/api/data/resolution/{row['id']}", json=dict(action="confirm", entity_ref=ref)).status_code == 403
    r = c.post(f"/api/data/resolution/{row['id']}", json=dict(action="confirm", entity_ref=ref, note="Same registered address"))
    assert r.status_code == 200
    gid = next(x["group_id"] for x in state.ledger if x["alias_id"] == row["id"])
    assert gid is not None
    assert state.summary["book_total_ead"] == pytest.approx(total), "linking a name moves exposure, it never creates any"
    assert float(state.exposures.at[gid, "total_ead"]) - float(before.get(gid, 0.0)) == pytest.approx(row["ead"])
    h = c.get("/api/data/resolution-history").json()["decisions"][0]
    assert h["alias_id"] == row["id"] and h["can_undo"] and h["note"] == "Same registered address"
    assert c.post(f"/api/data/resolution/{row['id']}/undo", json=dict(note="Wrong address")).status_code == 200
    assert state.exposures["total_ead"].sort_index().equals(before.sort_index())
    assert c.post(f"/api/data/resolution/{row['id']}/undo", json={}).status_code == 409


# ------------------------------------------------------------------ merges
def test_merge_and_unmerge_a_duplicate(client_as, state):
    c = client_as("analyst")
    d = c.get("/api/data/duplicates").json()
    cand = next(x for x in d["candidates"] if x["preview"]["merged"]["total_ead"] > 0)
    assert any(e["type"] in ("lei", "address") for e in cand["evidence"])
    a, b = cand["survivor_group_id"], cand["merged_group_id"]
    before, total, groups = state.exposures["total_ead"].copy(), state.summary["book_total_ead"], len(state.book.groups)
    assert c.post("/api/data/merges", json=dict(survivor_group_id=a, merged_group_id=b, reason="short")).status_code == 422
    assert client_as("viewer").post("/api/data/merges", json=dict(survivor_group_id=a, merged_group_id=b, reason="Same identifier and address")).status_code == 403
    r = c.post("/api/data/merges", json=dict(survivor_group_id=a, merged_group_id=b, reason="Same identifier and address", evidence=cand["evidence"]))
    assert r.status_code == 200, r.text
    m = r.json()
    assert m["book_total_after"] == pytest.approx(m["book_total_before"]) == pytest.approx(total)
    assert float(state.exposures.at[a, "total_ead"]) == pytest.approx(float(before.get(a, 0.0)) + float(before.get(b, 0.0)))
    assert b not in state.book.groups.index and len(state.book.groups) == groups - 1
    assert c.get(f"/api/groups/{b}").status_code == 404
    assert c.post("/api/data/merges", json=dict(survivor_group_id=a, merged_group_id=b, reason="Same identifier and address")).status_code == 404
    assert not any({x["survivor_group_id"], x["merged_group_id"]} == {a, b} for x in c.get("/api/data/duplicates").json()["candidates"])
    u = c.post(f"/api/data/merges/{m['id']}/reverse", json=dict(note="The registry shows two owners"))
    assert u.status_code == 200 and u.json()["status"] == "reversed"
    assert state.exposures["total_ead"].sort_index().equals(before.sort_index()) and len(state.book.groups) == groups
    assert c.post(f"/api/data/merges/{m['id']}/reverse", json=dict(note="again please")).status_code == 409
    acts = [e["action"] for e in c.get("/api/audit").json()["entries"]]
    assert "group.merge" in acts and "group.unmerge" in acts and c.get("/api/audit").json()["chain"]["ok"]


# ------------------------------------------------------------------ saved views
def test_saved_views_are_private(client_as):
    a, o = client_as("analyst"), client_as("officer")
    v = a.post("/api/views", json=dict(page="exposure", name="FX breaks", params=dict(break_type="fx_stale_rate", limit=50))).json()
    assert a.get("/api/views?page=exposure").json()["views"][0]["params"] == dict(break_type="fx_stale_rate", limit=50)
    assert o.get("/api/views").json()["views"] == [] and o.delete(f"/api/views/{v['id']}").status_code == 404
    again = a.post("/api/views", json=dict(page="exposure", name="FX breaks", params=dict(status="break"))).json()
    assert again["id"] == v["id"] and again["params"] == dict(status="break")
    assert a.post("/api/views", json=dict(page="exposure", name="x", params=dict(k="v" * 300))).status_code == 422
    assert a.delete(f"/api/views/{v['id']}").status_code == 200 and a.get("/api/views").json()["views"] == []
