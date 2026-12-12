from types import SimpleNamespace

from app import dispatch, workspaces
from app.assessment import record_review
from app.cases import case_view
from app.db import get_session
from app.models import Delivery
from app.pipeline import ingest_text


def test_priority_findings_are_queued_and_telegram_retries(database, monkeypatch):
    domain = "notifications.example"
    owner = workspaces.register("Notification team", f"owner@{domain}", "sample-test-password")
    asset_id = workspaces.add_asset(owner, "Domain", domain, "High")
    asset = workspaces.workspace_view(owner)[2][0]
    monkeypatch.setattr(workspaces, "txt_records", lambda _: [f"exilens={asset.challenge}".encode()])
    workspaces.verify_domain(owner, asset_id)

    ingest_text("forum", "Forum", "https://forum.example/mention", domain, asset_id=asset_id, visibility="public")
    ingest_text("forum", "Forum", "https://forum.example/review", f"CONFIDENTIAL auditor@{domain}",
                asset_id=asset_id, visibility="public")
    ingest_text("forum", "Forum", "https://forum.example/test", f"CONFIDENTIAL tester@{domain}",
                asset_id=asset_id, visibility="public", environment="test")
    findings = workspaces.workspace_view(owner)[3]
    mention = next(f for f in findings if f.source_url.endswith("/mention"))
    email = next(f for f in findings if f.source_url.endswith("/review") and f.entity_type == "email")
    fixture = next(f for f in findings if f.source_url.endswith("/test") and f.entity_type == "email")
    with get_session() as db:
        assert db.get(Delivery, (mention.id, "telegram")) is None
        assert db.get(Delivery, (email.id, "telegram")).status == "Pending"
        assert db.get(Delivery, (fixture.id, "telegram")) is None

    record_review(owner, mention.id, "Confirmed", "Relevant public reference", 0)
    record_review(owner, email.id, "Rejected", "Fortuitous match", 0)
    assert not case_view(owner)[0]
    monkeypatch.setenv("TEST_NOTIFY_BOT", "fake-token")
    attempts = []

    def post(url, *, json, timeout, allow_redirects):
        assert url.endswith("/sendMessage") and timeout == 10 and not allow_redirects
        attempts.append(json)
        return SimpleNamespace(status_code=200, json=lambda: {"ok": len(attempts) > 1})

    monkeypatch.setattr(dispatch.requests, "post", post)
    routes = {"telegram": {"token_env": "TEST_NOTIFY_BOT", "chat": "123"}}
    now = 1_900_000_000
    assert dispatch.deliver(asset.company_id, routes, now) == 0
    with get_session() as db:
        assert db.get(Delivery, (email.id, "telegram")).status == "Suppressed"
        pending = db.get(Delivery, (mention.id, "telegram"))
        assert (pending.status, pending.attempts, pending.due) == ("Pending", 1, now + 60)
    assert dispatch.deliver(asset.company_id, routes, now + 59) == 0
    assert dispatch.deliver(asset.company_id, routes, now + 60) == 1
    assert dispatch.deliver(asset.company_id, routes, now + 61) == 0
    first_step = "Open the source and confirm whether it concerns your organisation."
    assert attempts == [{"chat_id": "123",
                         "text": f"EXILENS priority finding #{mention.id}: {domain}\nFirst step: {first_step}"}] * 2


def test_alerts_without_a_destination_are_settled_instead_of_waiting(database, monkeypatch):
    domain = "unrouted.example"
    owner = workspaces.register("Unrouted team", f"owner@{domain}", "sample-test-password")
    asset_id = workspaces.add_asset(owner, "Domain", domain, "High")
    asset = workspaces.workspace_view(owner)[2][0]
    monkeypatch.setattr(workspaces, "txt_records", lambda _: [f"exilens={asset.challenge}".encode()])
    workspaces.verify_domain(owner, asset_id)
    ingest_text("forum", "Forum", "https://forum.example/leak", f"CONFIDENTIAL auditor@{domain}",
                asset_id=asset_id, visibility="public")
    email = next(f for f in workspaces.workspace_view(owner)[3] if f.entity_type == "email")
    with get_session() as db:
        assert {d.channel: d.status for d in db.query(Delivery).filter_by(finding_id=email.id)} == {
            "webhook": "Pending", "telegram": "Pending", "email": "Pending"}

    # Only the workspace's own routes count; another workspace's email route does not carry this alert.
    routes = {str(asset.company_id): {"telegram": {"workspace_bot": 1}}, str(asset.company_id + 1): {"email": {}}}
    assert dispatch.suppress_unrouted(routes) == 2
    with get_session() as db:
        assert {d.channel: d.status for d in db.query(Delivery).filter_by(finding_id=email.id)} == {
            "webhook": "Suppressed", "telegram": "Pending", "email": "Suppressed"}
    assert dispatch.suppress_unrouted(routes) == 0
