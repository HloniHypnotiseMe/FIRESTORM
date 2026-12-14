"""SQLite-backed durable job state for the FIRESTORM worker layer.

Job reads, listings, and customer cancellation are scoped by tenant_id. This is
not an authentication boundary: service callers must derive tenant_id from a
validated identity, never from untrusted request data. Workers are privileged
internal consumers that claim across tenants. This is not a distributed queue.
Deployments must protect the database file.
"""
from __future__ import annotations

import json
import os
import sqlite3
import uuid
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from firestorm.redaction import redact_sensitive_text, redact_url_secrets


@dataclass(frozen=True)
class JobRecord:
    id: str
    url: str
    provider: str | None
    status: str
    created_at: str
    updated_at: str
    started_at: str | None
    finished_at: str | None
    attempts: int
    result: dict[str, Any] | list[Any] | str | int | float | bool | None
    error: str | None
    cancellation_requested: bool
    worker_id: str | None = None
    heartbeat_at: str | None = None
    lease_expires_at: str | None = None
    lease_version: int = 0
    tenant_id: str = "local"


class SQLiteJobStore:
    """Persist job lifecycle transitions in a local SQLite database."""

    def __init__(self, database_path: str | Path):
        self.database_path = Path(database_path)
        if str(database_path) == ":memory:":
            raise ValueError("Use a file-backed SQLite database for durable job storage")
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    @staticmethod
    def _now() -> str:
        return datetime.now(UTC).isoformat()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.database_path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        return connection

    @contextmanager
    def _connection(self):
        """Commit or roll back each operation, then always release its file handle."""
        connection = self._connect()
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def _initialize(self) -> None:
        with self._connection() as connection:
            connection.execute("PRAGMA journal_mode = WAL")
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS jobs (
                    id TEXT PRIMARY KEY,
                    url TEXT NOT NULL,
                    provider TEXT,
                    status TEXT NOT NULL CHECK (
                        status IN ('queued', 'running', 'succeeded', 'failed', 'cancelled')
                    ),
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    started_at TEXT,
                    finished_at TEXT,
                    attempts INTEGER NOT NULL DEFAULT 0 CHECK (attempts >= 0),
                    result_json TEXT,
                    error TEXT,
                    cancellation_requested INTEGER NOT NULL DEFAULT 0
                        CHECK (cancellation_requested IN (0, 1)),
                    worker_id TEXT,
                    heartbeat_at TEXT,
                    lease_expires_at TEXT,
                    lease_version INTEGER NOT NULL DEFAULT 0,
                    tenant_id TEXT NOT NULL DEFAULT 'local'
                )
                """
            )
            # Additive migration for databases created by earlier FIRESTORM versions.
            columns = {row["name"] for row in connection.execute("PRAGMA table_info(jobs)")}
            for name, definition in (
                ("worker_id", "TEXT"),
                ("heartbeat_at", "TEXT"),
                ("lease_expires_at", "TEXT"),
                ("lease_version", "INTEGER NOT NULL DEFAULT 0"),
                ("tenant_id", "TEXT NOT NULL DEFAULT 'local'"),
            ):
                if name not in columns:
                    connection.execute(f"ALTER TABLE jobs ADD COLUMN {name} {definition}")
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_jobs_status_created ON jobs(status, created_at)"
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_jobs_lease ON jobs(status, lease_expires_at)"
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_jobs_tenant_created "
                "ON jobs(tenant_id, created_at DESC)"
            )
        try:
            os.chmod(self.database_path, 0o600)
        except OSError:
            # Windows ACLs are managed by the host; operators must restrict the directory.
            pass

    @staticmethod
    def _record(row: sqlite3.Row | None) -> JobRecord | None:
        if row is None:
            return None
        result = json.loads(row["result_json"]) if row["result_json"] is not None else None
        return JobRecord(
            id=row["id"],
            url=row["url"],
            provider=row["provider"],
            status=row["status"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            started_at=row["started_at"],
            finished_at=row["finished_at"],
            attempts=row["attempts"],
            result=result,
            error=row["error"],
            cancellation_requested=bool(row["cancellation_requested"]),
            worker_id=row["worker_id"],
            heartbeat_at=row["heartbeat_at"],
            lease_expires_at=row["lease_expires_at"],
            lease_version=row["lease_version"],
            tenant_id=row["tenant_id"],
        )

    def create_job(
        self, url: str, provider: str | None = None, tenant_id: str = "local"
    ) -> JobRecord:
        """Create a queued job for an account; callers must derive tenant_id from auth."""
        if not isinstance(tenant_id, str) or not tenant_id.strip():
            raise ValueError("A non-empty tenant_id is required")
        if not isinstance(url, str) or not url.strip():
            raise ValueError("A non-empty URL is required")
        safe_url = redact_url_secrets(url)
        if safe_url != url:
            raise ValueError(
                "URLs containing sensitive query parameters cannot be stored as durable jobs"
            )
        job_id = str(uuid.uuid4())
        now = self._now()
        with self._connection() as connection:
            connection.execute(
                """
                INSERT INTO jobs (
                    id, url, provider, status, created_at, updated_at, tenant_id
                ) VALUES (?, ?, ?, 'queued', ?, ?, ?)
                """,
                (job_id, url, provider, now, now, tenant_id),
            )
            row = connection.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        record = self._record(row)
        assert record is not None
        return record

    def get_job(self, job_id: str, tenant_id: str = "local") -> JobRecord | None:
        """Read a job only within the supplied account scope."""
        with self._connection() as connection:
            row = connection.execute(
                "SELECT * FROM jobs WHERE id = ? AND tenant_id = ?", (job_id, tenant_id)
            ).fetchone()
        return self._record(row)

    def list_jobs(self, tenant_id: str = "local", limit: int = 100) -> list[JobRecord]:
        """List recent jobs for one account; never return another account's records."""
        if limit < 1 or limit > 1000:
            raise ValueError("limit must be between 1 and 1000")
        with self._connection() as connection:
            rows = connection.execute(
                "SELECT * FROM jobs WHERE tenant_id = ? "
                "ORDER BY created_at DESC, id DESC LIMIT ?",
                (tenant_id, limit),
            ).fetchall()
        return [record for row in rows if (record := self._record(row)) is not None]

    def claim_next_job(
        self, worker_id: str | None = None, lease_seconds: float = 60.0
    ) -> JobRecord | None:
        """Atomically claim one queued job and issue a fenced, expiring lease."""
        if lease_seconds <= 0:
            raise ValueError("lease_seconds must be greater than zero")
        owner = worker_id or str(uuid.uuid4())
        now_dt = datetime.now(UTC)
        now = now_dt.isoformat()
        expires = datetime.fromtimestamp(
            now_dt.timestamp() + lease_seconds, UTC
        ).isoformat()
        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT id FROM jobs WHERE status = 'queued' ORDER BY created_at, id LIMIT 1"
            ).fetchone()
            if row is None:
                connection.commit()
                return None
            job_id = row["id"]
            connection.execute(
                """
                UPDATE jobs
                SET status = 'running', started_at = ?, finished_at = NULL,
                    updated_at = ?, attempts = attempts + 1, error = NULL,
                    worker_id = ?, heartbeat_at = ?, lease_expires_at = ?,
                    lease_version = lease_version + 1
                WHERE id = ? AND status = 'queued'
                """,
                (now, now, owner, now, expires, job_id),
            )
            claimed = connection.execute(
                "SELECT * FROM jobs WHERE id = ?", (job_id,)
            ).fetchone()
            connection.commit()
        return self._record(claimed)

    def heartbeat_job(
        self, job_id: str, worker_id: str, lease_version: int,
        lease_seconds: float = 60.0,
    ) -> bool:
        """Extend a lease only while its current owner still holds an unexpired fence."""
        if lease_seconds <= 0:
            raise ValueError("lease_seconds must be greater than zero")
        now_dt = datetime.now(UTC)
        now = now_dt.isoformat()
        expires = datetime.fromtimestamp(
            now_dt.timestamp() + lease_seconds, UTC
        ).isoformat()
        with self._connection() as connection:
            cursor = connection.execute(
                """
                UPDATE jobs SET heartbeat_at = ?, lease_expires_at = ?, updated_at = ?
                WHERE id = ? AND status = 'running' AND worker_id = ?
                    AND lease_version = ? AND lease_expires_at > ?
                """,
                (now, expires, now, job_id, worker_id, lease_version, now),
            )
        return cursor.rowcount == 1

    def recover_expired_jobs(
        self, retry_safe_providers: tuple[str, ...] = ("httpx",)
    ) -> int:
        """Reap expired leases; remote-provider jobs fail closed for manual review."""
        now = self._now()
        safe = tuple(retry_safe_providers)
        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            rows = connection.execute(
                "SELECT id, provider, cancellation_requested FROM jobs "
                "WHERE status = 'running' AND lease_expires_at IS NOT NULL "
                "AND lease_expires_at <= ?",
                (now,),
            ).fetchall()
            for row in rows:
                retry = row["provider"] in safe
                cancelled = bool(row["cancellation_requested"])
                status = "cancelled" if cancelled else ("queued" if retry else "failed")
                error = (
                    None if cancelled else (
                        "Recovered after worker lease expired" if retry else
                        "Expired remote job requires manual review; not resubmitted"
                    )
                )
                connection.execute(
                    """
                    UPDATE jobs SET status = ?, started_at = NULL,
                        finished_at = CASE WHEN ? = 'queued' THEN NULL ELSE ? END,
                        updated_at = ?, error = ?, cancellation_requested = 0,
                        worker_id = NULL, heartbeat_at = NULL, lease_expires_at = NULL
                    WHERE id = ? AND status = 'running' AND lease_expires_at <= ?
                    """,
                    (status, status, now, now, error, row["id"], now),
                )
            connection.commit()
        return len(rows)

    def is_cancel_requested(self, job_id: str) -> bool:
        with self._connection() as connection:
            row = connection.execute(
                "SELECT cancellation_requested FROM jobs WHERE id = ?", (job_id,)
            ).fetchone()
        return bool(row["cancellation_requested"]) if row else False

    def request_cancel(self, job_id: str, tenant_id: str = "local") -> bool:
        """Cancel only a job owned by the supplied account."""
        now = self._now()
        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            row = connection.execute(
                "SELECT status FROM jobs WHERE id = ? AND tenant_id = ?", (job_id, tenant_id)
            ).fetchone()
            if row is None or row["status"] not in {"queued", "running"}:
                connection.commit()
                return False
            if row["status"] == "queued":
                connection.execute(
                    """
                    UPDATE jobs SET status = 'cancelled', updated_at = ?, finished_at = ?
                    WHERE id = ? AND tenant_id = ? AND status = 'queued'
                    """,
                    (now, now, job_id, tenant_id),
                )
            else:
                connection.execute(
                    """
                    UPDATE jobs SET cancellation_requested = 1, updated_at = ?
                    WHERE id = ? AND tenant_id = ? AND status = 'running'
                    """,
                    (now, job_id, tenant_id),
                )
            connection.commit()
        return True

    def mark_succeeded(
        self, job_id: str, result: Any, worker_id: str,
        lease_version: int,
    ) -> JobRecord:
        """Persist a JSON-compatible result, unless cancellation was requested."""
        if hasattr(result, "model_dump"):
            payload = result.model_dump(mode="json")
        else:
            payload = result
        result_json = json.dumps(payload, ensure_ascii=False, default=str)
        now = self._now()
        with self._connection() as connection:
            cursor = connection.execute(
                """
                UPDATE jobs
                SET status = CASE WHEN cancellation_requested = 1
                                  THEN 'cancelled' ELSE 'succeeded' END,
                    result_json = CASE WHEN cancellation_requested = 1
                                       THEN NULL ELSE ? END,
                    finished_at = ?, updated_at = ?, cancellation_requested = 0,
                    worker_id = NULL, heartbeat_at = NULL, lease_expires_at = NULL
                WHERE id = ? AND status = 'running'
                    AND worker_id = ? AND lease_version = ? AND lease_expires_at > ?
                """,
                (result_json, now, now, job_id, worker_id, lease_version, now),
            )
            if cursor.rowcount != 1:
                raise ValueError(f"Job '{job_id}' is not running")
            row = connection.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        record = self._record(row)
        assert record is not None
        return record

    def mark_failed(
        self, job_id: str, error: Exception | str, worker_id: str,
        lease_version: int,
    ) -> JobRecord:
        """Persist a sanitized failure unless cancellation was requested."""
        safe_error = redact_sensitive_text(str(error))
        now = self._now()
        with self._connection() as connection:
            cursor = connection.execute(
                """
                UPDATE jobs
                SET status = CASE WHEN cancellation_requested = 1
                                  THEN 'cancelled' ELSE 'failed' END,
                    error = CASE WHEN cancellation_requested = 1
                                 THEN NULL ELSE ? END,
                    finished_at = ?, updated_at = ?, cancellation_requested = 0,
                    worker_id = NULL, heartbeat_at = NULL, lease_expires_at = NULL
                WHERE id = ? AND status = 'running'
                    AND worker_id = ? AND lease_version = ? AND lease_expires_at > ?
                """,
                (safe_error, now, now, job_id, worker_id, lease_version, now),
            )
            if cursor.rowcount != 1:
                raise ValueError(f"Job '{job_id}' is not running")
            row = connection.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        record = self._record(row)
        assert record is not None
        return record

    def mark_cancelled(
        self, job_id: str, worker_id: str,
        lease_version: int,
    ) -> JobRecord:
        now = self._now()
        with self._connection() as connection:
            cursor = connection.execute(
                """
                UPDATE jobs
                SET status = 'cancelled', finished_at = ?, updated_at = ?,
                    cancellation_requested = 0, result_json = NULL, error = NULL,
                    worker_id = NULL, heartbeat_at = NULL, lease_expires_at = NULL
                WHERE id = ? AND status = 'running'
                    AND worker_id = ? AND lease_version = ? AND lease_expires_at > ?
                """,
                (now, now, job_id, worker_id, lease_version, now),
            )
            if cursor.rowcount != 1:
                raise ValueError(f"Job '{job_id}' is not running")
            row = connection.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
        record = self._record(row)
        assert record is not None
        return record

    def recover_interrupted_jobs(
        self, retry_safe_providers: tuple[str, ...] = ("httpx",)
    ) -> int:
        """Recover only explicitly retry-safe providers; fail closed for remote jobs.

        Remote SDK jobs may continue or incur charges after a local worker disappears.
        They are marked failed for operator review instead of being submitted twice.
        """
        now = self._now()
        safe_providers = tuple(retry_safe_providers)
        with self._connection() as connection:
            connection.execute("BEGIN IMMEDIATE")
            if safe_providers:
                placeholders = ", ".join("?" for _ in safe_providers)
                safe_condition = f"provider IN ({placeholders})"
            else:
                safe_condition = "0"
            cursor = connection.execute(
                f"""
                UPDATE jobs
                SET status = CASE
                        WHEN cancellation_requested = 1 THEN 'cancelled'
                        WHEN {safe_condition} THEN 'queued'
                        ELSE 'failed'
                    END,
                    started_at = NULL,
                    finished_at = CASE
                        WHEN cancellation_requested = 1 OR NOT ({safe_condition})
                        THEN ? ELSE NULL
                    END,
                    error = CASE
                        WHEN cancellation_requested = 1 THEN NULL
                        WHEN {safe_condition}
                        THEN 'Recovered after worker interruption'
                        ELSE 'Interrupted remote job requires manual review; not resubmitted'
                    END,
                    cancellation_requested = 0,
                    worker_id = NULL,
                    heartbeat_at = NULL,
                    lease_expires_at = NULL,
                    updated_at = ?
                WHERE status = 'running'
                """,
                (*safe_providers, *safe_providers, now, *safe_providers, now)
                if safe_providers
                else (now, now),
            )
            connection.commit()
        return cursor.rowcount
