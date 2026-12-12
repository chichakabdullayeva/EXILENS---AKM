import pytest
from sqlalchemy import func, select

from app import workspaces as ws
from app.collectors.demo import seed_demo
from app.config import get_settings
from app.db import engine, get_session, init_db
from app.models import Company, Finding, FindingAsset
from app.reporting import report_rows, export_csv


def test_two_companies(database, monkeypatch):
    alba = ws.register("Alba", "owner@alba.example", "alba-test-password")
    boreal = ws.register("Boreal", "owner@boreal.example", "boreal-test-password")
    assert ws.login("OWNER@ALBA.EXAMPLE", "alba-test-password") == alba
    with pytest.raises(ValueError):
        ws.login("owner@alba.example", "wrong")
    with pytest.raises(ValueError):
        ws.register("Duplicate", "owner@alba.example", "another-test-password")
    a = ws.add_asset(alba, "Domain", "ALBA.example.", "Critical")
    b = ws.add_asset(boreal, "Domain", "boreal.example", "Low")
    mail = ws.add_asset(alba, "Email", "OPS@alba.example", "High")
    ws.add_asset(boreal, "IP", "192.0.2.1", "Low")
    ws.add_asset(alba, "Key identifier", "billing key label", "High")
    with pytest.raises(ValueError):
        ws.add_asset(alba, "Domain", "alba.example", "High")
    with pytest.raises(ValueError):
        ws.set_priority(boreal, a, "Critical")
    with pytest.raises(ValueError):
        ws.verify_domain(alba, b)
    with pytest.raises(ValueError):
        seed_demo(asset_id=a)
    with pytest.raises(ValueError):
        ws.verify_domain(alba, mail)
    ws.set_priority(boreal, b, "High")
    dns = {}
    monkeypatch.setattr(ws, "txt_records", lambda name: dns.get(name, []))
    with pytest.raises(ValueError):
        ws.verify_domain(alba, a)
    for user, domain, asset in [(alba, "alba.example", a), (boreal, "boreal.example", b)]:
        saved = next(item for item in ws.workspace_view(user)[2] if item.id == asset)
        dns["_exilens." + domain] = [("exilens=" + saved.challenge).encode()]
        ws.verify_domain(user, asset)
        ws.verify_domain(user, asset)
        assert seed_demo(asset_id=asset) > 0
        assert seed_demo(asset_id=asset) == 0
    other_claim = ws.add_asset(boreal, "Domain", "alba.example", "Low")
    with pytest.raises(ValueError):
        ws.verify_domain(boreal, other_claim)
    for user, domain in [(alba, "alba.example"), (boreal, "boreal.example")]:
        findings = ws.workspace_view(user)[3]
        data = export_csv(report_rows(findings, {"LOW", "MEDIUM", "HIGH"}, {"telegram", "rentry", "pastebin"}))
        foreign_domain = "boreal.example" if user == alba else "alba.example"
        assert domain.encode() in data and foreign_domain.encode() not in data
        assert findings and {f.matched_domain for f in findings} == {domain}
    assert next(i for i in ws.workspace_view(boreal)[2] if i.id == b).priority == "High"
    ws.add_analyst(alba, "analyst@alba.example", "analyst-test-password")
    analyst = ws.login("analyst@alba.example", "analyst-test-password")
    assert ws.workspace_view(analyst)[:2] == ("Alba", "Analyst")
    with pytest.raises(ValueError):
        ws.set_priority(analyst, a, "Low")
    with pytest.raises(ValueError):
        ws.add_analyst(analyst, "new@alba.example", "new-test-password")
    with get_session() as db:
        assert db.scalar(select(func.count()).select_from(Company).where(Company.name == "Duplicate")) == 0

@pytest.mark.sqlite_only
def test_upgrade_preserves_and_isolates_legacy_rows(monkeypatch, tmp_path):
    from app.models import Asset, SchemaVersion
    from app.pipeline import ingest_text

    monkeypatch.setenv("DATABASE_URL", f"sqlite:///{tmp_path / 'legacy.db'}")
    monkeypatch.setenv("WEBHOOK_URL", "")
    get_settings.cache_clear()
    engine.cache_clear()
    try:
        # Build only the table present in the original release.
        Finding.__table__.create(engine())
        assert seed_demo() > 0
        domain = get_settings().target_domain
        assert ingest_text("paste", "sample", "https://example.test/1", domain) == 1
        init_db()
        init_db()
        with get_session() as db:
            total = db.scalar(select(func.count()).select_from(Finding))
            assert db.scalar(select(func.count()).select_from(FindingAsset)) == total
            assert set(db.scalars(select(Company.name))) == {"Historical demo", "Historical findings"}
            assert db.get(SchemaVersion, 1)
            assert all(a.verified_at is None for a in db.scalars(select(Asset)))
        user = ws.register("Historical demo", "owner@new.example", "another-test-password")
        assert ws.workspace_view(user)[2:] == ([], [])
    finally:
        engine().dispose()
        engine.cache_clear()
        get_settings.cache_clear()
