"""Global Telegram post search for verified domains (Telegram is substituted; no network)."""
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from sqlalchemy import select

from test_api import api, sign_up  # noqa: F401

POST = "\n".join(["Fresh dump, portal.northwind.example",
                  "ops@northwind.example:NOT-REAL-123",        # one address:password pair per line, as leaks are posted
                  "ceo@northwind.example:NOT-REAL-456"])


def verify(client, monkeypatch, value, priority="Medium"):
    from app import workspaces as ws
    asset_id = client.post("/api/v1/assets", json={"kind": "Domain", "value": value, "priority": priority}).json()["id"]
    record = next(a for a in client.get("/api/v1/assets").json()["items"] if a["id"] == asset_id)["dns_record"]
    monkeypatch.setattr(ws, "txt_records", lambda name: [record["value"].encode()] if name == record["name"] else [])
    assert client.post(f"/api/v1/assets/{asset_id}/verify").json() == {"verified": True}
    return asset_id


@pytest.fixture
def telegram(monkeypatch):
    """A fake collection account: a daily free-search counter and canned global search results."""
    from app.collectors import telegram as tg
    state = SimpleNamespace(remains=2, requests=[], refuse=None, refuse_query=None, results={})

    async def client(request):
        kind = type(request).__name__
        state.requests.append((kind, getattr(request, "query", None), getattr(request, "allow_paid_stars", None)))
        if state.refuse is not None and state.refuse_query in (None, getattr(request, "query", None)):
            raise state.refuse
        if kind == "CheckSearchPostsFloodRequest":
            return SimpleNamespace(query_is_free=False, remains=state.remains, total_daily=2, stars_amount=10)
        assert kind == "SearchPostsRequest"
        state.remains -= 1
        return state.results.get(request.query, SimpleNamespace(messages=[], chats=[]))

    @asynccontextmanager
    async def connection(_client, _preauthorized):
        yield

    monkeypatch.setattr(tg, "telegram_client", lambda: (client, True))
    monkeypatch.setattr(tg, "telegram_connection", connection)
    return state


def channel(channel_id, username):
    return SimpleNamespace(id=channel_id, username=username, usernames=None, broadcast=True)


def message(message_id, channel_id, text):
    return SimpleNamespace(id=message_id, message=text, peer_id=SimpleNamespace(channel_id=channel_id),
                           date=datetime(2026, 12, 1, 8, 0, tzinfo=timezone.utc), edit_date=None)


def test_a_post_in_any_public_channel_is_found_alerted_and_never_paid_for(api, monkeypatch, telegram):
    from app.collectors.telegram_global import telegram_global_search
    from app.db import get_session
    from app.models import Delivery, Finding, FindingAsset, SourceRun
    sign_up(api)
    asset_id = verify(api, monkeypatch, "northwind.example")
    telegram.results["northwind.example"] = SimpleNamespace(
        chats=[channel(1001, "leak_market_x"), channel(1002, None)],
        messages=[message(42, 1001, POST), message(43, 1001, "nothing about us"),
                  message(44, 1002, POST)])                                    # a channel without a public name
    assert telegram_global_search() >= 1
    assert [kind for kind, _, _ in telegram.requests] == ["CheckSearchPostsFloodRequest", "SearchPostsRequest"]
    assert all(paid is None for _, _, paid in telegram.requests)              # no Stars payment, ever
    with get_session() as db:
        findings = db.scalars(select(Finding).join(FindingAsset).where(FindingAsset.asset_id == asset_id)).all()
        assert {f.source_url for f in findings} == {"https://t.me/leak_market_x/42"}
        assert {f.source_type for f in findings} == {"telegram_global"}
        assert db.scalars(select(Delivery.channel).where(Delivery.finding_id.in_([f.id for f in findings]),
                                                         Delivery.status == "Pending")).all()
        run = db.scalars(select(SourceRun).where(SourceRun.source == "telegram_global")).one()
        assert (run.asset_id, run.status) == (asset_id, "OK")
    # Searched less than 20 hours ago: not searched again, no new request.
    telegram.requests.clear()
    assert telegram_global_search() == 0 and telegram.requests == []


def test_used_up_free_searches_stop_the_run_and_the_next_domain_goes_first(api, monkeypatch, telegram):
    from app.collectors.telegram_global import due_domains, telegram_global_search
    from app.db import get_session
    from app.models import SourceRun
    sign_up(api)
    first = verify(api, monkeypatch, "northwind.example")
    second = verify(api, monkeypatch, "northwind-labs.example")
    telegram.remains = 1
    telegram_global_search()
    searched = [query for kind, query, _ in telegram.requests if kind == "SearchPostsRequest"]
    assert searched == ["northwind.example"]                                  # the quota ran out after one search
    assert all(paid is None for _, _, paid in telegram.requests)
    with get_session() as db:
        assert set(db.scalars(select(SourceRun.asset_id).where(SourceRun.source == "telegram_global"))) == {first}
    # Next run (quota renewed): the domain that missed its turn is searched; the first one is not due yet.
    later = datetime.now(timezone.utc) + timedelta(hours=3)
    assert [asset for asset, _ in due_domains(later)] == [second]
    telegram.remains, telegram.requests = 1, []
    telegram_global_search(later)
    assert [query for kind, query, _ in telegram.requests if kind == "SearchPostsRequest"] == ["northwind-labs.example"]
    # A day later both are due again, least recently searched first.
    assert [asset for asset, _ in due_domains(later + timedelta(days=1))] == [first, second]


