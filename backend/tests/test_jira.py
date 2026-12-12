import json
import os
from types import SimpleNamespace

import pytest
import requests

from app import jira, workspaces
from app.cases import save_case
from app.collectors.demo import load_workspace_demo


@pytest.fixture
def jira_incidents(database, monkeypatch):
    owner = workspaces.register("Jira workspace", "owner@jira-tests.example", "sample-test-password")
    other = workspaces.register("Other Jira workspace", "owner@other-jira-tests.example", "sample-test-password")
    load_workspace_demo(owner)
    _, _, assets, findings = workspaces.workspace_view(owner)
    cases = [save_case(owner, "Private title", "Internal note", "Open", owner, [findings[0].id])
             for _ in range(2)]
    monkeypatch.setenv("JIRA_TEST_EMAIL", "jira@example.test")
    monkeypatch.setenv("JIRA_TEST_TOKEN", "fixture-token")
    monkeypatch.setenv("EXILENS_JIRA_ROUTES", json.dumps({
        str(assets[0].company_id): {
            "site": "https://sample.atlassian.net", "project": "SEC", "issue_type_id": "10001",
            "email_env": "JIRA_TEST_EMAIL", "token_env": "JIRA_TEST_TOKEN",
        },
    }))
    return owner, other, cases


@pytest.mark.parametrize("scoped", [False, True])
def test_jira_timeout_uses_verified_existing_issue_instead_of_creating_again(jira_incidents, monkeypatch, scoped):
    owner, _, (case, _) = jira_incidents
    attempts = []
    site = "https://sample.atlassian.net"
    api_base = site
    if scoped:
        cloud_id = "63bed34e-30cb-4dd4-a2d1-58c0bc91931b"
        routes = json.loads(os.environ["EXILENS_JIRA_ROUTES"])
        next(iter(routes.values()))["cloud_id"] = cloud_id
        monkeypatch.setenv("EXILENS_JIRA_ROUTES", json.dumps(routes))
        api_base = f"https://api.atlassian.com/ex/jira/{cloud_id}"

    def post(url, **kwargs):
        attempts.append(url)
        raise requests.Timeout("synthetic timeout")

    monkeypatch.setattr(jira.requests, "post", post)
    for _ in range(2):
        with pytest.raises(ValueError, match="needs verification"):
            jira.create_case_issue(owner, case)
    assert attempts == [f"{api_base}/rest/api/3/issue"]
    pending, configured = jira.case_jira_status(owner, case)
    assert configured and pending.key is None

    def get(url, **kwargs):
        assert url == f"{api_base}/rest/api/3/issue/SEC-22"
        assert kwargs["params"] == {"fields": "labels,project"}
        return SimpleNamespace(status_code=200, json=lambda: {
            "key": "SEC-22", "fields": {"project": {"key": "SEC"}, "labels": labels},
        })

    labels = ["another-case"]
    monkeypatch.setattr(jira.requests, "get", get)
    with pytest.raises(ValueError, match="could not be verified"):
        jira.verify_case_issue(owner, case, "SEC-22")
    labels[:] = [pending.label]
    jira.verify_case_issue(owner, case, "sec-22")
    linked, _ = jira.case_jira_status(owner, case)
    assert (linked.site, linked.key) == (site, "SEC-22")
    assert len(attempts) == 1


def test_jira_rejected_create_can_be_retried(jira_incidents, monkeypatch):
    owner, _, (_, case) = jira_incidents
    responses = iter((SimpleNamespace(status_code=403),
                      SimpleNamespace(status_code=201, json=lambda: {"key": "SEC-32"})))
    monkeypatch.setattr(jira.requests, "post", lambda *args, **kwargs: next(responses))
    with pytest.raises(ValueError, match="rejected"):
        jira.create_case_issue(owner, case)
    assert jira.case_jira_status(owner, case) == (None, True)
    assert jira.create_case_issue(owner, case) == "SEC-32"
