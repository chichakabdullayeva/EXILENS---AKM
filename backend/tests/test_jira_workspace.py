from types import SimpleNamespace

import pytest
import requests
from cryptography.fernet import Fernet

from app import jira, workspaces


CLOUD_ID = "63bed34e-30cb-4dd4-a2d1-58c0bc91931b"
ALPHA_API = f"https://api.atlassian.com/ex/jira/{CLOUD_ID}"
BETA_SITE = "https://beta.atlassian.net"


@pytest.fixture
def workspaces_with_jira(database, monkeypatch):
    monkeypatch.setenv(jira.CREDENTIAL_KEY, Fernet.generate_key().decode("ascii"))
    monkeypatch.delenv("EXILENS_JIRA_ROUTES", raising=False)
    alpha = workspaces.register("Alpha", "owner@alpha.example", "alpha-test-password")
    beta = workspaces.register("Beta", "owner@beta.example", "beta-test-password")
    return alpha, beta


def jira_settings_page(owner):
    from app.jira_settings_ui import jira_settings

    jira_settings(owner)


def connect(panel, name, project, scoped):
    panel.text_input[0].set_value(f"https://{name}.atlassian.net")
    panel.text_input[1].set_value(project)
    panel.text_input[2].set_value(f"jira@{name}.example")
    panel.text_input[3].set_value(f"test-api-token-{name}")
    panel.checkbox[0].set_value(scoped)
    next(button for button in panel.button if button.label == "Save Jira connection").click().run()
    assert not panel.exception and not panel.error
    assert panel.text_input[3].value == ""


def test_test_ticket_pending_recovery_and_owner_only(workspaces_with_jira, monkeypatch):
    alpha, _ = workspaces_with_jira
    workspaces.add_analyst(alpha, "analyst@alpha.example", "analyst-test-password")
    analyst = workspaces.login("analyst@alpha.example", "analyst-test-password")
    with pytest.raises(ValueError, match="Access denied"):
        jira.save_workspace_connection(analyst, BETA_SITE, "ALP", "jira@example.test", "fixture", scoped=False)
    with pytest.raises(ValueError, match="Access denied"):
        jira.create_workspace_test_issue(analyst)

    def get(url, **kwargs):
        if "/createmeta/" in url:
            return SimpleNamespace(status_code=200, json=lambda: {"values": [{"id": "123", "name": "Story"}]})
        label = jira.workspace_connection(alpha)["test_label"]
        return SimpleNamespace(status_code=200, json=lambda: {
            "key": "ALP-12", "fields": {"project": {"key": "ALP"}, "labels": [label]},
        })

    calls = []

    def post(url, **kwargs):
        calls.append(url)
        raise requests.Timeout()

    monkeypatch.setattr(jira.requests, "get", get)
    monkeypatch.setattr(jira.requests, "post", post)
    jira.save_workspace_connection(alpha, BETA_SITE, "ALP", "jira@example.test", "fixture", scoped=False)
    with pytest.raises(ValueError, match="needs verification"):
        jira.create_workspace_test_issue(alpha)
    label = jira.workspace_connection(alpha)["test_label"]
    jira.save_workspace_connection(alpha, BETA_SITE, "ALP", "jira@example.test", "rotated", scoped=False)
    assert jira.workspace_connection(alpha)["test_label"] == label
    with pytest.raises(ValueError, match="needs verification"):
        jira.create_workspace_test_issue(alpha)
    with pytest.raises(ValueError, match="could not be verified"):
        jira.verify_workspace_test_issue(alpha, "BET-12")
    jira.verify_workspace_test_issue(alpha, "ALP-12")
    assert jira.create_workspace_test_issue(alpha) == "ALP-12"
    assert len(calls) == 1


def test_invalid_destination_and_missing_key_do_not_contact_jira(workspaces_with_jira, monkeypatch):
    alpha, _ = workspaces_with_jira
    monkeypatch.setattr(jira.requests, "get", lambda *a, **kw: pytest.fail("Unexpected network call"))
    with pytest.raises(ValueError, match="site URL"):
        jira.save_workspace_connection(alpha, BETA_SITE + "@example.com", "ALP", "jira@example.test",
                                       "fixture", scoped=True)
    monkeypatch.delenv(jira.CREDENTIAL_KEY)
    with pytest.raises(ValueError, match="encryption is unavailable"):
        jira.save_workspace_connection(alpha, BETA_SITE, "ALP", "jira@example.test", "fixture", scoped=False)
    assert jira.workspace_connection(alpha) == {}
