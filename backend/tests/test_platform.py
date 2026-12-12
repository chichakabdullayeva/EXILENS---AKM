import base64
import hashlib
import json

from unittest.mock import MagicMock

import pytest
from sqlalchemy import select

import monitor
from app import dispatch
from app import workspaces as ws
from app.assessment import dismiss_recurrence, record_review
from app.cases import case_view, related, save_case
from app.collection import collection_history
from app.collectors import feeds
from app.db import get_session
from app.models import Delivery
from app.pdf_report import report_pdf
from app.pipeline import ingest_text
from app.signals import workspace_entities


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def tenant(name, priority, monkeypatch):
    domain = name + ".example"
    account = ws.register(name, "owner@" + domain, "sample-test-password")
    asset = ws.add_asset(account, "Domain", domain, priority)
    saved = ws.workspace_view(account)[2][0]
    monkeypatch.setattr(ws, "txt_records", lambda _: [("exilens=" + saved.challenge).encode()])
    ws.verify_domain(account, asset)
    return account, saved.company_id, asset


def test_scoped_decoding_and_indicators():
    key, line = "EXAMPLEKEY12345", "Synthetic document line"
    encoded = base64.b64encode(b"ops@maple.example").decode()
    source = f"{encoded} help%40maple.example \uff4daple.example\nsecret={key}\n{line}\n192.0.2.17 mapel.example m\u0430ple.example"
    registry = {("Secret SHA-256", digest(key)), ("Document SHA-256", digest(line)), ("IP", "192.0.2.17")}
    signals = {(e.kind, e.value) for e in workspace_entities(source, "maple.example", registry)}
    assert {("email", "ops@maple.example"), ("email", "help@maple.example"),
            ("registered_secret", digest(key)), ("document_fragment", digest(line)), ("ip", "192.0.2.17"),
            ("lookalike", "mapel.example"), ("lookalike", "m\u0430ple.example")} <= signals
    assert not any(e.kind == "registered_secret" for e in workspace_entities(source, "maple.example", set()))
    assert not workspace_entities("blog.maple.example", "maple.example", set())


