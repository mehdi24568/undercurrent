"""Command-line interface: ``python -m undercurrent <command>``."""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

from .config import Settings, get_settings


def _setup_logging(level: str) -> None:
    logging.basicConfig(level=getattr(logging, level.upper(), logging.INFO), format="%(asctime)s %(levelname)-7s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="undercurrent", description="Undercurrent: public credit portfolios, imported data and live markets")
    sub = parser.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve", help="Run the server with the built interface")
    s.add_argument("--host")
    s.add_argument("--port", type=int)
    d = sub.add_parser("desktop", help="Run as the desktop app's local backend (this computer only)")
    d.add_argument("--port", type=int, required=True)
    p = sub.add_parser("portfolios", help="List, open, refresh or check portfolios of lenders")
    p.add_argument("action", choices=["list", "open", "refresh", "history", "check"])
    p.add_argument("cik", nargs="?", help="The lender's CIK, for example 1552198")
    p.add_argument("accession", nargs="?", help="With check: the filing, for example 0001104659-26-124203")
    i = sub.add_parser("import", help="Import a file as a table or a portfolio, with the reading the application proposes")
    i.add_argument("file", type=Path)
    i.add_argument("--as", dest="destination", choices=["portfolio", "series", "table"])
    i.add_argument("--date", help="Balance date of a portfolio, YYYY-MM-DD")
    i.add_argument("--currency", default="", help="Currency of the amounts when the file does not name it, for example EUR")
    i.add_argument("--name", default="")
    m = sub.add_parser("markets", help="Read the market data now, or show what is stored")
    m.add_argument("action", choices=["refresh", "show"])
    args = parser.parse_args(argv)
    settings = get_settings()
    if args.cmd == "desktop":
        return _desktop(settings, args.port)
    _setup_logging(settings.log_level)
    if args.cmd == "serve":
        import os

        import uvicorn
        if args.host:  # the server decides by this whether it is reachable from other computers
            os.environ["UC_HOST"] = args.host
            get_settings.cache_clear()
        uvicorn.run("undercurrent.api.app:create_app", factory=True, host=args.host or settings.host, port=args.port or settings.port, log_level=settings.log_level.lower())
        return 0
    from .credit.service import SourceError, Unknown
    from .files.read import Unreadable
    from .markets.feeds import FeedError
    try:
        print(json.dumps(dict(portfolios=_portfolios, markets=_markets).get(args.cmd, _import)(settings, args), indent=2, ensure_ascii=False))
        return 0
    except (SourceError, Unknown, Unreadable, FeedError) as e:
        print(e, file=sys.stderr)
        return 1


def _portfolios(settings: Settings, a) -> object:
    from .credit import service
    service.start(settings)
    if a.action == "list":
        return service.portfolios(settings)
    if not a.cik:
        raise service.Unknown("Name a lender by its CIK")
    if a.action == "open":
        return service.add_lender(settings, a.cik)
    if a.action == "check":
        return service.verify_original(service.open_store(a.cik, settings), settings, a.accession or "")
    return service.update(settings, a.cik, 30 if a.action == "history" else 0, lambda step, done, of: print(f"  {step}", file=sys.stderr))


def _markets(settings: Settings, a) -> object:
    from .markets import feeds, views
    if a.action == "refresh":
        return feeds.refresh(settings, progress=lambda step, done, of: print(f"  {done} of {of}: {step}", file=sys.stderr))
    return [{k: r.get(k) for k in ("id", "label", "at", "value", "unit")} for r in views.overview(settings)["series"]]


def _import(settings: Settings, a) -> object:
    from .files import importer
    from .files.read import Unreadable
    if not a.file.is_file():
        raise Unreadable(f"There is no file {a.file}")
    f = importer.keep(settings, a.file.name, a.file.read_bytes())
    importer.remember(settings, f["file"], f["name"])
    seen = importer.look(settings, f["file"], f["best"])
    dest = a.destination or seen["destination"]
    o = dict(header=seen["header"], roles=seen["roles"], scale=seen["scale"], currency=a.currency or seen["currency"], as_of=a.date or seen["as_of"], name=a.name or f["name"], destination=dest)
    return (importer.commit_portfolio if dest == "portfolio" else importer.commit_table)(settings, f["file"], f["best"], o)


def _desktop(settings: Settings, port: int) -> int:
    """Desktop backend: a log file, then a server on 127.0.0.1 only."""
    import logging.handlers
    import os

    settings.data_dir.mkdir(parents=True, exist_ok=True)
    log_file = os.environ.get("UC_LOG_FILE") or str(settings.data_dir / "logs" / "backend.log")
    Path(log_file).parent.mkdir(parents=True, exist_ok=True)
    handler = logging.handlers.RotatingFileHandler(log_file, maxBytes=2_000_000, backupCount=3, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)-7s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.setLevel(getattr(logging, settings.log_level.upper(), logging.INFO))
    root.addHandler(handler)
    logging.getLogger("undercurrent.desktop").info("Desktop backend starting (data: %s)", settings.data_dir)
    import uvicorn

    from .api.app import create_app
    uvicorn.run(create_app(), host="127.0.0.1", port=port, log_config=None, access_log=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
