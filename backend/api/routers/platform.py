"""Platform catalog for automatic monitoring (platform administrators only).

Administrators are the accounts whose email is listed in EXILENS_PLATFORM_ADMINS. Everyone else receives 404 so
the endpoints do not advertise themselves. Register the administrator account before listing its email.
"""
from __future__ import annotations

import re
from urllib.parse import urlsplit
from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from api.deps import service
from api.errors import ApiError
from api.security import Principal, require_principal
from app import auto_monitoring as auto
from app import google_auth, mailer, operations
from app.db import get_session
from sqlalchemy import func, select

router = APIRouter(prefix="/platform", tags=["platform"])
CatalogType = Literal["telegram", "forum"]
TOKEN = re.compile(r"[A-Za-z0-9_.\-]{10,300}")
GOOGLE_CLIENT = re.compile(r"[0-9]{6,30}-[a-z0-9]{10,64}\.apps\.googleusercontent\.com")


async def require_platform_admin(principal: Principal = Depends(require_principal)) -> Principal:
    if not auto.is_platform_admin(principal.email, principal.account_id):
        raise ApiError(404, "Not found.")
    from starlette.concurrency import run_in_threadpool
    await run_in_threadpool(_remember_admin, principal.account_id)
    return principal


def _remember_admin(account_id):
    """An administrator from EXILENS_PLATFORM_ADMINS is also recorded by account, so changing the email later keeps
    the access without editing the environment."""
    from app.platform_models import PlatformAdmin
    with get_session() as db, db.begin():
        if db.get(PlatformAdmin, account_id) is None:
            db.add(PlatformAdmin(account_id=account_id))


def iso(value):
    return value.isoformat(timespec="seconds") if value else None


@router.get("/catalog", summary="Automatic monitoring catalog (platform administrator)")
def list_catalog(_: Principal = Depends(require_platform_admin)):
    with service():
        entries = auto.catalog()
        domains = len(auto.verified_domains())
    return {
        "enabled": auto.enabled(),
        "types": list(auto.CATALOG_TYPES),
        "verified_domains": domains,
        "items": [{"id": e.id, "source": e.source, "location": e.location, "label": e.label, "enabled": e.enabled,
                   "last_checked": iso(e.last_checked), "last_status": e.last_status, "last_error": e.last_error,
                   "last_findings": e.last_findings} for e in entries],
    }


class CatalogIn(BaseModel):
    source: CatalogType
    location: str = Field(min_length=1, max_length=300)
    label: str = Field(min_length=1, max_length=80)


@router.post("/catalog", status_code=201, summary="Add a catalog source (platform administrator)")
def create_catalog(payload: CatalogIn, _: Principal = Depends(require_platform_admin)):
    with service():
        entry_id = auto.add_catalog_source(payload.source, payload.location, payload.label)
    return {"id": entry_id}


class EnabledIn(BaseModel):
    enabled: bool


@router.patch("/catalog/{entry_id}", summary="Pause or resume a catalog source (platform administrator)")
def toggle_catalog(entry_id: int, payload: EnabledIn, _: Principal = Depends(require_platform_admin)):
    with service():
        auto.set_catalog_enabled(entry_id, payload.enabled)
    return {"ok": True, "enabled": payload.enabled}


@router.delete("/catalog/{entry_id}", summary="Remove a catalog source (platform administrator)")
def remove_catalog(entry_id: int, _: Principal = Depends(require_platform_admin)):
    with service():
        auto.delete_catalog_source(entry_id)
    return {"ok": True}


