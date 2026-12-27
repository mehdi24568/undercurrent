"""Analytics tests: point-in-time correctness, hazard mechanics, exposure maths, contagion, losses, stress."""

from __future__ import annotations

import numpy as np
import pandas as pd
import pytest

from undercurrent.analytics.book import shift_period
from undercurrent.analytics.exposure import CCF, connected_groups
from undercurrent.analytics.metrics import statement_metrics
from undercurrent.analytics.models import HORIZONS, Platt, expand_hazard, hazard_term
from undercurrent.analytics.portfolio import simulate


def test_bootstrap_report_is_complete(bootstrapped):
    r = bootstrapped
    assert r["ingestion"]["groups"] == 300 + 0 or r["ingestion"]["groups"] > 0
    assert r["entity_resolution"]["auto_precision"] >= 0.97
    assert r["analytics"]["test_auc"] > 0.65
    assert r["analytics"]["signals"] > 0


def _clean_group(st: pd.DataFrame) -> int:
    uploaded = set(st.loc[st["upload_id"].notna(), "group_id"])
    counts = st.loc[~st["group_id"].isin(uploaded), "group_id"].value_counts()
    return int(counts.index[0])


def test_missing_inputs_stay_missing_in_ratios():
    from undercurrent.analytics.metrics import _div
    out = _div([10.0, 10.0, np.nan], [0.0, np.nan, 5.0], fill=20.0)
    assert out[0] == 20.0 and np.isnan(out[1]) and np.isnan(out[2])


def test_statement_ratios_match_hand_calculation(state):
    b = state.book
    st = b.statements
    gid = _clean_group(st)
    sub = st[st["group_id"] == gid].sort_values("period").tail(4)
    sm = statement_metrics(b).loc[gid].loc[sub["period"].iloc[-1]]
    ltm_adj = sub["adjusted_ebitda"].sum()
    ltm_int = (sub["interest_cash"] + sub["interest_pik"]).sum()
    last = sub.iloc[-1]
    assert sm["ltm_adjusted_ebitda"] == pytest.approx(ltm_adj)
    assert sm["net_debt"] == pytest.approx(last["total_debt"] - last["cash"])
    if ltm_adj > 0:
        assert sm["lev_adj_stmt"] == pytest.approx(np.clip((last["total_debt"] - last["cash"]) / ltm_adj, -5, 25))
    assert sm["icr_stmt"] == pytest.approx(np.clip(ltm_adj / ltm_int, -5, 20))
    assert sm["dso"] == pytest.approx(last["receivables"] / last["revenue"] * 91)


def test_no_lookahead_in_statement_features(state):
    """Changing a future quarter must not change features of earlier quarters."""
    b = state.book
    st = b.statements.copy()
    gid = _clean_group(st)
    periods = sorted(st.loc[st["group_id"] == gid, "period"])
    t, future = periods[-6], periods[-5:]
    before = statement_metrics(b).loc[(gid, t)]
    mask = (st["group_id"] == gid) & st["period"].isin(future)
    for c in ("revenue", "ebitda", "adjusted_ebitda", "total_debt", "cash", "receivables"):
        st.loc[mask, c] = st.loc[mask, c] * 7.3
    b2 = type(b)(**{**b.__dict__, "statements": st})
    after = statement_metrics(b2).loc[(gid, t)]
    pd.testing.assert_series_equal(before, after)


def test_hazard_expansion_respects_censoring_and_at_risk():
    idx = pd.MultiIndex.from_tuples([(1, "2025Q4"), (2, "2025Q4"), (3, "2026Q2")], names=["g", "p"])
    df = pd.DataFrame(dict(quarters_to_default=[2.0, np.nan, np.nan], x=[0.1, 0.2, 0.3]), index=idx)
    ex = expand_hazard(df, "2026Q3")
    g1 = ex.loc[1]
    # observed until 2026Q3: horizons 1..3 from 2025Q4; group 1 defaults at k=2 and leaves the risk set afterwards
    assert sorted(g1["horizon"]) == [1.0, 2.0]
    assert g1.set_index("horizon").loc[2.0, "target"] == 1.0
    assert sorted(ex.loc[2]["horizon"]) == [1.0, 2.0, 3.0] and ex.loc[2]["target"].sum() == 0
    assert sorted(ex.loc[3]["horizon"]) == [1.0]


