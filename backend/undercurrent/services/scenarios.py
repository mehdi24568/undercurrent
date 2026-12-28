"""Running, storing and comparing stress scenarios. Every result is reproducible from its stored configuration."""

from __future__ import annotations

import hashlib
import json

import numpy as np
import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import db
from ..analytics import exposure as expo
from ..analytics import stress
from ..analytics.portfolio import ENGINE_VERSION, simulate

DISTRIBUTION_BINS = 72
CONFIDENCE = 0.99
# Every shock a scenario can carry, in the order the transmission applies them: key, label, parameters.
SHOCKS = (
    ("earnings", "Company earnings", ("ebitda_shock_all", "ebitda_shock", "group_ebitda_shock")), ("rates", "Interest rates", ("rate_shock_bp",)),
    ("spreads", "Credit spreads", ("spread_shock_bp",)), ("gdp", "Economic growth", ("gdp_shock",)), ("recovery", "Lower recoveries", ("lgd_addon",)),
    ("collateral", "Collateral values", ("collateral_shock",)), ("drawdown", "Credit lines drawn", ("drawdown",)), ("fx", "Exchange rates", ("fx_shock",)),
    ("fund_nav", "Fund values", ("fund_nav_shock",)), ("correlation", "Correlation between defaults", ("corr_mult",)), ("contagion", "Contagion strength", ("kappa",)),
    ("named", "Named defaults", ("default_groups",)), ("copula", "Joint-default model", ("copula", "df")),
)


def distribution(base: dict, stressed: dict) -> dict:
    """Simulated yearly losses of both runs counted on one common grid, so the two shapes can be compared bin by bin.

    The grid ends at the larger of the two 99.9% losses. Years beyond it are counted separately, not dropped."""
    a, b, c = base["totals"], stressed["totals"], stressed["totals_without_contagion"]
    top = float(max(np.quantile(a, 0.999), np.quantile(b, 0.999), 1e-6))
    edges = np.linspace(0.0, top, DISTRIBUTION_BINS + 1)

    def share(x: np.ndarray) -> list[float]:
        return [round(float(v) / len(x), 6) for v in np.histogram(x, bins=edges)[0]]
    return dict(edges=[round(float(e), 3) for e in edges], bin_width=round(float(edges[1]), 3), baseline=share(a), stressed=share(b), stressed_without_contagion=share(c),
                beyond=dict(baseline=float((a > top).mean()), stressed=float((b > top).mean()), stressed_without_contagion=float((c > top).mean())), years=int(len(a)),
                unit="share of simulated years in each loss band")


def contributors(state, exp: pd.DataFrame, exp_s: pd.DataFrame, base: dict, stressed: dict) -> list[dict]:
    """What every company adds to the average loss of the worst 1% of years, before and under stress.

    The contributions add up to the expected shortfall exactly: each is the company's average loss in the years whose
    total loss is at or above the 99% loss."""
    es_b, es_s = float(base["es99_contribution"].sum()), float(stressed["es99_contribution"].sum())
    at = {g: i for i, g in enumerate(base["ids"])}
    out = []
    for i, g in enumerate(stressed["ids"]):
        j = at.get(g)
        cs, cb = float(stressed["es99_contribution"][i]), float(base["es99_contribution"][j]) if j is not None else 0.0
        out.append(dict(group_id=g, name=str(exp_s.at[g, "name"]), sector=exp_s.at[g, "sector"], base_ead=round(float(exp.at[g, "total_ead"]), 3) if g in exp.index else None,
                        ead=round(float(exp_s.at[g, "total_ead"]), 3), base_pd=round(float(base["pd"][j]), 6) if j is not None else None, pd=round(float(stressed["pd"][i]), 6),
                        base_contribution=round(cb, 4), contribution=round(cs, 4), base_share=round(cb / es_b, 6) if es_b else 0.0, share=round(cs / es_s, 6) if es_s else 0.0,
                        direct=round(float(stressed["es99_direct"][i]), 4), through_funds=round(float(stressed["es99_fund"][i]), 4),
                        default_rate_in_tail=round(float(stressed["tail_default_rate"][i]), 5), mean_loss=round(float(stressed["mean_loss"][i]), 4)))
    out.sort(key=lambda r: -r["contribution"])
    for k, r in enumerate(out, 1):
        r["rank"] = k
    return out


