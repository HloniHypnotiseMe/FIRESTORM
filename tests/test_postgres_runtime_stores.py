"""PostgreSQL runtime-store integration coverage using restricted runtime roles."""
from __future__ import annotations

import os
import uuid

import pytest

DATABASE_URL = os.getenv("FIRESTORM_TEST_POSTGRES_URL")


@pytest.mark.skipif(
    not DATABASE_URL, reason="Set FIRESTORM_TEST_POSTGRES_URL for PostgreSQL integration tests"
)
def test_postgres_service_auth_job_lifecycle_and_tenant_boundaries():
    import psycopg
    from psycopg import sql
    from psycopg.conninfo import make_conninfo

    from firestorm.postgres_migrations import apply_migrations
    from firestorm.postgres_stores import PostgresAPIKeyStore, PostgresJobStore
    from firestorm.service import JobNotFoundError, TenantJobService

    apply_migrations(DATABASE_URL)
    api_role = "firestorm_api_runtime_test"
    worker_role = "firestorm_worker_runtime_test"
    api_password = uuid.uuid4().hex
    worker_password = uuid.uuid4().hex

    with psycopg.connect(DATABASE_URL) as connection:
        connection.execute(
            f"DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{api_role}') "
            f"THEN CREATE ROLE {api_role} LOGIN; END IF; END $$"
        )
        connection.execute(
            f"DO $$ BEGIN IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{worker_role}') "
            f"THEN CREATE ROLE {worker_role} LOGIN; END IF; END $$"
        )
        connection.execute(
            sql.SQL("ALTER ROLE {} WITH LOGIN PASSWORD {} NOSUPERUSER NOBYPASSRLS").format(
                sql.Identifier(api_role), sql.Literal(api_password)
            )
        )
        connection.execute(
            sql.SQL("ALTER ROLE {} WITH LOGIN PASSWORD {} NOSUPERUSER BYPASSRLS").format(
                sql.Identifier(worker_role), sql.Literal(worker_password)
            )
        )
        connection.execute(f"GRANT CONNECT ON DATABASE firestorm_test TO {api_role}, {worker_role}")
        connection.execute(f"GRANT USAGE ON SCHEMA public TO {api_role}, {worker_role}")
        connection.execute(f"GRANT SELECT, INSERT, UPDATE ON jobs TO {api_role}, {worker_role}")
        connection.execute(
            f"GRANT EXECUTE ON FUNCTION firestorm_authenticate_api_key(TEXT, TEXT) TO {api_role}"
        )

    api_url = make_conninfo(DATABASE_URL, user=api_role, password=api_password)
    worker_url = make_conninfo(DATABASE_URL, user=worker_role, password=worker_password)
    admin = PostgresAPIKeyStore(DATABASE_URL)
    auth = PostgresAPIKeyStore(api_url)
    jobs = PostgresJobStore(worker_url)

    suffix = uuid.uuid4().hex
    tenant_a = admin.create_tenant(f"PostgreSQL customer A {suffix}")
    tenant_b = admin.create_tenant(f"PostgreSQL customer B {suffix}")
    key_a = admin.issue_api_key(
        tenant_a.id, "integration", ["jobs:read", "jobs:write", "jobs:cancel"]
    )
    key_b = admin.issue_api_key(tenant_b.id, "integration", ["jobs:read", "jobs:write"])

    service = TenantJobService("unused.sqlite3", database_url=api_url)
    principal = auth.authenticate(key_a.api_key)
    assert principal is not None
    assert principal.tenant_id == tenant_a.id
    assert auth.authenticate("not-a-valid-key") is None

    job_a = service.submit_job(key_a.api_key, "https://example.com/a", "httpx")
    assert job_a.tenant_id == tenant_a.id
    assert service.get_job(key_a.api_key, job_a.id).id == job_a.id
    assert [job.id for job in service.list_jobs(key_a.api_key)] == [job_a.id]
    with pytest.raises(JobNotFoundError):
        service.get_job(key_b.api_key, job_a.id)

    claimed = jobs.claim_next_job(f"worker-{suffix}", lease_seconds=30)
    assert claimed is not None
    assert claimed.id == job_a.id
    assert claimed.status == "running"
    assert jobs.heartbeat_job(claimed.id, claimed.worker_id, claimed.lease_version, 30)
    completed = jobs.mark_succeeded(
        claimed.id, {"title": "Example Domain", "status_code": 200},
        claimed.worker_id, claimed.lease_version,
    )
    assert completed.status == "succeeded"
    assert completed.result == {"title": "Example Domain", "status_code": 200}

    job_b = service.submit_job(key_b.api_key, "https://example.com/b", "httpx")
    assert job_b.tenant_id == tenant_b.id
    assert [job.id for job in service.list_jobs(key_b.api_key)] == [job_b.id]
    with pytest.raises(JobNotFoundError):
        service.cancel_job(key_a.api_key, job_b.id)

    assert admin.revoke_api_key(key_b.record.id)
    assert auth.authenticate(key_b.api_key) is None

    with psycopg.connect(DATABASE_URL) as connection:
        connection.execute("DELETE FROM jobs WHERE id IN (%s, %s)", (job_a.id, job_b.id))
        connection.execute(
            "DELETE FROM api_keys WHERE tenant_id IN (%s, %s)", (tenant_a.id, tenant_b.id)
        )
        connection.execute(
            "DELETE FROM tenants WHERE id IN (%s, %s)", (tenant_a.id, tenant_b.id)
        )
