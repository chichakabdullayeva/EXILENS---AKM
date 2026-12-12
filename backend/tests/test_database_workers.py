import hashlib
import json
import sqlite3
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from contextlib import ExitStack
from threading import Barrier, Event, current_thread
from types import SimpleNamespace
from unittest.mock import Mock
from urllib.parse import parse_qs, urlsplit

import pytest
from psycopg.pq import TransactionStatus
from sqlalchemy import create_engine, event, select
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

import monitor
from app import telegram_test_delivery as delivery
from app.db import get_session
from app.models import MonitorState, TelegramTestDelivery
from app.workspace_monitoring import BOT_TOKEN_ENV, accept_telegram_pairing, disconnect_telegram, telegram_pairing_link


@pytest.fixture
def job(verified_workspace):
    tenant = verified_workspace()
    return {"company": tenant.company, "asset": tenant.asset, "source": "paste", "location": "https://paste.rs/lease"}


def seed_lease(job, deadline):
    key = hashlib.sha256(json.dumps(job, sort_keys=True).encode()).hexdigest()
    with get_session() as db, db.begin():
        db.add(MonitorState(key=key, lease=deadline))


def lease_state():
    with get_session() as db:
        return db.execute(select(MonitorState.lease, MonitorState.last_run,
                                 MonitorState.retry_at, MonitorState.failures)).one()


def test_concurrent_lease_claim_serialises(database, job, monkeypatch):
    now = 2_100_000_000
    claimants = Barrier(2, timeout=15)
    collecting, finish = Event(), Event()
    connections, sources = [], []

    def meet_before_claim(conn, cursor, statement, params, context, many):
        if not context.isinsert or context.compiled.statement.table.name != "monitor_state":
            return
        driver = conn.connection.driver_connection
        if conn.dialect.name == "sqlite":
            if not driver.in_transaction:
                cursor.execute("BEGIN")
            assert driver.in_transaction
        else:
            cursor.execute("SELECT 1")
            assert driver.info.transaction_status == TransactionStatus.INTRANS
        connections.append(id(driver))
        claimants.wait()

    def run_source(selected):
        sources.append(selected)
        collecting.set()
        assert finish.wait(15), "winning worker timed out during collection"
        return 1

    monkeypatch.setattr(monitor, "run_source", run_source)
    with ExitStack() as cleanup:
        event.listen(database, "before_cursor_execute", meet_before_claim)
        cleanup.callback(event.remove, database, "before_cursor_execute", meet_before_claim)
        executor = cleanup.enter_context(ThreadPoolExecutor(max_workers=2))
        workers = [executor.submit(monitor.tick, {"monitors": [job]}, now) for _ in range(2)]
        try:
            assert collecting.wait(15), "neither worker acquired the new lease"
            done, pending = wait(workers, timeout=10, return_when=FIRST_COMPLETED)
            loser, = done
            winner, = pending
            assert loser.result() == []
            assert lease_state() == (now + 3600, 0, 0, 0)
        finally:
            finish.set()
        assert winner.result(timeout=15) == [(job["asset"], "paste", "OK", 1)]
    assert len(set(connections)) == 2 and sources == [job]
    assert lease_state() == (0, now, 0, 0)


def test_uncommitted_claim_is_locked_and_invisible(database, job, monkeypatch):
    now = 2_100_000_000
    config = {"monitors": [job]}
    seed_lease(job, 0)
    held, allow_commit, running, finish = Event(), Event(), Event(), Event()
    contender_thread = current_thread()
    sources = []

    def hold_claim(conn, cursor, statement, params, context, many):
        if context.isupdate and context.compiled.statement.table.name == "monitor_state" and not held.is_set():
            assert conn.in_transaction() and cursor.rowcount == 1
            held.set()
            assert allow_commit.wait(15), "winner timed out before claim commit"

    def run_source(selected):
        sources.append(selected)
        if current_thread() is not contender_thread:
            running.set()
            assert finish.wait(15), "winner timed out during collection"
        return 1

    sqlite = database.dialect.name == "sqlite"
    timeout = {"timeout": 0} if sqlite else {"options": "-csearch_path=public -clock_timeout=250ms"}
    with ExitStack() as cleanup:
        contender = create_engine(database.url, connect_args=timeout)
        cleanup.callback(contender.dispose)
        event.listen(database, "after_cursor_execute", hold_claim)
        cleanup.callback(event.remove, database, "after_cursor_execute", hold_claim)
        def worker_session():
            return Session(contender) if current_thread() is contender_thread else get_session()

        monkeypatch.setattr(monitor, "get_session", worker_session)
        monkeypatch.setattr(monitor, "run_source", run_source)
        executor = cleanup.enter_context(ThreadPoolExecutor(max_workers=1))
        first = executor.submit(monitor.tick, config, now)
        try:
            assert held.wait(15), "winner did not acquire a lease"
            assert lease_state() == (0, 0, 0, 0)
            with pytest.raises(DBAPIError) as locked:
                monitor.tick(config, now)
            if sqlite:
                assert locked.value.orig.sqlite_errorcode == sqlite3.SQLITE_BUSY
            else:
                assert locked.value.orig.sqlstate == "55P03"

            allow_commit.set()
            assert running.wait(15), "winner did not commit and enter collection"
            assert lease_state() == (now + 3600, 0, 0, 0)
            assert monitor.tick(config, now) == []
        finally:
            allow_commit.set()
            finish.set()
        assert first.result(timeout=15) == [(job["asset"], "paste", "OK", 1)]
    assert sources == [job]
    assert lease_state() == (0, now, 0, 0)


