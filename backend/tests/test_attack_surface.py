"""Attack surface: email security posture, subdomain inventory with takeover checks, look-alike domains, takedown."""
from sqlalchemy import select

from test_api import api, sign_up  # noqa: F401
from test_response_intel import findings_for, verify

DOMAIN = "northwind.example"


def zone(records):
    """A fake public DNS: {(name, type): answers}; a name absent from the zone does not exist."""
    names = {name for name, _ in records}

    def lookup(name, rdtype, lifetime=4.0):
        if (name, rdtype) in records:
            return "ok", list(records[(name, rdtype)])
        return ("nodata", []) if name in names else ("nxdomain", [])
    return lookup


BASE_ZONE = {
    (DOMAIN, "MX"): ["10 mx.northwind.example"],
    (DOMAIN, "TXT"): ["v=spf1 include:_spf.mail.example ?all", "google-site-verification=abc"],
    (f"_dmarc.{DOMAIN}", "TXT"): ["v=DMARC1; p=none; rua=mailto:dmarc@northwind.example"],
    (f"selector1._domainkey.{DOMAIN}", "TXT"): ["v=DKIM1; k=rsa; p=MIIBIjANBg"],
}


def test_email_security_posture_and_gaps(api, monkeypatch):
    from app.collectors.email_security import email_security_check, posture
    sign_up(api)
    asset_id = verify(api, monkeypatch)
    assert email_security_check(asset_id, lookup=zone(BASE_ZONE)) == 1
    finding = next(f for f in findings_for(asset_id) if f.entity_type == "email_security")
    assert finding.entity_masked == "DMARC: p=none (monitoring only)" and finding.risk_level == "MEDIUM"
    detail = api.get(f"/api/v1/findings/{finding.id}").json()
    assert detail["finding"]["category"] == "Email security" and detail["finding"]["url"] is None
    assert detail["playbook"][0] == "Publish or correct the DNS record named in this finding."
    surface = api.get("/api/v1/attack-surface").json()["domains"][0]
    email = surface["email"]
    assert (email["spf"]["status"], email["dmarc"]["status"], email["dkim"]["selectors"]) == ("warn", "warn", ["selector1"])
    assert email["receives_mail"] is True and email["grade"] in ("B", "C")
    # No DMARC and SPF allowing anyone: two gaps; MTA-STS in enforce mode passes.
    weak = {**BASE_ZONE, (DOMAIN, "TXT"): ["v=spf1 +all"], (f"_mta-sts.{DOMAIN}", "TXT"): ["v=STSv1; id=20261201"]}
    del weak[(f"_dmarc.{DOMAIN}", "TXT")]
    result = posture(DOMAIN, lookup=zone(weak), fetch=lambda d: "version: STSv1\nmode: enforce\nmx: *.northwind.example")
    assert result["issues"] == ["SPF: allows any sender (+all)", "DMARC: no record"]
    assert result["mta_sts"] == {"status": "pass", "mode": "enforce", "hint": None}


def test_a_dns_failure_is_a_failed_check_not_a_missing_record(api, monkeypatch):
    from app.collectors.email_security import email_security_check
    from app.db import get_session
    from app.models import SourceRun
    sign_up(api)
    asset_id = verify(api, monkeypatch)
    silent = lambda name, rdtype, lifetime=4.0: ("error", [])  # noqa: E731
    try:
        email_security_check(asset_id, lookup=silent)
    except ValueError as exc:
        assert "DNS did not answer" in str(exc)
    assert not [f for f in findings_for(asset_id) if f.entity_type == "email_security"]
    with get_session() as db:
        assert db.scalars(select(SourceRun.status).where(SourceRun.source == "email_security")).all() == ["Failed"]


def test_subdomain_inventory_reports_new_hosts_and_dangling_cnames(api, monkeypatch):
    from app.collectors.subdomains import subdomain_inventory
    from app.db import get_session
    from app.models import Delivery
    sign_up(api)
    asset_id = verify(api, monkeypatch, priority="High")
    rows = [{"name_value": f"vpn.{DOMAIN}\n*.{DOMAIN}"}, {"name_value": f"old.{DOMAIN}"},
            {"name_value": "vpn.northwind.example.evil.example"}]
    dns = zone({(f"vpn.{DOMAIN}", "A"): ["203.0.113.10"], (f"old.{DOMAIN}", "CNAME"): ["old-app.herokuapp.com"]})
    subdomain_inventory(asset_id, fetch=lambda d: rows, lookup=dns)
    found = findings_for(asset_id)
    # First inventory: only the dangling CNAME is a finding (Heroku app no longer exists).
    assert [(f.entity_type, f.entity_masked) for f in found] == [
        ("subdomain_takeover", f"old.{DOMAIN} -> old-app.herokuapp.com")]
    assert found[0].risk_level == "HIGH"
    with get_session() as db:
        assert db.scalars(select(Delivery).where(Delivery.finding_id == found[0].id)).all()
    rows.append({"name_value": f"dev.{DOMAIN}"})
    subdomain_inventory(asset_id, fetch=lambda d: rows, lookup=dns)
    assert ("subdomain", f"dev.{DOMAIN}") in [(f.entity_type, f.entity_masked) for f in findings_for(asset_id)]
    subdomains = api.get("/api/v1/attack-surface").json()["domains"][0]["subdomains"]
    assert subdomains[0]["name"] == f"old.{DOMAIN}" and subdomains[0]["takeover"] == "Heroku"
    assert {s["name"] for s in subdomains} == {f"vpn.{DOMAIN}", f"old.{DOMAIN}", f"dev.{DOMAIN}"}
    assert next(s for s in subdomains if s["name"] == f"vpn.{DOMAIN}")["addresses"] == ["203.0.113.10"]


