import os
from contextlib import ExitStack, contextmanager
from typing import NamedTuple
from uuid import uuid4

import pytest
from sqlalchemy import URL

from postgres_target import PostgresTarget, UnsafeDatabase, allocated_database, configured_target


TARGET = pytest.StashKey[PostgresTarget | None]()


def pytest_addoption(parser):
    parser.addoption("--exilens-postgres-port", type=int, metavar="PORT",
                     help="Authorize the dedicated PostgreSQL 17 test cluster on this loopback port.")


def pytest_configure(config):
    try:
        config.stash[TARGET] = configured_target(config.getoption("--exilens-postgres-port"), os.environ)
    except UnsafeDatabase as exc:
        raise pytest.UsageError(str(exc)) from None
    environment = pytest.MonkeyPatch()
    config.add_cleanup(environment.undo)
    environment.setenv("PYTHON_DOTENV_DISABLED", "1")
    environment.setenv("DATABASE_URL", "database-fixture-required")
    environment.setenv("EXILENS_PWNED_PASSWORDS", "0")  # never contact Pwned Passwords from tests
    environment.setenv("EXILENS_OPS_WATCH", "0")  # no background operations thread in the test web app
    environment.setenv("EXILENS_TURNSTILE_SITE_KEY", "")
    environment.setenv("EXILENS_TURNSTILE_SECRET_KEY", "")
    config.addinivalue_line("markers", "sqlite_only: selects SQLite independently of the shared fixture")


def pytest_report_collectionfinish(config, items):
    shared = sum("database_factory" in item.fixturenames for item in items)
    sqlite = sum(item.get_closest_marker("sqlite_only") is not None for item in items)
    backend = "PostgreSQL 17" if config.stash[TARGET] else "SQLite"
    return (f"Database selection: {shared} shared-fixture cases ({backend}), {sqlite} explicit SQLite, "
            f"{len(items) - shared - sqlite} other cases")


@pytest.fixture
def database_factory(pytestconfig, tmp_path, monkeypatch):
    from app.config import get_settings
    from app.db import engine

    @contextmanager
    def open_case():
        with ExitStack() as scope:
            target = pytestconfig.stash[TARGET]
            case = scope.enter_context(allocated_database(target)) if target else None
            url = case.url if case else URL.create("sqlite", database=str(tmp_path / f"{uuid4().hex}.db"))
            environment = scope.enter_context(monkeypatch.context())
            environment.setenv("DATABASE_URL", url.render_as_string(hide_password=False))
            environment.setenv("WEBHOOK_URL", "")
            get_settings.cache_clear()
            engine.cache_clear()
            scope.callback(get_settings.cache_clear)
            scope.callback(engine.cache_clear)
            pool = engine()
            scope.callback(pool.dispose)
            if case:
                with pool.connect() as conn:
                    case.verify_runner(conn)
            elif pool.url != url:
                raise UnsafeDatabase("SQLite case failed the temporary file check.")
            yield pool

    return open_case


@pytest.fixture
def empty_database(database_factory):
    with database_factory() as pool:
        yield pool


@pytest.fixture
def database(empty_database):
    from app.db import init_db

    init_db()
    return empty_database


class Workspace(NamedTuple):
    owner: int
    company: int
    asset: int
    domain: str


@pytest.fixture
def verified_workspace(database, monkeypatch):
    from app import workspaces as ws

    def register(name="compat"):
        domain = f"{name}.example"
        owner = ws.register(name, f"owner@{domain}", "sample-test-password")
        asset = ws.add_asset(owner, "Domain", domain, "High")
        saved, = ws.workspace_view(owner)[2]
        monkeypatch.setattr(ws, "txt_records", lambda _: [f"exilens={saved.challenge}".encode()])
        ws.verify_domain(owner, asset)
        return Workspace(owner, saved.company_id, asset, domain)

    return register
