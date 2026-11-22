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
    parser = argparse.ArgumentParser(prog="undercurrent", description="Undercurrent: connected-exposure early warning (demo build)")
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
    args = parser.parse_args(argv)
    settings = get_settings()
    _setup_logging(settings.log_level)

    if args.cmd == "bootstrap":
        from .bootstrap import bootstrap
        rep = bootstrap(settings, regenerate=not args.keep_data)
        print(json.dumps(rep, indent=2, default=str))
        return 0
    if args.cmd == "analytics":
        from .analytics.run import run_analytics
        print(json.dumps(run_analytics(settings), indent=2, default=str))
        return 0
    if args.cmd == "serve":
        import uvicorn
        uvicorn.run("undercurrent.api.app:create_app", factory=True, host=args.host or settings.host, port=args.port or settings.port,
                    reload=args.reload, log_level=settings.log_level.lower())
        return 0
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


if __name__ == "__main__":
    raise SystemExit(main())
