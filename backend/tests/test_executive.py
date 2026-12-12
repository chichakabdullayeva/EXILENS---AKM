"""Executive summary (app.executive, /api/v1/reports/executive and executive.pdf)."""
from datetime import datetime, timedelta, timezone

from test_api import api, ingest, sign_up, two_tenants, verified_domain  # noqa: F401  (fixtures/helpers)


def backdate(url, days):
    """Move the findings found at `url` back by `days` (the previous period)."""
    from sqlalchemy import update
    from app.db import get_session
    from app.models import Finding
    when = datetime.now(timezone.utc) - timedelta(days=days)
    with get_session() as db, db.begin():
        db.execute(update(Finding).where(Finding.source_url == url).values(created_at=when))


def test_the_period_is_compared_with_the_one_before(two_tenants):
    owner_a, owner_b, asset_a, _ = two_tenants
    old = "https://pastebin.com/raw/old11111"
    ingest(asset_a, "status page northwind.example", url=old)
    backdate(old, 40)                                                # previous 30-day period
    backdate("https://pastebin.com/raw/abc12345", 40)               # the fixture's leak, also previous period
    ingest(asset_a, "dump:\nops@northwind.example:NOT_A_REAL_SECRET", url="https://t.me/leak_hub/5", source="telegram")
    reply = owner_a.get("/api/v1/reports/executive", params={"days": 30})
    assert reply.status_code == 200, reply.text
    body = reply.json()
    assert body["company"] == "Northwind" and body["period"]["days"] == 30
    assert body["current"]["findings"] >= 1 and body["current"]["secrets"] >= 1
    assert body["previous"]["findings"] >= 2
    assert body["posture"]["level"] in ("Critical", "Elevated") and body["posture"]["trend"] in (
        "Worsening", "Stable", "Improving")
    assert body["messages"][0]["text"].startswith("New findings")
    assert any(a["kind"] == "credential" for a in body["actions"])        # first playbook step for the credential
    assert len(body["daily"]) == 30
    assert "NOT_A_REAL_SECRET" not in reply.text                        # masked only
    # The other workspace sees only its own data.
    other = owner_b.get("/api/v1/reports/executive").json()
    assert other["company"] == "Contoso" and "northwind" not in str(other["top_findings"])


def test_rejected_findings_are_not_counted_as_risk(two_tenants):
    owner_a, _, asset_a, _ = two_tenants
    findings = owner_a.get("/api/v1/findings").json()["items"]
    for finding in findings:
        reply = owner_a.post(f"/api/v1/findings/{finding['id']}/review",
                             json={"decision": "Rejected", "note": "test account", "expected_revision": 0})
        assert reply.status_code == 200, reply.text
    body = owner_a.get("/api/v1/reports/executive", params={"days": 7}).json()
    assert body["current"]["findings"] == 0 and body["current"]["dismissed"] == len(findings)
    assert body["posture"]["level"] == "Low" and body["actions"] == []


def test_open_incidents_appear_with_their_cluster(two_tenants):
    owner_a, _, asset_a, _ = two_tenants
    leak = "admin@northwind.example password=NOT_A_REAL_SECRET"
    ingest(asset_a, leak, url="https://t.me/leak_hub/9", source="telegram")
    ingest(asset_a, leak, url="https://pastebin.com/raw/admin123")
    body = owner_a.get("/api/v1/reports/executive").json()
    assert body["open_incidents"] >= 1
    assert body["incidents"][0]["display_id"].startswith("EX-")
    assert any("several places" in m["text"] for m in body["messages"])


def test_executive_pdf_and_period_validation(two_tenants):
    owner_a, *_ = two_tenants
    pdf = owner_a.get("/api/v1/reports/executive.pdf", params={"days": 90})
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    assert pdf.headers["content-disposition"].startswith('attachment; filename="exilens-executive-')
    assert b"hunter2" not in pdf.content
    assert owner_a.get("/api/v1/reports/executive", params={"days": 12}).status_code == 400


def test_executive_summary_needs_a_session(api):
    assert api.get("/api/v1/reports/executive").status_code == 401


def test_demo_data_and_missing_verification_are_flagged(api):
    from app.executive_pdf import notices
    sign_up(api)
    assert api.post("/api/v1/settings/demo").status_code in (200, 201)
    body = api.get("/api/v1/reports/executive", params={"include_demo": True}).json()
    assert body["demo"]["only"] is True and body["demo"]["findings"] >= 1
    assert body["coverage"]["verified_domains"] == 0
    warnings = notices(body)
    assert warnings[0].startswith("SYNTHETIC DEMO DATA") and "No domain is verified" in warnings[1]
    pdf = api.get("/api/v1/reports/executive.pdf", params={"include_demo": True})
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    # Leaving demo data out leaves nothing to mistake for a real exposure.
    real = api.get("/api/v1/reports/executive", params={"include_demo": False}).json()
    assert real["demo"] == {"findings": 0, "only": False} and real["current"]["findings"] == 0
