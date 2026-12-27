"""Identity, network structure, alert evidence, maturities, source labels and upgrading an older database."""

from __future__ import annotations

import sqlite3

import pytest

from undercurrent.synth.calendar import maturity_in_force


def test_identity_shows_owners_identifiers_and_names_as_reported(client_as, state, showcase_gid):
    d = client_as("viewer").get(f"/api/groups/{showcase_gid}/identity").json()
    ents = {e["entity_id"]: e for e in d["entities"]}
    roots = [e for e in d["entities"] if e["parent_id"] not in ents]
    assert len(roots) == 1 and roots[0]["ownership_pct"] is None
    assert all(e["ownership_pct"] > 50 for e in d["entities"] if e is not roots[0])  # control, not a minority stake
    assert all(any(i["scheme"] == "lei" for i in e["identifiers"]) for e in d["entities"])
    names = [n for e in d["entities"] for n in e["names"]]
    assert names and all(n["source"] and n["status"] != "pending" and 0 <= n["confidence"] <= 1 for n in names)
    assert client_as("viewer").get("/api/groups/999999/identity").status_code == 404


def test_identity_lists_names_still_waiting_for_a_decision(client_as, state):
    c = client_as("viewer")
    queue = c.get("/api/data/resolution?status=pending").json()["rows"]
    best = queue[0]["candidates"][0]
    entity = next(e for e in c.get(f"/api/entities?q={best['name']}&limit=20").json()["results"] if e["ref"] == best["ref"])
    pending = c.get(f"/api/groups/{entity['group_id']}/identity").json()["pending"]
    mine = next(p for p in pending if p["raw_name"] == queue[0]["raw_name"])
    assert mine["ead"] == pytest.approx(queue[0]["ead"] if "ead" in queue[0] else queue[0]["exposure"])  # the amount the dossier says is missing


def test_network_structure_adds_up(client_as, state):
    d = client_as("viewer").get("/api/network/structure").json()
    total = float(state.exposures["total_ead"].sum())
    for key in ("dependency_components", "communities"):
        parts = d[key]
        assert parts and all(c["size"] == len(c["members"]) >= 2 for c in parts)
        assert all(c["share"] == pytest.approx(c["total_ead"] / total, rel=1e-6) for c in parts)
        members = [m for c in parts for m in c["members"]]
        assert len(members) == len(set(members))  # nobody is counted in two clusters
    impact = d["systemic_importance"]
    assert impact == sorted(impact, key=lambda r: -r["exposure_at_stress"]) and "not default probabilities" in d["note"]
    assert all(0 <= r["index"] <= 1 for r in d["vulnerability"])


def test_every_alert_points_at_evidence(client_as):
    items = client_as("viewer").get("/api/feed").json()["items"]
    alerts = [s for i in items for s in i["signals"]]
    assert alerts and not [s["code"] for s in alerts if not s["evidence"]]
    assert all(s["why"] and s["next"] and s["basis"] and s["uncertainty"] and s["first_seen"] <= s["period"] for s in alerts)


def test_maturities_are_rolled_forward_and_never_in_the_past(state):
    assert maturity_in_force(2026, "2026Q1") >= "2026-03-31" and maturity_in_force(2020, "2026Q3") > "2026-09-30"
    assert maturity_in_force(2031, "2026Q3").startswith("2031")
    end = "2026-09-30"
    loans = {x["facility_id"] for x in state.ledger if x["pathway"] == "direct_loan" and x["ead"] > 0}
    f = state.book.facilities
    ends = [str(m)[:10] for m in f.loc[f.index.isin(loans) if f.index.name == "id" else f["id"].isin(loans), "maturity"]]
    assert len(ends) == len(loans) and min(ends) >= end
    bonds = [str(x["inputs"]["maturity"])[:10] for x in state.ledger if "clean_price" in x["inputs"] and x["ead"] > 0]
    assert bonds and min(bonds) >= end


def test_source_labels_do_not_depend_on_the_folder(client_as):
    src = client_as("viewer").get("/api/data/registry").json()["sources"]
    assert src and all(s["label"] != s["type"] and s["licence"] for s in src)
    assert {"Loan system extract", "Fund look-through reports", "Corporate registry"} <= {s["label"] for s in src}


def test_starting_the_server_upgrades_an_older_database(tmp_path, monkeypatch):
    """`serve` and `desktop` open databases written by an earlier release, so both must migrate before the first request."""
    from undercurrent import cli, db
    from undercurrent.config import get_settings
    monkeypatch.setenv("UC_DATA_DIR", str(tmp_path))
    get_settings.cache_clear()
    db.reset_engine()
    try:
        s = get_settings()
        db.init_db()
        db.reset_engine()
        file = next(tmp_path.rglob("*.db"))
        with sqlite3.connect(file) as con:
            cols = [r[1] for r in con.execute("pragma table_info(investigation)")]
            assert "risk_rating" in cols
            con.execute("alter table investigation drop column risk_rating")
        con.close()
        cli._upgrade(s)
        db.reset_engine()
        con = sqlite3.connect(file)
        assert "risk_rating" in [r[1] for r in con.execute("pragma table_info(investigation)")]
        con.close()
    finally:
        db.reset_engine()
        monkeypatch.undo()
        get_settings.cache_clear()


def test_scenarios_say_which_companies_they_do_not_cover(client_as, state):
    c = client_as("analyst")
    r = c.post("/api/scenarios/rates_higher/run").json()
    s = r["stress"]["summary"]
    alive = state.exposures[(state.exposures["status"] != "default") & (state.exposures["total_ead"] > 0)]
    assert s["unscored"] > 0 and s["unscored"] + s["obligors"] >= len(alive)
    assert any("keep a declared PD" in a for a in r["stress"]["assumptions"])


def test_copilot_quotes_the_same_expected_loss_as_the_scenario_page(client_as):
    c = client_as("analyst")
    r = c.post("/api/scenarios/rates_higher/run").json()
    a = c.post("/api/copilot/ask", json={"question": "Compare the stress scenarios we have run"}).json()
    x = r["portfolio_stressed"]["with_contagion"]["el"]
    assert f"{x:,.1f}m" in a["answer"], a["answer"]
