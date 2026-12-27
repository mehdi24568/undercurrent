"""Running, storing and comparing stress scenarios. Every result is reproducible from its stored configuration."""

from __future__ import annotations

import hashlib
import json

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import db
from ..analytics import exposure as expo
from ..analytics import stress
from ..analytics.portfolio import ENGINE_VERSION, simulate


def run_scenario(state, params: dict, n_sims: int = 20000) -> dict:
    """Run one stored configuration. Baseline and stressed runs use the same seed and number of simulations, so the
    difference between them is the scenario, not sampling noise."""
    cfg = stress.normalise(dict(params, n_sims=n_sims))
    rows = state.asof_rows()
    exp = state.exposures[state.exposures["status"] != "default"]
    lines_s = stress.stressed_lines(state.ledger, cfg)
    exp_s = expo.current_exposures(state.book, lines=lines_s)
    exp_s = exp_s[exp_s["status"] != "default"]
    r = stress.run(rows, state.prod, cfg, exp, exp_s)
    rr = r.pop("rows")
    gids = rr["group_id"].to_numpy()
    rest = exp.loc[~exp.index.isin(gids), "total_ead"]
    r["summary"].update(unscored=int((rest > 0).sum()), unscored_ead=float(rest.sum()))
    r["assumptions"].append(f"PD and covenant results cover the {len(gids)} companies the model can score. {int((rest > 0).sum())} others ({rest.sum():,.1f}m) keep a declared PD in the simulation and are not shocked")
    base_pd = pd.Series(rr["base_pd"].to_numpy(), index=gids)
    st_pd = pd.Series(rr["stressed_pd"].to_numpy(), index=gids)
    common = dict(n_sims=n_sims, seed=cfg["seed"], copula=cfg["copula"], df=cfg["df"])
    mc_base = simulate(state.book, exp, base_pd, rho=stress.BASE_RHO, kappa=stress.DEFAULTS["kappa"], **common)
    mc_st = simulate(state.book, exp_s, st_pd, rho=min(0.6, stress.BASE_RHO * cfg["corr_mult"]), kappa=cfg["kappa"], lgd_addon=cfg["lgd_addon"], nav_shock=cfg["fund_nav_shock"],
                     forced_defaults=cfg["default_groups"], **common)

    def slim(mc: dict) -> dict:
        keep = ("el", "el_se", "ul", "var_95", "var_99", "var_99_ci", "var_999", "var_999_ci", "es_975", "es_99", "es_99_se", "mean_defaults", "histogram", "exceedance", "convergence")
        return {k: ({m: mc[k][m] for m in keep} if k in ("with_contagion", "without_contagion") else mc[k])
                for k in ("with_contagion", "without_contagion", "contagion_addon", "tail_contributors", "params", "checks")}
    movers = rr.sort_values("delta_el", ascending=False).head(15)
    breaches = rr[rr["new_breach"]].sort_values("ead", ascending=False).head(15)

    def recs(df: pd.DataFrame) -> list[dict]:
        out = []
        for _, x in df.iterrows():
            g = int(x["group_id"])
            out.append(dict(group_id=g, name=state.book.group_name(g), sector=x["sector"], ead=float(x["ead"]), stressed_ead=float(x["stressed_ead"]), base_pd=float(x["base_pd"]),
                            stressed_pd=float(x["stressed_pd"]), base_lev=x["base_lev"], stressed_lev=x["stressed_lev"], base_icr=x["base_icr"],
                            stressed_icr=x["stressed_icr"], base_headroom=x["base_headroom"], stressed_headroom=x["stressed_headroom"],
                            delta_el=float(x["delta_el"])))
        return out
    return dict(params=cfg, stress=r, top_movers=recs(movers), new_breaches=recs(breaches), portfolio_base=slim(mc_base), portfolio_stressed=slim(mc_st),
                exposures=stress.exposure_effects(state.ledger, lines_s, cfg), mark_to_market=stress.mark_to_market(state.book, state.ledger, cfg))


def data_hash(state) -> str:
    """Fingerprint of everything a run depends on besides its parameters: model, model inputs and the exposure ledger."""
    ledger = sorted((x["line_id"], x["group_id"] or -1, round(x["ead"], 6), round(x["lgd"], 6)) for x in state.ledger)
    raw = json.dumps([state.model_version, state.info.get("panel_sha256"), ENGINE_VERSION, ledger])
    return hashlib.sha256(raw.encode()).hexdigest()


def last_stress_run(s: Session, scenario_id: int) -> db.ScenarioRun | None:
    q = select(db.ScenarioRun).where(db.ScenarioRun.scenario_id == scenario_id).order_by(db.ScenarioRun.id.desc()).limit(20)
    return next((r for r in s.execute(q).scalars() if "stress" in r.results and "exposures" in r.results), None)


def compare(s: Session, state, keys: list[str]) -> list[dict]:
    """Latest stored run of each scenario, side by side. Nothing is recomputed."""
    now = data_hash(state)
    out = []
    for k in keys:
        sc = s.execute(select(db.Scenario).where(db.Scenario.key == k)).scalar_one_or_none()
        if sc is None:
            raise KeyError(k)
        last = last_stress_run(s, sc.id)
        if last is None:
            out.append(dict(key=k, name=sc.name, params=sc.params, result=None))
            continue
        r = last.results
        ps, pb = r["portfolio_stressed"], r["portfolio_base"]
        out.append(dict(key=k, name=sc.name, params=last.config or r["params"], run_id=last.id, run_at=last.run_at.isoformat(), run_by=last.run_by, current=last.data_hash == now, result=dict(
            summary=r["stress"]["summary"], base={m: pb["with_contagion"][m] for m in ("el", "el_se", "var_99", "es_99", "es_99_se")},
            stressed={m: ps["with_contagion"][m] for m in ("el", "el_se", "var_99", "var_99_ci", "es_99", "es_99_se", "exceedance", "mean_defaults")},
            contagion_addon=ps["contagion_addon"], exposures=r.get("exposures"), mark_to_market=r.get("mark_to_market"), top_movers=r["top_movers"][:5])))
    return out
