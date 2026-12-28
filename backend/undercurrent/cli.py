"""Command-line interface: ``python -m undercurrent <command>``."""

from __future__ import annotations

import argparse
import json
import logging
import sys

from .config import get_settings


def _setup_logging(level: str) -> None:
    logging.basicConfig(level=getattr(logging, level.upper(), logging.INFO), format="%(asctime)s %(levelname)-7s %(name)s: %(message)s")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="undercurrent", description="Undercurrent: cross-market financial intelligence (demo build)")
    sub = parser.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("bootstrap", help="Generate synthetic data, ingest, train models, seed demo users")
    b.add_argument("--keep-data", action="store_true", help="Reuse existing raw files instead of regenerating")
    sub.add_parser("analytics", help="Re-run analytics (models, signals) on the current database")
    s = sub.add_parser("serve", help="Run the API (and built frontend) server")
    s.add_argument("--host")
    s.add_argument("--port", type=int)
    s.add_argument("--reload", action="store_true")
    u = sub.add_parser("set-password", help="Set a user's password (for UC_AUTH_MODE=password)")
    u.add_argument("username")
    u.add_argument("password")
    sub.add_parser("verify-audit", help="Verify the hash chain of the audit log")
    sub.add_parser("info", help="Show dataset and model information")
    d = sub.add_parser("desktop", help="Run as the desktop app's local backend (loopback only)")
    d.add_argument("--port", type=int, required=True)
    d.add_argument("--seed", help="Zip with an initial demo dataset, unpacked on first run")
    r = sub.add_parser("real", help="Real SEC data: show status, look for new data sets, check a filing against its original")
    r.add_argument("action", choices=["status", "refresh", "check"])
    r.add_argument("accession", nargs="?", help="Filing to check, for example 0001104659-26-124203")
    args = parser.parse_args(argv)
    settings = get_settings()
    if args.cmd == "desktop":
        return _desktop(settings, args.port, args.seed)
    _setup_logging(settings.log_level)

    if args.cmd == "bootstrap":
        from .bootstrap import bootstrap
        rep = bootstrap(settings, regenerate=not args.keep_data)
        print(json.dumps(rep, indent=2, default=str))
        return 0
    if args.cmd == "analytics":
        from .analytics.run import run_analytics
        rep = run_analytics(settings)
        from .services.scenarios import reference_run
        rep["reference_stress_run"] = reference_run(settings)
        print(json.dumps(rep, indent=2, default=str))
        return 0
    if args.cmd == "serve":
        import uvicorn
        _upgrade(settings)
        uvicorn.run("undercurrent.api.app:create_app", factory=True, host=args.host or settings.host, port=args.port or settings.port,
                    reload=args.reload, log_level=settings.log_level.lower())
        return 0
    if args.cmd == "real":
        return _real(settings, args.action, args.accession)
    if args.cmd == "set-password":
        from sqlalchemy import select

        from . import db
        from .security import hash_password
        with db.session_scope() as s:
            user = s.execute(select(db.User).where(db.User.username == args.username)).scalar_one_or_none()
            if user is None:
                print(f"No such user: {args.username}", file=sys.stderr)
                return 1
            user.password_hash = hash_password(args.password)
        print("Password updated.")
        return 0
    if args.cmd == "verify-audit":
        from . import db
        from .services.audit import verify_chain
        with db.session_scope() as s:
            print(json.dumps(verify_chain(s), indent=2))
        return 0
    if args.cmd == "info":
        from sqlalchemy import select

        from . import db
        with db.session_scope() as s:
            info = dict(s.execute(select(db.SchemaInfo.key, db.SchemaInfo.value)).all())
        print(json.dumps(dict(database=settings.resolved_database_url, ai_provider=settings.ai_provider,
                              ai_configured=settings.ai_configured, **info), indent=2))
        return 0
    return 1


def _real(settings, action: str, accession: str | None) -> int:
    from .real import service, views
    store = service.open_store(settings)
    try:
        if action == "refresh":
            print(json.dumps(service.refresh(store, settings), indent=2))
        elif action == "check":
            if not accession:
                print("Name a filing, for example 0001104659-26-124203", file=sys.stderr)
                return 1
            print(json.dumps(service.verify_original(store, settings, accession), indent=2))
        else:
            with store.session() as s:
                c = views.Reader(s).context()
                print(json.dumps({k: c[k] for k in ("filer", "latest", "datasets", "retrieved_at", "origin", "last_refresh")}, indent=2))
        return 0
    except service.SourceError as e:
        print(e, file=sys.stderr)
        return 1


def _upgrade(settings) -> None:
    """Bring an existing database up to this version: new tables, additive columns, shipped reference readings.

    Nothing is dropped. A database that does not exist yet is left alone.
    """
    from pathlib import Path

    from sqlalchemy import inspect

    from . import db
    url = settings.resolved_database_url
    if url.startswith("sqlite:///") and not Path(url.replace("sqlite:///", "", 1)).exists():
        return
    if "schema_info" not in inspect(db.get_engine()).get_table_names():
        return
    db.init_db()
    from .services.cross_market import ensure_recorded
    with db.session_scope() as s:
        ensure_recorded(s)


def _desktop(settings, port: int, seed: str | None) -> int:
    """Desktop backend: restore → first-run seed → migrate → serve on 127.0.0.1 only."""
    import logging.handlers
    import os
    import zipfile
    from pathlib import Path

    settings.data_dir.mkdir(parents=True, exist_ok=True)
    log_file = os.environ.get("UC_LOG_FILE") or str(settings.data_dir / "logs" / "backend.log")
    Path(log_file).parent.mkdir(parents=True, exist_ok=True)
    os.environ["UC_LOG_FILE"] = log_file
    handler = logging.handlers.RotatingFileHandler(log_file, maxBytes=2_000_000, backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.setLevel(getattr(logging, settings.log_level.upper(), logging.INFO))
    root.addHandler(handler)
    log = logging.getLogger("undercurrent.desktop")
    log.info("Desktop backend starting (data: %s)", settings.data_dir)

    from .services.storage import apply_pending_restore
    restored = apply_pending_restore(settings)
    if restored:
        log.info("Applied staged restore %s", restored)
    db_file = Path(settings.resolved_database_url.replace("sqlite:///", "", 1))
    if not db_file.exists() and seed and Path(seed).exists():
        log.info("First run: unpacking demo dataset from %s", seed)
        with zipfile.ZipFile(seed) as z:
            for n in z.namelist():
                if n.startswith("/") or ".." in Path(n).parts:
                    raise RuntimeError("Unsafe path in seed archive")
            for n in z.namelist():
                if n.endswith("/"):
                    continue
                if n.startswith("artifacts/"):
                    target = settings.artifact_dir / n[len("artifacts/"):]
                elif n.startswith("data/"):
                    target = settings.data_dir / n[len("data/"):]
                else:
                    target = settings.data_dir / Path(n).name  # e.g. SEED.json (provenance of the demo dataset)
                target.parent.mkdir(parents=True, exist_ok=True)
                with z.open(n) as src, open(target, "wb") as dst:
                    dst.write(src.read())
    if db_file.exists():
        _upgrade(settings)
    else:
        log.info("No dataset found: building the demo dataset (one to two minutes)")
        from .bootstrap import bootstrap
        bootstrap(settings, regenerate=True)
    import uvicorn

    from .api.app import create_app
    uvicorn.run(create_app(), host="127.0.0.1", port=port, log_config=None, access_log=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
