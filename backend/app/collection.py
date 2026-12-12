"""Per-asset source checks. Checkpoints advance only on a completed check."""
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy import func, select

from app.db import get_session
from app.models import Asset, Observation, SourceRun
from app.scope import scan_domain
from app.workspaces import member


@dataclass
class Progress:
    cursor: int | None = None
    findings: int = 0


@contextmanager
def source_check(asset_id, source, location):
    progress = Progress()
    if asset_id is None:
        yield progress
        return
    scan_domain(asset_id)
    with get_session() as db, db.begin():
        progress.cursor = db.scalar(select(func.max(SourceRun.cursor)).where(
            SourceRun.asset_id == asset_id, SourceRun.source == source,
            SourceRun.location == location, SourceRun.status == "OK"))
        record = SourceRun(asset_id=asset_id, source=source, location=location)
        db.add(record)
        db.flush()
        run_id = record.id
    status, error = "Interrupted", None
    try:
        yield progress
        status = "OK"
    except Exception as exc:
        status, error = "Failed", type(exc).__name__
        raise
    finally:
        with get_session() as db, db.begin():
            record = db.get(SourceRun, run_id)
            record.status = status
            record.error = error
            record.finished = datetime.now(timezone.utc)
            record.findings = progress.findings
            if status == "OK":
                record.cursor = progress.cursor


def collection_history(account_id):
    with get_session() as db:
        company_id = member(db, account_id).company_id
        def recent(model):
            query = (select(model).join(Asset, Asset.id == model.asset_id)
                     .where(Asset.company_id == company_id)
                     .order_by(model.id.desc()).limit(100))
            return db.scalars(query).all()
        return recent(SourceRun), recent(Observation)
