"""Alert quality, measured: what happened after each alert in quarters the model had not seen.

Protocol
--------
* Quarters: the model's test window (by default 2024Q1–2025Q3). PD-based alerts use the *evaluation* model, which was
  trained on data up to 2022 and calibrated on 2023, never the production model that has seen these quarters.
* Signals are rebuilt for each quarter from what the bank knew at that date (the knowledge frame).
* Event: the obligor defaults within the next four quarters.
* Unit: one obligor-quarter in our book. Because one company contributes several quarters, intervals resample companies.

Not every alert tries to predict default. Data, concentration and discrepancy alerts are reported with the outcome they
do target, or as "not judged on defaults". All figures describe the synthetic data set; they are not evidence about
real portfolios.
"""

from __future__ import annotations

from collections import defaultdict

import numpy as np
import pandas as pd

from .book import Book, shift_period
from .exposure import ExposureCache, connected_groups
from .signals import build_signals, priority_queue

HORIZON = 4
# alerts whose purpose is not to predict default
OTHER_TARGET = {
    "PACKAGE_OVERDUE": "missing information", "LARGE_EXPOSURE": "concentration", "CONTAGION_HUB": "dependence of other borrowers", "EQUITY_INJECTION": "support event",
    "PROTECTION_GAP": "credit protection that may not hold", "UNREPORTED_CLAIMS": "undisclosed financing", "UNEXPLAINED_SECURED_PARTY": "undisclosed financing",
}


def _rates(tp: int, n: int, pos: int, total: int) -> dict:
    neg = total - pos
    return dict(alerts=int(n), followed_by_default=int(tp), precision=round(tp / n, 4) if n else None, recall=round(tp / pos, 4) if pos else None,
                false_positive_rate=round((n - tp) / neg, 4) if neg else None, alert_rate=round(n / total, 4) if total else None,
                lift=round((tp / n) / (pos / total), 2) if n and pos else None)


def _precision_interval(groups: np.ndarray, flag: np.ndarray, y: np.ndarray, seed: int, n: int = 500) -> list[float] | None:
    """95% interval for precision, resampling companies (not quarters)."""
    if not flag.any():
        return None
    ug, idx = np.unique(groups[flag], return_inverse=True)
    a = np.bincount(idx, minlength=len(ug)).astype(float)
    h = np.bincount(idx, weights=y[flag], minlength=len(ug))
    rng = np.random.default_rng(seed)
    w = rng.multinomial(len(ug), np.full(len(ug), 1 / len(ug)), size=n)
    v = (w @ h) / np.maximum(w @ a, 1)
    return [round(float(np.percentile(v, 2.5)), 4), round(float(np.percentile(v, 97.5)), 4)]


def _verdict(r: dict, base: float) -> str:
    if r["companies"] < 10 or r["alerts"] < 20:
        return "too few cases to judge"
    lo, hi = r["precision_ci"]
    if lo > base:
        return "informative: precision above the base rate"
    if hi < base:
        return "precision below the base rate"
    return "not distinguishable from the base rate"


def _lead(alert_periods: dict[int, set[str]], defaults: dict[int, str], periods: list[str]) -> dict:
    """Quarters between the first alert (at most 8 quarters before default) and default."""
    leads = []
    for g, d in defaults.items():
        window = {shift_period(d, -k): k for k in range(1, 9)}
        hits = [window[p] for p in alert_periods.get(g, ()) if p in window]
        leads.append(max(hits) if hits else 0)
    det = [x for x in leads if x > 0]
    return dict(defaults=len(leads), detected=len(det), detected_share=round(len(det) / len(leads), 4) if leads else None,
                median_quarters=float(np.median(det)) if det else None)


