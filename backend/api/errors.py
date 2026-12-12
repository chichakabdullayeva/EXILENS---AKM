"""Consistent JSON errors: {"error": {"status": int, "message": str, "fields"?: [...]}}.

Service modules raise ValueError with fixed, user-facing English messages (translated by the client).
They are mapped to HTTP statuses here. Unexpected exceptions return a generic message; details stay in
the server log and are never sent to the client.
"""
from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

log = logging.getLogger("exilens.api")

FORBIDDEN = {"Access denied."}
NOT_FOUND = {
    "Asset is unavailable.", "This source is unavailable.", "Finding unavailable.", "Evidence unavailable.",
    "Assignee unavailable.", "Investigation unavailable.", "Member unavailable.", "Not found.",
    "This catalog source is unavailable.", "This suggestion is unavailable.", "No webhook is configured for this workspace.",
    "Invitation unavailable.", "Exposure cluster unavailable.", "Software item unavailable.",
}
CONFLICT_HINTS = ("changed", "concurrently")


class ApiError(Exception):
    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status = status
        self.message = message


def service_error(exc: ValueError) -> ApiError:
    message = str(exc)[:300] or "Request could not be completed."
    if message in FORBIDDEN:
        return ApiError(403, message)
    if message in NOT_FOUND:
        return ApiError(404, message)
    if any(hint in message for hint in CONFLICT_HINTS):
        return ApiError(409, message)
    return ApiError(400, message)


def body(status: int, message: str, **extra) -> dict:
    return {"error": {"status": status, "message": message, **extra}}


def install(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def api_error(_: Request, exc: ApiError):
        return JSONResponse(body(exc.status, exc.message), status_code=exc.status,
                            headers={"Cache-Control": "no-store"})

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError):
        fields = []
        for item in exc.errors()[:20]:
            location = ".".join(str(part) for part in item.get("loc", ()) if part not in ("body", "query", "path"))
            fields.append({"field": location, "message": str(item.get("msg", "Invalid value."))[:200]})
        return JSONResponse(body(422, "Check the highlighted fields.", fields=fields), status_code=422)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(_: Request, exc: StarletteHTTPException):
        message = {404: "Not found.", 405: "Method not allowed.", 413: "Request too large."}.get(
            exc.status_code, str(exc.detail)[:200] if isinstance(exc.detail, str) else "Request failed.")
        return JSONResponse(body(exc.status_code, message), status_code=exc.status_code)

    @app.exception_handler(Exception)
    async def unexpected(_: Request, exc: Exception):
        log.exception("Unhandled API error: %s", type(exc).__name__)
        return JSONResponse(body(500, "Something went wrong. Try again."), status_code=500)
