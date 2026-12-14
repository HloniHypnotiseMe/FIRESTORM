import pytest

from firestorm.jobs import SQLiteJobStore
from firestorm.models import ScrapeResult
from firestorm.worker import JobWorker


class FakeOrchestrator:
    def __init__(self, store=None, cancel_job_id=None, fail=False):
        self.store = store
        self.cancel_job_id = cancel_job_id
        self.fail = fail
        self.calls = []

    async def scrape(self, url, provider=None):
        self.calls.append((url, provider))
        if self.cancel_job_id:
            self.store.request_cancel(self.cancel_job_id)
        if self.fail:
            raise RuntimeError("provider unavailable")
        return ScrapeResult(
            requested_url=url, final_url=url, provider=provider or "fake", text="ok"
        )


@pytest.mark.asyncio
async def test_worker_executes_job_and_persists_result(tmp_path):
    store = SQLiteJobStore(tmp_path / "jobs.sqlite3")
    job = store.create_job("https://example.com", provider="httpx")
    orchestrator = FakeOrchestrator()
    worker = JobWorker(store, orchestrator)

    completed = await worker.run_once()

    assert completed is not None
    assert completed.id == job.id
    assert completed.status == "succeeded"
    assert completed.result["text"] == "ok"
    assert orchestrator.calls == [("https://example.com", "httpx")]
    assert await worker.run_once() is None


@pytest.mark.asyncio
async def test_worker_persists_provider_failure(tmp_path):
    store = SQLiteJobStore(tmp_path / "jobs.sqlite3")
    job = store.create_job("https://example.com")
    worker = JobWorker(store, FakeOrchestrator(fail=True))

    completed = await worker.run_once()

    assert completed is not None
    assert completed.id == job.id
    assert completed.status == "failed"
    assert completed.error == "provider unavailable"


@pytest.mark.asyncio
async def test_worker_discards_result_when_cancellation_is_requested(tmp_path):
    store = SQLiteJobStore(tmp_path / "jobs.sqlite3")
    job = store.create_job("https://example.com")
    orchestrator = FakeOrchestrator(store=store, cancel_job_id=job.id)
    worker = JobWorker(store, orchestrator)

    completed = await worker.run_once()

    assert completed is not None
    assert completed.status == "cancelled"
    assert completed.result is None


@pytest.mark.asyncio
async def test_worker_can_drain_a_bounded_number_of_jobs(tmp_path):
    store = SQLiteJobStore(tmp_path / "jobs.sqlite3")
    store.create_job("https://example.com/one")
    store.create_job("https://example.com/two")
    store.create_job("https://example.com/three")
    worker = JobWorker(store, FakeOrchestrator())

    completed = await worker.run_until_empty(max_jobs=2)

    assert len(completed) == 2
    assert all(job.status == "succeeded" for job in completed)
    assert store.claim_next_job().status == "running"


def test_worker_rejects_non_positive_drain_limit(tmp_path):
    store = SQLiteJobStore(tmp_path / "jobs.sqlite3")
    worker = JobWorker(store, FakeOrchestrator())

    with pytest.raises(ValueError, match="max_jobs"):
        import asyncio

        asyncio.run(worker.run_until_empty(max_jobs=0))


@pytest.mark.asyncio
async def test_continuous_worker_processes_jobs_up_to_limit(tmp_path):
    store = SQLiteJobStore(tmp_path / "jobs.sqlite3")
    first = store.create_job("https://example.com/one", provider="httpx")
    store.create_job("https://example.com/two", provider="httpx")
    worker = JobWorker(store, FakeOrchestrator(), worker_id="test-worker")

    processed = await worker.run_forever(poll_interval=0.01, max_jobs=1)

    assert processed == 1
    completed = store.get_job(first.id)
    assert completed is not None
    assert completed.status == "succeeded"
    assert completed.result["text"] == "ok"


@pytest.mark.asyncio
async def test_continuous_worker_stops_when_stop_event_is_set(tmp_path):
    import asyncio

    store = SQLiteJobStore(tmp_path / "jobs.sqlite3")
    stop = asyncio.Event()
    worker = JobWorker(store, FakeOrchestrator(), worker_id="test-worker")
    task = asyncio.create_task(
        worker.run_forever(poll_interval=0.01, stop_event=stop)
    )

    await asyncio.sleep(0.02)
    stop.set()

    assert await asyncio.wait_for(task, timeout=0.5) == 0


@pytest.mark.asyncio
async def test_continuous_worker_validates_poll_interval(tmp_path):
    store = SQLiteJobStore(tmp_path / "jobs.sqlite3")
    worker = JobWorker(store, FakeOrchestrator())

    with pytest.raises(ValueError, match="poll_interval"):
        await worker.run_forever(poll_interval=0)


