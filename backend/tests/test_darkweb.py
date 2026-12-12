"""Dark-web intelligence: Ransomware.live (approved feed), reviewed onion pages through Tor, matching, deduplication,
alerts, isolation and the workspace overview. Every network answer is a local fixture; nothing leaves the machine."""
from types import SimpleNamespace

import httpx
import pytest
import requests
from sqlalchemy import func, select

from test_api import api, sign_up, verified_domain  # noqa: F401

ADMIN = "owner@northwind.example"
ONION = "http://" + "a" * 56 + ".onion/"
OTHER_ONION = "http://" + "b" * 56 + ".onion/"


def victims(*records):
    return [{"victim": "Placeholder Co", "group": "examplegroup", "domain": "", "discovered": "2026-12-02T05:51:11",
             "attackdate": "", "country": "US", "activity": "", "description": "", "press": "None",
             "url": "https://www.ransomware.live/id/abc", "claim_url": ONION, **record} for record in records]


@pytest.fixture
def darkweb_on(monkeypatch):
    monkeypatch.setenv("DARKWEB_ENABLED", "true")
    from app import platform_settings as ps
    ps.save("ransomware_live_approved", "1")
    from app.collectors import ransomware_live
    ransomware_live._cache.clear()
    yield
    ransomware_live._cache.clear()


class Reply:
    def __init__(self, status, body=b"[]"):
        self.status_code, self.raw = status, SimpleNamespace(read=lambda limit, decode_content=True: body[:limit])

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def scripted(*answers):
    calls = []

    def get(url, **kwargs):
        calls.append((url, kwargs))
        answer = answers[len(calls) - 1]
        if isinstance(answer, Exception):
            raise answer
        return answer
    return get, calls


# -- Ransomware.live: parsing, errors, rate limits, timeouts ----------------------------------------------------------

def test_victim_records_are_parsed_and_normalized():
    from app.collectors.ransomware_live import parse_victims
    parsed = parse_victims([
        {"victim": "Northwind Traders Inc", "group": "examplegroup", "domain": "https://WWW.Northwind.example/about",
         "discovered": "2026-12-02T05:51:11.118165+00:00", "country": "US", "activity": "Healthcare",
         "url": "https://www.ransomware.live/id/Tm9ydGh3aW5k", "claim_url": ONION + "post/1", "press": "None",
         "description": "<b>About</b> Northwind"},
        {"victim": "", "group": "x"}, "not a record", {"victim": "No group"},
        {"victim": "Contoso", "group": "examplegroup", "domain": "not a domain", "url": "javascript:alert(1)",
         "claim_url": "http://127.0.0.1/"},
    ])
    assert len(parsed) == 2
    first, second = parsed
    assert first["domain"] == "northwind.example" and first["leak_site"] == "a" * 56 + ".onion"
    assert first["url"] == "https://www.ransomware.live/id/Tm9ydGh3aW5k" and "<" not in first["description"]
    assert second["domain"] == "" and second["leak_site"] == ""                  # never a non-onion "leak site"
    assert second["url"].startswith("https://www.ransomware.live/group/")         # unsafe links are replaced
    with pytest.raises(ValueError, match="unexpected response"):
        parse_victims("oops")


