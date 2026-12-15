from fastapi.testclient import TestClient

from firestorm.api import create_app
from firestorm.auth import APIKeyStore


def _issue_key(database, name, scopes):
    auth = APIKeyStore(database)
    tenant = auth.create_tenant(name)
    issued = auth.issue_api_key(tenant.id, "test", scopes)
    return tenant, issued.api_key


def test_health_is_public_and_has_request_id(tmp_path):
    client = TestClient(create_app(tmp_path / "api.sqlite3"))

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "firestorm"}
    assert response.headers["x-request-id"]


def test_job_api_requires_authentication_and_scope(tmp_path):
    database = tmp_path / "api.sqlite3"
    _tenant, read_key = _issue_key(database, "Reader", ["jobs:read"])
    client = TestClient(create_app(database))

    assert client.post("/v1/jobs", json={"url": "https://example.com"}).status_code == 401
    response = client.post(
        "/v1/jobs",
        headers={"Authorization": f"Bearer {read_key}"},
        json={"url": "https://example.com"},
    )
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "forbidden"


def test_customer_can_submit_list_read_and_cancel_own_job(tmp_path, monkeypatch):
    database = tmp_path / "api.sqlite3"
    _tenant, key = _issue_key(
        database, "Customer", ["jobs:read", "jobs:write", "jobs:cancel"]
    )
    monkeypatch.setattr("firestorm.api.validate_target", lambda *_args, **_kwargs: None)
    client = TestClient(create_app(database))
    headers = {"Authorization": f"Bearer {key}"}

    submitted = client.post(
        "/v1/jobs", headers=headers, json={"url": "https://example.com"}
    )
    assert submitted.status_code == 202
    job_id = submitted.json()["job"]["id"]
    assert "tenant_id" not in submitted.json()["job"]
    assert "lease_version" not in submitted.json()["job"]

    listed = client.get("/v1/jobs", headers=headers)
    assert listed.status_code == 200
    assert listed.json()["count"] == 1
    assert listed.json()["jobs"][0]["id"] == job_id

    retrieved = client.get(f"/v1/jobs/{job_id}", headers=headers)
    assert retrieved.status_code == 200
    assert retrieved.json()["job"]["id"] == job_id

    cancelled = client.delete(f"/v1/jobs/{job_id}", headers=headers)
    assert cancelled.status_code == 202
    assert cancelled.json()["status"] == "cancellation_requested"


def test_cross_tenant_job_is_not_visible_or_cancellable(tmp_path, monkeypatch):
    database = tmp_path / "api.sqlite3"
    _owner, owner_key = _issue_key(
        database, "Owner", ["jobs:read", "jobs:write", "jobs:cancel"]
    )
    _other, other_key = _issue_key(database, "Other", ["jobs:read", "jobs:cancel"])
    monkeypatch.setattr("firestorm.api.validate_target", lambda *_args, **_kwargs: None)
    client = TestClient(create_app(database))
    owner_headers = {"Authorization": f"Bearer {owner_key}"}
    other_headers = {"Authorization": f"Bearer {other_key}"}

    job_id = client.post(
        "/v1/jobs", headers=owner_headers, json={"url": "https://example.com"}
    ).json()["job"]["id"]

    assert client.get(f"/v1/jobs/{job_id}", headers=other_headers).status_code == 404
    assert client.delete(f"/v1/jobs/{job_id}", headers=other_headers).status_code == 404


def test_submission_rejects_unknown_fields_and_unsafe_targets(tmp_path, monkeypatch):
    _tenant, key = _issue_key(tmp_path / "api.sqlite3", "Customer", ["jobs:write"])
    client = TestClient(create_app(tmp_path / "api.sqlite3"))
    headers = {"Authorization": f"Bearer {key}"}

    extra = client.post(
        "/v1/jobs", headers=headers,
        json={"url": "https://example.com", "tenant_id": "attacker"},
    )
    assert extra.status_code == 422

    def reject_target(*_args, **_kwargs):
        raise ValueError("Non-public IP targets are not allowed")

    monkeypatch.setattr("firestorm.api.validate_target", reject_target)
    unsafe = client.post(
        "/v1/jobs", headers=headers, json={"url": "http://127.0.0.1"}
    )
    assert unsafe.status_code == 400


def test_request_body_size_is_bounded(tmp_path):
    _tenant, key = _issue_key(tmp_path / "api.sqlite3", "Customer", ["jobs:write"])
    client = TestClient(create_app(tmp_path / "api.sqlite3"))
    response = client.post(
        "/v1/jobs",
        headers={"Authorization": f"Bearer {key}"},
        content=b"x" * 16_385,
    )
    assert response.status_code == 413


def test_readiness_requires_database_connectivity(tmp_path, monkeypatch):
    client = TestClient(create_app(tmp_path / "ready.sqlite3"))

    response = client.get("/ready")
    assert response.status_code == 200
    assert response.json() == {"status": "ready", "database": "ok"}

    def unavailable():
        raise RuntimeError("database offline")

    monkeypatch.setattr(client.app.state.service, "check_database", unavailable)
    response = client.get("/ready")
    assert response.status_code == 503
    assert response.json() == {"status": "not_ready", "database": "unavailable"}