def test_term_structure_is_monotone_and_bounded(state):
    rows = state.asof_rows()
    term = hazard_term(state.prod["model"], rows[state.prod["features"]], state.prod["calibrator"])
    assert term.shape[1] == HORIZONS
    assert np.all(term >= 0) and np.all(term <= 1)
    assert np.all(np.diff(term, axis=1) >= -1e-9)


def test_platt_calibration_moves_mean_towards_base_rate():
    rng = np.random.default_rng(0)
    y = (rng.random(4000) < 0.05).astype(float)
    raw = np.clip(0.2 + 0.1 * y + rng.normal(0, 0.05, 4000), 0.01, 0.99)
    cal = Platt().fit(raw, y).transform(raw)
    assert abs(cal.mean() - y.mean()) < abs(raw.mean() - y.mean())


def test_loan_ead_applies_ccf_on_undrawn_revolvers(state):
    b = state.book
    fac = b.facilities[(b.facilities["is_ours"]) & (b.facilities["group_id"].notna())]
    bal = b.balances[b.balances["period"] == b.as_of].merge(fac[["group_id", "facility_type"]], left_on="facility_id", right_index=True)
    bal = bal[bal["status"].isin(["performing", "default"])]
    gid = int(bal.groupby("group_id")["facility_id"].count().idxmax())
    sub = bal[bal["group_id"] == gid]
    rcf = sub["facility_type"] == "Revolving credit facility"
    expected = sub.loc[~rcf, "drawn"].sum() + (sub.loc[rcf, "drawn"] + CCF * (sub.loc[rcf, "commitment"] - sub.loc[rcf, "drawn"]).clip(lower=0)).sum()
    assert state.exposures.at[gid, "loan_ead"] == pytest.approx(expected)


def test_direct_ead_is_the_sum_of_its_products_recomputed_from_positions(state):
    """Direct EAD covers loans, bonds, contingent claims and derivatives. Each product is recomputed from the positions."""
    b = state.book
    pos = b.positions[b.positions["period"] == b.as_of].merge(b.instruments, left_on="instrument_id", right_index=True, suffixes=("", "_i"))
    pos = pos[pos["group_id"].notna() & pos["represents_instrument_id"].isna()]
    ccf = {"standby_letter_of_credit": 1.0, "performance_guarantee": 0.5, "documentary_credit": 0.2}
    lc = pos[pos["instrument_type"].isin(ccf)]
    lc_ead = (lc["nominal_usd"] * lc["instrument_type"].map(ccf)).groupby(lc["group_id"]).sum()
    dv = pos[pos["instrument_type"] == "derivative_netting_set"]
    dv_ead = pd.Series([max(max(a["positive_mtm"] - a["negative_mtm"], 0) - a["collateral_held"], 0) + 0.005 * n for a, n in zip(dv["attributes"], dv["nominal_usd"], strict=True)],
                       index=dv["group_id"].astype(int), dtype=float).groupby(level=0).sum()
    bonds = pos[pos["instrument_type"] == "bond"].groupby("group_id")["carrying_usd"].sum()
    assert len(lc_ead) and len(dv_ead) and len(bonds)
    e = state.exposures
    for col, ref in (("contingent_ead", lc_ead), ("derivative_ead", dv_ead)):
        for gid, v in ref.items():
            assert e.at[int(gid), col] == pytest.approx(v)
    for gid, v in bonds.items():
        assert e.at[int(gid), "securities_ead"] >= v - 1e-9
    assert np.allclose(e["direct_ead"], e["loan_ead"] + e["securities_ead"] + e["contingent_ead"] + e["derivative_ead"])
    assert np.allclose(e["total_ead"], e["direct_ead"] + e["ff_ead"] + e["fi_ead"])


def test_fund_facility_is_allocated_exactly_once(state):
    """Every unit of back-leverage EAD goes either to a linked obligor or to the unallocated line of its fund."""
    from undercurrent.analytics.exposure import book_reconciliation, fund_positions
    fp = fund_positions(state.book, state.as_of)
    rec = book_reconciliation(state.book, state.exposures)
    unlinked_ff = sum(x["ead"] for x in state.ledger if x["pathway"] == "fund_finance" and x["group_id"] is None)
    assert state.exposures["ff_ead"].sum() + unlinked_ff == pytest.approx(fp["bl_ead"].sum(), rel=1e-9)
    assert rec["allocated_ead"] == pytest.approx(state.exposures["lt_ead"].sum(), rel=1e-9)
    for f in rec["funds"]:
        assert abs(f["check"]) < 1e-6
    # the book total is the plain sum of the counted ledger lines, whatever the grouping
    assert rec["book_total_ead"] == pytest.approx(sum(x["ead"] for x in state.ledger if x["counted"]), rel=1e-9)


