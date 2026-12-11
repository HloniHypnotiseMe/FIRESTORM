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


def test_restart_recovery_requeues_work_and_honours_cancellation(tmp_path):
    database = tmp_path / "jobs.sqlite3"
    store = SQLiteJobStore(database)
    first = store.create_job("https://example.com/first")
    second = store.create_job("https://example.com/second")
    store.claim_next_job()
    store.claim_next_job()
    store.request_cancel(second.id)

    restarted_store = SQLiteJobStore(database)
    recovered_count = restarted_store.recover_interrupted_jobs()

    assert recovered_count == 2
    recovered_first = restarted_store.get_job(first.id)
    recovered_second = restarted_store.get_job(second.id)
    assert recovered_first is not None
    assert recovered_first.status == "queued"
    assert recovered_first.started_at is None
    assert recovered_first.error == "Recovered after worker interruption"
    assert recovered_second is not None
    assert recovered_second.status == "cancelled"


def test_durable_jobs_reject_secret_query_parameters(tmp_path):
    store = SQLiteJobStore(tmp_path / "jobs.sqlite3")

    try:
        store.create_job("https://example.com/?api_key=do-not-store")
    except ValueError as exc:
        assert "sensitive query parameters" in str(exc)
    else:
        raise AssertionError("Secret-bearing URLs must not be persisted")
