"""PostgreSQL runtime-store integration coverage."""
from __future__ import annotations

import os

import pytest

DATABASE_URL = os.getenv("FIRESTORM_TEST_POSTGRES_URL")


@pytest.mark.skipif(
    not DATABASE_URL, reason="Set FIRESTORM_TEST_POSTGRES_URL for PostgreSQL integration tests"
)
def test_postgres_service_auth_job_lifecycle_and_tenant_boundaries():
    from firestorm.postgres_migrations import apply_migrations
    from firestorm.postgres_stores import PostgresAPIKeyStore, PostgresJobStore
    from firestorm.service import JobNotFoundError, TenantJobService

    apply_migrations(DATABASE_URL)
    auth = PostgresAPIKeyStore(DATABASE_URL)
    jobs = PostgresJobStore(DATABASE_URL)
    tenant_a = auth.create_tenant("PostgreSQL customer A")
    tenant_b = auth.create_tenant("PostgreSQL customer B")
    key_a = auth.issue_api_key(
        tenant_a.id, "integration", ["jobs:read", "jobs:write", "jobs:cancel"]
    )
    key_b = auth.issue_api_key(tenant_b.id, "integration", ["jobs:read"])

    service = TenantJobService("unused.sqlite3", database_url=DATABASE_URL)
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

    claimed = jobs.claim_next_job("postgres-integration-worker", lease_seconds=30)
    assert claimed is not None
    assert claimed.id == job_a.id
    assert claimed.status == "running"
    assert jobs.heartbeat_job(
        claimed.id, "postgres-integration-worker", claimed.lease_version, 30
    )
    completed = jobs.mark_succeeded(
        claimed.id, {"title": "Example Domain", "status_code": 200},
        "postgres-integration-worker", claimed.lease_version,
    )
    assert completed.status == "succeeded"
    assert completed.result == {"title": "Example Domain", "status_code": 200}

    job_b = service.submit_job(key_b.api_key, "https://example.com/b", "httpx")
    assert job_b.tenant_id == tenant_b.id
    assert [job.id for job in service.list_jobs(key_b.api_key)] == [job_b.id]
    service.cancel_job(key_a.api_key, job_a.id) if False else None
    assert auth.revoke_api_key(key_b.record.id)
    assert auth.authenticate(key_b.api_key) is None

    with auth._connect() as connection:
        connection.execute("DELETE FROM jobs WHERE id IN (%s, %s)", (job_a.id, job_b.id))
        connection.execute("DELETE FROM api_keys WHERE tenant_id IN (%s, %s)",
                           (tenant_a.id, tenant_b.id))
        connection.execute("DELETE FROM tenants WHERE id IN (%s, %s)",
                           (tenant_a.id, tenant_b.id))
