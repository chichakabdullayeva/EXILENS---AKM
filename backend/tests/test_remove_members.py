"""Removing a member: access ends immediately, history keeps the author, open work moves to the Owner."""
from test_api import PASSWORD, api, ingest, sign_in, sign_up, verified_domain  # noqa: F401

ANALYST = "analyst@northwind.example"


def add_analyst(owner):
    assert owner.post("/api/v1/settings/analysts", json={"email": ANALYST, "password": PASSWORD}).status_code == 201
    analyst = owner.new()
    assert sign_in(analyst, ANALYST).status_code == 200
    return analyst, next(m["id"] for m in owner.get("/api/v1/settings/members").json()["items"] if m["email"] == ANALYST)


def test_removed_member_loses_access_but_history_stays(api, monkeypatch):
    sign_up(api)
    asset_id = verified_domain(api, monkeypatch)
    ingest(asset_id, "leak: admin@northwind.example password=hunter2-not-real")
    finding = api.get("/api/v1/findings").json()["items"][0]["id"]
    analyst, analyst_id = add_analyst(api)
    reviewed = analyst.post(f"/api/v1/findings/{finding}/review", json={"decision": "Confirmed", "note": "Seen.",
                                                                       "expected_revision": 0})
    assert reviewed.status_code in (200, 201), reviewed.text
    case = api.post("/api/v1/investigations", json={"title": "Leak", "note": "Check it.", "status": "Open",
                                                    "assignee_id": analyst_id, "finding_ids": [finding]})
    assert case.status_code in (200, 201), case.text
    case_id = case.json()["id"]

    removed = api.delete(f"/api/v1/settings/members/{analyst_id}")
    assert removed.status_code == 200 and removed.json() == {"removed": ANALYST}
    assert analyst.get("/api/v1/workspace").status_code == 401                 # the open session ended
    assert sign_in(api.new(), ANALYST).status_code == 401                    # and sign-in is refused
    assert all(m["email"] != ANALYST for m in api.get("/api/v1/settings/members").json()["items"])

    detail = api.get(f"/api/v1/investigations/{case_id}").json()
    assert detail["case"]["assignee"] == "owner@northwind.example"              # open work moved to the Owner
    assert any("was removed from the workspace" in event["note"] for event in detail["events"])
    listing = api.get("/api/v1/investigations").json()
    assert all(m["email"] != ANALYST for m in listing["members"])               # not assignable any more
    history = api.get(f"/api/v1/findings/{finding}").json()
    assert ANALYST in str(history)                                               # the review keeps its author
    assert api.post("/api/v1/investigations", json={"title": "Again", "note": "x", "status": "Open",
                                                    "assignee_id": analyst_id, "finding_ids": [finding]}).json()["error"]["message"] == "Assignee unavailable."


def test_removal_rules(api):
    sign_up(api)
    me = next(m["id"] for m in api.get("/api/v1/settings/members").json()["items"] if m["you"])
    assert api.delete(f"/api/v1/settings/members/{me}").json()["error"]["message"] == "You cannot remove your own account."
    analyst, analyst_id = add_analyst(api)
    assert analyst.delete(f"/api/v1/settings/members/{me}").status_code == 403          # Owners only
    other = api.new()
    sign_up(other, "Contoso", "owner@contoso.example")
    assert other.delete(f"/api/v1/settings/members/{analyst_id}").status_code == 404    # other workspace
    assert api.delete(f"/api/v1/settings/members/{analyst_id}").status_code == 200
    assert api.delete(f"/api/v1/settings/members/{analyst_id}").status_code == 404      # already removed
    assert api.delete("/api/v1/settings/members/99999").status_code == 404