def test_errors_rate_limits_and_timeouts_are_reported_with_bounded_retries(api, monkeypatch):
    from app.collectors.ransomware_live import fetch_json
    sleeps = []
    get, calls = scripted(Reply(503), Reply(502), Reply(200, b'[{"victim": "A", "group": "g"}]'))
    assert fetch_json("https://api.ransomware.live/v2/recentvictims", get=get, sleep=sleeps.append) == [
        {"victim": "A", "group": "g"}]
    assert sleeps == [1, 2] and len(calls) == 3                                    # exponential back-off
    assert calls[0][1]["allow_redirects"] is False
    get, calls = scripted(Reply(429))
    with pytest.raises(ValueError, match="rate limit"):
        fetch_json("https://api.ransomware.live/v2/recentvictims", get=get, sleep=sleeps.append)
    assert len(calls) == 1                                                        # a 429 is never hammered
    get, calls = scripted(*(requests.Timeout() for _ in range(3)))
    with pytest.raises(ValueError, match=r"did not answer after 3 attempts \(timeout\)"):
        fetch_json("https://api.ransomware.live/v2/recentvictims", get=get, sleep=lambda _: None)
    get, _ = scripted(Reply(200, b"<html>maintenance</html>"))
    with pytest.raises(ValueError, match="not JSON"):
        fetch_json("https://api.ransomware.live/v2/recentvictims", get=get, sleep=lambda _: None)
    get, _ = scripted(Reply(404))
    with pytest.raises(ValueError, match="HTTP 404"):
        fetch_json("https://api.ransomware.live/v2/recentvictims", get=get, sleep=lambda _: None)


def test_responses_are_cached_and_the_base_url_cannot_point_elsewhere(api, monkeypatch):
    from app.collectors import ransomware_live
    ransomware_live._cache.clear()
    get, calls = scripted(Reply(200, b'[{"victim": "A", "group": "g"}]'))
    assert ransomware_live.recent_victims(get=get, now=1000)[0]["victim"] == "A"
    assert ransomware_live.recent_victims(get=get, now=1000 + 1700)[0]["victim"] == "A"
    assert len(calls) == 1                                                        # cached for 30 minutes
    assert calls[0][0] == "https://api.ransomware.live/v2/recentvictims"
    for bad in ("http://api.ransomware.live/v2", "https://169.254.169.254/latest", "https://evil.example/v2",
                "https://user@api.ransomware.live/v2"):
        monkeypatch.setenv("RANSOMWARE_LIVE_BASE_URL", bad)
        with pytest.raises(ValueError, match="RANSOMWARE_LIVE_BASE_URL"):
            ransomware_live.base_url()
    ransomware_live._cache.clear()


def test_the_optional_api_key_is_sent_only_when_saved(api, monkeypatch):
    from cryptography.fernet import Fernet
    from app import platform_settings as ps
    from app.collectors.ransomware_live import headers
    monkeypatch.setenv("EXILENS_PLATFORM_ENCRYPTION_KEY", Fernet.generate_key().decode())
    monkeypatch.delenv("RANSOMWARE_LIVE_API_KEY", raising=False)
    assert "X-API-KEY" not in headers()
    ps.save("ransomware_live_api_key", "not-a-real-key")
    assert headers()["X-API-KEY"] == "not-a-real-key"


# -- matching ---------------------------------------------------------------------------------------------------------

def test_domain_and_company_name_matching_avoids_false_positives():
    from app.collectors.ransomware_live import match, parse_victims
    names = {"northwind traders"}
    def record(victim, domain=""):
        return parse_victims(victims({"victim": victim, "domain": domain}))[0]
    assert match(record("Northwind Traders", "mail.northwind.example"), "northwind.example", names) == ("domain+name", "HIGH")
    assert match(record("Some Hospital", "northwind.example"), "northwind.example", names) == ("domain", "MEDIUM")
    assert match(record("northwind.example"), "northwind.example", names) == ("domain", "MEDIUM")
    assert match(record("Northwind Traders GmbH"), "northwind.example", names) == ("name", "MEDIUM")
    for unrelated in (record("Northwind Traders Logistics"), record("Northwind"), record("x", "xnorthwind.example"),
                      record("northwind.example.evil.test"), record("x", "northwind.example.evil.test")):
        assert match(unrelated, "northwind.example", names) is None