def settings_out():
    from app import platform_settings as ps
    return {
        "encryption_ready": ps.encryption_ready(),
        "telegram_ready": auto.telegram_ready(),
        "providers": auto.providers(),
        "github_token": {"configured": bool(ps.get("github_token")), "origin": ps.origin("github_token")},
        "brave_api_key": {"configured": bool(ps.get("brave_api_key")), "origin": ps.origin("brave_api_key")},
        "brave_storage_rights": ps.flag("brave_storage_rights"),
        "telegram_keywords": ps.keywords(),
        "telegram_auto_add": ps.flag("telegram_auto_add"),
        "resend_api_key": {"configured": bool(ps.get("resend_api_key")), "origin": ps.origin("resend_api_key")},
        "email_from": ps.get("email_from"),
        "public_url": ps.get("public_url"),
        "email_ready": mailer.configured(),
        "effective_public_url": mailer.public_url(),
        "google_client_id": ps.get("google_client_id"),
        "google_client_secret": {"configured": bool(ps.get("google_client_secret")),
                                 "origin": ps.origin("google_client_secret")},
        "google_ready": google_auth.configured(),
        "google_redirect_uri": google_auth.redirect_uri() if mailer.public_url() else "",
        "worker_ping_url": {"configured": bool(ps.get("worker_ping_url")), "origin": ps.origin("worker_ping_url")},
        "backup_s3_endpoint": ps.get("backup_s3_endpoint"),
        "backup_s3_region": ps.get("backup_s3_region"),
        "backup_s3_bucket": ps.get("backup_s3_bucket"),
        "backup_s3_access_key": {"configured": bool(ps.get("backup_s3_access_key")), "origin": ps.origin("backup_s3_access_key")},
        "backup_s3_secret_key": {"configured": bool(ps.get("backup_s3_secret_key")), "origin": ps.origin("backup_s3_secret_key")},
        "backup_ready": backup_ready(),
        "backup_last_upload": last_backup(),
        "turnstile_site_key": ps.get("turnstile_site_key"),
        "turnstile_secret_key": {"configured": bool(ps.get("turnstile_secret_key")), "origin": ps.origin("turnstile_secret_key")},
    }


def backup_ready():
    from app.backup import s3_settings
    return s3_settings() is not None


def last_backup():
    from datetime import datetime, timezone
    from app.models import MonitorState
    with get_session() as db:
        state = db.get(MonitorState, "auto:backup")
    return datetime.fromtimestamp(state.last_run, timezone.utc).isoformat(timespec="seconds") if state and state.last_run else None


@router.get("/backup", summary="Download an encrypted backup of the whole database (platform administrator)")
def download_backup(_: Principal = Depends(require_platform_admin)):
    from fastapi.responses import Response
    from app.backup import export_bytes, file_name
    with service():
        blob = export_bytes()
    return Response(blob, media_type="application/octet-stream", headers={
        "Content-Disposition": f'attachment; filename="{file_name()}"', "Cache-Control": "no-store"})


@router.post("/backup/offsite", summary="Upload an encrypted backup to the configured bucket now (platform administrator)")
def offsite_now(_: Principal = Depends(require_platform_admin)):
    from app.backup import offsite_backup, s3_settings
    with service():
        if s3_settings() is None:
            raise ApiError(400, "Configure the storage endpoint, region, bucket and keys first.")
        size = offsite_backup()
    return {"ok": True, "bytes": size}


@router.get("/settings", summary="Provider settings for automatic monitoring; keys are never returned (platform administrator)")
def get_settings(_: Principal = Depends(require_platform_admin)):
    with service():
        return settings_out()


class SettingsIn(BaseModel):
    # Omitted = unchanged. For keys, "" removes the saved value (the environment value applies again).
    github_token: str | None = Field(default=None, max_length=300)
    brave_api_key: str | None = Field(default=None, max_length=300)
    brave_storage_rights: bool | None = None
    telegram_keywords: list[Annotated[str, Field(min_length=2, max_length=60)]] | None = Field(default=None, max_length=20)
    telegram_auto_add: bool | None = None
    resend_api_key: str | None = Field(default=None, max_length=300)
    email_from: str | None = Field(default=None, max_length=120)
    public_url: str | None = Field(default=None, max_length=200)
    google_client_id: str | None = Field(default=None, max_length=200)
    google_client_secret: str | None = Field(default=None, max_length=300)
    worker_ping_url: str | None = Field(default=None, max_length=300)
    backup_s3_endpoint: str | None = Field(default=None, max_length=200)
    backup_s3_region: str | None = Field(default=None, max_length=40)
    backup_s3_bucket: str | None = Field(default=None, max_length=63)
    backup_s3_access_key: str | None = Field(default=None, max_length=200)
    backup_s3_secret_key: str | None = Field(default=None, max_length=200)
    turnstile_site_key: str | None = Field(default=None, max_length=100)
    turnstile_secret_key: str | None = Field(default=None, max_length=100)


