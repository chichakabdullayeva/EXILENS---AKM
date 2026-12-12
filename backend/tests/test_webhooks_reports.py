"""Workspace webhooks and the weekly exposure report. The SSRF policy runs for real against substituted DNS and an
in-memory socket; webhook endpoints and Telegram are always substituted."""
import hashlib
import hmac
import io
import json
from datetime import datetime, timezone
from http.client import parse_headers
from unittest.mock import Mock

import dns.resolver
import pytest
from cryptography.fernet import Fernet
from sqlalchemy import select

from test_api import PASSWORD, api, sign_in, sign_up, two_tenants, verified_domain  # noqa: F401
from test_forum_http import V4, answers, wire  # noqa: F401

HOOK = "https://hooks.example/services/T000/B000/token-not-real-123"


@pytest.fixture
def encryption(monkeypatch):
    monkeypatch.setenv("EXILENS_PLATFORM_ENCRYPTION_KEY", Fernet.generate_key().decode())


@pytest.fixture
def public_dns(monkeypatch):
    def resolve(name, **_):
        return answers("10.0.0.7") if name.startswith("internal.") else answers(V4)
    monkeypatch.setattr(dns.resolver, "resolve_name", resolve)


@pytest.fixture
def endpoint(monkeypatch):
    """Record every webhook POST instead of sending it."""
    from app import webhooks
    calls = []

    def fake(url, payload, secret):
        calls.append((url, payload, secret))
        if getattr(fake, "fail", None):
            raise ValueError(fake.fail)
    monkeypatch.setattr(webhooks, "post", fake)
    return fake, calls


def public_ingest(asset_id, url, text):
    from app.pipeline import ingest_text
    return ingest_text("pastebin", "Synthetic paste", url, text, asset_id=asset_id, visibility="public")


def test_post_is_pinned_signed_and_refuses_redirects(monkeypatch, wire):  # noqa: F811
    from app import webhooks
    raw, tls, wrap = wire
    monkeypatch.setattr(dns.resolver, "resolve_name", lambda *a, **kw: answers(V4))
    raw.getpeername.return_value = (V4, 443)
    assert webhooks.post(HOOK, {"text": "hello"}, "shared-secret") == 200
    raw.connect.assert_called_once_with((V4, 443))
    wrap.assert_called_once_with(raw, server_hostname="hooks.example")
    request = io.BytesIO(tls.sendall.call_args_list[0].args[0] + b"".join(
        c.args[0] for c in tls.sendall.call_args_list[1:]))
    assert request.readline() == b"POST /services/T000/B000/token-not-real-123 HTTP/1.1\r\n"
    headers = parse_headers(request)
    body = request.read()
    assert json.loads(body) == {"text": "hello"}
    expected = hmac.new(b"shared-secret", headers["X-EXILENS-Timestamp"].encode() + b"." + body,
                        hashlib.sha256).hexdigest()
    assert headers["X-EXILENS-Signature"] == "sha256=" + expected

    tls.makefile.return_value = io.BytesIO(b"HTTP/1.1 302 Found\r\nLocation: https://10.0.0.1/\r\n"
                                           b"Content-Length: 0\r\n\r\n")
    with pytest.raises(ValueError, match="HTTP 302"):
        webhooks.post(HOOK, {"text": "hello"}, "shared-secret")
    assert raw.connect.call_count == 2          # the redirect target was never contacted


@pytest.mark.parametrize("url", [
    "http://hooks.example/x", "https://127.0.0.1/x", "https://10.1.2.3/x", "https://localhost/x",
    "https://hooks.example:8443/x", "https://user@hooks.example/x", "https://internal.example/x",
])
def test_webhook_destinations_must_be_public_https(api, monkeypatch, encryption, public_dns, url):
    sign_up(api)
    response = api.put("/api/v1/integrations/webhook", json={"url": url})
    assert response.status_code == 400
    assert response.json()["error"]["message"] == (
        "Use a public HTTPS webhook URL on port 443. All destination addresses must be public.")
    assert api.get("/api/v1/integrations/webhook").json() == {"configured": False, "last_sent": None,
                                                              "created_at": None}