def test_onion_page_matching_uses_whole_tokens():
    from app.collectors.onion import match_page
    names = {"northwind traders"}
    assert match_page("Leak of northwind.example staff data", "northwind.example", names)[0][:3] == (
        "domain", "northwind.example", "MEDIUM")
    assert match_page("Northwind Traders: northwind.example", "northwind.example", names)[0][2] == "HIGH"
    assert match_page("New victim: Northwind  Traders, 40 GB", "northwind.example", names)[0][:3] == (
        "phrase", "northwind traders", "LOW")
    assert match_page("files of northwind.example", "northwind.example", {"northwind"})[0][0] == "domain"
    for text in ("xnorthwind.example", "northwind.example.evil.test", "NorthwindTraders", "Northwind Tradersville",
                 "northwind-traders.net", "ceo@northwind traders"):
        assert match_page(text, "northwind.example", names) == []


# -- onion collector: allowlist, SSRF, redirects, size --------------------------------------------------------------

@pytest.mark.parametrize("address", [
    "http://127.0.0.1/", "http://localhost/", "http://169.254.169.254/latest/meta-data/", "http://10.0.0.5/",
    "https://example.com/", "ftp://" + "a" * 56 + ".onion/", "http://user:pw@" + "a" * 56 + ".onion/",
    "http://" + "a" * 56 + ".onion:8080/", "http://" + "a" * 16 + ".onion/", "http://" + "a" * 56 + ".onion.evil.test/",
    "http://" + "a" * 56 + ".onion/#x", "file:///etc/passwd", "javascript:alert(1)"])
def test_only_v3_onion_pages_on_standard_ports_are_accepted(address):
    from app.darkweb import onion_url
    with pytest.raises(ValueError):
        onion_url(address)


def test_the_allowlist_is_normalized_and_explains_rejections():
    from app.darkweb import parse_allowlist
    accepted, rejected = parse_allowlist(f"# reviewed 2026-12-02\n{ONION.upper().replace('HTTP', 'http')}\n{ONION}\n"
                                         "http://127.0.0.1/\n")
    assert accepted == [ONION] and rejected == [("http://127.0.0.1/", "Only v3 .onion addresses (56 characters) can be added.")]


def mock_client(routes):
    def handler(request):
        answer = routes[str(request.url)]
        return answer(request) if callable(answer) else answer
    return httpx.Client(transport=httpx.MockTransport(handler), follow_redirects=False)


def test_pages_are_read_through_tor_only_within_the_allowlist():
    from app.collectors.onion import fetch_page, page_text
    hosts = {"a" * 56 + ".onion"}
    page = ("<html><head><title>Victims</title><script>alert(1)</script><style>p{}</style></head>"
            "<body><p>northwind.example</p><form><input name=q></form></body></html>").encode()
    client = mock_client({
        ONION: httpx.Response(302, headers={"location": "/blog"}),
        ONION + "blog": httpx.Response(200, headers={"content-type": "text/html; charset=utf-8"}, content=page),
    })
    final, body, encoding, content_type = fetch_page(ONION, hosts, client)
    assert final == ONION + "blog"
    title, text = page_text(body, encoding, content_type)
    assert title == "Victims" and "northwind.example" in text and "alert" not in text and "p{}" not in text
    for location in ("https://example.com/", "http://127.0.0.1/", OTHER_ONION, "http://169.254.169.254/"):
        client = mock_client({ONION: httpx.Response(301, headers={"location": location})})
        with pytest.raises(ValueError, match="redirect away"):
            fetch_page(ONION, hosts, client)
    with pytest.raises(ValueError, match="not on the allowlist"):
        fetch_page(OTHER_ONION, hosts, mock_client({}))


def test_binary_and_oversized_pages_are_refused():
    from app.collectors.onion import fetch_page
    hosts = {"a" * 56 + ".onion"}
    client = mock_client({ONION: httpx.Response(200, headers={"content-type": "application/zip"}, content=b"PK")})
    with pytest.raises(ValueError, match="Not a text page"):
        fetch_page(ONION, hosts, client)
    big = b"<p>" + b"x" * 2_000 + b"</p>"
    client = mock_client({ONION: httpx.Response(200, headers={"content-type": "text/html"}, content=big)})
    with pytest.raises(ValueError, match="larger than the size limit"):
        fetch_page(ONION, hosts, client, limit=1_000)