def test_non_accrual_positions_stay_in_the_lookthrough_pool(state):
    """A non-accrual position keeps its pro-rata share; dropping it would shift our exposure onto performing names."""
    from undercurrent.analytics.exposure import fund_positions
    b = state.book
    h = b.holdings[b.holdings["period"] == state.as_of]
    fp = fund_positions(b, state.as_of)
    for fid, f in fp.iterrows():
        assert f["pool_par"] == pytest.approx(h.loc[h["fund_entity_id"] == fid, "par"].sum())


def test_exposure_trace_reproduces_headline_numbers(state, showcase_gid):
    from undercurrent.analytics.exposure import exposure_trace
    tr = exposure_trace(state.book, showcase_gid)
    e = state.exposures.loc[showcase_gid]
    assert tr["direct_ead"] == pytest.approx(e["direct_ead"])
    assert tr["lt_ead"] == pytest.approx(e["lt_ead"])
    assert tr["total_ead"] == pytest.approx(e["total_ead"])
    for line in tr["lookthrough"]:
        assert line["ead"] == pytest.approx(line["bl_ead"] * line["par"] / line["pool_par"])


def test_missing_pd_rule_is_single_and_disclosed(state):
    s = state.summary
    assert s["pd_assumption"]["rule"].startswith("median PD")
    assert s["pd_assumption"]["obligors"] >= 0
    # expected loss covers performing obligors only; defaulted exposure is reported separately
    perf = state.exposures[state.exposures["status"] != "default"]
    assert s["defaulted_ead"] == pytest.approx(state.exposures.loc[state.exposures["status"] == "default", "total_ead"].sum())
    assert s["expected_loss_12m"] <= (perf["total_ead"] * perf["lgd"]).sum()


def test_pending_entity_matches_do_not_link_records(state):
    """Uncertain matches (analyst review queue) must not become identities until confirmed."""
    from sqlalchemy import select

    from undercurrent import db
    with db.session_scope() as s:
        pending = {a.id for a in s.execute(select(db.Alias).where(db.Alias.status == "pending")).scalars()}
        assert pending, "the demo data should contain matches awaiting review"
        linked = s.execute(select(db.Holding).where(db.Holding.alias_id.in_(pending), db.Holding.group_id.is_not(None))).scalars().all()
        linked += s.execute(select(db.CollateralClaim).where(db.CollateralClaim.debtor_alias_id.in_(pending),
                                                            db.CollateralClaim.group_id.is_not(None))).scalars().all()
        assert linked == []


def test_knowledge_frame_uses_only_information_received_by_the_decision_date(state):
    from undercurrent.analytics.book import period_end
    kf = state.panel
    rows = kf[kf["reported_at"].notna()]
    for (_gid, period), r in rows.sample(400, random_state=3).iterrows():
        cutoff = state.book.knowledge_date if period == state.as_of else period_end(period)
        assert r["reported_at"] <= cutoff
        assert r["reported_period"] <= period
    hist = kf[(kf.index.get_level_values(1) < state.as_of) & (kf["has_statement"] == 1)]
    # packages arrive after quarter end, so historical decisions never use the same quarter's package
    assert (hist["reported_period"] < hist.index.get_level_values(1)).all()


def test_connected_groups_merge_on_economic_interdependence(state):
    exp = state.exposures
    groups = connected_groups(state.book, exp, threshold=0.5)
    assert sum(len(g["members"]) for g in groups) == len(exp)
    multi = [g for g in groups if len(g["members"]) > 1]
    for g in multi:
        assert g["links"], "a merged group must be justified by at least one ≥50% dependency link"
        assert g["total_ead"] == pytest.approx(exp.loc[g["members"], "total_ead"].sum())
    none = connected_groups(state.book, exp, threshold=1.01)
    assert all(len(g["members"]) == 1 for g in none)


