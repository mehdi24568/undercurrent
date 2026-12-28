"""Portfolio credit-loss simulation with dependent defaults, contagion and tranche-aware fund finance.

Random variables and dependence
-------------------------------
* One default indicator per obligor, ``D_i = 1{X_i < F⁻¹(PD_i)}``: the marginal default probability is the model PD
  whatever the copula. LGDs are fixed assumptions, not random.
* **Gaussian copula** (default): ``X_i = √ρ (√(1-w) Z + √w Z_sector(i)) + √(1-ρ) ε_i`` with ρ = 0.18 (asset correlation)
  and w = 0.4 (share of systematic variance that is sector-specific). Correlation is ρ within a sector and ρ(1-w)
  across sectors.
* **Student-t copula** (alternative): the same vector times ``√(ν / W)``, ``W ~ χ²(ν)`` common to all obligors. Correlation
  is unchanged but joint extremes are more likely (tail dependence), so the tail is fatter at equal PDs.
* **Contagion** (optional): suppliers of defaulted customers default with extra probability ``1 - Π_c (1 - κ·share_sc)``,
  two rounds. It *raises* marginal default probabilities above the model PDs; results are therefore always shown with
  and without it, on identical random numbers, so the difference isolates the interconnection add-on.

Losses
------
Direct loss = EAD × LGD. Loss on a fund we finance = bank share × max(0, pool loss − equity cushion), capped at our
facility's EAD: thin tails are absorbed by fund equity, fat tails are not. Fund interests we hold have no cushion.

Precision
---------
Plain Monte Carlo with a fixed seed. Every estimate is returned with a standard error or a 95% interval
(order-statistic interval for quantiles) and a running estimate, so a reader can see how far to trust it. These are
sampling errors only; they say nothing about whether ρ, PDs or LGDs are right.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.stats import norm
from scipy.stats import t as student_t

from .book import Book
from .exposure import LT_LGD, fund_positions, pd_with_assumption
from .network import dependency_edges

ENGINE_VERSION = "2.0"
COPULAS = ("gaussian", "student_t")


def draw_latent(rng: np.random.Generator, chi_rng: np.random.Generator, m: int, sec_idx: np.ndarray, n_sectors: int, rho: float, w: float,
                copula: str = "gaussian", df: float = 5.0) -> np.ndarray:
    """m × n latent variables with the documented one-global, one-sector-factor structure."""
    n = len(sec_idx)
    zg = rng.standard_normal((m, 1))
    zs = rng.standard_normal((m, n_sectors))
    eps = rng.standard_normal((m, n))
    X = np.sqrt(rho) * (np.sqrt(1 - w) * zg + np.sqrt(w) * zs[:, sec_idx]) + np.sqrt(1 - rho) * eps
    if copula == "student_t":
        X = X * np.sqrt(df / chi_rng.chisquare(df, size=(m, 1)))
    return X


def thresholds(p: np.ndarray, copula: str = "gaussian", df: float = 5.0) -> np.ndarray:
    return student_t.ppf(p, df) if copula == "student_t" else norm.ppf(p)


def quantile_interval(sorted_x: np.ndarray, q: float, z: float = 1.96) -> tuple[float, float]:
    """Distribution-free 95% interval for a quantile from the binomial distribution of its rank."""
    n = len(sorted_x)
    half = z * np.sqrt(n * q * (1 - q))
    lo, hi = int(max(np.floor(n * q - half), 0)), int(min(np.ceil(n * q + half), n - 1))
    return float(sorted_x[lo]), float(sorted_x[hi])


def tail_stats(x: np.ndarray, q: float) -> dict:
    var = float(np.quantile(x, q))
    tail = x[x >= var]
    es = float(tail.mean())
    # asymptotic variance of the ES estimator
    se = float(np.sqrt((tail.var() + q * (es - var) ** 2) / (len(x) * (1 - q))))
    return dict(var=var, es=es, es_se=se)


def simulate(book: Book, exp: pd.DataFrame, pd12: pd.Series, n_sims: int = 20000, rho: float = 0.18,
             sector_weight: float = 0.4, kappa: float = 0.6, lgd_addon: float = 0.0, seed: int = 2026,
             chunk: int = 5000, copula: str = "gaussian", df: float = 5.0, nav_shock: float = 0.0,
             forced_defaults: list[int] | None = None, detail: bool = False) -> dict:
    """``detail`` adds the simulated totals and every company's tail contribution under ``out["detail"]`` (numpy arrays, not for storage)."""
    if copula not in COPULAS:
        raise ValueError(f"Unknown copula {copula!r}")
    exp = exp[exp["status"] != "default"]
    ids = list(exp.index)
    n = len(ids)
    pos = {g: i for i, g in enumerate(ids)}
    p_filled, pd_info = pd_with_assumption(exp, pd12)
    p = p_filled.reindex(ids).clip(1e-5, 0.999).to_numpy()
    forced = np.array([pos[g] for g in (forced_defaults or []) if g in pos], dtype=int)
    thr = thresholds(p, copula, df)
    thr[forced] = np.inf
    dir_lgd = np.clip(exp["direct_lgd"].to_numpy() + lgd_addon, 0.05, 0.98)
    lt_lgd = float(np.clip(LT_LGD + lgd_addon, 0.05, 0.98))
    uncushioned = exp["direct_ead"].to_numpy() * dir_lgd + exp["fi_ead"].to_numpy() * lt_lgd
    sectors = exp["sector"].fillna("UNC").to_numpy()
    sec_codes, sec_idx = np.unique(sectors, return_inverse=True)
    fp = fund_positions(book, book.as_of)
    funds = list(fp.index)
    par = np.zeros((n, len(funds)))
    col = {fid: j for j, fid in enumerate(funds)}
    for gid, lst in zip(ids, exp["funds"], strict=True):
        for f in lst:
            if f["fund_entity_id"] in col and not f["non_accrual"]:
                par[pos[gid], col[f["fund_entity_id"]]] += f["par"]
    cushion = np.clip(fp["equity_cushion"].to_numpy() - nav_shock * fp["performing_par"].to_numpy(), 0, None) if len(fp) else np.zeros(0)
    bank_share = fp["bank_share"].to_numpy() if len(fp) else np.zeros(0)
    bl_cap = fp["bl_ead"].to_numpy() if len(fp) else np.zeros(0)
    L = np.zeros((n, n))
    for c, s, w in dependency_edges(book):
        if c in pos and s in pos:
            L[pos[s], pos[c]] += np.log(max(1e-9, 1 - min(0.999, kappa * w)))
    LT32 = L.T.astype(np.float32)
    rng, chi_rng = np.random.default_rng(seed), np.random.default_rng([seed, 77])
    totals = {True: [], False: []}
    defaults_count = {True: [], False: []}
    obligor_loss = {True: [], False: []}
    uncushioned_sim = []
    defaulted = []
    for start in range(0, n_sims, chunk):
        m = min(chunk, n_sims - start)
        X = draw_latent(rng, chi_rng, m, sec_idx, len(sec_codes), rho, sector_weight, copula, df)
        D0 = thr > X
        U1 = rng.random((m, n))
        U2 = rng.random((m, n))
        for cont in (False, True):
            D = D0.copy()
            if cont and n:
                newly = D0
                for U in (U1, U2):
                    pc = 1 - np.exp(newly.astype(np.float32) @ LT32)
                    add = (~D) & (pc > U)
                    D = D | add
                    newly = add
                    if not add.any():
                        break
            Df = D.astype(np.float64)
            direct = Df * uncushioned
            if not cont:
                uncushioned_sim.append(direct.sum(axis=1))
            if len(funds):
                pool_loss = Df @ (par * lt_lgd)
                bl = np.minimum(bank_share * np.clip(pool_loss - cushion, 0, None), bl_cap)
                # allocate fund-finance losses back to the defaulted underlying obligors, pro rata to pool loss
                with np.errstate(divide="ignore", invalid="ignore"):
                    alloc = np.where(pool_loss > 0, bl / pool_loss, 0.0)
                per_obl = direct + Df * (alloc @ (par * lt_lgd).T)
            else:
                per_obl = direct
            totals[cont].append(per_obl.sum(axis=1))
            defaults_count[cont].append(D.sum(axis=1))
            obligor_loss[cont].append(per_obl.astype(np.float32))
            if detail and cont:
                defaulted.append(D)
    out: dict = {}
    contrib = {}
    for cont in (False, True):
        tot = np.concatenate(totals[cont])
        srt = np.sort(tot)
        t99, t975 = tail_stats(tot, 0.99), tail_stats(tot, 0.975)
        per = np.concatenate(obligor_loss[cont])
        contrib[cont] = per[tot >= t99["var"]].mean(axis=0) if n else np.zeros(0)
        hist, edges = np.histogram(tot, bins=60)
        marks = [int(n_sims * f) for f in (0.05, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0)]
        out["with_contagion" if cont else "without_contagion"] = dict(
            el=float(tot.mean()), el_se=float(tot.std(ddof=1) / np.sqrt(len(tot))), ul=float(tot.std()), var_95=float(np.quantile(tot, 0.95)), var_99=t99["var"],
            var_999=float(np.quantile(tot, 0.999)), es_975=t975["es"], es_99=t99["es"], es_99_se=t99["es_se"],
            var_99_ci=quantile_interval(srt, 0.99), var_999_ci=quantile_interval(srt, 0.999), mean_defaults=float(np.concatenate(defaults_count[cont]).mean()),
            histogram=dict(counts=hist.tolist(), edges=[round(float(e), 3) for e in edges]),
            exceedance=[dict(loss=round(float(np.quantile(tot, q)), 3), prob=round(1 - q, 5)) for q in (0.5, 0.75, 0.9, 0.95, 0.975, 0.99, 0.995, 0.999)],
            convergence=[dict(n=k, el=float(tot[:k].mean()), var_99=float(np.quantile(tot[:k], 0.99)), es_99=tail_stats(tot[:k], 0.99)["es"]) for k in marks if k >= 500],
        )
    c = contrib[True]
    top = np.argsort(-c)[:15]
    es = out["with_contagion"]["es_99"]
    out["tail_contributors"] = [dict(group_id=int(ids[i]), name=str(exp.at[ids[i], "name"]), es99_contribution=round(float(c[i]), 3), share=round(float(c[i]) / es, 4) if es else 0.0,
                                     pd=round(float(p[i]), 5), total_ead=round(float(exp.at[ids[i], "total_ead"]), 2)) for i in top if c[i] > 0]
    w, wo = out["with_contagion"], out["without_contagion"]
    out["contagion_addon"] = dict(el=w["el"] - wo["el"], var_99=w["var_99"] - wo["var_99"], es_99=w["es_99"] - wo["es_99"],
                                  es_99_pct=(w["es_99"] / wo["es_99"] - 1) if wo["es_99"] else 0.0)
    pp = p.copy()
    pp[forced] = 1.0
    analytic = float((pp * uncushioned).sum())
    sim = np.concatenate(uncushioned_sim)
    se = float(sim.std(ddof=1) / np.sqrt(len(sim)))
    out["checks"] = dict(analytic_el_uncushioned=analytic, simulated_el_uncushioned=float(sim.mean()), standard_error=se,
                         z=float((sim.mean() - analytic) / se) if se > 0 else 0.0, expected_defaults=float(pp.sum()), simulated_defaults=wo["mean_defaults"],
                         note="Without contagion, simulated loss on direct claims and fund interests must equal Σ PD × EAD × LGD up to sampling error.")
    out["analytic_el"] = analytic
    out["params"] = dict(n_sims=n_sims, rho=rho, sector_weight=sector_weight, kappa=kappa, lgd_addon=lgd_addon, seed=seed, copula=copula, df=df if copula == "student_t" else None,
                         nav_shock=nav_shock, forced_defaults=[int(ids[i]) for i in forced], obligors=n, funds=len(funds), pd_assumption=pd_info, engine_version=ENGINE_VERSION,
                         scope="Performing obligors in our book (direct claims and look-through). Fund positions on names not yet linked are outside the simulated pool loss. "
                               "Fund equity cushions count performing loans at par and non-accrual loans at fair value.")
    if detail:
        tot = np.concatenate(totals[True])
        per = np.concatenate(obligor_loss[True])
        in_tail = tot >= w["var_99"]
        freq = np.concatenate(defaulted)[in_tail].mean(axis=0) if n else np.zeros(0)
        direct_tail = freq * uncushioned
        out["detail"] = dict(ids=[int(i) for i in ids], totals=tot, totals_without_contagion=np.concatenate(totals[False]), tail_years=int(in_tail.sum()), pd=pp,
                             es99_contribution=c.astype(float), es99_direct=direct_tail, es99_fund=np.clip(c - direct_tail, 0, None), tail_default_rate=freq,
                             mean_loss=per.mean(axis=0, dtype=np.float64))
    return out
