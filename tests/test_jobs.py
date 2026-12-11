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
    store.claim_next_job()

    completed = store.mark_succeeded(job.id, {"title": "Example", "count": 2})

    assert completed.status == "succeeded"
    assert completed.result == {"title": "Example", "count": 2}
    assert completed.started_at is not None
    assert completed.finished_at is not None
    assert completed.attempts == 1


def test_failure_is_sanitized_and_persisted(tmp_path):
    store = SQLiteJobStore(tmp_path / "jobs.sqlite3")
    job = store.create_job("https://example.com")
    store.claim_next_job()

    failed = store.mark_failed(job.id, "request failed token=super-secret")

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
    store.claim_next_job()

    assert store.request_cancel(job.id) is True
    assert store.is_cancel_requested(job.id) is True

    completed = store.mark_succeeded(job.id, {"must_not_be_saved": True})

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