def test_no_free_search_means_no_search(api, monkeypatch, telegram):
    from app.collectors.telegram_global import telegram_global_search
    sign_up(api)
    verify(api, monkeypatch, "northwind.example")
    telegram.remains = 0
    assert telegram_global_search() == 0
    assert [kind for kind, _, _ in telegram.requests] == ["CheckSearchPostsFloodRequest"]


def test_a_refusal_is_reported_and_not_paid_around(api, monkeypatch, telegram):
    from telethon.errors import RPCError
    from app.collectors.telegram_global import telegram_global_search
    sign_up(api)
    verify(api, monkeypatch, "northwind.example")
    telegram.refuse = RPCError(None, "SEARCH_TEMPORARILY_UNAVAILABLE", 500)
    with pytest.raises(ValueError, match="Telegram refused the global post search: SEARCH_TEMPORARILY_UNAVAILABLE"):
        telegram_global_search()
    assert all(paid is None for _, _, paid in telegram.requests)


def test_premium_required_pauses_the_search_for_a_week_instead_of_failing(api, monkeypatch, telegram):
    # Found live on 2026-12-02: Telegram answers 403 PREMIUM_ACCOUNT_REQUIRED for the collection account.
    from telethon.errors import PremiumAccountRequiredError
    from app.collectors import telegram_global as tg_global
    sign_up(api)
    verify(api, monkeypatch, "northwind.example")
    monkeypatch.setenv("TELEGRAM_API_ID", "123")
    monkeypatch.setenv("TELEGRAM_API_HASH", "test")
    monkeypatch.setenv("TELEGRAM_SESSION_STRING", "fake-session")
    from app.config import get_settings
    get_settings.cache_clear()
    try:
        telegram.refuse = PremiumAccountRequiredError(request=None)
        assert tg_global.refusal_reason(telegram.refuse) == "PremiumAccountRequiredError (FORBIDDEN)"
        assert tg_global.telegram_global_search() == 0                       # no exception: not a failing job
        assert tg_global.premium_refused()
        telegram.requests.clear()
        assert tg_global.telegram_global_search() == 0 and telegram.requests == []   # paused: Telegram not asked
        check = next(c for c in api.get("/api/v1/sources").json()["automatic"]["checks"] if c["source"] == "telegram_global")
        assert check["configured"] is False and check["note"] == tg_global.REFUSED_NOTE
        from app import auto_monitoring as auto
        assert "telegram global search" in [label for _, _, label, _ in auto.automatic_jobs()]   # still re-checks
        week_later = datetime.now(timezone.utc) + timedelta(days=8)
        telegram.refuse = None
        tg_global.telegram_global_search(week_later)
        assert [kind for kind, _, _ in telegram.requests][:1] == ["CheckSearchPostsFloodRequest"]  # asked again
    finally:
        get_settings.cache_clear()


def test_posts_found_before_a_refusal_are_kept(api, monkeypatch, telegram):
    from telethon.errors import RPCError
    from app.collectors.telegram_global import due_domains, telegram_global_search
    from app.db import get_session
    from app.models import Finding, FindingAsset, SourceRun
    sign_up(api)
    first = verify(api, monkeypatch, "northwind.example")
    second = verify(api, monkeypatch, "northwind-labs.example")
    telegram.results["northwind.example"] = SimpleNamespace(chats=[channel(1001, "leak_market_x")],
                                                            messages=[message(42, 1001, POST)])
    telegram.refuse, telegram.refuse_query = RPCError(None, "FLOOD", 420), "northwind-labs.example"
    with pytest.raises(ValueError, match="Telegram refused the global post search: FLOOD"):
        telegram_global_search()
    with get_session() as db:
        found = db.scalars(select(Finding.source_url).join(FindingAsset).where(FindingAsset.asset_id == first)).all()
        assert set(found) == {"https://t.me/leak_market_x/42"}               # recorded despite the later refusal
        assert set(db.scalars(select(SourceRun.asset_id).where(SourceRun.source == "telegram_global"))) == {first}
    assert [asset for asset, _ in due_domains()] == [second]                  # the refused domain is tried next time


def test_a_domain_verified_by_two_workspaces_is_searched_once(api, telegram):
    import asyncio
    from app.collectors.telegram_global import search_domains
    telegram.results["northwind.example"] = SimpleNamespace(chats=[channel(1001, "leak_market_x")],
                                                            messages=[message(42, 1001, POST)])
    results, refusal = asyncio.run(search_domains([(1, "northwind.example"), (2, "northwind.example")]))
    assert refusal is None and results[1] == results[2] and len(results[1]) == 1
    assert [kind for kind, _, _ in telegram.requests] == ["CheckSearchPostsFloodRequest", "SearchPostsRequest"]


def test_scheduled_only_with_a_telegram_session(api, monkeypatch):
    from app import auto_monitoring as auto
    from app.config import get_settings
    sign_up(api)
    verify(api, monkeypatch, "northwind.example")
    for name in ("TELEGRAM_API_ID", "TELEGRAM_API_HASH", "TELEGRAM_SESSION_STRING"):
        monkeypatch.delenv(name, raising=False)
    get_settings.cache_clear()
    assert "telegram global search" not in [label for _, _, label, _ in auto.automatic_jobs()]
    monkeypatch.setenv("TELEGRAM_API_ID", "123")
    monkeypatch.setenv("TELEGRAM_API_HASH", "test")
    monkeypatch.setenv("TELEGRAM_SESSION_STRING", "fake-session")
    get_settings.cache_clear()
    try:
        assert "telegram global search" in [label for _, _, label, _ in auto.automatic_jobs()]
        checks = {c["source"]: c for c in api.get("/api/v1/sources").json()["automatic"]["checks"]}
        assert checks["telegram_global"]["configured"] is True
    finally:
        get_settings.cache_clear()
