"""Optional real-data sanity check: the modelling recipe on a public corporate-bankruptcy dataset.

Dataset: "Polish companies bankruptcy data" (Tomczak, 2016), UCI Machine Learning Repository,
DOI 10.24432/C5F600. 64 financial ratios per firm-year; label = bankruptcy within the forecasting
horizon. Downloaded on demand into data/external/ (git-ignored); not redistributed with this repo.

This does NOT validate Undercurrent's PD model (different features, country, era, no time index).
It shows that the same kinds of estimator (regularised logistic regression and gradient boosting, judged with
metrics that respect rare events) behave sensibly on real financial-ratio data.

Usage:  python scripts/benchmark_public.py [--horizon 1]
"""

from __future__ import annotations

import argparse
import io
import json
import sys
import urllib.request
import zipfile
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.io import arff
from sklearn.impute import SimpleImputer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import average_precision_score, brier_score_loss, roc_auc_score
from sklearn.model_selection import StratifiedKFold
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import QuantileTransformer

URL = "https://archive.ics.uci.edu/static/public/365/polish+companies+bankruptcy+data.zip"
ROOT = Path(__file__).resolve().parents[1]
CACHE = ROOT / "data" / "external" / "polish_bankruptcy"


def fetch() -> Path:
    CACHE.mkdir(parents=True, exist_ok=True)
    if any(CACHE.glob("*year.arff")):
        return CACHE
    print(f"Downloading {URL} …", file=sys.stderr)
    req = urllib.request.Request(URL, headers={"User-Agent": "undercurrent-benchmark/0.1"})
    with urllib.request.urlopen(req, timeout=60) as r:  # noqa: S310 - fixed https URL
        data = r.read()
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for name in z.namelist():
            base = Path(name).name
            if base.endswith(".arff"):
                (CACHE / base).write_bytes(z.read(name))
    return CACHE


def load(horizon: int) -> tuple[pd.DataFrame, np.ndarray]:
    path = fetch() / f"{horizon}year.arff"
    raw, _ = arff.loadarff(path)
    df = pd.DataFrame(raw)
    y = df.pop("class").astype(str).str.strip("b'").astype(int).to_numpy()
    X = df.apply(pd.to_numeric, errors="coerce").replace([np.inf, -np.inf], np.nan)
    return X, y


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--horizon", type=int, default=1, choices=[1, 2, 3, 4, 5])
    args = ap.parse_args()
    import lightgbm as lgb

    X, y = load(args.horizon)
    skf = StratifiedKFold(n_splits=5, shuffle=True, random_state=7)
    out = {"lr": np.zeros(len(y)), "gbm": np.zeros(len(y))}
    for tr, te in skf.split(X, y):
        lr = make_pipeline(SimpleImputer(strategy="median", add_indicator=True), QuantileTransformer(output_distribution="normal", n_quantiles=200),
                           LogisticRegression(C=0.3, max_iter=3000))
        lr.fit(X.iloc[tr], y[tr])
        out["lr"][te] = lr.predict_proba(X.iloc[te])[:, 1]
        gbm = lgb.LGBMClassifier(n_estimators=400, learning_rate=0.03, num_leaves=15, min_child_samples=30, subsample=0.8, subsample_freq=1,
                                 colsample_bytree=0.8, verbose=-1, random_state=7)
        gbm.fit(X.iloc[tr], y[tr])
        out["gbm"][te] = gbm.predict_proba(X.iloc[te])[:, 1]
    res = {"dataset": "UCI Polish companies bankruptcy (DOI 10.24432/C5F600)", "horizon_years": args.horizon, "rows": len(y),
           "positives": int(y.sum()), "base_rate": round(float(y.mean()), 4), "cv": "5-fold stratified, out-of-fold predictions"}
    for k, p in out.items():
        res[k] = {"auc": round(float(roc_auc_score(y, p)), 4), "pr_auc": round(float(average_precision_score(y, p)), 4),
                  "brier": round(float(brier_score_loss(y, p)), 5)}
    print(json.dumps(res, indent=2))
    (ROOT / "artifacts").mkdir(exist_ok=True)
    (ROOT / "artifacts" / f"benchmark_polish_{args.horizon}y.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
