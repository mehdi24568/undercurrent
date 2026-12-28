"""Scenario stress testing: shock transmission → re-scored PDs → covenant tests → portfolio losses.

Transmission per obligor (latest quarter):
* EBITDA × (1 + sector shock); interest + floating debt × Δ base rate
  (floating share: 85% for sponsor-backed borrowers, 50% otherwise, an assumption stated in the output);
* leverage, coverage, margin, cash runway and covenant headroom recomputed;
* fund marks fall by spread duration (2.5y) × Δ spread; macro features shifted;
* PDs re-scored by the production hazard model, floored at the baseline PD (stress never improves a PD);
* exposures restated line by line in the ledger: undrawn commitments drawn further, foreign-currency claims
  revalued, collateral cover cut (which raises LGD on the covered part);
* portfolio losses simulated with stressed PDs and exposures, LGD add-on, correlation multiplier, contagion κ, named
  defaults, fund NAV shock and the chosen copula;
* mark-to-market effects on bonds and fund interests are reported separately and never added to credit losses.

Every parameter is stored with the run (:func:`normalise`), so a run can be repeated from its configuration.
"""

from __future__ import annotations

import copy
from datetime import date

import numpy as np
import pandas as pd

from ..ingest.taxonomy import SECTORS
from .book import Book, period_end
from .ledger import CCF, measures
from .models import FULL_FEATURES, score_frame

BUCKETS = [0.0, 0.005, 0.02, 0.05, 0.10, 0.20, 1.01]
BUCKET_LABELS = ["<0.5%", "0.5–2%", "2–5%", "5–10%", "10–20%", ">20%"]

DEFAULTS: dict = dict(
    ebitda_shock_all=0.0, ebitda_shock={}, group_ebitda_shock={}, rate_shock_bp=0.0, spread_shock_bp=0.0, gdp_shock=0.0, lgd_addon=0.0, corr_mult=1.0, kappa=0.6,
    drawdown=CCF, collateral_shock=0.0, fund_nav_shock=0.0, fx_shock=0.0, default_groups=[], copula="gaussian", df=5.0, n_sims=20000, seed=2026,
)
STRESS_VERSION = "2.1"  # 2.1: a scenario without shocks leaves every model input as it was
BASE_RHO = 0.18


def _sc(key: str, name: str, family: str, description: str, **params) -> dict:
    return dict(key=key, name=name, description=description, params=dict(params, family=family))


BUILTIN_SCENARIOS = [
    _sc("baseline", "Baseline", "baseline", "No shock. Current PDs, base correlation, contagion κ = 0.6."),
    _sc("rates_higher", "Rates higher for longer", "macro",
        "+200bp base rate for 12 months, broad 5% EBITDA erosion, high-yield spreads +150bp. Tests floating-rate coverage and bond values.",
        ebitda_shock_all=-0.05, rate_shock_bp=200, spread_shock_bp=150, gdp_shock=-0.5, corr_mult=1.1),
    _sc("auto_downturn", "Auto & industrial downturn", "sector",
        "Volume and tariff shock concentrated in auto components (−30% EBITDA) and its supply chain (industrials −15%, chemicals −12%, logistics −10%). Contagion κ raised to 0.8.",
        ebitda_shock_all=-0.03, ebitda_shock={"AUT": -0.30, "IND": -0.15, "CHM": -0.12, "TRL": -0.10}, spread_shock_bp=200, gdp_shock=-1.0, lgd_addon=0.05, corr_mult=1.15, kappa=0.8),
    _sc("consumer_recession", "Consumer recession", "sector",
        "Discretionary spending contraction: retail −25%, media −12%, logistics −12%, business services −10%, food −8%, others −6%; rates cut 100bp.",
        ebitda_shock_all=-0.06, ebitda_shock={"CRT": -0.25, "MED": -0.12, "TRL": -0.12, "BSV": -0.10, "FNB": -0.08}, rate_shock_bp=-100, spread_shock_bp=250, gdp_shock=-3.0,
        lgd_addon=0.05, corr_mult=1.15, kappa=0.7),
    _sc("severe_global", "Severe global downturn", "macro",
        "Hypothetical severe-but-plausible narrative (not a supervisory scenario): EBITDA −20% across sectors, rates +150bp on sticky inflation, spreads +400bp, recoveries 10pp lower, correlations ×1.25.",
        ebitda_shock_all=-0.20, rate_shock_bp=150, spread_shock_bp=400, gdp_shock=-4.0, lgd_addon=0.10, corr_mult=1.25, kappa=0.8),
    _sc("collateral_repricing", "Collateral repricing", "collateral",
        "Collateral values fall 35%. Recoveries on the covered part of each loan fall with them; borrower earnings are unchanged.", collateral_shock=0.35),
    _sc("liquidity_run", "Commitment drawdown", "liquidity",
        "Borrowers and funds draw 90% of undrawn commitments instead of the 50% assumed in EAD. Shows the funding need and the added loss.", drawdown=0.90, spread_shock_bp=150),
    _sc("fund_nav_fall", "Fund NAV fall", "fund",
        "Performing loans in financed funds lose 20% of value, so the equity beneath our fund facilities shrinks before any default.", fund_nav_shock=0.20, spread_shock_bp=250),
    _sc("dollar_weakness", "Dollar weakens 15%", "currency", "Every foreign-currency claim rises 15% in USD. Earnings are unchanged.", fx_shock=0.15),
]


