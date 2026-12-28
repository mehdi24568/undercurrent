"""End-to-end bootstrap: synthetic data → ingestion → analytics → demo users. Idempotent (rebuilds)."""

from __future__ import annotations

import json
import logging
import time

from sqlalchemy import select

from . import db
from .config import Settings
from .entities.resolution import FEATURES, EntityResolver, build_training_pairs, hard_benchmark
from .ingest.pipeline import Ingestor
from .security import hash_password
from .synth.world import generate

log = logging.getLogger("undercurrent.bootstrap")

DEMO_USERS = [
    dict(username="analyst", display_name="Rowan Ellery", role="analyst", title="Credit Portfolio Analyst"),
    dict(username="officer", display_name="Jun Okafor", role="credit_officer", title="Senior Credit Officer"),
    dict(username="admin", display_name="Platform Admin", role="admin", title="Administrator"),
    dict(username="viewer", display_name="Audit Viewer", role="viewer", title="Internal Audit (read-only)"),
]
TIER1_CAPITAL_USD_M = 3000.0  # synthetic demo lender
ER_BENCHMARK_SEED = 90210  # reported benchmark; thresholds were chosen on seeds 77001-77003


def _duplicates(settings: Settings) -> dict:
    import pandas as pd

    from .analytics.book import load_book
    from .services.resolution import evaluate_duplicates
    path = settings.truth_dir / "duplicates_truth.csv"
    if not path.exists():
        return {}
    with db.get_engine().connect() as conn:
        return evaluate_duplicates(load_book(conn), pd.read_csv(path, dtype=str, keep_default_na=False).to_dict("records"))


def seed_users(settings: Settings, demo_password: str | None = None) -> None:
    with db.session_scope() as s:
        existing = {u.username for u in s.execute(select(db.User)).scalars()}
        for u in DEMO_USERS:
            if u["username"] in existing:
                continue
            s.add(db.User(**u, password_hash=hash_password(demo_password) if demo_password else None))


def bootstrap(settings: Settings, regenerate: bool = True) -> dict:
    t0 = time.time()
    report: dict = {}
    if regenerate or not (settings.raw_dir / "MANIFEST.json").exists():
        log.info("Generating synthetic universe (seed %s)", settings.seed)
        manifest = generate(settings.seed, settings.raw_dir, settings.truth_dir, n_groups=settings.n_groups)
        report["generated"] = dict(groups=manifest["n_groups"], defaults=manifest["n_defaults"], files=len(manifest["files"]))
    db.reset_engine()
    db.init_db(drop=True)
    log.info("Training entity-resolution matcher on an independent labelled set")
    X, y = build_training_pairs(settings.seed)
    er = EntityResolver().fit(X, y)
    er_params = dict(training_pairs=int(len(y)), positive_share=round(float(y.mean()), 4), coefficients=er.coefficients(),
                     features=FEATURES, thresholds=dict(auto=er.AUTO, review=er.REVIEW, margin=er.MARGIN))
    with db.session_scope() as s:
        ing = Ingestor(s, settings.raw_dir, er).run()
        manifest = json.loads((settings.raw_dir / "MANIFEST.json").read_text(encoding="utf-8"))
        for k, v in dict(as_of=manifest["as_of"], tier1_capital_usd_m=TIER1_CAPITAL_USD_M, seed=settings.seed,
                         knowledge_date=manifest.get("knowledge_date", ""), generator_version=manifest["generator_version"],
                         our_lender=manifest["our_lender"], synthetic="true").items():
            s.merge(db.SchemaInfo(key=k, value=str(v)))
        from .services.cross_market import ensure_recorded
        from .services.value import seed_assumptions
        seed_assumptions(s)
        ensure_recorded(s)
    report["ingestion"] = ing
    from .analytics.run import evaluate_entity_resolution, run_analytics
    with db.session_scope() as s:
        er_eval = evaluate_entity_resolution(s, settings.truth_dir / "entity_name_truth.csv")
    report["entity_resolution"] = er_eval.get("overall", {})
    log.info("Benchmarking the matcher on a harder, independent universe")
    bench = hard_benchmark(er, seed=ER_BENCHMARK_SEED)
    report["entity_resolution_hard_benchmark"] = {k: bench[k] for k in ("n", "auto_precision", "auto_recall", "false_merges", "false_splits", "review_rate")}
    report["analytics"] = run_analytics(settings, er_meta=dict(params=er_params, evaluation=er_eval, hard_benchmark=bench, duplicates=_duplicates(settings)))
    seed_users(settings)
    from .services.scenarios import reference_run
    report["reference_stress_run"] = reference_run(settings)
    from .services.audit import record
    with db.session_scope() as s:
        record(s, "system", "bootstrap", "dataset", manifest["as_of"], dict(seed=settings.seed, seconds=round(time.time() - t0, 1)))
    report["seconds"] = round(time.time() - t0, 1)
    return report