def test_the_tor_client_resolves_names_through_the_proxy(monkeypatch):
    from app.collectors import onion
    seen = {}
    monkeypatch.setattr(onion.httpx, "Client", lambda **kwargs: seen.update(kwargs) or "client")
    monkeypatch.setenv("TOR_SOCKS_HOST", "tor")
    monkeypatch.setenv("TOR_SOCKS_PORT", "9050")
    assert onion.tor_client() == "client"
    assert seen["proxy"] == "socks5h://tor:9050"                                   # remote DNS inside Tor
    assert seen["follow_redirects"] is False and seen["trust_env"] is False


def test_tor_starts_inside_the_worker_only_when_switched_on(monkeypatch):
    from app.tor_process import start_if_enabled
    started = []
    def popen(command, **_):
        started.append(command)
        return "process"
    kwargs = dict(which=lambda name: "/usr/bin/tor", popen=popen, probe=lambda host, port: False)
    assert start_if_enabled(**kwargs) is None and started == []                  # off by default
    monkeypatch.setenv("DARKWEB_ENABLED", "true")
    monkeypatch.setenv("DARKWEB_TOR_ENABLED", "true")
    assert start_if_enabled(**kwargs) == "process"
    assert started[0][1:3] == ["--SocksPort", "127.0.0.1:9050"]                    # never on a public interface
    monkeypatch.setenv("TOR_SOCKS_HOST", "tor")
    assert start_if_enabled(**kwargs) is None and len(started) == 1               # external proxy: nothing started


# -- pipeline integration: findings, deduplication, alerts, overview -----------------------------------------------

def test_a_ransomware_live_claim_becomes_one_finding_with_an_alert_and_no_duplicates(api, monkeypatch, darkweb_on):
    from app.collectors.ransomware_live import ransomware_live_collect
    from app.darkweb_models import DarkwebSighting
    from app.db import get_session
    from app.models import Delivery, Finding, FindingAsset, SourceRun
    sign_up(api)
    asset_id = verified_domain(api, monkeypatch)
    records = victims({"victim": "NW Group Holdings", "domain": "www.northwind.example", "group": "examplegroup"},
                      {"victim": "Unrelated Hospital", "domain": "hospital.example"})
    from app.collectors.ransomware_live import parse_victims
    assert ransomware_live_collect(victims=parse_victims(records)) == 1
    assert ransomware_live_collect(victims=parse_victims(records)) == 0            # same claim again: no duplicate
    with get_session() as db:
        findings = db.scalars(select(Finding).join(FindingAsset).where(FindingAsset.asset_id == asset_id)).all()
        assert [(f.source_type, f.entity_type, f.risk_level) for f in findings] == [
            ("ransomware_live", "ransomware_claim", "HIGH")]
        assert db.scalars(select(Delivery.status).where(Delivery.finding_id == findings[0].id)).all()
        sighting = db.scalars(select(DarkwebSighting)).one()
        assert (sighting.match_kind, sighting.confidence, sighting.finding_id) == ("domain", "MEDIUM", findings[0].id)
        assert sighting.last_seen >= sighting.first_seen
        assert db.scalar(select(func.count()).select_from(SourceRun).where(SourceRun.source == "ransomware_live")) == 2
    body = api.get("/api/v1/darkweb").json()
    item = body["items"][0]
    assert item["verification"] == "Likely exposure"                               # never "Confirmed" by itself
    assert (item["confidence"], item["source_label"], item["group"]) == ("MEDIUM", "Ransomware.live", "examplegroup")
    assert body["summary"]["ransomware_claims"] == 1 and body["summary"]["high_risk"] == 1


