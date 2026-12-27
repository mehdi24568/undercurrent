"""Contagion on networks with known answers, and the simulation against closed-form results."""

from __future__ import annotations

import networkx as nx
import numpy as np
import pandas as pd
import pytest
from scipy.stats import multivariate_normal, norm
from test_ledger import ALDER, BIRCH, CEDAR, tiny_book

from undercurrent.analytics.exposure import current_exposures
from undercurrent.analytics.ledger import exposure_ledger
from undercurrent.analytics.models import calibration_line, confusion_at
from undercurrent.analytics.network import build_graph, debtrank_core, impact_matrix
from undercurrent.analytics.portfolio import draw_latent, quantile_interval, simulate, tail_stats, thresholds


# ------------------------------------------------------------------ DebtRank
def test_debtrank_chain():
    r = debtrank_core({1: [(2, 0.5)], 2: [(3, 0.5)]}, {1: 1.0})
    assert r["h"] == pytest.approx({1: 1.0, 2: 0.5, 3: 0.25})
    assert r["first_round"] == {1: 0, 2: 1, 3: 2}


def test_debtrank_star_hits_every_leaf_once():
    r = debtrank_core({0: [(k, 0.3) for k in range(1, 5)]}, {0: 0.5})
    assert all(r["h"][k] == pytest.approx(0.15) for k in range(1, 5)) and len(r["rounds"]) == 2


def test_debtrank_diamond_adds_simultaneous_shocks():
    # 1 → 2 and 1 → 3 (0.5 each), both → 4 (0.4): 4 receives 0.2 + 0.2
    r = debtrank_core({1: [(2, 0.5), (3, 0.5)], 2: [(4, 0.4)], 3: [(4, 0.4)]}, {1: 1.0})
    assert r["h"][4] == pytest.approx(0.4)


def test_debtrank_node_propagates_once_but_keeps_receiving():
    # 1 → 3 directly (0.2) in step 1 and through 2 (0.5 × 0.6 = 0.3) in step 2. Node 3 passes on only its first 0.2.
    r = debtrank_core({1: [(2, 0.5), (3, 0.2)], 2: [(3, 0.6)], 3: [(4, 1.0)]}, {1: 1.0})
    assert r["h"][3] == pytest.approx(0.5) and r["h"][4] == pytest.approx(0.2)


def test_debtrank_cycle_terminates_without_reverberation():
    r = debtrank_core({1: [(2, 0.5)], 2: [(1, 0.5)]}, {1: 0.4})
    assert r["h"] == pytest.approx({1: 0.5, 2: 0.2}) and r["steps"] <= 3


def test_debtrank_stress_is_capped_at_one():
    assert debtrank_core({1: [(3, 1.0)], 2: [(3, 1.0)]}, {1: 1.0, 2: 1.0})["h"][3] == 1.0


def test_shock_travels_from_customer_to_supplier_only():
    # Alder earns 40% of its revenue from Birch
    b = tiny_book(trade=pd.DataFrame([dict(supplier_group_id=ALDER, customer_group_id=BIRCH, share=0.4)]))
    W = impact_matrix(b, kappa=0.5)
    assert set(W) == {BIRCH} and W[BIRCH][0][0] == ALDER and W[BIRCH][0][1] == pytest.approx(0.2)
    assert debtrank_core(W, {BIRCH: 1.0})["h"][ALDER] == pytest.approx(0.2)


def test_graph_edges_have_type_direction_and_weight():
    b = tiny_book(trade=pd.DataFrame([dict(supplier_group_id=ALDER, customer_group_id=BIRCH, share=0.4)]))
    L = exposure_ledger(b)
    G = build_graph(b, current_exposures(b, lines=L), pd.Series(dtype=float))
    assert isinstance(G, nx.MultiDiGraph)
    assert G.edges[f"G{ALDER}", f"G{BIRCH}", "supplies"]["weight"] == 0.4
    assert G.edges["E1", f"G{BIRCH}", "lends"]["weight"] == pytest.approx(44.0)
    assert G.edges["E1", "E5", "finances"]["weight"] == pytest.approx(22.5)
    assert G.edges["E5", f"G{ALDER}", "holds"]["weight"] == pytest.approx(30.0)
    assert G.edges[f"G{CEDAR}", f"G{BIRCH}", "guarantees"]["weight"] == pytest.approx(15.0)
    assert G.edges["E1", "E6", "invests"]["weight"] == pytest.approx(6.0)
    assert not G.has_edge(f"G{BIRCH}", f"G{ALDER}", "supplies")


# ------------------------------------------------------------------ Monte Carlo building blocks
@pytest.fixture(scope="module")
def latents():
    sec = np.array([0, 0, 1])
    draw = lambda cop: draw_latent(np.random.default_rng(1), np.random.default_rng(2), 400_000, sec, 2, 0.30, 0.4, cop, 4.0)  # noqa: E731
    return dict(gaussian=draw("gaussian"), student_t=draw("student_t"))


@pytest.mark.parametrize("copula", ["gaussian", "student_t"])
def test_marginal_default_probability_is_the_input_pd(latents, copula):
    X = latents[copula]
    for p in (0.005, 0.02, 0.10):
        freq = (thresholds(np.array([p] * 3), copula, 4.0) > X).mean(axis=0)
        assert np.all(np.abs(freq - p) < 5 * np.sqrt(p * (1 - p) / len(X)))


def test_factor_correlation_matches_the_specification(latents):
    c = np.corrcoef(latents["gaussian"], rowvar=False)
    assert c[0, 1] == pytest.approx(0.30, abs=0.01)  # same sector: ρ
    assert c[0, 2] == pytest.approx(0.30 * 0.6, abs=0.01)  # other sector: ρ(1 − w)


