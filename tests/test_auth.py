from datetime import UTC, datetime, timedelta

import pytest

from firestorm.auth import SUPPORTED_SCOPES, APIKeyStore


def test_tenant_and_api_key_are_created_and_secret_is_not_persisted(tmp_path):
    database = tmp_path / "auth.sqlite3"
    store = APIKeyStore(database)
    tenant = store.create_tenant("Example Customer")
    issued = store.issue_api_key(
        tenant.id, "production", ["jobs:read", "jobs:write"]
    )

    assert store.get_tenant(tenant.id) == tenant
    assert issued.api_key.startswith("fs_live_")
    assert issued.record.tenant_id == tenant.id
    assert set(issued.record.scopes) == {"jobs:read", "jobs:write"}

    with store._connection() as connection:
        row = connection.execute(
            "SELECT secret_hash FROM api_keys WHERE id = ?", (issued.record.id,)
        ).fetchone()
    assert issued.api_key not in row["secret_hash"]
    assert row["secret_hash"] != issued.api_key.split("_", 3)[3]


def test_authentication_resolves_tenant_and_enforces_scope(tmp_path):
    store = APIKeyStore(tmp_path / "auth.sqlite3")
    tenant = store.create_tenant("Customer A")
    issued = store.issue_api_key(tenant.id, "read-only", ["jobs:read"])

    principal = store.authenticate(issued.api_key, "jobs:read")

    assert principal is not None
    assert principal.tenant_id == tenant.id
    assert principal.api_key_id == issued.record.id
    assert store.authenticate(issued.api_key, "jobs:write") is None


@pytest.mark.parametrize("token", ["", "invalid", "fs_live_unknown_secret", None])
def test_invalid_credentials_fail_closed(tmp_path, token):
    store = APIKeyStore(tmp_path / "auth.sqlite3")
    assert store.authenticate(token) is None


def test_wrong_secret_and_revoked_key_are_rejected(tmp_path):
    store = APIKeyStore(tmp_path / "auth.sqlite3")
    tenant = store.create_tenant("Customer A")
    issued = store.issue_api_key(tenant.id, "integration", ["jobs:read"])
    key_parts = issued.api_key.split("_", 3)
    wrong_key = f"{'_'.join(key_parts[:3])}_wrong-secret"

    assert store.authenticate(wrong_key) is None
    assert store.authenticate(issued.api_key) is not None
    assert store.revoke_api_key(issued.record.id) is True
    assert store.revoke_api_key(issued.record.id) is False
    assert store.authenticate(issued.api_key) is None


def test_expired_api_key_is_rejected(tmp_path):
    store = APIKeyStore(tmp_path / "auth.sqlite3")
    tenant = store.create_tenant("Customer A")
    issued = store.issue_api_key(
        tenant.id, "temporary", ["jobs:read"], expires_in_days=1
    )
    expired = (datetime.now(UTC) - timedelta(days=1)).isoformat()
    with store._connection() as connection:
        connection.execute(
            "UPDATE api_keys SET expires_at = ? WHERE id = ?",
            (expired, issued.record.id),
        )

    assert store.authenticate(issued.api_key) is None


def test_key_listing_never_returns_secret_or_hash(tmp_path):
    store = APIKeyStore(tmp_path / "auth.sqlite3")
    tenant = store.create_tenant("Customer A")
    issued = store.issue_api_key(tenant.id, "dashboard", ["jobs:read"])

    records = store.list_api_keys(tenant.id)

    assert records == [issued.record]
    assert issued.api_key not in repr(records)


def test_unknown_scopes_and_unknown_tenants_are_rejected(tmp_path):
    store = APIKeyStore(tmp_path / "auth.sqlite3")
    tenant = store.create_tenant("Customer A")

    with pytest.raises(ValueError, match="Scopes"):
        store.issue_api_key(tenant.id, "bad", ["admin"])
    with pytest.raises(ValueError, match="Tenant"):
        store.issue_api_key("missing-tenant", "bad", ["jobs:read"])


def test_supported_scopes_are_explicit():
    assert SUPPORTED_SCOPES == {"jobs:read", "jobs:write", "jobs:cancel"}
