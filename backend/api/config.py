"""API process settings. Values come from the environment; nothing secret is defined here."""
from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path


@dataclass(frozen=True)
class ApiSettings:
    allowed_origins: tuple[str, ...]
    frontend_dist: Path | None
    docs_enabled: bool
    max_body_bytes: int


@lru_cache(maxsize=1)
def api_settings() -> ApiSettings:
    origins = tuple(o.strip().rstrip("/") for o in os.getenv("EXILENS_ALLOWED_ORIGINS", "").split(",") if o.strip())
    dist = os.getenv("EXILENS_FRONTEND_DIST", "").strip()
    return ApiSettings(
        allowed_origins=origins,
        frontend_dist=Path(dist) if dist else None,
        docs_enabled=os.getenv("EXILENS_API_DOCS", "1") != "0",
        max_body_bytes=int(os.getenv("EXILENS_MAX_BODY_BYTES", str(2 * 1024 * 1024))),
    )
