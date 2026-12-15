"""PostgreSQL-backed tenant credentials and durable job storage.

Customer job operations set transaction-local tenant context for forced RLS.
Worker operations require a dedicated database role with BYPASSRLS; never use
that credential in the customer API process.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from firestorm.auth import (
    APIKeyRecord,
    AuthenticatedPrincipal,
    IssuedAPIKey,
    TenantRecord,
)
from firestorm.jobs import JobRecord
from firestorm.postgres import connect, tenant_transaction
from firestorm.redaction import redact_sensitive_text, redact_url_secrets


def _iso(value: Any) -> str | None:
    return value.isoformat() if value is not None else None


def _job_record(row: Any) -> JobRecord:
    return JobRecord(
        id=row["id"], url=row["url"], provider=row["provider"], status=row["status"],
        created_at=_iso(row["created_at"]), updated_at=_iso(row["updated_at"]),
        started_at=_iso(row["started_at"]), finished_at=_iso(row["finished_at"]),
        attempts=row["attempts"], result=row["result_json"], error=row["error"],
        cancellation_requested=row["cancellation_requested"], worker_id=row["worker_id"],
        heartbeat_at=_iso(row["heartbeat_at"]), lease_expires_at=_iso(row["lease_expires_at"]),
        lease_version=row["lease_version"], tenant_id=row["tenant_id"],
    )


class PostgresAPIKeyStore:
    """PostgreSQL tenant and API-key administration plus secure credential lookup."""

    def __init__(self, database_url: str | None = None):
        self.database_url = database_url

    def _connect(self):
        return connect(self.database_url)

    def create_tenant(self, name: str) -> TenantRecord:
        if not isinstance(name, str) or not name.strip():
            raise ValueError("Tenant name must not be empty")
        tenant = TenantRecord(str(uuid.uuid4()), name.strip(), datetime.now(UTC).isoformat())
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO tenants (id, name, created_at) VALUES (%s, %s, %s)",
                (tenant.id, tenant.name, tenant.created_at),
            )
        return tenant

    def get_tenant(self, tenant_id: str) -> TenantRecord | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id, name, created_at FROM tenants WHERE id = %s", (tenant_id,)
            ).fetchone()
        return TenantRecord(row["id"], row["name"], _iso(row["created_at"])) if row else None

    def issue_api_key(self, tenant_id: str, name: str, scopes: tuple[str, ...] | list[str],
                      expires_in_days: int | None = None) -> IssuedAPIKey:
        from firestorm.auth import SUPPORTED_SCOPES
        if not isinstance(name, str) or not name.strip():
            raise ValueError("API key name must not be empty")
        if not isinstance(scopes, (tuple, list)):
            raise TypeError("Scopes must be supplied as a list or tuple")
        normalized = tuple(sorted(set(scopes)))
        if not normalized or not set(normalized) <= SUPPORTED_SCOPES:
            raise ValueError("Scopes must be selected from the supported job scopes")
        if expires_in_days is not None and (
            isinstance(expires_in_days, bool) or not isinstance(expires_in_days, int)
            or expires_in_days < 1
        ):
            raise ValueError("expires_in_days must be a positive integer")
        now = datetime.now(UTC)
        key_id, secret = secrets.token_hex(8), secrets.token_urlsafe(32)
        api_key = f"fs_live_{key_id}_{secret}"
        created = now.isoformat()
        expires = (now + timedelta(days=expires_in_days)) if expires_in_days else None
        with self._connect() as conn:
            exists = conn.execute("SELECT 1 FROM tenants WHERE id = %s", (tenant_id,)).fetchone()
            if exists is None:
                raise ValueError("Tenant does not exist")
            conn.execute(
                """INSERT INTO api_keys
                   (id, tenant_id, name, secret_hash, scopes, created_at, expires_at)
                   VALUES (%s, %s, %s, %s, %s, %s, %s)""",
                (key_id, tenant_id, name.strip(),
                 hashlib.sha256(secret.encode()).hexdigest(), list(normalized), now, expires),
            )
        record = APIKeyRecord(key_id, tenant_id, name.strip(), normalized, created,
                              _iso(expires), None)
        return IssuedAPIKey(record=record, api_key=api_key)

    def authenticate(self, api_key: str, required_scope: str | None = None
                     ) -> AuthenticatedPrincipal | None:
        if not isinstance(api_key, str):
            return None
        parts = api_key.split("_", 3)
        if len(parts) != 4 or parts[:2] != ["fs", "live"]:
            return None
        key_id, secret = parts[2], parts[3]
        if (len(key_id) != 16 or any(c not in "0123456789abcdef" for c in key_id)
                or not secret):
            return None
        digest = hashlib.sha256(secret.encode()).hexdigest()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT tenant_id, api_key_id, scopes "
                "FROM firestorm_authenticate_api_key(%s, %s)", (key_id, digest)
            ).fetchone()
        if row is None:
            return None
        scopes = tuple(row["scopes"])
        if required_scope is not None and required_scope not in scopes:
            return None
        return AuthenticatedPrincipal(row["tenant_id"], row["api_key_id"], scopes)

    def revoke_api_key(self, key_id: str) -> bool:
        with self._connect() as conn:
            result = conn.execute(
                "UPDATE api_keys SET revoked_at = CURRENT_TIMESTAMP "
                "WHERE id = %s AND revoked_at IS NULL", (key_id,)
            )
        return result.rowcount == 1

    def list_api_keys(self, tenant_id: str) -> list[APIKeyRecord]:
        with self._connect() as conn:
            rows = conn.execute(
                """SELECT id, tenant_id, name, scopes, created_at, expires_at, revoked_at
                   FROM api_keys WHERE tenant_id = %s ORDER BY created_at DESC, id DESC""",
                (tenant_id,),
            ).fetchall()
        return [APIKeyRecord(
            row["id"], row["tenant_id"], row["name"], tuple(row["scopes"]),
            _iso(row["created_at"]), _iso(row["expires_at"]), _iso(row["revoked_at"])
        ) for row in rows]


class PostgresJobStore:
    """Durable PostgreSQL jobs with tenant RLS and atomic, fenced worker leases."""

    def __init__(self, database_url: str | None = None):
        self.database_url = database_url

    def _connect(self):
        return connect(self.database_url)

    def create_job(self, url: str, provider: str | None = None,
                   tenant_id: str = "local") -> JobRecord:
        if not isinstance(tenant_id, str) or not tenant_id.strip():
            raise ValueError("A non-empty tenant_id is required")
        if not isinstance(url, str) or not url.strip():
            raise ValueError("A non-empty URL is required")
        if redact_url_secrets(url) != url:
            raise ValueError("URLs containing sensitive query parameters cannot be stored as durable jobs")
        job_id, now = str(uuid.uuid4()), datetime.now(UTC)
        with self._connect() as conn, tenant_transaction(conn, tenant_id):
            row = conn.execute(
                """INSERT INTO jobs (id, tenant_id, url, provider, status, created_at, updated_at)
                   VALUES (%s, %s, %s, %s, 'queued', %s, %s) RETURNING *""",
                (job_id, tenant_id, url, provider, now, now),
            ).fetchone()
        return _job_record(row)

    def get_job(self, job_id: str, tenant_id: str = "local") -> JobRecord | None:
        with self._connect() as conn, tenant_transaction(conn, tenant_id):
            row = conn.execute("SELECT * FROM jobs WHERE id = %s AND tenant_id = %s", (job_id, tenant_id)).fetchone()
        return _job_record(row) if row else None

    def list_jobs(self, tenant_id: str = "local", limit: int = 100) -> list[JobRecord]:
        if limit < 1 or limit > 1000:
            raise ValueError("limit must be between 1 and 1000")
        with self._connect() as conn, tenant_transaction(conn, tenant_id):
            rows = conn.execute(
                "SELECT * FROM jobs WHERE tenant_id = %s ORDER BY created_at DESC, id DESC LIMIT %s",
                (tenant_id, limit)
            ).fetchall()
        return [_job_record(row) for row in rows]

    def claim_next_job(self, worker_id: str | None = None,
                       lease_seconds: float = 60.0) -> JobRecord | None:
        if lease_seconds <= 0:
            raise ValueError("lease_seconds must be greater than zero")
        owner, now = worker_id or str(uuid.uuid4()), datetime.now(UTC)
        with self._connect() as conn:
            row = conn.execute(
                """WITH candidate AS (
                       SELECT id FROM jobs WHERE status = 'queued'
                       ORDER BY created_at, id FOR UPDATE SKIP LOCKED LIMIT 1
                   )
                   UPDATE jobs AS job SET status = 'running', started_at = %s,
                       finished_at = NULL, updated_at = %s, attempts = attempts + 1,
                       error = NULL, worker_id = %s, heartbeat_at = %s,
                       lease_expires_at = %s, lease_version = lease_version + 1
                   FROM candidate WHERE job.id = candidate.id
                   RETURNING job.*""",
                (now, now, owner, now, now + timedelta(seconds=lease_seconds)),
            ).fetchone()
        return _job_record(row) if row else None

    def heartbeat_job(self, job_id: str, worker_id: str, lease_version: int,
                      lease_seconds: float = 60.0) -> bool:
        if lease_seconds <= 0:
            raise ValueError("lease_seconds must be greater than zero")
        now = datetime.now(UTC)
        with self._connect() as conn:
            result = conn.execute(
                """UPDATE jobs SET heartbeat_at = %s, lease_expires_at = %s, updated_at = %s
                   WHERE id = %s AND status = 'running' AND worker_id = %s
                     AND lease_version = %s AND lease_expires_at > %s""",
                (now, now + timedelta(seconds=lease_seconds), now, job_id,
                 worker_id, lease_version, now),
            )
        return result.rowcount == 1

    def is_cancel_requested(self, job_id: str) -> bool:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT cancellation_requested FROM jobs WHERE id = %s", (job_id,)
            ).fetchone()
        return bool(row["cancellation_requested"]) if row else False

    def request_cancel(self, job_id: str, tenant_id: str = "local") -> bool:
        now = datetime.now(UTC)
        with self._connect() as conn, tenant_transaction(conn, tenant_id):
            row = conn.execute(
                "SELECT status FROM jobs WHERE id = %s AND tenant_id = %s FOR UPDATE",
                (job_id, tenant_id)
            ).fetchone()
            if row is None or row["status"] not in {"queued", "running"}:
                return False
            if row["status"] == "queued":
                conn.execute(
                    """UPDATE jobs SET status = 'cancelled', updated_at = %s, finished_at = %s
                       WHERE id = %s AND tenant_id = %s AND status = 'queued'""",
                    (now, now, job_id, tenant_id)
                )
            else:
                conn.execute(
                    "UPDATE jobs SET cancellation_requested = TRUE, updated_at = %s "
                    "WHERE id = %s AND tenant_id = %s AND status = 'running'",
                    (now, job_id, tenant_id)
                )
        return True

    def _finish(self, job_id: str, worker_id: str, lease_version: int,
                status: str, *, result: Any = None, error: str | None = None) -> JobRecord:
        now = datetime.now(UTC)
        encoded = json.dumps(result, ensure_ascii=False, default=str) if result is not None else None
        with self._connect() as conn:
            row = conn.execute(
                """UPDATE jobs SET
                       status = CASE WHEN cancellation_requested THEN 'cancelled' ELSE %s END,
                       result_json = CASE WHEN cancellation_requested THEN NULL ELSE %s::jsonb END,
                       error = CASE WHEN cancellation_requested THEN NULL ELSE %s END,
                       finished_at = %s, updated_at = %s, cancellation_requested = FALSE,
                       worker_id = NULL, heartbeat_at = NULL, lease_expires_at = NULL
                   WHERE id = %s AND status = 'running' AND worker_id = %s
                     AND lease_version = %s AND lease_expires_at > %s
                   RETURNING *""",
                (status, encoded, error, now, now, job_id, worker_id, lease_version, now),
            ).fetchone()
        if row is None:
            raise ValueError(f"Job '{job_id}' is not running or its worker lease was lost")
        return _job_record(row)

    def mark_succeeded(self, job_id: str, result: Any, worker_id: str,
                       lease_version: int) -> JobRecord:
        payload = result.model_dump(mode="json") if hasattr(result, "model_dump") else result
        return self._finish(job_id, worker_id, lease_version, "succeeded", result=payload)

    def mark_failed(self, job_id: str, error: Exception | str, worker_id: str,
                    lease_version: int) -> JobRecord:
        return self._finish(job_id, worker_id, lease_version, "failed",
                            error=redact_sensitive_text(str(error)))

    def mark_cancelled(self, job_id: str, worker_id: str,
                       lease_version: int) -> JobRecord:
        return self._finish(job_id, worker_id, lease_version, "cancelled")

    def recover_expired_jobs(self, retry_safe_providers: tuple[str, ...] = ("httpx",)) -> int:
        safe = list(retry_safe_providers)
        now = datetime.now(UTC)
        with self._connect() as conn:
            rows = conn.execute(
                """SELECT id, provider, cancellation_requested FROM jobs
                   WHERE status = 'running' AND lease_expires_at <= %s FOR UPDATE SKIP LOCKED""",
                (now,),
            ).fetchall()
            for row in rows:
                retry = row["provider"] in safe
                cancelled = row["cancellation_requested"]
                status = "cancelled" if cancelled else ("queued" if retry else "failed")
                error = None if cancelled else (
                    "Recovered after worker lease expired" if retry
                    else "Expired remote job requires manual review; not resubmitted"
                )
                conn.execute(
                    """UPDATE jobs SET status = %s, started_at = NULL,
                       finished_at = CASE WHEN %s = 'queued' THEN NULL ELSE %s END,
                       updated_at = %s, error = %s, cancellation_requested = FALSE,
                       worker_id = NULL, heartbeat_at = NULL, lease_expires_at = NULL
                       WHERE id = %s AND status = 'running'""",
                    (status, status, now, now, error, row["id"]),
                )
        return len(rows)

    def recover_interrupted_jobs(self, retry_safe_providers: tuple[str, ...] = ("httpx",)) -> int:
        now = datetime.now(UTC)
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, provider, cancellation_requested FROM jobs "
                "WHERE status = 'running' FOR UPDATE SKIP LOCKED"
            ).fetchall()
            for row in rows:
                retry = row["provider"] in retry_safe_providers
                cancelled = row["cancellation_requested"]
                status = "cancelled" if cancelled else ("queued" if retry else "failed")
                error = None if cancelled else (
                    "Recovered after worker interruption" if retry
                    else "Interrupted remote job requires manual review; not resubmitted"
                )
                conn.execute(
                    """UPDATE jobs SET status = %s, started_at = NULL,
                       finished_at = CASE WHEN %s = 'queued' THEN NULL ELSE %s END,
                       updated_at = %s, error = %s, cancellation_requested = FALSE,
                       worker_id = NULL, heartbeat_at = NULL, lease_expires_at = NULL
                       WHERE id = %s AND status = 'running'""",
                    (status, status, now, now, error, row["id"]),
                )
        return len(rows)