def test_lease_release_after_success(job, monkeypatch):
    now = 2_200_000_000
    config = {"monitors": [job]}
    collect = Mock(return_value=1)
    monkeypatch.setattr(monitor, "run_source", collect)
    result = [(job["asset"], "paste", "OK", 1)]
    assert monitor.tick(config, now) == result
    assert lease_state() == (0, now, 0, 0)
    assert monitor.tick(config, now + 899) == []
    assert monitor.tick(config, now + 900) == result
    assert collect.call_count == 2


def test_abandoned_lease_reclaimed_at_deadline(job, monkeypatch):
    deadline = 2_100_003_600
    seed_lease(job, deadline)
    collect = Mock(return_value=1)
    monkeypatch.setattr(monitor, "run_source", collect)
    assert monitor.tick({"monitors": [job]}, deadline - 1) == []
    assert monitor.tick({"monitors": [job]}, deadline) == [(job["asset"], "paste", "OK", 1)]
    collect.assert_called_once_with(job)
    assert lease_state() == (0, deadline, 0, 0)


def test_lease_retry_backoff_after_failure(job, monkeypatch):
    now = 2_300_000_000
    config = {"monitors": [job]}
    collect = Mock(side_effect=[OSError(), OSError(), OSError(), 1])
    monkeypatch.setattr(monitor, "run_source", collect)
    for failures, delay in enumerate((60, 120, 240), start=1):
        assert monitor.tick(config, now) == [(job["asset"], "paste", "Failed", "OSError")]
        now += delay
        assert lease_state() == (0, 0, now, failures)
        assert monitor.tick(config, now - 1) == []
        assert collect.call_count == failures
    assert monitor.tick(config, now) == [(job["asset"], "paste", "OK", 1)]
    assert lease_state() == (0, now, 0, 0)


@pytest.fixture
def paired_workspace(verified_workspace, monkeypatch):
    tenant = verified_workspace()
    monkeypatch.setenv("EXILENS_WORKSPACE_TELEGRAM_BOT", "compat_bot")
    monkeypatch.setenv(BOT_TOKEN_ENV, "synthetic")
    token, = parse_qs(urlsplit(telegram_pairing_link(tenant.owner)).query)["start"]
    with get_session() as db, db.begin():
        accept_telegram_pairing(db, {"chat": {"type": "private", "id": 9001}, "text": f"/start {token}"}, 0)
    return tenant


def test_queue_claim_retry_and_sent(paired_workspace, monkeypatch):
    now = 2_400_000_000
    tenant = paired_workspace
    monkeypatch.setattr(delivery, "time", SimpleNamespace(time=lambda: now))
    delivery.queue_telegram_test(tenant.owner)

    def state():
        with get_session() as db:
            row = db.get(TelegramTestDelivery, tenant.company)
            return row.request_id, row.status, row.attempts, row.due

    request_id = state()[0]
    assert state() == (request_id, "Pending", 0, now)
    with pytest.raises(ValueError, match="cooldown"):
        delivery.queue_telegram_test(tenant.owner)
    claims = []

    def send(channel, settings, message, key):
        assert (channel, settings["chat"], message) == ("telegram", "9001", delivery.MESSAGE)
        claims.append(state())
        if len(claims) == 1:
            raise OSError("synthetic send failure")

    monkeypatch.setattr(delivery, "send", send)
    assert delivery.deliver_telegram_tests(now - 1) == 0
    assert delivery.deliver_telegram_tests(now) == 0
    due = now + delivery.COOLDOWN
    assert state() == (request_id, "Pending", 1, due)
    assert delivery.deliver_telegram_tests(due - 1) == 0
    assert claims == [(request_id, "Sending", 1, due)]
    assert delivery.deliver_telegram_tests(due) == 1
    assert claims == [(request_id, "Sending", 1, due), (request_id, "Sending", 2, due + delivery.COOLDOWN)]
    assert state() == (request_id, "Sent", 2, due + delivery.COOLDOWN)
    assert delivery.telegram_test_status(tenant.owner) == "Sent"
    assert delivery.deliver_telegram_tests(due + delivery.COOLDOWN) == 0


def test_disconnect_clears_pending_test(paired_workspace):
    tenant = paired_workspace
    delivery.queue_telegram_test(tenant.owner)
    assert delivery.telegram_test_status(tenant.owner) == "Pending"
    disconnect_telegram(tenant.owner)
    with get_session() as db:
        assert db.get(TelegramTestDelivery, tenant.company) is None
    assert delivery.telegram_test_status(tenant.owner) is None
