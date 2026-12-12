"""Audit log (who changed what, never request bodies) and the operations watch (worker stopped, checks failing)."""
from sqlalchemy import select

from test_api import PASSWORD, api, ingest, sign_in, sign_up, verified_domain  # noqa: F401

ADMIN = "owner@northwind.example"
NOTE = "Seen in the leak market post, confirmed by the IT team."


def test_changes_and_exports_are_recorded_without_request_bodies(api, monkeypatch):
    from app.db import get_session
    from app.feature_models import AuditEvent
    sign_up(api)
    asset_id = verified_domain(api, monkeypatch)
    ingest(asset_id, "leak: admin@northwind.example password=hunter2-not-real")
    finding = api.get("/api/v1/findings").json()["items"][0]["id"]
    assert api.post(f"/api/v1/findings/{finding}/review", json={"decision": "Confirmed", "note": NOTE,
                                                                 "expected_revision": 0}).status_code == 200
    assert api.get("/api/v1/reports/export.csv").status_code == 200
    assert api.post("/api/v1/findings/999999/review", json={"decision": "Confirmed", "note": "x",
                                                             "expected_revision": 0}).status_code >= 400
    items = api.get("/api/v1/audit").json()["items"]
    actions = [(item["action"], item["target"]) for item in items]
    assert ("Recorded an attribution decision", f"Finding #{finding}") in actions
    assert ("Exported findings (CSV)", "") in actions
    assert ("Registered an asset", "") in actions and ("Verified a domain", f"Asset #{asset_id}") in actions
    assert ("Created the workspace", "") in actions
    assert not any(target == "Finding #999999" for _, target in actions)          # failed requests are not changes
    assert all(item["actor"] == ADMIN for item in items)
    with get_session() as db:                                                    # the note and password never reach the log
        stored = " ".join(f"{e.action} {e.target}" for e in db.scalars(select(AuditEvent)))
    assert NOTE not in stored and "hunter2" not in stored and PASSWORD not in stored


def test_sign_ins_and_failed_attempts_are_recorded_for_known_accounts_only(api):
    sign_up(api)
    other = api.new()
    assert sign_in(other, ADMIN, "wrong-password-123").status_code == 401
    assert sign_in(other, "nobody@northwind.example", "wrong-password-123").status_code == 401
    assert sign_in(other, ADMIN).status_code == 200
    actions = [item["action"] for item in api.get("/api/v1/audit").json()["items"]]
    assert actions.count("Failed sign-in attempt") == 1 and "Signed in" in actions


def test_only_owners_read_the_audit_log_and_platform_events_stay_separate(api, monkeypatch):
    import dns.resolver
    from test_forum_http import V4, answers
    monkeypatch.setenv("EXILENS_PLATFORM_ADMINS", ADMIN)
    monkeypatch.setattr(dns.resolver, "resolve_name", lambda *a, **kw: answers(V4))
    sign_up(api)
    assert api.post("/api/v1/settings/analysts", json={"email": "analyst@northwind.example",
                                                       "password": PASSWORD}).status_code == 201
    analyst = api.new()
    assert sign_in(analyst, "analyst@northwind.example").status_code == 200
    assert analyst.get("/api/v1/audit").status_code == 403
    assert analyst.get("/api/v1/audit/platform").status_code == 404
    assert api.post("/api/v1/platform/catalog", json={"source": "telegram", "location": "leak_market_one",
                                                      "label": "Leak market"}).status_code == 201
    platform = [item["action"] for item in api.get("/api/v1/audit/platform").json()["items"]]
    workspace = [item["action"] for item in api.get("/api/v1/audit").json()["items"]]
    assert "Added a catalog source" in platform and "Added a catalog source" not in workspace
    assert "Added an analyst" in workspace


