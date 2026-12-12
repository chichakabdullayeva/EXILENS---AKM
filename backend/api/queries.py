"""Read-only workspace queries for the API routers.

Each query resolves the workspace from the account id through `member()` and joins through
Asset.company_id, exactly like the original implementation.
"""
from __future__ import annotations

from sqlalchemy import func, select

from app.db import get_session
from app.models import Asset, Delivery, Finding, FindingAsset
from app.workspaces import member

CHANNELS = ("telegram", "email", "webhook", "ntfy", "team")
# app/dispatch.py writes Pending, Sending, Sent and Suppressed. A failed send returns to Pending with
# an exponential backoff and an incremented attempt counter; there is no terminal "Failed" alert state.
DELIVERY_STATES = ("Pending", "Sending", "Sent", "Suppressed")


def delivery_counts(account_id: int, channel: str | None = None) -> dict[str, int]:
    with get_session() as db:
        company = member(db, account_id).company_id
        query = (select(Delivery.status, func.count())
                 .join(FindingAsset, FindingAsset.finding_id == Delivery.finding_id)
                 .join(Asset).where(Asset.company_id == company))
        if channel:
            query = query.where(Delivery.channel == channel)
        return dict(db.execute(query.group_by(Delivery.status)).all())


def retrying_count(account_id: int) -> int:
    """Deliveries waiting for a retry after at least one failed send attempt."""
    with get_session() as db:
        company = member(db, account_id).company_id
        return db.scalar(select(func.count()).select_from(Delivery)
                         .join(FindingAsset, FindingAsset.finding_id == Delivery.finding_id)
                         .join(Asset).where(Asset.company_id == company, Delivery.status == "Pending",
                                            Delivery.attempts > 0)) or 0


def delivery_list(account_id: int, channels=(), states=(), include_demo=True, limit: int = 100):
    with get_session() as db:
        company = member(db, account_id).company_id
        query = (select(Delivery, Finding.entity_masked, Finding.risk_level, Finding.source_type,
                        Finding.created_at, Finding.source_url)
                 .join(FindingAsset, FindingAsset.finding_id == Delivery.finding_id)
                 .join(Asset, Asset.id == FindingAsset.asset_id)
                 .join(Finding, Finding.id == Delivery.finding_id)
                 .where(Asset.company_id == company))
        if channels:
            query = query.where(Delivery.channel.in_(channels))
        if states:
            query = query.where(Delivery.status.in_(states))
        if not include_demo:
            query = query.where(~Finding.source_url.startswith("demo://"))
        rows = db.execute(query.order_by(Delivery.finding_id.desc(), Delivery.channel).limit(limit)).all()
        return [{
            "finding_id": d.finding_id, "channel": d.channel, "status": d.status, "attempts": d.attempts,
            "indicator": masked, "risk": risk, "source": source,
            "detected_at": created.isoformat(timespec="seconds") if created else None,
        } for d, masked, risk, source, created, _ in rows]


def asset_finding_ids(account_id: int, asset_id: int) -> set[int]:
    with get_session() as db:
        company = member(db, account_id).company_id
        return set(db.scalars(select(FindingAsset.finding_id).join(Asset, Asset.id == FindingAsset.asset_id)
                              .where(Asset.company_id == company, Asset.id == asset_id)))