@router.put("/settings", summary="Save provider settings; takes effect on the next worker cycle (platform administrator)")
def put_settings(payload: SettingsIn, _: Principal = Depends(require_platform_admin)):
    from app import platform_settings as ps
    with service():
        if payload.email_from is not None:
            value = " ".join(payload.email_from.split())
            if value and not mailer.SENDER.fullmatch(value):
                raise ApiError(400, "Enter a sender such as EXILENS <no-reply@exilens.site>.")
            ps.save("email_from", value)
        if payload.public_url is not None:
            value = payload.public_url.strip().rstrip("/")
            parts = urlsplit(value)
            if value and not (parts.scheme == "https" and parts.hostname and not parts.path and not parts.query
                              and "@" not in value):
                raise ApiError(400, "Enter the site address such as https://exilens.site.")
            ps.save("public_url", value)
        if payload.google_client_id is not None:
            value = payload.google_client_id.strip()
            if value and not GOOGLE_CLIENT.fullmatch(value):
                raise ApiError(400, "Paste the client ID exactly as Google shows it.")
            ps.save("google_client_id", value)
        for name in ("github_token", "brave_api_key", "resend_api_key", "google_client_secret"):
            value = getattr(payload, name)
            if value is not None:
                value = value.strip()
                if value and not TOKEN.fullmatch(value):
                    raise ApiError(400, "Paste the key exactly as the provider shows it.")
                ps.save(name, value)
        if payload.worker_ping_url is not None:
            value = payload.worker_ping_url.strip()
            parts = urlsplit(value)
            if value and not (parts.scheme == "https" and parts.hostname and "@" not in value):
                raise ApiError(400, "Enter the HTTPS address of your heartbeat check, for example from Healthchecks.io.")
            ps.save("worker_ping_url", value)
        if payload.backup_s3_endpoint is not None:
            value = payload.backup_s3_endpoint.strip().rstrip("/")
            parts = urlsplit(value)
            if value and not (parts.scheme == "https" and parts.hostname and not parts.path and "@" not in value):
                raise ApiError(400, "Enter the storage endpoint such as https://s3.us-west-004.backblazeb2.com.")
            ps.save("backup_s3_endpoint", value)
        if payload.backup_s3_region is not None:
            value = payload.backup_s3_region.strip()
            if value and not re.fullmatch(r"[a-z0-9-]{2,40}", value):
                raise ApiError(400, "Enter the region exactly as the storage provider shows it (for example us-west-004 or auto).")
            ps.save("backup_s3_region", value)
        if payload.backup_s3_bucket is not None:
            value = payload.backup_s3_bucket.strip()
            if value and not re.fullmatch(r"[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]", value):
                raise ApiError(400, "Enter the bucket name exactly as the storage provider shows it.")
            ps.save("backup_s3_bucket", value)
        if payload.turnstile_site_key is not None:
            value = payload.turnstile_site_key.strip()
            if value and not re.fullmatch(r"[0-9A-Za-z_-]{10,100}", value):
                raise ApiError(400, "Paste the site key exactly as Cloudflare shows it.")
            ps.save("turnstile_site_key", value)
        from app import turnstile
        turnstile.reset_cache()
        for name in ("backup_s3_access_key", "backup_s3_secret_key", "turnstile_secret_key"):
            value = getattr(payload, name)
            if value is not None:
                value = value.strip()
                if value and not re.fullmatch(r"[A-Za-z0-9_.+/=-]{10,200}", value):
                    raise ApiError(400, "Paste the key exactly as the provider shows it.")
                ps.save(name, value)
        for name in ("brave_storage_rights", "telegram_auto_add"):
            value = getattr(payload, name)
            if value is not None:
                ps.save(name, "1" if value else "0")
        if payload.telegram_keywords is not None:
            keywords = list(dict.fromkeys(" ".join(k.split()) for k in payload.telegram_keywords))
            if any("," in k for k in keywords):
                raise ApiError(400, "Enter each keyword separately.")
            ps.save("telegram_keywords", ",".join(keywords) or " ")
        return settings_out()


