\set ON_ERROR_STOP on
\getenv allocator_password EXILENS_TEST_ALLOCATOR_PASSWORD
\getenv runner_password EXILENS_TEST_RUNNER_PASSWORD
BEGIN;
DO $check$
BEGIN
    IF NOT EXISTS (
        SELECT FROM pg_catalog.pg_database
        WHERE datname = current_database() AND datname = 'exilens_test'
          AND pg_catalog.pg_get_userbyid(datdba) = current_user
          AND pg_catalog.current_setting('server_version_num')::integer / 10000 = 17
          AND pg_catalog.shobj_description(oid, 'pg_database') = 'EXILENS disposable PostgreSQL 17 QA'
    ) THEN
        RAISE EXCEPTION 'A marked, owner-authorized PostgreSQL 17 control database is required';
    END IF;
END;
$check$;
CREATE ROLE exilens_test_allocator LOGIN CREATEDB NOSUPERUSER NOCREATEROLE NOREPLICATION NOBYPASSRLS
    PASSWORD :'allocator_password';
CREATE ROLE exilens_test_runner LOGIN NOCREATEDB NOSUPERUSER NOCREATEROLE NOREPLICATION NOBYPASSRLS
    PASSWORD :'runner_password';
REVOKE ALL ON DATABASE exilens_test FROM PUBLIC;
GRANT CONNECT ON DATABASE exilens_test TO exilens_test_allocator;
COMMIT;