def test_joint_default_probability_matches_the_bivariate_normal(latents):
    p = 0.05
    t = norm.ppf(p)
    joint = ((latents["gaussian"][:, 0] < t) & (latents["gaussian"][:, 1] < t)).mean()
    exact = multivariate_normal([0, 0], [[1, 0.30], [0.30, 1]]).cdf([t, t])
    assert joint == pytest.approx(exact, abs=5 * np.sqrt(exact / 400_000))


def test_student_t_copula_has_more_joint_defaults_at_equal_marginals(latents):
    p = np.array([0.01] * 3)
    j = {c: ((latents[c][:, 0] < thresholds(p, c, 4.0)[0]) & (latents[c][:, 1] < thresholds(p, c, 4.0)[1])).mean() for c in latents}
    assert j["student_t"] > 1.8 * j["gaussian"]


def test_quantile_interval_covers_the_true_quantile_about_95_percent_of_the_time():
    rng = np.random.default_rng(3)
    true, hits = norm.ppf(0.99), 0
    for _ in range(400):
        lo, hi = quantile_interval(np.sort(rng.standard_normal(4000)), 0.99)
        hits += lo <= true <= hi
    assert 0.92 <= hits / 400 <= 0.98


def test_expected_shortfall_of_a_normal():
    s = tail_stats(np.random.default_rng(4).standard_normal(400_000), 0.99)
    exact = norm.pdf(norm.ppf(0.99)) / 0.01
    assert s["es"] == pytest.approx(exact, abs=4 * s["es_se"]) and s["es_se"] < 0.02


# ------------------------------------------------------------------ the simulator on the tiny bank
@pytest.fixture(scope="module")
def tiny():
    b = tiny_book()
    return b, current_exposures(b, lines=exposure_ledger(b))


def test_expected_loss_is_pd_times_ead_times_lgd(tiny):
    b, e = tiny
    pdv = pd.Series(0.10, index=e.index)
    r = simulate(b, e, pdv, n_sims=40_000, kappa=0.0)
    exact = float((0.10 * (e["direct_ead"] * e["direct_lgd"] + e["fi_ead"] * 0.40)).sum())
    c = r["checks"]
    assert c["analytic_el_uncushioned"] == pytest.approx(exact) and abs(c["z"]) < 4
    assert c["simulated_defaults"] == pytest.approx(0.30, abs=0.02)


def test_same_seed_same_result_and_other_seed_within_error(tiny):
    b, e = tiny
    pdv = pd.Series(0.10, index=e.index)
    a, a2, c = (simulate(b, e, pdv, n_sims=20_000, kappa=0.0, seed=s)["without_contagion"] for s in (1, 1, 2))
    assert a == a2
    assert abs(a["el"] - c["el"]) < 5 * np.hypot(a["el_se"], c["el_se"]) and a["el"] != c["el"]


def test_forced_default_with_certain_loss(tiny):
    b, e = tiny
    r = simulate(b, e, pd.Series(1e-9, index=e.index), n_sims=2000, kappa=0.0, forced_defaults=[ALDER])
    # Alder: direct loss + fund interest 3.6 × 40%; its fund loss 30 × 40% = 12 stays inside the 19 cushion
    exact = e.at[ALDER, "direct_ead"] * e.at[ALDER, "direct_lgd"] + 3.6 * 0.40
    assert r["without_contagion"]["var_99"] == pytest.approx(exact, rel=1e-6)
    # cushion cut by 30% of performing par (40 × 0.3 = 12) → 7 left, bank share 80% of the excess 5 = 4
    n = simulate(b, e, pd.Series(1e-9, index=e.index), n_sims=2000, kappa=0.0, forced_defaults=[ALDER], nav_shock=0.3)
    assert n["without_contagion"]["var_99"] == pytest.approx(exact + 4.0, rel=1e-6)


def test_contagion_probability_matches_the_formula():
    b = tiny_book(trade=pd.DataFrame([dict(supplier_group_id=ALDER, customer_group_id=BIRCH, share=0.5)]))
    e = current_exposures(b, lines=exposure_ledger(b))
    r = simulate(b, e, pd.Series({ALDER: 1e-9, BIRCH: 1e-9, CEDAR: 1e-9}), n_sims=40_000, kappa=0.6, forced_defaults=[BIRCH])
    # Alder defaults with probability κ × share = 0.3
    assert r["with_contagion"]["mean_defaults"] == pytest.approx(1.30, abs=0.015)


# ------------------------------------------------------------------ model evaluation arithmetic
def test_confusion_matrix_arithmetic():
    y, p = np.array([1, 1, 0, 0, 0, 1]), np.array([0.9, 0.2, 0.8, 0.1, 0.3, 0.6])
    c = confusion_at(y, p, 0.5)
    assert (c["tp"], c["fp"], c["fn"], c["tn"]) == (2, 1, 1, 2)
    assert c["precision"] == pytest.approx(2 / 3, abs=1e-4) and c["recall"] == pytest.approx(2 / 3, abs=1e-4) and c["f1"] == pytest.approx(2 / 3, abs=1e-4)


def test_calibration_line_recognises_a_calibrated_and_an_overstated_pd():
    rng = np.random.default_rng(5)
    p = np.clip(rng.beta(1, 20, 60_000), 1e-4, 0.99)
    y = (rng.random(len(p)) < p).astype(float)
    good, bad = calibration_line(y, p), calibration_line(y, np.clip(2 * p, 0, 0.99))
    assert good["slope"] == pytest.approx(1.0, abs=0.06) and good["ratio"] == pytest.approx(1.0, abs=0.06)
    assert bad["ratio"] == pytest.approx(2.0, abs=0.12)
