"""Versioned, additive upgrade from the single-domain schema."""
from sqlalchemy import inspect, select
from sqlalchemy.orm import Session

from app.models import Asset, Company, Finding, FindingAsset, SchemaVersion


def archive_legacy_registry(connection):
    inspector = inspect(connection)
    if not inspector.has_table("assets"):
        return
    columns = {column["name"] for column in inspector.get_columns("assets")}
    if not {"organization_id", "asset_type", "identifier"} <= columns:
        return
    connection.exec_driver_sql("ALTER TABLE assets RENAME TO legacy_registry_assets")
    if connection.dialect.name == "postgresql":
        connection.exec_driver_sql(
            "ALTER INDEX IF EXISTS assets_pkey RENAME TO legacy_registry_assets_pkey"
        )
        connection.exec_driver_sql(
            "ALTER SEQUENCE IF EXISTS assets_id_seq RENAME TO legacy_registry_assets_id_seq"
        )


def migrate_workspaces(connection):
    with Session(bind=connection) as db:
        if db.get(SchemaVersion, 1):
            return
        archives = {}
        assets = {}
        rows = db.execute(select(Finding.id, Finding.matched_domain, Finding.source_url))
        for finding_id, domain, url in rows:
            name = "Historical demo" if url.startswith("demo://") else "Historical findings"
            if name not in archives:
                company = Company(name=name)
                db.add(company)
                db.flush()
                archives[name] = company.id
            key = (name, domain)
            if key not in assets:
                asset = Asset(company_id=archives[name], kind="Domain", value=domain, priority="Medium")
                db.add(asset)
                db.flush()
                assets[key] = asset.id
            db.add(FindingAsset(finding_id=finding_id, asset_id=assets[key]))
        db.add(SchemaVersion(id=1))
        db.flush()
