"""Scenario stress testing: shock transmission → re-scored PDs → covenant tests → portfolio losses.

Transmission per obligor (latest quarter):
* EBITDA × (1 + sector shock); interest + floating debt × Δ base rate
  (floating share: 85% for sponsor-backed borrowers, 50% otherwise, an assumption stated in the output);
* leverage, coverage, margin, cash runway and covenant headroom recomputed;
* fund marks fall by spread duration (2.5y) × Δ spread; macro features shifted;
* PDs re-scored by the production hazard model, floored at the baseline PD (stress never improves a PD);
* portfolio losses simulated with stressed PDs, LGD add-on, correlation multiplier and contagion κ.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

from ..ingest.taxonomy import SECTORS
from .models import FULL_FEATURES, score_frame

BUCKETS = [0.0, 0.005, 0.02, 0.05, 0.10, 0.20, 1.01]
BUCKET_LABELS = ["<0.5%", "0.5–2%", "2–5%", "5–10%", "10–20%", ">20%"]

BUILTIN_SCENARIOS = [
    dict(key="baseline", name="Baseline", description="No shock. Current PDs, base correlation, contagion κ = 0.6.",
         params=dict(ebitda_shock_all=0.0, ebitda_shock={}, rate_shock_bp=0, spread_shock_bp=0, gdp_shock=0.0,
                     lgd_addon=0.0, corr_mult=1.0, kappa=0.6)),
    dict(key="rates_higher", name="Rates higher for longer",
         description="+200bp base rate for 12 months, broad 5% EBITDA erosion, high-yield spreads +150bp. Tests floating-rate coverage.",
         params=dict(ebitda_shock_all=-0.05, ebitda_shock={}, rate_shock_bp=200, spread_shock_bp=150, gdp_shock=-0.5,
                     lgd_addon=0.0, corr_mult=1.1, kappa=0.6)),
    dict(key="auto_downturn", name="Auto & industrial downturn",
         description="Volume and tariff shock concentrated in auto components (−30% EBITDA) and its supply chain (industrials −15%, chemicals −12%, logistics −10%). Contagion κ raised to 0.8.",
         params=dict(ebitda_shock_all=-0.03, ebitda_shock={"AUT": -0.30, "IND": -0.15, "CHM": -0.12, "TRL": -0.10},
                     rate_shock_bp=0, spread_shock_bp=200, gdp_shock=-1.0, lgd_addon=0.05, corr_mult=1.15, kappa=0.8)),
    dict(key="consumer_recession", name="Consumer recession",
         description="Discretionary spending contraction: retail −25%, media −12%, logistics −12%, business services −10%, food −8%, others −6%; rates cut 100bp.",
         params=dict(ebitda_shock_all=-0.06, ebitda_shock={"CRT": -0.25, "MED": -0.12, "TRL": -0.12, "BSV": -0.10, "FNB": -0.08},
                     rate_shock_bp=-100, spread_shock_bp=250, gdp_shock=-3.0, lgd_addon=0.05, corr_mult=1.15, kappa=0.7)),
    dict(key="severe_global", name="Severe global downturn",
         description="Hypothetical severe-but-plausible narrative (not a supervisory scenario): EBITDA −20% across sectors, rates +150bp on sticky inflation, spreads +400bp, recoveries 10pp lower, correlations ×1.25.",
         params=dict(ebitda_shock_all=-0.20, ebitda_shock={}, rate_shock_bp=150, spread_shock_bp=400, gdp_shock=-4.0,
                     lgd_addon=0.10, corr_mult=1.25, kappa=0.8)),
]


def bucket(p: np.ndarray) -> np.ndarray:
    return np.digitize(p, BUCKETS[1:-1])


def stressed_features(rows: pd.DataFrame, params: dict) -> pd.DataFrame:
    X = rows.copy()
    shock = X["sector"].map(lambda s: params.get("ebitda_shock", {}).get(s, params.get("ebitda_shock_all", 0.0))).astype(float).fillna(
        params.get("ebitda_shock_all", 0.0)).to_numpy()
    dr = params.get("rate_shock_bp", 0) / 1e4
    floating = np.where(X["sponsored"].to_numpy() == 1, 0.85, 0.5)
    has_st = X["has_statement"].to_numpy() == 1
    adj = X["ltm_adjusted_ebitda"].to_numpy(dtype=float) * (1 + shock)
    rep = X["ltm_ebitda"].to_numpy(dtype=float) * (1 + shock)
    interest = X["ltm_interest"].to_numpy(dtype=float) + floating * X["total_debt"].to_numpy(dtype=float) * dr
    net_debt = X["net_debt"].to_numpy(dtype=float)
    with np.errstate(divide="ignore", invalid="ignore"):
        lev_s = np.where(adj > 0, net_debt / adj, 25.0)
        lev_r = np.where(rep > 0, net_debt / rep, 25.0)
        icr_s = np.where(interest > 0, adj / interest, 20.0)
        icr_r = np.where(interest > 0, rep / interest, 20.0)
        # look-through-only obligors: scale fund-reported metrics
        lev_lt = X["lev_adj"].to_numpy(dtype=float) / np.maximum(1 + shock, 0.05)
        icr_lt = X["icr"].to_numpy(dtype=float) * (1 + shock) / (1 + floating * dr / 0.095)
    X["lev_adj"] = np.clip(np.where(has_st, lev_s, lev_lt), -5, 25)
    X["icr"] = np.clip(np.where(has_st, icr_s, icr_lt), -5, 20)
    X["lev_rep"] = np.where(has_st, np.clip(lev_r, -5, 25), X["lev_rep"])
    X["icr_rep"] = np.where(has_st, np.clip(icr_r, -5, 20), X["icr_rep"])
    X["margin"] = X["margin"] * (1 + shock)
    X["ebitda_growth_yoy"] = np.clip((1 + X["ebitda_growth_yoy"].fillna(0)) * (1 + shock) - 1, -3, 3)
    X["lev_change_4q"] = X["lev_change_4q"].fillna(0) + (X["lev_adj"] - rows["lev_adj"]).fillna(0)
    q_int = np.where(interest > 0, interest / 4, np.nan)
    X["cash_icr"] = np.where(has_st, np.clip(X["cash"].to_numpy(dtype=float) / q_int, 0, 40), X["cash_icr"])
    max_lev = X["cov_max_lev"].to_numpy(dtype=float) if "cov_max_lev" in X else np.full(len(X), np.nan)
    min_icr = X["cov_min_icr"].to_numpy(dtype=float) if "cov_min_icr" in X else np.full(len(X), np.nan)
    with np.errstate(divide="ignore", invalid="ignore"):
        h_lev = (max_lev - X["lev_adj"].to_numpy()) / max_lev
        h_icr = np.where(min_icr > 0, (X["icr"].to_numpy() - min_icr) / min_icr, np.nan)
        h_rep = (max_lev - X["lev_rep"].to_numpy(dtype=float)) / max_lev
    tested = X["cov_tested"].fillna(0).to_numpy() == 1 if "cov_tested" in X else np.zeros(len(X), bool)
    hm = np.where(np.isnan(h_lev) & np.isnan(h_icr), np.nan, np.fmin(h_lev, np.where(np.isnan(h_icr), np.inf, h_icr)))
    X["headroom_min"] = np.where(tested, hm, np.nan)
    X["headroom_reported"] = np.where(tested, h_rep, np.nan)
    dur = 2.5
    X["mark_min"] = X["mark_min"] - dur * params.get("spread_shock_bp", 0) / 100
    X["mark_mean"] = X["mark_mean"] - dur * params.get("spread_shock_bp", 0) / 100
    X["base_rate"] = X["base_rate"] + dr * 100
    X["base_rate_change_4q"] = X["base_rate_change_4q"] + dr * 100
    X["gdp_yoy"] = X["gdp_yoy"] + params.get("gdp_shock", 0.0)
    X["hy_spread"] = X["hy_spread"] + params.get("spread_shock_bp", 0)
    return X


def run(rows: pd.DataFrame, prod: dict, params: dict, exposures: pd.DataFrame) -> dict:
    """rows: model frame at as-of (alive obligors with features). Returns obligor-level and summary results."""
    base_term = score_frame(prod, rows[FULL_FEATURES])
    base_pd = base_term[:, 3]
    Xs = stressed_features(rows, params)
    st_term = score_frame(prod, Xs[FULL_FEATURES])
    st_pd = np.maximum(st_term[:, 3], base_pd)
    gids = rows.index.get_level_values(0).to_numpy()
    ead = exposures["total_ead"].reindex(gids).fillna(0).to_numpy()
    lgd = exposures["lgd"].reindex(gids).fillna(0.4).to_numpy() + params.get("lgd_addon", 0.0)
    mig = np.zeros((len(BUCKET_LABELS), len(BUCKET_LABELS)), dtype=int)
    for a, b in zip(bucket(base_pd), bucket(st_pd), strict=True):
        mig[a, b] += 1
    new_breach = (Xs["headroom_min"].to_numpy() < 0) & ~(rows["headroom_min"].fillna(1).to_numpy() < 0)
    rows_out = pd.DataFrame(dict(group_id=gids, base_pd=base_pd, stressed_pd=st_pd, ead=ead, lgd=np.clip(lgd, 0, 1),
                                 base_lev=rows["lev_adj"].to_numpy(), stressed_lev=Xs["lev_adj"].to_numpy(),
                                 base_icr=rows["icr"].to_numpy(), stressed_icr=Xs["icr"].to_numpy(),
                                 base_headroom=rows["headroom_min"].to_numpy(), stressed_headroom=Xs["headroom_min"].to_numpy(),
                                 new_breach=new_breach, sector=rows["sector"].to_numpy()))
    rows_out["base_el"] = rows_out["base_pd"] * rows_out["ead"] * np.clip(lgd - params.get("lgd_addon", 0.0), 0, 1)
    rows_out["stressed_el"] = rows_out["stressed_pd"] * rows_out["ead"] * rows_out["lgd"]
    rows_out["delta_el"] = rows_out["stressed_el"] - rows_out["base_el"]
    by_sector = rows_out.groupby("sector").agg(ead=("ead", "sum"), base_el=("base_el", "sum"), stressed_el=("stressed_el", "sum"),
                                               new_breaches=("new_breach", "sum")).reset_index()
    by_sector["label"] = by_sector["sector"].map(lambda s: SECTORS.get(s, "Unclassified"))
    with np.errstate(divide="ignore", invalid="ignore"):
        ew_base = float((rows_out["base_pd"] * rows_out["ead"]).sum() / max(rows_out["ead"].sum(), 1))
        ew_st = float((rows_out["stressed_pd"] * rows_out["ead"]).sum() / max(rows_out["ead"].sum(), 1))
    return dict(
        rows=rows_out,
        summary=dict(obligors=int(len(rows_out)), ewpd_base=ew_base, ewpd_stressed=ew_st, el_base=float(rows_out["base_el"].sum()),
                     el_stressed=float(rows_out["stressed_el"].sum()), new_covenant_breaches=int(new_breach.sum()),
                     new_breach_ead=float(rows_out.loc[rows_out["new_breach"], "ead"].sum()),
                     downgraded_buckets=int(sum(mig[i, j] for i in range(len(mig)) for j in range(len(mig)) if j > i))),
        migration=dict(labels=BUCKET_LABELS, matrix=mig.tolist()),
        by_sector=by_sector.sort_values("stressed_el", ascending=False).to_dict("records"),
        assumptions=["Floating-rate share of debt: 85% sponsor-backed, 50% otherwise",
                     "Fund marks: spread duration 2.5 years", "Stressed PD floored at baseline PD",
                     "Shocks applied to latest LTM figures instantaneously (no management actions, no amortisation)"],
    )
