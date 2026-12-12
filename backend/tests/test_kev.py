"""Software inventory matched against the CISA KEV catalog with FIRST EPSS scores (fake HTTP, no network)."""
import json

import pytest

from test_api import api, ingest, sign_up, two_tenants, verified_domain  # noqa: F401  (fixtures/helpers)

CATALOG = {"title": "CISA Catalog of Known Exploited Vulnerabilities", "vulnerabilities": [
    {"cveID": "CVE-2099-0001", "vendorProject": "Microsoft", "product": "Exchange Server",
     "vulnerabilityName": "Synthetic Exchange RCE", "dateAdded": "2099-01-02", "dueDate": "2099-01-23",
     "knownRansomwareCampaignUse": "Known", "requiredAction": "Apply updates per vendor instructions."},
    {"cveID": "CVE-2099-0002", "vendorProject": "Acme", "product": "Widget", "vulnerabilityName": "Synthetic widget bug",
     "dateAdded": "2099-01-03", "dueDate": None, "knownRansomwareCampaignUse": "Unknown", "requiredAction": "Patch."},
    {"cveID": "not-a-cve", "vendorProject": "X", "product": "Y"},
]}


class Reply:
    def __init__(self, status, payload):
        self.status_code = status
        body = json.dumps(payload).encode()

        class Raw:
            def read(self, n, decode_content=True):
                return body[:n]
        self.raw = Raw()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def fake(status=200, payload=None, calls=None):
    def get(url, **kwargs):
        if calls is not None:
            calls.append((url, kwargs.get("params"), kwargs.get("allow_redirects")))
        return Reply(status, payload)
    return get


def epss(calls=None):
    def get(url, **kwargs):
        if calls is not None:
            calls.append(kwargs["params"]["cve"])
        cves = kwargs["params"]["cve"].split(",")
        return Reply(200, {"status": "OK", "data": [{"cve": c, "epss": "0.91234", "percentile": "0.99", "date": "2099-01-04"}
                                                    for c in cves]})
    return get


def test_inventory_matches_kev_and_creates_findings(two_tenants):
    from app.collectors.kev import kev_watch
    owner_a, owner_b, asset_a, _ = two_tenants
    added = owner_a.post("/api/v1/intel/software", json={"vendor": "Microsoft", "product": "Exchange Server 2019",
                                                         "version": "CU14"})
    assert added.status_code == 201, added.text
    assert owner_a.post("/api/v1/intel/software", json={"vendor": "Microsoft", "product": "Exchange Server 2019",
                                                        "version": "CU14"}).status_code == 400   # duplicate
    owner_b.post("/api/v1/intel/software", json={"vendor": "Acme", "product": "Gadget"})          # no match
    calls, scored = [], []
    created = kev_watch(get=fake(payload=CATALOG, calls=calls), epss_get=epss(scored))
    assert created == 1
    assert calls[0][0].startswith("https://www.cisa.gov/") and calls[0][2] is False          # no redirects followed
    assert scored == ["CVE-2099-0001"]                                                        # only matched CVEs scored
    body = owner_a.get("/api/v1/intel/software").json()
    match = body["items"][0]["matches"][0]
    assert match["cve"] == "CVE-2099-0001" and match["epss"] == pytest.approx(0.91234)
    assert body["matched"] == 1 and "FIRST.org" in body["attribution"]
    finding = next(f for f in owner_a.get("/api/v1/findings").json()["items"] if f["type"] == "kev_vulnerability")
    assert finding["category"] == "Vulnerability" and finding["risk"] == "HIGH"
    assert "known ransomware use (CISA)" in finding["reason"]
    detail = owner_a.get(f"/api/v1/findings/{finding['id']}").json()
    assert detail["playbook_guide"]["kind"] == "vulnerability"
    # Runs again without duplicating findings; the other workspace sees nothing of it.
    assert kev_watch(get=fake(payload=CATALOG), epss_get=epss()) == 0
    assert owner_b.get("/api/v1/intel/software").json()["matched"] == 0
    assert not [f for f in owner_b.get("/api/v1/findings").json()["items"] if f["type"] == "kev_vulnerability"]


def test_inventory_permissions_and_validation(two_tenants):
    owner_a, owner_b, *_ = two_tenants
    item = owner_a.post("/api/v1/intel/software", json={"vendor": "Fortinet", "product": "FortiOS"}).json()["id"]
    assert owner_b.delete(f"/api/v1/intel/software/{item}").status_code == 404
    assert owner_a.post("/api/v1/intel/software", json={"vendor": "!", "product": "?"}).status_code == 400
    assert owner_a.delete(f"/api/v1/intel/software/{item}").status_code == 200
    assert owner_a.get("/api/v1/intel/software").json()["items"] == []


def test_catalog_errors_are_readable():
    from app.collectors.kev import parse_catalog, refresh_catalog
    with pytest.raises(ValueError, match="unexpected format"):
        parse_catalog({"nope": 1})
    with pytest.raises(ValueError, match="rate limit"):
        refresh_catalog(get=fake(status=429, payload={}))
    with pytest.raises(ValueError, match="HTTP 500"):
        refresh_catalog(get=fake(status=500, payload={}))
