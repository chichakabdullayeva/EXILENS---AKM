"""Overview metrics and integration status come from real state and never over-claim."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace as Row

import pytest

from app import integration_status as status
from app.overview_data import (case_severity, finding_metrics, is_demo, latest_scan, open_incident_count,
                               recent_findings, severity_counts, source_counts, source_health)

NOW = datetime(2026, 11, 24, 12, 0, tzinfo=timezone.utc)


def finding(fid, risk, days_ago, *, source="pastebin", exposure="Unverified finding", attribution="Pending",
            priority="Medium", url="https://pastebin.com/raw/x"):
    stamp = (NOW - timedelta(days=days_ago)).isoformat(timespec="seconds")
    return {"Finding ID": fid, "Risk": risk, "Detected UTC": stamp, "Source": source, "Exposure": exposure,
            "Attribution": attribution, "Business priority": priority, "URL": url}


ROWS = [
    finding(1, "HIGH", 1, priority="Critical", exposure="Confirmed exposure", attribution="Confirmed"),
    finding(2, "HIGH", 10, priority="High", source="rentry"),
    finding(3, "MEDIUM", 0.5, attribution="Needs evidence"),
    finding(4, "LOW", 30, attribution="Rejected", source="telegram"),
]


def test_finding_metrics_are_derived_from_the_rows():
    assert finding_metrics(ROWS, NOW) == {
        "total": 4, "high": 2, "high_critical_priority": 1, "confirmed": 1,
        "awaiting_review": 2,  # Pending + Needs evidence; Confirmed and Rejected are decided
        "new_recent": 2,       # detected within the last 7 days
        "sources": 3}


def test_finding_metrics_on_an_empty_selection_are_zero_not_invented():
    assert finding_metrics([], NOW) == {"total": 0, "high": 0, "high_critical_priority": 0, "confirmed": 0,
                                        "awaiting_review": 0, "new_recent": 0, "sources": 0}


def test_new_window_boundary_and_bad_timestamps():
    edge = finding(9, "LOW", 7)  # exactly 7 days old counts as new
    stale = finding(10, "LOW", 7.01)
    broken = {**finding(11, "LOW", 0), "Detected UTC": "not a date"}
    assert finding_metrics([edge, stale, broken], NOW)["new_recent"] == 1


def test_severity_counts_keep_order_and_zero_levels():
    assert severity_counts(ROWS) == [("HIGH", 2), ("MEDIUM", 1), ("LOW", 1)]
    assert severity_counts([ROWS[0]]) == [("HIGH", 1), ("MEDIUM", 0), ("LOW", 0)]
    assert severity_counts([{"Risk": "UNKNOWN"}]) == [("HIGH", 0), ("MEDIUM", 0), ("LOW", 0)]


def test_recent_findings_newest_first_and_limited():
    assert [row["Finding ID"] for row in recent_findings(ROWS, limit=3)] == [3, 1, 2]
    assert recent_findings([], 5) == []


def test_demo_findings_are_identified_by_their_url_scheme():
    assert is_demo({"URL": "demo://pastebin/201"}) and not is_demo({"URL": "https://pastebin.com/raw/a"})
    assert not is_demo({})


def test_open_incidents_exclude_resolved_and_closed():
    cases = [Row(status=value) for value in ("Open", "Investigating", "Resolved", "Closed", "Open")]
    assert open_incident_count(cases) == 3 and open_incident_count([]) == 0


def test_case_severity_is_the_highest_visible_linked_risk():
    risks = {1: "LOW", 2: "HIGH", 3: "MEDIUM"}
    assert case_severity([1, 3], risks) == "MEDIUM"
    assert case_severity([1, 2, 3], risks) == "HIGH"
    assert case_severity([99], risks) is None  # linked finding hidden (for example demo data toggled off)
    assert case_severity([], risks) is None


def test_source_counts_split_active_and_paused():
    sources = [Row(enabled=True), Row(enabled=False), Row(enabled=True)]
    assert source_counts(sources) == {"total": 3, "active": 2, "paused": 1}


def run(asset, source, location, status_value, minutes_ago, *, findings=0, error=None):
    started = NOW - timedelta(minutes=minutes_ago)
    return Row(asset_id=asset, source=source, location=location, status=status_value, started=started,
               finished=started, findings=findings, error=error)


def test_source_health_reports_each_state_from_the_latest_run():
    sources = [Row(id=1, asset_id=1, source="paste", location="https://pastebin.com/raw/a", enabled=True),
               Row(id=2, asset_id=1, source="forum", location="https://forum.example/feed", enabled=True),
               Row(id=3, asset_id=1, source="github_public", location="org/repo", enabled=True),
               Row(id=4, asset_id=1, source="reddit", location="netsec", enabled=False),
               Row(id=5, asset_id=1, source="telegram", location="channel", enabled=True)]
    runs = [  # newest first, as collection_history returns them
        run(1, "forum", "https://forum.example/feed", "Failed", 5, error="ValueError"),
        run(1, "paste", "https://pastebin.com/raw/a", "OK", 10, findings=2),
        run(1, "paste", "https://pastebin.com/raw/a", "Failed", 90, error="OldError"),
        run(1, "reddit", "netsec", "OK", 20),
        run(1, "telegram", "@Channel", "Running", 1),  # collectors normalize @ and case
    ]
    health = {item["id"]: item for item in source_health(sources, runs, {1: "example.com"})}
    assert (health[1]["state"], health[1]["tone"], health[1]["findings"]) == ("Succeeded", "success", 2)
    assert (health[2]["state"], health[2]["tone"], health[2]["error"]) == ("Failed", "danger", "ValueError")
    assert (health[3]["state"], health[3]["tone"]) == ("Awaiting first check", "neutral")
    assert (health[4]["state"], health[4]["tone"]) == ("Paused", "neutral")  # paused wins over an old OK run
    assert (health[5]["state"], health[5]["tone"]) == ("Running", "info")
    assert health[1]["domain"] == "example.com"


def test_source_health_never_mixes_assets():
    sources = [Row(id=1, asset_id=1, source="paste", location="u", enabled=True)]
    other_tenant_run = run(2, "paste", "u", "OK", 1)
    assert source_health(sources, [other_tenant_run], {})[0]["state"] == "Awaiting first check"


def test_latest_scan():
    assert latest_scan([]) is None
    first = run(1, "paste", "u", "OK", 1)
    assert latest_scan([first, run(1, "paste", "u", "OK", 9)]) is first


# ---- integration status -----------------------------------------------------------------------
@pytest.fixture
def owner_calls(monkeypatch):
    calls = []
    monkeypatch.setattr(status.telegram_bot, "workspace_bot_status", lambda account: calls.append("bot") or None)
    monkeypatch.setattr(status, "workspace_monitoring", lambda account: ([], False))
    monkeypatch.setattr(status, "telegram_test_status", lambda account: calls.append("test") or None)
    return calls


def test_nothing_is_called_configured_without_saved_state(owner_calls):
    state = status.telegram_state(1, "Owner")
    assert (state["state"], state["tone"]) == ("Not configured", "neutral")


def test_configured_is_not_reported_as_delivered(monkeypatch, owner_calls):
    monkeypatch.setattr(status.telegram_bot, "workspace_bot_status",
                        lambda account: {"username": "company_bot", "title": "Ops", "chat": "-100", "ready": True})
    state = status.telegram_state(1, "Owner")
    assert (state["state"], state["tone"], state["meta"]) == ("Configured", "info", "@company_bot")


@pytest.mark.parametrize(("test", "expected"), [("Sent", ("Last test delivered", "success")),
                                                ("Pending", ("Test pending", "warning")),
                                                ("Sending", ("Test pending", "warning")),
                                                ("Failed", ("Last test failed", "danger"))])
def test_only_a_recorded_test_result_changes_the_claim(monkeypatch, owner_calls, test, expected):
    monkeypatch.setattr(status.telegram_bot, "workspace_bot_status",
                        lambda account: {"username": "b", "title": "", "chat": "-1", "ready": True})
    monkeypatch.setattr(status, "telegram_test_status", lambda account: test)
    state = status.telegram_state(1, "Owner")
    assert (state["state"], state["tone"]) == expected


def test_missing_encryption_key_is_an_error_even_if_a_test_once_succeeded(monkeypatch, owner_calls):
    monkeypatch.setattr(status.telegram_bot, "workspace_bot_status",
                        lambda account: {"username": "b", "title": "", "chat": "-1", "ready": False})
    monkeypatch.setattr(status, "telegram_test_status", lambda account: "Sent")
    assert status.telegram_state(1, "Owner")["state"] == "Encryption key unavailable"


def test_analyst_status_never_calls_owner_only_functions(monkeypatch):
    def forbidden(*_):
        raise AssertionError("owner-only function called for an Analyst")
    monkeypatch.setattr(status.telegram_bot, "workspace_bot_status", forbidden)
    monkeypatch.setattr(status, "telegram_test_status", forbidden)
    monkeypatch.setattr(status.jira, "workspace_connection", forbidden)
    monkeypatch.setattr(status, "workspace_monitoring", lambda account: ([], True))
    state = status.telegram_state(1, "Analyst")
    assert state["state"] == "Workspace chat paired" and state["meta"] is None
    assert [row["name"] for row in status.integration_rows(1, "Analyst")] == ["Telegram"]


@pytest.mark.parametrize(("connection", "expected"), [
    ({}, "Not configured"),
    ({"site": "https://a.atlassian.net", "project": "SEC"}, "Operator-configured"),
    ({"site": "s", "project": "P", "managed": True, "ready": False, "test_key": None, "test_label": None},
     "Encryption key unavailable"),
    ({"site": "s", "project": "P", "managed": True, "ready": True, "test_key": None, "test_label": "x"}, "Configured"),
    ({"site": "s", "project": "P", "managed": True, "ready": True, "test_key": "SEC-1", "test_label": "x"},
     "Test ticket linked"),
])
def test_jira_state_mapping(connection, expected):
    assert status.describe_jira(connection)["state"] == expected


def test_jira_state_is_hidden_when_the_caller_is_not_an_owner(monkeypatch):
    def denied(_):
        raise ValueError("Access denied.")
    monkeypatch.setattr(status.jira, "workspace_connection", denied)
    assert status.jira_state(1) is None
