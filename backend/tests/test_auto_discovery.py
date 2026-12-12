"""Sources that grow by themselves: Telegram snowball discovery from catalog reads, and the public GitHub gist stream.

Telegram and GitHub are always substituted; no test contacts a provider.
"""
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from test_api import PASSWORD, api, ingest, sign_up, two_tenants, verified_domain  # noqa: F401  (fixtures/helpers)
from test_auto_monitoring import add_catalog, findings_for, runs_for, telegram  # noqa: F401  (fixtures/helpers)

NOW = datetime(2026, 12, 4, 10, 0, tzinfo=timezone.utc)


def channel(username, *, title="Leak channel", broadcast=True, members=None):
    return SimpleNamespace(username=username, title=title, broadcast=broadcast, participants_count=members)


def message(mid, text, *, forwarded_from=None, urls=()):
    return SimpleNamespace(id=mid, message=text, date=NOW, edit_date=None,
                           forward=SimpleNamespace(chat=forwarded_from) if forwarded_from is not None else None,
                           entities=[SimpleNamespace(url=url) for url in urls])


def suggestion_rows():
    from app.db import get_session
    from app.platform_models import CatalogSuggestion
    with get_session() as db:
        return {s.location: (s.status, s.keyword) for s in db.scalars(select(CatalogSuggestion))}


# -- Telegram snowball ------------------------------------------------------------------------------------

def test_references_keep_public_forwards_and_channel_links_only():
    from app.collectors.telegram_snowball import references
    messages = [
        message(1, "fresh combo, mirror: https://t.me/Dump_Mirror and t.me/s/archive_dumps",
                forwarded_from=channel("Leak_Source_One", title="Leak Source", members=900)),
        message(2, "join t.me/joinchat/AbCdEf, t.me/+invitehash, our bot t.me/leak_search_bot",
                forwarded_from=channel(None, title="Private channel")),
        message(3, "written by a person", forwarded_from=SimpleNamespace(username="a_person", title="Person")),
        message(4, "about.me/someone_here and @not_a_link and t.me/leak_market_demo (this channel)",
                urls=["https://t.me/hidden_link_chan"]),
        message(5, None, forwarded_from=channel("leak_source_one")),   # the same channel again
    ]
    forwarded, linked = references(messages, "Leak_Market_Demo")
    assert forwarded == [("leak_source_one", "Leak Source", 900, "forwarded in @leak_market_demo")]
    assert sorted(row[0] for row in linked) == ["archive_dumps", "dump_mirror", "hidden_link_chan"]
    assert all(row[3] == "linked in @leak_market_demo" and row[2] is None for row in linked)


def test_catalog_read_suggests_referenced_channels(two_tenants, telegram):
    from app import auto_monitoring as auto
    telegram.history.insert(0, message(13, "repost: ops@northwind.example:NOT_A_REAL_SECRET, more at t.me/dump_mirror",
                                       forwarded_from=channel("leak_source_one")))
    entry = add_catalog()
    assert auto.scan_catalog_source(entry) > 0          # the read and fan-out work as before
    assert suggestion_rows() == {"leak_source_one": ("Pending", "forwarded in @leak_market_demo"),
                                 "dump_mirror": ("Pending", "linked in @leak_market_demo")}
    assert [c.location for c in auto.catalog()] == ["leak_market_demo"]   # nothing added without auto-add
    auto.scan_catalog_source(entry)
    assert len(suggestion_rows()) == 2                  # a second read suggests nothing twice


def test_auto_add_takes_forwarded_channels_within_a_daily_limit(two_tenants, telegram, monkeypatch):
    from app import auto_monitoring as auto
    from app import platform_settings as ps
    from app.collectors import telegram_snowball
    monkeypatch.setattr(telegram_snowball, "DAILY_AUTO_ADDS", 1)
    ps.save("telegram_auto_add", "1")
    telegram.history.insert(0, message(14, "x", forwarded_from=channel("leak_source_one")))
    telegram.history.insert(0, message(15, "y t.me/dump_mirror", forwarded_from=channel("leak_source_two")))
    auto.scan_catalog_source(add_catalog())
    rows = suggestion_rows()
    # One forwarded channel joined the catalog (the daily limit), the other waits, and a link is never auto-added.
    assert sorted(status for location, (status, _) in rows.items() if location.startswith("leak_source")) == \
        ["Added", "Pending"]
    assert rows["dump_mirror"][0] == "Pending"
    added = [location for location, (status, _) in rows.items() if status == "Added"]
    assert {c.location for c in auto.catalog()} == {"leak_market_demo", *added}


def test_a_snowball_failure_never_fails_the_catalog_read(two_tenants, telegram, monkeypatch):
    from app import auto_monitoring as auto
    from app.collectors import telegram_snowball

    def broken(messages, source):
        raise RuntimeError("suggestion store unavailable")

    monkeypatch.setattr(telegram_snowball, "snowball", broken)
    entry = add_catalog()
    assert auto.scan_catalog_source(entry) > 0
    assert auto.catalog()[0].last_status == "OK"


# -- Public GitHub gists ----------------------------------------------------------------------------------

def gist(gid, files, *, owner="someone", updated="2026-12-04T09:58:00Z"):
    return {"id": gid, "public": True, "html_url": f"https://gist.github.com/{owner}/{gid}", "owner": {"login": owner},
            "updated_at": updated,
            "files": {name: {"raw_url": f"https://gist.githubusercontent.com/{owner}/{gid}/raw/abc/{name}",
                             "size": size} for name, size in files}}