def test_two_independent_trackers_raise_the_confidence(api, monkeypatch, darkweb_on):
    from app.collectors import ransomware
    from app.collectors.ransomware_live import parse_victims, ransomware_live_collect
    sign_up(api)
    asset_id = verified_domain(api, monkeypatch)
    ransomware.ransomware_watch(asset_id, recent=lambda: [("examplegroup", "northwind.example", "2026-12-02", "", "")],
                                search=lambda term: [])
    ransomware_live_collect(victims=parse_victims(victims({"victim": "northwind.example"})))
    items = api.get("/api/v1/darkweb").json()["items"]
    assert {item["source_type"]: item["confidence"] for item in items} == {"ransomware_watch": "HIGH",
                                                                            "ransomware_live": "HIGH"}
    assert {tuple(item["corroborated_by"]) for item in items} == {("RansomLook",), ("Ransomware.live",)}


def test_onion_mentions_are_unverified_and_weak_names_do_not_alert(api, monkeypatch, darkweb_on):
    from app import platform_settings as ps
    from app.collectors.onion import onion_collect
    from app.db import get_session
    from app.models import Delivery, Finding
    monkeypatch.setenv("DARKWEB_TOR_ENABLED", "true")
    sign_up(api)
    verified_domain(api, monkeypatch)
    api.post("/api/v1/assets", json={"kind": "Brand", "value": "Northwind Traders", "priority": "Medium"})
    second = "http://" + "c" * 56 + ".onion/list"
    ps.save("darkweb_onion_allowlist", f"{ONION}\n{second}")
    client = mock_client({
        ONION: httpx.Response(200, headers={"content-type": "text/html"},
                              content=b"<title>Leaks</title><p>Files of northwind.example for sale</p>"),
        second: httpx.Response(200, headers={"content-type": "text/plain"}, content=b"northwind traders mentioned"),
    })
    assert onion_collect(client=client) == 2
    with get_session() as db:
        rows = {f.source_url: f for f in db.scalars(select(Finding).where(Finding.source_type == "onion_page"))}
        assert rows[ONION].risk_level == "HIGH" and rows[second].risk_level == "MEDIUM"
        alerted = set(db.scalars(select(Delivery.finding_id)))
        assert rows[ONION].id in alerted and rows[second].id not in alerted       # a weak name match never alerts
    items = {item["source_url"]: item for item in api.get("/api/v1/darkweb").json()["items"]}
    assert (items[ONION]["confidence"], items[ONION]["verification"]) == ("MEDIUM", "Unverified finding")
    assert items[second]["confidence"] == "LOW"
    assert onion_collect(client=client) == 0                                       # deduplicated on the next run


def test_disabled_collectors_do_nothing_and_are_not_scheduled(api, monkeypatch):
    from app import auto_monitoring as auto
    from app import platform_settings as ps
    from app.collectors.onion import onion_collect
    from app.collectors.ransomware_live import ransomware_live_collect
    sign_up(api)
    verified_domain(api, monkeypatch)
    ps.save("ransomware_live_approved", "1")
    ps.save("darkweb_onion_allowlist", ONION)
    monkeypatch.setenv("DARKWEB_TOR_ENABLED", "true")
    for name in ("DARKWEB_ENABLED",):
        monkeypatch.delenv(name, raising=False)
    assert ransomware_live_collect(victims=[]) == 0 and onion_collect(client=mock_client({})) == 0
    keys = [key for key, _, _, _ in auto.automatic_jobs()]
    assert "auto:ransomware-live" not in keys and "auto:onion-pages" not in keys
    monkeypatch.setenv("DARKWEB_ENABLED", "true")
    ps.save("ransomware_live_approved", "")                                       # no written approval recorded
    assert "auto:ransomware-live" not in [key for key, _, _, _ in auto.automatic_jobs()]
    assert ransomware_live_collect(victims=[]) == 0