def test_webhook_is_encrypted_tested_and_owner_only(two_tenants, encryption, public_dns, endpoint):
    owner_a, owner_b, _, _ = two_tenants
    fake, calls = endpoint
    saved = owner_a.put("/api/v1/integrations/webhook", json={"url": HOOK})
    assert saved.status_code == 200, saved.text
    body = saved.json()
    assert body["configured"] and body["host"] == "hooks.example" and body["enabled"]
    assert len(body["signing_secret"]) >= 40 and "url" not in body
    status = owner_a.get("/api/v1/integrations/webhook").json()
    assert "signing_secret" not in status and "token-not-real" not in json.dumps(status)

    from app.db import get_session
    from app.notification_models import WorkspaceWebhook
    with get_session() as db:
        stored = db.scalars(select(WorkspaceWebhook)).one()
        assert "token-not-real" not in stored.url and body["signing_secret"] not in stored.secret

    tested = owner_a.post("/api/v1/integrations/webhook/test")
    assert tested.status_code == 200 and tested.json()["last_status"] == "Sent"
    assert calls[-1][0] == HOOK and calls[-1][2] == body["signing_secret"]
    assert calls[-1][1]["event"] == "test" and "Northwind" in calls[-1][1]["text"]

    fake.fail = "The webhook answered HTTP 500."
    failed = owner_a.post("/api/v1/integrations/webhook/test")
    assert failed.status_code == 502 and failed.json()["error"]["message"] == "The webhook answered HTTP 500."
    state = owner_a.get("/api/v1/integrations/webhook").json()
    assert state["last_status"] == "Failed" and state["last_error"] == "The webhook answered HTTP 500."

    assert owner_b.get("/api/v1/integrations/webhook").json()["configured"] is False      # tenant isolation
    assert owner_b.post("/api/v1/integrations/webhook/test").status_code == 404
    assert owner_a.patch("/api/v1/integrations/webhook", json={"enabled": False}).json()["enabled"] is False
    assert owner_a.post("/api/v1/settings/analysts", json={"email": "analyst@northwind.example",
                                                           "password": PASSWORD}).status_code == 201
    analyst = owner_a.new()
    assert sign_in(analyst, "analyst@northwind.example").status_code == 200
    assert analyst.get("/api/v1/integrations/webhook").status_code == 403
    assert analyst.put("/api/v1/integrations/webhook", json={"url": HOOK}).status_code == 403
    assert owner_a.delete("/api/v1/integrations/webhook").json() == {"configured": False}


def test_alerts_reach_the_webhook_masked_and_history_is_not_replayed(api, monkeypatch, encryption, public_dns,
                                                                      endpoint):
    from app.dispatch import deliver
    from app.models import Delivery
    from app.workspace_monitoring import with_workspace_monitoring
    _, calls = endpoint
    sign_up(api)
    asset_id = verified_domain(api, monkeypatch)
    company = api.get("/api/v1/auth/session").json()["account"]
    company_id = next(iter(with_workspace_monitoring({}, telegram_enabled=False)["notifications"]), None)
    assert company_id is None                          # no route before a webhook exists
    assert public_ingest(asset_id, "https://pastebin.com/raw/old11111",
                         "old leak ops@northwind.example password=NOT-REAL-old-123") > 0
    assert api.put("/api/v1/integrations/webhook", json={"url": HOOK}).status_code == 200
    assert public_ingest(asset_id, "https://pastebin.com/raw/new22222",
                         "new leak ceo@northwind.example password=NOT-REAL-new-456") > 0

    routes = with_workspace_monitoring({}, telegram_enabled=False)["notifications"]
    [(company_id, route)] = routes.items()
    assert route == {"webhook": {"workspace_webhook": True}}
    assert deliver(int(company_id), route, now=2**40) >= 1
    findings = [payload["finding"] for _, payload, _ in calls]
    assert {item["indicator"] for item in findings} == {"ce***@northwind.example"}
    assert all(item["domain"] == "northwind.example" for item in findings)
    assert "NOT-REAL" not in json.dumps([payload for _, payload, _ in calls])
    from app.db import get_session
    with get_session() as db:
        states = {status for status in db.scalars(select(Delivery.status).where(Delivery.channel == "webhook"))}
    assert states == {"Sent", "Suppressed"}            # the older finding was not replayed
    assert company["role"] == "Owner"


