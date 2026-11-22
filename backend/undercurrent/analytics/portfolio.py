"""Portfolio credit-loss simulation with correlated defaults, contagion and tranche-aware fund finance.

* Defaults: multi-factor Gaussian copula. Latent ``X_i = √ρ (√(1-w) Z_global + √w Z_sector(i)) + √(1-ρ) ε_i``,
  default when ``X_i < Φ⁻¹(PD_i)``. ρ = asset correlation (0.18 default), w = sector share of systematic variance.
* Contagion (optional): suppliers of defaulted customers default with extra probability
  ``1 - Π_c (1 - κ·share_sc)``, two rounds. Identical random numbers are used with and without
  contagion, so the difference isolates the interconnection add-on.
* Losses: direct loss = EAD × LGD. Back-leverage loss per fund = bank share × max(0, pool loss − equity
  cushion), capped at our facility EAD: thin tails are absorbed by fund equity, fat tails are not.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from scipy.stats import norm

from .book import Book
from .exposure import LT_LGD, fund_positions, pd_with_assumption
from .network import dependency_edges


def simulate(book: Book, exp: pd.DataFrame, pd12: pd.Series, n_sims: int = 20000, rho: float = 0.18,
             sector_weight: float = 0.4, kappa: float = 0.6, lgd_addon: float = 0.0, seed: int = 2026,
             chunk: int = 5000) -> dict:
    exp = exp[exp["status"] != "default"]
    ids = list(exp.index)
    n = len(ids)
    pos = {g: i for i, g in enumerate(ids)}
    p_filled, pd_info = pd_with_assumption(exp, pd12)
    p = p_filled.reindex(ids).clip(1e-5, 0.999).to_numpy()
    thr = norm.ppf(p)
    lgd = np.clip(exp["lgd"].to_numpy() + lgd_addon, 0.05, 0.98)
    lt_lgd = np.clip(LT_LGD + lgd_addon, 0.05, 0.98)
    direct_loss_vec = exp["direct_ead"].to_numpy() * lgd
    sectors = exp["sector"].fillna("UNC").to_numpy()
    sec_codes, sec_idx = np.unique(sectors, return_inverse=True)
    fp = fund_positions(book, book.as_of)
    funds = list(fp.index)
    par = np.zeros((n, len(funds)))
    for j, fid in enumerate(funds):
        for _, r in exp.iterrows():
            for f in r["funds"]:
                if f["fund_entity_id"] == fid:
                    par[pos[r.name], j] += f["par"]
    # include underlying borrowers outside our own book? all look-through borrowers are in exp already
    cushion = fp["equity_cushion"].to_numpy() if len(fp) else np.zeros(0)
    bank_share = fp["bank_share"].to_numpy() if len(fp) else np.zeros(0)
    bl_cap = fp["bl_ead"].to_numpy() if len(fp) else np.zeros(0)
    L = np.zeros((n, n))
    for c, s, w in dependency_edges(book):
        if c in pos and s in pos:
            L[pos[s], pos[c]] += np.log(max(1e-9, 1 - min(0.999, kappa * w)))
    rng = np.random.default_rng(seed)
    a, b = np.sqrt(rho), np.sqrt(1 - rho)
    wg, ws = np.sqrt(1 - sector_weight), np.sqrt(sector_weight)
    totals = {True: [], False: []}
    contrib_tail: dict[bool, np.ndarray] = {}
    defaults_count = {True: [], False: []}
    obligor_loss_chunks = {True: [], False: []}
    for start in range(0, n_sims, chunk):
        m = min(chunk, n_sims - start)
        zg = rng.standard_normal((m, 1))
        zs = rng.standard_normal((m, len(sec_codes)))
        eps = rng.standard_normal((m, n))
        X = a * (wg * zg + ws * zs[:, sec_idx]) + b * eps
        D0 = thr > X
        U1 = rng.random((m, n))
        U2 = rng.random((m, n))
        for cont in (False, True):
            D = D0.copy()
            if cont and n:
                newly = D0
                for U in (U1, U2):
                    logs = newly.astype(np.float32) @ L.T.astype(np.float32)
                    pc = 1 - np.exp(logs)
                    add = (~D) & (pc > U)
                    D = D | add
                    newly = add
                    if not add.any():
                        break
            Df = D.astype(np.float64)
            direct = Df * direct_loss_vec
            if len(funds):
                pool_loss = Df @ (par * lt_lgd)
                bl = np.minimum(bank_share * np.clip(pool_loss - cushion, 0, None), bl_cap)
                # allocate fund-finance losses back to the defaulted underlying obligors, pro rata to pool loss
                with np.errstate(divide="ignore", invalid="ignore"):
                    alloc = np.where(pool_loss > 0, bl / pool_loss, 0.0)
                indirect = Df * ((par * lt_lgd) @ alloc.T).T
            else:
                indirect = np.zeros_like(direct)
            per_obl = direct + indirect
            totals[cont].append(per_obl.sum(axis=1))
            defaults_count[cont].append(D.sum(axis=1))
            obligor_loss_chunks[cont].append(per_obl.astype(np.float32))
    out = {}
    for cont in (False, True):
        tot = np.concatenate(totals[cont])
        per = np.concatenate(obligor_loss_chunks[cont])
        var99 = float(np.quantile(tot, 0.99))
        tail = tot >= var99
        contrib = per[tail].mean(axis=0) if tail.any() else np.zeros(n)
        contrib_tail[cont] = contrib
        hist, edges = np.histogram(tot, bins=60)
        out["with_contagion" if cont else "without_contagion"] = dict(
            el=float(tot.mean()), ul=float(tot.std()), var_95=float(np.quantile(tot, 0.95)), var_99=var99,
            var_999=float(np.quantile(tot, 0.999)), es_975=float(tot[tot >= np.quantile(tot, 0.975)].mean()),
            es_99=float(tot[tail].mean()) if tail.any() else var99,
            mean_defaults=float(np.concatenate(defaults_count[cont]).mean()),
            histogram=dict(counts=hist.tolist(), edges=[round(float(e), 3) for e in edges]),
            exceedance=[dict(loss=round(float(np.quantile(tot, q)), 3), prob=round(1 - q, 5)) for q in
                        (0.5, 0.75, 0.9, 0.95, 0.975, 0.99, 0.995, 0.999)],
        )
    c = contrib_tail[True]
    top = np.argsort(-c)[:15]
    out["tail_contributors"] = [dict(group_id=int(ids[i]), name=str(exp.at[ids[i], "name"]), es99_contribution=round(float(c[i]), 3),
                                     pd=round(float(p[i]), 5), total_ead=round(float(exp.at[ids[i], "total_ead"]), 2)) for i in top if c[i] > 0]
    w, wo = out["with_contagion"], out["without_contagion"]
    out["contagion_addon"] = dict(el=w["el"] - wo["el"], var_99=w["var_99"] - wo["var_99"], es_99=w["es_99"] - wo["es_99"],
                                  es_99_pct=(w["es_99"] / wo["es_99"] - 1) if wo["es_99"] else 0.0)
    out["params"] = dict(n_sims=n_sims, rho=rho, sector_weight=sector_weight, kappa=kappa, lgd_addon=lgd_addon, seed=seed,
                         obligors=n, funds=len(funds), pd_assumption=pd_info,
                         scope="Performing obligors in our book (direct and look-through). Fund positions on unresolved names "
                               "are outside the simulated pool loss; fund equity cushions use the full pool.")
    out["analytic_el"] = float((p * (direct_loss_vec + par.sum(axis=1) * 0)).sum())
    return out