def normalise(params: dict) -> dict:
    """Complete, ordered configuration of a run: stored parameters plus every default that applied."""
    out = copy.deepcopy(DEFAULTS)
    out.update({k: v for k, v in params.items() if k in DEFAULTS and v is not None})
    out["group_ebitda_shock"] = {str(k): float(v) for k, v in out["group_ebitda_shock"].items()}
    out["default_groups"] = sorted(int(g) for g in out["default_groups"])
    return out


def stressed_lines(lines: list[dict], params: dict) -> list[dict]:
    """Ledger lines restated under the exposure shocks. PDs are not touched here."""
    u, c, fx = max(float(params.get("drawdown", CCF)), CCF), float(params.get("collateral_shock", 0.0)), float(params.get("fx_shock", 0.0))
    out = []
    for x in lines:
        y = dict(x)
        if y["counted"]:
            if fx and y["currency"] != "USD":
                for k in ("ead", "drawn", "undrawn", "gross", "contingent", "unsecured", "unvalued", "net"):
                    y[k] = y[k] * (1 + fx)
                y["unsecured"] = max(y["ead"] - y["secured"], 0.0) if y["secured"] else y["unsecured"]  # collateral keeps its USD value
            if u > CCF and y["pathway"] in ("direct_loan", "fund_finance") and y["undrawn"] > 0:
                extra = (u - CCF) * y["undrawn"]
                y["ead"] += extra
                y["unsecured" if y["pathway"] == "direct_loan" and (y["secured"] or y["unsecured"]) else "unvalued"] += extra
                y["net"] += extra
            if c and y["secured"] > 0:
                cover = min(y["secured"] / x["ead"], 1.0) if x["ead"] else 0.0
                y["lgd"] = y["lgd"] + c * (1 - y["lgd"]) * cover
                lost = c * y["secured"]
                y["secured"] -= lost
                y["unsecured"] += lost
                y["net"] += lost
        out.append(y)
    return out


def mark_to_market(book: Book, lines: list[dict], params: dict) -> dict:
    """Value effects outside the credit-loss simulation. Bonds: −0.9 × years to maturity × Δ(rate + spread)."""
    dy = (params["rate_shock_bp"] + params["spread_shock_bp"]) / 1e4
    asof = date.fromisoformat(period_end(book.as_of))
    bonds, n = 0.0, 0
    for x in lines:
        if x["pathway"] == "security" and x["counted"] and x["inputs"].get("maturity") and x["position_status"] != "default":
            years = max((date.fromisoformat(x["inputs"]["maturity"]) - asof).days / 365.25, 0.0)
            bonds += -min(0.9 * years * dy, 0.95) * x["ead"]
            n += 1
    fi = -params["fund_nav_shock"] * sum(x["ead"] for x in lines if x["pathway"] == "fund_interest")
    return dict(bonds=float(bonds), bond_positions=n, fund_interests=float(fi), total=float(bonds + fi),
                rule="Bonds: −0.9 × years to maturity × (rate + spread shock). Fund interests: −NAV shock. Reported apart from credit losses; adding them would double count part of the same risk.")