def _inputs(state, cfg: dict):
    """Exposures and PDs before and under one configuration. No simulation."""
    rows = state.asof_rows()
    exp = state.exposures[state.exposures["status"] != "default"]
    lines_s = stress.stressed_lines(state.ledger, cfg)
    exp_s = expo.current_exposures(state.book, lines=lines_s)
    exp_s = exp_s[exp_s["status"] != "default"]
    return rows, exp, lines_s, exp_s


def _stressed_simulation(state, cfg: dict, exp_s: pd.DataFrame, pd_s: pd.Series, n_sims: int, detail: bool = False) -> dict:
    return simulate(state.book, exp_s, pd_s, rho=min(0.6, stress.BASE_RHO * cfg["corr_mult"]), kappa=cfg["kappa"], lgd_addon=cfg["lgd_addon"], nav_shock=cfg["fund_nav_shock"],
                    forced_defaults=cfg["default_groups"], n_sims=n_sims, seed=cfg["seed"], copula=cfg["copula"], df=cfg["df"], detail=detail)


def active_shocks(cfg: dict) -> list[tuple[str, str, tuple[str, ...]]]:
    """Shocks of a configuration that differ from the defaults."""
    cfg = stress.normalise(cfg)
    return [(k, label, ps) for k, label, ps in SHOCKS if any(cfg[p] != stress.DEFAULTS[p] for p in ps if not (p == "df" and cfg["copula"] == "gaussian"))]


def drivers(state, config: dict) -> dict:
    """Effect of each shock on its own, against the unstressed book, with the same random draws.

    The single effects do not add up to the full effect, because shocks reinforce or cap one another. The remainder is
    reported as its own row and never spread over the shocks."""
    cfg = stress.normalise(config)
    n = int(cfg["n_sims"])

    def losses(c: dict) -> dict:
        rows, exp, _, exp_s = _inputs(state, c)
        r = stress.run(rows, state.prod, c, exp, exp_s)["rows"]
        mc = _stressed_simulation(state, c, exp_s, pd.Series(r["stressed_pd"].to_numpy(), index=r["group_id"].to_numpy()), n)["with_contagion"]
        return dict(el=mc["el"], var_99=mc["var_99"], es_99=mc["es_99"])
    neutral = dict(stress.normalise({}), n_sims=n, seed=cfg["seed"])
    base, full = losses(neutral), losses(cfg)
    rows = []
    for key, label, ps in active_shocks(cfg):
        one = losses(dict(neutral, **{p: cfg[p] for p in ps}))
        rows.append(dict(key=key, label=label, params={p: cfg[p] for p in ps}, **{m: one[m] - base[m] for m in base}))
    rows.sort(key=lambda r: -abs(r["es_99"]))
    return dict(baseline=base, stressed=full, shocks=rows, combined={m: full[m] - base[m] - sum(r[m] for r in rows) for m in base}, n_sims=n,
                method="Each row applies one shock alone to today's book with the same random draws and measures the change. Shocks acting together are the difference between the full scenario and the sum of the single effects.")


def run_scenario(state, params: dict, n_sims: int = 20000) -> dict:
    """Run one stored configuration. Baseline and stressed runs use the same seed and number of simulations, so the
    difference between them is the scenario, not sampling noise."""
    cfg = stress.normalise(dict(params, n_sims=n_sims))
    rows, exp, lines_s, exp_s = _inputs(state, cfg)
    r = stress.run(rows, state.prod, cfg, exp, exp_s)
    rr = r.pop("rows")
    gids = rr["group_id"].to_numpy()
    rest = exp.loc[~exp.index.isin(gids), "total_ead"]
    r["summary"].update(unscored=int((rest > 0).sum()), unscored_ead=float(rest.sum()))
    r["assumptions"].append(f"PD and covenant results cover the {len(gids)} companies the model can score. {int((rest > 0).sum())} others ({rest.sum():,.1f}m) keep a declared PD in the simulation and are not shocked")
    base_pd = pd.Series(rr["base_pd"].to_numpy(), index=gids)
    st_pd = pd.Series(rr["stressed_pd"].to_numpy(), index=gids)
    mc_base = simulate(state.book, exp, base_pd, rho=stress.BASE_RHO, kappa=stress.DEFAULTS["kappa"], n_sims=n_sims, seed=cfg["seed"], copula=cfg["copula"], df=cfg["df"], detail=True)
    mc_st = _stressed_simulation(state, cfg, exp_s, st_pd, n_sims, detail=True)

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
    tail = contributors(state, exp, exp_s, mc_base["detail"], mc_st["detail"])
    return dict(params=cfg, stress=r, top_movers=recs(movers), new_breaches=recs(breaches), portfolio_base=slim(mc_base), portfolio_stressed=slim(mc_st),
                distribution=distribution(mc_base["detail"], mc_st["detail"]), contributors=tail, tail=dict(confidence=CONFIDENCE, years=mc_st["detail"]["tail_years"], base_years=mc_base["detail"]["tail_years"]),
                exposures=stress.exposure_effects(state.ledger, lines_s, cfg), mark_to_market=stress.mark_to_market(state.book, state.ledger, cfg))


