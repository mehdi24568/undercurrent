"""Probability-of-default models: baselines, challengers, champion, evaluation, scoring.

Design choices (see docs/MODEL_CARD.md):
* **Temporal validation.** Train on as-of quarters 2018Q4-2022Q4, tune and calibrate on 2023,
  test on 2024Q1-2025Q3 (the last quarters with a fully observed 12-month outcome window).
* **Champion: discrete-time hazard GBM.** One row per (obligor, as-of, horizon k = 1..8) with target
  "defaults in quarter t+k | survived to t+k-1". Censored horizons are dropped, not mislabelled, and
  the cumulative product gives a PD term structure.
* **Challengers**: ratio scorecard (LR), full logistic regression, GBM without network features (ablation),
  GBM with network features, a random forest, an MLP (neural baseline), plus bank-internal-grade and covenant-breach rules.
* **Class imbalance**: defaults are 2-5% of rows. No resampling and no class weights: both would distort the predicted
  probabilities. Discrimination is judged with PR-AUC and precision/recall at stated cut-offs, not accuracy.
* **Calibration**: Platt scaling on the validation year (few positives make isotonic unstable).
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass
from pathlib import Path

import joblib
import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import RandomForestClassifier
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, log_loss, roc_auc_score
from sklearn.neural_network import MLPClassifier
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

SECTOR_CODES = ["SWT", "HCS", "IND", "AUT", "CRT", "BSV", "BLD", "FNB", "TRL", "CHM", "MED", "UNC"]

RATIO_FEATURES = ["lev_adj", "icr", "margin", "rev_growth_yoy", "lev_change_4q", "cash_icr"]
FINANCIAL_FEATURES = RATIO_FEATURES + [
    "ebitda_growth_yoy", "log_revenue", "lev_rep", "icr_rep", "dso", "dso_change_4q", "ar_minus_rev_growth",
    "addback_share", "addback_change_4q", "ocf_conversion", "pik_share", "capex_change_4q", "equity_ratio",
    "cash_bridge_gap", "rcf_utilization", "headroom_min", "headroom_reported", "mark_min", "mark_mean",
    "mark_dispersion", "n_holders", "pik_flag", "has_statement", "sponsored", "waivers_8q", "breaches_4q",
    "late_reporting_4q", "mgmt_change_4q", "pik_events_4q", "rcf_full_draw_4q", "equity_injection_4q",
    "base_rate", "gdp_yoy", "hy_spread", "base_rate_change_4q", "sector_code",
]
NETWORK_FEATURES = ["customer_distress", "n_key_customers", "key_customer_max_share", "sponsor_defaults_8q",
                    "unreported_claims_ratio", "unexplained_secured_parties", "receivables_claimants"]
FULL_FEATURES = FINANCIAL_FEATURES + NETWORK_FEATURES

FEATURE_LABELS = {
    "lev_adj": "Net leverage (adj. EBITDA)", "icr": "Interest cover (adj.)", "margin": "EBITDA margin",
    "rev_growth_yoy": "Revenue growth YoY", "lev_change_4q": "Leverage change (4q)", "cash_icr": "Cash / quarterly interest",
    "ebitda_growth_yoy": "EBITDA growth YoY", "log_revenue": "Size (log revenue)", "lev_rep": "Net leverage (reported EBITDA)",
    "icr_rep": "Interest cover (reported)", "dso": "Days sales outstanding", "dso_change_4q": "DSO change (4q)",
    "ar_minus_rev_growth": "Receivables growth minus revenue growth", "addback_share": "EBITDA add-backs share",
    "addback_change_4q": "Add-back share change (4q)", "ocf_conversion": "Cash conversion (OCF / EBITDA)",
    "pik_share": "PIK share of interest", "capex_change_4q": "Capex intensity change (4q)", "equity_ratio": "Equity / assets",
    "cash_bridge_gap": "Unexplained cash movement / revenue", "rcf_utilization": "Revolver utilisation",
    "headroom_min": "Covenant headroom (min)", "headroom_reported": "Covenant headroom on reported EBITDA",
    "mark_min": "Lowest fund mark", "mark_mean": "Average fund mark", "mark_dispersion": "Mark dispersion across holders",
    "n_holders": "Number of fund holders", "pik_flag": "PIK flagged by fund", "has_statement": "Borrower package available",
    "sponsored": "Sponsor-backed", "waivers_8q": "Covenant waivers (8q)", "breaches_4q": "Covenant breaches (4q)",
    "late_reporting_4q": "Late reporting (4q)", "mgmt_change_4q": "Management changes (4q)", "pik_events_4q": "PIK toggles (4q)",
    "rcf_full_draw_4q": "Revolver fully drawn (4q)", "equity_injection_4q": "Sponsor equity injections (4q)",
    "base_rate": "Base rate", "gdp_yoy": "GDP growth", "hy_spread": "HY spread", "base_rate_change_4q": "Base-rate change (4q)",
    "sector_code": "Sector", "customer_distress": "Key-customer distress (dependence-weighted)",
    "n_key_customers": "Key customers (≥20% revenue)", "key_customer_max_share": "Largest customer dependence",
    "sponsor_defaults_8q": "Sponsor portfolio defaults (8q)", "unreported_claims_ratio": "Claims missing from debt schedule / debt",
    "unexplained_secured_parties": "Unexplained secured parties", "receivables_claimants": "Unexplained receivables claimants",
    "horizon": "Horizon (quarters)",
}

TRAIN = ("2018Q4", "2022Q4")
VAL = ("2023Q1", "2023Q4")
TEST = ("2024Q1", "2025Q3")
PROD_TRAIN = ("2018Q4", "2024Q4")
PROD_CAL = ("2025Q1", "2025Q3")
HORIZONS = 8
GBM_PARAMS = dict(learning_rate=0.03, num_leaves=15, min_child_samples=40, subsample=0.8, subsample_freq=1,
                  colsample_bytree=0.8, reg_lambda=2.0, verbose=-1, n_jobs=4, deterministic=True, force_col_wise=True)


def _in(df: pd.DataFrame, span: tuple[str, str]) -> pd.Series:
    p = df.index.get_level_values(1)
    return pd.Series((p >= span[0]) & (p <= span[1]), index=df.index)


def model_frame(panel: pd.DataFrame) -> pd.DataFrame:
    df = panel[(panel["alive"] == 1) & ((panel["has_statement"] == 1) | (panel["has_lookthrough"] == 1))].copy()
    df = df[df.index.get_level_values(1) >= "2018Q4"]
    df["sector_code"] = df["sector"].map({s: i for i, s in enumerate(SECTOR_CODES)}).fillna(len(SECTOR_CODES) - 1).astype(int)
    for c in FULL_FEATURES:
        if c not in df.columns:
            df[c] = np.nan
        df[c] = df[c].astype(float)
    df["sector_code"] = df["sector_code"].astype(int)
    return df


def expand_hazard(df: pd.DataFrame, as_of: str) -> pd.DataFrame:
    """One row per horizon k with known outcome: target = default exactly in quarter t+k."""
    y, q = int(as_of[:4]), int(as_of[-1])
    asof_n = y * 4 + q
    p = df.index.get_level_values(1)
    t_n = np.array([int(x[:4]) * 4 + int(x[-1]) for x in p])
    qtd = df["quarters_to_default"].to_numpy(dtype=float)
    parts = []
    for k in range(1, HORIZONS + 1):
        observable = (t_n + k) <= asof_n
        at_risk = np.isnan(qtd) | (qtd >= k)
        m = observable & at_risk
        part = df[m].copy()
        part["horizon"] = float(k)
        part["target"] = (qtd[m] == k).astype(float)
        parts.append(part)
    return pd.concat(parts)


# ----------------------------------------------------------------- estimators
def _lr_pipeline(features: list[str], C: float = 0.3) -> Pipeline:
    num = [f for f in features if f != "sector_code"]
    pre = ColumnTransformer([
        ("num", Pipeline([("imp", SimpleImputer(strategy="median", add_indicator=True)), ("sc", StandardScaler())]), num),
    ] + ([("sec", OneHotEncoder(handle_unknown="ignore"), ["sector_code"])] if "sector_code" in features else []))
    return Pipeline([("pre", pre), ("lr", LogisticRegression(C=C, max_iter=3000))])


def _mlp_pipeline(features: list[str], seed: int) -> Pipeline:
    num = [f for f in features if f != "sector_code"]
    pre = ColumnTransformer([
        ("num", Pipeline([("imp", SimpleImputer(strategy="median", add_indicator=True)), ("sc", StandardScaler())]), num),
        ("sec", OneHotEncoder(handle_unknown="ignore"), ["sector_code"]),
    ])
    return Pipeline([("pre", pre), ("mlp", MLPClassifier(hidden_layer_sizes=(32, 16), alpha=3e-3, learning_rate_init=1e-3,
                                                         early_stopping=True, validation_fraction=0.15, max_iter=400,
                                                         random_state=seed))])


def _rf_pipeline(features: list[str], seed: int) -> Pipeline:
    num = [f for f in features if f != "sector_code"]
    pre = ColumnTransformer([("num", SimpleImputer(strategy="median", add_indicator=True), num), ("sec", OneHotEncoder(handle_unknown="ignore"), ["sector_code"])])
    return Pipeline([("pre", pre), ("rf", RandomForestClassifier(n_estimators=400, min_samples_leaf=15, max_features="sqrt", n_jobs=2, random_state=seed))])


class Platt:
    """Logistic recalibration on the log-odds of raw scores."""

    def __init__(self) -> None:
        self.lr = LogisticRegression(C=100.0)

    @staticmethod
    def _logit(p: np.ndarray) -> np.ndarray:
        p = np.clip(p, 1e-6, 1 - 1e-6)
        return np.log(p / (1 - p)).reshape(-1, 1)

    def fit(self, p: np.ndarray, y: np.ndarray) -> Platt:
        self.lr.fit(self._logit(p), y)
        return self

    def transform(self, p: np.ndarray) -> np.ndarray:
        return self.lr.predict_proba(self._logit(p))[:, 1]


def fit_gbm(X: pd.DataFrame, y: np.ndarray, Xv: pd.DataFrame | None = None, yv: np.ndarray | None = None,
            n_estimators: int | None = None, seed: int = 7) -> lgb.LGBMClassifier:
    params = dict(GBM_PARAMS, random_state=seed)
    if n_estimators is not None:
        m = lgb.LGBMClassifier(n_estimators=n_estimators, **params)
        m.fit(X, y, categorical_feature=["sector_code"] if "sector_code" in X.columns else "auto")
        return m
    m = lgb.LGBMClassifier(n_estimators=3000, **params)
    kw = dict(eval_X=(Xv,), eval_y=(yv,)) if _NEW_EVAL_API else dict(eval_set=[(Xv, yv)])
    m.fit(X, y, eval_metric="binary_logloss", categorical_feature=["sector_code"] if "sector_code" in X.columns else "auto",
          callbacks=[lgb.early_stopping(100, verbose=False)], **kw)
    return m


def _supports_new_eval_api() -> bool:
    import inspect
    return "eval_X" in inspect.signature(lgb.LGBMClassifier.fit).parameters


_NEW_EVAL_API = _supports_new_eval_api()


def alert_burden(df: pd.DataFrame, score: np.ndarray, y: np.ndarray, threshold: float) -> dict:
    flagged = score >= threshold
    return dict(threshold=threshold, alert_rate=round(float(flagged.mean()), 4),
                precision=round(float(y[flagged].mean()) if flagged.any() else 0.0, 4),
                recall=round(float(y[flagged].sum() / max(y.sum(), 1)), 4),
                alerts_per_quarter=round(float(flagged.sum() / max(df.index.get_level_values(1).nunique(), 1)), 1))


def hazard_term(model, X: pd.DataFrame, calibrator: Platt | None = None) -> np.ndarray:
    """PD term structure (n, HORIZONS): cumulative default probability by quarter."""
    hz = np.zeros((len(X), HORIZONS))
    for k in range(1, HORIZONS + 1):
        Xk = X.copy()
        Xk["horizon"] = float(k)
        hz[:, k - 1] = model.predict_proba(Xk)[:, 1]
    surv = np.cumprod(1 - hz, axis=1)
    cum = 1 - surv
    if calibrator is not None:
        # calibrate the 12-month point, then rescale the curve proportionally in log-survival space
        raw12 = np.clip(cum[:, 3], 1e-6, 1 - 1e-6)
        cal12 = np.clip(calibrator.transform(raw12), 1e-6, 0.999)
        scale = np.log(1 - cal12) / np.log(1 - raw12)
        cum = 1 - np.power(np.clip(surv, 1e-12, 1), scale[:, None])
    return cum


# ----------------------------------------------------------------- metrics
def ece(y: np.ndarray, p: np.ndarray, bins: int = 10) -> float:
    order = np.argsort(p)
    chunks = np.array_split(order, bins)
    return float(sum(len(c) * abs(y[c].mean() - p[c].mean()) for c in chunks if len(c)) / len(y))


def confusion_at(y: np.ndarray, p: np.ndarray, threshold: float) -> dict:
    """Confusion matrix and derived rates when every row with p ≥ threshold is flagged."""
    f = p >= threshold
    tp, fp, fn, tn = int((f & (y == 1)).sum()), int((f & (y == 0)).sum()), int((~f & (y == 1)).sum()), int((~f & (y == 0)).sum())
    prec, rec = tp / (tp + fp) if tp + fp else 0.0, tp / (tp + fn) if tp + fn else 0.0
    return dict(threshold=round(float(threshold), 5), tp=tp, fp=fp, fn=fn, tn=tn, precision=round(prec, 4), recall=round(rec, 4), f1=round(2 * prec * rec / (prec + rec), 4) if prec + rec else 0.0,
                false_positive_rate=round(fp / (fp + tn), 4) if fp + tn else 0.0, flagged_share=round(float(f.mean()), 4))


def calibration_line(y: np.ndarray, p: np.ndarray) -> dict:
    """Logistic regression of outcomes on the log-odds of the PD. Perfect calibration: intercept 0, slope 1."""
    z = Platt._logit(np.asarray(p))
    lr = LogisticRegression(C=1e6, max_iter=1000).fit(z, y)
    return dict(slope=round(float(lr.coef_[0, 0]), 4), intercept=round(float(lr.intercept_[0]), 4), mean_pd=round(float(np.mean(p)), 5), observed_rate=round(float(np.mean(y)), 5),
                ratio=round(float(np.mean(p) / np.mean(y)), 3) if np.mean(y) else None)


def ks_stat(y: np.ndarray, p: np.ndarray) -> float:
    order = np.argsort(-p)
    ys = y[order]
    tpr = np.cumsum(ys) / max(ys.sum(), 1)
    fpr = np.cumsum(1 - ys) / max((1 - ys).sum(), 1)
    return float(np.max(np.abs(tpr - fpr)))


def calibration_curve(y: np.ndarray, p: np.ndarray, bins: int = 10) -> list[dict]:
    order = np.argsort(p)
    out = []
    for c in np.array_split(order, bins):
        if len(c):
            out.append(dict(mean_pred=round(float(p[c].mean()), 5), observed=round(float(y[c].mean()), 5), n=int(len(c))))
    return out


def cluster_bootstrap(groups: np.ndarray, y: np.ndarray, scores: dict[str, np.ndarray], n: int = 300, seed: int = 11) -> dict:
    rng = np.random.default_rng(seed)
    ug = np.unique(groups)
    idx_by = {g: np.where(groups == g)[0] for g in ug}
    res: dict[str, dict[str, list[float]]] = {k: {"auc": [], "ap": []} for k in scores}
    for _ in range(n):
        sample = rng.choice(ug, size=len(ug), replace=True)
        idx = np.concatenate([idx_by[g] for g in sample])
        yy = y[idx]
        if yy.sum() == 0 or yy.sum() == len(yy):
            continue
        for k, s in scores.items():
            res[k]["auc"].append(roc_auc_score(yy, s[idx]))
            res[k]["ap"].append(average_precision_score(yy, s[idx]))
    out = {}
    for k, d in res.items():
        out[k] = {m: [round(float(np.percentile(v, 2.5)), 4), round(float(np.percentile(v, 97.5)), 4)] for m, v in d.items() if v}
    if len(scores) >= 2 and "gbm_full" in scores and "gbm_financial" in scores:
        diffs = []
        rng = np.random.default_rng(seed + 1)
        for _ in range(n):
            sample = rng.choice(ug, size=len(ug), replace=True)
            idx = np.concatenate([idx_by[g] for g in sample])
            yy = y[idx]
            if 0 < yy.sum() < len(yy):
                diffs.append(roc_auc_score(yy, scores["gbm_full"][idx]) - roc_auc_score(yy, scores["gbm_financial"][idx]))
        out["delta_auc_network"] = dict(mean=round(float(np.mean(diffs)), 4), ci=[round(float(np.percentile(diffs, 2.5)), 4),
                                                                                    round(float(np.percentile(diffs, 97.5)), 4)])
    return out


def core_metrics(y: np.ndarray, p: np.ndarray) -> dict:
    return dict(auc=round(float(roc_auc_score(y, p)), 4), pr_auc=round(float(average_precision_score(y, p)), 4),
                brier=round(float(brier_score_loss(y, np.clip(p, 0, 1))), 5),
                log_loss=round(float(log_loss(y, np.clip(p, 1e-6, 1 - 1e-6))), 4), ece=round(ece(y, p), 5),
                ks=round(ks_stat(y, p), 4), mean_pred=round(float(p.mean()), 4), base_rate=round(float(y.mean()), 4))


def precision_at_k(df: pd.DataFrame, score: np.ndarray, y: np.ndarray, k: int = 20) -> dict:
    tmp = pd.DataFrame({"period": df.index.get_level_values(1), "s": score, "y": y})
    precs, recalls = [], []
    for _, sub in tmp.groupby("period"):
        top = sub.nlargest(k, "s")
        precs.append(top["y"].mean())
        if sub["y"].sum() > 0:
            recalls.append(top["y"].sum() / sub["y"].sum())
    return dict(k=k, precision=round(float(np.mean(precs)), 4), recall=round(float(np.mean(recalls)) if recalls else 0.0, 4))


def lead_times(panel: pd.DataFrame, score_col: str, threshold: float, periods: tuple[str, str]) -> dict:
    """Quarters between the first alert (score ≥ threshold, within 8q before default) and default."""
    out = []
    df = panel[panel["default_period"].notna()]
    for _gid, sub in df.groupby(level=0):
        d = sub["default_period"].iloc[0]
        if not (periods[0] < d <= shift_n(periods[1], 4)):
            continue
        before = sub[(sub.index.get_level_values(1) < d)]
        before = before[before["quarters_to_default"] <= 8]
        if before.empty:
            continue
        hits = before[before[score_col] >= threshold]
        out.append(float(hits["quarters_to_default"].max()) if len(hits) else 0.0)
    arr = np.array(out)
    return dict(defaults=int(len(arr)), detected=int((arr > 0).sum()), detected_share=round(float((arr > 0).mean()), 4) if len(arr) else 0.0,
                median_lead_quarters=float(np.median(arr[arr > 0])) if (arr > 0).any() else 0.0,
                mean_lead_quarters=round(float(arr[arr > 0].mean()), 2) if (arr > 0).any() else 0.0)


def shift_n(p: str, k: int) -> str:
    n = int(p[:4]) * 4 + int(p[-1]) - 1 + k
    return f"{n // 4}Q{n % 4 + 1}"


def psi(a: np.ndarray, b: np.ndarray, bins: int = 10) -> float:
    edges = np.unique(np.quantile(a, np.linspace(0, 1, bins + 1)))
    if len(edges) < 3:
        return 0.0
    pa = np.histogram(a, edges)[0] / len(a) + 1e-6
    pb = np.histogram(np.clip(b, edges[0], edges[-1]), edges)[0] / len(b) + 1e-6
    return float(np.sum((pa - pb) * np.log(pa / pb)))


# ----------------------------------------------------------------- training orchestration
@dataclass
class TrainedModels:
    production: dict
    evaluation: dict
    scores: pd.DataFrame  # index (group, period): pd_12m, pd_term (list), drivers
    eval_scores: pd.DataFrame  # pd_12m from the out-of-time evaluation model (trained to 2022Q4), used by the alert backtest


STATEMENT_FEATURES = ["lev_adj", "icr", "margin", "rev_growth_yoy", "lev_change_4q", "cash_icr", "ebitda_growth_yoy", "log_revenue",
                      "lev_rep", "icr_rep", "dso", "dso_change_4q", "ar_minus_rev_growth", "addback_share", "addback_change_4q",
                      "ocf_conversion", "pik_share", "capex_change_4q", "equity_ratio", "cash_bridge_gap", "headroom_min", "headroom_reported"]


def _fit_hazard(tr: pd.DataFrame, va: pd.DataFrame, seed: int):
    hf = FULL_FEATURES + ["horizon"]
    htr = expand_hazard(tr, shift_n(TRAIN[1], 4))
    hva = expand_hazard(va, shift_n(VAL[1], 4))
    hz = fit_gbm(htr[hf], htr["target"].to_numpy(), hva[hf], hva["target"].to_numpy(), seed=seed)
    cal = Platt().fit(hazard_term(hz, va[FULL_FEATURES])[:, 3], va["default_in_4q"].to_numpy())
    return hz, cal, htr


def segment_performance(te: pd.DataFrame, y: np.ndarray, p: np.ndarray, min_pos: int = 5) -> dict:
    from ..ingest.taxonomy import SECTORS
    masks = {"Direct borrowers (packages)": (te["bank_direct"] == 1).to_numpy(),
             "Look-through only (fund-reported data)": (te["bank_direct"] != 1).to_numpy(),
             "Sponsor-backed": (te["sponsored"] == 1).to_numpy(), "No sponsor": (te["sponsored"] != 1).to_numpy()}
    for sec in sorted(te["sector"].dropna().unique()):
        masks[f"Sector: {SECTORS.get(sec, sec)}"] = (te["sector"] == sec).to_numpy()
    out = {}
    for name, m in masks.items():
        pos = int(y[m].sum())
        if pos >= min_pos and pos < m.sum():
            out[name] = dict(rows=int(m.sum()), positives=pos, auc=round(float(roc_auc_score(y[m], p[m])), 4),
                             pr_auc=round(float(average_precision_score(y[m], p[m])), 4), mean_pd=round(float(p[m].mean()), 4),
                             observed=round(float(y[m].mean()), 4))
        else:
            out[name] = dict(rows=int(m.sum()), positives=pos, note=f"fewer than {min_pos} positives: not evaluated")
    return out


def train_and_evaluate(panel: pd.DataFrame, as_of: str, artifact_dir: Path, seed: int = 7,
                       naive_panel: pd.DataFrame | None = None) -> TrainedModels:
    """Train and evaluate on the knowledge frame (``panel``). If ``naive_panel`` (the effective panel, which
    assumes a quarter's package is known at quarter end) is given, the champion is re-fitted on it with the
    same splits to measure how much the reporting-lag look-ahead would have flattered the results."""
    df = model_frame(panel)
    tr, va, te = df[_in(df, TRAIN)], df[_in(df, VAL)], df[_in(df, TEST)]
    ytr, yva, yte = (x["default_in_4q"].to_numpy() for x in (tr, va, te))
    results: dict = {}
    test_scores: dict[str, np.ndarray] = {}

    # --- rule baselines
    grade = te["internal_grade"].astype(float)
    mask = grade.notna().to_numpy()
    results["internal_grade_rule"] = dict(core_metrics(yte[mask], grade.to_numpy()[mask] / 10.0), coverage=round(float(mask.mean()), 3),
                                          note="Bank internal grade (annual review); bank-direct obligors only; not a probability")
    breach = ((te["breaches_4q"] > 0) | (te["headroom_min"] < 0)).astype(float).to_numpy()
    results["covenant_rule"] = dict(auc=round(float(roc_auc_score(yte, breach + 1e-3 * np.nan_to_num(-te["headroom_min"].to_numpy(), nan=0))), 4),
                                    flagged_share=round(float(breach.mean()), 4),
                                    precision=round(float(yte[breach == 1].mean()) if breach.sum() else 0.0, 4),
                                    recall=round(float(yte[breach == 1].sum() / max(yte.sum(), 1)), 4),
                                    note="Alert when a covenant breach occurred in the last 4 quarters or headroom < 0")

    def fit_eval(name: str, model_fn, feats: list[str], calibrate: bool = True) -> np.ndarray:
        m = model_fn(feats)
        raw_va = m.predict_proba(va[feats])[:, 1]
        raw_te = m.predict_proba(te[feats])[:, 1]
        cal = Platt().fit(raw_va, yva) if calibrate else None
        p_te = cal.transform(raw_te) if cal else raw_te
        results[name] = dict(core_metrics(yte, p_te), features=len(feats), uncalibrated=core_metrics(yte, raw_te),
                             val=core_metrics(yva, cal.transform(raw_va) if cal else raw_va))
        test_scores[name] = p_te
        return p_te

    fit_eval("lr_ratio_scorecard", lambda f: _lr_pipeline(f).fit(tr[f], ytr), RATIO_FEATURES)
    fit_eval("lr_full", lambda f: _lr_pipeline(f, C=0.1).fit(tr[f], ytr), FULL_FEATURES)
    fit_eval("random_forest", lambda f: _rf_pipeline(f, seed).fit(tr[f], ytr), FULL_FEATURES)
    fit_eval("mlp_full", lambda f: _mlp_pipeline(f, seed).fit(tr[f], ytr), FULL_FEATURES)
    gbm_fin = fit_gbm(tr[FINANCIAL_FEATURES], ytr, va[FINANCIAL_FEATURES], yva, seed=seed)
    fit_eval("gbm_financial", lambda f: gbm_fin, FINANCIAL_FEATURES)
    gbm_full = fit_gbm(tr[FULL_FEATURES], ytr, va[FULL_FEATURES], yva, seed=seed)
    fit_eval("gbm_full", lambda f: gbm_full, FULL_FEATURES)
    results["gbm_financial"]["best_iteration"] = int(gbm_fin.best_iteration_ or 0)
    results["gbm_full"]["best_iteration"] = int(gbm_full.best_iteration_ or 0)

    # --- hazard champion
    hf = FULL_FEATURES + ["horizon"]
    htr = expand_hazard(tr, shift_n(TRAIN[1], 4))
    hva = expand_hazard(va, shift_n(VAL[1], 4))
    hz = fit_gbm(htr[hf], htr["target"].to_numpy(), hva[hf], hva["target"].to_numpy(), seed=seed)
    raw_va12 = hazard_term(hz, va[FULL_FEATURES])[:, 3]
    hcal = Platt().fit(raw_va12, yva)
    term_te = hazard_term(hz, te[FULL_FEATURES], hcal)
    p_hz = term_te[:, 3]
    results["hazard_gbm_full"] = dict(core_metrics(yte, p_hz), features=len(hf), best_iteration=int(hz.best_iteration_ or 0),
                                      uncalibrated=core_metrics(yte, hazard_term(hz, te[FULL_FEATURES])[:, 3]),
                                      val=core_metrics(yva, hcal.transform(raw_va12)), hazard_rows_train=int(len(htr)))
    test_scores["hazard_gbm_full"] = p_hz
    # horizon-specific discrimination of the term structure
    horizon_auc = {}
    qtd = te["quarters_to_default"].to_numpy(dtype=float)
    asof_n = int(as_of[:4]) * 4 + int(as_of[-1])
    t_n = np.array([int(x[:4]) * 4 + int(x[-1]) for x in te.index.get_level_values(1)])
    for h in (1, 2, 4, 8):
        obs = (t_n + h) <= asof_n
        yh = ((qtd >= 1) & (qtd <= h)).astype(float)[obs]
        if 0 < yh.sum() < len(yh):
            horizon_auc[f"{h}q"] = dict(auc=round(float(roc_auc_score(yh, term_te[obs, h - 1])), 4),
                                        observed_rate=round(float(yh.mean()), 4), mean_pd=round(float(term_te[obs, h - 1].mean()), 4))
    results["hazard_gbm_full"]["term_structure_auc"] = horizon_auc
    # robustness: validation outcome windows overlap the first test quarters; re-score a gapped test window
    gap = (te.index.get_level_values(1) >= "2024Q4")
    if 0 < yte[gap].sum() < gap.sum():
        results["hazard_gbm_full"]["gapped_test_2024Q4_on"] = core_metrics(yte[gap], p_hz[gap])
        results["gbm_financial"]["gapped_test_2024Q4_on"] = core_metrics(yte[gap], test_scores["gbm_financial"][gap])
        results["lr_ratio_scorecard"]["gapped_test_2024Q4_on"] = core_metrics(yte[gap], test_scores["lr_ratio_scorecard"][gap])

    # --- operational metrics, stability, uncertainty
    ops = {}
    for name, s in test_scores.items():
        ops[name] = dict(precision_at_k=precision_at_k(te, s, yte, 20), precision_at_k10=precision_at_k(te, s, yte, 10))
    per_q = {}
    for p, sub in pd.DataFrame({"p": te.index.get_level_values(1), "y": yte, "s": p_hz}).groupby("p"):
        if 0 < sub["y"].sum() < len(sub):
            per_q[p] = dict(auc=round(float(roc_auc_score(sub["y"], sub["s"])), 4), defaults_next_4q=int(sub["y"].sum()), n=int(len(sub)),
                            mean_pd=round(float(sub["s"].mean()), 5), observed_rate=round(float(sub["y"].mean()), 5))
    ops["confusion"] = {f"pd_ge_{int(t * 100)}pct": confusion_at(yte, p_hz, t) for t in (0.05, 0.10, 0.20)}
    ops["confusion"]["top_decile"] = confusion_at(yte, p_hz, float(np.quantile(p_hz, 0.9)))
    ops["threshold_note"] = "Cut-offs are review thresholds chosen for this product, not regulatory standards."
    ops["alert_burden"] = {f"pd_ge_{int(t * 100)}pct": alert_burden(te, p_hz, yte, t) for t in (0.05, 0.10, 0.20)}
    # where do network features matter? rows with any network/reconciliation evidence
    net_mask = ((te["customer_distress"].fillna(0) > 0) | (te["unexplained_secured_parties"].fillna(0) > 0)
                | (te["unreported_claims_ratio"].fillna(0) > 0) | (te["sponsor_defaults_8q"].fillna(0) > 0)).to_numpy()
    conditional = dict(rows=int(net_mask.sum()), positives=int(yte[net_mask].sum()))
    if 0 < yte[net_mask].sum() < net_mask.sum():
        for name in ("gbm_financial", "gbm_full", "hazard_gbm_full"):
            s = test_scores[name][net_mask]
            conditional[name] = dict(auc=round(float(roc_auc_score(yte[net_mask], s)), 4),
                                     pr_auc=round(float(average_precision_score(yte[net_mask], s)), 4),
                                     brier=round(float(brier_score_loss(yte[net_mask], s)), 5))
    results["network_evidence_subset"] = conditional
    segments = segment_performance(te, yte, p_hz)
    # data-quality sensitivity: a quarter of test rows lose their borrower-package features (late or missing packages)
    rng = np.random.default_rng(seed + 5)
    te_deg = te.copy()
    drop = rng.random(len(te_deg)) < 0.25
    te_deg.loc[drop, STATEMENT_FEATURES] = np.nan
    p_deg = hazard_term(hz, te_deg[FULL_FEATURES], hcal)[:, 3]
    dq_sensitivity = dict(description="25% of test rows with borrower-package features removed (random), champion re-scored",
                          rows_degraded=int(drop.sum()), baseline=core_metrics(yte, p_hz), degraded=core_metrics(yte, p_deg))
    lookahead = None
    if naive_panel is not None:
        ndf = model_frame(naive_panel)
        ntr, nva, nte = ndf[_in(ndf, TRAIN)], ndf[_in(ndf, VAL)], ndf[_in(ndf, TEST)]
        nhz, ncal, _ = _fit_hazard(ntr, nva, seed)
        nyte = nte["default_in_4q"].to_numpy()
        np_te = hazard_term(nhz, nte[FULL_FEATURES], ncal)[:, 3]
        lookahead = dict(
            description=("Same champion, same splits, but features built as if each quarter's borrower package and fund report "
                         "were known at quarter end (the v0.1 design). The difference is the look-ahead from reporting lags."),
            knowledge_frame=dict(core_metrics(yte, p_hz), rows=int(len(te)), positives=int(yte.sum())),
            contemporaneous=dict(core_metrics(nyte, np_te), rows=int(len(nte)), positives=int(nyte.sum())))
    ci = cluster_bootstrap(te.index.get_level_values(0).to_numpy(), yte, test_scores)
    calib = dict(hazard_gbm_full=calibration_curve(yte, p_hz), lr_ratio_scorecard=calibration_curve(yte, test_scores["lr_ratio_scorecard"]))
    raw_tr12 = hazard_term(hz, tr[FULL_FEATURES], hcal)[:, 3]
    latest = df[df.index.get_level_values(1) == as_of]
    drift = []
    for f in FULL_FEATURES:
        a, b = tr[f].dropna().to_numpy(), latest[f].dropna().to_numpy()
        if len(a) > 50 and len(b) > 20:
            drift.append(dict(feature=f, label=FEATURE_LABELS.get(f, f), psi=round(psi(a, b), 4), missing_train=round(float(tr[f].isna().mean()), 4), missing_latest=round(float(latest[f].isna().mean()), 4)))
    drift.sort(key=lambda d: -d["psi"])
    stability = dict(psi_train_vs_test=round(psi(raw_tr12, p_hz), 4), auc_by_quarter=per_q, feature_drift=drift[:15],
                     feature_drift_note="Population stability index, training quarters against the latest quarter. Macro series take one value per quarter, so a high PSI there is expected.")
    calibration_summary = {n: calibration_line(yte, s) for n, s in test_scores.items()}
    importance = sorted(((f, float(g)) for f, g in zip(hf, hz.booster_.feature_importance("gain"), strict=True)), key=lambda x: -x[1])
    tot = sum(g for _, g in importance) or 1.0
    importance = [dict(feature=f, label=FEATURE_LABELS.get(f, f), gain_share=round(g / tot, 4)) for f, g in importance[:20]]

    # --- production refit (train+val+test-era data through 2024Q4, calibrate on 2025Q1-Q3)
    ptr, pcal = df[_in(df, PROD_TRAIN)], df[_in(df, PROD_CAL)]
    hptr = expand_hazard(ptr, shift_n(PROD_TRAIN[1], 4))
    n_iter = max(50, int((hz.best_iteration_ or 300) * len(hptr) / max(len(htr), 1)))
    prod = fit_gbm(hptr[hf], hptr["target"].to_numpy(), n_estimators=n_iter, seed=seed)
    pcal_raw = hazard_term(prod, pcal[FULL_FEATURES])[:, 3]
    prod_cal = Platt().fit(pcal_raw, pcal["default_in_4q"].to_numpy())
    term_all = hazard_term(prod, df[FULL_FEATURES], prod_cal)
    contrib = _contributions(prod, df[FULL_FEATURES])

    # lead time on test-era defaults using the evaluation (out-of-time) hazard model
    df_eval = df.copy()
    df_eval["pd_eval"] = hazard_term(hz, df[FULL_FEATURES], hcal)[:, 3]
    panel2 = panel.join(df_eval[["pd_eval"]], how="left")
    panel2["breach_signal"] = ((panel2.get("breaches_4q", 0) > 0) | (panel2.get("headroom_min", 1) < 0)).astype(float)
    panel2["grade_signal"] = (panel2["internal_grade"] >= 8).astype(float)
    lead = dict(
        hazard_pd_ge_5pct=lead_times(panel2, "pd_eval", 0.05, ("2024Q1", "2025Q3")),
        hazard_pd_ge_10pct=lead_times(panel2, "pd_eval", 0.10, ("2024Q1", "2025Q3")),
        covenant_breach_rule=lead_times(panel2, "breach_signal", 0.5, ("2024Q1", "2025Q3")),
        internal_grade_8plus=lead_times(panel2, "grade_signal", 0.5, ("2024Q1", "2025Q3")),
    )

    data_hash = hashlib.sha256(pd.util.hash_pandas_object(df[FULL_FEATURES + ["default_in_4q"]].round(6), index=True).values.tobytes()).hexdigest()
    version = f"hazard-gbm-{data_hash[:10]}"
    artifact_dir.mkdir(parents=True, exist_ok=True)
    artifact = artifact_dir / f"{version}.joblib"
    joblib.dump(dict(model=prod, calibrator=prod_cal, features=FULL_FEATURES, horizons=HORIZONS, version=version), artifact)

    evaluation = dict(
        splits=dict(train=TRAIN, validation=VAL, test=TEST, production_train=PROD_TRAIN, production_calibration=PROD_CAL),
        sizes=dict(train=int(len(tr)), validation=int(len(va)), test=int(len(te)), train_defaults=int(ytr.sum()),
                   validation_defaults=int(yva.sum()), test_positive_rows=int(yte.sum()),
                   test_defaulting_groups=int(te[te["default_in_4q"] == 1].index.get_level_values(0).nunique())),
        models=results, operational=ops, bootstrap_ci=ci, calibration=calib, calibration_summary=calibration_summary, stability=stability,
        default_definition="First quarter with a payment default, distressed exchange or insolvency event recorded for the group",
        prediction_horizon="12 months (four quarters) after the decision date",
        importance=importance, lead_time=lead, champion="hazard_gbm_full", version=version, data_hash=data_hash,
        production=dict(n_estimators=n_iter, train_rows=int(len(hptr))), segments=segments,
        data_quality_sensitivity=dq_sensitivity, lookahead_sensitivity=lookahead,
        information_design=("Each decision row uses information received by its decision date (quarter end for history; the "
                            "knowledge date for the current quarter): borrower packages and fund reports via an as-of join on "
                            "recorded time, loan-system balances, events, registry filings and market rates in real time, GDP "
                            "one quarter lagged. Known residual look-ahead: the trade-dependency snapshot (2026) is applied to history."),
    )
    scores = pd.DataFrame(index=df.index)
    scores["pd_12m"] = term_all[:, 3]
    scores["pd_term"] = [list(map(lambda v: round(float(v), 6), r)) for r in term_all]
    scores["drivers"] = contrib
    return TrainedModels(production=dict(version=version, artifact=str(artifact), n_estimators=n_iter), evaluation=evaluation, scores=scores,
                         eval_scores=df_eval[["pd_eval"]].rename(columns=dict(pd_eval="pd_12m")))


def _contributions(model, X: pd.DataFrame, top: int = 8) -> list[list[dict]]:
    Xk = X.copy()
    Xk["horizon"] = 4.0
    contrib = model.booster_.predict(Xk, pred_contrib=True)
    feats = list(Xk.columns)
    out = []
    vals = Xk.to_numpy()
    for i in range(len(Xk)):
        row = contrib[i, :-1]
        order = np.argsort(-np.abs(row))
        items = []
        for j in order:
            f = feats[j]
            if f == "horizon":
                continue
            v = vals[i, j]
            items.append(dict(feature=f, label=FEATURE_LABELS.get(f, f), value=None if (isinstance(v, float) and math.isnan(v)) else round(float(v), 4),
                              contribution=round(float(row[j]), 4)))
            if len(items) >= top:
                break
        out.append(items)
    return out


def load_production(artifact: str) -> dict:
    return joblib.load(artifact)


def score_frame(prod: dict, X: pd.DataFrame) -> np.ndarray:
    """Term structure for arbitrary (e.g. stressed) feature rows with the production model."""
    return hazard_term(prod["model"], X[prod["features"]], prod["calibrator"])


def evaluation_json(ev: dict) -> str:
    return json.dumps(ev, indent=2, default=float)
