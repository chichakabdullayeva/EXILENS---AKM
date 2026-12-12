"""Asset ownership graph (app.asset_graph, /assets/graph and /assets/{id}/owner)."""
from test_api import api, ingest, sign_up, two_tenants, verified_domain  # noqa: F401  (fixtures/helpers)


def test_graph_links_assets_owners_and_findings(two_tenants):
    owner_a, owner_b, asset_a, _ = two_tenants
    email = owner_a.post("/api/v1/assets", json={"kind": "Email", "value": "cfo@northwind.example", "priority": "High"})
    other = owner_a.post("/api/v1/assets", json={"kind": "Domain", "value": "northwind-cdn.example", "priority": "Low"})
    assert email.status_code == 201 and other.status_code == 201
    assert owner_a.post("/api/v1/settings/relations", json={"parent": asset_a, "child": other.json()["id"],
                        "relation": "depends on", "reference": "CDN contract", "days": 30}).status_code == 201
    reply = owner_a.put(f"/api/v1/assets/{asset_a}/owner", json={"team": "  Platform   team ", "contact": "it@northwind.example"})
    assert reply.status_code == 200 and reply.json() == {"team": "Platform team"}
    body = owner_a.get("/api/v1/assets/graph").json()
    nodes = {n["id"]: n for n in body["nodes"]}
    domain = nodes[f"a{asset_a}"]
    assert domain["team"] == "Platform team" and domain["verified"] is True and domain["findings"] >= 1
    derived = [e for e in body["edges"] if e["derived"]]
    assert {"from": f"a{email.json()['id']}", "to": f"a{asset_a}"}.items() <= derived[0].items()
    recorded = [e for e in body["edges"] if not e["derived"]]
    assert recorded[0]["relation"] == "depends on" and recorded[0]["reference"] == "CDN contract"
    assert body["teams"] == ["Platform team"]
    # Isolation: the other workspace sees only its own assets and cannot set an owner on ours.
    other_graph = owner_b.get("/api/v1/assets/graph").json()
    assert all("northwind" not in n["label"] for n in other_graph["nodes"])
    assert owner_b.put(f"/api/v1/assets/{asset_a}/owner", json={"team": "x"}).status_code == 404
    # Clearing the team.
    assert owner_a.put(f"/api/v1/assets/{asset_a}/owner", json={"team": ""}).json() == {"team": None}
    assert owner_a.put(f"/api/v1/assets/{asset_a}/owner", json={"team": "ok", "contact": "not-an-email"}).status_code == 400


def test_graph_needs_a_session(api):
    assert api.get("/api/v1/assets/graph").status_code == 401
