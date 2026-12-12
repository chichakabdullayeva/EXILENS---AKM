"""Dark-web intelligence: the workspace overview and the administrator's source controls."""
from __future__ import annotations

import time

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field
from sqlalchemy import select

from api.deps import service
from api.errors import ApiError
from api.routers.platform import require_platform_admin
from api.security import Principal, require_principal
from app import darkweb
from app.db import get_session

router = APIRouter(tags=["dark web"])
RUN_KEYS = {"ransomware_live": "auto:ransomware-live", "onion_page": "auto:onion-pages"}


def iso(value):
    return value.isoformat(timespec="seconds") if value else None


@router.get("/darkweb", summary="Dark-web findings of this workspace with confidence and verification state")
def overview(principal: Principal = Depends(require_principal)):
    with service():
        return darkweb.overview(principal.company_id)


def admin_status():
    from app import platform_settings as ps
    from app.darkweb_models import OnionSource
    accepted, rejected = darkweb.parse_allowlist(ps.get("darkweb_onion_allowlist"))
    with get_session() as db:
        rows = {row.url: row for row in db.scalars(select(OnionSource).where(OnionSource.url.in_(accepted)))} \
            if accepted else {}
    host, port = darkweb.socks_proxy()
    return {
        "enabled": darkweb.enabled(),
        "ransomware_live": {"feed_enabled": darkweb.feed_enabled(), "approved": darkweb.ransomware_live_approved(),
                            "ready": darkweb.ransomware_live_ready(),
                            "api_key": {"configured": bool(ps.get("ransomware_live_api_key")),
                                        "origin": ps.origin("ransomware_live_api_key")}},
        "tor": {"enabled": darkweb.tor_enabled(), "proxy": f"{host}:{port}", "ready": darkweb.onion_ready()},
        "interval_minutes": darkweb.interval_seconds() // 60,
        "allowlist_text": ps.get("darkweb_onion_allowlist"),
        "rejected": [{"line": line, "reason": reason} for line, reason in rejected],
        "sources": [{"url": url, "status": rows[url].status if url in rows else None,
                     "error": rows[url].error if url in rows else None,
                     "title": rows[url].title if url in rows else None,
                     "last_checked": iso(rows[url].last_checked) if url in rows else None,
                     "last_success": iso(rows[url].last_success) if url in rows else None}
                    for url in accepted],
    }


@router.get("/platform/darkweb", summary="Dark-web sources and their state (platform administrator)")
def platform_darkweb(_: Principal = Depends(require_platform_admin)):
    with service():
        return admin_status()


class DarkwebSettingsIn(BaseModel):
    allowlist: str | None = Field(default=None, max_length=20_000)
    ransomware_live_approved: bool | None = None
    ransomware_live_api_key: str | None = Field(default=None, max_length=200)


@router.put("/platform/darkweb", summary="Save the onion allowlist and the Ransomware.live approval (platform administrator)")
def save_platform_darkweb(payload: DarkwebSettingsIn, _: Principal = Depends(require_platform_admin)):
    from app import platform_settings as ps
    with service():
        if payload.allowlist is not None:
            _, rejected = darkweb.parse_allowlist(payload.allowlist)
            if rejected:
                line, reason = rejected[0]
                raise ValueError(f"Not added: {line} — {reason}")
            ps.save("darkweb_onion_allowlist", darkweb.allowlist_text(payload.allowlist))   # comments kept
        if payload.ransomware_live_approved is not None:
            ps.save("ransomware_live_approved", "1" if payload.ransomware_live_approved else "")
        if payload.ransomware_live_api_key is not None:
            key = payload.ransomware_live_api_key.strip()
            if key and not key.isprintable():
                raise ValueError("The API key contains characters that are not allowed.")
            ps.save("ransomware_live_api_key", key)
        return admin_status()


BUSY = "A collection from this source is already running or backing off after a failure."


def tor_reachable():
    """True when this process can reach the Tor SOCKS port (the worker runs Tor; the web service usually cannot)."""
    from app.tor_process import listening
    return listening(*darkweb.socks_proxy())


@router.post("/platform/darkweb/run/{source}", summary="Collect from a dark-web source now (platform administrator)")
def run_now(source: str, response: Response, _: Principal = Depends(require_platform_admin)):
    from app.auto_monitoring import failure_reason, record_job_error
    from app.leases import claim, release, request_run
    if source not in RUN_KEYS:
        raise ApiError(404, "Not found.")
    ready = darkweb.ransomware_live_ready() if source == "ransomware_live" else darkweb.onion_ready()
    if not ready:
        raise ApiError(409, "This source is switched off. Enable it first.")
    key = RUN_KEYS[source]
    start = int(time.time())
    if source == "onion_page" and not tor_reachable():
        # Tor runs inside the worker container only, so the worker reads the pages on its next pass.
        if not request_run(key, start):
            raise ApiError(409, BUSY)
        response.status_code = 202
        return {"queued": True, "new_findings": None}
    lease = claim(key, 0, start)           # the worker's lease: never two collections of one source at once
    if lease is None:
        raise ApiError(409, BUSY)
    success, error = False, None
    try:
        if source == "ransomware_live":
            from app.collectors.ransomware_live import ransomware_live_collect
            count = ransomware_live_collect()
        else:
            from app.collectors.onion import onion_collect
            count = onion_collect()
        success = True
    except Exception as exc:  # noqa: BLE001 - reported to the administrator, never hidden as success
        error = failure_reason(exc)
    finally:
        release(key, lease, success, int(time.time()))
        record_job_error(key, None if success else error)
    if not success:
        raise ApiError(502, f"Collection failed: {error}")
    return {"queued": False, "new_findings": count}