def test_debtrank_propagates_only_along_dependencies(state, showcase_gid):
    r = state.contagion([showcase_gid], 1.0, 0.6)
    assert r["affected_count"] >= 1
    tl = state.book.trade.dropna(subset=["supplier_group_id", "customer_group_id"])
    direct_suppliers = set(tl.loc[tl["customer_group_id"] == showcase_gid, "supplier_group_id"].astype(int))
    first_round = {a["group_id"] for a in r["affected"] if a["round"] == 1}
    assert first_round <= direct_suppliers
    assert all(0 < a["stress"] <= 1 for a in r["affected"])
    half = state.contagion([showcase_gid], 0.5, 0.6)
    assert half["contagion_exposure_at_stress"] <= r["contagion_exposure_at_stress"] + 1e-9
    zero = state.contagion([showcase_gid], 1.0, 0.0)
    assert zero["affected_count"] == 0


def test_monte_carlo_el_matches_analytic_expectation_without_contagion(state):
    exp = state.exposures[state.exposures["status"] != "default"].copy()
    exp["lt_ead"] = 0.0
    exp["funds"] = [[] for _ in range(len(exp))]
    pdv = pd.Series(0.03, index=exp.index)
    mc = simulate(state.book, exp, pdv, n_sims=20000, kappa=0.0)
    analytic = float((exp["direct_ead"] * exp["lgd"] * 0.03).sum())
    assert mc["without_contagion"]["el"] == pytest.approx(analytic, rel=0.05)
    assert mc["with_contagion"]["el"] == pytest.approx(mc["without_contagion"]["el"], rel=1e-9)


def test_contagion_and_correlation_fatten_the_tail(state):
    exp = state.exposures[state.exposures["status"] != "default"]
    pdv = state.pd_asof
    mc = simulate(state.book, exp, pdv, n_sims=8000, kappa=0.8)
    assert mc["with_contagion"]["es_99"] >= mc["without_contagion"]["es_99"]
    lo = simulate(state.book, exp, pdv, n_sims=8000, rho=0.05, kappa=0.0)
    hi = simulate(state.book, exp, pdv, n_sims=8000, rho=0.35, kappa=0.0)
    assert hi["without_contagion"]["var_99"] > lo["without_contagion"]["var_99"]


def test_back_leverage_absorbs_small_losses(state):
    """A fund's equity cushion absorbs pool losses before our senior facility is hit."""
    exp = state.exposures[state.exposures["status"] != "default"].copy()
    exp["direct_ead"] = 0.0
    tiny = pd.Series(1e-4, index=exp.index)
    mc = simulate(state.book, exp, tiny, n_sims=4000, kappa=0.0)
    assert mc["without_contagion"]["var_99"] == pytest.approx(0.0, abs=1e-6)


def test_stress_never_improves_pd_and_raises_losses(state):
    from undercurrent.analytics.stress import BUILTIN_SCENARIOS, run
    rows = state.asof_rows()
    sev = next(s for s in BUILTIN_SCENARIOS if s["key"] == "severe_global")
    r = run(rows, state.prod, sev["params"], state.exposures)
    df = r["rows"]
    assert np.all(df["stressed_pd"] >= df["base_pd"] - 1e-12)
    assert r["summary"]["el_stressed"] > r["summary"]["el_base"]
    base = next(s for s in BUILTIN_SCENARIOS if s["key"] == "baseline")
    rb = run(rows, state.prod, base["params"], state.exposures)
    assert rb["summary"]["el_stressed"] == pytest.approx(rb["summary"]["el_base"], rel=1e-6)


def test_showcase_hidden_leverage_is_detected(state, showcase_gid):
    codes = {s["code"] for s in state.signals_asof if s["group_id"] == showcase_gid}
    assert "UNREPORTED_CLAIMS" in codes
    assert "UNEXPLAINED_SECURED_PARTY" in codes
    rec = state.recon[(showcase_gid, state.as_of)]
    assert any("SPV" in u["instrument"] for u in rec["unreported"])
    assert any("Receivable" in u["collateral"] for u in rec["unexplained"])


def test_reconciliation_has_few_false_positives(state):
    p = state.panel.xs(state.as_of, level=1)
    flagged = p[(p["unreported_claims_ratio"].fillna(0) > 0.02) | (p["unexplained_secured_parties"].fillna(0) > 0)]
    with_schedule = p["unreported_claims_ratio"].notna().sum()
    assert len(flagged) / max(with_schedule, 1) < 0.15


def test_signal_history_period_consistency(state):
    periods = set(state.signals_df["period"])
    assert state.as_of in periods
    assert min(periods) == shift_period(state.as_of, -7)
