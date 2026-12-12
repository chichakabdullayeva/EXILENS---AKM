"""Platform administrators: the environment bootstrap, administrators by account (surviving an email change),
adding and removing in the panel, the last-admin guard, and the overview figures."""
from test_api import PASSWORD, api, sign_in, sign_up  # noqa: F401
from test_email_flows import outbox  # noqa: F401

ADMIN = "owner@northwind.example"
SECOND = "owner@contoso.example"


def test_environment_admin_is_remembered_by_account(api, outbox, monkeypatch):
    monkeypatch.setenv("EXILENS_PLATFORM_ADMINS", ADMIN)
    sign_up(api)
    assert api.post("/api/v1/auth/email/verify", json={"token": outbox.token("/verify-email")}).status_code == 200
    listing = api.get("/api/v1/platform/admins").json()["items"]
    assert listing == [{"account_id": 1, "email": ADMIN, "environment": True, "you": True}]

    # Changing the address keeps platform administration: the first panel visit recorded the account.
    api.post("/api/v1/auth/email/change", json={"password": PASSWORD, "new_email": "lead@northwind.example"})
    token = next(m for m in reversed(outbox.messages) if "new EXILENS email" in m["subject"])["text"]
    token = token.split("/confirm-email-change?token=")[1].split()[0]
    assert api.new().post("/api/v1/auth/email/change/confirm", json={"token": token}).status_code == 200
    again = api.new()
    assert sign_in(again, "lead@northwind.example").status_code == 200
    assert again.get("/api/v1/auth/session").json()["platform_admin"] is True
    assert again.get("/api/v1/platform/admins").json()["items"][0]["environment"] is False


def test_admins_are_added_and_removed_in_the_panel(api, monkeypatch):
    monkeypatch.setenv("EXILENS_PLATFORM_ADMINS", ADMIN)
    sign_up(api)
    other = api.new()
    sign_up(other, "Contoso", SECOND)
    assert other.get("/api/v1/platform/admins").status_code == 404                  # not an administrator
    assert api.post("/api/v1/platform/admins", json={"email": "nobody@x.example"}).status_code == 404
    added = api.post("/api/v1/platform/admins", json={"email": SECOND})
    assert added.status_code == 201 and {i["email"] for i in added.json()["items"]} == {ADMIN, SECOND}
    assert other.get("/api/v1/auth/session").json()["platform_admin"] is True
    assert other.get("/api/v1/platform/overview").status_code == 200

    me = next(i for i in added.json()["items"] if i["email"] == ADMIN)
    assert other.delete(f"/api/v1/platform/admins/{me['account_id']}").json()["error"]["message"] == (
        "This administrator is listed in EXILENS_PLATFORM_ADMINS; remove the address there.")
    second = next(i for i in added.json()["items"] if i["email"] == SECOND)
    assert api.delete(f"/api/v1/platform/admins/{second['account_id']}").status_code == 200
    assert other.get("/api/v1/platform/admins").status_code == 404

    monkeypatch.setenv("EXILENS_PLATFORM_ADMINS", "")                                 # only the panel remains
    assert api.get("/api/v1/platform/admins").json()["items"][0]["environment"] is False
    assert api.delete(f"/api/v1/platform/admins/{me['account_id']}").json()["error"]["message"] == (
        "Keep at least one platform administrator.")


def test_overview_counts(api, monkeypatch):
    monkeypatch.setenv("EXILENS_PLATFORM_ADMINS", ADMIN)
    sign_up(api)
    sign_up(api.new(), "Contoso", SECOND)
    figures = api.get("/api/v1/platform/overview").json()
    assert figures["workspaces"] == 2 and figures["accounts"] == 2 and figures["verified_domains"] == 0
    assert figures["findings_week"] == 0 and "breach_check" in figures["providers"]


def test_dashboard_and_workspaces(api, monkeypatch):
    from test_api import ingest, verified_domain
    monkeypatch.setenv("EXILENS_PLATFORM_ADMINS", ADMIN)
    sign_up(api)
    asset = verified_domain(api, monkeypatch)
    ingest(asset, "leak: admin@northwind.example password=hunter2-not-real")
    customer = api.new()
    sign_up(customer, "Contoso", SECOND)
    assert customer.get("/api/v1/platform/dashboard").status_code == 404
    assert customer.get("/api/v1/platform/workspaces").status_code == 404

    board = api.get("/api/v1/platform/dashboard").json()
    assert board["totals"]["workspaces"] == 2 and board["totals"]["verified_domains"] == 1
    assert board["totals"]["findings"] >= 1 and board["totals"]["findings_week"] >= 1
    assert len(board["findings_by_day"]) == 14 and sum(
        p["HIGH"] + p["MEDIUM"] + p["LOW"] for p in board["findings_by_day"]) >= 1
    assert len(board["checks_by_day"]) == 14 and set(board["setup"]) >= {"encryption", "email", "google", "breach_check"}
    assert {s["workspace"] for s in board["recent_signups"]} == {"Northwind", "Contoso"}

    rows = {row["name"]: row for row in api.get("/api/v1/platform/workspaces").json()["items"]}
    assert rows["Northwind"]["owner"] == ADMIN and rows["Northwind"]["verified_domains"] == 1
    assert rows["Northwind"]["findings"] >= 1 and rows["Contoso"]["findings"] == 0
    assert rows["Contoso"]["members"] == 1 and rows["Contoso"]["joined"]
