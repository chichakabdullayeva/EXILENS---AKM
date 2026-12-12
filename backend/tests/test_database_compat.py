import os
import sqlite3

import pytest
from sqlalchemy import Column, ForeignKey, Integer, MetaData, String, Table, inspect, select
from sqlalchemy.exc import IntegrityError

from app import workspaces as ws
from app.cases import case_view, save_case
from app.context_models import Evidence
from app.db import get_session, init_db
from app.models import Asset, Base, Company, Delivery, DomainProof, Finding, FindingAsset, Observation, SchemaVersion
from app.pipeline import ingest_text
from app.workspace_monitoring import save_workspace_source, set_workspace_source_enabled, workspace_monitoring
from postgres_target import URL_ENV


def test_fresh_init_creates_all_tables(empty_database):
    assert inspect(empty_database).get_table_names() == []
    init_db()
    assert set(inspect(empty_database).get_table_names()) == set(Base.metadata.tables)


def test_repeated_init_is_idempotent(verified_workspace):
    tenant = verified_workspace()
    init_db()
    init_db()
    with get_session() as db:
        assert db.scalars(select(SchemaVersion.id)).all() == [1]
        assert db.execute(select(Asset.id, Asset.company_id, Asset.value)).all() == [
            (tenant.asset, tenant.company, tenant.domain)]
    assert ws.workspace_view(tenant.owner)[0] == "compat"


def test_dialect_matches_configured_backend(database, tmp_path):
    with database.connect() as conn:
        if URL_ENV in os.environ:
            assert conn.dialect.name == "postgresql"
            assert 170000 <= int(conn.exec_driver_sql("SHOW server_version_num").scalar_one()) < 180000
            assert conn.exec_driver_sql("SELECT current_database(), current_user").one() == (
                database.url.database, "exilens_test_runner")
        else:
            assert conn.dialect.name == "sqlite"
            files = {kind: path for _, kind, path in conn.exec_driver_sql("PRAGMA database_list") if kind != "temp"}
            assert set(files) == {"main"}
            assert os.path.samefile(files["main"], database.url.database)
            assert tmp_path.samefile(os.path.dirname(files["main"]))


def test_legacy_rows_assigned_to_historical_companies(empty_database):
    kinds = ("demo", "live", "live")
    with empty_database.begin() as conn:
        Finding.__table__.create(conn)
        for index, kind in enumerate(kinds):
            address = f"demo://archive/{index}" if kind == "demo" else f"https://history.example/{index}"
            conn.execute(Finding.__table__.insert().values(
                fingerprint=f"{index:064x}", source_type="paste", source_name="Archive", source_url=address,
                entity_type="email", entity_masked="op***@history.example", entity_sha256=f"{index+10:064x}",
                matched_domain="history.example", risk_score=60, risk_level="MEDIUM", reason="Synthetic archive"))
        original = conn.execute(select(Finding.__table__).order_by(Finding.id)).all()

    for _ in range(2):
        init_db()
        with get_session() as db:
            assert db.execute(select(Finding.__table__).order_by(Finding.id)).all() == original
            links = db.execute(select(FindingAsset.finding_id, Company.name, Asset.value, Asset.verified_at)
                               .select_from(FindingAsset).join(Asset).join(Company)
                               .order_by(FindingAsset.finding_id)).all()
            assert links == [(row.id, "Historical demo" if kind == "demo" else "Historical findings",
                              "history.example", None) for row, kind in zip(original, kinds, strict=True)]
            assert sorted(db.scalars(select(Company.name))) == ["Historical demo", "Historical findings"]
            assert len(db.scalars(select(Asset.id)).all()) == 2
            assert db.scalars(select(SchemaVersion.id)).all() == [1]
    owner = ws.register("Historical findings", "owner@new.example", "sample-test-password")
    assert ws.workspace_view(owner)[2:] == ([], [])


def test_archive_legacy_registry_renames_table(empty_database):
    legacy = MetaData()
    assets = Table("assets", legacy, Column("id", Integer, primary_key=True),
                   Column("organization_id", Integer), Column("asset_type", String(20)),
                   Column("identifier", String(254)))
    notes = Table("registry_notes", legacy, Column("id", Integer, primary_key=True),
                  Column("asset_id", ForeignKey(assets.c.id)))
    with empty_database.begin() as conn:
        legacy.create_all(conn)
        legacy_id = conn.scalar(assets.insert().values(organization_id=7, asset_type="Domain",
                                                        identifier="archived.example").returning(assets.c.id))
        conn.execute(notes.insert().values(asset_id=legacy_id))

    for _ in range(2):
        init_db()
        with empty_database.connect() as conn:
            assert conn.exec_driver_sql("SELECT id, organization_id, asset_type, identifier "
                                        "FROM legacy_registry_assets").all() == [
                (legacy_id, 7, "Domain", "archived.example")]
            assert conn.execute(select(notes.c.asset_id)).scalars().all() == [legacy_id]
            assert conn.execute(select(Asset.id)).all() == []
            inspector = inspect(conn)
            actual = {(table, tuple(ref["constrained_columns"]), ref["referred_table"],
                       tuple(ref["referred_columns"])) for (_, table), refs in inspector.get_multi_foreign_keys().items()
                      for ref in refs}
            expected = {(table.name, (fk.parent.name,), fk.column.table.name, (fk.column.name,))
                        for table in Base.metadata.tables.values() for fk in table.foreign_keys}
            assert actual == expected | {("registry_notes", ("asset_id",), "legacy_registry_assets", ("id",))}
            if conn.dialect.name == "postgresql":
                for table in ("legacy_registry_assets", "assets"):
                    assert inspector.get_pk_constraint(table)["name"] == table + "_pkey"
                    assert conn.exec_driver_sql("SELECT pg_get_serial_sequence(%s, 'id')::regclass "
                                                "= %s::regclass", (table, table + "_id_seq")).scalar_one()

    with empty_database.connect() as conn:
        if conn.dialect.name == "sqlite":
            conn.exec_driver_sql("PRAGMA foreign_keys = ON")
        with pytest.raises(IntegrityError) as violation:
            conn.execute(DomainProof.__table__.insert().values(domain="missing.example", asset_id=legacy_id))
        if conn.dialect.name == "postgresql":
            assert violation.value.orig.sqlstate == "23503"
        else:
            assert violation.value.orig.sqlite_errorcode == sqlite3.SQLITE_CONSTRAINT_FOREIGNKEY


