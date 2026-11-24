"""Build the desktop app's first-run demo dataset (desktop/resources/seed.zip).

Bootstraps a clean synthetic universe into a temporary folder (seeded, deterministic), checkpoints the
SQLite database, and zips data/ and the current model artifacts. The desktop backend unpacks it on first
launch, so a new user does not wait for model training. Contains synthetic data only.
"""

from __future__ import annotations

import json
import os
import sqlite3
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "desktop" / "resources" / "seed.zip"


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="uc-seed-", ignore_cleanup_errors=True) as tmp:
        t = Path(tmp)
        os.environ.update({"UC_DATA_DIR": str(t / "data"), "UC_ARTIFACT_DIR": str(t / "artifacts"), "DATABASE_URL": "", "AI_PROVIDER": "none",
                           "UC_LOG_LEVEL": "WARNING"})
        sys.path.insert(0, str(ROOT / "backend"))
        from undercurrent import db
        from undercurrent.bootstrap import bootstrap
        from undercurrent.config import get_settings
        get_settings.cache_clear()
        settings = get_settings()
        rep = bootstrap(settings, regenerate=True)
        db.reset_engine()
        con = sqlite3.connect(t / "data" / "undercurrent.db")
        con.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        con.execute("VACUUM")
        con.close()
        con2 = sqlite3.connect(t / "data" / "undercurrent.db")
        try:
            model = dict(con2.execute("select key, value from schema_info").fetchall()).get("model_artifact")
        finally:
            con2.close()
        keep = {Path(model).name} if model else set()
        OUT.parent.mkdir(parents=True, exist_ok=True)
        n = 0
        with zipfile.ZipFile(OUT, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as z:
            for p in sorted((t / "data").rglob("*")):
                if p.is_file() and not p.name.endswith(("-wal", "-shm")) and "backups" not in p.parts:
                    z.write(p, "data/" + p.relative_to(t / "data").as_posix())
                    n += 1
            for p in sorted((t / "artifacts").glob("*")):
                if p.is_file() and (p.suffix != ".joblib" or p.name in keep):
                    z.write(p, "artifacts/" + p.name)
                    n += 1
            z.writestr("SEED.json", json.dumps(dict(generated_by="scripts/build_seed.py", seed=settings.seed, groups=settings.n_groups,
                                                    model=Path(model).name if model else None, analytics=rep.get("analytics", {}),
                                                    synthetic=True), default=str, indent=2))
        db.reset_engine()
    print(f"seed written: {OUT} ({OUT.stat().st_size / 1e6:.1f} MB, {n} files)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