def test_the_administrators_hear_when_the_worker_stops_and_recovers(api, monkeypatch):
    from app import operations
    from app.db import get_session
    from app.models import MonitorState
    monkeypatch.setenv("EXILENS_PLATFORM_ADMINS", ADMIN)
    sign_up(api)
    mails = []
    mail = lambda to, subject, text: mails.append((to, subject))                # noqa: E731
    start = 1_800_000_000
    operations.heartbeat(start)
    assert operations.check(start + 60, mail=mail) == []                        # fresh heartbeat: quiet
    assert operations.check(start + 31 * 60, mail=mail) == ["worker stopped"]
    assert mails == [(ADMIN, "EXILENS worker stopped")]
    assert operations.check(start + 40 * 60, mail=mail) == []                   # reported once, not every cycle
    operations.heartbeat(start + 45 * 60)
    assert operations.check(start + 46 * 60, mail=mail) == ["worker recovered"]
    assert mails[-1] == (ADMIN, "EXILENS worker is running again")
    with get_session() as db, db.begin():                                         # a job that keeps failing
        db.add(MonitorState(key="auto:certificate:7", last_run=0, retry_at=0, lease=0, failures=3))
    assert operations.check(start + 52 * 60, mail=mail) == ["failing: auto:certificate:7"]
    assert operations.check(start + 58 * 60, mail=mail) == []
    with get_session() as db, db.begin():
        db.get(MonitorState, "auto:certificate:7").failures = 0
    operations.heartbeat(start + 63 * 60)
    assert operations.check(start + 64 * 60, mail=mail) == []
    status = operations.status()
    assert status["failing_checks"] == 0 and status["worker_stopped"] is False


def test_an_external_heartbeat_url_is_requested_every_cycle(api, monkeypatch):
    from app import operations
    calls = []
    monkeypatch.setenv("EXILENS_WORKER_PING_URL", "https://hc-ping.example/7f1c")
    operations.heartbeat(1_800_000_000, get=lambda url, **kw: calls.append(url))
    assert calls == ["https://hc-ping.example/7f1c"]
    monkeypatch.setenv("EXILENS_WORKER_PING_URL", "http://insecure.example/ping")   # only HTTPS is used
    operations.heartbeat(1_800_000_100, get=lambda url, **kw: calls.append(url))
    assert calls == ["https://hc-ping.example/7f1c"]


def test_a_failing_job_reports_its_reason_in_logs_alerts_and_the_admin_console(api, monkeypatch):
    from app import auto_monitoring as auto
    from app import operations
    monkeypatch.setenv("EXILENS_PLATFORM_ADMINS", ADMIN)
    sign_up(api)

    def refused():
        raise ValueError("Telegram refused the global post search: PREMIUM_ACCOUNT_REQUIRED")

    state = {"fail": True}
    monkeypatch.setattr(auto, "automatic_jobs", lambda: [
        ("auto:telegram-global", 60, "telegram global search", refused if state["fail"] else (lambda: 0))])
    start = 1_800_000_000
    rows = [auto.run_automatic(now=start + i * 4000) for i in range(3)]          # past the back-off each time
    assert rows[0] == [("telegram global search", "Failed",
                        "ValueError: Telegram refused the global post search: PREMIUM_ACCOUNT_REQUIRED")]
    texts = []
    operations.heartbeat(start + 3 * 4000)
    operations.check(start + 3 * 4000 + 60, mail=lambda to, subject, text: texts.append(text))
    assert any("auto:telegram-global: 3 failures in a row (ValueError: Telegram refused the global post search: "
               "PREMIUM_ACCOUNT_REQUIRED)" in text for text in texts)
    jobs = api.get("/api/v1/platform/dashboard").json()["operations"]["failing_jobs"]
    assert jobs[0]["key"] == "auto:telegram-global" and "PREMIUM_ACCOUNT_REQUIRED" in jobs[0]["error"]
    state["fail"] = False
    assert auto.run_automatic(now=start + 4 * 4000) == [("telegram global search", "OK", 0)]
    assert api.get("/api/v1/platform/dashboard").json()["operations"]["failing_jobs"] == []


def test_other_exceptions_are_logged_by_type_only():
    from app.auto_monitoring import failure_reason
    assert failure_reason(ConnectionError("https://api.example/bot123:SECRET/send failed")) == "ConnectionError"
    assert failure_reason(ImportError("cannot import name 'X'")) == "ImportError: cannot import name 'X'"
