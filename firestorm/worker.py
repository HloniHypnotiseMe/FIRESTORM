"""Single-job execution bridge between the durable store and orchestrator."""
from __future__ import annotations

import asyncio

from firestorm.jobs import JobRecord, SQLiteJobStore
from firestorm.orchestrator import Orchestrator


class JobWorker:
    """Claim and execute persisted jobs using the existing provider orchestrator."""

    def __init__(self, store: SQLiteJobStore, orchestrator: Orchestrator):
        self.store = store
        self.orchestrator = orchestrator

    async def run_once(self) -> JobRecord | None:
        """Execute one queued job and persist its terminal state.

        Cancelling a running job is cooperative: the provider request is allowed
        to finish or time out, then its result is discarded. This avoids claiming
        that remote SDK work was cancelled when its upstream operation may continue.
        """
        job = self.store.claim_next_job()
        if job is None:
            return None

        if self.store.is_cancel_requested(job.id):
            return self.store.mark_cancelled(job.id)

        try:
            result = await self.orchestrator.scrape(job.url, provider=job.provider)
        except asyncio.CancelledError:
            # Leave the row running. Startup recovery will requeue only providers
            # explicitly declared retry-safe and fail closed for remote SDK jobs.
            raise
        except Exception as exc:  # noqa: BLE001 - persist ordinary provider failures at the job boundary.
            return self.store.mark_failed(job.id, exc)

        if self.store.is_cancel_requested(job.id):
            return self.store.mark_cancelled(job.id)
        return self.store.mark_succeeded(job.id, result)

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