def test_workspace_source_upsert_idempotent(verified_workspace):
    tenant = verified_workspace()
    source = (tenant.owner, tenant.asset, "telegram", "public_channel")
    save_workspace_source(*source)
    saved, = workspace_monitoring(tenant.owner)[0]
    set_workspace_source_enabled(tenant.owner, saved.id, False)
    assert workspace_monitoring(tenant.owner)[0][0].enabled is False
    save_workspace_source(*source)
    restored, = workspace_monitoring(tenant.owner)[0]
    assert (restored.id, restored.enabled, restored.asset_id) == (saved.id, True, tenant.asset)


def test_finding_insert_on_conflict_returns_or_queries(verified_workspace):
    tenant = verified_workspace()
    sample = ("paste", "sample", "https://paste.rs/compat", f"user@{tenant.domain}")
    assert ingest_text(*sample, asset_id=tenant.asset) == 2
    before = {row.entity_type: row.id for row in ws.workspace_view(tenant.owner)[3]}
    assert set(before) == {"email", "domain"}
    assert ingest_text(*sample, asset_id=tenant.asset, visibility="public") == 0
    assert {row.entity_type: row.id for row in ws.workspace_view(tenant.owner)[3]} == before
    with get_session() as db:
        observation = db.scalars(select(Observation.id)).one()
        for finding_id in before.values():
            assert db.execute(select(Evidence.observation_id, Evidence.visibility)
                              .where(Evidence.finding_id == finding_id).order_by(Evidence.id)).all() == [
                (observation, "unknown"), (observation, "public")]


def test_delivery_upsert_on_conflict_do_nothing(verified_workspace):
    tenant = verified_workspace()
    sample = ("forum", "sample", "https://forum.example/alert", f"CONFIDENTIAL auditor@{tenant.domain}")
    assert ingest_text(*sample, asset_id=tenant.asset, visibility="public") > 0
    with get_session() as db, db.begin():
        email = db.scalars(select(Finding.id).where(Finding.entity_type == "email")).one()
        rows = {r.channel: r for r in db.scalars(select(Delivery).where(Delivery.finding_id == email))}
        assert set(rows) == {"email", "telegram", "webhook"}
        rows["telegram"].status, rows["telegram"].attempts = "Sent", 2
        rows["webhook"].status, rows["webhook"].due = "Suppressed", 99
    assert ingest_text(*sample, asset_id=tenant.asset, visibility="public") == 0
    with get_session() as db:
        assert db.execute(select(Delivery.channel, Delivery.status, Delivery.attempts, Delivery.due)
                          .where(Delivery.finding_id == email).order_by(Delivery.channel)).all() == [
            ("email", "Pending", 0, 0), ("telegram", "Sent", 2, 0), ("webhook", "Pending", 0, 0)]


def test_findings_isolated_between_tenants(verified_workspace):
    alpha, beta = verified_workspace("alpha"), verified_workspace("beta")
    for tenant in (alpha, beta):
        assert ingest_text("paste", "sample", "https://paste.rs/scoped", f"user@{tenant.domain}",
                           asset_id=tenant.asset) == 2
    alpha_rows, beta_rows = (ws.workspace_view(t.owner)[3] for t in (alpha, beta))
    for tenant, rows in ((alpha, alpha_rows), (beta, beta_rows)):
        assert {(f.matched_domain, f.entity_type) for f in rows} == {
            (tenant.domain, "email"), (tenant.domain, "domain")}
    assert {r.id for r in alpha_rows}.isdisjoint(r.id for r in beta_rows)


def test_sources_isolated_between_tenants(verified_workspace):
    alpha, beta = verified_workspace("alpha"), verified_workspace("beta")
    save_workspace_source(alpha.owner, alpha.asset, "telegram", "alpha_channel")
    source, = workspace_monitoring(alpha.owner)[0]
    with pytest.raises(ValueError, match="Asset is unavailable"):
        save_workspace_source(beta.owner, alpha.asset, "telegram", "other_channel")
    with pytest.raises(ValueError, match="source is unavailable"):
        set_workspace_source_enabled(beta.owner, source.id, False)
    assert workspace_monitoring(beta.owner)[0] == []
    assert [(row.id, row.enabled) for row in workspace_monitoring(alpha.owner)[0]] == [(source.id, True)]


def test_cases_isolated_between_tenants(verified_workspace):
    alpha, beta = verified_workspace("alpha"), verified_workspace("beta")
    assert ingest_text("paste", "sample", "https://paste.rs/case", alpha.domain, asset_id=alpha.asset) == 1
    finding, = ws.workspace_view(alpha.owner)[3]
    case = save_case(alpha.owner, "Alpha case", "Investigating", "Open", alpha.owner, [finding.id])
    with pytest.raises(ValueError, match="Evidence unavailable"):
        save_case(beta.owner, "Foreign case", "Investigating", "Open", beta.owner, [finding.id])
    assert case_view(alpha.owner)[2] == [(case, finding.id)]
    assert case_view(beta.owner)[:3] == ([], [], [])
