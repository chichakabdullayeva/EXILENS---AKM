"""Cross-source correlation into exposure clusters (app.correlation and /api/v1/clusters)."""
from test_api import api, ingest, sign_up, two_tenants, verified_domain  # noqa: F401  (fixtures/helpers)

LEAK = "admin@northwind.example password=NOT_A_REAL_SECRET"


def test_the_same_address_in_several_sources_becomes_one_explained_cluster(two_tenants):
    owner_a, owner_b, asset_a, _ = two_tenants
    ingest(asset_a, "dump:\nops@northwind.example:NOT_A_REAL_SECRET", url="https://t.me/leak_hub/7", source="telegram")
    ingest(asset_a, "config SMTP_USER=ops@northwind.example", url="https://github.com/o/r/blob/main/.env",
           source="github_search")
    ingest(asset_a, "list ops@northwind.example", url="https://pastebin.com/raw/ops12345")
    ingest(asset_a, "status: northwind.example is down", url="https://pastebin.com/raw/down1234")   # domain only
    body = owner_a.get("/api/v1/clusters").json()
    clusters = [c for c in body["items"] if c["indicator"].startswith("op")]
    assert len(clusters) == 1
    cluster = clusters[0]
    assert cluster["display_id"].startswith("EX-") and cluster["group"] == "account"
    assert cluster["sources"] == ["github_search", "pastebin", "telegram"] and cluster["locations"] == 3
    assert cluster["confidence"] == "High" and cluster["status"] == "Open"
    assert "3 independent source type(s)" in cluster["reasons"][0]
    assert {m["type"] for m in cluster["members"]} == {"email", "credential_pair"}
    assert "NOT_A_REAL_SECRET" not in str(body)
    # A domain mention alone is never correlated, and the other workspace sees nothing.
    assert all(c["group"] != "domain" for c in body["items"])
    assert all("northwind" not in c["indicator"] for c in owner_b.get("/api/v1/clusters").json()["items"])


def test_reposts_in_one_source_type_have_low_confidence(two_tenants):
    owner_a, _, asset_a, _ = two_tenants
    ingest(asset_a, "user=backoffice_admin northwind.example", url="https://pastebin.com/raw/aaaa1111")
    ingest(asset_a, "user=backoffice_admin northwind.example", url="https://pastebin.com/raw/bbbb2222")
    cluster = next(c for c in owner_a.get("/api/v1/clusters").json()["items"] if c["group"] == "username")
    assert cluster["confidence"] == "Low" and "reposts" in " ".join(cluster["reasons"])


def test_confirming_a_cluster_reviews_only_undecided_findings(two_tenants):
    owner_a, owner_b, asset_a, _ = two_tenants
    ingest(asset_a, LEAK, url="https://t.me/leak_hub/9", source="telegram")
    ingest(asset_a, LEAK, url="https://pastebin.com/raw/admin123")
    cluster = next(c for c in owner_a.get("/api/v1/clusters").json()["items"] if c["indicator"].startswith("ad"))
    first, *_ = [m["finding_id"] for m in cluster["members"]]
    review = owner_a.post(f"/api/v1/findings/{first}/review",
                          json={"decision": "Rejected", "note": "test account", "expected_revision": 0})
    assert review.status_code == 200, review.text
    other = owner_b.post(f"/api/v1/clusters/{cluster['id']}/decision", json={"decision": "Confirmed", "note": "x"})
    assert other.status_code == 404                                       # another workspace cannot decide it
    reply = owner_a.post(f"/api/v1/clusters/{cluster['id']}/decision",
                         json={"decision": "Confirmed", "note": "same admin account in two leaks"})
    assert reply.status_code == 200
    assert reply.json()["findings_confirmed"] == len(cluster["members"]) - 1     # the rejected one is kept
    again = next(c for c in owner_a.get("/api/v1/clusters").json()["items"] if c["id"] == cluster["id"])
    assert again["status"] == "Confirmed"
    bad = owner_a.post(f"/api/v1/clusters/{cluster['id']}/decision", json={"decision": "Maybe", "note": "x"})
    assert bad.status_code == 422


def test_the_worker_job_correlates_every_workspace(two_tenants):
    from app import auto_monitoring as auto
    from app.correlation import correlate_all
    _, _, asset_a, _ = two_tenants
    ingest(asset_a, LEAK, url="https://t.me/leak_hub/11", source="telegram")
    ingest(asset_a, LEAK, url="https://pastebin.com/raw/admin999")
    assert "auto:correlation" in {key for key, *_ in auto.automatic_jobs()}
    assert correlate_all() >= 2 and correlate_all() == 0                  # idempotent
