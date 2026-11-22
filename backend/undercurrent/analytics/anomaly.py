"""Financial-behaviour anomaly detection (unsupervised).

Isolation Forest over robust-standardised reporting-behaviour features that tend to move
when earnings quality deteriorates or financing is hidden: receivables outrunning revenue,
add-back creep, collapsing cash conversion, unexplained cash movements, capex spikes.
A robust max-|z| rule is the baseline. Ground truth (synthetic hidden-leverage cases) is
used only for evaluation, never for fitting.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.metrics import average_precision_score, roc_auc_score

ANOMALY_FEATURES = ["dso_change_4q", "ar_minus_rev_growth", "addback_share", "addback_change_4q", "ocf_conversion",
                    "cash_bridge_gap", "capex_change_4q"]
LABELS = {"dso_change_4q": "DSO change (4q)", "ar_minus_rev_growth": "Receivables growth vs revenue growth",
          "addback_share": "Add-back share of adjusted EBITDA", "addback_change_4q": "Add-back share change (4q)",
          "ocf_conversion": "Cash conversion (OCF / EBITDA)", "cash_bridge_gap": "Unexplained cash movement / revenue",
          "capex_change_4q": "Capex intensity change (4q)"}
# direction in which a deviation is suspicious (+1 high is bad, -1 low is bad)
DIRECTION = {"dso_change_4q": 1, "ar_minus_rev_growth": 1, "addback_share": 1, "addback_change_4q": 1, "ocf_conversion": -1,
             "cash_bridge_gap": 1, "capex_change_4q": 1}


def _robust_z(X: pd.DataFrame) -> pd.DataFrame:
    med = X.median()
    iqr = (X.quantile(0.75) - X.quantile(0.25)).replace(0, np.nan).fillna(X.std()).replace(0, 1.0)
    return (X - med) / (iqr / 1.349)


def fit_score(panel: pd.DataFrame, seed: int = 7) -> tuple[pd.DataFrame, dict]:
    rows = panel[(panel["has_statement"] == 1) & (panel["alive"] == 1)]
    X = rows[ANOMALY_FEATURES].astype(float)
    X = X.fillna(X.median())
    Z = _robust_z(X).clip(-15, 15)
    # one-sided: only deviations in the suspicious direction count
    Zs = Z.copy()
    for f, d in DIRECTION.items():
        Zs[f] = np.clip(Z[f] * d, 0, None)
    iso = IsolationForest(n_estimators=400, max_samples=256, contamination="auto", random_state=seed)
    iso.fit(Zs)
    raw = -iso.score_samples(Zs)
    baseline = Zs.max(axis=1).to_numpy()
    pct = pd.Series(raw).rank(pct=True).to_numpy()
    drivers = []
    zs_np = Zs.to_numpy()
    for i in range(len(Zs)):
        order = np.argsort(-zs_np[i])[:3]
        drivers.append([dict(feature=ANOMALY_FEATURES[j], label=LABELS[ANOMALY_FEATURES[j]], z=round(float(zs_np[i, j]), 2),
                             value=round(float(X.iat[i, j]), 4)) for j in order if zs_np[i, j] > 1.0])
    out = pd.DataFrame(dict(anomaly_raw=raw, anomaly_score=pct, anomaly_baseline=baseline), index=rows.index)
    out["anomaly_drivers"] = drivers
    return out, dict(n_rows=int(len(rows)), features=ANOMALY_FEATURES, method="IsolationForest(400 trees, one-sided robust z inputs)")


def evaluate(scores: pd.DataFrame, panel: pd.DataFrame, truth: pd.DataFrame, group_of_ref: dict[str, int]) -> dict:
    """truth: hidden_leverage.csv rows (synthetic ground truth)."""
    pos_keys = set()
    starts: dict[int, str] = {}
    for _, r in truth.iterrows():
        if r["effective"] != "Y" or r["bank_direct"] != "Y":
            continue
        gid = group_of_ref.get(r["top_ref"])
        if gid is None:
            continue
        starts[gid] = r["hidden_start"]
    for gid, p in scores.index:
        if gid in starts:
            hs = starts[gid]
            n_h = int(hs[:4]) * 4 + int(hs[-1])
            n_p = int(p[:4]) * 4 + int(p[-1])
            if n_p - n_h >= 2:
                pos_keys.add((gid, p))
    y = np.array([1.0 if k in pos_keys else 0.0 for k in scores.index])
    res: dict = dict(positive_rows=int(y.sum()), rows=int(len(y)), hidden_groups=len(starts))
    if 0 < y.sum() < len(y):
        recon = panel.reindex(scores.index)
        recon_flag = ((recon["unreported_claims_ratio"].fillna(0) > 0.02) | (recon["unexplained_secured_parties"].fillna(0) > 0)).to_numpy().astype(float)
        for name, s in (("isolation_forest", scores["anomaly_raw"].to_numpy()), ("robust_z_max", scores["anomaly_baseline"].to_numpy()),
                        ("reconciliation_rule", recon_flag + 0.001 * scores["anomaly_score"].to_numpy()),
                        ("combined", np.maximum(scores["anomaly_score"].to_numpy(), recon_flag))):
            top5 = s >= np.quantile(s, 0.95)
            res[name] = dict(auc=round(float(roc_auc_score(y, s)), 4), pr_auc=round(float(average_precision_score(y, s)), 4),
                             recall_top5pct=round(float(y[top5].sum() / y.sum()), 4), precision_top5pct=round(float(y[top5].mean()), 4))
        res["reconciliation_rule"]["flag_rate"] = round(float(recon_flag.mean()), 4)
        res["reconciliation_rule"]["precision"] = round(float(y[recon_flag == 1].mean()) if recon_flag.sum() else 0.0, 4)
        res["reconciliation_rule"]["recall"] = round(float(y[recon_flag == 1].sum() / y.sum()), 4)
        # per-group detection latency (combined detector, top 5% threshold)
        thr = np.quantile(scores["anomaly_score"].to_numpy(), 0.95)
        lat = []
        for gid, hs in starts.items():
            if gid not in scores.index.get_level_values(0):
                continue
            sub = scores.loc[gid]
            rsub = panel.loc[gid].reindex(sub.index)
            flagged = sub.index[(sub["anomaly_score"] >= thr) | (rsub["unreported_claims_ratio"].fillna(0) > 0.02) | (rsub["unexplained_secured_parties"].fillna(0) > 0)]
            flagged = [p for p in flagged if p >= hs]
            if flagged:
                f = min(flagged)
                lat.append((int(f[:4]) * 4 + int(f[-1])) - (int(hs[:4]) * 4 + int(hs[-1])))
        res["group_detection"] = dict(groups=len(starts), detected=len(lat), median_quarters_after_start=float(np.median(lat)) if lat else None)
    return res
