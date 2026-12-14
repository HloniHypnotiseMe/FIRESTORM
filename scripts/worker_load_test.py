"""Run an opt-in local SQLite worker load benchmark without network requests.

Example:
    python scripts/worker_load_test.py --jobs 1000 --workers 8 --delay-ms 1
"""
from __future__ import annotations

import argparse
import asyncio
import json
import tempfile
import time
import sys
from pathlib import Path

# Allow direct execution from a source checkout without requiring an editable install.
PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from firestorm.jobs import SQLiteJobStore
from firestorm.models import ScrapeResult
from firestorm.worker import JobWorker


class SyntheticOrchestrator:
    """Deterministic stand-in for a provider; never performs network requests."""

    def __init__(self, delay_seconds: float, observed_urls: list[str]) -> None:
        self.delay_seconds = delay_seconds
        self.observed_urls = observed_urls

    async def scrape(self, url: str, provider: str | None = None) -> ScrapeResult:
        await asyncio.sleep(self.delay_seconds)
        self.observed_urls.append(url)
        return ScrapeResult(
            requested_url=url,
            final_url=url,
            provider=provider or "synthetic",
            text="synthetic benchmark result",
        )


async def run_benchmark(jobs: int, workers: int, delay_ms: float) -> dict[str, int | float]:
    observed_urls: list[str] = []
    with tempfile.TemporaryDirectory(prefix="firestorm-worker-load-") as directory:
        database = Path(directory) / "jobs.sqlite3"
        store = SQLiteJobStore(database)
        expected_urls = {
            f"https://benchmark.invalid/item/{index}" for index in range(jobs)
        }
        for url in expected_urls:
            store.create_job(url, provider="httpx")

        worker_instances = [
            JobWorker(
                SQLiteJobStore(database),
                SyntheticOrchestrator(delay_ms / 1000, observed_urls),
                worker_id=f"benchmark-worker-{index}",
            )
            for index in range(workers)
        ]

        started = time.perf_counter()
        worker_results = await asyncio.gather(
            *(worker.run_until_empty() for worker in worker_instances)
        )
        elapsed = time.perf_counter() - started

        completed = [record for batch in worker_results for record in batch]
        unique_executions = len(set(observed_urls))
        succeeded = sum(record.status == "succeeded" for record in completed)
        attempts = sum(record.attempts for record in completed)

        report: dict[str, int | float] = {
            "jobs_submitted": jobs,
            "workers": workers,
            "synthetic_delay_ms": delay_ms,
            "elapsed_seconds": round(elapsed, 3),
            "jobs_per_second": round(succeeded / elapsed, 2) if elapsed else 0.0,
            "jobs_succeeded": succeeded,
            "jobs_failed_or_other": len(completed) - succeeded,
            "total_claim_attempts": attempts,
            "provider_executions": len(observed_urls),
            "unique_provider_executions": unique_executions,
            "duplicate_executions": len(observed_urls) - unique_executions,
        }

        if (
            len(completed) != jobs
            or succeeded != jobs
            or unique_executions != jobs
            or len(observed_urls) != jobs
            or attempts != jobs
        ):
            raise RuntimeError(
                "Benchmark acceptance failed: job count, status, attempts, "
                "or unique execution count did not match the submitted workload. "
                f"Report: {json.dumps(report, sort_keys=True)}"
            )
        return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jobs", type=int, default=1000)
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--delay-ms", type=float, default=1.0)
    args = parser.parse_args()

    if args.jobs < 1:
        parser.error("--jobs must be at least 1")
    if args.workers < 1:
        parser.error("--workers must be at least 1")
    if args.delay_ms < 0:
        parser.error("--delay-ms cannot be negative")

    report = asyncio.run(run_benchmark(args.jobs, args.workers, args.delay_ms))
    print(json.dumps(report, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
