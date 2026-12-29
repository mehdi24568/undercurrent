"""FastAPI application factory: routers, who may talk to the server, security headers, the built interface."""

from __future__ import annotations

import hashlib
import hmac
import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from .. import __version__
from ..config import get_settings
from .deps import CleanJSONResponse
from .routes_files import router as files_router
from .routes_markets import router as markets_router
from .routes_markets import start_reading
from .routes_portfolios import router as portfolios_router
from .routes_system import router as system_router

log = logging.getLogger("undercurrent.api")

CSP = ("default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; font-src 'self' data:; script-src 'self'; "
       "connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'")
HERE = {"localhost", "127.0.0.1", "::1"}


def create_app() -> FastAPI:
    settings = get_settings()
    logging.basicConfig(level=getattr(logging, settings.log_level.upper(), logging.INFO), format="%(asctime)s %(levelname)-7s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)

    @asynccontextmanager
    async def life(_: FastAPI):
        from starlette.concurrency import run_in_threadpool

        from .. import workspace
        from ..credit import service
        from ..files import importer
        from ..markets import feeds
        await run_in_threadpool(service.start, settings)
        await run_in_threadpool(importer.sweep, settings)
        if feeds.due(settings):
            start_reading(settings)
        yield
        service.close_stores()
        workspace.close_all()

    app = FastAPI(title="Undercurrent API", version=__version__, default_response_class=CleanJSONResponse, lifespan=life,
                  description="Public credit portfolios read from SEC filings, imported files and published market data, each figure with its source. Decision support only.")
    app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in settings.cors_origins.split(",") if o.strip()],
                       allow_credentials=False, allow_methods=["GET", "POST", "PUT", "DELETE"], allow_headers=["Content-Type", "X-Undercurrent"])
    desktop, key = settings.desktop_token, settings.access_key
    pass_ = hashlib.sha256(f"undercurrent:{key}".encode()).hexdigest() if key else ""

    def refuse(request: Request) -> JSONResponse | RedirectResponse | None:
        if desktop:  # the desktop window holds a token of its own for each session
            presented = request.cookies.get("uc_desktop") or request.headers.get("x-uc-desktop") or ""
            if not hmac.compare_digest(presented, desktop):
                return JSONResponse(status_code=403, content={"detail": "This local service belongs to an Undercurrent desktop session."})
        # a page elsewhere can point its own name at this computer; the name it was called by gives that away
        if settings.host in HERE and (request.url.hostname or "") not in HERE | {"testserver"}:
            return JSONResponse(status_code=403, content={"detail": "This server answers only on this computer."})
        if key and request.url.path != "/api/health":
            if hmac.compare_digest(request.query_params.get("key", "").encode(), key.encode()):
                r = RedirectResponse(request.url.path, status_code=303)
                r.set_cookie("uc_access", pass_, httponly=True, samesite="strict", secure=request.url.scheme == "https", max_age=30 * 86400)
                return r
            if not hmac.compare_digest(request.cookies.get("uc_access", ""), pass_):
                return JSONResponse(status_code=403, content={"detail": "This server asks for its access key. Open the address once with ?key=… at the end."})
        return None

    @app.middleware("http")
    async def guard_and_headers(request: Request, call_next):
        t0 = time.perf_counter()
        response = refuse(request) or await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        if not request.url.path.startswith("/docs"):
            response.headers["Content-Security-Policy"] = CSP
        if request.url.path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
            ms = (time.perf_counter() - t0) * 1000
            response.headers["Server-Timing"] = f"app;dur={ms:.1f}"
            log.info("%s %s %s %.0fms", request.method, request.url.path, response.status_code, ms)
        return response

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception):  # pragma: no cover - safety net
        log.exception("Unhandled error on %s", request.url.path)
        return JSONResponse(status_code=500, content={"detail": "Something went wrong here. The details are in the application's log."})

    for r in (system_router, portfolios_router, files_router, markets_router):
        app.include_router(r)

    dist = settings.frontend_dist
    if (dist / "index.html").exists():
        if (dist / "assets").exists():
            app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        async def spa(path: str):
            if path.startswith("api/"):
                return JSONResponse(status_code=404, content={"detail": "Not found"})
            candidate = (dist / path).resolve()
            if path and candidate.is_file() and dist.resolve() in candidate.parents:
                return FileResponse(candidate)
            # always revalidate the HTML shell, so an upgraded app never runs against stale asset names
            return FileResponse(dist / "index.html", headers={"Cache-Control": "no-cache"})
    else:
        @app.get("/", include_in_schema=False)
        async def root():
            return {"detail": "The interface is not built. Run the install script, or use the Vite dev server (npm run dev) on port 5173.", "api_docs": "/docs"}
    return app
