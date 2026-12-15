"""PostgreSQL authentication primitive integration tests."""
from __future__ import annotations

import hashlib
import os
import uuid

import pytest

DATABASE_URL = os.getenv("FIRESTORM_TEST_POSTGRES_URL")


@pytest.mark.skipif(
    not DATABASE_URL, reason="Set FIRESTORM_TEST_POSTGRES_URL for PostgreSQL integration tests"
)
def test_api_key_authentication_function_returns_only_valid_active_principals():
    import psycopg

    from firestorm.postgres_migrations import apply_migrations

    apply_migrations(DATABASE_URL)
    suffix = uuid.uuid4().hex
    tenant_id = f"auth-tenant-{suffix}"
    key_id = f"auth-key-{suffix}"
    secret = "test-secret-that-is-never-stored-in-plaintext"
    digest = hashlib.sha256(secret.encode("utf-8")).hexdigest()

    with psycopg.connect(DATABASE_URL) as connection:
        connection.execute(
            "INSERT INTO tenants (id, name, created_at) VALUES (%s, %s, CURRENT_TIMESTAMP)",
            (tenant_id, "Auth integration test"),
        )
        connection.execute(
            """
            INSERT INTO api_keys (
                id, tenant_id, name, secret_hash, scopes, created_at
            ) VALUES (%s, %s, %s, %s, %s, CURRENT_TIMESTAMP)
            """,
            (key_id, tenant_id, "integration", digest, ["jobs:read", "jobs:write"]),
        )

        valid = connection.execute(
            "SELECT tenant_id, api_key_id, scopes "
            "FROM firestorm_authenticate_api_key(%s, %s)",
            (key_id, digest),
        ).fetchone()
        assert valid == (tenant_id, key_id, ["jobs:read", "jobs:write"])

        assert connection.execute(
            "SELECT * FROM firestorm_authenticate_api_key(%s, %s)",
            (key_id, "0" * 64),
        ).fetchone() is None

        connection.execute(
            "UPDATE api_keys SET revoked_at = CURRENT_TIMESTAMP WHERE id = %s",
            (key_id,),
        )
        assert connection.execute(
            "SELECT * FROM firestorm_authenticate_api_key(%s, %s)",
            (key_id, digest),
        ).fetchone() is None

        connection.execute("DELETE FROM api_keys WHERE id = %s", (key_id,))
        connection.execute("DELETE FROM tenants WHERE id = %s", (tenant_id,))
