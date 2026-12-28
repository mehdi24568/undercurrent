"""FastAPI application factory: API routers, security headers, CORS, static frontend."""

from __future__ import annotations

import logging
import time

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .. import __version__
from ..config import get_settings
from .deps import CleanJSONResponse
from .routes_core import router as core_router
from .routes_data import router as data_router
from .routes_intel import router as intel_router
from .routes_ledger import router as ledger_router
from .routes_market import router as market_router
from .routes_platform import router as platform_router
from .routes_real import router as real_router
from .routes_visual import router as visual_router
from .routes_work import router as work_router

log = logging.getLogger("undercurrent.api")

CSP = ("default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; font-src 'self' data:; script-src 'self'; "
       "connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'")


def create_app() -> FastAPI:
    settings = get_settings()
    logging.basicConfig(level=getattr(logging, settings.log_level.upper(), logging.INFO),
                        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s")
    app = FastAPI(title="Undercurrent API", version=__version__, default_response_class=CleanJSONResponse,
                  description="Cross-market financial intelligence: connected exposure, credit risk, scenarios, investigations and evidence. "
                              "Demonstration build on synthetic data. Decision support only.")
    app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in settings.cors_origins.split(",") if o.strip()],
                       allow_credentials=False, allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"], allow_headers=["Authorization", "Content-Type"])

    desktop_token = settings.desktop_token

    @app.middleware("http")
    async def headers_and_timing(request: Request, call_next):
        t0 = time.perf_counter()
        if desktop_token:
            # Desktop mode: the local server answers only the app window that holds this session's token.
            presented = request.cookies.get("uc_desktop") or request.headers.get("x-uc-desktop") or ""
            import hmac
            if not hmac.compare_digest(presented, desktop_token):
                return JSONResponse(status_code=403, content={"detail": "This local service belongs to an Undercurrent desktop session."})
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        if not request.url.path.startswith("/api/docs") and not request.url.path.startswith("/docs"):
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
        return JSONResponse(status_code=500, content={"detail": "Internal error. See server log."})

    app.include_router(core_router)
    app.include_router(work_router)
    app.include_router(data_router)
    app.include_router(intel_router)
    app.include_router(platform_router)
    app.include_router(ledger_router)
    app.include_router(market_router)
    app.include_router(visual_router)
    app.include_router(real_router)

    dist = settings.frontend_dist
    if dist.exists() and (dist / "index.html").exists():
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
            return {"detail": "Frontend not built. Run the install script, or use the Vite dev server (npm run dev) on port 5173.",
                    "api_docs": "/docs"}
    return app