@pytest.mark.asyncio
async def test_multiple_workers_process_shared_queue_without_duplicate_claims(tmp_path):
    import asyncio

    database = tmp_path / "shared-jobs.sqlite3"
    expected_urls = {
        f"https://example.com/item/{index}" for index in range(200)
    }
    store = SQLiteJobStore(database)
    for url in expected_urls:
        store.create_job(url, provider="httpx")

    observed_calls = []

    class YieldingOrchestrator:
        async def scrape(self, url, provider=None):
            # Yield to let other worker tasks claim and execute jobs concurrently.
            await asyncio.sleep(0.001)
            observed_calls.append(url)
            return ScrapeResult(
                requested_url=url,
                final_url=url,
                provider=provider or "fake",
                text="ok",
            )

    workers = [
        JobWorker(
            SQLiteJobStore(database),
            YieldingOrchestrator(),
            worker_id=f"load-worker-{index}",
        )
        for index in range(8)
    ]

    results = await asyncio.gather(
        *(worker.run_until_empty() for worker in workers)
    )

    completed = [
        job
        for job in (
            SQLiteJobStore(database).get_job(job_id)
            for job_id in (
                record.id
                for worker_results in results
                for record in worker_results
            )
        )
        if job is not None
    ]

    assert len(completed) == len(expected_urls)
    assert all(job.status == "succeeded" for job in completed)
    assert all(job.attempts == 1 for job in completed)
    assert len(observed_calls) == len(expected_urls)
    assert len(set(observed_calls)) == len(expected_urls)
    assert set(observed_calls) == expected_urls



@pytest.mark.asyncio
async def test_worker_recovers_interrupted_httpx_job_and_completes_it(tmp_path):
    database = tmp_path / "worker-recovery.sqlite3"
    store = SQLiteJobStore(database)
    job = store.create_job("https://example.com/recover", provider="httpx")

    interrupted = store.claim_next_job(
        worker_id="worker-that-crashed", lease_seconds=30
    )
    assert interrupted is not None
    assert interrupted.id == job.id
    assert interrupted.attempts == 1

    # Simulate the lease expiring after the worker process disappears.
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

    orchestrator = FakeOrchestrator()
    replacement_worker = JobWorker(
        SQLiteJobStore(database), orchestrator, worker_id="replacement-worker"
    )
    completed = await replacement_worker.run_once()

    assert completed is not None
    assert completed.id == job.id
    assert completed.status == "succeeded"
    assert completed.attempts == 2
    assert completed.lease_version == 2
    assert completed.result["text"] == "ok"
    assert orchestrator.calls == [("https://example.com/recover", "httpx")]


@pytest.mark.parametrize("terminal_action", ["succeed", "fail", "cancel"])
def test_stale_worker_cannot_overwrite_replacement_workers_result(
    tmp_path, terminal_action
):
    store = SQLiteJobStore(tmp_path / "stale-worker.sqlite3")
    job = store.create_job("https://example.com/fenced", provider="httpx")

    old_claim = store.claim_next_job(worker_id="old-worker", lease_seconds=30)
    assert old_claim is not None
    assert old_claim.lease_version == 1

    # Simulate the old worker losing its lease, then let a replacement take over.
    with store._connect() as connection:
        connection.execute(
            "UPDATE jobs SET lease_expires_at = '2000-01-01T00:00:00+00:00' WHERE id = ?",
            (job.id,),
        )
    assert store.recover_expired_jobs() == 1

    replacement_claim = store.claim_next_job(
        worker_id="replacement-worker", lease_seconds=30
    )
    assert replacement_claim is not None
    assert replacement_claim.lease_version == 2

    # A delayed completion from the old worker must be rejected for every
    # terminal transition, leaving the replacement worker's lease untouched.
    with pytest.raises(ValueError, match="not running"):
        if terminal_action == "succeed":
            store.mark_succeeded(
                job.id, {"text": "stale result"},
                worker_id="old-worker", lease_version=old_claim.lease_version,
            )
        elif terminal_action == "fail":
            store.mark_failed(
                job.id, "stale failure",
                worker_id="old-worker", lease_version=old_claim.lease_version,
            )
        else:
            store.mark_cancelled(
                job.id,
                worker_id="old-worker", lease_version=old_claim.lease_version,
            )

    still_owned = store.get_job(job.id)
    assert still_owned is not None
    assert still_owned.status == "running"
    assert still_owned.worker_id == "replacement-worker"
    assert still_owned.lease_version == 2
    assert still_owned.result is None