@router.post("/settings/test/{provider}", summary="Check that a saved provider key works (platform administrator)")
def test_provider(provider: Literal["github", "brave", "email"], principal: Principal = Depends(require_platform_admin)):
    from app import platform_settings as ps
    from app.collectors.feeds import fetch
    try:
        with service():
            if provider == "email":
                if not mailer.configured():
                    raise ValueError("Save the Resend key, the sender and the site address first.")
                mailer.send(principal.email, "EXILENS test email",
                            "This test confirms that EXILENS can send verification and password reset emails.")
            elif provider == "github":
                token = ps.get("github_token")
                if not token:
                    raise ValueError("Save a GitHub token first.")
                from app.collectors.github_search import search_code
                search_code('"example.com" extension:md', token, page_size=1)
            else:
                token = ps.get("brave_api_key")
                if not token:
                    raise ValueError("Save a Brave Search key first.")
                from app.collectors.discovery import BRAVE_ENDPOINT
                fetch(BRAVE_ENDPOINT, headers={"X-Subscription-Token": token, "Accept": "application/json"},
                      params={"q": "example", "count": 1})
    except ApiError:
        raise
    except Exception as exc:
        raise ApiError(502, f"Provider check failed: {exc if isinstance(exc, ValueError) else type(exc).__name__}") from None
    return {"ok": True}


@router.get("/suggestions", summary="Telegram channels found by keyword discovery (platform administrator)")
def list_suggestions(_: Principal = Depends(require_platform_admin)):
    with service():
        items = auto.suggestions()
    return {"items": [{"id": s.id, "location": s.location, "title": s.title, "keyword": s.keyword, "members": s.members,
                       "status": s.status, "found_at": iso(s.found_at)} for s in items]}


class DecisionIn(BaseModel):
    accept: bool


@router.post("/suggestions/{suggestion_id}", summary="Accept a discovered channel into the catalog or dismiss it (platform administrator)")
def decide(suggestion_id: int, payload: DecisionIn, _: Principal = Depends(require_platform_admin)):
    with service():
        auto.decide_suggestion(suggestion_id, payload.accept)
    return {"ok": True}


@router.post("/discovery/run", summary="Search Telegram for public channels by keyword now (platform administrator)")
def run_discovery(_: Principal = Depends(require_platform_admin)):
    from app.collectors.telegram_discovery import discover_channels
    try:
        with service():
            if not auto.telegram_ready():
                raise ValueError("Telegram collection is not configured on this server.")
            result = discover_channels()
    except ApiError:
        raise
    except Exception as exc:
        raise ApiError(502, f"Source check failed: {type(exc).__name__}") from None
    return {"found": result["new"], "already_known": result["known"]}


@router.post("/catalog/{entry_id}/check", summary="Read a catalog source now for every workspace (platform administrator)")
def check_catalog(entry_id: int, _: Principal = Depends(require_platform_admin)):
    try:
        with service():
            count = auto.scan_catalog_source(entry_id)
    except ApiError:
        raise
    except Exception as exc:  # provider/network failures are reported, never hidden as success
        raise ApiError(502, f"Source check failed: {type(exc).__name__}") from None
    return {"new_findings": count}



# -- administrators and overview ----------------------------------------------------------------------------------

LAST_ADMIN = "Keep at least one platform administrator."
FROM_ENVIRONMENT = "This administrator is listed in EXILENS_PLATFORM_ADMINS; remove the address there."


def _admins(principal):
    from app.models import Account
    from app.platform_models import PlatformAdmin
    listed = auto.platform_admins()
    with get_session() as db:
        stored = dict(db.execute(select(PlatformAdmin.account_id, Account.email).join(
            Account, Account.id == PlatformAdmin.account_id).where(Account.role != "Removed")).all())
        env_accounts = dict(db.execute(select(Account.id, Account.email).where(
            func.lower(Account.email).in_(listed), Account.role != "Removed")).all()) if listed else {}
    items = {}
    for account_id, email in {**stored, **env_accounts}.items():
        items[account_id] = {"account_id": account_id, "email": email,
                             "environment": email.casefold() in listed, "you": account_id == principal.account_id}
    return sorted(items.values(), key=lambda item: item["email"])


