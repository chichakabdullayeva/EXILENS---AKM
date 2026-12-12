"""EXILENS API application. Run: uvicorn api.main:app --host 127.0.0.1 --port 8000

In production the same process serves the built React app (EXILENS_FRONTEND_DIST) so the session cookie
stays same-origin. The scheduled worker (monitor.py) remains a separate process sharing the database.
"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import APIRouter, FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from sqlalchemy import text
from starlette.concurrency import run_in_threadpool
from starlette.staticfiles import StaticFiles

from api import errors
from api.config import api_settings
from api.routers import (assets, attack_surface, audit, auth, bulk_assets, clusters, darkweb, findings, integrations,
                         intel, investigations, notifications, onboarding, platform, reports, search, settings, sources,
                         workspace)
from api.security import SAFE_METHODS, origin_allowed
from app.browser_session import secure_cookie
from app.db import engine, init_db

log = logging.getLogger("exilens.api")
API_PREFIX = "/api/v1"
# 'wasm-unsafe-eval' lets the self-hosted OCR engine (frontend/public/ocr) compile WebAssembly; it does not allow
# JavaScript eval or any script from another origin.
CSP = ("default-src 'self'; script-src 'self' 'wasm-unsafe-eval'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
       "font-src 'self' data:; connect-src 'self'; object-src 'none'; base-uri 'none'; form-action 'self'; "
       "frame-ancestors 'none'")
ALLOWED_BODY_TYPES = ("application/json", "multipart/form-data")


def page_csp():
    """The page CSP; Cloudflare Turnstile's script and frame are allowed only when Turnstile is configured."""
    from app import turnstile
    try:
        enabled = turnstile.keys() is not None
    except Exception:  # noqa: BLE001 - without settings the strict policy applies
        enabled = False
    if not enabled:
        return CSP
    return (CSP.replace("script-src 'self'", f"script-src 'self' {turnstile.ORIGIN}")
            .replace("object-src 'none'", f"frame-src {turnstile.ORIGIN}; object-src 'none'"))


@asynccontextmanager
async def lifespan(_: FastAPI):
    from app.operations import start_watch
    await run_in_threadpool(init_db)
    watch = start_watch()  # tells the platform administrators when the worker stops (EXILENS_OPS_WATCH=0: off)
    yield
    if watch is not None:
        watch.set()


async def record_audit(request: Request, status: int) -> None:
    """Record a successful change (or report download) by a signed-in account; bodies are never recorded."""
    from app import audit as audit_log
    principal = getattr(request.state, "audit_principal", None)
    route = getattr(request.scope.get("route"), "path", None)
    if principal is None or route is None or not 200 <= status < 300:
        return
    path = route.removeprefix(API_PREFIX)
    if request.method in SAFE_METHODS and path not in audit_log.AUDITED_DOWNLOADS:
        return
    try:
        await run_in_threadpool(audit_log.record_request, principal, request.method, route,
                                request.scope.get("path_params"))
    except Exception:  # noqa: BLE001 - an audit failure is logged and never breaks the request
        log.exception("Audit record failed")


def create_app() -> FastAPI:
    config = api_settings()
    app = FastAPI(
        title="EXILENS API",
        version="1.0.0",
        description="Tenant-scoped exposure monitoring API. Authentication uses an HttpOnly session cookie; "
                    "state-changing requests require the X-CSRF-Token header returned by /auth/session.",
        lifespan=lifespan,
        docs_url=f"{API_PREFIX}/docs" if config.docs_enabled else None,
        redoc_url=None,
        openapi_url=f"{API_PREFIX}/openapi.json" if config.docs_enabled else None,
    )
    errors.install(app)

    @app.middleware("http")
    async def guard(request: Request, call_next):
        path = request.url.path
        if path.startswith("/api/") and request.method not in SAFE_METHODS:
            if not origin_allowed(request):
                return JSONResponse(errors.body(403, "Cross-origin request refused."), status_code=403)
            length = request.headers.get("content-length")
            if length is not None and (not length.isdigit() or int(length) > config.max_body_bytes):
                return JSONResponse(errors.body(413, "Request too large."), status_code=413)
            if length is None and request.headers.get("transfer-encoding"):
                # Without a declared length the body size cannot be bounded before parsing.
                return JSONResponse(errors.body(411, "Length required."), status_code=411)
            kind = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
            if length not in (None, "0") and kind not in ALLOWED_BODY_TYPES:
                return JSONResponse(errors.body(415, "Unsupported content type."), status_code=415)
        response = await call_next(request)
        if path.startswith("/api/"):
            await record_audit(request, response.status_code)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
        response.headers.setdefault("Cross-Origin-Opener-Policy", "same-origin")
        if secure_cookie():
            # Served over HTTPS (production): browsers must not fall back to plain HTTP for a year.
            response.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
        if path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
            if not path.endswith("/docs"):
                response.headers.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
        else:
            response.headers.setdefault("Content-Security-Policy", await run_in_threadpool(page_csp))
        return response

    api = APIRouter(prefix=API_PREFIX)

    @api.get("/health", tags=["health"], summary="Liveness and database connectivity")
    def health():
        try:
            with engine().connect() as connection:
                connection.execute(text("SELECT 1"))
            database = "ok"
        except Exception:  # noqa: BLE001 - health reports state, never details
            database = "unavailable"
        status = 200 if database == "ok" else 503
        return JSONResponse({"status": "ok" if status == 200 else "degraded", "database": database},
                            status_code=status)

    for module in (auth, workspace, onboarding, findings, bulk_assets, assets, sources, investigations, integrations,
                   notifications, reports, settings, search, platform, audit, attack_surface, darkweb, clusters,
                   intel):
        api.include_router(module.router)
    app.include_router(api)

    dist = config.frontend_dist
    if dist and (dist / "index.html").is_file():
        index = dist / "index.html"
        if (dist / "assets").is_dir():
            app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str):
            if path.startswith("api/"):
                return JSONResponse(errors.body(404, "Not found."), status_code=404)
            candidate = (dist / path).resolve()
            if path and candidate.is_file() and Path(dist.resolve()) in candidate.parents:
                return FileResponse(candidate)
            return FileResponse(index, headers={"Cache-Control": "no-cache"})
    return app


app = create_app()