def data_hash(state) -> str:
    """Fingerprint of everything a run depends on besides its parameters: model, model inputs and the exposure ledger."""
    ledger = sorted((x["line_id"], x["group_id"] or -1, round(x["ead"], 6), round(x["lgd"], 6)) for x in state.ledger)
    raw = json.dumps([state.model_version, state.info.get("panel_sha256"), ENGINE_VERSION, stress.STRESS_VERSION, ledger])
    return hashlib.sha256(raw.encode()).hexdigest()


REFERENCE = "severe_global"


def reference_run(settings, state=None) -> int | None:
    """Store one run of the reference scenario under the name ``system``, so that every view has a stress result to show.

    Skipped when a run on the same data and settings exists. Nobody's work is implied: the run says ``system``."""
    from ..analytics.run import _clean
    if state is None:
        from ..api.state import AppState
        state = AppState(settings).ensure()
    now = data_hash(state)
    with db.session_scope() as s:
        sc = s.execute(select(db.Scenario).where(db.Scenario.key == REFERENCE)).scalar_one_or_none()
        if sc is None or run_state(sc, last_stress_run(s, sc.id), now) == "current":
            return None
        res = run_scenario(state, sc.params)
        row = db.ScenarioRun(scenario_id=sc.id, run_by="system", results=_clean(res), config=_clean(res["params"]), data_hash=now)
        s.add(row)
        s.flush()
        return row.id


def last_stress_run(s: Session, scenario_id: int) -> db.ScenarioRun | None:
    q = select(db.ScenarioRun).where(db.ScenarioRun.scenario_id == scenario_id).order_by(db.ScenarioRun.id.desc()).limit(20)
    return next((r for r in s.execute(q).scalars() if "stress" in r.results and "exposures" in r.results), None)


def run_state(sc: db.Scenario, last: db.ScenarioRun | None, now: str) -> str:
    """``never_run``, ``current``, ``settings_changed`` (the scenario was edited after its last run) or ``data_changed``."""
    if last is None:
        return "never_run"
    want, had = stress.normalise(sc.params), stress.normalise(last.config or last.results.get("params") or {})
    if any(want[k] != had[k] for k in want if k != "n_sims"):
        return "settings_changed"
    return "current" if last.data_hash == now else "data_changed"


def settings_key(params: dict) -> str:
    """Two scenarios with the same key give the same result: every setting, defaults included, with numbers in one form."""
    def plain(v):
        if isinstance(v, dict):
            return {k: plain(x) for k, x in sorted(v.items())}
        if isinstance(v, list):
            return [plain(x) for x in v]
        return float(v) if isinstance(v, (int, float)) else v
    return json.dumps(plain(stress.normalise(params)), sort_keys=True)


def same_settings(s: Session, params: dict) -> db.Scenario | None:
    """The oldest scenario whose complete settings equal ``params``."""
    want = settings_key(params)
    return next((sc for sc in s.execute(select(db.Scenario).order_by(db.Scenario.builtin.desc(), db.Scenario.id)).scalars() if settings_key(sc.params) == want), None)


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
            distribution=r.get("distribution"), contributors=(r.get("contributors") or [])[:10],
            contagion_addon=ps["contagion_addon"], exposures=r.get("exposures"), mark_to_market=r.get("mark_to_market"), top_movers=r["top_movers"][:5])))
    return out