def exposure_effects(base: list[dict], stressed: list[dict], params: dict) -> dict:
    b, s = measures(base), measures(stressed)
    u = max(params["drawdown"], CCF)
    undrawn = sum(x["undrawn"] for x in stressed if x["counted"])
    return dict(base=b, stressed=s, ead_change=s["ead"] - b["ead"], funding_need=float(u * undrawn) if params["drawdown"] > CCF else 0.0,
                funding_rule="Drawdown rate × undrawn commitments to borrowers and funds")


def _named_shock(rows: pd.DataFrame, params: dict) -> np.ndarray:
    own = {int(k): float(v) for k, v in (params.get("group_ebitda_shock") or {}).items()}
    base = rows["sector"].map(lambda s: params.get("ebitda_shock", {}).get(s, params.get("ebitda_shock_all", 0.0))).astype(float).fillna(params.get("ebitda_shock_all", 0.0)).to_numpy()
    gids = rows.index.get_level_values(0).to_numpy()
    return np.array([own.get(int(g), b) for g, b in zip(gids, base, strict=True)])


def bucket(p: np.ndarray) -> np.ndarray:
    return np.digitize(p, BUCKETS[1:-1])


def stressed_features(rows: pd.DataFrame, params: dict) -> pd.DataFrame:
    """Model inputs restated under the shocks. Inputs that no shock reaches keep their value, missing ones included."""
    X = rows.copy()
    shock = _named_shock(X, params)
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
    moved = shock != 0
    X["ebitda_growth_yoy"] = np.where(moved, np.clip((1 + X["ebitda_growth_yoy"].fillna(0)) * (1 + shock) - 1, -3, 3), X["ebitda_growth_yoy"])
    X["lev_change_4q"] = np.where(moved, X["lev_change_4q"].fillna(0) + (X["lev_adj"] - rows["lev_adj"]).fillna(0), X["lev_change_4q"])
    if dr:
        # The model input divides cash by the interest of the latest quarter, so the shock enters as a relative change of interest.
        paid = X["ltm_interest"].to_numpy(dtype=float)
        with np.errstate(divide="ignore", invalid="ignore"):
            runway = np.where(paid > 0, X["cash_icr"].to_numpy(dtype=float) * paid / interest, X["cash"].to_numpy(dtype=float) * 4 / interest)
        X["cash_icr"] = np.where(has_st & (interest > 0), np.clip(runway, 0, 40), X["cash_icr"])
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


