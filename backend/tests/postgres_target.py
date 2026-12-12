"""Allocate one database per test on an operator-authorized disposable PostgreSQL 17 cluster."""
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from dataclasses import dataclass, field
from uuid import uuid4

import psycopg
from psycopg import sql
from sqlalchemy import URL, Connection, make_url
from sqlalchemy.exc import ArgumentError


CONTROL = "exilens_test"
ALLOCATOR = "exilens_test_allocator"
RUNNER = "exilens_test_runner"
MARKER = "EXILENS disposable PostgreSQL 17 QA"
URL_ENV = "EXILENS_TEST_DATABASE_URL"
PASSWORD_ENV = "EXILENS_TEST_RUNNER_PASSWORD"


class UnsafeDatabase(RuntimeError):
    pass


@dataclass(frozen=True)
class PostgresTarget:
    control: URL = field(repr=False)
    runner_password: str = field(repr=False)

    def connect_allocator(self, database: str) -> psycopg.Connection:
        return psycopg.connect(
            host="127.0.0.1", hostaddr="127.0.0.1", port=self.control.port,
            dbname=database, user=ALLOCATOR, password=self.control.password,
            options="-csearch_path=pg_catalog", connect_timeout=5, autocommit=True,
        )


def configured_target(port: int | None, environ: Mapping[str, str]) -> PostgresTarget | None:
    if port is None and URL_ENV not in environ and PASSWORD_ENV not in environ:
        return None
    if not port or not environ.get(URL_ENV) or not environ.get(PASSWORD_ENV):
        raise UnsafeDatabase("PostgreSQL requires the authorized port, allocator URL and runner password.")
    if any(key.upper().startswith("PG") for key in environ):
        raise UnsafeDatabase("Remove ambient libpq settings before PostgreSQL QA.")
    try:
        url = make_url(environ[URL_ENV])
    except (ArgumentError, ValueError, OverflowError):
        raise UnsafeDatabase("Invalid allocator URL.") from None
    if (url.drivername != "postgresql+psycopg" or url.host != "127.0.0.1"
            or not 1 <= port <= 65535 or url.port != port or url.query
            or url.database != CONTROL or url.username != ALLOCATOR or not url.password):
        raise UnsafeDatabase("Allocator URL does not match the authorized loopback target.")
    return PostgresTarget(url, environ[PASSWORD_ENV])


def verify_control(conn: psycopg.Connection) -> None:
    identity = conn.execute("""
        SELECT current_database(), session_user, current_user,
               current_setting('server_version_num')::int / 10000,
               shobj_description(oid, 'pg_database'), pg_get_userbyid(datdba)
        FROM pg_database WHERE datname = current_database()
    """).fetchone()
    if (not identity or identity[:5] != (CONTROL, ALLOCATOR, ALLOCATOR, 17, MARKER)
            or identity[5] in (ALLOCATOR, RUNNER)):
        raise UnsafeDatabase("Target must be an independently marked, administrator-owned PostgreSQL 17 control database.")
    roles = conn.execute("""
        SELECT rolname, rolcreatedb, rolcanlogin AND NOT (
            rolsuper OR rolcreaterole OR rolreplication OR rolbypassrls OR
            has_database_privilege(oid, current_database(), 'CREATE') OR
            (rolname = %s AND has_database_privilege(oid, current_database(), 'CONNECT')) OR
            EXISTS (SELECT FROM pg_auth_members WHERE member = pg_roles.oid))
        FROM pg_roles WHERE rolname IN (%s, %s)
    """, (RUNNER, ALLOCATOR, RUNNER)).fetchall()
    if set(roles) != {(ALLOCATOR, True, True), (RUNNER, False, True)}:
        raise UnsafeDatabase("Test roles have unexpected privileges or memberships.")


def database_identity(conn: psycopg.Connection, name: str) -> tuple[int, str]:
    identity = conn.execute("""
        SELECT oid, pg_get_userbyid(datdba) FROM pg_database WHERE datname = %s
    """, (name,)).fetchone()
    if not identity or identity[1] != ALLOCATOR:
        raise UnsafeDatabase("Allocated database is missing or its owner changed.")
    return identity


@dataclass(frozen=True)
class CaseDatabase:
    url: URL = field(repr=False)
    oid: int

    def verify_runner(self, conn: Connection) -> None:
        if conn.dialect.name != "postgresql":
            raise UnsafeDatabase("A PostgreSQL case selected a different dialect.")
        identity = conn.exec_driver_sql("""
            SELECT d.oid, current_database(), pg_get_userbyid(d.datdba), session_user, current_user,
                   current_setting('server_version_num')::int / 10000,
                   current_schemas(false) = ARRAY['public']::name[],
                   has_schema_privilege(current_user, 'public', 'CREATE'),
                   has_database_privilege(current_user, d.oid, 'CREATE'),
                   NOT EXISTS (SELECT FROM pg_catalog.pg_class c JOIN pg_catalog.pg_namespace n
                               ON n.oid = c.relnamespace WHERE n.nspname = 'public')
            FROM pg_catalog.pg_database d WHERE d.datname = current_database()
        """).one()
        if tuple(identity) != (self.oid, self.url.database, ALLOCATOR, RUNNER, RUNNER, 17, True, True, False, True):
            raise UnsafeDatabase("Runner connection failed the database, role, version or scope check.")


@contextmanager
def allocated_database(target: PostgresTarget) -> Iterator[CaseDatabase]:
    name = "exilens_case_" + uuid4().hex
    ident = sql.Identifier(name)
    with target.connect_allocator(CONTROL) as control:
        verify_control(control)
        control.execute(sql.SQL("CREATE DATABASE {} TEMPLATE template0").format(ident))
        identity = database_identity(control, name)
        try:
            control.execute(sql.SQL("REVOKE ALL ON DATABASE {} FROM PUBLIC").format(ident))
            control.execute(sql.SQL("GRANT CONNECT ON DATABASE {} TO {}").format(ident, sql.Identifier(RUNNER)))
            with target.connect_allocator(name) as case:
                if case.execute("SELECT current_database(), current_user").fetchone() != (name, ALLOCATOR):
                    raise UnsafeDatabase("Allocator connected outside its case database.")
                if database_identity(case, name) != identity:
                    raise UnsafeDatabase("Case database identity changed before setup.")
                case.execute(sql.SQL("GRANT USAGE, CREATE ON SCHEMA public TO {}").format(sql.Identifier(RUNNER)))
            url = target.control.set(database=name, username=RUNNER, password=target.runner_password,
                                     query={"hostaddr": "127.0.0.1", "options": "-csearch_path=public",
                                            "connect_timeout": "5"})
            yield CaseDatabase(url, identity[0])
        finally:
            verify_control(control)
            if database_identity(control, name) != identity:
                raise UnsafeDatabase("Case database identity changed. Cleanup refused.")
            control.execute(sql.SQL("DROP DATABASE {}").format(ident))
