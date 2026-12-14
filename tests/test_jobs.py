from concurrent.futures import ThreadPoolExecutor

from firestorm.jobs import SQLiteJobStore


def test_job_is_persisted_and_claimed_once(tmp_path):
    database = tmp_path / "jobs.sqlite3"
    store = SQLiteJobStore(database)
    created = store.create_job("https://example.com", provider="httpx")

    claimed = store.claim_next_job()

    assert claimed is not None
    assert claimed.id == created.id
    assert claimed.status == "running"
    assert claimed.attempts == 1
    assert store.claim_next_job() is None

    reopened = SQLiteJobStore(database)
    persisted = reopened.get_job(created.id)
    assert persisted is not None
    assert persisted.status == "running"
    assert persisted.url == "https://example.com"


def test_success_persists_json_result_and_timestamps(tmp_path):
    store = SQLiteJobStore(tmp_path / "jobs.sqlite3")
    job = store.create_job("https://example.com")
    claimed = store.claim_next_job()
    assert claimed is not None

    completed = store.mark_succeeded(
        job.id, {"title": "Example", "count": 2},
        claimed.worker_id, claimed.lease_version,
    )

    assert completed.status == "succeeded"
    assert completed.result == {"title": "Example", "count": 2}
    assert completed.started_at is not None
    assert completed.finished_at is not None
    assert completed.attempts == 1


def test_failure_is_sanitized_and_persisted(tmp_path):
    store = SQLiteJobStore(tmp_path / "jobs.sqlite3")
    job = store.create_job("https://example.com")
    claimed = store.claim_next_job()
    assert claimed is not None

    failed = store.mark_failed(
        job.id, "request failed token=super-secret",
        claimed.worker_id, claimed.lease_version,
    )

    assert failed.status == "failed"
    assert failed.error is not None
    assert "super-secret" not in failed.error
    assert "[REDACTED]" in failed.error


def test_queued_job_can_be_cancelled_immediately(tmp_path):
    store = SQLiteJobStore(tmp_path / "jobs.sqlite3")
    job = store.create_job("https://example.com")

    assert store.request_cancel(job.id) is True
    cancelled = store.get_job(job.id)

    assert cancelled is not None
    assert cancelled.status == "cancelled"
    assert cancelled.finished_at is not None
    assert store.claim_next_job() is None


def test_running_job_cancellation_is_cooperative(tmp_path):
    store = SQLiteJobStore(tmp_path / "jobs.sqlite3")
    job = store.create_job("https://example.com")
    claimed = store.claim_next_job()
    assert claimed is not None

    assert store.request_cancel(job.id) is True
    assert store.is_cancel_requested(job.id) is True

    completed = store.mark_succeeded(
        job.id, {"must_not_be_saved": True},
        claimed.worker_id, claimed.lease_version,
    )

    assert completed.status == "cancelled"
    assert completed.result is None
    assert completed.cancellation_requested is False


def test_restart_recovery_only_requeues_explicitly_safe_provider(tmp_path):
    database = tmp_path / "jobs.sqlite3"
    store = SQLiteJobStore(database)
    safe_job = store.create_job("https://example.com/safe", provider="httpx")
    remote_job = store.create_job("https://example.com/remote", provider="apify")
    cancelled_job = store.create_job("https://example.com/cancel", provider="httpx")

    claimed_ids = {store.claim_next_job().id for _ in range(3)}
    assert claimed_ids == {safe_job.id, remote_job.id, cancelled_job.id}
    store.request_cancel(cancelled_job.id)

    restarted_store = SQLiteJobStore(database)
    recovered_count = restarted_store.recover_interrupted_jobs()

    assert recovered_count == 3
    recovered_safe = restarted_store.get_job(safe_job.id)
    recovered_remote = restarted_store.get_job(remote_job.id)
    recovered_cancelled = restarted_store.get_job(cancelled_job.id)
    assert recovered_safe is not None
    assert recovered_safe.status == "queued"
    assert recovered_safe.started_at is None
    assert recovered_safe.error == "Recovered after worker interruption"
    assert recovered_safe.worker_id is None
    assert recovered_safe.heartbeat_at is None
    assert recovered_safe.lease_expires_at is None
    assert recovered_remote is not None
    assert recovered_remote.status == "failed"
    assert "manual review" in recovered_remote.error
    assert recovered_cancelled is not None
    assert recovered_cancelled.status == "cancelled"


