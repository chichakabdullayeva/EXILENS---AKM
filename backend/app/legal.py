"""Terms of Service and Privacy Policy consent. The texts are served by the web app (/terms, /privacy)."""
from datetime import datetime, timezone

from app.account_models import LegalAcceptance
from app.db import get_session

VERSION = "2026-11-27"
REQUIRED = "Accept the Terms of Service and Privacy Policy to continue."


def record(account_id, version=VERSION):
    with get_session() as db, db.begin():
        row = db.get(LegalAcceptance, account_id) or LegalAcceptance(account_id=account_id)
        row.version, row.accepted_at = version, datetime.now(timezone.utc)
        db.add(row)


def accepted(account_id):
    with get_session() as db:
        row = db.get(LegalAcceptance, account_id)
        return {"version": row.version, "accepted_at": row.accepted_at} if row else None
