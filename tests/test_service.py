import pytest

from firestorm.auth import APIKeyStore
from firestorm.service import (
    AuthenticationError,
    AuthorizationError,
    JobNotFoundError,
    TenantJobService,
)


def _key(database, tenant_name, scopes):
    auth = APIKeyStore(database)
    tenant = auth.create_tenant(tenant_name)
    issued = auth.issue_api_key(tenant.id, "test-key", scopes)
    return tenant, issued.api_key


def test_submit_and_list_jobs_are_bound_to_authenticated_tenant(tmp_path):
    database = tmp_path / "firestorm.sqlite3"
    tenant_a, key_a = _key(database, "Customer A", ["jobs:write", "jobs:read"])
    tenant_b, key_b = _key(database, "Customer B", ["jobs:write", "jobs:read"])
    service = TenantJobService(str(database))

    job_a = service.submit_job(key_a, "https://example.com/a")
    job_b = service.submit_job(key_b, "https://example.com/b")

    assert job_a.tenant_id == tenant_a.id
    assert job_b.tenant_id == tenant_b.id
    assert [job.id for job in service.list_jobs(key_a)] == [job_a.id]
    assert [job.id for job in service.list_jobs(key_b)] == [job_b.id]


def test_cross_tenant_job_read_is_hidden_and_result_access_is_scoped(tmp_path):
    database = tmp_path / "firestorm.sqlite3"
    _, owner_key = _key(database, "Owner", ["jobs:write", "jobs:read"])
    _, other_key = _key(database, "Other", ["jobs:read"])
    service = TenantJobService(str(database))
    job = service.submit_job(owner_key, "https://example.com")

    assert service.get_job(owner_key, job.id).id == job.id
    with pytest.raises(JobNotFoundError, match="Job not found"):
        service.get_job(other_key, job.id)


def test_submit_read_and_cancel_require_their_scopes(tmp_path):
    database = tmp_path / "firestorm.sqlite3"
    _, read_key = _key(database, "Read only", ["jobs:read"])
    _, write_key = _key(database, "Write only", ["jobs:write"])
    _, cancel_key = _key(database, "Cancel only", ["jobs:cancel"])
    service = TenantJobService(str(database))

    with pytest.raises(AuthorizationError):
        service.submit_job(read_key, "https://example.com")
    with pytest.raises(AuthorizationError):
        service.list_jobs(write_key)
    with pytest.raises(AuthorizationError):
        service.cancel_job(write_key, "not-a-job")


def test_cancel_cannot_affect_another_tenant_job(tmp_path):
    database = tmp_path / "firestorm.sqlite3"
    _, owner_key = _key(database, "Owner", ["jobs:write", "jobs:cancel"])
    _, other_key = _key(database, "Other", ["jobs:cancel"])
    service = TenantJobService(str(database))
    job = service.submit_job(owner_key, "https://example.com")

    with pytest.raises(JobNotFoundError):
        service.cancel_job(other_key, job.id)
    assert service.jobs.get_job(job.id, tenant_id=job.tenant_id).status == "queued"

    service.cancel_job(owner_key, job.id)
    assert service.jobs.get_job(job.id, tenant_id=job.tenant_id).status == "cancelled"


def test_invalid_revoked_and_expired_credentials_are_rejected(tmp_path):
    database = tmp_path / "firestorm.sqlite3"
    auth = APIKeyStore(database)
    tenant = auth.create_tenant("Customer")
    issued = auth.issue_api_key(tenant.id, "temporary", ["jobs:read"], expires_in_days=1)
    expired = auth.issue_api_key(tenant.id, "expired", ["jobs:read"], expires_in_days=1)
    with auth._connection() as connection:
        connection.execute(
            "UPDATE api_keys SET expires_at = ? WHERE id = ?",
            ("2000-01-01T00:00:00+00:00", expired.record.id),
        )
    service = TenantJobService(str(database))

    with pytest.raises(AuthenticationError):
        service.list_jobs("not-a-key")
    assert auth.revoke_api_key(issued.record.id)
    with pytest.raises(AuthenticationError):
        service.list_jobs(issued.api_key)
    with pytest.raises(AuthenticationError):
        service.list_jobs(expired.api_key)


def test_customer_operations_never_accept_tenant_id_from_the_caller(tmp_path):
    database = tmp_path / "firestorm.sqlite3"
    _, key = _key(database, "Customer", ["jobs:write", "jobs:read"])
    service = TenantJobService(str(database))

    with pytest.raises(TypeError):
        service.submit_job(key, "https://example.com", tenant_id="attacker")