def test_a_failed_tor_collector_does_not_stop_the_feed(api, monkeypatch, darkweb_on):
    from app import auto_monitoring as auto
    from app import platform_settings as ps
    from app.collectors import onion, ransomware_live
    monkeypatch.setenv("DARKWEB_TOR_ENABLED", "true")
    sign_up(api)
    verified_domain(api, monkeypatch)
    ps.save("darkweb_onion_allowlist", ONION)
    def refuse(request):
        raise httpx.ConnectError("SOCKS proxy refused", request=request)
    monkeypatch.setattr(onion, "tor_client", lambda: mock_client({ONION: refuse}))
    monkeypatch.setattr(ransomware_live, "recent_victims",
                        lambda: ransomware_live.parse_victims(victims({"victim": "northwind.example"})))
    jobs = [job for job in auto.automatic_jobs() if job[0] in ("auto:ransomware-live", "auto:onion-pages")]
    assert [job[1] for job in jobs] == [3600, 3600]
    monkeypatch.setattr(auto, "automatic_jobs", lambda: jobs)
    results = {label: (status, detail) for label, status, detail in auto.run_automatic()}
    assert results["ransomware.live victims"] == ("OK", 1)
    assert results["reviewed onion pages"][0] == "Failed" and "Check that Tor is running" in results["reviewed onion pages"][1]
    status = api.get("/api/v1/darkweb").json()
    assert [c["enabled"] for c in status["collectors"]] == [True, True, True]


def test_administrators_manage_sources_and_run_a_collection(api, monkeypatch, darkweb_on):
    from app.collectors import ransomware_live
    sign_up(api)
    verified_domain(api, monkeypatch)
    assert api.get("/api/v1/platform/darkweb").status_code == 404                  # not advertised to others
    monkeypatch.setenv("EXILENS_PLATFORM_ADMINS", ADMIN)
    refused = api.put("/api/v1/platform/darkweb", json={"allowlist": "http://169.254.169.254/"})
    assert refused.status_code == 400 and "Only v3 .onion" in refused.json()["error"]["message"]
    saved = api.put("/api/v1/platform/darkweb", json={"allowlist": ONION, "ransomware_live_approved": True}).json()
    assert [source["url"] for source in saved["sources"]] == [ONION] and saved["ransomware_live"]["ready"] is True
    assert saved["tor"]["ready"] is False                                          # Tor stays off until switched on
    assert api.post("/api/v1/platform/darkweb/run/onion_page").status_code == 409
    monkeypatch.setattr(ransomware_live, "recent_victims",
                        lambda: ransomware_live.parse_victims(victims({"victim": "northwind.example"})))
    assert api.post("/api/v1/platform/darkweb/run/ransomware_live").json() == {"queued": False, "new_findings": 1}
    assert api.post("/api/v1/platform/darkweb/run/unknown").status_code == 404
    actions = [item["action"] for item in api.get("/api/v1/audit/platform").json()["items"]]
    assert "Changed dark-web sources" in actions and "Requested a dark-web collection" in actions


