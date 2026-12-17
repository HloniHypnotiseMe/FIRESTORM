"""Opt-in integration tests for PostgreSQL schema and runtime primitives."""
from __future__ import annotations

import os
import uuid

import pytest

DATABASE_URL = os.getenv("FIRESTORM_TEST_POSTGRES_URL")


def test_migration_files_are_numbered_and_sorted():
    from firestorm.postgres_migrations import migration_files

    files = migration_files()
    assert [path.name for _, path in files] == [
        "0001_initial_shared_schema.sql",
        "0002_secure_api_key_authentication.sql",
        "0003_harden_api_key_auth_function.sql",
    ]


def test_tenant_transaction_rejects_missing_identity():
    from firestorm.postgres import tenant_transaction

    with (
        pytest.raises(ValueError, match="authenticated tenant_id"),
        tenant_transaction(object(), ""),
    ):
        pass


@pytest.mark.skipif(
    not DATABASE_URL, reason="Set FIRESTORM_TEST_POSTGRES_URL for PostgreSQL integration tests"
)
def test_migrations_are_repeatable_and_tenant_rows_are_isolated():
    import psycopg

    from firestorm.postgres import tenant_transaction
    from firestorm.postgres_migrations import apply_migrations

    first_run = apply_migrations(DATABASE_URL)
    assert set(first_run) <= {
        "0001_initial_shared_schema.sql",
        "0002_secure_api_key_authentication.sql",
        "0003_harden_api_key_auth_function.sql",
    }
    assert apply_migrations(DATABASE_URL) == []

    suffix = uuid.uuid4().hex
    tenant_a, tenant_b = f"test-a-{suffix}", f"test-b-{suffix}"
    job_a, job_b = f"job-a-{suffix}", f"job-b-{suffix}"

    with psycopg.connect(DATABASE_URL) as connection:
        role_exists = connection.execute(
            "SELECT 1 FROM pg_roles WHERE rolname = 'firestorm_test_runtime'"
        ).fetchone()
        if not role_exists:
            connection.execute("CREATE ROLE firestorm_test_runtime NOLOGIN NOBYPASSRLS")
        connection.execute("GRANT USAGE ON SCHEMA public TO firestorm_test_runtime")
        connection.execute(
            "GRANT SELECT, INSERT, UPDATE, DELETE ON tenants, jobs, api_keys "
            "TO firestorm_test_runtime"
        )
        connection.execute(
            "INSERT INTO tenants (id, name, created_at) VALUES (%s, %s, CURRENT_TIMESTAMP), "
            "(%s, %s, CURRENT_TIMESTAMP)",
            (tenant_a, "Tenant A", tenant_b, "Tenant B"),
        )
        connection.execute(
            """
            INSERT INTO jobs (
                id, tenant_id, url, status, created_at, updated_at
            ) VALUES
                (%s, %s, 'https://example.com/a', 'queued', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP),
                (%s, %s, 'https://example.com/b', 'queued', CURRENT_TIMESTAMP, CURRENT_TIMESTAMP)
            """,
            (job_a, tenant_a, job_b, tenant_b),
        )

    for tenant_id, expected_job in ((tenant_a, job_a), (tenant_b, job_b)):
        with (
            psycopg.connect(DATABASE_URL) as tenant_connection,
            tenant_connection.transaction(),
        ):
            tenant_connection.execute("SET LOCAL ROLE firestorm_test_runtime")
            with tenant_transaction(tenant_connection, tenant_id):
                visible = tenant_connection.execute(
                    "SELECT id FROM jobs ORDER BY id"
                ).fetchall()
                assert [row[0] for row in visible] == [expected_job]

    with psycopg.connect(DATABASE_URL) as connection:
        connection.execute("DELETE FROM jobs WHERE id IN (%s, %s)", (job_a, job_b))
        connection.execute("DELETE FROM tenants WHERE id IN (%s, %s)", (tenant_a, tenant_b))
