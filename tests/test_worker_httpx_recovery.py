"""End-to-end HTTPX worker interruption and lease-recovery regression tests."""
import asyncio

import httpx
import pytest

from firestorm.orchestrator import Orchestrator
from firestorm.providers import httpx_provider
from firestorm.providers.httpx_provider import HttpxProvider
from firestorm.reliability import RetryPolicy
from firestorm.jobs import SQLiteJobStore
from firestorm.worker import JobWorker


class BlockingBody(httpx.AsyncByteStream):
    """Pause a response body so the test can interrupt a live scrape."""

    def __init__(self, started: asyncio.Event):
        self.started = started
        self.closed = False

    async def __aiter__(self):
        yield b"<html><title>Partial response</title>"
        self.started.set()
        await asyncio.Event().wait()

    async def aclose(self):
        self.closed = True


@pytest.mark.asyncio
async def test_httpx_worker_crash_during_response_recovers_and_retries(
    tmp_path, monkeypatch
):
    database = tmp_path / "httpx-worker-crash.sqlite3"
    store = SQLiteJobStore(database)
    job = store.create_job("https://example.com/recovery", provider="httpx")

    # Keep the test offline while exercising the real HTTPX provider and orchestrator.
    monkeypatch.setattr(
        httpx_provider,
        "resolve_public_addresses",
        lambda _url: ("https", "example.com", 443, ["93.184.216.34"]),
    )
    monkeypatch.setattr("firestorm.orchestrator.validate_target", lambda *_args, **_kwargs: None)

    started = asyncio.Event()
    first_body = BlockingBody(started)
    request_count = 0

    def handler(request):
        nonlocal request_count
        request_count += 1
        if request_count == 1:
            return httpx.Response(
                200,
                headers={"content-type": "text/html; charset=utf-8"},
                stream=first_body,
            )
        return httpx.Response(
            200,
            headers={"content-type": "text/html; charset=utf-8"},
            content=b"<html><title>Recovered page</title><body>Scrape completed</body></html>",
        )

    original_async_client = httpx.AsyncClient
    transport = httpx.MockTransport(handler)

    def mock_async_client(*args, **kwargs):
        kwargs["transport"] = transport
        return original_async_client(*args, **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", mock_async_client)

    orchestrator = Orchestrator(
        providers={"httpx": HttpxProvider()},
        retry_policy=RetryPolicy(max_retries=0),
    )
    crashed_worker = JobWorker(
        SQLiteJobStore(database),
        orchestrator,
        lease_seconds=30,
        heartbeat_seconds=10,
        worker_id="interrupted-httpx-worker",
    )

    running_task = asyncio.create_task(crashed_worker.run_once())
    await asyncio.wait_for(started.wait(), timeout=2)
    running_task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await running_task

    interrupted = store.get_job(job.id)
    assert interrupted is not None
    assert interrupted.status == "running"
    assert interrupted.attempts == 1
    assert first_body.closed is True
    assert request_count == 1

    # Model process loss: the worker is gone and its lease has expired.
    with store._connect() as connection:
        connection.execute(
            "UPDATE jobs SET lease_expires_at = '2000-01-01T00:00:00+00:00' WHERE id = ?",
            (job.id,),
        )

    assert store.recover_expired_jobs() == 1
    queued = store.get_job(job.id)
    assert queued is not None
    assert queued.status == "queued"
    assert queued.worker_id is None

    replacement_worker = JobWorker(
        SQLiteJobStore(database),
        orchestrator,
        lease_seconds=30,
        heartbeat_seconds=10,
        worker_id="replacement-httpx-worker",
    )
    completed = await replacement_worker.run_once()

    assert completed is not None
    assert completed.id == job.id
    assert completed.status == "succeeded"
    assert completed.attempts == 2
    assert completed.lease_version == 2
    assert completed.result["title"] == "Recovered page"
    assert "Scrape completed" in completed.result["text"]
    assert request_count == 2
