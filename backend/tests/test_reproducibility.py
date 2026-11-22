"""Results must not depend on Python's per-process string-hash randomisation."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

SCRIPT = r"""
import json, warnings
warnings.filterwarnings("ignore")
from undercurrent.entities.resolution import EntityResolver, MasterRecord, build_training_pairs
X, y = build_training_pairs(11, n_entities=250)
er = EntityResolver().fit(X, y)
recs = [MasterRecord(f"R{i}", n, "US", "operating") for i, n in enumerate([
    "Varrow Motion Systems Inc.", "Varrow Holdings Inc.", "Varrow Receivables Funding LLC", "Calder Foods Ltd",
    "Calder Food Services Ltd", "Pellridge Logistics Corp.", "Pellridge Freight LLC", "Ostrava Precision Inc."])]
er.set_index(recs)
names = ["VARROW MOTIONSYS INC", "Calder Food Svcs", "Pellridge Logistix", "Ostrava Precison", "Varrow Hldgs"]
out = {n: [er.resolve(n).ref, round(er.resolve(n).confidence, 8)] for n in names}
print(json.dumps(dict(coef=[round(c, 8) for c in er.model.coef_[0]], rows=int(len(y)), out=out), sort_keys=True))
"""


def _run(seed: str) -> dict:
    env = dict(os.environ, PYTHONHASHSEED=seed)
    root = Path(__file__).resolve().parents[1]
    r = subprocess.run([sys.executable, "-c", SCRIPT], capture_output=True, text=True, env=env, cwd=root, timeout=300)  # noqa: S603
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout.strip().splitlines()[-1])


def test_entity_resolution_is_independent_of_hash_seed():
    a, b = _run("1"), _run("987654")
    assert a == b