@router.get("/admins", summary="Platform administrators (platform administrator)")
def list_admins(principal: Principal = Depends(require_platform_admin)):
    with service():
        return {"items": _admins(principal)}


class AdminIn(BaseModel):
    email: str = Field(min_length=3, max_length=254)


@router.post("/admins", status_code=201, summary="Make an existing account a platform administrator")
def add_admin(payload: AdminIn, principal: Principal = Depends(require_platform_admin)):
    from app.models import Account
    from app.platform_models import PlatformAdmin
    from app.workspaces import email_address
    with service():
        email = email_address(payload.email)
        with get_session() as db, db.begin():
            account = db.scalar(select(Account).where(Account.email == email, Account.role != "Removed"))
            if account is None:
                raise ApiError(404, "No account uses this address. Ask the person to register first.")
            if db.get(PlatformAdmin, account.id) is None:
                db.add(PlatformAdmin(account_id=account.id, added_by=principal.account_id))
        return {"items": _admins(principal)}


@router.delete("/admins/{account_id}", summary="Remove a platform administrator added in the panel")
def remove_admin(account_id: int, principal: Principal = Depends(require_platform_admin)):
    from app.platform_models import PlatformAdmin
    with service():
        admins = _admins(principal)
        target = next((item for item in admins if item["account_id"] == account_id), None)
        if target is None:
            raise ApiError(404, "Not found.")
        if target["environment"]:
            raise ApiError(400, FROM_ENVIRONMENT)
        if len(admins) <= 1:
            raise ApiError(400, LAST_ADMIN)
        with get_session() as db, db.begin():
            row = db.get(PlatformAdmin, account_id)
            if row is not None:
                db.delete(row)
        return {"items": _admins(principal)}


@router.get("/overview", summary="Platform-wide figures (platform administrator)")
def overview(_: Principal = Depends(require_platform_admin)):
    from datetime import datetime, timedelta, timezone
    from app.catalog_models import CatalogSource
    from app.models import Account, Asset, Company, Finding
    week = datetime.now(timezone.utc) - timedelta(days=7)
    with service(), get_session() as db:
        count = lambda query: db.scalar(query) or 0  # noqa: E731
        return {
            "workspaces": count(select(func.count()).select_from(Company)),
            "accounts": count(select(func.count()).select_from(Account).where(Account.role != "Removed")),
            "verified_domains": count(select(func.count()).select_from(Asset).where(
                Asset.kind == "Domain", Asset.verified_at.is_not(None))),
            "findings_week": count(select(func.count()).select_from(Finding).where(
                Finding.created_at >= week, ~Finding.source_url.startswith("demo://"))),
            "catalog_sources": count(select(func.count()).select_from(CatalogSource).where(CatalogSource.enabled.is_(True))),
            "providers": auto.providers(),
        }


# -- admin console: dashboard and workspaces ------------------------------------------------------------------------

DAYS = 14


def _day(value):
    return value.date().isoformat() if hasattr(value, "date") else str(value)[:10]


@router.get("/source-health", summary="Per-source and per-job health, worker heartbeat and alert backlog (platform administrator)")
def source_health_view(_: Principal = Depends(require_platform_admin)):
    from app.source_health import summary
    with service():
        data = summary()

    def iso(value):
        return value.isoformat(timespec="seconds") if value else None
    data["worker"]["last_seen"] = iso(data["worker"]["last_seen"])
    for source in data["sources"]:
        source["last_success"] = iso(source["last_success"])
    for job in data["jobs"]:
        for field in ("last_success", "last_failure", "retry_at"):
            job[field] = iso(job[field])
    return data


