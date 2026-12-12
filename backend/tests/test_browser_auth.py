from types import SimpleNamespace

import pytest

from app import browser_session as sessions, workspaces as ws


def test_login_rate_limit_is_normalized_and_isolated(database, monkeypatch):
    now = [2_000_000_000]
    monkeypatch.setattr(ws, "time", SimpleNamespace(time=lambda: now[0]))
    north = ws.register("North auth", "auth@north-login.example", "north-password-123")
    south = ws.register("South auth", "auth@south-login.example", "south-password-123")
    for _ in range(ws.LOGIN_MAX_FAILURES):
        with pytest.raises(ValueError, match="Invalid login"):
            ws.login(" AUTH@NORTH-LOGIN.EXAMPLE ", "wrong")
    with pytest.raises(ValueError, match="Invalid login"):
        ws.login("auth@north-login.example", "north-password-123")
    assert ws.login("auth@south-login.example", "south-password-123") == south
    now[0] += ws.LOGIN_PERIOD
    assert ws.login("auth@north-login.example", "north-password-123") == north
    with pytest.raises(ValueError):
        ws.login("auth@north-login.example", "wrong")
    assert ws.login("auth@north-login.example", "north-password-123") == north


def test_browser_sessions_are_one_use_tenant_bound_and_revocable(database, monkeypatch):
    clock = [2_000_000_000]
    monkeypatch.setattr(sessions, "time", SimpleNamespace(time=lambda: clock[0]))
    north = ws.register("Browser north", "browser@north-login.example", "north-password-123")
    south = ws.register("Browser south", "browser@south-login.example", "south-password-123")

    grant = sessions.issue_grant(north)
    token_a = sessions.exchange_grant(grant, "")
    assert token_a
    assert sessions.exchange_grant(grant, token_a) is None
    token_b = sessions.exchange_grant(sessions.issue_grant(south), "")
    assert sessions.current_account(token_a) == north
    assert sessions.current_account(token_b) == south
    rotated = sessions.exchange_grant(sessions.issue_grant(north), token_a)
    assert token_a != rotated and sessions.current_account(token_a) is None
    sessions.revoke(rotated)
    assert sessions.current_account(rotated) is None
    assert sessions.current_account(token_b) == south
    clock[0] += sessions.IDLE_SECONDS
    assert sessions.current_account(token_b) is None