def test_registered_lookalikes_are_findings_and_mail_capable_ones_alert(api, monkeypatch):
    from app import takedown
    from app.collectors.typosquat import lookalike_scan
    from app.db import get_session
    from app.models import Delivery
    sign_up(api)
    asset_id = verify(api, monkeypatch)
    dns = zone({("nortwind.example", "A"): ["198.51.100.7"],
                ("northwind-login.example", "A"): ["198.51.100.8"], ("northwind-login.example", "MX"): ["10 mail.x.example"]})
    assert lookalike_scan(asset_id, lookup=dns) == 2
    found = {f.entity_masked: f for f in findings_for(asset_id) if f.entity_type == "lookalike"}
    assert set(found) == {"nortwind.example", "northwind-login.example"}
    assert found["northwind-login.example"].risk_level == "HIGH" and found["nortwind.example"].risk_level == "MEDIUM"
    with get_session() as db:
        alerted = set(db.scalars(select(Delivery.finding_id)))
    assert found["northwind-login.example"].id in alerted and found["nortwind.example"].id not in alerted
    surface = api.get("/api/v1/attack-surface").json()["domains"][0]["lookalikes"]
    assert surface[0]["name"] == "northwind-login.example" and surface[0]["mx"] is True
    assert surface[0]["technique"] == "added word"
    rdap = {"entities": [{"roles": ["registrar"], "vcardArray": ["vcard", [["fn", {}, "text", "Example Registrar LLC"]]],
                          "entities": [{"roles": ["abuse"], "vcardArray": ["vcard", [
                              ["email", {}, "text", "abuse@registrar.example"], ["tel", {}, "uri", "tel:+1.5550100"]]]}]}]}
    monkeypatch.setattr(takedown, "fetch_rdap", lambda name: rdap)
    prepared = api.post(f"/api/v1/attack-surface/lookalikes/{surface[0]['id']}/takedown").json()
    assert (prepared["registrar"], prepared["abuse_email"], prepared["abuse_phone"]) == (
        "Example Registrar LLC", "abuse@registrar.example", "+1.5550100")
    assert "Northwind" in prepared["letter"] and "MX record" in prepared["letter"] and prepared["error"] is None
    from_finding = api.post(f"/api/v1/findings/{found['nortwind.example'].id}/takedown").json()
    assert from_finding["domain"] == "nortwind.example" and from_finding["registrar"] == "Example Registrar LLC"
    other = next(f for f in findings_for(asset_id) if f.entity_type != "lookalike") if len(findings_for(asset_id)) > 2 else None
    assert other is None or api.post(f"/api/v1/findings/{other.id}/takedown").status_code == 400


def test_a_wildcard_suffix_counts_only_mail_records():
    from app.collectors.typosquat import registration, wildcard_suffixes
    everything = lambda name, rdtype, lifetime=4.0: ("ok", ["192.0.2.1"]) if rdtype == "A" else ("nodata", [])  # noqa: E731
    assert wildcard_suffixes({"ws"}, everything) == {"ws"}
    assert registration("northwind.ws", everything, True) == (False, [], False)


def test_permutations_cover_the_usual_tricks():
    from app.collectors.typosquat import MAX_CANDIDATES, permutations
    candidates = permutations("exilens.site")
    assert {"exi1ens.site": "homoglyph", "exilens.com": "other TLD", "exilens-login.site": "added word",
            "exlens.site": "omission", "eixlens.site": "transposition"}.items() <= candidates.items()
    assert "exilens.site" not in candidates and len(candidates) <= MAX_CANDIDATES


def test_attack_surface_checks_are_scheduled_for_every_verified_domain(api, monkeypatch):
    from app import auto_monitoring as auto
    sign_up(api)
    asset_id = verify(api, monkeypatch)
    labels = {label for _, _, label, _ in auto.automatic_jobs()}
    assert {f"email security asset {asset_id}", f"subdomain inventory asset {asset_id}",
            f"look-alike domains asset {asset_id}"} <= labels
    checks = {c["source"]: c for c in api.get("/api/v1/sources").json()["automatic"]["checks"]}
    assert all(checks[name]["configured"] for name in ("email_security", "subdomains", "typosquat"))


def test_dkim_keys_of_common_providers_are_recognised():
    from app.collectors.email_security import posture
    records = {**BASE_ZONE, (f"resend._domainkey.{DOMAIN}", "TXT"): ["p=MIGfMA0GCSqGSIb3DQEB"]}
    del records[(f"selector1._domainkey.{DOMAIN}", "TXT")]
    assert posture(DOMAIN, lookup=zone(records))["dkim"]["selectors"] == ["resend"]