@router.get("/dashboard", summary="Admin console dashboard: platform health and activity (platform administrator)")
def dashboard(_: Principal = Depends(require_platform_admin)):
    from datetime import datetime, timedelta, timezone
    from app import platform_settings as ps
    from app.account_models import LegalAcceptance
    from app.catalog_models import CatalogSource
    from app.models import Account, Asset, Company, Finding, MonitorState, SourceRun
    from app.platform_models import PlatformAdmin
    now = datetime.now(timezone.utc)
    start = (now - timedelta(days=DAYS - 1)).replace(hour=0, minute=0, second=0, microsecond=0)
    days = [(start + timedelta(days=i)).date().isoformat() for i in range(DAYS)]
    with service(), get_session() as db:
        count = lambda query: db.scalar(query) or 0  # noqa: E731
        real = ~Finding.source_url.startswith("demo://")
        findings = db.execute(select(Finding.created_at, Finding.risk_level).where(
            Finding.created_at >= start, real)).all()
        runs = db.execute(select(SourceRun.started, SourceRun.status).where(SourceRun.started >= start)).all()
        heartbeat = max(db.scalar(select(func.max(MonitorState.last_run))) or 0,
                        int(_ts(db.scalar(select(func.max(SourceRun.finished))))))
        failing = db.execute(select(CatalogSource.label, CatalogSource.location, CatalogSource.last_error).where(
            CatalogSource.enabled.is_(True), CatalogSource.last_status == "Failed").limit(10)).all()
        signups = db.execute(select(Company.name, Account.email, LegalAcceptance.accepted_at)
                             .join(Account, Account.id == LegalAcceptance.account_id)
                             .join(Company, Company.id == Account.company_id)
                             .where(Account.role == "Owner")
                             .order_by(LegalAcceptance.accepted_at.desc()).limit(8)).all()
        totals = {
            "workspaces": count(select(func.count()).select_from(Company)),
            "accounts": count(select(func.count()).select_from(Account).where(Account.role != "Removed")),
            "verified_domains": count(select(func.count()).select_from(Asset).where(
                Asset.kind == "Domain", Asset.verified_at.is_not(None))),
            "findings": count(select(func.count()).select_from(Finding).where(real)),
            "findings_week": sum(1 for created, _ in findings if _aware(created) >= now - timedelta(days=7)),
            "high_week": sum(1 for created, risk in findings
                             if risk == "HIGH" and _aware(created) >= now - timedelta(days=7)),
            "catalog_sources": count(select(func.count()).select_from(CatalogSource).where(CatalogSource.enabled.is_(True))),
            "admins": count(select(func.count()).select_from(PlatformAdmin)),
        }
    by_day = {day: {"date": day, "HIGH": 0, "MEDIUM": 0, "LOW": 0} for day in days}
    for created, risk in findings:
        point = by_day.get(_day(_aware(created)))
        if point is not None and risk in point:
            point[risk] += 1
    checks = {day: {"date": day, "ok": 0, "failed": 0} for day in days}
    for started, status in runs:
        point = checks.get(_day(_aware(started)))
        if point is not None and status in ("OK", "Failed"):
            point["ok" if status == "OK" else "failed"] += 1
    return {
        "totals": totals,
        "findings_by_day": list(by_day.values()),
        "checks_by_day": list(checks.values()),
        "worker_last_seen": datetime.fromtimestamp(heartbeat, timezone.utc).isoformat(timespec="seconds") if heartbeat else None,
        "failing_sources": [{"label": label, "location": location, "error": error} for label, location, error in failing],
        "setup": {"encryption": ps.encryption_ready(), "email": mailer.configured(), "google": google_auth.configured(),
                  "telegram": auto.telegram_ready(), **auto.providers()},
        "recent_signups": [{"workspace": name, "owner": email, "joined": iso(_aware(joined))}
                           for name, email, joined in signups],
        "operations": operations.status(),
    }


def _aware(value):
    from datetime import timezone
    return value.replace(tzinfo=timezone.utc) if value is not None and value.tzinfo is None else value


def _ts(value):
    return _aware(value).timestamp() if value is not None else 0