@pytest.fixture
def gist_stream():
    texts = {
        "https://gist.githubusercontent.com/someone/g1/raw/abc/.env":
            "SMTP_USER=ops@northwind.example\npassword=NOT_A_REAL_SECRET",
        "https://gist.githubusercontent.com/someone/g2/raw/abc/notes.md": "nothing about any customer",
        "https://gist.githubusercontent.com/other/g3/raw/abc/dump.txt": "finance@contoso.example:NOT_A_REAL_SECRET",
    }
    pages = [[gist("g1", [(".env", 60)]), gist("g2", [("notes.md", 30), ("huge.bin", 50_000_000)]),
              gist("g3", [("dump.txt", 45)], owner="other"),
              {"html_url": "https://evil.example/g4", "files": {"x": {"raw_url": "https://evil.example/x", "size": 5}}}]]
    state = SimpleNamespace(calls=[], fetched=[], pages=pages)

    def lister(token, since, page):
        state.calls.append((token, since, page))
        return state.pages[page - 1] if page <= len(state.pages) else []

    def fetcher(url, limit):
        state.fetched.append(url)
        return texts.get(url)

    state.lister, state.fetcher = lister, fetcher
    return state


def test_gist_stream_is_matched_once_for_every_workspace(two_tenants, gist_stream):
    from app.collectors.gists import SOURCE, gist_watch
    _, _, asset_a, asset_b = two_tenants
    assert gist_watch("ghp_test", lister=gist_stream.lister, fetcher=gist_stream.fetcher, now=NOW) > 0
    north, contoso = findings_for(asset_a, SOURCE), findings_for(asset_b, SOURCE)
    assert {kind for kind, _, _ in north} >= {"email"} and {url for _, _, url in north} == \
        {"https://gist.github.com/someone/g1"}
    assert {url for _, _, url in contoso} == {"https://gist.github.com/other/g3"}
    assert not any("contoso" in masked for _, masked, _ in north)
    assert "NOT_A_REAL_SECRET" not in " ".join(masked for _, masked, _ in north + contoso)
    # Only raw files on GitHub's raw host were fetched, never the oversized one; one page was enough.
    assert all(url.startswith("https://gist.githubusercontent.com/") for url in gist_stream.fetched)
    assert not any(url.endswith("huge.bin") for url in gist_stream.fetched)
    assert [call[2] for call in gist_stream.calls] == [1] and gist_stream.calls[0][1] == "2026-12-04T09:43:00Z"
    assert [r.status for r in runs_for(asset_a, SOURCE)] == ["OK"]


def test_gist_stream_continues_from_the_last_read_without_duplicates(two_tenants, gist_stream):
    from app import platform_settings as ps
    from app.collectors.gists import SOURCE, gist_watch
    _, _, asset_a, _ = two_tenants
    gist_watch("ghp_test", lister=gist_stream.lister, fetcher=gist_stream.fetcher, now=NOW)
    assert ps.get("gist_since") == "2026-12-04T10:00:00Z"
    before = findings_for(asset_a, SOURCE)
    later = datetime(2026, 12, 4, 10, 10, tzinfo=timezone.utc)
    assert gist_watch("ghp_test", lister=gist_stream.lister, fetcher=gist_stream.fetcher, now=later) == 0
    assert gist_stream.calls[-1][1] == "2026-12-04T09:58:00Z"   # the previous read, with a short overlap
    assert findings_for(asset_a, SOURCE) == before


def test_gist_raw_urls_and_large_texts_are_restricted():
    from app.collectors.gists import TEXT_LIMIT, raw_url_allowed, relevant
    assert raw_url_allowed("https://gist.githubusercontent.com/someone/g1/raw/abc/.env")
    for url in ("http://gist.githubusercontent.com/a/b/raw/c", "https://gist.githubusercontent.com:8443/a/b/raw/c",
                "https://user@gist.githubusercontent.com/a/b/raw/c", "https://evil.example/a/b/raw/c",
                "https://gist.githubusercontent.com/a/b/c", None):
        assert not raw_url_allowed(url)
    big = ("noise line\n" * 30_000) + "admin@northwind.example:x\n"
    assert len(big) > TEXT_LIMIT and relevant(big, ["northwind.example"]) == "admin@northwind.example:x"


def test_gist_job_runs_with_a_github_token_and_shows_in_coverage(two_tenants, gist_stream, monkeypatch):
    from app import auto_monitoring as auto
    from app.collectors import gists
    from app.db import get_session
    from app.models import Asset
    _, _, asset_a, _ = two_tenants
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    assert auto.GIST_JOB not in {key for key, *_ in auto.automatic_jobs()}
    monkeypatch.setenv("GITHUB_TOKEN", "ghp_from_environment")
    monkeypatch.setattr(gists, "list_public", gist_stream.lister)
    original = gists.gist_items
    monkeypatch.setattr(gists, "gist_items", lambda token, domains, since, **kw: original(
        token, domains, since, lister=gist_stream.lister, fetcher=gist_stream.fetcher))
    every_job = auto.automatic_jobs
    # Run only the gist job: the other automatic checks would try to reach their providers.
    monkeypatch.setattr(auto, "automatic_jobs", lambda: [job for job in every_job() if job[0] == auto.GIST_JOB])
    results = {label: status for label, status, _ in auto.run_automatic()}
    assert results["public github gists"] == "OK" and gist_stream.calls[0][0] == "ghp_from_environment"
    with get_session() as db:
        company = db.get(Asset, asset_a).company_id
    row = next(c for c in auto.coverage(company)["checks"] if c["source"] == "gist_watch")
    assert row["configured"] and row["status"] == "OK" and row["last_checked"] is not None
