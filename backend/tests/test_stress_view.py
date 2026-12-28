"""Stress view: loss distributions, expected shortfall, tail contributors, shock drivers and scenario states.

Also the two starting points for work: reconciliation wording and suggested investigations."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from undercurrent import db
from undercurrent.analytics import stress
from undercurrent.analytics.models import FULL_FEATURES
from undercurrent.analytics.portfolio import simulate
from undercurrent.services import financial_analysis as fa
from undercurrent.services import investigations as inv
from undercurrent.services import scenarios as scn


@pytest.fixture(scope="module")
def severe(state):
    return scn.run_scenario(state, {"ebitda_shock_all": -0.2, "rate_shock_bp": 150, "corr_mult": 1.5}, n_sims=8000)


def test_the_detail_output_does_not_change_the_simulation(state):
    e = state.exposures[state.exposures["status"] != "default"]
    a, b = (simulate(state.book, e, state.pd_asof, n_sims=4000, detail=x) for x in (False, True))
    assert a["with_contagion"]["es_99"] == b["with_contagion"]["es_99"] and a["with_contagion"]["el"] == b["with_contagion"]["el"]
    assert "detail" not in a


def test_expected_shortfall_is_the_mean_of_the_worst_one_percent(state):
    e = state.exposures[state.exposures["status"] != "default"]
    r = simulate(state.book, e, state.pd_asof, n_sims=8000, detail=True)
    x, mc = r["detail"]["totals"], r["with_contagion"]
    var = np.quantile(x, 0.99)
    assert mc["var_99"] == pytest.approx(var) and mc["es_99"] == pytest.approx(x[x >= var].mean()) and mc["el"] == pytest.approx(x.mean())
    assert r["detail"]["es99_contribution"].sum() == pytest.approx(mc["es_99"])
    assert (r["detail"]["es99_direct"] + r["detail"]["es99_fund"]).sum() == pytest.approx(mc["es_99"])


def test_a_scenario_without_shocks_changes_nothing(state):
    """Stress inputs are the inputs of the model. A missing figure stays missing unless a shock reaches it."""
    cfg = stress.normalise({})
    rows, exp, _, exp_s = scn._inputs(state, cfg)
    pd.testing.assert_frame_equal(stress.stressed_features(rows, cfg)[FULL_FEATURES], rows[FULL_FEATURES], check_exact=False, rtol=0, atol=1e-9, check_dtype=False)
    out = stress.run(rows, state.prod, cfg, exp, exp_s)["rows"]
    assert (out["stressed_pd"] == out["base_pd"]).all() and not out["new_breach"].any()


def test_a_rate_shock_shortens_cash_cover_by_the_extra_interest(state):
    rows = scn._inputs(state, stress.normalise({}))[0]
    x = stress.stressed_features(rows, stress.normalise({"rate_shock_bp": 200}))
    ok = (rows["has_statement"] == 1) & (rows["ltm_interest"] > 0) & (rows["cash_icr"] > 0) & (rows["total_debt"] > 0)
    floating = np.where(rows["sponsored"] == 1, 0.85, 0.5)
    growth = 1 + floating * rows["total_debt"] * 0.02 / rows["ltm_interest"]
    assert ok.sum() > 50
    np.testing.assert_allclose(x["cash_icr"][ok], (rows["cash_icr"] / growth)[ok])
    assert (x["ebitda_growth_yoy"].isna() == rows["ebitda_growth_yoy"].isna()).all()  # rates do not touch earnings


def test_both_distributions_hold_every_year_on_one_grid(severe):
    d = severe["distribution"]
    assert len(d["edges"]) == len(d["baseline"]) + 1 == len(d["stressed"]) + 1
    for k in ("baseline", "stressed", "stressed_without_contagion"):
        assert sum(d[k]) + d["beyond"][k] == pytest.approx(1.0, abs=1e-4)
    mid = (np.array(d["edges"][1:]) + np.array(d["edges"][:-1])) / 2
    mean = lambda k: float(np.dot(mid, d[k]))  # noqa: E731
    assert mean("stressed") > mean("baseline")
    assert mean("baseline") == pytest.approx(severe["portfolio_base"]["with_contagion"]["el"], rel=0.03)
    assert severe["tail"]["confidence"] == 0.99 and severe["tail"]["years"] >= 80


def test_contributors_add_up_to_expected_shortfall(severe):
    c = severe["contributors"]
    es, es0 = severe["portfolio_stressed"]["with_contagion"]["es_99"], severe["portfolio_base"]["with_contagion"]["es_99"]
    assert sum(x["contribution"] for x in c) == pytest.approx(es, rel=1e-4) and sum(x["base_contribution"] for x in c) == pytest.approx(es0, rel=1e-4)
    assert sum(x["share"] for x in c) == pytest.approx(1, abs=1e-3)
    assert [x["rank"] for x in c] == list(range(1, len(c) + 1)) and [x["contribution"] for x in c] == sorted((x["contribution"] for x in c), reverse=True)
    assert all(x["direct"] + x["through_funds"] == pytest.approx(x["contribution"], abs=1e-3) for x in c)


def test_the_same_settings_give_the_same_result(state, severe):
    again = scn.run_scenario(state, severe["params"], n_sims=8000)
    assert again["distribution"] == severe["distribution"] and again["contributors"] == severe["contributors"]


def test_single_shocks_and_their_interaction_explain_the_whole_change(state):
    d = scn.drivers(state, dict(ebitda_shock_all=-0.2, lgd_addon=0.1, n_sims=3000))
    assert {s["key"] for s in d["shocks"]} == {"earnings", "recovery"}
    for m in ("el", "var_99", "es_99"):
        assert d["baseline"][m] + sum(s[m] for s in d["shocks"]) + d["combined"][m] == pytest.approx(d["stressed"][m])
    assert scn.drivers(state, dict(n_sims=1000))["shocks"] == []


def test_a_copy_or_a_reused_name_is_refused(client_as):
    c = client_as("analyst")
    severe = next(s for s in c.get("/api/scenarios").json()["scenarios"] if s["key"] == "severe_global")
    r = c.post("/api/scenarios", json=dict(name="My severe case", params=severe["params"]))
    assert r.status_code == 409 and severe["name"] in r.json()["detail"]
    r = c.post("/api/scenarios", json=dict(name=severe["name"].upper(), params=dict(rate_shock_bp=77)))
    assert r.status_code == 409 and "already a scenario called" in r.json()["detail"]


def test_a_scenario_says_whether_its_result_is_current(client_as, state):
    c = client_as("analyst")
    key = c.post("/api/scenarios", json=dict(name="State check", params=dict(rate_shock_bp=133))).json()["key"]
    of = lambda: next(s for s in c.get("/api/scenarios").json()["scenarios"] if s["key"] == key)  # noqa: E731
    assert of()["state"] == "never_run"
    run = c.post(f"/api/scenarios/{key}/run").json()
    assert run["state"] == "current" and of()["state"] == "current" and of()["last_run_id"] == run["run_id"]
    latest = c.get(f"/api/scenarios/{key}/latest").json()
    assert latest["run_id"] == run["run_id"] and latest["distribution"] == run["distribution"] and latest["params"]["rate_shock_bp"] == 133
    with db.session_scope() as s:
        s.query(db.Scenario).filter_by(key=key).one().params = dict(rate_shock_bp=150)
    assert of()["state"] == "settings_changed"
    d = c.post(f"/api/scenario-runs/{run['run_id']}/drivers")
    assert d.status_code == 200 and [x["key"] for x in d.json()["shocks"]] == ["rates"]
    assert client_as("viewer").post(f"/api/scenario-runs/{run['run_id']}/drivers").status_code == 403


def test_a_reference_stress_run_is_stored_under_the_name_system(client_as):
    with db.session_scope() as s:
        sc = s.query(db.Scenario).filter_by(key="severe_global").one()
        first = s.query(db.ScenarioRun).filter_by(scenario_id=sc.id).order_by(db.ScenarioRun.id).first()
        assert first.run_by == "system" and first.results["distribution"] and first.results["contributors"]
    d = client_as("viewer").get("/api/scenarios/severe_global/latest").json()
    assert d["distribution"] and d["contributors"] and d["state"] == "current"


# ------------------------------------------------------------------ reconciliation wording
def test_consistent_accounts_and_outside_claims_are_separate_answers(state, showcase_gid):
    r = fa.analysis(state, showcase_gid)["reconciliation"]
    items = {i["key"]: i for i in r["items"]}
    assert set(items) == {"internal", "external", "lookthrough", "ledger", "duplication"}
    assert items["internal"]["status"] == "agrees" and items["external"]["status"] == "unexplained" and r["status"] == "unexplained"
    assert "not a confirmed liability" in items["external"]["meaning"] and "not that they are complete" in items["internal"]["meaning"]
    assert "not established" in r["summary"]
    assert items["external"]["amount"] == pytest.approx(sum(p["amount"] for p in items["external"]["positions"]))


def test_our_share_of_an_outside_claim_is_part_of_the_ledger_not_an_extra(state, showcase_gid):
    i = next(x for x in fa.analysis(state, showcase_gid)["reconciliation"]["items"] if x["key"] == "lookthrough")
    ledger = {x["line_id"]: x["ead"] for x in state.ledger if x["counted"]}
    assert i["lines"] and i["amount"] == pytest.approx(sum(ledger[x["line_id"]] for x in i["lines"])) and i["amount"] < i["full_amount"]


# ------------------------------------------------------------------ suggested investigations
def test_suggestions_come_from_signals_and_open_nothing(client_as, state):
    c = client_as("viewer")
    before = c.get("/api/investigations").json()
    d = c.get("/api/investigations/suggestions").json()
    codes = {(s["group_id"], s["code"]) for s in state.signals_asof}
    assert d["suggestions"] and len({x["theme"] for x in d["suggestions"]}) == len(d["suggestions"])
    for x in d["suggestions"]:
        assert x["facts"] and all((x["group_id"], k) in codes for k in x["signal_codes"])
    assert c.get("/api/investigations").json() == before


def test_a_company_already_under_investigation_is_not_suggested(client_as, state):
    with db.session_scope() as s:
        first = inv.suggestions(s, state)["suggestions"][0]
        s.add(db.Investigation(title="t", subject_type="group", subject_id=str(first["group_id"]), subject_label=first["name"], status="open", owner="analyst", created_by="analyst"))
        s.flush()
        assert first["group_id"] not in {x["group_id"] for x in inv.suggestions(s, state)["suggestions"]}
        s.rollback()