@router.get("/workspaces", summary="Every workspace with its size and activity (platform administrator)")
def workspaces(_: Principal = Depends(require_platform_admin)):
    from datetime import datetime, timedelta, timezone
    from app.account_models import LegalAcceptance
    from app.models import Account, Asset, Company, Finding, FindingAsset
    week = datetime.now(timezone.utc) - timedelta(days=7)
    with service(), get_session() as db:
        companies = db.execute(select(Company.id, Company.name).order_by(Company.id.desc()).limit(500)).all()
        members = dict(db.execute(select(Account.company_id, func.count()).where(Account.role != "Removed")
                                  .group_by(Account.company_id)).all())
        owners = {}
        for company_id, email in db.execute(select(Account.company_id, Account.email).where(Account.role == "Owner")
                                            .order_by(Account.id)).all():
            owners.setdefault(company_id, email)
        domains = dict(db.execute(select(Asset.company_id, func.count()).where(
            Asset.kind == "Domain", Asset.verified_at.is_not(None)).group_by(Asset.company_id)).all())
        real = ~Finding.source_url.startswith("demo://")
        totals = dict(db.execute(select(Asset.company_id, func.count(func.distinct(Finding.id)))
                                 .join(FindingAsset, FindingAsset.asset_id == Asset.id)
                                 .join(Finding, Finding.id == FindingAsset.finding_id)
                                 .where(real).group_by(Asset.company_id)).all())
        recent = dict(db.execute(select(Asset.company_id, func.count(func.distinct(Finding.id)))
                                 .join(FindingAsset, FindingAsset.asset_id == Asset.id)
                                 .join(Finding, Finding.id == FindingAsset.finding_id)
                                 .where(real, Finding.created_at >= week).group_by(Asset.company_id)).all())
        joined = dict(db.execute(select(Account.company_id, func.min(LegalAcceptance.accepted_at))
                                 .join(LegalAcceptance, LegalAcceptance.account_id == Account.id)
                                 .group_by(Account.company_id)).all())
    return {"items": [{"id": cid, "name": name, "owner": owners.get(cid), "members": members.get(cid, 0),
                       "verified_domains": domains.get(cid, 0), "findings": totals.get(cid, 0),
                       "findings_week": recent.get(cid, 0), "joined": iso(_aware(joined.get(cid)))}
                      for cid, name in companies]}


class WorkspaceDeleteIn(BaseModel):
    confirm: str = Field(min_length=1, max_length=120)


OWN_WORKSPACE = "You cannot delete the workspace your own account belongs to."
ADMIN_WORKSPACE = "A platform administrator belongs to this workspace. Remove the administrator first."
NAME_MISMATCH = "Type the workspace name exactly to confirm."


@router.delete("/workspaces/{company_id}",
               summary="Permanently delete a workspace with its accounts, assets and findings (platform administrator)")
def delete_workspace(company_id: int, payload: WorkspaceDeleteIn, principal: Principal = Depends(require_platform_admin)):
    from app.erasure import delete_workspace as erase
    from app.models import Account, Company
    if company_id == principal.company_id:
        raise ApiError(400, OWN_WORKSPACE)
    with get_session() as db:
        company = db.get(Company, company_id)
        if company is None:
            raise ApiError(404, "Not found.")
        if payload.confirm.strip() != company.name.strip():
            raise ApiError(400, NAME_MISMATCH)
        accounts = db.execute(select(Account.id, Account.email).where(Account.company_id == company_id)).all()
    if any(auto.is_platform_admin(email, account_id) for account_id, email in accounts):
        raise ApiError(400, ADMIN_WORKSPACE)
    with service(), get_session() as db, db.begin():
        try:
            result = erase(db, company_id)
        except LookupError:
            raise ApiError(404, "Not found.") from None
    return {"deleted": result}


class CatalogBulkIn(BaseModel):
    text: str = Field(min_length=1, max_length=30_000)


@router.post("/catalog/bulk", summary="Add many catalog sources at once, one per line (platform administrator)")
def bulk_catalog(payload: CatalogBulkIn, _: Principal = Depends(require_platform_admin)):
    with service():
        results = auto.bulk_add_catalog(payload.text)
    return {"items": results, "added": sum(1 for item in results if item["status"] == "added")}


# -- Release 1.26 intelligence sources (operator credentials and recorded consent) ---------------------------------

INTEL_KEYS = ("bluesky_app_password", "gitlab_token", "mastodon_token", "matrix_token")
HOST = re.compile(r"(?:https://)?([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?(?:\.[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?)+)/?", re.I)
HANDLE = re.compile(r"[a-z0-9][a-z0-9.-]{1,252}[a-z0-9]", re.I)