def alert_backtest(book: Book, panel: pd.DataFrame, eval_scores: pd.DataFrame, anomaly: pd.DataFrame, recon: dict, periods: list[str], model_version: str,
                   hidden_truth: dict[int, str] | None = None, seed: int = 5, cache: ExposureCache | None = None) -> dict:
    cache = cache or ExposureCache(book)
    rows, by_code, by_sev = [], defaultdict(set), defaultdict(set)
    rankings: dict[str, dict[str, list[int]]] = defaultdict(dict)
    for p in periods:
        lines, exp = cache.at(p)
        prior = cache.at(shift_period(p, -4))[1] if shift_period(p, -4) in book.periods else None
        cg = connected_groups(book, exp)
        sigs = build_signals(book, panel, eval_scores, anomaly, recon, exp, cg, p, model_version, lines=lines, prior=prior)
        live = [g for g in exp.index if (g, p) in panel.index and panel.at[(g, p), "alive"] == 1]
        for g in live:
            rows.append((int(g), p, float(panel.at[(g, p), "default_in_4q"])))
        for s in sigs:
            by_code[s["code"]].add((s["group_id"], p))
            by_sev[s["severity"]].add((s["group_id"], p))
        el = exp.loc[live]
        pdp = eval_scores.xs(p, level=1)["pd_12m"].dropna()
        rankings["queue"][p] = [q["group_id"] for q in priority_queue(sigs, el, pdp, p)]
        rankings["pd_only"][p] = [int(g) for g in pdp.reindex(live).fillna(-1).sort_values(ascending=False).index]
        rankings["direct_exposure_only"][p] = [int(g) for g in el["direct_ead"].sort_values(ascending=False).index]
        rankings["total_exposure_only"][p] = [int(g) for g in el["total_ead"].sort_values(ascending=False).index]
    df = pd.DataFrame(rows, columns=["g", "p", "y"])
    keys = list(zip(df["g"], df["p"], strict=True))
    y, grp = df["y"].to_numpy(), df["g"].to_numpy()
    pos, total = int(y.sum()), len(df)
    base = pos / total if total else 0.0
    last = shift_period(periods[-1], HORIZON)
    in_book = set(df["g"])
    dp = book.groups["default_period"]
    defaults = {int(g): d for g, d in dp.dropna().items() if periods[0] < d <= last and int(g) in in_book}

    def judge(alerts: set) -> dict:
        flag = np.array([k in alerts for k in keys], dtype=bool)
        r = _rates(int(y[flag].sum()), int(flag.sum()), pos, total)
        ap: dict[int, set] = defaultdict(set)
        for g, p in alerts:
            ap[g].add(p)
        starts = np.array([k in alerts and (k[0], shift_period(k[1], -1)) not in alerts for k in keys], dtype=bool)
        r.update(companies=int(len(set(grp[flag]))), companies_defaulting=int(len(set(grp[flag & (y > 0)]))), per_quarter=round(int(flag.sum()) / len(periods), 1),
                 precision_ci=_precision_interval(grp, flag, y, seed), episodes=int(starts.sum()),
                 episode_precision=round(float(y[starts].mean()), 4) if starts.any() else None, lead_time=_lead(ap, defaults, periods))
        return r

    codes = {}
    for c, a in sorted(by_code.items()):
        r = judge(a)
        r["target"] = OTHER_TARGET.get(c, "default within 4 quarters")
        r["verdict"] = _verdict(r, base) if c not in OTHER_TARGET else f"not judged on defaults (targets {OTHER_TARGET[c]})"
        if c in ("UNREPORTED_CLAIMS", "UNEXPLAINED_SECURED_PARTY") and hidden_truth is not None:
            r["against_planted_cases"] = _against_truth(a, hidden_truth, keys)
        codes[c] = r
    critical, high = by_sev["critical"], by_sev["critical"] | by_sev["high"]
    combined = dict(any_critical=judge(critical), any_high_or_critical=judge(high), any_alert=judge(high | by_sev["watch"]))
    yk = dict(zip(keys, y, strict=True))
    top = {}
    for name, per in rankings.items():
        top[name] = {}
        for k in (10, 20):
            hit = sum(yk.get((g, p), 0.0) for p in periods for g in per[p][:k])
            n = sum(len(per[p][:k]) for p in periods)
            top[name][f"top{k}"] = dict(precision=round(hit / n, 4) if n else None, recall=round(hit / pos, 4) if pos else None, reviewed=n)
    return dict(periods=periods, horizon_quarters=HORIZON, obligor_quarters=total, positives=pos, base_rate=round(base, 4), companies=int(len(in_book)), defaults_in_window=len(defaults),
                by_code=codes, combined=combined, ranking=top, model="evaluation model (trained to 2022Q4, calibrated on 2023)", synthetic=True,
                notes=["One company can appear in several quarters; intervals resample companies.",
                       "The anomaly detector is unsupervised but was fitted on all quarters, so its alerts carry a mild look-ahead.",
                       "The trade-dependency file is a 2026 snapshot applied to earlier quarters, so network alerts carry a look-ahead.",
                       "Results describe this synthetic data set only."])


def _against_truth(alerts: set, truth: dict[int, str], keys: list[tuple[int, str]]) -> dict:
    """Undisclosed financing was planted by the generator from a known quarter, so these alerts can be checked directly."""
    pos = {(g, p) for g, p in keys if g in truth and truth[g] <= p}
    a = {k for k in alerts if k in set(keys)}
    tp = len(a & pos)
    return dict(true_cases=len(pos), alerts=len(a), correct=tp, precision=round(tp / len(a), 4) if a else None, recall=round(tp / len(pos), 4) if pos else None)
