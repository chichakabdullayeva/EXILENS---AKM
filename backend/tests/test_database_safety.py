from contextlib import nullcontext
from unittest.mock import Mock

import psycopg
import pytest
from sqlalchemy import URL, inspect

from postgres_target import (
    ALLOCATOR, CONTROL, MARKER, PASSWORD_ENV, RUNNER, URL_ENV, PostgresTarget,
    UnsafeDatabase, allocated_database, configured_target,
)


PORT = 55432
IDENTITY = (CONTROL, ALLOCATOR, ALLOCATOR, 17, MARKER, "postgres")
ROLES = [(ALLOCATOR, True, True), (RUNNER, False, True)]


def settings(**changes):
    parts = dict(drivername="postgresql+psycopg", host="127.0.0.1", port=PORT,
                 username=ALLOCATOR, password="synthetic", database=CONTROL)
    url = URL.create(**(parts | changes))
    return {URL_ENV: url.render_as_string(hide_password=False), PASSWORD_ENV: "synthetic-runner"}


@pytest.mark.parametrize(("port", "environ"), [
    pytest.param(None, settings(), id="url-without-authorization"),
    pytest.param(PORT, {}, id="authorization-without-url"),
    pytest.param(PORT, {URL_ENV: settings()[URL_ENV]}, id="missing-runner-password"),
    pytest.param(PORT, settings(password=None), id="missing-allocator-password"),
    pytest.param(PORT, settings(host="db.example"), id="remote-host"),
    pytest.param(PORT, settings(port=PORT+1), id="different-port"),
    pytest.param(PORT, settings(database="customer_data"), id="different-database"),
    pytest.param(PORT, settings(username="postgres"), id="administrative-login"),
    pytest.param(PORT, settings(query={"hostaddr": "192.0.2.1"}), id="overridden-hostaddr"),
    pytest.param(PORT, settings(query={"options": "-csearch_path=public"}), id="client-options"),
    pytest.param(PORT, settings() | {"PGSERVICE": "external"}, id="ambient-service"),
    pytest.param(PORT, settings() | {"PGHOSTADDR": "192.0.2.1"}, id="ambient-address"),
    pytest.param(PORT, settings(drivername="sqlite"), id="wrong-dialect"),
    pytest.param(PORT, settings() | {URL_ENV: "invalid"}, id="invalid-url"),
])
def test_unsafe_configuration_rejected_before_connect(port, environ, monkeypatch):
    connect = Mock(side_effect=AssertionError("unsafe configuration reached the driver"))
    monkeypatch.setattr(psycopg, "connect", connect)
    with pytest.raises(UnsafeDatabase):
        configured_target(port, environ)
    connect.assert_not_called()


def test_offline_default_ignores_application_database():
    assert configured_target(None, {"DATABASE_URL": "unrelated-application-target"}) is None


@pytest.mark.parametrize(("identity", "roles"), [
    pytest.param((*IDENTITY[:4], None, "postgres"), ROLES, id="missing-server-marker"),
    pytest.param((*IDENTITY[:3], 16, *IDENTITY[4:]), ROLES, id="wrong-major-version"),
    pytest.param((CONTROL, "postgres", ALLOCATOR, *IDENTITY[3:]), ROLES, id="changed-session-role"),
    pytest.param((*IDENTITY[:5], ALLOCATOR), ROLES, id="allocator-controls-marker"),
    pytest.param(IDENTITY, [(ALLOCATOR, True, True)], id="missing-runner"),
    pytest.param(IDENTITY, [ROLES[0], (RUNNER, True, True)], id="runner-can-create-databases"),
    pytest.param(IDENTITY, [ROLES[0], (RUNNER, False, False)], id="privileged-runner"),
    pytest.param(IDENTITY, [(ALLOCATOR, True, False), ROLES[1]], id="privileged-allocator"),
])
def test_unsafe_server_rejected_before_ddl(identity, roles, monkeypatch):
    control = Mock()
    control.execute.side_effect = [Mock(fetchone=lambda: identity), Mock(fetchall=lambda: roles)]
    monkeypatch.setattr(PostgresTarget, "connect_allocator", lambda self, name: nullcontext(control))
    with pytest.raises(UnsafeDatabase):
        with allocated_database(configured_target(PORT, settings())):
            pytest.fail("unsafe server reached a test")
    for call in control.execute.call_args_list:
        assert call.args[0].lstrip().startswith("SELECT")


@pytest.mark.parametrize(("authorization", "replacement"), [
    pytest.param(IDENTITY, (43, ALLOCATOR), id="replaced-database"),
    pytest.param(IDENTITY, (42, "another_owner"), id="changed-owner"),
    pytest.param(IDENTITY, None, id="missing-database"),
    pytest.param((*IDENTITY[:4], None, IDENTITY[5]), (42, ALLOCATOR), id="withdrawn-authorization"),
])
def test_cleanup_refuses_changed_database(authorization, replacement, monkeypatch):
    control = Mock()
    control.execute.side_effect = [
        Mock(fetchone=lambda: IDENTITY), Mock(fetchall=lambda: ROLES), None,
        Mock(fetchone=lambda: (42, ALLOCATOR)), None, None,
        Mock(fetchone=lambda: authorization), Mock(fetchall=lambda: ROLES), Mock(fetchone=lambda: replacement),
    ]

    def connect(self, name):
        if name == CONTROL:
            return nullcontext(control)
        case = Mock()
        case.execute.side_effect = [Mock(fetchone=lambda: (name, ALLOCATOR)),
                                    Mock(fetchone=lambda: (42, ALLOCATOR)), None]
        return nullcontext(case)

    monkeypatch.setattr(PostgresTarget, "connect_allocator", connect)
    with pytest.raises(UnsafeDatabase, match="identity changed|owner changed|marked"):
        with allocated_database(configured_target(PORT, settings())) as case:
            assert case.oid == 42
    queries = [call.args[0] for call in control.execute.call_args_list]
    assert all(not q.as_string().startswith("DROP") for q in queries if isinstance(q, psycopg.sql.Composable))


def test_two_case_databases_isolate_commits_and_cleanup(database_factory, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "unrelated-application-target")
    with database_factory() as first:
        with first.begin() as conn:
            conn.exec_driver_sql("CREATE TABLE qa_sentinel (value INTEGER)")
            conn.exec_driver_sql("INSERT INTO qa_sentinel VALUES (11)")
        with pytest.raises(RuntimeError, match="simulated test failure"):
            with database_factory() as second:
                assert first.url.database != second.url.database
                assert inspect(second).get_table_names() == []
                with second.begin() as conn:
                    conn.exec_driver_sql("CREATE TABLE qa_sentinel (value INTEGER)")
                    conn.exec_driver_sql("INSERT INTO qa_sentinel VALUES (22)")
                    assert conn.exec_driver_sql("SELECT value FROM qa_sentinel").scalar_one() == 22
                raise RuntimeError("simulated test failure")
        with first.connect() as conn:
            assert conn.exec_driver_sql("SELECT value FROM qa_sentinel").scalar_one() == 11
            if conn.dialect.name == "postgresql":
                assert conn.exec_driver_sql("SELECT count(*) FROM pg_catalog.pg_database WHERE datname = %s",
                                            (second.url.database,)).scalar_one() == 0