def run(rows: pd.DataFrame, prod: dict, params: dict, exposures: pd.DataFrame, stressed_exposures: pd.DataFrame | None = None) -> dict:
    """rows: model frame at as-of (alive obligors with features). Returns obligor-level and summary results."""
    sexp = exposures if stressed_exposures is None else stressed_exposures
    base_term = score_frame(prod, rows[FULL_FEATURES])
    base_pd = base_term[:, 3]
    Xs = stressed_features(rows, params)
    st_term = score_frame(prod, Xs[FULL_FEATURES])
    st_pd = np.maximum(st_term[:, 3], base_pd)
    held = st_term[:, 3] < base_pd - 5e-4
    gids = rows.index.get_level_values(0).to_numpy()
    st_pd = np.where(np.isin(gids, params.get("default_groups") or []), 1.0, st_pd)
    ead = exposures["total_ead"].reindex(gids).fillna(0).to_numpy()
    ead_s = sexp["total_ead"].reindex(gids).fillna(0).to_numpy()
    base_lgd = exposures["lgd"].reindex(gids).fillna(0.4).to_numpy()
    lgd = sexp["lgd"].reindex(gids).fillna(0.4).to_numpy() + params.get("lgd_addon", 0.0)
    mig = np.zeros((len(BUCKET_LABELS), len(BUCKET_LABELS)), dtype=int)
    for a, b in zip(bucket(base_pd), bucket(st_pd), strict=True):
        mig[a, b] += 1
    floor_note = "Stressed PD floored at baseline PD"
    if held.any():
        floor_note += (f". The floor applies to {int(held.sum())} of {len(held)} companies: the model alone would score them lower under this scenario, "
                       f"by up to {(base_pd - st_term[:, 3]).max() * 100:.1f} points, because its trees are not forced to react in one direction")
    new_breach = (Xs["headroom_min"].to_numpy() < 0) & ~(rows["headroom_min"].fillna(1).to_numpy() < 0)
    rows_out = pd.DataFrame(dict(group_id=gids, base_pd=base_pd, stressed_pd=st_pd, ead=ead, stressed_ead=ead_s, lgd=np.clip(lgd, 0, 1),
                                 base_lev=rows["lev_adj"].to_numpy(), stressed_lev=Xs["lev_adj"].to_numpy(),
                                 base_icr=rows["icr"].to_numpy(), stressed_icr=Xs["icr"].to_numpy(),
                                 base_headroom=rows["headroom_min"].to_numpy(), stressed_headroom=Xs["headroom_min"].to_numpy(),
                                 new_breach=new_breach, sector=rows["sector"].to_numpy()))
    rows_out["base_el"] = rows_out["base_pd"] * rows_out["ead"] * np.clip(base_lgd, 0, 1)
    rows_out["stressed_el"] = rows_out["stressed_pd"] * rows_out["stressed_ead"] * rows_out["lgd"]
    rows_out["delta_el"] = rows_out["stressed_el"] - rows_out["base_el"]
    by_sector = rows_out.groupby("sector").agg(ead=("ead", "sum"), base_el=("base_el", "sum"), stressed_el=("stressed_el", "sum"),
                                               new_breaches=("new_breach", "sum")).reset_index()
    by_sector["label"] = by_sector["sector"].map(lambda s: SECTORS.get(s, "Unclassified"))
    with np.errstate(divide="ignore", invalid="ignore"):
        ew_base = float((rows_out["base_pd"] * rows_out["ead"]).sum() / max(rows_out["ead"].sum(), 1))
        ew_st = float((rows_out["stressed_pd"] * rows_out["stressed_ead"]).sum() / max(rows_out["stressed_ead"].sum(), 1))
    return dict(
        rows=rows_out,
        summary=dict(obligors=int(len(rows_out)), ewpd_base=ew_base, ewpd_stressed=ew_st, el_base=float(rows_out["base_el"].sum()),
                     el_stressed=float(rows_out["stressed_el"].sum()), new_covenant_breaches=int(new_breach.sum()),
                     pd_floor_applied=int(held.sum()),
                     new_breach_ead=float(rows_out.loc[rows_out["new_breach"], "ead"].sum()),
                     downgraded_buckets=int(sum(mig[i, j] for i in range(len(mig)) for j in range(len(mig)) if j > i))),
        migration=dict(labels=BUCKET_LABELS, matrix=mig.tolist()),
        by_sector=by_sector.sort_values("stressed_el", ascending=False).to_dict("records"),
        assumptions=["Floating-rate share of debt: 85% sponsor-backed, 50% otherwise",
                     "Fund marks: spread duration 2.5 years", floor_note,
                     "Shocks applied to latest LTM figures instantaneously (no management actions, no amortisation)",
                     "Collateral shock c: LGD rises by c × (1 − LGD) × share of the claim covered by valued collateral",
                     "Expected loss here is the sum of PD × EAD × LGD and ignores fund equity cushions; the simulation includes them"],
    )
