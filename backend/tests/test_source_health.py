"""Source health (app.source_health): job states from real runs, per-source summary, overdue alerts, admin view."""

from test_api import PASSWORD, api, sign_in, sign_up  # noqa: F401  (fixtures/helpers)

ADMIN = "owner@northwind.example"
NOW = 1_800_000_000


def state(**overrides):
    from app.source_health import job_state
    values = {"interval": 600, "last_run": NOW - 60, "failures": 0, "lease": 0, "retry_at": 0, "recent_failures": 0,
              "rate_limited": 0, "now": NOW}
    values.update(overrides)
    return job_state(**values)


def test_job_states_follow_runs_not_the_process():
    assert state() == "Healthy"
    assert state(last_run=0) == "Waiting"
    assert state(failures=3) == "Failing"
    assert state(last_run=NOW - 3 * 600 - 60) == "Overdue"
    assert state(last_run=NOW - 3 * 600 - 60, retry_at=NOW + 30) == "Healthy"        # backing off, not overdue
    assert state(lease=NOW + 3600 - 2000) == "Long-running"                         # lease held for 2000 s
    assert state(recent_failures=1) == "Degraded" and state(rate_limited=1) == "Degraded"


def test_every_automatic_run_is_recorded_and_summarised(api, monkeypatch):
    from app import auto_monitoring as auto
    from app import source_health
    sign_up(api)
    calls = {"n": 0}

    def flaky():
        calls["n"] += 1
        if calls["n"] == 1:
            raise ValueError("GitHub rate limit reached. The next check retries later.")
        return 3

    jobs = [("auto:gists", 600, "public github gists", flaky), ("auto:correlation", 600, "exposure correlation", lambda: 0)]
    monkeypatch.setattr(auto, "automatic_jobs", lambda: jobs)
    auto.run_automatic(now=NOW)
    data = source_health.summary(now=NOW, jobs=jobs)
    gists = next(s for s in data["sources"] if s["source"] == "gists")
    assert gists["state"] == "Degraded" and gists["rate_limited_24h"] == 1 and gists["failed_24h"] == 1
    assert next(s for s in data["sources"] if s["source"] == "correlation")["state"] == "Healthy"
    job = next(j for j in data["jobs"] if j["key"] == "auto:gists")
    assert "rate limit" in job["last_error"] and job["failures"] == 1 and job["median_ms"] is not None
    assert data["deliveries"] == {"pending": 0, "dead_letter": 0}
    assert data["worker"]["stale"] is False                                      # the runs count as worker activity


def test_overdue_checks_alert_once_and_clear_on_recovery(api, monkeypatch):
    from app import operations, source_health
    from app.db import get_session
    from app.models import MonitorState
    monkeypatch.setenv("EXILENS_PLATFORM_ADMINS", ADMIN)
    sign_up(api)
    jobs = [("auto:certificate:1", 86400, "certificate asset 1", lambda: 0)]
    monkeypatch.setattr(source_health, "job_health", lambda now=None, jobs=None, _real=source_health.job_health:
                        _real(now, [("auto:certificate:1", 86400, "certificate asset 1", lambda: 0)]))
    mails = []
    mail = lambda to, subject, text: mails.append(subject)                       # noqa: E731
    operations.heartbeat(NOW)
    with get_session() as db, db.begin():
        db.add(MonitorState(key="auto:certificate:1", last_run=NOW - 3 * 86400, retry_at=0, lease=0, failures=0))
    assert operations.check(NOW + 60, mail=mail) == ["overdue: auto:certificate:1"]
    assert mails == ["EXILENS automatic check overdue"]
    assert operations.check(NOW + 400, mail=mail) == []                          # reported once
    with get_session() as db, db.begin():
        db.get(MonitorState, "auto:certificate:1").last_run = NOW + 500
    operations.heartbeat(NOW + 700)
    assert operations.check(NOW + 800, mail=mail) == []
    with get_session() as db, db.begin():
        db.get(MonitorState, "auto:certificate:1").last_run = NOW - 3 * 86400
    assert operations.check(NOW + 1200, mail=mail) == ["overdue: auto:certificate:1"]   # cleared, then reported again
    assert jobs


def test_only_platform_administrators_read_source_health(api, monkeypatch):
    monkeypatch.setenv("EXILENS_PLATFORM_ADMINS", ADMIN)
    sign_up(api)
    reply = api.get("/api/v1/platform/source-health")
    assert reply.status_code == 200, reply.text
    body = reply.json()
    assert {"worker", "deliveries", "sources", "jobs"} <= set(body)
    other = api.new()
    with other:
        sign_up(other, "Contoso", "owner@contoso.example")
        # Not an administrator: the admin endpoints do not advertise themselves.
        assert other.get("/api/v1/platform/source-health").status_code == 404