def test_next_due_is_the_following_monday_morning():
    from app.weekly_report import next_due
    sunday = int(datetime(2026, 11, 29, 20, 0, tzinfo=timezone.utc).timestamp())
    monday_due = int(datetime(2026, 11, 30, 6, 0, tzinfo=timezone.utc).timestamp())
    assert next_due(sunday) == monday_due
    assert next_due(monday_due) == monday_due + 7 * 86400
    assert next_due(monday_due - 1) == monday_due


def test_weekly_report_is_scheduled_masked_and_sent_once(api, monkeypatch, encryption, public_dns, endpoint):
    from app import weekly_report
    fake, calls = endpoint
    sign_up(api)
    asset_id = verified_domain(api, monkeypatch)
    public_ingest(asset_id, "https://pastebin.com/raw/week3333", "dump ops@northwind.example password=NOT-REAL-789")

    preview = api.get("/api/v1/reports/weekly").json()
    assert preview["enabled"] is False and preview["next_due"] is None
    assert preview["preview"]["new_findings"] >= 1 and preview["available"] == {"webhook": False, "telegram": False}
    assert api.post("/api/v1/reports/weekly/send").json()["error"]["message"] == weekly_report.NO_CHANNEL

    assert api.put("/api/v1/integrations/webhook", json={"url": HOOK}).status_code == 200
    enabled = api.put("/api/v1/reports/weekly", json={"enabled": True, "webhook": True, "telegram": True}).json()
    assert enabled["enabled"] and enabled["next_due"] and enabled["available"]["webhook"]
    due = int(datetime.fromisoformat(enabled["next_due"]).timestamp())

    assert weekly_report.run_weekly_reports(now=due - 60) == []
    [result] = weekly_report.run_weekly_reports(now=due)
    assert result[2] == "Sent"
    assert weekly_report.run_weekly_reports(now=due + 60) == []          # one report per week
    [(_, payload, _)] = [call for call in calls if call[1]["event"] == "weekly_report"]
    report = payload["report"]
    assert report["new_findings"] >= 1 and report["risk"]["HIGH"] >= 1
    assert "op***@northwind.example" in payload["text"] and "NOT-REAL" not in json.dumps(payload)

    state = api.get("/api/v1/reports/weekly").json()
    assert state["last_status"] == "Sent" and state["next_due"] > enabled["next_due"]
    fake.fail = "The webhook answered HTTP 503."
    failed = api.post("/api/v1/reports/weekly/send")
    assert failed.status_code == 502
    assert api.get("/api/v1/reports/weekly").json()["last_error"] == "webhook: The webhook answered HTTP 503."


def test_weekly_report_reaches_telegram_when_connected(api, monkeypatch, encryption):
    from app import weekly_report
    sign_up(api)
    sent = []
    monkeypatch.setattr(weekly_report, "_telegram_route", lambda company: {"token": "t", "chat": "1"})
    assert api.put("/api/v1/reports/weekly", json={"enabled": True, "webhook": False, "telegram": True}).status_code == 200
    with pytest.raises(ValueError):
        weekly_report.send_now(1, telegram=Mock(side_effect=ValueError("Telegram did not accept the alert.")))
    assert weekly_report.send_now(1, telegram=lambda settings, text: sent.append((settings, text))) == "Sent"
    assert sent and sent[0][1].startswith("EXILENS weekly exposure report · Northwind")
    assert api.get("/api/v1/reports/weekly").json()["last_status"] == "Sent"