def test_durable_jobs_reject_secret_query_parameters(tmp_path):
    store = SQLiteJobStore(tmp_path / "jobs.sqlite3")

    try:
        store.create_job("https://example.com/?api_key=do-not-store")
    except ValueError as exc:
        assert "sensitive query parameters" in str(exc)
    else:
        raise AssertionError("Secret-bearing URLs must not be persisted")



def test_concurrent_workers_never_claim_the_same_job(tmp_path):
    database = tmp_path / "jobs.sqlite3"
    store = SQLiteJobStore(database)
    expected_ids = {
        store.create_job(f"https://example.com/{index}", provider="httpx").id
        for index in range(16)
    }

    def claim_one(_index):
        return SQLiteJobStore(database).claim_next_job()

    with ThreadPoolExecutor(max_workers=8) as executor:
        claimed = list(executor.map(claim_one, range(16)))

    claimed_ids = {job.id for job in claimed if job is not None}
    assert claimed_ids == expected_ids
    assert len(claimed_ids) == 16


def test_job_lease_heartbeat_and_expiry_recovery(tmp_path):
    store = SQLiteJobStore(tmp_path / "jobs.sqlite3")
    job = store.create_job("https://example.com", provider="httpx")
    claimed = store.claim_next_job(worker_id="worker-a", lease_seconds=30)

    assert claimed is not None
    assert claimed.worker_id == "worker-a"
    assert claimed.lease_version == 1
    assert claimed.lease_expires_at is not None
    assert store.heartbeat_job(job.id, "worker-a", claimed.lease_version, 30) is True
    assert store.heartbeat_job(job.id, "worker-b", claimed.lease_version, 30) is False

    with store._connect() as connection:
        connection.execute(
            "UPDATE jobs SET lease_expires_at = '2000-01-01T00:00:00+00:00' WHERE id = ?",
            (job.id,),
        )
    assert store.recover_expired_jobs() == 1
    recovered = store.get_job(job.id)
    assert recovered is not None
    assert recovered.status == "queued"
    assert recovered.worker_id is None
    assert recovered.lease_expires_at is None


def test_expired_worker_cannot_commit_after_job_is_reclaimed(tmp_path):
    store = SQLiteJobStore(tmp_path / "jobs.sqlite3")
    job = store.create_job("https://example.com", provider="httpx")
    stale = store.claim_next_job(worker_id="worker-old", lease_seconds=30)
    assert stale is not None

    with store._connect() as connection:
        connection.execute(
            "UPDATE jobs SET lease_expires_at = '2000-01-01T00:00:00+00:00' WHERE id = ?",
            (job.id,),
        )
    assert store.recover_expired_jobs() == 1
    current = store.claim_next_job(worker_id="worker-new", lease_seconds=30)
    assert current is not None
    assert current.lease_version > stale.lease_version

    import pytest

    with pytest.raises(ValueError, match="not running"):
        store.mark_succeeded(
            job.id, {"stale": True}, "worker-old", stale.lease_version
        )
    completed = store.mark_succeeded(
        job.id, {"current": True}, "worker-new", current.lease_version
    )
    assert completed.status == "succeeded"
    assert completed.result == {"current": True}


def test_expired_remote_provider_job_fails_closed(tmp_path):
    store = SQLiteJobStore(tmp_path / "jobs.sqlite3")
    job = store.create_job("https://example.com", provider="apify")
    store.claim_next_job(worker_id="worker-a", lease_seconds=30)
    with store._connect() as connection:
        connection.execute(
            "UPDATE jobs SET lease_expires_at = '2000-01-01T00:00:00+00:00' WHERE id = ?",
            (job.id,),
        )

    assert store.recover_expired_jobs() == 1
    recovered = store.get_job(job.id)
    assert recovered is not None
    assert recovered.status == "failed"
    assert "manual review" in recovered.error

