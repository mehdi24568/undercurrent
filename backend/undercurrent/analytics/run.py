"""Analytics orchestration: panel → models → anomaly → exposures → signals → persisted outputs."""

from __future__ import annotations

import hashlib
import json
import logging
import time
from pathlib import Path

import numpy as np
import pandas as pd
from sqlalchemy import delete, insert, select

from .. import db
from ..config import Settings
from ..entities.resolution import evaluate as er_evaluate
from . import anomaly as anom
from .backtest import alert_backtest
from .book import load_book, shift_period
from .exposure import ExposureCache, connected_groups
from .metrics import compute_panel, knowledge_frame
from .models import FULL_FEATURES, TEST, train_and_evaluate
from .network import build_graph, layout
from .portfolio import simulate
from .signals import build_signals
from .stress import BUILTIN_SCENARIOS, normalise

log = logging.getLogger("undercurrent.analytics")


def _clean(obj):
    """JSON-safe conversion (numpy types, NaN → None)."""
    if isinstance(obj, dict):
        return {str(k): _clean(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_clean(v) for v in obj]
    if isinstance(obj, (np.floating, float)):
        f = float(obj)
        return None if (np.isnan(f) or np.isinf(f)) else f
    if isinstance(obj, (np.integer,)):
        return int(obj)
    if isinstance(obj, (np.bool_,)):
        return bool(obj)
    return obj


def evaluate_entity_resolution(session, truth_path: Path) -> dict:
    if not truth_path.exists():
        return {}
    truth = pd.read_csv(truth_path, dtype=str, keep_default_na=False).to_dict("records")
    ents = {e.id: e.ref for e in session.execute(select(db.Entity.id, db.Entity.ref)).all()}
    from ..entities.resolution import Resolution
    res = {}
    for a in session.execute(select(db.Alias)).scalars():
        src = "fund" if a.source_type.startswith("fund:") else a.source_type
        # analyst decisions are not the matcher's work: a decided name counts as "sent to review" with its original top candidate
        decided = a.status in ("pending", "confirmed", "rejected")
        status = "review" if decided else a.status
        ref = (a.candidates[0]["ref"] if a.candidates else None) if decided else ents.get(a.entity_id)
        res[(a.source_type, a.raw_name)] = Resolution(a.raw_name, ref, a.confidence, status, a.method, [])
        res.setdefault((src, a.raw_name), res[(a.source_type, a.raw_name)])
    overall = er_evaluate(res, truth)
    by_source = {}
    for src in sorted({t["source"].split(":")[0] for t in truth}):
        sub = [t for t in truth if t["source"].split(":")[0] == src]
        by_source[src] = er_evaluate(res, sub)
    return dict(overall=overall, by_source=by_source)


def run_analytics(settings: Settings, er_meta: dict | None = None) -> dict:
    t0 = time.time()
    rep: dict = {}
    with db.get_engine().connect() as conn:
        book = load_book(conn)
    effective, recon = compute_panel(book)
    panel = knowledge_frame(book, effective)  # what the bank knew at each decision date
    rep["panel_rows"] = int(len(panel))
    rep["knowledge_date"] = book.knowledge_date
    tm = train_and_evaluate(panel, book.as_of, settings.artifact_dir, seed=settings.seed % 10_000, naive_panel=effective)
    ev = tm.evaluation
    # anomaly detection describes each package itself, so it runs on the effective (package-period) panel
    an_scores, an_meta = anom.fit_score(effective)
    truth_hl = settings.truth_dir / "hidden_leverage.csv"
    group_of_ref = {}
    for _eid, e in book.entities.iterrows():
        if pd.notna(e["group_id"]):
            group_of_ref[e["ref"]] = int(e["group_id"])
    an_eval = anom.evaluate(an_scores, effective, pd.read_csv(truth_hl, dtype=str, keep_default_na=False), group_of_ref) if truth_hl.exists() else {}
    cache = ExposureCache(book)
    exp = cache.at(book.as_of)[1]
    cg = connected_groups(book, exp)
    scores = tm.scores
    recent = [shift_period(book.as_of, -k) for k in range(7, -1, -1)]
    signals = []
    for p in recent:
        lines_p, exp_p = cache.at(p)
        prior = cache.at(shift_period(p, -4))[1] if shift_period(p, -4) in book.periods else None
        cg_p = connected_groups(book, exp_p) if p == book.as_of else []
        signals += build_signals(book, panel, scores, an_scores, recon, exp_p, cg_p, p, tm.production["version"], lines=lines_p, prior=prior)
    # first period of each signal's current uninterrupted run (for "new this quarter" in the intelligence feed)
    fired = {(s["group_id"], s["code"], s["period"]) for s in signals}
    for s in signals:
        start = s["period"]
        while (s["group_id"], s["code"], shift_period(start, -1)) in fired:
            start = shift_period(start, -1)
        s["first_seen"] = start
    hidden = {}
    if truth_hl.exists():
        for r in pd.read_csv(truth_hl, dtype=str, keep_default_na=False).to_dict("records"):
            g = group_of_ref.get(r["top_ref"])
            if g is not None and r.get("effective") == "Y":
                hidden[g] = r["hidden_start"]
    test_periods = [p for p in book.periods if TEST[0] <= p <= TEST[1]]
    backtest = alert_backtest(book, panel, tm.eval_scores, an_scores, recon, test_periods, "evaluation-model", hidden_truth=hidden, cache=cache)
    pd_asof = scores.xs(book.as_of, level=1)["pd_12m"] if book.as_of in scores.index.get_level_values(1) else pd.Series(dtype=float)
    mc = simulate(book, exp, pd_asof, n_sims=20000)
    G = build_graph(book, exp, pd_asof)
    pos = layout(G, seed=7)
    settings.artifact_dir.mkdir(parents=True, exist_ok=True)

    # --------------------------------------------------------------- persist
    panel_path = settings.artifact_dir / "panel.pkl"
    panel.to_pickle(panel_path)
    panel_sha = hashlib.sha256(panel_path.read_bytes()).hexdigest()
    eff_path = settings.artifact_dir / "panel_effective.pkl"
    effective.to_pickle(eff_path)
    eff_sha = hashlib.sha256(eff_path.read_bytes()).hexdigest()
    recon_out = {f"{g}|{p}": v for (g, p), v in recon.items() if p in recent}
    (settings.artifact_dir / "reconciliation.json").write_text(json.dumps(_clean(recon_out)), encoding="utf-8")
    (settings.artifact_dir / "layout.json").write_text(json.dumps(pos), encoding="utf-8")
    # PDs of the frozen evaluation model over the test window and after: what a model that had seen nothing later would have said
    frozen = tm.eval_scores["pd_12m"]
    frozen = frozen[frozen.index.get_level_values(1) >= TEST[0]]
    (settings.artifact_dir / "eval_scores.json").write_text(json.dumps(dict(model_version=tm.production["version"], trained_to=ev["splits"]["train"][1], calibrated_on=list(ev["splits"]["validation"]), valid_from=TEST[0],
                                                                            scores={f"{g}|{p}": round(float(v), 6) for (g, p), v in frozen.items()})), encoding="utf-8")
    if er_meta is None and (settings.artifact_dir / "evaluation.json").exists():
        er_meta = json.loads((settings.artifact_dir / "evaluation.json").read_text(encoding="utf-8")).get("entity_resolution") or None
    full_eval = dict(pd_model=ev, anomaly=dict(meta=an_meta, evaluation=an_eval), entity_resolution=er_meta or {},
                     portfolio_baseline=mc, alert_backtest=backtest, generated_at=db.utcnow().isoformat(), as_of=book.as_of)
    (settings.artifact_dir / "evaluation.json").write_text(json.dumps(_clean(full_eval), indent=2), encoding="utf-8")

    with db.session_scope() as s:
        for m in (db.Score, db.Signal, db.ModelRun):
            s.execute(delete(m))
        rows = []
        an = an_scores
        for i, (key, r) in enumerate(scores.iterrows()):
            gid, p = key
            keep_drivers = p in recent
            a = an.loc[key] if key in an.index else None
            rows.append(dict(id=i + 1, group_id=int(gid), period=p, model_version=tm.production["version"], pd_12m=float(r["pd_12m"]),
                             pd_term=r["pd_term"], drivers=_clean(r["drivers"]) if keep_drivers else [],
                             anomaly_score=float(a["anomaly_score"]) if a is not None else None,
                             anomaly_drivers=_clean(a["anomaly_drivers"]) if (a is not None and keep_drivers) else []))
        for i in range(0, len(rows), 4000):
            s.execute(insert(db.Score), rows[i:i + 4000])
        sig_rows = [dict(id=i + 1, **_clean(x)) for i, x in enumerate(signals)]
        for i in range(0, len(sig_rows), 4000):
            s.execute(insert(db.Signal), sig_rows[i:i + 4000])
        champ = ev["models"]["hazard_gbm_full"]
        s.add(db.ModelRun(name="pd_hazard_gbm", version=tm.production["version"], role="champion",
                          params=dict(features=FULL_FEATURES, horizons=8, **tm.production), metrics=_clean(champ),
                          artifact=tm.production["artifact"], data_hash=ev["data_hash"]))
        for name, m in ev["models"].items():
            if name in ("hazard_gbm_full", "network_evidence_subset"):
                continue
            s.add(db.ModelRun(name=name, version=tm.production["version"], role="challenger" if "rule" not in name else "baseline",
                              params={}, metrics=_clean(m), artifact="", data_hash=ev["data_hash"]))
        s.add(db.ModelRun(name="anomaly_isolation_forest", version="iforest-1", role="champion", params=_clean(an_meta),
                          metrics=_clean(an_eval), artifact="", data_hash=ev["data_hash"]))
        if er_meta:
            s.add(db.ModelRun(name="entity_resolution_lr", version="er-1", role="champion", params=_clean(er_meta.get("params", {})),
                              metrics=_clean(er_meta.get("evaluation", {})), artifact="", data_hash=""))
        for k, v in dict(model_version=tm.production["version"], model_artifact=tm.production["artifact"], panel_sha256=panel_sha,
                         panel_effective_sha256=eff_sha, analytics_at=db.utcnow().isoformat()).items():
            s.merge(db.SchemaInfo(key=k, value=str(v)))
        # built-in definitions follow the code; user scenarios and every stored run are kept
        existing = {x.key: x for x in s.execute(select(db.Scenario)).scalars()}
        for sc in BUILTIN_SCENARIOS:
            if sc["key"] in existing:
                e = existing[sc["key"]]
                e.name, e.description, e.params = sc["name"], sc["description"], sc["params"]
            else:
                s.add(db.Scenario(key=sc["key"], name=sc["name"], description=sc["description"], params=sc["params"], builtin=True))
        s.flush()
        base = s.execute(select(db.Scenario).where(db.Scenario.key == "baseline")).scalar_one()
        db.sync_sequences(s)
        s.add(db.ScenarioRun(scenario_id=base.id, run_by="system", results=_clean(dict(portfolio=mc)), config=_clean(normalise(base.params)), data_hash=ev["data_hash"]))
    rep.update(dict(seconds=round(time.time() - t0, 1), signals=len(signals), model_version=tm.production["version"],
                    test_auc=ev["models"]["hazard_gbm_full"]["auc"], exposures=int(len(exp)),
                    connected_groups_large=sum(1 for g in cg if g["pct_tier1"] >= 0.10)))
    return rep
