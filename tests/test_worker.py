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