def test_read_pages_now_hands_the_reading_to_the_worker_that_runs_tor(api, monkeypatch, darkweb_on):
    """The web service has no Tor: the button makes the worker's job due, and the worker reads on its next pass."""
    from api.routers import darkweb as router
    from app import auto_monitoring as auto
    from app.collectors import onion
    from app.leases import claim, release
    monkeypatch.setenv("DARKWEB_TOR_ENABLED", "true")
    monkeypatch.setenv("EXILENS_PLATFORM_ADMINS", ADMIN)
    sign_up(api)
    verified_domain(api, monkeypatch)
    api.put("/api/v1/platform/darkweb", json={"allowlist": ONION})
    lease = claim("auto:onion-pages", 3600, 1_000)               # the worker read the pages a moment ago
    release("auto:onion-pages", lease, True, 1_000)
    monkeypatch.setattr(router, "tor_reachable", lambda: False)
    queued = api.post("/api/v1/platform/darkweb/run/onion_page")
    assert queued.status_code == 202 and queued.json() == {"queued": True, "new_findings": None}
    page = b"<html><title>Victims</title><body>northwind.example</body></html>"
    monkeypatch.setattr(onion, "tor_client", lambda: mock_client(
        {ONION: httpx.Response(200, headers={"content-type": "text/html"}, content=page)}))
    jobs = [job for job in auto.automatic_jobs() if job[0] == "auto:onion-pages"]
    monkeypatch.setattr(auto, "automatic_jobs", lambda: jobs)
    assert [row[:2] for row in auto.run_automatic(now=1_060)] == [("reviewed onion pages", "OK")]   # due at once
    assert auto.run_automatic(now=1_120) == []                                              # then hourly again
    status = api.get("/api/v1/platform/darkweb").json()
    assert status["sources"][0]["status"] == "OK" and status["sources"][0]["title"] == "Victims"


def test_read_pages_now_respects_a_running_job_and_the_back_off(api, monkeypatch, darkweb_on):
    import time
    from api.routers import darkweb as router
    from app.leases import claim, release
    monkeypatch.setenv("DARKWEB_TOR_ENABLED", "true")
    monkeypatch.setenv("EXILENS_PLATFORM_ADMINS", ADMIN)
    sign_up(api)
    api.put("/api/v1/platform/darkweb", json={"allowlist": ONION})
    monkeypatch.setattr(router, "tor_reachable", lambda: False)
    now = int(time.time())
    lease = claim("auto:onion-pages", 0, now)                    # the worker is reading right now
    busy = api.post("/api/v1/platform/darkweb/run/onion_page")
    assert busy.status_code == 409 and "already running or backing off" in busy.json()["error"]["message"]
    release("auto:onion-pages", lease, False, now)               # it failed: back-off, no immediate retry
    assert api.post("/api/v1/platform/darkweb/run/onion_page").status_code == 409


def test_read_pages_now_runs_at_once_where_tor_is_reachable(api, monkeypatch, darkweb_on):
    from api.routers import darkweb as router
    from app.collectors import onion
    monkeypatch.setenv("DARKWEB_TOR_ENABLED", "true")
    monkeypatch.setenv("EXILENS_PLATFORM_ADMINS", ADMIN)
    sign_up(api)
    api.put("/api/v1/platform/darkweb", json={"allowlist": ONION})
    monkeypatch.setattr(router, "tor_reachable", lambda: True)  # for example an external Tor proxy (TOR_SOCKS_HOST)
    monkeypatch.setattr(onion, "tor_client", lambda: mock_client(
        {ONION: httpx.Response(200, headers={"content-type": "text/plain"}, content=b"nothing here")}))
    ran = api.post("/api/v1/platform/darkweb/run/onion_page")
    assert ran.status_code == 200 and ran.json() == {"queued": False, "new_findings": 0}


def test_allowlist_comments_are_kept_when_saved(api, monkeypatch):
    monkeypatch.setenv("EXILENS_PLATFORM_ADMINS", ADMIN)
    sign_up(api)
    text = (f"# reviewed by A. Analyst on 2026-12-02\n\n  {ONION.upper().replace('HTTP', 'http')}  \n{ONION}\n"
            f"#second page\x07\n{OTHER_ONION}\n")
    saved = api.put("/api/v1/platform/darkweb", json={"allowlist": text}).json()
    assert saved["allowlist_text"] == f"# reviewed by A. Analyst on 2026-12-02\n{ONION}\n#second page\n{OTHER_ONION}"
    assert [source["url"] for source in saved["sources"]] == [ONION, OTHER_ONION]
    assert api.get("/api/v1/platform/darkweb").json()["allowlist_text"] == saved["allowlist_text"]
