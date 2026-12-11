"""Durable, historical provider request telemetry backed by SQLite.

This store records logical scrape requests and provider attempts. It deliberately
does not persist or report circuit-breaker state, which remains process-local.
"""
from __future__ import annotations

import os
import sqlite3
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path

from firestorm.redaction import redact_sensitive_text


@dataclass(frozen=True)
class ProviderHealthRecord:
    provider: str
    total_requests: int
    successes: int
    failures: int
    cancellations: int
    transient_failures: int
    permanent_failures: int
    total_attempts: int
    total_retries: int
    total_duration_ms: float
    last_request_at: str | None
    last_success_at: str | None
    last_failure_at: str | None
    last_error: str | None
    updated_at: str

    def as_dict(self) -> dict:
        return asdict(self)


class ProviderHealthStore:
    """Persist aggregate provider telemetry in a shared, file-backed SQLite DB."""

    def __init__(self, database_path: str | Path):
        if str(database_path) == ":memory:":
            raise ValueError("Use a file-backed SQLite database for durable provider telemetry")
        self.database_path = Path(database_path)
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    @staticmethod
    def _now() -> str:
        return datetime.now(UTC).isoformat()

    def _connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.database_path, timeout=10)
        connection.row_factory = sqlite3.Row
        return connection

    def _initialize(self) -> None:
        with self._connect() as connection:
            connection.execute("PRAGMA journal_mode = WAL")
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS provider_health (
                    provider TEXT PRIMARY KEY,
                    total_requests INTEGER NOT NULL DEFAULT 0,
                    successes INTEGER NOT NULL DEFAULT 0,
                    failures INTEGER NOT NULL DEFAULT 0,
                    cancellations INTEGER NOT NULL DEFAULT 0,
                    transient_failures INTEGER NOT NULL DEFAULT 0,
                    permanent_failures INTEGER NOT NULL DEFAULT 0,
                    total_attempts INTEGER NOT NULL DEFAULT 0,
                    total_retries INTEGER NOT NULL DEFAULT 0,
                    total_duration_ms REAL NOT NULL DEFAULT 0,
                    last_request_at TEXT,
                    last_success_at TEXT,
                    last_failure_at TEXT,
                    last_error TEXT,
                    updated_at TEXT NOT NULL
                )
                """
            )
        try:
            os.chmod(self.database_path, 0o600)
        except OSError:
            # Windows ACLs are managed by the host; operators must restrict the directory.
            pass

    def record_request(
        self,
        provider: str,
        *,
        outcome: str,
        attempts: int,
        transient_failures: int,
        duration_ms: float,
        error: str | None = None,
    ) -> None:
        """Atomically add one logical request and its attempt-level counters."""
        if not provider or outcome not in {"success", "failure", "cancelled"}:
            raise ValueError("A provider and valid request outcome are required")
        if attempts < 0 or transient_failures < 0 or transient_failures > attempts:
            raise ValueError("Attempt counters are invalid")
        if duration_ms < 0:
            raise ValueError("duration_ms cannot be negative")

        now = self._now()
        safe_error = redact_sensitive_text(error)[:1000] if error else None
        successes = int(outcome == "success")
        failures = int(outcome == "failure")
        cancellations = int(outcome == "cancelled")
        permanent_failures = int(failures and transient_failures == 0)
        with self._connect() as connection:
            connection.execute(
                """
                INSERT INTO provider_health (
                    provider, total_requests, successes, failures, cancellations,
                    transient_failures, permanent_failures, total_attempts,
                    total_retries, total_duration_ms, last_request_at,
                    last_success_at, last_failure_at, last_error, updated_at
                ) VALUES (?, 1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(provider) DO UPDATE SET
                    total_requests = total_requests + 1,
                    successes = successes + excluded.successes,
                    failures = failures + excluded.failures,
                    cancellations = cancellations + excluded.cancellations,
                    transient_failures = transient_failures + excluded.transient_failures,
                    permanent_failures = permanent_failures + excluded.permanent_failures,
                    total_attempts = total_attempts + excluded.total_attempts,
                    total_retries = total_retries + excluded.total_retries,
                    total_duration_ms = total_duration_ms + excluded.total_duration_ms,
                    last_request_at = excluded.last_request_at,
                    last_success_at = CASE WHEN excluded.successes = 1
                        THEN excluded.last_success_at ELSE last_success_at END,
                    last_failure_at = CASE WHEN excluded.failures = 1
                            OR excluded.transient_failures > 0
                        THEN excluded.last_failure_at ELSE last_failure_at END,
                    last_error = COALESCE(excluded.last_error, last_error),
                    updated_at = excluded.updated_at
                """,
                (
                    provider, successes, failures, cancellations, transient_failures,
                    permanent_failures, attempts, max(0, attempts - 1),
                    float(duration_ms), now, now if successes else None,
                    now if failures or transient_failures else None,
                    safe_error, now,
                ),
            )

    @staticmethod
    def _record(row: sqlite3.Row) -> ProviderHealthRecord:
        return ProviderHealthRecord(**dict(row))

    def list_health(self) -> list[ProviderHealthRecord]:
        """Return historical aggregates; this is not live circuit-breaker status."""
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT * FROM provider_health ORDER BY provider"
            ).fetchall()
        return [self._record(row) for row in rows]

    def get_health(self, provider: str) -> ProviderHealthRecord | None:
        with self._connect() as connection:
            row = connection.execute(
                "SELECT * FROM provider_health WHERE provider = ?", (provider,)
            ).fetchone()
        return self._record(row) if row is not None else None
