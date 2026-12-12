"""Every sample is synthetic. Never load authentic leaked credentials into a demo."""
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from app.db import get_session
from app.models import Asset
from app.scope import DEMO_DOMAIN, scan_domain
from app.workspaces import member
from app.pipeline import ingest_text


def load_workspace_demo(account_id):
    with get_session() as db, db.begin():
        owner = member(db, account_id, owner=True)
        key = dict(company_id=owner.company_id, kind="Demo", value=DEMO_DOMAIN)
        insert = sqlite_insert if db.get_bind().dialect.name == "sqlite" else postgres_insert
        db.execute(insert(Asset).values(**key, priority="Medium").on_conflict_do_nothing(
            index_elements=["company_id", "kind", "value"]))
        asset_id = db.scalar(select(Asset.id).filter_by(**key))
    return seed_demo(asset_id=asset_id)


def seed_demo(*, asset_id=None) -> int:
    domain = scan_domain(asset_id, synthetic=True)
    samples = [
        ("telegram", "Demo Telegram", "demo://telegram/101", f"Interesting domain: {domain}"),
        ("telegram", "Demo Telegram", "demo://telegram/102", f"username=training_user login page for {domain}"),
        ("pastebin", "Demo Pastebin", "demo://pastebin/201", f"Contact security@{domain}; internal systems list"),
        ("rentry", "Demo Rentry", "demo://rentry/301", f"CONFIDENTIAL PAYROLL — synthetic example only — hr@{domain}"),
        ("pastebin", "Demo Pastebin", "demo://pastebin/202", f"password=FAKE_ONLY example for it@{domain}"),
    ]
    return sum(ingest_text(source_type, source_name, url, text, asset_id=asset_id) for source_type, source_name, url, text in samples)
