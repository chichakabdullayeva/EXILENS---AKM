"""Deleting an asset (Owner) and a whole workspace (platform administrator): everything that belongs to them goes,
nothing of another workspace is touched, a deleted domain can be verified again, and the actions are audited."""
from sqlalchemy import func, select

from test_api import PASSWORD, api, ingest, sign_in, sign_up, verified_domain  # noqa: F401

ADMIN = "owner@northwind.example"
CUSTOMER = "owner@contoso.example"
LEAK = "leak: {user}@{domain} password=hunter2-not-real"


def rows(table_name, column, value):
    from app.db import get_session
    from app.erasure import _metadata
    table = _metadata().tables[table_name]
    with get_session() as db:
        return db.scalar(select(func.count()).select_from(table).where(table.c[column] == value))


def dangling():
    """Every reference that points at a missing row (PostgreSQL would refuse the deletion outright)."""
    from sqlalchemy import text
    from app.db import get_session
    with get_session() as db:
        if db.bind.dialect.name != "sqlite":
            return []
        return [tuple(row) for row in db.execute(text("PRAGMA foreign_key_check")).all()]


def remove(client, company_id, confirm):
    return client.request("DELETE", f"/api/v1/platform/workspaces/{company_id}", json={"confirm": confirm})


def verify_existing(client, monkeypatch, asset_id):
    from app import workspaces as ws
    record = next(a for a in client.get("/api/v1/assets").json()["items"] if a["id"] == asset_id)["dns_record"]
    monkeypatch.setattr(ws, "txt_records", lambda name: [record["value"].encode()] if name == record["name"] else [])
    return client.post(f"/api/v1/assets/{asset_id}/verify")


def populate(client, monkeypatch, domain):
    """A verified domain with a confirmed finding, an investigation and an analyst."""
    asset_id = verified_domain(client, monkeypatch, domain)
    ingest(asset_id, LEAK.format(user="admin", domain=domain))
    finding = client.get("/api/v1/findings").json()["items"][0]["id"]
    reviewed = client.post(f"/api/v1/findings/{finding}/review",
                           json={"decision": "Confirmed", "note": "Our address.", "expected_revision": 0})
    assert reviewed.status_code in (200, 201), reviewed.text
    owner = next(m["id"] for m in client.get("/api/v1/settings/members").json()["items"] if m["you"])
    case = client.post("/api/v1/investigations", json={"title": "Leak", "note": "Reset it.", "status": "Open",
                                                       "assignee_id": owner, "finding_ids": [finding]})
    assert case.status_code in (200, 201), case.text
    analyst = f"analyst@{domain}"
    assert client.post("/api/v1/settings/analysts", json={"email": analyst, "password": PASSWORD}).status_code == 201
    return asset_id, finding, case.json()["id"]


def test_owner_deletes_an_asset_with_its_findings_and_releases_the_domain(api, monkeypatch):
    sign_up(api)
    asset_id, finding, case_id = populate(api, monkeypatch, "northwind.example")
    analyst = api.new()
    assert sign_in(analyst, "analyst@northwind.example").status_code == 200
    assert analyst.delete(f"/api/v1/assets/{asset_id}").status_code == 403                 # Owners only
    other = api.new()
    sign_up(other, "Contoso", CUSTOMER)
    assert other.delete(f"/api/v1/assets/{asset_id}").status_code == 404                   # another workspace
    claimed = other.post("/api/v1/assets", json={"kind": "Domain", "value": "northwind.example", "priority": "High"})
    assert claimed.status_code == 201
    assert verify_existing(other, monkeypatch, claimed.json()["id"]).status_code != 200     # proven by Northwind

    deleted = api.delete(f"/api/v1/assets/{asset_id}")
    assert deleted.status_code == 200 and deleted.json() == {"deleted": "northwind.example"}
    assert api.delete(f"/api/v1/assets/{asset_id}").status_code == 404
    assert all(a["id"] != asset_id for a in api.get("/api/v1/assets").json()["items"])
    assert api.get("/api/v1/findings").json()["items"] == []
    assert api.get(f"/api/v1/findings/{finding}").status_code == 404
    for table, column in (("findings", "id"), ("finding_assets", "asset_id"), ("domain_proofs", "asset_id"),
                          ("alert_deliveries", "finding_id"), ("attribution_reviews", "finding_id"), ("observations", "asset_id")):
        assert rows(table, column, finding if column in ("id", "finding_id") else asset_id) == 0, table
    assert api.get(f"/api/v1/investigations/{case_id}").status_code == 200                 # the case itself stays
    assert dangling() == []
    audit = api.get("/api/v1/audit").json()["items"]
    assert audit[0]["action"] == "Deleted an asset and its findings" and audit[0]["target"] == f"Asset #{asset_id}"

    # The DNS proof is gone, so another workspace can now verify the same domain.
    assert verify_existing(other, monkeypatch, claimed.json()["id"]).json() == {"verified": True}


