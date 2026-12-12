"""Exposure timeline (app.timeline, /findings/{id}/timeline and /clusters/{id}/timeline)."""
from test_api import api, ingest, sign_up, two_tenants, verified_domain  # noqa: F401  (fixtures/helpers)


def finding_id(client, url):
    items = client.get("/api/v1/findings", params={"page_size": 100}).json()["items"]
    return next(f["id"] for f in items if f["url"] == url and f["type"] in ("credential_pair", "email"))


def test_a_finding_timeline_follows_detection_reviews_and_spread(two_tenants):
    owner_a, owner_b, asset_a, _ = two_tenants
    leak = "admin@northwind.example password=NOT_A_REAL_SECRET"
    ingest(asset_a, leak, url="https://t.me/leak_hub/9", source="telegram")
    ingest(asset_a, leak, url="https://pastebin.com/raw/admin123")
    target = finding_id(owner_a, "https://t.me/leak_hub/9")
    reply = owner_a.post(f"/api/v1/findings/{target}/review",
                         json={"decision": "Confirmed", "note": "real account", "expected_revision": 0})
    assert reply.status_code == 200, reply.text
    owner_a.get("/api/v1/clusters")                                  # correlation runs when clusters are read
    body = owner_a.get(f"/api/v1/findings/{target}/timeline").json()
    kinds = [e["kind"] for e in body["events"]]
    assert kinds.count("detected") == 1                              # only the finding itself is "detected"
    assert "review" in kinds and "also_seen" in kinds and "correlated" in kinds
    assert [e["at"] for e in body["events"]] == sorted(e["at"] for e in body["events"])
    review = next(e for e in body["events"] if e["kind"] == "review")
    assert review["values"]["decision"] == "Confirmed" and review["actor"] == "owner@northwind.example"
    assert "telegram" in body["summary"]["sources"] and "pastebin" in body["summary"]["sources"]
    assert "NOT_A_REAL_SECRET" not in str(body)
    # Another workspace cannot read it.
    assert owner_b.get(f"/api/v1/findings/{target}/timeline").status_code == 404


def test_a_cluster_timeline_merges_members_and_its_decision(two_tenants):
    owner_a, owner_b, asset_a, _ = two_tenants
    leak = "ceo@northwind.example password=NOT_A_REAL_SECRET"
    ingest(asset_a, leak, url="https://t.me/leak_hub/11", source="telegram")
    ingest(asset_a, leak, url="https://pastebin.com/raw/ceo12345")
    cluster = next(c for c in owner_a.get("/api/v1/clusters").json()["items"] if "ceo" in c["indicator"].lower()
                   or c["findings"] >= 2)
    decided = owner_a.post(f"/api/v1/clusters/{cluster['id']}/decision", json={"decision": "Confirmed", "note": "same"})
    assert decided.status_code == 200, decided.text
    body = owner_a.get(f"/api/v1/clusters/{cluster['id']}/timeline").json()
    kinds = [e["kind"] for e in body["events"]]
    assert kinds.count("detected") >= 2 and "cluster_decision" in kinds and body["display_id"].startswith("EX-")
    assert body["status"] == "Confirmed"
    assert owner_b.get(f"/api/v1/clusters/{cluster['id']}/timeline").status_code == 404


def test_timelines_need_a_session(api):
    assert api.get("/api/v1/findings/1/timeline").status_code == 401
    assert api.get("/api/v1/clusters/1/timeline").status_code == 401
