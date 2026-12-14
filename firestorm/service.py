"""Authenticated customer operations for durable FIRESTORM jobs.

This framework-neutral boundary is intended for a future HTTP adapter. It accepts
API credentials, derives tenant identity exclusively from the authenticated
principal, and never accepts a caller-supplied tenant ID.
"""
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
    """Enforce API-key identity, scopes, and tenant ownership for job operations."""

    def __init__(self, database_path: str):
        self.auth = APIKeyStore(database_path)
        self.jobs = SQLiteJobStore(database_path)

    def _principal(self, api_key: str, scope: str) -> AuthenticatedPrincipal:
        principal = self.auth.authenticate(api_key)
        if principal is None:
            raise AuthenticationError("Invalid API credentials")
        if scope not in principal.scopes:
            raise AuthorizationError(f"API key does not grant {scope}")
        return principal

    def submit_job(
        self, api_key: str, url: str, provider: str | None = None
    ) -> JobRecord:
        """Create a job owned by the authenticated account."""
        principal = self._principal(api_key, "jobs:write")
        return self.jobs.create_job(url, provider, tenant_id=principal.tenant_id)

    def list_jobs(self, api_key: str, limit: int = 100) -> list[JobRecord]:
        """List only jobs owned by the authenticated account."""
        principal = self._principal(api_key, "jobs:read")
        return self.jobs.list_jobs(tenant_id=principal.tenant_id, limit=limit)

    def get_job(self, api_key: str, job_id: str) -> JobRecord:
        """Read job status and persisted result without leaking cross-tenant existence."""
        principal = self._principal(api_key, "jobs:read")
        job = self.jobs.get_job(job_id, tenant_id=principal.tenant_id)
        if job is None:
            raise JobNotFoundError("Job not found")
        return job

    def cancel_job(self, api_key: str, job_id: str) -> None:
        """Request cancellation only for a job owned by the authenticated account."""
        principal = self._principal(api_key, "jobs:cancel")
        if not self.jobs.request_cancel(job_id, tenant_id=principal.tenant_id):
            raise JobNotFoundError("Job not found or is already terminal")