def test_platform_administrator_deletes_a_workspace(api, monkeypatch):
    monkeypatch.setenv("EXILENS_PLATFORM_ADMINS", ADMIN)
    me = sign_up(api)
    populate(api, monkeypatch, "northwind.example")
    customer = api.new()
    sign_up(customer, "Contoso", CUSTOMER)
    populate(customer, monkeypatch, "contoso.example")
    theirs = len(customer.get("/api/v1/findings").json()["items"])
    ours = len(api.get("/api/v1/findings").json()["items"])
    assert theirs >= 1 and ours >= 1
    contoso = next(w for w in api.get("/api/v1/platform/workspaces").json()["items"] if w["name"] == "Contoso")
    mine = next(w for w in api.get("/api/v1/platform/workspaces").json()["items"] if w["name"] == "Northwind")

    assert remove(customer, contoso["id"], "Contoso").status_code == 404                    # not an administrator
    assert remove(api, mine["id"], "Northwind").json()["error"]["message"] == (
        "You cannot delete the workspace your own account belongs to.")
    assert remove(api, contoso["id"], "contoso").json()["error"]["message"] == "Type the workspace name exactly to confirm."
    assert remove(api, 99999, "Nobody").status_code == 404

    added = api.post("/api/v1/platform/admins", json={"email": CUSTOMER}).json()["items"]
    assert remove(api, contoso["id"], "Contoso").json()["error"]["message"] == (
        "A platform administrator belongs to this workspace. Remove the administrator first.")
    second = next(i for i in added if i["email"] == CUSTOMER)
    assert api.delete(f"/api/v1/platform/admins/{second['account_id']}").status_code == 200

    deleted = remove(api, contoso["id"], "Contoso")
    assert deleted.status_code == 200, deleted.text
    assert deleted.json()["deleted"] == {"name": "Contoso", "accounts": 2, "assets": 1, "findings": theirs}
    assert customer.get("/api/v1/workspace").status_code == 401                             # sessions ended
    assert all(w["id"] != contoso["id"] for w in api.get("/api/v1/platform/workspaces").json()["items"])
    for table in ("workspace_accounts", "assets", "incident_cases", "audit_events"):
        assert rows(table, "company_id", contoso["id"]) == 0, table
    assert dangling() == []
    platform = api.get("/api/v1/audit/platform").json()["items"]
    assert platform[0]["action"] == "Deleted a workspace" and platform[0]["target"] == f"Workspace #{contoso['id']}"

    # Northwind is untouched.
    assert len(api.get("/api/v1/findings").json()["items"]) == ours
    assert api.get("/api/v1/workspace").status_code == 200
    assert me["csrf"]

    # The address and the domain are free again.
    again = api.new()
    sign_up(again, "Contoso", CUSTOMER)
    verified_domain(again, monkeypatch, "contoso.example")


def test_surviving_rows_lose_only_the_reference_to_a_deleted_account(api, monkeypatch):
    """B, a platform administrator, adds C; B's workspace is later deleted: C stays an administrator."""
    monkeypatch.setenv("EXILENS_PLATFORM_ADMINS", ADMIN)
    sign_up(api)
    b = api.new()
    sign_up(b, "Contoso", CUSTOMER)
    c = api.new()
    sign_up(c, "Fabrikam", "owner@fabrikam.example")
    assert api.post("/api/v1/platform/admins", json={"email": CUSTOMER}).status_code == 201
    assert b.post("/api/v1/platform/admins", json={"email": "owner@fabrikam.example"}).status_code == 201
    b_id = next(i["account_id"] for i in api.get("/api/v1/platform/admins").json()["items"] if i["email"] == CUSTOMER)
    assert api.delete(f"/api/v1/platform/admins/{b_id}").status_code == 200
    contoso = next(w for w in api.get("/api/v1/platform/workspaces").json()["items"] if w["name"] == "Contoso")

    assert remove(api, contoso["id"], "Contoso").status_code == 200
    assert c.get("/api/v1/auth/session").json()["platform_admin"] is True
    c_id = next(i["account_id"] for i in api.get("/api/v1/platform/admins").json()["items"]
                if i["email"] == "owner@fabrikam.example")
    assert rows("platform_admins", "account_id", c_id) == 1
    assert rows("platform_admins", "added_by", b_id) == 0
    assert dangling() == []
