"""Authenticated customer operations backed by SQLite or PostgreSQL."""
from __future__ import annotations

from firestorm.auth import APIKeyStore, AuthenticatedPrincipal
from firestorm.jobs import JobRecord, SQLiteJobStore


class AuthenticationError(PermissionError):
    """The supplied API credential is missing, invalid, expired, or revoked."""


class AuthorizationError(PermissionError):
    """The authenticated API key does not grant the requested operation."""


class JobNotFoundError(LookupError):
    """The job does not exist or is not visible to the authenticated tenant."""


class TenantJobService:
    """Derive tenant identity from credentials and enforce scopes and ownership."""

    def __init__(self, database_path: str, database_url: str | None = None):
        if database_url:
            from firestorm.postgres_stores import PostgresAPIKeyStore, PostgresJobStore
            self.auth = PostgresAPIKeyStore(database_url)
            self.jobs = PostgresJobStore(database_url)
        else:
            self.auth = APIKeyStore(database_path)
            self.jobs = SQLiteJobStore(database_path)

    def _principal(self, api_key: str, scope: str) -> AuthenticatedPrincipal:
        principal = self.auth.authenticate(api_key)
        if principal is None:
            raise AuthenticationError("Invalid API credentials")
        if scope not in principal.scopes:
            raise AuthorizationError(f"API key does not grant {scope}")
        return principal

    def submit_job(self, api_key: str, url: str, provider: str | None = None) -> JobRecord:
        principal = self._principal(api_key, "jobs:write")
        return self.jobs.create_job(url, provider, tenant_id=principal.tenant_id)

    def list_jobs(self, api_key: str, limit: int = 100) -> list[JobRecord]:
        principal = self._principal(api_key, "jobs:read")
        return self.jobs.list_jobs(tenant_id=principal.tenant_id, limit=limit)

    def get_job(self, api_key: str, job_id: str) -> JobRecord:
        principal = self._principal(api_key, "jobs:read")
        job = self.jobs.get_job(job_id, tenant_id=principal.tenant_id)
        if job is None:
            raise JobNotFoundError("Job not found")
        return job

    def cancel_job(self, api_key: str, job_id: str) -> None:
        principal = self._principal(api_key, "jobs:cancel")
        if not self.jobs.request_cancel(job_id, tenant_id=principal.tenant_id):
            raise JobNotFoundError("Job not found or is already terminal")

    def check_database(self) -> bool:
        """Verify the configured durable job database is reachable."""
        with self.jobs._connect() as connection:
            connection.execute("SELECT 1")
        return True