def intel_sources_out():
    from app import platform_settings as ps
    from app.collectors.social import matrix_rooms
    available = auto.providers()
    keys = {name: {"configured": bool(ps.get(name)), "origin": ps.origin(name)} for name in INTEL_KEYS}
    return {
        "encryption_ready": ps.encryption_ready(),
        "ready": {name: available[name] for name in ("phishing_database", "openphish", "common_crawl", "bluesky",
                                                       "gitlab_snippets", "mastodon", "matrix")},
        "openphish_approved": ps.flag("openphish_approved"),
        "common_crawl_off": ps.flag("common_crawl_off"),
        "bluesky_handle": ps.get("bluesky_handle"),
        "mastodon_instance": ps.get("mastodon_instance"),
        "matrix_homeserver": ps.get("matrix_homeserver"),
        "matrix_rooms": matrix_rooms(),
        **keys,
    }


@router.get("/intel-sources", summary="Phishing feeds, Common Crawl and operator-credentialed social sources (platform administrator)")
def get_intel_sources(_: Principal = Depends(require_platform_admin)):
    with service():
        return intel_sources_out()


class IntelSourcesIn(BaseModel):
    # Omitted = unchanged; "" removes a saved value.
    openphish_approved: bool | None = None
    common_crawl_off: bool | None = None
    bluesky_handle: str | None = Field(default=None, max_length=253)
    bluesky_app_password: str | None = Field(default=None, max_length=40)
    gitlab_token: str | None = Field(default=None, max_length=300)
    mastodon_instance: str | None = Field(default=None, max_length=253)
    mastodon_token: str | None = Field(default=None, max_length=300)
    matrix_homeserver: str | None = Field(default=None, max_length=253)
    matrix_token: str | None = Field(default=None, max_length=300)
    matrix_rooms: list[Annotated[str, Field(min_length=3, max_length=260)]] | None = Field(default=None, max_length=50)


@router.put("/intel-sources", summary="Save phishing-feed consent, Common Crawl switch and social-source credentials (platform administrator)")
def put_intel_sources(payload: IntelSourcesIn, _: Principal = Depends(require_platform_admin)):
    from app import platform_settings as ps
    from app.collectors.social import MATRIX_ROOM
    with service():
        for name in ("openphish_approved", "common_crawl_off"):
            value = getattr(payload, name)
            if value is not None:
                ps.save(name, "1" if value else "")
        if payload.bluesky_handle is not None:
            value = payload.bluesky_handle.strip().removeprefix("@")
            if value and not HANDLE.fullmatch(value):
                raise ApiError(400, "Enter the Bluesky handle such as exilens.bsky.social.")
            ps.save("bluesky_handle", value)
        if payload.bluesky_app_password is not None:
            value = payload.bluesky_app_password.strip()
            if value and not re.fullmatch(r"[a-z0-9]{4}-[a-z0-9]{4}-[a-z0-9]{4}-[a-z0-9]{4}", value):
                raise ApiError(400, "Use a Bluesky app password (xxxx-xxxx-xxxx-xxxx), never the account password.")
            ps.save("bluesky_app_password", value)
        for name in ("mastodon_instance", "matrix_homeserver"):
            value = getattr(payload, name)
            if value is not None:
                value = value.strip().lower()
                match = HOST.fullmatch(value) if value else None
                if value and not match:
                    raise ApiError(400, "Enter the server's host name, such as mastodon.social or matrix.org.")
                ps.save(name, f"https://{match.group(1)}" if match else "")
        for name in ("gitlab_token", "mastodon_token", "matrix_token"):
            value = getattr(payload, name)
            if value is not None:
                value = value.strip()
                if value and not TOKEN.fullmatch(value):
                    raise ApiError(400, "Paste the key exactly as the provider shows it.")
                ps.save(name, value)
        if payload.matrix_rooms is not None:
            rooms = list(dict.fromkeys(r.strip() for r in payload.matrix_rooms if r.strip()))
            if any(not MATRIX_ROOM.match(r) for r in rooms):
                raise ApiError(400, "Enter room IDs (!id:server) or public aliases (#name:server), one per line.")
            ps.save("matrix_rooms", "\n".join(rooms))
        return intel_sources_out()