def test_end_to_end_platform(database, monkeypatch):
    east, ce, ae = tenant("aurora", "Critical", monkeypatch)
    west, cw, aw = tenant("harbor", "Low", monkeypatch)
    token = "FAKE_MARKER_12345"
    ws.add_asset(east, "Secret SHA-256", digest(token), "Critical")
    line = "synthetic fragment for source recognition"
    ws.add_asset(east, "Document SHA-256", digest(line), "High")
    def feed(url, **kwargs):
        if url.endswith("/alerts"):
            assert kwargs["params"]["hide_secret"] == "true"
            return json.dumps([{"number": 7, "secret_type": "test_alert"}]).encode(), {}
        if url == "https://api.github.com/repos/sample/repository":
            return b'{"visibility":"private"}', {}
        if "/contents/" in url:
            data = base64.b64encode(line.encode()).decode()
            return json.dumps({"encoding":"base64","size":len(line),"content":data}).encode(), {}
        body = f"<rss><channel><item><title>ops@aurora.example ops@harbor.example</title><description>secret={token}</description><guid>item1</guid></item></channel></rss>"
        return body.encode(), {}
    monkeypatch.setattr(feeds, "fetch", feed)
    monkeypatch.setattr(feeds, "fetch_forum", lambda url: feed(url)[0])
    monkeypatch.setenv("EXILENS_TEST_TOKEN", "synthetic")
    url = "https://forum.example/feed"
    jobs = [{"company": cw, "asset": aw, "source": "forum", "location": url},
            {"company": ce, "asset": ae, "source": "forum", "location": url},
            {"company": ce, "asset": ae, "source": "github", "location": "sample/repository",
             "token_env":"EXILENS_TEST_TOKEN", "files":["demo.txt"]}]
    config = {"monitors": jobs}
    now = 1900000000
    results = monitor.tick(config, now)
    assert [r[0] for r in results] == [ae, ae, aw]
    assert all(r[2] == "OK" and r[3] > 0 for r in results)
    assert monitor.tick(config, now+1) == []
    assert [r[0] for r in monitor.tick(config, now+301)] == [ae, ae]
    assert ws.workspace_view(west)[3] and {f.matched_domain for f in ws.workspace_view(west)[3]} == {"harbor.example"}
    assert {r.source for r in collection_history(east)[0]} == {"github", "forum"}
    rows = ws.workspace_view(east)[3]
    assert {"registered_secret","document_fragment","github_alert"} <= {f.entity_type for f in rows}
    assert all(token not in f.entity_masked for f in rows)
    assert not any(f.entity_type == "registered_secret" for f in ws.workspace_view(west)[3])
    with pytest.raises(ValueError):
        monitor.tick({"monitors":[dict(jobs[0], asset=ae)]}, now)
    assert ingest_text("paste", "sample", "https://paste.rs/111", "ops@aurora.example", asset_id=ae)
    groups = related(ws.workspace_view(east)[3])
    email = next(g for g in groups if g[0].entity_type == "email")
    ids = [f.id for f in email]
    case = save_case(east, "Review copied address", "Two sources", "Open", east, ids)
    save_case(east, "Review copied address", "Investigating", "Investigating", east, ids, case, 1)
    with pytest.raises(ValueError):
        save_case(west, "foreign", "investigate", "Open", west, ids)
    assert not case_view(west)[0]
    cases, events, evidence, _ = case_view(east)
    assert next(c for c in cases if c.id == case).revision == 2
    assert len([e for e in events if e.case_id == case]) == 2
    assert len([e for e in evidence if e.case_id == case]) == 2
    f = next(f for f in email if f.source_type == "paste")
    record_review(east, f.id, "Rejected", "Published contact", 0)
    dismiss_recurrence(east, f.id, True)
    ingest_text("paste", "sample", "https://paste.rs/222", "ops@aurora.example", asset_id=ae)
    assert not any(item.entity_type == "email" and item.source_url.endswith("222") for item in ws.workspace_view(east)[3])
    dismiss_recurrence(east, f.id, False)
    messages = []
    def sender(channel, settings, message, key):
        if channel == "webhook" and not messages:
            raise OSError("offline")
        messages.append((channel, key))
    monkeypatch.setattr(dispatch,"send",sender)
    assert dispatch.deliver(ce, {"webhook":{}}, now) == 0
    assert not dispatch.deliver(ce, {"webhook":{}}, now+1)
    messages.append(("online",""))
    assert dispatch.deliver(ce, {"webhook":{}, "email":{}, "telegram":{}}, now+600) > 0
    assert {m[0] for m in messages} >= {"webhook","email","telegram"}
    assert dispatch.deliver(ce, {"webhook":{}, "email":{}, "telegram":{}}, now+601) == 0
    with get_session() as db:
        assert db.scalar(select(Delivery.finding_id).where(Delivery.status=="Sent")) is not None
    def unavailable(url):
        raise OSError("offline")

    monkeypatch.setattr(feeds, "fetch_forum", unavailable)
    assert monitor.tick(config, now+602)[0][2] == "Failed"
    assert monitor.tick(config, now+603) == []


def test_pdf_pages():
    row = {"Indicator (masked)": "op***@aurora.example", "Source":"forum", "Risk":"HIGH",
           "BPS":100, "TCS":80, "Attribution":"Confirmed"}
    assert report_pdf("Aurora", [row] * 90).startswith(b"%PDF")


def test_notification_adapters(monkeypatch):
    post = MagicMock()
    post.return_value.status_code = 200
    monkeypatch.setattr(dispatch.requests, "post", post)
    monkeypatch.setenv("TEST_ALERT_URL", "https://alerts.example/hook")
    monkeypatch.setenv("TEST_BOT", "synthetic-token")
    dispatch.send("webhook", {"url_env":"TEST_ALERT_URL"}, "masked", "1-webhook")
    assert post.call_args.kwargs["json"] == {"text":"masked", "id":"1-webhook"}
    post.return_value.json.return_value = {"ok": True}
    dispatch.send("telegram", {"token_env":"TEST_BOT","chat":"123"}, "masked", "1-telegram")
    assert post.call_args.kwargs["json"]["chat_id"] == "123"
    smtp = MagicMock()
    monkeypatch.setattr(dispatch.smtplib, "SMTP_SSL", smtp)
    dispatch.send("email", {"from":"a@example.test", "to":"b@example.test", "host":"smtp.example"}, "masked", "1-email")
    mail = smtp.return_value.__enter__.return_value.send_message.call_args.args[0]
    assert mail["To"] == "b@example.test" and mail.get_content().strip() == "masked"
