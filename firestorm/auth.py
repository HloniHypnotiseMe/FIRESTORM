"""Tenant and API-key authentication primitives for FIRESTORM.

API keys are high-entropy bearer credentials. Only SHA-256 digests are stored;
the plaintext key is returned once when it is issued. This module does not
provide an HTTP server or decide how a deployment provisions trusted tenants.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import sqlite3
import uuid
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path

SUPPORTED_SCOPES = frozenset({"jobs:read", "jobs:write", "jobs:cancel"})


@dataclass(frozen=True)
class TenantRecord:
    id: str
    name: str
    created_at: str


@dataclass(frozen=True)
class APIKeyRecord:
    id: str
    tenant_id: str
    name: str
    scopes: tuple[str, ...]
    created_at: str
    expires_at: str | None
    revoked_at: str | None


@dataclass(frozen=True)
class IssuedAPIKey:
    record: APIKeyRecord
    api_key: str = field(repr=False)


@dataclass(frozen=True)
class AuthenticatedPrincipal:
    tenant_id: str
    api_key_id: str
    scopes: tuple[str, ...]


class APIKeyStore:
    """Persist tenants and individually revocable API keys in a SQLite database."""

    def __init__(self, database_path: str | Path):
        self.database_path = Path(database_path)
        if str(database_path) == ":memory:":
            raise ValueError("Use a file-backed database for durable API credentials")
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        self._initialize()

    @staticmethod
    def _now() -> datetime:
        return datetime.now(UTC)

    @contextmanager
    def _connection(self):
        connection = sqlite3.connect(self.database_path, timeout=10)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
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
                CREATE TABLE IF NOT EXISTS tenants (
                    id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    created_at TEXT NOT NULL
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS api_keys (
                    id TEXT PRIMARY KEY,
                    tenant_id TEXT NOT NULL REFERENCES tenants(id),
                    name TEXT NOT NULL,
                    secret_hash TEXT NOT NULL,
                    scopes_json TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    expires_at TEXT,
                    revoked_at TEXT
                )
                """
            )
            connection.execute(
                "CREATE INDEX IF NOT EXISTS idx_api_keys_tenant "
                "ON api_keys(tenant_id, created_at DESC)"
            )
        try:
            os.chmod(self.database_path, 0o600)
        except OSError:
            # Windows ACLs are managed by the host; restrict the database directory.
            pass

    @staticmethod
    def _tenant_record(row: sqlite3.Row) -> TenantRecord:
        return TenantRecord(row["id"], row["name"], row["created_at"])

    @staticmethod
    def _key_record(row: sqlite3.Row) -> APIKeyRecord:
        return APIKeyRecord(
            id=row["id"],
            tenant_id=row["tenant_id"],
            name=row["name"],
            scopes=tuple(json.loads(row["scopes_json"])),
            created_at=row["created_at"],
            expires_at=row["expires_at"],
            revoked_at=row["revoked_at"],
        )

    def create_tenant(self, name: str) -> TenantRecord:
        """Provision an account through a trusted operator, not an anonymous API."""
        if not isinstance(name, str) or not name.strip():
            raise ValueError("Tenant name must not be empty")
        tenant = TenantRecord(
            id=str(uuid.uuid4()),
            name=name.strip(),
            created_at=self._now().isoformat(),
        )
        with self._connection() as connection:
            connection.execute(
                "INSERT INTO tenants (id, name, created_at) VALUES (?, ?, ?)",
                (tenant.id, tenant.name, tenant.created_at),
            )
        return tenant

    def get_tenant(self, tenant_id: str) -> TenantRecord | None:
        with self._connection() as connection:
            row = connection.execute(
                "SELECT id, name, created_at FROM tenants WHERE id = ?", (tenant_id,)
            ).fetchone()
        return self._tenant_record(row) if row else None

    def issue_api_key(
        self,
        tenant_id: str,
        name: str,
        scopes: tuple[str, ...] | list[str],
        expires_in_days: int | None = None,
    ) -> IssuedAPIKey:
        """Issue a key once; persist only its digest and non-secret metadata."""
        if not isinstance(name, str) or not name.strip():
            raise ValueError("API key name must not be empty")
        if not isinstance(scopes, (tuple, list)):
            raise ValueError("Scopes must be supplied as a list or tuple")
        normalized_scopes = tuple(sorted(set(scopes)))
        if not normalized_scopes or not set(normalized_scopes) <= SUPPORTED_SCOPES:
            raise ValueError("Scopes must be selected from the supported job scopes")
        if expires_in_days is not None and (
            isinstance(expires_in_days, bool)
            or not isinstance(expires_in_days, int)
            or expires_in_days < 1
        ):
            raise ValueError("expires_in_days must be a positive integer")

        now = self._now()
        created_at = now.isoformat()
        expires_at = (
            (now + timedelta(days=expires_in_days)).isoformat()
            if expires_in_days is not None
            else None
        )
        key_id = secrets.token_hex(8)
        secret = secrets.token_urlsafe(32)
        api_key = f"fs_live_{key_id}_{secret}"
        secret_hash = hashlib.sha256(secret.encode("utf-8")).hexdigest()
        with self._connection() as connection:
            tenant = connection.execute(
                "SELECT 1 FROM tenants WHERE id = ?", (tenant_id,)
            ).fetchone()
            if tenant is None:
                raise ValueError("Tenant does not exist")
            connection.execute(
                """
                INSERT INTO api_keys (
                    id, tenant_id, name, secret_hash, scopes_json,
                    created_at, expires_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    key_id,
                    tenant_id,
                    name.strip(),
                    secret_hash,
                    json.dumps(normalized_scopes),
                    created_at,
                    expires_at,
                ),
            )
        record = APIKeyRecord(
            id=key_id,
            tenant_id=tenant_id,
            name=name.strip(),
            scopes=normalized_scopes,
            created_at=created_at,
            expires_at=expires_at,
            revoked_at=None,
        )
        return IssuedAPIKey(record=record, api_key=api_key)

    def authenticate(
        self, api_key: str, required_scope: str | None = None
    ) -> AuthenticatedPrincipal | None:
        """Resolve a bearer key to its tenant; invalid credentials fail closed."""
        if not isinstance(api_key, str):
            return None
        parts = api_key.split("_", 3)
        if len(parts) != 4 or parts[0:2] != ["fs", "live"]:
            return None
        key_id, secret = parts[2], parts[3]
        if (
            len(key_id) != 16
            or any(char not in "0123456789abcdef" for char in key_id)
            or not secret
        ):
            return None
        with self._connection() as connection:
            row = connection.execute(
                "SELECT * FROM api_keys WHERE id = ?", (key_id,)
            ).fetchone()
        if row is None:
            return None
        supplied_hash = hashlib.sha256(secret.encode("utf-8")).hexdigest()
        if not hmac.compare_digest(supplied_hash, row["secret_hash"]):
            return None
        if row["revoked_at"] is not None:
            return None
        if row["expires_at"] is not None:
            try:
                expiry = datetime.fromisoformat(row["expires_at"])
            except ValueError:
                return None
            if expiry.tzinfo is None or expiry <= self._now():
                return None
        scopes = tuple(json.loads(row["scopes_json"]))
        if required_scope is not None and required_scope not in scopes:
            return None
        return AuthenticatedPrincipal(
            tenant_id=row["tenant_id"], api_key_id=row["id"], scopes=scopes
        )

    def revoke_api_key(self, key_id: str) -> bool:
        """Revoke a credential immediately; repeated revocation is harmless."""
        now = self._now().isoformat()
        with self._connection() as connection:
            cursor = connection.execute(
                "UPDATE api_keys SET revoked_at = ? WHERE id = ? AND revoked_at IS NULL",
                (now, key_id),
            )
        return cursor.rowcount == 1

    def list_api_keys(self, tenant_id: str) -> list[APIKeyRecord]:
        """List safe key metadata; plaintext credentials and hashes are never returned."""
        with self._connection() as connection:
            rows = connection.execute(
                """
                SELECT id, tenant_id, name, scopes_json, created_at, expires_at, revoked_at
                FROM api_keys WHERE tenant_id = ?
                ORDER BY created_at DESC, id DESC
                """,
                (tenant_id,),
            ).fetchall()
        return [self._key_record(row) for row in rows]
