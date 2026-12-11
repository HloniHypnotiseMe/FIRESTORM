"""Lease-supervised execution bridge between durable jobs and the orchestrator."""
from __future__ import annotations

import asyncio
import uuid

from firestorm.jobs import JobRecord, SQLiteJobStore
from firestorm.orchestrator import Orchestrator


class JobWorker:
    """Claim jobs with a renewable lease and fence stale workers from completion."""

    def __init__(
        self,
        store: SQLiteJobStore,
        orchestrator: Orchestrator,
        *,
        lease_seconds: float = 60.0,
        heartbeat_seconds: float = 20.0,
        worker_id: str | None = None,
    ):
        if lease_seconds <= 0 or heartbeat_seconds <= 0:
            raise ValueError("Lease and heartbeat intervals must be greater than zero")
        if heartbeat_seconds >= lease_seconds:
            raise ValueError("heartbeat_seconds must be shorter than lease_seconds")
        self.store = store
        self.orchestrator = orchestrator
        self.lease_seconds = lease_seconds
        self.heartbeat_seconds = heartbeat_seconds
        self.worker_id = worker_id or str(uuid.uuid4())

    async def _heartbeat_loop(
        self, job: JobRecord, stop: asyncio.Event, lease_lost: asyncio.Event
    ) -> None:
        while True:
            try:
                await asyncio.wait_for(stop.wait(), timeout=self.heartbeat_seconds)
                return
            except TimeoutError:
                alive = self.store.heartbeat_job(
                    job.id, self.worker_id, job.lease_version, self.lease_seconds
                )
                if not alive:
                    lease_lost.set()
                    return

    async def run_once(self) -> JobRecord | None:
        """Execute one job while renewing its lease; stale workers cannot commit results."""
        job = self.store.claim_next_job(self.worker_id, self.lease_seconds)
        if job is None:
            return None
        if self.store.is_cancel_requested(job.id):
            return self.store.mark_cancelled(job.id, self.worker_id, job.lease_version)

        stop = asyncio.Event()
        lease_lost = asyncio.Event()
        heartbeat = asyncio.create_task(self._heartbeat_loop(job, stop, lease_lost))
        try:
            try:
                result = await self.orchestrator.scrape(job.url, provider=job.provider)
            except asyncio.CancelledError:
                # Leave the leased row for expiry recovery; remote work may still continue.
                raise
            except Exception as exc:
                stop.set()
                await heartbeat
                if lease_lost.is_set():
                    raise RuntimeError("Worker lost its job lease; failure was not committed") from exc
                return self.store.mark_failed(
                    job.id, exc, self.worker_id, job.lease_version
                )

            stop.set()
            await heartbeat
            if lease_lost.is_set():
                raise RuntimeError("Worker lost its job lease; result was not committed")
            if self.store.is_cancel_requested(job.id):
                return self.store.mark_cancelled(job.id, self.worker_id, job.lease_version)
            return self.store.mark_succeeded(
                job.id, result, self.worker_id, job.lease_version
            )
        finally:
            stop.set()
            if not heartbeat.done():
                heartbeat.cancel()
            await asyncio.gather(heartbeat, return_exceptions=True)

    async def run_until_empty(self, max_jobs: int | None = None) -> list[JobRecord]:
        """Drain queued jobs, optionally limiting the number processed this run."""
        if max_jobs is not None and max_jobs < 1:
            raise ValueError("max_jobs must be positive")
        completed = []
        while max_jobs is None or len(completed) < max_jobs:
            job = await self.run_once()
            if job is None:
                break
            completed.append(job)
        return completed

    async def run_forever(
        self,
        *,
        poll_interval: float = 5.0,
        stop_event: asyncio.Event | None = None,
        max_jobs: int | None = None,
    ) -> int:
        """Continuously reap expired leases and process jobs until stopped or limited."""
        if poll_interval <= 0:
            raise ValueError("poll_interval must be greater than zero")
        if max_jobs is not None and max_jobs < 1:
            raise ValueError("max_jobs must be positive")

        processed = 0
        while stop_event is None or not stop_event.is_set():
            self.store.recover_expired_jobs()
            job = await self.run_once()
            if job is not None:
                processed += 1
                if max_jobs is not None and processed >= max_jobs:
                    break
                continue

            if stop_event is None:
                await asyncio.sleep(poll_interval)
            else:
                try:
                    await asyncio.wait_for(stop_event.wait(), timeout=poll_interval)
                except TimeoutError:
                    pass

        return processed