def test_expired_cancelled_job_is_not_requeued(tmp_path):
    store = SQLiteJobStore(tmp_path / "jobs.sqlite3")
    job = store.create_job("https://example.com", provider="httpx")
    claimed = store.claim_next_job(worker_id="worker-a", lease_seconds=30)

    assert claimed is not None
    assert store.request_cancel(job.id) is True

    with store._connect() as connection:
        connection.execute(
            "UPDATE jobs SET lease_expires_at = '2000-01-01T00:00:00+00:00' WHERE id = ?",
            (job.id,),
        )

    assert store.recover_expired_jobs() == 1
    recovered = store.get_job(job.id)

    assert recovered is not None
    assert recovered.status == "cancelled"
    assert recovered.finished_at is not None
    assert recovered.cancellation_requested is False
    assert recovered.worker_id is None
    assert recovered.heartbeat_at is None
    assert recovered.lease_expires_at is None
    assert store.claim_next_job() is None



def test_jobs_are_isolated_between_tenants(tmp_path):
    store = SQLiteJobStore(tmp_path / "jobs.sqlite3")
    tenant_a_job = store.create_job(
        "https://example.com/a", provider="httpx", tenant_id="tenant-a"
    )
    tenant_b_job = store.create_job(
        "https://example.com/b", provider="httpx", tenant_id="tenant-b"
    )

    assert tenant_a_job.tenant_id == "tenant-a"
    assert tenant_b_job.tenant_id == "tenant-b"
    assert store.get_job(tenant_a_job.id, tenant_id="tenant-b") is None
    assert store.get_job(tenant_b_job.id, tenant_id="tenant-a") is None
    assert [job.id for job in store.list_jobs(tenant_id="tenant-a")] == [
        tenant_a_job.id
    ]
    assert [job.id for job in store.list_jobs(tenant_id="tenant-b")] == [
        tenant_b_job.id
    ]

    assert store.request_cancel(tenant_b_job.id, tenant_id="tenant-a") is False
    assert store.get_job(tenant_b_job.id, tenant_id="tenant-b").status == "queued"
    assert store.request_cancel(tenant_b_job.id, tenant_id="tenant-b") is True


def test_existing_database_migrates_jobs_to_local_tenant(tmp_path):
    import sqlite3

    database = tmp_path / "legacy_jobs.sqlite3"
    with sqlite3.connect(database) as connection:
        connection.execute(
            """
            CREATE TABLE jobs (
                id TEXT PRIMARY KEY,
                url TEXT NOT NULL,
                provider TEXT,
                status TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL,
                started_at TEXT,
                finished_at TEXT,
                attempts INTEGER NOT NULL DEFAULT 0,
                result_json TEXT,
                error TEXT,
                cancellation_requested INTEGER NOT NULL DEFAULT 0,
                worker_id TEXT,
                heartbeat_at TEXT,
                lease_expires_at TEXT,
                lease_version INTEGER NOT NULL DEFAULT 0
            )
            """
        )
        connection.execute(
            """
            INSERT INTO jobs (
                id, url, status, created_at, updated_at
            ) VALUES ('legacy-job', 'https://example.com', 'queued', '2026-01-01', '2026-01-01')
            """
        )

    store = SQLiteJobStore(database)
    migrated = store.get_job("legacy-job")

    assert migrated is not None
    assert migrated.tenant_id == "local"
    assert migrated.url == "https://example.com"


def test_tenant_job_list_limit_is_bounded(tmp_path):
    store = SQLiteJobStore(tmp_path / "jobs.sqlite3")

    import pytest

    with pytest.raises(ValueError, match="limit"):
        store.list_jobs(tenant_id="tenant-a", limit=1001)
